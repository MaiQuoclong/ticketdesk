import importlib
import sys

import pytest
from sentry_sdk.integrations.celery import CeleryIntegration
from sentry_sdk.integrations.django import DjangoIntegration

from config import sentry

PROD_ENV_KEYS = (
    "DJANGO_SECRET_KEY",
    "SECURE_HSTS_PRELOAD",
    "SENTRY_DSN",
    "SENTRY_ENVIRONMENT",
    "SENTRY_RELEASE",
    "SENTRY_TRACES_SAMPLE_RATE",
)


@pytest.fixture
def sentry_calls(monkeypatch):
    calls: list[dict] = []
    monkeypatch.setattr(sentry.sentry_sdk, "init", lambda **kwargs: calls.append(kwargs))
    return calls


def _load_prod(monkeypatch, **env):
    for key in PROD_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("DJANGO_SECRET_KEY", "k" * 50)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr("environ.Env.read_env", classmethod(lambda cls, *a, **k: None))
    sys.modules.pop("config.settings.prod", None)
    sys.modules.pop("config.settings.base", None)
    try:
        return importlib.import_module("config.settings.prod")
    finally:
        sys.modules.pop("config.settings.prod", None)
        sys.modules.pop("config.settings.base", None)


def test_khong_co_dsn_thi_khong_bat_sentry(sentry_calls):
    assert sentry.init_sentry("", "production") is False
    assert sentry_calls == []


def test_co_dsn_thi_bat_sentry_khong_gui_du_lieu_ca_nhan(sentry_calls):
    assert sentry.init_sentry("https://key@o1.ingest.sentry.io/1", "production", "sha-abc1234")
    (options,) = sentry_calls
    assert options["dsn"] == "https://key@o1.ingest.sentry.io/1"
    assert options["environment"] == "production"
    assert options["release"] == "sha-abc1234"
    assert options["traces_sample_rate"] == 0.1
    assert options["data_collection"] == {"user_info": False, "http_bodies": []}
    kinds = {type(item) for item in options["integrations"]}
    assert kinds == {DjangoIntegration, CeleryIntegration}


def test_release_rong_thanh_none(sentry_calls):
    sentry.init_sentry("https://key@o1.ingest.sentry.io/1", "staging")
    assert sentry_calls[0]["release"] is None
    assert sentry_calls[0]["environment"] == "staging"


def test_prod_doc_cau_hinh_sentry_tu_env(monkeypatch, sentry_calls):
    prod = _load_prod(
        monkeypatch,
        SENTRY_DSN="https://key@o1.ingest.sentry.io/1",
        SENTRY_RELEASE="sha-abc1234",
        SENTRY_TRACES_SAMPLE_RATE="0.2",
    )
    assert prod.SENTRY_ENVIRONMENT == "production"
    assert sentry_calls[0]["release"] == "sha-abc1234"
    assert sentry_calls[0]["traces_sample_rate"] == 0.2


def test_prod_khong_dsn_khong_goi_sentry(monkeypatch, sentry_calls):
    prod = _load_prod(monkeypatch)
    assert prod.SENTRY_DSN == ""
    assert sentry_calls == []


def test_prod_tat_canh_bao_w021_khi_khong_bat_preload(monkeypatch, sentry_calls):
    prod = _load_prod(monkeypatch)
    assert prod.SECURE_HSTS_PRELOAD is False
    assert prod.SILENCED_SYSTEM_CHECKS == ["security.W021"]


def test_prod_bat_preload_thi_khong_tat_canh_bao(monkeypatch, sentry_calls):
    prod = _load_prod(monkeypatch, SECURE_HSTS_PRELOAD="True")
    assert prod.SECURE_HSTS_PRELOAD is True
    assert "security.W021" not in getattr(prod, "SILENCED_SYSTEM_CHECKS", [])
