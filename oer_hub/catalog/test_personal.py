from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from catalog.models import Discipline, Material


class PersonalMaterialsTests(TestCase):
    def setUp(self):
        public = Discipline.objects.create(name="Алгебра")
        draft = Discipline.objects.create(name="Геометрия", is_published=False)
        self.book = Material.objects.create(discipline=public, title="Пределы")
        self.hidden = Material.objects.create(discipline=draft, title="Прямые")
        self.removed = Material.objects.create(
            discipline=public, title="Удалённый", deleted_at=timezone.now()
        )
        self.endpoint = reverse("catalog:personal_materials")

    def test_only_public_cards_offer_bookmarking(self):
        self.assertContains(
            self.client.get(self.book.get_absolute_url()), 'id="bookmark"'
        )
        self.client.force_login(
            get_user_model().objects.create_superuser("admin", "admin@example.org")
        )
        self.assertNotContains(
            self.client.get(self.hidden.get_absolute_url()), 'id="bookmark"'
        )

    def test_deleted_drafts_and_unknown_ids_are_absent_even_for_admins(self):
        self.client.force_login(
            get_user_model().objects.create_superuser("admin", "admin@example.org")
        )
        response = self.client.post(
            self.endpoint,
            {"ids": [self.hidden.pk, self.removed.pk, self.book.pk, 99999]},
        )
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(list(response.json()), [str(self.book.pk)])
        self.assertEqual(
            response.json()[str(self.book.pk)]["url"], self.book.get_absolute_url()
        )

    def test_rejects_malformed_or_oversized_lists(self):
        for ids in (["x"], ["1" * 50], [1] * 121):
            response = self.client.post(self.endpoint, {"ids": ids})
            self.assertEqual(response.status_code, 400)
