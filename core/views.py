import csv
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Sum
from django.forms import modelformset_factory
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from .models import Activity, DailyUpdate, ActivityReschedule
from .forms import ActivityForm, DailyUpdateForm, QuickActivityForm, ReviewUpdateForm
from . import indicators


def in_group(user, *groups):
    return user.is_superuser or user.groups.filter(name__in=groups).exists()


def role_required(*groups):
    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def wrapped(request, *args, **kwargs):
            if not in_group(request.user, *groups):
                raise PermissionDenied("Seu usuário não possui permissão para acessar esta funcionalidade.")
            return view_func(request, *args, **kwargs)
        return wrapped
    return decorator


def _parse_date(value, default):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return default


def _filtered_activities(request):
    qs = Activity.active.all()
    category = request.GET.get("categoria", "")
    if category in Activity.Category.values:
        qs = qs.filter(category=category)
    return qs, category


@login_required
def dashboard(request):
    today = timezone.localdate()
    try:
        span = int(request.GET.get("dias", 7))
    except ValueError:
        span = 7
    span = span if span in (7, 14, 30) else 7
    default_start = today - timedelta(days=today.weekday()) if span == 7 else today - timedelta(days=3)
    start = _parse_date(request.GET.get("inicio"), default_start)
    end = start + timedelta(days=span - 1)
    days = [start + timedelta(days=i) for i in range(span)]

    activities, category = _filtered_activities(request)
    all_activities = list(activities)
    rows_data = indicators.summarize(all_activities, today)
    totals = indicators.totals(rows_data)

    gantt_rows = []
    for a in all_activities:
        if a.start_date > end or a.end_date < start:
            continue
        shown_start, shown_end = max(a.start_date, start), min(a.end_date, end)
        planned_total = a.planned_volume or Decimal("0")
        expected = round(float(indicators.planned_until(a, today) / planned_total * 100), 1) if planned_total else 0
        gantt_rows.append({
            "activity": a,
            "status": indicators.effective_status(a, today),
            "left": (shown_start - start).days * 100 / span,
            "width": ((shown_end - shown_start).days + 1) * 100 / span,
            "expected": expected,
        })

    statuses = [indicators.effective_status(a, today) for a in all_activities]
    St = Activity.Status
    curve = indicators.curve_svg(indicators.s_curve(all_activities, today))
    process = indicators.process_metrics(today)
    return render(request, "core/dashboard.html", {
        "days": days, "span": span, "cols_min": {7: 65, 14: 44, 30: 30}[span],
        "gantt_rows": gantt_rows, "period_label": f"{start:%d/%m/%Y} a {end:%d/%m/%Y}",
        "prev_start": start - timedelta(days=span), "next_start": start + timedelta(days=span),
        "start": start, "today": today, "category": category, "categories": Activity.Category.choices,
        "total": len(all_activities), "completed": statuses.count(St.CONCLUIDA), "delayed": statuses.count(St.ATRASADA),
        "in_progress": statuses.count(St.ANDAMENTO), "planned": statuses.count(St.PLANEJADA),
        "planned_to_date": totals["planned"], "actual_to_date": totals["actual"],
        "adherence": totals["adherence"], "fulfillment": totals["fulfillment"],
        "pending_updates": DailyUpdate.objects.filter(review_status=DailyUpdate.ReviewStatus.PENDING).count(),
        "curve": curve, "process": process,
    })


@login_required
def reports(request):
    today = timezone.localdate()
    activities, category = _filtered_activities(request)
    acts = list(activities)
    rows = indicators.summarize(acts, today)
    return render(request, "core/reports.html", {
        "today": today, "category": category, "categories": Activity.Category.choices,
        "can_export": in_group(request.user, "Planejamento"), "totals": indicators.totals(rows), "category_rows": indicators.by_category(rows),
        "activity_rows": rows, "pareto": indicators.pareto(acts), "curve": indicators.curve_svg(indicators.s_curve(acts, today)),
    })


def _csv_safe(value):
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


@role_required("Planejamento")
def export_updates_csv(request):
    qs = DailyUpdate.objects.select_related("activity", "created_by", "reviewed_by").filter(review_status=DailyUpdate.ReviewStatus.APPROVED)
    start, end = _parse_date(request.GET.get("inicio"), None), _parse_date(request.GET.get("fim"), None)
    if start:
        qs = qs.filter(update_date__gte=start)
    if end:
        qs = qs.filter(update_date__lte=end)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="apontamentos_aprovados.csv"'
    response.write("\ufeff")  # BOM: o Excel abre com acentuação correta
    writer = csv.writer(response, delimiter=";")
    writer.writerow(["Data", "Atividade", "Categoria", "Volume (t)", "Conclusão (%)", "Status", "Causa do desvio", "Ocorrência", "Registrado por", "Validado por", "Validado em"])
    for u in qs:
        writer.writerow([
            f"{u.update_date:%d/%m/%Y}", _csv_safe(u.activity.name), u.activity.get_category_display(),
            str(u.actual_volume).replace(".", ","), u.progress, u.get_status_display(), u.get_deviation_cause_display() if u.deviation_cause else "", _csv_safe(u.occurrence),
            u.created_by.get_username(), u.reviewed_by.get_username() if u.reviewed_by else "",
            f"{u.reviewed_at:%d/%m/%Y %H:%M}" if u.reviewed_at else "",
        ])
    return response


def _record_reschedule(activity, old_start, old_end, new_start, new_end, reason, user):
    if old_start == new_start and old_end == new_end:
        return None
    return ActivityReschedule.objects.create(
        activity=activity, old_start_date=old_start, old_end_date=old_end,
        new_start_date=new_start, new_end_date=new_end, reason=(reason or "").strip(),
        changed_by=user,
    )


@role_required("Planejamento")
def reschedule_history(request):
    logs = ActivityReschedule.objects.select_related("activity", "changed_by")
    return render(request, "core/reschedule_history.html", {"logs": logs})


@role_required("Planejamento")
def activity_list(request):
    return render(request, "core/activity_list.html", {"activities": Activity.active.all()})


@role_required("Planejamento")
def activity_create(request):
    form = ActivityForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        obj = form.save()
        messages.success(request, f'Atividade "{obj.name}" cadastrada.')
        return redirect("activity_list")
    return render(request, "core/activity_form.html", {"form": form, "page_title": "Nova atividade"})


@role_required("Planejamento")
def activity_update(request, pk):
    obj = get_object_or_404(Activity, pk=pk, is_active=True)
    form = ActivityForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        old_start, old_end = obj.start_date, obj.end_date
        reason = form.cleaned_data.get("reschedule_reason", "")
        updated = form.save()
        _record_reschedule(updated, old_start, old_end, updated.start_date, updated.end_date, reason, request.user)
        messages.success(request, "Atividade atualizada. Alterações de período foram registradas no histórico.")
        return redirect("activity_list")
    return render(request, "core/activity_form.html", {"form": form, "page_title": "Editar atividade"})


@role_required("Planejamento")
def activity_quick_edit(request):
    """Edita várias atividades de uma vez, em tabela; só as linhas alteradas são salvas."""
    FormSet = modelformset_factory(Activity, form=QuickActivityForm, extra=0)
    formset = FormSet(request.POST or None, queryset=Activity.active.all())
    if request.method == "POST" and formset.is_valid():
        changed = []
        for form in formset.forms:
            if form.has_changed():
                old = form.instance
                new_start, new_end = form.cleaned_data.get("start_date"), form.cleaned_data.get("end_date")
                reason = form.cleaned_data.get("reschedule_reason", "")
                changed.append((old, old.start_date, old.end_date, new_start, new_end, reason))
        saved = formset.save()
        for obj, old_start, old_end, new_start, new_end, reason in changed:
            _record_reschedule(obj, old_start, old_end, new_start, new_end, reason, request.user)
        messages.success(request, f"{len(saved)} atividade(s) atualizada(s). Alterações de período foram auditadas." if saved else "Nenhuma alteração para salvar.")
        return redirect("activity_quick_edit")
    if request.method == "POST":
        messages.error(request, "Corrija os campos destacados. Nenhuma alteração foi salva.")
    return render(request, "core/activity_quick_edit.html", {"formset": formset})


@role_required("Planejamento")
def activity_progress(request):
    """Compatibilidade com links antigos: avanço é determinado pelos apontamentos aprovados."""
    messages.info(request, "O avanço operacional não é mais editado manualmente. Ele é atualizado pelos apontamentos aprovados da Operação.")
    return redirect("dashboard")


@role_required("Planejamento")
def activity_shift(request, pk):
    """Ajuste rápido de datas: 'prazo' mexe só no fim; 'periodo' desloca início e fim."""
    obj = get_object_or_404(Activity, pk=pk, is_active=True)
    if request.method != "POST":
        return redirect("activity_list")
    try:
        days = int(request.POST.get("dias", 0))
    except ValueError:
        days = 0
    mode = request.POST.get("modo", "prazo")
    reason = (request.POST.get("justificativa") or "").strip()
    if not days or abs(days) > 90 or mode not in ("prazo", "periodo") or not reason:
        messages.error(request, "Ajuste inválido. Informe também a justificativa do replanejamento.")
        return redirect("activity_list")
    delta = timedelta(days=days)
    new_start = obj.start_date + delta if mode == "periodo" else obj.start_date
    new_end = obj.end_date + delta
    if new_end < new_start:
        messages.error(request, "A data final não pode ficar antes da data inicial.")
    elif obj.daily_updates.exclude(update_date__range=(new_start, new_end)).exists():
        messages.error(request, "Existem apontamentos fora do novo período; o ajuste não foi aplicado.")
    else:
        old_start, old_end = obj.start_date, obj.end_date
        obj.start_date, obj.end_date = new_start, new_end
        obj.save(update_fields=["start_date", "end_date", "updated_at"])
        _record_reschedule(obj, old_start, old_end, new_start, new_end, reason, request.user)
        messages.success(request, f"“{obj.name}” agora vai de {new_start:%d/%m/%Y} a {new_end:%d/%m/%Y}. Alteração registrada.")
    return redirect("activity_list")


@role_required("Planejamento")
def activity_delete(request, pk):
    """Arquiva a atividade (is_active=False) para preservar o histórico de apontamentos."""
    obj = get_object_or_404(Activity, pk=pk, is_active=True)
    if request.method == "POST":
        obj.is_active = False
        obj.save(update_fields=["is_active", "updated_at"])
        messages.success(request, "Atividade arquivada. O histórico de apontamentos foi preservado.")
        return redirect("activity_list")
    return render(request, "core/activity_confirm_delete.html", {"activity": obj})


@login_required
def update_list(request):
    updates = DailyUpdate.objects.select_related("activity", "created_by", "reviewed_by")
    if in_group(request.user, "Operação") and not in_group(request.user, "Planejamento"):
        updates = updates.filter(created_by=request.user)
    return render(request, "core/update_list.html", {"updates": updates, "can_review": in_group(request.user, "Planejamento"), "can_operate": in_group(request.user, "Operação")})


def _check_overrun(request, activity):
    """Alerta (não bloqueia) quando o acumulado apontado passa de 110% do planejado."""
    total = (activity.daily_updates.exclude(review_status=DailyUpdate.ReviewStatus.RETURNED)
             .aggregate(t=Sum("actual_volume"))["t"] or Decimal("0"))
    if activity.planned_volume and total > activity.planned_volume * Decimal("1.10"):
        pct = round(float(total / activity.planned_volume * 100))
        messages.warning(request, f"Atenção: o acumulado de “{activity.name}” está em {pct}% do volume planejado. Confira o volume digitado.")


@role_required("Operação")
def update_context(request, pk):
    """Dados de apoio para o formulário de apontamento (JSON)."""
    a = get_object_or_404(Activity, pk=pk, is_active=True)
    approved = a.daily_updates.filter(review_status=DailyUpdate.ReviewStatus.APPROVED)
    volume = approved.aggregate(t=Sum("actual_volume"))["t"] or Decimal("0")
    last = approved.order_by("-update_date", "-id").first()
    span = (a.end_date - a.start_date).days + 1
    return JsonResponse({
        "planned_total": float(a.planned_volume), "planned_day": round(float(a.planned_volume) / span, 2),
        "approved_volume": float(volume), "remaining": max(float(a.planned_volume - volume), 0.0),
        "approved_progress": last.progress if last else 0,
    })


@role_required("Operação")
def update_today(request):
    """Apontamento de várias atividades de uma vez para uma data (padrão: hoje)."""
    today = timezone.localdate()
    day = min(_parse_date(request.POST.get("data") or request.GET.get("data"), today), today)
    done_ids = set(DailyUpdate.objects.filter(update_date=day).exclude(review_status=DailyUpdate.ReviewStatus.RETURNED).values_list("activity_id", flat=True))
    acts = list(Activity.active.filter(start_date__lte=day, end_date__gte=day).exclude(status=Activity.Status.CONCLUIDA))
    ups = indicators.approved_updates(acts)
    rows = []
    for a in acts:
        span = (a.end_date - a.start_date).days + 1
        approved = sum((vol for d, vol in ups.get(a.id, []) if d <= day), Decimal("0"))
        rows.append({"activity": a, "done": a.id in done_ids, "approved": approved,
                     "planned_day": a.planned_volume / span, "remaining": max(a.planned_volume - approved, Decimal("0")),
                     "values": {}, "error": ""})
    if request.method == "POST":
        pending, failed = [], False
        for r in rows:
            if r["done"]:
                continue
            a, pk = r["activity"], r["activity"].pk
            raw = {k: (request.POST.get(f"{k}-{pk}") or "").strip() for k in "vpsco"}
            r["values"] = raw
            if not raw["v"] and not raw["p"]:
                continue
            volume = raw["v"].replace(",", ".") or "0"
            progress = raw["p"]
            if not progress and a.planned_volume:
                try:
                    progress = str(min(100, int((r["approved"] + Decimal(volume)) / a.planned_volume * 100 + Decimal("0.5"))))
                except InvalidOperation:
                    pass
            status = raw["s"] or (Activity.Status.CONCLUIDA if progress == "100" else Activity.Status.ANDAMENTO)
            form = DailyUpdateForm({"activity": pk, "update_date": day, "actual_volume": volume, "progress": progress,
                                    "status": status, "deviation_cause": raw["c"], "occurrence": raw["o"]})
            if form.is_valid():
                pending.append(form)
            else:
                failed = True
                r["error"] = " ".join(str(e) for errs in form.errors.values() for e in errs)
        if failed:
            messages.error(request, "Corrija as linhas destacadas. Nenhum apontamento foi enviado.")
        elif not pending:
            messages.info(request, "Nenhum volume informado.")
        else:
            with transaction.atomic():
                for form in pending:
                    obj = form.save(commit=False)
                    obj.created_by = request.user
                    obj.save()
            messages.success(request, f"{len(pending)} apontamento(s) enviado(s) ao planejamento para validação.")
            for form in pending:
                _check_overrun(request, form.cleaned_data["activity"])
            return redirect("update_list")
    return render(request, "core/update_today.html", {
        "rows": rows, "day": day, "today": today,
        "statuses": Activity.Status.choices, "causes": DailyUpdate.DeviationCause.choices})


@role_required("Operação")
def update_create(request):
    form = DailyUpdateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.created_by = request.user
        obj.save()
        messages.success(request, "Apontamento enviado ao planejamento para validação.")
        _check_overrun(request, obj.activity)
        return redirect("update_list")
    return render(request, "core/update_form.html", {"form": form})


@role_required("Operação")
def update_edit(request, pk):
    obj = get_object_or_404(DailyUpdate, pk=pk, created_by=request.user)
    if obj.review_status != DailyUpdate.ReviewStatus.RETURNED:
        raise PermissionDenied("Somente apontamentos devolvidos podem ser corrigidos.")
    form = DailyUpdateForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        updated = form.save(commit=False)
        updated.review_status = DailyUpdate.ReviewStatus.PENDING
        updated.review_note = ""
        updated.reviewed_by = None
        updated.reviewed_at = None
        updated.save()
        messages.success(request, "Apontamento corrigido e reenviado ao planejamento.")
        return redirect("update_list")
    return render(request, "core/update_form.html", {"form": form, "page_title": "Corrigir apontamento"})


@role_required("Planejamento")
def update_review(request, pk):
    obj = get_object_or_404(DailyUpdate.objects.select_related("activity"), pk=pk)
    if obj.review_status != DailyUpdate.ReviewStatus.PENDING:
        messages.info(request, "Este apontamento já foi analisado.")
        return redirect("update_list")
    form = ReviewUpdateForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            reviewed = form.save(commit=False)
            reviewed.reviewed_by = request.user
            reviewed.reviewed_at = timezone.now()
            reviewed.save()
            if reviewed.review_status == DailyUpdate.ReviewStatus.APPROVED:
                activity = reviewed.activity
                approved = activity.daily_updates.filter(review_status=DailyUpdate.ReviewStatus.APPROVED)
                activity.actual_volume = approved.aggregate(total=Sum("actual_volume"))["total"] or Decimal("0")
                latest = approved.order_by("-update_date", "-created_at").first()
                if latest:
                    activity.progress = latest.progress
                    activity.status = latest.status
                activity.save(update_fields=["actual_volume", "progress", "status", "updated_at"])
        messages.success(request, "Análise registrada. Os dados aprovados foram refletidos na atividade.")
        return redirect("update_list")
    return render(request, "core/update_review.html", {"form": form, "update": obj})
