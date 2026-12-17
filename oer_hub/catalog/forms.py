from core.mixins import BootstrapFormMixin
from django import forms

from catalog.models import Discipline, Material, MaterialVersion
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


class MaterialForm(BootstrapFormMixin, forms.ModelForm):
    tags_text = forms.CharField(
        label="Теги",
        required=False,
        help_text="Необязательно. Темы через запятую, например: пределы, практика.",
    )
    semester = forms.IntegerField(
        label="Семестр",
        min_value=1,
        max_value=99,
        required=False,
        widget=forms.NumberInput(
            attrs={"min": 1, "max": 99, "step": 1, "list": "semester-options"}
        ),
        help_text="Необязательно. Укажите только номер, например 1.",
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
            "file": forms.ClearableFileInput(attrs={"accept": "*/*"}),
        }
        help_texts = {
            "slug": (
                "Часть ссылки на материал. Заполнится автоматически из названия, "
                "но её можно изменить."
            ),
            "folder": "Выберите существующую папку или введите название новой.",
            "current_version": "Например, v1.0.0.",
        }

    def clean_current_version(self):
        return normalize_semver(self.cleaned_data["current_version"])

    def clean_folder(self):
        value = self.cleaned_data.get("folder", "").replace("\\", "/")
        parts = [part.strip() for part in value.split("/") if part.strip()]
        if any(part in {".", ".."} for part in parts):
            raise forms.ValidationError("Укажите обычное название папки.")
        return "/".join(parts)

    def clean_tags_text(self):
        names = [
            name.strip() for name in self.cleaned_data.get("tags_text", "").split(",")
        ]
        names = list(dict.fromkeys(name for name in names if name))
        if len(names) > 10 or any(len(name) > 50 for name in names):
            raise forms.ValidationError("Не более 10 тегов по 50 символов.")
        return names

    def clean_file(self):
        uploaded = self.cleaned_data.get("file")
        if not uploaded:
            raise forms.ValidationError("Выберите файл материала.")
        if uploaded.size > MAX_MATERIAL_FILE_SIZE:
            raise forms.ValidationError("Размер файла превышает 50 МБ.")
        return uploaded


class MaterialVersionForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = MaterialVersion
        fields = ("version", "file", "changelog")
        widgets = {"changelog": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, material=None, **kwargs):
        self.material = material
        super().__init__(*args, **kwargs)
        if material:
            self.fields["version"].initial = next_patch_version(
                material.current_version_label
            )

    def clean_version(self):
        version = normalize_semver(self.cleaned_data["version"])
        if self.material:
            if parse_semver(version) <= parse_semver(
                self.material.current_version_label
            ):
                raise forms.ValidationError("Версия должна быть выше текущей.")
        return version

    def clean_file(self):
        uploaded = self.cleaned_data.get("file")
        if not uploaded:
            raise forms.ValidationError("Выберите файл новой версии.")
        if uploaded.size > MAX_MATERIAL_FILE_SIZE:
            raise forms.ValidationError("Размер файла превышает 50 МБ.")
        return uploaded
