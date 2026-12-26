import re

from django import forms
from django.core.paginator import Paginator
from django.db import connection
from django.db.models import Case, F, Q, When
from django.utils.html import format_html, format_html_join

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
    exact = (
        Q(title__iregex=f"^{re.escape(query)}$")
        if connection.vendor == "sqlite"
        else Q(title__iexact=query)
    )
    relevance = Case(
        When(exact, then=0),
        When(title, then=1),
        When(tag, then=2),
        default=3,
    )
    return materials.filter(matches).order_by(
        relevance, F("semester").asc(nulls_last=True), "title_sort", "pk"
    )


def excerpt_pattern(query):
    if not query:
        return None
    # Prefer the literal phrase, then whole inflected words. All input is literal.
    roots = sorted(
        {word for word in stems(query) if len(word) >= 3}, key=len, reverse=True
    )
    alternatives = [re.escape(query)]
    if roots:
        prefixes = "|".join(re.escape(root).replace("е", "[её]") for root in roots)
        alternatives.append(rf"\b(?:{prefixes})\w*")
    return re.compile("(" + "|".join(alternatives) + ")", re.IGNORECASE)


def excerpt(material, query, pattern):
    if not pattern:
        return material.description[:200]
    for text in (material.search_text, material.description):
        match = re.search(re.escape(query), text, re.IGNORECASE) or pattern.search(text)
        if not match:
            continue
        start = max(0, match.start() - 70)
        end = min(len(text), match.start() + 260, match.end() + 100)
        # Trim partial words at the edges without dropping the actual match.
        if start:
            space = text.find(" ", start, match.start())
            if space != -1:
                start = space + 1
        if end < len(text):
            space = text.rfind(" ", match.end(), end)
            if space != -1:
                end = space
        snippet = " ".join(text[start:end].split())
        pieces = pattern.split(snippet)
        return format_html(
            "{}{}{}",
            "…" if start else "",
            format_html_join(
                "",
                "{}",
                (
                    (format_html("<mark>{}</mark>", part) if i % 2 else part,)
                    for i, part in enumerate(pieces)
                ),
            ),
            "…" if end < len(text) else "",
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
        materials = materials.order_by(
            F("semester").asc(nulls_last=True), "title_sort", "pk"
        )

    results = (
        materials.select_related("discipline")
        .prefetch_related("tags", "versions")
        .defer("search_terms")
    )
    if not query:
        results = results.defer("search_text")
    page = Paginator(results, 12).get_page(params.get("page"))
    pattern = excerpt_pattern(query)
    for material in page.object_list:
        material.excerpt = excerpt(material, query, pattern)
    context.update(query=query, materials=page, filtered=bool(discipline or semester))
    return context
