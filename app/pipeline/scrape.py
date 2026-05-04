"""Step 1: fetch the URL and extract title + plain text.

Manual redirect following is required for SSRF safety: each hop is
re-validated *before* httpx connects to it. This is the reason
`follow_redirects=False` and the explicit loop below.
"""
from __future__ import annotations

import httpx
from bs4 import BeautifulSoup

from ..config import get_settings
from ..errors import (
    ScrapeError,
    ScrapeHTTPError,
    ScrapeTimeoutError,
    TooManyRedirectsError,
)
from ..models import ScrapeResult
from ..security.ssrf import assert_url_is_safe


async def scrape(url: str) -> tuple[ScrapeResult, str]:
    """Fetch the URL and return the public result + raw HTML for downstream steps.

    The raw HTML stays internal to the orchestrator — it is not streamed.
    """
    settings = get_settings()
    timeout = httpx.Timeout(
        settings.http_timeout_seconds,
        connect=settings.http_connect_timeout_seconds,
    )
    headers = {
        "User-Agent": settings.http_user_agent,
        "Accept": "text/html,application/xhtml+xml",
    }

    try:
        async with httpx.AsyncClient(
            timeout=timeout,
            headers=headers,
            follow_redirects=False,
        ) as client:
            resp = await _fetch_with_redirects(client, url, settings.http_max_redirects)
    except httpx.TimeoutException as e:
        raise ScrapeTimeoutError(details={"url": url}) from e
    except httpx.HTTPError as e:
        # Catch-all for connect errors, protocol errors, etc.
        raise ScrapeError(
            str(e) or type(e).__name__,
            details={"url": url, "exception": type(e).__name__},
        ) from e

    raw_html = resp.text
    soup = BeautifulSoup(raw_html, "lxml")

    # Drop noise before extracting text.
    for tag in soup(["script", "style", "noscript", "template"]):
        tag.decompose()

    title = soup.title.string.strip() if soup.title and soup.title.string else None
    text = " ".join(soup.get_text(separator=" ").split())

    result = ScrapeResult(
        final_url=str(resp.url),
        status_code=resp.status_code,
        title=title,
        text=text,
    )
    return result, raw_html


async def _fetch_with_redirects(
    client: httpx.AsyncClient,
    url: str,
    max_redirects: int,
) -> httpx.Response:
    """GET `url`, following up to `max_redirects` hops with SSRF checks at each."""
    current = url
    for _ in range(max_redirects + 1):
        await assert_url_is_safe(current)
        resp = await client.get(current)
        if not resp.is_redirect:
            return resp
        location = resp.headers.get("location")
        if not location:
            # 3xx without Location — treat the redirect response as final.
            return resp
        current = str(httpx.URL(current).join(location))
    raise TooManyRedirectsError(
        details={"url": url, "max_redirects": max_redirects},
    )


# Re-export for callers that want to construct an HTTP-error explicitly.
__all__ = ["scrape", "ScrapeHTTPError"]
