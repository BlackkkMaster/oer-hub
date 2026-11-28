from core.mixins import BootstrapFormMixin
from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from users.models import Profile, Role

User = get_user_model()

PUBLIC_ROLE_CHOICES = (
    (Role.STUDENT, Role.STUDENT.label),
    (Role.TEACHER, Role.TEACHER.label),
)


class LoginForm(BootstrapFormMixin, AuthenticationForm):
    pass


class SignupForm(BootstrapFormMixin, UserCreationForm):
    role = forms.ChoiceField(
        choices=PUBLIC_ROLE_CHOICES,
        label="Роль",
        initial=Role.STUDENT,
    )
    department = forms.CharField(
        max_length=255,
        required=False,
        label="Кафедра",
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")

    def clean_role(self):
        role = self.cleaned_data["role"]
        if role not in {Role.STUDENT, Role.TEACHER}:
            raise forms.ValidationError("Недопустимая роль для регистрации.")
        return role

    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            profile = getattr(user, "profile", None)
            if profile:
                profile.role = self.cleaned_data["role"]
                profile.department = self.cleaned_data["department"]
                profile.save()
        return user


class UserUpdateForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ("first_name", "last_name", "email")


class ProfileUpdateForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Profile
        fields = ("department", "bio", "git_username")
