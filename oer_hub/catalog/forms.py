from pathlib import PurePosixPath

from core.mixins import BootstrapFormMixin
from django import forms
from gitea.services import revision_path_matches

from catalog.models import Discipline, Material, MaterialVersion, Tag, readable_slug
from catalog.validators import next_patch_version, normalize_semver, parse_semver

MAX_MATERIAL_FILE_SIZE = 50 * 1024 * 1024


class DisciplineForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Discipline
        fields = ("name", "slug", "description", "is_published")
        widgets = {
            "slug": forms.TextInput(attrs={"placeholder": "Заполнится из названия"}),
            "description": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["slug"].label = "Адрес страницы (slug)"
        self.fields["slug"].help_text = (
            "Часть ссылки на дисциплину после /catalog/. Заполнится автоматически "
            "из названия, но её можно изменить. После изменения старые ссылки "
            "перестанут работать."
            if self.instance.pk
            else "Часть ссылки на дисциплину после /catalog/. Заполнится "
            "автоматически из названия, но её можно изменить."
        )


class UploadForm(BootstrapFormMixin, forms.ModelForm):
    file = forms.FileField(
        label="Файл",
        widget=forms.FileInput(attrs={"data-max-bytes": MAX_MATERIAL_FILE_SIZE}),
        help_text="Один файл размером до 50 МБ.",
        error_messages={
            "required": "Выберите файл для загрузки.",
            "empty": "Файл пуст. Выберите другой файл.",
        },
    )

    def clean_file(self):
        uploaded = self.cleaned_data["file"]
        if (
            hasattr(self.files, "getlist")
            and len(self.files.getlist(self.add_prefix("file"))) > 1
        ):
            raise forms.ValidationError("Загрузите только один файл.")
        if uploaded.size > MAX_MATERIAL_FILE_SIZE:
            raise forms.ValidationError("Размер файла превышает 50 МБ.")
        return uploaded


class TaggedMaterialForm(BootstrapFormMixin, forms.ModelForm):
    tags_text = forms.CharField(
        label="Теги",
        required=False,
        help_text="До 10 тем через запятую, не более 50 символов в каждой.",
    )

    def clean_tags_text(self):
        names = [
            name.strip() for name in self.cleaned_data.get("tags_text", "").split(",")
        ]
        names = list(dict.fromkeys(name for name in names if name))
        if len(names) > 10 or any(len(name) > 50 for name in names):
            raise forms.ValidationError("Не более 10 тегов по 50 символов.")
        return names

    def save_tags(self):
        tags = []
        for name in self.cleaned_data["tags_text"]:
            slug = readable_slug(name)[:100]
            if slug:
                tag, _ = Tag.objects.get_or_create(slug=slug, defaults={"name": name})
                tags.append(tag)
        self.instance.tags.set(tags)


class MaterialMetadataForm(TaggedMaterialForm):
    class Meta:
        model = Material
        fields = ("title", "description", "tags_text", "license")
        labels = {"title": "Название материала", "description": "Описание"}
        widgets = {"description": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial["tags_text"] = ", ".join(
            self.instance.tags.values_list("name", flat=True)
        )


class MaterialForm(UploadForm, TaggedMaterialForm):
    semester = forms.IntegerField(
        label="Семестр",
        min_value=1,
        max_value=99,
        required=False,
        widget=forms.NumberInput(
            attrs={"min": 1, "max": 99, "step": 1, "list": "semester-options"}
        ),
        help_text="От 1 до 99. Без номера файл попадёт в «Общие материалы».",
    )
    changelog = forms.CharField(
        label="Описание первой версии",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )

    class Meta:
        model = Material
        fields = (
            "title",
            "slug",
            "semester",
            "folder",
            "description",
            "license",
            "file",
            "current_version",
        )
        widgets = {
            "slug": forms.TextInput(attrs={"placeholder": "Заполнится из названия"}),
            "folder": forms.TextInput(
                attrs={
                    "placeholder": "Выберите или введите новую папку",
                    "list": "folder-options",
                }
            ),
            "description": forms.Textarea(attrs={"rows": 3}),
        }
        labels = {
            "slug": "Адрес страницы (slug)",
            "title": "Название материала",
            "folder": "Папка",
            "current_version": "Первая версия",
            "description": "Описание",
        }
        help_texts = {
            "slug": (
                "Часть ссылки на материал. Заполнится автоматически из названия, "
                "но её можно изменить."
            ),
            "folder": "Для вложенных папок используйте «/», например «Лекции/Пределы».",
            "current_version": "Например, v1.0.0.",
        }

    def clean_current_version(self):
        return normalize_semver(self.cleaned_data["current_version"])

    @classmethod
    def initial_location(cls, params):
        """Only the destination may be prefilled by a link into an upload form."""
        semester = params.get("semester")
        try:
            return {
                "semester": cls.base_fields["semester"].clean(
                    None if semester == "common" else semester
                ),
                "folder": cls.normalize_folder(
                    cls.base_fields["folder"].clean(params.get("folder"))
                ),
            }
        except forms.ValidationError:
            return {}

    def clean_folder(self):
        return self.normalize_folder(self.cleaned_data["folder"])

    @staticmethod
    def normalize_folder(value):
        parts = [
            part.strip() for part in value.replace("\\", "/").split("/") if part.strip()
        ]
        if any(part in {".", ".."} for part in parts):
            raise forms.ValidationError("Укажите обычное название папки.")
        return "/".join(parts)


class MaterialVersionForm(UploadForm):
    class Meta:
        model = MaterialVersion
        fields = ("version", "file", "changelog")
        labels = {"version": "Номер версии", "changelog": "Что изменилось"}
        widgets = {"changelog": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, material=None, **kwargs):
        self.material = material
        super().__init__(*args, **kwargs)
        if material:
            self.fields["version"].initial = next_patch_version(
                material.current_version_label
            )

            suffix = PurePosixPath(material.file_path).suffix
            if suffix:
                self.fields["file"].help_text = f"Файл {suffix} размером до 50 МБ."
                self.fields["file"].widget.attrs["accept"] = suffix

    def clean_file(self):
        uploaded = super().clean_file()
        if self.material and not revision_path_matches(
            self.material.file_path, uploaded.name
        ):
            raise forms.ValidationError(
                "У новой версии должен быть тот же формат, что у файла в Git. "
                "Другой формат можно добавить как отдельный материал."
            )
        return uploaded

    def clean_version(self):
        version = normalize_semver(self.cleaned_data["version"])
        if self.material:
            if parse_semver(version) <= parse_semver(
                self.material.current_version_label
            ):
                raise forms.ValidationError("Версия должна быть выше текущей.")
        return version
