"""IPO history (v2) — shared helpers for ipo_hist_<cc>.py, ipo_hist_fetch.py and build_ipo_history.py.

Contract: state/briefs/ipo-v2-filters-history.md "History data contract". Every IPO listed since
2021-01-01 in the live feed's seven markets, one row per listing, written columnar to
web/data/ipo_history.json by build_ipo_history.py.

Row (a dict with exactly the COLS keys; keys that start with "_" are private working keys that the
builder drops before writing):
    id            "<cc lower>:<ticker or native code>" — the live feed's id, so a deal in both joins
                  (us:CTY · jp:660A · hk:02636 with the 5-digit code · in:SYMBOL · kr:005930 · …)
    ticker, tv_symbol, name (native), name_en (English / Latin), market (live feed names), cc,
    exchange (canonical: NASDAQ NYSE AMEX TSE HKEX …), board (main sme gem growth … or the venue's
    own tier word), sector (GICS-11 or "Other"), industry, list_date (YYYY-MM-DD), currency,
    issue_price, deal_size_lc, deal_size_usd, mcap_usd (current, TradingView), is_spac, is_reit,
    lead_managers [str], day1_ret / since_ret (FRACTIONS: 0.12 = +12%), day1_src ("exchange" |
    "tv" | None), last, last_asof, trading (False once TradingView no longer resolves the symbol).
    Market modules leave the pricing keys (last, last_asof, since_ret, trading, mcap_usd) None.

API
    COLS, PRICING_KEYS, new_row(**kw), validate_row(row) -> [problems], make_id(cc, code)
    is_spac(name, ticker=None, price=None, cc=None), is_reit(name)
    month_list(since, until) -> ["YYYY-MM", …]; weekdays_apart(a, b) -> int
    Checkpoints  data/ipo_history/<cc>.json  {"cc","market","since","until","as_of","written_at",
                 "source": {...status...}, "n", "rows": [row dicts]}
                 write_checkpoint(cc, rows, source, since, until) · read_checkpoint(cc) ·
                 merge_rows(old, new) (by id; a new non-null value wins, old values fill blanks)
    Raw archive  data/ipo_history/raw/<src>/<key>.<ext> (+ .meta.json): cached_get(http, url, src,
                 key, ext, max_age_h=None) — max_age_h None keeps a copy forever (a past year's page
                 never changes), N refetches when older than N hours. OFFLINE (or env
                 IPO_HIST_OFFLINE=1) serves archived copies only and raises IpoFetchError otherwise.
    FX           FxHistory(path=data/fx_series.parquet).per_usd(ccy, day) -> (rate, how):
                 the listing month's average from the repo's TradingView FX history ("month"), else
                 the live feed's current rate from web/data/ipo.json fx_per_usd ("current"), else
                 ipo_common.FX_FALLBACK ("table"); (None, "missing") when unknown.
    Pricing      day1_and_since(issue, list_date, bars, last, src_day1=None) -> dict — the split guard:
                 with a source day-1 move, since = (1 + day1) × last ÷ TV day-1 close − 1 (TV bars are
                 split-adjusted, so the ratio survives a split); with a TradingView-only day 1 the first
                 daily bar must sit within ±3 trading days of list_date and open at 0.5×–3× the issue
                 price (else a split or reverse split since listing makes the ratio wrong → None).
    Output       columnar(rows) -> {"cols","rows"}; stats_by_year(rows)

Stdlib only at import (pandas is imported lazily by FxHistory). Honesty: no fair-value / upside /
consensus / rating key may exist (ipo_common.forbidden_keys); post-listing prices are TradingView's.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402
import ipo_common as ic  # noqa: E402

SINCE = "2021-01-01"
MARKETS = ("US", "IN", "HK", "JP", "TW", "KR", "CN")       # live feed order
MARKET_NAMES = {cc: ic.CC_MARKET[cc] for cc in MARKETS}

COLS = ["id", "ticker", "tv_symbol", "name", "name_en", "market", "cc", "exchange", "board", "sector",
        "industry", "list_date", "currency", "issue_price", "deal_size_lc", "deal_size_usd", "mcap_usd",
        "is_spac", "is_reit", "lead_managers", "day1_ret", "day1_src", "last", "last_asof", "since_ret",
        "trading", "is_direct", "kind"]   # is_direct (2026-10-16): a US direct listing — listed, but no offering, so no size
# kind (2026-10-20, IPO v3): ipo · direct · spac · fpo · second_listing · reit_invit — set by build_ipo_history from
# ipo_kind.kind_of (None in the per-market checkpoints). Appended LAST: web/ipo.js maps columns by name.
KINDS = ("ipo", "direct", "spac", "fpo", "second_listing", "reit_invit")
PRICING_KEYS = ("last", "last_asof", "since_ret", "trading", "mcap_usd")
DAY1_SRCS = ("exchange", "tv")
_DEFAULTS = {"sector": "Other", "is_spac": False, "is_reit": False, "is_direct": False, "lead_managers": []}

HIST_DIR = config.DATA_DIR / "ipo_history"
RAW_DIR = HIST_DIR / "raw"
OUT_PATH = config.WEB_DATA_DIR / "ipo_history.json"
LIVE_PATH = config.WEB_DATA_DIR / "ipo.json"
FX_PARQUET = config.DATA_DIR / "fx_series.parquet"

OFFLINE = False                      # ipo_hist_fetch --offline sets it; env IPO_HIST_OFFLINE=1 too

_ID_RE = re.compile(r"^[a-z]{2}:\S{1,80}$")
_TV_RE = re.compile(r"^[A-Z0-9_]+:[A-Z0-9][A-Z0-9._\-]*$")
_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def set_dirs(hist_dir, out_path=None, live_path=None, fx_parquet=None):
    """Re-point the checkpoint / raw / output paths (tests use a temp dir)."""
    global HIST_DIR, RAW_DIR, OUT_PATH, LIVE_PATH, FX_PARQUET
    HIST_DIR = Path(hist_dir)
    RAW_DIR = HIST_DIR / "raw"
    if out_path is not None:
        OUT_PATH = Path(out_path)
    if live_path is not None:
        LIVE_PATH = Path(live_path)
    if fx_parquet is not None:
        FX_PARQUET = Path(fx_parquet)


def now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def today() -> str:
    return dt.date.today().isoformat()


# --------------------------------------------------------------------------- rows
def new_row(**kw) -> dict:
    """A row with every COLS key present (None / False / [] / "Other" defaults). Unknown keys raise
    TypeError unless they start with "_" (private working keys the builder drops)."""
    row = {c: (list(_DEFAULTS[c]) if isinstance(_DEFAULTS.get(c), list) else _DEFAULTS.get(c)) for c in COLS}
    bad = [k for k in kw if k not in row and not str(k).startswith("_")]
    if bad:
        raise TypeError(f"new_row(): unknown key(s) {bad}; allowed: {COLS}")
    row.update(kw)
    if row.get("cc") and not row.get("market"):
        row["market"] = ic.CC_MARKET.get(row["cc"])
    if row.get("sector") in (None, ""):
        row["sector"] = "Other"
    if row.get("lead_managers") is None:
        row["lead_managers"] = []
    return row


def make_id(cc, code) -> str | None:
    """'<cc lower>:<code>' — the live feed's id rule (HK passes the 5-digit code: hk:02636)."""
    if not cc or code is None:
        return None
    c = str(code).strip()
    if not c or re.search(r"\s", c):
        return None
    return f"{str(cc).strip().lower()}:{c}"


def hk_code5(code) -> str | None:
    """HKEX stock code -> 5 digits ('9600' / 9600 -> '09600'); None when not a code."""
    s = str(code if code is not None else "").strip()
    if s.endswith(".0"):
        s = s[:-2]
    if not s.isdigit() or int(s) <= 0 or len(s) > 5:
        return None
    return s.zfill(5)


def _is_day(v) -> bool:
    if not isinstance(v, str) or not _DAY_RE.match(v):
        return False
    try:
        dt.date.fromisoformat(v)
        return True
    except ValueError:
        return False


def _num_ok(v, positive=True) -> bool:
    if v is None:
        return True
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return False
    return v > 0 if positive else True


def validate_row(row: dict) -> list[str]:
    """Problems with one row ([] = valid). Private "_" keys are ignored."""
    p: list[str] = []
    if not isinstance(row, dict):
        return ["not a dict"]
    missing = [c for c in COLS if c not in row]
    if missing:
        p.append(f"missing keys {missing}")
    extra = [k for k in row if k not in COLS and not str(k).startswith("_")]
    if extra:
        p.append(f"unknown keys {extra}")
    fk = ic.forbidden_keys({k: v for k, v in row.items() if not str(k).startswith("_")})
    if fk:
        p.append(f"forbidden keys {fk}")
    rid, cc = row.get("id"), row.get("cc")
    if not isinstance(rid, str) or not _ID_RE.match(rid):
        p.append(f"bad id {rid!r}")
    elif not isinstance(cc, str) or rid.split(":", 1)[0] != cc.lower():
        p.append(f"id {rid!r} does not match cc {cc!r}")
    if cc not in ic.CC_MARKET:
        p.append(f"bad cc {cc!r}")
    elif row.get("market") != ic.CC_MARKET[cc]:
        p.append(f"market {row.get('market')!r} != {ic.CC_MARKET[cc]!r}")
    if not (row.get("name") or row.get("name_en")):
        p.append("no name")
    if not _is_day(row.get("list_date")):
        p.append(f"bad list_date {row.get('list_date')!r}")
    if row.get("last_asof") is not None and not _is_day(row.get("last_asof")):
        p.append(f"bad last_asof {row.get('last_asof')!r}")
    tv = row.get("tv_symbol")
    if tv is not None and (not isinstance(tv, str) or not _TV_RE.match(tv)):
        p.append(f"bad tv_symbol {tv!r}")
    for k in ("ticker", "name", "name_en", "exchange", "board", "industry"):
        v = row.get(k)
        if v is not None and not isinstance(v, str):
            p.append(f"{k} not a string")
    ccy = row.get("currency")
    if ccy is not None and not (isinstance(ccy, str) and re.fullmatch(r"[A-Z]{3}", ccy)):
        p.append(f"bad currency {ccy!r}")
    if row.get("sector") not in ic.SECTORS:
        p.append(f"bad sector {row.get('sector')!r}")
    for k in ("issue_price", "deal_size_lc", "deal_size_usd", "mcap_usd", "last"):
        if not _num_ok(row.get(k)):
            p.append(f"bad {k} {row.get(k)!r}")
    for k in ("day1_ret", "since_ret"):
        v = row.get(k)
        if v is not None and (not _num_ok(v, positive=False) or v <= -1):
            p.append(f"bad {k} {v!r}")
    if row.get("day1_src") not in (None,) + DAY1_SRCS:
        p.append(f"bad day1_src {row.get('day1_src')!r}")
    if row.get("day1_src") is None and row.get("day1_ret") is not None:
        p.append("day1_ret without day1_src")
    for k in ("is_spac", "is_reit"):
        if not isinstance(row.get(k), bool):
            p.append(f"{k} not a bool")
    if row.get("trading") is not None and not isinstance(row.get("trading"), bool):
        p.append("trading not a bool/None")
    lm = row.get("lead_managers")
    if not isinstance(lm, list) or any(not isinstance(x, str) for x in lm):
        p.append("lead_managers not a list of str")
    if row.get("kind") is not None and row.get("kind") not in KINDS:
        p.append(f"bad kind {row.get('kind')!r}")
    return p


# --------------------------------------------------------------------------- classification
_SPAC_EXTRA_RE = re.compile(r"(?i)\bacquisitions?\s+(?:[ivx]+\s+|\d+\s+)?(?:corp|co\b|company|group|holdings?|"
                            r"ltd|limited|plc|inc|partners|corporation)|blank[- ]check|special purpose acquisition|"
                            r"\bspac\b|스팩|기업인수목적")
_SPAC_PREFIX_RE = re.compile(r"\bSPAC(?=[A-Z][a-z])")
_REIT_EXTRA_RE = re.compile(r"(?i)\breit\b|real estate investment trust|\binvit\b|infrastructure investment trust|"
                            r"investment corporation|リート|투자회사|리츠")


def is_spac(name, ticker=None, price=None, cc=None) -> bool:
    """Name test (ipo_common.is_spac_name + the live US module's extra spellings + Korean 스팩), plus the
    US unit shape: a $10.00 deal whose ticker ends in U ('MBTCU') is a SPAC unit offering."""
    if name and (ic.is_spac_name(name) or _SPAC_EXTRA_RE.search(str(name)) or _SPAC_PREFIX_RE.search(str(name))):
        return True
    if (cc or "").upper() == "US" and ticker and price is not None:
        t = str(ticker).upper()
        if len(t) >= 4 and t.endswith("U") and abs(float(price) - 10.0) < 1e-9:
            return True
    return False


def is_reit(name) -> bool:
    return bool(name) and (ic.is_reit_name(name) or bool(_REIT_EXTRA_RE.search(str(name))))


# --------------------------------------------------------------------------- dates
def month_list(since, until) -> list[str]:
    a = dt.date.fromisoformat(str(since)[:10]).replace(day=1)
    b = dt.date.fromisoformat(str(until)[:10]).replace(day=1)
    out = []
    while a <= b:
        out.append(f"{a.year:04d}-{a.month:02d}")
        a = (a.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return out


def months_back(n, until=None) -> str:
    """First day of the month n-1 months before `until` (n=1 -> this month's 1st)."""
    u = dt.date.fromisoformat(str(until or today())[:10]).replace(day=1)
    for _ in range(max(0, int(n) - 1)):
        u = (u - dt.timedelta(days=1)).replace(day=1)
    return u.isoformat()


def weekdays_apart(a, b) -> int | None:
    """Mon–Fri days from a to b, absolute (same day = 0, Fri -> Mon = 1)."""
    try:
        x = dt.date.fromisoformat(str(a)[:10])
        y = dt.date.fromisoformat(str(b)[:10])
    except ValueError:
        return None
    if x > y:
        x, y = y, x
    n, d = 0, x
    while d < y:
        d += dt.timedelta(days=1)
        if d.weekday() < 5:
            n += 1
    return n


def in_window(day, since, until) -> bool:
    return bool(day) and str(since)[:10] <= str(day)[:10] <= str(until)[:10]


# --------------------------------------------------------------------------- raw archive
def _offline() -> bool:
    return OFFLINE or bool(os.environ.get("IPO_HIST_OFFLINE"))


def raw_paths(src, key, ext):
    p = RAW_DIR / ic._safe_name(src) / f"{ic._safe_name(key)}.{str(ext).lstrip('.')}"
    return p, p.with_name(p.name + ".meta.json")


def cached_get(http, url, src, key, ext, max_age_h=None, headers=None, encoding=None, params=None):
    """GET through the history raw archive. A copy younger than max_age_h hours (any age when None)
    is served without a request; otherwise fetch, and archive a 2xx reply. Offline: archive or
    IpoFetchError. Returns ipo_common.Resp."""
    p, meta_p = raw_paths(src, key, ext)
    if p.exists():
        meta = ic._read_json(meta_p) or {}
        fresh = True
        if max_age_h is not None and not _offline():
            try:
                ts = dt.datetime.fromisoformat(meta["fetched_at"]).timestamp()
            except (KeyError, TypeError, ValueError):
                ts = p.stat().st_mtime
            fresh = (dt.datetime.now().timestamp() - ts) <= float(max_age_h) * 3600
        if fresh:
            return ic.Resp(meta.get("status", 200), p.read_bytes(), meta.get("url", url), meta.get("headers"),
                           fetched_at=meta.get("fetched_at"), from_cache=True, encoding=encoding)
    if _offline():
        raise ic.IpoFetchError(f"offline: no archived copy for {url}")
    resp = http.get(url, headers=headers, params=params, encoding=encoding)
    if resp.ok and resp.data:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
        tmp.write_bytes(resp.data)
        os.replace(tmp, p)
        ic.atomic_write_json(meta_p, {"url": resp.url, "status": resp.status, "fetched_at": resp.fetched_at or now_iso(),
                                      "headers": {k: v for k, v in (resp.headers or {}).items()
                                                  if k.lower() in ("content-type", "last-modified", "etag", "date")}})
    return resp


def new_http(budget=None, min_gap_s=1.5):
    """ipo_common.Http with the run's request budget (polite per-host gap, one retry, 429 breaker)."""
    return ic.Http(min_gap_s=min_gap_s, max_requests=budget, offline=_offline())


# --------------------------------------------------------------------------- checkpoints
def checkpoint_path(cc) -> Path:
    return HIST_DIR / f"{str(cc).lower()}.json"


def read_checkpoint(cc) -> dict | None:
    d = ic._read_json(checkpoint_path(cc))
    return d if isinstance(d, dict) and isinstance(d.get("rows"), list) else None


def write_checkpoint(cc, rows, source, since=SINCE, until=None) -> Path:
    cc = str(cc).upper()
    rows = sorted(rows, key=lambda r: (r.get("list_date") or "", r.get("id") or ""))
    env = {"cc": cc, "market": ic.CC_MARKET.get(cc), "since": since, "until": until or today(),
           "as_of": today(), "written_at": now_iso(), "source": source, "n": len(rows), "rows": rows}
    return ic.atomic_write_json(checkpoint_path(cc), env)


def _blank(v) -> bool:
    return v is None or v == "" or v == [] or (v == "Other")


SAME_LISTING_DAYS = 45


def _days_apart(a, b) -> int:
    try:
        return abs((dt.date.fromisoformat(str(a)[:10]) - dt.date.fromisoformat(str(b)[:10])).days)
    except ValueError:
        return 0


def dedupe_listings(rows) -> list[dict]:
    """One row per listing. Rows sharing an id within SAME_LISTING_DAYS of each other are one deal
    (merged, the earlier list date kept); further apart they are two companies that used the same
    code / ticker (HK codes and US SPAC tickers are recycled): the newest keeps the plain id — the
    live feed's — and each older one becomes '<id>@<list_date>', with tv_symbol cleared because
    TradingView's symbol now belongs to the newer company."""
    by: dict[str, list[tuple[int, dict]]] = {}
    for pos, r in enumerate(rows):
        if isinstance(r, dict) and r.get("id"):
            base = r["id"].split("@", 1)[0]
            by.setdefault(base, []).append((pos, dict(r, id=base)))
    out = []
    for base, group in by.items():
        group.sort(key=lambda pr: (pr[1].get("list_date") or "", pr[0]))
        clusters: list[list[tuple[int, dict]]] = []
        for pr in group:
            if clusters and _days_apart(clusters[-1][0][1].get("list_date"), pr[1].get("list_date")) <= SAME_LISTING_DAYS:
                clusters[-1].append(pr)
            else:
                clusters.append([pr])
        merged = []
        for cl in clusters:
            first_day = min((r.get("list_date") for _, r in cl if r.get("list_date")), default=None)
            cl.sort(key=lambda pr: pr[0])             # input order: a later row (tonight's fetch) wins
            m = dict(cl[0][1])
            for _, r in cl[1:]:
                m = merge_rows([m], [r])[0]
            m["list_date"] = first_day
            if m.get("tv_symbol") is None:
                m["tv_symbol"] = next((r.get("tv_symbol") for _, r in reversed(cl) if r.get("tv_symbol")), None)
            merged.append(m)
        for i, m in enumerate(merged):
            if i < len(merged) - 1:
                m["id"] = f"{base}@{m['list_date']}"
                m["tv_symbol"] = None
            else:
                m["id"] = base
            out.append(m)
    return out


def merge_rows(old, new) -> list[dict]:
    """Union by id. For an id in both, the new row's non-blank values win and the old row fills its
    blanks (a re-fetch never loses a field an earlier fetch had); rows only in `old` are kept."""
    out: dict[str, dict] = {}
    for r in old or []:
        if isinstance(r, dict) and r.get("id"):
            out[r["id"]] = dict(r)
    for r in new or []:
        if not isinstance(r, dict) or not r.get("id"):
            continue
        prev = out.get(r["id"])
        if prev is None:
            out[r["id"]] = dict(r)
            continue
        merged = dict(prev)
        for k, v in r.items():
            if not _blank(v) or k not in merged or (k in ("is_spac", "is_reit") and v):
                merged[k] = v
        out[r["id"]] = merged
    return list(out.values())


# --------------------------------------------------------------------------- FX
class FxHistory:
    """Units of currency per USD at the listing month (see module doc). `frame` (a DataFrame with
    symbol/date/value) and `current` ({ccy: rate}) are injectable for tests."""

    def __init__(self, path=None, frame=None, current=None, live_path=None):
        self._month: dict[str, dict[str, float]] | None = None
        self._path = Path(path) if path else None
        self._frame = frame
        self._current = current
        self._live_path = Path(live_path) if live_path else None
        self.used: dict[str, int] = {}

    def _load(self):
        if self._month is not None:
            return
        self._month = {}
        df = self._frame
        if df is None:
            p = self._path or FX_PARQUET
            try:
                import pandas as pd
                df = pd.read_parquet(p)
            except Exception as e:          # noqa: BLE001 — the parquet is optional
                print(f"  WARN fx history unavailable ({type(e).__name__}: {e}) — current FX used", file=sys.stderr)
                df = None
        if df is not None and len(df):
            df = df.dropna(subset=["value"])
            df = df[df["value"] > 0]
            keys = df["date"].astype(str).str[:7]
            g = df.assign(m=keys).groupby(["symbol", "m"])["value"].mean()
            for (sym, m), v in g.items():
                self._month.setdefault(str(sym).upper(), {})[m] = float(v)
        if self._current is None:
            live = ic._read_json(self._live_path or LIVE_PATH) or {}
            cur = live.get("fx_per_usd") if isinstance(live, dict) else None
            self._current = {str(k).upper(): float(v) for k, v in (cur or {}).items()
                             if isinstance(v, (int, float)) and v > 0}

    def per_usd(self, ccy, day=None) -> tuple[float | None, str]:
        c = (ccy or "USD").upper()
        if c == "USD":
            return 1.0, "usd"
        self._load()
        series = self._month.get(c) or {}
        if day and series:
            m = str(day)[:7]
            if m in series:
                self._tally("month")
                return series[m], "month"
            earlier = [k for k in series if k <= m]
            if earlier and m <= max(series):
                self._tally("month")
                return series[max(earlier)], "month"
        if c in (self._current or {}):
            self._tally("current")
            return self._current[c], "current"
        if c in ic.FX_FALLBACK:
            self._tally("table")
            return ic.FX_FALLBACK[c], "table"
        self._tally("missing")
        return None, "missing"

    def _tally(self, how):
        self.used[how] = self.used.get(how, 0) + 1

    def to_usd(self, v, ccy, day=None) -> float | None:
        if v is None:
            return None
        rate, _ = self.per_usd(ccy, day)
        return float(v) / rate if rate else None


# --------------------------------------------------------------------------- pricing (pure)
DAY1_TOL_DAYS = 3
OPEN_BAND = (0.5, 3.0)
DAY1_BOUNDS = (-0.95, 20.0)
SINCE_BOUNDS = (-0.999, 50.0)


def _pos(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) and f > 0 else None


def day1_and_since(issue, list_date, bars, last, src_day1=None) -> dict:
    """{"day1_ret", "day1_src", "since_ret", "why"} for one listing.

    bars: the first daily bars TradingView has, ascending [[date, open, high, low, close], …]
    (split-adjusted). last: the latest TradingView price (same basis). src_day1: a day-1 move the
    source printed (fraction) or None. See the module doc for the guard."""
    if bars and list_date:                     # TradingView often opens a series with a placeholder bar at the offer
        bars = [b for b in bars if b and str(b[0]) >= str(list_date)]   # dated before the listing: day 1 is ON/AFTER it
    first = bars[0] if bars else None
    f_day, f_open, f_close = (first[0], _pos(first[1]), _pos(first[4])) if first else (None, None, None)
    near = bool(f_day) and list_date is not None and (weekdays_apart(list_date, f_day) or 0) <= DAY1_TOL_DAYS \
        and weekdays_apart(list_date, f_day) is not None
    last = _pos(last)
    issue = _pos(issue)
    out = {"day1_ret": None, "day1_src": None, "since_ret": None, "why": None}
    if src_day1 is not None:
        out["day1_ret"], out["day1_src"] = float(src_day1), "exchange"
        if near and f_close and last:
            out["since_ret"] = (1.0 + float(src_day1)) * (last / f_close) - 1.0
        else:
            out["why"] = "no TradingView day-1 bar near the listing date" if not near else "no last price"
    elif not first:
        out["why"] = "no TradingView bars"
    elif not near:
        out["why"] = f"first TradingView bar {f_day} is more than {DAY1_TOL_DAYS} trading days from {list_date}"
    elif not issue:
        out["why"] = "no issue price"
    elif not f_open or not f_close:
        out["why"] = "first bar has no open/close"
    elif not (OPEN_BAND[0] <= f_open / issue <= OPEN_BAND[1]):
        out["why"] = f"first open {f_open:g} is {f_open / issue:.2f}x the issue price (split since listing?)"
    else:
        out["day1_ret"], out["day1_src"] = f_close / issue - 1.0, "tv"
        if last:
            out["since_ret"] = (1.0 + out["day1_ret"]) * (last / f_close) - 1.0
    d1 = out["day1_ret"]
    if d1 is not None and not (DAY1_BOUNDS[0] <= d1 <= DAY1_BOUNDS[1]):
        out.update(day1_ret=None, day1_src=None, since_ret=None, why=f"day-1 move {d1:+.2f} out of bounds")
    s = out["since_ret"]
    if s is not None and not (SINCE_BOUNDS[0] <= s <= SINCE_BOUNDS[1]):
        out.update(since_ret=None, why=f"since-offer return {s:+.2f} out of bounds")
    for k in ("day1_ret", "since_ret"):
        if out[k] is not None:
            out[k] = round(out[k], 4)
    return out


# --------------------------------------------------------------------------- output
def columnar(rows) -> dict:
    return {"cols": list(COLS), "rows": [[r.get(c) for c in COLS] for r in rows]}


def rows_from_columnar(payload) -> list[dict]:
    cols = payload.get("cols") or []
    return [dict(zip(cols, vals)) for vals in payload.get("rows") or []]


def stats_by_year(rows) -> dict:
    out: dict[str, dict] = {}
    for r in rows:
        y = str(r.get("list_date") or "")[:4]
        if not y:
            continue
        s = out.setdefault(y, {"n": 0, "usd": 0.0, "n_spac": 0})
        s["n"] += 1
        if r.get("deal_size_usd"):
            s["usd"] += float(r["deal_size_usd"])
        if r.get("is_spac"):
            s["n_spac"] += 1
    for s in out.values():
        s["usd"] = round(s["usd"])
    return dict(sorted(out.items()))


def year_table(rows) -> dict:
    """{cc: {year: n}} — the sanity print of ipo_hist_fetch / build_ipo_history."""
    t: dict[str, dict[str, int]] = {}
    for r in rows:
        y = str(r.get("list_date") or "????")[:4]
        t.setdefault(r.get("cc") or "?", {}).setdefault(y, 0)
        t[r.get("cc") or "?"][y] += 1
    return t


def print_year_table(rows, out=None):
    out = out or sys.stdout
    t = year_table(rows)
    years = sorted({y for v in t.values() for y in v})
    print("cc   " + " ".join(f"{y:>6}" for y in years) + "   total", file=out)
    for cc in sorted(t, key=lambda c: MARKETS.index(c) if c in MARKETS else 99):
        print(f"{cc:<4} " + " ".join(f"{t[cc].get(y, 0):>6}" for y in years) + f"   {sum(t[cc].values()):>5}", file=out)
