import sentry_sdk
from sentry_sdk.integrations.celery import CeleryIntegration
from sentry_sdk.integrations.django import DjangoIntegration


def init_sentry(
    dsn: str, environment: str, release: str = "", traces_sample_rate: float = 0.1
) -> bool:
    """Bật Sentry cho Django và Celery khi có DSN; không có DSN thì bỏ qua."""
    if not dsn:
        return False
    sentry_sdk.init(
        dsn=dsn,
        environment=environment,
        release=release or None,
        traces_sample_rate=traces_sample_rate,
        data_collection={"user_info": False, "http_bodies": []},
        integrations=[DjangoIntegration(), CeleryIntegration()],
    )
    return True
