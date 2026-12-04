"""Agent E4-IN — India (NSE) options engine -> web/data/options_india.json.

Nightly NSE F&O options analytics off TradingView's anonymous options surface.
This is the India sibling of the retired yfinance `engine_options.py` (US) and
the IBKR engine: it emits rows with the SAME schema so `web/app.js` can merge
`options_india.json` onto `options.json` (extraFile) and the options tab shows
US + NSE names in one grid.

Two TradingView channels (both anonymous, no login), reverse-engineered and
frozen in archive/india_options_todo/india_options_report.md:
  * `.../symbols/NSE-{TVCODE}/options-chain/` HTML embeds an `optionsInfo` JSON
    block (expiry list, per-series lot size, exercise style) — the F&O metadata.
  * `scanner.tradingview.com/options/scan2` POST returns bid/ask, IV, bid_iv,
    ask_iv, delta/gamma/theta/vega/rho and theoPrice for every strike/right of
    the named (root, expiration) pairs — the greeks/IV chain.

HARD LIMIT (frozen finding, not re-probed): TradingView serves NO open interest,
contract volume or LTP for NSE options anywhere in its anonymous surface. So
`oi_total`, `opt_vol` and `pc_ratio` are null by design and the `method` string
says so. IV-rank accrues over time in data/options_history_india/.

Data is 15-min-delayed entitlement (NSE_DLY); pulled after the 15:30 IST close
it is settled EOD, which is exactly this job's use.

Side outputs:
  data/india_options_meta.json                    F&O metadata cache (weekly refresh)
  data/india_options_chains/<date>.parquet        raw pulled chain rows (audit)
  data/options_history_india/<date>.csv           daily IV snapshot (IV-rank accrual)
"""
import datetime as dt
import json
import os
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import certifi
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import common

# ---------------------------------------------------------------- constants

CTX = ssl.create_default_context(cafile=certifi.where())
UA = "Mozilla/5.0"
SCAN2_URL = "https://scanner.tradingview.com/options/scan2"
SYMBOL_URL = "https://www.tradingview.com/symbols/NSE-{tv}/options-chain/"

SCAN2_COLUMNS = [
    "ask", "bid", "currency", "delta", "expiration", "gamma", "iv",
    "option-type", "pricescale", "rho", "root", "strike", "theoPrice",
    "theta", "vega", "bid_iv", "ask_iv",
]

META_PATH = config.DATA_DIR / "india_options_meta.json"
CHAINS_DIR = config.DATA_DIR / "india_options_chains"
HIST_DIR = config.DATA_DIR / "options_history_india"

META_MAX_AGE_DAYS = 6          # refresh the F&O metadata cache when older than this
META_MAX_DTE = 120             # keep expiries out to this many calendar days
STRIKE_BAND = 0.30             # cache strikes within +/-30% of spot
META_WORKERS = 2               # concurrent optionsInfo GETs; 6 was throttled by TV on 2026-10-10/12 (61 of 214 F&O resolved) — 2 workers rebuilt 214 in 185 s
META_STAGGER = 0.05            # polite pause between GET dispatches
# UNANSWERED != NOT F&O (2026-10-17). A throttled probe (HTTP 429 / timeout / a page
# without optionsInfo) used to be filed as "not F&O", so the 10-17 close-run rebuild kept
# 44 of ~214 underlyings, lost NIFTY/BANKNIFTY and failed the QA gate. Not-F&O is ONLY a
# 404 (TradingView has no options-chain page); anything else is retried one at a time,
# previous-cache F&O names first, inside META_RETRY_BUDGET_S; what is still unanswered
# keeps its previous-cache entry and the cache is marked incomplete (rebuilt next run).
META_RETRY_BUDGET_S = 420      # sequential retry pass budget
META_RETRY_PAUSE = 0.8         # base pause between retries (doubles on a miss, max 20 s)
META_RETRY_MAX_MISS = 6        # consecutive misses = a block (10-17: HTTP 403 x 983) -> stop
META_MIN_FNO = 150             # a cache with fewer F&O names (or no NIFTY/BANKNIFTY) is never
                               # marked complete, so it cannot be reused for a week (NSE ~214)
META_BLOCK_MISS = 30           # parallel pass: this many unanswered in a row trips a breaker
# ... and whatever the pages never answered is resolved on scanner.tradingview.com/options/
# scan2 (the endpoint the nightly chain pull already uses, which kept answering while the
# www pages 403'd): one call-side query per DISCOVER_CHUNK candidates lists every root +
# expiry within META_MAX_DTE; a candidate with no listed option there is not F&O.
DISCOVER_CHUNK = 25

NEAR_TARGET_DTE = 30           # iv30 anchor
FAR_TARGET_DTE = 75            # term-structure far leg (~60-90d)
FAR_MIN_DTE = 50               # far leg must be at least this far out
MIN_NEAR_DTE = 7               # ignore sub-week expiries when choosing the ~30d leg
SCAN_CHUNK = 25                # underlyings per scan2 POST
SCAN_PAUSE = 0.30              # seconds between scan2 POSTs (courtesy)

EMP_LOOKBACK = 756             # ~3y of daily bars for emp_move
DEFAULT_NEAR_SESSIONS = 21     # emp_move horizon fallback
IV_LO, IV_HI = 4.0, 120.0      # ATM IV sanity range, % (QA gate bounds)
IV_ROW_LO, IV_ROW_HI = 0.01, 4.5   # per-contract IV validity (decimal)
EXP_MOVE_LO, EXP_MOVE_HI = 0.3, 25.0  # exp_move sanity range, %
TERM_SLOPE_MAX = 15.0          # |term_slope| beyond this = stale far-month artifact

# strategy thresholds (mirrors US engine; illiquidity keyed off spread since
# NSE OI is unavailable from TradingView)
TH_SP_VRP = 8.0
TH_SP_RVPCT = 60.0
TH_LP_VRP = 2.0
TH_LP_EDGE = 1.05
TH_EARN_LO, TH_EARN_HI = 5, 21
TH_ILLIQ_SPREAD = 8.0          # avoid_illiquid: ATM spread > 8% of mid

INDEX_UNDERLYINGS = {
    # symbol -> (tvcode, macro_series key, display name, spot source)
    "NIFTY": ("NIFTY", "NSE:NIFTY", "Nifty 50 index options"),
    "BANKNIFTY": ("BANKNIFTY", "NSE:BANKNIFTY", "Bank Nifty index options"),
}
NIFTY500_LISTS = {"Nifty_50", "Nifty_Next_50", "Nifty_Midcap_150", "Nifty_Smallcap_250"}

METHOD = (
    "Source: TradingView anonymous options surface (NSE_DLY 15-min-delayed "
    "entitlement, pulled after the 15:30 IST close so quotes are settled EOD). "
    "Per (root, expiry) the scanner.tradingview.com/options/scan2 endpoint "
    "returns bid/ask, IV, bid_iv, ask_iv and full greeks for every strike; the "
    "expiry list and lot sizes come from each underlying's options-chain page "
    "optionsInfo block (cached weekly in data/india_options_meta.json). iv30 = "
    "ATM IV interpolated in DTE to 30 days (ATM = strike nearest spot; per-strike "
    "IV = mid of bid_iv/ask_iv, else TV's iv), in %; term_slope = far (~60-90d) "
    "minus near ATM IV; skew = IV(put ~5% OTM) minus IV(call ~5% OTM) at the front "
    "expiry (positive = puts bid). exp_move = near-expiry ATM straddle mid / spot; "
    "emp_move = median |close-to-close move| over the same session count in the "
    "past 3y, so straddle_edge = emp_move/exp_move > 1 means options have "
    "historically underpriced the move; vrp = iv30 - rv20 (annualized close-close "
    "realized vol); rv_pctile ranks today's RV20 against its own trailing year "
    "(the honest IV-rank proxy until IV history accrues in "
    "data/options_history_india/). OPEN INTEREST AND CONTRACT VOLUME ARE NOT "
    "AVAILABLE from TradingView for NSE options — oi_total/opt_vol/pc_ratio are "
    "null by design. Strategy tags (precedence avoid_illiquid > pre_earnings_iv > "
    "sell_premium > long_premium > neutral): avoid_illiquid = ATM spread > 8% of "
    "mid (the only liquidity proxy without OI); pre_earnings_iv = earnings in 5-21 "
    "days; sell_premium = VRP > 8 pts, RV20 pctile > 60, no earnings before the "
    "near expiry; long_premium = VRP < 2 pts, straddle_edge > 1.05 and close > "
    "SMA50 > SMA200. NSE index/stock options are European-style."
)


# ---------------------------------------------------------------- http helpers

def _get(url: str, timeout: int = 30) -> tuple[int, str | None]:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            return r.status, r.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:   # 404 = no options page; 429/5xx = unanswered
        return e.code, None
    except Exception:
        return 0, None


def _post_json(url: str, body: dict, timeout: int = 30) -> tuple[int, str | None]:
    h = {
        "Content-Type": "application/json",
        "User-Agent": UA,
        "Accept": "application/json",
        "Origin": "https://www.tradingview.com",
    }
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            return r.status, r.read().decode("utf-8", errors="replace")
    except Exception:
        return 0, None


def _find_matching_brace(s: str, start: int) -> int:
    depth = 0
    i = start
    in_str = False
    esc = False
    while i < len(s):
        c = s[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        else:
            if c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    return i + 1
        i += 1
    raise ValueError("no matching brace found")


def parse_options_info(html: str) -> dict | None:
    key = '"optionsInfo":'
    idx = html.find(key)
    if idx == -1:
        return None
    try:
        bs = html.find("{", idx + len(key))
        be = _find_matching_brace(html, bs)
        return json.loads(html[bs:be])
    except Exception:
        return None


def tvcode(nse_code: str) -> str:
    """NSE ticker -> options-chain URL slug: '&' and '-' both become '_'."""
    return nse_code.replace("&", "_").replace("-", "_")


# ---------------------------------------------------------------- metadata cache

def _dte(exp_yyyymmdd: int, as_of: dt.date) -> int:
    e = str(int(exp_yyyymmdd))
    return (dt.date(int(e[:4]), int(e[4:6]), int(e[6:8])) - as_of).days


def fetch_meta_one(nse_code: str, spot: float, as_of: dt.date) -> dict:
    """GET one underlying's options-chain page, parse optionsInfo.

    Returns {"fno": False} if not an F&O underlying (404 / no optionsInfo), else
    {"fno": True, "tvcode", "root", "exercise", "series": [{exp, lot, strikes}]}
    with expiries kept out to META_MAX_DTE and strikes clipped to +/-STRIKE_BAND
    of spot (spot only used to bound the cached strike list; the nightly pull
    re-derives ATM from the live scan)."""
    tv = tvcode(nse_code)
    status, html = _get(SYMBOL_URL.format(tv=tv))
    if status == 404:
        return {"fno": False}                       # no options-chain page: not F&O
    if not html:
        return {"fno": None, "why": f"http {status or 'error'}"}   # unanswered
    info = parse_options_info(html)
    if not info:
        return {"fno": None, "why": "page without optionsInfo"}    # challenge/throttle page
    if not info.get("families"):
        return {"fno": False}
    fam = info["families"][0]
    root = fam["series"][0].get("root") if fam.get("series") else None
    if not root:
        return {"fno": False}
    lo = spot * (1 - STRIKE_BAND) if spot and spot > 0 else None
    hi = spot * (1 + STRIKE_BAND) if spot and spot > 0 else None
    series = []
    for s in fam.get("series", []):
        exp = s.get("exp")
        if exp is None:
            continue
        d = _dte(exp, as_of)
        if d < 0 or d > META_MAX_DTE:
            continue
        strikes = [float(k) for k in (s.get("strikes") or [])]
        if lo is not None:
            strikes = [k for k in strikes if lo <= k <= hi]
        series.append({"exp": int(exp), "lot": s.get("lotSize"),
                       "strikes": strikes})
    if not series:
        return {"fno": False}
    return {"fno": True, "tvcode": tv, "root": root,
            "exercise": fam.get("exercise"), "series": series}


def build_meta(universe: pd.DataFrame, spots: dict, as_of: dt.date,
               prev: dict | None = None) -> dict:
    """Probe every India universe symbol + the indices; cache F&O metadata.
    prev = the previous cache's symbols (probe order + fallback for unanswered probes)."""
    prev = prev or {}
    india = universe[universe["region"] == "India"].index.tolist()
    # (nse_code, universe_symbol, spot) — plus the two indices
    targets = []
    for isym, (tv, mkey, _name) in INDEX_UNDERLYINGS.items():
        targets.append((tv, isym, spots.get(isym)))
    for sym in india:
        code = sym[:-3] if sym.endswith(".NS") else sym   # strip .NS
        targets.append((code, sym, spots.get(sym)))
    # indices, then last week's F&O names, then the rest (the ones that matter first)
    targets.sort(key=lambda x: (x[1] not in INDEX_UNDERLYINGS,
                                not (prev.get(x[1]) or {}).get("fno")))

    print(f"metadata build: probing {len(targets)} underlyings "
          f"({META_WORKERS} workers)...", flush=True)
    out = {}
    t0 = time.time()
    done = 0
    brk = {"miss": 0, "tripped": False}
    lock = threading.Lock()

    def probe(code, spot):
        # breaker: once the pages stop answering, the rest of the pass does not hit them
        if brk["tripped"]:
            return {"fno": None, "why": "skipped (pages blocked)"}
        res = fetch_meta_one(code, spot, as_of)
        with lock:
            brk["miss"] = brk["miss"] + 1 if res.get("fno") is None else 0
            if brk["miss"] >= META_BLOCK_MISS and not brk["tripped"]:
                brk["tripped"] = True
                print(f"  {META_BLOCK_MISS} probes unanswered in a row ({res.get('why')}) - "
                      "pages look blocked; skipping the rest of the parallel pass", flush=True)
        return res

    with ThreadPoolExecutor(max_workers=META_WORKERS) as ex:
        futs = {}
        for code, sym, spot in targets:
            futs[ex.submit(probe, code, spot)] = sym
            time.sleep(META_STAGGER)
        for fut in as_completed(futs):
            sym = futs[fut]
            try:
                out[sym] = fut.result()
            except Exception:
                out[sym] = {"fno": None, "why": "exception"}
            done += 1
            if done % 100 == 0:
                print(f"  {done}/{len(targets)}  ({time.time()-t0:.0f}s)", flush=True)

    # sequential retry of unanswered probes (same priority order), adaptive pause
    unknown = [x for x in targets if out.get(x[1], {}).get("fno") is None]
    n_first = len(unknown)
    if unknown:
        print(f"  {n_first} probe(s) unanswered in the parallel pass "
              f"(e.g. {out[unknown[0][1]].get('why')}) — retrying one at a time "
              f"(budget {META_RETRY_BUDGET_S}s)", flush=True)
        deadline = time.time() + META_RETRY_BUDGET_S
        pause, miss = META_RETRY_PAUSE, 0
        for code, sym, spot in unknown:
            if time.time() > deadline or miss >= META_RETRY_MAX_MISS:
                print(f"  retry pass stopped ({'budget' if miss < META_RETRY_MAX_MISS else f'{miss} misses in a row - blocked'})",
                      flush=True)
                break
            time.sleep(pause)
            res = fetch_meta_one(code, spot, as_of)
            out[sym] = res
            miss = miss + 1 if res.get("fno") is None else 0
            pause = (min(pause * 2, 20.0) if res.get("fno") is None
                     else max(META_RETRY_PAUSE, pause / 2))
    left = [(x[0], x[1]) for x in targets if out.get(x[1], {}).get("fno") is None]
    if left:
        found = discover_scan2(left, as_of)
        out.update(found)
        print(f"  scan2 discovery: {len(found)} of {len(left)} unanswered resolved "
              f"({sum(1 for v in found.values() if v.get('fno'))} F&O)", flush=True)
    still = [x[1] for x in targets if out.get(x[1], {}).get("fno") is None]
    carried = 0
    for sym in still:
        pe = prev.get(sym)
        if pe and pe.get("fno"):
            out[sym] = dict(pe, carried=True)       # last good entry; expiries re-filtered
            carried += 1
        else:
            out[sym] = {"fno": False, "unverified": True}
    n_fno = sum(1 for v in out.values() if v.get("fno"))
    print(f"metadata build done: {n_fno} F&O of {len(targets)} "
          f"({time.time()-t0:.0f}s; unanswered {n_first} -> {len(still)} after retries, "
          f"{carried} carried from the previous cache)", flush=True)
    complete = (not still and n_fno >= META_MIN_FNO
                and all((out.get(i) or {}).get("fno") for i in INDEX_UNDERLYINGS))
    return {"built": as_of.isoformat(), "symbols": out,
            "complete": complete, "unanswered": len(still), "carried": carried}


def discover_scan2(cands: list, as_of: dt.date) -> dict:
    """cands: [(nse_code, universe_symbol)] -> {symbol: entry} for every candidate whose
    scan2 chunk was answered in full: F&O with its roots' expiries (lot/strikes are not
    on this path - the engine reads only root + series[].exp), or not F&O when it lists
    no option expiring within META_MAX_DTE. An unanswered/truncated chunk is left out."""
    lim = int((as_of + dt.timedelta(days=META_MAX_DTE)).strftime("%Y%m%d"))
    out, empty = {}, []
    for i in range(0, len(cands), DISCOVER_CHUNK):
        chunk = cands[i:i + DISCOVER_CHUNK]
        var = {}                         # TradingView spells M&M as-is, BAJAJ-AUTO as BAJAJ_AUTO
        for code, sym in chunk:
            for v in (code, tvcode(code), code.replace("-", "_")):
                var.setdefault(v, sym)
        body = {"columns": ["root", "expiration"],
                "filter2": {"operator": "and", "operands": [
                    {"expression": {"left": "type", "operation": "equal", "right": "option"}},
                    {"expression": {"left": "option-type", "operation": "equal", "right": "call"}},
                    {"expression": {"left": "expiration", "operation": "less", "right": lim}}]},
                "index_filters": [{"name": "underlying_symbol",
                                   "values": [f"NSE:{v}" for v in var]}]}
        _status, text = _post_json(SCAN2_URL, body)
        time.sleep(SCAN_PAUSE)
        try:
            d = json.loads(text) if text else None
        except Exception:
            d = None
        if not isinstance(d, dict) or not ("symbols" in d or isinstance(d.get("totalCount"), int)):
            continue
        rows = d.get("symbols") or []
        if isinstance(d.get("totalCount"), int) and len(rows) < d["totalCount"]:
            continue                     # truncated reply: not proof of absence
        if not rows:                     # {"totalCount": 0} - real absence OR a throttled reply;
            empty.extend(chunk)          # only trusted below if other chunks did answer
            continue
        exps = {}
        for r in rows:
            f = r.get("f") or []
            if len(f) < 2 or f[1] is None or f[0] not in var:
                continue
            if _dte(f[1], as_of) < 0:
                continue
            exps.setdefault(var[f[0]], (f[0], set()))[1].add(int(f[1]))
        for code, sym in chunk:
            if sym in exps:
                root, es = exps[sym]
                out[sym] = {"fno": True, "tvcode": tvcode(code), "root": root,
                            "exercise": None, "src": "scan2",
                            "series": [{"exp": e, "lot": None, "strikes": []}
                                       for e in sorted(es)]}
            else:
                out[sym] = {"fno": False, "src": "scan2"}
    if any(v.get("fno") for v in out.values()):     # the endpoint is live: empty = no options
        for _code, sym in empty:
            out[sym] = {"fno": False, "src": "scan2"}
    return out


def load_or_build_meta(universe: pd.DataFrame, spots: dict, as_of: dt.date) -> dict:
    fresh = False
    meta = None
    if META_PATH.exists():
        try:
            meta = json.loads(META_PATH.read_text())
            built = dt.date.fromisoformat(meta.get("built", "2000-01-01"))
            age = (as_of - built).days
            # stale if too old, or if the indices' cached expiries are all past
            nifty = meta.get("symbols", {}).get("NIFTY", {})
            exps = [s["exp"] for s in nifty.get("series", [])] if nifty.get("fno") else []
            all_past = bool(exps) and all(_dte(e, as_of) < 0 for e in exps)
            fresh = ((age <= META_MAX_AGE_DAYS) and not all_past and bool(exps)
                     and meta.get("complete", True))   # a partial build is redone next run
        except Exception:
            fresh = False
    if fresh:
        print(f"metadata cache: reusing {META_PATH.name} "
              f"(built {meta['built']})", flush=True)
        return meta
    prev = (meta or {}).get("symbols") or {}
    meta = build_meta(universe, spots, as_of, prev)
    META_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = META_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(meta, separators=(",", ":")))
    os.replace(tmp, META_PATH)
    print(f"wrote {META_PATH}{'' if meta.get('complete') else ' (INCOMPLETE — rebuilt next run)'}",
          flush=True)
    return meta


# ---------------------------------------------------------------- expiry selection

def choose_expiries(series: list, as_of: dt.date) -> dict:
    """Pick the expiries to pull for one underlying.

    Returns {"front", "near", "far", "pull": [exps]} of yyyymmdd ints (or None).
    front = truly nearest (>=0 DTE) — atm_spread / skew live here.
    near  = expiry nearest 30 DTE among DTE>=MIN_NEAR_DTE — iv30 / exp_move.
    far   = expiry nearest 75 DTE among DTE>=FAR_MIN_DTE (distinct) — term_slope.
    An extra sub-30 anchor is added so iv30's DTE interpolation can bracket 30."""
    exps = sorted({int(s["exp"]) for s in series}, key=lambda e: _dte(e, as_of))
    exps = [e for e in exps if _dte(e, as_of) >= 0]
    if not exps:
        return {"front": None, "near": None, "far": None, "pull": []}
    front = exps[0]
    cand = [e for e in exps if _dte(e, as_of) >= MIN_NEAR_DTE] or exps
    near = min(cand, key=lambda e: abs(_dte(e, as_of) - NEAR_TARGET_DTE))
    far_pool = [e for e in exps if _dte(e, as_of) >= FAR_MIN_DTE and e != near]
    far = (min(far_pool, key=lambda e: abs(_dte(e, as_of) - FAR_TARGET_DTE))
           if far_pool else None)
    # lower bracket for 30d: largest DTE <= 30 (tightens the iv30 interpolation)
    below = [e for e in exps if _dte(e, as_of) <= NEAR_TARGET_DTE]
    lower = below[-1] if below else front
    pull = []
    for e in (front, lower, near, far):
        if e is not None and e not in pull:
            pull.append(e)
    return {"front": front, "near": near, "far": far, "pull": pull}


# ---------------------------------------------------------------- scan2 pull

def scan_chunk(roots_by_und: dict, pairs: list) -> pd.DataFrame:
    """One scan2 POST. roots_by_und: {NSE:root -> True} index filter values;
    pairs: list of (root, exp) to OR together. Returns a DataFrame of rows."""
    body = {
        "columns": SCAN2_COLUMNS,
        "filter2": {"operator": "and", "operands": [
            {"expression": {"left": "type", "operation": "equal", "right": "option"}},
            {"operation": {"operator": "or", "operands": [
                {"operation": {"operator": "and", "operands": [
                    {"expression": {"left": "expiration", "operation": "equal", "right": exp}},
                    {"expression": {"left": "root", "operation": "equal", "right": root}},
                ]}} for root, exp in pairs
            ]}},
        ]},
        "index_filters": [{"name": "underlying_symbol",
                           "values": list(roots_by_und)}],
    }
    status, text = _post_json(SCAN2_URL, body)
    if not text:
        return pd.DataFrame()
    try:
        d = json.loads(text)
    except Exception:
        return pd.DataFrame()
    rows = d.get("symbols", [])
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame([dict(zip(SCAN2_COLUMNS, r["f"]), contract=r["s"])
                         for r in rows])


def pull_all_chains(plan: dict, as_of: dt.date) -> pd.DataFrame:
    """plan: {underlying_symbol -> {"root", "pull":[exps]}}. Chunk underlyings
    ~SCAN_CHUNK per POST, pause SCAN_PAUSE between. Returns all rows concatenated
    with a `pull_date` column."""
    items = list(plan.items())
    frames = []
    t0 = time.time()
    for i in range(0, len(items), SCAN_CHUNK):
        chunk = items[i:i + SCAN_CHUNK]
        und_values = [f"NSE:{d['root']}" for _sym, d in chunk]
        pairs = [(d["root"], e) for _sym, d in chunk for e in d["pull"]]
        if not pairs:
            continue
        df = scan_chunk(dict.fromkeys(und_values, True), pairs)
        if len(df):
            frames.append(df)
        time.sleep(SCAN_PAUSE)
    elapsed = time.time() - t0
    if not frames:
        print(f"  scan2: NO rows returned ({elapsed:.0f}s)", flush=True)
        return pd.DataFrame()
    allrows = pd.concat(frames, ignore_index=True)
    allrows["pull_date"] = as_of.isoformat()
    print(f"  scan2: {len(allrows)} rows across {len(items)} underlyings "
          f"({elapsed:.0f}s)", flush=True)
    return allrows


# ---------------------------------------------------------------- chain math

IV_QUOTE_MAX_SPREAD = 0.20     # bid_iv/ask_iv mid must be within 20 vol pts wide
IV_QUOTE_MAX_DEV = 0.10        # ...and within 10 vol pts of TV's `iv` to be trusted
ATM_BAND = 0.15                # ATM IV only reads strikes within +/-15% of spot


def _contract_iv(row, strict: bool = False) -> float | None:
    """Per-strike IV in decimal.

    TV's `iv` column is the clean, put-call-consistent anchor and wins by default.
    The bid_iv/ask_iv mid is used only to refine it when that quote is a genuine
    tight two-sided market (spread <= 20 vol pts) that also corroborates `iv`
    (within 10 vol pts) — on the liquid index ATM this nudges toward the traded
    level (e.g. NIFTY 10.8% `iv` vs a 14.1% quote that matches India VIX), while
    NSE's frequent junk quotes (an OTM put quoting a 136% IV against a clean 30%)
    are discarded.

    A strike with no live offer returns None: untraded far months carry a
    model-extrapolated `iv` that ramps with strike (0.77 → 1.02) instead of a real
    smile, which must not seed ATM IV or a term slope. `strict` additionally
    requires a live bid — a genuine two-sided market — used for the thin far-month
    leg so term_slope is null unless the far ATM actually trades."""
    try:
        ask = float(row.get("ask"))
    except (TypeError, ValueError):
        ask = np.nan
    if not (np.isfinite(ask) and ask > 0):
        return None
    if strict:
        try:
            bid = float(row.get("bid"))
        except (TypeError, ValueError):
            bid = np.nan
        if not (np.isfinite(bid) and bid > 0):
            return None
    try:
        iv = float(row.get("iv"))
    except (TypeError, ValueError):
        iv = np.nan
    iv = iv if (np.isfinite(iv) and IV_ROW_LO < iv < IV_ROW_HI) else None
    bi, ai = row.get("bid_iv"), row.get("ask_iv")
    try:
        bi, ai = float(bi), float(ai)
    except (TypeError, ValueError):
        bi, ai = np.nan, np.nan
    if np.isfinite(bi) and np.isfinite(ai) and IV_ROW_LO < bi < IV_ROW_HI \
            and IV_ROW_LO < ai < IV_ROW_HI and 0 <= (ai - bi) <= IV_QUOTE_MAX_SPREAD:
        mid = (bi + ai) / 2
        if iv is None or abs(mid - iv) <= IV_QUOTE_MAX_DEV:
            return mid
    return iv


def _side_atm_iv(side: pd.DataFrame, spot: float, strict: bool = False) -> float | None:
    """Distance-weighted IV at spot from the two bracketing strikes (decimal).

    Only strikes within +/-ATM_BAND of spot are considered, so an untraded ATM
    region (all near strikes unquoted) returns None instead of interpolating an
    ATM IV out of far-OTM junk."""
    if side.empty or spot <= 0:
        return None
    v = side.dropna(subset=["strike"]).copy()
    v = v[(v["strike"] >= spot * (1 - ATM_BAND)) & (v["strike"] <= spot * (1 + ATM_BAND))]
    if v.empty:
        return None
    v["_iv"] = v.apply(lambda r: _contract_iv(r, strict=strict), axis=1)
    v = v.dropna(subset=["_iv"])
    if v.empty:
        return None
    below = v[v["strike"] <= spot]
    above = v[v["strike"] > spot]
    if len(below) and len(above):
        b = below.loc[below["strike"].idxmax()]
        a = above.loc[above["strike"].idxmin()]
        sb, sa = float(b["strike"]), float(a["strike"])
        if sa - sb <= 0:
            return float(b["_iv"])
        w = (sa - spot) / (sa - sb)
        return float(w * b["_iv"] + (1 - w) * a["_iv"])
    v["_d"] = (v["strike"] - spot).abs()
    return float(v.loc[v["_d"].idxmin(), "_iv"])


def atm_iv_pct(exp_df: pd.DataFrame, spot: float, strict: bool = False) -> float | None:
    """ATM IV in %: mean of call- and put-side spot-bracketed IVs, clipped.

    `strict` requires two-sided markets (used for the thin far-month term leg)."""
    calls = exp_df[exp_df["option-type"] == "call"]
    puts = exp_df[exp_df["option-type"] == "put"]
    sides = [x for x in (_side_atm_iv(calls, spot, strict),
                         _side_atm_iv(puts, spot, strict))
             if x is not None]
    if not sides:
        return None
    iv = float(np.mean(sides)) * 100
    return iv if IV_LO <= iv <= IV_HI else None


def _mid(row) -> float | None:
    """ATM leg fair value. Prefers TV's theoPrice (Black-Scholes fair value from
    the same IV feed, so it stays consistent with iv30 and is immune to the
    crossed/stale bid-ask books NSE options show after close); falls back to the
    bid/ask mid when theoPrice is absent."""
    try:
        tp = float(row.get("theoPrice"))
    except (TypeError, ValueError):
        tp = np.nan
    if np.isfinite(tp) and tp > 0:
        return tp
    try:
        bid, ask = float(row["bid"]), float(row["ask"])
    except (KeyError, TypeError, ValueError):
        return None
    if np.isfinite(bid) and np.isfinite(ask) and bid > 0 and ask >= bid:
        return (bid + ask) / 2
    return None


def straddle_stats(exp_df: pd.DataFrame, spot: float):
    """(exp_move %, atm_spread_pct) from the ATM straddle of one expiry."""
    calls = exp_df[exp_df["option-type"] == "call"].dropna(subset=["strike"])
    puts = exp_df[exp_df["option-type"] == "put"].dropna(subset=["strike"])
    if calls.empty or puts.empty:
        return None, None
    strikes = np.intersect1d(calls["strike"].values, puts["strike"].values)
    if len(strikes) == 0:
        return None, None
    k = float(strikes[np.abs(strikes - spot).argmin()])
    crow = calls.loc[(calls["strike"] - k).abs().idxmin()]
    prow = puts.loc[(puts["strike"] - k).abs().idxmin()]
    cmid, pmid = _mid(crow), _mid(prow)
    exp_move = ((cmid + pmid) / spot * 100
                if (cmid and pmid and spot > 0) else None)
    spread = None
    try:
        bid, ask = float(crow["bid"]), float(crow["ask"])
        if bid > 0 and ask >= bid:
            spread = (ask - bid) / ((ask + bid) / 2) * 100
    except (KeyError, TypeError, ValueError):
        pass
    return exp_move, spread


def _nearest_iv(side: pd.DataFrame, target: float) -> float | None:
    v = side.dropna(subset=["strike"]).copy()
    if v.empty:
        return None
    v["_iv"] = v.apply(_contract_iv, axis=1)
    v = v.dropna(subset=["_iv"])
    if v.empty:
        return None
    return float(v.loc[(v["strike"] - target).abs().idxmin(), "_iv"])


def skew_pct(exp_df: pd.DataFrame, spot: float) -> float | None:
    """IV(put ~5% below spot) - IV(call ~5% above spot), %, one expiry."""
    puts = exp_df[exp_df["option-type"] == "put"]
    calls = exp_df[exp_df["option-type"] == "call"]
    piv = _nearest_iv(puts, 0.95 * spot)
    civ = _nearest_iv(calls, 1.05 * spot)
    if piv is None or civ is None:
        return None
    return (piv - civ) * 100


def interp_iv30(points: list) -> float | None:
    """points: list of (dte, atm_iv_pct). Linear-in-DTE interpolation to 30d;
    bracket 30 if possible, else nearest point."""
    pts = sorted((d, v) for d, v in points if v is not None and d is not None)
    if not pts:
        return None
    below = [p for p in pts if p[0] <= NEAR_TARGET_DTE]
    above = [p for p in pts if p[0] >= NEAR_TARGET_DTE]
    if below and above:
        d0, v0 = below[-1]
        d1, v1 = above[0]
        if d1 == d0:
            return v0
        w = (d1 - NEAR_TARGET_DTE) / (d1 - d0)
        return w * v0 + (1 - w) * v1
    return min(pts, key=lambda p: abs(p[0] - NEAR_TARGET_DTE))[1]


# ---------------------------------------------------------------- price history

def realized_vol(close: pd.Series, n: int) -> float:
    rv = close.pct_change().rolling(n).std(ddof=1) * np.sqrt(252) * 100
    return rv.iloc[-1]


def rv_percentile(close: pd.Series) -> tuple[float, float]:
    """(rv20 latest, rv20 percentile vs trailing year)."""
    rv20_s = close.pct_change().rolling(20).std(ddof=1) * np.sqrt(252) * 100
    rv20 = rv20_s.iloc[-1]
    window = rv20_s.iloc[-253:-1]
    pct = common.pctile_rank(window, float(rv20)) if np.isfinite(rv20) else np.nan
    return rv20, pct


def emp_move_pct(close: pd.Series, horizon: int) -> float:
    horizon = int(max(1, horizon))
    moves = close.pct_change(horizon).abs().dropna() * 100
    moves = moves.tail(EMP_LOOKBACK)
    return float(moves.median()) if len(moves) >= 60 else np.nan


def trend_up(close: pd.Series) -> bool:
    last = float(close.iloc[-1])
    sma50 = close.rolling(50).mean().iloc[-1]
    sma200 = close.rolling(200).mean().iloc[-1]
    return bool(np.isfinite(sma50) and np.isfinite(sma200)
                and last > sma50 > sma200)


# ---------------------------------------------------------------- strategy

def strategy_tag(row: dict) -> str:
    """Precedence: avoid_illiquid > pre_earnings_iv > sell_premium > long_premium."""
    spread = row["atm_spread_pct"]
    if spread is not None and spread > TH_ILLIQ_SPREAD:
        return "avoid_illiquid"
    dte = row["days_to_earnings"]
    if dte is not None and TH_EARN_LO <= dte <= TH_EARN_HI:
        return "pre_earnings_iv"
    vrp, rvp, edge = row["vrp"], row["rv_pctile"], row["straddle_edge"]
    if vrp is not None and rvp is not None and \
            vrp > TH_SP_VRP and rvp > TH_SP_RVPCT and row["earnings_inside"] is not True:
        return "sell_premium"
    if vrp is not None and edge is not None and \
            vrp < TH_LP_VRP and edge > TH_LP_EDGE and row["_trend_up"]:
        return "long_premium"
    return "neutral"


# ---------------------------------------------------------------- row assembly

def build_row(sym: str, close: pd.Series, meta_entry: dict, chain: pd.DataFrame,
              universe: pd.DataFrame, as_of: dt.date, as_of_str: str,
              is_index: bool) -> dict | None:
    """One options row (schema-compatible with options.json). None -> skip."""
    if close is None or len(close) < 80:
        return None
    spot = float(close.iloc[-1])
    picks = choose_expiries(meta_entry["series"], as_of)
    if not picks["pull"]:
        return None

    # ATM IV per pulled expiry -> iv30 interpolation + near/far legs
    iv_points, per_exp = [], {}
    for exp in picks["pull"]:
        ex_df = chain[chain["expiration"] == exp]
        if ex_df.empty:
            continue
        aiv = atm_iv_pct(ex_df, spot)
        per_exp[exp] = aiv
        if aiv is not None:
            iv_points.append((_dte(exp, as_of), aiv))
    iv30 = interp_iv30(iv_points)

    near_exp, far_exp, front_exp = picks["near"], picks["far"], picks["front"]
    near_iv = per_exp.get(near_exp)
    # the far month is thin — demand a two-sided ATM market for the term leg,
    # else its model-extrapolated `iv` fabricates a huge slope
    far_iv = None
    if far_exp is not None and far_exp != near_exp:
        far_df = chain[chain["expiration"] == far_exp]
        if len(far_df):
            far_iv = atm_iv_pct(far_df, spot, strict=True)
    term_slope = (far_iv - near_iv
                  if (near_iv is not None and far_iv is not None) else None)
    if term_slope is not None and abs(term_slope) > TERM_SLOPE_MAX:
        term_slope = None   # stale far-month `iv` survived — decline to report it

    # exp_move from the near-expiry straddle; atm_spread from the front expiry
    exp_move = atm_spread = None
    near_df = chain[chain["expiration"] == near_exp] if near_exp else pd.DataFrame()
    if len(near_df):
        exp_move, _ = straddle_stats(near_df, spot)
    front_df = chain[chain["expiration"] == front_exp] if front_exp else pd.DataFrame()
    if len(front_df):
        _, atm_spread = straddle_stats(front_df, spot)
    skew = skew_pct(front_df, spot) if len(front_df) else None
    # a straddle outside a sane band means a pathological quote survived — null it
    if exp_move is not None and not (EXP_MOVE_LO <= exp_move <= EXP_MOVE_HI):
        exp_move = None

    # emp_move over the near-expiry horizon in sessions
    if near_exp is not None:
        sessions = int(np.busday_count(as_of, dt.date(
            int(str(near_exp)[:4]), int(str(near_exp)[4:6]), int(str(near_exp)[6:8]))))
        sessions = max(sessions, 1)
    else:
        sessions = DEFAULT_NEAR_SESSIONS
    emp_move = emp_move_pct(close, sessions)

    rv20, rv_pct = rv_percentile(close)
    rv60 = realized_vol(close, 60)

    # avg_vol20/avg_val20 are filled by the caller (equities only, USD-converted)
    if is_index:
        name = INDEX_UNDERLYINGS[sym][2]
        sector = "Index Options"
        d2e = None
    else:
        name = universe.loc[sym, "name"] if sym in universe.index else None
        sector = universe.loc[sym, "sector"] if sym in universe.index else None
        d2e = common.days_to_earnings(universe, sym, as_of)
    av = aval = None
    earn_inside = None

    row = {
        "symbol": sym, "name": name, "sector": sector,
        "close": common.rnd(spot),
        "avg_vol20": common.rnd(av, 0) if av is not None else None,
        "avg_val20": common.rnd(aval, 0) if aval is not None else None,
        "days_to_earnings": d2e,
        "rv20": common.rnd(rv20), "rv60": common.rnd(rv60),
        "rv_pctile": common.rnd(rv_pct, 1),
        "emp_move": common.rnd(emp_move),
        "iv30": common.rnd(iv30),
        "vrp": None,
        "term_slope": common.rnd(term_slope),
        "skew": common.rnd(skew),
        "exp_move": common.rnd(exp_move),
        "straddle_edge": None,
        "atm_spread_pct": common.rnd(atm_spread),
        "oi_total": None, "opt_vol": None, "pc_ratio": None,
        "near_dte": _dte(near_exp, as_of) if near_exp else None,
        "far_dte": _dte(far_exp, as_of) if far_exp else None,
        "earnings_inside": earn_inside,
        "_trend_up": trend_up(close),
    }
    if row["iv30"] is not None and row["rv20"] is not None:
        row["vrp"] = common.rnd(row["iv30"] - row["rv20"])
    if row["emp_move"] is not None and row["exp_move"]:
        row["straddle_edge"] = common.rnd(row["emp_move"] / row["exp_move"])
    # earnings_inside: earnings on/before the near expiry (equities only)
    if not is_index and near_exp is not None and sym in universe.index:
        ed = str(universe.loc[sym, "earnings_date"]).strip()[:10]
        try:
            edd = dt.date.fromisoformat(ed)
            nexp = dt.date(int(str(near_exp)[:4]), int(str(near_exp)[4:6]),
                           int(str(near_exp)[6:8]))
            row["earnings_inside"] = bool(as_of <= edd <= nexp)
        except ValueError:
            pass
    return row


_PANEL = None   # symbol -> OHLCV DataFrame, loaded once in main


# ---------------------------------------------------------------- main

def main():
    t_start = time.time()
    global _PANEL
    _PANEL = common.load_panel()
    universe = common.load_universe()
    meta = common.load_meta()
    as_of_str = meta["as_of"]
    as_of = dt.date.fromisoformat(as_of_str)
    print(f"as_of {as_of_str}; panel {len(_PANEL)} symbols", flush=True)

    # index price history from macro_series (close-only)
    macro = pd.read_parquet(config.DATA_DIR / "macro_series.parquet")
    macro["date"] = pd.to_datetime(macro["date"])
    index_close = {}
    for isym, (_tv, mkey, _name) in INDEX_UNDERLYINGS.items():
        g = macro[macro["symbol"] == mkey].sort_values("date")
        if len(g):
            index_close[isym] = g.set_index("date")["close"].astype(float)

    # spots for metadata strike-band clipping
    spots = {s: float(df["close"].iloc[-1]) for s, df in _PANEL.items()
             if s.endswith(".NS") and len(df)}
    for isym, cl in index_close.items():
        spots[isym] = float(cl.iloc[-1])

    # ---- metadata cache -------------------------------------------------
    metadata = load_or_build_meta(universe, spots, as_of)
    fno = {s: e for s, e in metadata["symbols"].items() if e.get("fno")}
    print(f"F&O underlyings in cache: {len(fno)}", flush=True)

    # ---- build the pull plan -------------------------------------------
    plan = {}
    for sym, entry in fno.items():
        picks = choose_expiries(entry["series"], as_of)
        if not picks["pull"]:
            continue
        plan[sym] = {"root": entry["root"], "pull": picks["pull"]}
    print(f"pull plan: {len(plan)} underlyings", flush=True)

    # ---- scan2 pull -----------------------------------------------------
    chains = pull_all_chains(plan, as_of)
    if chains.empty:
        print("FATAL: scan2 returned no rows — not writing options_india.json",
              flush=True)
        return 1
    for col in ("strike", "expiration", "bid", "ask", "iv", "bid_iv", "ask_iv",
                "delta", "theoPrice"):
        chains[col] = pd.to_numeric(chains[col], errors="coerce")
    # Since 2026-11-22 TradingView blanks NSE option bid/ask (0) outside the 09:15-15:30 IST
    # session; IV/greeks still come back. Every contract then fails the ask>0 test. Say so
    # plainly: the catchup guardrail re-runs this feed in-session (cockpit/catchup.py SESSION_GATED).
    if float((chains["ask"] > 0).mean()) < 0.01:
        print("FATAL: NSE option quotes are blank (TradingView clears bid/ask outside the "
              "09:15-15:30 IST session) — run in-session; not writing options_india.json",
              flush=True)
        return 3

    # persist raw chains (audit)
    CHAINS_DIR.mkdir(parents=True, exist_ok=True)
    chain_path = CHAINS_DIR / f"{as_of_str}.parquet"
    chains.to_parquet(chain_path, index=False)
    print(f"wrote {chain_path} ({len(chains)} rows)", flush=True)

    # index chains by root for row assembly
    by_root = {r: g for r, g in chains.groupby("root")}

    # ---- per-underlying rows -------------------------------------------
    rows = {}
    n_fail = 0
    for sym, entry in fno.items():
        root = entry["root"]
        is_index = sym in INDEX_UNDERLYINGS
        close = index_close.get(sym) if is_index else (
            _PANEL[sym]["close"] if sym in _PANEL else None)
        chain = by_root.get(root, pd.DataFrame())
        try:
            row = build_row(sym, close, entry, chain, universe, as_of,
                            as_of_str, is_index)
        except Exception as e:
            print(f"  WARN {sym}: {e}", flush=True)
            row = None
        if row is None or row["iv30"] is None:
            n_fail += 1
            continue
        # equity liquidity fields (USD-converted)
        if not is_index and sym in _PANEL:
            av, aval = common.avg_vol_val(_PANEL[sym], sym=sym)
            row["avg_vol20"] = common.rnd(av, 0)
            row["avg_val20"] = common.rnd(aval, 0)
        rows[sym] = row

    fail_frac = n_fail / max(len(fno), 1)
    print(f"rows built: {len(rows)}  failed/skipped: {n_fail} "
          f"({fail_frac*100:.0f}%)", flush=True)
    if fail_frac > 0.30:
        print(f"FATAL: {fail_frac*100:.0f}% of underlyings failed (>30%) — "
              "not writing options_india.json", flush=True)
        return 1

    # strategy tags
    for sym in rows:
        rows[sym]["strategy"] = strategy_tag(rows[sym])
        rows[sym].pop("_trend_up", None)

    # order: indices first, then equities alphabetically
    ordered = [s for s in ("NIFTY", "BANKNIFTY") if s in rows]
    ordered += sorted(s for s in rows if s not in INDEX_UNDERLYINGS)
    out_rows = [rows[s] for s in ordered]

    # ---- daily IV snapshot ---------------------------------------------
    HIST_DIR.mkdir(parents=True, exist_ok=True)
    hist = pd.DataFrame([{
        "symbol": s, "date": as_of_str, "iv30": rows[s]["iv30"],
        "rv20": rows[s]["rv20"], "vrp": rows[s]["vrp"],
        "term_slope": rows[s]["term_slope"], "skew": rows[s]["skew"],
    } for s in ordered])
    hist_path = HIST_DIR / f"{as_of_str}.csv"
    hist.to_csv(hist_path, index=False)
    print(f"wrote {hist_path} ({len(hist)} rows)", flush=True)

    # ---- QA gates -------------------------------------------------------
    print("\n=== QA ===", flush=True)
    ok = run_qa(rows, ordered, macro, universe, as_of)
    if not ok:
        print("FATAL: QA gate failed — not writing options_india.json", flush=True)
        return 1

    # ---- write envelope -------------------------------------------------
    common.write_json(config.WEB_DATA_DIR / "options_india.json",
                      out_rows, METHOD, as_of_str)
    # confirm allow_nan=False serializes (belt-and-suspenders vs the QA check)
    json.dumps({"rows": common._clean(out_rows)}, allow_nan=False)
    print(f"\nruntime: {time.time()-t_start:.0f}s", flush=True)
    return 0


def run_qa(rows: dict, ordered: list, macro: pd.DataFrame,
           universe: pd.DataFrame, as_of: dt.date) -> bool:
    ok = True

    def check(cond, msg):
        nonlocal ok
        status = "PASS" if cond else "FAIL"
        print(f"  [{status}] {msg}", flush=True)
        if not cond:
            ok = False
        return cond

    # NIFTY row + iv30 vs India VIX
    vix = macro[macro["symbol"] == "NSE:INDIAVIX"].sort_values("date")
    vix_last = float(vix["close"].iloc[-1]) if len(vix) else None
    has_nifty = check("NIFTY" in rows, "NIFTY row exists")
    if has_nifty and vix_last is not None:
        nifty_iv = rows["NIFTY"]["iv30"]
        diff = abs(nifty_iv - vix_last) if nifty_iv is not None else 999
        check(nifty_iv is not None and diff <= 4.0,
              f"NIFTY iv30 ({nifty_iv}) within +/-4 of India VIX "
              f"({vix_last:.2f}); diff={diff:.2f}")

    # RELIANCE
    has_rel = check("RELIANCE.NS" in rows, "RELIANCE.NS row exists")
    if has_rel:
        rel_iv = rows["RELIANCE.NS"]["iv30"]
        check(rel_iv is not None and 8 <= rel_iv <= 45,
              f"RELIANCE.NS iv30 ({rel_iv}) in [8, 45]")

    # row count
    check(len(rows) >= 120, f"row count {len(rows)} >= 120 (NSE F&O ~190)")

    # F&O names outside Nifty 500
    outside = []
    for s in ordered:
        if s in INDEX_UNDERLYINGS:
            continue
        lists = str(universe.loc[s, "lists"]).replace(";", ",") \
            if s in universe.index else ""
        toks = {t.strip() for t in lists.split(",")}
        if not (toks & NIFTY500_LISTS):
            outside.append(s)
    print(f"  F&O underlyings resolved: {len(rows)} "
          f"(indices NIFTY/BANKNIFTY + {len(rows)-sum(1 for s in ('NIFTY','BANKNIFTY') if s in rows)} stocks)",
          flush=True)
    print(f"  F&O names outside Nifty 500 ({len(outside)}): {outside}", flush=True)

    # range gates
    iv_vals = [rows[s]["iv30"] for s in ordered if rows[s]["iv30"] is not None]
    em_vals = [rows[s]["exp_move"] for s in ordered if rows[s]["exp_move"] is not None]
    check(all(IV_LO <= v <= IV_HI for v in iv_vals),
          f"all non-null iv30 in [{IV_LO}, {IV_HI}] (n={len(iv_vals)})")
    check(all(EXP_MOVE_LO <= v <= EXP_MOVE_HI for v in em_vals),
          f"all non-null exp_move in [{EXP_MOVE_LO}, {EXP_MOVE_HI}] (n={len(em_vals)})")

    # allow_nan=False serialization
    try:
        json.dumps({"rows": common._clean([rows[s] for s in ordered])},
                   allow_nan=False)
        check(True, "json.dumps(allow_nan=False) succeeds")
    except (ValueError, TypeError) as e:
        check(False, f"json.dumps(allow_nan=False) failed: {e}")

    # 3 sample rows: NIFTY, RELIANCE.NS, one midcap
    midcap = next((s for s in ordered if s not in INDEX_UNDERLYINGS
                   and s != "RELIANCE.NS"
                   and "Nifty_Midcap_150" in str(universe.loc[s, "lists"] if s in universe.index else "")),
                  None)
    print("\n  sample rows:", flush=True)
    for s in [x for x in ("NIFTY", "RELIANCE.NS", midcap) if x and x in rows]:
        print("   ", json.dumps(common._clean(rows[s]), default=str), flush=True)
    return ok


if __name__ == "__main__":
    sys.exit(main())
