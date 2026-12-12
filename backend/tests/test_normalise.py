from decimal import Decimal

import pytest

from app.comparator.normalise import (
    format_unit_price,
    normalise_title,
    parse_quantity,
    resolve_brand,
    unit_price_per_100,
)


@pytest.mark.parametrize("text,value,unit", [
    ("5 kg", 5000, "g"),
    ("5kg", 5000, "g"),
    ("1 L", 1000, "ml"),
    ("1L", 1000, "ml"),
    ("1 ltr", 1000, "ml"),
    ("500ml", 500, "ml"),
    ("500 ML", 500, "ml"),
    ("70g", 70, "g"),
    ("70 gm", 70, "g"),
    ("100 grams", 100, "g"),
    ("1.5 kg", 1500, "g"),
    ("6 pcs", 6, "pcs"),
    ("2 x 500 g", 1000, "g"),
])
def test_parse_quantity(text, value, unit):
    q = parse_quantity(text)
    assert q is not None
    assert (q.value, q.unit) == (Decimal(value), unit)


def test_parse_quantity_none():
    assert parse_quantity("Amul Butter") is None
    assert parse_quantity(None) is None
    assert parse_quantity("2-Minute Noodles") is None


def test_quantity_is_found_inside_title():
    n = normalise_title("Aashirvaad Shudh Chakki Atta 5kg")
    assert (n.quantity.value, n.quantity.unit) == (Decimal(5000), "g")
    assert "5" not in n.name.split()


@pytest.mark.parametrize("raw,expected", [
    ("Aashirwad", "aashirvaad"), ("Aashirvaad", "aashirvaad"), ("Ashirvad", "aashirvaad"),
    ("Nestle Maggi", "maggi"), ("Tata Salt", "tata"), ("Britania", "britannia"),
    ("Some Local Dairy", "some local dairy"), (None, None), ("", None),
])
def test_brand_aliases(raw, expected):
    assert resolve_brand(raw) == expected


def test_brand_alias_applied_to_title():
    n = normalise_title("Aashirwad Shudh Chakki Atta 5 kg")
    assert n.brand == "aashirvaad"
    assert n.name.startswith("aashirvaad")


def test_noise_removed_but_variants_kept():
    n = normalise_title("Tata Salt Iodised 1 kg")
    assert n.name == "tata salt"
    milk = normalise_title("Amul Taaza Toned Fresh Milk (Pouch) 500ml")
    assert "fresh" not in milk.name and "pouch" not in milk.name
    assert "toned" in milk.name and milk.variants == {"toned"}


def test_unit_price():
    q = parse_quantity("500 ml")
    assert unit_price_per_100(Decimal("32"), q) == Decimal("6.40")
    assert format_unit_price(Decimal("32"), q) == "₹6.40 / 100 ml"
    assert format_unit_price(Decimal("265"), parse_quantity("5 kg")) == "₹5.30 / 100 g"
    assert unit_price_per_100(Decimal("10"), None) is None
