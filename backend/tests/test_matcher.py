import pytest

from app.comparator import seed_data
from app.comparator.matcher import AUTO_THRESHOLD, REVIEW_THRESHOLD, score_titles

# (platform A title, platform B title) for the five products in the brief.
POSITIVE = [
    ("Amul Taaza Toned Milk 500 ml", "Amul Taaza Toned Fresh Milk (Pouch) 500ml"),
    ("Tata Salt Iodised 1 kg", "Tata Salt 1kg"),
    ("Aashirvaad Atta 5kg", "Aashirwad Shudh Chakki Atta 5 kg"),
    ("Fortune Sunlite Refined Sunflower Oil 1 L", "Fortune Refined Sunflower Oil 1L Pouch"),
    ("Maggi 2-Minute Masala Noodles 70 g", "Maggi 2 Minute Masala Instant Noodles 70g"),
]


@pytest.mark.parametrize("a,b", POSITIVE)
def test_positive_matches_auto_link(a, b):
    assert score_titles(a, b) >= AUTO_THRESHOLD


def test_different_brand_is_rejected():
    assert score_titles("Amul Taaza Toned Milk 500 ml", "Mother Dairy Toned Milk 500 ml",
                        "Amul", "Mother Dairy") == 0.0


def test_500ml_vs_1l_is_rejected():
    assert score_titles("Amul Taaza Toned Milk 500 ml", "Amul Taaza Toned Milk 1 L") == 0.0


def test_quantity_within_two_percent_is_ok():
    assert score_titles("Amul Butter 100 g", "Amul Butter 101 g") >= AUTO_THRESHOLD
    assert score_titles("Amul Butter 100 g", "Amul Butter 105 g") == 0.0


def test_unknown_brand_and_quantity_land_in_review_or_new_band():
    s = score_titles("Fortune Oil", "Fortune Oil Sunflower 1 L")
    assert s < AUTO_THRESHOLD


def test_thresholds_ordered():
    assert 0 < REVIEW_THRESHOLD < AUTO_THRESHOLD < 1


def test_every_seed_title_auto_matches_across_platforms():
    for product in seed_data.PRODUCTS:
        listings = product["listings"]
        titles = {p: (t, b) for p, (_id, t, b) in listings.items()}
        base_title, base_brand = titles["blinkit"]
        for platform, (title, brand) in titles.items():
            s = score_titles(base_title, title, base_brand, brand)
            assert s >= AUTO_THRESHOLD, (product["key"], platform, s)


def test_seed_products_do_not_cross_match():
    firsts = [(p["key"], p["listings"]["blinkit"][1], p["listings"]["blinkit"][2])
              for p in seed_data.PRODUCTS]
    for i, (ka, ta, ba) in enumerate(firsts):
        for kb, tb, bb in firsts[i + 1:]:
            assert score_titles(ta, tb, ba, bb) < AUTO_THRESHOLD, (ka, kb)
