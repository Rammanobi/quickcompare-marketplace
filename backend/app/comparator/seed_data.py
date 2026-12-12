"""Synthetic catalogue for the SeedAdapter.

Base prices for the five brief products (pincode 560001):
    Amul Milk 500ml        Blinkit 34   Zepto 32
    Tata Salt 1kg          Blinkit 28   Zepto 26
    Aashirvaad Atta 5kg    Blinkit 265  Zepto 259
    Fortune Oil 1L         Blinkit 145  Zepto 149
    Maggi 70g              Blinkit 14   Zepto 15
Instamart prices and three extra products (Amul Butter 100g, Britannia Bread 400g,
Amul Milk 1L) are invented for the demo.

MRPs are ILLUSTRATIVE, not real list prices. Titles differ per platform on purpose (spelling,
word order, noise words) so the matcher has real work to do.
"""

PLATFORMS = ("blinkit", "zepto", "instamart")

# Extra search terms so the extra products are collected too (default tracked terms are
# milk, salt, atta, oil, maggi).
EXTRA_TERMS = ("butter", "bread")

# key -> category, quantity_text, per-platform (external_id, title, brand) and base price/mrp
PRODUCTS: list[dict] = [
    {
        "key": "milk500", "quantity": "500 ml",
        "listings": {
            "blinkit": ("BL-1001", "Amul Taaza Toned Milk 500 ml", "Amul"),
            "zepto": ("ZP-2001", "Amul Taaza Toned Fresh Milk (Pouch) 500ml", "Amul"),
            "instamart": ("IM-3001", "Amul Taaza Toned Milk Pouch 500 ml", "Amul"),
        },
        "price": {"blinkit": 34, "zepto": 32, "instamart": 33},
        "mrp": {"blinkit": 36, "zepto": 36, "instamart": 36},
    },
    {
        "key": "salt1kg", "quantity": "1 kg",
        "listings": {
            "blinkit": ("BL-1002", "Tata Salt Iodised 1 kg", "Tata"),
            "zepto": ("ZP-2002", "Tata Salt 1kg", "Tata Salt"),
            "instamart": ("IM-3002", "Tata Salt Vacuum Evaporated Iodised Salt 1 kg", None),
        },
        "price": {"blinkit": 28, "zepto": 26, "instamart": 27},
        "mrp": {"blinkit": 30, "zepto": 30, "instamart": 30},
    },
    {
        "key": "atta5kg", "quantity": "5 kg",
        "listings": {
            "blinkit": ("BL-1003", "Aashirvaad Shudh Chakki Atta 5 kg", "Aashirvaad"),
            "zepto": ("ZP-2003", "Aashirwad Shudh Chakki Atta 5 kg", "Aashirwad"),
            "instamart": ("IM-3003", "Aashirvaad Atta 5kg", None),
        },
        "price": {"blinkit": 265, "zepto": 259, "instamart": 262},
        "mrp": {"blinkit": 295, "zepto": 295, "instamart": 295},
    },
    {
        "key": "oil1l", "quantity": "1 L",
        "listings": {
            "blinkit": ("BL-1004", "Fortune Sunlite Refined Sunflower Oil 1 L", "Fortune"),
            "zepto": ("ZP-2004", "Fortune Refined Sunflower Oil 1L Pouch", "Fortune"),
            "instamart": ("IM-3004", "Fortune Sunlite Sunflower Oil (Pouch) 1 ltr", None),
        },
        "price": {"blinkit": 145, "zepto": 149, "instamart": 147},
        "mrp": {"blinkit": 165, "zepto": 165, "instamart": 165},
    },
    {
        "key": "maggi70g", "quantity": "70 g",
        "listings": {
            "blinkit": ("BL-1005", "Maggi 2-Minute Masala Noodles 70 g", "Maggi"),
            "zepto": ("ZP-2005", "Maggi 2 Minute Masala Instant Noodles 70g", "Nestle Maggi"),
            "instamart": ("IM-3005", "Maggi Masala Noodles 70 gm", None),
        },
        "price": {"blinkit": 14, "zepto": 15, "instamart": 14},
        "mrp": {"blinkit": 15, "zepto": 15, "instamart": 15},
    },
    {
        "key": "butter100g", "quantity": "100 g",
        "listings": {
            "blinkit": ("BL-1006", "Amul Butter Pasteurised 100 g", "Amul"),
            "zepto": ("ZP-2006", "Amul Butter 100g", "Amul"),
            "instamart": ("IM-3006", "Amul Salted Butter 100 g Pack", None),
        },
        "price": {"blinkit": 58, "zepto": 56, "instamart": 57},
        "mrp": {"blinkit": 62, "zepto": 62, "instamart": 62},
    },
    {
        "key": "bread400g", "quantity": "400 g",
        "listings": {
            "blinkit": ("BL-1007", "Britannia White Bread 400 g", "Britannia"),
            "zepto": ("ZP-2007", "Britannia White Sandwich Bread 400g", "Britannia"),
            "instamart": ("IM-3007", "Britannia Bread White 400 g", None),
        },
        "price": {"blinkit": 52, "zepto": 50, "instamart": 51},
        "mrp": {"blinkit": 55, "zepto": 55, "instamart": 55},
    },
    {
        "key": "milk1l", "quantity": "1 L",
        "listings": {
            "blinkit": ("BL-1008", "Amul Taaza Toned Milk 1 L", "Amul"),
            "zepto": ("ZP-2008", "Amul Taaza Toned Fresh Milk (Pouch) 1L", "Amul"),
            "instamart": ("IM-3008", "Amul Taaza Toned Milk 1 ltr", None),
        },
        "price": {"blinkit": 68, "zepto": 65, "instamart": 66},
        "mrp": {"blinkit": 72, "zepto": 72, "instamart": 72},
    },
]

# Per-pincode differences from the base prices (560001). Prices are absolute.
PRICE_OVERRIDES: dict[str, dict[tuple[str, str], int]] = {
    "560001": {},
    "560103": {
        ("milk500", "zepto"): 33,
        ("salt1kg", "blinkit"): 29,
        ("atta5kg", "zepto"): 263,
        ("oil1l", "blinkit"): 148,
        ("butter100g", "instamart"): 59,
        ("bread400g", "zepto"): 52,
    },
}

# (product key, platform) pairs that are out of stock at a pincode.
OUT_OF_STOCK: dict[str, set[tuple[str, str]]] = {
    "560001": {("bread400g", "instamart")},
    "560103": {("milk500", "blinkit"), ("bread400g", "instamart")},
}

ETA_MINUTES = {
    "560001": {"blinkit": 10, "zepto": 9, "instamart": 14},
    "560103": {"blinkit": 14, "zepto": 12, "instamart": 18},
}
DEFAULT_ETA = {"blinkit": 12, "zepto": 10, "instamart": 15}
