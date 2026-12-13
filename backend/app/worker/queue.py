"""Job queue abstraction: Redis/RQ in production, inline execution in tests."""

import uuid
from functools import lru_cache

from redis import Redis
from rq import Queue, Retry

from app.config import get_settings

QUEUE_NAME = "documents"


@lru_cache
def get_queue() -> Queue:
    settings = get_settings()
    return Queue(
        QUEUE_NAME, connection=Redis.from_url(settings.redis_url), default_timeout=settings.job_timeout_seconds
    )


def enqueue_document(document_id: uuid.UUID) -> None:
    if get_settings().queue_mode == "sync":
        from app.worker.pipeline import process_document

        process_document(document_id)
        return
    # Retries only fire for unexpected errors; corrupted files fail permanently in the pipeline.
    get_queue().enqueue("app.worker.pipeline.process_document", str(document_id), retry=Retry(max=2, interval=[15, 60]))
