from django.core.management.base import BaseCommand

from gitea.services import sync_all_disciplines


class Command(BaseCommand):
    help = "Synchronize discipline repositories with Gitea"

    def handle(self, *args, **options):
        stats = sync_all_disciplines()
        self.stdout.write(
            self.style.SUCCESS(
                f"Synced {stats['disciplines']} disciplines, {stats['errors']} errors"
            )
        )
