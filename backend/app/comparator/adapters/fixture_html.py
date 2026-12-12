"""FixtureHtmlAdapter: parses SYNTHETIC HTML pages shipped in app/comparator/fixtures/.

The pages are written for this project and do not copy any real site's markup. They show the
two usual techniques with BeautifulSoup:
  (a) structured data: a <script type="application/ld+json"> schema.org ItemList
  (b) CSS selectors on product cards (div.product-card ...)
Pagination follows the <a rel="next"> link.

In production this adapter would fetch the pages with httpx, and only where robots.txt and
the site's terms of service allow it. Here fetch() reads local files, so nothing leaves the
machine and the pincode does not change the page.
"""

import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from bs4 import BeautifulSoup

from app.comparator.adapters.base import ParseError, RawListing, RawPage, SourceAdapter

FIXTURE_DIR = Path(__file__).resolve().parent.parent / "fixtures"


def _money(text: str | None) -> Decimal | None:
    if not text:
        return None
    cleaned = re.sub(r"[^0-9.]", "", str(text))
    try:
        return Decimal(cleaned) if cleaned else None
    except InvalidOperation:
        return None


class FixtureHtmlAdapter(SourceAdapter):
    mode = "fixture"

    def __init__(self, platform_code: str, fixture_dir: Path | None = None,
                 name_template: str = "search_{term}_p{page}.html"):
        self.platform_code = platform_code
        self.fixture_dir = Path(fixture_dir) if fixture_dir else FIXTURE_DIR
        self.name_template = name_template

    def fetch(self, term: str, pincode: str, page: int = 1) -> RawPage:
        path = self.fixture_dir / self.name_template.format(term=term.lower(), page=page)
        # A term without a fixture is an empty result page, like a search with no hits.
        html = path.read_text(encoding="utf-8") if path.exists() else ""
        has_next = bool(html) and BeautifulSoup(html, "lxml").select_one("a[rel~=next]") is not None
        return RawPage(platform_code=self.platform_code, term=term, pincode=pincode, page=page,
                       payload=html, has_next=has_next)

    def parse(self, raw: RawPage) -> list[RawListing]:
        html = raw.payload or ""
        if not html.strip():
            return []
        soup = BeautifulSoup(html, "lxml")
        if soup.select_one("#results") is None:
            raise ParseError("no #results container: not a search page", html)
        script = soup.find("script", attrs={"type": "application/ld+json"})
        if script is not None:  # (a) structured data
            return self._parse_ld_json(script.string or "", html)
        return self._parse_cards(soup, html)  # (b) CSS selectors

    def _parse_ld_json(self, text: str, html: str) -> list[RawListing]:
        try:
            data = json.loads(text)
            listings = []
            for el in data["itemListElement"]:
                item = el["item"]
                offer = item["offers"]
                brand = item.get("brand")
                prop = item.get("additionalProperty") or {}
                avail = str(offer.get("availability", "InStock"))
                listings.append(RawListing(
                    external_id=str(item["sku"]),
                    title=item["name"],
                    brand=brand.get("name") if isinstance(brand, dict) else brand,
                    quantity_text=prop.get("value"),
                    price=Decimal(str(offer["price"])),
                    mrp=_money(offer.get("highPrice")),
                    in_stock=not avail.endswith("OutOfStock"),
                    eta_minutes=offer.get("deliveryLeadTime"),
                    image_url=item.get("image"),
                    url=item.get("url"),
                ))
            return listings
        except (ValueError, KeyError, TypeError, InvalidOperation) as e:
            raise ParseError(f"bad ld+json: {e}", html) from e

    def _parse_cards(self, soup: BeautifulSoup, html: str) -> list[RawListing]:
        def text_of(card, sel):
            el = card.select_one(sel)
            return el.get_text(strip=True) if el else None

        listings = []
        try:
            for card in soup.select("div.product-card"):
                price = _money(text_of(card, ".price"))
                if price is None:
                    raise ValueError("card without a price")
                eta = re.search(r"\d+", text_of(card, ".eta") or "")
                link, img = card.select_one("a.link"), card.select_one("img")
                listings.append(RawListing(
                    external_id=card["data-id"],
                    title=text_of(card, ".title") or "",
                    brand=text_of(card, ".brand"),
                    quantity_text=text_of(card, ".qty"),
                    price=price,
                    mrp=_money(text_of(card, ".mrp")),
                    in_stock=card.get("data-in-stock", "true") == "true",
                    eta_minutes=int(eta.group()) if eta else None,
                    image_url=img["src"] if img and img.get("src") else None,
                    url=link["href"] if link and link.get("href") else None,
                ))
        except (KeyError, ValueError) as e:
            raise ParseError(f"bad product card: {e}", html) from e
        return listings
