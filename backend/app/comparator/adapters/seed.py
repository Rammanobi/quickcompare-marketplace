"""SeedAdapter: serves the synthetic catalogue from seed_data.py, no network.

Prices get a small deterministic jitter (+/- Rs 1 on some items) seeded by a time bucket, so
successive refresh cycles show different prices and timestamps while staying reproducible.
"""

import hashlib
import re
import time
from collections.abc import Callable
from decimal import Decimal

from app.comparator import seed_data
from app.comparator.adapters.base import RawListing, RawPage, SourceAdapter


def jitter_for(bucket: int, pincode: str, platform: str, key: str) -> int:
    """-1, 0 or +1, stable for the same (bucket, pincode, platform, product)."""
    h = hashlib.md5(f"{bucket}:{pincode}:{platform}:{key}".encode()).digest()[0] % 5
    return {0: -1, 1: 1}.get(h, 0)


class SeedAdapter(SourceAdapter):
    mode = "seed"

    def __init__(self, platform_code: str, *, jitter: bool = True, page_size: int = 3,
                 bucket_seconds: int = 900, clock: Callable[[], float] = time.time):
        self.platform_code = platform_code
        self.jitter, self.page_size = jitter, page_size
        self.bucket_seconds, self._clock = bucket_seconds, clock

    def _matches(self, product: dict, term: str) -> bool:
        title = product["listings"][self.platform_code][1].lower()
        words = set(re.sub(r"[^a-z0-9]+", " ", title).split())
        return all(t in words for t in term.lower().split())

    def fetch(self, term: str, pincode: str, page: int = 1) -> RawPage:
        products = [p for p in seed_data.PRODUCTS if self._matches(p, term)]
        start = (page - 1) * self.page_size
        chunk = products[start:start + self.page_size]
        bucket = int(self._clock() // self.bucket_seconds)
        oos = seed_data.OUT_OF_STOCK.get(pincode, set())
        overrides = seed_data.PRICE_OVERRIDES.get(pincode, {})
        etas = seed_data.ETA_MINUTES.get(pincode, seed_data.DEFAULT_ETA)
        items = []
        for p in chunk:
            code = self.platform_code
            ext_id, title, brand = p["listings"][code]
            price = overrides.get((p["key"], code), p["price"][code])
            if self.jitter:
                price = max(1, price + jitter_for(bucket, pincode, code, p["key"]))
            items.append({
                "external_id": ext_id, "title": title, "brand": brand,
                "quantity_text": p["quantity"], "price": str(price),
                "mrp": str(max(p["mrp"][code], price)), "in_stock": (p["key"], code) not in oos,
                "eta_minutes": etas[code],
                "url": f"https://example.invalid/{code}/{ext_id}",
            })
        return RawPage(platform_code=self.platform_code, term=term, pincode=pincode, page=page,
                       payload={"items": items}, has_next=start + self.page_size < len(products))

    def parse(self, raw: RawPage) -> list[RawListing]:
        return [
            RawListing(**{**i, "price": Decimal(i["price"]),
                          "mrp": Decimal(i["mrp"]) if i.get("mrp") else None})
            for i in raw.payload["items"]
        ]
