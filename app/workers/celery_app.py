from celery import Celery

from app.core.config import get_settings

settings = get_settings()
if not settings.REDIS_URL:
    raise RuntimeError("REDIS_URL must be configured to start the Celery worker")

celery_app = Celery(
    "yekola_anglais",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
    include=["app.workers.tasks", "app.workers.email_tasks"],
)
celery_app.conf.update(
    accept_content=["json"],
    task_serializer="json",
    result_serializer="json",
    task_track_started=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    timezone="UTC",
    enable_utc=True,
)
