"""HTTP scraping layer with robots.txt compliance, rate limiting, and retries."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Callable, Optional
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests

from config import RETRYABLE_STATUS_CODES, ScraperConfig
from parser import extract_next_page_url

logger = logging.getLogger(__name__)

# Indicators that a response is an anti-bot or CAPTCHA challenge page.
_CHALLENGE_MARKERS = (
    "g-recaptcha",
    "hcaptcha",
    "cf-turnstile",
    "captcha-delivery",
    "verify you are human",
)


@dataclass
class FetchResult:
    """Result returned for a single page fetch operation."""

    url: str
    html: Optional[str] = None
    status_code: Optional[int] = None
    error: Optional[str] = None
    attempts: int = 0
    retries: int = 0
    blocked_by_robots: bool = False
    challenge_detected: bool = False

    @property
    def ok(self) -> bool:
        return self.html is not None and self.error is None


@dataclass
class ScrapeStats:
    """Execution metrics collected while scraping target pages."""

    pages_requested: int = 0
    pages_succeeded: int = 0
    failed_requests: int = 0
    retries_performed: int = 0
    blocked_by_robots: bool = False
    challenge_detected: bool = False
    execution_time_seconds: float = 0.0
    errors: list[str] = field(default_factory=list)


class TechNewsScraper:
    """Polite HTTP client for extracting publicly accessible tech news HTML."""

    def __init__(
        self,
        config: Optional[ScraperConfig] = None,
        session: Optional[requests.Session] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config or ScraperConfig()
        self.session = session or requests.Session()
        self.sleep_fn = sleep_fn
        self._robots_cache: dict[str, tuple[Optional[RobotFileParser], Optional[float], bool]] = {}
        self._configure_headers()

    def _configure_headers(self) -> None:
        """Apply descriptive, transparent request headers."""
        self.session.headers.update(
            {
                "User-Agent": self.config.user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
            }
        )

    def _get_robots_policy(
        self, url: str
    ) -> tuple[Optional[RobotFileParser], Optional[float], bool]:
        """Fetch and cache robots.txt policy for the target origin.

        Returns a tuple of (parser, crawl_delay_seconds, accessible).
        - On HTTP 404 (no robots.txt), crawling is permitted by RFC 9309.
        - On HTTP 401/403, fail closed and disallow scraping.
        - On transient network errors, fail closed so restrictions are not bypassed.
        """
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin in self._robots_cache:
            return self._robots_cache[origin]

        robots_url = f"{origin}/robots.txt"
        logger.info("Checking robots.txt policy at %s", robots_url)
        try:
            response = self.session.get(
                robots_url,
                timeout=self.config.request_timeout,
            )
        except requests.RequestException as exc:
            logger.warning("Unable to retrieve robots.txt (%s): %s", robots_url, exc)
            policy = (None, None, False)
            self._robots_cache[origin] = policy
            return policy

        if response.status_code == 404:
            logger.info("No robots.txt found at %s (HTTP 404); proceeding politely.", robots_url)
            policy = (None, None, True)
        elif response.status_code in (401, 403):
            logger.warning(
                "Access to robots.txt denied at %s (HTTP %s); stopping.",
                robots_url,
                response.status_code,
            )
            policy = (None, None, False)
        elif 200 <= response.status_code < 300:
            rp = RobotFileParser()
            rp.set_url(robots_url)
            rp.parse(response.text.splitlines())
            delay = rp.crawl_delay(self.config.user_agent)
            crawl_delay = float(delay) if delay is not None else None
            policy = (rp, crawl_delay, True)
        else:
            logger.warning(
                "Unexpected status HTTP %s when fetching %s; proceeding with caution disabled.",
                response.status_code,
                robots_url,
            )
            policy = (None, None, False)

        self._robots_cache[origin] = policy
        return policy

    def check_robots(self, url: str) -> tuple[bool, Optional[float]]:
        """Check whether robots.txt allows fetching *url*.

        Returns (allowed, effective_crawl_delay).
        """
        if not self.config.respect_robots_txt:
            return True, None

        rp, crawl_delay, accessible = self._get_robots_policy(url)
        if not accessible:
            return False, crawl_delay
        if rp is None:
            return True, crawl_delay
        return rp.can_fetch(self.config.user_agent, url), crawl_delay

    def _compute_backoff_delay(
        self, retry_index: int, retry_after_header: Optional[str] = None
    ) -> float:
        """Compute wait time before the next retry attempt."""
        if retry_after_header:
            try:
                parsed_after = float(retry_after_header.strip())
                if parsed_after >= 0:
                    return min(parsed_after, self.config.max_retry_after)
            except ValueError:
                pass
        return self.config.backoff_factor * (2**retry_index)

    @staticmethod
    def _contains_anti_bot_challenge(html: str) -> bool:
        """Heuristically detect obvious CAPTCHA or anti-bot interstitial pages."""
        snippet = html[:20000].lower()
        # Do not false-positive on a real Hacker News listing mentioning CAPTCHAs in a title.
        if 'class="athing' in snippet or "class='athing" in snippet:
            return False
        return any(marker in snippet for marker in _CHALLENGE_MARKERS)

    def fetch_page(self, url: str) -> FetchResult:
        """Fetch a single HTML page with robots.txt checks and exponential backoff."""
        allowed, _ = self.check_robots(url)
        if not allowed:
            msg = f"Scraping disallowed or robots.txt unavailable for {url}"
            logger.warning(msg)
            return FetchResult(url=url, error=msg, blocked_by_robots=True)

        total_allowed_attempts = self.config.max_retries + 1
        last_error: Optional[str] = None
        last_status: Optional[int] = None
        retries = 0

        for attempt in range(total_allowed_attempts):
            attempt_num = attempt + 1
            try:
                logger.info(
                    "Fetching %s (attempt %d/%d)",
                    url,
                    attempt_num,
                    total_allowed_attempts,
                )
                response = self.session.get(
                    url,
                    timeout=self.config.request_timeout,
                )
                last_status = response.status_code

                if response.status_code == 200:
                    html = response.text
                    if self._contains_anti_bot_challenge(html):
                        msg = (
                            f"Anti-bot or CAPTCHA challenge detected on {url}; "
                            "stopping without bypassing."
                        )
                        logger.warning(msg)
                        return FetchResult(
                            url=url,
                            status_code=response.status_code,
                            error=msg,
                            attempts=attempt_num,
                            retries=retries,
                            challenge_detected=True,
                        )
                    return FetchResult(
                        url=url,
                        html=html,
                        status_code=response.status_code,
                        attempts=attempt_num,
                        retries=retries,
                    )

                if response.status_code in RETRYABLE_STATUS_CODES:
                    last_error = f"HTTP {response.status_code} for {url}"
                    if attempt < self.config.max_retries:
                        delay = self._compute_backoff_delay(
                            attempt, response.headers.get("Retry-After")
                        )
                        retries += 1
                        logger.warning(
                            "%s; retrying in %.2fs (retry %d/%d).",
                            last_error,
                            delay,
                            retries,
                            self.config.max_retries,
                        )
                        self.sleep_fn(delay)
                        continue
                    return FetchResult(
                        url=url,
                        status_code=last_status,
                        error=last_error,
                        attempts=attempt_num,
                        retries=retries,
                    )

                # Non-retryable HTTP errors (e.g., 400, 401, 403, 404).
                last_error = f"Non-retryable HTTP {response.status_code} for {url}"
                logger.error(last_error)
                return FetchResult(
                    url=url,
                    status_code=last_status,
                    error=last_error,
                    attempts=attempt_num,
                    retries=retries,
                )

            except (requests.Timeout, requests.ConnectionError) as exc:
                last_error = f"{type(exc).__name__} while fetching {url}: {exc}"
                if attempt < self.config.max_retries:
                    delay = self._compute_backoff_delay(attempt)
                    retries += 1
                    logger.warning(
                        "%s; retrying in %.2fs (retry %d/%d).",
                        last_error,
                        delay,
                        retries,
                        self.config.max_retries,
                    )
                    self.sleep_fn(delay)
                    continue
                logger.error("Exhausted retries for %s: %s", url, last_error)
                return FetchResult(
                    url=url,
                    status_code=last_status,
                    error=last_error,
                    attempts=attempt_num,
                    retries=retries,
                )
            except requests.RequestException as exc:
                last_error = f"Request failed for {url}: {exc}"
                logger.error(last_error)
                return FetchResult(
                    url=url,
                    status_code=last_status,
                    error=last_error,
                    attempts=attempt_num,
                    retries=retries,
                )

        return FetchResult(
            url=url,
            status_code=last_status,
            error=last_error or f"Unknown failure fetching {url}",
            attempts=total_allowed_attempts,
            retries=retries,
        )

    def scrape_pages(
        self,
        start_url: Optional[str] = None,
        max_pages: Optional[int] = None,
    ) -> tuple[list[tuple[str, str]], ScrapeStats]:
        """Scrape up to *max_pages* starting from *start_url*.

        Returns a list of ``(page_url, html)`` pairs and aggregated ``ScrapeStats``.
        """
        target_url = start_url or self.config.base_url
        page_limit = max_pages if max_pages is not None else self.config.max_pages
        if page_limit < 1:
            raise ValueError("max_pages must be at least 1.")

        stats = ScrapeStats()
        pages: list[tuple[str, str]] = []
        visited: set[str] = set()
        current_url: Optional[str] = target_url
        start_time = time.perf_counter()

        try:
            for page_index in range(page_limit):
                if not current_url or current_url in visited:
                    break
                visited.add(current_url)

                if page_index > 0:
                    _, crawl_delay = self.check_robots(current_url)
                    delay = max(self.config.request_delay, crawl_delay or 0.0)
                    if delay > 0:
                        logger.info("Rate limiting: sleeping %.2fs before next request.", delay)
                        self.sleep_fn(delay)

                stats.pages_requested += 1
                result = self.fetch_page(current_url)
                stats.retries_performed += result.retries

                if result.blocked_by_robots:
                    stats.blocked_by_robots = True
                    stats.failed_requests += 1
                    if result.error:
                        stats.errors.append(result.error)
                    break

                if result.challenge_detected:
                    stats.challenge_detected = True
                    stats.failed_requests += 1
                    if result.error:
                        stats.errors.append(result.error)
                    break

                if not result.ok or result.html is None:
                    stats.failed_requests += 1
                    if result.error:
                        stats.errors.append(result.error)
                    break

                stats.pages_succeeded += 1
                pages.append((current_url, result.html))

                if page_index + 1 < page_limit:
                    next_url = extract_next_page_url(result.html, base_url=current_url)
                    if not next_url:
                        logger.info("No further pagination link found after %s.", current_url)
                        break
                    current_url = next_url
        finally:
            stats.execution_time_seconds = round(time.perf_counter() - start_time, 4)

        return pages, stats
