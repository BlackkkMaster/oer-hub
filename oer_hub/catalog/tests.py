from http import HTTPStatus
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from users.models import Role

from catalog.models import Course, Discipline, Material, Release, Semester

User = get_user_model()


class CatalogTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.teacher = User.objects.create_user(
            username="testteacher",
            email="teacher@test.com",
            password="testpassword123",
        )
        self.teacher.profile.role = Role.TEACHER
        self.teacher.profile.save()

        self.other_teacher = User.objects.create_user(
            username="otherteacher",
            email="other@test.com",
            password="testpassword123",
        )
        self.other_teacher.profile.role = Role.TEACHER
        self.other_teacher.profile.save()

        self.student = User.objects.create_user(
            username="teststudent",
            email="student@test.com",
            password="testpassword123",
        )

        self.semester = Semester.objects.create(name="Семестр 1", number=1)
        self.discipline = Discipline.objects.create(
            name="Программирование", code="CS101"
        )
        self.course = Course.objects.create(
            name="Введение в Python",
            slug="intro-to-python",
            discipline=self.discipline,
            semester=self.semester,
            teacher=self.teacher,
            description="Базовый курс по Python",
            is_published=True,
        )

    def test_course_list_status_code(self):
        response = self.client.get(reverse("catalog:course_list"))
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertTemplateUsed(response, "catalog/course_list.html")
        self.assertContains(response, self.course.name)

    def test_course_detail_status_code(self):
        response = self.client.get(
            reverse("catalog:course_detail", kwargs={"slug": self.course.slug})
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertTemplateUsed(response, "catalog/course_detail.html")
        self.assertContains(response, self.course.name)

    def test_course_detail_not_found(self):
        response = self.client.get(
            reverse("catalog:course_detail", kwargs={"slug": "non-existent"})
        )
        self.assertEqual(response.status_code, HTTPStatus.NOT_FOUND)

    def test_course_create_requires_login(self):
        response = self.client.get(reverse("catalog:course_create"))
        self.assertEqual(response.status_code, HTTPStatus.FOUND)
        self.assertIn(reverse("users:login"), response.headers["Location"])

    def test_student_cannot_create_or_edit_course(self):
        self.client.force_login(self.student)
        self.assertEqual(
            self.client.get(reverse("catalog:course_create")).status_code,
            HTTPStatus.FORBIDDEN,
        )
        self.assertEqual(
            self.client.get(
                reverse("catalog:course_edit", kwargs={"slug": self.course.slug})
            ).status_code,
            HTTPStatus.FORBIDDEN,
        )

    def test_other_teacher_cannot_edit_foreign_course(self):
        self.client.force_login(self.other_teacher)
        response = self.client.get(
            reverse("catalog:course_edit", kwargs={"slug": self.course.slug})
        )
        self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)

    def test_owner_teacher_can_edit_course(self):
        self.client.force_login(self.teacher)
        url = reverse("catalog:course_edit", kwargs={"slug": self.course.slug})
        self.assertEqual(self.client.get(url).status_code, HTTPStatus.OK)
        response = self.client.post(
            url,
            data={
                "name": "Введение в Python 3.12",
                "slug": self.course.slug,
                "discipline": self.discipline.id,
                "semester": self.semester.id,
                "description": "Обновленное описание",
                "is_published": True,
            },
        )
        self.assertEqual(response.status_code, HTTPStatus.FOUND)
        self.course.refresh_from_db()
        self.assertEqual(self.course.name, "Введение в Python 3.12")

    @patch("catalog.views.upload_material_to_gitea", return_value={})
    def test_owner_can_upload_and_delete_material(self, mock_upload):
        self.client.force_login(self.teacher)
        upload_url = reverse(
            "catalog:material_upload", kwargs={"slug": self.course.slug}
        )
        uploaded = SimpleUploadedFile(
            "lecture1.txt", b"Hello OER Hub", content_type="text/plain"
        )
        response = self.client.post(
            upload_url,
            data={
                "title": "Лекция 1",
                "description": "Введение",
                "file": uploaded,
                "release_version": "v1.0.0",
            },
        )
        self.assertEqual(response.status_code, HTTPStatus.FOUND)
        material = Material.objects.get(course=self.course, title="Лекция 1")
        self.assertEqual(material.extension, "TXT")
        mock_upload.assert_called_once()

        delete_url = reverse(
            "catalog:material_delete",
            kwargs={"slug": self.course.slug, "pk": material.pk},
        )
        self.assertEqual(self.client.post(delete_url).status_code, HTTPStatus.FOUND)
        self.assertFalse(Material.objects.filter(pk=material.pk).exists())

    @patch("catalog.views.get_gitea_client")
    def test_owner_can_create_release(self, mock_get_client):
        mock_get_client.return_value.create_release.return_value = {}
        self.client.force_login(self.teacher)
        url = reverse("catalog:release_create", kwargs={"slug": self.course.slug})
        response = self.client.post(
            url,
            data={
                "tag_name": "v1.1.0",
                "title": "Релиз 1.1",
                "notes": "Добавлены практические задания",
                "is_prerelease": False,
            },
        )
        self.assertEqual(response.status_code, HTTPStatus.FOUND)
        self.assertTrue(
            Release.objects.filter(course=self.course, tag_name="v1.1.0").exists()
        )

    def test_course_list_filter_by_discipline_and_sort(self):
        other_disc = Discipline.objects.create(name="Базы данных", code="DB101")
        Course.objects.create(
            name="SQL на практике",
            slug="sql-practice",
            discipline=other_disc,
            semester=self.semester,
            teacher=self.teacher,
            is_published=True,
        )
        response = self.client.get(
            reverse("catalog:course_list"),
            {"discipline": self.discipline.id, "sort": "name"},
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertContains(response, self.course.name)
        self.assertNotContains(response, "SQL на практике")

    def test_search_courses_and_materials(self):
        Material.objects.create(
            course=self.course,
            title="Конспект по генераторам",
            description="Итераторы и yield",
            release_version="v1.0.0",
        )
        response = self.client.get(reverse("catalog:search"), {"q": "генераторам"})
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertTemplateUsed(response, "catalog/search.html")
        self.assertContains(response, "Конспект по генераторам")

        response_course = self.client.get(reverse("catalog:search"), {"q": "Python"})
        self.assertContains(response_course, self.course.name)

        empty_response = self.client.get(
            reverse("catalog:search"), {"q": "несуществующийзапрос"}
        )
        self.assertNotContains(empty_response, self.course.name)

    def test_seed_pilot_command_is_idempotent(self):
        from django.core.management import call_command

        call_command("seed_pilot")
        call_command("seed_pilot")
        self.assertTrue(Course.objects.filter(slug="python-basics").exists())
        self.assertTrue(Course.objects.filter(slug="databases-sql").exists())
        self.assertEqual(
            Course.objects.filter(slug__in=["python-basics", "databases-sql"]).count(),
            2,
        )
