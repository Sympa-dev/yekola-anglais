from app.core.config import Settings
from app.shared.schemas.common import DependencyStatus


def check_redis_health(settings: Settings) -> DependencyStatus:
    """Honest Redis connectivity check; never fakes availability when unconfigured."""
    if not settings.REDIS_URL:
        return DependencyStatus(
            configured=False,
            status="not_configured",
            detail="REDIS_URL is not set",
        )
    try:
        import redis

        client = redis.from_url(settings.REDIS_URL, socket_connect_timeout=2, socket_timeout=2)
        client.ping()
        return DependencyStatus(configured=True, status="ok")
    except Exception as exc:
        return DependencyStatus(
            configured=True,
            status="unavailable",
            detail=f"Redis connection failed: {type(exc).__name__}",
        )

