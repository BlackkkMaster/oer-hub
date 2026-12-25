import base64
import hashlib
from io import StringIO
from unittest.mock import patch

from catalog.models import Discipline, Material
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from gitea.services import process_push_event


class ReconcileTests(TestCase):
    def setUp(self):
        self.subject = Discipline.objects.create(
            name="Алгебра", slug="algebra", git_repository_url="https://git/oer/algebra"
        )
        mock = patch("gitea.management.commands.reconcile_gitea.get_gitea_client")
        self.git = mock.start().return_value
        self.addCleanup(mock.stop)
        self.git.main_sha.return_value = "a" * 40
        self.entry = {"name": "теория.txt", "type": "file", "last_commit_sha": "b" * 40}
        self.directories = {
            "": [{"name": "sem1", "type": "dir"}, {"name": "tests", "type": "dir"}],
            "sem1": [self.entry, {"name": "link", "type": "symlink"}],
        }
        self.git.list_directory.side_effect = lambda owner, repo, path, ref: (
            self.directories[path]
        )
        self.git.get_commit.return_value = {"commit": {"message": "Формулы"}}
        self.git.get_media_bytes.return_value = "Ряды".encode()

    def run_sync(self, **kwargs):
        call_command("reconcile_gitea", stdout=StringIO(), stderr=StringIO(), **kwargs)

    def test_preview_repeat_and_update(self):
        self.run_sync(dry_run=True)
        self.assertFalse(Material.objects.exists())
        self.run_sync()
        material = Material.objects.get()
        self.assertEqual(material.search_text, "Ряды")
        self.assertEqual(material.latest_version.commit_sha, "b" * 40)
        self.git.get_media_bytes.reset_mock()
        self.run_sync()
        self.git.get_media_bytes.assert_not_called()
        self.entry["last_commit_sha"] = "c" * 40
        self.git.get_media_bytes.return_value = b"New"
        self.run_sync()
        material.refresh_from_db()
        self.assertEqual(material.current_version, "v1.0.1")
        self.assertEqual(material.latest_version.file_size, 3)
        self.assertEqual(material.search_text, "New")
        self.directories["sem1"] = []
        self.run_sync()
        self.assertTrue(Material.objects.exists())

    def test_deleted_stays_deleted_even_after_webhook(self):
        self.run_sync()
        Material.objects.update(deleted_at=timezone.now())
        self.entry["last_commit_sha"] = "c" * 40
        self.run_sync()
        self.assertEqual(
            process_push_event(
                {
                    "repository": {"name": "algebra"},
                    "commits": [{"id": "c" * 40, "modified": ["sem1/теория.txt"]}],
                }
            ),
            0,
        )
        self.assertFalse(Material.objects.exists())
        self.assertEqual(Material.all_objects.get().versions.count(), 1)

    def test_bad_lfs_is_retryable_and_does_not_block_other_files(self):
        self.directories["sem1"].append(
            {"name": "book.zip", "type": "file", "last_commit_sha": "d" * 40}
        )
        data = b"archive"
        pointer = (
            "version https://git-lfs.github.com/spec/v1\n"
            f"oid sha256:{hashlib.sha256(data).hexdigest()}\nsize 7\n"
        )
        self.git.get_file_info.return_value = {
            "content": base64.b64encode(pointer.encode()).decode()
        }
        with self.assertRaises(CommandError):
            self.run_sync()
        self.assertEqual(Material.objects.get().title, "теория.txt")
        self.git.get_media_bytes.return_value = data
        self.run_sync()
        self.assertEqual(
            Material.objects.get(title="book.zip").latest_version.file_size, 7
        )
        self.assertEqual(self.git.get_media_bytes.call_args.kwargs["ref"], "d" * 40)

    def test_unrelated_pushes_are_ignored(self):
        payload = {
            "repository": {"name": "algebra"},
            "ref": "refs/heads/feature",
            "commits": [{"id": "d" * 40, "added": ["common/notes.txt"]}],
        }
        self.assertEqual(process_push_event(payload), 0)
        payload["ref"] = "refs/heads/main"
        payload["repository"]["full_name"] = "elsewhere/algebra"
        self.assertEqual(process_push_event(payload), 0)
        self.assertFalse(Material.objects.exists())

    @patch("gitea.services.get_gitea_client")
    def test_delayed_push_does_not_replace_current_snapshot(self, get_client):
        self.run_sync()
        get_client.return_value = self.git
        self.git.get_file_info.return_value = {"last_commit_sha": "b" * 40}
        self.assertEqual(
            process_push_event(
                {
                    "repository": {"name": "algebra"},
                    "after": "c" * 40,
                    "commits": [{"id": "c" * 40, "modified": ["sem1/теория.txt"]}],
                }
            ),
            0,
        )
        self.assertEqual(Material.objects.get().versions.count(), 1)
