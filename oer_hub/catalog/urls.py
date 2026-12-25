from django.urls import path

from catalog.batch import MaterialBatchView
from catalog.personal import PersonalMaterialsView
from catalog.tools import (
    ActivityView,
    ArchiveView,
    CompareView,
    QrView,
    RestoreView,
    TrashView,
)
from catalog.views import (
    DisciplineCreateView,
    DisciplineDeleteView,
    DisciplineDetailView,
    DisciplineListView,
    DisciplineUpdateView,
    MaterialCreateView,
    MaterialDeleteView,
    MaterialDetailView,
    MaterialLatestDownloadView,
    MaterialMetadataView,
    MaterialPreviewView,
    MaterialVersionCreateView,
    MaterialVersionDownloadView,
    SearchView,
)

app_name = "catalog"

urlpatterns = [
    path(
        "personal/materials/",
        PersonalMaterialsView.as_view(),
        name="personal_materials",
    ),
    path(
        "<slug:slug>/materials/batch/upload/",
        MaterialBatchView.as_view(),
        name="material_batch",
    ),
    path("<slug:slug>/trash/", TrashView.as_view(), name="trash"),
    path("<slug:slug>/activity/", ActivityView.as_view(), name="activity"),
    path("<slug:slug>/archive/", ArchiveView.as_view(), name="archive"),
    path("<slug:slug>/materials/<slug:material_slug>/qr/", QrView.as_view(), name="qr"),
    path(
        "<slug:slug>/materials/<slug:material_slug>/compare/<str:version>/",
        CompareView.as_view(),
        name="compare",
    ),
    path(
        "<slug:slug>/materials/<slug:material_slug>/restore/<str:version>/",
        RestoreView.as_view(),
        name="restore",
    ),
    path("", DisciplineListView.as_view(), name="discipline_list"),
    path("search/", SearchView.as_view(), name="search"),
    path("create/", DisciplineCreateView.as_view(), name="discipline_create"),
    path("<slug:slug>/", DisciplineDetailView.as_view(), name="discipline_detail"),
    path("<slug:slug>/edit/", DisciplineUpdateView.as_view(), name="discipline_edit"),
    path(
        "<slug:slug>/delete/", DisciplineDeleteView.as_view(), name="discipline_delete"
    ),
    path(
        "<slug:slug>/materials/upload/",
        MaterialCreateView.as_view(),
        name="material_upload",
    ),
    path(
        "<slug:slug>/materials/<slug:material_slug>/",
        MaterialDetailView.as_view(),
        name="material_detail",
    ),
    path(
        "<slug:slug>/materials/<slug:material_slug>/edit/",
        MaterialMetadataView.as_view(),
        name="material_edit",
    ),
    path(
        "<slug:slug>/materials/<slug:material_slug>/latest/",
        MaterialLatestDownloadView.as_view(),
        name="material_latest",
    ),
    path(
        "<slug:slug>/materials/<slug:material_slug>/preview/",
        MaterialPreviewView.as_view(),
        name="material_preview",
    ),
    path(
        "<slug:slug>/materials/<slug:material_slug>/versions/new/",
        MaterialVersionCreateView.as_view(),
        name="material_version_create",
    ),
    path(
        "<slug:slug>/materials/<slug:material_slug>/v/<str:version>/",
        MaterialVersionDownloadView.as_view(),
        name="material_version_download",
    ),
    path(
        "<slug:slug>/materials/<int:pk>/delete/",
        MaterialDeleteView.as_view(),
        name="material_delete",
    ),
]
