import tempfile
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from gitea.client import GiteaAPIError
from gitea.services import get_org_name
from users.models import Role

from catalog.models import Discipline, Material, MaterialVersion

User = get_user_model()


class DisciplineCatalogTests(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user(
            username="teacher",
            email="teacher@example.com",
            password="pass12345",
            last_name="Муханов",
            first_name="Сергей",
            middle_name="Александрович",
        )
        self.teacher.profile.role = Role.TEACHER
        self.teacher.profile.save()
        self.other_teacher = User.objects.create_user(
            username="other",
            email="other@example.com",
            password="pass12345",
            last_name="Петров",
            first_name="Пётр",
            middle_name="Иванович",
        )
        self.other_teacher.profile.role = Role.TEACHER
        self.other_teacher.profile.save()
        self.student = User.objects.create_user(
            username="student", email="student@example.com", password="pass12345"
        )
        self.discipline = Discipline.objects.create(name="Предмет", slug="subject")

    def test_disciplines_have_no_course_or_teacher(self):
        self.assertFalse(
            any(field.name == "teacher" for field in Discipline._meta.fields)
        )
        self.assertFalse(any(field.name == "course" for field in Material._meta.fields))
        self.assertEqual(
            self.client.get(self.discipline.get_absolute_url()).status_code, 200
        )

    def test_russian_names_get_readable_urls(self):
        discipline = Discipline.objects.create(name="Линейная алгебра")
        self.assertEqual(discipline.slug, "lineynaya-algebra")

    def test_material_tree_sorts_numbered_titles_naturally(self):
        for title in ("Лекция 10", "Лекция 2", "Лекция 1"):
            Material.objects.create(
                discipline=self.discipline,
                title=title,
                semester=1,
                folder="Лекции",
            )
        response = self.client.get(self.discipline.get_absolute_url())
        titles = [
            material.title
            for material in response.context["material_tree"][0]["folders"][0][
                "materials"
            ]
        ]
        self.assertEqual(titles, ["Лекция 1", "Лекция 2", "Лекция 10"])

    def test_any_teacher_can_add_material_with_optional_numeric_semester(self):
        self.client.force_login(self.teacher)
        upload_page = self.client.get(
            reverse("catalog:material_upload", kwargs={"slug": "subject"})
        )
        self.assertContains(upload_page, "Перетащите файл сюда")
        self.assertContains(upload_page, 'type="number"')
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                for teacher, semester, title in (
                    (self.teacher, "2", "Лекция"),
                    (self.other_teacher, "", "Общий файл"),
                ):
                    self.client.force_login(teacher)
                    with patch("catalog.views.upload_material_to_gitea"):
                        response = self.client.post(
                            reverse(
                                "catalog:material_upload",
                                kwargs={"slug": self.discipline.slug},
                            ),
                            {
                                "title": title,
                                "semester": semester,
                                "folder": "Лекции" if semester else "",
                                "current_version": "v1.0.0",
                                "file": SimpleUploadedFile(
                                    f"{title}.txt", title.encode()
                                ),
                            },
                        )
                    self.assertEqual(response.status_code, 302)
                self.assertEqual(
                    list(
                        Material.objects.order_by("title").values_list(
                            "semester", flat=True
                        )
                    ),
                    [2, None],
                )
                first_material = Material.objects.get(title="Лекция")
                self.assertEqual(first_material.created_by, self.teacher)
                self.assertEqual(first_material.latest_version.created_by, self.teacher)
                self.assertContains(
                    self.client.get(first_material.get_absolute_url()),
                    "Добавил: Муханов С. А.",
                )
                with patch("catalog.views.upload_material_to_gitea"):
                    self.client.post(
                        reverse(
                            "catalog:material_version_create",
                            kwargs={
                                "slug": self.discipline.slug,
                                "material_slug": first_material.slug,
                            },
                        ),
                        {
                            "version": "v1.0.1",
                            "file": SimpleUploadedFile("new.txt", b"new"),
                        },
                    )
                self.assertEqual(
                    first_material.versions.get(version="v1.0.1").created_by,
                    self.other_teacher,
                )
                detail_page = self.client.get(first_material.get_absolute_url())
                self.assertContains(detail_page, "Изменил: Петров П. И.")
                self.assertContains(detail_page, "Петров П. И.")
                self.assertNotContains(detail_page, "Добавил версию:")
                self.assertContains(detail_page, 'data-copy-link="material-permalink"')
                self.assertContains(detail_page, "Добавлена:")
                self.assertContains(detail_page, "Изменена:")
                self.assertContains(detail_page, 'data-copy-url="/catalog/')
                self.assertContains(detail_page, "Скопировать ссылку")
                self.assertContains(detail_page, 'aria-hidden="true"')
                page = self.client.get(self.discipline.get_absolute_url())
                self.assertContains(page, "Семестр 2")
                self.assertContains(page, "Общие материалы")
                self.assertContains(page, "Лекции")
                self.assertContains(page, "Петров П. И.")

    def test_semester_rejects_text_and_student_cannot_upload(self):
        self.client.force_login(self.teacher)
        response = self.client.post(
            reverse("catalog:material_upload", kwargs={"slug": "subject"}),
            {"title": "Bad", "semester": "осень", "current_version": "v1.0.0"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Material.objects.count(), 0)
        self.client.force_login(self.student)
        self.assertEqual(
            self.client.get(
                reverse("catalog:material_upload", kwargs={"slug": "subject"})
            ).status_code,
            403,
        )

    def test_uploaded_text_and_tags_are_searchable(self):
        self.client.force_login(self.teacher)
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                with patch("catalog.views.upload_material_to_gitea"):
                    response = self.client.post(
                        reverse("catalog:material_upload", kwargs={"slug": "subject"}),
                        {
                            "title": "Конспект",
                            "semester": "1",
                            "folder": "Лекции",
                            "tags_text": "пределы, практика",
                            "current_version": "v1.0.0",
                            "file": SimpleUploadedFile(
                                "notes.txt", "Исследование производной".encode()
                            ),
                        },
                    )
                self.assertEqual(response.status_code, 302)
                material = Material.objects.get(title="Конспект")
                self.assertIn("производной", material.search_text)
                self.assertEqual(material.tags.count(), 2)
                self.assertContains(
                    self.client.get(reverse("catalog:search"), {"q": "производная"}),
                    "Конспект",
                )
                self.assertContains(
                    self.client.get(reverse("catalog:search"), {"q": "пределы"}),
                    "Конспект",
                )

    def test_pdf_opens_inline(self):
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                material = Material.objects.create(
                    discipline=self.discipline, title="Методичка"
                )
                MaterialVersion.objects.create(
                    material=material,
                    version="v1.0.0",
                    file=SimpleUploadedFile(
                        "guide.pdf", b"%PDF-1.4\n%%EOF", content_type="application/pdf"
                    ),
                )
                response = self.client.get(
                    reverse(
                        "catalog:material_preview",
                        kwargs={"slug": "subject", "material_slug": material.slug},
                    )
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Content-Type"], "application/pdf")
                self.assertNotIn("attachment", response["Content-Disposition"])
                historical_url = reverse(
                    "catalog:material_version_download",
                    kwargs={
                        "slug": "subject",
                        "material_slug": material.slug,
                        "version": "v1.0.0",
                    },
                )
                self.assertNotIn(
                    "attachment",
                    self.client.get(historical_url)["Content-Disposition"],
                )
                self.assertIn(
                    "attachment",
                    self.client.get(f"{historical_url}?download=1")[
                        "Content-Disposition"
                    ],
                )

    def test_old_version_download_uses_its_own_file(self):
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                material = Material.objects.create(
                    discipline=self.discipline, title="Методичка"
                )
                first = MaterialVersion.objects.create(
                    material=material,
                    version="v1.0.0",
                    file=SimpleUploadedFile("first.txt", b"first"),
                )
                MaterialVersion.objects.create(
                    material=material,
                    version="v1.0.1",
                    file=SimpleUploadedFile("second.txt", b"second"),
                )
                response = self.client.get(
                    reverse(
                        "catalog:material_version_download",
                        kwargs={
                            "slug": "subject",
                            "material_slug": material.slug,
                            "version": first.version,
                        },
                    )
                )
                self.assertEqual(b"".join(response.streaming_content), b"first")

    @patch("catalog.views.get_gitea_client")
    def test_git_only_lfs_pdf_uses_media_endpoint(self, client_factory):
        self.discipline.git_repository_url = "http://localhost:3000/oer/subject"
        self.discipline.save(update_fields=["git_repository_url"])
        material = Material.objects.create(
            discipline=self.discipline, title="Методичка"
        )
        MaterialVersion.objects.create(
            material=material,
            version="v1.0.0",
            file_path="sem1/guide.pdf",
            commit_sha="abc123",
        )
        client_factory.return_value.get_media_bytes.return_value = b"%PDF-1.7"
        url = reverse(
            "catalog:material_version_download",
            kwargs={
                "slug": "subject",
                "material_slug": material.slug,
                "version": "v1.0.0",
            },
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.7")
        client_factory.return_value.get_media_bytes.assert_called_once_with(
            get_org_name(), "subject", "sem1/guide.pdf", ref="abc123"
        )

    def test_draft_hidden_from_student(self):
        self.discipline.is_published = False
        self.discipline.save()
        self.client.force_login(self.student)
        self.assertEqual(
            self.client.get(self.discipline.get_absolute_url()).status_code, 404
        )

    @patch("catalog.views.get_gitea_client")
    def test_only_admin_can_delete_discipline_and_its_repo(self, client_factory):
        self.discipline.git_repository_url = (
            f"http://localhost:3000/{get_org_name()}/original-subject"
        )
        self.discipline.save(update_fields=["git_repository_url"])
        delete_url = reverse(
            "catalog:discipline_delete", kwargs={"slug": self.discipline.slug}
        )
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(delete_url).status_code, 403)
        self.assertNotContains(
            self.client.get(self.discipline.get_absolute_url()),
            "Удалить дисциплину",
        )
        admin = User.objects.create_superuser(
            username="admin", email="admin@example.com", password="pass12345"
        )
        self.client.force_login(admin)
        self.assertContains(
            self.client.get(self.discipline.get_absolute_url()), "Удалить дисциплину"
        )
        self.assertContains(
            self.client.get(self.discipline.get_absolute_url()), "Админка"
        )
        self.assertRedirects(
            self.client.post(delete_url), reverse("catalog:discipline_list")
        )
        self.assertFalse(Discipline.objects.filter(pk=self.discipline.pk).exists())
        client_factory.return_value.delete_repo.assert_called_once_with(
            get_org_name(), "original-subject"
        )

    @patch("catalog.views.get_gitea_client")
    def test_gitea_error_keeps_discipline(self, client_factory):
        self.discipline.git_repository_url = (
            f"http://localhost:3000/{get_org_name()}/subject"
        )
        self.discipline.save(update_fields=["git_repository_url"])
        client_factory.return_value.delete_repo.side_effect = GiteaAPIError(
            "Unavailable", status_code=503
        )
        admin = User.objects.create_superuser(
            username="admin", email="admin@example.com", password="pass12345"
        )
        self.client.force_login(admin)
        response = self.client.post(
            reverse("catalog:discipline_delete", kwargs={"slug": "subject"})
        )
        self.assertRedirects(response, self.discipline.get_absolute_url())
        self.assertTrue(Discipline.objects.filter(pk=self.discipline.pk).exists())

    def test_deleting_discipline_removes_local_files(self):
        admin = User.objects.create_superuser(
            username="admin", email="admin@example.com", password="pass12345"
        )
        self.client.force_login(admin)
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
                stored_file = material.file.path
                self.assertEqual(stored_file, version.file.path)
                self.assertTrue(material.file.storage.exists(material.file.name))
                response = self.client.post(
                    reverse("catalog:discipline_delete", kwargs={"slug": "subject"})
                )
                self.assertEqual(response.status_code, 302)
                self.assertFalse(material.file.storage.exists(material.file.name))
