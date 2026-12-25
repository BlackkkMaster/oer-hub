from django.http import JsonResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.cache import never_cache

from catalog.models import Material


@method_decorator(never_cache, name="dispatch")
class PersonalMaterialsView(View):
    """Resolve browser bookmarks against the current public catalog only."""

    def post(self, request):
        values = request.POST.getlist("ids")
        if len(values) > 120 or any(
            not (0 < len(value) <= 18 and value.isascii() and value.isdigit())
            for value in values
        ):
            return JsonResponse({"error": "Некорректный список."}, status=400)
        materials = (
            Material.objects.filter(pk__in=values, discipline__is_published=True)
            .select_related("discipline")
            .only("title", "slug", "semester", "discipline__name", "discipline__slug")
        )
        return JsonResponse(
            {
                str(item.pk): {
                    "title": item.title,
                    "discipline": item.discipline.name,
                    "semester": item.semester,
                    "url": item.get_absolute_url(),
                }
                for item in materials
            }
        )
