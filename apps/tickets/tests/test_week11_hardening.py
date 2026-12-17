import os
import time

import pytest
from django.contrib.messages import get_messages
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from rest_framework.exceptions import Throttled
from rest_framework.test import APIClient

from apps.accounts.views import login_failure_key
from apps.tickets import reports
from apps.tickets.models import Category, Ticket, TicketHistory
from apps.tickets.tasks import cleanup_old_reports
from config.api_exceptions import custom_exception_handler

from .factories import (
    AgentFactory,
    AttachmentFactory,
    CategoryFactory,
    CustomerFactory,
    ManagerFactory,
    TicketFactory,
)

pytestmark = pytest.mark.django_db

CATEGORIES_URL = "tickets:manage_categories"
LOGIN_URL = "accounts:login"
API_LOGIN = "/api/v1/auth/login/"


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture
def manager(client):
    user = ManagerFactory()
    client.force_login(user)
    return user


def _messages(response) -> list[str]:
    return [str(m) for m in get_messages(response.wsgi_request)]


def test_doi_ten_danh_muc_trung_ten_khac_bao_loi_khong_500(client, manager):
    CategoryFactory(name="Mạng")
    other = CategoryFactory(name="Phần cứng")
    response = client.post(
        reverse(CATEGORIES_URL),
        {"action": "update", "category_id": other.pk, "name": "mạng"},
    )
    assert response.status_code == 302
    other.refresh_from_db()
    assert other.name == "Phần cứng"
    assert any("đã tồn tại" in m for m in _messages(response))


def test_doi_ten_danh_muc_giu_nguyen_ten_cua_chinh_no(client, manager):
    cat = CategoryFactory(name="Mạng")
    client.post(
        reverse(CATEGORIES_URL),
        {"action": "update", "category_id": cat.pk, "name": "MẠNG", "description": "mới"},
    )
    cat.refresh_from_db()
    assert cat.name == "MẠNG" and cat.description == "mới"


def test_doi_ten_danh_muc_rong_bao_loi(client, manager):
    cat = CategoryFactory(name="Mạng")
    response = client.post(
        reverse(CATEGORIES_URL), {"action": "update", "category_id": cat.pk, "name": "  "}
    )
    cat.refresh_from_db()
    assert cat.name == "Mạng"
    assert any("không được để trống" in m for m in _messages(response))


@pytest.mark.parametrize("action", ["update", "delete"])
def test_id_danh_muc_sai_dinh_dang_tra_404(client, manager, action):
    response = client.post(
        reverse(CATEGORIES_URL), {"action": action, "category_id": "abc", "name": "X"}
    )
    assert response.status_code == 404
    assert Category.objects.count() == 0


def test_api_dang_nhap_bi_gioi_han_sau_5_lan():
    user = CustomerFactory()
    api = APIClient()
    for _ in range(5):
        api.post(API_LOGIN, {"username": user.username, "password": "sai"}, format="json")
    response = api.post(
        API_LOGIN, {"username": user.username, "password": "matkhau123"}, format="json"
    )
    assert response.status_code == 429
    assert response.json()["code"] == "throttled"
    assert "quá nhiều yêu cầu" in response.json()["detail"]
    assert "Retry-After" in response


def test_api_gioi_han_dang_nhap_tinh_theo_ip_cuoi_cung_qua_proxy(settings):
    user = CustomerFactory()
    api = APIClient()
    rf = {**settings.REST_FRAMEWORK, "NUM_PROXIES": 1}
    with override_settings(REST_FRAMEWORK=rf):
        for _ in range(5):
            api.post(
                API_LOGIN,
                {"username": user.username, "password": "sai"},
                format="json",
                HTTP_X_FORWARDED_FOR="1.1.1.1, 10.0.0.1",
            )
        other_ip = api.post(
            API_LOGIN,
            {"username": user.username, "password": "matkhau123"},
            format="json",
            HTTP_X_FORWARDED_FOR="10.0.0.2",
        )
        spoofed = api.post(
            API_LOGIN,
            {"username": user.username, "password": "matkhau123"},
            format="json",
            HTTP_X_FORWARDED_FOR="9.9.9.9, 10.0.0.1",
        )
    assert other_ip.status_code == 200
    assert spoofed.status_code == 429


def test_web_dang_nhap_sai_5_lan_bi_khoa_tam(client):
    user = CustomerFactory()
    url = reverse(LOGIN_URL)
    for _ in range(5):
        response = client.post(url, {"username": user.username, "password": "sai"})
        assert response.status_code == 200
    response = client.post(url, {"username": user.username, "password": "matkhau123"})
    assert response.status_code == 429
    assert "quá nhiều lần" in response.content.decode()
    assert "_auth_user_id" not in client.session


def test_web_dang_nhap_dung_xoa_bo_dem_loi(client):
    user = CustomerFactory()
    url = reverse(LOGIN_URL)
    for _ in range(3):
        client.post(url, {"username": user.username, "password": "sai"})
    response = client.post(url, {"username": user.username, "password": "matkhau123"})
    assert response.status_code == 302
    assert cache.get(login_failure_key(response.wsgi_request)) is None


def test_xoa_tep_dinh_kem_qua_api_xoa_ca_tep_tren_o_dia(
    django_capture_on_commit_callbacks,
):
    attachment = AttachmentFactory()
    path = attachment.file.path
    assert os.path.exists(path)
    api = APIClient()
    api.force_authenticate(ManagerFactory())
    with django_capture_on_commit_callbacks(execute=True):
        response = api.delete(f"/api/v1/attachments/{attachment.pk}/")
    assert response.status_code == 204
    assert not os.path.exists(path)


def test_xoa_ticket_xoa_ca_tep_dinh_kem(django_capture_on_commit_callbacks):
    attachment = AttachmentFactory()
    path = attachment.file.path
    with django_capture_on_commit_callbacks(execute=True):
        attachment.ticket.delete()
    assert not os.path.exists(path)


def test_don_tep_bao_cao_cu(settings):
    folder = reports.report_path("x").parent
    folder.mkdir(parents=True)
    old = folder / "cu.xlsx"
    new = folder / "moi.xlsx"
    other = folder / "ghi_chu.txt"
    for f in (old, new, other):
        f.write_bytes(b"x")
    two_days_ago = time.time() - 48 * 3600
    os.utime(old, (two_days_ago, two_days_ago))
    os.utime(other, (two_days_ago, two_days_ago))
    assert cleanup_old_reports.delay(24).get() == 1
    assert not old.exists() and new.exists() and other.exists()


def test_don_tep_bao_cao_khi_chua_co_thu_muc():
    assert reports.delete_old_reports(24) == 0


def test_lich_chay_don_bao_cao_hang_ngay(settings):
    entry = settings.CELERY_BEAT_SCHEDULE["cleanup-old-reports-daily"]
    assert entry["task"] == "apps.tickets.tasks.cleanup_old_reports"


def _form_data(ticket: Ticket, **changes) -> dict:
    data = {
        "title": ticket.title,
        "category": ticket.category_id,
        "priority": ticket.priority,
        "description": ticket.description,
    }
    data.update(changes)
    return data


def test_sua_ticket_qua_web_ghi_lich_su_cac_truong_thay_doi(client):
    customer = CustomerFactory()
    client.force_login(customer)
    ticket = TicketFactory(created_by=customer, priority=Ticket.Priority.LOW, title="Máy in hỏng")
    new_cat = CategoryFactory(name="Thiết bị")
    response = client.post(
        reverse("tickets:edit", kwargs={"pk": ticket.pk}),
        _form_data(
            ticket, title="Máy in hỏng giấy", priority=Ticket.Priority.HIGH, category=new_cat.pk
        ),
    )
    assert response.status_code == 302
    rows = {h.field: (h.old_value, h.new_value, h.actor) for h in ticket.histories.all()}
    assert rows["Tiêu đề"] == ("Máy in hỏng", "Máy in hỏng giấy", customer)
    assert rows["Độ ưu tiên"] == ("Thấp", "Cao", customer)
    assert rows["Danh mục"][1] == "Thiết bị"
    assert "Mô tả" not in rows


def test_luu_ticket_khong_doi_gi_khong_ghi_lich_su(client):
    customer = CustomerFactory()
    client.force_login(customer)
    ticket = TicketFactory(created_by=customer)
    client.post(reverse("tickets:edit", kwargs={"pk": ticket.pk}), _form_data(ticket))
    assert not TicketHistory.objects.filter(ticket=ticket).exists()


def test_sua_ticket_qua_api_ghi_lich_su():
    agent = AgentFactory()
    ticket = TicketFactory(description="Mô tả cũ")
    api = APIClient()
    api.force_authenticate(agent)
    response = api.patch(
        f"/api/v1/tickets/{ticket.pk}/", {"description": "Mô tả mới"}, format="json"
    )
    assert response.status_code == 200
    history = TicketHistory.objects.get(ticket=ticket)
    assert (history.field, history.old_value, history.new_value, history.actor) == (
        "Mô tả",
        "Mô tả cũ",
        "Mô tả mới",
        agent,
    )


def test_loi_429_khong_co_thoi_gian_cho():
    response = custom_exception_handler(Throttled(), {})
    assert response is not None and response.status_code == 429
    assert response.data == {
        "detail": "Bạn gửi quá nhiều yêu cầu. Vui lòng thử lại sau ít phút.",
        "code": "throttled",
    }


def test_dem_dang_nhap_sai_khi_khoa_vua_het_han(client, monkeypatch):
    def expired(*args, **kwargs):
        raise ValueError

    monkeypatch.setattr(cache, "incr", expired)
    response = client.post(reverse(LOGIN_URL), {"username": "khongco", "password": "sai"})
    assert cache.get(login_failure_key(response.wsgi_request)) == 1


def test_xoa_tep_dinh_kem_khong_co_tep_khong_loi(django_capture_on_commit_callbacks):
    attachment = AttachmentFactory(file="")
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        attachment.delete()
    assert callbacks == []
