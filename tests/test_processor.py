"""Unit tests for data cleaning, validation, deduplication, and CSV/JSON export."""

import csv
import json
from pathlib import Path

from data_processor import (
    CSV_COLUMNS,
    normalize_date,
    normalize_domain,
    process_articles,
    save_to_csv,
    save_to_json,
    validate_and_normalize_url,
)
from parser import parse_articles

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_hn.html"


def test_validate_and_normalize_url_accepts_valid_and_rejects_malformed() -> None:
    assert (
        validate_and_normalize_url("HTTPS://Example.COM:443/path?a=1#frag")
        == "https://example.com/path?a=1"
    )
    assert (
        validate_and_normalize_url("http://sub.domain.org:8080/news")
        == "http://sub.domain.org:8080/news"
    )

    invalid_urls = [
        None,
        "",
        "   ",
        "not-a-url",
        "ftp://files.example.com/data",
        "javascript:alert(1)",
        "data:text/html,<h1>x</h1>",
        "http://",
        "https://no-tld",
        "https://bad domain.com/page",
        "https://example.com:99999/badport",
        "https://123.456.789.999/nope",
    ]
    for bad in invalid_urls:
        assert validate_and_normalize_url(bad) is None, f"Expected None for {bad!r}"


def test_normalize_domain_and_date() -> None:
    assert normalize_domain("WWW.Example.COM.") == "example.com"
    assert normalize_domain(None, validated_url="https://www.python.org/downloads/") == "python.org"
    assert normalize_domain(None, validated_url=None) is None

    assert normalize_date("2026-12-25T10:30:00 1798194600") == "2026-12-25T10:30:00+00:00"
    assert normalize_date("2026-12-25T10:30:00Z") == "2026-12-25T10:30:00+00:00"
    assert normalize_date("invalid-date") is None
    assert normalize_date(None) is None


def test_process_articles_filters_missing_invalid_and_duplicates() -> None:
    raw = parse_articles(FIXTURE_PATH.read_text(encoding="utf-8"))
    cleaned, stats = process_articles(raw)

    assert stats["raw_count"] == 7
    assert stats["dropped_missing_title"] == 1
    assert stats["dropped_invalid_url"] == 1
    assert stats["dropped_duplicates"] == 1
    assert stats["valid_count"] == 4
    assert len(cleaned) == 4

    # Sorted by rank ascending with None rank last.
    assert [item["rank"] for item in cleaned] == [1, 2, 3, None]
    assert cleaned[0]["title"] == "Building Reliable Python ETL Pipelines"
    assert cleaned[2]["source_domain"] == "news.ycombinator.com"
    assert cleaned[3]["points"] is None
    assert cleaned[3]["comments_count"] is None


def test_save_to_csv_writes_headers_and_rows(tmp_path: Path) -> None:
    records = [
        {
            "rank": 1,
            "title": "Sample Article",
            "url": "https://example.com/article",
            "source_domain": "example.com",
            "points": 50,
            "comments_count": 12,
            "published_at": "2026-12-25T10:00:00+00:00",
            "source_page_url": "https://news.ycombinator.com/",
        },
        {
            "rank": None,
            "title": "Missing Optional Fields",
            "url": "https://example.org/post",
            "source_domain": "example.org",
            "points": None,
            "comments_count": None,
            "published_at": None,
            "source_page_url": "https://news.ycombinator.com/",
        },
    ]

    csv_path = save_to_csv(records, tmp_path / "out" / "news_articles.csv")
    assert csv_path.exists()

    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == list(CSV_COLUMNS)
        rows = list(reader)

    assert len(rows) == 2
    assert rows[0]["title"] == "Sample Article"
    assert rows[0]["points"] == "50"
    assert rows[1]["points"] == ""
    assert rows[1]["rank"] == ""


def test_save_to_csv_handles_empty_dataset(tmp_path: Path) -> None:
    csv_path = save_to_csv([], tmp_path / "empty.csv")
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        rows = list(reader)
    assert rows == [list(CSV_COLUMNS)]


def test_save_to_json_writes_metadata_and_articles(tmp_path: Path) -> None:
    records = [
        {
            "rank": 1,
            "title": "JSON Test Story",
            "url": "https://example.com/json",
            "source_domain": "example.com",
            "points": 99,
            "comments_count": 14,
            "published_at": None,
            "source_page_url": "https://news.ycombinator.com/",
        }
    ]

    json_path = save_to_json(
        records,
        tmp_path / "out" / "news_articles.json",
        source_url="https://news.ycombinator.com/",
    )
    assert json_path.exists()

    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["metadata"]["total_articles"] == 1
    assert payload["metadata"]["source_url"] == "https://news.ycombinator.com/"
    assert "generated_at" in payload["metadata"]
    assert payload["articles"] == records
