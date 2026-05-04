"""Typed models for the enrichment pipeline.

Every payload that crosses an API or pub/sub boundary is defined here.
No raw dicts on the critical path.
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Annotated, Literal, Union
from uuid import UUID, uuid4

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field

from .errors import ErrorCode


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class StepName(str, Enum):
    SCRAPE = "scrape"
    PARSE = "parse"
    SCORE = "score"


class JobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


# ---------- Request / response ----------

class EnrichRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    url: AnyHttpUrl


class EnrichAccepted(BaseModel):
    job_id: UUID
    stream_url: str
    status_url: str


# ---------- Step results ----------

class ScrapeResult(BaseModel):
    final_url: AnyHttpUrl
    status_code: int
    title: str | None = None
    text: str = ""


class OutboundLink(BaseModel):
    url: AnyHttpUrl
    anchor: str | None = None


class ParseResult(BaseModel):
    word_count: int = Field(ge=0)
    language: str | None = None
    meta_description: str | None = None
    # The cap lives in settings (`parse_max_outbound_links`) — the parser
    # enforces it. Keeping the schema unconstrained avoids drift.
    outbound_links: list[OutboundLink] = Field(default_factory=list)


class ScoreResult(BaseModel):
    score: int = Field(ge=0, le=100)
    rationale: str


# ---------- Streaming events ----------
#
# Discriminated union so the browser (and any consumer) can switch on `event`.

class _BaseEvent(BaseModel):
    job_id: UUID
    ts: datetime = Field(default_factory=_utcnow)


class StepStartedEvent(_BaseEvent):
    event: Literal["step_started"] = "step_started"
    step: StepName


class StepCompletedEvent(_BaseEvent):
    event: Literal["step_completed"] = "step_completed"
    step: StepName
    result: Union[ScrapeResult, ParseResult, ScoreResult]


class StepFailedEvent(_BaseEvent):
    event: Literal["step_failed"] = "step_failed"
    step: StepName
    error_code: ErrorCode
    message: str
    details: dict = Field(default_factory=dict)


class DoneEvent(_BaseEvent):
    event: Literal["done"] = "done"
    status: JobStatus


PipelineEvent = Annotated[
    Union[StepStartedEvent, StepCompletedEvent, StepFailedEvent, DoneEvent],
    Field(discriminator="event"),
]


# ---------- Aggregate job state ----------

class StepError(BaseModel):
    code: ErrorCode
    message: str
    details: dict = Field(default_factory=dict)


class JobState(BaseModel):
    """Snapshot of a job — safe to serialize and return from /jobs/{id}."""
    model_config = ConfigDict(use_enum_values=False)

    job_id: UUID = Field(default_factory=uuid4)
    url: AnyHttpUrl
    status: JobStatus = JobStatus.PENDING
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)

    scrape: ScrapeResult | None = None
    parse: ParseResult | None = None
    score: ScoreResult | None = None
    errors: list[StepError] = Field(default_factory=list)
