"""Polite HTTP client for vbpl.vn: hard path checks, robots.txt, delay between requests, retries.

No network use at module level; every request goes through VbplClient.
"""
from __future__ import annotations

import logging
import time
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from ingest.config import Settings

log = logging.getLogger(__name__)

VBPL_HOST = "vbpl.vn"
ROBOTS_URL = f"https://{VBPL_HOST}/robots.txt"
# Only these paths may be accessed
ALLOWED_PATH_PREFIXES = ("/van-ban/chi-tiet/", "/sitemap.xml", "/sitemap/", "/robots.txt")
# D-11; Python's robotparser matches the FIRST rule, so these must be blocked hard
FORBIDDEN_PATH_PREFIXES = ("/api/", "/Pages/")
RETRY_STATUS = {429, 500, 502, 503, 504}
MAX_ATTEMPTS = 3


class ForbiddenUrlError(RuntimeError):
    """URL outside the allowed list (host, scheme, path)."""


class RobotsError(RuntimeError):
    """Could not read robots.txt. Fail closed: do not crawl while the rules are unknown."""


def check_url_allowed(url: str) -> None:
    """Hard-block every URL that is not https on vbpl.vn or is not in the allowed path list."""
    p = urlsplit(url)
    if p.scheme != "https" or p.hostname != VBPL_HOST:
        raise ForbiddenUrlError(f"Only https://{VBPL_HOST} may be accessed: {url}")
    if p.path.startswith(FORBIDDEN_PATH_PREFIXES):
        raise ForbiddenUrlError(f"Forbidden path (D-11): {url}")
    if not p.path.startswith(ALLOWED_PATH_PREFIXES):
        raise ForbiddenUrlError(f"Path not in the allowed list: {url}")


class RateLimiter:
    """Guarantee a minimum gap of `min_delay` seconds between two wait() calls."""

    def __init__(self, min_delay: float, clock=time.monotonic, sleep=time.sleep) -> None:
        self.min_delay = min_delay
        self._clock = clock
        self._sleep = sleep
        self._last: float | None = None

    def wait(self) -> None:
        if self._last is not None:
            remaining = self.min_delay - (self._clock() - self._last)
            if remaining > 0:
                self._sleep(remaining)
        self._last = self._clock()


def _retry_after_seconds(resp: httpx.Response) -> float | None:
    """Read Retry-After as a number of seconds. Ignore the date format."""
    value = resp.headers.get("Retry-After", "").strip()
    return float(value) if value.isdigit() else None


class VbplClient:
    """HTTP client for vbpl.vn. Use it as a context manager."""

    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        self._ua = settings.ingest_user_agent
        self._limiter = RateLimiter(settings.ingest_min_delay_s)
        self._client = httpx.Client(
            headers={"User-Agent": self._ua, "Accept-Language": "vi"},
            timeout=settings.ingest_timeout_s,
            follow_redirects=True,
            transport=transport,
        )
        self._robots: RobotFileParser | None = None
        self._robots_cache = settings.raw_vbpl_dir / "robots.txt"

    def __enter__(self) -> VbplClient:
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def robots(self) -> RobotFileParser:
        """Download robots.txt once per session, keep a copy, and apply Crawl-delay if present."""
        if self._robots is None:
            resp = self._request(ROBOTS_URL)
            if resp.status_code == 200:
                text = resp.text
            elif resp.status_code == 404:
                text = ""   # no robots.txt: RobotFileParser treats this as allowed
            else:
                raise RobotsError(f"Could not read robots.txt, HTTP {resp.status_code}")
            self._robots_cache.parent.mkdir(parents=True, exist_ok=True)
            self._robots_cache.write_text(text, encoding="utf-8")
            rp = RobotFileParser()
            rp.parse(text.splitlines())
            delay = rp.crawl_delay(self._ua)
            if delay:
                try:
                    self._limiter.min_delay = max(self._limiter.min_delay, float(delay))
                except (TypeError, ValueError):
                    log.warning("Could not parse Crawl-delay: %r", delay)
            self._robots = rp
        return self._robots

    def is_allowed(self, url: str) -> bool:
        """True if the URL passes the hard block AND robots.txt allows it."""
        try:
            check_url_allowed(url)
        except ForbiddenUrlError:
            return False
        return self.robots().can_fetch(self._ua, url)

    def get(self, url: str) -> httpx.Response:
        check_url_allowed(url)
        if not self.robots().can_fetch(self._ua, url):
            raise ForbiddenUrlError(f"robots.txt does not allow: {url}")
        return self._request(url)

    def _request(self, url: str) -> httpx.Response:
        """At most MAX_ATTEMPTS tries; each one goes through the RateLimiter and is logged."""
        check_url_allowed(url)
        for attempt in range(1, MAX_ATTEMPTS + 1):
            self._limiter.wait()
            started = time.monotonic()
            try:
                resp = self._client.get(url)
            except httpx.TransportError as exc:
                log.warning("GET %s network error (attempt %d): %s", url, attempt, exc)
                if attempt == MAX_ATTEMPTS:
                    raise
                time.sleep(10 * attempt)
                continue
            elapsed = time.monotonic() - started
            log.info("GET %s -> %d (%d bytes, %.1fs)", url, resp.status_code, len(resp.content), elapsed)
            check_url_allowed(str(resp.url))   # check again after the redirect
            if resp.status_code in RETRY_STATUS and attempt < MAX_ATTEMPTS:
                wait_s = _retry_after_seconds(resp) or 15.0 * attempt
                log.warning("HTTP %d, waiting %.0fs before retrying", resp.status_code, wait_s)
                time.sleep(wait_s)
                continue
            return resp
        raise RuntimeError("This branch should not be reached")   # pragma: no cover
