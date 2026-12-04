"""IPO history — United States: the Nasdaq IPO calendar's "priced" table, one month per request.

    GET https://api.nasdaq.com/api/ipo/calendar?date=YYYY-MM   (the live module's feed and headers)
    data.priced.rows[]: dealID, proposedTickerSymbol, companyName, proposedExchange ("NASDAQ Global
    Select" / "NASDAQ Global" / "NASDAQ Capital" / "NYSE" / "NYSE American" / "NYSE MKT" / "NYSE Arca"),
    proposedSharePrice ("10.00" = the final price), sharesOffered, pricedDate (M/DD/YYYY — the FIRST
    TRADE date, verified by the live lane against 424B4 filings), dollarValueOfSharesOffered, dealStatus.

Row: id us:<ticker> (us:_<name slug> without one — the live rule), exchange NASDAQ | NYSE | AMEX,
board = the venue tier ("global select", "global", "capital" for Nasdaq; "main" for NYSE; "american",
"arca"), list_date = pricedDate, issue_price, deal_size_lc = deal_size_usd = the offer amount,
is_spac (name, or a $10.00 unit ticker ending in U), is_reit, sector from the name's keywords (the
builder replaces it with TradingView's sector), SPACs -> Financials. The calendar prints no day-1 move
and no bookrunners (lead_managers stays []; the builder joins them from the live feed for recent deals).

Politeness: one request per month (≈70 for 2021→today) at a ≥1.5 s gap; a month older than the
previous one is archived forever under data/ipo_history/raw/nasdaq_hist/, the last two months are
re-read when older than 12 h. Malformed rows are skipped and counted in LAST_INFO.

fetch(since, until, budget) -> list[row]   ·   parse_month(payload) -> list[row]   ·   SOURCE
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ipo_common as ic  # noqa: E402
import ipo_hist_common as hc  # noqa: E402
import ipo_src_us as live  # noqa: E402

CC = "US"
URL = "https://api.nasdaq.com/api/ipo/calendar"
SOURCE = {"id": "nasdaq_hist", "label": "Nasdaq IPO calendar (priced deals, month by month)",
          "url": "https://www.nasdaq.com/market-activity/ipos", "market": "United States"}
RECENT_MAX_AGE_H = 12
LAST_INFO: dict = {}
# Direct listings (2026-10-16): the calendar prices a direct listing like an IPO — reference price × the
# registered holders' shares (Coinbase "$28.7B", Roblox "$8.95B") although nothing was offered. Nasdaq's
# deal overview tells them apart: every share is a holder's and no lock-up is set. Read once per deal of
# DIRECT_MIN_USD or more (≈160 since 2021; archived forever), so the yearly "raised" totals stay honest.
OVERVIEW_URL = "https://api.nasdaq.com/api/ipo/overview/"
DIRECT_MIN_USD = 500e6


def board_of(exchange_raw) -> str | None:
    e = re.sub(r"\s+", " ", str(exchange_raw or "")).strip().upper()
    if not e:
        return None
    if e.startswith("NASDAQ"):
        if "SELECT" in e:
            return "global select"
        if "GLOBAL" in e:
            return "global"
        if "CAPITAL" in e:
            return "capital"
        return None
    if "ARCA" in e:
        return "arca"
    if "AMERICAN" in e or "MKT" in e or e == "AMEX":
        return "american"
    if e.startswith("NYSE"):
        return "main"
    return None


def _priced_rows(payload) -> list[dict]:
    if isinstance(payload, (bytes, str)):
        payload = json.loads(payload)
    blk = ((payload or {}).get("data") or {}).get("priced") or {}
    rows = blk.get("rows") if isinstance(blk, dict) else None
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def row_of(r: dict) -> dict | None:
    """One Nasdaq priced row -> a history row, or None when it is not a usable listing."""
    name = " ".join(str(r.get("companyName") or "").split())
    day = ic.date(r.get("pricedDate"))
    if not name or not day:
        return None
    ticker = live._ticker(r.get("proposedTickerSymbol"))
    exch_raw = r.get("proposedExchange")
    exch = ic.norm_exchange(exch_raw)
    lo, hi = ic.rng(r.get("proposedSharePrice"))
    price = lo if (lo is not None and lo == hi and lo > 0) else None
    deal = live._pos(r.get("dollarValueOfSharesOffered"))
    spac = hc.is_spac(name, ticker=ticker, price=price, cc=CC) or live._spac_name(name)
    sector = "Financials" if spac else ic.gics(text=name)
    return hc.new_row(
        id=live._row_id(ticker, name), ticker=ticker,
        tv_symbol=ic.tv_symbol(exch, ticker) if (exch and ticker) else None,
        name=live.clean_name(name), name_en=None, market="United States", cc=CC, exchange=exch,
        board=board_of(exch_raw), sector=sector, industry=None, list_date=day, currency="USD",
        issue_price=price, deal_size_lc=deal, deal_size_usd=deal, is_spac=bool(spac),
        is_reit=hc.is_reit(name), lead_managers=[],
        _deal_id=str(r.get("dealID") or "").strip() or None,
        _shares=live._int(r.get("sharesOffered")),
    )


def parse_month(payload, info=None) -> list[dict]:
    info = info if info is not None else {}
    out = []
    for r in _priced_rows(payload):
        try:
            row = row_of(r)
        except (ValueError, TypeError, KeyError, AttributeError) as e:
            info["skipped"] = info.get("skipped", 0) + 1
            info.setdefault("examples", []).append(f"{str(r)[:60]}: {type(e).__name__}: {e}")
            continue
        if row is None:
            info["skipped"] = info.get("skipped", 0) + 1
            continue
        out.append(row)
    return out


def is_direct(po) -> bool | None:
    """A Nasdaq deal overview (data.poOverview) -> True for a direct listing or resale registration (every
    share offered is a holder's and no lock-up), False for an offering, None when it cannot tell."""
    if not isinstance(po, dict):
        return None
    def v(k):
        x = po.get(k)
        return x.get("value") if isinstance(x, dict) else x
    offered, holders = live._pos(v("SharesOffered")), live._pos(v("ShareholderSharesOffered"))
    if not offered:
        return None
    lock = str(v("LockupPeriodNumberofDays") or "").strip()
    return bool(holders and holders >= offered and lock in ("", "--"))


def flag_direct(rows, http, info) -> None:
    """Mark the large non-SPAC deals that were direct listings: is_direct, and no deal size."""
    info.setdefault("direct", [])
    for r in rows:
        if r.get("is_spac") or not r.get("_deal_id") or (r.get("deal_size_usd") or 0) < DIRECT_MIN_USD:
            continue
        try:
            resp = hc.cached_get(http, OVERVIEW_URL, "nasdaq_overview", r["_deal_id"], "json",
                                 headers=live.NASDAQ_HEADERS, params={"dealId": r["_deal_id"]})
            po = ((resp.json() or {}).get("data") or {}).get("poOverview") if resp.ok else None
        except (ic.IpoFetchError, ValueError):
            info["overview_failed"] = info.get("overview_failed", 0) + 1     # tried again on the next run
            continue
        if not resp.from_cache:
            info["requests"] = info.get("requests", 0) + 1
        if is_direct(po):
            r["is_direct"] = True
            r["deal_size_lc"] = r["deal_size_usd"] = None
            info["direct"].append(r.get("ticker") or r.get("name"))


def dedupe(rows) -> list[dict]:
    """One row per listing (ipo_hist_common.dedupe_listings: a deal printed in two months' tables merges;
    a recycled SPAC ticker years apart stays two rows, the older one as us:<ticker>@<list_date>)."""
    return hc.dedupe_listings(rows)


def fetch(since=hc.SINCE, until=None, budget=120, http=None) -> list[dict]:
    until = until or hc.today()
    http = http or hc.new_http(budget=budget, min_gap_s=1.5)
    months = hc.month_list(since, until)
    recent = set(hc.month_list(hc.months_back(2, until), until))
    info = {"months": len(months), "months_ok": 0, "months_failed": [], "requests": 0, "skipped": 0}
    rows: list[dict] = []
    for m in months:
        try:
            resp = hc.cached_get(http, URL, "nasdaq_hist", m, "json",
                                 max_age_h=RECENT_MAX_AGE_H if m in recent else None,
                                 headers=live.NASDAQ_HEADERS, params={"date": m})
        except ic.IpoFetchError as e:
            info["months_failed"].append(f"{m}: {e}"[:120])
            continue
        if not resp.from_cache:
            info["requests"] += 1
        if not resp.ok:
            info["months_failed"].append(f"{m}: HTTP {resp.status}")
            continue
        try:
            got = parse_month(resp.json(), info)
        except ValueError as e:
            info["months_failed"].append(f"{m}: bad JSON {e}"[:120])
            continue
        info["months_ok"] += 1
        rows.extend(r for r in got if hc.in_window(r["list_date"], since, until))
    rows = dedupe(rows)
    flag_direct(rows, http, info)
    info["rows"] = len(rows)
    LAST_INFO.clear()
    LAST_INFO.update(info)
    if not rows and info["months_failed"]:
        raise ic.IpoFetchError(f"nasdaq history: no month answered ({info['months_failed'][:2]})")
    return rows


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--since", default=hc.SINCE)
    ap.add_argument("--until", default=None)
    ap.add_argument("--budget", type=int, default=120)
    a = ap.parse_args()
    got = fetch(a.since, a.until, a.budget)
    print(f"{len(got)} rows; {json.dumps(LAST_INFO)[:400]}")
    hc.print_year_table(got)
