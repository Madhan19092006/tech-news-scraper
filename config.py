"""Configuration settings for the Tech News Scraper ETL pipeline."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_BASE_URL = "https://news.ycombinator.com/"
DEFAULT_USER_AGENT = (
    "TechNewsScraper/1.0 "
    "(Automated Tech News ETL Pipeline; Python Requests/BeautifulSoup)"
)
DEFAULT_OUTPUT_DIR = Path("output")
DEFAULT_CSV_FILENAME = "news_articles.csv"
DEFAULT_JSON_FILENAME = "news_articles.json"
DEFAULT_REPORT_FILENAME = "summary_report.txt"

DEFAULT_MAX_PAGES = 1
DEFAULT_REQUEST_TIMEOUT = 10.0
DEFAULT_REQUEST_DELAY = 1.5
DEFAULT_MAX_RETRIES = 3
DEFAULT_BACKOFF_FACTOR = 1.5
DEFAULT_MAX_RETRY_AFTER = 30.0
RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})


@dataclass(frozen=True)
class ScraperConfig:
    """Validated runtime configuration for scraping and output generation."""

    base_url: str = DEFAULT_BASE_URL
    user_agent: str = DEFAULT_USER_AGENT
    max_pages: int = DEFAULT_MAX_PAGES
    request_timeout: float = DEFAULT_REQUEST_TIMEOUT
    request_delay: float = DEFAULT_REQUEST_DELAY
    max_retries: int = DEFAULT_MAX_RETRIES
    backoff_factor: float = DEFAULT_BACKOFF_FACTOR
    max_retry_after: float = DEFAULT_MAX_RETRY_AFTER
    respect_robots_txt: bool = True
    output_dir: Path = DEFAULT_OUTPUT_DIR
    csv_filename: str = DEFAULT_CSV_FILENAME
    json_filename: str = DEFAULT_JSON_FILENAME
    report_filename: str = DEFAULT_REPORT_FILENAME

    def __post_init__(self) -> None:
        if self.max_pages < 1:
            raise ValueError("max_pages must be at least 1.")
        if self.request_timeout <= 0:
            raise ValueError("request_timeout must be greater than 0.")
        if self.request_delay < 0:
            raise ValueError("request_delay cannot be negative.")
        if self.max_retries < 0:
            raise ValueError("max_retries cannot be negative.")
        if self.backoff_factor < 0:
            raise ValueError("backoff_factor cannot be negative.")
        if not self.user_agent.strip():
            raise ValueError("user_agent must be a non-empty string.")

    @property
    def csv_output_path(self) -> Path:
        return self.output_dir / self.csv_filename

    @property
    def json_output_path(self) -> Path:
        return self.output_dir / self.json_filename

    @property
    def report_output_path(self) -> Path:
        return self.output_dir / self.report_filename

    @classmethod
    def from_env(cls) -> "ScraperConfig":
        """Build configuration from environment variables with safe defaults."""
        return cls(
            base_url=os.getenv("TNS_BASE_URL", DEFAULT_BASE_URL),
            user_agent=os.getenv("TNS_USER_AGENT", DEFAULT_USER_AGENT),
            max_pages=int(os.getenv("TNS_MAX_PAGES", str(DEFAULT_MAX_PAGES))),
            request_timeout=float(
                os.getenv("TNS_REQUEST_TIMEOUT", str(DEFAULT_REQUEST_TIMEOUT))
            ),
            request_delay=float(
                os.getenv("TNS_REQUEST_DELAY", str(DEFAULT_REQUEST_DELAY))
            ),
            max_retries=int(os.getenv("TNS_MAX_RETRIES", str(DEFAULT_MAX_RETRIES))),
            backoff_factor=float(
                os.getenv("TNS_BACKOFF_FACTOR", str(DEFAULT_BACKOFF_FACTOR))
            ),
            output_dir=Path(os.getenv("TNS_OUTPUT_DIR", str(DEFAULT_OUTPUT_DIR))),
        )
