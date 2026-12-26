import tempfile
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from catalog.forms import MAX_MATERIAL_FILE_SIZE, MaterialForm, MaterialVersionForm
from catalog.models import Discipline, Material


class UploadTests(TestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.enterContext(override_settings(MEDIA_ROOT=media.name))
        self.client.force_login(
            get_user_model().objects.create_superuser("admin", "admin@example.org")
        )
        discipline = Discipline.objects.create(name="Алгебра")
        self.material = Material.objects.create(
            discipline=discipline, title="Лекция", folder="Лекции"
        )
        self.create = reverse("catalog:material_upload", args=[discipline.slug])
        self.version = reverse(
            "catalog:material_version_create",
            args=[discipline.slug, self.material.slug],
        )

    def test_multiple_files_rejected_without_overwriting_current_file(self):
        for url in (self.create, self.version):
            with self.subTest(url=url):
                response = self.client.post(
                    url,
                    {
                        "title": "Векторы",
                        "version": "1.1",
                        "current_version": "1",
                        "file": [
                            SimpleUploadedFile("a.txt", b"first"),
                            SimpleUploadedFile("b.txt", b"second"),
                        ],
                    },
                )
                self.assertFormError(
                    response.context["form"], "file", "Загрузите только один файл."
                )
                self.assertContains(response, 'id="id_file_error"')
        self.assertEqual(Material.objects.count(), 1)
        self.assertFalse(self.material.versions.exists())

    def test_file_size_validation_on_both_forms(self):
        for form in (MaterialForm, MaterialVersionForm):
            file = SimpleUploadedFile("large.txt", b"data")
            file.size = MAX_MATERIAL_FILE_SIZE + 1
            self.assertEqual(
                form({}, {"file": file}).errors["file"],
                ["Размер файла превышает 50 МБ."],
            )

    def test_invalid_slug_preserves_folder_and_exposes_error(self):
        response = self.client.post(
            self.create,
            {
                "title": "Векторы",
                "slug": "bad slug",
                "folder": "Лекции",
                "current_version": "1",
                "file": SimpleUploadedFile("a.txt", b"first"),
            },
        )
        self.assertContains(response, 'id="id_slug_error"')
        self.assertContains(response, 'href="#id_slug"')
        self.assertContains(response, 'data-folder="Лекции"')
        self.assertContains(response, 'value="Лекции"')

    @patch("catalog.views.upload_material_to_gitea")
    def test_license_and_new_folder_saved(self, upload):
        response = self.client.post(
            self.create,
            {
                "title": "Векторы",
                "folder": "Лекции / Геометрия",
                "license": "by-sa",
                "current_version": "1",
                "file": SimpleUploadedFile("a.txt", b"first"),
            },
        )
        self.assertEqual(response.status_code, 302)
        material = Material.objects.get(title="Векторы")
        self.assertEqual(material.folder, "Лекции/Геометрия")
        self.assertEqual(material.license, "by-sa")
        self.assertIsNone(material.semester)

    @patch("catalog.views.upload_material_to_gitea")
    def test_repeated_lecture_name_keeps_both_semesters(self, upload):
        response = self.client.post(
            self.create,
            {
                "title": self.material.title,
                "semester": 2,
                "slug": "",
                "current_version": "1",
                "file": SimpleUploadedFile("second.txt", b"second"),
            },
        )
        second = Material.objects.get(semester=2)
        self.assertRedirects(response, second.get_absolute_url())
        self.assertNotEqual(second.slug, self.material.slug)
        self.assertEqual(self.client.get(second.file.url).status_code, 404)
        self.assertEqual(
            self.client.get(second.get_latest_download_url()).status_code, 200
        )

    @patch("catalog.views.upload_material_to_gitea")
    def test_revision_requires_the_git_extension_before_saving(self, upload):
        self.material.file_path = "common/notes.txt"
        self.material.save(update_fields=["file_path"])
        self.material.versions.create(
            version="v1.0.0", file_path=self.material.file_path
        )
        page = self.client.get(self.version)
        self.assertContains(page, 'accept=".txt"')
        self.assertContains(page, "Общие материалы")
        self.assertContains(page, "Лекции")
        self.assertContains(page, self.material.get_absolute_url() + "v/v1.0.0/")
        response = self.client.post(
            self.version,
            {"version": "1.0.1", "file": SimpleUploadedFile("new.pdf", b"%PDF-1.4")},
        )
        self.assertContains(response, "тот же формат")
        self.assertEqual(self.material.versions.count(), 1)
        upload.assert_not_called()
        response = self.client.post(
            self.version,
            {"version": "1.0.1", "file": SimpleUploadedFile("renamed.TXT", b"new")},
        )
        self.assertRedirects(response, self.material.get_absolute_url())
        self.material.refresh_from_db()
        self.assertEqual(self.material.current_version, "v1.0.1")
        self.assertEqual(self.material.file_path, "common/notes.txt")
        upload.assert_called_once()

    @patch(
        "catalog.views.upload_material_to_gitea",
        side_effect=RuntimeError("internal detail"),
    )
    def test_git_warning_keeps_file_and_hides_internal_errors(self, upload):
        with self.assertLogs("catalog.views", level="ERROR"):
            result = self.client.post(
                self.version,
                {"version": "1.0.1", "file": SimpleUploadedFile("new.txt", b"new")},
                follow=True,
            )
        self.assertContains(result, "Не удалось обновить Git")
        self.assertNotContains(result, "internal detail")
        self.assertEqual(self.material.latest_version.version, "v1.0.1")
