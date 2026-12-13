"""A polite HTTP client: identifies itself, rate-limits per host, retries, and honours robots.txt."""
from __future__ import annotations

import time
import urllib.robotparser
from urllib.parse import urlsplit

import httpx

USER_AGENT = "ArapporNewsletter/1.0 (+https://arappor.org)"
UA_TOKEN = "ArapporNewsletter"


class FetchError(Exception):
    pass


class PoliteClient:
    def __init__(self, min_interval: dict[str, float] | None = None, default_interval: float = 1.0,
                 retries: int = 3, timeout: float = 30.0):
        self.min_interval = dict(min_interval or {})
        self.default_interval = default_interval
        self.retries = retries
        self._client = httpx.Client(timeout=timeout, follow_redirects=True)
        self._sleep = time.sleep
        self._now = time.monotonic
        self._last: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}

    def wait(self, host: str) -> None:
        """Block until this host's minimum interval since the last request has passed."""
        interval = self.min_interval.get(host, self.default_interval)
        last = self._last.get(host)
        if last is not None:
            gap = self._now() - last
            if gap < interval:
                self._sleep(interval - gap)
        self._last[host] = self._now()

    def get(self, url: str, **kw) -> httpx.Response:
        host = urlsplit(url).netloc.lower()
        headers = {"User-Agent": USER_AGENT, **kw.pop("headers", {})}
        last_problem = ""
        for attempt in range(self.retries):
            self.wait(host)
            try:
                resp = self._client.get(url, headers=headers, **kw)
            except (httpx.TransportError, httpx.TimeoutException) as e:
                last_problem = type(e).__name__
            except (httpx.HTTPError, httpx.InvalidURL) as e:  # redirect loops, bad URLs: retrying won't help
                raise FetchError(f"{host}: {type(e).__name__}") from e
            else:
                if resp.status_code == 429 or resp.status_code >= 500:
                    last_problem = f"HTTP {resp.status_code}"
                else:
                    return resp
            if attempt < self.retries - 1:
                self._sleep(2 ** attempt)
        raise FetchError(f"{host}: {last_problem} after {self.retries} attempts")

    def allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        host = parts.netloc.lower()
        if host not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                resp = self.get(f"{parts.scheme}://{host}/robots.txt")
                if resp.status_code >= 400:
                    rp = None
                else:
                    rp.parse(resp.text.splitlines())
            except FetchError:
                rp = None
            self._robots[host] = rp
        rp = self._robots[host]
        return True if rp is None else rp.can_fetch(UA_TOKEN, url)
