from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from users.models import Role

from catalog.forms import DisciplineForm
from catalog.models import Discipline, Material, MaterialVersion, Tag


class CatalogWorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = get_user_model().objects.create_user(
            username="teacher", email="teacher@example.com"
        )
        cls.teacher.profile.role = Role.TEACHER
        cls.teacher.profile.save()
        cls.subject = Discipline.objects.create(name="Алгебра")
        cls.item = Material.objects.create(
            discipline=cls.subject, title="Лекция", search_text="Определители"
        )
        cls.version = MaterialVersion.objects.create(
            material=cls.item,
            version="v1.0.0",
            file_path="common/a.pdf",
            commit_sha="abc",
        )
        cls.edit = reverse(
            "catalog:material_edit", args=[cls.subject.slug, cls.item.slug]
        )

    def test_home_and_drafts(self):
        draft = Discipline.objects.create(
            name="Черновая дисциплина", is_published=False
        )
        hidden = Material.objects.create(discipline=draft, title="Скрытый материал")
        MaterialVersion.objects.create(material=hidden, version="v1.0.0")
        home = self.client.get("/")
        self.assertContains(home, self.item.get_absolute_url())
        self.assertContains(home, "Материалов: 1")
        self.assertNotContains(home, hidden.title)
        self.assertNotContains(home, draft.name)
        self.assertNotContains(self.client.get("/catalog/"), draft.name)
        self.assertEqual(self.client.get(hidden.get_absolute_url()).status_code, 404)
        self.client.force_login(self.teacher)
        self.assertContains(self.client.get("/catalog/"), draft.get_absolute_url())

    def test_metadata_preserves_links_and_version_and_updates_search(self):
        self.client.force_login(self.teacher)
        self.item.tags.add(Tag.objects.create(name="Векторы", slug="vectors"))
        self.assertContains(self.client.get(self.edit), "Векторы")
        response = self.client.post(
            self.edit,
            {
                "title": "Матрицы",
                "description": "Вычисление ранга",
                "tags_text": "Размерность",
                "license": "by-sa",
            },
        )
        self.assertRedirects(response, self.item.get_absolute_url())
        self.item.refresh_from_db()
        self.assertEqual(self.item.latest_version.commit_sha, "abc")
        self.assertEqual(self.item.versions.count(), 1)
        self.assertEqual(self.item.tags.get().name, "Размерность")
        self.assertEqual(self.item.search_text, "Определители")
        self.assertContains(
            self.client.get(self.item.get_absolute_url()), "CC BY-SA 4.0"
        )
        self.assertContains(
            self.client.get("/catalog/search/", {"q": "матрица"}),
            self.item.get_absolute_url(),
        )

    def test_metadata_permissions_and_scope(self):
        self.assertEqual(self.client.get(self.edit).status_code, 302)
        student = get_user_model().objects.create_user(
            username="reader", email="reader@example.com"
        )
        self.client.force_login(student)
        self.assertEqual(
            self.client.post(self.edit, {"title": "Замена"}).status_code, 403
        )
        self.client.force_login(self.teacher)
        other = Discipline.objects.create(name="Анализ")
        wrong = reverse("catalog:material_edit", args=[other.slug, self.item.slug])
        self.assertEqual(self.client.get(wrong).status_code, 404)
        response = self.client.post(self.edit, {"title": "Замена", "license": "other"})
        self.assertIn("license", response.context["form"].errors)
        self.item.refresh_from_db()
        self.assertEqual(self.item.title, "Лекция")

    def test_system_urls_remain_reachable(self):
        self.assertIn(
            "slug", DisciplineForm({"name": "Поиск", "slug": "search"}).errors
        )
        subject = Discipline.objects.create(name="Create")
        material = Material.objects.create(discipline=subject, title="Upload")
        for obj in [subject, material]:
            self.assertContains(self.client.get(obj.get_absolute_url()), str(obj))
