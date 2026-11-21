from core.models import TimeStampedModel
from django.db import models


class WebhookEvent(TimeStampedModel):
    event_type = models.CharField(
        verbose_name="тип события",
        max_length=50,
    )
    repository = models.CharField(
        verbose_name="репозиторий",
        max_length=255,
        blank=True,
    )
    delivery_id = models.CharField(
        verbose_name="идентификатор доставки",
        max_length=100,
        blank=True,
    )
    payload = models.JSONField(
        verbose_name="данные события",
        default=dict,
    )
    processed = models.BooleanField(
        verbose_name="обработано",
        default=False,
    )
    error_message = models.TextField(
        verbose_name="ошибка обработки",
        blank=True,
    )

    class Meta:
        verbose_name = "событие вебхука"
        verbose_name_plural = "события вебхуков"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.event_type} — {self.repository}"
