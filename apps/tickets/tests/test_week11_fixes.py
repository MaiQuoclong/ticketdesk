import pytest
from django.contrib.messages import get_messages
from django.urls import reverse

from apps.accounts.models import User
from apps.tickets.models import Ticket

from .factories import AgentFactory, CustomerFactory, ManagerFactory, TicketFactory

pytestmark = pytest.mark.django_db

USERS_URL = "tickets:manage_users"


def _messages(response) -> list[str]:
    return [str(m) for m in get_messages(response.wsgi_request)]


@pytest.fixture
def manager(client):
    user = ManagerFactory()
    client.force_login(user)
    return user


def _edit_data(ticket: Ticket) -> dict:
    return {
        "title": "Tiêu đề sửa sau khi đóng",
        "category": ticket.category_id,
        "priority": ticket.priority,
        "description": "Mô tả mới",
    }


@pytest.mark.parametrize("method", ["get", "post"])
def test_khong_sua_duoc_ticket_da_dong(client, method):
    customer = CustomerFactory()
    ticket = TicketFactory(created_by=customer, status=Ticket.Status.CLOSED)
    client.force_login(customer)
    url = reverse("tickets:edit", args=[ticket.pk])
    response = client.get(url) if method == "get" else client.post(url, _edit_data(ticket))
    assert response.status_code == 302
    assert response.url == reverse("tickets:detail", args=[ticket.pk])
    assert any("đã đóng" in m for m in _messages(response))
    ticket.refresh_from_db()
    assert ticket.title != "Tiêu đề sửa sau khi đóng"


def test_trang_chi_tiet_ticket_da_dong_an_nut_sua(client):
    customer = CustomerFactory()
    closed = TicketFactory(created_by=customer, status=Ticket.Status.CLOSED)
    opened = TicketFactory(created_by=customer)
    client.force_login(customer)
    edit_closed = reverse("tickets:edit", args=[closed.pk])
    edit_opened = reverse("tickets:edit", args=[opened.pk])
    assert edit_closed not in client.get(reverse("tickets:detail", args=[closed.pk])).text
    assert edit_opened in client.get(reverse("tickets:detail", args=[opened.pk])).text


def test_sua_ticket_chua_dang_nhap_chuyen_trang_dang_nhap(client):
    ticket = TicketFactory(status=Ticket.Status.CLOSED)
    response = client.get(reverse("tickets:edit", args=[ticket.pk]))
    assert response.status_code == 302
    assert reverse("accounts:login") in response.url


@pytest.mark.parametrize("password", ["123", "12345678", "password", "nv_yeu_pass"])
def test_tao_nguoi_dung_mat_khau_yeu_bi_tu_choi(client, manager, password):
    response = client.post(
        reverse(USERS_URL),
        {"action": "create_user", "username": "nv_yeu", "password": password},
    )
    assert response.status_code == 302
    assert not User.objects.filter(username="nv_yeu").exists()
    assert not any("thành công" in m for m in _messages(response))


def test_doi_vai_tro_dong_bo_is_staff(client, manager):
    url = reverse(USERS_URL)
    target = CustomerFactory()
    client.post(
        url,
        {
            "action": "update_user",
            "user_id": target.pk,
            "role": User.Role.MANAGER,
            "is_active": "on",
        },
    )
    target.refresh_from_db()
    assert target.role == User.Role.MANAGER and target.is_staff

    client.post(
        url,
        {"action": "update_user", "user_id": target.pk, "role": User.Role.AGENT, "is_active": "on"},
    )
    target.refresh_from_db()
    assert target.role == User.Role.AGENT and not target.is_staff


def test_quan_ly_khong_sua_duoc_tai_khoan_superuser(client, manager):
    admin = AgentFactory(is_superuser=True, is_staff=True)
    response = client.post(
        reverse(USERS_URL),
        {"action": "update_user", "user_id": admin.pk, "role": User.Role.CUSTOMER},
    )
    admin.refresh_from_db()
    assert admin.role == User.Role.AGENT and admin.is_active and admin.is_staff
    assert any("Chỉ Admin" in m for m in _messages(response))


def test_superuser_ha_vai_tro_superuser_khac_van_giu_is_staff(client):
    client.force_login(ManagerFactory(is_superuser=True, is_staff=True))
    admin = AgentFactory(is_superuser=True, is_staff=True)
    client.post(
        reverse(USERS_URL),
        {
            "action": "update_user",
            "user_id": admin.pk,
            "role": User.Role.CUSTOMER,
            "is_active": "on",
        },
    )
    admin.refresh_from_db()
    assert admin.role == User.Role.CUSTOMER and admin.is_staff


def test_quan_ly_khong_tu_ha_vai_tro_minh(client, manager):
    client.post(
        reverse(USERS_URL),
        {"action": "update_user", "user_id": manager.pk, "role": User.Role.CUSTOMER},
    )
    manager.refresh_from_db()
    assert manager.role == User.Role.MANAGER and manager.is_staff and manager.is_active


def test_cap_nhat_nguoi_dung_id_sai_tra_404(client, manager):
    response = client.post(
        reverse(USERS_URL), {"action": "update_user", "user_id": "khong-phai-uuid"}
    )
    assert response.status_code == 404
