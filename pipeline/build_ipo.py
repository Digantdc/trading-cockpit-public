#!/usr/bin/env python3
"""IPO monitor — build web/data/ipo.json from the source snapshots (spec: state/briefs/ipo-monitor.md §5, §7).

    python3 pipeline/build_ipo.py              build + write
    python3 pipeline/build_ipo.py --check      build + write + validate every row against §5, print counts
    python3 pipeline/build_ipo.py --no-tv      no TradingView call at all (prices, sectors and FX are
                                               carried from the last build where it has them)
    options: --today YYYY-MM-DD · --out PATH · --dry-run (build and check, write nothing)
    exit: 0 written · 1 --check found contract problems · 2 refused (<5 rows; the old file is kept)

Steps
  1. LOAD   data/ipo/<id>.json for every module fetch_ipo.py knows. A snapshot whose last good fetch is
            <=3 days old is used (status ok, or failed when the last fetch failed and the older rows are
            being served); an older one is `stale` and its rows are dropped; none at all is `failed`.
  2. MERGE  by id, then across sources by (market, ticker), then (market, normalised name). Precedence
            official > exchange_calendar > tracker > market_implied: the better source keeps every field
            it has, the other fills the blanks; `sources` is the union.
  3. DERIVE deal size (shares x issue price, band midpoint until priced) in local currency and USD, size
            bucket, status from the dates ladder, next event, priced-vs-range, GMP % and estimated
            listing price, pre-listing premium, lot cost, TradingView symbol. FX = one scanner call for
            every FX_IDC:USD<ccy> cross (not one call per currency), else the last live build's rates,
            else ipo_common's table; which one served is said in `method` and `fx_asof`.
  4. TV     one tv_source.scan per <=200 symbols for rows that are listed or whose listing date has
            passed: last price + its session date, since-listing return, sector (TradingView's 20
            sectors mapped onto the GICS-11, industry-level exceptions as in fetch_us_universe),
            the English display name `name_en` for a row whose own name is in a non-Latin script (the
            scanner's description, when that is Latin text; a name a source gave is never replaced;
            one more call, tv_name_pass, asks the description alone for rows that have not listed yet),
            market cap restated at the issue price (the global scanner reports cap in USD), closed ->
            listed when a bar exists. A bar dated before the listing date is ignored (ticker reuse).
            Day-1: the listing-day close is stored in data/ipo/day1.json the first time the scanner
            shows a FINAL bar for the listing date (or, one session later, close - change_abs = the
            previous close). A part-day print is never stored as a close. Later runs back-fill from
            that file; nothing is ever overwritten.
            When TradingView gives nothing for a row (--no-tv, throttle, outage) the last build's
            price is kept for up to 7 days with its own last_asof date; FX falls back the same way.
  5. STATS  counts, this-week events, pace (4 weeks vs the 26-week weekly average, from the listing
            ledger data/ipo/listed_ledger.json, which outlives the sources' own 2-4 month retention),
            debuts above offer, GMP breadth, the window word, the market x sector matrix. SPACs are
            left out of the window numbers (the tab hides them by default).
  6. WRITE  atomic; refuses to replace the file with fewer than 5 rows; if the file would pass 700 KB
            (SIZE_TARGET) the oldest undated `filed` rows are left out, SPAC filings first.

Units: every *_pct and *_ret field is in percent (14.2 = +14.2%); prices are in the row's currency;
*_usd in US dollars at fx_per_usd. Post-listing prices come from TradingView only. No fair-value,
upside, consensus or rating field exists anywhere in the file.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import re
import statistics
import sys
import time
import unicodedata
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402
import fetch_ipo  # noqa: E402
import ipo_common as ic  # noqa: E402

OUT_PATH = config.WEB_DATA_DIR / "ipo.json"
MAX_AGE_DAYS = 3             # spec §3: a failed source keeps its last snapshot this long
MIN_ROWS = 5                 # refuse to overwrite below this
LISTED_KEEP_DAYS = 120       # spec §5
WITHDRAWN_KEEP_DAYS = 60
SIZE_TARGET = 700_000        # bytes. v1 used the spec's 400 kB, a round number that on the first live night
                             # (2026-10-13, 344 deals) left 30 undated US filings out; 700 kB carries every
                             # row of such a night with room to grow. The trimming below is unchanged and
                             # still guards a runaway file (the tab fetches this JSON once per visit)
SIZE_HEADROOM = 1_500        # when rows must go, stop this far below the target: stats, sources and the
                             # method line are rewritten after the cut (and say so), which adds bytes
CARRY_DAYS = 7               # a TradingView price / FX rate from the last build is reused this long
TV_CHUNK = 200
TV_GAP_S = 1.0
TV_COLS = ["name", "close", "open", "high", "low", "volume", "market_cap_basic", "sector", "industry",
           "description"]
# session columns: the bar's own date and whether it is final (see _bar_day); change_abs = close minus
# the previous close, null on the very first bar of a new listing (probed 2026-10-13)
TV_SESSION_COLS = ["time", "timezone", "current_session", "update_mode", "change_abs"]
KIND_RANK = {"official": 0, "exchange_calendar": 1, "tracker": 2, "market_implied": 3}
LIVE = ("approved", "open", "closed", "allotted")          # pre-listing statuses (web/ipo.js LIVE)
FX_CORE = ("INR", "HKD", "JPY", "TWD", "KRW", "CNY")
DEBUT_N, DEBUT_MIN = 20, 5
# The debut read (share above offer, median since listing, and through them the window word) covers
# MAIN-BOARD deals of $50M and up; a deal whose size no source publishes (Hong Kong, Taiwan) counts.
# Measured on the first live file (2026-10-13): over every listing the last 20 debuts were 15 Indian
# SME/micro issues and read 25% above offer; on this basis they span six markets and read 65%.
DEBUT_MIN_USD = 50e6
DEBUT_SKIP_BOARDS = ("sme", "gem")
DEBUT_BASIS = "main-board debuts of $50M and up"
RET_BOUNDS = (-98.0, 3000.0)                                # a since-listing % outside this is a bad match
MARKET_ORDER = ("United States", "India", "Hong Kong", "Japan", "Taiwan", "Korea", "China")
_STATUS_ORDER = {s: i for i, s in enumerate(("open", "closed", "allotted", "approved", "listed", "filed",
                                             "postponed", "withdrawn"))}
# honesty rule §8: these may never be a key anywhere in the file (token match — "operating" is fine;
# ipo_common.is_forbidden_key also splits camelCase, so "fairValue" / "upsidePct" are caught)
FORBIDDEN_RE = ic.FORBIDDEN_KEY_RE

# TradingView sector -> GICS-11 (same mapping as engine_rotation.SECTOR_CANON so the tab agrees with
# the rest of the Cockpit) and the industries that sit in another GICS sector than their TV sector
# (same values as fetch_us_universe.INDUSTRY_GICS).
TV_SECTOR_GICS = {
    "Technology Services": "Information Technology", "Electronic Technology": "Information Technology",
    "Health Technology": "Health Care", "Health Services": "Health Care",
    "Finance": "Financials",
    "Consumer Durables": "Consumer Discretionary", "Retail Trade": "Consumer Discretionary",
    "Consumer Services": "Consumer Discretionary",
    "Consumer Non-Durables": "Consumer Staples",
    "Utilities": "Utilities",
    "Energy Minerals": "Energy",
    "Non-Energy Minerals": "Materials", "Process Industries": "Materials",
    "Producer Manufacturing": "Industrials", "Transportation": "Industrials",
    "Commercial Services": "Industrials", "Industrial Services": "Industrials",
    "Distribution Services": "Industrials",
    "Communications": "Communication Services",
    "Miscellaneous": "Other",
}
TV_PLACEHOLDER_INDUSTRIES = ("Financial Conglomerates",)     # see tv_pass: shells and not-yet-classified listings
TV_INDUSTRY_GICS = {
    "Advertising/Marketing Services": "Communication Services", "Financial Publishing/Services": "Financials",
    "Tools & Hardware": "Industrials", "Apparel/Footwear": "Consumer Discretionary",
    "Broadcasting": "Communication Services", "Cable/Satellite TV": "Communication Services",
    "Media Conglomerates": "Communication Services", "Movies/Entertainment": "Communication Services",
    "Publishing: Books/Magazines": "Communication Services", "Publishing: Newspapers": "Communication Services",
    "Electronics Distributors": "Information Technology", "Food Distributors": "Consumer Staples",
    "Medical Distributors": "Health Care", "Aerospace & Defense": "Industrials",
    "Real Estate Development": "Real Estate", "Real Estate Investment Trusts": "Real Estate",
    "Contract Drilling": "Energy", "Oil & Gas Pipelines": "Energy", "Oilfield Services/Equipment": "Energy",
    "Agricultural Commodities/Milling": "Consumer Staples", "Textiles": "Consumer Discretionary",
    "Auto Parts: OEM": "Consumer Discretionary",
    "Discount Stores": "Consumer Staples", "Drugstore Chains": "Consumer Staples", "Food Retail": "Consumer Staples",
    "Investment Trusts/Mutual Funds": "Financials",
}

# exchange-local session close (wall clock, closing auction included) — the values session_clock uses
EXCH_TZ = {"NASDAQ": "America/New_York", "NYSE": "America/New_York", "AMEX": "America/New_York",
           "NSE": "Asia/Kolkata", "BSE": "Asia/Kolkata", "HKEX": "Asia/Hong_Kong", "TSE": "Asia/Tokyo",
           "TWSE": "Asia/Taipei", "TPEX": "Asia/Taipei", "KRX": "Asia/Seoul", "SSE": "Asia/Shanghai",
           "SZSE": "Asia/Shanghai", "LSE": "Europe/London", "ASX": "Australia/Sydney", "SGX": "Asia/Singapore"}
SESSION_CLOSE = {"America/New_York": (16, 0), "Asia/Kolkata": (16, 0), "Asia/Hong_Kong": (16, 10),
                 "Asia/Tokyo": (15, 30), "Asia/Seoul": (15, 30), "Asia/Taipei": (14, 30),
                 "Asia/Shanghai": (15, 30), "Europe/London": (16, 35), "Australia/Sydney": (16, 12),
                 "Asia/Singapore": (17, 6)}
DEFAULT_CLOSE = (17, 30)
SETTLE_MIN = 15
DEFAULT_DELAY_S = 1200

NESTED = {      # §5 sub-objects: key -> "n" number | "s" string | "l" list   (None always allowed)
    "gmp": {"value": "n", "pct": "n", "est_list_price": "n", "asof": "s", "source": "s", "url": "s", "trend": "l"},
    "sub": {"total": "n", "qib": "n", "nii": "n", "retail": "n", "asof": "s", "source": "s"},
    "demand": {"oversub_x": "n", "one_lot_success_pct": "n", "inst_competition_x": "n",
               "public_competition_x": "n", "lockup_commit_pct": "n", "lottery_rate_pct": "n", "source": "s"},
    "pre_price": {"value": "n", "prem_pct": "n", "asof": "s", "source": "s", "url": "s"},
    "listing": {"open": "n", "day1_close": "n", "day1_ret": "n", "last": "n", "last_asof": "s",
                "since_ret": "n", "bench_ret": "n", "bench": "s"},
}
_STR_KEYS = ("name_en", "ticker", "tv_symbol", "exchange", "board", "industry", "status_native", "currency",
             "cc")
_NUM_KEYS = ("price_lo", "price_hi", "issue_price", "deal_size_lc", "deal_size_usd", "mcap_usd", "fresh_pct",
             "lot_cost_lc")
_TV_SYM_RE = re.compile(r"^[A-Z0-9_]+:[A-Z0-9][A-Z0-9._\-]*$")
_NYSE_UNIT_RE = re.compile(r"^[A-Z]{3,4}U$")
FOOTER_ORDER = ("us", "in", "hk", "jp", "tw", "kr", "cn", "preipo")     # Sources footer: by market, pre-IPO last


# --------------------------------------------------------------------------- small helpers
def _fnum(v) -> float | None:
    """A finite float, or None (bools, NaN, inf, strings that are not numbers)."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    return ic.num(v)


def _r(v, nd=2):
    """Round for the wire; integral floats lose the '.0' (JSON has one number type)."""
    if v is None:
        return None
    x = round(float(v), nd)
    return int(x) if x == int(x) and abs(x) < 1e15 else x


def _sig(v, n=6):
    if v is None or v == 0:
        return v
    return _r(v, max(0, n - 1 - int(math.floor(math.log10(abs(v))))))


def _day(d) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(d)[:10])
    except (TypeError, ValueError):
        return None


def _days(a, b) -> int | None:
    """b - a in days for two YYYY-MM-DD strings."""
    da, db = _day(a), _day(b)
    return (db - da).days if da and db else None


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


_CORP_RE = re.compile(r"\b(?:incorporated|inc|corp|corporation|co|company|ltd|limited|llc|l\.?p|plc|s\.?a|n\.?v|"
                      r"a\.?g|pvt|private|pte|bhd|tbk|k\.?k|the|ipo)\b\.?", re.I)
_CJK_CORP_RE = re.compile(r"股份有限公司|有限公司|株式会社|주식회사|\(주\)|㈜|\(株\)|㈱")


def norm_name(s) -> str:
    """Company name key for cross-source matching: case, punctuation and legal suffixes dropped
    ("Acme Robotics, Inc." == "ACME ROBOTICS INC"); "Holdings"/"Group" are kept — they tell deals apart."""
    t = unicodedata.normalize("NFKC", str(s or "")).lower()
    t = _CJK_CORP_RE.sub(" ", t)
    t = re.sub(r"\(.*?\)", " ", t)
    t = re.sub(r"[^\w\s]", " ", t, flags=re.UNICODE).replace("_", " ")
    t = _CORP_RE.sub(" ", t)
    return " ".join(t.split())


_ASCII_LETTER_RE = re.compile(r"[A-Za-z]")
_SHARE_CLASS_RE = re.compile(r"\s+Class\s+[A-Z]$")     # the scanner names the share line, not only the company
NAME_EN_MAX = 80


def has_latin(s) -> bool:
    """True when the text holds an ASCII letter ("KB스팩34호", "大鵬科CLMX"; False for "文峰光电")."""
    return bool(_ASCII_LETTER_RE.search(str(s or "")))


def needs_english(s) -> bool:
    """True when the name holds a letter of a non-Latin script: "文峰光电", "엠에스바이오", and the mixed
    "NH스팩34호" / "SK증권스팩14호" / "力勤资源 Lygend" — Korean names very often open with a Latin group
    prefix (SK, LG, HD, KB, NH …) and are no more readable for it. Accented Latin ("Société") is Latin."""
    return any(ord(c) > 0x24F and unicodedata.category(c).startswith("L") for c in str(s or ""))


# what a source may write where it has no English name; none of it is a company name
_NAME_EN_JUNK = frozenset(("n/a", "na", "n.a.", "n.a", "none", "null", "nil", "nan", "tbd", "tba", "unknown",
                           "not available", "-", "--", "\u2014", "\u2013", "\uff0d", "?"))


def clean_name_en(v, row=None) -> str | None:
    """A source's `name_en` as a display name, or None when it is not one: not a string (a ticker
    that arrived as a number), a placeholder ("N/A", "-"), text without a Latin letter, the row's own
    ticker / exchange code, anything shaped like an EXCH:CODE symbol, or the same text as `name`
    (nothing to add)."""
    if not isinstance(v, str):
        return None
    t = " ".join(v.split())
    if not t or t.casefold() in _NAME_EN_JUNK or not _ASCII_LETTER_RE.search(t) or _TV_SYM_RE.match(t.upper()):
        return None
    row = row if isinstance(row, dict) else {}
    same = {str(row.get(k) or "").strip().casefold() for k in ("ticker", "tv_symbol", "exchange")} - {""}
    if t.casefold() in same or t == " ".join(str(row.get("name") or "").split()):
        return None
    return t[:NAME_EN_MAX].rstrip() or None


def latin_name(desc) -> str | None:
    """TradingView's `description` as an English display name, or None when it is not Latin text:
    at least two ASCII letters and no letter of another script ("Kweichow Moutai Co., Ltd." passes,
    "삼성전자" and "貴州茅台 Moutai" do not). Whitespace is collapsed, a trailing share-class tag
    (" Class A", " Class H") is dropped; accents and punctuation are fine."""
    t = " ".join(str(desc or "").split())
    t = _SHARE_CLASS_RE.sub("", t)                  # "HKC Corporation Limited Class A" -> the company
    if len(_ASCII_LETTER_RE.findall(t)) < 2:
        return None
    if any(ord(c) > 0x24F and unicodedata.category(c).startswith("L") for c in t):
        return None
    return t[:NAME_EN_MAX].rstrip() or None


def tv_gics(sector, industry=None) -> str:
    """TradingView sector (+ industry) -> GICS-11 name or 'Other'."""
    ind = (industry or "").strip()
    if ind in TV_INDUSTRY_GICS:
        return TV_INDUSTRY_GICS[ind]
    return TV_SECTOR_GICS.get((sector or "").strip(), "Other")


# --------------------------------------------------------------------------- FX
FX_SANE = (0.3, 3.0)        # a live cross outside this multiple of the table value is a bad print


def live_fx(scan=None, notes=None) -> dict:
    """{ccy: units per USD} for every currency of ipo_common.FX_FALLBACK from ONE scanner call
    (FX_IDC:USD<ccy> close — the cross common._live_fx reads one request at a time; six rapid calls
    in front of the price scan is how the anonymous scanner starts answering with empty replies).
    {} when TradingView cannot be reached."""
    scan = scan or _default_scan
    ccys = [c for c in ic.FX_FALLBACK if c != "USD"]
    try:
        got = scan([f"FX_IDC:USD{c}" for c in ccys], ["close"]) or {}
    except Exception as e:          # noqa: BLE001 — FX falls back to the last build, then the table
        if notes is not None:
            notes.append(f"FX scan error ({type(e).__name__}: {str(e)[:60]})")
        return {}
    out = {}
    for c in ccys:
        row = got.get(f"FX_IDC:USD{c}")
        v = _fnum(row.get("close")) if isinstance(row, dict) else None
        if v and FX_SANE[0] <= v / ic.FX_FALLBACK[c] <= FX_SANE[1]:
            out[c] = v
    return out


class Fx:
    """Units per USD, best source first: tonight's live TradingView cross (live_fx), the rate of the
    last build that read one live (<= CARRY_DAYS old), ipo_common's static table."""

    def __init__(self, prev: dict | None = None, prev_asof: str | None = None, today: str | None = None,
                 live: dict | None = None):
        age = _days(prev_asof, today) if prev_asof and today else None
        self.prev = dict(prev or {}) if age is not None and 0 <= age <= CARRY_DAYS else {}
        self.prev_asof = prev_asof if self.prev else None
        self.live = dict(live or {})
        self.rates: dict[str, float | None] = {"USD": 1.0}
        self.how: dict[str, str] = {}

    def rate(self, ccy) -> float | None:
        c = str(ccy or "").strip().upper()
        if not c:                                       # no currency on the row: no rate — never "USD"
            return None
        if c in self.rates:
            return self.rates[c]
        if c == "GBX":                                  # London pence
            g = self.rate("GBP")
            self.rates[c] = g * 100.0 if g else None
            return self.rates[c]
        p = _fnum(self.prev.get(c))
        if _fnum(self.live.get(c)):
            r, how = float(self.live[c]), "live"
        elif p and p > 0:
            r, how = p, "carried"
        elif c in ic.FX_FALLBACK:
            r, how = float(ic.FX_FALLBACK[c]), "table"
        else:
            r, how = None, "missing"
        self.rates[c], self.how[c] = r, how
        return r

    def to_usd(self, v, ccy) -> float | None:
        v = _fnum(v)
        r = self.rate(ccy)
        return v / r if v is not None and r else None

    def asof(self, today) -> str | None:
        """The date every rate in use was last read live; None as soon as one is from the table."""
        hows = set(self.how.values())
        if not hows or hows & {"table", "missing"}:
            return None
        return today if hows == {"live"} else self.prev_asof

    def note(self) -> str:
        parts = []
        for how, label in (("live", "live TradingView FX_IDC crosses"),
                           ("carried", f"carried from the {self.prev_asof} build (no live rate in this build)"),
                           ("table", "static fallback table (no live rate in this build — USD sizes approximate)"),
                           ("missing", "no rate (USD size left blank)")):
            cs = sorted(c for c, h in self.how.items() if h == how)
            if cs:
                parts.append(f"{', '.join(cs)} {label}")
        return "FX per USD: " + ("; ".join(parts) if parts else "USD only") + "."

    def table(self, extra=()) -> dict:
        out = {}
        for c in list(FX_CORE) + sorted(set(extra) - set(FX_CORE) - {"USD"}):
            r = self.rate(c)
            if r:
                out[c] = _sig(r, 6)
        out["USD"] = 1
        return out


# --------------------------------------------------------------------------- 1. load
def _snap_age_days(payload, now) -> float | None:
    try:
        t = dt.datetime.fromisoformat(str(payload.get("fetched_at")))
    except (TypeError, ValueError):
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=now.tzinfo)
    return (now - t).total_seconds() / 86400.0


def _is_pre_ipo(x) -> bool:
    return isinstance(x, dict) and "company" in x and "market" not in x and "status" not in x


def load_sources(now=None, importer=None) -> tuple[list[dict], list[dict], list[dict]]:
    """-> (rows tagged with _snap/_rank, pre_ipo entries, feed list for the Sources footer).

    Each feed: descriptor + state ('ok' | 'failed' | 'stale'), fetched_at, note parts, module.
    """
    now = now or dt.datetime.now(dt.timezone.utc).astimezone()
    kw = {"importer": importer} if importer else {}
    rows, pre_ipo, feeds = [], [], []
    for key in fetch_ipo.MODULES:
        mod, imp_err = fetch_ipo.load_module(key, **kw)
        sid = fetch_ipo.describe(mod, key)[0]["id"] if mod is not None else fetch_ipo.KNOWN_IDS.get(key, key)
        snap = _read_json(ic.snapshot_path(sid))
        snap = snap if isinstance(snap, dict) and isinstance(snap.get("rows"), list) else None
        descs = fetch_ipo.describe(mod, key) if mod is not None else None
        stamped = [f for f in (snap or {}).get("feeds") or [] if isinstance(f, dict) and f.get("id")]
        if descs is None:           # module gone: the last fetch's stamp still describes its feeds
            descs = stamped or [{"id": sid, "name": f"ipo_src_{key}", "url": None, "kind": "tracker",
                                 "markets": [], "note": None}]
        health = {f["id"]: f for f in stamped}
        age = _snap_age_days(snap, now) if snap else None
        fetched = (snap or {}).get("fetched_at")
        err = fetch_ipo._short((snap or {}).get("error"), 160)
        if snap is None:
            state, why = "failed", "no snapshot yet — never fetched" + (f" ({imp_err})" if imp_err else "")
            entries = []
        elif age is None or age > MAX_AGE_DAYS or not snap["rows"]:
            if snap["rows"] and age is not None:
                state = "stale"
                why = (f"last good fetch {str(fetched)[:10]} is older than {MAX_AGE_DAYS} days — rows dropped"
                       + (f"; last error: {err}" if err else ""))
            else:
                state, why = "failed", (f"no rows on file; last error: {err}" if err else "no rows on file")
            entries = []
        elif snap.get("status") != "ok":
            state = "failed"
            why = f"last fetch failed ({err or 'no detail'}) — serving the {str(fetched)[:10]} snapshot"
            entries = snap["rows"]
        else:
            state, why, entries = "ok", None, snap["rows"]
        kind_of = {d["id"]: d.get("kind") for d in descs}
        base_rank = KIND_RANK.get(descs[0].get("kind"), 2)
        n_pre = 0
        for e in entries:
            if _is_pre_ipo(e):
                pre_ipo.append(e)
                n_pre += 1
            elif isinstance(e, dict) and e.get("name"):
                r = dict(e)
                ranks = [KIND_RANK[kind_of[s]] for s in (r.get("sources") or []) if kind_of.get(s) in KIND_RANK]
                r["_rank"], r["_snap"] = (min(ranks) if ranks else base_rank), sid
                if not r.get("sources"):
                    r["sources"] = [sid]
                rows.append(r)
        many = len(descs) > 1
        for d in descs:
            if d.get("umbrella") and many:
                continue                        # a container entry: its feeds speak for it
            h = health.get(d["id"], {})
            st, note = state, why
            if state == "ok" and h.get("status") == "failed":
                st, note = "failed", f"feed failed in the last fetch: {h.get('run_note') or 'no detail'}"
            feeds.append({"id": d["id"], "name": d.get("name") or d["id"], "url": d.get("url"),
                          "kind": d.get("kind") if d.get("kind") in KIND_RANK else "tracker",
                          "markets": list(d.get("markets") or []),
                          "fetched_at": (h.get("fetched_at") or fetched) if snap else None,
                          "status": st, "terms": d.get("note"), "why": note,
                          "run_note": h.get("run_note") if state == "ok" else None,
                          "feed_rows": h.get("rows") if isinstance(h.get("rows"), int) else None,
                          "is_pre": bool(n_pre) or d.get("kind") == "market_implied", "module": key,
                          "offline": bool((snap or {}).get("offline")), "state": state})
    return rows, pre_ipo, feeds


# --------------------------------------------------------------------------- 2. merge
def _blank(k, v) -> bool:
    return (v is None or v == "" or v == [] or v == {} or (k == "sector" and v == "Other")
            or (k == "date_precision" and v == "tbd"))


def _fold(a: dict, b: dict):
    """Fill a's blanks from b (a = the better source). Lists are unioned, sub-dicts filled per key."""
    took_shares = False
    for k in ic.ROW_KEYS:
        va, vb = a.get(k), b.get(k)
        if k == "id":
            continue
        if k in ("dates", "urls"):
            va = a[k] = dict(va) if isinstance(va, dict) else {}
            for kk, vv in (vb or {}).items() if isinstance(vb, dict) else ():
                if va.get(kk) in (None, "") and vv not in (None, ""):
                    va[kk] = vv
        elif k in NESTED:
            if not isinstance(va, dict):
                a[k] = dict(vb) if isinstance(vb, dict) else va
            elif isinstance(vb, dict):
                for kk, vv in vb.items():
                    if va.get(kk) in (None, "", []) and vv not in (None, "", []):
                        va[kk] = vv
        elif k in ("lead_managers", "sources"):
            out = list(va) if isinstance(va, list) else []
            for x in vb if isinstance(vb, list) else ():
                if x not in out:
                    out.append(x)
            a[k] = out
        elif k in ("is_spac", "is_reit"):
            a[k] = bool(va) or bool(vb)
        elif k == "shares_incl_shoe":
            if took_shares:
                a[k] = bool(vb)
        elif k == "updated":
            a[k] = max(str(va or ""), str(vb or "")) or None
        elif _blank(k, va) and not _blank(k, vb):
            a[k] = vb
            took_shares = took_shares or k == "shares_offered"
    a["_rank"] = min(a.get("_rank", 9), b.get("_rank", 9))


def merge_rows(rows: list[dict]) -> list[dict]:
    """One row per deal. Rows are taken best source first (stable), so the first row seen for a deal
    is the one whose fields win. Keys: id (always); (market, ticker) and (market, normalised name)
    only ACROSS snapshots — inside one snapshot the source module has already deduplicated, and two
    rows it kept apart (a withdrawn filing and its re-filing) stay apart."""
    order = sorted(range(len(rows)), key=lambda i: (rows[i].get("_rank", 9), i))
    out, by_id, by_tk, by_nm = [], {}, {}, {}
    for i in order:
        r = rows[i]
        mkt = r.get("market") or ""
        tk = str(r.get("ticker") or "").strip().upper()
        nm = norm_name(r.get("name"))
        tgt = by_id.get(r.get("id")) if r.get("id") else None
        if tgt is None and tk:
            c = by_tk.get((mkt, tk))
            if c is not None and c.get("_snap") != r.get("_snap"):
                tgt = c
        if tgt is None and len(nm) >= 3:
            c = by_nm.get((mkt, nm))
            if c is not None and c.get("_snap") != r.get("_snap"):
                ctk = str(c.get("ticker") or "").strip().upper()
                if not (tk and ctk and tk != ctk):          # two tickers = two deals, same name or not
                    tgt = c
        if tgt is None:
            tgt = r
            out.append(r)
        else:
            _fold(tgt, r)
        if tgt.get("id"):
            by_id.setdefault(tgt["id"], tgt)
        if r.get("id"):
            by_id.setdefault(r["id"], tgt)
        ttk = str(tgt.get("ticker") or "").strip().upper()
        for t in {tk, ttk} - {""}:
            by_tk.setdefault((mkt, t), tgt)
        for n in {nm, norm_name(tgt.get("name"))}:
            if len(n) >= 3:
                by_nm.setdefault((mkt, n), tgt)
    return out


# --------------------------------------------------------------------------- 3. derive
def _scrub(obj, path, dropped):
    """Remove any fair-value / upside / consensus / rating key, at any depth (honesty rule §8)."""
    if isinstance(obj, dict):
        for k in list(obj):
            if ic.is_forbidden_key(k):
                dropped.append(f"{path}.{k}")
                del obj[k]
            else:
                _scrub(obj[k], f"{path}.{k}", dropped)
    elif isinstance(obj, list):
        for x in obj:
            _scrub(x, path, dropped)


def coerce_row(r: dict, notes: list | None = None) -> dict:
    """Shape a merged row into the §5 contract: every key present, private keys gone, obvious type
    slips repaired (5000000.0 shares -> 5000000, "289" -> 289.0, NaN -> null)."""
    base = ic._row_defaults()
    row = {k: r.get(k, base[k]) for k in ic.ROW_KEYS}
    dropped: list[str] = []
    _scrub(row, row.get("id") or "?", dropped)
    if dropped and notes is not None:
        notes.append(f"forbidden keys removed: {', '.join(dropped[:6])}")
    if row["listing"] is not None:
        # market-data rule: every post-listing price is TradingView's (tv_pass / the day-1 file / the
        # last build's carry). Whatever a source module put here — a tracker's last price, a first-day
        # close from a calendar page — is not ours to publish, so it never reaches the file.
        if notes is not None and isinstance(row["listing"], dict) and any(
                v is not None for v in row["listing"].values()):
            notes.append(f"{row.get('id') or '?'}: listing block from a source dropped (TradingView only)")
        row["listing"] = None
    d = row["dates"] if isinstance(row["dates"], dict) else {}
    row["dates"] = {k: (ic._as_day(d.get(k)) if d.get(k) else None) for k in ic.DATE_KEYS}
    u = row["urls"] if isinstance(row["urls"], dict) else {}
    row["urls"] = {"official": u.get("official") or None, "tracker": u.get("tracker") or None}
    for k in _NUM_KEYS:
        row[k] = _fnum(row[k])
    for k in ("shares_offered", "lot_size"):
        v = _fnum(row[k])
        row[k] = int(round(v)) if v is not None and v > 0 else None
    for k in ("shares_incl_shoe", "is_spac", "is_reit"):
        row[k] = bool(row[k])
    for k in ("lead_managers", "sources"):
        v = row[k] if isinstance(row[k], (list, tuple)) else ([row[k]] if row[k] else [])
        row[k] = [str(x) for x in v if x not in (None, "")]
    row["name_en"] = clean_name_en(row["name_en"], row)     # a display name or nothing — never str(anything)
    for k in _STR_KEYS + ("id", "name", "updated"):
        if row[k] is not None and not isinstance(row[k], str):
            row[k] = str(row[k])
        if isinstance(row[k], str) and not row[k].strip():
            row[k] = None
    if row["sector"] not in ic.SECTORS:
        row["sector"] = "Other"
    if row["date_precision"] not in ic.DATE_PRECISIONS:
        row["date_precision"] = "tbd"
    if row["range_pos"] not in ic.RANGE_POS:
        row["range_pos"] = None
    if row["size_bucket"] not in [b for b, _ in ic.SIZE_BUCKETS]:
        row["size_bucket"] = None
    if isinstance(row["board"], str):
        row["board"] = row["board"].strip().lower() or None
    if row["board"] is not None and row["board"] not in ic.BOARDS:
        if notes is not None:
            notes.append(f"{row.get('id') or '?'}: board {row['board']!r} is not in the contract — blanked")
        row["board"] = None
    if isinstance(row["status"], str):
        row["status"] = row["status"].strip().lower() or None
    for k, spec in NESTED.items():
        v = row[k]
        if not isinstance(v, dict):
            row[k] = None
            continue
        v = dict(v)
        for kk, typ in spec.items():
            x = v.get(kk)
            if typ == "n":
                v[kk] = _fnum(x)
            elif typ == "s":
                v[kk] = (str(x) if x not in (None, "") else None)
            else:
                v[kk] = [p for p in x if isinstance(p, dict)] if isinstance(x, list) else []
        row[k] = v
    return row


def derive_row(row: dict, today: str, fx: Fx) -> dict:
    """Fill the derived §5 fields in place (only where the source left them blank, except status and
    next_event, which are always re-read against today's date)."""
    if not row["market"] and row["cc"]:
        row["market"] = ic.market_of(row["cc"])
    if not row["cc"] and row["market"]:
        row["cc"] = ic.cc_of(row["market"])
    if row["cc"] == "GB" and row["market"] == "UK":
        row["cc"] = "UK"
    if not row["currency"] and row["cc"]:
        row["currency"] = ic.CC_CCY.get(row["cc"])
    if row["currency"]:
        row["currency"] = row["currency"].upper()
    if not row["id"] and row["name"] and row["cc"]:         # a source forgot the id: make a stable one
        row["id"] = f"{row['cc'].lower()}:{row['ticker'] or norm_name(row['name']).replace(' ', '-')[:40]}"
    if not row["is_spac"] and ic.is_spac_name(row["name"]):
        row["is_spac"] = True
    if not row["is_reit"] and ic.is_reit_name(row["name"]):
        row["is_reit"] = True
    if row["is_spac"] and row["sector"] == "Other":
        row["sector"] = "Financials"
    if row["is_reit"] and row["sector"] == "Other":
        row["sector"] = "Real Estate"

    # TradingView symbol — only when the exchange belongs to the row's own country (a Beijing row that
    # arrives as "BSE" would otherwise become a Bombay symbol; ipo_src_cn now writes "BJSE", which has
    # no TradingView prefix at all)
    if not row["tv_symbol"] and row["ticker"] and row["exchange"]:
        ex = ic.norm_exchange(row["exchange"])
        if ex and ic.EXCH_CC.get(ex) in (None, row["cc"], "GB" if row["cc"] == "UK" else row["cc"]):
            row["tv_symbol"] = ic.tv_symbol(ex, row["ticker"])
    # NYSE-listed SPAC units trade as "HYAC.U" on TradingView (Nasdaq units keep "PAXGU"); the
    # calendars write both without the dot (probed 2026-10-13: NYSE:HYACU unknown, NYSE:HYAC.U priced)
    if (row["is_spac"] and row["cc"] == "US" and row["ticker"] and _NYSE_UNIT_RE.match(row["ticker"])
            and ic.norm_exchange(row["exchange"]) in ("NYSE", "AMEX")):
        row["tv_symbol"] = f"{ic.norm_exchange(row['exchange'])}:{row['ticker'][:-1]}.U"
    if row["tv_symbol"] and not _TV_SYM_RE.match(row["tv_symbol"]):
        row["tv_symbol"] = None

    derive_status(row, today)

    lo, hi, issue = row["price_lo"], row["price_hi"], row["issue_price"]
    if lo is not None and hi is not None and lo > hi:
        lo, hi = row["price_lo"], row["price_hi"] = hi, lo
    ref = issue if issue else ((lo + hi) / 2.0 if lo and hi else (hi or lo))
    top = hi or issue or lo
    if row["deal_size_lc"] is None and row["shares_offered"] and ref:
        row["deal_size_lc"] = row["shares_offered"] * ref
    if row["deal_size_usd"] is None and row["deal_size_lc"] is not None:
        row["deal_size_usd"] = fx.to_usd(row["deal_size_lc"], row["currency"])
    elif row["deal_size_lc"] is None and row["deal_size_usd"] is not None and fx.rate(row["currency"]):
        row["deal_size_lc"] = row["deal_size_usd"] * fx.rate(row["currency"])
    if row["size_bucket"] is None:
        row["size_bucket"] = ic.size_bucket(row["deal_size_usd"])
    if row["lot_cost_lc"] is None and row["lot_size"] and top:
        row["lot_cost_lc"] = row["lot_size"] * top

    g = row["gmp"]
    if g and g.get("value") is not None and top:
        if g.get("pct") is None:
            g["pct"] = ic.pct(g["value"], top)
        if g.get("est_list_price") is None:
            g["est_list_price"] = top + g["value"]
    p = row["pre_price"]
    if p and p.get("prem_pct") is None and p.get("value") and issue:
        p["prem_pct"] = ic.chg_pct(p["value"], issue)
    if row["range_pos"] is None and issue and lo and hi and hi > lo:
        row["range_pos"] = "above" if issue > hi else "below" if issue < lo else "within"

    row["next_event"] = next_step(row, today)
    if not any(row["dates"].values()):
        row["date_precision"] = "tbd"
    return row


_DONE_STEPS = {"open": ("open",), "closed": ("open", "close"), "allotted": ("open", "close", "priced", "allot")}
_LADDER = ("open", "close", "priced", "allot", "list")
WEEK_SPAN_DAYS = 6          # a week-precision date is the first day of a window this many days longer


def _shift_day(d, n: int):
    dd = _day(d)
    return (dd + dt.timedelta(days=n)).isoformat() if dd else d


def derive_status(row: dict, today: str) -> str:
    """ipo_common.derive_status plus two things the shared dates ladder cannot know:

    * a week-precision date ("Week of 19 Oct", JPX's listing window) is the FIRST day of its window —
      nothing has passed until the window has, so the ladder reads those dates 6 days later;
    * United States: Nasdaq and NYSE print "Priced" themselves, and their pricing / listing date for a
      filed or upcoming deal is an EXPECTATION. On its own it never moves a deal past `approved`: a
      deal that slips a day (or whose calendar we could not read for a night) would otherwise show as
      priced or listed with no price behind it. tv_pass still flips such a row to `listed` when
      TradingView has a bar for it."""
    src, real = row["status"], row["dates"]
    view = dict(real)
    if row["date_precision"] == "week":
        view = {k: (_shift_day(v, WEEK_SPAN_DAYS) if (v and k in _LADDER) else v) for k, v in view.items()}
    expected = row["cc"] == "US" and src in ("filed", "approved")
    if expected:
        view["priced"] = view["list"] = None
    row["dates"] = view
    try:
        new = ic.derive_status(row, today)
    finally:
        row["dates"] = real
    if expected and new == "filed" and (real.get("priced") or real.get("list")):
        new = row["status"] = "approved"        # a filing with an expected date has its terms set
    return new


def next_step(row: dict, today: str) -> dict | None:
    """next_event for the file: ipo_common.next_event (first ladder date on/after today), minus the steps
    the status says are already behind the deal. On its opening day an OPEN issue's next event is the
    close, not "open today"; on allotment day an ALLOTTED deal's is the listing. A step dated today is
    kept when nothing later is known (the card then reads "allot · today"). A week-precision date stays
    the next event until its window is over (the tab prints it as "Week of …", never as a day)."""
    st = row["status"]
    if st in ("withdrawn", "postponed"):
        return None
    week = row["date_precision"] == "week" and st != "listed"
    since = _shift_day(today, -WEEK_SPAN_DAYS) if week else today
    ne = ic.next_event(row, since)
    done = _DONE_STEPS.get(st)
    if not ne or not done or ne["date"] > today:
        return ne
    later = ic.next_event({"dates": {k: v for k, v in row["dates"].items() if k not in done}}, since)
    return later or ne


# --------------------------------------------------------------------------- 4. TradingView
def _bar_day(sym: str, d: dict, now: dt.datetime) -> tuple[str | None, bool]:
    """(exchange-local session date of the scanner's daily bar, is that bar final?).

    The scanner stamps a bar with its session OPEN (UTC epoch). A bar dated before today at the
    exchange is final; today's is final only out of session and after the close + feed delay + 15
    min (covers the lunch breaks in Tokyo, Hong Kong and Shanghai, when current_session already
    reads out_of_session)."""
    t = d.get("time")
    if isinstance(t, bool) or not isinstance(t, (int, float)) or t <= 0:
        return None, False
    tzname = d.get("timezone") or EXCH_TZ.get(str(sym).split(":")[0])
    try:
        z = ZoneInfo(tzname) if tzname else dt.timezone.utc
    except Exception:           # noqa: BLE001 — unknown zone name
        tzname, z = None, dt.timezone.utc
    day = dt.datetime.fromtimestamp(t, z).date()
    local = now.astimezone(z)
    if day < local.date():
        return day.isoformat(), True
    if day > local.date() or d.get("current_session") == "market":
        return day.isoformat(), False
    hh, mm = SESSION_CLOSE.get(tzname, DEFAULT_CLOSE)
    m = re.search(r"(\d+)$", str(d.get("update_mode") or ""))
    delay = 0 if d.get("update_mode") == "streaming" else (int(m.group(1)) if m else DEFAULT_DELAY_S)
    final_at = local.replace(hour=hh, minute=mm, second=0, microsecond=0) + dt.timedelta(
        seconds=delay + 60 * SETTLE_MIN)
    return day.isoformat(), local >= final_at


def _weekdays_between(a: str, b: str) -> int | None:
    """Weekdays strictly between two dates (0 = b is the next possible session after a)."""
    da, db = _day(a), _day(b)
    if not da or not db or db <= da:
        return None
    return sum(1 for i in range(1, (db - da).days) if (da + dt.timedelta(days=i)).weekday() < 5)


def day1_from_bar(list_date, bar_day, final, d) -> dict | None:
    """The listing-day close, when this scanner row can prove it — else None.

    (a) the bar IS the listing day, is final and is the symbol's first bar (change_abs null when the
        scanner sent that column)                                    -> its close and open
    (b) the bar is the first bar the symbol ever had (change_abs is null), final, within 3 days of
        the listing date (a source's date can be a day off)          -> its close and open
    (c) the bar is the very next session after the listing day      -> close - change_abs (= the
        previous close; this is the case when the run happens after Tokyo/Seoul have reopened)
    """
    close, chg = _fnum(d.get("close")), _fnum(d.get("change_abs"))
    if close is None or close <= 0 or not list_date or not bar_day:
        return None
    gap = _days(list_date, bar_day)
    if gap == 0:
        if not final or ("change_abs" in d and chg is not None):
            # not final yet — or the bar has a previous close, so it is not the symbol's first bar: the
            # source's listing date is a day late (or the ticker traded before). A capture is kept for
            # good, so a close we cannot prove is the first one is not taken.
            return None
        return {"close": close, "open": _fnum(d.get("open")), "how": "listing-day bar"}
    if chg is None and "change_abs" in d and final and gap is not None and abs(gap) <= 3:
        return {"close": close, "open": _fnum(d.get("open")), "how": "first bar"}
    if chg is not None and gap is not None and gap > 0 and _weekdays_between(list_date, bar_day) == 0:
        prev = round(close - chg, 6)
        return {"close": prev, "open": None, "how": "previous close"} if prev > 0 else None
    return None


def _default_scan(tickers, columns):
    import tv_source
    return tv_source.scan(tickers, columns=columns)


def _scan_chunk(chunk, scan, sleep, notes) -> dict:
    cols = TV_COLS + TV_SESSION_COLS
    try:
        res = scan(chunk, cols)
    except Exception as e:          # noqa: BLE001 — TradingView is an optional layer
        notes.append(f"scan error ({type(e).__name__}: {str(e)[:80]}) — retried with the base columns")
        sleep(2.0)
        try:
            return scan(chunk, TV_COLS) or {}
        except Exception as e2:     # noqa: BLE001
            notes.append(f"scan error ({type(e2).__name__}: {str(e2)[:80]})")
            return {}
    if not res and len(chunk) > 3:   # the scanner's throttle is HTTP 200 with no rows
        notes.append(f"empty reply for {len(chunk)} symbols (throttled?) — retried once")
        sleep(6.0)
        try:
            res = scan(chunk, cols)
        except Exception as e:      # noqa: BLE001
            notes.append(f"scan error ({type(e).__name__}: {str(e)[:80]})")
            res = {}
    return res or {}


def tv_scan_all(symbols, scan=None, sleep=time.sleep, notes=None) -> dict:
    """{SYMBOL: {column: value}} in chunks of <=200 symbols. Never raises: a chunk that errors with the
    session columns is retried once with the base columns, an empty reply once after a pause."""
    scan = scan or _default_scan
    notes = notes if notes is not None else []
    syms = sorted(set(symbols))
    out: dict = {}
    for n, i in enumerate(range(0, len(syms), TV_CHUNK)):
        if n:
            sleep(TV_GAP_S)
        for k, v in _scan_chunk(syms[i:i + TV_CHUNK], scan, sleep, notes).items():
            if isinstance(v, dict):
                out[str(k).upper()] = v
    return out


def _expected_us(r) -> bool:
    """A US deal the calendars still show as upcoming, with an expected pricing date: derive_status
    leaves it `approved` however old that date is; only a TradingView bar can say it trades."""
    return r["cc"] == "US" and r["status"] == "approved" and bool(r["dates"]["priced"])


def _tv_candidates(rows, today) -> list[dict]:
    out = []
    for r in rows:
        if not r["tv_symbol"] or r["status"] in ("withdrawn", "postponed", "filed"):
            continue
        d = r["dates"]
        if (r["status"] == "listed" or (d["list"] and d["list"] <= today)
                or (r["status"] in ("closed", "allotted") and (d["priced"] or d["allot"] or "9") <= today)
                or (_expected_us(r) and d["priced"] <= today)):
            out.append(r)
    return out


def load_day1() -> dict:
    """data/ipo/day1.json = {row id: {"close", "open", "date", "bar", "how", "at"}}; a bare number
    (the first design: {id: close}) is read as the close."""
    raw = _read_json(ic.IPO_DIR / "day1.json")
    out = {}
    for k, v in (raw if isinstance(raw, dict) else {}).items():
        if isinstance(v, dict) and _fnum(v.get("close")):
            out[k] = v
        elif _fnum(v):
            out[k] = {"close": _fnum(v)}
    return out


def _listing(row) -> dict:
    if not isinstance(row["listing"], dict):
        row["listing"] = {k: None for k in NESTED["listing"]}
    return row["listing"]


def apply_day1(rows, day1: dict):
    """Back-fill listing.day1_close / day1_ret / open from the capture file."""
    for r in rows:
        c = day1.get(r["id"])
        if not c or r["status"] != "listed":
            continue
        L = _listing(r)
        L["day1_close"] = _fnum(c.get("close"))
        if _fnum(c.get("open")) is not None and L.get("open") is None:
            L["open"] = _fnum(c.get("open"))
        if r["issue_price"] and L["day1_close"]:
            L["day1_ret"] = ic.chg_pct(L["day1_close"], r["issue_price"])


def tv_pass(rows, today, fx: Fx, scan=None, now=None, day1=None, sleep=time.sleep) -> dict:
    """Prices, sectors and day-1 captures from TradingView for listed rows. Mutates rows and day1.
    -> {"asked","priced","flipped","captured","implausible","notes"}."""
    now = now or dt.datetime.now(dt.timezone.utc)
    day1 = day1 if day1 is not None else {}
    info = {"asked": 0, "priced": 0, "flipped": 0, "captured": 0, "implausible": 0, "prelisting": 0, "notes": []}
    cands = _tv_candidates(rows, today)
    info["asked"] = len({r["tv_symbol"] for r in cands})
    if not cands:
        return info
    got = tv_scan_all([r["tv_symbol"] for r in cands], scan=scan, sleep=sleep, notes=info["notes"])
    for r in cands:
        d = got.get(r["tv_symbol"].upper())
        close = _fnum((d or {}).get("close"))
        if d is None or close is None or close <= 0:
            continue
        bar_day, final = _bar_day(r["tv_symbol"], d, now)
        dates = r["dates"]
        if bar_day and dates["list"] and bar_day < dates["list"]:
            info["prelisting"] += 1         # a bar from before the listing (ticker reuse, a transfer from
            continue                        # another board, not open yet today): not a post-listing price
        if r["status"] != "listed":
            # change_abs is null on the very first bar a symbol ever had: that bar IS the listing day
            first_bar = "change_abs" in d and d.get("change_abs") is None
            expected = _expected_us(r)
            if dates["list"] and dates["list"] <= today:
                if r["date_precision"] == "week" and first_bar and bar_day:
                    dates["list"], r["date_precision"] = bar_day, "day"     # the window's actual day
                r["status"] = "listed"
                info["flipped"] += 1
            elif (not dates["list"] and bar_day and (r["status"] in ("closed", "allotted") or expected)
                  and bar_day >= (dates["priced"] or dates["allot"] or "9")):
                if expected and not first_bar:
                    # it trades, but this is not its first bar (the calendar was stale for a day or
                    # more): the listing day stays the calendar's expected one, at its own precision
                    dates["list"] = dates["priced"]
                else:
                    dates["list"], r["date_precision"] = bar_day, "day"
                r["status"] = "listed"
                info["flipped"] += 1
            else:
                continue                    # a quote for a symbol that has not listed yet is not ours
            r["next_event"] = next_step(r, today)
        ret = ic.chg_pct(close, r["issue_price"]) if r["issue_price"] else None
        if ret is not None and not RET_BOUNDS[0] <= ret <= RET_BOUNDS[1]:
            info["implausible"] += 1                    # symbol / unit mismatch: show nothing, say so
            continue
        L = _listing(r)
        L["last"], L["last_asof"], L["since_ret"] = close, bar_day or today, ret
        info["priced"] += 1
        sec = tv_gics(d.get("sector"), d.get("industry"))
        # "Financial Conglomerates" is where TradingView parks shells and listings it has not classified
        # yet: it does not replace a sector the source already named (华润新能源, a wind and solar
        # generator the source files under electricity supply, read "Financials")
        parked = (str(d.get("industry") or "").strip() in TV_PLACEHOLDER_INDUSTRIES
                  and r["sector"] not in ("Other", sec))
        if sec != "Other" and not r["is_spac"] and not parked:
            r["sector"] = sec
        if not r["industry"] and d.get("industry"):
            r["industry"] = str(d["industry"])
        # English display name (v1.1): a listed row whose own name is written in another script (China,
        # Korea, Taiwan ... — also the mixed "NH스팩34호") takes the scanner's description when that is
        # Latin text. A name a source gave (Taiwan's 英文簡稱, 38.co.kr's 영문표기) is never replaced.
        if not r["name_en"] and needs_english(r["name"]):
            en = latin_name(d.get("description"))
            if en:
                r["name_en"] = en
                info["named"] = info.get("named", 0) + 1
        cap = _fnum(d.get("market_cap_basic"))      # USD on the global scanner endpoint (probed)
        if r["mcap_usd"] is None and cap and r["issue_price"]:
            at_issue = cap * r["issue_price"] / close
            if not r["deal_size_usd"] or at_issue >= 0.8 * r["deal_size_usd"]:
                r["mcap_usd"] = at_issue
        if r["id"] not in day1 and dates["list"]:
            c = day1_from_bar(dates["list"], bar_day, final, d)
            if c:
                day1[r["id"]] = {"close": c["close"], "open": c["open"], "date": dates["list"],
                                 "bar": bar_day, "how": c["how"], "at": ic._now_iso()}
                info["captured"] += 1
    return info


_TW_OTHER_BOARD = {"TWSE": "TPEX", "TPEX": "TWSE"}
TV_NAME_COLS = ["name", "description"]


def _name_symbols(r) -> list[str]:
    """Symbols under which TradingView may know a row's company: its own, and for Taiwan the same
    code on the other board — a company applying to the TWSE trades on the Emerging Stock Board until
    it lists, which TradingView files under TPEX; the code is the company's on every board."""
    sym = str(r["tv_symbol"])
    ex, _, code = sym.partition(":")
    return [sym] + ([f"{_TW_OTHER_BOARD[ex]}:{code}"] if r["cc"] == "TW" and ex in _TW_OTHER_BOARD else [])


def tv_name_pass(rows, scan=None, sleep=time.sleep, notes=None) -> int:
    """English display names for rows that have NOT listed yet but that TradingView already knows
    (every Taiwan Emerging-board company, an approved KRX code): the scanner's `description` and
    nothing else — no price, sector, status or date is read here, so a pre-listing quote can never
    reach a row through this call. Asked only for a row in a non-Latin script that has a symbol and
    no English name (a name a source gave is never replaced). A LISTED row is never asked here: its
    name is tv_pass's to give, and tv_pass gives none when the symbol's bar is implausible or older
    than the listing (a reused ticker would name another company). One scanner call per <=200
    symbols; never raises. -> rows named."""
    notes = notes if notes is not None else []
    want = [r for r in rows if r["status"] != "listed" and not r["name_en"] and r["tv_symbol"]
            and needs_english(r["name"])]
    syms = sorted({s for r in want for s in _name_symbols(r)})
    if not syms:
        return 0
    scan = scan or _default_scan
    got: dict = {}
    for n, i in enumerate(range(0, len(syms), TV_CHUNK)):
        if n:
            sleep(TV_GAP_S)
        try:
            res = scan(syms[i:i + TV_CHUNK], TV_NAME_COLS) or {}
        except Exception as e:      # noqa: BLE001 — a name is an optional layer
            notes.append(f"name scan error ({type(e).__name__}: {str(e)[:80]})")
            continue
        got.update({str(k).upper(): v for k, v in res.items() if isinstance(v, dict)})
    named = 0
    for r in want:
        for s in _name_symbols(r):
            en = latin_name((got.get(s.upper()) or {}).get("description"))
            if en:
                r["name_en"] = en
                named += 1
                break
    return named


def carry_from_prev(rows, prev_rows, today) -> int:
    """TradingView gave nothing for a listed row (no call, throttle, outage): reuse the last build's
    price — it keeps its own last_asof date — and the sector TradingView had assigned."""
    prev = {p.get("id"): p for p in prev_rows or [] if isinstance(p, dict)}
    n = 0
    for r in rows:
        p = prev.get(r["id"])
        # the English name TradingView gave on an earlier night stays when it gives nothing tonight —
        # for a row that has not listed too (tv_name_pass). A 2-4 letter symbol is not carried: before
        # the verification pass Taiwan's short symbols ("GS", "AMC") were written as names.
        if (p and not r["name_en"] and r["tv_symbol"] and needs_english(r["name"])
                and isinstance(p.get("name_en"), str) and ic.reads_as_name(p["name_en"])
                and latin_name(p["name_en"])):
            r["name_en"] = latin_name(p["name_en"])
        if not p or r["status"] != "listed":
            continue
        pl = p.get("listing") if isinstance(p.get("listing"), dict) else None
        cur = r["listing"] if isinstance(r["listing"], dict) else None
        if pl and _fnum(pl.get("last")) and not (cur and cur.get("last")):
            age = _days(pl.get("last_asof"), today)
            if age is not None and 0 <= age <= CARRY_DAYS and r["tv_symbol"]:
                L = _listing(r)
                L["last"], L["last_asof"] = _fnum(pl["last"]), pl.get("last_asof")
                if r["issue_price"]:
                    ret = ic.chg_pct(L["last"], r["issue_price"])
                    L["since_ret"] = ret if ret is not None and RET_BOUNDS[0] <= ret <= RET_BOUNDS[1] else None
                n += 1
                # the row was priced by TradingView last time, so its sector then was TradingView's:
                # keep it rather than fall back to the source's keyword guess for one night
                if p.get("sector") in ic.GICS11 and not r["is_spac"]:
                    r["sector"] = p["sector"]
        # A sector the last build had fills a listed row whose sector layer is missing tonight (no
        # industry text either). A row that DOES carry its industry tonight and still reads "Other" was
        # looked at and declined by its source (a KSIC / 產業別 class of several sectors) and TradingView
        # named none — the last build's sector is then exactly the guess that was withdrawn, and
        # carrying it would keep a wrong sector in the file for good.
        if r["sector"] == "Other" and not r["industry"] and p.get("sector") in ic.GICS11:
            r["sector"] = p["sector"]
        if not r["industry"] and p.get("industry"):
            r["industry"] = p["industry"]
        if r["mcap_usd"] is None and _fnum(p.get("mcap_usd")):
            r["mcap_usd"] = _fnum(p["mcap_usd"])
    return n


# --------------------------------------------------------------------------- 5. stats
def window_word(pace_4w, pace_26w_avg, above_pct) -> str:
    """§4: Quiet (<0.6x pace or <40% above offer) · Busy (>1.4x pace and >60% above offer) · Steady.
    'n/a' when neither number exists."""
    ratio = (pace_4w / 4.0 / pace_26w_avg) if (pace_4w is not None and pace_26w_avg) else None
    if ratio is None and above_pct is None:
        return "n/a"
    if (ratio is not None and ratio < 0.6) or (above_pct is not None and above_pct < 40):
        return "Quiet"
    if ratio is not None and ratio > 1.4 and above_pct is not None and above_pct > 60:
        return "Busy"
    return "Steady"


def pace(listings, today) -> tuple[int, float | None, float]:
    """(listings in the trailing 28 days, average listings per week over the trailing 26 weeks, weeks
    of history behind that average).

    `listings` = (market, 'YYYY-MM-DD'). With 26 weeks on file this is exactly n(182 days) / 26. The
    sources keep less (Nasdaq two months, most others 120 days), so until the ledger fills each
    market's count is divided by the weeks it actually covers (earliest listing on file -> today,
    never less than 4) — dividing a 17-week count by 26 would read every window as busy."""
    t = _day(today)
    by: dict[str, list[dt.date]] = {}
    for mkt, d in listings:
        dd = _day(d)
        if dd and 0 <= (t - dd).days < 182:
            by.setdefault(mkt or "?", []).append(dd)
    p4 = sum(1 for ds in by.values() for d in ds if (t - d).days < 28)
    if not by:
        return 0, None, 0.0
    avg, weeks = 0.0, 0.0
    for ds in by.values():
        cover = min(182, max(28, (t - min(ds)).days + 1)) / 7.0
        avg += len(ds) / cover
        weeks = max(weeks, cover)
    return p4, round(avg, 2), round(weeks, 1)


def update_ledger(rows, today) -> list[tuple[str, str]]:
    """data/ipo/listed_ledger.json remembers (market, listing date, name) of every non-SPAC listing
    seen, so the 26-week average survives the sources' shorter retention. -> (market, date) pairs,
    one per DEAL: a deal whose id changed between nights (Korea is keyed by the tracker's fund id, and
    by KIND's id on a night the tracker is down; a US filing gains its ticker) is counted once — the
    entry under the old id is recognised by market + name and dropped."""
    path = ic.IPO_DIR / "listed_ledger.json"
    led = _read_json(path)
    led = led if isinstance(led, dict) and isinstance(led.get("ids"), dict) else {"since": today, "ids": {}}
    ids = {k: v for k, v in led["ids"].items()
           if isinstance(v, list) and len(v) in (2, 3) and (_days(v[1], today) or 0) <= 200}
    current = {r["id"] for r in rows}
    for r in rows:
        if r["status"] == "listed" and r["dates"]["list"] and not r["is_spac"]:
            name = norm_name(r["name"])
            ids[r["id"]] = [r["market"], r["dates"]["list"], name]
            for k in [k for k, v in ids.items() if k not in current and len(v) == 3 and v[0] == r["market"]
                      and v[2] == name and len(name) >= 3]:
                del ids[k]                  # the same listing remembered under an id it no longer has
        elif r["id"] in ids and r["status"] != "listed":
            del ids[r["id"]]
    led["ids"], led["updated"] = ids, today
    try:
        ic.atomic_write_json(path, led)
    except OSError as e:                    # the ledger is a convenience
        print(f"  ! ipo ledger not saved: {e}", file=sys.stderr)
    return [(v[0], v[1]) for v in ids.values()]


def compute_stats(rows, today, listings=None) -> dict:
    """§5 stats. SPACs are left out of the window numbers (week, open size, pace, debuts): the tab
    hides them by default and a blank-check listing says nothing about the IPO window. Counts and the
    matrix cover every row."""
    t = _day(today)
    cs, cm = {}, {}
    for r in rows:
        cs[r["status"]] = cs.get(r["status"], 0) + 1
        cm[r["market"]] = cm.get(r["market"], 0) + 1
    deals = [r for r in rows if not r["is_spac"]]
    usd = lambda r: r["deal_size_usd"] or 0.0          # noqa: E731
    week = [r for r in deals if r["status"] not in ("listed", "withdrawn", "postponed") and r["next_event"]
            and 0 <= (_day(r["next_event"]["date"]) - t).days <= 7]
    if listings is None:
        listings = [(r["market"], r["dates"]["list"]) for r in deals
                    if r["status"] == "listed" and r["dates"]["list"]]
    p4, pavg, weeks = pace(listings, today)
    debuts = sorted((r for r in deals if r["status"] == "listed" and r["dates"]["list"] and r["listing"]
                     and r["listing"].get("since_ret") is not None
                     and r["board"] not in DEBUT_SKIP_BOARDS
                     and (r["deal_size_usd"] is None or r["deal_size_usd"] >= DEBUT_MIN_USD)),
                    key=lambda r: r["dates"]["list"], reverse=True)[:DEBUT_N]
    rets = [r["listing"]["since_ret"] for r in debuts]
    above = round(100.0 * sum(1 for x in rets if x > 0) / len(rets), 1) if len(rets) >= DEBUT_MIN else None
    med = round(statistics.median(rets), 2) if len(rets) >= DEBUT_MIN else None
    gm = [r for r in rows if r["market"] == "India" and r["status"] in LIVE and r["gmp"]
          and r["gmp"].get("pct") is not None]
    top = max(gm, key=lambda r: r["gmp"]["pct"]) if gm else None
    mx: dict[tuple, list] = {}
    for r in rows:
        if r["status"] == "withdrawn":
            continue
        c = mx.setdefault((r["market"], r["sector"]), [0, 0.0])
        c[0] += 1
        c[1] += usd(r)
    matrix = [{"market": k[0], "sector": k[1], "n": v[0], "usd": _r(v[1], 0)}
              for k, v in sorted(mx.items(), key=lambda kv: (-kv[1][1], -kv[1][0], kv[0]))]
    return {
        "counts_by_status": dict(sorted(cs.items(), key=lambda kv: _STATUS_ORDER.get(kv[0], 99))),
        "counts_by_market": dict(sorted(cm.items(), key=lambda kv: -kv[1])),
        "open_size_usd": _r(sum(usd(r) for r in deals if r["status"] == "open"), 0),
        "week_count": len(week), "week_size_usd": _r(sum(usd(r) for r in week), 0),
        "pace_4w": p4, "pace_26w_avg": pavg, "pace_weeks": weeks,
        "debut_above_offer_pct": above, "debut_median_since_pct": med, "debut_n": len(rets),
        "debut_basis": DEBUT_BASIS,
        "gmp_breadth_pct": round(100.0 * sum(1 for r in gm if r["gmp"]["pct"] > 0) / len(gm), 1) if gm else None,
        "gmp_top": {"name": top["name"], "pct": _r(top["gmp"]["pct"], 2)} if top else None, "gmp_n": len(gm),
        "window_word": window_word(p4 if pavg else None, pavg, above),
        "spacs_excluded": len(rows) - len(deals),
        "matrix": matrix,
    }


# --------------------------------------------------------------------------- contract
def row_problems(r) -> list[str]:
    """Everything one row gets wrong against §5: key set, enums, types, nested objects."""
    if not isinstance(r, dict):
        return ["row is not an object"]
    p = list(ic.validate_row(r))
    for k in ("market", "cc", "currency", "updated"):       # always known by the time a row is derived
        if not r.get(k):
            p.append(f"{k} empty")
    if not isinstance(r.get("name"), str) and "name not a string" not in p:
        p.append("name not a string")
    L = r.get("listing")
    if isinstance(L, dict) and any(L.get(k) is not None for k in ("open", "day1_close", "day1_ret", "last",
                                                                  "since_ret")):
        # market-data rule: a post-listing price exists only for a listed row TradingView can price
        if not r.get("tv_symbol"):
            p.append("listing prices on a row with no TradingView symbol")
        if r.get("status") != "listed":
            p.append(f"listing prices on a {r.get('status')} row")
        if L.get("last") is not None and not ic._is_day(L.get("last_asof")):
            p.append("listing.last without its session date")
    # honesty rule §8: a demand figure never travels without its source (and a GMP never without its time)
    g = r.get("gmp")
    if isinstance(g, dict) and g.get("value") is not None and not (g.get("source") and g.get("asof")):
        p.append("gmp without source/asof")
    for k in ("sub", "demand", "pre_price"):
        v = r.get(k)
        if isinstance(v, dict) and any(isinstance(x, (int, float)) and not isinstance(x, bool)
                                       for x in v.values()) and not v.get("source"):
            p.append(f"{k} without a source")
    for k in _STR_KEYS + ("updated",):
        if r.get(k) is not None and not isinstance(r.get(k), str):
            p.append(f"{k} not a string")
    for k in _NUM_KEYS:
        v = r.get(k)
        if isinstance(v, bool) or (isinstance(v, float) and not math.isfinite(v)):
            p.append(f"{k}={v!r} not a finite number")
    if r.get("tv_symbol") and not _TV_SYM_RE.match(str(r["tv_symbol"])):
        p.append(f"tv_symbol {r['tv_symbol']!r} not EXCH:CODE")
    for k in ("lead_managers", "sources"):
        if isinstance(r.get(k), list) and any(not isinstance(x, str) for x in r[k]):
            p.append(f"{k} holds a non-string")
    if isinstance(r.get("sources"), list) and not r["sources"]:
        p.append("sources empty")
    for k, spec in NESTED.items():
        v = r.get(k)
        if not isinstance(v, dict):
            continue
        for kk, typ in spec.items():
            if kk not in v:
                p.append(f"{k}.{kk} missing")
                continue
            x = v[kk]
            if x is None:
                continue
            if typ == "n" and (isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x)):
                p.append(f"{k}.{kk}={x!r} not a number")
            elif typ == "s" and not isinstance(x, str):
                p.append(f"{k}.{kk}={x!r} not a string")
            elif typ == "l" and not isinstance(x, list):
                p.append(f"{k}.{kk} not a list")
    return p                # forbidden keys at any depth: ipo_common.validate_row reports them


def validate_rows(rows) -> list[str]:
    """Contract problems of a row list as text, one line per bad row (duplicate ids included)."""
    probs, seen = [], set()
    for r in rows:
        p = row_problems(r)
        rid = r.get("id") if isinstance(r, dict) else None
        if rid in seen:
            p.append("duplicate id")
        seen.add(rid)
        if p:
            probs.append(f"{rid or '?'}: " + "; ".join(p))
    return probs


def validate_envelope(env) -> list[str]:
    probs = []
    for k, typ in (("as_of", str), ("built_at", str), ("method", str), ("sources", list), ("fx_per_usd", dict),
                   ("stats", dict), ("rows", list), ("pre_ipo", list)):
        if not isinstance(env.get(k), typ):
            probs.append(f"envelope.{k} missing or not {typ.__name__}")
    for k in ("counts_by_status", "counts_by_market", "open_size_usd", "week_count", "week_size_usd", "pace_4w",
              "pace_26w_avg", "debut_above_offer_pct", "debut_median_since_pct", "gmp_breadth_pct", "gmp_top",
              "window_word", "matrix"):
        if k not in (env.get("stats") or {}):
            probs.append(f"stats.{k} missing")
    for s in env.get("sources") or []:
        miss = [k for k in ("id", "name", "url", "kind", "markets", "fetched_at", "status", "rows", "note")
                if k not in s]
        if miss or s.get("status") not in ("ok", "stale", "failed") or s.get("kind") not in KIND_RANK:
            probs.append(f"source {s.get('id')}: missing {miss} status={s.get('status')} kind={s.get('kind')}")
    return probs + pre_ipo_problems(env.get("pre_ipo")) + validate_rows(env.get("rows") or [])


_PRE_UNITS = ("val_usd_bn", "per_share")
_PRE_STAGES = ("private", "confidential", "s1", "range", "priced", "listed")
# v1.1: an entry may say what it is with the extra key "kind". "topic" = a market question that is not
# a company ("Largest IPO of 2026"): it has no filing stage, so its anchor.filed_status is null and the
# tab draws no stage pill. Absent / "company" = a private company, which always has a stage.
_PRE_KINDS = (None, "company", "topic")


def pre_ipo_problems(entries) -> list[str]:
    """§5 pre_ipo shape: a named company (or a "topic" — a market question with no filing stage), venue
    marks that are positive numbers in a known unit, probabilities inside 0..1, dates that are dates,
    and no forbidden key at any depth."""
    probs = []
    for i, e in enumerate(entries if isinstance(entries, list) else []):
        who = f"pre_ipo[{i}]"
        if not isinstance(e, dict) or not (isinstance(e.get("company"), str) and e["company"].strip()):
            probs.append(f"{who}: company missing")
            continue
        who = f"pre_ipo {e['company']}"
        bad = []
        a = e.get("anchor")
        if not isinstance(a, dict):
            bad.append("anchor not an object")
        else:
            topic = e.get("kind") == "topic"
            if e.get("kind") not in _PRE_KINDS:
                bad.append(f"kind {e.get('kind')!r}")
            if topic and a.get("filed_status") is not None:
                bad.append(f"a topic with anchor.filed_status {a.get('filed_status')!r}")
            elif not topic and a.get("filed_status") not in _PRE_STAGES:
                bad.append(f"anchor.filed_status {a.get('filed_status')!r}")
            if a.get("round_date") is not None and not ic._is_day(a.get("round_date")):
                bad.append(f"anchor.round_date {a.get('round_date')!r}")
            if a.get("round_val_usd_bn") is not None and not (ic._is_num(a["round_val_usd_bn"])
                                                              and a["round_val_usd_bn"] > 0):
                bad.append(f"anchor.round_val_usd_bn {a.get('round_val_usd_bn')!r}")
        for k in ("venues", "odds", "brackets"):
            if not isinstance(e.get(k), list):
                bad.append(f"{k} not a list")
        for v in e.get("venues") if isinstance(e.get("venues"), list) else []:
            if not isinstance(v, dict) or v.get("unit") not in _PRE_UNITS or not (
                    ic._is_num(v.get("value")) and v["value"] > 0) or not v.get("venue") or not v.get("asof"):
                bad.append(f"venue {v.get('coin') if isinstance(v, dict) else v!r}: unit/value/venue/asof")
        for o in e.get("odds") if isinstance(e.get("odds"), list) else []:
            if not isinstance(o, dict) or not (ic._is_num(o.get("prob")) and 0 <= o["prob"] <= 1) or not o.get("venue"):
                bad.append(f"odds {str(o.get('question') if isinstance(o, dict) else o)[:40]!r}: prob/venue")
            elif ic.negated_ipo_question(o.get("question")):
                bad.append(f"odds {str(o.get('question'))[:40]!r}: pays on NO IPO (its bar would read the wrong way)")
            elif o.get("end") is not None and not ic._is_day(o.get("end")):
                bad.append(f"odds end {o.get('end')!r}")
        for x in e.get("brackets") if isinstance(e.get("brackets"), list) else []:
            if not isinstance(x, dict) or not x.get("label") or not (ic._is_num(x.get("prob")) and 0 <= x["prob"] <= 1):
                bad.append(f"bracket {x.get('label') if isinstance(x, dict) else x!r}")
        bad += [f"forbidden key {p_}" for p_ in ic.forbidden_keys(e, "pre_ipo")]
        if bad:
            probs.append(f"{who}: " + "; ".join(bad[:4]))
    return probs


# --------------------------------------------------------------------------- pre-IPO
_PRE_KEYS = {"venues": ("venue", "coin", "unit", "value", "oracle", "oi_usd", "vol24_usd", "funding_1h", "asof",
                        "quality", "url"),
             "odds": ("venue", "question", "prob", "vol_usd", "end", "rule", "url")}


def clean_pre_ipo(entries) -> list[dict]:
    """§5 pre_ipo shape: lists always present, contract keys always present, nothing forbidden."""
    out = []
    for e in entries or []:
        if not isinstance(e, dict) or not e.get("company"):
            continue
        e = json.loads(json.dumps(e, default=str))
        _scrub(e, "pre_ipo", [])
        a = e.get("anchor") if isinstance(e.get("anchor"), dict) else {}
        topic = e.get("kind") == "topic"            # not a company: no filing stage to default
        item = {"company": str(e["company"]),
                "anchor": {"round_date": a.get("round_date"), "round_val_usd_bn": _fnum(a.get("round_val_usd_bn")),
                           "filed_status": (a.get("filed_status") or None) if topic
                           else (a.get("filed_status") or "private"),
                           **{k: v for k, v in a.items() if k not in ("round_date", "round_val_usd_bn", "filed_status")}}}
        for k, keys in _PRE_KEYS.items():
            item[k] = [{**{kk: x.get(kk) for kk in keys}, **x} for x in e.get(k) or [] if isinstance(x, dict)]
        # a market that pays when the IPO does NOT happen never reaches the file (a snapshot written
        # before the source left them out, or a wording it does not know): its bar would read as a
        # chance of listing
        item["odds"] = [o for o in item["odds"] if not ic.negated_ipo_question(o.get("question"))]
        item["brackets"] = [{"label": str(b.get("label")), "prob": _fnum(b.get("prob")), **{
            k: v for k, v in b.items() if k not in ("label", "prob")}}
            for b in e.get("brackets") or [] if isinstance(b, dict) and b.get("label") is not None]
        for k, v in e.items():
            item.setdefault(k, v)
        out.append(item)
    return out


# --------------------------------------------------------------------------- 6. assemble
def _retain(rows, today) -> tuple[list[dict], dict]:
    keep, cut = [], {"listed_old": 0, "withdrawn_old": 0}
    for r in rows:
        if r["status"] == "listed":
            age = _days(r["dates"]["list"], today)
            if age is not None and age > LISTED_KEEP_DAYS:
                cut["listed_old"] += 1
                continue
        elif r["status"] == "withdrawn":
            # §5 has no withdrawal date; the sources write it into status_native ("Withdrawn
            # 2026-10-07"). A filing date says nothing about when the deal was pulled, so a row
            # without that date is kept (the sources only list recent withdrawals).
            when = ic.date(r["status_native"]) if r["status_native"] else None
            age = _days(when, today) if when else None
            if age is not None and age > WITHDRAWN_KEEP_DAYS:
                cut["withdrawn_old"] += 1
                continue
        keep.append(r)
    return keep, cut


def _round_row(r: dict) -> dict:
    for k in ("price_lo", "price_hi", "issue_price", "lot_cost_lc"):
        r[k] = _r(r[k], 4)
    for k in ("deal_size_lc", "deal_size_usd", "mcap_usd"):
        r[k] = _r(r[k], 0)
    r["fresh_pct"] = _r(r["fresh_pct"], 2)
    for k, spec in NESTED.items():
        v = r[k]
        if isinstance(v, dict):
            for kk, typ in spec.items():
                if typ == "n":
                    v[kk] = _r(v[kk], 5 if kk == "lottery_rate_pct" else 4 if kk in (
                        "value", "last", "open", "day1_close", "est_list_price") else 2)
    if r["gmp"]:
        r["gmp"]["trend"] = [{"d": p.get("d"), "v": _r(_fnum(p.get("v")), 2)} for p in r["gmp"]["trend"][-14:]
                             if p.get("d")]
    return r


def _size(env) -> int:
    return len(json.dumps(env, ensure_ascii=False, separators=(",", ":"), default=str).encode("utf-8"))


_BUCKET_RANK = {"micro": 0, "small": 1, "mid": 2, "large": 3, "mega": 4}       # unsized rows rank with micro


def _fit_size(env, target=SIZE_TARGET, cut: dict | None = None) -> int:
    """Stay under the wire budget by leaving out the least useful rows first -> rows dropped.

    1. `filed` pipeline rows with no dated event ahead: SPACs before operating companies, rows that
       carry no demand figure before rows with one (Taiwan's 興櫃 quotes, a GMP), small deals before
       large ones (micro or unsized, then small, mid, large, mega), oldest filing first;
    2. only if that is not enough (a busy quarter): `listed` rows, those TradingView has no price for
       first, oldest listing first — the far end of the 120-day window. Their number is written to
       cut["size_listed"] so the method line can say so.
    Live deals (approved / open / closed / allotted), dated filings and withdrawals are never dropped."""
    size = _size(env)
    if size <= target:
        return 0
    target = max(0, target - SIZE_HEADROOM)
    filed = sorted((r for r in env["rows"] if r["status"] == "filed" and not r["next_event"]),
                   key=lambda r: (not r["is_spac"], bool(r["pre_price"] or r["demand"] or r["gmp"] or r["sub"]),
                                  _BUCKET_RANK.get(r["size_bucket"], 0), r["dates"]["filed"] or "0000"))
    listed = sorted((r for r in env["rows"] if r["status"] == "listed"),
                    key=lambda r: (bool(r["listing"] and r["listing"].get("last") is not None),
                                   r["dates"]["list"] or "0000"))
    drop, n_listed = set(), 0
    for stage, cands in (("filed", filed), ("listed", listed)):
        for r in cands:
            if size <= target:
                break
            drop.add(r["id"])
            n_listed += stage == "listed"
            size -= len(json.dumps(r, ensure_ascii=False, separators=(",", ":"), default=str).encode("utf-8")) + 1
    if cut is not None:
        cut["size_listed"] = n_listed
    env["rows"] = [r for r in env["rows"] if r["id"] not in drop]
    return len(drop)


def _sources_out(feeds, rows, pre_ipo) -> list[dict]:
    cites: dict[str, int] = {}
    for r in rows:
        for s in r["sources"]:
            cites[s] = cites.get(s, 0) + 1
    out = []
    rank = {k: i for i, k in enumerate(FOOTER_ORDER)}
    for f in sorted(feeds, key=lambda f: rank.get(f["module"], 99)):      # stable: feeds stay grouped
        n = cites.get(f["id"], 0)
        if f["is_pre"] and not n:
            n = (f["feed_rows"] if f["feed_rows"] is not None else len(pre_ipo)) if f["state"] != "stale" else 0
        if f["state"] in ("stale",) or (f["state"] == "failed" and f["fetched_at"] is None):
            n = 0
        parts = [f["why"], f["terms"], f["run_note"], "rebuilt offline from the raw archive" if f["offline"] else None]
        out.append({"id": f["id"], "name": f["name"], "url": f["url"], "kind": f["kind"], "markets": f["markets"],
                    "fetched_at": f["fetched_at"], "status": f["status"], "rows": n,
                    "note": fetch_ipo._short(" · ".join(p for p in parts if p), 260) or ""})
    return out


def _method(stats, fx: Fx, tv, feeds, cut, trimmed, n_rows, use_tv, carried) -> str:
    bad = [f["id"] for f in feeds if f["status"] != "ok"]
    if not use_tv:
        tvs = (f"TradingView was not called in this build; {carried} listed rows keep the price of the last build "
               "with its own date." if carried else "TradingView was not called in this build, so listed rows "
               "carry no since-listing return.")
    else:
        tvs = (f"TradingView priced {tv['priced']} of {tv['asked']} listed symbols"
               + (f", {carried} more keep the last build's price" if carried else "")
               + (f", {tv['implausible']} rejected as a symbol mismatch" if tv["implausible"] else "")
               + (f", {tv['prelisting']} had only a bar from before the listing" if tv["prelisting"] else "")
               + (f"; {tv['captured']} day-1 closes captured tonight" if tv["captured"] else "")
               + ("; scanner notes: " + "; ".join(sorted(set(tv["notes"]))[:2]) if tv["notes"] else "") + ".")
    ratio = (stats["pace_4w"] / 4.0 / stats["pace_26w_avg"]) if stats["pace_26w_avg"] else None
    win = (f"Window read (descriptive, not a model): {stats['pace_4w']} listings in 4 weeks vs "
           f"{stats['pace_26w_avg']}/week over the {stats['pace_weeks']:g} weeks of listing history on file "
           f"(26 once the ledger fills) = {ratio:.2f}x" if ratio is not None else
           "Window read (descriptive, not a model): no listing history on file yet")
    win += (f"; {stats['debut_above_offer_pct']:g}% of the last {stats['debut_n']} {DEBUT_BASIS} trade above offer"
            if stats["debut_above_offer_pct"] is not None else
            f"; debut read needs {DEBUT_MIN} priced debuts ({stats['debut_n']} on file)")
    win += f" -> {stats['window_word']} (Quiet <0.6x or <40% above offer; Busy >1.4x and >60%)."
    return " ".join(x for x in (
        f"{n_rows} deals from {sum(1 for f in feeds if f['status'] == 'ok')} of {len(feeds)} feeds"
        + (f" (not ok: {', '.join(bad)} — see Sources)" if bad else "") + ".",
        "Calendar and terms from exchanges and regulators (Nasdaq, NYSE, SEC, NSE, HKEXnews, JPX, TWSE/TPEx, KIND); "
        "demand figures from the named trackers (InvestorGain, AAStocks, 38.co.kr, Eastmoney) with source and time; "
        "pre-IPO venues are market-implied forecasts.",
        "One row per deal: sources merged official > exchange calendar > tracker, blanks filled from the lower one.",
        "Deal size = shares x issue price (band midpoint until priced; India at the band top, where issue sizes "
        "are quoted; China's planned raise until the price is set); size buckets micro <$50M, small $50-250M, "
        "mid $250M-1B, large $1-5B, mega >$5B.",
        "Every post-listing price is TradingView: since-listing % = last / issue price - 1; day-1 % only where the "
        "listing-day close was captured (final bar, never a part-day print); market cap is restated at the issue price.",
        tvs, fx.note(), win,
        f"Window numbers leave out {stats['spacs_excluded']} SPACs." if stats["spacs_excluded"] else "",
        f"Kept: listed <= {LISTED_KEEP_DAYS} days, withdrawn <= {WITHDRAWN_KEEP_DAYS} days"
        + (f"; {trimmed - cut.get('size_listed', 0)} oldest undated filings"
           + (f" and the {cut['size_listed']} oldest listings" if cut.get("size_listed") else "")
           + " left out to keep the file small" if trimmed else "") + ".",
        "No fair value, no rating.") if x)


def build(today=None, use_tv=True, scan=None, now=None, sleep=time.sleep, out_path=None, importer=None,
          persist=True) -> dict:
    """Assemble the §5 envelope (not written here). -> {"env","problems","info"}."""
    today = ic.today_str(today)
    out_path = Path(out_path or OUT_PATH)
    now = now or dt.datetime.now(dt.timezone.utc)
    prev = _read_json(out_path)
    prev = prev if (isinstance(prev, dict) and isinstance(prev.get("rows"), list)
                    and "SAMPLE" not in str(prev.get("method", "")).upper()) else {}
    fx_notes: list[str] = []
    # fx_asof is only set when the last build's rates were read live (or carried from a live read):
    # a table rate must never come back dressed up as "carried". --no-tv makes no TradingView call at all.
    fx = Fx(prev.get("fx_per_usd"), prev.get("fx_asof"), today, live=live_fx(scan, fx_notes) if use_tv else None)

    raw, pre_raw, feeds = load_sources(now=now.astimezone(), importer=importer)
    notes: list[str] = []
    rows = [derive_row(coerce_row(r, notes), today, fx) for r in merge_rows(raw)]
    seen, uniq = set(), []
    for r in rows:                          # ids are the client's keys: never two rows with one id
        if r["id"] and r["name"] and r["id"] not in seen:
            seen.add(r["id"])
            uniq.append(r)
    rows = uniq

    day1 = load_day1()
    tv = {"asked": 0, "priced": 0, "flipped": 0, "captured": 0, "implausible": 0, "prelisting": 0, "notes": []}
    if use_tv:
        sleep(TV_GAP_S)
        tv = tv_pass(rows, today, fx, scan=scan, now=now, day1=day1, sleep=sleep)
        tv["notes"] = fx_notes + tv["notes"]
        sleep(TV_GAP_S)
        tv["named_early"] = tv_name_pass(rows, scan=scan, sleep=sleep, notes=tv["notes"])
    carried = carry_from_prev(rows, prev.get("rows"), today)
    apply_day1(rows, day1)
    if persist and tv["captured"]:
        cutoff = (_day(today) - dt.timedelta(days=LISTED_KEEP_DAYS + 80)).isoformat()
        ic.atomic_write_json(ic.IPO_DIR / "day1.json",
                             {k: v for k, v in sorted(day1.items()) if (v.get("date") or today) >= cutoff})

    rows, cut = _retain(rows, today)
    problems, valid = [], []
    for r in rows:                          # a row that breaks the contract is left out, and said so
        p = row_problems(r)
        if p:
            problems.append(f"{r.get('id') or '?'}: " + "; ".join(p))
        else:
            valid.append(_round_row(r))
    rows = valid
    rows.sort(key=lambda r: (MARKET_ORDER.index(r["market"]) if r["market"] in MARKET_ORDER else 99,
                             _STATUS_ORDER.get(r["status"], 99),
                             (r["next_event"] or {}).get("date") or r["dates"]["list"] or "9999", r["name"]))
    listings = update_ledger(rows, today) if persist else None
    stats = compute_stats(rows, today, listings)
    pre_ipo = clean_pre_ipo(pre_raw)
    env = {"as_of": today, "built_at": ic._now_iso(), "method": "", "sources": [], "fx_per_usd": {},
           "fx_asof": None, "stats": stats, "rows": rows, "pre_ipo": pre_ipo}
    env["fx_per_usd"] = fx.table({r["currency"] for r in rows if r["currency"]})
    env["fx_asof"] = fx.asof(today)
    env["sources"] = _sources_out(feeds, rows, pre_ipo)
    env["method"] = _method(stats, fx, tv, env["sources"], cut, 0, len(rows), use_tv, carried)
    trimmed = _fit_size(env, cut=cut)
    if trimmed:
        env["stats"] = stats = compute_stats(env["rows"], today, listings)
        env["sources"] = _sources_out(feeds, env["rows"], pre_ipo)
        env["method"] = _method(stats, fx, tv, env["sources"], cut, trimmed, len(env["rows"]), use_tv, carried)
    return {"env": env, "problems": problems + validate_envelope(env),
            "info": {"tv": tv, "cut": cut, "trimmed": trimmed, "carried": carried, "notes": notes,
                     "dropped_invalid": len(problems), "bytes": _size(env), "merged_from": len(raw)}}


def write_output(env, out_path=None, min_rows=MIN_ROWS) -> tuple[bool, str]:
    """Atomic write, unless the build has fewer than `min_rows` rows — then the old file stays."""
    out_path = Path(out_path or OUT_PATH)
    n = len(env.get("rows") or [])
    if n < min_rows:
        return False, (f"refusing to write {out_path.name}: only {n} rows (< {min_rows}) — "
                       + ("the previous file is kept" if out_path.exists() else "no file written"))
    ic.atomic_write_json(out_path, env)
    return True, f"wrote {out_path} ({out_path.stat().st_size / 1000:.0f} kB, {n} rows)"


def print_check(env, problems, info, out=print):
    rows = env["rows"]
    statuses = [s for s in _STATUS_ORDER if any(r["status"] == s for r in rows)]
    markets = list(env["stats"]["counts_by_market"])
    out(f"ipo check — as_of {env['as_of']} · {len(rows)} rows · {len(markets)} markets · "
        f"{len(env['pre_ipo'])} pre-IPO names · {info['bytes'] / 1000:.0f} kB (target <= {SIZE_TARGET // 1000})")
    out("  " + f"{'market':<15}" + "".join(f"{s[:9]:>10}" for s in statuses) + f"{'total':>8}")
    for m in markets:
        out("  " + f"{m:<15}" + "".join(
            f"{sum(1 for r in rows if r['market'] == m and r['status'] == s):>10}" for s in statuses)
            + f"{sum(1 for r in rows if r['market'] == m):>8}")
    out("  " + f"{'all':<15}" + "".join(f"{sum(1 for r in rows if r['status'] == s):>10}" for s in statuses)
        + f"{len(rows):>8}")
    for s in env["sources"]:
        out(f"  source {s['id']:<13} {s['status']:<6} {s['rows']:>4} rows  {s['kind']:<17} "
            f"{(s['fetched_at'] or 'never')[:16]}  {s['note'][:90] if s['status'] != 'ok' else ''}")
    st, tv = env["stats"], info["tv"]
    out(f"  stats: window {st['window_word']} · week {st['week_count']} (${st['week_size_usd'] / 1e6:,.0f}M) · open "
        f"${st['open_size_usd'] / 1e6:,.0f}M · pace {st['pace_4w']}/4w vs {st['pace_26w_avg']}/wk over "
        f"{st['pace_weeks']:g} wk · debuts above offer {st['debut_above_offer_pct']} (n={st['debut_n']}) · "
        f"GMP breadth {st['gmp_breadth_pct']} (n={st['gmp_n']})")
    out(f"  tv: asked {tv['asked']} · priced {tv['priced']} · carried {info['carried']} · flipped {tv['flipped']} · "
        f"day-1 captured {tv['captured']} · implausible {tv['implausible']} · pre-listing bar {tv['prelisting']}"
        + (f" · notes {tv['notes'][:2]}" if tv["notes"] else ""))
    deals = [r for r in rows if not r["is_spac"]]
    other = [(m, sum(1 for r in deals if r["market"] == m and r["sector"] == "Other"),
              sum(1 for r in deals if r["market"] == m)) for m in markets]
    out(f"  names: {sum(1 for r in rows if r.get('name_en'))} rows carry an English name "
        f"({tv.get('named', 0)} listed + {tv.get('named_early', 0)} not yet listed from TradingView tonight) · sector Other "
        f"{sum(a for _, a, _ in other)} of {len(deals)} non-SPAC rows"
        + (" (" + ", ".join(f"{m} {a}/{n}" for m, a, n in other if a) + ")" if any(a for _, a, _ in other) else ""))
    out(f"  kept out: {info['cut']['listed_old']} listed >{LISTED_KEEP_DAYS} d, {info['cut']['withdrawn_old']} "
        f"withdrawn >{WITHDRAWN_KEEP_DAYS} d, {info['trimmed']} rows for size "
        f"({info['trimmed'] - info['cut'].get('size_listed', 0)} undated filings, {info['cut'].get('size_listed', 0)} "
        f"old listings), {info['dropped_invalid']} invalid")
    if problems:
        out(f"  CONTRACT PROBLEMS ({len(problems)}):")
        for p in problems[:25]:
            out(f"    - {p}")
    else:
        out("  contract: every row has every §5 key with the right type")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build web/data/ipo.json from data/ipo/*.json snapshots.")
    ap.add_argument("--check", action="store_true", help="validate against the §5 contract and print counts")
    ap.add_argument("--no-tv", action="store_true", help="no TradingView call (prices/FX carried or blank)")
    ap.add_argument("--dry-run", action="store_true", help="build and check; write nothing")
    ap.add_argument("--today", help="YYYY-MM-DD (default: today)")
    ap.add_argument("--out", help=f"output path (default {OUT_PATH})")
    a = ap.parse_args(argv)
    res = build(today=a.today, use_tv=not a.no_tv, out_path=a.out, persist=not a.dry_run)
    env, problems, info = res["env"], res["problems"], res["info"]
    if a.check:
        print_check(env, problems, info)
    elif problems:
        print(f"ipo build: {len(problems)} contract problems (rows dropped); first: {problems[0]}", file=sys.stderr)
    if a.dry_run:
        print(f"ipo build: dry run — {len(env['rows'])} rows, nothing written")
        return 1 if (a.check and problems) else 0
    ok, msg = write_output(env, a.out)
    print("ipo build: " + msg)
    if not ok:
        return 2
    return 1 if (a.check and problems) else 0


if __name__ == "__main__":
    sys.exit(main())
