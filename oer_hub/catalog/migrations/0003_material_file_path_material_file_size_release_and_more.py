
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0002_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="material",
            name="file_path",
            field=models.CharField(
                blank=True, max_length=500, verbose_name="путь в Git-репозитории"
            ),
        ),
        migrations.AddField(
            model_name="material",
            name="file_size",
            field=models.PositiveBigIntegerField(
                default=0, verbose_name="размер файла (байт)"
            ),
        ),
        migrations.CreateModel(
            name="Release",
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
                    "tag_name",
                    models.CharField(max_length=100, verbose_name="тег версии"),
                ),
                (
                    "title",
                    models.CharField(max_length=255, verbose_name="название релиза"),
                ),
                (
                    "notes",
                    models.TextField(blank=True, verbose_name="описание изменений"),
                ),
                (
                    "archive_url",
                    models.URLField(blank=True, verbose_name="ссылка на архив"),
                ),
                (
                    "is_prerelease",
                    models.BooleanField(default=False, verbose_name="пререлиз"),
                ),
                (
                    "published_at",
                    models.DateTimeField(
                        blank=True, null=True, verbose_name="дата публикации"
                    ),
                ),
                (
                    "course",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="releases",
                        to="catalog.course",
                        verbose_name="курс",
                    ),
                ),
            ],
            options={
                "verbose_name": "релиз",
                "verbose_name_plural": "релизы",
                "ordering": ["-published_at", "-created_at"],
            },
        ),
        migrations.AddField(
            model_name="material",
            name="release",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="materials",
                to="catalog.release",
                verbose_name="релиз",
            ),
        ),
        migrations.AddConstraint(
            model_name="release",
            constraint=models.UniqueConstraint(
                fields=("course", "tag_name"), name="unique_course_release_tag"
            ),
        ),
    ]
