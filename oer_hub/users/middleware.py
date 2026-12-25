from django.http import HttpResponseNotFound


class AdminAccessMiddleware:
    """Hide the whole Django admin, including login and slash redirects."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path_info == "/admin" or request.path_info.startswith("/admin/"):
            if not getattr(request.user, "can_access_admin", False):
                return HttpResponseNotFound("Страница не найдена.")
        return self.get_response(request)
