from django.conf import settings
from django.contrib.auth.models import (
    AbstractUser,
)
from django.contrib.auth.models import (
    UserManager as BaseUserManager,
)
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver


class UserManager(BaseUserManager):
    def normalize_email(self, email):
        if not email or "@" not in email:
            return email
        email = super().normalize_email(email).lower()
        local_part, domain = email.split("@", 1)
        local_part = local_part.split("+")[0]
        if domain in ["google.com", "googlemail.com", "gmail.com"]:
            domain = "gmail.com"
            local_part = local_part.replace(".", "")
        elif domain in ["ya.ru", "yandex.ru"]:
            domain = "yandex.ru"
            local_part = local_part.replace(".", "-")
        return f"{local_part}@{domain}"

    def active(self):
        return self.get_queryset().filter(is_active=True)

    def by_mail(self, email):
        return self.active().get(email__iexact=email.strip())


class User(AbstractUser):
    email = models.EmailField(
        verbose_name="электронная почта",
        unique=True,
    )
    middle_name = models.CharField(
        verbose_name="отчество",
        max_length=150,
        blank=True,
    )

    objects = UserManager()

    class Meta:
        verbose_name = "пользователь"
        verbose_name_plural = "пользователи"

    def __str__(self):
        return self.username

    @property
    def can_access_admin(self):
        return (
            self.is_active
            and self.is_staff
            and (
                self.is_superuser
                or getattr(getattr(self, "profile", None), "is_admin", False)
            )
        )

    @property
    def display_name_short(self):
        if not self.last_name or not self.first_name:
            return self.username
        initials = [self.first_name[0].upper() + "."]
        if self.middle_name:
            initials.append(self.middle_name[0].upper() + ".")
        return f"{self.last_name} {' '.join(initials)}"


class Role(models.TextChoices):
    STUDENT = "student", "Студент"
    TEACHER = "teacher", "Преподаватель"
    ADMIN = "admin", "Администратор"


class Profile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
        verbose_name="пользователь",
    )
    role = models.CharField(
        verbose_name="роль",
        max_length=20,
        choices=Role.choices,
        default=Role.STUDENT,
    )
    bio = models.TextField(
        verbose_name="о себе",
        blank=True,
    )
    attempts_count = models.PositiveIntegerField(
        verbose_name="число попыток входа",
        default=0,
    )

    class Meta:
        verbose_name = "профиль"
        verbose_name_plural = "профили"

    def __str__(self):
        return f"{self.user.username} ({self.get_role_display()})"

    @property
    def is_student(self):
        return self.role == Role.STUDENT

    @property
    def is_teacher(self):
        return self.role == Role.TEACHER

    @property
    def is_admin(self):
        return self.role == Role.ADMIN or self.user.is_superuser


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_user_profile(sender, instance, created, **kwargs):
    if created:
        role = Role.ADMIN if instance.is_superuser else Role.STUDENT
        Profile.objects.create(user=instance, role=role)
