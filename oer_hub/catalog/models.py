from pathlib import Path

from core.models import NamedModel, TimeStampedModel
from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.text import slugify


class Semester(NamedModel):
    number = models.PositiveSmallIntegerField(
        verbose_name="номер семестра",
        unique=True,
    )
    is_active = models.BooleanField(
        verbose_name="активен",
        default=True,
    )

    class Meta:
        verbose_name = "семестр"
        verbose_name_plural = "семестры"
        ordering = ["number"]


class Discipline(NamedModel):
    code = models.CharField(
        verbose_name="код дисциплины",
        max_length=50,
        blank=True,
    )
    description = models.TextField(
        verbose_name="описание",
        blank=True,
    )

    class Meta:
        verbose_name = "дисциплина"
        verbose_name_plural = "дисциплины"
        ordering = ["name"]


class Course(NamedModel):
    slug = models.SlugField(
        verbose_name="идентификатор (slug)",
        max_length=100,
        unique=True,
    )
    discipline = models.ForeignKey(
        Discipline,
        on_delete=models.PROTECT,
        related_name="courses",
        verbose_name="дисциплина",
    )
    semester = models.ForeignKey(
        Semester,
        on_delete=models.SET_NULL,
        related_name="courses",
        verbose_name="семестр",
        null=True,
        blank=True,
    )
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="taught_courses",
        verbose_name="преподаватель",
    )
    description = models.TextField(
        verbose_name="описание курса",
        blank=True,
    )
    is_published = models.BooleanField(
        verbose_name="опубликован",
        default=True,
    )
    git_repository_url = models.URLField(
        verbose_name="ссылка на репозиторий Git",
        blank=True,
    )
    git_clone_url = models.CharField(
        verbose_name="URL клонирования Git",
        max_length=500,
        blank=True,
    )

    class Meta:
        verbose_name = "курс"
        verbose_name_plural = "курсы"
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name, allow_unicode=False)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("catalog:course_detail", kwargs={"slug": self.slug})

    @property
    def archive_url(self):
        if self.git_repository_url:
            return f"{self.git_repository_url.rstrip('/')}/archive/main.zip"
        return ""


class Release(TimeStampedModel):
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="releases",
        verbose_name="курс",
    )
    tag_name = models.CharField(
        verbose_name="тег версии",
        max_length=100,
    )
    title = models.CharField(
        verbose_name="название релиза",
        max_length=255,
    )
    notes = models.TextField(
        verbose_name="описание изменений",
        blank=True,
    )
    archive_url = models.URLField(
        verbose_name="ссылка на архив",
        blank=True,
    )
    is_prerelease = models.BooleanField(
        verbose_name="пререлиз",
        default=False,
    )
    published_at = models.DateTimeField(
        verbose_name="дата публикации",
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = "релиз"
        verbose_name_plural = "релизы"
        ordering = ["-published_at", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["course", "tag_name"],
                name="unique_course_release_tag",
            )
        ]

    def __str__(self):
        return f"{self.course.name} — {self.tag_name}"


class Material(TimeStampedModel):
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="materials",
        verbose_name="курс",
    )
    release = models.ForeignKey(
        Release,
        on_delete=models.SET_NULL,
        related_name="materials",
        verbose_name="релиз",
        null=True,
        blank=True,
    )
    title = models.CharField(
        verbose_name="название материала",
        max_length=255,
    )
    slug = models.SlugField(
        verbose_name="постоянный идентификатор (slug)",
        max_length=120,
        blank=True,
    )
    description = models.TextField(
        verbose_name="описание",
        blank=True,
    )
    file = models.FileField(
        verbose_name="файл материала",
        upload_to="materials/%Y/%m/",
        blank=True,
    )
    file_path = models.CharField(
        verbose_name="путь в Git-репозитории",
        max_length=500,
        blank=True,
    )
    file_size = models.PositiveBigIntegerField(
        verbose_name="размер файла (байт)",
        default=0,
    )
    release_version = models.CharField(
        verbose_name="текущая версия",
        max_length=50,
        default="v1.0.0",
    )

    class Meta:
        verbose_name = "материал"
        verbose_name_plural = "материалы"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["course", "slug"],
                name="unique_course_material_slug",
            )
        ]

    def _generate_unique_slug(self):
        base = slugify(self.title, allow_unicode=False)
        if not base:
            base = slugify(Path(self.file_path).stem, allow_unicode=False)
        if not base:
            base = "material"
        base = base[:100]
        candidate = base
        counter = 1
        qs = Material.objects.filter(course_id=self.course_id)
        if self.pk:
            qs = qs.exclude(pk=self.pk)
        while qs.filter(slug=candidate).exists():
            counter += 1
            candidate = f"{base}-{counter}"
        return candidate

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = self._generate_unique_slug()
        if self.file and hasattr(self.file, "size"):
            try:
                self.file_size = self.file.size
            except Exception:
                pass
        if self.release and not self.release_version:
            self.release_version = self.release.tag_name
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse(
            "catalog:material_detail",
            kwargs={"slug": self.course.slug, "material_slug": self.slug},
        )

    def get_latest_download_url(self):
        return reverse(
            "catalog:material_latest",
            kwargs={"slug": self.course.slug, "material_slug": self.slug},
        )

    @property
    def latest_version(self):
        return self.versions.first()

    @property
    def current_version_label(self):
        latest = self.latest_version
        return latest.version if latest else self.release_version

    @property
    def extension(self):
        latest = self.latest_version
        if latest and latest.extension:
            return latest.extension
        source = self.file.name if self.file else self.file_path
        if not source:
            return ""
        return Path(source).suffix.lstrip(".").upper()

    @property
    def file_size_display(self):
        latest = self.latest_version
        size = latest.file_size if latest and latest.file_size > 0 else self.file_size
        if size <= 0:
            return "—"
        if size < 1024:
            return f"{size} Б"
        if size < 1024 * 1024:
            return f"{size / 1024:.1f} КБ"
        return f"{size / (1024 * 1024):.1f} МБ"

    def __str__(self):
        return f"{self.title} ({self.current_version_label})"


class MaterialVersion(TimeStampedModel):
    material = models.ForeignKey(
        Material,
        on_delete=models.CASCADE,
        related_name="versions",
        verbose_name="материал",
    )
    version = models.CharField(
        verbose_name="версия",
        max_length=50,
    )
    file = models.FileField(
        verbose_name="файл версии",
        upload_to="materials/%Y/%m/",
        blank=True,
    )
    file_path = models.CharField(
        verbose_name="путь в Git-репозитории",
        max_length=500,
        blank=True,
    )
    file_size = models.PositiveBigIntegerField(
        verbose_name="размер файла (байт)",
        default=0,
    )
    changelog = models.TextField(
        verbose_name="описание изменений",
        blank=True,
    )
    commit_sha = models.CharField(
        verbose_name="хэш коммита",
        max_length=64,
        blank=True,
    )

    class Meta:
        verbose_name = "версия материала"
        verbose_name_plural = "версии материалов"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["material", "version"],
                name="unique_material_version",
            )
        ]

    def save(self, *args, **kwargs):
        if self.file and hasattr(self.file, "size"):
            try:
                self.file_size = self.file.size
            except Exception:
                pass
        super().save(*args, **kwargs)

    @property
    def extension(self):
        source = self.file.name if self.file else self.file_path
        if not source:
            return ""
        return Path(source).suffix.lstrip(".").upper()

    @property
    def file_size_display(self):
        size = self.file_size
        if size <= 0:
            return "—"
        if size < 1024:
            return f"{size} Б"
        if size < 1024 * 1024:
            return f"{size / 1024:.1f} КБ"
        return f"{size / (1024 * 1024):.1f} МБ"

    def __str__(self):
        return f"{self.material.title} — {self.version}"
