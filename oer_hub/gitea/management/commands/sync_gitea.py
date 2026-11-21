from django.core.management.base import BaseCommand

from gitea.services import sync_all_courses


class Command(BaseCommand):
    help = "Synchronize courses and releases with Gitea"

    def handle(self, *args, **options):
        stats = sync_all_courses()
        self.stdout.write(
            self.style.SUCCESS(
                f"Synced {stats['courses']} courses, "
                f"{stats['releases']} releases, "
                f"{stats['errors']} errors"
            )
        )
