from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import authenticate, get_user_model
from django.test import TestCase
from django.urls import reverse

from users.forms import SignupForm
from users.models import Role

User = get_user_model()


class TeacherAccountTests(TestCase):
    def test_only_mirea_address_can_register(self):
        data = {
            "last_name": "Муханов",
            "first_name": "Сергей",
            "middle_name": "Александрович",
            "email": "mukhanov@example.com",
            "password1": "StrongPass123!",
            "password2": "StrongPass123!",
        }
        form = SignupForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)
        data["email"] = "mukhanov.s.a@mirea.ru"
        self.assertTrue(SignupForm(data=data).is_valid())

    @patch("users.views.GiteaClient")
    def test_signup_creates_same_login_in_gitea(self, client_class):
        response = self.client.post(
            reverse("users:signup"),
            {
                "last_name": "Муханов",
                "first_name": "Сергей",
                "middle_name": "Александрович",
                "email": "mukhanov@mirea.ru",
                "password1": "StrongPass123!",
                "password2": "StrongPass123!",
            },
        )
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(email="mukhanov@mirea.ru")
        self.assertEqual(user.username, "muhanov.s.a")
        self.assertEqual(user.middle_name, "Александрович")
        self.assertEqual(user.profile.role, Role.TEACHER)
        self.assertFalse(user.has_usable_password())
        client_class.return_value.create_user.assert_called_once()

    @patch("users.backends.GiteaClient")
    def test_site_checks_password_in_gitea(self, client_class):
        user = User.objects.create_user(
            username="muhanov.s.a", email="mukhanov@mirea.ru"
        )
        user.set_unusable_password()
        user.save()
        user.profile.role = Role.TEACHER
        user.profile.save()
        client_class.return_value.authenticate_user.return_value = {
            "login": user.username
        }
        self.assertEqual(
            authenticate(username="mukhanov@mirea.ru", password="git-password"),
            user,
        )
        client_class.return_value.authenticate_user.assert_called_with(
            user.username, "git-password"
        )
        client_class.return_value.authenticate_user.return_value = None
        self.assertIsNone(authenticate(username="mukhanov@mirea.ru", password="wrong"))

    def test_students_cannot_register_or_edit(self):
        user = User.objects.create_user(
            username="student", email="student@example.com", password="pass12345"
        )
        self.assertEqual(user.profile.role, Role.STUDENT)
        self.assertIsNone(authenticate(username="student", password="pass12345"))
        self.client.force_login(user)
        response = self.client.get(reverse("users:profile"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Git логин")
        self.assertNotContains(response, "Кафедра</dt>")

    @patch.dict(
        "os.environ",
        {
            "GITEA_OAUTH_CLIENT_ID": "client-id",
            "GITEA_OAUTH_CLIENT_SECRET": "client-secret",
            "OER_HUB_PUBLIC_URL": "http://testserver",
        },
    )
    def test_oauth_redirect_and_callback_sign_in(self):
        user = User.objects.create_user(
            username="muhanov.s.a", email="mukhanov@mirea.ru"
        )
        user.profile.role = Role.TEACHER
        user.profile.save()
        response = self.client.get(reverse("users:login"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(urlparse(response.url).path, "/login/oauth/authorize")
        query = parse_qs(urlparse(response.url).query)
        self.assertEqual(query["scope"], ["read:user"])
        state = query["state"][0]
        with patch("users.views.GiteaClient") as client_class:
            client_class.return_value.exchange_oauth_code.return_value = {
                "access_token": "token"
            }
            client_class.return_value.get_oauth_user.return_value = {
                "login": user.username,
                "email": user.email,
            }
            callback = self.client.get(
                reverse("users:oauth_callback"), {"state": state, "code": "code"}
            )
        self.assertRedirects(callback, reverse("homepage:index"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    @patch.dict(
        "os.environ",
        {
            "GITEA_OAUTH_CLIENT_ID": "client-id",
            "GITEA_OAUTH_CLIENT_SECRET": "client-secret",
        },
    )
    def test_oauth_callback_rejects_wrong_state(self):
        self.client.get(reverse("users:login"))
        response = self.client.get(
            reverse("users:oauth_callback"),
            {"state": "wrong", "code": "code"},
        )
        self.assertEqual(response.status_code, 400)

    @patch.dict(
        "os.environ",
        {
            "GITEA_OAUTH_CLIENT_ID": "client-id",
            "GITEA_OAUTH_CLIENT_SECRET": "client-secret",
            "OER_HUB_PUBLIC_URL": "http://testserver",
        },
    )
    def test_second_login_does_not_invalidate_first_callback(self):
        user = User.objects.create_user(
            username="muhanov.s.a", email="mukhanov@mirea.ru"
        )
        user.profile.role = Role.TEACHER
        user.profile.save()
        first = self.client.get(reverse("users:login"))
        first_state = parse_qs(urlparse(first.url).query)["state"][0]
        self.client.get(reverse("users:login"))
        with patch("users.views.GiteaClient") as client_class:
            client_class.return_value.exchange_oauth_code.return_value = {
                "access_token": "token"
            }
            client_class.return_value.get_oauth_user.return_value = {
                "login": user.username,
                "email": user.email,
            }
            response = self.client.get(
                reverse("users:oauth_callback"),
                {"state": first_state, "code": "first-code"},
            )
        self.assertRedirects(response, reverse("homepage:index"))

    @patch("users.views.get_external_base_url", return_value="http://testserver:3000")
    def test_logout_clears_gitea_browser_cookie(self, _external_url):
        user = User.objects.create_user(
            username="muhanov.s.a", email="mukhanov@mirea.ru"
        )
        user.profile.role = Role.TEACHER
        user.profile.save()
        self.client.force_login(user)
        self.client.cookies["i_like_gitea"] = "git-session"
        self.client.cookies["_csrf"] = "git-csrf"
        response = self.client.post(reverse("users:logout"))
        self.assertRedirects(response, reverse("homepage:index"))
        self.assertIn("i_like_gitea", response.cookies)
        self.assertEqual(response.cookies["i_like_gitea"]["max-age"], 0)
        self.assertNotIn("_auth_user_id", self.client.session)

    @patch("users.views.get_external_base_url", return_value="http://gitea.example")
    def test_different_gitea_host_warns_about_active_session(self, _external_url):
        user = User.objects.create_user(
            username="muhanov.s.a", email="mukhanov@mirea.ru"
        )
        user.profile.role = Role.TEACHER
        user.profile.save()
        self.client.force_login(user)
        self.client.cookies["i_like_gitea"] = "git-session"
        self.client.cookies["_csrf"] = "git-csrf"
        response = self.client.post(reverse("users:logout"))
        self.assertEqual(response.status_code, 502)
        self.assertContains(response, "Git может оставаться доступным", status_code=502)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertNotIn("i_like_gitea", response.cookies)

    @patch.dict(
        "os.environ",
        {
            "OER_HUB_PUBLIC_URL": "http://localhost:8000",
            "GITEA_OAUTH_CLIENT_ID": "client",
            "GITEA_OAUTH_CLIENT_SECRET": "secret",
        },
    )
    def test_alias_login_sets_session_only_on_callback_host(self):
        response = self.client.get(
            "/users/login/?next=/catalog/", HTTP_HOST="127.0.0.1:8000"
        )
        self.assertEqual(
            response.url, "http://localhost:8000/users/login/?next=/catalog/"
        )
        self.assertFalse(response.cookies)
        start = self.client.get(
            "/users/login/?next=/catalog/", HTTP_HOST="localhost:8000"
        )
        params = parse_qs(urlparse(start.url).query)
        self.assertEqual(
            params["redirect_uri"], ["http://localhost:8000/users/login/callback/"]
        )
        state = params["state"][0]
        self.assertEqual(self.client.session["gitea_oauth_pending"][state], "/catalog/")
        self.assertIn("no-store", start["Cache-Control"])
        callback = reverse("users:oauth_callback")
        cancelled = self.client.get(
            callback,
            {"state": state, "error": "access_denied"},
            HTTP_HOST="localhost:8000",
        )
        self.assertEqual(cancelled.url, "/")
        replay = self.client.get(
            callback, {"state": state, "code": "code"}, HTTP_HOST="localhost:8000"
        )
        self.assertEqual(replay.status_code, 400)
