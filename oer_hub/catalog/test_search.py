from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from catalog.models import Discipline, Material, Tag


class SearchTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.url = reverse("catalog:search")
        cls.subject = Discipline.objects.create(name="Математический анализ")
        cls.notes = Material.objects.create(
            discipline=cls.subject,
            title="Конспект",
            semester=2,
            search_text="Введение " * 50 + "<b>Правила</b> вычисления производной",
        )
        cls.notes.tags.add(Tag.objects.create(name="Пределы", slug="limits"))
        cls.draft = Discipline.objects.create(name="Физика", is_published=False)
        cls.hidden = Material.objects.create(
            discipline=cls.draft,
            title="Задачи",
            semester=9,
        )

    def test_title_precedes_text_and_excerpt_is_escaped(self):
        title = Material.objects.create(
            discipline=self.subject,
            title="Производная функции",
        )
        result = self.client.get(self.url, {"q": "производная"})
        self.assertEqual(list(result.context["materials"]), [title, self.notes])
        self.assertContains(result, "&lt;b&gt;Правила&lt;/b&gt;")
        self.assertNotContains(result, "Введение " * 20)

    def test_cyrillic_discipline_and_tag_ignore_case(self):
        self.assertContains(
            self.client.get(self.url, {"q": "АНАЛИЗ"}), self.subject.get_absolute_url()
        )
        self.assertContains(
            self.client.get(self.url, {"q": "пределы"}), self.notes.get_absolute_url()
        )

    def test_draft_visibility_including_filter_choices(self):
        guest = self.client.get(self.url, {"q": "Задачи"})
        self.assertNotContains(guest, self.draft.name)
        self.assertNotContains(guest, "Семестр 9")
        self.assertNotContains(guest, self.hidden.get_absolute_url())
        self.assertContains(guest, "Ничего не найдено")
        self.client.force_login(
            get_user_model().objects.create_superuser("admin", "admin@example.org")
        )
        staff = self.client.get(self.url, {"q": "Задачи"})
        self.assertContains(staff, self.hidden.get_absolute_url())
        self.assertContains(staff, "Черновик")

    def test_filter_only_and_paging(self):
        for i in range(12):
            Material.objects.create(
                discipline=self.subject, title=f"Задание {i}", semester=2
            )
        other = Discipline.objects.create(name="Алгебра")
        Material.objects.create(discipline=other, title="Матрицы", semester=2)
        common = Material.objects.create(discipline=self.subject, title="Обзор")
        params = {"discipline": self.subject.slug, "semester": "2"}
        first = self.client.get(self.url, params)
        self.assertContains(
            first, f"?discipline={self.subject.slug}&amp;semester=2&amp;page=2"
        )
        second = self.client.get(self.url, {**params, "page": 2})
        self.assertEqual(len(second.context["materials"]), 1)
        self.assertEqual(second.context["materials"].paginator.count, 13)
        shared = self.client.get(self.url, {"semester": "common"})
        self.assertEqual(list(shared.context["materials"]), [common])
