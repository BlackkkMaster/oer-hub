import os
import secrets
from urllib.parse import urlencode, urlsplit

from catalog.models import Discipline
from core.mixins import TitleMixin
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import LoginView
from django.http import HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.decorators.cache import never_cache
from django.views.generic import CreateView, TemplateView
from gitea.client import GiteaAPIError, GiteaClient
from gitea.services import get_external_base_url, grant_discipline_access

from users.forms import LoginForm, SignupForm
from users.models import User


def oauth_callback_url(request):
    public_url = os.getenv("OER_HUB_PUBLIC_URL", "").rstrip("/")
    path = reverse_lazy("users:oauth_callback")
    return f"{public_url}{path}" if public_url else request.build_absolute_uri(path)


def oauth_error(request, message):
    return render(request, "users/oauth_error.html", {"message": message}, status=400)


@method_decorator(never_cache, name="dispatch")
class UserLoginView(View):
    def get(self, request):
        # The session cookie must be set on the host that receives the callback.
        public_url = os.getenv("OER_HUB_PUBLIC_URL", "").rstrip("/")
        if (
            public_url
            and urlsplit(public_url).netloc.lower() != request.get_host().lower()
        ):
            return redirect(public_url + request.get_full_path())
        client_id = os.getenv("GITEA_OAUTH_CLIENT_ID", "")
        if not client_id or not os.getenv("GITEA_OAUTH_CLIENT_SECRET", ""):
            return HttpResponseBadRequest("Единый вход пока не настроен.")
        state = secrets.token_urlsafe(32)
        pending = request.session.get("gitea_oauth_pending", {})
        pending = dict(list(pending.items())[-7:])
        next_url = request.GET.get("next", "")
        pending[state] = (
            next_url
            if url_has_allowed_host_and_scheme(next_url, {request.get_host()})
            else ""
        )
        request.session["gitea_oauth_pending"] = pending
        query = urlencode(
            {
                "client_id": client_id,
                "redirect_uri": oauth_callback_url(request),
                "response_type": "code",
                "scope": "read:user",
                "state": state,
            }
        )
        return redirect(f"{get_external_base_url()}/login/oauth/authorize?{query}")


@method_decorator(never_cache, name="dispatch")
class OAuthCallbackView(View):
    def get(self, request):
        state = request.GET.get("state", "")
        code = request.GET.get("code", "")
        pending = request.session.get("gitea_oauth_pending", {})
        if not state or state not in pending:
            return oauth_error(
                request,
                "Не удалось подтвердить вход. Повторите попытку в том же браузере.",
            )
        next_url = pending.pop(state)
        request.session["gitea_oauth_pending"] = pending
        if not code:
            if request.GET.get("error") == "access_denied":
                messages.info(request, "Вход отменён.")
                return redirect("homepage:index")
            return oauth_error(request, "Gitea не вернула код входа.")
        try:
            client = GiteaClient()
            tokens = client.exchange_oauth_code(
                code,
                oauth_callback_url(request),
                os.getenv("GITEA_OAUTH_CLIENT_ID", ""),
                os.getenv("GITEA_OAUTH_CLIENT_SECRET", ""),
            )
            account = client.get_oauth_user(tokens["access_token"])
        except (GiteaAPIError, KeyError):
            return oauth_error(request, "Не удалось завершить вход через Gitea.")
        user = oauth_user(account)
        if not user:
            return oauth_error(request, "Эта учётная запись Gitea не связана с сайтом.")
        login(request, user, backend="users.backends.AuthBackend")
        request.session["gitea_login"] = account["login"]
        return redirect(next_url or "homepage:index")


def oauth_user(account):
    # The bootstrap account has a separate local password and email.
    linked_id = os.getenv("GITEA_OAUTH_ADMIN_ID", "").strip()
    username = account.get("login")
    if linked_id and str(account.get("id")) == linked_id:
        if (
            not linked_id.isdecimal()
            or not username
            or username != os.getenv("GITEA_ADMIN_USERNAME")
            or account.get("is_admin") is not True
        ):
            return None
        return User.objects.filter(
            username=os.getenv("DJANGO_SUPERUSER_USERNAME", "admin"),
            is_superuser=True,
            is_staff=True,
            is_active=True,
        ).first()

    user = User.objects.filter(
        username=username, is_active=True, is_superuser=False
    ).first()
    if (
        user
        and user.email.lower() == (account.get("email") or "").lower()
        and user.email.lower().endswith("@mirea.ru")
        and (user.profile.is_teacher or user.profile.is_admin)
    ):
        return user
    return None


class AdminLoginView(TitleMixin, LoginView):
    form_class = LoginForm
    template_name = "users/login.html"
    title = "Вход администратора"
    redirect_authenticated_user = True

    def form_valid(self, form):
        if not form.get_user().is_superuser:
            form.add_error(None, "Этот вход предназначен для администратора.")
            return self.form_invalid(form)
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["admin_login"] = True
        return context


class UserLogoutView(View):
    def post(self, request):
        needs_gitea_logout = request.user.is_authenticated and (
            not request.user.is_superuser or request.session.get("gitea_login")
        )
        session_cookie = os.getenv("GITEA_SESSION_COOKIE_NAME", "i_like_gitea")
        remember_cookie = os.getenv("GITEA_REMEMBER_COOKIE_NAME", "gitea_incredible")
        external_url = get_external_base_url()
        site_host = request.get_host().split(":", 1)[0].lower()
        gitea_host = (urlsplit(external_url).hostname or "").lower()
        logout(request)
        if needs_gitea_logout and site_host != gitea_host:
            return render(
                request,
                "users/logout_incomplete.html",
                {"gitea_url": external_url},
                status=502,
            )
        response = redirect("homepage:index")
        if needs_gitea_logout:
            for name in (session_cookie, remember_cookie, "_csrf"):
                response.delete_cookie(name, path="/")
        return response


class SignupView(TitleMixin, CreateView):
    form_class = SignupForm
    template_name = "users/signup.html"
    title = "Регистрация преподавателя"
    success_url = reverse_lazy("homepage:index")

    def form_valid(self, form):
        data = form.cleaned_data
        try:
            GiteaClient().create_user(
                username=form.generated_username,
                email=data["email"],
                password=data["password1"],
                full_name=" ".join(
                    (data["last_name"], data["first_name"], data["middle_name"])
                ),
            )
        except GiteaAPIError:
            form.add_error(None, "Не удалось создать учётную запись. Повторите позже.")
            return self.form_invalid(form)
        super().form_valid(form)
        for discipline in Discipline.objects.all():
            try:
                grant_discipline_access(discipline, self.object)
            except GiteaAPIError:
                messages.warning(
                    self.request,
                    "Учётная запись создана, но доступ к некоторым "
                    "Git-репозиториям пока не выдан.",
                )
                break
        return redirect("users:login")


class ProfileView(LoginRequiredMixin, TitleMixin, TemplateView):
    template_name = "users/profile.html"
    title = "Профиль преподавателя"
