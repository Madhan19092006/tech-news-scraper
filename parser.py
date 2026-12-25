"""HTML parsing logic for Hacker News public listing pages."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup, Tag

logger = logging.getLogger(__name__)

_RANK_RE = re.compile(r"(\d+)")
_POINTS_RE = re.compile(r"(\d+)\s+point", re.IGNORECASE)
_COMMENTS_RE = re.compile(r"(\d+)\s+comment", re.IGNORECASE)
_DISCUSS_RE = re.compile(r"^\s*discuss\s*$", re.IGNORECASE)
_UNIX_EPOCH_RE = re.compile(r"^\d{9,12}$")


def _parse_rank(row: Tag) -> Optional[int]:
    """Extract numeric rank from a story row."""
    rank_el = row.select_one("span.rank")
    if not rank_el:
        return None
    match = _RANK_RE.search(rank_el.get_text(strip=True))
    return int(match.group(1)) if match else None


def _parse_points(subtext: Optional[Tag]) -> Optional[int]:
    """Extract numeric points score from a story's subtext row."""
    if not subtext:
        return None
    score_el = subtext.select_one("span.score")
    if not score_el:
        return None
    match = _POINTS_RE.search(score_el.get_text(" ", strip=True))
    return int(match.group(1)) if match else None


def _parse_comments(subtext: Optional[Tag]) -> Optional[int]:
    """Extract comment count from a story's subtext row.

    Returns 0 explicitly when Hacker News displays 'discuss', and None when
    no comments link exists (for example, job postings).
    """
    if not subtext:
        return None
    for link in subtext.find_all("a"):
        text = link.get_text(" ", strip=True).replace("\xa0", " ")
        match = _COMMENTS_RE.search(text)
        if match:
            return int(match.group(1))
        if _DISCUSS_RE.match(text):
            return 0
    return None


def _parse_published_at(subtext: Optional[Tag]) -> Optional[str]:
    """Extract and normalize publication timestamp from ``span.age[title]``.

    Hacker News typically stores either an ISO-8601 timestamp or
    ``<ISO-8601> <unix-epoch>`` in the title attribute.
    Returns None if unavailable or unparseable (never invents a timestamp).
    """
    if not subtext:
        return None
    age_el = subtext.select_one("span.age")
    if not age_el:
        return None
    raw_title = (age_el.get("title") or "").strip()
    if not raw_title:
        return None

    first_token = raw_title.split()[0]
    try:
        iso_candidate = first_token.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso_candidate)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    except ValueError:
        pass

    if _UNIX_EPOCH_RE.match(first_token):
        try:
            return datetime.fromtimestamp(int(first_token), tz=timezone.utc).isoformat()
        except (OSError, OverflowError, ValueError):
            return None

    return None


def _resolve_article_url(raw_href: Optional[str], base_url: str) -> Optional[str]:
    """Resolve legitimate relative URLs against *base_url* while preserving malformed ones."""
    if not raw_href:
        return None
    href = raw_href.strip()
    if not href:
        return None

    parsed = urlparse(href)
    if parsed.scheme:
        return href
    if href.startswith("//"):
        base_scheme = urlparse(base_url).scheme or "https"
        return f"{base_scheme}:{href}"
    # Resolve standard relative links (e.g., item?id=12345 or /news)
    if href.startswith(("/", "item?", "show", "ask")) or re.match(
        r"^[A-Za-z0-9_.-]+\?", href
    ):
        return urljoin(base_url, href)
    return href


def _find_subtext_row(story_row: Tag) -> Optional[Tag]:
    """Find the paired ``td.subtext`` element in the row immediately following *story_row*."""
    next_row = story_row.find_next_sibling("tr")
    if not isinstance(next_row, Tag):
        return None
    classes = next_row.get("class") or []
    if "athing" in classes or "spacer" in classes:
        return None
    subtext = next_row.select_one("td.subtext")
    return subtext if isinstance(subtext, Tag) else None


def _extract_title_link(story_row: Tag) -> Optional[Tag]:
    """Locate the primary title anchor inside a Hacker News story row."""
    selectors = (
        "span.titleline > a",
        "a.titlelink",
        "a.storylink",
    )
    for selector in selectors:
        anchor = story_row.select_one(selector)
        if isinstance(anchor, Tag):
            return anchor
    return None


def _extract_domain_text(story_row: Tag) -> Optional[str]:
    """Extract the displayed source domain string if present."""
    domain_el = story_row.select_one("span.sitestr")
    if not domain_el:
        return None
    text = domain_el.get_text(strip=True)
    return text or None


def parse_articles(
    html: str, base_url: str = "https://news.ycombinator.com/"
) -> list[dict[str, Any]]:
    """Parse publicly accessible Hacker News HTML into raw structured article records.

    Missing fields are represented as ``None`` rather than fabricated defaults.
    Malformed rows are logged and skipped without aborting parsing.
    """
    if not isinstance(html, str) or not html.strip():
        logger.warning("Received empty or non-string HTML input; returning no articles.")
        return []

    soup = BeautifulSoup(html, "html.parser")
    story_rows = soup.select("tr.athing")
    articles: list[dict[str, Any]] = []

    for row in story_rows:
        try:
            title_link = _extract_title_link(row)
            title = title_link.get_text(" ", strip=True) if title_link else None
            raw_href = title_link.get("href") if title_link else None
            url = _resolve_article_url(
                raw_href if isinstance(raw_href, str) else None,
                base_url,
            )

            subtext = _find_subtext_row(row)
            record: dict[str, Any] = {
                "rank": _parse_rank(row),
                "title": title if title else None,
                "url": url,
                "source_domain": _extract_domain_text(row),
                "points": _parse_points(subtext),
                "comments_count": _parse_comments(subtext),
                "published_at": _parse_published_at(subtext),
                "source_page_url": base_url,
            }
            articles.append(record)
        except Exception as exc:  # pragma: no cover - defensive guard
            logger.warning("Skipping malformed story row due to parse error: %s", exc)
            continue

    logger.info("Parsed %d raw article rows from %s", len(articles), base_url)
    return articles


def extract_next_page_url(
    html: str, base_url: str = "https://news.ycombinator.com/"
) -> Optional[str]:
    """Extract the Hacker News 'More' pagination link if available."""
    if not isinstance(html, str) or not html.strip():
        return None
    soup = BeautifulSoup(html, "html.parser")
    more_link = soup.select_one("a.morelink")
    if not more_link:
        return None
    href = more_link.get("href")
    if not isinstance(href, str) or not href.strip():
        return None
    return urljoin(base_url, href.strip())
