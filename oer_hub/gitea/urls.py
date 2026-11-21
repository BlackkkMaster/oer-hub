from django.urls import path

from gitea.views import GiteaWebhookView

app_name = "gitea"

urlpatterns = [
    path("webhook/", GiteaWebhookView.as_view(), name="webhook"),
]
