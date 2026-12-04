"""cockpit/tvscan.py — named TradingView scanner presets with a session cache.

WHY. Chat-driven TV probes ("what's AAPL doing right now", "pull fundamentals
for these five", "top 10 US names by market cap") each cost a full network
round trip even when the same question was just asked a few minutes ago. This
wraps three named presets around pipeline.tv_source's already-hardened scan
request (SSL context via certifi, retry/backoff, the same anonymous
scanner.tradingview.com endpoint family) and adds a per-session-date sqlite
cache so asking twice in one session costs one network call, not two.

USAGE
  python3 -m cockpit.tvscan quote NASDAQ:AAPL NASDAQ:MSFT
  python3 -m cockpit.tvscan fundamentals NASDAQ:AAPL --refresh
  python3 -m cockpit.tvscan top US market_cap_basic 10
  from cockpit.tvscan import main; main(["quote", "NASDAQ:AAPL"])

  quote/fundamentals take exact TradingView tickers (EXCHANGE:SYMBOL), the
  same convention every pipeline/*.py caller of tv_source.scan() already
  uses — a bare "AAPL" is silently unrecognised by the /global/scan endpoint
  (empty row, not an error) because it is matched against thousands of
  symbols with that name across every exchange the scanner knows.

PRESETS
  quote SYM...              pipeline.tv_source.scan() over its own default
                             COLUMNS (name/close/open/high/low/volume/
                             update_mode/time) — the exact shape engine_fx.py
                             and engine_macro.py already rely on. Unmodified;
                             only imported.
  fundamentals SYM...        same scan(), over COLUMNS_FUNDAMENTALS below (a
                             small subset of pipeline/fetch_fundamentals.py's
                             probed COLS_BASE — copied as data, not imported,
                             so this module stays self-contained).
  top <market> <field> [n]   TradingView's sort+range shape (see fetch_
                             us_universe.scan / fetch_fundamentals.scan for
                             the same pattern elsewhere in this repo) — a
                             market-wide "top N by field" query, which has no
                             ticker list and so cannot go through tv_source.
                             scan()'s tickers-only body. Same endpoint family
                             (scanner.tradingview.com/<slug>/scan), same
                             certifi/retry conventions, built locally instead.
                             n is clamped to MAX_ROWS. <market> is looked up
                             in MARKET_SLUGS (region name or TV slug, case-
                             insensitive) — a small copy of pipeline/
                             markets.py's MARKETS[*]['scan'] column, current
                             as of 2026-09-25; that file remains the source
                             of truth if the two ever drift.

CACHE. data/reference/tvscan_cache.sqlite, one row per (preset, args_key,
session_date) — session_date so a market that has moved intraday is never
served yesterday's numbers under a same-day cache hit. get_or_fetch() is the
one seam that matters: it calls the network exactly once, on a miss or under
--refresh, and zero times on a hit — see its docstring.
"""
from __future__ import annotations

import argparse
import json
import ssl
import sqlite3
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from cockpit.settings import ROOT

# pipeline/ has no __init__.py (a namespace package) — inserting ROOT makes
# `from pipeline import tv_source` resolve regardless of cwd/invocation style,
# the same reason pipeline/markets.py inserts its own directory for its
# sibling imports.
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from pipeline import tv_source  # noqa: E402  — read, not modified, per the task brief

try:  # matches tv_source.py's own fallback — the python.org framework build
    import certifi
    _SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    _SSL_CTX = ssl.create_default_context()

DEFAULT_DB = ROOT / "data" / "reference" / "tvscan_cache.sqlite"
MAX_ROWS = 30
DEFAULT_TOP_N = 15

# name/close first (always useful context), then the probed valuation subset
# fetch_fundamentals.py's COLS_BASE already verified live against the scanner.
COLUMNS_FUNDAMENTALS = (
    "name", "close", "market_cap_basic", "currency", "exchange",
    "price_earnings_ttm", "price_sales_current", "dividends_yield_current",
    "total_revenue_yoy_growth_ttm", "net_income_ttm",
    "gross_margin_ttm", "operating_margin_ttm",
)

# pipeline/markets.py MARKETS[*]["scan"], copied 2026-09-25 (read-only lift —
# see module docstring). Keys are lowercased region names; values are TV's
# per-market scan slug and are also accepted directly as input.
MARKET_SLUGS = {
    "us": "america", "india": "india", "japan": "japan", "korea": "korea",
    "hong kong": "hongkong", "hongkong": "hongkong", "taiwan": "taiwan",
    "canada": "canada", "singapore": "singapore", "uk": "uk",
    "germany": "germany", "france": "france", "switzerland": "switzerland",
    "netherlands": "netherlands", "italy": "italy", "spain": "spain",
    "sweden": "sweden", "denmark": "denmark", "norway": "norway",
    "poland": "poland", "finland": "finland", "australia": "australia",
    "china": "china",
}


def resolve_market(name: str) -> str:
    """Region name ("US", "Hong Kong") or TV scan slug ("america",
    "hongkong") -> TV scan slug. Case-insensitive. Raises ValueError (never
    reaches the network) on anything unrecognised."""
    key = (name or "").strip().lower()
    if key in MARKET_SLUGS:
        return MARKET_SLUGS[key]
    if key in MARKET_SLUGS.values():
        return key
    known = sorted(set(MARKET_SLUGS.values()))
    raise ValueError(f"tvscan: unknown market {name!r} — known: {known}")


# --------------------------------------------------------------------------
# Cache — pure sqlite/string logic, unit-tested without any network.
# --------------------------------------------------------------------------

def make_args_key(args) -> str:
    """Deterministic string key for a preset's argument list. Order-
    sensitive by design: quote AAPL MSFT and quote MSFT AAPL are different
    requests (different printed row order), so they cache separately."""
    return "|".join(str(a) for a in args)


def session_date(now: datetime | None = None) -> str:
    """Local calendar date, as a cache-freshness key. Deliberately not a
    market-session boundary (no NY/exchange-clock logic) — this cache only
    needs to stop serving yesterday's snapshot on a fresh day, not model
    when any particular market is open. Overridable for tests."""
    return (now or datetime.now()).date().isoformat()


def open_cache(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.execute("""
        CREATE TABLE IF NOT EXISTS cache (
            preset TEXT NOT NULL,
            args_key TEXT NOT NULL,
            session_date TEXT NOT NULL,
            payload TEXT NOT NULL,
            fetched_at TEXT NOT NULL,
            PRIMARY KEY (preset, args_key, session_date)
        )
    """)
    conn.commit()
    return conn


def cache_get(conn: sqlite3.Connection, preset: str, args_key: str, sd: str):
    row = conn.execute(
        "SELECT payload FROM cache WHERE preset=? AND args_key=? AND session_date=?",
        (preset, args_key, sd)).fetchone()
    return json.loads(row[0]) if row is not None else None


def cache_set(conn: sqlite3.Connection, preset: str, args_key: str, sd: str, rows) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO cache (preset, args_key, session_date, payload, fetched_at) "
        "VALUES (?,?,?,?,?)",
        (preset, args_key, sd, json.dumps(rows), datetime.now(timezone.utc).isoformat()))
    conn.commit()


def get_or_fetch(conn, preset: str, args_key: str, sd: str, fetch_fn, refresh: bool = False):
    """(rows, source) where source is "cache" or "live". fetch_fn is a
    zero-arg callable invoked at most once: never on a hit, exactly once on
    a miss or when refresh=True. This is the one seam every test exercises —
    fetch_fn is always a stub in tests/test_cockpit_tvscan.py, never the real
    network fetchers below."""
    if not refresh:
        cached = cache_get(conn, preset, args_key, sd)
        if cached is not None:
            return cached, "cache"
    rows = fetch_fn()
    cache_set(conn, preset, args_key, sd, rows)
    return rows, "live"


# --------------------------------------------------------------------------
# Network fetchers — one HTTP request each, exercised by the real run, not
# by unit tests.
# --------------------------------------------------------------------------

def fetch_quote(symbols):
    res = tv_source.scan(symbols)
    return [dict(res.get(s, {}), tv=s) for s in symbols]


def fetch_fundamentals(symbols):
    res = tv_source.scan(symbols, columns=COLUMNS_FUNDAMENTALS)
    return [dict(res.get(s, {}), tv=s) for s in symbols]


def fetch_top(market: str, field: str, n: int):
    slug = resolve_market(market)
    n = max(1, min(int(n), MAX_ROWS))
    columns = ["name", "close"] + ([field] if field not in ("name", "close") else [])
    body = json.dumps({
        "columns": columns, "range": [0, n],
        "sort": {"sortBy": field, "sortOrder": "desc"},
        "markets": [slug],
    }).encode()
    req = urllib.request.Request(
        f"https://scanner.tradingview.com/{slug}/scan", data=body,
        headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=25, context=_SSL_CTX) as resp:
        payload = json.load(resp)
    return [dict(zip(columns, row["d"]), tv=row["s"]) for row in payload.get("data", [])]


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def _print_rows(rows) -> None:
    if not rows:
        print("(no rows)")
        return
    cols = list(dict.fromkeys(k for r in rows for k in r.keys()))
    widths = {c: max(len(c), max((len(str(r.get(c, ""))) for r in rows), default=0)) for c in cols}
    print("  ".join(c.ljust(widths[c]) for c in cols))
    for r in rows:
        print("  ".join(str(r.get(c, "")).ljust(widths[c]) for c in cols))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="cockpit tvscan", description="Named TradingView scanner presets with a session cache.")
    ap.add_argument("preset", choices=["quote", "fundamentals", "top"])
    ap.add_argument("rest", nargs="+", metavar="ARGS",
                     help="quote/fundamentals: SYM [SYM ...]  |  top: <market> <field> [n]")
    ap.add_argument("--refresh", action="store_true", help="bypass the cache for this call")
    a = ap.parse_args(argv)

    if a.preset in ("quote", "fundamentals"):
        symbols = [s.upper() for s in a.rest]
        args_key = make_args_key(symbols)
        fetch_fn = (lambda: fetch_quote(symbols)) if a.preset == "quote" \
            else (lambda: fetch_fundamentals(symbols))
    else:
        if len(a.rest) not in (2, 3):
            print("tvscan: 'top' needs <market> <field> [n]", file=sys.stderr)
            return 2
        market, field = a.rest[0], a.rest[1]
        try:
            n = int(a.rest[2]) if len(a.rest) == 3 else DEFAULT_TOP_N
        except ValueError:
            print(f"tvscan: n must be an integer, got {a.rest[2]!r}", file=sys.stderr)
            return 2
        try:
            resolve_market(market)
        except ValueError as e:
            print(e, file=sys.stderr)
            return 2
        args_key = make_args_key([market.lower(), field, n])
        fetch_fn = lambda: fetch_top(market, field, n)  # noqa: E731

    conn = open_cache(DEFAULT_DB)
    try:
        sd = session_date()
        try:
            rows, source = get_or_fetch(conn, a.preset, args_key, sd, fetch_fn, refresh=a.refresh)
        except (OSError, urllib.error.URLError, ValueError, RuntimeError) as e:
            print(f"tvscan: {e}", file=sys.stderr)
            return 2
    finally:
        conn.close()

    rows = rows[:MAX_ROWS]
    _print_rows(rows)
    print(f"\n{len(rows)} row(s) -- preset={a.preset} source={source} session_date={sd}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
