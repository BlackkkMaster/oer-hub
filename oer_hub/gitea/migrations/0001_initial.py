
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="WebhookEvent",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "created_at",
                    models.DateTimeField(
                        auto_now_add=True, verbose_name="дата создания"
                    ),
                ),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="дата обновления"),
                ),
                (
                    "event_type",
                    models.CharField(max_length=50, verbose_name="тип события"),
                ),
                (
                    "repository",
                    models.CharField(
                        blank=True, max_length=255, verbose_name="репозиторий"
                    ),
                ),
                (
                    "delivery_id",
                    models.CharField(
                        blank=True,
                        max_length=100,
                        verbose_name="идентификатор доставки",
                    ),
                ),
                (
                    "payload",
                    models.JSONField(default=dict, verbose_name="данные события"),
                ),
                (
                    "processed",
                    models.BooleanField(default=False, verbose_name="обработано"),
                ),
                (
                    "error_message",
                    models.TextField(blank=True, verbose_name="ошибка обработки"),
                ),
            ],
            options={
                "verbose_name": "событие вебхука",
                "verbose_name_plural": "события вебхуков",
                "ordering": ["-created_at"],
            },
        ),
    ]
