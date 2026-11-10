"""Celery application: document ingestion now, the 6:30 briefing schedule later."""

from celery import Celery
from celery.schedules import crontab

from hydro.config import get_settings


def create_celery() -> Celery:
    settings = get_settings()
    app = Celery("hydro", broker=settings.redis_url, backend=settings.redis_url)
    app.conf.update(
        task_acks_late=True,
        worker_prefetch_multiplier=1,
        timezone="Asia/Ho_Chi_Minh",
        enable_utc=True,
        include=["hydro.workers.tasks"],
        beat_schedule={
            "daily-briefing": {
                "task": "hydro.daily_briefing",
                "schedule": crontab(hour=settings.briefing_hour, minute=settings.briefing_minute),
                "args": [settings.tenant_id],
            }
        },
    )
    return app


celery_app = create_celery()
