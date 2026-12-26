import tempfile
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from pypdf import PdfWriter

from catalog.models import Discipline, Material, MaterialVersion


class MaterialToolsTests(TestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.enterContext(override_settings(MEDIA_ROOT=media.name))
        self.actor = get_user_model().objects.create_superuser(
            "teacher", "teacher@example.org"
        )
        self.subject = Discipline.objects.create(name="Алгебра")
        self.item = Material.objects.create(
            discipline=self.subject,
            title="Уравнения",
            semester=1,
            folder="Лекции",
            current_version="v2.0.0",
        )
        for number, data in [(1, b"old <script>"), (2, b"new")]:
            MaterialVersion.objects.create(
                material=self.item,
                version=f"v{number}.0.0",
                file=ContentFile(data, name="lecture.txt"),
            )
        self.subject_url = self.subject.get_absolute_url()
        self.url = self.item.get_absolute_url()

    def test_trash_hides_every_public_entry_and_reserves_slug(self):
        self.client.force_login(self.actor)
        trash = self.subject_url + "trash/"
        self.client.post(
            reverse("catalog:material_delete", args=[self.subject.slug, self.item.pk])
        )
        self.assertContains(self.client.get(trash), self.item.title)
        self.assertContains(
            self.client.get(self.subject_url + "activity/"), "Перенос в корзину"
        )
        self.client.logout()
        for suffix in ["", "latest/", "qr/", "v/v1.0.0/", "compare/v1.0.0/"]:
            self.assertEqual(self.client.get(self.url + suffix).status_code, 404)
        for url in ["/", self.subject_url, "/catalog/search/?q=Уравнения"]:
            self.assertNotContains(self.client.get(url), self.url)
        self.assertNotContains(self.client.get("/catalog/"), "Материалов: 1")
        self.assertEqual(
            self.client.get(self.subject_url + "archive/?semester=1").status_code, 404
        )
        self.client.post(trash, {"material": self.item.pk})
        self.assertFalse(Material.objects.exists())
        copy = Material.objects.create(discipline=self.subject, title=self.item.title)
        self.assertNotEqual(copy.slug, self.item.slug)
        self.client.force_login(self.actor)
        self.assertRedirects(
            self.client.post(trash, {"material": self.item.pk}), self.url
        )
        self.assertEqual(self.item.versions.count(), 2)

    @patch("catalog.tools.upload_material_to_gitea")
    def test_restore_keeps_both_old_versions_and_reindexes(self, upload):
        restore = self.url + "restore/v1.0.0/"
        payload = {"current": "v2.0.0"}
        self.client.post(restore, payload)
        self.assertEqual(self.item.versions.count(), 2)
        self.client.force_login(self.actor)
        self.assertRedirects(self.client.post(restore, payload), self.url)
        self.client.post(restore, payload)
        upload.assert_called_once()
        self.item.refresh_from_db()
        self.assertEqual(self.item.latest_version.created_by, self.actor)
        self.assertEqual(self.item.current_version, "v2.0.1")
        self.assertIn("old", self.item.search_text)
        for suffix, data in [
            ("latest/", b"old <script>"),
            ("v/v2.0.0/", b"new"),
            ("v/v1.0.0/", b"old <script>"),
        ]:
            self.assertEqual(
                b"".join(self.client.get(self.url + suffix).streaming_content), data
            )

    def test_compare_archive_and_qr(self):
        response = self.client.get(self.url + "compare/v1.0.0/")
        self.assertContains(response, "-old &lt;script&gt;")
        self.assertContains(response, "+new")
        response = self.client.get(self.url + "qr/")
        self.assertTrue(b"".join(response.streaming_content).startswith(b"\x89PNG"))
        Material.objects.create(discipline=self.subject, title="Вне папки", semester=1)
        archive = self.client.get(
            self.subject_url + "archive/", {"semester": "1", "folder": "Лекции"}
        )
        with ZipFile(BytesIO(b"".join(archive.streaming_content))) as result:
            self.assertEqual(len(result.namelist()), 1)
            self.assertEqual(result.read(result.namelist()[0]), b"new")
        self.client.get(self.url)
        self.client.head(self.url + "latest/")
        self.item.refresh_from_db()
        self.assertEqual((self.item.views_count, self.item.downloads_count), (1, 1))
        self.subject.is_published = False
        self.subject.save()
        for url in [
            self.url + "qr/",
            self.url + "compare/v1.0.0/",
            self.subject_url + "archive/?semester=1",
        ]:
            self.assertEqual(self.client.get(url).status_code, 404)

    @patch("catalog.management.commands.ocr_scans.which", return_value="installed")
    @patch(
        "catalog.management.commands.ocr_scans.recognize_page", return_value="Матрицы"
    )
    def test_ocr_only_once(self, recognize, which):
        pdf = PdfWriter()
        pdf.add_blank_page(width=200, height=200)
        data = BytesIO()
        pdf.write(data)
        MaterialVersion.objects.create(
            material=self.item,
            version="v3.0.0",
            file=ContentFile(data.getvalue(), name="scan.pdf"),
        )
        for _ in range(2):
            call_command("ocr_scans", material=self.item.pk)
        recognize.assert_called_once()
        self.assertContains(
            self.client.get("/catalog/search/", {"q": "матрица"}), self.url
        )

    @patch("catalog.tools.upload_material_to_gitea")
    def test_restore_with_conflicting_git_path_preserves_history(self, upload):
        self.item.file_path = "sem1/notes.pdf"
        self.item.save(update_fields=["file_path"])
        self.client.force_login(self.actor)
        result = self.client.post(
            self.url + "restore/v1.0.0/", {"current": "v2.0.0"}, follow=True
        )
        self.assertContains(result, "Формат старой версии отличается")
        self.assertEqual(self.item.versions.count(), 2)
        upload.assert_not_called()
