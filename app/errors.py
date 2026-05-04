"""Application error hierarchy and stable error codes.

Every failure that crosses an API or pub/sub boundary is mapped to a
member of `ErrorCode` so clients can switch on a stable string instead
of parsing free-form messages or catching Python exception types.

Usage:
    raise JobNotFoundError(details={"job_id": str(job_id)})

The global exception handlers (see `app/handlers.py`) translate
`AppError` instances into the standard JSON envelope.
"""
from __future__ import annotations

from enum import Enum
from typing import Any


class ErrorCode(str, Enum):
    # ---- 4xx (caller's fault) ----
    VALIDATION_ERROR = "VALIDATION_ERROR"
    INVALID_URL = "INVALID_URL"
    SSRF_BLOCKED = "SSRF_BLOCKED"
    JOB_NOT_FOUND = "JOB_NOT_FOUND"
    NOT_FOUND = "NOT_FOUND"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"

    # ---- Pipeline failures (surface as `step_failed` events) ----
    SCRAPE_TIMEOUT = "SCRAPE_TIMEOUT"
    SCRAPE_HTTP_ERROR = "SCRAPE_HTTP_ERROR"
    SCRAPE_NETWORK_ERROR = "SCRAPE_NETWORK_ERROR"
    SCRAPE_TOO_MANY_REDIRECTS = "SCRAPE_TOO_MANY_REDIRECTS"
    PARSE_ERROR = "PARSE_ERROR"
    SCORE_ERROR = "SCORE_ERROR"

    # ---- 5xx (our fault) ----
    INTERNAL_ERROR = "INTERNAL_ERROR"


class AppError(Exception):
    """Base for every error that should produce a structured response."""

    code: ErrorCode = ErrorCode.INTERNAL_ERROR
    http_status: int = 500
    default_message: str = "An internal error occurred."

    def __init__(
        self,
        message: str | None = None,
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.message = message or self.default_message
        self.details: dict[str, Any] = details or {}
        super().__init__(self.message)


# ---- 4xx ----

class InvalidURLError(AppError):
    code = ErrorCode.INVALID_URL
    http_status = 400
    default_message = "URL is invalid."


class SSRFBlockedError(AppError):
    code = ErrorCode.SSRF_BLOCKED
    http_status = 400
    default_message = "URL resolves to a disallowed network address."


class JobNotFoundError(AppError):
    code = ErrorCode.JOB_NOT_FOUND
    http_status = 404
    default_message = "Job not found."


# ---- Pipeline ----

class ScrapeError(AppError):
    """Base class for any failure inside the scrape step."""
    code = ErrorCode.SCRAPE_NETWORK_ERROR
    http_status = 502
    default_message = "Failed to fetch the target URL."


class ScrapeTimeoutError(ScrapeError):
    code = ErrorCode.SCRAPE_TIMEOUT
    default_message = "The target server took too long to respond."


class ScrapeHTTPError(ScrapeError):
    code = ErrorCode.SCRAPE_HTTP_ERROR
    default_message = "The target server returned an HTTP error."


class TooManyRedirectsError(ScrapeError):
    code = ErrorCode.SCRAPE_TOO_MANY_REDIRECTS
    default_message = "The target URL exceeded the redirect limit."


class ParseError(AppError):
    code = ErrorCode.PARSE_ERROR
    http_status = 500
    default_message = "Failed to parse the scraped content."


class ScoreError(AppError):
    code = ErrorCode.SCORE_ERROR
    http_status = 500
    default_message = "Failed to compute the score."
