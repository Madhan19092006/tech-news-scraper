"""Unit tests for HTML parsing using saved sample HTML fixtures."""

from pathlib import Path

from parser import extract_next_page_url, parse_articles

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_hn.html"
BASE_URL = "https://news.ycombinator.com/"


def _load_fixture() -> str:
    return FIXTURE_PATH.read_text(encoding="utf-8")


def test_parse_articles_extracts_standard_fields() -> None:
    html = _load_fixture()
    records = parse_articles(html, base_url=BASE_URL)

    assert len(records) == 7

    first = records[0]
    assert first["rank"] == 1
    assert first["title"] == "Building Reliable   Python ETL Pipelines"
    assert first["url"] == "https://www.example.com/posts/python-etl-guide/"
    assert first["source_domain"] == "example.com"
    assert first["points"] == 185
    assert first["comments_count"] == 42
    assert first["published_at"] == "2026-12-25T10:30:00+00:00"
    assert first["source_page_url"] == BASE_URL


def test_parse_articles_handles_discuss_as_zero_comments() -> None:
    records = parse_articles(_load_fixture(), base_url=BASE_URL)
    second = records[1]

    assert second["rank"] == 2
    assert second["points"] == 74
    assert second["comments_count"] == 0
    assert second["published_at"] == "2026-12-25T12:00:00+00:00"


def test_parse_articles_resolves_relative_hn_url() -> None:
    records = parse_articles(_load_fixture(), base_url=BASE_URL)
    third = records[2]

    assert third["url"] == "https://news.ycombinator.com/item?id=40003"
    assert third["source_domain"] is None
    assert third["points"] == 220
    assert third["comments_count"] == 115


def test_parse_articles_preserves_missing_fields_as_none() -> None:
    records = parse_articles(_load_fixture(), base_url=BASE_URL)
    job_post = records[3]

    assert job_post["rank"] is None
    assert job_post["points"] is None
    assert job_post["comments_count"] is None
    assert job_post["source_domain"] == "acme.dev"

    missing_title_row = records[6]
    assert missing_title_row["title"] is None
    assert missing_title_row["points"] is None
    assert missing_title_row["comments_count"] is None
    assert missing_title_row["published_at"] is None


def test_parse_articles_handles_empty_and_malformed_html() -> None:
    assert parse_articles("", base_url=BASE_URL) == []
    assert parse_articles("   \n\t ", base_url=BASE_URL) == []

    malformed = "<html><table><tr class='athing'><td><span class='titleline'><a>Unclosed"
    records = parse_articles(malformed, base_url=BASE_URL)
    assert len(records) == 1
    assert records[0]["title"] == "Unclosed"
    assert records[0]["url"] is None
    assert records[0]["points"] is None
    assert records[0]["comments_count"] is None


def test_parse_articles_handles_invalid_timestamp_gracefully() -> None:
    html = """
    <table>
      <tr class="athing">
        <td><span class="rank">1.</span></td>
        <td><span class="titleline"><a href="https://example.org/a">Valid</a></span></td>
      </tr>
      <tr>
        <td class="subtext">
          <span class="score">12 points</span>
          <span class="age" title="not-a-timestamp"><a href="item?id=1">1h ago</a></span>
        </td>
      </tr>
    </table>
    """
    records = parse_articles(html, base_url=BASE_URL)
    assert len(records) == 1
    assert records[0]["published_at"] is None


def test_extract_next_page_url() -> None:
    html = _load_fixture()
    assert extract_next_page_url(html, base_url=BASE_URL) == "https://news.ycombinator.com/?p=2"
    assert extract_next_page_url("<html></html>", base_url=BASE_URL) is None
