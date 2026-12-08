import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.tickets.models import Attachment, Category, Ticket
from apps.tickets.services import change_ticket_status

from .factories import (
    AgentFactory,
    AttachmentFactory,
    CategoryFactory,
    CustomerFactory,
    ManagerFactory,
    TicketFactory,
)

pytestmark = pytest.mark.django_db

PASSWORD = "Pass12345!x"
ADMIN_LOGIN_URL = "/admin/login/"


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def _api(user) -> APIClient:
    client = APIClient()
    client.force_authenticate(user)
    return client


def _staff_manager() -> User:
    manager = ManagerFactory(is_staff=True)
    manager.set_password(PASSWORD)
    manager.save()
    return manager


def test_sla_qua_han_so_gio_qua_lon_dung_mac_dinh_khong_loi_500():
    response = _api(ManagerFactory()).get("/api/v1/dashboard/sla-overdue/?hours=99999999999999")
    assert response.status_code == 200


def test_sla_qua_han_so_gio_hop_le_van_dung_duoc():
    TicketFactory()
    response = _api(ManagerFactory()).get("/api/v1/dashboard/sla-overdue/?hours=1")
    assert response.status_code == 200


def test_khong_xoa_duoc_tep_cua_ticket_da_dong():
    customer = CustomerFactory()
    ticket = TicketFactory(created_by=customer)
    attachment = AttachmentFactory(ticket=ticket, uploaded_by=customer)
    change_ticket_status(ticket=ticket, new_status=Ticket.Status.CLOSED, actor=ManagerFactory())
    response = _api(customer).delete(f"/api/v1/attachments/{attachment.pk}/")
    assert response.status_code == 409
    assert response.json()["code"] == "ticket_closed"
    assert Attachment.objects.filter(pk=attachment.pk).exists()


def test_xoa_tep_cua_ticket_dang_mo_van_duoc():
    customer = CustomerFactory()
    attachment = AttachmentFactory(ticket=TicketFactory(created_by=customer), uploaded_by=customer)
    response = _api(customer).delete(f"/api/v1/attachments/{attachment.pk}/")
    assert response.status_code == 204


def test_api_tao_danh_muc_trung_ten_khac_hoa_thuong_bi_chan():
    CategoryFactory(name="Mạng")
    response = _api(ManagerFactory()).post("/api/v1/categories/", {"name": " mạng "}, format="json")
    assert response.status_code == 400
    assert Category.objects.count() == 1


def test_api_sua_danh_muc_trung_ten_danh_muc_khac_bi_chan():
    CategoryFactory(name="Mạng")
    other = CategoryFactory(name="Phần cứng")
    response = _api(ManagerFactory()).patch(
        f"/api/v1/categories/{other.pk}/", {"name": "MẠNG"}, format="json"
    )
    assert response.status_code == 400


def test_api_sua_danh_muc_giu_ten_cu_khac_hoa_thuong_van_duoc():
    category = CategoryFactory(name="Mạng")
    response = _api(ManagerFactory()).patch(
        f"/api/v1/categories/{category.pk}/", {"name": "mạng"}, format="json"
    )
    assert response.status_code == 200


def test_dang_nhap_admin_sai_nhieu_lan_bi_khoa(client, settings):
    manager = _staff_manager()
    for _ in range(settings.LOGIN_FAILURE_LIMIT):
        response = client.post(ADMIN_LOGIN_URL, {"username": manager.username, "password": "x"})
        assert response.status_code == 200
    response = client.post(ADMIN_LOGIN_URL, {"username": manager.username, "password": PASSWORD})
    assert response.status_code == 429
    assert "_auth_user_id" not in client.session


def test_dang_nhap_admin_dung_xoa_bo_dem_sai(client):
    manager = _staff_manager()
    client.post(ADMIN_LOGIN_URL, {"username": manager.username, "password": "x"})
    response = client.post(ADMIN_LOGIN_URL, {"username": manager.username, "password": PASSWORD})
    assert response.status_code == 302
    assert cache.get("login-fail:127.0.0.1") is None


def test_trang_dang_nhap_admin_van_hien_thi(client):
    assert client.get(ADMIN_LOGIN_URL).status_code == 200


def test_quan_ly_sua_ticket_trong_admin_chi_chon_nhan_vien_dang_hoat_dong(client):
    manager = _staff_manager()
    active = AgentFactory()
    inactive = AgentFactory(is_active=False)
    customer = CustomerFactory()
    ticket = TicketFactory(created_by=customer)
    client.force_login(manager)
    response = client.get(f"/admin/tickets/ticket/{ticket.pk}/change/")
    assert response.status_code == 200
    choices = set(response.context["adminform"].form.fields["assignee"].queryset)
    assert choices == {active}
    assert inactive not in choices


def test_quan_ly_chon_duoc_nguoi_tao_trong_admin_ma_khong_can_quyen_xem_nguoi_dung(client):
    manager = _staff_manager()
    customer = CustomerFactory()
    client.force_login(manager)
    response = client.get("/admin/tickets/ticket/add/")
    assert response.status_code == 200
    form = response.context["adminform"].form
    assert customer in form.fields["created_by"].queryset
    assert "autocomplete" not in str(form.fields["created_by"].widget.attrs.get("class", ""))
    assert client.get("/admin/tickets/comment/add/").status_code == 200
    assert not manager.has_perm("accounts.view_user")
