import re
from contextlib import closing
from difflib import unified_diff
from io import BytesIO
from tempfile import TemporaryFile
from zipfile import ZipFile

import segno
from core.mixins import TeacherRequiredMixin, TitleMixin
from django.contrib import messages
from django.core.files.base import ContentFile
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View
from django.views.generic import TemplateView
from gitea.services import (
    TEXT_EXTENSIONS,
    revision_path_matches,
    upload_material_to_gitea,
)

from catalog.models import CatalogEvent, Material, MaterialVersion
from catalog.text_extract import MAX_INDEX_BYTES, index_local_material
from catalog.validators import next_patch_version
from catalog.views import open_version, record_event, visible_discipline


def selected(request, slug, material_slug):
    discipline = visible_discipline(request, slug)
    return get_object_or_404(Material, discipline=discipline, slug=material_slug)


def read_version(version, limit):
    with closing(open_version(version)) as stream:
        data = stream.read(limit + 1)
        if len(data) > limit:
            raise ValueError
        return data


class TrashView(TeacherRequiredMixin, TitleMixin, TemplateView):
    title = "Корзина"
    template_name = "catalog/trash.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        discipline = visible_discipline(self.request, kwargs["slug"])
        context["discipline"] = discipline
        context["items"] = (
            Material.all_objects.filter(discipline=discipline, deleted_at__isnull=False)
            .defer("search_text", "search_terms")
            .order_by("-deleted_at")
        )
        return context

    @transaction.atomic
    def post(self, request, slug):
        discipline = visible_discipline(request, slug)
        value = request.POST.get("material", "")
        if not re.fullmatch(r"[0-9]{1,18}", value):
            raise Http404
        item = get_object_or_404(
            Material.all_objects.select_for_update(),
            discipline=discipline,
            pk=value,
            deleted_at__isnull=False,
        )
        item.deleted_at = None
        item.save(update_fields=["deleted_at"])
        record_event(request, item, "Возврат из корзины")
        messages.success(request, "Материал восстановлен вместе со всеми версиями.")
        return redirect(item)


class RestoreView(TeacherRequiredMixin, View):
    @transaction.atomic
    def post(self, request, slug, material_slug, version):
        item = get_object_or_404(
            Material.objects.select_for_update(),
            discipline__slug=slug,
            slug=material_slug,
        )
        old = get_object_or_404(item.versions, version=version)
        current = item.latest_version
        if current == old or request.POST.get("current") != current.version:
            messages.warning(request, "Проверьте актуальную версию и повторите выбор.")
            return redirect(item)
        if not revision_path_matches(item.file_path, old.file.name or old.file_path):
            messages.error(
                request,
                "Формат старой версии отличается от файла в Git. "
                "Скачайте её из истории и добавьте как отдельный материал.",
            )
            return redirect(item)
        try:
            content = read_version(old, MAX_INDEX_BYTES)
        except (Http404, OSError, ValueError):
            messages.error(request, "Исходный файл недоступен или превышает 50 МБ.")
            return redirect(item)
        new = MaterialVersion.objects.create(
            material=item,
            version=next_patch_version(current.version),
            file=ContentFile(
                content, name=(old.file.name or old.file_path).rsplit("/", 1)[-1]
            ),
            changelog=f"Восстановлено из {old.version}",
            created_by=request.user,
        )
        item.file = new.file
        item.current_version = new.version
        item.save(update_fields=["file", "current_version", "file_size", "updated_at"])
        index_local_material(item)
        try:
            upload_material_to_gitea(item, new)
        except Exception:
            messages.warning(
                request, "Версия сохранена на сайте. Не удалось обновить Git."
            )
        else:
            messages.success(
                request, f"Версия {old.version} опубликована как {new.version}."
            )
        return redirect(item)


class CompareView(View):
    def get(self, request, slug, material_slug, version):
        item = selected(request, slug, material_slug)
        old = get_object_or_404(item.versions, version=version)
        current = item.latest_version
        try:
            texts = []
            for source in (old, current):
                if source.extension.lower() not in TEXT_EXTENSIONS:
                    raise ValueError
                text = read_version(source, 200_000).decode("utf-8-sig").splitlines()
                if len(text) > 2000:
                    raise ValueError
                texts.append(text)
        except (ValueError, OSError, Http404):
            messages.warning(
                request, "Сравнение доступно для файлов UTF-8 до 200 КБ и 2000 строк."
            )
            return redirect(item)
        lines = list(
            unified_diff(
                *texts, fromfile=old.version, tofile=current.version, lineterm=""
            )
        )
        return render(
            request,
            "catalog/compare.html",
            dict(
                title="Сравнение версий",
                material=item,
                old=old,
                current=current,
                lines=lines,
            ),
        )


class QrView(View):
    def get(self, request, slug, material_slug):
        item = selected(request, slug, material_slug)
        output = BytesIO()
        segno.make_qr(request.build_absolute_uri(item.get_latest_download_url())).save(
            output, kind="png", scale=10
        )
        output.seek(0)
        return FileResponse(
            output, filename=f"{item.slug}.png", as_attachment="download" in request.GET
        )


class ArchiveView(View):
    def get(self, request, slug):
        discipline = visible_discipline(request, slug)
        number = request.GET.get("semester", "")
        if number != "common" and not re.fullmatch("[1-9][0-9]?", number):
            raise Http404
        items = discipline.materials.filter(
            semester=None if number == "common" else int(number)
        )
        if "folder" in request.GET:
            items = items.filter(folder=request.GET["folder"])
        items = list(
            items.defer("search_text", "search_terms").prefetch_related("versions")
        )
        if not items:
            raise Http404
        output = TemporaryFile()
        remaining = 512 * 1024 * 1024
        try:
            with ZipFile(output, "w") as archive:
                for item in items:
                    version = item.latest_version
                    if not version:
                        raise Http404
                    data = read_version(version, min(remaining, MAX_INDEX_BYTES))
                    remaining -= len(data)
                    folder = "/".join(
                        safe(part) for part in item.folder.split("/") if part
                    )
                    filename = f"{safe(item.title)}-{item.pk}"
                    if version.extension:
                        filename += "." + safe(version.extension.lower())
                    archive.writestr(
                        f"{folder}/{filename}" if folder else filename, data
                    )
            output.seek(0)
        except (ValueError, OSError, Http404):
            output.close()
            messages.error(
                request,
                "Архив не создан. Проверьте доступность файлов "
                "или выберите меньшую папку. Лимит архива — 512 МБ.",
            )
            return redirect(discipline)
        if request.method == "GET":
            items_ids = [item.pk for item in items]
            Material.objects.filter(pk__in=items_ids).update(
                downloads_count=F("downloads_count") + 1
            )
        return FileResponse(output, as_attachment=True, filename=f"{slug}-{number}.zip")


def safe(value):
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", value).strip(". ")[:60] or "_"


class ActivityView(TeacherRequiredMixin, View):
    def get(self, request, slug):
        discipline = visible_discipline(request, slug)
        edits = CatalogEvent.objects.filter(discipline=discipline).values_list(
            "created_at", "actor_id", "action", "title"
        )
        uploads = (
            MaterialVersion.objects.filter(material__discipline=discipline)
            .values_list("created_at", "created_by_id", "version", "material__title")
            .order_by()
        )
        events = edits.order_by().union(uploads, all=True).order_by("-created_at")
        page = Paginator(events, 30).get_page(request.GET.get("page"))
        from django.contrib.auth import get_user_model

        authors = get_user_model().objects.in_bulk({row[1] for row in page if row[1]})
        rows = [
            (date, authors.get(actor), label, title)
            for date, actor, label, title in page
        ]
        return render(
            request,
            "catalog/activity.html",
            dict(
                title="Журнал материалов", discipline=discipline, page=page, rows=rows
            ),
        )
