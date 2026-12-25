"""Optional Playwright checks. Run manage.py test catalog.browser_checks."""

import os
import subprocess
import tempfile
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings

from catalog.models import Discipline, Material


class BrowserWorkflow(StaticLiveServerTestCase):
    @patch("catalog.batch.upload_material_to_gitea")
    def test_batch_and_bookmarks(self, upload):
        subject = Discipline.objects.create(name="Алгебра")
        user = get_user_model().objects.create_superuser(
            "teacher", "teacher@example.org"
        )
        self.client.force_login(user)
        cookie = self.client.cookies[settings.SESSION_COOKIE_NAME]
        with (
            tempfile.TemporaryDirectory() as media,
            override_settings(MEDIA_ROOT=media),
        ):
            subprocess.run(
                ["node", settings.BASE_DIR.parent / "scripts" / "browser.cjs"],
                env={
                    **os.environ,
                    "TEST_URL": self.live_server_url,
                    "SUBJECT": subject.get_absolute_url(),
                    "TEST_COOKIE": cookie.key,
                    "TEST_SESSION": cookie.value,
                },
                timeout=60,
                check=True,
            )
        self.assertEqual(upload.call_count, 2)
        self.assertEqual(Material.objects.count(), 2)
