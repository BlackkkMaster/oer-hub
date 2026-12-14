import hashlib
import hmac
import json
from http import HTTPStatus
from unittest.mock import patch

from catalog.models import Course, Discipline, Material, Release, Semester
from django.contrib.auth import get_user_model
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse

from gitea.client import GiteaClient
from gitea.models import WebhookEvent
from gitea.services import verify_webhook_signature

User = get_user_model()


class GiteaClientTests(SimpleTestCase):
    def test_client_init_and_urls(self):
        client = GiteaClient(
            base_url="http://git.local:3000",
            token="test-token",
        )
        self.assertEqual(client.base_url, "http://git.local:3000")
        self.assertEqual(client.api_url, "http://git.local:3000/api/v1")
        self.assertEqual(client.token, "test-token")
        headers = client._get_headers()
        self.assertIn("Authorization", headers)
        self.assertEqual(headers["Authorization"], "token test-token")

    @patch.object(GiteaClient, "_request", return_value={})
    def test_add_and_remove_collaborator(self, mock_request):
        client = GiteaClient(
            base_url="http://git.local:3000",
            token="test-token",
        )
        client.add_repo_collaborator(
            "department-oer", "python-101", "teacher1", permission="write"
        )
        mock_request.assert_called_with(
            "PUT",
            "/repos/department-oer/python-101/collaborators/teacher1",
            json={"permission": "write"},
        )
        client.remove_repo_collaborator("department-oer", "python-101", "teacher1")
        mock_request.assert_called_with(
            "DELETE",
            "/repos/department-oer/python-101/collaborators/teacher1",
        )

    @patch.object(GiteaClient, "_request", return_value={"id": 1})
    def test_update_user_repo_limit(self, mock_request):
        client = GiteaClient(
            base_url="http://git.local:3000",
            token="test-token",
        )
        client.update_user("student1", max_repo_creation=0)
        mock_request.assert_called_with(
            "PATCH",
            "/admin/users/student1",
            json={"max_repo_creation": 0},
        )

    def test_verify_webhook_signature(self):
        body = b'{"ok": true}'
        secret = "topsecret"
        sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        self.assertTrue(verify_webhook_signature(body, sig, secret=secret))
        self.assertFalse(verify_webhook_signature(body, "bad", secret=secret))
        self.assertTrue(verify_webhook_signature(body, "", secret=""))

    def test_get_archive_url(self):
        client = GiteaClient(base_url="http://git.local:3000")
        url = client.get_archive_url("department-oer", "python-101", "v1.0")
        self.assertEqual(
            url,
            "http://git.local:3000/department-oer/python-101/archive/v1.0.zip",
        )


class GiteaWebhookTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.teacher = User.objects.create_user(
            username="teacher_hook",
            email="teacher_hook@test.com",
            password="testpassword123",
        )
        self.semester = Semester.objects.create(name="Семестр 1", number=1)
        self.discipline = Discipline.objects.create(name="Алгоритмы", code="ALGO101")
        self.course = Course.objects.create(
            name="Алгоритмы и структуры данных",
            slug="algorithms-101",
            discipline=self.discipline,
            semester=self.semester,
            teacher=self.teacher,
            git_repository_url="http://localhost:3000/department-oer/algorithms-101",
        )

    @patch.dict("os.environ", {"GITEA_WEBHOOK_SECRET": "hooksecret"})
    def test_webhook_rejects_invalid_signature(self):
        payload = json.dumps({"repository": {"name": self.course.slug}})
        response = self.client.post(
            reverse("gitea:webhook"),
            data=payload,
            content_type="application/json",
            HTTP_X_GITEA_EVENT="push",
            HTTP_X_GITEA_SIGNATURE="invalid",
        )
        self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)

    @patch.dict("os.environ", {"GITEA_WEBHOOK_SECRET": "hooksecret"})
    def test_webhook_release_event_creates_release(self):
        payload = json.dumps(
            {
                "action": "published",
                "repository": {
                    "name": self.course.slug,
                    "full_name": f"department-oer/{self.course.slug}",
                },
                "release": {
                    "tag_name": "v1.0.0",
                    "name": "Первый релиз",
                    "body": "Добавлены лекции 1-3",
                    "prerelease": False,
                },
            }
        ).encode("utf-8")
        sig = hmac.new(b"hooksecret", payload, hashlib.sha256).hexdigest()

        response = self.client.post(
            reverse("gitea:webhook"),
            data=payload,
            content_type="application/json",
            HTTP_X_GITEA_EVENT="release",
            HTTP_X_GITEA_SIGNATURE=sig,
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertTrue(
            Release.objects.filter(course=self.course, tag_name="v1.0.0").exists()
        )
        self.assertTrue(WebhookEvent.objects.filter(processed=True).exists())

    @patch.dict("os.environ", {"GITEA_WEBHOOK_SECRET": ""})
    def test_webhook_push_event_creates_material(self):
        payload = json.dumps(
            {
                "ref": "refs/heads/main",
                "repository": {
                    "name": self.course.slug,
                    "full_name": f"department-oer/{self.course.slug}",
                },
                "commits": [
                    {
                        "message": "Add lecture 1",
                        "added": ["lectures/lecture_01.pdf"],
                    }
                ],
            }
        )
        response = self.client.post(
            reverse("gitea:webhook"),
            data=payload,
            content_type="application/json",
            HTTP_X_GITEA_EVENT="push",
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertTrue(
            Material.objects.filter(
                course=self.course, file_path="lectures/lecture_01.pdf"
            ).exists()
        )
        material = Material.objects.get(
            course=self.course, file_path="lectures/lecture_01.pdf"
        )
        self.assertEqual(material.versions.count(), 1)

        modify_payload = json.dumps(
            {
                "ref": "refs/heads/main",
                "repository": {
                    "name": self.course.slug,
                    "full_name": f"department-oer/{self.course.slug}",
                },
                "commits": [
                    {
                        "id": "abcdef1234567890",
                        "message": "Update lecture 1",
                        "modified": ["lectures/lecture_01.pdf"],
                    }
                ],
            }
        )
        resp = self.client.post(
            reverse("gitea:webhook"),
            data=modify_payload,
            content_type="application/json",
            HTTP_X_GITEA_EVENT="push",
        )
        self.assertEqual(resp.status_code, HTTPStatus.OK)
        self.assertEqual(material.versions.count(), 2)
