from core.mixins import (
    CourseOwnerRequiredMixin,
    TeacherRequiredMixin,
    TitleMixin,
)
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import connection
from django.db.models import Q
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
from gitea.services import sync_course_repository, upload_material_to_gitea

from catalog.forms import CourseForm, MaterialForm, MaterialVersionForm
from catalog.models import (
    Course,
    Discipline,
    Material,
    MaterialVersion,
    Semester,
)


def _serve_material_file(material, version_obj=None):
    target_file = version_obj.file if version_obj and version_obj.file else None
    if not target_file and material.file:
        target_file = material.file
    if target_file:
        try:
            target_file.open("rb")
            filename = target_file.name.split("/")[-1]
            return FileResponse(target_file, as_attachment=True, filename=filename)
        except FileNotFoundError:
            pass

    file_path = (
        version_obj.file_path
        if version_obj and version_obj.file_path
        else material.file_path
    )
    if file_path and material.course.git_repository_url:
        base = material.course.git_repository_url.rstrip("/")
        return redirect(f"{base}/raw/branch/main/{file_path}")
    raise Http404("Файл материала не найден.")


class CourseListView(TitleMixin, ListView):
    model = Course
    template_name = "catalog/course_list.html"
    context_object_name = "courses"
    title = "Каталог курсов"
    paginate_by = 12

    SORT_OPTIONS = {
        "name": ("name",),
        "semester": ("semester__number", "name"),
        "newest": ("-created_at",),
    }

    def get_queryset(self):
        queryset = (
            Course.objects.filter(is_published=True)
            .select_related("discipline", "semester", "teacher")
            .prefetch_related("materials__versions")
        )
        semester_id = self.request.GET.get("semester")
        if semester_id and semester_id.isdigit():
            queryset = queryset.filter(semester_id=semester_id)

        discipline_id = self.request.GET.get("discipline")
        if discipline_id and discipline_id.isdigit():
            queryset = queryset.filter(discipline_id=discipline_id)

        sort_key = self.request.GET.get("sort", "name")
        ordering = self.SORT_OPTIONS.get(sort_key, ("name",))
        return queryset.order_by(*ordering)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["semesters"] = Semester.objects.filter(is_active=True)
        context["disciplines"] = Discipline.objects.all()
        context["selected_semester"] = self.request.GET.get("semester", "")
        context["selected_discipline"] = self.request.GET.get("discipline", "")
        context["selected_sort"] = self.request.GET.get("sort", "name")
        return context


class SearchView(TitleMixin, TemplateView):
    template_name = "catalog/search.html"
    title = "Поиск по каталогу"

    def _search_courses(self, query, semester_id, discipline_id):
        queryset = Course.objects.filter(is_published=True).select_related(
            "discipline", "semester", "teacher"
        )
        if semester_id and semester_id.isdigit():
            queryset = queryset.filter(semester_id=semester_id)
        if discipline_id and discipline_id.isdigit():
            queryset = queryset.filter(discipline_id=discipline_id)

        if not query:
            return queryset.none()

        if connection.vendor == "postgresql":
            from django.contrib.postgres.search import SearchQuery, SearchVector

            vector = SearchVector(
                "name",
                "description",
                "discipline__name",
                "discipline__code",
            )
            return queryset.annotate(search=vector).filter(search=SearchQuery(query))

        return queryset.filter(
            Q(name__icontains=query)
            | Q(description__icontains=query)
            | Q(discipline__name__icontains=query)
            | Q(discipline__code__icontains=query)
            | Q(teacher__username__icontains=query)
            | Q(teacher__last_name__icontains=query)
        ).distinct()

    def _search_materials(self, query, semester_id, discipline_id):
        queryset = (
            Material.objects.filter(course__is_published=True)
            .select_related("course", "course__semester", "course__discipline")
            .prefetch_related("versions")
        )
        if semester_id and semester_id.isdigit():
            queryset = queryset.filter(course__semester_id=semester_id)
        if discipline_id and discipline_id.isdigit():
            queryset = queryset.filter(course__discipline_id=discipline_id)

        if not query:
            return queryset.none()

        if connection.vendor == "postgresql":
            from django.contrib.postgres.search import SearchQuery, SearchVector

            vector = SearchVector(
                "title",
                "description",
                "file_path",
                "release_version",
            )
            return queryset.annotate(search=vector).filter(search=SearchQuery(query))

        return queryset.filter(
            Q(title__icontains=query)
            | Q(description__icontains=query)
            | Q(file_path__icontains=query)
            | Q(release_version__icontains=query)
            | Q(course__name__icontains=query)
        ).distinct()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        query = self.request.GET.get("q", "").strip()
        semester_id = self.request.GET.get("semester", "")
        discipline_id = self.request.GET.get("discipline", "")

        context["query"] = query
        context["semesters"] = Semester.objects.filter(is_active=True)
        context["disciplines"] = Discipline.objects.all()
        context["selected_semester"] = semester_id
        context["selected_discipline"] = discipline_id
        context["courses"] = self._search_courses(query, semester_id, discipline_id)
        context["materials"] = self._search_materials(query, semester_id, discipline_id)
        return context


class CourseDetailView(TitleMixin, DetailView):
    model = Course
    template_name = "catalog/course_detail.html"
    context_object_name = "course"
    slug_field = "slug"
    slug_url_kwarg = "slug"

    def get_title(self):
        return self.object.name

    def get_queryset(self):
        return (
            Course.objects.all()
            .select_related("discipline", "semester", "teacher")
            .prefetch_related("materials__versions")
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        profile = getattr(user, "profile", None) if user.is_authenticated else None
        context["can_edit"] = user.is_authenticated and (
            user.is_superuser
            or (profile and profile.is_admin)
            or self.object.teacher_id == user.id
        )
        return context


class CourseCreateView(
    LoginRequiredMixin, TeacherRequiredMixin, TitleMixin, CreateView
):
    model = Course
    form_class = CourseForm
    template_name = "catalog/course_form.html"
    title = "Создание курса"

    def get_success_url(self):
        return self.object.get_absolute_url()

    def form_valid(self, form):
        form.instance.teacher = self.request.user
        response = super().form_valid(form)
        try:
            sync_course_repository(self.object)
            messages.success(self.request, "Курс и репозиторий в Git успешно созданы!")
        except Exception as exc:
            messages.warning(
                self.request,
                f"Курс сохранен, но ошибка при создании Git-репозитория: {exc}",
            )
        return response


class CourseUpdateView(
    LoginRequiredMixin, CourseOwnerRequiredMixin, TitleMixin, UpdateView
):
    model = Course
    form_class = CourseForm
    template_name = "catalog/course_form.html"
    slug_field = "slug"
    slug_url_kwarg = "slug"

    def get_title(self):
        return f"Редактирование: {self.object.name}"

    def get_success_url(self):
        return self.object.get_absolute_url()

    def form_valid(self, form):
        messages.success(self.request, "Изменения курса сохранены.")
        return super().form_valid(form)


class MaterialCreateView(
    LoginRequiredMixin, CourseOwnerRequiredMixin, TitleMixin, CreateView
):
    model = Material
    form_class = MaterialForm
    template_name = "catalog/material_form.html"
    title = "Загрузка материала"

    def get_course(self):
        if not hasattr(self, "_course"):
            self._course = get_object_or_404(Course, slug=self.kwargs["slug"])
        return self._course

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["course"] = self.get_course()
        return context

    def get_success_url(self):
        return self.object.get_absolute_url()

    def form_valid(self, form):
        form.instance.course = self.get_course()
        response = super().form_valid(form)
        MaterialVersion.objects.get_or_create(
            material=self.object,
            version=self.object.release_version,
            defaults={
                "file": self.object.file,
                "file_path": self.object.file_path,
                "file_size": self.object.file_size,
                "changelog": form.cleaned_data.get("changelog") or "Начальная версия",
            },
        )
        if self.object.file:
            try:
                upload_material_to_gitea(self.object)
                messages.success(
                    self.request,
                    "Материал загружен и отправлен в Git-репозиторий.",
                )
            except Exception as exc:
                messages.warning(
                    self.request,
                    f"Материал сохранен, но не удалось отправить в Git: {exc}",
                )
        else:
            messages.success(self.request, "Материал добавлен в курс.")
        return response


class MaterialDetailView(TitleMixin, DetailView):
    model = Material
    template_name = "catalog/material_detail.html"
    context_object_name = "material"

    def get_object(self, queryset=None):
        return get_object_or_404(
            Material.objects.select_related(
                "course", "course__discipline", "course__semester"
            ).prefetch_related("versions"),
            course__slug=self.kwargs["slug"],
            slug=self.kwargs["material_slug"],
        )

    def get_title(self):
        return self.object.title

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        course = self.object.course
        user = self.request.user
        profile = getattr(user, "profile", None) if user.is_authenticated else None
        context["course"] = course
        context["can_edit"] = user.is_authenticated and (
            user.is_superuser
            or (profile and profile.is_admin)
            or course.teacher_id == user.id
        )
        context["latest_url"] = self.request.build_absolute_uri(
            self.object.get_latest_download_url()
        )
        return context


class MaterialLatestDownloadView(View):
    def get(self, request, slug, material_slug):
        material = get_object_or_404(
            Material.objects.select_related("course").prefetch_related("versions"),
            course__slug=slug,
            slug=material_slug,
        )
        return _serve_material_file(material, material.latest_version)


class MaterialVersionDownloadView(View):
    def get(self, request, slug, material_slug, version):
        material = get_object_or_404(
            Material.objects.select_related("course"),
            course__slug=slug,
            slug=material_slug,
        )
        version_obj = get_object_or_404(
            MaterialVersion, material=material, version=version
        )
        return _serve_material_file(material, version_obj)


class MaterialVersionCreateView(
    LoginRequiredMixin, CourseOwnerRequiredMixin, TitleMixin, CreateView
):
    model = MaterialVersion
    form_class = MaterialVersionForm
    template_name = "catalog/material_version_form.html"
    title = "Новая версия материала"

    def get_material(self):
        if not hasattr(self, "_material"):
            self._material = get_object_or_404(
                Material.objects.select_related("course"),
                course__slug=self.kwargs["slug"],
                slug=self.kwargs["material_slug"],
            )
        return self._material

    def get_course(self):
        return self.get_material().course

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["material"] = self.get_material()
        context["course"] = self.get_course()
        return context

    def get_success_url(self):
        return self.get_material().get_absolute_url()

    def form_valid(self, form):
        material = self.get_material()
        form.instance.material = material
        form.instance.file_path = material.file_path
        response = super().form_valid(form)

        material.release_version = self.object.version
        if self.object.file:
            material.file = self.object.file
            material.file_size = self.object.file_size
        material.save(update_fields=["release_version", "file", "file_size"])

        if self.object.file:
            try:
                upload_material_to_gitea(material)
                messages.success(
                    self.request,
                    f"Версия {self.object.version} загружена и отправлена в Git.",
                )
            except Exception as exc:
                messages.warning(
                    self.request,
                    f"Версия сохранена, но ошибка отправки в Git: {exc}",
                )
        else:
            messages.success(self.request, f"Добавлена версия {self.object.version}.")
        return response


class MaterialDeleteView(
    LoginRequiredMixin, CourseOwnerRequiredMixin, TitleMixin, DeleteView
):
    model = Material
    template_name = "catalog/material_confirm_delete.html"
    title = "Удаление материала"

    def get_course(self):
        return get_object_or_404(Course, slug=self.kwargs["slug"])

    def get_queryset(self):
        return Material.objects.filter(course__slug=self.kwargs["slug"])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["course"] = self.get_course()
        return context

    def get_success_url(self):
        messages.success(self.request, "Материал удален.")
        return reverse("catalog:course_detail", kwargs={"slug": self.kwargs["slug"]})
