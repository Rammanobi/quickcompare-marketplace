"""PublicJsonAdapter: a DISABLED example of reading a public JSON endpoint with httpx.

It is never registered by default and policy.py allows only seed/fixture modes, so it cannot
run in the pipeline unless someone with permission (or a partner feed) turns it on.
Behaviour shown: honest User-Agent, timeout, retry with backoff on 429/5xx honouring
Retry-After, and Blocked on 403 or a challenge page. It never tries to get around a block.
"""

import time
from collections.abc import Callable
from decimal import Decimal

import httpx

from app.comparator.adapters.base import (
    Blocked,
    ParseError,
    RawListing,
    RawPage,
    SourceAdapter,
    TransientError,
)

USER_AGENT = "QuickCompareDemo/0.1 (price comparison demo; contact the project owner)"
CHALLENGE_MARKERS = ("captcha", "verify you are human", "access denied", "challenge-platform")
ENABLED_BY_DEFAULT = False


class PublicJsonAdapter(SourceAdapter):
    mode = "feed"
    enabled_by_default = ENABLED_BY_DEFAULT

    def __init__(self, platform_code: str, base_url: str, *, client: httpx.Client | None = None,
                 timeout: float = 10.0, max_retries: int = 3, backoff_seconds: float = 1.0,
                 sleep: Callable[[float], None] = time.sleep):
        self.platform_code, self.base_url = platform_code, base_url.rstrip("/")
        self.client = client or httpx.Client(timeout=timeout)
        self.max_retries, self.backoff, self._sleep = max_retries, backoff_seconds, sleep

    def _delay(self, resp: httpx.Response, attempt: int) -> float:
        retry_after = resp.headers.get("Retry-After")
        if retry_after:
            try:
                return min(float(retry_after), 60.0)
            except ValueError:
                pass
        return self.backoff * (2 ** attempt)

    def fetch(self, term: str, pincode: str, page: int = 1) -> RawPage:
        params = {"q": term, "pincode": pincode, "page": page}
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        resp = None
        for attempt in range(self.max_retries + 1):
            try:
                resp = self.client.get(f"{self.base_url}/search", params=params, headers=headers)
            except httpx.TimeoutException as e:
                raise TransientError(f"timeout: {e}") from e
            if resp.status_code == 403:
                raise Blocked("HTTP 403")
            if resp.status_code == 429 or resp.status_code >= 500:
                if attempt < self.max_retries:
                    self._sleep(self._delay(resp, attempt))
                    continue
                if resp.status_code == 429:
                    raise Blocked("HTTP 429 after retries")
                raise TransientError(f"HTTP {resp.status_code} after retries")
            break
        assert resp is not None
        ctype = resp.headers.get("content-type", "")
        if "json" not in ctype:
            if any(m in resp.text.lower() for m in CHALLENGE_MARKERS):
                raise Blocked("challenge page")
            raise ParseError(f"expected JSON, got {ctype!r}", resp.text)
        try:
            payload = resp.json()
        except ValueError as e:
            raise ParseError("invalid JSON", resp.text) from e
        return RawPage(platform_code=self.platform_code, term=term, pincode=pincode, page=page,
                       payload=payload, has_next=bool(payload.get("has_next", False)))

    def parse(self, raw: RawPage) -> list[RawListing]:
        try:
            return [
                RawListing(
                    external_id=str(i["id"]), title=i["name"], brand=i.get("brand"),
                    quantity_text=i.get("quantity"), price=Decimal(str(i["price"])),
                    mrp=Decimal(str(i["mrp"])) if i.get("mrp") is not None else None,
                    in_stock=bool(i.get("in_stock", True)), eta_minutes=i.get("eta_minutes"),
                    image_url=i.get("image"), url=i.get("url"),
                )
                for i in raw.payload["items"]
            ]
        except (KeyError, TypeError, ValueError) as e:
            raise ParseError(f"unexpected JSON shape: {e}", raw.payload) from e


def fetch_rendered_html(url: str) -> str:  # pragma: no cover - needs playwright
    """DISABLED browser-mode example. Playwright is optional and imported lazily, so importing
    this module never needs it. Not wired to anything, and it would not solve CAPTCHAs, rotate
    proxies, use stealth plugins or spoof location."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(user_agent=USER_AGENT)
            page.goto(url, timeout=15000)
            return page.content()
        finally:
            browser.close()
