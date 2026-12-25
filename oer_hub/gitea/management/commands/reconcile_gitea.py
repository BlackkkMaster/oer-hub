import re

from catalog.models import Discipline, Material
from django.core.management.base import BaseCommand, CommandError

from gitea.services import (
    get_gitea_client,
    get_org_name,
    import_git_file,
    material_path_parts,
)


def snapshot_files(client, owner, repo, ref):
    pending = [""]
    while pending:
        parent = pending.pop()
        for item in client.list_directory(owner, repo, parent, ref):
            name = item["name"]
            if "/" in name or name.startswith(".") or not name:
                continue
            path = f"{parent}/{name}" if parent else name
            if not parent and not re.fullmatch(r"common|sem[1-9][0-9]?", path):
                continue
            if item["type"] == "dir" and len(path) <= 500:
                pending.append(path)
            elif item["type"] == "file" and material_path_parts(path):
                yield path, item.get("last_commit_sha")


class Command(BaseCommand):
    help = "Сверить текущие файлы ветки main с каталогом без удаления записей."

    def add_arguments(self, parser):
        parser.add_argument("--discipline", help="Идентификатор дисциплины")
        parser.add_argument("--dry-run", action="store_true", help="Только проверка")

    def handle(self, *args, **options):
        self.client = get_gitea_client()
        self.owner = get_org_name()
        self.dry_run = options["dry_run"]
        self.errors = 0
        self.changes = 0
        disciplines = Discipline.objects.exclude(git_repository_url="")
        if options["discipline"]:
            disciplines = disciplines.filter(slug=options["discipline"])
            if not disciplines.exists():
                raise CommandError("Дисциплина с подключённым Git не найдена")
        for discipline in disciplines:
            try:
                self.reconcile(discipline)
            except Exception as exc:
                self.report(discipline.slug, exc)
        label = "Планируется версий" if self.dry_run else "Добавлено версий"
        self.stdout.write(f"{label}: {self.changes}")
        if self.errors:
            raise CommandError(f"Ошибок при сверке: {self.errors}")

    def report(self, path, exc):
        self.errors += 1
        self.stderr.write(f"{path}: {exc}")

    def reconcile(self, discipline):
        repo = discipline.slug
        known = {
            m.file_path: m
            for m in Material.all_objects.filter(discipline=discipline)
            .exclude(file_path="")
            .defer("search_text", "search_terms")
            .prefetch_related("versions")
        }
        ref = self.client.main_sha(self.owner, repo)
        for path, sha in snapshot_files(self.client, self.owner, repo, ref):
            current = known.pop(path, None)
            if current and current.deleted_at:
                continue
            try:
                if not sha:
                    info = self.client.get_file_info(self.owner, repo, path, ref)
                    sha = info.get("last_commit_sha")
                if not sha or not re.fullmatch("[0-9a-f]{40,64}", sha):
                    raise ValueError("Нет хэша последнего изменения файла")
                if current and any(v.commit_sha == sha for v in current.versions.all()):
                    continue
                commit = self.client.get_commit(self.owner, repo, sha)
                summary = (
                    commit["commit"]["message"] or "Обновление в Git"
                ).splitlines()[0]
                if self.client.main_sha(self.owner, repo) != ref:
                    raise ValueError("Ветка main изменилась во время сверки")
                self.changes += import_git_file(
                    self.client, discipline, path, sha, summary, dry_run=self.dry_run
                )
            except Exception as exc:
                self.report(f"{repo}/{path}", exc)
        for path, material in known.items():
            if not material.deleted_at:
                self.stderr.write(f"{repo}/{path} отсутствует в Git, запись сохранена")
