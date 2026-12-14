from django.urls import path

from catalog.views import (
    CourseCreateView,
    CourseDetailView,
    CourseListView,
    CourseUpdateView,
    MaterialCreateView,
    MaterialDeleteView,
    MaterialDetailView,
    MaterialLatestDownloadView,
    MaterialVersionCreateView,
    MaterialVersionDownloadView,
    SearchView,
)

app_name = "catalog"

urlpatterns = [
    path("", CourseListView.as_view(), name="course_list"),
    path("search/", SearchView.as_view(), name="search"),
    path("create/", CourseCreateView.as_view(), name="course_create"),
    path("<slug:slug>/", CourseDetailView.as_view(), name="course_detail"),
    path("<slug:slug>/edit/", CourseUpdateView.as_view(), name="course_edit"),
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
        "<slug:slug>/materials/<slug:material_slug>/latest/",
        MaterialLatestDownloadView.as_view(),
        name="material_latest",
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
