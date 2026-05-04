"""Runs the three-step pipeline as a background asyncio task.

Per-step contract:
  * publish a `step_started` event,
  * await the step,
  * on success: persist to job state and publish `step_completed`,
  * on failure: persist a structured error and publish `step_failed`,
    then mark the job FAILED, emit `done`, and stop.

A terminal `done` event is *always* emitted in the `finally` block so
subscribers never hang.
"""
from __future__ import annotations

import logging
from uuid import UUID

from .errors import AppError, ErrorCode, ParseError, ScoreError
from .jobs import job_store
from .models import (
    DoneEvent,
    JobStatus,
    ParseResult,
    ScoreResult,
    ScrapeResult,
    StepCompletedEvent,
    StepError,
    StepFailedEvent,
    StepName,
    StepStartedEvent,
)
from .pipeline.parse import parse as parse_step
from .pipeline.scrape import scrape as scrape_step
from .pipeline.score import score as score_step
from .pubsub import pubsub

log = logging.getLogger(__name__)


async def _publish_started(job_id: UUID, step: StepName) -> None:
    await pubsub.publish(job_id, StepStartedEvent(job_id=job_id, step=step))


async def _publish_failed(job_id: UUID, step: StepName, err: Exception) -> None:
    if isinstance(err, AppError):
        code, message, details = err.code, err.message, err.details
    else:
        code = ErrorCode.INTERNAL_ERROR
        message = str(err) or type(err).__name__
        details = {"exception": type(err).__name__}

    step_err = StepError(code=code, message=message, details=details)
    await job_store.update(
        job_id,
        status=JobStatus.FAILED,
        errors=[step_err],
    )
    await pubsub.publish(
        job_id,
        StepFailedEvent(
            job_id=job_id,
            step=step,
            error_code=code,
            message=message,
            details=details,
        ),
    )


async def run_pipeline(job_id: UUID, url: str) -> None:
    final_status = JobStatus.SUCCEEDED
    try:
        await job_store.update(job_id, status=JobStatus.RUNNING)

        # ---- Scrape ----
        await _publish_started(job_id, StepName.SCRAPE)
        try:
            scrape_result, raw_html = await scrape_step(url)
        except AppError as e:
            # Modelled failure (timeout, SSRF, HTTP error) — quiet log.
            log.info("scrape failed for job %s: %s", job_id, e.code.value)
            await _publish_failed(job_id, StepName.SCRAPE, e)
            final_status = JobStatus.FAILED
            return
        except Exception as e:  # noqa: BLE001 — last-resort safety net
            log.exception("scrape failed unexpectedly for job %s", job_id)
            await _publish_failed(job_id, StepName.SCRAPE, e)
            final_status = JobStatus.FAILED
            return
        await job_store.update(job_id, scrape=scrape_result)
        await pubsub.publish(
            job_id,
            StepCompletedEvent(job_id=job_id, step=StepName.SCRAPE, result=scrape_result),
        )

        # ---- Parse ----
        await _publish_started(job_id, StepName.PARSE)
        try:
            parse_result: ParseResult = await parse_step(scrape_result, raw_html)
        except AppError as e:
            await _publish_failed(job_id, StepName.PARSE, e)
            final_status = JobStatus.FAILED
            return
        except Exception as e:  # noqa: BLE001
            log.exception("parse failed for job %s", job_id)
            await _publish_failed(
                job_id,
                StepName.PARSE,
                ParseError(str(e) or type(e).__name__, details={"exception": type(e).__name__}),
            )
            final_status = JobStatus.FAILED
            return
        await job_store.update(job_id, parse=parse_result)
        await pubsub.publish(
            job_id,
            StepCompletedEvent(job_id=job_id, step=StepName.PARSE, result=parse_result),
        )

        # ---- Score ----
        await _publish_started(job_id, StepName.SCORE)
        try:
            score_result: ScoreResult = score_step(scrape_result, parse_result)
        except AppError as e:
            await _publish_failed(job_id, StepName.SCORE, e)
            final_status = JobStatus.FAILED
            return
        except Exception as e:  # noqa: BLE001
            log.exception("score failed for job %s", job_id)
            await _publish_failed(
                job_id,
                StepName.SCORE,
                ScoreError(str(e) or type(e).__name__, details={"exception": type(e).__name__}),
            )
            final_status = JobStatus.FAILED
            return
        await job_store.update(job_id, score=score_result, status=JobStatus.SUCCEEDED)
        await pubsub.publish(
            job_id,
            StepCompletedEvent(job_id=job_id, step=StepName.SCORE, result=score_result),
        )
    finally:
        # Terminal event is always emitted, even if something inside the
        # try/except above raised unexpectedly.
        state = await job_store.get(job_id)
        status = state.status if state else final_status
        await pubsub.publish(job_id, DoneEvent(job_id=job_id, status=status))
        await pubsub.close(job_id)
