"""FastAPI app entry point — `uvicorn main:app --reload`."""
from __future__ import annotations

import logging

from fastapi import FastAPI

from app.api import router
from app.config import get_settings
from app.handlers import register_exception_handlers

settings = get_settings()

logging.basicConfig(
    level=settings.log_level.upper(),
    format="%(asctime)s %(levelname)s %(name)s | %(message)s",
)

app = FastAPI(
    title="Enrichment Pipeline",
    version="1.0.0",
    description=(
        "Three-step URL enrichment pipeline (scrape → parse → score) with "
        "results streamed over Server-Sent Events. All JSON responses use "
        "a standard `{success, data, error, meta}` envelope."
    ),
)
register_exception_handlers(app)
app.include_router(router)
