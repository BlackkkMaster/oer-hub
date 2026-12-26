import base64
import hashlib
import hmac
import json
import tempfile
from io import BytesIO
from unittest.mock import patch

from catalog.models import Discipline, Material, MaterialVersion
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from pypdf import PdfWriter

from gitea.services import (
    is_lfs_pointer,
    material_git_path,
    process_push_event,
    upload_material_to_gitea,
    uses_lfs,
    verify_webhook_signature,
)


class GiteaTests(TestCase):
    def setUp(self):
        mock = patch("gitea.services.get_gitea_client")
        client = mock.start().return_value
        self.addCleanup(mock.stop)
        pdf = BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        writer.write(pdf)
        data = pdf.getvalue()
        client.get_media_bytes.side_effect = lambda owner, repo, path, ref: (
            data if path.endswith(".pdf") else b"one"
        )
        pointer = (
            "version https://git-lfs.github.com/spec/v1\n"
            f"oid sha256:{hashlib.sha256(data).hexdigest()}\nsize {len(data)}\n"
        )
        client.get_file_info.return_value = {
            "content": base64.b64encode(pointer.encode()).decode()
        }
        self.discipline = Discipline.objects.create(name="Предмет", slug="subject")

    def test_paths_use_optional_semester(self):
        material = Material.objects.create(
            discipline=self.discipline,
            title="Лекция",
            slug="lecture",
            semester=2,
            folder="Лекции",
        )
        material.file.name = "lecture.pdf"
        self.assertEqual(material_git_path(material), "sem2/Лекции/lecture-lecture.pdf")
        material.semester = None
        self.assertEqual(
            material_git_path(material), "common/Лекции/lecture-lecture.pdf"
        )

    def test_revision_cannot_put_a_pdf_on_a_plain_git_path(self):
        item = Material(
            discipline=self.discipline, file="lecture.pdf", file_path="sem1/lecture.tex"
        )
        with self.assertRaisesMessage(ValueError, "Формат файла"):
            upload_material_to_gitea(item)

    def test_binary_uses_lfs_and_text_stays_diffable(self):
        self.assertTrue(uses_lfs("sem1/Лекции/lecture.pdf"))
        self.assertTrue(uses_lfs("common/archive.unknown"))
        self.assertFalse(uses_lfs("sem1/Лекции/source.tex"))
        self.assertFalse(uses_lfs(".gitattributes"))
        content = b"%PDF-1.7"
        pointer = (
            "version https://git-lfs.github.com/spec/v1\n"
            f"oid sha256:{hashlib.sha256(content).hexdigest()}\n"
            f"size {len(content)}\n"
        )
        self.assertTrue(
            is_lfs_pointer(
                {"content": base64.b64encode(pointer.encode()).decode()}, content
            )
        )
        self.assertFalse(
            is_lfs_pointer({"content": base64.b64encode(content).decode()}, content)
        )

    def test_root_attributes_are_not_imported_as_material(self):
        payload = {
            "repository": {"name": "subject"},
            "commits": [
                {
                    "id": "abc123",
                    "message": "LFS",
                    "added": [".gitattributes"],
                    "modified": [],
                }
            ],
        }
        self.assertEqual(process_push_event(payload), 0)
        self.assertFalse(Material.objects.exists())

    def test_lfs_migration_commit_does_not_create_new_version(self):
        payload = {
            "repository": {"name": "subject"},
            "commits": [
                {
                    "id": "abc123",
                    "message": "OER-LFS-MIGRATION: PDF",
                    "added": [],
                    "modified": ["sem1/Лекции/file.pdf"],
                }
            ],
        }
        self.assertEqual(process_push_event(payload), 0)
        self.assertFalse(Material.objects.exists())

    def test_push_creates_semester_material_and_commit_versions(self):
        teacher = get_user_model().objects.create_user(
            username="muhanov.s.a", email="muhanov@mirea.ru"
        )
        payload = {
            "repository": {"name": "subject"},
            "pusher": {"username": teacher.username},
            "commits": [
                {
                    "id": "abc123",
                    "message": "Первый файл",
                    "added": ["sem3/Лекции/intro.pdf"],
                    "modified": [],
                }
            ],
        }
        self.assertEqual(process_push_event(payload), 1)
        material = Material.objects.get(discipline=self.discipline)
        self.assertEqual(material.semester, 3)
        self.assertEqual(material.folder, "Лекции")
        self.assertEqual(material.created_by, teacher)
        self.assertEqual(material.latest_version.created_by, teacher)
        self.assertEqual(material.latest_version.commit_sha, "abc123")
        self.assertEqual(process_push_event(payload), 0)
        payload["commits"][0]["id"] = "def456"
        payload["commits"][0]["added"] = []
        payload["commits"][0]["modified"] = ["sem3/Лекции/intro.pdf"]
        self.assertEqual(process_push_event(payload), 1)
        self.assertEqual(material.versions.count(), 2)
        self.assertEqual(material.latest_version.version, "v1.0.1")
        self.assertEqual(material.latest_version.created_by, teacher)

    def test_webhook_signature(self):
        body = b'{"ok": true}'
        signature = hmac.new(b"secret", body, hashlib.sha256).hexdigest()
        self.assertTrue(verify_webhook_signature(body, signature, secret="secret"))
        self.assertFalse(verify_webhook_signature(body, "bad", secret="secret"))

    def test_web_upload_push_does_not_create_second_version(self):
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                material = Material.objects.create(
                    discipline=self.discipline,
                    title="Лекция",
                    file=SimpleUploadedFile("lecture.txt", b"one"),
                )
                version = MaterialVersion.objects.create(
                    material=material,
                    version="v1.0.0",
                    file=material.file,
                )
                material.file_path = "sem2/lecture.txt"
                material.save(update_fields=["file_path"])
                payload = {
                    "repository": {"name": "subject"},
                    "commits": [
                        {
                            "id": "abc123",
                            "message": "Материал: Лекция (v1.0.0)",
                            "added": [material.file_path],
                            "modified": [],
                        }
                    ],
                }
                self.assertEqual(process_push_event(payload), 0)
                self.assertEqual(material.versions.count(), 1)
                version.refresh_from_db()
                self.assertEqual(version.commit_sha, "abc123")
                payload["commits"][0]["id"] = "def456"
                self.assertEqual(process_push_event(payload), 0)
                self.assertEqual(material.versions.count(), 1)

    @patch("gitea.services.get_webhook_secret", return_value="test-secret")
    def test_webhook_accepts_push(self, secret):
        payload = {
            "repository": {"name": "subject"},
            "commits": [
                {
                    "id": "abc123",
                    "message": "Добавлено",
                    "added": ["common/guide.pdf"],
                    "modified": [],
                }
            ],
        }
        response = self.client.post(
            reverse("gitea:webhook"),
            data=json.dumps(payload),
            content_type="application/json",
            HTTP_X_GITEA_EVENT="push",
            HTTP_X_GITEA_SIGNATURE=hmac.new(
                b"test-secret", json.dumps(payload).encode(), hashlib.sha256
            ).hexdigest(),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Material.objects.count(), 1)
