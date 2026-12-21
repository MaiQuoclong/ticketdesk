import importlib
import sys

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.db.utils import OperationalError
from django.urls import reverse

from config import health


@pytest.fixture
def redis_ok(monkeypatch):
    monkeypatch.setattr(health, "_check_redis", lambda: True)


@pytest.mark.django_db
def test_healthz_returns_200_when_database_and_redis_ok(client, redis_ok):
    response = client.get(reverse("healthz"))

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"database": "ok", "redis": "ok"}}
    assert "no-cache" in response["Cache-Control"]


@pytest.mark.django_db
def test_healthz_does_not_require_login(client, redis_ok):
    response = client.get("/healthz/")

    assert response.status_code == 200
    assert "login" not in response.get("Location", "")


@pytest.mark.django_db
def test_healthz_returns_503_when_redis_down(client, monkeypatch):
    class BrokenRedis:
        def ping(self):
            raise ConnectionError("redis down")

    monkeypatch.setattr(health.redis.Redis, "from_url", lambda *a, **k: BrokenRedis())

    response = client.get("/healthz/")

    assert response.status_code == 503
    assert response.json() == {"status": "error", "checks": {"database": "ok", "redis": "error"}}


@pytest.mark.django_db
def test_healthz_returns_503_when_database_down(client, monkeypatch, redis_ok):
    class BrokenCursor:
        def __enter__(self):
            raise OperationalError("could not connect to server: password=secret")

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(health.connection, "cursor", lambda: BrokenCursor())

    response = client.get("/healthz/")

    assert response.status_code == 503
    assert response.json()["checks"] == {"database": "error", "redis": "ok"}
    assert b"secret" not in response.content


def test_check_redis_pings_configured_url(monkeypatch, settings):
    settings.REDIS_URL = "redis://example:6379/5"
    calls = {}

    class FakeRedis:
        def ping(self):
            calls["ping"] = True
            return True

    def fake_from_url(url, **kwargs):
        calls["url"] = url
        calls["kwargs"] = kwargs
        return FakeRedis()

    monkeypatch.setattr(health.redis.Redis, "from_url", fake_from_url)

    assert health._check_redis() is True
    assert calls["url"] == "redis://example:6379/5"
    assert calls["kwargs"]["socket_connect_timeout"] == 1
    assert calls["ping"] is True


@pytest.mark.django_db
def test_healthz_allows_head(client, redis_ok):
    assert client.head("/healthz/").status_code == 200


@pytest.mark.django_db
def test_healthz_rejects_post(client, redis_ok):
    assert client.post("/healthz/").status_code == 405


def _load_prod(monkeypatch, **env):
    for key in (
        "DJANGO_SECRET_KEY",
        "SECURE_SSL_REDIRECT",
        "SECURE_HSTS_SECONDS",
        "CSRF_TRUSTED_ORIGINS",
    ):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    sys.modules.pop("config.settings.prod", None)
    monkeypatch.setattr(
        "environ.Env.read_env", classmethod(lambda cls, *a, **k: None), raising=True
    )
    sys.modules.pop("config.settings.base", None)
    try:
        return importlib.import_module("config.settings.prod")
    finally:
        sys.modules.pop("config.settings.prod", None)
        sys.modules.pop("config.settings.base", None)


def test_prod_settings_require_secret_key(monkeypatch):
    with pytest.raises(ImproperlyConfigured):
        _load_prod(monkeypatch)


def test_prod_settings_secure_defaults(monkeypatch):
    prod = _load_prod(monkeypatch, DJANGO_SECRET_KEY="k" * 50)

    assert prod.DEBUG is False
    assert prod.SECRET_KEY == "k" * 50
    assert prod.SECURE_SSL_REDIRECT is True
    assert prod.SECURE_HSTS_SECONDS == 31536000
    assert prod.SESSION_COOKIE_SECURE is True
    assert prod.CSRF_COOKIE_SECURE is True
    assert prod.SECURE_REDIRECT_EXEMPT == [r"^healthz/$"]
    assert (
        prod.STORAGES["staticfiles"]["BACKEND"]
        == "whitenoise.storage.CompressedManifestStaticFilesStorage"
    )


def test_prod_settings_can_disable_https_for_local_compose(monkeypatch):
    prod = _load_prod(
        monkeypatch,
        DJANGO_SECRET_KEY="k" * 50,
        SECURE_SSL_REDIRECT="False",
        SECURE_HSTS_SECONDS="0",
        CSRF_TRUSTED_ORIGINS="http://localhost:8000,http://127.0.0.1:8000",
    )

    assert prod.SECURE_SSL_REDIRECT is False
    assert prod.SECURE_HSTS_SECONDS == 0
    assert prod.CSRF_TRUSTED_ORIGINS == ["http://localhost:8000", "http://127.0.0.1:8000"]


def test_whitenoise_middleware_right_after_security_in_prod(monkeypatch):
    prod = _load_prod(monkeypatch, DJANGO_SECRET_KEY="k" * 50)

    assert prod.MIDDLEWARE[0] == "django.middleware.security.SecurityMiddleware"
    assert prod.MIDDLEWARE[1] == "whitenoise.middleware.WhiteNoiseMiddleware"
    assert prod.MIDDLEWARE.count("whitenoise.middleware.WhiteNoiseMiddleware") == 1
