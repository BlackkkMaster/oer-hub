import tempfile
from http import HTTPStatus
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from users.models import Role

from catalog.models import (
    Course,
    Discipline,
    Material,
    MaterialVersion,
    Semester,
)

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

    def test_course_without_semester(self):
        course = Course.objects.create(
            name="Факультатив по Git",
            slug="git-elective",
            discipline=self.discipline,
            semester=None,
            teacher=self.teacher,
            is_published=True,
        )
        self.assertIsNone(course.semester)
        self.assertEqual(
            self.client.get(course.get_absolute_url()).status_code,
            HTTPStatus.OK,
        )
        self.assertContains(
            self.client.get(reverse("catalog:course_list")),
            course.name,
        )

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
                "semester": "",
                "description": "Обновленное описание",
                "is_published": True,
            },
        )
        self.assertEqual(response.status_code, HTTPStatus.FOUND)
        self.course.refresh_from_db()
        self.assertEqual(self.course.name, "Введение в Python 3.12")
        self.assertIsNone(self.course.semester)

    @patch("catalog.views.upload_material_to_gitea", return_value={})
    def test_material_upload_versions_and_permanent_link(self, mock_upload):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                self.client.force_login(self.teacher)
                upload_url = reverse(
                    "catalog:material_upload",
                    kwargs={"slug": self.course.slug},
                )
                file_v1 = SimpleUploadedFile(
                    "lecture1.txt", b"Version 1 content", content_type="text/plain"
                )
                response = self.client.post(
                    upload_url,
                    data={
                        "title": "Лекция 1",
                        "slug": "lecture-1",
                        "description": "Введение",
                        "file": file_v1,
                        "release_version": "v1.0",
                        "changelog": "Первая редакция",
                    },
                )
                self.assertEqual(response.status_code, HTTPStatus.FOUND)
                material = Material.objects.get(course=self.course, slug="lecture-1")
                self.assertEqual(material.extension, "TXT")
                self.assertEqual(material.versions.count(), 1)
                latest_url = material.get_latest_download_url()

                resp_v1 = self.client.get(latest_url)
                self.assertEqual(resp_v1.status_code, HTTPStatus.OK)
                content_v1 = b"".join(resp_v1.streaming_content)
                self.assertEqual(content_v1, b"Version 1 content")

                new_ver_url = reverse(
                    "catalog:material_version_create",
                    kwargs={
                        "slug": self.course.slug,
                        "material_slug": material.slug,
                    },
                )
                file_v2 = SimpleUploadedFile(
                    "lecture1_v2.txt",
                    b"Version 2 updated",
                    content_type="text/plain",
                )
                resp_create_v2 = self.client.post(
                    new_ver_url,
                    data={
                        "version": "v2.0",
                        "file": file_v2,
                        "changelog": "Исправлены опечатки",
                    },
                )
                self.assertEqual(resp_create_v2.status_code, HTTPStatus.FOUND)
                self.assertEqual(material.versions.count(), 2)
                self.assertEqual(material.current_version_label, "v2.0")

                resp_latest = self.client.get(latest_url)
                self.assertEqual(resp_latest.status_code, HTTPStatus.OK)
                self.assertEqual(
                    b"".join(resp_latest.streaming_content),
                    b"Version 2 updated",
                )

                old_ver_url = reverse(
                    "catalog:material_version_download",
                    kwargs={
                        "slug": self.course.slug,
                        "material_slug": material.slug,
                        "version": "v1.0",
                    },
                )
                resp_old = self.client.get(old_ver_url)
                self.assertEqual(resp_old.status_code, HTTPStatus.OK)
                self.assertEqual(
                    b"".join(resp_old.streaming_content), b"Version 1 content"
                )

                self.client.force_login(self.student)
                self.assertEqual(
                    self.client.get(new_ver_url).status_code,
                    HTTPStatus.FORBIDDEN,
                )

                self.client.force_login(self.teacher)
                detail_resp = self.client.get(material.get_absolute_url())
                self.assertEqual(detail_resp.status_code, HTTPStatus.OK)
                self.assertTemplateUsed(detail_resp, "catalog/material_detail.html")
                self.assertContains(detail_resp, latest_url)

                delete_url = reverse(
                    "catalog:material_delete",
                    kwargs={"slug": self.course.slug, "pk": material.pk},
                )
                self.assertEqual(
                    self.client.post(delete_url).status_code, HTTPStatus.FOUND
                )
                self.assertFalse(Material.objects.filter(pk=material.pk).exists())
                self.assertFalse(
                    MaterialVersion.objects.filter(material_id=material.pk).exists()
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
        call_command("seed_pilot")
        call_command("seed_pilot")
        self.assertTrue(Course.objects.filter(slug="python-basics").exists())
        self.assertTrue(Course.objects.filter(slug="databases-sql").exists())
        self.assertEqual(
            Course.objects.filter(slug__in=["python-basics", "databases-sql"]).count(),
            2,
        )
