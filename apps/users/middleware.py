from django.contrib.auth.middleware import LoginRequiredMiddleware
from django.http import JsonResponse
from django.shortcuts import resolve_url


class PFLoginRequiredMiddleware(LoginRequiredMiddleware):
    """Все страницы требуют входа. Для AJAX вместо редиректа — 401, чтобы фронтенд перешёл на страницу входа."""

    def handle_no_permission(self, request, view_func):
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            url = resolve_url(self.get_login_url(view_func))
            resp = JsonResponse({"ok": False, "error": "Сессия истекла. Войдите снова.", "login": url}, status=401)
            resp["X-Login-Url"] = url
            return resp
        return super().handle_no_permission(request, view_func)
