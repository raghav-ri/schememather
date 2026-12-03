"""Background job helper for Redis/RQ ingestion tasks with graceful fallback."""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import get_settings

logger = logging.getLogger("schemematch.worker")


def enqueue_reindex_job(scheme_id: str | None = None, force: bool = False) -> dict[str, Any]:
    """Enqueue a background reindex job on RQ/Redis when available."""
    settings = get_settings()
    try:
        import redis
        from rq import Queue  # type: ignore[import-not-found]

        conn = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=1.0)
        conn.ping()
        queue = Queue("ingestion", connection=conn)
        job = queue.enqueue("ingestion.worker.run_reindex_task", scheme_id, force)
        return {"queued": True, "job_id": job.id}
    except Exception as exc:
        logger.info("RQ/Redis unavailable (%s); caller may run reindex inline.", exc)
        return {"queued": False, "job_id": None}
