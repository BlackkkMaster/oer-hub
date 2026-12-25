from catalog.models import Discipline, MaterialVersion
from core.mixins import TitleMixin
from django.db.models import Count, Q
from django.views.generic import TemplateView


class HomeView(TitleMixin, TemplateView):
    template_name = "homepage/index.html"
    title = "Кафедральный репозиторий образовательных ресурсов"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["disciplines"] = (
            Discipline.objects.filter(is_published=True)
            .annotate(
                material_count=Count(
                    "materials", filter=Q(materials__deleted_at__isnull=True)
                )
            )
            .filter(material_count__gt=0)
            .order_by("name", "pk")[:6]
        )
        context["updates"] = (
            MaterialVersion.objects.filter(
                material__discipline__is_published=True,
                material__deleted_at__isnull=True,
            )
            .select_related("material__discipline", "created_by")
            .defer("material__search_text", "material__search_terms")
            .order_by("-created_at", "-pk")[:5]
        )
        return context
