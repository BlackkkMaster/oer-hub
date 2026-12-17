from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from gitea.client import GiteaClient

User = get_user_model()


class AuthBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get(User.USERNAME_FIELD)
        if not username or not password:
            return None
        try:
            user = (
                User.objects.by_mail(username)
                if "@" in str(username)
                else User.objects.get(username=username)
            )
        except User.DoesNotExist:
            return None
        if not self.user_can_authenticate(user):
            return None
        if user.is_superuser:
            return user if user.check_password(password) else None
        if not user.email.lower().endswith("@mirea.ru"):
            return None
        profile = getattr(user, "profile", None)
        if not profile or not (profile.is_teacher or profile.is_admin):
            return None
        account = GiteaClient().authenticate_user(user.username, password)
        if account and account.get("login") == user.username:
            return user
        return None
