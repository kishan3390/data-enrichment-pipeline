"""Step 3: heuristic quality score in [0, 100] with a one-line rationale.

Heuristics — each contributes a bounded slice so no single signal can
dominate the score:

  * HTTP success         (0 or 25)
  * Title presence       (0 or 10)
  * Meta description     (0 or 10)
  * Word-count band      (0..25, peaks around 600-2500 words)
  * Outbound-link density(0..15, peaks at 4-10 links)
  * Language detected    (0 or 10)
  * 4xx/5xx penalty      (-30 if status >= 400)

Tunable in one place; easy to replace with a model later.
"""
from __future__ import annotations

from ..models import ParseResult, ScoreResult, ScrapeResult


def _word_count_score(words: int) -> tuple[int, str]:
    if words < 50:
        return 0, "almost no content"
    if words < 200:
        return 8, "thin content"
    if words < 600:
        return 18, "moderate content"
    if words <= 2500:
        return 25, "substantial content"
    if words <= 6000:
        return 20, "long-form content"
    return 12, "very long, possibly noisy"


def _link_score(n: int) -> tuple[int, str]:
    if n == 0:
        return 0, "no outbound links"
    if n <= 3:
        return 8, "few outbound links"
    if n <= 10:
        return 15, "healthy outbound link set"
    return 10, "many outbound links"


def score(scrape: ScrapeResult, parse: ParseResult) -> ScoreResult:
    parts: list[str] = []
    total = 0

    if 200 <= scrape.status_code < 300:
        total += 25
        parts.append("HTTP OK")
    elif scrape.status_code >= 400:
        total -= 30
        parts.append(f"HTTP {scrape.status_code}")

    if scrape.title:
        total += 10
        parts.append("has title")

    if parse.meta_description:
        total += 10
        parts.append("has meta description")

    wc_pts, wc_label = _word_count_score(parse.word_count)
    total += wc_pts
    parts.append(wc_label)

    link_pts, link_label = _link_score(len(parse.outbound_links))
    total += link_pts
    parts.append(link_label)

    if parse.language:
        total += 10
        parts.append(f"language={parse.language}")

    bounded = max(0, min(100, total))
    rationale = "; ".join(parts) if parts else "no signals"
    return ScoreResult(score=bounded, rationale=rationale)
