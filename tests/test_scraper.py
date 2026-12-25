"""Unit tests for HTTP scraping, retries, HTTP errors, and robots.txt handling.

All network interactions are mocked; no real HTTP requests are made.
"""

from typing import Any, Optional

import requests

from config import ScraperConfig
from scraper import TechNewsScraper


class FakeResponse:
    """Minimal mock mimicking ``requests.Response``."""

    def __init__(
        self,
        status_code: int,
        text: str = "",
        headers: Optional[dict[str, str]] = None,
    ) -> None:
        self.status_code = status_code
        self.text = text
        self.headers = headers or {}


class FakeSession:
    """Minimal mock mimicking ``requests.Session`` with scripted outcomes."""

    def __init__(self, responses_by_url: dict[str, list[Any]]) -> None:
        self.headers: dict[str, str] = {}
        self.calls: list[tuple[str, float]] = []
        self._responses = {k: list(v) for k, v in responses_by_url.items()}

    def get(self, url: str, timeout: float = 10.0) -> FakeResponse:
        self.calls.append((url, timeout))
        queue = self._responses.get(url)
        if not queue:
            raise AssertionError(f"Unexpected mocked GET request for {url}")
        outcome = queue.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def test_scraper_sets_custom_user_agent_and_timeout() -> None:
    session = FakeSession(
        {
            "https://example.test/robots.txt": [FakeResponse(404)],
            "https://example.test/": [FakeResponse(200, "<html></html>")],
        }
    )
    config = ScraperConfig(
        base_url="https://example.test/",
        user_agent="CustomScraper/2.0",
        request_timeout=7.5,
    )
    scraper = TechNewsScraper(config=config, session=session, sleep_fn=lambda _: None)
    result = scraper.fetch_page("https://example.test/")

    assert result.ok
    assert session.headers["User-Agent"] == "CustomScraper/2.0"
    assert session.calls[1] == ("https://example.test/", 7.5)


def test_fetch_page_retries_with_exponential_backoff_and_succeeds() -> None:
    sleep_calls: list[float] = []
    session = FakeSession(
        {
            "https://example.test/robots.txt": [FakeResponse(404)],
            "https://example.test/": [
                FakeResponse(503, "Service Unavailable"),
                requests.Timeout("timed out"),
                FakeResponse(200, "<html><body>OK</body></html>"),
            ],
        }
    )
    config = ScraperConfig(
        base_url="https://example.test/",
        max_retries=3,
        backoff_factor=1.5,
    )
    scraper = TechNewsScraper(config=config, session=session, sleep_fn=sleep_calls.append)
    result = scraper.fetch_page("https://example.test/")

    assert result.ok
    assert result.attempts == 3
    assert result.retries == 2
    assert sleep_calls == [1.5, 3.0]


def test_fetch_page_respects_retry_after_header_on_429() -> None:
    sleep_calls: list[float] = []
    session = FakeSession(
        {
            "https://example.test/robots.txt": [FakeResponse(404)],
            "https://example.test/": [
                FakeResponse(429, "Too Many Requests", headers={"Retry-After": "4"}),
                FakeResponse(200, "<html>OK</html>"),
            ],
        }
    )
    config = ScraperConfig(base_url="https://example.test/", max_retries=2, backoff_factor=1.0)
    scraper = TechNewsScraper(config=config, session=session, sleep_fn=sleep_calls.append)
    result = scraper.fetch_page("https://example.test/")

    assert result.ok
    assert sleep_calls == [4.0]


def test_fetch_page_stops_immediately_on_non_retryable_http_error() -> None:
    sleep_calls: list[float] = []
    session = FakeSession(
        {
            "https://example.test/robots.txt": [FakeResponse(404)],
            "https://example.test/": [FakeResponse(404, "Not Found")],
        }
    )
    config = ScraperConfig(base_url="https://example.test/", max_retries=3)
    scraper = TechNewsScraper(config=config, session=session, sleep_fn=sleep_calls.append)
    result = scraper.fetch_page("https://example.test/")

    assert not result.ok
    assert result.status_code == 404
    assert result.attempts == 1
    assert result.retries == 0
    assert sleep_calls == []


def test_fetch_page_exhausts_retries_on_connection_error() -> None:
    sleep_calls: list[float] = []
    session = FakeSession(
        {
            "https://example.test/robots.txt": [FakeResponse(404)],
            "https://example.test/": [
                requests.ConnectionError("dns failed"),
                requests.ConnectionError("dns failed"),
                requests.ConnectionError("dns failed"),
            ],
        }
    )
    config = ScraperConfig(base_url="https://example.test/", max_retries=2, backoff_factor=0.5)
    scraper = TechNewsScraper(config=config, session=session, sleep_fn=sleep_calls.append)
    result = scraper.fetch_page("https://example.test/")

    assert not result.ok
    assert result.attempts == 3
    assert result.retries == 2
    assert sleep_calls == [0.5, 1.0]


def test_fetch_page_respects_robots_txt_disallow() -> None:
    session = FakeSession(
        {
            "https://example.test/robots.txt": [
                FakeResponse(200, "User-agent: *\nDisallow: /private/\n")
            ],
        }
    )
    config = ScraperConfig(base_url="https://example.test/private/news")
    scraper = TechNewsScraper(config=config, session=session, sleep_fn=lambda _: None)
    result = scraper.fetch_page("https://example.test/private/news")

    assert not result.ok
    assert result.blocked_by_robots is True
    assert len(session.calls) == 1  # Only robots.txt fetched.


def test_fetch_page_stops_on_captcha_challenge() -> None:
    session = FakeSession(
        {
            "https://example.test/robots.txt": [FakeResponse(404)],
            "https://example.test/": [
                FakeResponse(200, "<html><body>Please verify you are human</body></html>")
            ],
        }
    )
    config = ScraperConfig(base_url="https://example.test/")
    scraper = TechNewsScraper(config=config, session=session, sleep_fn=lambda _: None)
    result = scraper.fetch_page("https://example.test/")

    assert not result.ok
    assert result.challenge_detected is True


def test_scrape_pages_rate_limits_and_follows_pagination() -> None:
    sleep_calls: list[float] = []
    page1 = '<html><body><a class="morelink" href="?p=2">More</a></body></html>'
    page2 = "<html><body><p>Last page</p></body></html>"
    session = FakeSession(
        {
            "https://example.test/robots.txt": [
                FakeResponse(200, "User-agent: *\nCrawl-delay: 2\nAllow: /\n")
            ],
            "https://example.test/": [FakeResponse(200, page1)],
            "https://example.test/?p=2": [FakeResponse(200, page2)],
        }
    )
    config = ScraperConfig(
        base_url="https://example.test/",
        max_pages=2,
        request_delay=1.0,
    )
    scraper = TechNewsScraper(config=config, session=session, sleep_fn=sleep_calls.append)
    pages, stats = scraper.scrape_pages()

    assert len(pages) == 2
    assert stats.pages_requested == 2
    assert stats.pages_succeeded == 2
    assert stats.failed_requests == 0
    # Respects robots.txt Crawl-delay (2.0s) over smaller configured delay (1.0s).
    assert sleep_calls == [2.0]
