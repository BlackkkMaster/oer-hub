import re

from django import forms
from django.core.paginator import Paginator
from django.db import connection
from django.db.models import Case, Q, When

from catalog.models import Discipline, Material
from catalog.search_terms import stems


class SearchForm(forms.Form):
    q = forms.CharField(
        label="Поисковый запрос",
        required=False,
        max_length=160,
        widget=forms.TextInput(
            attrs={
                "type": "search",
                "class": "form-control",
                "placeholder": "Название, тег или фраза из файла",
            }
        ),
    )
    discipline = forms.ModelChoiceField(
        label="Дисциплина",
        required=False,
        queryset=Discipline.objects.none(),
        to_field_name="slug",
        empty_label="Все дисциплины",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    semester = forms.ChoiceField(
        label="Семестр",
        required=False,
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    def __init__(self, data, disciplines, materials):
        super().__init__(data)
        self.fields["discipline"].queryset = disciplines
        numbers = (
            materials.order_by("semester").values_list("semester", flat=True).distinct()
        )
        self.fields["semester"].choices = [("", "Все семестры")] + [
            (str(n), f"Семестр {n}") if n else ("common", "Общие материалы")
            for n in numbers
        ]


def contains(field, query):
    # SQLite's LIKE only folds ASCII. Django supplies Unicode-aware REGEXP.
    if connection.vendor == "sqlite":
        return Q(**{f"{field}__iregex": re.escape(query)})
    return Q(**{f"{field}__icontains": query})


def search_materials(materials, query):
    title = contains("title", query)
    tag = Q(pk__in=Material.objects.filter(contains("tags__name", query)).values("pk"))
    matches = title | tag | contains("description", query) | contains("folder", query)
    if connection.vendor == "postgresql":
        from django.contrib.postgres.search import SearchQuery, SearchVector

        vector = SearchVector("title", "description", "search_text", config="russian")
        materials = materials.alias(search=vector)
        matches |= Q(search=SearchQuery(query, config="russian"))
    else:
        matches |= Q(search_text__icontains=query)
        stemmed = Q()
        for stem in set(stems(query)):
            stemmed &= Q(search_terms__contains=f" {stem} ")
        matches |= stemmed
    relevance = Case(When(title, then=0), When(tag, then=1), default=2)
    return materials.filter(matches).order_by(relevance, "title", "pk")


def excerpt(material, query):
    text = material.search_text
    if text and query:
        match = re.search(re.escape(query), text, re.IGNORECASE)
        if not match:
            root = max(stems(query), key=len, default="")
            if root:
                match = re.search(re.escape(root), text, re.IGNORECASE)
        if match:
            start = max(0, match.start() - 70)
            end = match.end() + 100
            return (
                ("…" if start else "")
                + " ".join(text[start:end].split())
                + ("…" if end < len(text) else "")
            )
    return material.description[:200]


def search_context(params, *, include_drafts):
    disciplines = Discipline.objects.all()
    materials = Material.objects.all()
    if not include_drafts:
        disciplines = disciplines.filter(is_published=True)
        materials = materials.filter(discipline__is_published=True)
    form = SearchForm(params, disciplines, materials)
    context = {"form": form}
    if not form.is_valid() or not any(form.cleaned_data.values()):
        return context

    query = form.cleaned_data["q"]
    discipline = form.cleaned_data["discipline"]
    semester = form.cleaned_data["semester"]
    if discipline:
        materials = materials.filter(discipline=discipline)
    if semester:
        materials = materials.filter(
            semester=None if semester == "common" else int(semester)
        )
    if query:
        if not discipline and not semester:
            context["disciplines"] = disciplines.filter(
                contains("name", query) | contains("description", query)
            )
        materials = search_materials(materials, query)
    else:
        materials = materials.order_by("semester", "title", "pk")

    results = (
        materials.select_related("discipline")
        .prefetch_related("tags")
        .defer("search_terms")
    )
    page = Paginator(results, 12).get_page(params.get("page"))
    for material in page.object_list:
        material.excerpt = excerpt(material, query)
    context.update(query=query, materials=page, filtered=bool(discipline or semester))
    return context
