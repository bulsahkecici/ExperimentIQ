"""In-process job registry for long-running work.

Jobs run in FastAPI background tasks within the API process. The registry is
in memory, so job state is lost on restart; a multi-worker deployment would
need an external queue (see ROADMAP.md).
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any
from uuid import uuid4

logger = logging.getLogger("experimentiq.jobs")
JOBS: dict[str, dict[str, Any]] = {}
_LOCK = threading.Lock()
MAX_JOBS = 200


def create_job(kind: str) -> str:
    job_id = uuid4().hex
    with _LOCK:
        if len(JOBS) >= MAX_JOBS:
            oldest = next(iter(JOBS))
            JOBS.pop(oldest)
        JOBS[job_id] = {
            "id": job_id,
            "kind": kind,
            "status": "queued",
            "result": None,
            "error": None,
        }
    return job_id


def update_job(job_id: str, **kwargs: Any) -> None:
    with _LOCK:
        JOBS[job_id].update(kwargs)


def get_job(job_id: str) -> dict[str, Any] | None:
    with _LOCK:
        job = JOBS.get(job_id)
        return None if job is None else dict(job)


def run_job(job_id: str, work: Callable[[], dict[str, Any]]) -> None:
    update_job(job_id, status="running")
    try:
        result = work()
    except Exception as exc:  # noqa: BLE001 - recorded on the job for the client
        logger.exception("job %s failed", job_id)
        update_job(job_id, status="failed", error=str(exc))
        return
    update_job(job_id, status="completed", result=result)
