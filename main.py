"""CLI entry point for the Tech News Scraper automated ETL pipeline."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import Optional, Sequence

from config import (
    DEFAULT_BASE_URL,
    DEFAULT_MAX_PAGES,
    DEFAULT_MAX_RETRIES,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_REQUEST_DELAY,
    DEFAULT_REQUEST_TIMEOUT,
    ScraperConfig,
)
from data_processor import process_articles, save_to_csv, save_to_json
from parser import parse_articles
from report import format_summary_report, generate_summary_metrics, save_summary_report
from scraper import TechNewsScraper

logger = logging.getLogger("tech_news_scraper")


def configure_logging(level: str = "INFO") -> None:
    """Configure consistent console logging."""
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def build_arg_parser() -> argparse.ArgumentParser:
    """Create the command-line argument parser."""
    parser = argparse.ArgumentParser(
        description="Tech News Scraper - Automated Web Scraping & Data Extraction ETL Pipeline"
    )
    parser.add_argument(
        "--url",
        default=DEFAULT_BASE_URL,
        help=f"Public starting URL to scrape (default: {DEFAULT_BASE_URL})",
    )
    parser.add_argument(
        "--pages",
        type=int,
        default=DEFAULT_MAX_PAGES,
        help=f"Maximum number of listing pages to fetch (default: {DEFAULT_MAX_PAGES})",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=DEFAULT_REQUEST_DELAY,
        help=f"Delay in seconds between page requests (default: {DEFAULT_REQUEST_DELAY})",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_REQUEST_TIMEOUT,
        help=f"HTTP request timeout in seconds (default: {DEFAULT_REQUEST_TIMEOUT})",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=DEFAULT_MAX_RETRIES,
        help=f"Max retries for transient failures (default: {DEFAULT_MAX_RETRIES})",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Directory for CSV, JSON, and report outputs (default: {DEFAULT_OUTPUT_DIR})",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=("DEBUG", "INFO", "WARNING", "ERROR"),
        help="Logging verbosity level (default: INFO)",
    )
    return parser


def run_pipeline(config: ScraperConfig) -> int:
    """Execute the full Extract -> Transform -> Load pipeline."""
    logger.info("Starting Tech News Scraper pipeline against %s", config.base_url)

    # Extract
    scraper = TechNewsScraper(config=config)
    pages, scrape_stats = scraper.scrape_pages(
        start_url=config.base_url,
        max_pages=config.max_pages,
    )

    # Transform
    raw_records = []
    for page_url, html in pages:
        raw_records.extend(parse_articles(html, base_url=page_url))
    cleaned_records, processing_stats = process_articles(raw_records)

    # Load
    save_to_csv(cleaned_records, config.csv_output_path)
    save_to_json(cleaned_records, config.json_output_path, source_url=config.base_url)

    metrics = generate_summary_metrics(
        articles=cleaned_records,
        scrape_stats=scrape_stats,
        processing_stats=processing_stats,
    )
    report_text = format_summary_report(metrics)
    save_summary_report(report_text, config.report_output_path)

    print(report_text)

    if scrape_stats.pages_succeeded == 0:
        logger.error("No pages were successfully scraped; review errors in the report.")
        return 1

    logger.info(
        "Pipeline completed successfully: %d articles saved to %s",
        len(cleaned_records),
        config.output_dir,
    )
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Parse CLI arguments and run the pipeline."""
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    configure_logging(args.log_level)

    try:
        config = ScraperConfig(
            base_url=args.url,
            max_pages=args.pages,
            request_delay=args.delay,
            request_timeout=args.timeout,
            max_retries=args.retries,
            output_dir=args.output_dir,
        )
    except ValueError as exc:
        logger.error("Invalid configuration: %s", exc)
        return 2

    return run_pipeline(config)


if __name__ == "__main__":
    sys.exit(main())
