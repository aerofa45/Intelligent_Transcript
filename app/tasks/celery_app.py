from celery import Celery

from app.core.config import get_settings

settings = get_settings()
celery_app = Celery(
    "video_knowledge",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.tasks.process"],
)
celery_app.conf.update(
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_time_limit=21_600,
    task_soft_time_limit=21_000,
    broker_connection_retry_on_startup=True,
)
