from django import forms
from django.utils import timezone
from .models import Activity, DailyUpdate


class ActivityForm(forms.ModelForm):
    reschedule_reason = forms.CharField(label="Justificativa do replanejamento", required=False, widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Informe o motivo quando alterar as datas..."}))
    """Progresso, status e volume realizado NÃO são editáveis aqui: são calculados
    a partir dos apontamentos aprovados (evita conflito com a validação do planejamento)."""

    class Meta:
        model = Activity
        fields = ["name", "category", "location", "responsible", "start_date", "end_date", "planned_volume", "notes", "reschedule_reason"]
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
            "planned_volume": forms.NumberInput(attrs={"step": "0.01", "min": "0"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def clean(self):
        data = super().clean()
        if data.get("start_date") and data.get("end_date") and data["end_date"] < data["start_date"]:
            self.add_error("end_date", "A data final deve ser igual ou posterior à data inicial.")
        elif self.instance.pk and data.get("start_date") and data.get("end_date"):
            dates_changed = data["start_date"] != self.instance.start_date or data["end_date"] != self.instance.end_date
            if dates_changed and not (data.get("reschedule_reason") or "").strip():
                self.add_error("reschedule_reason", "Informe a justificativa para alterar o período planejado.")
            outside = self.instance.daily_updates.exclude(update_date__range=(data["start_date"], data["end_date"])).count()
            if outside:
                self.add_error("end_date", f"Há {outside} apontamento(s) fora deste período. Ajuste o período para incluí-los.")
        return data


class QuickActivityForm(ActivityForm):
    """Versão enxuta para edição em tabela (vários registros de uma vez)."""

    class Meta(ActivityForm.Meta):
        fields = ["name", "category", "location", "responsible", "start_date", "end_date", "planned_volume", "reschedule_reason"]


class DailyUpdateForm(forms.ModelForm):
    class Meta:
        model = DailyUpdate
        fields = ["activity", "update_date", "actual_volume", "progress", "status", "deviation_cause", "occurrence"]
        widgets = {
            "update_date": forms.DateInput(attrs={"type": "date"}),
            "actual_volume": forms.NumberInput(attrs={"step": "0.01", "min": "0"}),
            "progress": forms.NumberInput(attrs={"min": "0", "max": "100"}),
            "occurrence": forms.Textarea(attrs={"rows": 3, "placeholder": "Descreva impedimentos, desvios ou observações do turno..."}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["activity"].queryset = Activity.active.all()

    def clean(self):
        data = super().clean()
        activity, day = data.get("activity"), data.get("update_date")
        if activity and day and not (activity.start_date <= day <= activity.end_date):
            self.add_error("update_date", "Escolha uma data dentro do período planejado da atividade.")
        if day and day > timezone.localdate():
            self.add_error("update_date", "Não é possível apontar uma data futura.")
        status, progress = data.get("status"), data.get("progress")
        if status == Activity.Status.CONCLUIDA and progress is not None and progress != 100:
            self.add_error("progress", "Para informar 'Concluída', a conclusão deve ser 100%.")
        if status == Activity.Status.PLANEJADA and progress:
            self.add_error("status", "Atividade com avanço registrado não pode ficar como 'Planejada'.")
        if activity and day and progress is not None:
            last = (activity.daily_updates.filter(review_status=DailyUpdate.ReviewStatus.APPROVED, update_date__lte=day)
                    .exclude(pk=self.instance.pk).order_by("-update_date", "-id").first())
            if last and progress < last.progress and not (data.get("occurrence") or "").strip():
                self.add_error("occurrence", f"Conclusão menor que a última aprovada ({last.progress}%). Explique o motivo.")
        return data


class ReviewUpdateForm(forms.ModelForm):
    review_status = forms.ChoiceField(
        label="Situação da validação",
        choices=[(DailyUpdate.ReviewStatus.APPROVED, "Aprovar"), (DailyUpdate.ReviewStatus.RETURNED, "Devolver para ajuste")],
    )

    class Meta:
        model = DailyUpdate
        fields = ["review_status", "review_note"]
        widgets = {"review_note": forms.Textarea(attrs={"rows": 2})}

    def clean(self):
        data = super().clean()
        if data.get("review_status") == DailyUpdate.ReviewStatus.RETURNED and not (data.get("review_note") or "").strip():
            self.add_error("review_note", "Informe o motivo da devolução.")
        return data


class ProgressForm(forms.ModelForm):
    """Atualização rápida de andamento (%) e status pelo Planejamento.

    Regras automáticas: 100% => Concluída; Concluída => 100%; avanço > 0 em 'Planejada' => 'Em andamento'.
    """

    class Meta:
        model = Activity
        fields = ["progress", "status"]
        widgets = {"progress": forms.NumberInput(attrs={"min": "0", "max": "100", "step": "5"})}

    def clean(self):
        data = super().clean()
        progress, status = data.get("progress"), data.get("status")
        if progress is None or status is None:
            return data
        if not 0 <= progress <= 100:
            self.add_error("progress", "Informe um valor entre 0 e 100.")
            return data
        if progress == 100 or status == Activity.Status.CONCLUIDA:
            data["progress"], data["status"] = 100, Activity.Status.CONCLUIDA
        elif progress > 0 and status == Activity.Status.PLANEJADA:
            data["status"] = Activity.Status.ANDAMENTO
        return data
