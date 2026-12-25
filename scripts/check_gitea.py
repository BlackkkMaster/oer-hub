"""Run inside the isolated smoke stack via manage.py shell."""

import os
import time
from io import BytesIO

from catalog.models import Discipline, Material
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client
from gitea.models import WebhookEvent
from gitea.services import (
    get_gitea_client,
    get_org_name,
    is_lfs_pointer,
    sync_discipline_repository,
)
from pypdf import PdfWriter


def pdf(width):
    data = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=width, height=500)
    writer.write(data)
    return data.getvalue()


def check():
    if os.environ.get("OER_SMOKE") != "isolated":
        raise RuntimeError("Only run this inside scripts/smoke_prod.py")
    git = get_gitea_client()
    owner = get_org_name()
    repo = "integration"
    client = Client(HTTP_HOST="localhost")
    first = pdf(300)
    second = pdf(400)
    if os.environ["CHECK_PHASE"] == "initial":
        user = get_user_model().objects.create_superuser("tester", "tester@example.org")
        client.force_login(user)
        discipline = Discipline.objects.create(name="Проверка", slug=repo)
        sync_discipline_repository(discipline)
        response = client.post(
            discipline.get_absolute_url() + "materials/upload/",
            {
                "file": SimpleUploadedFile("unit.pdf", first),
                "title": "Лекция",
                "semester": 1,
                "folder": "Лекции",
                "current_version": "1",
            },
        )
        assert response.status_code == 302
        item = Material.objects.get()
        assert item.latest_version.commit_sha, "Missing Git commit for site upload"
        git.upload_file(owner, repo, item.file_path, second, "Update PDF")
        for _ in range(60):
            if item.versions.count() == 2:
                break
            time.sleep(0.5)
        else:
            raise AssertionError(
                list(
                    WebhookEvent.objects.values_list(
                        "event_type", "processed", "error_message"
                    )
                )
            )
        assert WebhookEvent.objects.filter(event_type="push", processed=True).exists()
        # Simulate a missed delivery without disabling any hooks.
        item.versions.get(version="v1.0.1").delete()
        item.current_version = "v1.0.0"
        item.save(update_fields=["current_version"])
        call_command("reconcile_gitea", dry_run=True)
        assert item.versions.count() == 1
        call_command("reconcile_gitea")
        call_command("reconcile_gitea")
    item = Material.objects.get()
    assert item.versions.count() == 2
    for version, data in [("v1.0.0", first), ("v1.0.1", second)]:
        sha = item.versions.get(version=version).commit_sha
        assert is_lfs_pointer(git.get_file_info(owner, repo, item.file_path, sha), data)
        assert git.get_media_bytes(owner, repo, item.file_path, sha) == data
        response = client.get(item.get_absolute_url() + "v/" + version + "/")
        assert b"".join(response.streaming_content) == data
    assert (
        b"".join(client.get(item.get_latest_download_url()).streaming_content) == second
    )
    print("Gitea and LFS verified", os.environ["CHECK_PHASE"])


check()
