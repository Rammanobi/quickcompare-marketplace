"""Turn a messy listing title into comparable parts: brand, name tokens, quantity, variants.

    "Aashirwad Shudh Chakki Atta 5 kg" -> brand=aashirvaad, qty=5000 g
    "Tata Salt Iodised 1kg"            -> brand=tata, qty=1000 g, name="tata salt"

Noise words (iodised, fresh, pouch, pack ...) are dropped. Variant words (toned, refined,
salted, white ...) are NOT noise: "Toned Milk" and "Full Cream Milk" are different products.
"""

import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

NOISE_WORDS = frozenset({
    "iodised", "iodized", "fresh", "pouch", "pack", "packet", "pkt", "new", "pasteurised",
    "pasteurized", "of", "with", "and", "the", "for", "combo", "offer", "buy", "get", "free",
})

# Words that change WHAT the product is. They feed the variant score in the matcher.
VARIANT_WORDS = frozenset({
    "toned", "double", "full", "cream", "skimmed", "salted", "unsalted", "refined", "sunflower",
    "soyabean", "soybean", "mustard", "groundnut", "white", "brown", "whole", "wheat",
    "multigrain", "masala", "plain", "lite", "sugarfree", "organic",
})

# alias -> canonical brand token. Spelling variants seen on quick-commerce apps.
BRAND_ALIASES = {
    "amul": "amul",
    "tata": "tata",
    "aashirvaad": "aashirvaad",
    "aashirwad": "aashirvaad",
    "ashirvad": "aashirvaad",
    "aashirvad": "aashirvaad",
    "ashirvaad": "aashirvaad",
    "fortune": "fortune",
    "maggi": "maggi",
    "magi": "maggi",
    "britannia": "britannia",
    "britania": "britannia",
    "saffola": "saffola",
    "daawat": "daawat",
    "parle": "parle",
    "nandini": "nandini",
}

CATEGORY_KEYWORDS = {
    "dairy": {"milk", "butter", "curd", "paneer", "cheese", "ghee"},
    "staples": {"salt", "atta", "oil", "rice", "sugar", "dal", "flour"},
    "instant food": {"maggi", "noodles", "pasta"},
    "bakery": {"bread", "bun", "rusk"},
}

_NUM = r"(\d+(?:\.\d+)?)"
_UNIT = (r"(kgs?|kilograms?|gm|gms|grams?|g|ltrs?|litres?|liters?|l|ml|pcs|pc|pieces?|units?)")
QUANTITY_RE = re.compile(rf"(?:(\d+)\s*[x×]\s*)?{_NUM}\s*{_UNIT}\b", re.IGNORECASE)

_UNIT_FACTORS: dict[str, tuple[str, Decimal]] = {
    "kg": ("g", Decimal(1000)), "kgs": ("g", Decimal(1000)), "kilogram": ("g", Decimal(1000)),
    "kilograms": ("g", Decimal(1000)),
    "g": ("g", Decimal(1)), "gm": ("g", Decimal(1)), "gms": ("g", Decimal(1)),
    "gram": ("g", Decimal(1)), "grams": ("g", Decimal(1)),
    "l": ("ml", Decimal(1000)), "ltr": ("ml", Decimal(1000)), "ltrs": ("ml", Decimal(1000)),
    "litre": ("ml", Decimal(1000)), "litres": ("ml", Decimal(1000)),
    "liter": ("ml", Decimal(1000)), "liters": ("ml", Decimal(1000)),
    "ml": ("ml", Decimal(1)),
    "pcs": ("pcs", Decimal(1)), "pc": ("pcs", Decimal(1)), "piece": ("pcs", Decimal(1)),
    "pieces": ("pcs", Decimal(1)), "unit": ("pcs", Decimal(1)), "units": ("pcs", Decimal(1)),
}


@dataclass(frozen=True)
class Quantity:
    value: Decimal  # in the base unit
    unit: str  # g | ml | pcs

    def __str__(self) -> str:
        return format_quantity(self.value, self.unit)


@dataclass
class Normalised:
    title: str
    name: str  # lowercase, quantity and noise removed, brand alias applied
    brand: str | None
    quantity: Quantity | None
    variants: frozenset[str] = field(default_factory=frozenset)
    category: str | None = None


def parse_quantity(text: str | None) -> Quantity | None:
    """'5 kg' / '5kg' / '1 L' / '500ml' / '2 x 500 g' -> Quantity in g, ml or pcs."""
    if not text:
        return None
    m = QUANTITY_RE.search(text)
    return _quantity_from_match(m) if m else None


def _quantity_from_match(m: re.Match) -> Quantity | None:
    mult, num, unit = m.group(1), Decimal(m.group(2)), m.group(3).lower()
    base_unit, factor = _UNIT_FACTORS[unit]
    value = num * factor * (Decimal(mult) if mult else 1)
    return Quantity(value.normalize() if value == value.to_integral() else value, base_unit)


def format_quantity(value: Decimal, unit: str) -> str:
    value = Decimal(value)
    if unit == "g" and value >= 1000:
        value, unit = value / 1000, "kg"
    elif unit == "ml" and value >= 1000:
        value, unit = value / 1000, "L"
    text = f"{value:f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return f"{text} {unit}"


def resolve_brand(raw: str | None) -> str | None:
    """Map a brand spelling to its canonical token. Unknown brands are kept (lowercased)."""
    if not raw:
        return None
    key = re.sub(r"[^a-z0-9 ]", "", raw.lower()).strip()
    if not key:
        return None
    for tok in key.split():  # "Nestle Maggi" -> maggi, "Tata Salt" -> tata
        if tok in BRAND_ALIASES:
            return BRAND_ALIASES[tok]
    return key


def _guess_category(tokens: list[str]) -> str | None:
    for cat, words in CATEGORY_KEYWORDS.items():
        if words & set(tokens):
            return cat
    return None


def normalise_title(title: str, brand: str | None = None, quantity_text: str | None = None
                    ) -> Normalised:
    """Parse one listing. `brand` / `quantity_text` are used when the source gives them."""
    low = title.lower()
    qty = parse_quantity(quantity_text)
    m = QUANTITY_RE.search(low)
    if m:
        if qty is None:
            qty = _quantity_from_match(m)
        low = low[: m.start()] + " " + low[m.end():]
    low = low.replace("sugar-free", "sugarfree")
    tokens = re.sub(r"[^a-z0-9]+", " ", low).split()

    found_brand = resolve_brand(brand)
    out: list[str] = []
    for tok in tokens:
        if tok in BRAND_ALIASES:
            canon = BRAND_ALIASES[tok]
            if found_brand is None:
                found_brand = canon
            tok = canon
        if tok in NOISE_WORDS:
            continue
        out.append(tok)
    variants = frozenset(t for t in out if t in VARIANT_WORDS)
    return Normalised(
        title=title,
        name=" ".join(out),
        brand=found_brand,
        quantity=qty,
        variants=variants,
        category=_guess_category(out),
    )


def unit_price_per_100(price: Decimal, qty: Quantity | None) -> Decimal | None:
    """Price per 100 g / 100 ml. None for pieces or unknown quantity."""
    if qty is None or qty.unit not in ("g", "ml") or qty.value <= 0:
        return None
    return (Decimal(price) / qty.value * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def format_unit_price(price: Decimal, qty: Quantity | None) -> str | None:
    if qty is None or qty.value <= 0:
        return None
    if qty.unit == "pcs":
        per = (Decimal(price) / qty.value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return f"₹{per} / pc"
    per = unit_price_per_100(price, qty)
    return f"₹{per} / 100 {qty.unit}"


def canonical_name(n: Normalised) -> str:
    """Display name for a new canonical product: 'Amul Taaza Toned Milk 500 ml'."""
    base = " ".join(w.capitalize() for w in n.name.split())
    return f"{base} {n.quantity}".strip() if n.quantity else base
