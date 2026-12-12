from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

import httpx

from .config import Settings
from .models import Validators
from .ratelimit import PerHostRateLimiter
from .robots import RobotsPolicy

RETRYABLE_STATUSES = {429, 500, 502, 503, 504}


@dataclass(frozen=True)
class FetchOutcome:
    kind: str  # "ok", "not_modified", "blocked", "error"
    status_code: int | None = None
    content: bytes = b""
    encoding: str | None = None
    validators: Validators = Validators()
    final_url: str = ""
    detail: str = ""
    attempts: int = 0


def _parse_retry_after(value: str | None, *, now: datetime) -> float | None:
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return float(value)
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when is None:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, (when - now).total_seconds())


class Fetcher:
    """HTTP fetching with robots checks, rate limiting, conditional GETs,
    and bounded retries.

    Only idempotent GETs are issued. Retries happen only for transport
    errors and 429/5xx responses listed in ``RETRYABLE_STATUSES``; other
    HTTP errors are reported, not retried. If a robots.txt cannot be
    retrieved, the origin is treated as allowing fetches — the same
    fallback most crawlers use.
    """

    def __init__(
        self,
        client: httpx.Client,
        settings: Settings,
        *,
        sleep: Callable[[float], None] = time.sleep,
        jitter: Callable[[], float] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._client = client
        self._settings = settings
        self._sleep = sleep
        self._jitter = jitter or (lambda: random.uniform(0.0, 0.25))
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._limiter = PerHostRateLimiter(settings.min_interval_per_host_seconds)
        self._robots_cache: dict[str, RobotsPolicy] = {}
        self._robots_lock = threading.Lock()

    # -- robots ---------------------------------------------------------------

    def _robots_policy(self, origin: str) -> RobotsPolicy:
        with self._robots_lock:
            cached = self._robots_cache.get(origin)
        if cached is not None:
            return cached
        policy = RobotsPolicy.allow_all()
        try:
            response = self._client.get(
                f"{origin}/robots.txt",
                headers={"User-Agent": self._settings.user_agent},
            )
            if response.status_code == 200:
                policy = RobotsPolicy.from_text(response.text)
        except httpx.HTTPError:
            policy = RobotsPolicy.allow_all()
        with self._robots_lock:
            self._robots_cache[origin] = policy
        return policy

    # -- main fetch -------------------------------------------------------------

    def fetch(self, url: str, validators: Validators) -> FetchOutcome:
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        policy = self._robots_policy(origin)
        if not policy.can_fetch(self._settings.user_agent, url):
            return FetchOutcome(
                kind="blocked",
                final_url=url,
                detail="robots.txt disallows this URL for our user agent",
            )
        crawl_delay = policy.crawl_delay(self._settings.user_agent)
        self._limiter.wait(parsed.netloc, crawl_delay)

        headers = {"User-Agent": self._settings.user_agent}
        if validators.etag:
            headers["If-None-Match"] = validators.etag
        if validators.last_modified:
            headers["If-Modified-Since"] = validators.last_modified

        attempts = 0
        while True:
            attempts += 1
            try:
                response = self._client.get(
                    url, headers=headers, follow_redirects=True
                )
            except httpx.TimeoutException as exc:
                if attempts <= self._settings.max_retries:
                    self._sleep(self._retry_delay(attempts - 1, None))
                    continue
                return FetchOutcome(
                    kind="error", final_url=url, attempts=attempts,
                    detail=f"timeout: {exc}",
                )
            except httpx.TransportError as exc:
                if attempts <= self._settings.max_retries:
                    self._sleep(self._retry_delay(attempts - 1, None))
                    continue
                return FetchOutcome(
                    kind="error", final_url=url, attempts=attempts,
                    detail=f"transport error: {exc}",
                )
            except httpx.HTTPError as exc:
                return FetchOutcome(
                    kind="error", final_url=url, attempts=attempts,
                    detail=f"request failed: {exc}",
                )

            if response.status_code == 304:
                return FetchOutcome(
                    kind="not_modified", status_code=304,
                    final_url=str(response.url), attempts=attempts,
                    detail="304 Not Modified",
                )
            if response.status_code in RETRYABLE_STATUSES:
                if attempts <= self._settings.max_retries:
                    retry_after = _parse_retry_after(
                        response.headers.get("retry-after"), now=self._clock()
                    )
                    self._sleep(self._retry_delay(attempts - 1, retry_after))
                    continue
                return FetchOutcome(
                    kind="error", status_code=response.status_code,
                    final_url=str(response.url), attempts=attempts,
                    detail=f"HTTP {response.status_code} after {attempts} attempt(s)",
                )
            if not 200 <= response.status_code < 300:
                return FetchOutcome(
                    kind="error", status_code=response.status_code,
                    final_url=str(response.url), attempts=attempts,
                    detail=f"HTTP {response.status_code}",
                )
            return FetchOutcome(
                kind="ok",
                status_code=response.status_code,
                content=response.content,
                encoding=response.encoding,
                validators=Validators(
                    etag=response.headers.get("etag"),
                    last_modified=response.headers.get("last-modified"),
                ),
                final_url=str(response.url),
                attempts=attempts,
            )

    def _retry_delay(self, retry_index: int, retry_after: float | None) -> float:
        settings = self._settings
        if retry_after is not None:
            base = min(retry_after, settings.retry_max_delay_seconds)
        else:
            base = min(
                settings.retry_base_delay_seconds * (2**retry_index),
                settings.retry_max_delay_seconds,
            )
        return base + self._jitter()
