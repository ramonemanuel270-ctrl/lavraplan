from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import indicators
from .forms import DailyUpdateForm, ReviewUpdateForm
from .models import Activity, DailyUpdate


def make_activity(**kw):
    today = timezone.localdate()
    data = dict(name="Lavra Banco 10", category="LAVRA", start_date=today - timedelta(days=9),
                end_date=today, planned_volume=Decimal("1000"))
    data.update(kw)
    return Activity.objects.create(**data)


class IndicatorTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("op", password="x12345678")
        self.today = timezone.localdate()

    def approve(self, activity, day, volume, progress=50):
        return DailyUpdate.objects.create(
            activity=activity, update_date=day, actual_volume=Decimal(volume), progress=progress,
            status="ANDAMENTO", created_by=self.user, review_status=DailyUpdate.ReviewStatus.APPROVED)

    def test_planned_is_linear_over_period(self):
        a = make_activity()  # 10 dias, 1000 t -> 100 t/dia
        self.assertEqual(indicators.planned_until(a, a.start_date - timedelta(days=1)), 0)
        self.assertEqual(indicators.planned_until(a, a.start_date + timedelta(days=4)), Decimal("500"))
        self.assertEqual(indicators.planned_until(a, a.end_date + timedelta(days=5)), Decimal("1000"))

    def test_only_approved_updates_count(self):
        a = make_activity()
        self.approve(a, self.today - timedelta(days=1), "300")
        DailyUpdate.objects.create(activity=a, update_date=self.today, actual_volume=Decimal("999"), progress=60,
                                   status="ANDAMENTO", created_by=self.user)  # pendente
        rows = indicators.summarize([a], self.today)
        self.assertEqual(rows[0]["actual"], Decimal("300"))

    def test_adherence_caps_surplus_per_activity(self):
        a1, a2 = make_activity(name="A1"), make_activity(name="A2")
        self.approve(a1, self.today, "2000")   # excesso não compensa a2
        rows = indicators.summarize([a1, a2], self.today)
        t = indicators.totals(rows)
        self.assertEqual(t["adherence"], 50.0)
        self.assertEqual(t["fulfillment"], 100.0)

    def test_adherence_is_none_without_plan(self):
        self.assertIsNone(indicators.totals([])["adherence"])

    def test_s_curve_is_cumulative_and_ends_at_total(self):
        a = make_activity()
        self.approve(a, self.today - timedelta(days=2), "250")
        curve = indicators.s_curve([a], self.today)
        self.assertAlmostEqual(curve["planned"][-1], 1000.0)
        self.assertAlmostEqual(curve["actual"][-1], 250.0)
        self.assertEqual(curve["planned"], sorted(curve["planned"]))

    def test_effective_status_marks_overdue(self):
        a = make_activity(end_date=self.today - timedelta(days=1), start_date=self.today - timedelta(days=5))
        self.assertEqual(indicators.effective_status(a, self.today), Activity.Status.ATRASADA)


class FormRuleTests(TestCase):
    def test_future_date_and_inconsistent_completion_are_rejected(self):
        a = make_activity(end_date=timezone.localdate() + timedelta(days=5))
        base = {"activity": a.pk, "actual_volume": "10", "progress": 50, "status": "CONCLUIDA", "update_date": timezone.localdate()}
        self.assertIn("progress", DailyUpdateForm(base).errors)
        future = dict(base, status="ANDAMENTO", update_date=timezone.localdate() + timedelta(days=1))
        self.assertIn("update_date", DailyUpdateForm(future).errors)

    def test_return_requires_note(self):
        form = ReviewUpdateForm({"review_status": "RETURNED", "review_note": ""})
        self.assertIn("review_note", form.errors)


class WorkflowTests(TestCase):
    def setUp(self):
        call_command("setup_roles")
        self.plan = User.objects.create_user("plan", password="x12345678")
        self.plan.groups.add(Group.objects.get(name="Planejamento"))
        self.oper = User.objects.create_user("oper", password="x12345678")
        self.oper.groups.add(Group.objects.get(name="Operação"))
        self.activity = make_activity()

    def test_operator_cannot_access_planning(self):
        self.client.force_login(self.oper)
        self.assertEqual(self.client.get(reverse("activity_list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("export_updates_csv")).status_code, 403)

    def test_planner_cannot_register_updates_without_operation_group(self):
        self.client.force_login(self.plan)
        self.assertEqual(self.client.get(reverse("update_create")).status_code, 403)

    def test_anonymous_redirects_to_login(self):
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 302)

    def test_full_flow_approval_updates_activity(self):
        self.client.force_login(self.oper)
        day = timezone.localdate()
        resp = self.client.post(reverse("update_create"), {
            "activity": self.activity.pk, "update_date": day, "actual_volume": "400", "progress": 40,
            "status": "ANDAMENTO", "occurrence": ""})
        self.assertEqual(resp.status_code, 302)
        update = DailyUpdate.objects.get()
        self.activity.refresh_from_db()
        self.assertEqual(self.activity.actual_volume, 0)  # pendente não altera a atividade
        self.client.force_login(self.plan)
        self.client.post(reverse("update_review", args=[update.pk]), {"review_status": "APPROVED", "review_note": ""})
        self.activity.refresh_from_db()
        self.assertEqual(self.activity.actual_volume, Decimal("400"))
        self.assertEqual(self.activity.progress, 40)
        self.assertEqual(self.activity.status, "ANDAMENTO")

    def test_archive_keeps_history(self):
        DailyUpdate.objects.create(activity=self.activity, update_date=timezone.localdate(), actual_volume=1,
                                   progress=1, status="ANDAMENTO", created_by=self.oper)
        self.client.force_login(self.plan)
        self.client.post(reverse("activity_delete", args=[self.activity.pk]))
        self.activity.refresh_from_db()
        self.assertFalse(self.activity.is_active)
        self.assertEqual(DailyUpdate.objects.count(), 1)

    def test_dashboard_and_reports_render(self):
        self.client.force_login(self.plan)
        for name in ("dashboard", "reports"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard") + "?dias=30&categoria=LAVRA").status_code, 200)
        self.assertEqual(self.client.get(reverse("export_updates_csv")).status_code, 200)


class QuickEditTests(TestCase):
    def setUp(self):
        call_command("setup_roles")
        self.plan = User.objects.create_user("plan2", password="x12345678")
        self.plan.groups.add(Group.objects.get(name="Planejamento"))
        self.client.force_login(self.plan)
        self.a = make_activity()

    def test_shift_deadline_and_period(self):
        end = self.a.end_date
        self.client.post(reverse("activity_shift", args=[self.a.pk]), {"dias": 7, "modo": "prazo"})
        self.a.refresh_from_db()
        self.assertEqual(self.a.end_date, end + timedelta(days=7))
        start = self.a.start_date
        self.client.post(reverse("activity_shift", args=[self.a.pk]), {"dias": 1, "modo": "periodo"})
        self.a.refresh_from_db()
        self.assertEqual(self.a.start_date, start + timedelta(days=1))

    def test_shift_blocked_when_updates_would_fall_outside(self):
        DailyUpdate.objects.create(activity=self.a, update_date=self.a.start_date, actual_volume=1, progress=1,
                                   status="ANDAMENTO", created_by=self.plan)
        start = self.a.start_date
        self.client.post(reverse("activity_shift", args=[self.a.pk]), {"dias": 3, "modo": "periodo"})
        self.a.refresh_from_db()
        self.assertEqual(self.a.start_date, start)

    def test_quick_edit_saves_only_changed_rows(self):
        other = make_activity(name="Outra")
        resp = self.client.get(reverse("activity_quick_edit"))
        self.assertEqual(resp.status_code, 200)
        fs = resp.context["formset"]
        data = {"form-TOTAL_FORMS": 2, "form-INITIAL_FORMS": 2, "form-MIN_NUM_FORMS": 0, "form-MAX_NUM_FORMS": 1000}
        for i, form in enumerate(fs.forms):
            for name, field in form.fields.items():
                data[f"form-{i}-{name}"] = form.initial.get(name, "") if name != "id" else form.instance.pk
            data[f"form-{i}-id"] = form.instance.pk
            if form.instance.pk == self.a.pk:
                data[f"form-{i}-responsible"] = "Turno B"
        self.client.post(reverse("activity_quick_edit"), data)
        self.a.refresh_from_db(); other.refresh_from_db()
        self.assertEqual(self.a.responsible, "Turno B")
        self.assertEqual(other.responsible, "")


class ProgressTests(TestCase):
    def setUp(self):
        call_command("setup_roles")
        self.plan = User.objects.create_user("plan3", password="x12345678")
        self.plan.groups.add(Group.objects.get(name="Planejamento"))
        self.client.force_login(self.plan)
        self.a = make_activity(name="A")

    def test_manual_progress_screen_redirects_without_changing_activity(self):
        response = self.client.post(reverse("activity_progress"), {"form-TOTAL_FORMS": 1})
        self.assertEqual(response.status_code, 302)
        self.a.refresh_from_db()
        self.assertEqual(self.a.progress, 0)
        self.assertEqual(self.a.status, Activity.Status.PLANEJADA)


class RescheduleAuditTests(TestCase):
    def setUp(self):
        call_command("setup_roles")
        self.plan = User.objects.create_user("planner_audit", password="x12345678")
        self.plan.groups.add(Group.objects.get(name="Planejamento"))
        self.client.force_login(self.plan)
        self.activity = make_activity()

    def test_activity_date_change_requires_reason_and_creates_audit(self):
        from .models import ActivityReschedule
        url = reverse("activity_update", args=[self.activity.pk])
        base = {"name": self.activity.name, "category": self.activity.category, "location": "", "responsible": "",
                "start_date": self.activity.start_date.isoformat(), "end_date": (self.activity.end_date + timedelta(days=2)).isoformat(),
                "planned_volume": "1000", "notes": ""}
        response = self.client.post(url, base)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(ActivityReschedule.objects.count(), 0)
        base["reschedule_reason"] = "Ajuste por restrição operacional"
        response = self.client.post(url, base)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(ActivityReschedule.objects.count(), 1)
        log = ActivityReschedule.objects.get()
        self.assertEqual(log.reason, "Ajuste por restrição operacional")
        self.assertEqual(log.changed_by, self.plan)

    def test_shift_requires_and_records_reason(self):
        from .models import ActivityReschedule
        url = reverse("activity_shift", args=[self.activity.pk])
        old_end = self.activity.end_date
        self.client.post(url, {"dias": 1, "modo": "prazo"})
        self.activity.refresh_from_db()
        self.assertEqual(self.activity.end_date, old_end)
        self.client.post(url, {"dias": 1, "modo": "prazo", "justificativa": "Atraso por chuva"})
        self.activity.refresh_from_db()
        self.assertEqual(self.activity.end_date, old_end + timedelta(days=1))
        self.assertEqual(ActivityReschedule.objects.count(), 1)


class ApontamentoEtapa5Tests(TestCase):
    def setUp(self):
        call_command("setup_roles")
        self.oper = User.objects.create_user("oper5", password="x12345678")
        self.oper.groups.add(Group.objects.get(name="Operação"))
        self.plan = User.objects.create_user("plan5", password="x12345678")
        self.plan.groups.add(Group.objects.get(name="Planejamento"))
        self.a = make_activity(name="A5")
        self.today = timezone.localdate()

    def test_context_endpoint(self):
        DailyUpdate.objects.create(activity=self.a, update_date=self.today - timedelta(days=1), actual_volume=200, progress=20,
                                   status="ANDAMENTO", created_by=self.oper, review_status="APPROVED")
        self.client.force_login(self.oper)
        data = self.client.get(reverse("update_context", args=[self.a.pk])).json()
        self.assertEqual(data["approved_volume"], 200.0)
        self.assertEqual(data["remaining"], 800.0)
        self.assertEqual(data["planned_day"], 100.0)
        self.assertEqual(data["approved_progress"], 20)

    def test_progress_decrease_requires_explanation(self):
        DailyUpdate.objects.create(activity=self.a, update_date=self.today - timedelta(days=1), actual_volume=500, progress=50,
                                   status="ANDAMENTO", created_by=self.oper, review_status="APPROVED")
        base = {"activity": self.a.pk, "update_date": self.today, "actual_volume": "10", "progress": 40, "status": "ANDAMENTO"}
        self.assertIn("occurrence", DailyUpdateForm(base).errors)
        self.assertNotIn("occurrence", DailyUpdateForm(dict(base, occurrence="Reavaliação do volume")).errors)

    def test_apontar_hoje_creates_only_filled_rows_with_suggestion_and_cause(self):
        b = make_activity(name="B5")
        self.client.force_login(self.oper)
        resp = self.client.post(reverse("update_today"), {
            "data": self.today, f"v-{self.a.pk}": "250", f"p-{self.a.pk}": "", f"s-{self.a.pk}": "",
            f"c-{self.a.pk}": "CHUVA", f"o-{self.a.pk}": "", f"v-{b.pk}": "", f"p-{b.pk}": ""})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(DailyUpdate.objects.count(), 1)
        u = DailyUpdate.objects.get()
        self.assertEqual((u.activity_id, u.progress, u.status, u.deviation_cause), (self.a.pk, 25, "ANDAMENTO", "CHUVA"))
        self.assertEqual(u.review_status, "PENDING")

    def test_apontar_hoje_error_saves_nothing(self):
        b = make_activity(name="B5")
        self.client.force_login(self.oper)
        resp = self.client.post(reverse("update_today"), {"data": self.today, f"v-{self.a.pk}": "100", f"v-{b.pk}": "abc"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(DailyUpdate.objects.count(), 0)

    def test_apontar_hoje_skips_already_reported_and_blocks_planner(self):
        DailyUpdate.objects.create(activity=self.a, update_date=self.today, actual_volume=1, progress=1,
                                   status="ANDAMENTO", created_by=self.oper)
        self.client.force_login(self.oper)
        self.client.post(reverse("update_today"), {"data": self.today, f"v-{self.a.pk}": "50"})
        self.assertEqual(DailyUpdate.objects.count(), 1)
        self.client.force_login(self.plan)
        self.assertEqual(self.client.get(reverse("update_today")).status_code, 403)

    def test_pareto_orders_causes(self):
        for cause, n in (("CHUVA", 3), ("EQUIPAMENTO", 1)):
            for k in range(n):
                DailyUpdate.objects.create(activity=self.a, update_date=self.today - timedelta(days=k + (0 if cause == "CHUVA" else 5)),
                                           actual_volume=1, progress=1, status="ANDAMENTO", created_by=self.oper,
                                           review_status="APPROVED", deviation_cause=cause)
        rows = indicators.pareto([self.a])
        self.assertEqual([r["label"] for r in rows], ["Chuva / clima", "Quebra de equipamento"])
        self.assertEqual(rows[-1]["cum"], 100.0)
        self.client.force_login(self.plan)
        self.assertEqual(self.client.get(reverse("reports")).status_code, 200)
