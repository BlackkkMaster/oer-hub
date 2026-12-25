import base64
import hashlib
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from users.models import Role

from catalog.models import Discipline, Material


class BatchTests(TestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.enterContext(override_settings(MEDIA_ROOT=media.name))
        self.root = Path(media.name)
        self.discipline = Discipline.objects.create(name="Матрицы")
        self.url = reverse("catalog:material_batch", args=[self.discipline.slug])
        self.teacher = get_user_model().objects.create_user("user", "u@example.org")
        self.teacher.profile.role = Role.TEACHER
        self.teacher.profile.save()
        self.client.force_login(self.teacher)

    def test_batch_is_restricted(self):
        self.assertContains(self.client.get(self.url), "Перетащите файлы")
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        student = get_user_model().objects.create_user("student", "s@example.org")
        self.client.force_login(student)
        self.assertEqual(self.client.post(self.url).status_code, 403)

    @patch("gitea.services.get_gitea_client")
    def test_multiple_files_titles_author_index_and_lfs(self, factory):
        data = b"PK-binary"
        pointer = (
            "version https://git-lfs.github.com/spec/v1\n"
            f"oid sha256:{hashlib.sha256(data).hexdigest()}\nsize {len(data)}\n"
        )
        client = factory.return_value
        client.get_file_info.return_value = {
            "content": base64.b64encode(pointer.encode())
        }
        client.upload_file.return_value = {"commit": {"sha": "abc"}}
        response = self.client.post(
            self.url,
            {
                "files": [
                    SimpleUploadedFile("a.txt", b"vectors"),
                    SimpleUploadedFile("b.zip", data),
                ],
                "titles": ["Формулы", "Архив"],
                "semester": 2,
                "folder": "Лекции / Примеры",
                "license": "by",
            },
        )
        self.assertRedirects(response, self.discipline.get_absolute_url())
        self.assertEqual(Material.objects.get(title="Формулы").search_text, "vectors")
        archive = Material.objects.get(title="Архив")
        self.assertEqual(archive.license, "by")
        self.assertTrue(archive.file_path.startswith("sem2/Лекции/Примеры/"))
        self.assertEqual(archive.latest_version.created_by, self.teacher)
        self.assertEqual(archive.latest_version.commit_sha, "abc")
        self.assertEqual(client.get_file_info.call_args.args[-1], archive.file_path)

    def test_invalid_batch_saves_nothing(self):
        response = self.client.post(
            self.url,
            {
                "files": [
                    SimpleUploadedFile("good.txt", b"data"),
                    SimpleUploadedFile("bad.txt", b""),
                ]
            },
        )
        self.assertContains(response, "bad.txt")
        self.assertFalse(Material.objects.exists())

    @patch("catalog.batch.upload_material_to_gitea", side_effect=RuntimeError("secret"))
    def test_git_error_does_not_duplicate_or_expose_internal_details(self, upload):
        with self.assertLogs("catalog.batch"):
            response = self.client.post(
                self.url,
                {"files": SimpleUploadedFile("a.txt", b"value")},
                HTTP_ACCEPT="application/json",
            )
        saved = response.json()["results"][0]
        self.assertIn("Git", saved["warning"])
        self.assertNotIn("secret", saved["warning"])
        self.assertEqual(saved["url"], Material.objects.get().get_absolute_url())

    @patch("catalog.batch.index_local_material", side_effect=OSError)
    def test_index_failure_removes_database_record_and_file(self, index):
        with self.assertLogs("catalog.batch"):
            response = self.client.post(
                self.url,
                {"files": SimpleUploadedFile("x.txt", b"text")},
                HTTP_ACCEPT="application/json",
            )
        self.assertTrue(response.json()["errors"])
        self.assertFalse(Material.objects.exists())
        self.assertFalse(list(self.root.rglob("*.txt")))
