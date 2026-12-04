"""IPO monitor — United States source: Nasdaq IPO calendar + NYSE IPO Center + SEC EDGAR daily index.

Spec: state/briefs/ipo-monitor.md §3 (United States v1), §5 ROW, §7 source-module contract.
Research: state/research/ipo/us_trackers.md §0-1, sec_edgar_us_pipeline.md §0-4,
probe_public_feeds.md §1 and §3, probe_nyse_addendum.md.

What one fetch() does (≤ 2 + 1 + idx_days + max_overview + max_submissions requests; archived copies
under data/ipo/raw/{nasdaq,nyse,sec}/ are reused across days so a steady-state night is ~6-10 calls):
  (a) Nasdaq `api/ipo/calendar?date=YYYY-MM` for the current and the previous month → the four tables
      priced / upcoming / filed / withdrawn become ROW dicts (status listed|closed / approved / filed /
      withdrawn); rows are deduped on dealID → ticker → normalised name, the most advanced status wins
      and the other row's non-null fields are kept (a September `filed` row donates `dates.filed` to
      October's `priced` row) — except a withdrawal followed by a fresh filing under a new dealID, where
      the live deal stands.  An upcoming deal's size is shares × band midpoint (spec §4; the feed's dollar
      value is band top × shares incl. over-allotment).  `api/ipo/overview?dealId=` for at most
      `max_overview` deals (fresh pricings, then upcoming, then older pricings) → dates.lockup, SEC CIK
      (→ urls.official EDGAR company page), description keywords → sector, issue price × shares
      outstanding → mcap_usd.
  (b) NYSE `api/ipo-center/calendar` (S&P Global-sourced, covers Nasdaq deals too) merged by symbol,
      else by normalised name: industry bucket → sector (preferred over name keywords), the filed price
      range (Nasdaq overwrites it with the final price once priced), proceeds, bookrunner codes →
      lead_managers, Priced-vs-range → range_pos, "w/k of 10/19/2026" → date_precision week, "TBA" →
      tbd, withdrawn/postponed flags.  NYSE-only deals become rows of their own.
  (c) SEC daily form index `form.YYYYMMDD.idx` for the last `idx_days` business days (yesterday back;
      403/404 = holiday or not yet published → skipped, counted): 424B4 confirms pricing of a matching
      row (CIK, else normalised name), RW withdraws it, S-1/F-1 (+/A) add `filed` rows that no calendar
      has — only when `data.sec.gov/submissions/CIK##########.json` (≤ max_submissions new CIKs per run,
      archived copies free) shows the issuer is not already listed; the same JSON gives SIC → sector,
      SIC 6770 → is_spac and the first public S-1/F-1 date (an amendment's own date is not `filed`).
      A row only EDGAR knows is never marked `listed` by a 424B4 (no calendar says it lists) → `closed`.

Date semantics (verified 2026-10-13 on TRXB/RTSN): Nasdaq `pricedDate` is the FIRST TRADE date (it equals
the 424B4 filing date); NYSE `price_dt` is the pricing evening, one day earlier.  So dates.list ←
Nasdaq pricedDate (when < today), dates.priced ← NYSE price_dt when present, else Nasdaq pricedDate.
A priced row stays `closed` while pricedDate == today; build_ipo flips it to `listed` when TradingView
returns a close.  An `upcoming` row whose expected price date is more than one day past (the nightly
run's date is Singapore's, a day ahead of New York) is a slipped deal: the stale day is dropped (date_precision tbd, status_native says so) instead of letting the dates ladder mark it
allotted.

Honesty: no price from any page lands in a post-listing field (`listing` stays None — TradingView only);
no fair-value / rating fields.  Nasdaq and NYSE have no public API licence → low volume, cached per day,
attribution in SUB_SOURCES; SEC traffic uses UA_SEC (fair-access rules).

Pure parsers (no I/O; tests feed the fixtures under tests/fixtures/ipo/us_*):
  parse_nasdaq_calendar(payload, today) → rows      parse_nasdaq_overview(payload) → dict
  parse_nyse_calendar(payload) → records            nyse_to_row(rec, today) → row
  parse_form_idx(text) → filings                    parse_submissions(payload) → dict
  dedupe(rows) → rows                               merge_nyse(rows, recs, today) → rows
  apply_sec_filings(rows, filings, today, submissions_lookup) → rows      attach_ciks(rows, filings) → n
  apply_overview(row, ov, today)                    norm_name(s), expected_date(s)
  finalize(rows, today) → rows (prune 120 d / 60 d, board, SPAC → Financials, private keys stripped)
Rows carry private working keys (_deal_id, _cik, _sector_src, _withdrawn) until finalize(); fetch() ends
with it.  SOURCE is the primary feed (id "nasdaq" → snapshot data/ipo/nasdaq.json); SUB_SOURCES lists all
three feeds and source_status() gives their health after a fetch.  board is 'main' for a known US venue
(the spec enum has no Nasdaq tier).
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import unicodedata
from pathlib import Path

import ipo_common as ic

# --------------------------------------------------------------------------- source identity
# The three feeds of this module; row["sources"] carries these ids (spec §5 example ["nasdaq","nyse","sec"]).
# SOURCE (the module contract's one dict) is the primary feed, so the snapshot is data/ipo/nasdaq.json;
# build_ipo can list SUB_SOURCES (alias SOURCES) in the footer with source_status() for per-feed health.
SUB_SOURCES = [
    {"id": "nasdaq", "name": "Nasdaq IPO calendar", "url": "https://www.nasdaq.com/market-activity/ipos",
     "kind": "exchange_calendar", "markets": ["United States"],
     "note": "EDGAR Online-sourced, not official; no public API licence — 2 calendar calls/night, attribution"},
    {"id": "nyse", "name": "NYSE IPO Center", "url": "https://www.nyse.com/ipo-center/filings",
     "kind": "exchange_calendar", "markets": ["United States"],
     "note": "S&P Global-sourced; covers NYSE and Nasdaq deals; 1 call/night"},
    {"id": "sec", "name": "SEC EDGAR daily form index", "url": "https://www.sec.gov/Archives/edgar/daily-index/",
     "kind": "official", "markets": ["United States"],
     "note": "fair-access rules: declared UA, ≤10 req/s; 403 = holiday/not yet published"},
]
SOURCE = SUB_SOURCES[0]
SOURCES = SUB_SOURCES

MARKET, CC, CCY = "United States", "US", "USD"

NASDAQ_CAL_URL = "https://api.nasdaq.com/api/ipo/calendar"
NASDAQ_OVERVIEW_URL = "https://api.nasdaq.com/api/ipo/overview"
NASDAQ_DEAL_PAGE = "https://www.nasdaq.com/market-activity/ipos/overview?dealId={deal_id}"
NYSE_CAL_URL = "https://www.nyse.com/api/ipo-center/calendar"
SEC_IDX_URL = "https://www.sec.gov/Archives/edgar/daily-index/{yyyy}/QTR{q}/form.{ymd}.idx"
SEC_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik10}.json"
SEC_FILING_INDEX = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/{acc}-index.htm"
SEC_COMPANY_PAGE = "https://www.sec.gov/edgar/browse/?CIK={cik}"

NASDAQ_HEADERS = {"Accept": "application/json, text/plain, */*", "User-Agent": ic.UA_BROWSER,
                  "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/market-activity/ipos"}
NYSE_HEADERS = {"Accept": "application/json", "User-Agent": ic.UA_BROWSER,
                "Referer": "https://www.nyse.com/ipo-center/filings"}
SEC_HEADERS = {"User-Agent": ic.UA_SEC, "Accept": "*/*", "Accept-Encoding": "gzip, deflate"}

# per-run caps (the task's numbers); fetch() takes them as arguments so a dev run can go lower
MAX_OVERVIEW = 12        # /api/ipo/overview calls for upcoming + priced deals
MAX_SUBMISSIONS = 10     # data.sec.gov submissions JSON for CIKs not archived yet
IDX_DAYS = 5             # SEC daily indexes (business days, yesterday back)
CAL_TTL_H = 6            # a second run the same day within 6 h reuses the raw copy
IDX_READY_UTC_H = 3.5    # EDGAR writes day D's index at about 22:00 US Eastern = 02:00 / 03:00 UTC on D+1
IDX_GIVE_UP_DAYS = 2     # refused on this many different days after it was due: a federal holiday, stop asking
DESC_LEAD_CHARS = 400    # overview description: the opening lines that say what the company does
SLIP_GRACE_DAYS = 1      # an expected date this many days past still stands (run date is SGT, deal is ET)
RECENT_DAYS = 120        # spec §5: listed rows from the last 120 days, withdrawn from the last 60
WITHDRAWN_DAYS = 60

SEC_FORMS_PRICED = ("424B4",)
SEC_FORMS_FILED = ("S-1", "S-1/A", "F-1", "F-1/A")
SEC_FORMS_WITHDRAWN = ("RW",)
SEC_FORMS = SEC_FORMS_PRICED + SEC_FORMS_FILED + SEC_FORMS_WITHDRAWN

PRIVATE_KEYS = ("_deal_id", "_cik", "_sector_src", "_withdrawn")

# S&P parent codes seen in NYSE `bookrunners_parentCode`; unknown codes pass through unchanged
BOOKRUNNER_CODES = {
    "JPM": "J.P. Morgan", "GS": "Goldman Sachs", "MS": "Morgan Stanley", "BOFA": "BofA Securities",
    "CITI": "Citigroup", "JEFF": "Jefferies", "EVERCORE": "Evercore ISI", "CFCO": "Cantor Fitzgerald",
    "STFL": "Stifel", "WEDBUSH": "Wedbush", "BARC": "Barclays", "UBS": "UBS", "DB": "Deutsche Bank",
    "RBC": "RBC Capital Markets", "WFC": "Wells Fargo Securities", "PIPR": "Piper Sandler",
    "GUGG": "Guggenheim", "TD": "TD Cowen", "RJ": "Raymond James", "NEEDHAM": "Needham",
    "OPCO": "Oppenheimer", "ROTH": "Roth Capital", "MAXIM": "Maxim Group", "AEGIS": "Aegis Capital",
    "THINK": "ThinkEquity", "BRILEY": "B. Riley", "LEER": "Leerink Partners", "WB": "William Blair",
    # spellings seen in the live feed 2026-10-12
    "JEFFER": "Jefferies", "BAML": "BofA Securities", "GUGGEN": "Guggenheim", "OPPEN": "Oppenheimer",
    "EDDIDSECUS": "Eddid Securities USA", "USTIGERSEC": "US Tiger Securities",
    "WALBETHCAP": "WallachBeth Capital",
}

_STATUS_ORDER = {"filed": 0, "approved": 1, "open": 2, "closed": 3, "allotted": 4, "listed": 5,
                 "postponed": 6, "withdrawn": 7}

# last run's bookkeeping (fetch_ipo may print it); reset by fetch()
LAST_RUN: dict = {}


def _new_run() -> dict:
    return {"nasdaq": {"status": "pending", "rows": 0, "note": ""},
            "nyse": {"status": "pending", "rows": 0, "note": ""},
            "sec": {"status": "pending", "rows": 0, "note": ""},
            "skipped": 0, "skipped_examples": [], "overview_calls": 0, "submission_calls": 0,
            "idx_days_ok": [], "idx_days_missing": [], "requests": 0}


def _skip(run, what, exc=None):
    run["skipped"] += 1
    if len(run["skipped_examples"]) < 8:
        run["skipped_examples"].append(f"{what}: {type(exc).__name__}: {exc}" if exc else str(what))


# --------------------------------------------------------------------------- small helpers
_SUFFIX_RE = re.compile(r"\b(?:inc|incorporated|corp|corporation|co|company|ltd|limited|llc|plc|the|"
                        r"n ?v|s ?a|ag|lp)\b")


_STATE_TAG_RE = re.compile(r"\s*[/\\]\s*[A-Za-z]{2,4}\s*[/\\]?\s*$")     # EDGAR conformed name: "… INC /DE/"


def clean_name(s) -> str:
    """Display name without EDGAR's trailing state / country tag ('Serve Robotics Inc. /DE/' ->
    'Serve Robotics Inc.'; 'ACME CORP /NEW/' -> 'ACME CORP'); whitespace collapsed."""
    t = " ".join(str(s or "").split())
    return _STATE_TAG_RE.sub("", t).strip() or t


def norm_name(s) -> str:
    """'CITY THERAPEUTICS, INC.' == 'City Therapeutics, Inc' == 'city therapeutics'; EDGAR's state tag
    is dropped first ('CITY THERAPEUTICS INC /DE/' is the same issuer, not 'city therapeutics de')."""
    if not s:
        return ""
    t = unicodedata.normalize("NFKD", clean_name(s)).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"&", " and ", t)
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    t = _SUFFIX_RE.sub(" ", t)
    return " ".join(t.split())


def _slug(name) -> str:
    return re.sub(r"\s+", "_", norm_name(name))[:32] or "unnamed"


def _row_id(ticker, name) -> str:
    return f"us:{ticker}" if ticker else f"us:_{_slug(name)}"


def _ticker(s) -> str | None:
    t = (str(s) if s is not None else "").strip().upper()
    return t if re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,9}", t) else None


def _int(v) -> int | None:
    n = ic.num(v)
    return int(round(n)) if n is not None and n > 0 else None


def _pos(v) -> float | None:
    n = ic.money(v) if isinstance(v, str) else ic.num(v)
    return float(n) if n is not None and n > 0 else None


def _cik10(cik) -> str | None:
    try:
        n = int(str(cik).strip())
    except (TypeError, ValueError):
        return None
    return f"{n:010d}" if n > 0 else None


def _board(exchange) -> str | None:
    """Spec §5 board enum has no Nasdaq tier (Global Select / Global / Capital): a recognised US venue is
    'main', an unknown one None."""
    return "main" if exchange in ("NASDAQ", "NYSE", "AMEX") else None


_SPAC_RE = re.compile(r"(?i)\bacquisitions?\s+(?:[ivx]+\s+)?(?:corp|co\b|company|group|holdings?|ltd|limited|"
                      r"plc|inc|partners)|blank[- ]check|special purpose acquisition")
_SPAC_PREFIX_RE = re.compile(r"\bSPAC(?=[A-Z][a-z])")      # 'SPACCircle', never 'SPACE' / 'SpaceX'


def _spac_name(name) -> bool:
    """ipo_common.is_spac_name plus the spellings it misses in the live calendar ('Acquisition Group Inc.',
    'Acquisitions Corp', 'Acquisition II Corp.', 'SPACCircle')."""
    return bool(name) and (ic.is_spac_name(name) or bool(_SPAC_RE.search(str(name)))
                           or bool(_SPAC_PREFIX_RE.search(str(name))))


def _band_deal(shares, lo, hi) -> float | None:
    """Spec §4 deal size before pricing = shares offered × band midpoint (the calendars quote the band top
    × shares incl. over-allotment, which overstates the base deal by ~20%)."""
    if shares and lo and hi:
        return round(shares * (lo + hi) / 2.0, 2)
    return None


def _months(today) -> list[str]:
    """['2026-10', '2026-09'] for 2026-10-13 — current month first."""
    d = dt.date.fromisoformat(ic.today_str(today))
    first = d.replace(day=1)
    prev = (first - dt.timedelta(days=1)).replace(day=1)
    return [first.strftime("%Y-%m"), prev.strftime("%Y-%m")]


def _business_days(today, n) -> list[str]:
    """The n weekdays before today (yesterday back), as YYYYMMDD. Holidays are skipped by the 403."""
    d = dt.date.fromisoformat(ic.today_str(today))
    out = []
    while len(out) < n:
        d -= dt.timedelta(days=1)
        if d.weekday() < 5:
            out.append(d.strftime("%Y%m%d"))
    return out


def _days_between(a, b) -> int | None:
    try:
        return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days
    except (TypeError, ValueError):
        return None


def expected_date(s):
    """NYSE/Nasdaq expected-date text -> (YYYY-MM-DD | None, precision).

    '10/14/2026' -> day; 'w/k of 10/19/2026' / 'Week of Oct 19, 2026' -> week; 'TBA' / '' -> tbd."""
    if s is None:
        return None, "tbd"
    t = str(s).strip()
    if not t or t.lower() in ("tba", "tbd", "n/a", "na", "-", "--", "—"):
        return None, "tbd"
    d = ic.date(t)
    if not d:
        return None, "tbd"
    if re.search(r"(?i)\bw(?:/|ee)?k\b|week of|w/o", t):
        return d, "week"
    return d, "day"


def _sec_filing_url(path) -> str | None:
    """'edgar/data/2002988/0001213900-26-108587.txt' -> the filing's -index.htm page."""
    m = re.search(r"edgar/data/(\d+)/(\d{10}-\d{2}-\d{6})", str(path or ""))
    if not m:
        return None
    cik, acc = m.group(1), m.group(2)
    return SEC_FILING_INDEX.format(cik=cik, acc_nodash=acc.replace("-", ""), acc=acc)


def _rank(status) -> int:
    return _STATUS_ORDER.get(status or "", -1)


def _set_official(row, url, demote_to_tracker=True):
    """Put url in urls.official; the previous official link (an exchange page) moves to urls.tracker."""
    if not url or row["urls"].get("official") == url:
        return
    old = row["urls"].get("official")
    row["urls"]["official"] = url
    if demote_to_tracker and old and not row["urls"].get("tracker"):
        row["urls"]["tracker"] = old


def _add_source(row, src_id):
    if src_id not in row["sources"]:
        row["sources"].append(src_id)


def strip_private(rows) -> list[dict]:
    for r in rows:
        for k in PRIVATE_KEYS:
            r.pop(k, None)
    return rows


# --------------------------------------------------------------------------- (a) Nasdaq calendar
def _nasdaq_tables(payload) -> dict:
    """{'priced': [rows], 'upcoming': [...], 'filed': [...], 'withdrawn': [...]} from the API envelope."""
    if isinstance(payload, (str, bytes)):
        payload = json.loads(payload)
    data = (payload or {}).get("data") or {}
    out = {}
    for key in ("priced", "upcoming", "filed", "withdrawn"):
        blk = data.get(key) or {}
        if key == "upcoming":
            blk = blk.get("upcomingTable") or {}
        rows = blk.get("rows") if isinstance(blk, dict) else None
        out[key] = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    return out


def nasdaq_status(table, priced_date, today) -> tuple[str, str]:
    """Nasdaq table + pricedDate -> (canonical status, native word)."""
    if table == "priced":
        if priced_date and priced_date < today:
            return "listed", "Priced"
        return "closed", "Priced"
    if table == "upcoming":
        return "approved", "Upcoming"
    if table == "withdrawn":
        return "withdrawn", "Withdrawn"
    return "filed", "Filed"


def _nasdaq_row(r: dict, table: str, today: str) -> dict:
    name = " ".join(str(r.get("companyName") or "").split())
    if not name:
        raise ValueError("companyName missing")
    ticker = _ticker(r.get("proposedTickerSymbol"))
    exch_raw = r.get("proposedExchange")
    exch = ic.norm_exchange(exch_raw)
    lo, hi = ic.rng(r.get("proposedSharePrice"))
    dates: dict = {}
    price_lo = price_hi = issue = None
    precision = "tbd"
    priced_date = ic.date(r.get("pricedDate")) if table == "priced" else None
    status, native = nasdaq_status(table, priced_date, today)
    if table == "priced":
        issue = lo if (lo is not None and lo == hi) else None
        if lo is not None and hi is not None and lo != hi:
            price_lo, price_hi = lo, hi
        dates["priced"] = priced_date
        if status == "listed":
            dates["list"] = priced_date
        precision = "day" if priced_date else "tbd"
        native = r.get("dealStatus") or native
    elif table == "upcoming":
        price_lo, price_hi = lo, hi
        exp = ic.date(r.get("expectedPriceDate"))
        if exp and (_days_between(exp, today) or 0) > SLIP_GRACE_DAYS:   # slipped: never fake a passed estimate
            native = f"Upcoming (expected {exp} passed)"
            precision = "tbd"
        else:
            dates["priced"] = exp
            precision = "day" if exp else "tbd"
    elif table == "filed":
        dates["filed"] = ic.date(r.get("filedDate"))
    elif table == "withdrawn":
        dates["filed"] = ic.date(r.get("filedDate"))
        wd = ic.date(r.get("withdrawDate"))
        native = f"Withdrawn {wd}" if wd else "Withdrawn"
        price_lo, price_hi = lo, hi
    shares = _int(r.get("sharesOffered"))
    deal = _pos(r.get("dollarValueOfSharesOffered"))
    if table == "upcoming":
        deal = _band_deal(shares, price_lo, price_hi) or deal
    deal_id = str(r.get("dealID") or "").strip() or None
    row = ic.new_row(
        id=_row_id(ticker, name), name=name, ticker=ticker,
        tv_symbol=ic.tv_symbol(exch, ticker) if (exch and ticker) else None,
        market=MARKET, cc=CC, exchange=exch, board=_board(exch),
        sector=ic.gics(text=name), status=status, status_native=native, date_precision=precision,
        dates=dates, currency=CCY, price_lo=price_lo, price_hi=price_hi, issue_price=issue,
        shares_offered=shares, deal_size_lc=deal, deal_size_usd=deal,
        size_bucket=ic.size_bucket(deal), is_spac=_spac_name(name), is_reit=ic.is_reit_name(name),
        urls={"official": NASDAQ_DEAL_PAGE.format(deal_id=deal_id) if deal_id else None},
        sources=["nasdaq"],
    )
    row["_deal_id"] = deal_id
    row["_cik"] = None
    row["_sector_src"] = "text" if row["sector"] != "Other" else None
    row["_withdrawn"] = wd if table == "withdrawn" else None
    return row


def parse_nasdaq_calendar(payload, today, run=None) -> list[dict]:
    """One month's calendar JSON -> ROW dicts (undeduped; malformed rows skipped and counted)."""
    today = ic.today_str(today)
    run = run if run is not None else _new_run()
    out = []
    try:
        tables = _nasdaq_tables(payload)
    except (ValueError, TypeError, AttributeError) as e:
        _skip(run, "nasdaq calendar envelope", e)
        return out
    for table, rows in tables.items():
        for r in rows:
            try:
                out.append(_nasdaq_row(r, table, today))
            except (ValueError, TypeError, KeyError, AttributeError) as e:
                _skip(run, f"nasdaq {table} row {str(r)[:60]}", e)
    return out


def _ov_value(po: dict, key):
    v = po.get(key)
    if isinstance(v, dict):
        v = v.get("value")
    if v is None:
        return None
    s = str(v).strip()
    return None if s in ("", "--", "-", "N/A", "n/a") else v


def parse_nasdaq_overview(payload) -> dict:
    """/api/ipo/overview JSON -> flat dict (deal_id, symbol, cik, lockup, lockup_days, shares_outstanding,
    shares_offered, shares_over_allotment, exchange, price, status_native, description)."""
    if isinstance(payload, (str, bytes)):
        payload = json.loads(payload)
    data = (payload or {}).get("data") or {}
    po = data.get("poOverview") or {}
    ci = data.get("companyInformation") or {}
    if not isinstance(po, dict) or not po:
        raise ValueError("poOverview missing")
    desc = ci.get("companyDescription") if isinstance(ci, dict) else None
    return {
        "deal_id": _ov_value(po, "DealId"),
        "symbol": _ticker(_ov_value(po, "Symbol")),
        "cik": _cik10(_ov_value(po, "SECCIK")),
        "lockup": ic.date(_ov_value(po, "LockupPeriodExpirationDate")),
        "lockup_days": _int(_ov_value(po, "LockupPeriodNumberofDays")),
        "shares_outstanding": _int(_ov_value(po, "SharesOutstanding")),
        "shares_offered": _int(_ov_value(po, "SharesOffered")),
        "shares_over_allotment": _int(_ov_value(po, "SharesOverAllotment")),
        "exchange": ic.norm_exchange(_ov_value(po, "Exchange")),
        "price": ic.rng(_ov_value(po, "ProposedSharePrice")),
        "status_native": _ov_value(po, "DealStatus"),
        "description": " ".join(str(desc).split()) if desc else None,
    }


def apply_overview(row: dict, ov: dict, today) -> dict:
    """Fill a Nasdaq row from its overview: lockup, CIK (EDGAR link), mcap, sector by description."""
    today = ic.today_str(today)
    d = row["dates"]
    if ov.get("lockup"):
        d["lockup"] = ov["lockup"]
    elif ov.get("lockup_days") and d.get("list"):
        try:
            d["lockup"] = (dt.date.fromisoformat(d["list"]) + dt.timedelta(days=ov["lockup_days"])).isoformat()
        except ValueError:
            pass
    if ov.get("cik"):
        row["_cik"] = ov["cik"]
        if not row["urls"].get("official") or "nasdaq.com" in (row["urls"].get("official") or ""):
            _set_official(row, SEC_COMPANY_PAGE.format(cik=int(ov["cik"])))
    if row.get("shares_offered") is None and ov.get("shares_offered"):
        row["shares_offered"] = ov["shares_offered"]
    if row.get("exchange") is None and ov.get("exchange"):
        row["exchange"] = ov["exchange"]
        row["tv_symbol"] = row["tv_symbol"] or ic.tv_symbol(ov["exchange"], row.get("ticker"))
    if row.get("issue_price") and ov.get("shares_outstanding") and row.get("mcap_usd") is None:
        row["mcap_usd"] = round(row["issue_price"] * ov["shares_outstanding"], 2)
    if ov.get("description"):
        # Only when the name said nothing, and only from the opening lines: the full text runs to
        # thousands of characters (risk factors, leases, "real estate", "health care" benefits) and
        # matches nearly every keyword list — on the first live pull it filed a biopharma, an insurer
        # and an AI company under Real Estate and three SPACs under Health Care / Energy.
        if row.get("_sector_src") in (None, "text") and row.get("sector") in (None, "Other"):
            sec = ic.gics(text=ov["description"][:DESC_LEAD_CHARS])
            if sec != "Other":
                row["sector"], row["_sector_src"] = sec, "text"
        if not row.get("is_spac") and re.search(r"(?i)blank check company|special purpose acquisition",
                                                 ov["description"]):
            row["is_spac"] = True
    if row.get("sector") == "Other" and row.get("is_spac"):
        row["sector"], row["_sector_src"] = "Financials", "text"
    row["updated"] = ic._now_iso()
    return row


# --------------------------------------------------------------------------- dedupe (inside the module)
def _merge(base: dict, other: dict) -> dict:
    """Union of two rows for the same deal: base keeps its scalars, other fills the gaps."""
    for k, v in other.items():
        if k in ("dates", "urls"):
            for dk, dv in v.items():
                if base[k].get(dk) is None and dv is not None:
                    base[k][dk] = dv
        elif k in ("sources", "lead_managers"):
            for x in v:
                if x not in base[k]:
                    base[k].append(x)
        elif k in ("is_spac", "is_reit", "shares_incl_shoe"):
            base[k] = bool(base.get(k)) or bool(v)
        elif k == "sector":
            if base.get(k) in (None, "Other") and v not in (None, "Other"):
                base[k], base["_sector_src"] = v, other.get("_sector_src")
        elif k in ("_sector_src", "updated", "id", "status", "status_native", "date_precision"):
            continue
        elif base.get(k) is None and v is not None:
            base[k] = v
    if base.get("ticker") and base["id"].startswith("us:_"):
        base["id"] = _row_id(base["ticker"], base["name"])
    base["updated"] = ic._now_iso()
    return base


def _pick_base(a: dict, b: dict) -> tuple[dict, dict]:
    """The more advanced status is the base (terminal withdrawn/postponed always win)."""
    return (a, b) if _rank(a.get("status")) >= _rank(b.get("status")) else (b, a)


def _refiled(a: dict, b: dict) -> dict | None:
    """Two rows for one issuer under DIFFERENT dealIDs, one withdrawn: when the live deal was filed on or
    after the withdrawal date the issuer re-filed, so the live row stands (returned); else None."""
    if not (a.get("_deal_id") and b.get("_deal_id")) or a["_deal_id"] == b["_deal_id"]:
        return None
    wd, live = (a, b) if a.get("status") == "withdrawn" else (b, a)
    if wd.get("status") != "withdrawn" or live.get("status") in ("withdrawn", None):
        return None
    w_day = wd.get("_withdrawn")
    l_day = live["dates"].get("filed") or live["dates"].get("priced")
    return live if (w_day and l_day and l_day >= w_day) else None


def dedupe(rows) -> list[dict]:
    """Collapse rows for the same deal: dealID, then ticker, then normalised name.  The most advanced
    status wins, except a withdrawal followed by a fresh filing (see _refiled)."""
    out: list[dict] = []
    by_deal: dict[str, dict] = {}
    by_ticker: dict[str, dict] = {}
    by_name: dict[str, dict] = {}

    def _index(r):
        if r.get("_deal_id"):
            by_deal[r["_deal_id"]] = r
        if r.get("ticker"):
            by_ticker[r["ticker"]] = r
        n = norm_name(r.get("name"))
        if n:
            by_name[n] = r

    def _repoint(old, new):                       # no index entry may keep pointing at a replaced row
        for idx in (by_deal, by_ticker, by_name):
            for k, v in idx.items():
                if v is old:
                    idx[k] = new

    for r in rows:
        hit = None
        if r.get("_deal_id") and r["_deal_id"] in by_deal:
            hit = by_deal[r["_deal_id"]]
        elif r.get("ticker") and r["ticker"] in by_ticker:
            hit = by_ticker[r["ticker"]]
        else:
            hit = by_name.get(norm_name(r.get("name")))
        if hit is None:
            out.append(r)
            _index(r)
            continue
        live = _refiled(hit, r)
        if live is not None:                      # keep the re-filed deal's own terms, drop the dead one's
            dead = r if live is hit else hit
            if live is not hit:
                out[out.index(hit)] = live
                _repoint(hit, live)
            _index(live)
            by_deal[dead["_deal_id"]] = live      # the dead deal's other-month rows fold into the live row
            if dead.get("ticker"):
                by_ticker[dead["ticker"]] = live
            continue
        base, other = _pick_base(hit, r)
        merged = _merge(base, other)
        if base is not hit:                       # the new row became the base: swap it in
            out[out.index(hit)] = merged
            _repoint(hit, merged)
        _index(merged)
        if other.get("_deal_id"):
            by_deal[other["_deal_id"]] = merged
    return out


# --------------------------------------------------------------------------- (b) NYSE IPO Center
def nyse_status(desc, flg, withdrawn_txt=None, withdrawn_dt=None) -> tuple[str | None, str | None]:
    """NYSE deal_status_desc/flg (+ withdrawn/postponed text) -> (canonical, native). Priced is returned
    as 'priced' for the caller to resolve against the date (listed vs closed)."""
    txt = " ".join(str(x) for x in (desc, withdrawn_txt) if x).strip()
    low = txt.lower()
    if "withdraw" in low or (flg or "").upper() in ("W", "WD"):
        return "withdrawn", txt or "Withdrawn"
    if "postpone" in low or (flg or "").upper() in ("PP", "PO"):
        return "postponed", txt or "Postponed"
    if withdrawn_dt and not low:
        return "withdrawn", "Withdrawn"
    f = (flg or "").upper()
    if "priced" in low or f == "P":
        return "priced", desc or "Priced"
    if "expected" in low or f == "E":
        return "approved", desc or "Expected"
    if "filed" in low or f == "F":
        return "filed", desc or "Filed"
    return None, desc or None


def parse_nyse_calendar(payload, run=None) -> list[dict]:
    """NYSE calendar JSON -> normalised records (not ROWs yet); malformed entries skipped and counted."""
    run = run if run is not None else _new_run()
    if isinstance(payload, (str, bytes)):
        payload = json.loads(payload)
    items = (payload or {}).get("calendarList")
    if not isinstance(items, list):
        _skip(run, "nyse calendarList missing")
        return []
    out = []
    for r in items:
        try:
            if not isinstance(r, dict):
                raise ValueError("not an object")
            name = " ".join(str(r.get("issuer_nm") or "").split())
            if not name:
                raise ValueError("issuer_nm missing")
            lo, hi = ic.rng(r.get("current_file_price_range_usd"))
            offer = _pos(r.get("offer_px_usd"))
            exp_date, exp_prec = expected_date(r.get("expected_dt_report"))
            wd = ic.date(r.get("withdrawn_postponed_dt"))
            status, native = nyse_status(r.get("deal_status_desc"), r.get("deal_status_flg"),
                                         r.get("withdrawn_postponed_txt"), wd)
            rp = str(r.get("amended_filing_vs_offer_px_desc") or "").strip().lower()
            books = [b.strip() for b in str(r.get("bookrunners_parentCode") or "").split(",") if b.strip()]
            out.append({
                "symbol": _ticker(r.get("symbol")), "name": name,
                "exchange": ic.norm_exchange(r.get("custom_group_exchange_nm")),
                "bucket": (str(r.get("custom_group_industry_nm") or "").strip() or None),
                "status": status, "native": native, "flag": r.get("deal_status_flg"),
                "expected": exp_date, "expected_precision": exp_prec,
                "price_lo": lo, "price_hi": hi, "offer_px": offer,
                "price_dt": ic.date(r.get("price_dt")), "filed_dt": ic.date(r.get("init_file_dt")),
                "amended_dt": ic.date(r.get("amended_file_dt")),
                "shares_filed": _int(r.get("current_shares_filed")),
                "shares_offered": _int(r.get("offer_size_inc_shoe_qty")),
                "proceeds_filed": _pos(r.get("current_filed_proceeds_with_overallotment_usd_amt")),
                "proceeds_offer": _pos(r.get("offer_greenshoe_inc_proceeds_usd_amt")),
                "range_pos": rp if rp in ic.RANGE_POS else None,
                "lead_managers": [BOOKRUNNER_CODES.get(b.upper(), b) for b in books],
                "withdrawn_dt": wd, "withdrawn_txt": r.get("withdrawn_postponed_txt"),
            })
        except (ValueError, TypeError, AttributeError) as e:
            _skip(run, f"nyse row {str(r)[:60]}", e)
    return out


def _nyse_dates(rec: dict, today: str) -> tuple[str, str, dict, str]:
    """-> (status, native, dates, precision) for a NYSE record on its own."""
    status, native = rec["status"], rec["native"]
    dates: dict = {"filed": rec.get("filed_dt")}
    precision = "tbd"
    if status == "priced":
        pd = rec.get("price_dt")
        trade = None
        if pd:
            trade = (dt.date.fromisoformat(pd) + dt.timedelta(days=1)).isoformat()   # evening pricing → next day
            while dt.date.fromisoformat(trade).weekday() >= 5:
                trade = (dt.date.fromisoformat(trade) + dt.timedelta(days=1)).isoformat()
        dates["priced"] = pd or rec.get("expected")
        if trade and trade < today:
            status, dates["list"] = "listed", trade
        else:
            status = "closed"
        precision = "day" if dates["priced"] else "tbd"
    elif status in ("approved", "filed", None):
        exp, prec = rec.get("expected"), rec.get("expected_precision")
        # same grace as the Nasdaq table: the run's date is Singapore's, a day ahead of New York, so an
        # expected day one behind it is still tonight's pricing; a week ("w/k of") is past once it is over
        late = (_days_between(exp, today) or 0) if exp else 0
        if exp and late > (SLIP_GRACE_DAYS if prec == "day" else 6 + SLIP_GRACE_DAYS):
            native = f"{native or 'Expected'} (expected {'week of ' if prec == 'week' else ''}{exp} passed)"
        elif exp:
            dates["priced"], precision = exp, prec
        if status is None:
            status = "approved" if exp else "filed"
    elif status in ("withdrawn", "postponed"):
        if rec.get("withdrawn_dt"):
            native = f"{native} {rec['withdrawn_dt']}"
    return status, native, dates, precision


def nyse_to_row(rec: dict, today) -> dict:
    """A NYSE record with no Nasdaq counterpart becomes a row of its own."""
    today = ic.today_str(today)
    status, native, dates, precision = _nyse_dates(rec, today)
    ticker, name, exch = rec.get("symbol"), rec["name"], rec.get("exchange")
    issue = rec.get("offer_px") if status in ("listed", "closed") else None
    shares = rec.get("shares_offered") if issue else rec.get("shares_filed")
    deal = rec.get("proceeds_offer") if issue else \
        (_band_deal(shares, rec.get("price_lo"), rec.get("price_hi")) or rec.get("proceeds_filed"))
    sector = ic.gics(nyse_bucket=rec.get("bucket"), text=name) if rec.get("bucket") else ic.gics(text=name)
    row = ic.new_row(
        id=_row_id(ticker, name), name=name, ticker=ticker,
        tv_symbol=ic.tv_symbol(exch, ticker) if (exch and ticker) else None,
        market=MARKET, cc=CC, exchange=exch, board=_board(exch), sector=sector, industry=rec.get("bucket"),
        status=status, status_native=native, date_precision=precision, dates=dates, currency=CCY,
        price_lo=rec.get("price_lo"), price_hi=rec.get("price_hi"), issue_price=issue,
        shares_offered=shares, deal_size_lc=deal, deal_size_usd=deal, size_bucket=ic.size_bucket(deal),
        range_pos=rec.get("range_pos"), is_spac=_spac_name(name), is_reit=ic.is_reit_name(name),
        lead_managers=list(rec.get("lead_managers") or []),
        urls={"official": SUB_SOURCES[1]["url"]}, sources=["nyse"],
    )
    row["_deal_id"] = None
    row["_cik"] = None
    row["_sector_src"] = "nyse" if rec.get("bucket") and sector != "Other" else \
        ("text" if sector != "Other" else None)
    return row


def _merge_nyse_into(row: dict, rec: dict, today: str):
    """Enrich an existing (Nasdaq) row with the NYSE record."""
    d = row["dates"]
    status, native, ndates, precision = _nyse_dates(rec, today)
    if rec.get("bucket"):
        row["industry"] = row.get("industry") or rec["bucket"]
        if row.get("_sector_src") in (None, "text"):
            sec = ic.gics(nyse_bucket=rec["bucket"], text=row["name"])
            if sec != "Other":
                row["sector"], row["_sector_src"] = sec, "nyse"
    if row.get("exchange") is None and rec.get("exchange"):
        row["exchange"] = rec["exchange"]
        row["board"] = row.get("board") or _board(rec["exchange"])
        row["tv_symbol"] = row["tv_symbol"] or ic.tv_symbol(rec["exchange"], row.get("ticker"))
    if row.get("price_lo") is None and rec.get("price_lo") is not None:
        row["price_lo"], row["price_hi"] = rec["price_lo"], rec["price_hi"]
        if row.get("issue_price") is None and status not in ("listed", "closed"):
            band = _band_deal(row.get("shares_offered") or rec.get("shares_filed"), rec["price_lo"], rec["price_hi"])
            if band:                              # the filed-table dollar value was the registered maximum
                row["shares_offered"] = row.get("shares_offered") or rec.get("shares_filed")
                row["deal_size_lc"] = row["deal_size_usd"] = band
                row["size_bucket"] = ic.size_bucket(band)
    if row.get("issue_price") is None and rec.get("offer_px") and status in ("listed", "closed"):
        row["issue_price"] = rec["offer_px"]
    if row.get("shares_offered") is None:
        row["shares_offered"] = rec.get("shares_offered") if row.get("issue_price") else rec.get("shares_filed")
    if row.get("deal_size_lc") is None:
        deal = rec.get("proceeds_offer") if row.get("issue_price") else rec.get("proceeds_filed")
        if deal:
            row["deal_size_lc"] = row["deal_size_usd"] = deal
            row["size_bucket"] = ic.size_bucket(deal)
    if row.get("range_pos") is None and rec.get("range_pos"):
        row["range_pos"] = rec["range_pos"]
    for lm in rec.get("lead_managers") or []:
        if lm not in row["lead_managers"]:
            row["lead_managers"].append(lm)
    if d.get("filed") is None and ndates.get("filed"):
        d["filed"] = ndates["filed"]
    # status: NYSE may advance (filed -> approved once a range/week is out), never regress;
    # withdrawn/postponed are terminal and win
    cur = row.get("status")
    if status in ("withdrawn", "postponed") and cur not in ("listed",):
        row["status"], row["status_native"] = status, native
    elif _rank(status) > _rank(cur) and cur not in ic.TERMINAL_STATUSES:
        row["status"], row["status_native"] = status, native
        if status in ("listed", "closed"):
            d["list"] = d.get("list") or ndates.get("list")
    # dates: the pricing evening (NYSE) is the better `priced`; Nasdaq's first-trade day is `list`
    if row["status"] in ("listed", "closed"):
        if rec.get("price_dt"):
            if d.get("priced") and d.get("list") is None and row["status"] == "listed":
                d["list"] = d["priced"]
            d["priced"] = rec["price_dt"]
            row["date_precision"] = "day"
    elif row["status"] in ("approved", "filed"):
        if d.get("priced") is None and ndates.get("priced"):
            d["priced"], row["date_precision"] = ndates["priced"], precision
        elif d.get("priced") is None and row["date_precision"] == "tbd" and native and "passed" in native \
                and "passed" not in (row.get("status_native") or ""):
            row["status_native"] = native
    row["is_spac"] = bool(row.get("is_spac")) or _spac_name(rec["name"])
    _add_source(row, "nyse")
    row["updated"] = ic._now_iso()


def merge_nyse(rows: list[dict], recs: list[dict], today) -> list[dict]:
    """Merge NYSE records into the deduped Nasdaq rows (by symbol, else normalised name); NYSE-only
    records become new rows."""
    today = ic.today_str(today)
    by_ticker = {r["ticker"]: r for r in rows if r.get("ticker")}
    by_name = {norm_name(r["name"]): r for r in rows if r.get("name")}
    for rec in recs:
        hit = by_ticker.get(rec.get("symbol")) if rec.get("symbol") else None
        if hit is None:
            hit = by_name.get(norm_name(rec["name"]))
        if hit is None:
            row = nyse_to_row(rec, today)
            rows.append(row)
            if row.get("ticker"):
                by_ticker[row["ticker"]] = row
            by_name[norm_name(row["name"])] = row
        else:
            _merge_nyse_into(hit, rec, today)
            if hit.get("ticker") is None and rec.get("symbol"):
                hit["ticker"] = rec["symbol"]
                hit["id"] = _row_id(hit["ticker"], hit["name"])
                hit["tv_symbol"] = hit["tv_symbol"] or ic.tv_symbol(hit.get("exchange"), hit["ticker"])
                by_ticker[hit["ticker"]] = hit
    return rows


# --------------------------------------------------------------------------- (c) SEC EDGAR
_IDX_LINE_RE = re.compile(r"^(?P<form>RW WD|S-1MEF|F-1MEF|POS AM|\S+)\s+(?P<name>.*?)\s+"
                          r"(?P<cik>\d{1,10})\s+(?P<date>\d{8})\s+(?P<path>edgar/data/\S+)\s*$")


_IDX_PREFIXES = frozenset(f[:2] for f in SEC_FORMS)       # '42', 'S-', 'F-', 'RW'


def parse_form_idx(text) -> list[dict]:
    """SEC daily form.idx (fixed width 'Form Type | Company Name | CIK | Date Filed | File Name') ->
    [{'form','name','cik','date','path','url'}] for the forms this lane uses; everything else skipped."""
    if isinstance(text, bytes):
        text = text.decode("latin-1", "replace")
    out = []
    for line in str(text or "").splitlines():
        if line[:2] not in _IDX_PREFIXES:
            continue
        line = line.rstrip()
        m = _IDX_LINE_RE.match(line)
        if not m:
            continue
        form = m.group("form").upper()
        if form not in SEC_FORMS:
            continue
        name = clean_name(m.group("name"))
        cik = _cik10(m.group("cik"))
        day = ic.date(m.group("date"))
        if not name or not cik or not day:
            continue
        out.append({"form": form, "name": name, "cik": cik, "date": day, "path": m.group("path"),
                    "url": _sec_filing_url(m.group("path"))})
    return out


def parse_submissions(payload) -> dict:
    """data.sec.gov submissions JSON -> {cik, name, sic, sic_desc, tickers, exchanges, listed, is_spac}."""
    if isinstance(payload, (str, bytes)):
        payload = json.loads(payload)
    if not isinstance(payload, dict) or not payload.get("cik"):
        raise ValueError("submissions payload without cik")
    tickers = [t for t in (payload.get("tickers") or []) if t]
    exchanges = [e for e in (payload.get("exchanges") or []) if e]
    sic = str(payload.get("sic") or "").strip() or None
    filed = None
    recent = ((payload.get("filings") or {}).get("recent") or {}) if isinstance(payload.get("filings"), dict) else {}
    forms, days = recent.get("form") or [], recent.get("filingDate") or []
    if isinstance(forms, list) and isinstance(days, list):
        firsts = [ic.date(d) for f, d in zip(forms, days) if str(f).upper() in ("S-1", "F-1")]
        firsts = [d for d in firsts if d]
        filed = min(firsts) if firsts else None
    return {
        "cik": _cik10(payload.get("cik")), "name": clean_name(payload.get("name")),
        "sic": sic, "sic_desc": (payload.get("sicDescription") or None),
        "tickers": [str(t).upper() for t in tickers], "exchanges": exchanges,
        "listed": bool(exchanges),            # a pre-IPO issuer has exchanges [] or [null]
        "is_spac": ic.is_spac_sic(sic) or _spac_name(payload.get("name")),
        "state": payload.get("stateOfIncorporation"),
        "filed": filed,                       # earliest public S-1/F-1 in filings.recent (None if only DRS / amendments)
    }


def _apply_submission(row: dict, sub: dict):
    """SIC → sector/industry (only when nothing stronger set it), SPAC flag, ticker if missing."""
    row["_cik"] = row.get("_cik") or sub.get("cik")
    if sub.get("sic") and row.get("_sector_src") in (None, "text"):
        sec = ic.gics(sic=sub["sic"])
        if sec != "Other":
            row["sector"], row["_sector_src"] = sec, "sic"
    if sub.get("sic_desc") and not row.get("industry"):
        row["industry"] = str(sub["sic_desc"]).title() if str(sub["sic_desc"]).isupper() else sub["sic_desc"]
    if sub.get("is_spac"):
        row["is_spac"] = True
        if row.get("sector") == "Other":
            row["sector"], row["_sector_src"] = "Financials", "sic"
    if row.get("ticker") is None and sub.get("tickers"):
        row["ticker"] = _ticker(sub["tickers"][0])
        if row["ticker"]:
            row["id"] = _row_id(row["ticker"], row["name"])
            row["tv_symbol"] = row["tv_symbol"] or ic.tv_symbol(row.get("exchange"), row["ticker"])
    if not row["urls"].get("official") and row.get("_cik"):
        row["urls"]["official"] = SEC_COMPANY_PAGE.format(cik=int(row["_cik"]))


def _sec_filed_row(f: dict, sub: dict | None, today: str) -> dict:
    name = (sub or {}).get("name") or f["name"]
    amended = f["form"].endswith("/A")
    filed = (sub or {}).get("filed") or (None if amended else f["date"])
    row = ic.new_row(
        id=_row_id(None, name), name=name, market=MARKET, cc=CC, sector=ic.gics(text=name),
        status="filed", status_native=f"{f['form']} filed {f['date']}", date_precision="tbd",
        dates={"filed": filed}, currency=CCY, is_spac=_spac_name(name),
        is_reit=ic.is_reit_name(name), urls={"official": f.get("url")}, sources=["sec"],
    )
    row["_deal_id"] = None
    row["_cik"] = f["cik"]
    row["_sector_src"] = "text" if row["sector"] != "Other" else None
    if sub:
        _apply_submission(row, sub)
    return row


def attach_ciks(rows: list[dict], filings: list[dict]) -> int:
    """Give calendar rows the CIK of a same-named filer in the index (no status change). Lets fetch() spend
    the capped submissions lookups on deals already on the calendar before any new pipeline candidate."""
    by_name = {norm_name(r["name"]): r for r in rows if r.get("name")}
    n = 0
    for f in filings:
        row = by_name.get(norm_name(f.get("name")))
        if row is not None and not row.get("_cik") and f.get("cik"):
            row["_cik"] = f["cik"]
            n += 1
    return n


def apply_sec_filings(rows: list[dict], filings: list[dict], today, submissions_lookup=None,
                      run=None) -> list[dict]:
    """424B4 → confirm priced; RW → withdrawn; S-1/F-1 → new `filed` rows (when the submissions JSON
    says the issuer is not already listed). `submissions_lookup(cik10) -> dict | None` (None = unknown /
    budget exhausted → the candidate is skipped and counted, never invented)."""
    today = ic.today_str(today)
    run = run if run is not None else _new_run()
    lookup = submissions_lookup or (lambda cik: None)
    by_cik = {r["_cik"]: r for r in rows if r.get("_cik")}
    by_name = {norm_name(r["name"]): r for r in rows if r.get("name")}
    seen_new: set[str] = set()
    counts = {"424B4": 0, "RW": 0, "S-1": 0, "new": 0, "already_listed": 0, "no_submission": 0}
    # priced and withdrawn confirmations first, then new filings
    order = {"424B4": 0, "RW": 1, "S-1": 2, "F-1": 2}        # amendments last: they only add pipeline rows
    for f in sorted(filings, key=lambda x: (order.get(x["form"], 3), x["date"])):
        row = by_cik.get(f["cik"]) or by_name.get(norm_name(f["name"]))
        if f["form"] in SEC_FORMS_PRICED:
            if row is None:
                continue                                   # a follow-on or a deal no calendar carries
            counts["424B4"] += 1
            row["_cik"] = row.get("_cik") or f["cik"]
            by_cik[f["cik"]] = row
            _add_source(row, "sec")
            _set_official(row, f["url"])
            if row.get("status") not in ic.TERMINAL_STATUSES and _rank(row.get("status")) < _rank("closed"):
                d = row["dates"]
                if not d.get("priced") or d["priced"] > f["date"]:      # an expected date the deal beat
                    d["priced"] = f["date"]
                on_calendar = any(x in row["sources"] for x in ("nasdaq", "nyse"))
                if f["date"] < today and on_calendar:
                    row["status"], d["list"] = "listed", d.get("list") or f["date"]
                else:                              # priced today, or no calendar says it lists on an exchange
                    row["status"] = "closed"
                row["status_native"] = f"424B4 filed {f['date']}"
                row["date_precision"] = "day"
        elif f["form"] in SEC_FORMS_WITHDRAWN:
            if row is None:
                continue
            counts["RW"] += 1
            _add_source(row, "sec")
            _set_official(row, f["url"])
            if row.get("status") != "listed":
                row["status"], row["status_native"] = "withdrawn", f"RW filed {f['date']}"
        elif f["form"] in SEC_FORMS_FILED:
            counts["S-1"] += 1
            if row is not None:
                row["_cik"] = row.get("_cik") or f["cik"]
                by_cik[f["cik"]] = row
                _add_source(row, "sec")
                if row["dates"].get("filed") is None and not f["form"].endswith("/A"):
                    row["dates"]["filed"] = f["date"]
                if not row["urls"].get("official") or "nasdaq.com" in (row["urls"].get("official") or "") \
                        or "nyse.com" in (row["urls"].get("official") or ""):
                    _set_official(row, f["url"])
                continue
            if f["cik"] in seen_new:
                continue
            seen_new.add(f["cik"])
            sub = None
            try:
                sub = lookup(f["cik"])
            except Exception as e:  # noqa: BLE001 — a lookup failure must never kill the run
                _skip(run, f"submissions {f['cik']}", e)
            if sub is None:
                counts["no_submission"] += 1
                continue
            if sub.get("listed"):
                counts["already_listed"] += 1          # an S-1 by a listed company is not an IPO
                continue
            new = _sec_filed_row(f, sub, today)
            rows.append(new)
            by_cik[f["cik"]] = new
            by_name[norm_name(new["name"])] = new
            if new.get("ticker"):
                by_name[norm_name(new["name"])] = new
            counts["new"] += 1
        row and row.__setitem__("updated", ic._now_iso())
    run["sec"].update({"rows": counts["new"], "note": (f"424B4 {counts['424B4']} · RW {counts['RW']} · "
                                                        f"S-1/F-1 {counts['S-1']} (new {counts['new']}, "
                                                        f"listed-issuer {counts['already_listed']}, "
                                                        f"no-submission {counts['no_submission']})")})
    return rows


# --------------------------------------------------------------------------- archive helpers (I/O)
def _archived(src, key, ext, max_age_days=None) -> bytes | None:
    """Newest archived raw copy under data/ipo/raw/<src>/<YYYYMMDD>/<key>.<ext> (any day), or None."""
    base = ic.RAW_DIR / ic._safe_name(src)
    if not base.exists():
        return None
    today = dt.date.today()
    for d in sorted((p for p in base.iterdir() if p.is_dir() and re.fullmatch(r"\d{8}", p.name)),
                    key=lambda p: p.name, reverse=True):
        if max_age_days is not None:
            try:
                age = (today - dt.datetime.strptime(d.name, "%Y%m%d").date()).days
            except ValueError:
                continue
            if age > max_age_days:
                break
        p = d / f"{ic._safe_name(key)}.{ext}"
        if p.exists():
            try:
                return p.read_bytes()
            except OSError:
                return None
    return None


class _Submissions:
    """data.sec.gov submissions JSON by CIK: archived copies are free, new fetches are capped."""

    def __init__(self, http, cap, run):
        self.http, self.cap, self.run = http, int(cap), run
        self.memo: dict[str, dict | None] = {}

    def get(self, cik10) -> dict | None:
        cik10 = _cik10(cik10)
        if not cik10:
            return None
        if cik10 in self.memo:
            return self.memo[cik10]
        sub = None
        raw = _archived("sec", f"CIK{cik10}", "json")
        if raw is None and self.run["submission_calls"] < self.cap:
            self.run["submission_calls"] += 1
            try:
                resp = self.http.get(SEC_SUBMISSIONS_URL.format(cik10=cik10), headers=SEC_HEADERS,
                                     cache=("sec", f"CIK{cik10}", "json"), ttl_h=24)
                raw = resp.data if resp.ok else None
            except ic.IpoFetchError as e:
                _skip(self.run, f"submissions {cik10}", e)
        if raw is not None:
            try:
                sub = parse_submissions(raw)
            except (ValueError, TypeError) as e:
                _skip(self.run, f"submissions {cik10} parse", e)
        self.memo[cik10] = sub
        return sub


def _idx_due(ymd, now=None) -> bool:
    """False while day `ymd`'s index cannot exist yet. EDGAR writes it at about 22:00 US Eastern on the
    day itself; the nightly run (06:15 SGT = 18:15 Eastern) comes before that for the newest business
    day, every night, so that request would be a certain 403."""
    now = now or dt.datetime.now(dt.timezone.utc)
    day = dt.datetime.strptime(ymd, "%Y%m%d").replace(tzinfo=dt.timezone.utc)
    return now >= day + dt.timedelta(days=1, hours=IDX_READY_UTC_H)


def _idx_memo_path():
    return ic.RAW_DIR / "sec" / "idx_missing.json"


def _load_idx_memo() -> dict:
    """{YYYYMMDD: [UTC dates on which the index was asked for and refused]} — see _sec_idx_text."""
    try:
        memo = json.loads(_idx_memo_path().read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: [str(x) for x in v] for k, v in memo.items() if isinstance(v, list)} if isinstance(memo, dict) else {}


def _save_idx_memo(memo: dict, today) -> None:
    keep = {k: v for k, v in memo.items() if (_days_between(f"{k[:4]}-{k[4:6]}-{k[6:]}", today) or 0) <= 15}
    try:
        ic.atomic_write_json(_idx_memo_path(), keep)
    except OSError:                          # the memo only saves requests
        pass


def _sec_idx_text(http, ymd, run, memo=None, now=None) -> str | None:
    """Text of one daily form index: the archived copy, else one request — unless the day's file cannot
    exist yet (_idx_due) or was refused on IDX_GIVE_UP_DAYS different days after it was due (a federal
    holiday: EDGAR never writes one). `memo` (see _load_idx_memo) remembers the refusals."""
    raw = _archived("sec", f"form.{ymd}", "idx")
    if raw is not None:
        run["idx_days_ok"].append(ymd)
        return raw.decode("latin-1", "replace")
    now = now or dt.datetime.now(dt.timezone.utc)
    if not _idx_due(ymd, now):
        run["idx_days_missing"].append(f"{ymd}:not yet published")
        return None
    refused = (memo or {}).get(ymd) or []
    if len(set(refused)) >= IDX_GIVE_UP_DAYS:
        run["idx_days_missing"].append(f"{ymd}:holiday")
        return None
    q = (int(ymd[4:6]) - 1) // 3 + 1
    url = SEC_IDX_URL.format(yyyy=ymd[:4], q=q, ymd=ymd)
    try:
        resp = http.get(url, headers=SEC_HEADERS, cache=("sec", f"form.{ymd}", "idx"))
    except ic.IpoFetchError as e:
        _skip(run, f"sec idx {ymd}", e)
        return None
    if not resp.ok:                          # 403 / 404: holiday, or the file is late
        run["idx_days_missing"].append(f"{ymd}:{resp.status}")
        if memo is not None and resp.status in (403, 404):
            memo[ymd] = sorted(set(refused) | {now.strftime("%Y-%m-%d")})
            run["idx_memo_changed"] = True
        return None
    run["idx_days_ok"].append(ymd)
    return resp.text


def overview_priority(row, today) -> tuple:
    """Sort key for the capped overview calls: pricings of the last 21 days (newest first), then upcoming
    deals (soonest first), then older pricings (newest first)."""
    d = row["dates"].get("list") or row["dates"].get("priced") or ""
    if row.get("status") in ("listed", "closed"):
        age = _days_between(d, today) if d else None
        fresh = age is not None and age <= 21
        return (0 if fresh else 2, -int(d.replace("-", "") or 0) if d else 0)
    return (1, int(d.replace("-", "")) if d else 99999999)


def _enrich_overviews(http, rows, today, cap, run):
    """Nasdaq /overview for priced (lock-up now known) then upcoming deals; archived copies are free,
    a priced deal's archived copy is only trusted when it already carries the lock-up date."""
    cands = [r for r in rows if r.get("_deal_id") and r.get("status") in ("listed", "closed", "approved")]
    cands.sort(key=lambda r: overview_priority(r, today))
    for r in cands:
        key = f"overview_{r['_deal_id']}"
        raw = _archived("nasdaq", key, "json", max_age_days=45)
        ov = None
        if raw is not None:
            try:
                ov = parse_nasdaq_overview(raw)
            except (ValueError, TypeError):
                ov = None
            if ov and r.get("status") in ("listed", "closed") and not ov.get("lockup") \
                    and str(ov.get("status_native") or "").strip().lower() != "priced" \
                    and not _archived_today("nasdaq", key, "json"):
                ov = None                                 # pre-pricing copy: refresh once for the lock-up
        if ov is None:
            if run["overview_calls"] >= cap:
                continue
            run["overview_calls"] += 1
            try:
                resp = http.get(NASDAQ_OVERVIEW_URL, headers=NASDAQ_HEADERS, params={"dealId": r["_deal_id"]},
                                cache=("nasdaq", key, "json"), ttl_h=24)
            except ic.IpoFetchError as e:
                _skip(run, f"overview {r['_deal_id']}", e)
                continue
            if not resp.ok:
                _skip(run, f"overview {r['_deal_id']} HTTP {resp.status}")
                continue
            try:
                ov = parse_nasdaq_overview(resp.json(default=None))
            except (ValueError, TypeError) as e:
                _skip(run, f"overview {r['_deal_id']} parse", e)
                continue
        try:
            apply_overview(r, ov, today)
        except (ValueError, TypeError, KeyError) as e:
            _skip(run, f"overview apply {r['_deal_id']}", e)


def _archived_today(src, key, ext) -> bool:
    p = ic.RAW_DIR / ic._safe_name(src) / dt.date.today().strftime("%Y%m%d") / f"{ic._safe_name(key)}.{ext}"
    return p.exists()


def _prune(rows, today) -> list[dict]:
    """Spec §5: listed rows from the last RECENT_DAYS, withdrawn from the last WITHDRAWN_DAYS."""
    out = []
    for r in rows:
        if r.get("status") == "listed":
            ref = r["dates"].get("list") or r["dates"].get("priced")
            age = _days_between(ref, today) if ref else None
            if age is not None and age > RECENT_DAYS:
                continue
        elif r.get("status") == "withdrawn":
            m = re.search(r"\d{4}-\d{2}-\d{2}", r.get("status_native") or "")
            ref = m.group(0) if m else r["dates"].get("filed")
            age = _days_between(ref, today) if ref else None
            if age is not None and age > WITHDRAWN_DAYS:
                continue
        out.append(r)
    return out


def finalize(rows, today) -> list[dict]:
    """Last pure step: prune by age, board for a known venue, SPAC → Financials unless the NYSE bucket or
    SIC said otherwise, a priced row without an offer price labelled as such, private working keys removed."""
    today = ic.today_str(today)
    rows = _prune(rows, today)
    for r in rows:
        r["is_spac"] = bool(r.get("is_spac"))
        r["board"] = r.get("board") or _board(r.get("exchange"))
        # a blank-check shell is a financial vehicle whatever its name hints at ('… Life Sciences Acquisition Corp')
        if r["is_spac"] and (r.get("sector") == "Other" or r.get("_sector_src") in (None, "text")):
            r["sector"] = "Financials"
        # Nasdaq lists some names as "Priced" with no share price and no offer amount (resale
        # registrations, direct listings, uplistings): say so, or the card reads like a missing number
        if (r.get("status") == "listed" and r.get("issue_price") is None
                and str(r.get("status_native") or "").strip().lower() == "priced"):
            r["status_native"] = "Priced · no offer price published (resale or direct listing)"
    return strip_private(rows)


def source_status() -> list[dict]:
    """Per-feed health of the last fetch for the Sources footer: SUB_SOURCES + status/rows/note."""
    out = []
    for s in SUB_SOURCES:
        st = (LAST_RUN or {}).get(s["id"]) or {}
        out.append({**s, "status": st.get("status"), "rows": st.get("rows"), "run_note": st.get("note")})
    return out


# --------------------------------------------------------------------------- fetch
def fetch(http, today, max_overview=MAX_OVERVIEW, max_submissions=MAX_SUBMISSIONS,
          idx_days=IDX_DAYS, now=None) -> list[dict]:
    """Spec §7 contract: ROW dicts for the United States (Nasdaq + NYSE + SEC). `now` (aware UTC
    datetime, default the clock) only decides which SEC index days can exist yet."""
    global LAST_RUN
    today = ic.today_str(today)
    run = _new_run()
    LAST_RUN = run
    n0 = getattr(http, "n_requests", 0)
    rows: list[dict] = []

    # (a) Nasdaq calendar: current + previous month
    months_ok = 0
    for ym in _months(today):
        try:
            resp = http.get(NASDAQ_CAL_URL, headers=NASDAQ_HEADERS, params={"date": ym},
                            cache=("nasdaq", f"cal_{ym}", "json"), ttl_h=CAL_TTL_H)
        except ic.IpoFetchError as e:
            _skip(run, f"nasdaq calendar {ym}", e)
            continue
        if not resp.ok:
            _skip(run, f"nasdaq calendar {ym} HTTP {resp.status}")
            continue
        payload = resp.json(default=None)
        if payload is None:
            _skip(run, f"nasdaq calendar {ym} not JSON")
            continue
        months_ok += 1
        rows.extend(parse_nasdaq_calendar(payload, today, run))
    rows = dedupe(rows)
    run["nasdaq"].update({"status": "ok" if months_ok else "failed", "rows": len(rows),
                          "note": f"{months_ok}/2 months"})

    # (b) NYSE IPO Center
    try:
        resp = http.get(NYSE_CAL_URL, headers=NYSE_HEADERS, cache=("nyse", "calendar", "json"), ttl_h=CAL_TTL_H)
        if resp.ok and resp.json(default=None) is not None:
            recs = parse_nyse_calendar(resp.json(), run)
            before = len(rows)
            rows = merge_nyse(rows, recs, today)
            run["nyse"].update({"status": "ok", "rows": len(recs),
                                "note": f"{len(recs)} records, {len(rows) - before} NYSE-only"})
        else:
            run["nyse"].update({"status": "failed", "note": f"HTTP {resp.status}"})
    except ic.IpoFetchError as e:
        run["nyse"].update({"status": "failed", "note": f"{type(e).__name__}: {e}"})

    # (c) SEC daily index — read BEFORE the optional overview calls: under fetch_ipo's request budget
    # the official feed (424B4 = priced, RW = withdrawn) must not be the layer that goes without, and a
    # missed day leaves the 5-business-day window for good. Archived days cost nothing.
    filings: list[dict] = []
    memo = _load_idx_memo()
    for ymd in _business_days(today, idx_days):
        text = _sec_idx_text(http, ymd, run, memo, now)
        if text:
            filings.extend(parse_form_idx(text))
    if run.pop("idx_memo_changed", False):
        _save_idx_memo(memo, today)

    # (a') Nasdaq overview enrichment (CIK, lock-up, description) before the SEC pass needs the CIKs
    _enrich_overviews(http, rows, today, max_overview, run)

    # (c') SEC filings applied to the rows + submissions (SIC, first S-1 date)
    subs = _Submissions(http, max_submissions, run)

    def _sic_pass():
        """SIC for rows that know their CIK but whose sector only came from name/description keywords
        (archived submissions are free; new ones stay inside the max_submissions cap)."""
        for r in rows:
            if r.get("_cik") and r.get("_sector_src") in (None, "text"):
                sub = subs.get(r["_cik"])
                if sub:
                    _apply_submission(r, sub)

    attach_ciks(rows, filings)
    _sic_pass()            # calendar deals first: their sector matters more than one more pipeline row
    if run["idx_days_ok"]:
        rows = apply_sec_filings(rows, filings, today, subs.get, run)
        run["sec"]["status"] = "ok"
        run["sec"]["note"] = f"{len(run['idx_days_ok'])} idx days · " + run["sec"]["note"]
    else:
        run["sec"].update({"status": "failed",
                           "note": f"no daily index readable ({', '.join(run['idx_days_missing']) or 'no days'})"})
    _sic_pass()            # rows that learned their CIK from the index

    rows = finalize(rows, today)
    run["requests"] = getattr(http, "n_requests", 0) - n0
    return rows


def summary() -> str:
    """One line per feed from the last fetch (for fetch_ipo's log)."""
    r = LAST_RUN or {}
    parts = [f"{k}: {v.get('status')} ({v.get('note')})" for k, v in r.items()
             if isinstance(v, dict) and "status" in v]
    parts.append(f"requests {r.get('requests')} · overview {r.get('overview_calls')} · "
                 f"submissions {r.get('submission_calls')} · skipped {r.get('skipped')}")
    return " | ".join(parts)


if __name__ == "__main__":
    args = sys.argv[1:]
    today = next((a for a in args if re.fullmatch(r"\d{4}-\d{2}-\d{2}", a)), None)
    caps = {}
    for a in args:
        m = re.fullmatch(r"--(overview|submissions|idx)=(\d+)", a)
        if m:
            caps[{"overview": "max_overview", "submissions": "max_submissions", "idx": "idx_days"}[m.group(1)]] = int(m.group(2))
    http = ic.Http(offline="--offline" in args, verbose="-v" in args)
    out = fetch(http, today, **caps)
    bad = [(r["id"], ic.validate_row(r)) for r in out if ic.validate_row(r)]
    print(f"{SOURCE['id']}: {len(out)} rows · {summary()}")
    if bad:
        print(f"  contract problems: {bad[:5]}", file=sys.stderr)
    sample = next((r for r in out if r["status"] in ("listed", "closed")), out[0] if out else None)
    if sample:
        print(json.dumps(sample, ensure_ascii=False, indent=1))
