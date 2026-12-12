"""Collection policy: which platform may be read, in which mode, how fast.

Live modes (feed, public_html, browser) are demonstrations. They stay DISABLED unless there
is written permission or a partner feed for that platform. By default only `seed` and
`fixture` (synthetic, local data) are allowed. We never solve CAPTCHAs, rotate proxies, use
stealth plugins or spoof location, and a block (403 / challenge) stops the platform for 30
minutes (see ratelimit.CircuitBreaker).
"""

PLATFORM_NAMES = {"blinkit": "Blinkit", "zepto": "Zepto", "instamart": "Instamart"}

POLICY: dict[str, dict] = {
    code: {
        "enabled": True,
        "allowed_modes": ["seed", "fixture"],
        "robots_ok": None,  # placeholder: set True only after reading robots.txt and the ToS
        "rate": {"requests": 1, "per_seconds": 2},
        "max_pages": 5,
    }
    for code in PLATFORM_NAMES
}

# Modes that touch a remote server, so they are rate limited. seed/fixture are local.
NETWORK_MODES = frozenset({"feed", "public_html", "browser"})


def policy_for(platform: str) -> dict | None:
    return POLICY.get(platform)


def allows(platform: str, mode: str) -> bool:
    p = POLICY.get(platform)
    return bool(p and p["enabled"] and mode in p["allowed_modes"])


def max_pages(platform: str) -> int:
    p = POLICY.get(platform)
    return int(p["max_pages"]) if p else 1
