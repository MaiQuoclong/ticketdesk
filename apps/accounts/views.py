from django.conf import settings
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


class RoleLoginView(auth_views.LoginView):
    template_name = "registration/login.html"
    redirect_authenticated_user = True

    def _is_locked(self) -> bool:
        return cache.get(login_failure_key(self.request), 0) >= settings.LOGIN_FAILURE_LIMIT

    def post(self, request, *args, **kwargs):
        if self._is_locked():
            form = self.get_form_class()(request=request)
            form.errors[NON_FIELD_ERRORS] = form.error_class([LOGIN_LOCKED_MESSAGE])
            response = self.render_to_response(self.get_context_data(form=form))
            response.status_code = 429
            return response
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form) -> HttpResponse:
        key = login_failure_key(self.request)
        cache.add(key, 0, settings.LOGIN_FAILURE_WINDOW)
        try:
            cache.incr(key)
        except ValueError:
            cache.set(key, 1, settings.LOGIN_FAILURE_WINDOW)
        return super().form_invalid(form)

    def form_valid(self, form) -> HttpResponse:
        cache.delete(login_failure_key(self.request))
        return super().form_valid(form)

    def get_default_redirect_url(self):
        user = self.request.user
        if isinstance(user, User) and (user.role == User.Role.MANAGER or user.is_staff):
            return reverse("tickets:manage_stats")
        return reverse("tickets:list")
