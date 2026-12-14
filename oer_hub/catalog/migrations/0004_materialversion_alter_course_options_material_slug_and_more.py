from pathlib import Path

import django.db.models.deletion
from django.db import migrations, models
from django.utils.text import slugify


def backfill_material_slugs(apps, schema_editor):
    Material = apps.get_model("catalog", "Material")
    seen_per_course = {}
    for material in Material.objects.order_by("id"):
        base = slugify(material.title, allow_unicode=False)
        if not base:
            base = slugify(Path(material.file_path).stem, allow_unicode=False)
        if not base:
            base = f"material-{material.id}"
        base = base[:100]
        used = seen_per_course.setdefault(material.course_id, set())
        candidate = base
        counter = 1
        while candidate in used:
            counter += 1
            candidate = f"{base}-{counter}"
        used.add(candidate)
        material.slug = candidate
        material.save(update_fields=["slug"])


def backfill_initial_versions(apps, schema_editor):
    Material = apps.get_model("catalog", "Material")
    MaterialVersion = apps.get_model("catalog", "MaterialVersion")
    for material in Material.objects.all():
        if not MaterialVersion.objects.filter(material=material).exists():
            MaterialVersion.objects.create(
                material=material,
                version=material.release_version or "v1.0.0",
                file=material.file,
                file_path=material.file_path,
                file_size=material.file_size,
                changelog="Начальная версия",
            )


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0003_material_file_path_material_file_size_release_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="MaterialVersion",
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
                ("version", models.CharField(max_length=50, verbose_name="версия")),
                (
                    "file",
                    models.FileField(
                        blank=True,
                        upload_to="materials/%Y/%m/",
                        verbose_name="файл версии",
                    ),
                ),
                (
                    "file_path",
                    models.CharField(
                        blank=True,
                        max_length=500,
                        verbose_name="путь в Git-репозитории",
                    ),
                ),
                (
                    "file_size",
                    models.PositiveBigIntegerField(
                        default=0, verbose_name="размер файла (байт)"
                    ),
                ),
                (
                    "changelog",
                    models.TextField(blank=True, verbose_name="описание изменений"),
                ),
                (
                    "commit_sha",
                    models.CharField(
                        blank=True, max_length=64, verbose_name="хэш коммита"
                    ),
                ),
            ],
            options={
                "verbose_name": "версия материала",
                "verbose_name_plural": "версии материалов",
                "ordering": ["-created_at", "-id"],
            },
        ),
        migrations.AlterModelOptions(
            name="course",
            options={
                "ordering": ["name"],
                "verbose_name": "курс",
                "verbose_name_plural": "курсы",
            },
        ),
        migrations.AddField(
            model_name="material",
            name="slug",
            field=models.SlugField(
                blank=True,
                max_length=120,
                verbose_name="постоянный идентификатор (slug)",
            ),
        ),
        migrations.AlterField(
            model_name="course",
            name="semester",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="courses",
                to="catalog.semester",
                verbose_name="семестр",
            ),
        ),
        migrations.AlterField(
            model_name="material",
            name="release_version",
            field=models.CharField(
                default="v1.0.0", max_length=50, verbose_name="текущая версия"
            ),
        ),
        migrations.RunPython(
            backfill_material_slugs, migrations.RunPython.noop
        ),
        migrations.AddConstraint(
            model_name="material",
            constraint=models.UniqueConstraint(
                fields=("course", "slug"), name="unique_course_material_slug"
            ),
        ),
        migrations.AddField(
            model_name="materialversion",
            name="material",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="versions",
                to="catalog.material",
                verbose_name="материал",
            ),
        ),
        migrations.RunPython(
            backfill_initial_versions, migrations.RunPython.noop
        ),
        migrations.AddConstraint(
            model_name="materialversion",
            constraint=models.UniqueConstraint(
                fields=("material", "version"), name="unique_material_version"
            ),
        ),
    ]
