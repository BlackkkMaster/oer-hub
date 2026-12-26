import logging
from io import BytesIO
from urllib.parse import urlsplit

from core.mixins import AdminRequiredMixin, TeacherRequiredMixin, TitleMixin
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.db.models import Count, F, Prefetch, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.functional import cached_property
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

from catalog.forms import (
    DisciplineForm,
    MaterialForm,
    MaterialMetadataForm,
    MaterialVersionForm,
)
from catalog.models import CatalogEvent, Discipline, Material, MaterialVersion
from catalog.ordering import natural_key
from catalog.search import search_context
from catalog.text_extract import index_local_material

logger = logging.getLogger(__name__)


def record_event(request, material, action):
    CatalogEvent.objects.create(
        discipline=material.discipline,
        actor=request.user,
        action=action,
        title=material.title,
    )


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
                                material.title_sort,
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


def serve_version(material, version, inline=False, *, count_download=False):
    inline = inline and version.extension == "PDF"
    stream = open_version(version)
    response = FileResponse(
        stream,
        as_attachment=not inline,
        content_type="application/pdf" if inline else None,
        filename=getattr(stream, "name", version.file_path).rsplit("/", 1)[-1],
    )
    if count_download and not inline:
        Material.objects.filter(pk=material.pk).update(
            downloads_count=F("downloads_count") + 1
        )
    return response


def open_version(version):
    if version.file:
        try:
            return version.file.storage.open(version.file.name, "rb")
        except FileNotFoundError:
            pass
    material = version.material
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
            return BytesIO(content)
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
        disciplines = Discipline.objects.all()
        if not can_edit(self.request.user):
            disciplines = disciplines.filter(is_published=True)
        return disciplines.annotate(
            material_count=Count(
                "materials", filter=Q(materials__deleted_at__isnull=True)
            )
        ).order_by("name", "pk")


class SearchView(TitleMixin, TemplateView):
    template_name = "catalog/search.html"
    title = "Поиск материалов"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            search_context(self.request.GET, include_drafts=can_edit(self.request.user))
        )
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
            self.object.materials.defer("search_text", "search_terms").prefetch_related(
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
        for material in (
            Material.all_objects.filter(discipline=self.object)
            .defer("search_text", "search_terms")
            .prefetch_related("versions")
        ):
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

    def get_initial(self):
        initial = super().get_initial()
        if self.request.method == "GET" and self.request.GET:
            initial.update(self.form_class.initial_location(self.request.GET))
        return initial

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
            and Material.all_objects.filter(
                discipline=form.instance.discipline, slug=form.instance.slug
            ).exists()
        ):
            form.add_error("slug", "Такой идентификатор уже занят в дисциплине.")
            return self.form_invalid(form)
        response = super().form_valid(form)
        form.save_tags()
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
        except Exception:
            logger.exception("Git upload failed for version %s", version.pk)
            messages.warning(
                self.request, "Материал сохранён на сайте. Не удалось обновить Git."
            )
        return response


class MaterialMetadataView(
    LoginRequiredMixin, TeacherRequiredMixin, TitleMixin, UpdateView
):
    form_class = MaterialMetadataForm
    template_name = "catalog/material_edit.html"
    title = "Редактирование материала"
    slug_url_kwarg = "material_slug"

    def get_queryset(self):
        return Material.objects.filter(discipline__slug=self.kwargs["slug"])

    @transaction.atomic
    def form_valid(self, form):
        self.object = form.save(commit=False)
        self.object.save(
            update_fields=["title", "description", "license", "updated_at"]
        )
        form.save_tags()
        record_event(self.request, self.object, "Изменение карточки")
        messages.success(self.request, "Изменения сохранены.")
        return redirect(self.object)


class MaterialDetailView(TitleMixin, DetailView):
    model = Material
    template_name = "catalog/material_detail.html"
    context_object_name = "material"

    def get_object(self, queryset=None):
        discipline = visible_discipline(self.request, self.kwargs["slug"])
        return get_object_or_404(
            Material.objects.defer("search_text", "search_terms")
            .select_related("discipline", "created_by")
            .prefetch_related(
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

    def section_navigation(self):
        item = self.object
        siblings = (
            Material.objects.filter(
                discipline_id=item.discipline_id,
                semester=item.semester,
                folder=item.folder,
            )
            .order_by()
            .values("pk", "title", "slug", "title_sort")
        )
        # Use the same collation as the tree, independent of the database locale.
        rows = sorted(siblings, key=lambda row: (row["title_sort"], row["pk"]))
        for index, row in enumerate(rows):
            if row["pk"] == item.pk and len(rows) > 1:
                return {
                    "previous": rows[index - 1] if index else None,
                    "next": rows[index + 1] if index + 1 < len(rows) else None,
                    "position": index + 1,
                    "count": len(rows),
                }
        return None

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["discipline"] = self.object.discipline
        context["section"] = self.section_navigation()
        context["can_edit"] = can_edit(self.request.user)
        if self.request.method == "GET":
            Material.objects.filter(pk=self.object.pk).update(
                views_count=F("views_count") + 1
            )
            self.object.views_count += 1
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
            material,
            material.latest_version,
            inline=request.GET.get("download") != "1",
            count_download=request.method == "GET",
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
            count_download=request.method == "GET",
        )


class MaterialVersionCreateView(
    LoginRequiredMixin, TeacherRequiredMixin, TitleMixin, CreateView
):
    model = MaterialVersion
    form_class = MaterialVersionForm
    template_name = "catalog/material_version_form.html"
    title = "Новая версия"

    @cached_property
    def material(self):
        discipline = visible_discipline(self.request, self.kwargs["slug"])
        return get_object_or_404(
            Material.objects.select_related("discipline").prefetch_related("versions"),
            discipline=discipline,
            slug=self.kwargs["material_slug"],
        )

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["material"] = self.material
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["material"] = self.material
        context["discipline"] = context["material"].discipline
        return context

    def form_valid(self, form):
        material = self.material
        form.instance.material = material
        form.instance.created_by = self.request.user
        response = super().form_valid(form)
        material.current_version = self.object.version
        material.file = self.object.file
        material.file_size = self.object.file_size
        material.save(
            update_fields=["current_version", "file", "file_size", "updated_at"]
        )
        index_local_material(material)
        try:
            upload_material_to_gitea(material, self.object)
        except Exception:
            logger.exception("Git upload failed for version %s", self.object.pk)
            messages.warning(
                self.request, "Версия сохранена на сайте. Не удалось обновить Git."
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

    @transaction.atomic
    def form_valid(self, form):
        self.object.deleted_at = timezone.now()
        self.object.save(update_fields=["deleted_at"])
        record_event(self.request, self.object, "Перенос в корзину")
        messages.success(self.request, "Материал перемещён в корзину дисциплины.")
        return redirect(self.get_success_url())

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
