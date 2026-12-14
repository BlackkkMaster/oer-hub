from core.mixins import BootstrapFormMixin
from django import forms

from catalog.models import Course, Material, MaterialVersion

MAX_MATERIAL_FILE_SIZE = 50 * 1024 * 1024


class CourseForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Course
        fields = (
            "name",
            "slug",
            "discipline",
            "semester",
            "description",
            "is_published",
        )
        widgets = {
            "description": forms.Textarea(attrs={"rows": 5}),
        }


class MaterialForm(BootstrapFormMixin, forms.ModelForm):
    changelog = forms.CharField(
        label="Описание первой версии",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )

    class Meta:
        model = Material
        fields = ("title", "slug", "description", "file", "release_version")
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def clean_file(self):
        uploaded = self.cleaned_data.get("file")
        if uploaded and uploaded.size > MAX_MATERIAL_FILE_SIZE:
            raise forms.ValidationError(
                "Размер файла превышает допустимый лимит 50 МБ."
            )
        return uploaded


class MaterialVersionForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = MaterialVersion
        fields = ("version", "file", "changelog")
        widgets = {
            "changelog": forms.Textarea(attrs={"rows": 3}),
        }

    def clean_file(self):
        uploaded = self.cleaned_data.get("file")
        if uploaded and uploaded.size > MAX_MATERIAL_FILE_SIZE:
            raise forms.ValidationError(
                "Размер файла превышает допустимый лимит 50 МБ."
            )
        return uploaded
