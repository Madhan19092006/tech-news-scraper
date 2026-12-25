"""Data cleaning, validation, normalization, deduplication, and export helpers."""

from __future__ import annotations

import csv
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse, urlunparse

logger = logging.getLogger(__name__)

CSV_COLUMNS: tuple[str, ...] = (
    "rank",
    "title",
    "url",
    "source_domain",
    "points",
    "comments_count",
    "published_at",
    "source_page_url",
)

_ALLOWED_SCHEMES = frozenset({"http", "https"})
_DOMAIN_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_WHITESPACE_RE = re.compile(r"\s+")


def normalize_whitespace(value: Optional[str]) -> Optional[str]:
    """Collapse internal whitespace and strip edges; return None if blank."""
    if not isinstance(value, str):
        return None
    cleaned = _WHITESPACE_RE.sub(" ", value).strip()
    return cleaned or None


def _is_valid_hostname(hostname: str) -> bool:
    """Validate that a hostname looks structurally sound."""
    if not hostname or len(hostname) > 253:
        return False
    if any(ch.isspace() for ch in hostname):
        return False
    if hostname == "localhost":
        return True
    if "." not in hostname:
        return False
    labels = hostname.rstrip(".").split(".")
    if any(not _DOMAIN_LABEL_RE.match(label) for label in labels):
        return False
    # Reject all-numeric TLDs to filter obvious junk while allowing normal domains.
    if labels[-1].isdigit():
        return False
    return True


def validate_and_normalize_url(raw_url: Optional[str]) -> Optional[str]:
    """Validate an HTTP(S) URL and return its canonical form, or None if invalid."""
    if not isinstance(raw_url, str):
        return None
    candidate = raw_url.strip()
    if not candidate or any(ch.isspace() for ch in candidate):
        return None

    try:
        parsed = urlparse(candidate)
        port = parsed.port  # Raises ValueError for invalid ports.
    except ValueError:
        return None

    scheme = parsed.scheme.lower()
    if scheme not in _ALLOWED_SCHEMES:
        return None

    hostname = (parsed.hostname or "").lower()
    if not _is_valid_hostname(hostname):
        return None

    # Rebuild netloc stripping default ports and lowercasing host.
    if port is not None and not (
        (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    ):
        netloc = f"{hostname}:{port}"
    else:
        netloc = hostname

    path = parsed.path or ""
    normalized = urlunparse((scheme, netloc, path, parsed.params, parsed.query, ""))
    return normalized


def normalize_domain(
    raw_domain: Optional[str], validated_url: Optional[str] = None
) -> Optional[str]:
    """Normalize source domain string without inventing missing domain values."""
    if isinstance(raw_domain, str) and raw_domain.strip():
        candidate = raw_domain.strip().lower().rstrip(".")
        if candidate.startswith("www."):
            candidate = candidate[4:]
        if _is_valid_hostname(candidate):
            return candidate

    if validated_url:
        host = (urlparse(validated_url).hostname or "").lower().rstrip(".")
        if host.startswith("www."):
            host = host[4:]
        if _is_valid_hostname(host):
            return host

    return None


def normalize_non_negative_int(
    value: Any, min_value: int = 0
) -> Optional[int]:
    """Safely convert a field to an integer >= *min_value*, else return None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed >= min_value else None


def normalize_date(raw_value: Any) -> Optional[str]:
    """Normalize an ISO-8601 date/datetime string to UTC ISO-8601, or None."""
    if raw_value is None:
        return None
    if isinstance(raw_value, datetime):
        dt = raw_value
    elif isinstance(raw_value, str):
        text = raw_value.strip()
        if not text:
            return None
        token = text.split()[0].replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(token)
        except ValueError:
            return None
    else:
        return None

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def process_articles(
    raw_records: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Clean, validate, normalize, and deduplicate raw scraped article records.

    Returns ``(cleaned_records, processing_stats)``.
    Unavailable optional fields stay ``None`` and are never fabricated.
    """
    stats = {
        "raw_count": len(raw_records),
        "dropped_missing_title": 0,
        "dropped_invalid_url": 0,
        "dropped_duplicates": 0,
        "valid_count": 0,
    }
    cleaned: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for record in raw_records:
        if not isinstance(record, dict):
            stats["dropped_missing_title"] += 1
            continue

        title = normalize_whitespace(record.get("title"))
        if not title:
            stats["dropped_missing_title"] += 1
            continue

        url = validate_and_normalize_url(record.get("url"))
        if not url:
            stats["dropped_invalid_url"] += 1
            continue

        dedup_key = url.rstrip("/").lower()
        if dedup_key in seen_urls:
            stats["dropped_duplicates"] += 1
            continue
        seen_urls.add(dedup_key)

        source_domain = normalize_domain(record.get("source_domain"), validated_url=url)
        source_page_url = validate_and_normalize_url(record.get("source_page_url"))

        cleaned.append(
            {
                "rank": normalize_non_negative_int(record.get("rank"), min_value=1),
                "title": title,
                "url": url,
                "source_domain": source_domain,
                "points": normalize_non_negative_int(record.get("points"), min_value=0),
                "comments_count": normalize_non_negative_int(
                    record.get("comments_count"), min_value=0
                ),
                "published_at": normalize_date(record.get("published_at")),
                "source_page_url": source_page_url,
            }
        )

    cleaned.sort(
        key=lambda item: (item["rank"] is None, item["rank"] if item["rank"] is not None else 0)
    )
    stats["valid_count"] = len(cleaned)
    return cleaned, stats


def save_to_csv(records: list[dict[str, Any]], output_path: Path) -> Path:
    """Persist cleaned article records as a UTF-8 CSV file."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(CSV_COLUMNS), extrasaction="ignore")
        writer.writeheader()
        for record in records:
            row = {col: "" if record.get(col) is None else record.get(col) for col in CSV_COLUMNS}
            writer.writerow(row)
    logger.info("Saved %d records to CSV: %s", len(records), output_path)
    return output_path


def save_to_json(
    records: list[dict[str, Any]],
    output_path: Path,
    source_url: Optional[str] = None,
) -> Path:
    """Persist cleaned article records as a UTF-8 JSON dataset with metadata."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "metadata": {
            "generated_at": datetime.now(tz=timezone.utc).isoformat(),
            "source_url": source_url,
            "total_articles": len(records),
        },
        "articles": records,
    }
    with output_path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False)
    logger.info("Saved %d records to JSON: %s", len(records), output_path)
    return output_path
