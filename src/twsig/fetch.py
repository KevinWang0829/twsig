"""Paced JSON fetcher with exponential backoff."""
import json
import logging
import time
import urllib.request

UA = "Mozilla/5.0 (research-client)"
TIMEOUT = 40
MAX_FAILS = 12

log = logging.getLogger("twsig.fetch")


def backoff(fails: int) -> float:
    """Seconds to wait after the `fails`-th consecutive failure."""
    return min(900, 20 * 2 ** min(fails, 6))


class FetchError(Exception):
    """Raised after too many consecutive failures for one URL."""


def _urllib_transport(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read().decode("utf-8")


class Fetcher:
    """Paces request starts at least `pause` seconds apart (one instance per host)."""

    def __init__(self, pause: float, transport=None, sleep=time.sleep, clock=time.time):
        self.pause = pause
        self.transport = transport or _urllib_transport
        self.sleep = sleep
        self.clock = clock
        self._last = None

    def _pace(self) -> None:
        if self._last is not None:
            wait = self._last + self.pause - self.clock()
            if wait > 0:
                self.sleep(wait)
        self._last = self.clock()

    def get_json(self, url: str) -> dict:
        fails = 0
        while True:
            self._pace()
            try:
                return json.loads(self.transport(url))
            except Exception as e:  # transport errors and non-JSON (rate-limit HTML) alike
                fails += 1
                what = f"{type(e).__name__}: {str(e)[:120]}"
                if fails >= MAX_FAILS:
                    log.error("giving up on %s after %d consecutive failures, last %s", url, fails, what)
                    raise FetchError(f"{url}: {fails} consecutive failures, last: {e!r}") from e
                wait = backoff(fails)
                log.warning("attempt %d/%d failed (%s) for %s; sleeping %.0f s", fails, MAX_FAILS, what, url, wait)
                self.sleep(wait)
