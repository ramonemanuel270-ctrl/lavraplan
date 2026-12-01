from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models


class ActiveManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(is_active=True)


class Activity(models.Model):
    class Category(models.TextChoices):
        LAVRA = "LAVRA", "Frente de lavra"
        ROM = "ROM", "Transporte de ROM"
        ESTERIL = "ESTERIL", "Disposição de estéril"

    class Status(models.TextChoices):
        PLANEJADA = "PLANEJADA", "Planejada"
        ANDAMENTO = "ANDAMENTO", "Em andamento"
        CONCLUIDA = "CONCLUIDA", "Concluída"
        ATRASADA = "ATRASADA", "Atrasada"

    name = models.CharField("Nome da atividade", max_length=120)
    category = models.CharField("Categoria", max_length=10, choices=Category.choices)
    location = models.CharField("Frente / local", max_length=120, blank=True)
    responsible = models.CharField("Responsável", max_length=100, blank=True)
    start_date = models.DateField("Data de início")
    end_date = models.DateField("Data de término")
    planned_volume = models.DecimalField("Volume planejado (t)", max_digits=14, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    actual_volume = models.DecimalField("Volume realizado (t)", max_digits=14, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    status = models.CharField("Status", max_length=12, choices=Status.choices, default=Status.PLANEJADA)
    progress = models.PositiveSmallIntegerField("Conclusão (%)", default=0, validators=[MinValueValidator(0), MaxValueValidator(100)])
    notes = models.TextField("Observações", blank=True)
    is_active = models.BooleanField("Ativa", default=True, help_text="Atividades arquivadas saem do Gantt e dos indicadores, mas o histórico é preservado.")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = models.Manager()
    active = ActiveManager()

    class Meta:
        ordering = ["start_date", "name"]
        verbose_name = "Atividade"
        verbose_name_plural = "Atividades"

    def __str__(self):
        return self.name

    def clean(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "A data final não pode ser anterior à data inicial."})


class DailyUpdate(models.Model):
    class ReviewStatus(models.TextChoices):
        PENDING = "PENDING", "Aguardando validação"
        APPROVED = "APPROVED", "Validado pelo planejamento"
        RETURNED = "RETURNED", "Devolvido para ajuste"

    class DeviationCause(models.TextChoices):
        CHUVA = "CHUVA", "Chuva / clima"
        EQUIPAMENTO = "EQUIPAMENTO", "Quebra de equipamento"
        FRENTE = "FRENTE", "Falta de frente de lavra"
        OPERADOR = "OPERADOR", "Falta de operador"
        LIBERACAO = "LIBERACAO", "Aguardando liberação"
        OUTRO = "OUTRO", "Outro"

    activity = models.ForeignKey(Activity, on_delete=models.CASCADE, related_name="daily_updates", verbose_name="Atividade")
    update_date = models.DateField("Data do apontamento")
    actual_volume = models.DecimalField("Volume realizado no dia (t)", max_digits=14, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    progress = models.PositiveSmallIntegerField("Conclusão informada (%)", validators=[MinValueValidator(0), MaxValueValidator(100)])
    status = models.CharField("Status informado", max_length=12, choices=Activity.Status.choices)
    deviation_cause = models.CharField("Causa do desvio", max_length=12, choices=DeviationCause.choices, blank=True)
    occurrence = models.TextField("Ocorrências / justificativa", blank=True)
    review_status = models.CharField("Situação da validação", max_length=10, choices=ReviewStatus.choices, default=ReviewStatus.PENDING)
    review_note = models.TextField("Observação do planejamento", blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="operational_updates", verbose_name="Registrado por")
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reviewed_updates", null=True, blank=True, verbose_name="Validado por")
    created_at = models.DateTimeField("Registrado em", auto_now_add=True)
    reviewed_at = models.DateTimeField("Validado em", null=True, blank=True)

    class Meta:
        ordering = ["-update_date", "-created_at"]
        verbose_name = "Apontamento diário"
        verbose_name_plural = "Apontamentos diários"

    def __str__(self):
        return f"{self.activity} — {self.update_date:%d/%m/%Y}"

    def clean(self):
        if self.activity_id and self.update_date:
            if self.update_date < self.activity.start_date or self.update_date > self.activity.end_date:
                raise ValidationError({"update_date": "A data do apontamento deve estar dentro do período planejado da atividade."})


class ActivityReschedule(models.Model):
    """Auditoria imutável das mudanças no período planejado de uma atividade."""
    activity = models.ForeignKey(Activity, on_delete=models.CASCADE, related_name="reschedules", verbose_name="Atividade")
    old_start_date = models.DateField("Início anterior")
    old_end_date = models.DateField("Término anterior")
    new_start_date = models.DateField("Novo início")
    new_end_date = models.DateField("Novo término")
    reason = models.TextField("Justificativa")
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="activity_reschedules", verbose_name="Alterado por")
    changed_at = models.DateTimeField("Alterado em", auto_now_add=True)

    class Meta:
        ordering = ["-changed_at", "-id"]
        verbose_name = "Histórico de replanejamento"
        verbose_name_plural = "Históricos de replanejamento"

    def __str__(self):
        return f"{self.activity} — {self.changed_at:%d/%m/%Y %H:%M}"
