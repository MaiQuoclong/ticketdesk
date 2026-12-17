from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.core.cache import cache
from django.core.exceptions import NON_FIELD_ERRORS
from django.http import HttpResponse
from django.urls import reverse
from rest_framework.throttling import BaseThrottle

from .models import User

LOGIN_LOCKED_MESSAGE = "Đăng nhập sai quá nhiều lần. Vui lòng thử lại sau ít phút."


def login_failure_key(request) -> str:
    return f"login-fail:{BaseThrottle().get_ident(request)}"


def login_user_failure_key(request) -> str | None:
    username = (request.POST.get("username") or "").replace("\x00", "").strip().lower()
    if not username:
        return None
    return f"login-fail-user:{username}"


def _failure_keys(request) -> list[str]:
    keys = [login_failure_key(request)]
    user_key = login_user_failure_key(request)
    if user_key:
        keys.append(user_key)
    return keys


def is_login_locked(request) -> bool:
    return any(cache.get(key, 0) >= settings.LOGIN_FAILURE_LIMIT for key in _failure_keys(request))


def record_login_failure(request) -> None:
    for key in _failure_keys(request):
        cache.add(key, 0, settings.LOGIN_FAILURE_WINDOW)
        try:
            cache.incr(key)
        except ValueError:
            cache.set(key, 1, settings.LOGIN_FAILURE_WINDOW)


def reset_login_failures(request) -> None:
    for key in _failure_keys(request):
        cache.delete(key)


def admin_login_view(request, extra_context=None) -> HttpResponse:
    """Trang đăng nhập admin dùng chung giới hạn đăng nhập sai với trang đăng nhập chính."""
    if request.method != "POST":
        return admin.site.login(request, extra_context)
    if is_login_locked(request):
        return HttpResponse(
            LOGIN_LOCKED_MESSAGE, status=429, content_type="text/plain; charset=utf-8"
        )
    response = admin.site.login(request, extra_context)
    form = (getattr(response, "context_data", None) or {}).get("form")
    if form is not None and form.errors:
        record_login_failure(request)
    elif response.status_code == 302:
        reset_login_failures(request)
    return response


class RoleLoginView(auth_views.LoginView):
    template_name = "registration/login.html"
    redirect_authenticated_user = True

    def post(self, request, *args, **kwargs):
        if is_login_locked(request):
            form = self.get_form_class()(request=request)
            form.errors[NON_FIELD_ERRORS] = form.error_class([LOGIN_LOCKED_MESSAGE])
            response = self.render_to_response(self.get_context_data(form=form))
            response.status_code = 429
            return response
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form) -> HttpResponse:
        record_login_failure(self.request)
        return super().form_invalid(form)

    def form_valid(self, form) -> HttpResponse:
        reset_login_failures(self.request)
        return super().form_valid(form)

    def get_default_redirect_url(self):
        user = self.request.user
        if isinstance(user, User) and user.is_manager:
            return reverse("tickets:manage_stats")
        return reverse("tickets:list")
