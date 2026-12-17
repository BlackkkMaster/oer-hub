from catalog.models import readable_slug
from core.mixins import BootstrapFormMixin
from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

User = get_user_model()


def teacher_username(last_name, first_name, middle_name):
    family = readable_slug(last_name)
    first = readable_slug(first_name)[:1]
    middle = readable_slug(middle_name)[:1]
    if not family or not first or not middle:
        raise forms.ValidationError("Укажите ФИО русскими или латинскими буквами.")
    base = f"{family}.{first}.{middle}"
    candidate = base
    number = 2
    while User.objects.filter(username=candidate).exists():
        candidate = f"{base}-{number}"
        number += 1
    return candidate


class LoginForm(BootstrapFormMixin, AuthenticationForm):
    username = forms.CharField(label="Почта @mirea.ru или логин")


class SignupForm(BootstrapFormMixin, UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("last_name", "first_name", "middle_name", "email")
        labels = {
            "last_name": "Фамилия",
            "first_name": "Имя",
            "middle_name": "Отчество",
            "email": "Почта МИРЭА",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in ("last_name", "first_name", "middle_name", "email"):
            self.fields[field].required = True
        self.fields["email"].help_text = "Только адрес в домене @mirea.ru."

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if email.count("@") != 1 or not email.endswith("@mirea.ru"):
            raise forms.ValidationError("Нужна почта в домене @mirea.ru.")
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Учётная запись с такой почтой уже есть.")
        return email

    def clean(self):
        cleaned = super().clean()
        if all(
            cleaned.get(field) for field in ("last_name", "first_name", "middle_name")
        ):
            self.generated_username = teacher_username(
                cleaned["last_name"], cleaned["first_name"], cleaned["middle_name"]
            )
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.username = self.generated_username
        user.set_unusable_password()
        if commit:
            user.save()
            user.profile.role = "teacher"
            user.profile.save(update_fields=["role"])
        return user
