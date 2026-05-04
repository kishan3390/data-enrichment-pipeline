"""Global FastAPI exception handlers.

Guarantees the standard envelope on every error response — including
those FastAPI normally renders itself (404, 405, 422, 500).
"""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from .errors import AppError, ErrorCode
from .responses import error_response

log = logging.getLogger(__name__)


_HTTP_STATUS_TO_CODE: dict[int, ErrorCode] = {
    404: ErrorCode.NOT_FOUND,
    405: ErrorCode.METHOD_NOT_ALLOWED,
}


def register_exception_handlers(app: FastAPI) -> None:
    """Attach all global handlers to the FastAPI app."""

    @app.exception_handler(AppError)
    async def _handle_app_error(_: Request, exc: AppError):
        # Expected, modelled errors — log at INFO, no stack trace.
        log.info("app error: %s (%s)", exc.code.value, exc.message)
        return error_response(
            code=exc.code,
            message=exc.message,
            status_code=exc.http_status,
            details=exc.details,
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(_: Request, exc: RequestValidationError):
        return error_response(
            code=ErrorCode.VALIDATION_ERROR,
            message="Request validation failed.",
            status_code=422,
            details={"errors": exc.errors()},
        )

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http_exception(_: Request, exc: StarletteHTTPException):
        code = _HTTP_STATUS_TO_CODE.get(exc.status_code, ErrorCode.INTERNAL_ERROR)
        message = str(exc.detail) if exc.detail else "HTTP error"
        return error_response(
            code=code,
            message=message,
            status_code=exc.status_code,
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected(_: Request, exc: Exception):
        # Truly unexpected — log full stack trace, never leak to the client.
        log.exception("unhandled exception", exc_info=exc)
        return error_response(
            code=ErrorCode.INTERNAL_ERROR,
            message="An internal error occurred.",
            status_code=500,
        )
