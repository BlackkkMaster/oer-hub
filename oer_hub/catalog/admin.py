from django.contrib import admin

from catalog.models import (
    Course,
    Discipline,
    Material,
    MaterialVersion,
    Release,
    Semester,
)


@admin.register(Semester)
class SemesterAdmin(admin.ModelAdmin):
    list_display = ("number", "name", "is_active")
    list_editable = ("is_active",)


@admin.register(Discipline)
class DisciplineAdmin(admin.ModelAdmin):
    list_display = ("name", "code")
    search_fields = ("name", "code")


class ReleaseInline(admin.TabularInline):
    model = Release
    extra = 0


class MaterialInline(admin.TabularInline):
    model = Material
    extra = 1
    fields = ("title", "slug", "release_version", "file")


class MaterialVersionInline(admin.TabularInline):
    model = MaterialVersion
    extra = 0
    fields = ("version", "file", "file_path", "changelog", "commit_sha")


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "discipline",
        "semester",
        "teacher",
        "is_published",
        "git_repository_url",
    )
    list_filter = ("semester", "discipline", "is_published")
    search_fields = ("name", "description")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [MaterialInline, ReleaseInline]


@admin.register(Release)
class ReleaseAdmin(admin.ModelAdmin):
    list_display = (
        "tag_name",
        "title",
        "course",
        "is_prerelease",
        "published_at",
    )
    list_filter = ("is_prerelease", "course__semester")
    search_fields = ("tag_name", "title", "course__name")


@admin.register(Material)
class MaterialAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "slug",
        "course",
        "release_version",
        "file_size_display",
        "created_at",
    )
    list_filter = ("course__semester", "release_version")
    search_fields = ("title", "slug", "course__name", "file_path")
    inlines = [MaterialVersionInline]


@admin.register(MaterialVersion)
class MaterialVersionAdmin(admin.ModelAdmin):
    list_display = (
        "material",
        "version",
        "file_size_display",
        "commit_sha",
        "created_at",
    )
    search_fields = ("material__title", "version", "commit_sha")
