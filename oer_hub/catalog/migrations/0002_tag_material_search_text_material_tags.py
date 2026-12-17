from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="Tag",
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
                ("name", models.CharField(max_length=255, verbose_name="название")),
                ("slug", models.SlugField(max_length=100, unique=True)),
            ],
            options={
                "verbose_name": "тег",
                "verbose_name_plural": "теги",
                "ordering": ["name"],
            },
        ),
        migrations.AddField(
            model_name="material",
            name="search_text",
            field=models.TextField(
                blank=True, editable=False, verbose_name="текст для поиска"
            ),
        ),
        migrations.AddField(
            model_name="material",
            name="tags",
            field=models.ManyToManyField(
                blank=True, related_name="materials", to="catalog.tag"
            ),
        ),
    ]
