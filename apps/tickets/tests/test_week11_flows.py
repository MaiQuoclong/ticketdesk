import importlib
import io
import zipfile

import pytest
from django.apps import apps as global_apps
from django.contrib.messages import get_messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.tickets.models import Category, Ticket
from apps.tickets.services import change_ticket_status

from .factories import (
    AgentFactory,
    CategoryFactory,
    CustomerFactory,
    ManagerFactory,
    TicketFactory,
)

pytestmark = pytest.mark.django_db

USERS_URL = "tickets:manage_users"
CATEGORIES_URL = "tickets:manage_categories"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 16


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


def test_quan_ly_khong_gan_duoc_nhan_vien_da_khoa_tren_web(client, manager):
    inactive = AgentFactory(is_active=False)
    ticket = TicketFactory()
    response = client.post(
        reverse("tickets:assign", kwargs={"pk": ticket.pk}), {"agent_id": str(inactive.pk)}
    )
    ticket.refresh_from_db()
    assert ticket.assignee is None
    assert any("hợp lệ" in m for m in _messages(response))


def test_quan_ly_khong_gan_duoc_nhan_vien_da_khoa_qua_api(manager):
    inactive = AgentFactory(is_active=False)
    ticket = TicketFactory()
    api = APIClient()
    api.force_authenticate(manager)
    response = api.post(
        f"/api/v1/tickets/{ticket.pk}/assign/",
        {"agent_id": str(inactive.pk)},
        format="json",
    )
    ticket.refresh_from_db()
    assert response.status_code == 404
    assert ticket.assignee is None


def test_createsuperuser_mac_dinh_la_quan_ly_va_thay_moi_ticket(client):
    admin = User.objects.create_superuser(username="root", email="r@x.vn", password="Mk-2026-manh")
    other = TicketFactory(created_by=CustomerFactory())
    assert admin.role == User.Role.MANAGER
    client.force_login(admin)
    assert client.get(reverse("tickets:detail", kwargs={"pk": other.pk})).status_code == 200
    api = APIClient()
    api.force_authenticate(admin)
    assert api.get("/api/v1/tickets/").json()["count"] == 1


def test_createsuperuser_van_cho_chon_vai_tro_khac():
    admin = User.objects.create_superuser(
        username="root2", email="r2@x.vn", password="Mk-2026-manh", role=User.Role.AGENT
    )
    assert admin.role == User.Role.AGENT


def test_migration_chuyen_superuser_khach_hang_sang_quan_ly():
    module = importlib.import_module("apps.accounts.migrations.0004_superuser_manager_role")
    old = User.objects.create_user(username="cu", password="x", is_superuser=True)
    old.role = User.Role.CUSTOMER
    old.save()
    agent_admin = AgentFactory(is_superuser=True)
    normal = CustomerFactory()
    module.superusers_to_manager(global_apps, None)
    old.refresh_from_db()
    agent_admin.refresh_from_db()
    normal.refresh_from_db()
    assert old.role == User.Role.MANAGER and old.is_staff
    assert agent_admin.role == User.Role.AGENT
    assert normal.role == User.Role.CUSTOMER


def test_tai_khoan_bi_khoa_khong_lam_moi_duoc_token():
    user = CustomerFactory()
    api = APIClient()
    tokens = api.post(
        "/api/v1/auth/login/", {"username": user.username, "password": "matkhau123"}, format="json"
    ).json()
    user.is_active = False
    user.save()
    response = api.post("/api/v1/auth/refresh/", {"refresh": tokens["refresh"]}, format="json")
    assert response.status_code == 401
    assert response.json()["code"] == "token_revoked"


def test_dong_thang_ticket_ghi_thoi_diem_xu_ly():
    ticket = TicketFactory(status=Ticket.Status.IN_PROGRESS)
    change_ticket_status(ticket=ticket, new_status=Ticket.Status.CLOSED, actor=ManagerFactory())
    ticket.refresh_from_db()
    assert ticket.resolved_at is not None


@pytest.mark.parametrize(
    ("username", "expected"),
    [
        ("a b", "chỉ gồm chữ"),
        ("x<script>", "chỉ gồm chữ"),
        ("u" * 151, "tối đa 150"),
    ],
)
def test_tao_tai_khoan_ten_khong_hop_le(client, manager, username, expected):
    response = client.post(
        reverse(USERS_URL),
        {"action": "create_user", "username": username, "password": "Mat-khau-manh-2026"},
    )
    assert not User.objects.filter(username=username).exists()
    assert any(expected in m for m in _messages(response))


def test_tao_tai_khoan_trung_ten_khac_hoa_thuong(client, manager):
    CustomerFactory(username="nguyenvana")
    response = client.post(
        reverse(USERS_URL),
        {"action": "create_user", "username": "NguyenVanA", "password": "Mat-khau-manh-2026"},
    )
    assert User.objects.filter(username__iexact="nguyenvana").count() == 1
    assert any("đã tồn tại" in m for m in _messages(response))


def test_tao_tai_khoan_email_sai(client, manager):
    response = client.post(
        reverse(USERS_URL),
        {
            "action": "create_user",
            "username": "moi01",
            "email": "khong-phai-email",
            "password": "Mat-khau-manh-2026",
        },
    )
    assert not User.objects.filter(username="moi01").exists()
    assert any("không hợp lệ" in m for m in _messages(response))


def test_tao_tai_khoan_hop_le_co_email(client, manager):
    client.post(
        reverse(USERS_URL),
        {
            "action": "create_user",
            "username": "moi02",
            "email": "moi02@ticketdesk.vn",
            "password": "Mat-khau-manh-2026",
        },
    )
    assert User.objects.get(username="moi02").email == "moi02@ticketdesk.vn"


def test_tao_danh_muc_ten_qua_dai(client, manager):
    response = client.post(reverse(CATEGORIES_URL), {"action": "create", "name": "x" * 101})
    assert response.status_code == 302
    assert not Category.objects.exists()
    assert any("tối đa 100" in m for m in _messages(response))


def test_sua_danh_muc_ten_qua_dai(client, manager):
    cat = CategoryFactory(name="Mạng")
    client.post(
        reverse(CATEGORIES_URL), {"action": "update", "category_id": cat.pk, "name": "y" * 101}
    )
    cat.refresh_from_db()
    assert cat.name == "Mạng"


@pytest.mark.parametrize("url_name", ["tickets:list", "tickets:manage_history"])
def test_tim_kiem_co_ky_tu_nul_khong_loi(client, manager, url_name):
    TicketFactory(title="Máy in hỏng")
    response = client.get(reverse(url_name), {"q": "Máy\x00 in"})
    assert response.status_code == 200


def test_tao_danh_muc_co_ky_tu_nul(client, manager):
    client.post(reverse(CATEGORIES_URL), {"action": "create", "name": "Mạ\x00ng"})
    assert Category.objects.filter(name="Mạng").exists()


def test_tep_doi_duoi_png_bi_tu_choi_tren_web(client):
    customer = CustomerFactory()
    client.force_login(customer)
    ticket = TicketFactory(created_by=customer)
    fake = SimpleUploadedFile("anh.png", b"MZ\x90\x00 day la exe", content_type="image/png")
    response = client.post(
        reverse("tickets:upload", kwargs={"pk": ticket.pk}), {"attachments": [fake]}
    )
    assert ticket.attachments.count() == 0
    assert any("không đúng với định dạng" in m for m in _messages(response))


def test_tep_doi_duoi_bi_tu_choi_qua_api():
    ticket = TicketFactory()
    api = APIClient()
    api.force_authenticate(ticket.created_by)
    fake = SimpleUploadedFile("baocao.pdf", b"MZ\x90\x00", content_type="application/pdf")
    response = api.post(
        f"/api/v1/tickets/{ticket.pk}/attachments/", {"file": fake}, format="multipart"
    )
    assert response.status_code == 400
    assert ticket.attachments.count() == 0


def _valid_docx_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", "<w:document/>")
    return buf.getvalue()


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("anh.png", PNG),
        ("anh.jpg", b"\xff\xd8\xff\xe0" + b"0" * 16),
        ("anh.jpeg", b"\xff\xd8\xff\xdb" + b"0" * 16),
        ("tl.pdf", b"%PDF-1.7\n" + b"0" * 16),
        ("tl.docx", _valid_docx_bytes()),
    ],
)
def test_tep_dung_dinh_dang_duoc_chap_nhan(name, content):
    ticket = TicketFactory()
    api = APIClient()
    api.force_authenticate(ticket.created_by)
    upload = SimpleUploadedFile(name, content)
    response = api.post(
        f"/api/v1/tickets/{ticket.pk}/attachments/", {"file": upload}, format="multipart"
    )
    assert response.status_code == 201
