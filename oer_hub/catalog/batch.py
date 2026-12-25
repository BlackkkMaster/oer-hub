import logging
from pathlib import Path

from django.contrib import messages
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import redirect
from gitea.services import upload_material_to_gitea

from catalog.forms import MAX_MATERIAL_FILE_SIZE, MaterialForm
from catalog.models import MaterialVersion
from catalog.text_extract import index_local_material
from catalog.views import MaterialCreateView

logger = logging.getLogger(__name__)


class MaterialBatchView(MaterialCreateView):
    template_name = "catalog/material_batch.html"
    title = "Добавить несколько материалов"

    def get_context_data(self, **kwargs):
        return super().get_context_data(max_bytes=MAX_MATERIAL_FILE_SIZE, **kwargs)

    def post(self, request, *args, **kwargs):
        self.object = None
        discipline = self.get_discipline()
        files = request.FILES.getlist("files")
        titles = request.POST.getlist("titles")
        forms = []
        errors = []
        if not files:
            errors.append("Выберите хотя бы один файл.")
        elif titles and len(titles) != len(files):
            errors.append("Проверьте количество файлов и названий.")
        else:
            for index, file in enumerate(files):
                form = MaterialForm(
                    {
                        "title": titles[index] if titles else Path(file.name).stem,
                        "semester": request.POST.get("semester"),
                        "folder": request.POST.get("folder", ""),
                        "license": request.POST.get("license", ""),
                        "current_version": "v1.0.0",
                    },
                    {"file": file},
                )
                if not form.is_valid():
                    for field, issues in form.errors.items():
                        label = form.fields[field].label if field in form.fields else ""
                        errors.append(f"{file.name} — {label}. {' '.join(issues)}")
                forms.append(form)

        # The enhanced form uploads sequentially. Without JS validate the
        # complete multipart request before writing any file.
        wants_json = request.headers.get("Accept") == "application/json"
        if errors:
            if wants_json:
                return JsonResponse({"errors": errors}, status=400)
            return self.render_to_response(
                self.get_context_data(errors=errors, form=MaterialForm(request.POST))
            )

        results = []
        for form in forms:
            material = form.save(commit=False)
            material.discipline = discipline
            material.created_by = request.user
            try:
                with transaction.atomic():
                    material.save()
                    index_local_material(material)
                    version = MaterialVersion.objects.create(
                        material=material,
                        version=material.current_version,
                        file=material.file,
                        file_size=material.file_size,
                        created_by=request.user,
                    )
            except Exception:
                logger.exception("Could not save material")
                if material.file and material.file._committed:
                    material.file.delete(save=False)
                errors.append(f"Не удалось сохранить «{material.title}».")
                continue

            warning = ""
            try:
                upload_material_to_gitea(material, version)
            except Exception:
                logger.exception("Git upload failed for material %s", material.pk)
                warning = (
                    f"«{material.title}» сохранён на сайте. "
                    "Синхронизацию с Git не удалось подтвердить."
                )
            results.append({"url": material.get_absolute_url(), "warning": warning})

        if wants_json:
            return JsonResponse({"results": results, "errors": errors})
        for result in results:
            if result["warning"]:
                messages.warning(request, result["warning"])
        for error in errors:
            messages.error(request, error)
        if results:
            messages.success(request, f"Добавлено материалов — {len(results)}.")
        return redirect(discipline)
