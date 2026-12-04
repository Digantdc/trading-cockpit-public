"""IPO monitor — Japan: JPX (Tokyo Stock Exchange) "New Listings" table, English page.

Source (official, spec §3 "Japan v1"; lane reports asia_europe_official §2, probe_public_feeds §8):
    https://www.jpx.co.jp/english/listing/stocks/new/index.html
    One <table class="widetable"> with TWO <tr> per listing:
      row A (8 cells): Date of Listing (Date of Listing Approval) | Issue Name | Code | Outline PDF |
                       Written Confirmation PDF | Indicated Range (JPY) | Public Offering (thous. shares) |
                       Trading Unit
      row B (6 cells): Market Segment (Prime|Standard|Growth) | Securities Report PDF | CG Report PDF |
                       Offering Price (JPY) | Secondary Distribution (thous. shares) "1,416.2(OA219.9)" |
                       Earnings Report PDF
    Served from S3 with Last-Modified; we send If-Modified-Since from the newest archived copy and
    fall back to that copy on 304. Updated on each approval day (~T-30) and when the range / price is set.

Mapping (spec §5 ROW): market Japan · cc JP · exchange TSE · board prime|standard|growth · currency JPY ·
    dates.approved + dates.list · price_lo/hi = indicated range · issue_price = offering price ·
    shares_offered = (public offering + secondary EXCLUDING over-allotment) × 1000, shares_incl_shoe False
    (checked: OA = 15% × (PO + secondary) on every priced 2026 deal, so the figure before "(OA…)" is the
    base secondary and the OA is on top) · fresh_pct = PO / (PO + secondary) × 100 · lot_size = trading
    unit · lot_cost_lc = unit × (issue_price or price_hi) · deal_size_lc = shares_offered × (issue_price,
    or the middle of the indicated range until the price is set — spec §4) · status: listed (list date ≤ today;
    a "week" window only once it is over) / closed (offering price set, not yet listed) /
    approved (no price yet) · date_precision day ("week" when JPX prints a ~one-week listing window) ·
    urls.official = Outline PDF · sector "Other" (TradingView fills it after listing) · ticker = code ·
    tv_symbol "TSE:<code>". deal_size_usd / size_bucket / mcap_usd are left to build_ipo (FX).

Not IPOs, so skipped by default (counted in LAST_INFO["technical"]): "**" technical listings (holding-
company reorganisations with no offering). Direct listings (footnote 9: the "Offering Price" is a trade
reference price, no public offering) ARE kept, flagged in status_native. Keeps listings from the last
KEEP_DAYS (120) days plus every future / undated one. Never raises on a malformed listing — skips it
and counts it in LAST_INFO["skipped"].

Run:  python3 pipeline/ipo_src_jp.py [--offline]      (prints the count and one sample row)
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

import ipo_common as ic

URL = "https://www.jpx.co.jp/english/listing/stocks/new/index.html"
BASE = "https://www.jpx.co.jp"
SOURCE = {"id": "jpx", "name": "JPX new listings", "url": URL, "kind": "official", "markets": ["Japan"]}
CACHE = ("jpx", "new_index", "html")
KEEP_DAYS = 120
WINDOW_DAYS = 6                 # "Dec. 17 - 23": a listing window runs this many days past its first day
UNIT_SHARES = 1000              # the table's share columns are in thousands of shares

# what the last parse_index()/fetch() saw — read by __main__ and the lane report, never by build_ipo
LAST_INFO: dict = {}

_SEGMENTS = {"prime": "prime", "standard": "standard", "growth": "growth",
             "tokyo pro market": None, "pro market": None}
_SUP_RE = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁽⁾]+")                 # unicode superscript footnote marks "⁽⁹⁾"
_OA_RE = re.compile(r"\(\s*OA\s*([\d,]*\.?\d*)\s*\)", re.I)   # "(OA219.9)" / "(OA 1,611)"
_TECH_RE = re.compile(r"\*\*")                                # "**" denotes a technical listing
_WS_RE = re.compile(r"\s+")
_NULLS = {"", "-", "—", "–", "--", "n/a", "na", "tba", "tbd", "none"}
_DAY_RANGE_RE = re.compile(r"\d{1,2}\s*(?:-|–|—|~|～|〜|to)\s*(?:[A-Za-z]{3,9}\.?\s*)?\d{1,2}", re.I)


# --------------------------------------------------------------------------- HTML -> records
class _TableParser(HTMLParser):
    """Collects (text, [hrefs]) per <td> for every <tr> inside the first listings table's <tbody>."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows: list[list[tuple[str, list[str]]]] = []
        self._in_table = False
        self._in_tbody = False
        self._depth = 0
        self._tr: list | None = None
        self._td: list | None = None
        self._links: list[str] = []
        self._sup = 0
        self.done = False

    def handle_starttag(self, tag, attrs):
        if self.done:
            return
        a = dict(attrs)
        if tag == "table":
            if not self._in_table and "widetable" in (a.get("class") or ""):
                self._in_table = True
            self._depth += 1 if self._in_table else 0
            return
        if not self._in_table:
            return
        if tag == "tbody":
            self._in_tbody = True
        elif tag == "tr" and self._in_tbody:
            self._tr = []
        elif tag == "td" and self._tr is not None:
            self._td, self._links = [], []
        elif self._td is not None:
            if tag == "a" and a.get("href"):
                self._links.append(a["href"])
            elif tag == "br":
                self._td.append(" ")
            elif tag == "sup":
                self._sup += 1

    def handle_endtag(self, tag):
        if self.done or not self._in_table:
            return
        if tag == "table":
            self._depth -= 1
            if self._depth <= 0:
                self.done = True
            return
        if tag == "sup" and self._sup:
            self._sup -= 1
        elif tag == "td" and self._td is not None and self._tr is not None:
            text = _WS_RE.sub(" ", "".join(self._td)).strip()
            self._tr.append((text, list(self._links)))
            self._td = None
        elif tag == "tr" and self._tr is not None:
            self.rows.append(self._tr)
            self._tr = None
        elif tag == "tbody":
            self._in_tbody = False

    def handle_data(self, data):
        if self._td is not None and not self._sup:      # <sup>…</sup> footnote marks are dropped
            self._td.append(data)


def _blank(s) -> bool:
    return s is None or str(s).strip().lower() in _NULLS


def _abs(href: str | None) -> str | None:
    if not href:
        return None
    h = href.strip()
    if h.startswith("http://") or h.startswith("https://"):
        return h
    return BASE + (h if h.startswith("/") else "/" + h)


def _pdf(links: list[str]) -> str | None:
    for h in links:
        if h.lower().split("?")[0].endswith(".pdf"):
            return _abs(h)
    return _abs(links[0]) if links else None


def parse_table(html: str, info: dict | None = None) -> list[dict]:
    """Pure: page HTML -> one raw record per listing (two <tr> paired), untyped strings.

    Malformed pairs (a row A not followed by a 6-cell row B, or a row with the wrong cell count) are
    skipped; their count lands in info["pairing_skipped"] when a dict is passed.
    """
    p = _TableParser()
    p.feed(html or "")
    p.close()
    recs: list[dict] = []
    skipped = 0
    rows = p.rows
    i = 0
    while i < len(rows):
        a = rows[i]
        if len(a) != 8:                     # not a row A: drop it and move on
            skipped += 1
            i += 1
            continue
        b = rows[i + 1] if i + 1 < len(rows) else None
        if b is None or len(b) != 6:        # unpaired row A (or a 2nd row A in a row): keep looking
            skipped += 1
            i += 1
            continue
        i += 2
        name_txt = a[1][0]
        recs.append({
            "list_text": a[0][0], "name": _TECH_RE.sub("", name_txt).strip(),
            "technical": bool(_TECH_RE.search(name_txt)),
            "code": _WS_RE.sub("", a[2][0]), "site_url": _abs(a[1][1][0]) if a[1][1] else None,
            "outline_url": _pdf(a[3][1]), "confirmation_url": _pdf(a[4][1]),
            "range_text": a[5][0], "po_text": a[6][0], "unit_text": a[7][0],
            "segment": b[0][0], "report_url": _pdf(b[1][1]), "cg_url": _pdf(b[2][1]),
            "price_text": b[3][0], "secondary_text": b[4][0], "earnings_url": _pdf(b[5][1]),
        })
    if info is not None:
        info["pairing_skipped"] = skipped
    return recs


# --------------------------------------------------------------------------- field parsers (pure)
def parse_listing_date(text: str):
    """'Nov. 10, 2026 (Oct. 06, 2026)' -> ('2026-11-10', '2026-10-06', 'day').

    JPX prints a ~one-week window ("Dec. 17 - 23, 2026 (…)") until the date is fixed -> the first
    day of the window and precision 'week'. No parsable listing date -> (None, approved, 'tbd').
    """
    s = _SUP_RE.sub("", text or "").replace("（", "(").replace("）", ")")
    outer, _, inner = s.partition("(")
    inner = inner.split(")")[0]
    approved = ic.date(inner) if inner.strip() else None
    outer = outer.strip()
    precision = "day"
    list_day = None
    if outer:
        found = ic.dates_in(outer)
        if _DAY_RANGE_RE.search(outer) or len(found) > 1:
            precision = "week"
            if not found:               # "Dec. 17 - 23, 2026": the first day lost its month/year
                m = re.match(r"([A-Za-z]{3,9}\.?)\s*(\d{1,2})\s*(?:-|–|—|~|～|〜|to)\s*"
                             r"(?:[A-Za-z]{3,9}\.?\s*)?\d{1,2},?\s*(\d{4})", outer)
                if m:
                    found = ic.dates_in(f"{m.group(1)} {m.group(2)}, {m.group(3)}")
        if found:
            list_day = min(found) if precision == "week" else found[0]
    if list_day is None:
        precision = "tbd"
    return list_day, approved, precision


def parse_shares_k(text: str):
    """'1,416.2(OA219.9)' -> (1416.2, 219.9); '(OA246)' -> (0.0, 246.0); '74,100.8(OA11,115)' ->
    (74100.8, 11115.0); '-' -> (None, None). Thousands of shares, as printed."""
    s = _SUP_RE.sub("", text or "").strip()
    if _blank(s):
        return None, None
    oa = None
    m = _OA_RE.search(s)
    if m:
        oa = ic.num(m.group(1)) if m.group(1) else None
        s = (s[:m.start()] + s[m.end():]).strip()
    base = ic.num(s) if not _blank(s) else (0.0 if oa is not None else None)
    return base, oa


def parse_price(text: str):
    """'1,480' -> (1480.0, False); '200 ⁽⁹⁾' -> (200.0, True) [footnote: trade reference price,
    direct listing]; '-' -> (None, False)."""
    raw = text or ""
    footnote = bool(_SUP_RE.search(raw)) or bool(re.search(r"\(\s*\d+\s*\)\s*$", raw.strip()))
    s = _SUP_RE.sub("", raw)
    s = re.sub(r"\(\s*\d+\s*\)\s*$", "", s.strip())
    return (ic.num(s) if not _blank(s) else None), footnote


def parse_range(text: str):
    """'1,390-1,480' / '1,230～1,330' -> (1390.0, 1480.0); '-' -> (None, None)."""
    s = _SUP_RE.sub("", text or "")
    lo, hi = ic.rng(s)
    if lo is not None and hi is not None and lo > hi:
        lo, hi = hi, lo
    return lo, hi


def parse_segment(text: str) -> str | None:
    s = _WS_RE.sub(" ", (text or "")).strip().lower()
    for k, v in _SEGMENTS.items():
        if k in s:
            return v
    return None


def _int_or_none(v) -> int | None:
    if v is None:
        return None
    try:
        return int(round(float(v)))
    except (TypeError, ValueError):
        return None


def _status_native(status, technical, direct, has_range, has_price) -> str:
    if technical:
        return "Technical listing (no offering)"
    if status == "listed":
        return "Listed · trade reference price (no offering)" if direct else "Listed"
    if direct:
        return "Trade reference price (direct listing, no offering)"
    if has_price:
        return "Offering price set"
    if has_range:
        return "Indicated range set (book-building)"
    return "Listing approved"


# --------------------------------------------------------------------------- record -> ROW
def record_to_row(rec: dict, today: str) -> dict | None:
    """Pure: one raw record -> a §5 ROW, or None when the record is unusable (no code or name)."""
    code = (rec.get("code") or "").strip().upper()
    name = _WS_RE.sub(" ", rec.get("name") or "").strip()
    if not code or not name or not re.fullmatch(r"[0-9][0-9A-Z]{3}", code):
        return None
    t = ic.today_str(today)
    list_day, approved, precision = parse_listing_date(rec.get("list_text") or "")
    lo, hi = parse_range(rec.get("range_text") or "")
    price, direct = parse_price(rec.get("price_text") or "")
    po_k, _ = parse_shares_k(rec.get("po_text") or "")
    sec_k, oa_k = parse_shares_k(rec.get("secondary_text") or "")
    unit = _int_or_none(ic.num(rec.get("unit_text") or ""))
    technical = bool(rec.get("technical"))

    shares = None
    fresh_pct = None
    if po_k is not None or sec_k is not None:
        base_k = (po_k or 0.0) + (sec_k or 0.0)
        shares = _int_or_none(round(base_k * UNIT_SHARES))
        if base_k > 0:
            fresh_pct = round((po_k or 0.0) / base_k * 100.0, 2)
    if direct and not shares:
        shares = None                       # a direct listing offers nothing

    ref_price = price if price is not None else hi             # an application is costed at the range top
    lot_cost = round(unit * ref_price, 2) if (unit and ref_price is not None) else None
    # spec §4: deal size = shares × issue price, or the band midpoint until the price is set
    size_price = price if price is not None else ((lo + hi) / 2.0 if (lo is not None and hi is not None) else hi)
    deal_lc = round(shares * size_price, 2) if (shares and size_price is not None and not direct) else None

    # a "week" date is the FIRST day of JPX's one-week listing window, not the listing day: the deal
    # is listed only on the window's last day (build_ipo flips it earlier when TradingView has a bar)
    if list_day and (list_day if precision == "day" else _plus_days(list_day, WINDOW_DAYS)) <= t:
        status = "listed"
    elif price is not None and not direct:
        status = "closed"
    else:
        status = "approved"

    row = ic.new_row(
        id=f"jp:{code}", name=name, ticker=code, tv_symbol=ic.tv_symbol("TSE", code),
        market="Japan", cc="JP", exchange="TSE", board=parse_segment(rec.get("segment") or ""),
        sector="Other", industry=None,
        status=status, status_native=_status_native(status, technical, direct, lo is not None,
                                                    price is not None),
        date_precision=precision,
        dates={"approved": approved, "list": list_day},
        currency="JPY", price_lo=lo, price_hi=hi, issue_price=price,
        shares_offered=shares, shares_incl_shoe=False, deal_size_lc=deal_lc,
        fresh_pct=fresh_pct, lot_size=unit, lot_cost_lc=lot_cost,
        range_pos=_range_pos(price, lo, hi),
        is_spac=ic.is_spac_name(name), is_reit=ic.is_reit_name(name),
        urls={"official": rec.get("outline_url") or f"{URL}#{code}", "tracker": None},
        sources=[SOURCE["id"]],
    )
    if precision == "day":
        ic.derive_status(row, t)            # never regresses; keeps 'listed' terminal
    row["next_event"] = ic.next_event(row, t)
    return row


def _plus_days(day: str, n: int) -> str:
    return (dt.date.fromisoformat(day) + dt.timedelta(days=n)).isoformat()


def _range_pos(price, lo, hi) -> str | None:
    if price is None or lo is None or hi is None:
        return None
    if price > hi:
        return "above"
    if price < lo:
        return "below"
    return "within"


def _keep(row: dict, today: str, keep_days: int) -> bool:
    d = (row.get("dates") or {}).get("list")
    if not d:
        return True                         # undated / TBD: always keep
    floor = (dt.date.fromisoformat(ic.today_str(today)) - dt.timedelta(days=keep_days)).isoformat()
    return d >= floor


def parse_index(html: str, today: str, keep_days: int = KEEP_DAYS,
                include_technical: bool = False) -> list[dict]:
    """Pure: page HTML -> §5 rows (last keep_days + future). Fills LAST_INFO with the counts."""
    info = {"listings": 0, "pairing_skipped": 0, "technical": 0, "skipped": 0, "dropped_old": 0,
            "kept": 0, "page_updated": page_updated(html)}
    recs = parse_table(html, info)
    info["listings"] = len(recs)
    rows: list[dict] = []
    seen: set[str] = set()
    for rec in recs:
        try:
            if rec.get("technical") and not include_technical:
                info["technical"] += 1
                continue
            row = record_to_row(rec, today)
        except Exception as e:              # noqa: BLE001 — one bad listing never kills the feed
            info["skipped"] += 1
            info.setdefault("errors", []).append(f"{rec.get('code')}: {type(e).__name__}: {e}")
            continue
        if row is None or row["id"] in seen:
            info["skipped"] += 1
            continue
        if not _keep(row, today, keep_days):
            info["dropped_old"] += 1
            continue
        seen.add(row["id"])
        rows.append(row)
    info["kept"] = len(rows)
    LAST_INFO.clear()
    LAST_INFO.update(info)
    return rows


def page_updated(html: str) -> str | None:
    """The page's own 'Update : Oct. 06, 2026' stamp as YYYY-MM-DD (None when absent)."""
    m = re.search(r"Update\s*[:：]\s*([A-Za-z]{3,9}\.?\s+\d{1,2},\s*\d{4})", html or "")
    return ic.date(m.group(1)) if m else None


# --------------------------------------------------------------------------- I/O
def _newest_cached():
    """(path, meta) of the newest archived copy of the page under data/ipo/raw/jpx/, else (None, {})."""
    src_dir = ic.RAW_DIR / CACHE[0]
    if not src_dir.exists():
        return None, {}
    name = f"{CACHE[1]}.{CACHE[2]}"
    for day in sorted((d for d in src_dir.iterdir() if d.is_dir()), reverse=True):
        p = day / name
        if p.exists() and p.stat().st_size > 0:
            meta = {}
            mp = p.with_name(p.name + ".meta.json")
            try:
                meta = json.loads(mp.read_text("utf-8")) if mp.exists() else {}
            except (OSError, ValueError):
                meta = {}
            return p, meta
    return None, {}


def _read_cached_html(path: Path) -> str:
    return ic.Resp(200, path.read_bytes(), URL).text        # same charset sniffing as a live reply


def fetch(http: ic.Http, today: str) -> list[dict]:
    """Spec §7 source contract: GET the page (If-Modified-Since from the archived copy), parse, filter.

    Raises IpoFetchError on a non-200/304 reply or when the table yields no listings (HTML drift), so
    fetch_ipo keeps the previous snapshot instead of writing an empty one.
    """
    prev_path, prev_meta = _newest_cached()
    headers = {"User-Agent": ic.UA_BROWSER, "Accept-Language": "en-US,en;q=0.9,ja;q=0.6",
               "Referer": BASE + "/english/listing/stocks/index.html"}
    last_mod = ((prev_meta.get("headers") or {}).get("Last-Modified")
                or (prev_meta.get("headers") or {}).get("last-modified"))
    if prev_path is not None and last_mod:
        headers["If-Modified-Since"] = last_mod
    resp = http.get(URL, headers=headers, cache=CACHE)
    if resp.status == 304:
        if prev_path is None or not prev_path.exists():
            resp = http.get(URL, headers={k: v for k, v in headers.items() if k != "If-Modified-Since"},
                            cache=CACHE)
        else:
            html = _read_cached_html(prev_path)
            rows = parse_index(html, today)
            LAST_INFO["http"] = "304 not modified -> archived copy " + prev_path.parent.name
            if not LAST_INFO.get("listings"):
                raise ic.IpoFetchError("jpx: archived copy has no listings table")
            return rows
    if not resp.ok:
        raise ic.IpoFetchError(f"jpx: HTTP {resp.status} for {URL}")
    rows = parse_index(resp.text, today)
    LAST_INFO["http"] = f"{resp.status}{' (cache)' if resp.from_cache else ''} {len(resp.data)} B"
    if not LAST_INFO.get("listings"):
        raise ic.IpoFetchError("jpx: no listings parsed from the page (HTML drift?)")
    return rows


if __name__ == "__main__":
    offline = "--offline" in sys.argv[1:]
    today = ic.today_str()
    http = ic.Http(offline=offline, verbose=True)
    rows = fetch(http, today)
    by_status = {}
    for r in rows:
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
    print(f"{SOURCE['id']}: {len(rows)} rows ({by_status}); parse: "
          f"{json.dumps({k: v for k, v in LAST_INFO.items() if k != 'errors'})}; "
          f"requests={http.n_requests}")
    if LAST_INFO.get("errors"):
        print("errors:", LAST_INFO["errors"])
    bad = [(r["id"], ic.validate_row(r)) for r in rows if ic.validate_row(r)]
    print("contract problems:", bad or "none")
    if rows:
        print(json.dumps(rows[0], ensure_ascii=False, indent=1))
