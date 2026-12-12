"""Adapter contract: every data source implements fetch() and parse().

    fetch(term, pincode, page) -> RawPage      (does the I/O; may raise Blocked / TransientError)
    parse(raw)                 -> [RawListing] (pure; may raise ParseError carrying the payload)

The pipeline loops pages while RawPage.has_next is true, up to the policy's max_pages (5).
"""

from abc import ABC, abstractmethod
from decimal import Decimal
from typing import Any, ClassVar

from pydantic import BaseModel

MODES = ("seed", "fixture", "feed", "public_html", "browser")


class Blocked(Exception):
    """The source said no (403, 429 after retries, challenge page). We stop, we never evade."""


class TransientError(Exception):
    """Temporary failure (timeout, 5xx). The unit is counted as failed; the run continues."""


class ParseError(Exception):
    """The payload did not look as expected. Carries the raw payload so it can be saved."""

    def __init__(self, message: str, payload: Any = None):
        super().__init__(message)
        self.payload = payload


class RawListing(BaseModel):
    external_id: str
    title: str
    brand: str | None = None
    quantity_text: str | None = None
    price: Decimal
    mrp: Decimal | None = None
    in_stock: bool = True
    eta_minutes: int | None = None
    image_url: str | None = None
    url: str | None = None


class RawPage(BaseModel):
    platform_code: str
    term: str
    pincode: str
    page: int = 1
    payload: Any = None  # HTML string, dict, ... whatever parse() understands
    has_next: bool = False


class SourceAdapter(ABC):
    platform_code: str
    mode: ClassVar[str]  # one of MODES

    @abstractmethod
    def fetch(self, term: str, pincode: str, page: int = 1) -> RawPage: ...

    @abstractmethod
    def parse(self, raw: RawPage) -> list[RawListing]: ...
