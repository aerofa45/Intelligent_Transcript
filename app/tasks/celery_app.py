from celery import Celery

from app.core.config import get_settings

settings = get_settings()
celery_app = Celery(
    "video_knowledge",
    broker=settings.celery_broker_url or settings.redis_url,
    backend=settings.celery_result_backend or settings.celery_broker_url or settings.redis_url,
    include=["app.tasks.process"],
)
celery_app.conf.update(
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_time_limit=21_600,
    task_soft_time_limit=21_000,
    broker_connection_retry_on_startup=True,
    task_default_queue="transcripts",
    task_routes={"app.tasks.process.process_collection": {"queue": "transcripts"}},
)
