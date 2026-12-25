from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.test import Client, TestCase
from django.urls import reverse

from users.models import Role, User
from users.views import oauth_user


@patch.dict(
    "os.environ",
    {
        "GITEA_OAUTH_ADMIN_ID": "42",
        "GITEA_ADMIN_USERNAME": "git_admin",
        "DJANGO_SUPERUSER_USERNAME": "local_admin",
        "GITEA_OAUTH_CLIENT_ID": "client",
        "GITEA_OAUTH_CLIENT_SECRET": "secret",
        "OER_HUB_PUBLIC_URL": "http://testserver",
        "GITEA_EXTERNAL_URL": "http://testserver:3000",
    },
)
class AdminAccessTests(TestCase):
    account = {
        "id": 42,
        "login": "git_admin",
        "is_admin": True,
        "email": "other@example.org",
    }

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            "local_admin", "admin@mirea.ru", "local-pass"
        )

    def test_hidden_for_guest_teacher_and_staff(self):
        client = Client(enforce_csrf_checks=True)
        teacher = User.objects.create_user(username="teacher", email="teacher@mirea.ru")
        teacher.profile.role = Role.TEACHER
        teacher.profile.save()
        for staff in (None, False, True):
            with self.subTest(staff=staff):
                if staff is not None:
                    teacher.is_staff = staff
                    teacher.save()
                    client.force_login(teacher)
                for path in (
                    "/admin",
                    "/admin/",
                    "/admin/login/",
                    "/admin/users/user/",
                    "/admin/logout/",
                ):
                    self.assertEqual(client.get(path).status_code, 404)
                self.assertEqual(client.post("/admin/login/").status_code, 404)
                self.assertNotContains(client.get("/"), "Админка")

    def test_local_login_without_oauth(self):
        with patch.dict("os.environ", {"GITEA_OAUTH_ADMIN_ID": ""}):
            response = self.client.post(
                reverse("users:admin_login"),
                {"username": self.admin.username, "password": "local-pass"},
            )
        self.assertRedirects(response, "/")
        self.assertContains(self.client.get("/"), "Админка")
        self.assertEqual(self.client.get("/admin/").status_code, 200)
        self.assertNotIn("i_like_gitea", self.client.post("/admin/logout/").cookies)

    def test_linked_admin_login_and_logout(self):
        start = self.client.get(reverse("users:login"))
        state = parse_qs(urlparse(start.url).query)["state"][0]
        with patch("users.views.GiteaClient") as factory:
            factory.return_value.exchange_oauth_code.return_value = {
                "access_token": "token"
            }
            factory.return_value.get_oauth_user.return_value = self.account
            response = self.client.get(
                reverse("users:oauth_callback"), {"state": state, "code": "code"}
            )
        self.assertRedirects(response, "/")
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.admin.pk)
        self.assertContains(self.client.get(reverse("users:profile")), "git_admin")
        self.assertEqual(self.client.get("/admin/").status_code, 200)
        response = self.client.post("/admin/logout/")
        self.assertEqual(response.cookies["i_like_gitea"]["max-age"], 0)
        self.assertEqual(self.client.get("/admin/").status_code, 404)

    def test_mismatch_and_unlinked_superuser_rejected(self):
        for change in ({"id": 43}, {"login": "other"}, {"is_admin": False}):
            self.assertIsNone(oauth_user(self.account | change))
        with patch.dict("os.environ", {"GITEA_OAUTH_ADMIN_ID": ""}):
            self.assertIsNone(oauth_user(self.account))
            self.assertIsNone(
                oauth_user({"login": self.admin.username, "email": self.admin.email})
            )
        self.admin.is_active = False
        self.admin.save()
        self.assertIsNone(oauth_user(self.account))
