"""Indicadores de planejamento x execução.

Definições (documentar no TCC):

* Planejado acumulado até a data D de uma atividade = volume planejado distribuído
  linearmente pelos dias do período (início..fim); 0 antes do início, total após o fim.
* Realizado acumulado até D = soma dos apontamentos APROVADOS com data <= D.
* Aderência ao plano (%) = Σ min(realizado, planejado) / Σ planejado, ambos acumulados até D.
  O limite min() impede que o excesso de uma atividade compense o déficit de outra.
* Cumprimento do volume (%) = Σ realizado / Σ planejado (sem limite; pode passar de 100%).
"""
from collections import defaultdict
from decimal import Decimal
from datetime import timedelta
from django.utils import timezone

from .models import Activity, DailyUpdate

ZERO = Decimal("0")


def _span(a):
    return (a.end_date - a.start_date).days + 1


def planned_until(a, ref):
    if ref < a.start_date:
        return ZERO
    if ref >= a.end_date:
        return a.planned_volume
    return a.planned_volume * ((ref - a.start_date).days + 1) / _span(a)


def approved_updates(activities):
    """{activity_id: [(data, volume), ...]} apenas de apontamentos aprovados."""
    ids = [a.id for a in activities]
    out = defaultdict(list)
    qs = DailyUpdate.objects.filter(activity_id__in=ids, review_status=DailyUpdate.ReviewStatus.APPROVED)
    for act_id, day, vol in qs.values_list("activity_id", "update_date", "actual_volume"):
        out[act_id].append((day, vol))
    return out


def summarize(activities, ref):
    acts = list(activities)
    ups = approved_updates(acts)
    rows = []
    for a in acts:
        planned = planned_until(a, ref)
        actual = sum((v for d, v in ups.get(a.id, []) if d <= ref), ZERO)
        rows.append({"activity": a, "planned": planned, "actual": actual, "capped": min(planned, actual)})
    return rows


def totals(rows):
    planned = sum((r["planned"] for r in rows), ZERO)
    actual = sum((r["actual"] for r in rows), ZERO)
    capped = sum((r["capped"] for r in rows), ZERO)
    return {
        "planned": planned,
        "actual": actual,
        "adherence": round(float(capped / planned * 100), 1) if planned else None,
        "fulfillment": round(float(actual / planned * 100), 1) if planned else None,
    }


def by_category(rows):
    result = []
    for value, label in Activity.Category.choices:
        subset = [r for r in rows if r["activity"].category == value]
        if subset:
            result.append({"label": label, **totals(subset), "count": len(subset)})
    return result


def effective_status(a, today):
    if a.status == Activity.Status.CONCLUIDA:
        return a.status
    if a.end_date < today:
        return Activity.Status.ATRASADA
    return a.status


def s_curve(activities, ref):
    """Curva S acumulada (planejado linear x realizado aprovado) em toneladas."""
    acts = list(activities)
    if not acts:
        return None
    start = min(a.start_date for a in acts)
    end = max(a.end_date for a in acts)
    n = (end - start).days + 1
    planned = [ZERO] * n
    for a in acts:
        per_day = a.planned_volume / _span(a)
        for i in range((a.start_date - start).days, (a.end_date - start).days + 1):
            planned[i] += per_day
    actual = [ZERO] * n
    for items in approved_updates(acts).values():
        for day, vol in items:
            actual[(day - start).days] += vol
    cum_p, cum_a, sp, sa = [], [], ZERO, ZERO
    for i in range(n):
        sp += planned[i]
        sa += actual[i]
        cum_p.append(float(sp))
        cum_a.append(float(sa))
    last = min((ref - start).days, n - 1)
    return {"start": start, "end": end, "planned": cum_p, "actual": cum_a[: last + 1] if last >= 0 else [], "ref_index": last}


def curve_svg(curve, W=640, H=260, left=54, right=14, top=14, bottom=30):
    """Converte a curva S em coordenadas de um SVG (sem bibliotecas externas)."""
    if not curve:
        return None
    n = len(curve["planned"])
    peak = max(max(curve["planned"]), max(curve["actual"] or [0]), 1.0)

    def x(i):
        return left + (W - left - right) * (i / (n - 1) if n > 1 else 0)

    def y(v):
        return top + (H - top - bottom) * (1 - v / peak)

    def pts(arr):
        return " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(arr))

    ticks = [{"y": round(y(peak * k / 4), 1), "label": f"{peak * k / 4:,.0f}".replace(",", ".")} for k in range(5)]
    ref_i = curve["ref_index"]
    return {
        "W": W, "H": H, "left": left, "right": W - right, "bottom": H - bottom,
        "planned_pts": pts(curve["planned"]), "actual_pts": pts(curve["actual"]),
        "ticks": ticks, "start": curve["start"], "end": curve["end"],
        "ref_x": round(x(ref_i), 1) if 0 <= ref_i < n else None,
        "planned_total": curve["planned"][-1], "actual_total": curve["actual"][-1] if curve["actual"] else 0,
    }


def pareto(activities):
    """Causas de desvio (apontamentos aprovados) em ordem decrescente, com % e % acumulado."""
    ids = [a.id for a in activities]
    qs = (DailyUpdate.objects.filter(activity_id__in=ids, review_status=DailyUpdate.ReviewStatus.APPROVED)
          .exclude(deviation_cause="").values_list("deviation_cause", flat=True))
    counts = defaultdict(int)
    for cause in qs:
        counts[cause] += 1
    total = sum(counts.values())
    labels = dict(DailyUpdate.DeviationCause.choices)
    rows, cum = [], 0
    for cause, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        cum += n
        rows.append({"label": labels.get(cause, cause), "count": n, "pct": round(n / total * 100, 1), "cum": round(cum / total * 100, 1)})
    return rows


def process_metrics(today=None):
    """Indicadores do fluxo de apontamento/validação na janela móvel de 7 dias."""
    today = today or timezone.localdate()
    start = today - timedelta(days=6)
    recent = DailyUpdate.objects.filter(update_date__range=(start, today))
    total = recent.count()
    same_day = sum(1 for created, day in recent.values_list("created_at", "update_date")
                   if timezone.localtime(created).date() == day)
    reviewed = recent.filter(review_status__in=(DailyUpdate.ReviewStatus.APPROVED, DailyUpdate.ReviewStatus.RETURNED))
    reviewed_count = reviewed.count()
    returned = reviewed.filter(review_status=DailyUpdate.ReviewStatus.RETURNED).count()
    durations = []
    for created, reviewed_at in reviewed.exclude(reviewed_at__isnull=True).values_list("created_at", "reviewed_at"):
        durations.append((reviewed_at - created).total_seconds() / 3600)
    pending_overdue = DailyUpdate.objects.filter(review_status=DailyUpdate.ReviewStatus.PENDING, created_at__lt=timezone.now() - timedelta(hours=24)).count()
    scheduled_today = Activity.active.filter(start_date__lte=today, end_date__gte=today).exclude(status=Activity.Status.CONCLUIDA)
    missing_today = scheduled_today.exclude(daily_updates__update_date=today).distinct().count()
    return {
        "window_start": start, "window_end": today, "updates_count": total,
        "same_day_pct": round(same_day / total * 100, 1) if total else None,
        "average_review_hours": round(sum(durations) / len(durations), 1) if durations else None,
        "returned_pct": round(returned / reviewed_count * 100, 1) if reviewed_count else None,
        "pending_overdue": pending_overdue, "missing_today": missing_today,
    }
