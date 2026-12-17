from django.urls import path

from users.views import (
    AdminLoginView,
    OAuthCallbackView,
    ProfileView,
    SignupView,
    UserLoginView,
    UserLogoutView,
)

app_name = "users"

urlpatterns = [
    path("login/", UserLoginView.as_view(), name="login"),
    path("login/callback/", OAuthCallbackView.as_view(), name="oauth_callback"),
    path("admin-login/", AdminLoginView.as_view(), name="admin_login"),
    path("logout/", UserLogoutView.as_view(), name="logout"),
    path("signup/", SignupView.as_view(), name="signup"),
    path("profile/", ProfileView.as_view(), name="profile"),
]
