from core.mixins import (
    CourseOwnerRequiredMixin,
    TeacherRequiredMixin,
    TitleMixin,
)
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.timezone import now
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    ListView,
    UpdateView,
)
from gitea.services import (
    get_gitea_client,
    get_org_name,
    sync_course_repository,
    upload_material_to_gitea,
)

from catalog.forms import CourseForm, MaterialForm, ReleaseForm
from catalog.models import Course, Material, Release, Semester


class CourseListView(TitleMixin, ListView):
    model = Course
    template_name = "catalog/course_list.html"
    context_object_name = "courses"
    title = "Каталог курсов"
    paginate_by = 12

    def get_queryset(self):
        queryset = (
            Course.objects.filter(is_published=True)
            .select_related("discipline", "semester", "teacher")
            .prefetch_related("materials", "releases")
        )
        semester_id = self.request.GET.get("semester")
        if semester_id and semester_id.isdigit():
            queryset = queryset.filter(semester_id=semester_id)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["semesters"] = Semester.objects.filter(is_active=True)
        context["selected_semester"] = self.request.GET.get("semester")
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
            .prefetch_related("materials__release", "releases")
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

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["course"] = self.get_course()
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["course"] = self.get_course()
        return context

    def get_success_url(self):
        return self.get_course().get_absolute_url()

    def form_valid(self, form):
        form.instance.course = self.get_course()
        response = super().form_valid(form)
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


class ReleaseCreateView(
    LoginRequiredMixin, CourseOwnerRequiredMixin, TitleMixin, CreateView
):
    model = Release
    form_class = ReleaseForm
    template_name = "catalog/release_form.html"
    title = "Выпуск релиза"

    def get_course(self):
        if not hasattr(self, "_course"):
            self._course = get_object_or_404(Course, slug=self.kwargs["slug"])
        return self._course

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["course"] = self.get_course()
        return context

    def get_success_url(self):
        return self.get_course().get_absolute_url()

    def form_valid(self, form):
        course = self.get_course()
        form.instance.course = course
        form.instance.published_at = now()
        if course.git_repository_url:
            form.instance.archive_url = (
                f"{course.git_repository_url.rstrip('/')}"
                f"/archive/{form.instance.tag_name}.zip"
            )
        response = super().form_valid(form)
        try:
            client = get_gitea_client()
            client.create_release(
                owner=get_org_name(),
                repo=course.slug,
                tag_name=self.object.tag_name,
                name=self.object.title,
                body=self.object.notes,
                prerelease=self.object.is_prerelease,
            )
            messages.success(self.request, "Релиз опубликован в курсе и в Gitea.")
        except Exception as exc:
            messages.warning(
                self.request,
                f"Релиз сохранен локально, но ошибка публикации в Gitea: {exc}",
            )
        return response
