"""NSE (National Stock Exchange) sits behind Akamai Bot Manager, which inspects the
TLS handshake (JA3 fingerprint), not just HTTP headers. Plain Python `requests` has a
bot-like TLS fingerprint, so NSE returns 404 on every /api/* call no matter what
headers we send.

The fix: impersonate a real Chrome TLS fingerprint using `curl_cffi`. With it, the
same endpoints return data. Install it with:  pip install curl_cffi

This module:
  1. opens a Chrome-impersonating session (curl_cffi) — falls back to plain requests
     if curl_cffi is not installed,
  2. warms cookies on the homepage + option-chain page,
  3. encodes params as %20 (NOT '+', which NSE treats as an unknown index),
  4. re-warms + retries on 401/403/404 or a non-JSON challenge page.
"""
import importlib.util
import logging
import time
from urllib.parse import urlencode, quote

from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from app.config import settings

logger = logging.getLogger(__name__)

_HAS_CFFI = importlib.util.find_spec("curl_cffi") is not None

# Only used by the plain-requests fallback. curl_cffi sets its own browser headers.
_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
}

_WARM_PAGES = ["/", "/option-chain"]


class NSESessionError(Exception):
    pass


class NSESession:
    def __init__(self) -> None:
        self.base = settings.nse_base_url.rstrip("/")
        self._session = None
        self._engine = None

    def _new_session(self):
        if _HAS_CFFI:
            from curl_cffi import requests as cffi  # noqa: PLC0415
            self._engine = "curl_cffi (chrome impersonation)"
            return cffi.Session(impersonate="chrome")
        import requests  # noqa: PLC0415
        s = requests.Session()
        s.headers.update(_HEADERS)
        self._engine = "requests (no TLS impersonation — may be blocked by NSE)"
        return s

    def _warm(self):
        s = self._new_session()
        for page in _WARM_PAGES:
            try:
                s.get(f"{self.base}{page}", timeout=15)
                time.sleep(0.5)
            except Exception as exc:  # noqa: BLE001
                logger.warning("warm-up page %s failed: %s", page, exc)
        try:
            ncookies = len(s.cookies)
        except Exception:  # noqa: BLE001
            ncookies = "?"
        logger.info("NSE session warmed via %s (%s cookies)", self._engine, ncookies)
        self._session = s
        return s

    @property
    def session(self):
        return self._session if self._session is not None else self._warm()

    @retry(
        reraise=True,
        stop=stop_after_attempt(4),
        wait=wait_exponential(multiplier=1, min=2, max=15),
        retry=retry_if_exception_type(NSESessionError),
    )
    def _direct(self, url: str) -> dict:
        time.sleep(settings.request_delay)
        try:
            resp = self.session.get(url, timeout=20)
        except Exception as exc:  # noqa: BLE001  (normalise engine-specific errors)
            self._warm()
            raise NSESessionError(f"request error on {url}: {exc}") from exc
        if resp.status_code in (401, 403, 404):
            logger.warning("NSE %s for %s -> re-warming and retrying", resp.status_code, url)
            self._warm()
            raise NSESessionError(f"status {resp.status_code} on {url}")
        if resp.status_code >= 400:
            raise NSESessionError(f"status {resp.status_code} on {url}")
        try:
            return resp.json()
        except Exception as exc:  # noqa: BLE001
            logger.warning("NSE returned non-JSON (challenge) for %s -> retrying", url)
            self._warm()
            raise NSESessionError(f"non-JSON response from {url}") from exc

    def get_json(self, path: str, params: dict | None = None) -> dict:
        url = path if path.startswith("http") else f"{self.base}{path}"
        if params:
            # quote_via=quote encodes spaces as %20 (requests' default '+' is rejected by NSE)
            url = f"{url}?{urlencode(params, quote_via=quote)}"
        return self._direct(url)

    def get_bytes(self, url: str) -> bytes:
        time.sleep(settings.request_delay)
        resp = self.session.get(url, timeout=60)
        resp.raise_for_status()
        return resp.content


# Module-level singleton so cookies are reused across the whole pipeline run.
nse = NSESession()