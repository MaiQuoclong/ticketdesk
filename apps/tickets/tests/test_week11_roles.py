import pytest
from rest_framework.test import APIClient

from apps.accounts.models import RefreshToken, User

from .factories import (
    AgentFactory,
    CategoryFactory,
    CustomerFactory,
    ManagerFactory,
    TicketFactory,
)

pytestmark = pytest.mark.django_db

PASSWORD = "Pass12345!x"
MANAGE_URLS = ["/manage/users/", "/manage/stats/", "/manage/history/", "/manage/categories/"]


def _api(user) -> APIClient:
    client = APIClient()
    client.force_authenticate(user)
    return client


def _login_tokens(user) -> dict:
    user.set_password(PASSWORD)
    user.save()
    response = APIClient().post(
        "/api/v1/auth/login/", {"username": user.username, "password": PASSWORD}, format="json"
    )
    assert response.status_code == 200
    return response.json()


@pytest.mark.parametrize("value", ["²", "١", "9" * 25, "abc", "4", "-1"])
def test_loc_uu_tien_gia_tri_la_khong_loi_500(client, value):
    user = CustomerFactory()
    TicketFactory(created_by=user, category=CategoryFactory())
    client.force_login(user)
    response = client.get("/", {"priority": value})
    assert response.status_code == 200
    assert len(response.context["tickets"]) == 1


def test_loc_uu_tien_hop_le_van_loc_dung(client):
    user = CustomerFactory()
    TicketFactory(created_by=user, priority=3)
    TicketFactory(created_by=user, priority=1)
    client.force_login(user)
    response = client.get("/", {"priority": "3"})
    assert [t.priority for t in response.context["tickets"]] == [3]


@pytest.mark.parametrize("value", ["²", "١", "٣"])
def test_sla_qua_han_so_khong_phai_ascii_dung_mac_dinh(value):
    response = _api(ManagerFactory()).get("/api/v1/dashboard/sla-overdue/", {"hours": value})
    assert response.status_code == 200


@pytest.mark.parametrize("factory", [CustomerFactory, AgentFactory])
def test_co_is_staff_nhung_khong_phai_quan_ly_khong_vao_trang_quan_ly(client, factory):
    user = factory(is_staff=True)
    client.force_login(user)
    for url in MANAGE_URLS:
        response = client.get(url)
        assert response.status_code == 302, url
        assert response.url == "/"
    client.post(
        "/manage/users/",
        {"action": "create_user", "username": "leothang", "password": PASSWORD, "role": "manager"},
    )
    assert not User.objects.filter(username="leothang").exists()
    assert "Thống kê" not in client.get("/").content.decode()


def test_co_is_staff_dang_nhap_khong_chuyen_ve_trang_thong_ke(client):
    user = CustomerFactory(is_staff=True)
    user.set_password(PASSWORD)
    user.save()
    response = client.post("/accounts/login/", {"username": user.username, "password": PASSWORD})
    assert response.url == "/"


def test_co_is_staff_khong_xem_duoc_danh_sach_nhan_vien_api():
    response = _api(CustomerFactory(is_staff=True)).get("/api/v1/accounts/agents/")
    assert response.status_code == 403


def test_superuser_vai_tro_nhan_vien_van_gan_duoc_ticket_tren_web(client):
    admin = AgentFactory(is_superuser=True, is_staff=True)
    agent = AgentFactory()
    ticket = TicketFactory(created_by=CustomerFactory())
    client.force_login(admin)
    assert 'name="agent_id"' in client.get(f"/{ticket.pk}/").content.decode()
    client.post(f"/{ticket.pk}/assign/", {"agent_id": str(agent.pk)})
    ticket.refresh_from_db()
    assert ticket.assignee == agent
    for url in MANAGE_URLS:
        assert client.get(url).status_code == 200, url


def test_quan_ly_khong_co_is_staff_van_vao_trang_quan_ly(client):
    client.force_login(ManagerFactory(is_staff=False))
    for url in MANAGE_URLS:
        assert client.get(url).status_code == 200, url


def test_doi_mat_khau_thu_hoi_refresh_token_cu():
    user = AgentFactory()
    tokens = _login_tokens(user)
    other_tokens = _login_tokens(CustomerFactory())
    user.set_password("MatKhauMoi!2026")
    user.save()
    response = APIClient().post(
        "/api/v1/auth/refresh/", {"refresh": tokens["refresh"]}, format="json"
    )
    assert response.status_code == 401
    assert response.json()["code"] == "token_revoked"
    assert not RefreshToken.objects.filter(user=user, is_revoked=False).exists()
    response = APIClient().post(
        "/api/v1/auth/refresh/", {"refresh": other_tokens["refresh"]}, format="json"
    )
    assert response.status_code == 200


def test_luu_nguoi_dung_khong_doi_mat_khau_giu_refresh_token():
    user = AgentFactory()
    tokens = _login_tokens(user)
    user.first_name = "Tên mới"
    user.save()
    user.last_login = None
    user.save(update_fields=["last_login"])
    response = APIClient().post(
        "/api/v1/auth/refresh/", {"refresh": tokens["refresh"]}, format="json"
    )
    assert response.status_code == 200


def test_admin_dat_lai_mat_khau_thu_hoi_refresh_token(client):
    target = AgentFactory()
    tokens = _login_tokens(target)
    client.force_login(ManagerFactory(is_superuser=True))
    response = client.post(
        f"/admin/accounts/user/{target.pk}/password/",
        {"password1": "MatKhauMoi!2026", "password2": "MatKhauMoi!2026"},
    )
    assert response.status_code == 302
    response = APIClient().post(
        "/api/v1/auth/refresh/", {"refresh": tokens["refresh"]}, format="json"
    )
    assert response.status_code == 401
