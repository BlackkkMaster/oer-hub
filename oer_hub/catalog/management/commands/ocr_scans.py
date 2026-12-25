from io import BytesIO
from shutil import which
from subprocess import SubprocessError

from django.core.management.base import BaseCommand, CommandError
from django.http import Http404
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from catalog.models import Material
from catalog.ocr import recognize_page
from catalog.search_terms import indexed_terms
from catalog.text_extract import MAX_INDEX_BYTES, MAX_INDEX_CHARS
from catalog.tools import read_version


class Command(BaseCommand):
    help = "Распознать PDF без текстового слоя в текущих версиях."

    def add_arguments(self, parser):
        parser.add_argument("--discipline")
        parser.add_argument("--material", type=int)
        parser.add_argument("--max-pages", type=int, default=80)

    def handle(self, *args, **options):
        for program in ("pdftoppm", "tesseract"):
            if not which(program):
                raise CommandError(f"Для распознавания нужен {program}.")
        items = Material.objects.all()
        if options["discipline"]:
            items = items.filter(discipline__slug=options["discipline"])
        if options["material"]:
            items = items.filter(pk=options["material"])
        done = errors = 0
        for item in items.prefetch_related("versions").iterator(chunk_size=20):
            if (
                item.search_text.strip()
                or item.extension != "PDF"
                or not item.latest_version
            ):
                continue
            try:
                data = read_version(item.latest_version, MAX_INDEX_BYTES)
                count = len(PdfReader(BytesIO(data)).pages)
                if count > options["max_pages"]:
                    self.stderr.write(f"Пропуск {item.pk}. Страниц {count}.")
                    continue
                text = "\n".join(recognize_page(data, n + 1) for n in range(count))
            except (SubprocessError, OSError, Http404, ValueError, PdfReadError) as exc:
                self.stderr.write(f"Ошибка OCR материала {item.pk}. {exc}")
                errors += 1
                continue
            text = text[:MAX_INDEX_CHARS].strip()
            if text:
                done += Material.objects.filter(
                    pk=item.pk,
                    current_version=item.current_version,
                    search_text=item.search_text,
                    title=item.title,
                    description=item.description,
                ).update(
                    search_text=text,
                    search_terms=indexed_terms(item.title, item.description, text),
                )
        self.stdout.write(f"Распознано материалов: {done}")
        if errors:
            raise CommandError(f"Ошибок OCR: {errors}")
