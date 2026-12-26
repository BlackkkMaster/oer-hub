from django.test import TestCase
from django.utils import timezone

from catalog.models import Discipline, Material


class MaterialNavigationTests(TestCase):
    def setUp(self):
        self.subject = Discipline.objects.create(name="Анализ")

    def add(self, title, semester=2, folder="Лекции/Пределы", **kwargs):
        return Material.objects.create(
            discipline=self.subject,
            title=title,
            semester=semester,
            folder=folder,
            **kwargs,
        )

    def test_adjacent_links_follow_tree_and_stop_at_section_edges(self):
        last = self.add("Лекция 10")
        first = self.add("Лекция 1")
        middle = self.add("Лекция 2")
        self.add("Лекция 3", deleted_at=timezone.now())
        self.add("Лекция 4", semester=1)
        self.add("Лекция 5", folder="Лекции")
        Material.objects.create(
            discipline=Discipline.objects.create(name="Физика"),
            title="Лекция 6",
            semester=2,
            folder=middle.folder,
        )
        page = self.client.get(middle.get_absolute_url())
        self.assertContains(page, f'rel="prev" href="{first.get_absolute_url()}"')
        self.assertContains(page, f'rel="next" href="{last.get_absolute_url()}"')
        self.assertContains(page, "2 из 3")
        self.assertContains(
            page, f"{self.subject.get_absolute_url()}#material-{middle.pk}"
        )
        self.assertNotContains(self.client.get(first.get_absolute_url()), 'rel="prev"')
        self.assertNotContains(self.client.get(last.get_absolute_url()), 'rel="next"')

    def test_common_unfiled_items_and_duplicate_names(self):
        a = self.add("Пример", None, "")
        self.add("Другой раздел", None, "Задачи")
        self.assertNotContains(
            self.client.get(a.get_absolute_url()), "material-neighbors"
        )
        b = self.add("Пример", None, "")
        self.assertContains(self.client.get(a.get_absolute_url()), b.get_absolute_url())
        self.assertContains(self.client.get(b.get_absolute_url()), a.get_absolute_url())
