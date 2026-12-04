"""IPO monitor — Hong Kong lane (spec: state/briefs/ipo-monitor.md §3 "Hong Kong v1", §5 ROW, §7).

Feeds (6 GETs per run, browser UA, >=1.5 s per host through ipo_common.Http):
  AAStocks IPO Plus (tracker; editorial product -> numbers only, "Source: AAStocks", link back)
    upcoming   /en/stocks/market/ipo/upcomingipo.aspx   Name/Code · Industry · Offer Price · Lot Size ·
                                                        Entry Fee · Closing Date · Grey Market Date · Listing Date
    grey       /en/stocks/market/ipo/greymarket.aspx    Name/Code · Industry · Listing Price (= final offer
                                                        price, "fx at 10/13" until fixed) · Over-sub. Rate ·
                                                        One Lot Success Rate · Applied lots for 1 lot ·
                                                        Grey Market Date · Listing Date  (+ grey close / %
                                                        columns after the 18:30 HKT session — NEVER read)
    listed     /en/stocks/market/ipo/listedipo.aspx     Name/Code · Listing Date · Lot Size · Market Cap(B) ·
                                                        Offer Price · Listing Price · Over-sub. Rate · Applied
                                                        lots for 1 lot · One Lot Success Rate · Last · % Chg.
                                                        on Debut · Acc. % Chg.  (last three NEVER read)
  HKEXnews (official)
    www2 New-Listing-Information/Main-Board and /GEM     Stock Code · Stock Name · New Listing Announcements ·
                                                        Prospectuses · Allotment Results (PDF links -> urls.official)
    www noncms_ipo_index.json                           "LATEST IPO ALLOTMENT RESULTS (n)" widget; item keys are
                                                        logged the first time the array is non-empty.

Mapping: market "Hong Kong", cc HK, exchange HKEX, board main|gem, currency HKD. id "hk:02636" (5-digit
code), ticker "2636" (leading zeros stripped, as TradingView HKEX:2636). price_lo/hi from "35.3-38.8";
issue_price from the fixed "Listing Price" column (grey / listed pages). Once the price is fixed AAStocks
collapses the upcoming page's band to that one number (seen live 2026-10-13: "35.3-38.8" at 08:42, "35.3" at
14:59, entry fee still 3,919.13): a single Offer Price below the entry-fee price (fee / lot / 1.010085 = 38.8)
is therefore read as issue_price, price_hi = the entry-fee price, price_lo = unknown -> refilled from the
previous nightly snapshot of this source when it still held the band (carry_band; also gives listed rows
their band back, so build_ipo can derive range_pos). A single price equal to the entry-fee price is a
fixed-price offer: price_lo = price_hi, issue_price left to the grey page. lot_size; lot_cost_lc =
AAStocks Entry Fee = top-of-band x lot x 1.010085 (1% brokerage + 0.0027% SFC levy + 0.00565% trading
fee + 0.00015% AFRC levy) — for listed rows it is recomputed from issue price x lot with the same factor.
dates.close/grey/list from the tables; dates.allot = grey date (under FINI the allotment results are
published on T-1, the grey-market day), or the HKEXnews allotment PDF's publication date; dates.approved =
the HKEXnews prospectus PDF's publication date (read from the document URL .../sehk/YYYY/MMDD/...);
dates.open = that same day once a closing date is known (an HK public offer opens the morning its
prospectus is published). The price-fixing day ("fx at mm/dd") is NOT written to dates.priced: the shared
ladder (ipo_common.status_from_dates) reads priced <= today as "allotted" (US meaning), which in Hong
Kong would be a day early and before any price exists -> it is carried in status_native instead
("Application closed · price fixing 2026-10-13"). Status by dates: open while closing date >= today,
closed after, allotted on/after the grey/allotment day, listed on/after the listing date; HKEXnews-only
rows: allotted when an allotment PDF exists, else approved (prospectus out, listing date unknown ->
date_precision tbd). An HKEXnews-only row whose newest document is older than STALE_DAYS is dropped in
fetch() (an HK offer runs ~4 business days, so such a row is no longer a live deal: lapsed, delayed, or a
listing without an offer) and listed in last_run["stale_dropped"]. Listed rows older than
LISTED_KEEP_DAYS are dropped too (spec §5). demand = {oversub_x, one_lot_success_pct, applied_lots_for_one,
source "AAStocks"}. sector = gics(text=Industry) with a small AAStocks-vocabulary fallback, then the name.
board = gem for codes 08000-08999 (or the HKEXnews GEM page), else main. tv_symbol = HKEX:<ticker>.
mcap_usd = AAStocks "Market Cap(B)" (HKD bn, midpoint of a band range) / HKD per USD when the caller
passes the rate (fetch() does; parsers stay pure). shares_offered / deal_size are NOT on these list pages
(they live in the per-deal pages, outside the <=3 AAStocks pages/run budget) -> None.

Honesty: no grey-market price, no "Last", no "% Chg" is ever stored (post-listing prices come from
TradingView in build_ipo); forbidden headers are blacklisted by name, not by position. Malformed rows
are skipped and counted in `last_run["skipped"]`, never raised.

Contract: SOURCE (tracker, id "aastocks") is the module's primary source; SOURCE_HKEXNEWS (official,
id "hkexnews") is the second feed merged in-module (official > tracker for name and urls.official; union
of non-null fields; status = the most advanced). SOURCES lists both for a per-feed Sources footer.
fetch(http, today) -> list[ROW]; raises IpoFetchError only when EVERY feed failed.
"""
from __future__ import annotations

import datetime as _dt
import json
import re
import sys
import urllib.parse
from html.parser import HTMLParser

import ipo_common as ic

AASTOCKS = "https://www.aastocks.com"
URL_UPCOMING = AASTOCKS + "/en/stocks/market/ipo/upcomingipo.aspx"
URL_GREY = AASTOCKS + "/en/stocks/market/ipo/greymarket.aspx"
URL_LISTED = AASTOCKS + "/en/stocks/market/ipo/listedipo.aspx"
URL_HKEX_MAIN = "https://www2.hkexnews.hk/New-Listings/New-Listing-Information/Main-Board?sc_lang=en"
URL_HKEX_GEM = "https://www2.hkexnews.hk/New-Listings/New-Listing-Information/GEM?sc_lang=en"
URL_HKEX_ALLOT = "https://www.hkexnews.hk/ncms/script/noncms_ipo_index.json"

SOURCE = {
    "id": "aastocks",
    "name": "AAStocks IPO Plus (upcoming · grey market · listed)",
    "url": URL_UPCOMING,
    "kind": "tracker",
    "markets": ["Hong Kong"],
}
SOURCE_HKEXNEWS = {
    "id": "hkexnews",
    "name": "HKEXnews New Listing Information (Main Board · GEM · allotment widget)",
    "url": URL_HKEX_MAIN,
    "kind": "official",
    "markets": ["Hong Kong"],
}
SOURCES = [SOURCE, SOURCE_HKEXNEWS]

MARKET, CC, EXCHANGE, CCY = "Hong Kong", "HK", "HKEX", "HKD"
ENTRY_FEE_FACTOR = 1.010085          # brokerage 1% + SFC 0.0027% + trading fee 0.00565% + AFRC 0.00015%
STALE_DAYS = 21                      # HKEXnews-only row: newest document older than this -> not a live deal
LISTED_KEEP_DAYS = 120               # spec §5: listed rows from the last 120 days
PREV_SNAPSHOT_DAYS = 5               # band carry-forward reads a snapshot at most this old (Fri -> Mon = 3)

# Plain-English field notes for the tab's tips / Guide (the UI lane reads these; rows carry numbers only).
NOTES = {
    "lot_cost_lc": "Entry fee: the cost of one board lot at the top of the price band, including 1% brokerage, "
                   "the SFC levy (0.0027%), the HKEX trading fee (0.00565%) and the AFRC levy (0.00015%) — "
                   "price x lot x 1.010085. Source: AAStocks.",
    "demand": "Public-tranche over-subscription rate (x), one-lot success rate (% of one-lot applicants who "
              "got stock) and lots applied for per lot won. Source: AAStocks (unofficial).",
    "grey": "Date of the evening grey-market session (the day before listing). Grey-market prices are "
            "broker-internal quotes and are not stored.",
    "open": "Offer opening day = the day the prospectus was published on HKEXnews.",
    "price_hi": "Top of the price band. After the price is fixed AAStocks shows only the final price; the top "
                "is then recovered from the entry fee (fee / lot / 1.010085) and the bottom from our previous "
                "nightly snapshot when it had one.",
    "status_native": "\"price fixing <date>\" = the day the final offer price is set; allotment results "
                     "follow on the grey-market day.",
}

# Header words that identify each table, and the columns we must never read (spec: TV prices only).
FORBIDDEN_HEADERS = ("last", "% chg", "%chg", "chg.", "grey market price", "grey price", "close", "debut", "acc.")

# Results of the latest fetch()/parse (for the lane report and fetch_ipo's log line).
last_run: dict = {"skipped": 0, "feeds": {}, "errors": [], "allot_widget_keys": None,
                  "doc_newest": {}, "stale_dropped": [], "old_dropped": 0, "band_carried": 0}


# --------------------------------------------------------------------------- html tables
class _Tables(HTMLParser):
    """Minimal table extractor: rows of cells {text, links, a_texts}. A table nested inside a cell (AAStocks
    pager) is emitted on its own and the outer row/cell resume afterwards; unclosed tables are flushed on
    close() so a truncated page still yields its rows."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables: list[dict] = []
        self._stack: list[dict] = []          # one frame per open <table>: {"attrs","rows","row","cell"}

    @property
    def _f(self):
        return self._stack[-1] if self._stack else None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        f = self._f
        if tag == "table":
            self._stack.append({"attrs": a, "rows": [], "row": None, "cell": None})
        elif f is None:
            return
        elif tag == "tr":
            f["row"] = []
        elif tag in ("td", "th") and f["row"] is not None:
            f["cell"] = {"text": [], "links": [], "a_texts": [], "_a": None}
        elif f["cell"] is not None:
            if tag == "a":
                f["cell"]["_a"] = []
                if a.get("href"):
                    f["cell"]["links"].append(a["href"])
            elif tag == "br":
                f["cell"]["text"].append(" | ")
            elif tag in ("div", "p"):
                f["cell"]["text"].append(" ")

    def handle_endtag(self, tag):
        f = self._f
        if f is None:
            return
        if tag == "table":
            self._close_table()
        elif tag == "a" and f["cell"] is not None and f["cell"]["_a"] is not None:
            f["cell"]["a_texts"].append(_ws("".join(f["cell"]["_a"])))
            f["cell"]["_a"] = None
        elif tag in ("td", "th") and f["cell"] is not None:
            c = f["cell"]
            f["row"].append({"text": _ws("".join(c["text"])), "links": c["links"], "a_texts": c["a_texts"]})
            f["cell"] = None
        elif tag == "tr" and f["row"] is not None:
            if f["row"]:
                f["rows"].append(f["row"])
            f["row"] = None

    def _close_table(self):
        f = self._stack.pop()
        if f["row"]:
            f["rows"].append(f["row"])
        self.tables.append({"attrs": f["attrs"], "rows": f["rows"]})

    def close(self):
        super().close()
        while self._stack:
            self._close_table()

    def handle_data(self, data):
        f = self._f
        if f is not None and f["cell"] is not None:
            f["cell"]["text"].append(data)
            if f["cell"]["_a"] is not None:
                f["cell"]["_a"].append(data)


def _ws(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\xa0", " ")).strip()


def tables_in(html: str) -> list[dict]:
    p = _Tables()
    try:
        p.feed(html or "")
        p.close()
    except Exception:            # html.parser is lenient; be safe anyway
        pass
    return p.tables


def _norm_header(s: str) -> str:
    s = re.sub(r"[▲▼↑↓]", "", s or "")
    s = re.sub(r"(?<=[A-Za-z.\)])\d\b", "", s)        # footnote marks "Last1", "% Chg. on2"
    s = s.replace(" | ", " ").replace("|", " ")
    return _ws(s).lower()


def find_table(tables: list[dict], must: tuple, forbid: tuple = ()) -> tuple[list[str], list[list[dict]]] | None:
    """First table whose header row contains every `must` word (and none of `forbid`): (headers, data rows)."""
    for t in tables:
        rows = t["rows"]
        if not rows:
            continue
        hdr = [_norm_header(c["text"]) for c in rows[0]]
        joined = " || ".join(hdr)
        if all(m in joined for m in must) and not any(f in joined for f in forbid):
            # layout rows (every cell empty: the pager wrapper, spacers) are not data -> not "skipped"
            return hdr, [r for r in rows[1:] if any(c["text"] or c["links"] for c in r)]
    return None


def _col(hdr: list[str], *needles: str) -> int | None:
    """Index of the first header containing any needle; None if absent or the header is forbidden."""
    for i, h in enumerate(hdr):
        if any(n in h for n in needles):
            return i
    return None


def _is_forbidden(h: str) -> bool:
    return any(f in h for f in FORBIDDEN_HEADERS)


def _cell(row: list[dict], idx: int | None) -> dict:
    if idx is None or idx >= len(row):
        return {"text": "", "links": [], "a_texts": []}
    return row[idx]


# --------------------------------------------------------------------------- small helpers
_CODE_RE = re.compile(r"(?<!\d)(\d{4,5})(?:\.HK)?(?!\d)", re.I)


def code5(s) -> str | None:
    """'02636.HK' / '2636' / 'symbol=02636' -> '02636'; None when no 4-5 digit code is present."""
    if s is None:
        return None
    m = re.search(r"(?<!\d)(\d{4,5})\.HK\b", str(s), re.I) or _CODE_RE.search(str(s))
    return m.group(1).zfill(5) if m else None


def ticker_of(code) -> str | None:
    """'02636' -> '2636' (TradingView HKEX:2636); '00001' -> '1'."""
    c = code5(code)
    return (c.lstrip("0") or "0") if c else None


def row_id(code) -> str | None:
    c = code5(code)
    return f"hk:{c}" if c else None


def board_of(code) -> str:
    """HKEX GEM stock codes are 08000-08999; every other code lists on the Main Board."""
    c = code5(code)
    return "gem" if c and c.startswith("08") else "main"


_DOC_DATE_RE = re.compile(r"/(20\d{2})/(\d{2})(\d{2})/\d{6,}[^/]*\.pdf", re.I)


def doc_date(url) -> str | None:
    """HKEXnews document URL '.../listconews/sehk/2026/1007/2026100700007.pdf' -> '2026-10-07'."""
    m = _DOC_DATE_RE.search(str(url or ""))
    return ic.date(f"{m.group(1)}-{m.group(2)}-{m.group(3)}") if m else None


def _age_days(day, today) -> int | None:
    """today - day in calendar days; None when either is not a YYYY-MM-DD date."""
    try:
        return (_dt.date.fromisoformat(str(today)[:10]) - _dt.date.fromisoformat(str(day)[:10])).days
    except (TypeError, ValueError):
        return None


def _hk_date(s, ref=None) -> str | None:
    """'2026/10/12' -> '2026-10-12'; 'fx at 10/13' -> 2026-10-13, the year taken from `ref` — the
    row's listing date ('YYYY-MM-DD': the year that puts the day NEAREST to it, so 'fx at 12/30' on a
    2027-01-05 listing is 2026-12-30, not a day 51 weeks later) or a bare year. An impossible day
    (2/30) is None, never a made-up string."""
    if s is None:
        return None
    txt = str(s)
    d = ic.date(txt)
    if d:
        return d
    m = re.search(r"(?<!\d)(\d{1,2})/(\d{1,2})(?!\d)", txt)
    if not m or not ref:
        return None
    mo, da = int(m.group(1)), int(m.group(2))
    try:
        anchor = _dt.date.fromisoformat(str(ref)[:10]) if len(str(ref)) >= 10 else None
        year = anchor.year if anchor else int(str(ref)[:4])
    except ValueError:
        return None
    best = None
    for y in ((year - 1, year, year + 1) if anchor else (year,)):
        try:
            cand = _dt.date(y, mo, da)
        except ValueError:
            continue
        gap = abs((cand - anchor).days) if anchor else 0
        if best is None or gap < best[0]:
            best = (gap, cand)
    return best[1].isoformat() if best else None


def _entry_fee(price, lot) -> float | None:
    """AAStocks 'Entry Fee' = price x lot x 1.010085 (HK$3,919.13 for 38.8 x 100)."""
    if price is None or lot is None:
        return None
    try:
        return round(float(price) * int(lot) * ENTRY_FEE_FACTOR, 2)
    except (TypeError, ValueError):
        return None


def _fee_top(fee, lot) -> float | None:
    """Inverse of _entry_fee: the price the entry fee was charged at (always the top of the band)."""
    try:
        return round(float(fee) / int(lot) / ENTRY_FEE_FACTOR, 3) if fee and lot else None
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _int(s) -> int | None:
    v = ic.num(s)
    if v is None:
        return None
    try:
        return int(round(v))
    except (OverflowError, ValueError):
        return None


def _pct_value(s) -> float | None:
    """'10.0%' -> 10.0 (ipo_common.num already drops the % sign)."""
    return ic.num(s)


# AAStocks industry words that ipo_common.gics() does not know (kept small; gics() goes first).
_HK_INDUSTRY = (
    ("Information Technology", r"smart ?phone|handset|mobile phone|telecom(?:munication)? equipment|electronic|"
                               r"comput|chip\b"),
    ("Communication Services", r"telecom(?:munication)? service|media|advertis|gaming|game|internet|social"),
    ("Consumer Discretionary", r"catering|restaurant|hotel|travel|tourism|apparel|footwear|jewel|auto|car dealer|e-commerce|retail|education|toy|home appliance"),
    ("Consumer Staples", r"tea\b|liquor|beverage|dairy|supermarket|food|tobacco|agricultur"),
    ("Health Care", r"pharma|biotech|hospital|medical|health|clinic|drug"),
    ("Financials", r"securities|brokerage|bank|insurance|asset management|fintech|lending"),
    ("Real Estate", r"property|real estate|reit"),
    ("Industrials", r"machinery|construction|engineering|shipping|airline|logistics|robot|industrial|aerospace|defen[cs]e|railway"),
    ("Materials", r"gold|mining|metal|material|chemical|steel|cement|paper|packaging|rare earth|lithium"),
    ("Energy", r"\boil\b|coal|gas exploration|petroleum|energy equipment"),
    ("Utilities", r"electricity|power generation|water supply|gas supply|utilit"),
)
_HK_INDUSTRY_RES = tuple((sec, re.compile(pat, re.I)) for sec, pat in _HK_INDUSTRY)


def sector_of(industry, name=None) -> str:
    """gics(text=Industry) first; then the AAStocks vocabulary above; then the name; else 'Other'."""
    if industry:
        s = ic.gics(text=industry)
        if s != "Other":
            return s
        for sec, rx in _HK_INDUSTRY_RES:
            if rx.search(str(industry)):
                return sec
    if name:
        s = ic.gics(text=name)
        if s != "Other":
            return s
        for sec, rx in _HK_INDUSTRY_RES:          # short AAStocks names: "RA MATERIALS", "MECH-MIND ROBOT"
            if rx.search(str(name)):
                return sec
    return "Other"


def _name_code(cell: dict) -> tuple[str | None, str | None]:
    """AAStocks Name/Code cell -> (short name, 5-digit code). Badges ('Sink Below Listing Price') dropped."""
    code = code5(cell["text"]) or next((code5(l) for l in cell["links"] if code5(l)), None)
    name = None
    for a in cell["a_texts"]:
        if a and not re.fullmatch(r"\d{4,5}(?:\.HK)?", a, re.I):
            name = a
            break
    if not name:
        head = cell["text"].split(" | ")[0]
        head = re.sub(r"\d{4,5}\.HK.*$", "", head, flags=re.I)
        name = _ws(head) or None
    return name, code


def _tracker_url(cell: dict, code) -> str | None:
    for l in cell["links"]:
        if "company-summary" in l:
            return urllib.parse.urljoin(AASTOCKS, l.split("#")[0])
    if code:
        return f"{AASTOCKS}/en/stocks/market/ipo/upcomingipo/company-summary?symbol={code}"
    return None


def _status_by_dates(dates: dict, today: str, floor: str | None = None) -> tuple[str, str]:
    """(status, status_native) for an AAStocks row. Open while close >= today; closed after; allotted on/after
    the grey/allotment day; listed on/after the listing date. `floor` raises the minimum (grey page = closed)."""
    rank = {"open": 0, "closed": 1, "allotted": 2, "listed": 3}
    native = {"open": "Application open", "closed": "Application closed",
              "allotted": "Allotment results", "listed": "Listed"}
    st = "open"
    if dates.get("list") and dates["list"] <= today:
        st = "listed"
    elif (dates.get("allot") and dates["allot"] <= today) or (dates.get("grey") and dates["grey"] <= today):
        st = "allotted"
    elif dates.get("close") and dates["close"] < today:
        st = "closed"
    if floor and rank.get(floor, -1) > rank[st]:
        st = floor
    return st, native[st]


def _demand(oversub, one_lot, applied) -> dict | None:
    if oversub is None and one_lot is None and applied is None:
        return None
    return {"oversub_x": oversub, "one_lot_success_pct": one_lot, "inst_competition_x": None,
            "public_competition_x": None, "lockup_commit_pct": None, "lottery_rate_pct": None,
            "applied_lots_for_one": applied, "source": "AAStocks"}


def _base_row(code, name, **kw) -> dict:
    kw.setdefault("board", board_of(code))
    return ic.new_row(id=row_id(code), name=name, ticker=ticker_of(code),
                      tv_symbol=ic.tv_symbol(EXCHANGE, code5(code)), market=MARKET, cc=CC,
                      exchange=EXCHANGE, currency=CCY, **kw)


def _skip(reason: str):
    last_run["skipped"] += 1
    last_run.setdefault("skip_reasons", []).append(reason)


# --------------------------------------------------------------------------- AAStocks parsers (pure)
def parse_upcoming(html: str, today: str) -> list[dict]:
    """AAStocks 'Upcoming IPO' table -> rows (status by dates: open / closed / allotted / listed)."""
    today = ic.today_str(today)
    found = find_table(tables_in(html), must=("name", "code", "entry fee", "closing date"))
    if not found:
        return []
    hdr, rows = found
    ci = {
        "name": _col(hdr, "name"), "industry": _col(hdr, "industry"), "price": _col(hdr, "offer price"),
        "lot": _col(hdr, "lot size"), "fee": _col(hdr, "entry fee"), "close": _col(hdr, "closing date"),
        "grey": _col(hdr, "grey market date"), "list": _col(hdr, "listing date"),
    }
    out = []
    for r in rows:
        try:
            name, code = _name_code(_cell(r, ci["name"]))
            if not code or not name:
                _skip("upcoming: no code/name")
                continue
            lo, hi = ic.rng(_cell(r, ci["price"])["text"])
            lot = _int(_cell(r, ci["lot"])["text"])
            fee = ic.money(_cell(r, ci["fee"])["text"])
            issue = None
            top = _fee_top(fee, lot)
            if lo is not None and lo == hi and top is not None and top > hi * 1.002:
                # one number below the entry-fee price = the band collapsed to the fixed offer price
                issue, lo, hi = hi, None, top
            d_list = _hk_date(_cell(r, ci["list"])["text"])
            ref_year = d_list                      # full date: a year-less day resolves NEAREST to it
            d_close = _hk_date(_cell(r, ci["close"])["text"], ref_year)
            d_grey = _hk_date(_cell(r, ci["grey"])["text"], ref_year)
            dates = {"close": d_close, "grey": d_grey, "allot": d_grey, "list": d_list}
            status, native = _status_by_dates(dates, today)
            industry = _cell(r, ci["industry"])["text"] or None
            if fee is None and hi is not None and lot:
                fee = _entry_fee(hi, lot)
            out.append(_base_row(
                code, name, industry=industry, sector=sector_of(industry, name),
                status=status, status_native=native,
                date_precision="day" if (d_list or d_close) else "tbd", dates=dates,
                price_lo=lo, price_hi=hi, issue_price=issue,
                lot_size=lot, lot_cost_lc=fee,
                is_spac=_is_spac(name), is_reit=ic.is_reit_name(name),
                urls={"tracker": _tracker_url(_cell(r, ci["name"]), code)}, sources=[SOURCE["id"]]))
        except Exception as e:          # never raise on a malformed row
            _skip(f"upcoming: {type(e).__name__}: {e}")
    return out


def parse_greymarket(html: str, today: str) -> list[dict]:
    """AAStocks 'Grey Market' table -> rows. Demand numbers only; the grey-market price is never read."""
    today = ic.today_str(today)
    found = find_table(tables_in(html), must=("name", "code", "over-sub", "grey market date"))
    if not found:
        return []
    hdr, rows = found
    ci = {
        "name": _col(hdr, "name"), "industry": _col(hdr, "industry"),
        "price": _col(hdr, "listing price", "offer price"),
        "oversub": _col(hdr, "over-sub"), "one_lot": _col(hdr, "one lot success"),
        "applied": _col(hdr, "applied lots"), "grey": _col(hdr, "grey market date"), "list": _col(hdr, "listing date"),
    }
    # safety: a column we want must not be a forbidden one (header drift could rename things)
    for k in ("price", "oversub", "one_lot", "applied"):
        if ci[k] is not None and _is_forbidden(hdr[ci[k]]):
            ci[k] = None
    out = []
    for r in rows:
        try:
            name, code = _name_code(_cell(r, ci["name"]))
            if not code or not name:
                _skip("grey: no code/name")
                continue
            d_list = _hk_date(_cell(r, ci["list"])["text"])
            ref_year = d_list                      # full date: a year-less day resolves NEAREST to it
            d_grey = _hk_date(_cell(r, ci["grey"])["text"], ref_year)
            price_txt = _cell(r, ci["price"])["text"]
            issue = None
            fix_day = None
            if re.search(r"\bfx\b|fix", price_txt, re.I):
                fix_day = _hk_date(price_txt, ref_year)
            else:
                lo, hi = ic.rng(price_txt)
                issue = hi if (lo is not None and lo == hi) else None
            # NOT dates.priced: the shared ladder reads priced <= today as "allotted" (see module doc)
            dates = {"grey": d_grey, "allot": d_grey, "list": d_list}
            status, native = _status_by_dates(dates, today, floor="closed")
            if status == "closed" and issue is None and fix_day:
                native = f"{native} · price fixing {fix_day}"
            industry = _cell(r, ci["industry"])["text"] or None
            out.append(_base_row(
                code, name, industry=industry, sector=sector_of(industry, name),
                status=status, status_native=native,
                date_precision="day" if (d_list or d_grey) else "tbd", dates=dates,
                issue_price=issue,
                demand=_demand(ic.num(_cell(r, ci["oversub"])["text"]),
                               _pct_value(_cell(r, ci["one_lot"])["text"]),
                               _int(_cell(r, ci["applied"])["text"])),
                is_spac=_is_spac(name), is_reit=ic.is_reit_name(name),
                urls={"tracker": _tracker_url(_cell(r, ci["name"]), code)}, sources=[SOURCE["id"]]))
        except Exception as e:
            _skip(f"grey: {type(e).__name__}: {e}")
    return out


def parse_listed(html: str, today: str, hkd_per_usd=None) -> list[dict]:
    """AAStocks 'Listed IPOs' table -> listed rows. 'Last', '% Chg. on Debut', 'Acc. % Chg.' are never read;
    `listing` stays None (TradingView fills it in build_ipo). Market Cap(B) -> mcap_usd when a rate is given."""
    today = ic.today_str(today)
    found = find_table(tables_in(html), must=("name", "code", "listing date", "lot size", "offer price"))
    if not found:
        return []
    hdr, rows = found
    ci = {
        "name": _col(hdr, "name"), "list": _col(hdr, "listing date"), "lot": _col(hdr, "lot size"),
        "mcap": _col(hdr, "market cap"), "offer": _col(hdr, "offer price"), "lprice": _col(hdr, "listing price"),
        "oversub": _col(hdr, "over-sub"), "applied": _col(hdr, "applied lots"), "one_lot": _col(hdr, "one lot success"),
    }
    for k in ("offer", "lprice", "mcap", "oversub", "applied", "one_lot"):
        if ci[k] is not None and _is_forbidden(hdr[ci[k]]):
            ci[k] = None
    out = []
    for r in rows:
        try:
            name, code = _name_code(_cell(r, ci["name"]))
            if not code or not name:
                _skip("listed: no code/name (footnote row?)")
                continue
            d_list = _hk_date(_cell(r, ci["list"])["text"])
            lot = _int(_cell(r, ci["lot"])["text"])
            lo, hi = ic.rng(_cell(r, ci["offer"])["text"])
            issue = hi if (lo is not None and lo == hi) else None
            if issue is None:
                l2, h2 = ic.rng(_cell(r, ci["lprice"])["text"])
                issue = h2 if (l2 is not None and l2 == h2) else None
            mcap_usd = None
            mlo, mhi = ic.rng(_cell(r, ci["mcap"])["text"])
            if mlo is not None and hkd_per_usd:
                mcap_usd = round((mlo + mhi) / 2 * 1e9 / float(hkd_per_usd), 0)
            dates = {"list": d_list}
            status = "listed" if (d_list is None or d_list <= today) else "allotted"
            out.append(_base_row(
                code, name, sector=sector_of(None, name),
                status=status, status_native="Listed" if status == "listed" else "Listing pending",
                date_precision="day" if d_list else "tbd", dates=dates,
                price_lo=lo if (lo is not None and lo != hi) else None,
                price_hi=hi if (lo is not None and lo != hi) else None,
                issue_price=issue, lot_size=lot, lot_cost_lc=_entry_fee(issue, lot), mcap_usd=mcap_usd,
                demand=_demand(ic.num(_cell(r, ci["oversub"])["text"]),
                               _pct_value(_cell(r, ci["one_lot"])["text"]),
                               _int(_cell(r, ci["applied"])["text"])),
                is_spac=_is_spac(name), is_reit=ic.is_reit_name(name),
                urls={"tracker": _tracker_url(_cell(r, ci["name"]), code)}, sources=[SOURCE["id"]]))
        except Exception as e:
            _skip(f"listed: {type(e).__name__}: {e}")
    return out


def _is_spac(name) -> bool:
    n = str(name or "")
    return ic.is_spac_name(n) or bool(re.search(r"(?:-|\s)Z$", n))     # HKEX marker "Z" = Chapter 18B SPAC


# --------------------------------------------------------------------------- HKEXnews parsers (pure)
def parse_hkexnews(html: str, board: str = "main") -> list[dict]:
    """www2 New Listing Information table -> rows with official PDF links. Status: allotted when an allotment
    results PDF exists, else approved (prospectus out; listing date unknown -> tbd). dates.approved /
    dates.allot = publication day of the prospectus / allotment PDF (from the document URL); the newest
    document day of each row goes to last_run["doc_newest"] for fetch()'s stale check."""
    board = "gem" if str(board).lower().startswith("g") else "main"
    found = find_table(tables_in(html), must=("stock code", "stock name"))
    if not found:
        return []
    hdr, rows = found
    ci = {"code": _col(hdr, "stock code"), "name": _col(hdr, "stock name"),
          "ann": _col(hdr, "announcement"), "pros": _col(hdr, "prospectus"), "allot": _col(hdr, "allotment")}
    page_url = URL_HKEX_GEM if board == "gem" else URL_HKEX_MAIN
    out = []
    for r in rows:
        try:
            code = code5(_cell(r, ci["code"])["text"])
            name = _ws(_cell(r, ci["name"])["text"].replace(" | ", " ").rstrip("| ").strip())
            if not code or not name or "no record" in name.lower():
                _skip("hkexnews: no code/name")
                continue
            pros = _cell(r, ci["pros"])["links"]
            allot = _cell(r, ci["allot"])["links"]
            ann = _cell(r, ci["ann"])["links"]
            official = (allot or pros or ann or [page_url])[0]
            d_pros = min((d for d in map(doc_date, pros) if d), default=None)
            d_allot = max((d for d in map(doc_date, allot) if d), default=None)
            newest = max((d for d in map(doc_date, pros + allot + ann) if d), default=None)
            if newest:
                last_run.setdefault("doc_newest", {})[row_id(code)] = newest
            if allot:
                status, native = "allotted", "Allotment results published"
            elif pros:
                status, native = "approved", "Prospectus published"
            else:
                status, native = "approved", "New listing announcement"
            out.append(_base_row(
                code, name, board=board, sector=ic.gics(text=name), status=status, status_native=native,
                date_precision="tbd", dates={"approved": d_pros, "allot": d_allot},
                is_spac=_is_spac(name), is_reit=ic.is_reit_name(name),
                urls={"official": official}, sources=[SOURCE_HKEXNEWS["id"]]))
        except Exception as e:
            _skip(f"hkexnews: {type(e).__name__}: {e}")
    return out


def hkexnews_updated(html: str) -> str | None:
    """'Updated: 09 Oct 2026' stamp on the www2 page -> 'YYYY-MM-DD'."""
    m = re.search(r"Updated:\s*([0-9]{1,2}\s+[A-Za-z]{3,9}\s+\d{4})", html or "")
    return ic.date(m.group(1)) if m else None


def parse_allotment_widget(text: str) -> list[dict]:
    """noncms_ipo_index.json -> its 'ipo' items (keys unknown until the array is non-empty; logged then).
    Each item is normalised to {code, name, url, raw}; items without a recognisable code keep code None."""
    try:
        data = json.loads((text or "").lstrip("﻿").strip() or "{}")
    except ValueError:
        return []
    items = data.get("ipo") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return []
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        keys = sorted(it.keys())
        if last_run.get("allot_widget_keys") is None:
            last_run["allot_widget_keys"] = keys
            print(f"[ipo_src_hk] allotment widget item keys: {keys}", file=sys.stderr)
        code = None
        for k, v in it.items():
            if re.search(r"code|stock|symbol|sym", k, re.I) and code5(v):
                code = code5(v)
                break
        if code is None:
            code = next((code5(v) for v in it.values() if isinstance(v, str) and code5(v)), None)
        name = next((str(v) for k, v in it.items() if re.search(r"name|title|company|issuer", k, re.I) and v), None)
        url = next((str(v) for k, v in it.items()
                    if isinstance(v, str) and re.search(r"\.pdf$|^https?://|^/", v.strip(), re.I)), None)
        if url and url.startswith("/"):
            url = urllib.parse.urljoin("https://www.hkexnews.hk", url)
        out.append({"code": code, "name": name, "url": url, "raw": it})
    return out


# --------------------------------------------------------------------------- merge
_RANK = {"filed": 0, "approved": 1, "open": 2, "closed": 3, "allotted": 4, "listed": 5}


def merge_rows(rows: list[dict]) -> list[dict]:
    """One row per stock code. Official (hkexnews) beats tracker for name / urls.official; otherwise the
    first non-null value wins in the order given (upcoming, grey, listed, hkexnews); status = most
    advanced (terminal listed kept); dates / urls / sources are unioned."""
    by_code: dict[str, dict] = {}
    order: list[str] = []
    for r in rows:
        key = r.get("id")
        if not key:
            continue
        if key not in by_code:
            by_code[key] = r
            order.append(key)
            continue
        m = by_code[key]
        official = SOURCE_HKEXNEWS["id"] in (r.get("sources") or [])
        for k, v in r.items():
            if k in ("dates", "urls", "sources", "updated", "status", "status_native", "name", "demand"):
                continue
            if m.get(k) in (None, "Other", [], False) and v not in (None, "Other", [], False):
                m[k] = v
        if official and r.get("name"):
            m["name"] = r["name"]
        elif not m.get("name"):
            m["name"] = r.get("name")
        if official and r.get("board"):
            m["board"] = r["board"]                 # the HKEXnews page (Main Board / GEM) is authoritative
        for dk, dv in (r.get("dates") or {}).items():
            if dv and (not m["dates"].get(dk) or (official and dk == "allot")):
                m["dates"][dk] = dv                 # the official allotment day beats the grey-date inference
        for uk, uv in (r.get("urls") or {}).items():
            if uv and (not m["urls"].get(uk) or (official and uk == "official")):
                m["urls"][uk] = uv
        if r.get("demand"):
            if not m.get("demand"):
                m["demand"] = r["demand"]
            else:
                for dk, dv in r["demand"].items():
                    if m["demand"].get(dk) is None and dv is not None:
                        m["demand"][dk] = dv
        for s in r.get("sources") or []:
            if s not in m["sources"]:
                m["sources"].append(s)
        if _RANK.get(r.get("status"), -1) > _RANK.get(m.get("status"), -1):
            m["status"], m["status_native"] = r["status"], r.get("status_native")
        elif r.get("status") == m.get("status") and len(r.get("status_native") or "") > len(m.get("status_native") or ""):
            m["status_native"] = r["status_native"]   # same stage: keep the wording that says more
        if m.get("date_precision") == "tbd" and r.get("date_precision") == "day":
            m["date_precision"] = "day"
    for m in by_code.values():
        d = m["dates"]
        # an HK public offer opens the morning its prospectus is published (only asserted with a close date)
        if not d.get("open") and d.get("approved") and d.get("close") and d["approved"] <= d["close"]:
            d["open"] = d["approved"]
    return [by_code[k] for k in order]


def carry_band(rows: list[dict], prev_rows: list[dict]) -> int:
    """Refill price_lo / price_hi from the previous snapshot's row for the same code when today's pages no
    longer show the band (the upcoming page collapses it once the price is fixed; the listed page never has
    it). Guards: the previous band is a real range; today's top, if any, equals it; today's issue price sits
    in [0.9 x lo, hi] (HK allows a downward price adjustment of at most 10%). Returns the rows refilled."""
    prev = {r.get("id"): r for r in (prev_rows or []) if isinstance(r, dict)}
    n = 0
    for r in rows:
        p = prev.get(r.get("id"))
        if not p or r.get("price_lo") is not None:
            continue
        plo, phi = p.get("price_lo"), p.get("price_hi")
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (plo, phi)) or not plo < phi:
            continue
        if r.get("price_hi") is not None and abs(r["price_hi"] - phi) > 1e-9:
            continue
        ip = r.get("issue_price")
        if ip is not None and not (plo * 0.9 - 1e-9 <= ip <= phi + 1e-9):
            continue
        r["price_lo"], r["price_hi"] = plo, phi
        n += 1
    return n


# --------------------------------------------------------------------------- I/O
def _prev_rows() -> list[dict]:
    """Rows of this source's previous snapshot (data/ipo/aastocks.json, written by fetch_ipo); [] if none."""
    try:
        snap = ic.read_snapshot(SOURCE["id"], max_age_days=PREV_SNAPSHOT_DAYS)
        return (snap or {}).get("rows") or []
    except Exception:                  # the carry-forward is a nicety, never a failure
        return []


def _get_text(http, url, cache_key, feed):
    """One GET; records the feed's status in last_run; returns text or None (never raises)."""
    try:
        resp = http.get(url, cache=cache_key, ttl_h=None)
    except ic.IpoFetchError as e:
        last_run["feeds"][feed] = {"status": "failed", "error": str(e)[:200], "rows": 0}
        last_run["errors"].append(f"{feed}: {e}")
        return None
    if not resp.ok or not resp.text.strip():
        last_run["feeds"][feed] = {"status": "failed", "error": f"HTTP {resp.status}", "rows": 0}
        last_run["errors"].append(f"{feed}: HTTP {resp.status}")
        return None
    last_run["feeds"][feed] = {"status": "ok", "error": None, "rows": 0, "fetched_at": resp.fetched_at,
                               "from_cache": resp.from_cache}
    return resp.text


def fetch(http, today) -> list[dict]:
    """All six feeds -> merged §5 rows. A failed feed is logged and skipped; IpoFetchError only when all fail."""
    global last_run
    last_run = {"skipped": 0, "feeds": {}, "errors": [], "allot_widget_keys": None,
                "doc_newest": {}, "stale_dropped": [], "old_dropped": 0, "band_carried": 0}
    today = ic.today_str(today)
    fx = ic.fx_per_usd(CCY)
    rows: list[dict] = []

    def run(feed, url, key, fn):
        text = _get_text(http, url, key, feed)
        if text is None:
            return
        try:
            got = fn(text)
        except Exception as e:           # a parser must never take the run down
            last_run["feeds"][feed].update(status="failed", error=f"parse: {type(e).__name__}: {e}")
            last_run["errors"].append(f"{feed}: parse {e}")
            return
        last_run["feeds"][feed]["rows"] = len(got)
        rows.extend(got)

    run("aastocks_upcoming", URL_UPCOMING, ("aastocks", "upcoming", "html"), lambda t: parse_upcoming(t, today))
    run("aastocks_grey", URL_GREY, ("aastocks", "greymarket", "html"), lambda t: parse_greymarket(t, today))
    run("aastocks_listed", URL_LISTED, ("aastocks", "listed", "html"), lambda t: parse_listed(t, today, fx))
    run("hkexnews_main", URL_HKEX_MAIN, ("hkexnews", "main_board", "html"), lambda t: parse_hkexnews(t, "main"))
    run("hkexnews_gem", URL_HKEX_GEM, ("hkexnews", "gem", "html"), lambda t: parse_hkexnews(t, "gem"))

    widget_text = _get_text(http, URL_HKEX_ALLOT, ("hkexnews", "allot_widget", "json"), "hkexnews_allot_widget")
    widget = parse_allotment_widget(widget_text) if widget_text else []
    if widget_text is not None:
        last_run["feeds"]["hkexnews_allot_widget"]["rows"] = len(widget)

    merged = merge_rows(rows)
    by_id = {r["id"]: r for r in merged}
    for it in widget:                   # allotment PDFs from the widget -> urls.official (official beats tracker)
        rid = row_id(it.get("code"))
        if rid in by_id and it.get("url"):
            by_id[rid]["urls"]["official"] = it["url"]
            if SOURCE_HKEXNEWS["id"] not in by_id[rid]["sources"]:
                by_id[rid]["sources"].append(SOURCE_HKEXNEWS["id"])
    last_run["band_carried"] = carry_band(merged, _prev_rows())
    kept = []
    for r in merged:
        newest = last_run["doc_newest"].get(r["id"])
        age = _age_days(newest, today) if newest else None
        if r["sources"] == [SOURCE_HKEXNEWS["id"]] and age is not None and age > STALE_DAYS:
            last_run["stale_dropped"].append(f"{r['id']} {r['name']} ({r['status_native']}, newest doc {newest})")
            continue                    # official table only, nothing new for 3 weeks -> not a live deal
        ic.derive_status(r, today)
        r["next_event"] = ic.next_event(r, today)
        l_age = _age_days(r["dates"].get("list"), today) if r["status"] == "listed" else None
        if l_age is not None and l_age > LISTED_KEEP_DAYS:
            last_run["old_dropped"] += 1
            continue
        kept.append(r)
    merged = kept
    ok_feeds = [f for f, v in last_run["feeds"].items() if v.get("status") == "ok"]
    if not ok_feeds:
        raise ic.IpoFetchError("ipo_src_hk: every feed failed: " + "; ".join(last_run["errors"]))
    return merged


if __name__ == "__main__":
    # python3 pipeline/ipo_src_hk.py [--offline] [--no-retry]   (6 GETs live; --offline = newest raw archive, 0 requests)
    http = ic.Http(offline="--offline" in sys.argv, retries=0 if "--no-retry" in sys.argv else 1, max_requests=8)
    out = fetch(http, ic.today_str())
    by_status: dict = {}
    for row in out:
        by_status[row["status"]] = by_status.get(row["status"], 0) + 1
    bad = sum(1 for row in out if ic.validate_row(row))
    print(f"{len(out)} rows · requests={http.n_requests} · skipped={last_run['skipped']} · "
          f"stale_dropped={len(last_run['stale_dropped'])} · old_dropped={last_run['old_dropped']} · "
          f"band_carried={last_run['band_carried']} · "
          f"contract_problems={bad} · {by_status}")
    for f, v in last_run["feeds"].items():
        print(f"  {f:24} {v['status']:7} rows={v['rows']:3} {v.get('error') or ''}")
    for line in last_run["stale_dropped"]:
        print(f"  stale: {line}")
    for line in last_run.get("skip_reasons", [])[:8]:
        print(f"  skip: {line}")
    print(f"  allotment widget item keys: {last_run['allot_widget_keys']}")
    if out:
        live = next((row for row in out if row["status"] != "listed"), out[0])
        print(json.dumps(live, ensure_ascii=False, indent=1))
