"""IPO monitor — India lane: NSE (official calendar, terms, subscription) + InvestorGain (GMP tracker).

Spec: state/briefs/ipo-monitor.md §3 (India v1), §5 ROW, §7 source-module contract.
Research: state/research/ipo/india_gmp.md, probe_public_feeds.md §2 and §6.

What it pulls — one Http session; a normal night is 1 InvestorGain + 5 to 9 NSE requests, cap 1 + 15:
  NSE   GET /market-data/all-upcoming-issues-ipo        handshake (Akamai sets the cookies; a 403 is fine)
        GET /api/all-upcoming-issues?category=ipo       forthcoming + active issues (EQ = mainboard, SME)
        GET /api/ipo-current-issue                      open issues (+ Total bid row; `isBse` is NOT the
                                                        listing venue — see nse_item_to_row)
        GET /api/public-past-issues                     once a day (raw-cached 20 h): symbol, band, issue
                                                        price and listing date of every issue of the last
                                                        130 days — gives the tracker's listed names a ticker
        GET /api/ipo-detail?symbol=&series=             ≤10 a run: live mainboard issues (≤8), the FINAL book
                                                        of issues NSE has just dropped (closed, not listed;
                                                        ≤3, once per issue), live SME issues (≤6).
                                                        issueInfo -> band, lot, share count incl. anchor,
                                                        fresh vs offer-for-sale, BRLMs, RHP; activeCat =
                                                        CONSOLIDATED NSE+BSE book (bidDetails = NSE only)
        A 401/403 or non-JSON reply re-does the handshake (site root) ONCE per run and retries that call.
  IG    GET /report/live-ipo-gmp/331/                   one server-rendered table: Name (+ IPO / BSE SME /
                                                        NSE SME badge, status U/O/CT/C/L), GMP "₹425 (60.71%)
                                                        270 ↓ / 425 ↑", Sub, Price, IPO Size, Lot, Open, Close,
                                                        BoA Dt, Listing (dates may carry "GMP: n" notes),
                                                        Updated-On "12-Oct 23:37" (IST), Anchor. The fire
                                                        "Rating" column is never read (spec §2).

Merge: a tracker name is matched to an NSE row by normalised company name (Limited/Ltd/IPO/India
stripped, lower, spaces collapsed), then by the registry's symbol, then by a guarded spelling match
(_same_name_keys). Names NSE's live feeds do not carry (pre-filing names such as Jio Platforms, closed
and listed issues) become rows of their own. The registry (data/ipo/in_registry.json) remembers symbol,
terms and last NSE book of every issue NSE has shown, plus the past-issues list, so a closed or listed
row keeps its ticker (-> tv_symbol -> TradingView price in build_ipo) and its official issue price.

GMP: gmp = {value, pct = value / (issue price, else band top) × 100, est_list_price = that price + value,
asof (ISO, IST, the row's Updated-On; the fetch time when the cell is blank), source "InvestorGain", url,
trend ≤14 points} + two optional extras (quoted: False when the site prints "--" for a premium of zero;
range {lo, hi} = the ↓ / ↑ figures). Each run saves data/ipo/history/in_gmp/<YYYYMMDD>.json; the trend
is rebuilt from those files, one point per QUOTE day.

Honesty: gmp.source and gmp.asof are always set; a row whose GMP cell has no figure gets gmp None; the
"L@price" listing print on the tracker only marks the row as listed — it is never stored. Subscription
is NSE's (sub.source "NSE", extra key book = consolidated | nse_only); the tracker's Sub column is the
fallback and says so (sub.source "InvestorGain"). Deal size: the tracker's stated ₹ size unless
shares × band top agrees within 0.5 %. Post-listing prices: TradingView only (build_ipo).

Run:  python3 pipeline/ipo_src_in.py [YYYY-MM-DD] [--offline] [--max-details N] [--max-requests N]
                                     [--no-past] [--no-history] [--ig-cache-h H] [--verbose]
      --offline serves the newest raw-cache copies (data/ipo/raw/nse|investorgain/...) without network;
      --no-history leaves the registry and the GMP history untouched; --max-requests is a hard budget.
"""
from __future__ import annotations

import datetime as dt
from http.cookiejar import CookieJar
import json
import re
import sys
import urllib.error
import urllib.parse
from html import unescape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ipo_common as ic  # noqa: E402

# --------------------------------------------------------------------------- source descriptors
SOURCE = {
    "id": "nse",
    "name": "NSE India issues + bid details",
    "url": "https://www.nseindia.com/api/all-upcoming-issues?category=ipo",
    "kind": "official",
    "markets": ["India"],
}
TRACKER = {
    "id": "investorgain",
    "name": "InvestorGain live GMP",
    "url": "https://www.investorgain.com/report/live-ipo-gmp/331/",
    "kind": "tracker",
    "markets": ["India"],
}
SUB_SOURCES = (SOURCE, TRACKER)          # for the Sources footer (build_ipo may list both)

NSE_BASE = "https://www.nseindia.com"
NSE_HOME = NSE_BASE + "/market-data/all-upcoming-issues-ipo"
NSE_UPCOMING = NSE_BASE + "/api/all-upcoming-issues?category=ipo"
NSE_CURRENT = NSE_BASE + "/api/ipo-current-issue"
NSE_DETAIL = NSE_BASE + "/api/ipo-detail"
NSE_PAST = NSE_BASE + "/api/public-past-issues"
NSE_ROOT = NSE_BASE + "/"
NSE_ISSUE_PAGE = NSE_BASE + "/market-data/issue-information?symbol={sym}&series={series}&type={typ}"
IG_URL = TRACKER["url"]
IG_BASE = "https://www.investorgain.com"
IG_TTL_H = 6                  # raw-cache age (hours) that still serves the GMP page (06:15 and 08:15 runs
#                               share one fetch: the tracker is an editorial product); None = always fetch
GMP_HISTORY_ID = "in_gmp"
REGISTRY_FILE = "in_registry.json"

MAX_EQ_DETAILS = 8            # mainboard issues that get a detail call per run
MAX_SME_DETAILS = 6           # SME issues that get a detail call per run (brief: "up to 6")
MAX_CLOSED_DETAILS = 3        # closed, not yet listed: one call each for the FINAL book, then remembered
MAX_NSE_DETAILS = 10          # all detail calls of one run (open books, then final books, then terms)
DETAIL_REUSE_DAYS = 7         # a forthcoming issue's detail (terms only) is re-read from the raw archive this long
USE_PAST_ISSUES = True        # one GET /api/public-past-issues a day: symbol + issue price of listed issues
PAST_TTL_H = 20               # raw-cache age (hours) that still serves that list
PAST_WINDOW_DAYS = 130        # build_ipo keeps listed rows 120 days; a little slack
TREND_POINTS = 14
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

_NSE_API_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": NSE_HOME,
    "X-Requested-With": "XMLHttpRequest",
}
_NSE_PAGE_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}
_IG_HEADERS = {"Accept": "text/html,application/xhtml+xml,*/*;q=0.8", "Accept-Language": "en-US,en;q=0.9"}

# diagnostics of the last fetch() for the lane report / fetch_ipo summary line
LAST_RUN: dict = {}


# --------------------------------------------------------------------------- small private helpers
_NAME_STRIP = re.compile(r"\b(?:limited|ltd\.?|ipo|india|pvt\.?|private|inc\.?|plc|co\.?|company|"
                         r"the)\b", re.I)
_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def norm_name(s) -> str:
    """'Tonbo Imaging India Limited' / 'Tonbo Imaging India IPO' -> 'tonbo imaging'."""
    if not s:
        return ""
    t = unescape(str(s))
    t = re.sub(r"[&]", " and ", t)
    t = _NAME_STRIP.sub(" ", t)
    t = _NON_ALNUM.sub(" ", t.lower())
    return re.sub(r"\s+", " ", t).strip()


def _slug(s) -> str:
    return _NON_ALNUM.sub("-", norm_name(s)).strip("-") or "x"


def _int(v) -> int | None:
    n = ic.num(v)
    if n is None:
        return None
    try:
        return int(round(n))
    except (OverflowError, ValueError):
        return None


def _ist_iso(day: str | None, hhmm: str | None = None) -> str | None:
    """'2026-10-12' + '23:37' -> '2026-10-12T23:37:00+05:30' (IST; the trackers and NSE stamp IST)."""
    if not day:
        return None
    hh, mm, ss = 0, 0, 0
    if hhmm:
        m = re.search(r"(\d{1,2})[:.](\d{2})(?::(\d{2}))?", hhmm)
        if m:
            hh, mm = int(m.group(1)), int(m.group(2))
            ss = int(m.group(3) or 0)
            if re.search(r"(?i)\bp\.?m\b", hhmm) and hh < 12:
                hh += 12
    try:
        y, mo, d = (int(x) for x in day.split("-"))
        return dt.datetime(y, mo, d, min(hh, 23), min(mm, 59), min(ss, 59), tzinfo=IST).isoformat()
    except ValueError:
        return None


def _nearest_year_day(day: int, month: int, today: str) -> str | None:
    """'15-Oct' has no year on InvestorGain: pick the year that lands closest to today."""
    try:
        t = dt.date.fromisoformat(today)
    except (TypeError, ValueError):
        t = dt.date.today()
    best = None
    for y in (t.year - 1, t.year, t.year + 1):
        try:
            d = dt.date(y, month, day)
        except ValueError:
            continue
        gap = abs((d - t).days)
        if best is None or gap < best[0]:
            best = (gap, d)
    return best[1].isoformat() if best else None


_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep",
                                        "oct", "nov", "dec"), start=1)}
_SHORT_DATE_RE = re.compile(r"(?<!\d)(\d{1,2})[\s\-/.]*([A-Za-z]{3,9})\.?(?:[\s\-/.]*(\d{4}))?(?!\d)")


def short_date(s, today: str) -> str | None:
    """InvestorGain '15-Oct' / '5-Oct GMP: 7' / '12-Oct 23:37' / '16-Oct-2026' -> 'YYYY-MM-DD'."""
    if s is None:
        return None
    text = str(s).strip()
    if not text or text.lower() in ic._NULLS:
        return None
    m = _SHORT_DATE_RE.search(text)
    if not m:
        return ic.date(text, dayfirst=True)
    day, mon, year = int(m.group(1)), m.group(2).lower()[:3], m.group(3)
    if mon not in _MONTHS:
        return ic.date(text, dayfirst=True)
    if year:
        return ic._mk_day(year, _MONTHS[mon], day)
    return _nearest_year_day(day, _MONTHS[mon], today)


def updated_on_iso(s, today: str) -> str | None:
    """'12-Oct 23:37' -> '2026-10-12T23:37:00+05:30'."""
    if not s:
        return None
    day = short_date(s, today)
    m = re.search(r"(\d{1,2}:\d{2})", str(s))
    return _ist_iso(day, m.group(1) if m else None)


def _cf_decode(hexstr: str) -> str | None:
    """Cloudflare email-protection payload -> text (the key is the first byte)."""
    try:
        raw = bytes.fromhex(hexstr)
        return "".join(chr(b ^ raw[0]) for b in raw[1:])
    except (ValueError, IndexError):
        return None


_TAG_RE = re.compile(r"<[^>]+>")


def _text(html_fragment: str) -> str:
    t = re.sub(r"<br\s*/?>", " ", html_fragment or "", flags=re.I)
    t = _TAG_RE.sub(" ", t)
    t = unescape(t).replace("\xa0", " ")
    return re.sub(r"\s+", " ", t).strip()


# --------------------------------------------------------------------------- NSE cookie session
class _CookieOpen:
    """Wraps Http's urlopen so Akamai's Set-Cookie headers are replayed on the API calls."""

    def __init__(self, inner):
        self.inner = inner
        self.jar = CookieJar()

    def __call__(self, req, timeout=None, context=None):
        self.jar.add_cookie_header(req)
        try:
            r = self.inner(req, timeout=timeout, context=context)
        except urllib.error.HTTPError as e:
            try:
                self.jar.extract_cookies(e, req)
            except Exception:       # noqa: BLE001 — cookies are best-effort on an error reply
                pass
            raise
        try:
            self.jar.extract_cookies(r, req)
        except Exception:           # noqa: BLE001
            pass
        return r

    def reset(self):
        self.jar.clear()


class _NseSession:
    """Context manager: installs the cookie wrapper on the shared Http for the NSE calls only."""

    def __init__(self, http):
        self.http = http
        self.wrapper = None
        self._orig = None
        self.rehandshakes = 0          # brief: retry the handshake ONCE per run on 401/403

    def __enter__(self):
        inner = getattr(self.http, "_urlopen", None)
        if callable(inner) and not isinstance(inner, _CookieOpen):
            self.wrapper = _CookieOpen(inner)
            self._orig = inner
            self.http._urlopen = self.wrapper
        return self

    def __exit__(self, *exc):
        if self._orig is not None:
            self.http._urlopen = self._orig
        return False

    def handshake(self, url: str = NSE_HOME) -> int | None:
        """One page GET so Akamai sets its cookies (a 403 body is fine — the cookies still arrive)."""
        if self.wrapper is not None:
            self.wrapper.reset()
        try:
            r = self.http.get(url, headers=_NSE_PAGE_HEADERS, timeout=20)
            return r.status
        except ic.IpoFetchError as e:          # offline cache miss / transport: the API call decides
            LAST_RUN.setdefault("notes", []).append(f"handshake: {e}")
            return None

    def api(self, url, params=None, cache=None, ttl_h=None):
        """GET a JSON endpoint; one re-handshake (site root) + retry on 401/403 or a non-JSON body."""
        for attempt in (0, 1):
            r = self.http.get(url, headers=_NSE_API_HEADERS, params=params, timeout=25, cache=cache,
                              ttl_h=ttl_h)
            data = r.json(default=None) if r.ok else None
            if r.ok and data is not None:
                return r, data
            if (attempt == 0 and self.rehandshakes < 1
                    and (r.status in (401, 403) or (r.ok and data is None))):
                self.rehandshakes += 1
                LAST_RUN.setdefault("notes", []).append(
                    f"nse {r.status} on {url.split('/api/')[-1]}; re-handshake")
                self.handshake(NSE_ROOT)
                continue
            return r, None
        return r, None       # pragma: no cover


# --------------------------------------------------------------------------- NSE parsers (pure)
def _g(d: dict, *keys, default=None):
    """First present key, matched case-insensitively (NSE mixes noOfsharesBid / noOfSharesBid)."""
    if not isinstance(d, dict):
        return default
    low = {str(k).lower(): v for k, v in d.items()}
    for k in keys:
        if k in d and d[k] not in (None, ""):
            return d[k]
        v = low.get(str(k).lower())
        if v not in (None, ""):
            return v
    return default


def _nse_status(native: str | None) -> str | None:
    s = (native or "").strip().lower()
    if not s:
        return None
    if s.startswith("active") or s.startswith("open") or "current" in s:
        return "open"
    if s.startswith("forthcoming") or s.startswith("upcoming"):
        return "approved"
    if s.startswith("closed"):
        return "closed"
    if "withdraw" in s:
        return "withdrawn"
    if "postpone" in s or "defer" in s:
        return "postponed"
    if "list" in s:
        return "listed"
    return None


def _board(series: str | None) -> str:
    return "sme" if (series or "").strip().upper().startswith("SME") else "main"


def nse_item_to_row(item: dict, today: str, asof: str | None = None) -> dict | None:
    """One record of /api/all-upcoming-issues or /api/ipo-current-issue -> §5 ROW (None when unusable).

    `asof` (ISO fetch time) stamps the Total-row subscription the current-issue feed carries. A book with
    no bids yet (0 shares, 0.00 times — the feed before 10:00 IST on day 1) is not a subscription figure.
    """
    name = _g(item, "companyName", "company", "name")
    symbol = _g(item, "symbol")
    if not name and not symbol:
        return None
    series = str(_g(item, "series", default="EQ")).strip().upper()
    board = _board(series)
    # Every issue on NSE's own lists is an NSE issue (mainboard, or NSE Emerge for series SME). The
    # feed's `isBse: "1"` was first read as "a BSE-SME issue" and is not: on the first live pull
    # (2026-10-13) the one flagged issue had an NSE symbol, an NSE-hosted RHP, every bid on NSE's own
    # book and an "NSE SME" badge on the tracker, while the day's real BSE-SME issues were absent from
    # NSE's lists altogether. BSE-SME rows reach the file only through the tracker (no ticker).
    exchange = "NSE"
    lo, hi = ic.rng(_g(item, "issuePrice", "priceBand", "priceRange"))
    if lo is None:
        lo, hi = ic.rng(_g(item, "priceBand"))
    open_d = ic.date(_g(item, "issueStartDate", "ipoStartDate"), dayfirst=True)
    close_d = ic.date(_g(item, "issueEndDate", "ipoEndDate"), dayfirst=True)
    shares = _int(_g(item, "issueSize", "noOfSharesOffered", "sharesOffered"))
    if shares is not None and shares <= 0:
        shares = None
    lot = _int(_g(item, "lotSize", "bidLot", "lot"))
    native = _g(item, "status")
    status = _nse_status(native)
    sub = None
    total_x = ic.num(_g(item, "noOfTime", "noOfTotalMeant"))
    bids = ic.num(_g(item, "noOfsharesBid", "noOfSharesBid", "noOfshareBid"))
    if (total_x is not None and (total_x > 0 or (bids or 0) > 0)
            and str(_g(item, "category", default="Total")).strip().lower() == "total"):
        sub = {"total": round(total_x, 2), "qib": None, "nii": None, "retail": None,
               "asof": asof, "source": "NSE", "book": "nse_only"}
    sym = str(symbol).strip().upper() if symbol else None
    typ = "Active" if status == "open" else "Forthcoming"
    row = ic.new_row(
        id=f"in:{sym}" if sym else f"in:{_slug(name)}",
        name=str(name).strip() if name else sym,
        ticker=sym, tv_symbol=ic.tv_symbol(exchange, sym) if sym else None,
        market="India", cc="IN", exchange=exchange, board=board,
        sector=ic.gics(text=name), industry=None,
        status=status, status_native=str(native).strip() if native else None,
        date_precision="day" if (open_d or close_d) else "tbd",
        dates={"open": open_d, "close": close_d},
        currency="INR", price_lo=lo, price_hi=hi,
        shares_offered=shares, lot_size=lot,
        lot_cost_lc=(lot * hi) if (lot and hi) else None,
        deal_size_lc=(shares * hi) if (shares and hi) else None,
        sub=sub, is_reit=ic.is_reit_name(name),
        urls={"official": NSE_ISSUE_PAGE.format(sym=urllib.parse.quote(sym or ""), series=series, typ=typ)
              if sym else NSE_HOME},
        sources=[SOURCE["id"]],
    )
    ic.derive_status(row, today)
    return row


def parse_nse_list(payload, today: str, asof: str | None = None) -> tuple[list[dict], int]:
    """A list payload (or {"data": [...]}) -> (rows, skipped). Never raises on a bad record."""
    items = payload.get("data") if isinstance(payload, dict) else payload
    rows, skipped = [], 0
    for it in items or []:
        try:
            r = nse_item_to_row(it, today, asof)
        except Exception:        # noqa: BLE001 — one bad record never kills the source
            r = None
        if r is None:
            skipped += 1
        else:
            rows.append(r)
    return rows, skipped


_SUB_CATS = (
    ("qib", re.compile(r"qualified institutional|\bqib", re.I)),
    ("nii", re.compile(r"non[- ]institutional|\bnii\b|\bhni\b", re.I)),
    ("retail", re.compile(r"retail individual|\brii|\bretail\b", re.I)),
    ("total", re.compile(r"^\s*total\b", re.I)),
)
_SUB_SRNO = {"1": "qib", "2": "nii", "3": "retail"}


def _sub_from_rows(rows, offered_keys, bid_keys, x_keys) -> dict | None:
    out = {"total": None, "qib": None, "nii": None, "retail": None}
    seen = False
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        cat = str(_g(r, "category", default="") or "")
        sr = str(_g(r, "srNo", "srno", default="") or "").strip()
        key = _SUB_SRNO.get(sr)
        if key is None:
            for k, cre in _SUB_CATS:
                if cre.search(cat):
                    key = k
                    break
        if key is None or key == "total" and sr not in ("", "Total", "total") and not cat.lower().startswith("total"):
            continue
        if sr and sr not in ("1", "2", "3", "Total", "total") and key != "total":
            continue          # 1(a)/2.1/2.2 sub-rows: keep only the category totals
        x = ic.num(_g(r, *x_keys))
        bid, off = ic.num(_g(r, *bid_keys)), ic.num(_g(r, *offered_keys))
        if off is not None and off <= 0:
            x = None          # no category size on file (SME issues: offered "0", times "0.00" while bids
                              # exist; a book not yet open) — 0.00x there is a blank, not a subscription
        elif x is None and bid is not None and off:
            x = bid / off
        if x is None:
            continue
        out[key] = round(float(x), 2)
        seen = True
    return out if seen else None


def parse_nse_detail(obj: dict, fetched_at: str | None = None) -> dict:
    """/api/ipo-detail payload -> flat facts (every value optional).

    sub = the consolidated NSE+BSE book (activeCat) when it has rows, else the NSE-only bidDetails,
    else the whole-issue multiple of the consolidated demand graph (SME issues: no category sizes);
    sub.asof = the book's own "Updated as on …" stamp (IST), else `fetched_at`. An empty book
    ("Updated as on null", every figure 0) gives sub None.
    """
    out = {"price_lo": None, "price_hi": None, "lot_size": None, "face_value": None, "issue_size_text": None,
           "issue_type": None, "fresh_pct": None, "issue_shares": None, "lead_managers": [], "rhp_url": None,
           "industry": None, "sub": None, "symbol": None, "name": None, "open": None, "close": None}
    if not isinstance(obj, dict):
        return out
    info = obj.get("issueInfo") or {}
    items = info.get("dataList") if isinstance(info, dict) else (info if isinstance(info, list) else [])
    kv = {}
    for it in items or []:
        if isinstance(it, dict):
            t = str(it.get("title") or it.get("name") or "").strip().lower()
            v = it.get("value")
            if t and v not in (None, ""):
                kv[t] = str(v).strip().strip('"').strip()      # NSE wraps long values in literal quotes

    def pick(*pats):
        for pat in pats:
            cre = re.compile(pat, re.I)
            for t, v in kv.items():
                if cre.search(t):
                    return v
        return None

    out["symbol"] = pick(r"^symbol$")
    out["name"] = pick(r"company name|^issuer")
    band = pick(r"price range|price band|issue price")
    if band:
        lo, hi = ic.rng(band)
        out["price_lo"], out["price_hi"] = lo, hi
    lot = pick(r"bid lot|lot size|minimum order quantity|min(?:imum)? bid")
    if lot:
        m = re.search(r"(?i)(?:bid lot|lot)\s*[=:\-]?\s*([\d,]+)", lot)
        out["lot_size"] = _int(m.group(1) if m else lot)
    fv = pick(r"face value")
    out["face_value"] = ic.money(fv) if fv else None
    out["issue_size_text"] = pick(r"issue size")
    out["issue_type"] = pick(r"issue type")
    out["industry"] = pick(r"industry|sector")
    period = pick(r"issue period|bid.*period")
    if period:
        ds = ic.dates_in(period, dayfirst=True)
        if ds:
            out["open"] = ds[0]
            out["close"] = ds[1] if len(ds) > 1 else None
    brlm = pick(r"book running lead manager|brlm|lead manager")
    if brlm:
        parts = re.split(r",|;|\band\b|\n|\|", brlm)
        out["lead_managers"] = [p.strip(" .") for p in parts if p and p.strip(" .") and len(p.strip()) > 2][:8]
    rhp = pick(r"\brhp\b|red herring|prospectus")
    if rhp and re.match(r"https?://", rhp):
        out["rhp_url"] = rhp
    split = issue_split(out["issue_size_text"])
    out["fresh_pct"], out["issue_shares"] = split["fresh_pct"], split["shares"]
    # consolidated book first, NSE-only second
    ac = obj.get("activeCat") or {}
    rows = ac.get("dataList") if isinstance(ac, dict) else None
    sub = _sub_from_rows(rows, ("noOfShareOffered", "noOfSharesOffered"), ("noOfSharesBid", "noOfsharesBid"),
                         ("noOfTotalMeant", "noOfTime")) if rows else None
    book = "consolidated"
    asof_txt = _g(ac, "updateTime", "asOf", "updatedOn") if isinstance(ac, dict) else None
    if sub is None:
        bd = obj.get("bidDetails")
        if isinstance(bd, list):
            sub = _sub_from_rows(bd, ("noOfSharesOffered", "noOfShareOffered"), ("noOfsharesBid", "noOfSharesBid",
                                 "noOfshareBid"), ("noOfTime", "noOfTotalMeant"))
            book = "nse_only"
            asof_txt = asof_txt or _g(obj, "updateTime", "bidUpdateTime")
    if sub is None:
        # neither book has a usable ratio (SME issues carry no category sizes): the consolidated
        # demand graph still prints the whole-issue multiple and its own time
        g = obj.get("demandGraphALL")
        g = g if isinstance(g, dict) else {}
        total = ic.num(g.get("noOfTimesIssueSubscribed"))
        if total is not None and total > 0:
            sub = {"total": round(float(total), 2), "qib": None, "nii": None, "retail": None}
            book, asof_txt = "consolidated", g.get("timestamp")
    if sub:
        day = ic.date(asof_txt, dayfirst=True) if asof_txt else None
        m = re.search(r"(\d{1,2}:\d{2}(?::\d{2})?)", str(asof_txt or ""))
        if day is None and not any((sub.get(k) or 0) > 0 for k in ("total", "qib", "nii", "retail")):
            return out                       # the book is still empty: no subscription figure yet
        sub.update({"asof": _ist_iso(day, m.group(1) if m else None) or fetched_at, "source": "NSE",
                    "book": book})
        out["sub"] = sub
    return out


_PAREN_RE = re.compile(r"\([^()]*\)")
_SHARES_RE = re.compile(r"(?i)(\d[\d,]{3,})\s*(?:equity\s+)?shares")
_AGG_RE = re.compile(r"(?i)aggregating[^₹\d]{0,40}(?:rs\.?|₹|inr)?\s*([\d,]+(?:\.\d+)?)\s*"
                     r"(crores?|cr\b|lakhs?|lacs?|million|mn\b|billion|bn\b)")
_FRESH_KW = re.compile(r"(?i)fresh\s+issue")
_OFS_KW = re.compile(r"(?i)offer\s+for\s+sale|\bofs\b")


def issue_split(text) -> dict:
    """NSE 'Issue Size' free text -> fresh / offer-for-sale share counts, amounts, total shares, fresh %.

    '… Fresh Issue of up to 7,352,941 Equity Shares aggregating up to Rs. 200 crore and Offer for Sale of
    up to 12,941,176 Equity Shares …' -> shares 20,294,117, fresh_pct 36.23. Only an offer for sale -> 0.0,
    only a fresh issue -> 100.0, neither word -> None. Bracketed asides (employee reservation, anchor
    portion) are dropped first; the split uses share counts when both legs have one, else the
    'aggregating up to Rs. … crore' amounts when both legs have one, else stays None.
    """
    out = {"fresh_shares": None, "ofs_shares": None, "fresh_amt": None, "ofs_amt": None,
           "shares": None, "fresh_pct": None}
    if not text:
        return out
    s = unescape(str(text)).replace("\xa0", " ")
    while True:
        t = _PAREN_RE.sub(" ", s)
        if t == s:
            break
        s = t
    fm, om = _FRESH_KW.search(s), _OFS_KW.search(s)

    def facts(m, other):
        if not m:
            return None, None
        end = other.start() if (other and other.start() > m.start()) else len(s)
        clause = s[m.end():end]
        sm, am = _SHARES_RE.search(clause), _AGG_RE.search(clause)
        amt = None
        if am:
            unit = am.group(2).lower().replace("lacs", "lakh").replace("lac", "lakh")
            amt = ic.money(f"{am.group(1)} {unit}")
        return (_int(sm.group(1)) if sm else None), amt

    out["fresh_shares"], out["fresh_amt"] = facts(fm, om)
    out["ofs_shares"], out["ofs_amt"] = facts(om, fm)
    if fm and om:
        a, b = out["fresh_shares"], out["ofs_shares"]
        if a is None or b is None:
            a, b = out["fresh_amt"], out["ofs_amt"]
        if a is not None and b is not None and a + b > 0:
            out["fresh_pct"] = round(a / (a + b) * 100.0, 2)
        if out["fresh_shares"] and out["ofs_shares"]:
            out["shares"] = out["fresh_shares"] + out["ofs_shares"]
    elif fm:
        out["fresh_pct"], out["shares"] = 100.0, out["fresh_shares"]
    elif om:
        out["fresh_pct"], out["shares"] = 0.0, out["ofs_shares"]
    else:
        sm = _SHARES_RE.search(s)
        out["shares"] = _int(sm.group(1)) if sm else None
    return out


def fresh_pct_from_text(text) -> float | None:
    """Share of the issue that is new money to the company (see issue_split)."""
    return issue_split(text)["fresh_pct"]


def apply_detail(row: dict, det: dict) -> dict:
    """Fill a row from parse_nse_detail(); existing non-null list values are kept where the detail is weaker."""
    if det.get("price_lo") is not None:
        row["price_lo"], row["price_hi"] = det["price_lo"], det["price_hi"]
    if det.get("lot_size"):
        row["lot_size"] = det["lot_size"]
    if row.get("lot_size") and row.get("price_hi"):
        row["lot_cost_lc"] = row["lot_size"] * row["price_hi"]
    shares = det.get("issue_shares")
    if shares and (not row.get("shares_offered") or shares > row["shares_offered"]):
        row["shares_offered"] = shares        # the list's issueSize leaves the anchor portion out
        row["deal_size_lc"] = None
    if row.get("shares_offered") and row.get("price_hi") and not row.get("deal_size_lc"):
        row["deal_size_lc"] = row["shares_offered"] * row["price_hi"]
    for d in ("open", "close"):
        if det.get(d) and not row["dates"].get(d):
            row["dates"][d] = det[d]
    if det.get("fresh_pct") is not None:
        row["fresh_pct"] = det["fresh_pct"]
    if det.get("lead_managers"):
        row["lead_managers"] = det["lead_managers"]
    if det.get("industry"):
        row["industry"] = det["industry"]
    text = " ".join(x for x in (row.get("name"), det.get("industry"), det.get("issue_type"),
                                det.get("issue_size_text")) if x)
    sec = ic.gics(text=text)
    if sec != "Other" or row.get("sector") in (None, "Other"):
        row["sector"] = sec
    if det.get("sub"):
        row["sub"] = det["sub"]
    if det.get("rhp_url") and not row["urls"].get("official"):
        row["urls"]["official"] = det["rhp_url"]
    if det.get("rhp_url"):
        row.setdefault("urls", {})["rhp"] = det["rhp_url"]
    return row


# --------------------------------------------------------------------------- InvestorGain parsers (pure)
_TR_RE = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S | re.I)
_TD_RE = re.compile(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", re.S | re.I)
_A_RE = re.compile(r"<a\b[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", re.S | re.I)
_BADGE_RE = re.compile(r"<span\b[^>]*class=[\"'][^\"']*\bbadge\b[^\"']*[\"'][^>]*>(.*?)</span>", re.S | re.I)
_CF_RE = re.compile(r"data-cfemail=[\"']([0-9a-fA-F]+)[\"']")
_GMP_RE = re.compile(r"^\s*(?:₹|Rs\.?)?\s*(?P<v>-?[\d,]*\.?\d+|--|—|-)\s*"
                     r"(?:\((?P<p>[-−]?[\d.]+|-|—)\s*%?\))?\s*"
                     r"(?:(?P<lo>[-−]?[\d,]*\.?\d+)\s*↓\s*/\s*(?P<hi>[-−]?[\d,]*\.?\d+)\s*↑)?", re.U)
_STATUS_WORDS = {"U": "Upcoming", "O": "Open", "CT": "Closing Today", "C": "Closed", "L": "Listed",
                 "A": "Allotted"}
_STATUS_MAP = {"U": "approved", "O": "open", "CT": "open", "C": "closed", "L": "listed", "A": "allotted"}


def parse_gmp_cell(text) -> dict:
    """'₹425 (60.71%) 270 ↓ / 425 ↑' -> {'value':425,'pct':60.71,'lo':270,'hi':425,'quoted':True}.

    '₹ -5 (-1.85%)' -> -5.0 (a discount). '₹ -- (0.00%) 0 ↓ / 0 ↑' -> value 0.0, quoted False: the site
    prints "--" for a premium of zero (the same row's date cell says "GMP: 0"). A cell with no figure at
    all ('—', '', '--', '₹ — (—%)') -> value None, so the row gets no GMP.
    """
    out = {"value": None, "pct": None, "lo": None, "hi": None, "quoted": False}
    if text is None:
        return out
    t = unescape(str(text)).replace("−", "-").replace("\xa0", " ").strip()
    if not t or t.lower() in ic._NULLS:
        return out
    m = _GMP_RE.match(t)
    if not m:
        out["value"] = ic.num(t)
        out["quoted"] = out["value"] is not None
        return out
    p = m.group("p")
    if p and p not in ("-", "—"):
        out["pct"] = ic.num(p)
    if m.group("lo") is not None:
        out["lo"], out["hi"] = ic.num(m.group("lo")), ic.num(m.group("hi"))
    v = m.group("v")
    if v in ("--", "—", "-"):
        if out["pct"] is not None or out["lo"] is not None:
            out["value"] = 0.0
    else:
        out["value"] = ic.num(v)
        out["quoted"] = out["value"] is not None
    return out


def parse_date_cell(text, today: str) -> tuple[str | None, float | None]:
    """'5-Oct GMP: 7' -> ('2026-10-05', 7.0); '15-Oct' -> ('2026-10-15', None); '' -> (None, None)."""
    if not text:
        return None, None
    t = unescape(str(text)).replace("\xa0", " ").strip()
    gmp = None
    m = re.search(r"(?i)gmp\s*:?\s*(--|[-−]?[\d,]*\.?\d+)", t)
    if m:
        gmp = 0.0 if m.group(1) == "--" else ic.num(m.group(1).replace("−", "-"))
        t = t[: m.start()].strip()
    return short_date(t, today), gmp


def parse_name_cell(html_cell: str) -> dict:
    """Name cell -> {'name','url','board','exchange','status_letter','status_native'}."""
    out = {"name": None, "url": None, "board": "main", "exchange": "NSE", "status_letter": None,
           "status_native": None}
    frag = html_cell or ""
    m = _A_RE.search(frag)
    if m and "email-protection" not in m.group(1):
        out["url"] = urllib.parse.urljoin(IG_BASE, unescape(m.group(1)))
        out["name"] = _text(m.group(2)) or None
    badges = [_text(b) for b in _BADGE_RE.findall(frag)]
    rest = frag
    for a in _A_RE.finditer(frag):
        if "email-protection" in a.group(1):
            dec = None
            cm = _CF_RE.search(a.group(0))
            if cm:
                dec = _cf_decode(cm.group(1))
            rest = rest.replace(a.group(0), dec or "L@")
    plain = _text(rest)
    if out["name"] is None:
        plain_name = re.split(r"\b(?:IPO|BSE SME|NSE SME|SME)\b", plain)[0].strip()
        out["name"] = plain_name or None
    for b in badges:
        bu = b.upper()
        if "SME" in bu:
            out["board"] = "sme"
            if "BSE" in bu:
                out["exchange"] = "BSE"
        elif bu == "IPO":
            out["board"] = "main"
        elif bu in _STATUS_MAP:
            out["status_letter"] = bu
    if out["status_letter"] is None:
        if re.search(r"\bL@|\bL\s*@", plain) or "email-protection" in frag:
            out["status_letter"] = "L"
        else:
            tail = plain[len(out["name"] or ""):] if out["name"] else plain
            m2 = re.search(r"\b(CT|U|O|C|L|A)\b\s*$", tail.strip())
            if m2:
                out["status_letter"] = m2.group(1)
    if out["board"] == "main" and not badges and re.search(r"\bSME\b", plain):
        out["board"] = "sme"
        if re.search(r"\bBSE SME\b", plain):
            out["exchange"] = "BSE"
    out["status_native"] = _STATUS_WORDS.get(out["status_letter"] or "", None)
    return out


def _header_map(cells_text: list[str]) -> dict | None:
    """Header texts -> {column key: index}; None when this is not the GMP table header."""
    idx = {}
    for i, t in enumerate(cells_text):
        tl = t.lower()
        if tl.startswith("name"):
            idx["name"] = i
        elif tl.startswith("gmp"):
            idx["gmp"] = i
        elif tl.startswith("rating"):
            idx["rating"] = i
        elif tl.startswith("sub"):
            idx["sub"] = i
        elif tl.startswith("price"):
            idx["price"] = i
        elif "size" in tl:
            idx["size"] = i
        elif tl.startswith("lot"):
            idx["lot"] = i
        elif tl.startswith("open"):
            idx["open"] = i
        elif tl.startswith("close"):
            idx["close"] = i
        elif tl.startswith("boa") or "allot" in tl:
            idx["allot"] = i
        elif tl.startswith("listing"):
            idx["list"] = i
        elif tl.startswith("updated"):
            idx["updated"] = i
        elif tl.startswith("anchor"):
            idx["anchor"] = i
    return idx if {"name", "gmp"} <= set(idx) else None


def parse_investorgain(html: str, today: str, fetched_at: str | None = None) -> tuple[list[dict], int]:
    """The live-GMP page -> (records, skipped). One record per table row (see _ig_record).
    `fetched_at` (ISO) dates a row whose Updated-On cell is blank."""
    if not html:
        return [], 0
    i = html.find("<table")
    if i < 0:
        return [], 0
    j = html.find("</table>", i)
    table = html[i: j if j > 0 else None]
    recs, skipped, cols = [], 0, None
    for tr in _TR_RE.findall(table):
        cells = _TD_RE.findall(tr)
        if not cells:
            continue
        texts = [_text(c) for c in cells]
        hm = _header_map(texts)
        if hm is not None:            # the header repeats every 15 rows
            cols = hm
            continue
        if cols is None or len(cells) < 3:
            continue
        try:
            rec = _ig_record(cells, texts, cols, today, fetched_at)
        except Exception:             # noqa: BLE001 — one odd row never kills the tracker
            rec = None
        if rec is None:
            skipped += 1
        else:
            recs.append(rec)
    return recs, skipped


def _ig_record(cells, texts, cols, today, fetched_at=None) -> dict | None:
    def cell(key):
        k = cols.get(key)
        return (cells[k], texts[k]) if k is not None and k < len(cells) else ("", "")

    nm = parse_name_cell(cell("name")[0])
    if not nm["name"]:
        return None
    gmp = parse_gmp_cell(cell("gmp")[1])
    dates, date_gmps = {}, {}
    for key in ("open", "close", "allot", "list"):
        d, g = parse_date_cell(cell(key)[1], today)
        dates[key] = d
        if d and g is not None:
            date_gmps[d] = g
    price = ic.num(cell("price")[1])
    if price is not None and price <= 0:
        price = None
    size = ic.money(cell("size")[1])
    lot = _int(cell("lot")[1])
    sub = ic.num(cell("sub")[1])
    updated = updated_on_iso(cell("updated")[1], today) or fetched_at   # "Rating" is skipped on purpose
    anchor_t = cell("anchor")[1]
    anchor = True if "✅" in anchor_t else (False if "❌" in anchor_t else None)
    letter = nm["status_letter"]
    status = _STATUS_MAP.get(letter or "")
    if letter == "U" and not any(dates.values()):
        status = "filed"
    return {
        "name": nm["name"], "norm": norm_name(nm["name"]), "url": nm["url"], "board": nm["board"],
        "exchange": nm["exchange"], "status_letter": letter, "status_native": nm["status_native"],
        "status": status, "gmp_value": gmp["value"], "gmp_pct": gmp["pct"], "gmp_lo": gmp["lo"],
        "gmp_hi": gmp["hi"], "gmp_quoted": gmp["quoted"], "sub_x": sub, "price": price, "size_lc": size,
        "lot": lot, "dates": dates, "date_gmps": date_gmps, "asof": updated, "anchor": anchor,
    }


# --------------------------------------------------------------------------- GMP history / trend
def gmp_history_payload(recs: list[dict], today: str, prev: dict | None = None) -> dict:
    """One day's GMP file: {norm: {name, value, pct, price, status, asof, quotes{quote day: value}}}.

    `prev` is the payload an earlier run wrote the same day. Its quotes of other days are carried over:
    the 06:15 SGT run sees yesterday evening's quote, a later run sees today's — the trend needs both
    and append_history keeps one file per day.
    """
    old = prev.get("items") if isinstance(prev, dict) else None
    items = {}
    for r in recs:
        if r.get("gmp_value") is None:
            continue
        quotes = {}
        o = old.get(r["norm"]) if isinstance(old, dict) else None
        if isinstance(o, dict):
            if isinstance(o.get("quotes"), dict):
                quotes.update({d: v for d, v in o["quotes"].items() if ic.num(v) is not None})
            elif ic.num(o.get("value")) is not None:
                quotes[_quote_day(o.get("asof"), today)] = o["value"]
        quotes[_quote_day(r.get("asof"), today)] = r["gmp_value"]
        items[r["norm"]] = {"name": r["name"], "value": r["gmp_value"], "pct": r.get("gmp_pct"),
                            "price": r.get("price"), "status": r.get("status_letter"), "asof": r.get("asof"),
                            "quotes": dict(sorted(quotes.items())[-3:])}
    return {"date": today, "source": TRACKER["id"], "items": items}


def _quote_day(asof, fallback: str) -> str:
    d = str(asof or "")[:10]
    return d if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) else fallback


def build_trends(recs: list[dict], today: str, history: list[tuple[str, dict]] | None = None) -> dict:
    """{norm: [{'d','v'}, …]} oldest first, ≤14 points, from the saved daily files + today's table.

    A point is dated by the quote's own Updated-On day (IST), so a row the tracker has not touched for a
    week stays ONE point however many nightly files repeat it; the file's day is the fallback. The
    table's own dated annotations ("5-Oct GMP: 7" under Open/Close/Listing) fill days we have no file for.
    """
    pts: dict[str, dict[str, float]] = {}
    hist = history if history is not None else ic.read_history(GMP_HISTORY_ID, days=TREND_POINTS * 2)
    for day, payload in hist:
        items = (payload or {}).get("items") if isinstance(payload, dict) else None
        for norm, it in (items or {}).items():
            if not isinstance(it, dict):
                continue
            if isinstance(it.get("quotes"), dict) and it["quotes"]:
                for d, q in it["quotes"].items():
                    if ic.num(q) is not None:
                        pts.setdefault(norm, {})[str(d)[:10]] = ic.num(q)
                continue
            v = ic.num(it.get("value"))
            if v is not None:
                pts.setdefault(norm, {})[_quote_day(it.get("asof"), day)] = v
    for r in recs:
        for d, v in (r.get("date_gmps") or {}).items():
            pts.setdefault(r["norm"], {}).setdefault(d, v)
        if r.get("gmp_value") is not None:
            pts.setdefault(r["norm"], {})[_quote_day(r.get("asof"), today)] = r["gmp_value"]
    out = {}
    for norm, m in pts.items():
        days = sorted(d for d in m if d <= today)[-TREND_POINTS:]
        out[norm] = [{"d": d, "v": m[d]} for d in days]
    return out


def gmp_base(row: dict):
    """The price a GMP is quoted over: the final issue price once known, else the top of the band."""
    return row.get("issue_price") or row.get("price_hi")


def gmp_block(rec: dict, price_hi, trend: list[dict] | None) -> dict | None:
    """The ROW.gmp dict for a tracker record (None when the table shows no GMP figure at all)."""
    v = rec.get("gmp_value")
    if v is None:
        return None
    base = price_hi if price_hi else rec.get("price")
    pct = ic.pct(v, base) if base else None          # spec §4: gmp / price_hi × 100
    if pct is None:
        pct = rec.get("gmp_pct")
    est = round(base + v, 2) if base else None
    asof = rec.get("asof") or dt.datetime.now(IST).replace(microsecond=0).isoformat()   # never blank
    return {"value": v, "pct": pct, "est_list_price": est,
            "asof": asof, "source": "InvestorGain", "url": rec.get("url") or IG_URL,
            "trend": trend or [], "quoted": bool(rec.get("gmp_quoted")),
            "range": {"lo": rec.get("gmp_lo"), "hi": rec.get("gmp_hi")}}


# --------------------------------------------------------------------------- registry (symbol memory)
def _registry_path() -> Path:
    return ic.IPO_DIR / REGISTRY_FILE


def load_registry() -> dict:
    obj = ic._read_json(_registry_path()) if _registry_path().exists() else None
    return obj if isinstance(obj, dict) else {}


def update_registry(reg: dict, rows: list[dict], today: str) -> dict:
    for r in rows:
        if not r.get("ticker"):
            continue
        key = norm_name(r["name"])
        ent = reg.get(key) or {"first_seen": today}
        ent.update({"symbol": r["ticker"], "name": r["name"], "exchange": r.get("exchange"),
                    "board": r.get("board"), "price_lo": r.get("price_lo"), "price_hi": r.get("price_hi"),
                    "lot_size": r.get("lot_size"), "shares_offered": r.get("shares_offered"),
                    "open": r["dates"].get("open"), "close": r["dates"].get("close"), "last_seen": today})
        if (r.get("sub") or {}).get("source") == "NSE":
            ent["sub"] = r["sub"]             # last book seen while NSE still lists the issue
        reg[key] = ent
    # forget entries idle for 200 days
    cutoff = (dt.date.fromisoformat(today) - dt.timedelta(days=200)).isoformat()
    return {k: v for k, v in reg.items() if (v.get("last_seen") or today) >= cutoff}


def save_registry(reg: dict) -> None:
    try:
        ic.atomic_write_json(_registry_path(), reg)
    except OSError as e:          # pragma: no cover
        LAST_RUN.setdefault("notes", []).append(f"registry not saved: {e}")


def _same_name_keys(norm: str, keys) -> list[str]:
    """Keys that name the same company as `norm` although the strings differ:
    one is a word-prefix of the other ('tonbo imaging' / 'tonbo imaging technologies' — two shared
    leading words, or a one-word name of ≥5 letters), or they agree once spaces are dropped
    ('core integra consulting' / 'coreintegra consulting services', ≥10 letters)."""
    toks = norm.split()
    sq = norm.replace(" ", "")
    out = []
    if not toks:
        return out
    for k in keys:
        kt = k.split()
        if not kt:
            continue
        n = min(len(toks), len(kt))
        ks = k.replace(" ", "")
        if n >= 2 and toks[:n] == kt[:n]:
            out.append(k)
        elif n == 1 and toks[0] == kt[0] and len(toks[0]) >= 5:
            out.append(k)
        elif min(len(sq), len(ks)) >= 10 and (sq.startswith(ks) or ks.startswith(sq)):
            out.append(k)
    return out


def _vetoed(rec: dict | None, open_day, board, exchange) -> bool:
    """True when a tracker record cannot be the issue described by (open_day, board, exchange):
    another opening day, another board, or — for SME issues, which list on one exchange — another
    exchange. Unknown values never veto."""
    if not rec:
        return False
    r_open = (rec.get("dates") or {}).get("open")
    if r_open and open_day and r_open != open_day:
        return True
    if rec.get("board") and board and rec["board"] != board:
        return True
    return bool(board == "sme" and rec.get("exchange") and exchange and rec["exchange"] != exchange)


def reg_lookup(norm: str, registry: dict, rec: dict | None = None) -> dict | None:
    """Registry entry for a normalised name: exact, else the ONE entry _same_name_keys() finds that the
    tracker record `rec` does not veto (see _vetoed). Two candidates mean no match."""
    if not norm or not registry:
        return None
    ent = registry.get(norm)
    if ent is not None:
        return ent
    cands = [registry[k] for k in _same_name_keys(norm, registry)]
    cands = [e for e in cands if isinstance(e, dict)
             and not _vetoed(rec, e.get("open"), e.get("board"), e.get("exchange"))]
    return cands[0] if len(cands) == 1 else None


# securityType of /api/public-past-issues -> board. BE is the mainboard trade-for-trade series small
# IPOs list in (Vishal Nirmiti, SRIT India on the 2026-10-13 reply); RR / IV are REIT / InvIT units.
_PAST_BOARDS = {"EQ": "main", "BE": "main", "SME": "sme", "RR": "main", "IV": "main"}


def parse_nse_past(payload, today: str, window_days: int = PAST_WINDOW_DAYS) -> tuple[dict, int]:
    """/api/public-past-issues -> ({norm name: facts}, skipped): equity IPOs of the window (see _PAST_BOARDS).

    facts = symbol, name, board, open, close, list, price_lo, price_hi, issue_price (None while the
    feed still shows a band). The listing date (else the closing date) decides the window.
    """
    items = payload.get("data") if isinstance(payload, dict) else payload
    try:
        t = dt.date.fromisoformat(today)
    except (TypeError, ValueError):
        t = dt.date.today()
    first = (t - dt.timedelta(days=int(window_days))).isoformat()
    out, skipped = {}, 0
    for it in items or []:
        try:
            if not isinstance(it, dict):
                skipped += 1
                continue
            typ = str(_g(it, "securityType", "series", default="")).strip().upper()
            if typ not in _PAST_BOARDS:
                continue                      # debt and other series are not equity IPOs
            name, sym = _g(it, "company", "companyName"), _g(it, "symbol")
            if not name or not sym:
                skipped += 1
                continue
            list_d = ic.date(_g(it, "listingDate"), dayfirst=True)
            close_d = ic.date(_g(it, "ipoEndDate", "issueEndDate"), dayfirst=True)
            ref = list_d or close_d
            if not ref or ref < first:
                continue
            lo, hi = ic.rng(_g(it, "priceRange", "priceBand"))
            ip_lo, ip_hi = ic.rng(_g(it, "issuePrice"))
            if lo is None and ip_lo is not None and ip_lo != ip_hi:
                lo, hi = ip_lo, ip_hi
            out[norm_name(name)] = {
                "symbol": str(sym).strip().upper(), "name": str(name).strip(),
                "board": _PAST_BOARDS[typ],
                "open": ic.date(_g(it, "ipoStartDate", "issueStartDate"), dayfirst=True), "close": close_d,
                "list": list_d, "price_lo": lo, "price_hi": hi,
                "issue_price": ip_hi if (ip_hi is not None and ip_lo == ip_hi) else None,
            }
        except Exception:        # noqa: BLE001 — one odd record never kills the list
            skipped += 1
    return out, skipped


def registry_from_past(reg: dict, past: dict, today: str) -> dict:
    """Fold parse_nse_past() into the registry: symbol for the tracker's listed names, official issue
    price and listing date. Terms the live feeds already gave are kept."""
    for norm, p in (past or {}).items():
        ent = reg.get(norm) or {"first_seen": today, "exchange": "NSE"}
        for k in ("symbol", "name", "board", "open", "close", "price_lo", "price_hi"):
            if ent.get(k) is None and p.get(k) is not None:
                ent[k] = p[k]
        for k in ("issue_price", "list"):
            if p.get(k) is not None:
                ent[k] = p[k]
        ent.setdefault("exchange", "NSE")
        ent["last_seen"] = today
        reg[norm] = ent
    return reg


# --------------------------------------------------------------------------- merge
def ig_to_row(rec: dict, today: str, reg_entry: dict | None = None) -> dict:
    """A tracker record NSE's live feeds do not carry -> §5 ROW.

    The registry entry (symbol and terms NSE showed earlier, or its past-issues list) gives the ticker,
    the official issue price / listing date and the last NSE book; everything else is the tracker's.
    """
    reg = reg_entry or {}
    sym = reg.get("symbol")
    if reg.get("price_hi"):                       # NSE's band; the tracker's Price is the fallback
        price_lo, price_hi = reg.get("price_lo"), reg["price_hi"]
    else:
        price_lo, price_hi = None, rec.get("price")
    lot = rec.get("lot") or reg.get("lot_size")
    status = rec.get("status") or "filed"
    board = rec.get("board") or reg.get("board") or "main"
    exchange = (reg.get("exchange") if sym else None) or rec.get("exchange") or "NSE"
    dates = {k: v for k, v in (rec.get("dates") or {}).items() if v}
    for k in ("open", "close", "list"):
        if not dates.get(k) and reg.get(k):
            dates[k] = reg[k]
    sources = ([SOURCE["id"]] if sym else []) + [TRACKER["id"]]
    row = ic.new_row(
        id=f"in:{sym}" if sym else f"in:{_slug(rec['name'])}",
        name=reg.get("name") or rec["name"], ticker=sym,
        tv_symbol=ic.tv_symbol(exchange, sym) if sym else None,
        market="India", cc="IN", exchange=exchange, board=board,
        sector=ic.gics(text=rec["name"]),
        status=status, status_native=rec.get("status_native"),
        date_precision="day" if dates else "tbd", dates=dates,
        currency="INR", price_lo=price_lo, price_hi=price_hi,
        shares_offered=reg.get("shares_offered"),
        lot_size=lot, lot_cost_lc=(lot * price_hi) if (lot and price_hi) else None,
        deal_size_lc=rec.get("size_lc"),
        is_reit=ic.is_reit_name(rec["name"]),
        urls={"official": NSE_ISSUE_PAGE.format(sym=urllib.parse.quote(sym), series="SME" if board == "sme"
                                                else "EQ", typ="Active") if sym else None,
              "tracker": rec.get("url") or IG_URL},
        sources=sources,
    )
    if isinstance(reg.get("sub"), dict) and reg["sub"].get("source") == "NSE":
        row["sub"] = dict(reg["sub"])
    elif rec.get("sub_x") is not None:
        row["sub"] = {"total": rec["sub_x"], "qib": None, "nii": None, "retail": None,
                      "asof": rec.get("asof"), "source": "InvestorGain"}
    ic.derive_status(row, today)
    if row["status"] in ("allotted", "listed"):              # the price is final once the book is allotted
        row["issue_price"] = reg.get("issue_price") or rec.get("price") or price_hi
    return row


def attach_tracker(row: dict, rec: dict, trend: list[dict] | None, today: str | None = None) -> dict:
    """Merge a tracker record into an NSE row: GMP, missing dates, size, tracker URL, Sub fallback."""
    for k in ("allot", "list"):
        if rec["dates"].get(k) and not row["dates"].get(k):
            row["dates"][k] = rec["dates"][k]
    for k in ("open", "close"):
        if rec["dates"].get(k) and not row["dates"].get(k):
            row["dates"][k] = rec["dates"][k]
    own = row.get("deal_size_lc")                # shares × band top: exact for a share-count deal, but
    if rec.get("size_lc") and (not own or abs(own - rec["size_lc"]) > 0.005 * rec["size_lc"]):
        row["deal_size_lc"] = rec["size_lc"]     # low without the anchor portion (HD Fire: 499 vs 712 Cr)
        #                                          and high for a fixed-rupee fresh issue, whose share
        #                                          count is struck at the floor price (Fusion CX: 738 vs 702)
    if rec.get("board") == "sme" and rec.get("exchange") and rec["exchange"] != row.get("exchange"):
        LAST_RUN.setdefault("notes", []).append(
            f"exchange: NSE feed says {row.get('exchange')} for {row.get('name')}, tracker badge says "
            f"{rec['exchange']} SME (NSE kept)")
    if rec.get("lot") and not row.get("lot_size"):
        row["lot_size"] = rec["lot"]
        if row.get("price_hi"):
            row["lot_cost_lc"] = rec["lot"] * row["price_hi"]
    if rec.get("price") and not row.get("price_hi"):
        row["price_hi"] = rec["price"]
    if row.get("sub") is None and rec.get("sub_x") is not None:
        row["sub"] = {"total": rec["sub_x"], "qib": None, "nii": None, "retail": None,
                      "asof": rec.get("asof"), "source": "InvestorGain"}
    if rec.get("status_letter") == "L" and row.get("status") not in ic.TERMINAL_STATUSES:
        row["status"] = "listed"
        row["status_native"] = row.get("status_native") or "Listed"
    if today:
        ic.derive_status(row, today)
    if row.get("status") in ("allotted", "listed") and row.get("issue_price") is None and rec.get("price"):
        row["issue_price"] = rec["price"]
    row["urls"]["tracker"] = rec.get("url") or IG_URL
    if TRACKER["id"] not in row["sources"]:
        row["sources"].append(TRACKER["id"])
    if any(row["dates"].values()):
        row["date_precision"] = "day"
    g = gmp_block(rec, gmp_base(row), trend)
    if g is not None:
        row["gmp"] = g
    return row


def merge(nse_rows: list[dict], ig_recs: list[dict], today: str, trends: dict | None = None,
          registry: dict | None = None) -> list[dict]:
    """NSE rows + tracker records -> one row per issue (NSE terms win; tracker adds GMP/dates/size).

    A tracker name is matched to an NSE row by normalised name, then by the registry's symbol, then by
    a guarded word-prefix match; an unmatched name becomes a row of its own. A name the tracker lists
    twice is used once.
    """
    trends = trends or {}
    registry = registry or {}
    by_norm: dict[str, dict] = {}
    for r in nse_rows:
        by_norm.setdefault(norm_name(r["name"]), r)
    by_sym = {r["ticker"]: r for r in nse_rows if r.get("ticker")}
    out = list(nse_rows)
    used: set[str] = set()
    dup = 0
    for rec in ig_recs:
        norm = rec["norm"]
        if norm in used:
            dup += 1
            continue
        used.add(norm)
        row = by_norm.get(norm)
        ent = reg_lookup(norm, registry, rec)
        if row is None and ent and ent.get("symbol") in by_sym:
            row = by_sym[ent["symbol"]]
        if row is None:
            row = _fuzzy_match(norm, by_norm, rec)
        if row is not None:
            attach_tracker(row, rec, trends.get(norm), today)
            continue
        new = ig_to_row(rec, today, ent)
        g = gmp_block(rec, gmp_base(new), trends.get(norm))
        if g is not None:
            new["gmp"] = g
        out.append(new)
    if dup:
        LAST_RUN.setdefault("notes", []).append(f"tracker listed {dup} name(s) twice; first row used")
    ids: dict[str, int] = {}
    for r in out:
        n = ids.get(r["id"], 0)                 # two issuers must never share an id
        ids[r["id"]] = n + 1
        if n:
            r["id"] = f"{r['id']}-{n + 1}"
        ic.derive_status(r, today)
        ne = ic.next_event(r, today)
        close_d = r["dates"].get("close")
        if r["status"] == "open" and ne and ne["what"] == "open" and close_d and close_d >= today:
            ne = {"what": "close", "date": close_d}       # already open: what comes next is the close
        r["next_event"] = ne
        if r.get("lot_size") and r.get("price_hi") and not r.get("lot_cost_lc"):
            r["lot_cost_lc"] = r["lot_size"] * r["price_hi"]
    return out


def _fuzzy_match(norm: str, by_norm: dict, rec: dict | None = None) -> dict | None:
    """The ONE NSE row whose name _same_name_keys() accepts for a tracker name and that the tracker
    record does not veto (opening day, board, SME exchange). A second candidate also means no match —
    a wrong GMP on a deal is worse than a duplicate row."""
    cands = [by_norm[k] for k in _same_name_keys(norm, by_norm)]
    cands = [r for r in cands
             if not _vetoed(rec, (r.get("dates") or {}).get("open"), r.get("board"), r.get("exchange"))]
    return cands[0] if len(cands) == 1 else None


# --------------------------------------------------------------------------- fetch (I/O)
def _fetch_tracker(http, today: str) -> list[dict]:
    """One GET of the live-GMP page -> tracker records (never raises; LAST_RUN carries the outcome)."""
    info = LAST_RUN["investorgain"]
    try:
        r = http.get(IG_URL, headers=_IG_HEADERS, timeout=25, cache=(TRACKER["id"], "live_gmp", "html"),
                     ttl_h=IG_TTL_H)
    except ic.IpoFetchError as e:
        info["error"] = str(e)
        return []
    if not r.ok:
        info["error"] = f"HTTP {r.status}"
        return []
    recs, skipped = parse_investorgain(r.text, today, fetched_at=r.fetched_at)
    info.update({"status": "ok" if recs else "failed", "rows": len(recs), "skipped": skipped,
                 "fetched_at": r.fetched_at, "from_cache": r.from_cache})
    if not recs:
        info["error"] = "GMP table not found in the page"
    return recs


def _archived_terms(sym: str, series: str, today: str, max_age_days: int = DETAIL_REUSE_DAYS) -> dict | None:
    """parse_nse_detail() of the newest raw copy of an issue's /api/ipo-detail reply, when that copy is
    at most `max_age_days` old and already carries the price band — else None (the caller fetches).

    Only for issues that are not open yet: until bidding starts the reply holds terms (lot, full share
    count, fresh/OFS split, lead managers, RHP link) and an empty book, so asking NSE for it again every
    night buys nothing. The book of the copy is dropped."""
    base = ic.RAW_DIR / ic._safe_name(SOURCE["id"])
    name = ic._safe_name(f"detail_{sym}_{series}") + ".json"
    try:
        t = dt.date.fromisoformat(today)
        days = sorted((d for d in base.iterdir() if d.is_dir() and re.fullmatch(r"\d{8}", d.name)),
                      key=lambda d: d.name, reverse=True)
    except (OSError, ValueError):
        return None
    for d in days:
        age = (t - dt.datetime.strptime(d.name, "%Y%m%d").date()).days
        if age < 0:
            continue
        if age > max_age_days:
            break
        p = d / name
        if not p.exists():
            continue
        try:
            det = parse_nse_detail(json.loads(p.read_text("utf-8")))
        except (OSError, ValueError):
            return None
        if det.get("price_hi") is None:
            return None                      # band not announced when that copy was taken: ask again
        det["sub"] = None
        return det
    return None


def _merge_list_row(prev: dict, row: dict) -> None:
    """The current-issue record refines the upcoming-issues record of the same issue."""
    for f in ("status", "status_native"):
        if row.get(f):
            prev[f] = row[f]
    if row.get("sub"):
        prev["sub"] = row["sub"]
    for f in ("price_lo", "price_hi", "lot_size", "shares_offered"):
        if prev.get(f) is None and row.get(f) is not None:
            prev[f] = row[f]


def fetch(http, today: str, max_details: int | None = None, write_history: bool = True,
          use_past: bool | None = None) -> list[dict]:
    """Spec §7 contract: list of §5 ROW dicts for India (NSE + InvestorGain).

    Requests per run: 1 InvestorGain + NSE 1 handshake, 2 lists, ≤1 past-issues (cached 20 h) and
    ≤ MAX_NSE_DETAILS detail calls (open issues every run, a forthcoming issue once a week). Raises IpoFetchError only when BOTH sources gave nothing, so the
    caller keeps the previous snapshot; one source down still returns the other's rows.
    """
    today = ic.today_str(today)
    use_past = USE_PAST_ISSUES if use_past is None else bool(use_past)
    LAST_RUN.clear()
    LAST_RUN.update({"today": today, "notes": [],
                     "nse": {"status": "failed", "rows": 0, "skipped": 0, "details": 0,
                             "detail_failures": 0, "past": 0, "errors": []},
                     "investorgain": {"status": "failed", "rows": 0, "skipped": 0}})
    nse = LAST_RUN["nse"]
    ig_recs = _fetch_tracker(http, today)                 # independent of NSE
    reg = load_registry()

    nse_rows: list[dict] = []
    seen: dict[str, dict] = {}
    with _NseSession(http) as ses:
        ses.handshake()
        for url, key in ((NSE_UPCOMING, "upcoming"), (NSE_CURRENT, "current")):
            try:
                r, data = ses.api(url, cache=(SOURCE["id"], key, "json"))
            except ic.IpoFetchError as e:
                nse["errors"].append(f"{key}: {e}")
                continue
            if data is None:
                nse["errors"].append(f"{key}: HTTP {r.status}")
                continue
            rows, skipped = parse_nse_list(data, today, asof=r.fetched_at)
            nse["skipped"] += skipped
            nse.setdefault("fetched_at", r.fetched_at)
            nse["status"] = "ok"
            for row in rows:
                k = row.get("ticker") or norm_name(row["name"])
                if k in seen:
                    _merge_list_row(seen[k], row)
                else:
                    seen[k] = row
                    nse_rows.append(row)
        reg = update_registry(reg, nse_rows, today)

        if use_past and nse["status"] == "ok":            # symbols + issue prices of the listed names
            try:
                r, data = ses.api(NSE_PAST, cache=(SOURCE["id"], "past_issues", "json"), ttl_h=PAST_TTL_H)
                if data is None:
                    nse["errors"].append(f"past: HTTP {r.status}")
                else:
                    past, pskip = parse_nse_past(data, today)
                    registry_from_past(reg, past, today)
                    nse["past"], nse["skipped"] = len(past), nse["skipped"] + pskip
            except ic.IpoFetchError as e:
                nse["errors"].append(f"past: {e}")

        # detail calls, most perishable first (the run may be cut short by fetch_ipo's request budget):
        #   1. the book of every OPEN issue, mainboard then SME — it changes all day;
        #   2. the final book of issues NSE has just dropped (closed, not yet listed — once per issue,
        #      remembered in the registry);
        #   3. the terms of forthcoming issues — static until bidding starts, so a raw copy from the
        #      last DETAIL_REUSE_DAYS that already has the price band is parsed again instead (0 requests).
        order = sorted(nse_rows, key=lambda r: (0 if r.get("status") == "open" else 1,
                                                r["dates"].get("open") or "9"))
        live_syms = {r["ticker"] for r in nse_rows if r.get("ticker")}
        eq = [("live", r) for r in order if r.get("board") == "main" and r.get("ticker")][:MAX_EQ_DETAILS]
        sme = [("live", r) for r in order if r.get("board") == "sme" and r.get("ticker")][:MAX_SME_DETAILS]
        opened = [c for c in eq + sme if c[1].get("status") == "open"]
        ahead = []
        for c in eq + sme:
            row = c[1]
            if row.get("status") == "open":
                continue
            det = _archived_terms(row["ticker"], "SME" if row.get("board") == "sme" else "EQ", today) \
                if nse["status"] == "ok" and max_details != 0 else None
            if det is None:
                ahead.append(c)
                continue
            if row.get("price_hi") is not None:          # the list feed is newer than the archived copy
                det["price_lo"] = det["price_hi"] = None
            apply_detail(row, det)
            nse["details_reused"] = nse.get("details_reused", 0) + 1
        closed, queued = [], set()
        for rec in ig_recs:
            ent = reg_lookup(rec["norm"], reg, rec)
            if (ent and ent.get("symbol") and ent["symbol"] not in live_syms and ent["symbol"] not in queued
                    and not ent.get("sub_final") and rec.get("status") in ("closed", "allotted")):
                closed.append(("closed", ent))
                queued.add(ent["symbol"])
        todo = (opened + closed[:MAX_CLOSED_DETAILS] + ahead)[:MAX_NSE_DETAILS]
        if max_details is not None:
            todo = todo[: max(0, int(max_details))]
        if nse["status"] != "ok":
            todo = []
        for kind, obj in todo:
            sym = obj["ticker"] if kind == "live" else obj["symbol"]
            series = "SME" if obj.get("board") == "sme" else "EQ"
            try:
                r, data = ses.api(NSE_DETAIL, params={"symbol": sym, "series": series},
                                  cache=(SOURCE["id"], f"detail_{sym}_{series}", "json"))
                if data is None:
                    raise ic.IpoFetchError(f"HTTP {r.status}")
                det = parse_nse_detail(data, fetched_at=r.fetched_at)
                if kind == "live":
                    apply_detail(obj, det)
                else:
                    if det.get("sub"):
                        obj["sub"], obj["sub_final"] = det["sub"], True
                    for k in ("lot_size", "price_lo", "price_hi"):
                        if obj.get(k) is None and det.get(k) is not None:
                            obj[k] = det[k]
                nse["details"] += 1
            except Exception as e:            # noqa: BLE001 — a detail failure keeps the list row
                nse["detail_failures"] += 1
                nse["errors"].append(f"detail {sym}: {e}")
    nse["rows"] = len(nse_rows)
    reg = update_registry(reg, nse_rows, today)          # again: lot, band and book from the details

    if not nse_rows and not ig_recs:
        raise ic.IpoFetchError("India: NSE and InvestorGain both returned nothing — "
                               f"NSE {nse['errors'] or nse['status']}; "
                               f"InvestorGain {LAST_RUN['investorgain'].get('error')}")

    # ---- registry, history, trends, merge
    if write_history:
        save_registry(reg)
        if ig_recs:
            try:
                last = ic.read_history(GMP_HISTORY_ID, days=1)
                prev = last[-1][1] if last and last[-1][0] == today else None
                ic.append_history(GMP_HISTORY_ID, gmp_history_payload(ig_recs, today, prev), day=today)
            except OSError as e:              # pragma: no cover
                LAST_RUN["notes"].append(f"history not saved: {e}")
    trends = build_trends(ig_recs, today)
    rows = merge(nse_rows, ig_recs, today, trends, reg)
    LAST_RUN["rows"] = len(rows)
    LAST_RUN["with_gmp"] = sum(1 for r in rows if r.get("gmp"))
    LAST_RUN["with_sub"] = sum(1 for r in rows if r.get("sub"))
    LAST_RUN["with_ticker"] = sum(1 for r in rows if r.get("ticker"))
    return rows


def summary_line() -> str:
    n, g = LAST_RUN.get("nse", {}), LAST_RUN.get("investorgain", {})
    return (f"in: {LAST_RUN.get('rows', 0)} rows · NSE {n.get('status')} {n.get('rows', 0)} live issues, "
            f"{n.get('details', 0)} details ({n.get('detail_failures', 0)} failed), {n.get('past', 0)} past "
            f"issues · InvestorGain {g.get('status')} {g.get('rows', 0)} table rows · gmp on "
            f"{LAST_RUN.get('with_gmp', 0)}, sub on {LAST_RUN.get('with_sub', 0)}, ticker on "
            f"{LAST_RUN.get('with_ticker', 0)}")


# --------------------------------------------------------------------------- CLI
if __name__ == "__main__":
    args = sys.argv[1:]
    offline = "--offline" in args
    verbose = "--verbose" in args or "-v" in args
    max_details = None
    if "--max-details" in args:
        max_details = int(args[args.index("--max-details") + 1])
    today = dt.date.today().isoformat()
    for a in args:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", a):
            today = a
    if "--ig-cache-h" in args:
        IG_TTL_H = float(args[args.index("--ig-cache-h") + 1])
    max_requests = int(args[args.index("--max-requests") + 1]) if "--max-requests" in args else None
    _http = ic.Http(min_gap_s=1.5, offline=offline, verbose=verbose, max_requests=max_requests)
    try:
        rows = fetch(_http, today, max_details=max_details, write_history="--no-history" not in args,
                     use_past=False if "--no-past" in args else None)
    except ic.IpoFetchError as e:
        print(f"in: FAILED — {e}")
        sys.exit(1)
    print(summary_line())
    print(f"requests: {_http.n_requests}; notes: {LAST_RUN.get('notes')}; nse errors: {LAST_RUN['nse'].get('errors')}")
    bad = [(r["id"], ic.validate_row(r)) for r in rows if ic.validate_row(r)]
    print(f"validate_row problems: {bad or 'none'}")
    if rows:
        sample = next((r for r in rows if r.get("gmp") and r.get("sub")), None) or \
            next((r for r in rows if r.get("gmp")), rows[0])
        print(json.dumps(sample, ensure_ascii=False, indent=1, default=str))
