from django.urls import path

from catalog.views import (
    CourseCreateView,
    CourseDetailView,
    CourseListView,
    CourseUpdateView,
    MaterialCreateView,
    MaterialDeleteView,
    ReleaseCreateView,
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
        "<slug:slug>/materials/<int:pk>/delete/",
        MaterialDeleteView.as_view(),
        name="material_delete",
    ),
    path(
        "<slug:slug>/releases/create/",
        ReleaseCreateView.as_view(),
        name="release_create",
    ),
]
