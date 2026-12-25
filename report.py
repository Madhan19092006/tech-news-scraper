"""Analytical summary report generation for extracted tech news datasets."""

from __future__ import annotations

import logging
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from scraper import ScrapeStats

logger = logging.getLogger(__name__)


def generate_summary_metrics(
    articles: list[dict[str, Any]],
    scrape_stats: Optional[ScrapeStats] = None,
    processing_stats: Optional[dict[str, int]] = None,
) -> dict[str, Any]:
    """Compute analytical summary metrics from cleaned articles and run statistics."""
    points_values = [
        item["points"]
        for item in articles
        if isinstance(item.get("points"), int) and not isinstance(item.get("points"), bool)
    ]
    comments_values = [
        item["comments_count"]
        for item in articles
        if isinstance(item.get("comments_count"), int)
        and not isinstance(item.get("comments_count"), bool)
    ]

    domain_counts = Counter(
        item["source_domain"]
        for item in articles
        if isinstance(item.get("source_domain"), str) and item["source_domain"].strip()
    )
    articles_without_domain = sum(
        1
        for item in articles
        if not (isinstance(item.get("source_domain"), str) and item["source_domain"].strip())
    )
    sorted_domains = sorted(domain_counts.items(), key=lambda pair: (-pair[1], pair[0]))

    highest_point_article: Optional[dict[str, Any]] = None
    point_candidates = [
        item
        for item in articles
        if isinstance(item.get("points"), int) and not isinstance(item.get("points"), bool)
    ]
    if point_candidates:
        top = max(
            point_candidates,
            key=lambda item: (
                item["points"],
                item["comments_count"] if isinstance(item.get("comments_count"), int) else -1,
            ),
        )
        highest_point_article = {
            "title": top.get("title"),
            "url": top.get("url"),
            "source_domain": top.get("source_domain"),
            "points": top.get("points"),
            "comments_count": top.get("comments_count"),
            "rank": top.get("rank"),
        }

    average_points = (
        round(sum(points_values) / len(points_values), 2) if points_values else None
    )
    average_comments = (
        round(sum(comments_values) / len(comments_values), 2)
        if comments_values
        else None
    )

    stats = scrape_stats or ScrapeStats()
    return {
        "generated_at": datetime.now(tz=timezone.utc).isoformat(),
        "total_articles": len(articles),
        "unique_domains": len(domain_counts),
        "articles_with_points": len(points_values),
        "average_points": average_points,
        "highest_point_article": highest_point_article,
        "articles_with_comments": len(comments_values),
        "average_comments": average_comments,
        "domain_article_counts": sorted_domains,
        "articles_without_domain": articles_without_domain,
        "pages_requested": stats.pages_requested,
        "pages_succeeded": stats.pages_succeeded,
        "execution_time_seconds": round(stats.execution_time_seconds, 4),
        "failed_requests": stats.failed_requests,
        "retries_performed": stats.retries_performed,
        "blocked_by_robots": stats.blocked_by_robots,
        "challenge_detected": stats.challenge_detected,
        "errors": list(stats.errors),
        "processing_stats": dict(processing_stats) if processing_stats else None,
    }


def format_summary_report(metrics: dict[str, Any]) -> str:
    """Format analytical metrics into a clean human-readable text report."""
    avg_points = (
        f"{metrics['average_points']:.2f}"
        if metrics.get("average_points") is not None
        else "N/A"
    )
    avg_comments = (
        f"{metrics['average_comments']:.2f}"
        if metrics.get("average_comments") is not None
        else "N/A"
    )

    lines = [
        "=" * 64,
        "TECH NEWS SCRAPER - ANALYTICAL SUMMARY REPORT",
        "=" * 64,
        f"Generated At (UTC)       : {metrics.get('generated_at', 'N/A')}",
        "",
        "DATASET OVERVIEW",
        "-" * 64,
        f"Total Articles Extracted : {metrics['total_articles']}",
        f"Unique Domains           : {metrics['unique_domains']}",
        f"Average Points           : {avg_points} (n={metrics.get('articles_with_points', 0)})",
        f"Average Comments         : {avg_comments} (n={metrics.get('articles_with_comments', 0)})",
        "",
        "HIGHEST-POINT ARTICLE",
        "-" * 64,
    ]

    top = metrics.get("highest_point_article")
    if top:
        lines.extend(
            [
                f"Title                    : {top.get('title')}",
                f"Points                   : {top.get('points')}",
                f"Comments                 : {top.get('comments_count') if top.get('comments_count') is not None else 'N/A'}",
                f"Domain                   : {top.get('source_domain') or 'N/A'}",
                f"Rank                     : {top.get('rank') if top.get('rank') is not None else 'N/A'}",
                f"URL                      : {top.get('url')}",
            ]
        )
    else:
        lines.append("No articles with numeric points available.")

    lines.extend(
        [
            "",
            "EXECUTION METRICS",
            "-" * 64,
            f"Pages Requested          : {metrics.get('pages_requested', 0)}",
            f"Pages Succeeded          : {metrics.get('pages_succeeded', 0)}",
            f"Scraping Execution Time  : {metrics.get('execution_time_seconds', 0.0):.4f} seconds",
            f"Failed Request Count     : {metrics.get('failed_requests', 0)}",
            f"Retries Performed        : {metrics.get('retries_performed', 0)}",
            f"Blocked by robots.txt    : {'Yes' if metrics.get('blocked_by_robots') else 'No'}",
            f"Challenge Detected       : {'Yes' if metrics.get('challenge_detected') else 'No'}",
        ]
    )

    errors = metrics.get("errors") or []
    if errors:
        lines.append("Errors Recorded          :")
        for err in errors:
            lines.append(f"  - {err}")

    processing = metrics.get("processing_stats")
    if processing:
        lines.extend(
            [
                "",
                "DATA QUALITY & CLEANING",
                "-" * 64,
                f"Raw Rows Parsed          : {processing.get('raw_count', 0)}",
                f"Dropped (Missing Title)  : {processing.get('dropped_missing_title', 0)}",
                f"Dropped (Invalid URL)    : {processing.get('dropped_invalid_url', 0)}",
                f"Dropped (Duplicates)     : {processing.get('dropped_duplicates', 0)}",
                f"Valid Records Saved      : {processing.get('valid_count', 0)}",
            ]
        )

    lines.extend(
        [
            "",
            "DOMAIN-WISE ARTICLE COUNT",
            "-" * 64,
        ]
    )
    domain_counts = metrics.get("domain_article_counts") or []
    if domain_counts:
        for domain, count in domain_counts:
            lines.append(f"  {domain:<38} {count}")
    else:
        lines.append("  No domain data available.")

    missing_domain_count = metrics.get("articles_without_domain", 0)
    if missing_domain_count:
        lines.append(f"  {'(no domain)':<38} {missing_domain_count}")

    lines.append("=" * 64)
    return "\n".join(lines) + "\n"


def save_summary_report(report_text: str, output_path: Path) -> Path:
    """Write the formatted analytical summary report to disk."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(report_text, encoding="utf-8")
    logger.info("Saved summary report: %s", output_path)
    return output_path
