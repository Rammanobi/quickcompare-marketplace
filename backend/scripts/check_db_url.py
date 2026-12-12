"""Check a DATABASE_URL without ever showing the password.

Run from backend/:   uv run python scripts/check_db_url.py

The URL comes from the DATABASE_URL environment variable, or (if that is unset) from hidden
input. The script prints only the URL's shape (scheme, user, host, port, database, query,
password length and a few yes/no checks), then tries `select 1` and explains any failure.
The password and the full URL are never printed or written anywhere.
Exit code: 0 when the connection works, 1 otherwise.
"""

import getpass
import os
import re
import string
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # make `app` importable

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from app.core.config import clean_database_url  # noqa: E402

UNRESERVED = set(string.ascii_letters + string.digits + "-._~")
PCT = re.compile(r"%[0-9A-Fa-f]{2}")
POOLER = re.compile(r"^aws-\d+-([a-z0-9-]+)\.pooler\.supabase\.com$")


def raw_password(url: str) -> str | None:
    """The password exactly as typed in the URL (before percent-decoding), or None."""
    rest = url.split("://", 1)[1] if "://" in url else url
    at = rest.rfind("@")
    if at < 0:
        return None
    userinfo = rest[:at]
    return userinfo.split(":", 1)[1] if ":" in userinfo else None


def shape(raw: str) -> tuple[list[str], str | None]:
    """Print the non-secret shape of the URL. Returns (warnings, cleaned url or None)."""
    warn: list[str] = []
    flags = {
        "leading/trailing whitespace": raw != raw.strip(),
        "contains newline (CR or LF)": "\n" in raw or "\r" in raw,
    }
    s = raw.strip()
    flags["wrapped in quotes"] = len(s) >= 2 and s[0] == s[-1] and s[0] in "'\""
    cleaned = clean_database_url(raw)

    try:
        u = make_url(cleaned)
    except Exception as exc:  # noqa: BLE001
        print("Could not parse the URL at all:", type(exc).__name__)
        for k, v in flags.items():
            print(f"  {k:45} {v}")
        return ["URL is not parseable: expected postgresql+psycopg://<user>:<password>@<host>:<port>/<db>"
                "?sslmode=require with nothing before or after it"], None

    pw = u.password or ""
    rp = raw_password(cleaned) or ""
    host = u.host or ""
    user = u.username or ""
    m = POOLER.match(host)
    user_has_ref = bool(re.fullmatch(r"postgres\.[a-z0-9]{20}", user))

    extra_at = cleaned.split("://", 1)[-1].count("@") > 1
    flags.update({
        "scheme is postgresql+psycopg": u.drivername == "postgresql+psycopg",
        "username has postgres.<ref> form": user_has_ref,
        "URL has more than one '@' (unencoded @?)": extra_at,
        "password contains [ or ]": "[" in pw or "]" in pw,
        "password has raw chars needing %-encoding": any(
            c not in UNRESERVED and c != "%" for c in rp),
        "password contains % (percent-encoded)": "%" in rp,
        "password has %25 (double-encoded?)": "%25" in rp.upper(),
        "password has % not followed by 2 hex": "%" in PCT.sub("", rp),
    })

    print("URL shape (password never shown):")
    print(f"  scheme/driver   {u.drivername}")
    print(f"  username        {user or '-'}")
    if extra_at:
        # Part of the password has spilled into host/database/query: never print those.
        tail = host.rsplit("@", 1)[-1]
        print(f"  host            (hidden, contains part of the password) ...@{tail}")
        print("  port/db/query   (hidden, may contain part of the password)")
    else:
        print(f"  host            {host or '-'}")
        print(f"  port            {u.port or '-'}")
        print(f"  database        {u.database or '-'}")
        print(f"  query           {dict(u.query) or '-'}")
    print(f"  password length {len(pw)} (after decoding), {len(rp)} as written in the URL")
    print("Checks:")
    for k, v in flags.items():
        print(f"  {k:45} {v}")

    if flags["leading/trailing whitespace"] or flags["wrapped in quotes"]:
        warn.append("Surrounding whitespace/quotes found. The app strips them, but remove them "
                    "from the secret anyway.")
    if u.drivername != "postgresql+psycopg":
        warn.append("Scheme should be postgresql+psycopg:// (the app uses psycopg 3).")
    if flags["URL has more than one '@' (unencoded @?)"]:
        warn.append("An '@' in the password must be written as %40.")
    if flags["password contains [ or ]"]:
        warn.append("Password contains [ or ]. Supabase's template shows [YOUR-PASSWORD]; the "
                    "brackets are NOT part of the password. Remove them (unless your real "
                    "password has brackets, then they must be %5B / %5D).")
    if flags["password has raw chars needing %-encoding"]:
        warn.append("Password has characters that should be percent-encoded "
                    "(use urllib.parse.quote(password, safe='')).")
    if flags["password has %25 (double-encoded?)"]:
        warn.append("Password contains %25: it may have been percent-encoded twice.")
    if flags["password has % not followed by 2 hex"]:
        warn.append("A '%' not followed by two hex digits: the password was not encoded "
                    "(a literal % must be written %25).")
    if "supabase" in host:
        if host.endswith(".supabase.co"):
            warn.append("Direct host db.<ref>.supabase.co is IPv6-only; GitHub runners need the "
                        "Session pooler host aws-0-<region>.pooler.supabase.com.")
        elif m:
            if not user_has_ref:
                warn.append("Pooler user must be postgres.<project-ref>, not plain postgres.")
            if u.port == 6543:
                warn.append("Port 6543 is the Transaction pooler; this app expects 5432 "
                            "(Session pooler).")
        if u.query.get("sslmode") != "require":
            warn.append("Add ?sslmode=require for Supabase.")
    return warn, cleaned


def diagnose(msg: str) -> str:
    m = msg.lower()
    rules = [
        ("password authentication failed",
         "WRONG PASSWORD. The host and project ref are fine (the pooler found your project), but "
         "the password it received is wrong. Causes: the password was reset in Supabase, it "
         "still has the [ ] from the template, it is not (or is twice) percent-encoded, or the "
         "secret holds a different/older URL. Reset it in Supabase > Database > Settings if "
         "unsure, then re-run scripts/setup_supabase.py."),
        ("enotfound", "WRONG PROJECT REF OR REGION: the pooler has no such tenant. Check the "
         "user postgres.<ref> and the aws-0-<region> host against Supabase > Connect."),
        ("tenant/user", "WRONG PROJECT REF OR REGION: tenant not found on this pooler."),
        ("enoidentifier", "USERNAME MISSING PROJECT REF: on the pooler the user must be "
         "postgres.<project-ref>, not plain postgres."),
        ("no tenant identifier", "USERNAME MISSING PROJECT REF: use postgres.<project-ref>."),
        ("circuit", "POOLER TEMPORARILY BLOCKING: too many failed logins; wait a few minutes."),
        ("too many", "TOO MANY CONNECTIONS / ATTEMPTS: wait and retry; check pool size."),
        ("max client", "POOL FULL: the Session pooler has no free client slots."),
        ("failed to resolve host", "DNS FAILURE: host name is wrong (an unencoded '@' in the "
         "password shifts part of it into the host) or there is no network."),
        ("getaddrinfo", "DNS FAILURE: host name is wrong or there is no network."),
        ("could not translate host name", "DNS FAILURE: host name is wrong (an unencoded '@' "
         "in the password shifts part of it into the host) or there is no network."),
        ("name or service not known", "DNS FAILURE: host name is wrong or no network."),
        ("nodename nor servname", "DNS FAILURE: host name is wrong or no network."),
        ("network is unreachable", "NETWORK: unreachable (IPv6-only direct host on an IPv4 "
         "network? Use the Session pooler)."),
        ("timeout expired", "NETWORK TIMEOUT: firewall, paused Supabase project, or wrong port."),
        ("connection refused", "CONNECTION REFUSED: nothing listening on that host/port."),
        ("invalid sslmode", "BAD sslmode VALUE in the query string (stray whitespace?)."),
        ("ssl", "SSL PROBLEM: use ?sslmode=require."),
        ("does not exist", "DATABASE/ROLE DOES NOT EXIST: for Supabase the database is "
         "'postgres'."),
    ]
    for needle, text_ in rules:
        if needle in m:
            return text_
    return "UNCLASSIFIED error; see the (redacted) message above."


def main() -> int:
    raw = os.environ.get("DATABASE_URL")
    source = "env DATABASE_URL"
    if raw is None:
        raw = getpass.getpass("DATABASE_URL (input hidden): ")
        source = "hidden input"
    print(f"Source: {source}, {len(raw)} characters")
    if not raw.strip():
        print("RESULT: FAIL - DATABASE_URL is empty (is the GitHub secret set, and named exactly "
              "DATABASE_URL?).")
        return 1

    warnings, url = shape(raw)
    for w in warnings:
        print("WARNING:", w)
    if url is None:
        print("RESULT: FAIL - unparseable URL")
        return 1

    u = make_url(url)
    rp = raw_password(url) or ""
    pieces = {u.password or "", rp, *rp.split("@")}
    if "@" in (u.host or ""):
        pieces.add(u.host.rsplit("@", 1)[0])
    secrets = sorted((p for p in pieces if p), key=len, reverse=True)
    print("Connecting (select 1, 10 s timeout)...")
    engine = create_engine(url, poolclass=NullPool, connect_args={"connect_timeout": 10})
    try:
        with engine.connect() as conn:
            conn.execute(text("select 1"))
    except Exception as exc:  # noqa: BLE001
        msg = str(getattr(exc, "orig", None) or exc).splitlines()[0] if str(exc) else repr(exc)
        for s in secrets:
            msg = msg.replace(s, "***")
        print(f"Error ({type(exc).__name__}): {msg}")
        print("RESULT: FAIL -", diagnose(msg))
        return 1
    finally:
        engine.dispose()
    print("RESULT: OK - connected and ran select 1")
    return 0


if __name__ == "__main__":
    sys.exit(main())
