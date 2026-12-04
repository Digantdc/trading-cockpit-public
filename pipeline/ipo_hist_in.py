"""IPO history — India (NSE mainboard + NSE Emerge SME, BSE mainboard + BSE SME): every IPO listed since a date.

Lane H-B of the IPO monitor v2 (state/briefs/ipo-v2-filters-history.md, history data contract).
Stdlib + ipo_common + the live module ipo_src_in (NSE cookie handshake, past-issues endpoint, detail
parser, name normaliser — reused, never edited). Official exchange endpoints only: never Chittorgarh.

SOURCES (read 2026-10-16)
  1. NSE /api/public-past-issues (after the Akamai cookie handshake on the IPO page) — ONE reply holds
     every public issue since 2003 (1,477 rows that day): company · symbol · securityType (EQ / BE
     mainboard, SME = NSE Emerge, RR = REIT, IV = InvIT; DEBT, N0, Z9 … are bonds and are skipped) ·
     issuePrice · priceRange · ipoStartDate / ipoEndDate · listingDate (DD-MON-YYYY). A date-ranged call
     (?from_date=&to_date=&security_type=all, filtered on the OPENING day) returned a subset of it.
     Rows listed per year that day (EQ + BE): 2021 62 · 2022 37 · 2023 56 · 2024 87 · 2025 101.
  2. BSE IPO tracker (api.bseindia.com, the JSON behind bseindia.com/publicissue.html), one call per
     year and board:  /BseIndiaAPI/api/MoreCompanyN/w?Fromdt=<year>&company=&flag=<1|2>&type=2
     flag 1 = IPOs on the BSE main board, flag 2 = IPOs on the BSE SME segment. Fields: CompanyName ·
     IssuePrice · ListedOn · ListingDayClose · ListingDayGain (₹) · IMAGE (the BSE quote URL, whose last
     two path parts are the scrip id and the 6-digit scrip code). /IPOTrackerN/w?Fromdt=<year> gives the
     year's totals (2021: 91 = 64 main board + 27 SME; 2024: 90 main board + 68 SME).
     -> day1_ret = ListingDayClose ÷ IssuePrice − 1 (BSE's first-day close), day1_src "exchange".
     BSE SME issues are not on NSE (the two SME platforms are separate): they come ONLY from this
     official list, as exchange BSE · board sme · ticker = the BSE scrip id · tv_symbol BSE:<scrip id>.
  3. NSE /api/ipo-detail?symbol=&series= (one call per issue, parsed by ipo_src_in.parse_nse_detail) for
     the issue size, the book-running lead managers and NSE's basic industry. ~1,050 issues since 2021
     do not fit one run's budget, so every parsed answer is kept in DETAIL_CACHE
     (data/ipo_history/cache/in_nse_detail.json; facts only, no raw copy) and the next run asks only
     for what is missing: main board first, newest first, then SME. A detail that will not load is
     tried again on later runs, three times in all.
JOIN  NSE symbol == BSE scrip id (the IMAGE slug; 86 of 90 main-board IPOs of 2024), else the
  normalised company name (ipo_src_in.norm_name) within 5 days of the listing. NSE keys its past-issue
  list by htmSym, so a company's later bond issue REPLACES its IPO row (NTPC Green, Northern Arc, Afcons,
  Akme 2024: only an N0 bond row is left). A BSE main-board IPO whose scrip id is such an htmSym is put
  back as an NSE row (recover_from_bse; exchange NSE, series EQ for the detail call).
DEAL SIZE  from NSE's "Issue Size" text, brackets (anchor / market-maker / employee portions) removed:
  each leg (fresh issue, offer for sale) is its "Rs. X million / crore / lakh" amount, else its share
  count × the issue price; no leg words -> the whole text the same way ("Initial Public offer
  aggregating upto Rs. 25,000 million"; SME "… of 6,80,800 Equity Shares"). Still nothing -> the SME
  demand graph's totalIssueSize (shares) × price. Unknown -> None (BSE-only SME rows always: no size).
  "Rs. 7450 million Equity Shares" is shares WORTH Rs. 7,450 million, not a count (4 issues of 1,078 on
  2026-10-20 — read as a count they came out at $8–63 bn), and a later leg written "2500 million Equity
  Shares" in such a text is rupees too. Older checkpoint rows take a parser fix through --resize (no
  network; the nightly --recent window never revisits them). build_ipo_history.py blanks any size over
  10× the company's value at its offer price.
ROW  id "in:<SYMBOL>" (the live feed's id) · ticker · tv_symbol NSE:<sym> (TradingView spelling via
  ipo_common.tv_symbol) or BSE:<scrip id> · exchange NSE | BSE · board main | sme · currency INR ·
  is_reit for REIT / InvIT units · sector: the Cockpit universe (data/universe.csv, TradingView
  sectors) by symbol, else NSE's basic industry through IN_INDUSTRY_RULES, else ipo_common.gics on the
  name · industry = NSE's basic industry · lead_managers from the detail · mcap_usd None (no post-issue
  share count in these feeds) · name_en None (names are English already).
  NSE-only SME issues have no official first-day price here: day1 None (the builder reads TradingView).

fetch(since, until, budget): 1 handshake + 1 past-issues call + 2 BSE calls a year, the rest of the
budget on details. Run:  python3 pipeline/ipo_hist_in.py [--since] [--until] [--budget 400] [--out f]
                         python3 pipeline/ipo_hist_in.py --resize    # re-parse the checkpoint's sizes, no network
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import sys
from html import unescape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ipo_common as ic  # noqa: E402
import ipo_src_in as si  # noqa: E402

SOURCE = {
    "id": "nse_bse_hist",
    "label": "NSE past issues + issue details · BSE IPO tracker (listing-day close)",
    "url": "https://www.nseindia.com/market-data/all-upcoming-issues-ipo",
    "market": "India",
}

NSE_PAST = si.NSE_PAST
NSE_DETAIL = si.NSE_DETAIL
BSE_API = "https://api.bseindia.com/BseIndiaAPI/api"
BSE_LIST = BSE_API + "/MoreCompanyN/w?Fromdt={year}&company=&flag={flag}&type=2"
BSE_HEADERS = {"Referer": "https://www.bseindia.com/", "Origin": "https://www.bseindia.com",
               "Accept": "application/json, text/plain, */*"}
BSE_FLAGS = {1: "main", 2: "sme"}
NSE_TYPES = {"EQ": "main", "BE": "main", "SME": "sme", "RR": "main", "IV": "main"}
MIN_GAP_S = 2.0
DETAIL_MAX_TRIES = 3
LIST_RESERVE = 4               # requests kept back from the detail walk (re-handshakes)
MARKET, CC, CCY = "India", "IN", "INR"

COLS = ("id", "ticker", "tv_symbol", "name", "name_en", "market", "cc", "exchange", "board", "sector",
        "industry", "list_date", "currency", "issue_price", "deal_size_lc", "deal_size_usd", "mcap_usd",
        "is_spac", "is_reit", "lead_managers", "day1_ret", "day1_src", "last", "last_asof", "since_ret",
        "trading")

LAST_RUN: dict = {}
ROOT = Path(__file__).resolve().parent.parent
UNIVERSE_CSV = ROOT / "data" / "universe.csv"
DETAIL_CACHE = ROOT / "data" / "ipo_history" / "cache" / "in_nse_detail.json"

# NSE basic industry -> GICS-11, first match wins (checked before ipo_common.gics, which reads
# "Packaged Foods" as Materials and "Telecom - Equipment" as Communication Services)
_CS, _CD, _EN, _FI, _HC, _IN, _IT, _MA, _RE, _UT, _CO = (
    "Consumer Staples", "Consumer Discretionary", "Energy", "Financials", "Health Care", "Industrials",
    "Information Technology", "Materials", "Real Estate", "Utilities", "Communication Services")
IN_INDUSTRY_RULES = tuple((sec, re.compile(pat, re.I)) for sec, pat in (
    (_RE, r"real estate|\breits?\b|residential|commercial projects"),
    (_HC, r"pharma|hospital|health ?care|diagnostic|medical|biotech|drug"),
    (_FI, r"\bbank|nbfc|financ|insurance|asset management|broking|stockbroking|capital market|"
          r"exchange and data|depositor|microfinance|investment company|holding company"),
    (_IT, r"telecom\s*-\s*equipment|electronic component|semiconductor|computer|software|it enabled|"
          r"\bit\b.*services|data processing|electronics manufacturing"),
    (_CO, r"telecom\s*-\s*(?:cellular|services)|telecom services|media|entertainment|broadcast|advertis|"
          r"film|print|publishing|digital entertainment"),
    (_UT, r"power generation|power distribution|power transmission|integrated power|electric utilit|"
          r"gas distribution|water supply|renewable energy|solar"),
    (_EN, r"\boil\b|petroleum|refiner|\bcoal\b|lpg|\bgas\b"),
    (_CS, r"packaged food|\bfood|beverage|dairy|edible oil|\btea\b|coffee|sugar|agricultur|personal care|"
          r"household products|fmcg|tobacco|breweries|distiller|meat|poultry|seafood|aquaculture"),
    (_CD, r"auto(?:mobile|motive)? ?(?:components|parts|ancillar|dealer)|automobile|two wheelers|passenger cars|"
          r"tyres|retail|restaurant|hotel|resort|leisure|textile|garment|apparel|footwear|jewel|"
          r"consumer durables|household appliances|furniture|education|travel|tour|amusement"),
    (_MA, r"paint|pigment|chemical|fertili[sz]|pesticide|agrochemical|cement|steel|\biron\b|aluminium|"
          r"copper|metal|mining|minerals|paper|plastic products|packaging|glass|ceramic"),
    (_IN, r"construction|engineering|capital goods|industrial|electrical equipment|cables|logistics|"
          r"transport|shipping|airline|airport|railway|defen[cs]e|aerospace|commercial services|"
          r"business services|staffing|consulting|road|port|e-learning|trading"),
))


# --------------------------------------------------------------------------- small helpers
def new_hist_row(**kw) -> dict:
    """A row with every contract key (None / False / [] defaults). Unknown keys raise TypeError."""
    row = {k: None for k in COLS}
    row.update(is_spac=False, is_reit=False, lead_managers=[])
    for k, v in kw.items():
        if k not in row:
            raise TypeError(f"not a history column: {k}")
        row[k] = v
    return row


def _s(v) -> str:
    return "" if v is None else str(v).strip()


_UNIVERSE: dict | None = None


def universe(path=None) -> dict:
    """{'RAILTEL': {'name','sector','industry'}} for the India rows of data/universe.csv (read once)."""
    global _UNIVERSE
    if _UNIVERSE is not None and path is None:
        return _UNIVERSE
    out = {}
    try:
        with open(path or UNIVERSE_CSV, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r.get("region") != MARKET:
                    continue
                code = (r.get("symbol") or "").rsplit(".", 1)[0].upper()
                sec = (r.get("sector") or "").strip()
                out[code] = {"name": (r.get("name") or "").strip() or None,
                             "sector": sec if sec in ic.SECTORS else None,
                             "industry": (r.get("industry") or "").strip() or None}
    except OSError:
        out = {}
    if path is None:
        _UNIVERSE = out
    return out


def sector_of(industry: str | None, name: str | None) -> str:
    t = _s(industry)
    if t:
        for sec, rx in IN_INDUSTRY_RULES:
            if rx.search(t):
                return sec
        g = ic.gics(text=t)
        if g != "Other":
            return g
    return ic.gics(text=_s(name)) if name else "Other"


# --------------------------------------------------------------------------- parse (pure)
def parse_past(payload, since: str, until: str, stats: dict | None = None) -> list[dict]:
    """NSE public-past-issues -> [{symbol, name, board, type, issue_price, list_date}] listed in range."""
    stats = stats if stats is not None else {}
    items = payload.get("data") if isinstance(payload, dict) else payload
    out, seen = [], set()
    for it in items or []:
        if not isinstance(it, dict):
            continue
        typ = _s(it.get("securityType")).upper()
        if typ not in NSE_TYPES:
            continue
        sym, name = _s(it.get("symbol")).upper(), _s(it.get("company") or it.get("companyName"))
        day = ic.date(_s(it.get("listingDate")), dayfirst=True)
        if not sym or not name or not day:
            stats["nse_unlisted"] = stats.get("nse_unlisted", 0) + 1
            continue
        if not (since <= day <= until):
            continue
        if sym in seen:
            stats["nse_duplicates"] = stats.get("nse_duplicates", 0) + 1
            continue
        seen.add(sym)
        lo, hi = ic.rng(_s(it.get("issuePrice")))
        out.append({"symbol": sym, "name": name, "board": NSE_TYPES[typ], "type": typ,
                    "issue_price": hi if hi and hi > 0 else None, "list_date": day})
    return out


def htm_symbols(payload) -> set[str]:
    """Upper-cased htmSym of EVERY past-issue row (bonds too). NSE keys the list by htmSym, so a company
    that issued bonds after its IPO shows only the bond row (NTPC Green: htmSym 'ntpcgreen', type N0)."""
    items = payload.get("data") if isinstance(payload, dict) else payload
    return {_s(it.get("htmSym")).upper() for it in items or [] if isinstance(it, dict) and _s(it.get("htmSym"))}


def recover_from_bse(nse: list[dict], bse: list[dict], htm: set[str]) -> list[dict]:
    """NSE equity rows for BSE main-board IPOs whose NSE IPO row was overwritten by a later bond issue:
    the BSE scrip id equals an NSE htmSym but no NSE equity row carries that symbol."""
    have = {n["symbol"] for n in nse}
    extra = []
    for b in bse:
        sid = b.get("scrip_id")
        if b["board"] == "main" and sid and sid in htm and sid not in have:
            have.add(sid)
            extra.append({"symbol": sid, "name": b["name"], "board": "main", "type": "EQ",
                          "issue_price": b["issue_price"], "list_date": b["list_date"], "recovered": True})
    return extra


_SLUG_RE = re.compile(r"/stock-share-price/[^/]+/([^/]+)/(\d+)/?")


def parse_bse(payload, board: str) -> list[dict]:
    """BSE MoreCompanyN reply -> [{scrip_id, scrip_code, name, board, issue_price, list_date, close1}]."""
    tab = payload.get("Table") if isinstance(payload, dict) else payload
    out = []
    for it in tab or []:
        if not isinstance(it, dict):
            continue
        name = _s(it.get("CompanyName"))
        day = ic.date(_s(it.get("ListedOn")))
        if not name or not day:
            continue
        m = _SLUG_RE.search(_s(it.get("IMAGE")))
        price = ic.num(_s(it.get("IssuePrice")))
        close1 = ic.num(_s(it.get("ListingDayClose")))
        out.append({"scrip_id": m.group(1).upper() if m else None, "scrip_code": m.group(2) if m else None,
                    "name": name, "board": board, "issue_price": price if price and price > 0 else None,
                    "list_date": day, "close1": close1 if close1 and close1 > 0 else None})
    return out


_PAREN_RE = re.compile(r"\([^()]*\)")
_LEG_RE = re.compile(r"(?i)fresh\s+issue|offer\s+for\s+sale|\bofs\b")
_UNITS = r"(crores?|cr\b\.?|millions?|mn\b|lakhs?|lacs?|billions?|bn\b)"
_CCY = r"(?:rs\.?|₹|inr)"
_AMT_UNIT_RE = re.compile(r"(?i)(" + _CCY + r"\s*)?(\d[\d,]*(?:\.\d+)?)\s*" + _UNITS)
_AMT_CCY_RE = re.compile(r"(?i)" + _CCY + r"\s*(\d[\d,]*(?:\.\d+)?)")
_SHARES_RE = re.compile(r"(?i)(\d[\d,]{2,})\s*(?:equity\s+)?(?:shares|units)")
_COUNT_AFTER_RE = re.compile(r"(?i)\s*(?:equity\s+)?(?:shares|units)\b")
_RUPEE_SHARES_RE = re.compile(r"(?i)" + _CCY + r"\s*\d[\d,]*(?:\.\d+)?\s*" + _UNITS + r"\s*(?:equity\s+)?(?:shares|units)\b")
_BARE_RE = re.compile(r"(?<![\d.])(\d{1,3}(?:,\d{2,3})+|\d{4,})(?![\d.])")
_UNIT = {"cr": 1e7, "crore": 1e7, "crores": 1e7, "million": 1e6, "millions": 1e6, "mn": 1e6,
         "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "billion": 1e9, "billions": 1e9, "bn": 1e9}


def _leg_value(clause: str, price, shares_hint: bool = False, rupee_shares: bool = False) -> float | None:
    """One leg's INR value: "Rs. 3,200 million" / "aggregating up to 3200 million" -> amount — with "Rs."
    it stays an amount when "Equity Shares" follows ("Rs. 7450 million Equity Shares" = shares worth
    Rs. 7,450 million, Bansal Wire 2024), and so does a leg that drops the "Rs." in a text written that way
    (rupee_shares: P N Gadgil's "offer for sale of up to 2500 million Equity Shares"); else
    "N (equity) shares / units" x price; else "Rs. N" (>= 10 lakh: a bare "Rs. 2,00,000" is a bid limit);
    else, when the text speaks of shares elsewhere ("Fresh issue up to 9,897,000 and offer for sale up to
    1,350,000 Equity Shares"), a bare share count x price."""
    m = _AMT_UNIT_RE.search(clause)
    if m:
        v = float(m.group(2).replace(",", "")) * _UNIT[m.group(3).lower().rstrip(".")]
        if not (m.group(1) or rupee_shares) and _COUNT_AFTER_RE.match(clause, m.end()):
            return v * float(price) if price else None   # "1.5 million equity shares" is a count
        return v
    m = _SHARES_RE.search(clause)
    if m and price:
        return float(m.group(1).replace(",", "")) * float(price)
    m = _AMT_CCY_RE.search(clause)
    if m and float(m.group(1).replace(",", "")) >= 1e6:
        return float(m.group(1).replace(",", ""))
    if shares_hint and price:
        m = _BARE_RE.search(clause)
        if m:
            return float(m.group(1).replace(",", "")) * float(price)
    return None


def deal_from_text(text, price) -> float | None:
    """NSE 'Issue Size' text + issue price -> issue size in INR (see module doc), or None."""
    if not text:
        return None
    s = unescape(str(text)).replace("\xa0", " ")
    while True:
        t = _PAREN_RE.sub(" ", s)
        if t == s:
            break
        s = t
    s = s.split("(", 1)[0] if s.count("(") > s.count(")") else s      # an aside cut off by the cache
    legs = list(_LEG_RE.finditer(s))
    hint = bool(re.search(r"(?i)\b(?:shares|units)\b", s))
    rupee = bool(_RUPEE_SHARES_RE.search(s))
    if not legs:
        v = _leg_value(s, price, hint, rupee)
        return round(v, 2) if v else None
    total = 0.0
    for i, m in enumerate(legs):
        end = legs[i + 1].start() if i + 1 < len(legs) else len(s)
        v = _leg_value(s[m.end():end], price, hint, rupee)
        if v is None:
            return None                            # a leg we cannot size: no partial totals
        total += v
    return round(total, 2) if total > 0 else None


def detail_facts(obj: dict, price) -> dict:
    """/api/ipo-detail payload -> {deal_size_lc, lead_managers, industry, size_text} (cache entry)."""
    det = si.parse_nse_detail(obj if isinstance(obj, dict) else {})
    price = price or det.get("price_hi")
    graph_shares = None
    for key in ("demandGraphALL", "demandGraph"):
        g = obj.get(key) if isinstance(obj, dict) else None
        n = ic.num(_s(g.get("totalIssueSize"))) if isinstance(g, dict) else None
        if n and n > 0:
            graph_shares = n
            break
    meta = obj.get("metaInfo") if isinstance(obj, dict) else None
    industry = _s((meta or {}).get("industry")) if isinstance(meta, dict) else ""
    facts = {"lead_managers": det.get("lead_managers") or [], "industry": industry or det.get("industry") or None,
             "size_text": (det.get("issue_size_text") or "")[:600] or None, "graph_shares": graph_shares,
             "price": price}
    facts["deal_size_lc"] = deal_of(facts, price)
    return facts


def deal_of(facts: dict, price) -> float | None:
    """Issue size from a cache entry: the size text (re-parsed, so a better parser needs no new request),
    else the demand graph's share count x price, else what the entry was saved with."""
    price = price or facts.get("price")
    deal = deal_from_text(facts.get("size_text"), price)
    if deal is None and price and facts.get("graph_shares"):
        deal = round(float(facts["graph_shares"]) * float(price), 2)
    return deal if deal is not None else facts.get("deal_size_lc")


_DETAIL_TYPES = {"sme": ("SME",), "main": ("EQ", "BE", "RR", "IV")}


def resize_rows(rows: list[dict], items: dict) -> list[tuple]:
    """Re-size a checkpoint's NSE rows from the detail cache with today's parser, no request: the nightly
    --recent window never revisits an older listing, so this is how a parser fix reaches it. A size the
    parser cannot read keeps the saved one; an older listing on a recycled code ('@' id) is left alone.
    Returns [(id, old, new)] for every row changed."""
    changed = []
    for r in rows:
        if r.get("exchange") != "NSE" or "@" in str(r.get("id")):
            continue
        keys = [f"{r.get('ticker')}|{t}" for t in _DETAIL_TYPES.get(r.get("board"), ())]
        det = next((items[k] for k in keys if (items.get(k) or {}).get("ok")), None)
        new = deal_of(det, r.get("issue_price")) if det else None
        if new is not None and new != r.get("deal_size_lc"):
            changed.append((r["id"], r.get("deal_size_lc"), new))
            r["deal_size_lc"], r["deal_size_usd"] = new, None    # the builder converts at the listing month
    return changed


def _near(a: str, b: str, days: int = 5) -> bool:
    try:
        return abs((dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days) <= days
    except (TypeError, ValueError):
        return False


def assemble(nse: list[dict], bse: list[dict], details: dict | None, since: str, until: str,
             uni: dict | None = None, stats: dict | None = None) -> list[dict]:
    """NSE + BSE lists (+ cached details) -> one history row per IPO listed in [since, until]. Pure."""
    stats = stats if stats is not None else {}
    details = details or {}
    uni = universe() if uni is None else uni
    by_sym = {b["scrip_id"]: b for b in bse if b.get("scrip_id")}
    by_name: dict[str, list[dict]] = {}
    for b in bse:
        by_name.setdefault(si.norm_name(b["name"]), []).append(b)
    used: set[int] = set()
    rows = []
    for n in nse:
        if not (since <= n["list_date"] <= until):
            continue
        b = by_sym.get(n["symbol"])
        if b is None or not _near(b["list_date"], n["list_date"]):
            b = next((x for x in by_name.get(si.norm_name(n["name"]), [])
                      if id(x) not in used and _near(x["list_date"], n["list_date"])), None)
        if b is not None:
            used.add(id(b))
        price = n["issue_price"] or (b or {}).get("issue_price")
        day1 = None
        if b and b.get("close1") and price:
            day1 = round(b["close1"] / price - 1.0, 4)
        det = details.get(f"{n['symbol']}|{n['type']}") or {}
        u = uni.get(n["symbol"]) or {}
        industry = det.get("industry")
        sector = u.get("sector") or sector_of(industry, n["name"])
        reit = n["type"] in ("RR", "IV")
        if n["type"] == "RR":
            sector = "Real Estate"
        rows.append(new_hist_row(
            id=f"in:{n['symbol']}", ticker=n["symbol"], tv_symbol=ic.tv_symbol("NSE", n["symbol"]),
            name=n["name"], market=MARKET, cc=CC, exchange="NSE", board=n["board"], sector=sector,
            industry=industry or u.get("industry"), list_date=n["list_date"], currency=CCY,
            issue_price=price, deal_size_lc=deal_of(det, price) if det else None, is_reit=reit,
            lead_managers=list(det.get("lead_managers") or []),
            day1_ret=day1, day1_src="exchange" if day1 is not None else None,
        ))
    stats["nse_bse_joined"] = len(used)
    seen = {r["id"] for r in rows}
    for b in bse:
        if id(b) in used or not (since <= b["list_date"] <= until):
            continue
        sym = b.get("scrip_id")
        if not sym:
            stats["bse_no_scrip"] = stats.get("bse_no_scrip", 0) + 1
            continue
        rid = f"in:{sym}"
        if rid in seen:
            stats["bse_id_clash"] = stats.get("bse_id_clash", 0) + 1
            continue
        seen.add(rid)
        day1 = round(b["close1"] / b["issue_price"] - 1.0, 4) if b.get("close1") and b.get("issue_price") else None
        u = uni.get(sym) or {}
        stats["bse_only_" + b["board"]] = stats.get("bse_only_" + b["board"], 0) + 1
        rows.append(new_hist_row(
            id=rid, ticker=sym, tv_symbol=ic.tv_symbol("BSE", sym), name=b["name"], market=MARKET, cc=CC,
            exchange="BSE", board=b["board"], sector=u.get("sector") or sector_of(None, b["name"]),
            industry=u.get("industry"), list_date=b["list_date"], currency=CCY, issue_price=b["issue_price"],
            day1_ret=day1, day1_src="exchange" if day1 is not None else None,
        ))
    rows.sort(key=lambda r: (r["list_date"], r["id"]))
    return rows


# --------------------------------------------------------------------------- detail cache
def load_cache(path=None) -> dict:
    p = Path(path or DETAIL_CACHE)
    try:
        d = json.loads(p.read_text("utf-8"))
        return d if isinstance(d, dict) and isinstance(d.get("items"), dict) else {"v": 1, "items": {}}
    except (OSError, ValueError):
        return {"v": 1, "items": {}}


def save_cache(cache: dict, path=None) -> None:
    ic.atomic_write_json(Path(path or DETAIL_CACHE), cache)


def detail_queue(nse: list[dict], cache: dict) -> list[dict]:
    """Issues whose detail is not cached yet (or failed < DETAIL_MAX_TRIES times): main board first,
    newest first, then SME newest first."""
    items = cache.get("items") or {}
    todo = []
    for n in nse:
        ent = items.get(f"{n['symbol']}|{n['type']}")
        if ent and (ent.get("ok") or int(ent.get("tries") or 0) >= DETAIL_MAX_TRIES):
            continue
        todo.append(n)
    return sorted(todo, key=lambda n: (n["board"] != "main", tuple(-ord(c) for c in n["list_date"])))


# --------------------------------------------------------------------------- fetch
def _http(http, budget):
    if http is None:
        return ic.Http(min_gap_s=MIN_GAP_S, max_requests=budget)
    if budget is not None:
        http.max_requests = http.n_requests + int(budget)
    return http


def _left(http) -> int:
    return 10 ** 9 if http.max_requests is None else int(http.max_requests) - http.n_requests


def fetch(since: str, until: str, budget: int = 400, http=None, cache_path=None) -> list[dict]:
    """Every Indian IPO (NSE + BSE, main board + SME) listed in [since, until]. ≤ budget requests."""
    since, until = ic.today_str(since), ic.today_str(until)
    http = _http(http, budget)
    LAST_RUN.clear()
    LAST_RUN.update({"source": SOURCE["id"], "notes": [], "stats": {}, "bse_calls": 0,
                     "details_fetched": 0, "details_failed": 0, "complete": True})
    nse, bse = [], []
    with si._NseSession(http) as ses:
        ses.handshake()
        try:
            r, data = ses.api(NSE_PAST)
        except ic.IpoFetchError as e:
            r, data = None, None
            LAST_RUN["notes"].append(f"nse past: {e}")
        htm: set[str] = set()
        if data is not None:
            nse = parse_past(data, since, until, LAST_RUN["stats"])
            htm = htm_symbols(data)
        else:
            LAST_RUN["notes"].append(f"nse past: HTTP {getattr(r, 'status', None)}")
            LAST_RUN["complete"] = False
        for year in range(int(since[:4]), int(until[:4]) + 1):
            for flag, board in BSE_FLAGS.items():
                try:
                    br = http.get(BSE_LIST.format(year=year, flag=flag), headers=BSE_HEADERS, timeout=40)
                except ic.IpoFetchError as e:
                    LAST_RUN["notes"].append(f"bse {year}/{flag}: {e}")
                    LAST_RUN["complete"] = False
                    continue
                LAST_RUN["bse_calls"] += 1
                payload = br.json(default=None) if br.ok else None
                if payload is None:
                    LAST_RUN["notes"].append(f"bse {year}/{flag}: HTTP {br.status}")
                    LAST_RUN["complete"] = False
                    continue
                bse += parse_bse(payload, board)
        extra = recover_from_bse(nse, bse, htm)
        LAST_RUN["stats"]["recovered_from_bse"] = len(extra)
        nse += extra
        if not nse and not bse:
            raise ic.IpoFetchError(f"{SOURCE['id']}: neither NSE nor BSE answered ({'; '.join(LAST_RUN['notes'])})")
        cache = load_cache(cache_path)
        items = cache.setdefault("items", {})
        hs_left = 3
        for n in detail_queue(nse, cache):
            if _left(http) <= LIST_RESERVE:
                break
            key = f"{n['symbol']}|{n['type']}"
            ent = items.get(key) or {}
            try:
                r, data = ses.api(NSE_DETAIL, params={"symbol": n["symbol"], "series": n["type"]})
                if data is None and r is not None and r.status in (401, 403) and hs_left > 0:
                    hs_left -= 1
                    ses.handshake(si.NSE_ROOT)
                    ses.rehandshakes = 0
                    r, data = ses.api(NSE_DETAIL, params={"symbol": n["symbol"], "series": n["type"]})
            except ic.IpoFetchError as e:
                LAST_RUN["notes"].append(f"detail {key}: {e}")
                break                                # budget gone or host left alone: stop the walk
            if isinstance(data, dict) and (data.get("issueInfo") or data.get("demandGraphALL")):
                facts = detail_facts(data, n["issue_price"])
                items[key] = dict(facts, ok=True, fetched=dt.date.today().isoformat())
                LAST_RUN["details_fetched"] += 1
            else:
                items[key] = {"ok": False, "tries": int(ent.get("tries") or 0) + 1,
                              "last_status": getattr(r, "status", None), "fetched": dt.date.today().isoformat()}
                LAST_RUN["details_failed"] += 1
            if (LAST_RUN["details_fetched"] + LAST_RUN["details_failed"]) % 25 == 0:
                save_cache(cache, cache_path)        # a killed run keeps what it paid for
        save_cache(cache, cache_path)
    details = {k: v for k, v in items.items() if v.get("ok")}
    rows = assemble(nse, bse, details, since, until, stats=LAST_RUN["stats"])
    LAST_RUN["details_missing"] = sum(1 for n in nse if f"{n['symbol']}|{n['type']}" not in details)
    LAST_RUN["rows"] = len(rows)
    LAST_RUN["requests"] = http.n_requests
    return rows


def _main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--since", default="2021-01-01")
    ap.add_argument("--until", default=dt.date.today().isoformat())
    ap.add_argument("--budget", type=int, default=400)
    ap.add_argument("--out")
    ap.add_argument("--resize", action="store_true",
                    help="no network: re-size the checkpoint's NSE rows from the detail cache (after a parser fix)")
    a = ap.parse_args(argv)
    if a.resize:
        import ipo_hist_common as hc
        ck = hc.read_checkpoint(CC)
        if not ck:
            print("in: no checkpoint to re-size")
            return
        changed = resize_rows(ck["rows"], load_cache().get("items") or {})
        for rid, was, now in changed:
            print(f"  {rid}: {was:,.0f} -> {now:,.0f} INR" if was else f"  {rid}: none -> {now:,.0f} INR")
        if changed:
            hc.write_checkpoint(CC, ck["rows"], ck.get("source"), since=ck.get("since") or hc.SINCE,
                                until=ck.get("until"))
        print(f"in: {len(changed)} deal sizes re-parsed from the detail cache"
              f"{'' if changed else ' — checkpoint unchanged'}")
        return
    rows = fetch(a.since, a.until, a.budget)
    if a.out:
        ic.atomic_write_json(a.out, rows)
    by = {}
    for r in rows:
        by[r["list_date"][:4]] = by.get(r["list_date"][:4], 0) + 1
    print(f"in: {len(rows)} rows {dict(sorted(by.items()))} · {json.dumps({k: v for k, v in LAST_RUN.items() if k != 'notes'})}")


if __name__ == "__main__":
    _main()
