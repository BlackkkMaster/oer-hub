import tempfile
from unittest.mock import patch
from urllib.parse import quote

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from users.models import Role

from catalog.models import Discipline, Material


class UploadLocationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = get_user_model().objects.create_user(
            "teacher", "teacher@mirea.ru"
        )
        cls.teacher.profile.role = Role.TEACHER
        cls.teacher.profile.save()
        cls.subject = Discipline.objects.create(name="Алгебра")
        cls.folder = "Лекции/А + Б & В"
        cls.single = reverse("catalog:material_upload", args=[cls.subject.slug])
        cls.batch = reverse("catalog:material_batch", args=[cls.subject.slug])
        for number in (None, 2):
            Material.objects.create(
                discipline=cls.subject, title="План", semester=number, folder=cls.folder
            )

    def setUp(self):
        self.client.force_login(self.teacher)

    def test_links_and_initial_values_in_sections_and_folders(self):
        tree = self.client.get(self.subject.get_absolute_url())
        self.assertContains(tree, "Добавить сюда", count=4)
        for number in (None, 2):
            for folder in ("", self.folder):
                with self.subTest(number=number, folder=folder):
                    params = f"?semester={number or 'common'}"
                    if folder:
                        params += f"&folder={quote(folder)}"
                    self.assertContains(
                        tree, f'href="{self.single}{params.replace("&", "&amp;")}"'
                    )
                    for url in (self.single, self.batch):
                        page = self.client.get(url + params)
                        form = page.context["form"]
                        self.assertEqual(form["semester"].value(), number)
                        self.assertEqual(form["folder"].value(), folder)
                        if url == self.single:
                            self.assertContains(
                                page,
                                f"{self.batch}?semester={number or 'common'}"
                                f"&amp;folder={quote(folder)}",
                            )

    def test_invalid_location_does_not_set_other_fields(self):
        for semester, folder in (("100", "Лекции"), ("2", "../Лекции")):
            page = self.client.get(
                self.single, {"semester": semester, "folder": folder, "slug": "bad"}
            )
            form = page.context["form"]
            self.assertFalse(form["semester"].value())
            self.assertFalse(form["folder"].value())
            self.assertFalse(form["slug"].value())

    def test_readers_have_no_shortcut_or_upload_access(self):
        self.client.logout()
        student = get_user_model().objects.create_user("student", "student@example.org")
        for code in (302, 403):
            if code == 403:
                self.client.force_login(student)
            tree = self.client.get(self.subject.get_absolute_url())
            self.assertNotContains(tree, "Добавить сюда")
            self.assertContains(tree, "Скачать папку в ZIP")
            for url in (self.single, self.batch):
                self.assertEqual(self.client.get(url + "?semester=2").status_code, code)

    @patch("catalog.views.upload_material_to_gitea")
    @patch("catalog.batch.upload_material_to_gitea")
    def test_posted_location_overrides_link_even_after_error(self, batch, single):
        media = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=media))
        for url, field in ((self.single, "file"), (self.batch, "files")):
            target = url + "?semester=2&folder=Old"
            data = {
                "semester": "",
                "folder": "Новая папка",
                "title": "План",
                "current_version": "v1.0.0",
            }
            invalid = self.client.post(target, data)
            form = invalid.context["form"]
            self.assertEqual(form["folder"].value(), data["folder"])
            self.assertEqual(form["semester"].value(), "")
            data[field] = SimpleUploadedFile("file.txt", b"data")
            self.assertEqual(self.client.post(target, data).status_code, 302)
        self.assertEqual(
            Material.objects.filter(folder="Новая папка", semester=None).count(), 2
        )
