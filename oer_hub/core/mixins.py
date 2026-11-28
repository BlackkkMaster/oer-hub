from django import forms
from django.contrib.auth.mixins import AccessMixin
from django.core.exceptions import PermissionDenied


class BootstrapFormMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs["class"] = "form-check-input"
            elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
                widget.attrs["class"] = "form-select"
            else:
                existing = widget.attrs.get("class", "")
                widget.attrs["class"] = f"{existing} form-control".strip()


class TitleMixin:
    title = ""

    def get_title(self):
        return self.title

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["title"] = self.get_title()
        return context


class RoleRequiredMixin(AccessMixin):
    allowed_roles = ()

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()

        profile = getattr(request.user, "profile", None)
        if not profile or profile.role not in self.allowed_roles:
            if not request.user.is_superuser:
                raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)


class TeacherRequiredMixin(RoleRequiredMixin):
    allowed_roles = ("teacher", "admin")


class AdminRequiredMixin(RoleRequiredMixin):
    allowed_roles = ("admin",)


class CourseOwnerRequiredMixin(AccessMixin):
    def get_course(self):
        if hasattr(self, "course") and self.course is not None:
            return self.course
        obj = self.get_object()
        return getattr(obj, "course", obj)

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()

        if request.user.is_superuser:
            return super().dispatch(request, *args, **kwargs)

        profile = getattr(request.user, "profile", None)
        if profile and profile.role == "admin":
            return super().dispatch(request, *args, **kwargs)

        course = self.get_course()
        if course.teacher_id != request.user.id:
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)
