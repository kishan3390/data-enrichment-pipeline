"""In-memory job store.

Survives client disconnects so `GET /jobs/{id}` keeps returning the
latest aggregate state until the process exits. A real deployment would
back this with Redis or a database; the interface is small enough to
swap without touching callers.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from uuid import UUID

from .models import JobState


class JobStore:
    def __init__(self) -> None:
        self._jobs: dict[UUID, JobState] = {}
        self._lock = asyncio.Lock()

    async def create(self, state: JobState) -> None:
        async with self._lock:
            self._jobs[state.job_id] = state

    async def get(self, job_id: UUID) -> JobState | None:
        async with self._lock:
            return self._jobs.get(job_id)

    async def update(self, job_id: UUID, **fields) -> JobState | None:
        async with self._lock:
            state = self._jobs.get(job_id)
            if state is None:
                return None
            updated = state.model_copy(update={**fields, "updated_at": datetime.now(timezone.utc)})
            self._jobs[job_id] = updated
            return updated


job_store = JobStore()
