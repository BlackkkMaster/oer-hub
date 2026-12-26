from pathlib import Path

from core.models import NamedModel, TimeStampedModel
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils.text import slugify

from catalog.ordering import natural_key
from catalog.validators import semver_sort_key

RUSSIAN_LATIN = str.maketrans(
    {
        "а": "a",
        "б": "b",
        "в": "v",
        "г": "g",
        "д": "d",
        "е": "e",
        "ё": "e",
        "ж": "zh",
        "з": "z",
        "и": "i",
        "й": "y",
        "к": "k",
        "л": "l",
        "м": "m",
        "н": "n",
        "о": "o",
        "п": "p",
        "р": "r",
        "с": "s",
        "т": "t",
        "у": "u",
        "ф": "f",
        "х": "h",
        "ц": "ts",
        "ч": "ch",
        "ш": "sh",
        "щ": "sch",
        "ъ": "",
        "ы": "y",
        "ь": "",
        "э": "e",
        "ю": "yu",
        "я": "ya",
    }
)


def readable_slug(value):
    return slugify(value.lower().translate(RUSSIAN_LATIN))


class Discipline(NamedModel):
    slug = models.SlugField(max_length=100, unique=True, blank=True)
    description = models.TextField("описание", blank=True)
    is_published = models.BooleanField("опубликована", default=True)
    git_repository_url = models.URLField("ссылка на репозиторий Git", blank=True)
    git_clone_url = models.CharField("URL клонирования Git", max_length=500, blank=True)

    class Meta:
        verbose_name = "дисциплина"
        verbose_name_plural = "дисциплины"
        ordering = ["name"]

    reserved_slugs = {"search", "create"}

    def clean(self):
        super().clean()
        if self.slug in self.reserved_slugs:
            raise ValidationError(
                {"slug": "Этот адрес занят системой. Выберите другой."}
            )

    def save(self, *args, **kwargs):
        if not self.slug:
            base = readable_slug(self.name)[:90] or "discipline"
            candidate = base
            number = 2
            while candidate in self.reserved_slugs or (
                Discipline.objects.exclude(pk=self.pk).filter(slug=candidate).exists()
            ):
                candidate = f"{base}-{number}"
                number += 1
            self.slug = candidate
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("catalog:discipline_detail", kwargs={"slug": self.slug})

    @property
    def archive_url(self):
        if self.git_repository_url:
            return f"{self.git_repository_url.rstrip('/')}/archive/main.zip"
        return ""


class Tag(NamedModel):
    slug = models.SlugField(max_length=100, unique=True)

    class Meta:
        verbose_name = "тег"
        verbose_name_plural = "теги"
        ordering = ["name"]


class ActiveMaterials(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class Material(TimeStampedModel):
    objects = ActiveMaterials()
    all_objects = models.Manager()
    deleted_at = models.DateTimeField(null=True, blank=True, editable=False)
    views_count = models.PositiveBigIntegerField(default=0, editable=False)
    downloads_count = models.PositiveBigIntegerField(default=0, editable=False)
    discipline = models.ForeignKey(
        Discipline,
        on_delete=models.CASCADE,
        related_name="materials",
        verbose_name="дисциплина",
    )
    title = models.CharField("название материала", max_length=255)
    title_sort = models.TextField(default="", editable=False)
    slug = models.SlugField("постоянный идентификатор", max_length=120, blank=True)
    semester = models.PositiveSmallIntegerField("номер семестра", null=True, blank=True)
    folder = models.CharField("папка внутри семестра", max_length=255, blank=True)
    description = models.TextField("описание", blank=True)
    license = models.CharField(
        "Лицензия",
        max_length=32,
        blank=True,
        choices=[
            ("", "Не указана"),
            ("by", "CC BY 4.0"),
            ("by-sa", "CC BY-SA 4.0"),
            ("by-nc", "CC BY-NC 4.0"),
            ("by-nc-sa", "CC BY-NC-SA 4.0"),
            ("by-nd", "CC BY-ND 4.0"),
            ("by-nc-nd", "CC BY-NC-ND 4.0"),
        ],
        help_text="Укажите лицензию, если её установил правообладатель.",
    )
    tags = models.ManyToManyField(Tag, related_name="materials", blank=True)
    search_text = models.TextField("текст для поиска", blank=True, editable=False)
    search_terms = models.TextField("словоформы для поиска", blank=True, editable=False)
    file = models.FileField("файл материала", upload_to="materials/%Y/%m/", blank=True)
    file_path = models.CharField("путь в Git", max_length=500, blank=True)
    file_size = models.PositiveBigIntegerField("размер файла", default=0)
    current_version = models.CharField(
        "текущая версия", max_length=50, default="v1.0.0"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_materials",
        verbose_name="автор загрузки",
    )

    class Meta:
        verbose_name = "материал"
        verbose_name_plural = "материалы"
        ordering = ["semester", "folder", "title"]
        constraints = [
            models.UniqueConstraint(
                fields=["discipline", "slug"], name="unique_discipline_material_slug"
            )
        ]

    reserved_slugs = {"upload"}

    def clean(self):
        super().clean()
        if self.slug in self.reserved_slugs:
            raise ValidationError(
                {"slug": "Этот адрес занят системой. Выберите другой."}
            )

    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            update_fields = kwargs["update_fields"] = set(update_fields)
        if update_fields is None or "title" in update_fields:
            self.title_sort = natural_key(self.title)
            if update_fields is not None:
                update_fields.add("title_sort")
        if (
            update_fields is None
            or {"title", "description", "search_text"} & update_fields
        ):
            from catalog.search_terms import indexed_terms

            self.search_terms = indexed_terms(
                self.title, self.description, self.search_text
            )
            if update_fields is not None:
                update_fields.add("search_terms")
        self.folder = "/".join(
            part.strip()
            for part in self.folder.replace("\\", "/").split("/")
            if part.strip()
        )
        if not self.slug:
            base = readable_slug(self.title)[:100] or "material"
            candidate = base
            number = 2
            while candidate in self.reserved_slugs or (
                Material.all_objects.filter(
                    discipline_id=self.discipline_id, slug=candidate
                )
                .exclude(pk=self.pk)
                .exists()
            ):
                candidate = f"{base}-{number}"
                number += 1
            self.slug = candidate
        if (update_fields is None or "file" in update_fields) and self.file:
            self.file_size = self.file.size
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse(
            "catalog:material_detail",
            kwargs={"slug": self.discipline.slug, "material_slug": self.slug},
        )

    def get_latest_download_url(self):
        return reverse(
            "catalog:material_latest",
            kwargs={"slug": self.discipline.slug, "material_slug": self.slug},
        )

    @property
    def sorted_versions(self):
        return sorted(self.versions.all(), key=semver_sort_key, reverse=True)

    @property
    def latest_version(self):
        versions = self.sorted_versions
        return versions[0] if versions else None

    @property
    def current_version_label(self):
        latest = self.latest_version
        return latest.version if latest else self.current_version

    @property
    def extension(self):
        latest = self.latest_version
        source = (
            (latest.file.name if latest.file else latest.file_path) if latest else ""
        )
        source = source or (self.file.name if self.file else self.file_path)
        return Path(source).suffix.lstrip(".").upper() if source else ""

    @property
    def file_size_display(self):
        latest = self.latest_version
        size = latest.file_size if latest and latest.file_size else self.file_size
        return format_file_size(size)

    def __str__(self):
        return self.title


class MaterialVersion(TimeStampedModel):
    material = models.ForeignKey(
        Material, on_delete=models.CASCADE, related_name="versions"
    )
    version = models.CharField("версия", max_length=50)
    file = models.FileField("файл версии", upload_to="materials/%Y/%m/", blank=True)
    file_path = models.CharField("путь в Git", max_length=500, blank=True)
    file_size = models.PositiveBigIntegerField("размер файла", default=0)
    changelog = models.TextField("описание изменений", blank=True)
    commit_sha = models.CharField("хэш коммита", max_length=64, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_material_versions",
        verbose_name="автор версии",
    )

    class Meta:
        verbose_name = "версия материала"
        verbose_name_plural = "версии материалов"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["material", "version"], name="unique_material_version"
            )
        ]

    def save(self, *args, **kwargs):
        if self.file and hasattr(self.file, "size"):
            self.file_size = self.file.size
        super().save(*args, **kwargs)

    @property
    def extension(self):
        source = self.file.name if self.file else self.file_path
        return Path(source).suffix.lstrip(".").upper() if source else ""

    @property
    def file_size_display(self):
        return format_file_size(self.file_size)

    @property
    def is_text(self):
        from gitea.services import TEXT_EXTENSIONS

        return self.extension.lower() in TEXT_EXTENSIONS

    def __str__(self):
        return f"{self.material.title} — {self.version}"


def format_file_size(size):
    if not size:
        return "—"
    if size < 1024:
        return f"{size} Б"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} КБ"
    return f"{size / (1024 * 1024):.1f} МБ"


class CatalogEvent(models.Model):
    discipline = models.ForeignKey(Discipline, on_delete=models.CASCADE)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL
    )
    created_at = models.DateTimeField(auto_now_add=True)
    action = models.CharField(max_length=100)
    title = models.CharField(max_length=255)

    class Meta:
        ordering = ["-created_at", "-pk"]
