from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from catalog.models import Discipline, Material, MaterialVersion, Tag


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
        self.assertContains(result, "<mark>производной</mark>")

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

    def test_scoped_search_links_to_current_file_type(self):
        for version, path in [("v1.0.0", "notes.txt"), ("v1.0.1", "notes.PDF")]:
            MaterialVersion.objects.create(
                material=self.notes, version=version, file_path=path
            )
        other = Discipline.objects.create(name="Алгебра")
        unrelated = Material.objects.create(discipline=other, title="Производная")
        params = {"q": "производная", "discipline": self.subject.slug}
        result = self.client.get(self.url, params)
        self.assertNotContains(result, unrelated.get_absolute_url())
        self.assertContains(
            result,
            reverse(
                "catalog:material_preview", args=[self.subject.slug, self.notes.slug]
            ),
        )
        self.assertContains(result, 'target="_blank" rel="noopener"')
        self.assertNotContains(result, self.notes.get_latest_download_url())
        MaterialVersion.objects.create(
            material=self.notes, version="v1.0.2", file_path="notes.tex"
        )
        result = self.client.get(self.url, params)
        self.assertContains(result, self.notes.get_latest_download_url())
        self.assertNotContains(result, "Открыть PDF")

    def test_excerpt_escapes_matched_html_and_plain_description(self):
        self.notes.description = "<img> <script>alert(1)</script>"
        self.notes.save(update_fields=["description"])
        result = self.client.get(self.url, {"q": "<img>"})
        self.assertContains(result, "<mark>&lt;img&gt;</mark>")
        self.assertContains(result, "&lt;script&gt;alert(1)&lt;/script&gt;")
        self.assertNotContains(result, "<script>alert")

    def test_numeric_order_before_pagination_and_after_rename(self):
        lectures = [
            Material.objects.create(
                discipline=self.subject, semester=1, title=f"Лекция {n}"
            )
            for n in range(13, 0, -1)
        ]
        for params in ({"q": "лекция"}, {"semester": "1"}):
            first = self.client.get(self.url, params)
            second = self.client.get(self.url, {**params, "page": 2})
            self.assertEqual(list(first.context["materials"]), lectures[:0:-1])
            self.assertEqual(list(second.context["materials"]), lectures[:1])
        lectures[0].title = "Лекция 2.1"
        lectures[0].save(update_fields=["title"])
        result = self.client.get(self.url, {"q": "лекция"})
        self.assertEqual(result.context["materials"][2], lectures[0])

    def test_exact_title_precedes_substring_in_earlier_semester(self):
        Material.objects.create(
            discipline=self.subject, semester=1, title="Конспект лекции"
        )
        result = self.client.get(self.url, {"q": "конспект"})
        self.assertEqual(result.context["materials"][0], self.notes)

    def test_phrase_beats_isolated_word_in_excerpt(self):
        self.notes.search_text = "Матрица " + "текст " * 120 + "Матрица перехода"
        self.notes.save(update_fields=["search_text"])
        response = self.client.get(self.url, {"q": "матрица перехода"})
        self.assertContains(response, "<mark>Матрица перехода</mark>")
