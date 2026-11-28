from core.mixins import BootstrapFormMixin
from django import forms

from catalog.models import Course, Material, Release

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
    class Meta:
        model = Material
        fields = ("title", "description", "file", "release", "release_version")
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, course=None, **kwargs):
        super().__init__(*args, **kwargs)
        if course is not None:
            self.fields["release"].queryset = Release.objects.filter(course=course)

    def clean_file(self):
        uploaded = self.cleaned_data.get("file")
        if uploaded and uploaded.size > MAX_MATERIAL_FILE_SIZE:
            raise forms.ValidationError(
                "Размер файла превышает допустимый лимит 50 МБ."
            )
        return uploaded


class ReleaseForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Release
        fields = ("tag_name", "title", "notes", "is_prerelease")
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 4}),
        }
