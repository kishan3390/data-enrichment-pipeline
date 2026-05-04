"""Standard JSON response envelope shared by every endpoint.

All API responses (success and error) use the shape:

    {
      "success": bool,
      "data":    <T> | null,
      "error":   { "code": "...", "message": "...", "details": {...} } | null,
      "meta":    { "timestamp": "..." }
    }

SSE events on the streaming endpoint are NOT envelope-wrapped — each
SSE frame already carries an `event:` type and `data:` payload, which
serves the same role.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Generic, TypeVar

from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from .errors import ErrorCode

T = TypeVar("T")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ApiErrorDetail(BaseModel):
    code: ErrorCode
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ApiMeta(BaseModel):
    timestamp: datetime = Field(default_factory=_utcnow)


class ApiResponse(BaseModel, Generic[T]):
    """Generic envelope. Parameterise with the payload type per endpoint."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    success: bool
    data: T | None = None
    error: ApiErrorDetail | None = None
    meta: ApiMeta = Field(default_factory=ApiMeta)


def success_response(data: Any, *, status_code: int = 200) -> JSONResponse:
    body = ApiResponse[Any](success=True, data=data, error=None).model_dump(mode="json")
    return JSONResponse(content=body, status_code=status_code)


def error_response(
    code: ErrorCode,
    message: str,
    *,
    status_code: int,
    details: dict[str, Any] | None = None,
) -> JSONResponse:
    body = ApiResponse[Any](
        success=False,
        data=None,
        error=ApiErrorDetail(code=code, message=message, details=details or {}),
    ).model_dump(mode="json")
    return JSONResponse(content=body, status_code=status_code)
