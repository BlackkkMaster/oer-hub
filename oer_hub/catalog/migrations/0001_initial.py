import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Discipline",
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
                ("slug", models.SlugField(blank=True, max_length=100, unique=True)),
                ("description", models.TextField(blank=True, verbose_name="описание")),
                (
                    "is_published",
                    models.BooleanField(default=True, verbose_name="опубликована"),
                ),
                (
                    "git_repository_url",
                    models.URLField(
                        blank=True, verbose_name="ссылка на репозиторий Git"
                    ),
                ),
                (
                    "git_clone_url",
                    models.CharField(
                        blank=True, max_length=500, verbose_name="URL клонирования Git"
                    ),
                ),
            ],
            options={
                "verbose_name": "дисциплина",
                "verbose_name_plural": "дисциплины",
                "ordering": ["name"],
            },
        ),
        migrations.CreateModel(
            name="Material",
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
                    "title",
                    models.CharField(max_length=255, verbose_name="название материала"),
                ),
                (
                    "slug",
                    models.SlugField(
                        blank=True,
                        max_length=120,
                        verbose_name="постоянный идентификатор",
                    ),
                ),
                (
                    "semester",
                    models.PositiveSmallIntegerField(
                        blank=True, null=True, verbose_name="номер семестра"
                    ),
                ),
                (
                    "folder",
                    models.CharField(
                        blank=True, max_length=255, verbose_name="папка внутри семестра"
                    ),
                ),
                ("description", models.TextField(blank=True, verbose_name="описание")),
                (
                    "file",
                    models.FileField(
                        blank=True,
                        upload_to="materials/%Y/%m/",
                        verbose_name="файл материала",
                    ),
                ),
                (
                    "file_path",
                    models.CharField(
                        blank=True, max_length=500, verbose_name="путь в Git"
                    ),
                ),
                (
                    "file_size",
                    models.PositiveBigIntegerField(
                        default=0, verbose_name="размер файла"
                    ),
                ),
                (
                    "current_version",
                    models.CharField(
                        default="v1.0.0", max_length=50, verbose_name="текущая версия"
                    ),
                ),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="created_materials",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="автор загрузки",
                    ),
                ),
                (
                    "discipline",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="materials",
                        to="catalog.discipline",
                        verbose_name="дисциплина",
                    ),
                ),
            ],
            options={
                "verbose_name": "материал",
                "verbose_name_plural": "материалы",
                "ordering": ["semester", "folder", "title"],
            },
        ),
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
                        blank=True, max_length=500, verbose_name="путь в Git"
                    ),
                ),
                (
                    "file_size",
                    models.PositiveBigIntegerField(
                        default=0, verbose_name="размер файла"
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
                (
                    "material",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="versions",
                        to="catalog.material",
                    ),
                ),
            ],
            options={
                "verbose_name": "версия материала",
                "verbose_name_plural": "версии материалов",
                "ordering": ["-created_at", "-id"],
            },
        ),
        migrations.AddConstraint(
            model_name="material",
            constraint=models.UniqueConstraint(
                fields=("discipline", "slug"), name="unique_discipline_material_slug"
            ),
        ),
        migrations.AddConstraint(
            model_name="materialversion",
            constraint=models.UniqueConstraint(
                fields=("material", "version"), name="unique_material_version"
            ),
        ),
    ]
