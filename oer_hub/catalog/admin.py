from django.contrib import admin

from catalog.models import Discipline, Material, MaterialVersion, Tag


@admin.register(Discipline)
class DisciplineAdmin(admin.ModelAdmin):
    list_display = ("name", "is_published", "git_repository_url")
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Material)
class MaterialAdmin(admin.ModelAdmin):
    list_display = ("title", "discipline", "semester", "folder", "created_by")
    list_filter = ("discipline", "semester")
    search_fields = ("title", "discipline__name", "file_path")
    filter_horizontal = ("tags",)


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ("name", "slug")
    search_fields = ("name",)


@admin.register(MaterialVersion)
class MaterialVersionAdmin(admin.ModelAdmin):
    list_display = ("material", "version", "created_by", "commit_sha", "created_at")
    search_fields = ("material__title", "version", "commit_sha")
