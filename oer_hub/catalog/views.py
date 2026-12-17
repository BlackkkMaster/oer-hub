import re
from io import BytesIO
from urllib.parse import urlsplit

from core.mixins import AdminRequiredMixin, TeacherRequiredMixin, TitleMixin
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import connection
from django.db.models import Prefetch, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    ListView,
    TemplateView,
    UpdateView,
)
from gitea.client import GiteaAPIError
from gitea.services import (
    get_gitea_client,
    get_org_name,
    sync_discipline_repository,
    upload_material_to_gitea,
)

from catalog.forms import DisciplineForm, MaterialForm, MaterialVersionForm
from catalog.models import Discipline, Material, MaterialVersion, Tag, readable_slug
from catalog.search_terms import stems
from catalog.text_extract import index_local_material


def can_edit(user):
    if not user.is_authenticated:
        return False
    profile = getattr(user, "profile", None)
    return user.is_superuser or bool(
        profile and (profile.is_teacher or profile.is_admin)
    )


def visible_discipline(request, slug):
    discipline = get_object_or_404(Discipline, slug=slug)
    if not discipline.is_published and not can_edit(request.user):
        raise Http404("Дисциплина не найдена.")
    return discipline


def build_material_tree(materials):
    def natural_key(value):
        return tuple(
            (1, int(part)) if part.isdigit() else (0, part.casefold())
            for part in re.split(r"(\d+)", value)
        )

    groups = {}
    for material in materials:
        groups.setdefault(material.semester, {}).setdefault(
            material.folder or "", []
        ).append(material)
    result = []
    for number in sorted(groups, key=lambda value: (value is None, value or 0)):
        folders = groups[number]
        result.append(
            {
                "number": number,
                "folders": [
                    {
                        "name": name,
                        "materials": sorted(
                            folders[name],
                            key=lambda material: (
                                natural_key(material.title),
                                material.pk,
                            ),
                        ),
                    }
                    for name in sorted(folders, key=natural_key)
                ],
                "count": sum(len(items) for items in folders.values()),
            }
        )
    return result


def serve_version(material, version, inline=False):
    inline = inline and version.extension == "PDF"
    if version.file:
        try:
            version.file.open("rb")
            return FileResponse(
                version.file,
                as_attachment=not inline,
                content_type="application/pdf" if inline else None,
            )
        except FileNotFoundError:
            pass
    if (
        version.file_path
        and version.commit_sha
        and material.discipline.git_repository_url
    ):
        try:
            content = get_gitea_client().get_media_bytes(
                get_org_name(),
                material.discipline.slug,
                version.file_path,
                ref=version.commit_sha,
            )
            return FileResponse(
                BytesIO(content),
                content_type="application/pdf" if inline else None,
                as_attachment=not inline,
                filename=version.file_path.rsplit("/", 1)[-1],
            )
        except Exception:
            raise Http404("Файл этой версии недоступен.") from None
    raise Http404("Файл этой версии не найден.")


class DisciplineListView(TitleMixin, ListView):
    model = Discipline
    template_name = "catalog/discipline_list.html"
    context_object_name = "disciplines"
    title = "Дисциплины кафедры"
    paginate_by = 12

    def get_queryset(self):
        return (
            Discipline.objects.filter(is_published=True)
            .prefetch_related("materials")
            .order_by("name")
        )


class SearchView(TitleMixin, TemplateView):
    template_name = "catalog/search.html"
    title = "Поиск материалов"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        query = self.request.GET.get("q", "").strip()
        context["query"] = query
        context["disciplines"] = (
            Discipline.objects.filter(is_published=True).filter(
                Q(name__icontains=query) | Q(description__icontains=query)
            )
            if query
            else Discipline.objects.none()
        )
        materials = Material.objects.filter(discipline__is_published=True)
        if query and connection.vendor == "postgresql":
            from django.contrib.postgres.search import SearchQuery, SearchVector

            vector = SearchVector(
                "title", "description", "search_text", config="russian"
            )
            materials = materials.annotate(search=vector).filter(
                Q(search=SearchQuery(query, config="russian"))
                | Q(tags__name__icontains=query)
            )
        elif query:
            literal = (
                Q(title__icontains=query)
                | Q(description__icontains=query)
                | Q(search_text__icontains=query)
                | Q(tags__name__icontains=query)
            )
            query_stems = set(stems(query))
            if query_stems:
                stemmed = Q()
                for stem in query_stems:
                    stemmed &= Q(search_terms__contains=f" {stem} ")
                materials = materials.filter(literal | stemmed)
            else:
                materials = materials.filter(literal)
        else:
            materials = materials.none()
        context["materials"] = materials.select_related("discipline").distinct()
        return context


class DisciplineDetailView(TitleMixin, DetailView):
    model = Discipline
    template_name = "catalog/discipline_detail.html"
    context_object_name = "discipline"

    def get_object(self, queryset=None):
        return visible_discipline(self.request, self.kwargs["slug"])

    def get_title(self):
        return self.object.name

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        materials = list(
            self.object.materials.prefetch_related(
                Prefetch(
                    "versions",
                    queryset=MaterialVersion.objects.select_related("created_by"),
                )
            )
        )
        context["material_tree"] = build_material_tree(materials)
        context["material_count"] = len(materials)
        context["can_edit"] = can_edit(self.request.user)
        context["can_delete"] = self.request.user.is_authenticated and (
            self.request.user.is_superuser
            or getattr(getattr(self.request.user, "profile", None), "is_admin", False)
        )
        return context


class DisciplineCreateView(
    LoginRequiredMixin, TeacherRequiredMixin, TitleMixin, CreateView
):
    model = Discipline
    form_class = DisciplineForm
    template_name = "catalog/discipline_form.html"
    title = "Новая дисциплина"

    def form_valid(self, form):
        response = super().form_valid(form)
        try:
            sync_discipline_repository(self.object)
        except Exception as exc:
            messages.warning(
                self.request, f"Дисциплина создана, но Git недоступен: {exc}"
            )
        return response


class DisciplineUpdateView(
    LoginRequiredMixin, TeacherRequiredMixin, TitleMixin, UpdateView
):
    model = Discipline
    form_class = DisciplineForm
    template_name = "catalog/discipline_form.html"
    title = "Редактирование дисциплины"


class DisciplineDeleteView(
    LoginRequiredMixin, AdminRequiredMixin, TitleMixin, DeleteView
):
    model = Discipline
    slug_field = "slug"
    template_name = "catalog/discipline_confirm_delete.html"
    title = "Удаление дисциплины"

    def form_valid(self, form):
        files = {}
        for material in self.object.materials.prefetch_related("versions"):
            for file in [material.file] + [
                version.file for version in material.versions.all()
            ]:
                if file:
                    files[file.name] = file.storage
        if self.object.git_repository_url:
            path_parts = (
                urlsplit(self.object.git_repository_url).path.strip("/").split("/")
            )
            if len(path_parts) < 2 or path_parts[-2] != get_org_name():
                messages.error(
                    self.request,
                    "Не удалось определить связанный Git-репозиторий. "
                    "Дисциплина сохранена.",
                )
                return redirect(self.object.get_absolute_url())
            try:
                get_gitea_client().delete_repo(get_org_name(), path_parts[-1])
            except GiteaAPIError as exc:
                if exc.status_code != 404:
                    messages.error(
                        self.request,
                        "Не удалось удалить Git-репозиторий. Дисциплина сохранена.",
                    )
                    return redirect(self.object.get_absolute_url())
        response = super().form_valid(form)
        for name, storage in files.items():
            try:
                storage.delete(name)
            except OSError:
                messages.warning(
                    self.request,
                    "Дисциплина удалена, но некоторые локальные файлы требуют очистки.",
                )
                break
        return response

    def get_success_url(self):
        return reverse("catalog:discipline_list")


class MaterialCreateView(
    LoginRequiredMixin, TeacherRequiredMixin, TitleMixin, CreateView
):
    model = Material
    form_class = MaterialForm
    template_name = "catalog/material_form.html"
    title = "Новый материал"

    def get_discipline(self):
        return visible_discipline(self.request, self.kwargs["slug"])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        discipline = self.get_discipline()
        context["discipline"] = discipline
        context["semesters"] = sorted(
            set(
                discipline.materials.exclude(semester__isnull=True).values_list(
                    "semester", flat=True
                )
            )
        )
        context["existing_folders"] = sorted(
            set(
                discipline.materials.exclude(folder="").values_list("folder", flat=True)
            )
        )
        return context

    def form_valid(self, form):
        form.instance.discipline = self.get_discipline()
        form.instance.created_by = self.request.user
        if (
            form.instance.slug
            and Material.objects.filter(
                discipline=form.instance.discipline, slug=form.instance.slug
            ).exists()
        ):
            form.add_error("slug", "Такой идентификатор уже занят в дисциплине.")
            return self.form_invalid(form)
        response = super().form_valid(form)
        for name in form.cleaned_data["tags_text"]:
            slug = readable_slug(name)[:100]
            if slug:
                tag, _ = Tag.objects.get_or_create(slug=slug, defaults={"name": name})
                self.object.tags.add(tag)
        index_local_material(self.object)
        version = MaterialVersion.objects.create(
            material=self.object,
            version=self.object.current_version,
            file=self.object.file,
            file_size=self.object.file_size,
            changelog=form.cleaned_data.get("changelog", ""),
            created_by=self.request.user,
        )
        try:
            upload_material_to_gitea(self.object, version)
        except Exception as exc:
            messages.warning(
                self.request, f"Материал сохранён, но Git недоступен: {exc}"
            )
        return response


class MaterialDetailView(TitleMixin, DetailView):
    model = Material
    template_name = "catalog/material_detail.html"
    context_object_name = "material"

    def get_object(self, queryset=None):
        discipline = visible_discipline(self.request, self.kwargs["slug"])
        return get_object_or_404(
            Material.objects.select_related(
                "discipline", "created_by"
            ).prefetch_related(
                Prefetch(
                    "versions",
                    queryset=MaterialVersion.objects.select_related("created_by"),
                )
            ),
            discipline=discipline,
            slug=self.kwargs["material_slug"],
        )

    def get_title(self):
        return self.object.title

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["discipline"] = self.object.discipline
        context["can_edit"] = can_edit(self.request.user)
        context["latest_url"] = self.request.build_absolute_uri(
            self.object.get_latest_download_url()
        )
        context["is_pdf"] = self.object.extension == "PDF"
        versions = self.object.sorted_versions
        context["last_editor"] = versions[0].created_by if len(versions) > 1 else None
        return context


class MaterialLatestDownloadView(View):
    def get(self, request, slug, material_slug):
        discipline = visible_discipline(request, slug)
        material = get_object_or_404(
            Material, discipline=discipline, slug=material_slug
        )
        if not material.latest_version:
            raise Http404("Версия не найдена.")
        return serve_version(
            material, material.latest_version, inline=request.GET.get("download") != "1"
        )


class MaterialPreviewView(View):
    def get(self, request, slug, material_slug):
        discipline = visible_discipline(request, slug)
        material = get_object_or_404(
            Material, discipline=discipline, slug=material_slug
        )
        if not material.latest_version:
            raise Http404("Версия не найдена.")
        return serve_version(material, material.latest_version, inline=True)


class MaterialVersionDownloadView(View):
    def get(self, request, slug, material_slug, version):
        discipline = visible_discipline(request, slug)
        material = get_object_or_404(
            Material, discipline=discipline, slug=material_slug
        )
        return serve_version(
            material,
            get_object_or_404(MaterialVersion, material=material, version=version),
            inline=request.GET.get("download") != "1",
        )


class MaterialVersionCreateView(
    LoginRequiredMixin, TeacherRequiredMixin, TitleMixin, CreateView
):
    model = MaterialVersion
    form_class = MaterialVersionForm
    template_name = "catalog/material_version_form.html"
    title = "Новая версия"

    def get_material(self):
        discipline = visible_discipline(self.request, self.kwargs["slug"])
        return get_object_or_404(
            Material, discipline=discipline, slug=self.kwargs["material_slug"]
        )

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["material"] = self.get_material()
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["material"] = self.get_material()
        context["discipline"] = context["material"].discipline
        return context

    def form_valid(self, form):
        material = self.get_material()
        form.instance.material = material
        form.instance.created_by = self.request.user
        response = super().form_valid(form)
        material.current_version = self.object.version
        material.file = self.object.file
        material.file_size = self.object.file_size
        material.save(update_fields=["current_version", "file", "file_size"])
        index_local_material(material)
        try:
            upload_material_to_gitea(material, self.object)
        except Exception as exc:
            messages.warning(
                self.request, f"Версия сохранена, но Git недоступен: {exc}"
            )
        return response

    def get_success_url(self):
        return self.object.material.get_absolute_url()


class MaterialDeleteView(
    LoginRequiredMixin, TeacherRequiredMixin, TitleMixin, DeleteView
):
    model = Material
    template_name = "catalog/material_confirm_delete.html"
    title = "Удаление материала"

    def get_queryset(self):
        return Material.objects.filter(discipline__slug=self.kwargs["slug"])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["discipline"] = self.object.discipline
        return context

    def get_success_url(self):
        return reverse(
            "catalog:discipline_detail", kwargs={"slug": self.kwargs["slug"]}
        )
