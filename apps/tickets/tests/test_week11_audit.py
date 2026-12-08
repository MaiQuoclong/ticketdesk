from datetime import date, timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APIClient

from apps.accounts.models import RefreshToken, User
from apps.tickets import reports, services, tasks
from apps.tickets.models import Attachment, Comment, Ticket
from apps.tickets.tests.factories import (
    AgentFactory,
    CategoryFactory,
    CommentFactory,
    CustomerFactory,
    ManagerFactory,
    TicketFactory,
)
from apps.tickets.validators import MAX_FILES_PER_TICKET, safe_original_name

pytestmark = pytest.mark.django_db

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def _png(name: str = "anh.png") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, PNG_BYTES, content_type="image/png")


def _api(user: User) -> APIClient:
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def test_deactivated_user_is_logged_out_immediately_on_web(client):
    user = AgentFactory()
    client.force_login(user)
    assert client.get(reverse("tickets:list")).status_code == 200

    user.is_active = False
    user.save(update_fields=["is_active"])

    response = client.get(reverse("tickets:list"))
    assert response.status_code == 302
    assert reverse("accounts:login") in response.url


def test_deactivating_or_changing_role_revokes_refresh_tokens():
    user = AgentFactory()
    token1 = RefreshToken.objects.create(
        user=user,
        token="tok-deactivate-1",
        expires_at=timezone.now() + timedelta(days=7),
    )
    user.is_active = False
    user.save(update_fields=["is_active"])
    token1.refresh_from_db()
    assert token1.is_revoked is True

    user.is_active = True
    user.save(update_fields=["is_active"])
    token2 = RefreshToken.objects.create(
        user=user,
        token="tok-role-change-2",
        expires_at=timezone.now() + timedelta(days=7),
    )
    user.role = User.Role.CUSTOMER
    user.save(update_fields=["role"])
    token2.refresh_from_db()
    assert token2.is_revoked is True


def test_manager_cannot_edit_closed_ticket_or_comments_in_admin(client):
    manager = ManagerFactory(is_staff=True)
    closed = TicketFactory(category=CategoryFactory(), status=Ticket.Status.CLOSED)
    comment = CommentFactory(ticket=closed, author=CustomerFactory(), content="Bình luận gốc")
    client.force_login(manager)

    assert (
        client.post(
            reverse("admin:tickets_ticket_change", args=[closed.pk]),
            {"title": "Sửa lén", "status": Ticket.Status.NEW},
        ).status_code
        == 403
    )
    assert (
        client.post(
            reverse("admin:tickets_ticket_delete", args=[closed.pk]), {"post": "yes"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            reverse("admin:tickets_comment_change", args=[comment.pk]),
            {"content": "Đã sửa"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            reverse("admin:tickets_comment_delete", args=[comment.pk]), {"post": "yes"}
        ).status_code
        == 403
    )


def test_excel_report_neutralizes_formula_injection_and_blocks_path_traversal(tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path
    cat = CategoryFactory(name="=SUM(A1:A2)")
    TicketFactory(title="=CMD|' /C calc'!A0", category=cat)
    today = date.today()

    path, rows = reports.build_tickets_report(today, today, "safe.xlsx")
    assert rows == 1
    ws = load_workbook(path).active
    assert ws is not None
    assert ws["B2"].value == "'=CMD|' /C calc'!A0"
    assert ws["C2"].value == "'=SUM(A1:A2)"

    with pytest.raises(ValueError):
        reports.report_path("../escape.xlsx")


def test_agent_cannot_close_ticket_via_web_and_closed_hidden_from_dropdown(client):
    agent = AgentFactory()
    ticket = TicketFactory(category=CategoryFactory(), status=Ticket.Status.RESOLVED)
    client.force_login(agent)

    detail = client.get(reverse("tickets:detail", args=[ticket.pk]))
    assert 'value="closed"' not in detail.content.decode()

    resp = client.post(
        reverse("tickets:change_status", args=[ticket.pk]),
        {"status": Ticket.Status.CLOSED},
        follow=True,
    )
    ticket.refresh_from_db()
    assert ticket.status == Ticket.Status.RESOLVED
    assert "Chỉ Quản lý mới có quyền đóng ticket." in resp.content.decode()


def test_agent_can_retrieve_customer_attachment_via_api_but_cannot_delete():
    customer = CustomerFactory()
    agent = AgentFactory()
    ticket = TicketFactory(created_by=customer, category=CategoryFactory())
    att = Attachment.objects.create(
        ticket=ticket,
        uploaded_by=customer,
        file=_png("c.png"),
        original_name="c.png",
        size=len(PNG_BYTES),
    )

    api = _api(agent)
    assert api.get(f"/api/v1/attachments/{att.pk}/").status_code == 200
    assert api.delete(f"/api/v1/attachments/{att.pk}/").status_code == 403


def test_total_attachments_per_ticket_enforced_across_web_and_api(client):
    customer = CustomerFactory()
    ticket = TicketFactory(created_by=customer, category=CategoryFactory())
    client.force_login(customer)

    upload_url = reverse("tickets:upload", args=[ticket.pk])
    for i in range(MAX_FILES_PER_TICKET):
        client.post(upload_url, {"attachments": [_png(f"f{i}.png")]})
    assert ticket.attachments.count() == MAX_FILES_PER_TICKET

    resp_web = client.post(upload_url, {"attachments": [_png("extra.png")]}, follow=True)
    assert ticket.attachments.count() == MAX_FILES_PER_TICKET
    assert f"tối đa {MAX_FILES_PER_TICKET} tệp" in resp_web.content.decode()

    resp_api = _api(customer).post(
        f"/api/v1/tickets/{ticket.pk}/attachments/",
        {"file": _png("extra_api.png")},
        format="multipart",
    )
    assert resp_api.status_code == 400
    assert resp_api.data["code"] == "max_attachments_exceeded"


def test_long_attachment_filename_is_truncated_safely():
    long_name = "a" * 280 + ".png"
    cleaned = safe_original_name(long_name)
    assert len(cleaned) <= 255
    assert cleaned.endswith(".png")


def test_api_rejects_null_byte_in_query_and_json_body():
    manager = ManagerFactory()
    api = _api(manager)

    resp_q = api.get("/api/v1/tickets/?search=abc%00def")
    assert resp_q.status_code == 400

    resp_body = APIClient().post(
        "/api/v1/auth/login/",
        {"username": "admin\x00", "password": "x"},
        format="json",
    )
    assert resp_body.status_code == 400


def test_xff_spoofing_cannot_bypass_web_or_api_login_lockout(client, settings):
    user = CustomerFactory()
    login_url = reverse("accounts:login")
    for idx in range(settings.LOGIN_FAILURE_LIMIT):
        client.post(
            login_url,
            {"username": user.username, "password": "sai"},
            HTTP_X_FORWARDED_FOR=f"10.0.0.{idx + 1}",
        )
    locked = client.post(
        login_url,
        {"username": user.username, "password": "matkhau123"},
        HTTP_X_FORWARDED_FOR="10.0.0.99",
    )
    assert locked.status_code == 429

    api = APIClient()
    for idx in range(6):
        resp = api.post(
            "/api/v1/auth/login/",
            {"username": user.username, "password": "sai"},
            format="json",
            HTTP_X_FORWARDED_FOR=f"198.51.100.{idx + 1}",
        )
    assert resp.status_code == 429


def test_assign_ticket_service_rejects_inactive_agent():
    manager = ManagerFactory()
    locked_agent = AgentFactory(is_active=False)
    ticket = TicketFactory(category=CategoryFactory())

    with pytest.raises(services.TicketServiceError):
        services.assign_ticket(ticket=ticket, agent=locked_agent, actor=manager)


def test_superuser_with_customer_role_still_sees_all_tickets_and_can_post_internal_note(client):
    admin_user = User.objects.create_superuser("su_edge", "su@example.com", "MatKhauManh!2026")
    admin_user.role = User.Role.CUSTOMER
    admin_user.save(update_fields=["role"])
    other_ticket = TicketFactory(created_by=CustomerFactory(), category=CategoryFactory())

    client.force_login(admin_user)
    assert client.get(reverse("tickets:detail", args=[other_ticket.pk])).status_code == 200
    assert _api(admin_user).get(f"/api/v1/tickets/{other_ticket.pk}/").status_code == 200

    comment = services.add_comment(
        ticket=other_ticket, author=admin_user, content="Ghi chú admin", is_internal=True
    )
    assert isinstance(comment, Comment)
    assert comment.is_internal is True


def test_login_page_hides_demo_credentials_when_debug_false(client, settings):
    settings.DEBUG = False
    resp = client.get(reverse("accounts:login"))
    assert "matkhau123" not in resp.content.decode()


def test_webhook_rejects_non_http_scheme(settings):
    settings.WEBHOOK_URL = "file:///etc/passwd"
    ticket = TicketFactory(category=CategoryFactory())
    assert (
        tasks.send_webhook("ticket.status_changed", str(ticket.pk), "evt-bad", "new", "closed") == 0
    )


def test_api_rejects_null_byte_in_urlencoded_and_multipart():
    manager = ManagerFactory()
    resp_form = APIClient().post(
        "/api/v1/auth/login/",
        data="username=admin%00&password=x",
        content_type="application/x-www-form-urlencoded",
    )
    assert resp_form.status_code == 400

    cat = CategoryFactory()
    resp_mp = _api(manager).post(
        "/api/v1/tickets/",
        {"title": "Loi\x00ticket", "description": "Mo ta", "category": str(cat.pk)},
        format="multipart",
    )
    assert resp_mp.status_code == 400


def test_manager_cannot_delete_closed_ticket_via_api_or_admin_bulk(client):
    manager = ManagerFactory(is_staff=True)
    closed = TicketFactory(category=CategoryFactory(), status=Ticket.Status.CLOSED)

    resp_api = _api(manager).delete(f"/api/v1/tickets/{closed.pk}/")
    assert resp_api.status_code == 409
    assert resp_api.data["code"] == "ticket_closed"
    assert Ticket.objects.filter(pk=closed.pk).exists()

    client.force_login(manager)
    client.post(
        reverse("admin:tickets_ticket_changelist"),
        {"action": "delete_selected", "_selected_action": [str(closed.pk)], "post": "yes"},
    )
    assert Ticket.objects.filter(pk=closed.pk).exists()


def test_manager_comment_add_in_admin_only_allows_self_as_author(client):
    manager = ManagerFactory(is_staff=True)
    other = CustomerFactory()
    client.force_login(manager)
    response = client.get(reverse("admin:tickets_comment_add"))
    assert response.status_code == 200
    qs = response.context["adminform"].form.fields["author"].queryset
    assert list(qs) == [manager]
    assert other not in qs


def test_superuser_with_customer_role_sees_internal_comments_via_api():
    admin_user = User.objects.create_superuser("su_comm", "suc@example.com", "MatKhauManh!2026")
    admin_user.role = User.Role.CUSTOMER
    admin_user.save(update_fields=["role"])
    ticket = TicketFactory(created_by=CustomerFactory(), category=CategoryFactory())
    CommentFactory(ticket=ticket, author=AgentFactory(), content="Nội bộ", is_internal=True)

    resp = _api(admin_user).get(f"/api/v1/tickets/{ticket.pk}/comments/")
    assert resp.status_code == 200
    assert len(resp.data) == 1
    assert resp.data[0]["is_internal"] is True
