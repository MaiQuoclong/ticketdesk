from django.contrib.auth import logout
from django.http import HttpRequest, HttpResponse, JsonResponse


class ActiveUserMiddleware:
    """Đăng xuất ngay phiên web của tài khoản vừa bị khoá (is_active=False)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and not user.is_active:
            logout(request)
        return self.get_response(request)


class RejectNullByteMiddleware:
    """Chặn ký tự NUL (0x00) trên REST API để tránh lỗi 500 trên PostgreSQL."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if request.path.startswith("/api/"):
            if self._has_null_in_query(request) or self._has_null_in_body(request):
                return JsonResponse(
                    {"detail": "Dữ liệu chứa ký tự không hợp lệ.", "code": "invalid_input"},
                    status=400,
                )
        return self.get_response(request)

    @staticmethod
    def _has_null_in_query(request: HttpRequest) -> bool:
        for values in request.GET.lists():
            if "\x00" in values[0]:
                return True
            if any("\x00" in item for item in values[1]):
                return True
        return False

    @staticmethod
    def _has_null_in_body(request: HttpRequest) -> bool:
        content_type = (request.content_type or "").lower()
        if not content_type.startswith(("application/json", "application/x-www-form-urlencoded")):
            return False
        body = request.body
        lower = body.lower()
        if b"\x00" in body or b"\\u0000" in lower:
            return True
        if content_type.startswith("application/x-www-form-urlencoded"):
            return b"%00" in lower
        return False
