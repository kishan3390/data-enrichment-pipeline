"""Step 2: extract structured signals from the scraped HTML."""
from __future__ import annotations

import asyncio
from urllib.parse import urlparse

from bs4 import BeautifulSoup
from langdetect import DetectorFactory, LangDetectException, detect

from ..config import get_settings
from ..models import OutboundLink, ParseResult, ScrapeResult

# Make langdetect deterministic across runs.
DetectorFactory.seed = 0


def _detect_language(text: str) -> str | None:
    sample = text.strip()
    if len(sample) < 20:
        return None
    try:
        return detect(sample[:5000])
    except LangDetectException:
        return None


def _parse_sync(scrape: ScrapeResult, html: str | None = None) -> ParseResult:
    max_links = get_settings().parse_max_outbound_links
    word_count = len(scrape.text.split()) if scrape.text else 0
    language = _detect_language(scrape.text)

    meta_description: str | None = None
    outbound_links: list[OutboundLink] = []

    if html is not None:
        soup = BeautifulSoup(html, "lxml")

        meta = soup.find("meta", attrs={"name": "description"}) or soup.find(
            "meta", attrs={"property": "og:description"}
        )
        if meta and meta.get("content"):
            meta_description = meta["content"].strip() or None

        origin_host = urlparse(str(scrape.final_url)).netloc
        seen: set[str] = set()
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if not href.startswith(("http://", "https://")):
                continue
            if urlparse(href).netloc == origin_host:
                continue
            if href in seen:
                continue
            seen.add(href)
            try:
                outbound_links.append(
                    OutboundLink(url=href, anchor=(a.get_text() or "").strip() or None)
                )
            except Exception:
                continue
            if len(outbound_links) >= max_links:
                break

    return ParseResult(
        word_count=word_count,
        language=language,
        meta_description=meta_description,
        outbound_links=outbound_links,
    )


async def parse(scrape: ScrapeResult, html: str | None) -> ParseResult:
    # BeautifulSoup + langdetect are CPU-bound; offload to a worker thread
    # so the event loop stays responsive.
    return await asyncio.to_thread(_parse_sync, scrape, html)
