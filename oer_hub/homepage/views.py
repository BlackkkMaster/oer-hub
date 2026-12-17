from catalog.models import Discipline
from core.mixins import TitleMixin
from django.views.generic import TemplateView


class HomeView(TitleMixin, TemplateView):
    template_name = "homepage/index.html"
    title = "Кафедральный репозиторий образовательных ресурсов"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["latest_disciplines"] = (
            Discipline.objects.filter(is_published=True)
            .prefetch_related("materials")
            .order_by("-created_at")[:6]
        )
        return context
