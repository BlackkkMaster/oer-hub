from django.test import TestCase

from catalog.models import Discipline, Material


class DisciplineTreeTests(TestCase):
    def setUp(self):
        self.discipline = Discipline.objects.create(name="Математический анализ")
        self.url = self.discipline.get_absolute_url()

    def test_empty_tree_hides_filter(self):
        response = self.client.get(self.url)
        self.assertContains(response, "Материалов пока нет")
        self.assertNotContains(response, 'id="tree-query"')

    def test_tree_keeps_public_actions_and_natural_order_without_javascript(self):
        for number in range(16, 0, -1):
            Material.objects.create(
                discipline=self.discipline,
                title=f"Лекция {number}",
                folder="Лекции",
                semester=1,
                file_path=f"sem1/lectures/{number}.pdf",
            )
        common = Material.objects.create(
            discipline=self.discipline, title="Памятка", file_path="common/info.txt"
        )
        response = self.client.get(self.url)
        self.assertContains(response, 'id="tree-query"', count=1)
        self.assertContains(response, 'class="tree-item"', count=17)
        self.assertContains(response, "Открыть PDF", count=16)
        self.assertContains(response, common.get_latest_download_url())
        self.assertNotContains(response, "Новая версия")
        self.assertNotContains(response, "Добавить материал")
        page = response.content.decode()
        self.assertLess(page.index(">Лекция 2<"), page.index(">Лекция 10<"))
        self.assertLess(page.index("Лекция 16"), page.index("Общие материалы"))
