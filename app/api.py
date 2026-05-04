"""HTTP surface: enqueue jobs, stream events, fetch aggregate state, serve UI."""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, StreamingResponse

from .errors import JobNotFoundError
from .jobs import job_store
from .models import EnrichAccepted, EnrichRequest, JobState
from .orchestrator import run_pipeline
from .pubsub import pubsub
from .responses import ApiResponse, success_response
from .security.ssrf import assert_url_is_safe

log = logging.getLogger(__name__)
router = APIRouter()

_STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
_INDEX_FILE = _STATIC_DIR / "index.html"

# Hold a strong reference to background tasks so the GC doesn't kill them
# mid-flight. `task.add_done_callback(_background_tasks.discard)` cleans up.
_background_tasks: set[asyncio.Task] = set()


@router.get("/", include_in_schema=False)
async def index() -> FileResponse:
    return FileResponse(_INDEX_FILE)


@router.post(
    "/enrich",
    response_model=ApiResponse[EnrichAccepted],
    status_code=202,
    summary="Enqueue an enrichment job",
)
async def enrich(payload: EnrichRequest):
    # Fast-fail SSRF / scheme / credential check before any work is queued.
    await assert_url_is_safe(str(payload.url))

    state = JobState(url=payload.url)
    await job_store.create(state)

    task = asyncio.create_task(run_pipeline(state.job_id, str(payload.url)))
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)

    accepted = EnrichAccepted(
        job_id=state.job_id,
        stream_url=f"/jobs/{state.job_id}/stream",
        status_url=f"/jobs/{state.job_id}",
    )
    return success_response(accepted.model_dump(mode="json"), status_code=202)


@router.get(
    "/jobs/{job_id}",
    response_model=ApiResponse[JobState],
    summary="Fetch the aggregate state of a job",
)
async def get_job(job_id: UUID):
    state = await job_store.get(job_id)
    if state is None:
        raise JobNotFoundError(details={"job_id": str(job_id)})
    return success_response(state.model_dump(mode="json"))


@router.get(
    "/jobs/{job_id}/stream",
    summary="Subscribe to a job's event stream (Server-Sent Events)",
)
async def stream_job(job_id: UUID, request: Request) -> StreamingResponse:
    state = await job_store.get(job_id)
    if state is None:
        raise JobNotFoundError(details={"job_id": str(job_id)})

    async def event_source():
        async for event in pubsub.subscribe(job_id):
            if await request.is_disconnected():
                # Client gone — stop streaming. The pipeline keeps running
                # in the background and the result remains retrievable
                # via GET /jobs/{id}.
                break
            data = event.model_dump_json()
            yield f"event: {event.event}\ndata: {data}\n\n"

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
