"""
Celery application instance and worker configuration.
"""

from __future__ import annotations

import structlog
from celery import Celery
from celery.signals import worker_process_init

from app.config import get_settings

settings = get_settings()
logger = structlog.get_logger(__name__)

celery_app = Celery(
    "Personal-GPT",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    worker_prefetch_multiplier=1,
    # Auto-discover task modules
    include=[
        "app.workers.ingest_tasks",
        "app.workers.batch_tasks",
        "app.workers.reingest_tasks",
    ],
    # ── Celery Beat – periodic tasks ──
    beat_schedule={
        "gdrive-auto-sync": {
            "task": "auto_sync_gdrive",
            "schedule": 86400.0,  # Every 24 hours (seconds)
            "options": {"queue": "celery"},
        },
    },
)

# ── Pre-load embedding model once at worker startup ──
_embedder = None


@worker_process_init.connect
def _warmup_model(**kwargs):
    """Load the embedding model when the worker process starts."""
    global _embedder
    from app.ingestion.embedder import Embedder

    _embedder = Embedder(settings)
    _embedder._load_model()  # force download/load now


def get_worker_embedder():
    global _embedder
    if _embedder is None:
        from app.ingestion.embedder import Embedder
        _embedder = Embedder(settings)
    return _embedder
