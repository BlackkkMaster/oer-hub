from http import HTTPStatus

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from users.forms import SignupForm
from users.models import Role

User = get_user_model()


class UsersTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username="student1",
            email="student1@test.com",
            password="testpassword123",
        )

    def test_login_page_status_code(self):
        response = self.client.get(reverse("users:login"))
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertTemplateUsed(response, "users/login.html")

    def test_signup_page_status_code(self):
        response = self.client.get(reverse("users:signup"))
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertTemplateUsed(response, "users/signup.html")

    def test_profile_requires_login(self):
        response = self.client.get(reverse("users:profile"))
        self.assertEqual(response.status_code, HTTPStatus.FOUND)
        self.assertIn(reverse("users:login"), response.headers["Location"])

    def test_authenticated_user_can_access_profile(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("users:profile"))
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertTemplateUsed(response, "users/profile.html")
        self.assertContains(response, self.user.username)

    def test_signup_disallows_admin_role(self):
        form = SignupForm(
            data={
                "username": "baduser",
                "email": "bad@test.com",
                "role": Role.ADMIN,
                "department": "IT",
                "password1": "StrongPass123!",
                "password2": "StrongPass123!",
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("role", form.errors)

    def test_profile_role_properties(self):
        self.assertTrue(self.user.profile.is_student)
        self.assertFalse(self.user.profile.is_teacher)
        self.assertFalse(self.user.profile.is_admin)

        self.user.profile.role = Role.TEACHER
        self.user.profile.save()
        self.assertTrue(self.user.profile.is_teacher)
        self.assertFalse(self.user.profile.is_student)
