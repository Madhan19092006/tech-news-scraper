"""Unit tests for analytical summary report calculation and formatting."""

from pathlib import Path

from report import format_summary_report, generate_summary_metrics, save_summary_report
from scraper import ScrapeStats


def test_generate_summary_metrics_computes_expected_values() -> None:
    articles = [
        {
            "rank": 1,
            "title": "Story A",
            "url": "https://alpha.dev/a",
            "source_domain": "alpha.dev",
            "points": 100,
            "comments_count": 20,
        },
        {
            "rank": 2,
            "title": "Story B",
            "url": "https://alpha.dev/b",
            "source_domain": "alpha.dev",
            "points": 200,
            "comments_count": 40,
        },
        {
            "rank": 3,
            "title": "Story C",
            "url": "https://beta.org/c",
            "source_domain": "beta.org",
            "points": None,
            "comments_count": 0,
        },
    ]
    scrape_stats = ScrapeStats(
        pages_requested=2,
        pages_succeeded=2,
        failed_requests=0,
        retries_performed=1,
        execution_time_seconds=2.3456,
    )
    processing_stats = {
        "raw_count": 5,
        "dropped_missing_title": 1,
        "dropped_invalid_url": 0,
        "dropped_duplicates": 1,
        "valid_count": 3,
    }

    metrics = generate_summary_metrics(
        articles, scrape_stats=scrape_stats, processing_stats=processing_stats
    )

    assert metrics["total_articles"] == 3
    assert metrics["unique_domains"] == 2
    assert metrics["average_points"] == 150.0
    assert metrics["articles_with_points"] == 2
    assert metrics["highest_point_article"]["title"] == "Story B"
    assert metrics["highest_point_article"]["points"] == 200
    assert metrics["average_comments"] == 20.0
    assert metrics["domain_article_counts"] == [("alpha.dev", 2), ("beta.org", 1)]
    assert metrics["execution_time_seconds"] == 2.3456
    assert metrics["failed_requests"] == 0
    assert metrics["retries_performed"] == 1


def test_format_and_save_summary_report_for_empty_dataset(tmp_path: Path) -> None:
    scrape_stats = ScrapeStats(
        pages_requested=1,
        pages_succeeded=0,
        failed_requests=1,
        execution_time_seconds=0.5,
        errors=["HTTP 503 for https://news.ycombinator.com/"],
    )
    metrics = generate_summary_metrics([], scrape_stats=scrape_stats)
    text = format_summary_report(metrics)

    assert "Total Articles Extracted : 0" in text
    assert "Unique Domains           : 0" in text
    assert "Average Points           : N/A" in text
    assert "Average Comments         : N/A" in text
    assert "Failed Request Count     : 1" in text
    assert "HTTP 503" in text

    report_path = save_summary_report(text, tmp_path / "summary_report.txt")
    assert report_path.exists()
    assert report_path.read_text(encoding="utf-8") == text
