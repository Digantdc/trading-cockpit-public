"""US options FALLBACK off TradingView -> data/options_tv_us/ (candidate only).

WHY THIS EXISTS (2026-10-13)
The US options family refreshes only through IB Gateway (run_options.sh ->
engine_options_ibkr.py) and the Gateway has failed most nights: options.json sat
at 2026-09-15 for 19 sessions. TradingView serves the same OPRA chains
anonymously on a 15-minute delay, and engine_options_india.py already reads that
surface for NSE. This is the US sibling: same two TradingView channels, the US
symbol gate the IBKR walk uses, and the US row math, so its rows drop into
options.json unchanged.

WHAT IT REUSES (imported, not copied)
  engine_options_india   the TradingView plumbing: optionsInfo parser, the scan2
                         POST, per-contract IV hygiene (_contract_iv), the 30-day
                         interpolation and the theoPrice straddle.
  engine_options         the US row math in the yfinance frame vocabulary:
                         phase1_row, atm_iv_pct, straddle_stats, skew_pct,
                         skew_delta_pct, call_wing_pct, strategy_tag.
  engine_options_ibkr    options_universe + chain_symbol_set (the SAME names the
                         IBKR walk touches). Imported lazily; nothing here opens
                         a socket to the Gateway.

HARD LIMIT. TradingView serves NO open interest, contract volume or last trade
for options (open_interest / volume / close come back null on every contract).
So this engine can rebuild every IV / quote column and none of the positioning
ones. `--oi carry` (default) copies oi_total and pc_ratio from the last IBKR OI
snapshot (data/oi_snapshot.json) and writes that snapshot's own date beside them
as `oi_as_of`; opt_vol stays null (a one-day flow number cannot be carried).
`--oi null` leaves all three null. Nothing is estimated.

OUTPUTS — all under data/options_tv_us/, nothing live unless --merge-live:
  options_tv_us.json           candidate rows, options.json row schema, iv_src "tv"
  chains/<session>.parquet     raw pulled contracts (strike band around spot)
  options_raw/<SYM>.json       per-symbol summary + near/far quote book, the shape
                               engine_options_picks / engine_option_models read
  chain_history/<day>/<SYM>.parquet   only with --emit-chain-store: per-strike
                               frames in the chain-store shape (OPT_CHAIN_STORE)
  meta.json                    expiry metadata cache (refreshed every 6 days)
  run_summary.json             coverage, runtime, IV sanity, QA, merge verdict

Usage:
  python3 pipeline/engine_options_tv_us.py                  # full candidate run
  python3 pipeline/engine_options_tv_us.py --limit 20       # smoke test
  python3 pipeline/engine_options_tv_us.py --assemble-only  # rebuild rows from the
                                                            # newest chains parquet
  python3 pipeline/engine_options_tv_us.py --merge-live     # run, then guarded merge
  python3 pipeline/engine_options_tv_us.py --merge-only     # merge newest candidate
"""
import argparse
import collections
import datetime as dt
import json
import os
import shutil
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
import config
import market_calendar
import engine_options_india as IN       # TradingView plumbing (reused, not copied)
import engine_options as EO             # US row math; importing it fetches nothing

# ---------------------------------------------------------------- constants

OUT_DIR = config.DATA_DIR / "options_tv_us"
META_PATH = OUT_DIR / "meta.json"
CHAINS_DIR = OUT_DIR / "chains"
RAW_DIR = OUT_DIR / "options_raw"
STORE_DIR = OUT_DIR / "chain_history"
CAND_PATH = OUT_DIR / "options_tv_us.json"
SUMMARY_PATH = OUT_DIR / "run_summary.json"
BACKUP_DIR = OUT_DIR / "backup"

LIVE_PATH = config.WEB_DATA_DIR / "options.json"
LIVE_RAW_DIR = config.OPTIONS_RAW_DIR
STATE_DIR = config.DATA_DIR / "run_state"
LOCK_DIR = STATE_DIR / "options.lock"
OI_SNAPSHOT = config.DATA_DIR / "oi_snapshot.json"      # written by the IBKR full run
IV_HIST_PARQUET = config.DATA_DIR / "iv_history.parquet"
TV_MAP_PATH = config.DATA_DIR / "tv_symbol_map.json"

PAGE_URL = "https://www.tradingview.com/symbols/{slug}/options-chain/"

META_WORKERS = min(2, IN.META_WORKERS)   # TV throttled 6 parallel GETs; 2 is the proven rate
META_MAX_AGE_DAYS = IN.META_MAX_AGE_DAYS # optionable names: re-read the expiry list weekly
META_NEG_AGE_DAYS = 30                   # 404 (no listed options): re-probe monthly
META_MAX_DTE = 420                       # keep expiries out to the LEAPS bucket
META_BACKOFF = (10, 30, 90)              # seconds, per retry, on a throttle answer
META_BREAKER = 8                         # throttle answers in a row before giving up
META_CKPT_EVERY = 50
THROTTLE_CODES = {0, 403, 408, 425, 429, 500, 502, 503, 504}

SCAN_CHUNK = 8                           # underlyings per scan2 POST (US chains are 3-10x NSE's)
SCAN_RETRY_PAUSE = 6.0
SCAN_SECOND_PASS_MAX = 60                # names re-asked one by one when a chunk came back short

STRIKE_BAND = (0.35, 2.5)                # contracts kept in the raw parquet, x spot
BOOK_BAND = (0.60, 1.60)                 # quote book written to options_raw, x spot
SPOT_MAX_DEV = 0.50                      # TV spot vs panel close beyond this = wrong instrument
CM_MIN_DTE = IN.MIN_NEAR_DTE             # lower bracket of the 30-day interpolation
FWD_STRIKES = 5                          # strikes nearest spot read for the parity forward
FWD_MAX_DEV = 0.10                       # a forward further than this from spot is a bad quote
ATM_STRIKE_MAX_DEV = 0.10                # nearest strike further than this from spot: no straddle
IV_SPREAD_REL = 0.25                     # bid_iv..ask_iv wider than this x IV (min 20 pts): no IV
STORE_BUCKETS = (120, 300)               # extra expiries for --emit-chain-store (far, leaps)

IV_HIST_MAX_AGE_D = 7                    # IV-rank columns need an IBKR IV bar this recent
MERGE_FLOOR = int(os.environ.get("OPT_TV_FLOOR", "250"))      # TV-chain rows needed to merge
MERGE_MIN_PCT = int(os.environ.get("OPT_TV_MIN_PCT", "80"))   # ...and % of the live IV rows
MERGE_MAX_AGE_H = 30                     # a candidate older than this is not merged
QA_SPY_VIX_TOL = 8.0                     # |SPY 30d ATM IV - VIX| beyond this = scale error

METHOD = (
    "US rows: TradingView anonymous options surface (OPRA, 15-minute delayed) — the "
    "FALLBACK source, used when the IB Gateway chain walk did not refresh. iv_src 'tv' "
    "marks every row built this way. Per (root, expiry) the scanner.tradingview.com/"
    "options/scan2 endpoint returns bid/ask, IV, bid_iv, ask_iv, greeks and a theoretical "
    "price for every strike; the expiry list comes from each underlying's options-chain "
    "page. Expiries and column definitions are the IBKR engine's own: 'near' = nearest "
    "expiry >=21 days, 'far' = nearest >=55 days; iv30 = spot-bracketing call+put IV at "
    "the near expiry (a strike needs a live two-sided market and a sane TradingView IV; "
    "its IV is then solved from the bid/ask mid against that expiry's put-call-parity "
    "forward, because TradingView's own per-side IVs carry no interest-rate term and sit "
    "~3 vol points apart between calls and puts at one strike); term_slope = far minus "
    "near ATM IV; skew = "
    "IV(put ~5% OTM) minus IV(call ~5% OTM); skew_25d = IV(25-delta put) minus IV(25-delta "
    "call); call_wing = IV(25-delta call) minus ATM call IV; exp_move = near ATM straddle "
    "bid/ask mid / spot, null without a two-sided market at a strike within 10% of spot; "
    "emp_move / emp_move_mean = median / mean |close-to-close move| over "
    "the same number of sessions in the past 3y; straddle_edge = emp_move_mean / exp_move; "
    "vrp = iv30 - rv20. Spot for the chain math is TradingView's delayed last price at "
    "pull time; close, rv20, rv60 and rv_pctile come from the local price panel. "
    "iv_rank / iv_pctile / iv_chg_5d / iv30_hist are still IBKR's 30-day model-IV history "
    "(data/iv_history.parquet) and are null when that history has no bar in the last 7 "
    "days. TRADINGVIEW SERVES NO OPEN INTEREST, CONTRACT VOLUME OR LAST TRADE: opt_vol is "
    "null; oi_total and pc_ratio are either null or carried from the last IBKR OI snapshot "
    "with that snapshot's date in oi_as_of — they are a liquidity gate, not today's "
    "positioning. American exercise is ignored in the delta interpolation, as in the IBKR "
    "engine. Strategy tags follow the same precedence and thresholds as the IBKR engine "
    "(avoid_illiquid = carried OI < 5,000 or ATM spread > 12% of mid; pre_earnings_iv = "
    "earnings in 5-21 days; sell_premium = VRP > 8 pts and no earnings before the near "
    "expiry; long_premium = VRP < 2 pts, straddle_edge > 1.05 and close > SMA50 > SMA200)."
)


# ---------------------------------------------------------------- clock

def quote_clock(now=None) -> dict:
    """Which US session the delayed quotes belong to, and whether it has settled."""
    ny = pd.Timestamp.now(tz="America/New_York") if now is None else pd.Timestamp(now)
    ny = ny.tz_localize("America/New_York") if ny.tzinfo is None \
        else ny.tz_convert("America/New_York")
    today = ny.tz_localize(None).normalize()
    opened = ny.hour * 60 + ny.minute >= (market_calendar.US_OPEN_HHMM[0] * 60
                                          + market_calendar.US_OPEN_HHMM[1])
    if market_calendar.is_us_session(today) and opened:
        qs = today
    else:
        qs = market_calendar.last_us_session(today - pd.Timedelta(days=1))
    settled = market_calendar.last_settled_us_session(ny)
    return {"quote_session": qs.date().isoformat(),
            "quote_state": "settled" if settled >= qs else "intraday",
            "settled_session": settled.date().isoformat(),
            "quote_time_utc": ny.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")}


# ---------------------------------------------------------------- universe

def load_us_panel(universe: pd.DataFrame):
    """OHLCV for suffix-less (US) tickers only — a tenth of the full tape."""
    syms = [s for s in universe.index if isinstance(s, str) and "." not in s]
    long = pd.read_parquet(config.OHLCV_PARQUET, filters=[("symbol", "in", syms)])
    long["date"] = pd.to_datetime(long["date"])
    return common._panel_from_long(long)


def us_universe(universe: pd.DataFrame, panel) -> list[str]:
    """The US names the IBKR chain walk would touch, by its own gate."""
    from engine_options_ibkr import options_universe, chain_symbol_set  # no socket
    core = options_universe(universe, panel)
    eligible = sorted(s for s in panel if s in core and len(panel[s]) >= 80)
    us_syms, _ = chain_symbol_set(eligible, {})
    return us_syms


def load_tv_map(path=TV_MAP_PATH) -> dict:
    try:
        return json.loads(Path(path).read_text()).get("map", {})
    except Exception:
        return {}


def tv_candidates(sym: str, tv_map: dict) -> list[str]:
    """TradingView tickers to try for one US symbol: the platform's resolved
    ticker first, else the NASDAQ/NYSE/AMEX guesses tv_map would probe."""
    if tv_map.get(sym):
        return [tv_map[sym]]
    import tv_map as _tvm
    return list(_tvm.candidates(sym))


# ---------------------------------------------------------------- metadata

def http_get(url: str, timeout: int = 30) -> tuple[int, str | None]:
    """GET returning the real HTTP status. engine_options_india._get folds every
    failure into (0, None), which cannot tell 'no listed options' (404) from a
    throttle (429) — and those need opposite handling."""
    req = urllib.request.Request(url, headers={"User-Agent": IN.UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=IN.CTX) as r:
            return r.status, r.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, None
    except Exception:
        return 0, None


class Pacer:
    """One cool-down shared by the metadata workers: when either is throttled,
    both wait. After META_BREAKER throttle answers in a row with no success in
    between, the breaker trips and the remaining names are left UNKNOWN at once
    instead of each one sitting through its own back-off."""

    def __init__(self, sleep=time.sleep):
        self._until, self._lock, self._sleep = 0.0, threading.Lock(), sleep
        self.throttled = self._streak = 0
        self.tripped = False

    def wait(self):
        while True:
            with self._lock:
                left = self._until - time.time()
            if left <= 0:
                return
            self._sleep(min(left, 5.0))

    def backoff(self, secs: float):
        with self._lock:
            self._until = max(self._until, time.time() + secs)
            self.throttled += 1
            self._streak += 1
            if self._streak >= META_BREAKER:
                self.tripped = True

    def ok(self):
        with self._lock:
            self._streak = 0


def parse_meta(html: str, tv: str, as_of: dt.date) -> dict | None:
    """optionsInfo -> {"opt": True, tv, root, exercise, exps}. None if absent.

    Standard contracts only (lot size 100); when a page carries several families
    the one rooted on the ticker itself wins, else the one with most expiries."""
    info = IN.parse_options_info(html)
    if not info or not info.get("families"):
        return None
    base = "".join(ch for ch in tv.split(":")[-1] if ch.isalnum())
    best = None
    for fam in info["families"]:
        ser = [s for s in fam.get("series", []) if s.get("exp") and s.get("root")]
        ser = [s for s in ser if (s.get("lotSize") or 100) == 100] or ser
        if not ser:
            continue
        roots = collections.Counter(s["root"] for s in ser)
        root = base if base in roots else roots.most_common(1)[0][0]
        exps = sorted({int(s["exp"]) for s in ser if s["root"] == root
                       and 0 <= IN._dte(s["exp"], as_of) <= META_MAX_DTE})
        if not exps:
            continue
        cand = {"opt": True, "tv": tv, "root": root,
                "exercise": fam.get("exercise"), "exps": exps}
        if best is None or (root == base) > (best["root"] == base) or \
                ((root == base) == (best["root"] == base) and len(exps) > len(best["exps"])):
            best = cand
    return best


def fetch_meta_us(sym: str, candidates: list[str], as_of: dt.date,
                  get=http_get, pacer: Pacer | None = None,
                  backoff=META_BACKOFF) -> dict:
    """One underlying's expiry metadata.

    {"opt": True, ...}   chain listed
    {"opt": False, why}  every candidate ticker answered 404 — no listed options
    {"opt": None, why}   throttled / unreadable after the retries: UNKNOWN, and
                         deliberately not cached as 'no options'."""
    pacer = pacer or Pacer()
    unknown = None
    for tv in candidates:
        url = PAGE_URL.format(slug=tv.replace(":", "-"))
        for attempt in range(len(backoff) + 1):
            if pacer.tripped:
                return {"opt": None, "why": "throttled (breaker tripped)"}
            pacer.wait()
            status, html = get(url)
            if status == 404:
                pacer.ok()
                break                                   # wrong venue / no options
            if status == 200 and html:
                entry = parse_meta(html, tv, as_of)
                if entry:
                    pacer.ok()
                    return entry
                if '"optionsInfo"' in html:             # a real page, nothing usable
                    pacer.ok()
                    return {"opt": False, "why": "no standard expiries listed"}
                unknown = "200 without optionsInfo"      # interstitial: a throttle
            elif status in THROTTLE_CODES:
                unknown = f"http {status}"
            else:
                unknown = f"http {status}"               # unexpected: do not hammer
                break
            if attempt < len(backoff):
                pacer.backoff(backoff[attempt])
    if unknown:
        return {"opt": None, "why": unknown}
    return {"opt": False, "why": "404"}


def meta_stale(entry: dict | None, as_of: dt.date) -> bool:
    if not entry or entry.get("opt") is None:
        return True
    try:
        age = (as_of - dt.date.fromisoformat(entry.get("checked", "2000-01-01"))).days
    except ValueError:
        return True
    if entry["opt"] is False:
        return age > META_NEG_AGE_DAYS
    if age > META_MAX_AGE_DAYS or age < 0:
        return True
    return not any(IN._dte(e, as_of) >= EO.NEAR_MIN_DTE for e in entry.get("exps", []))


def load_meta(path=META_PATH) -> dict:
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return {"symbols": {}}


def save_meta(meta: dict, path=META_PATH):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(meta, separators=(",", ":")))
    os.replace(tmp, path)


def refresh_meta(symbols: list[str], tv_map: dict, as_of: dt.date, meta: dict,
                 force: bool = False, get=http_get, path=META_PATH,
                 workers: int = META_WORKERS, backoff=META_BACKOFF) -> dict:
    """Fill / refresh the expiry cache for `symbols`. Returns run counters."""
    book = meta.setdefault("symbols", {})
    todo = [s for s in symbols if force or meta_stale(book.get(s), as_of)]
    stats = {"asked": len(todo), "throttle_waits": 0, "seconds": 0.0}
    if not todo:
        print(f"metadata cache: all {len(symbols)} names current", flush=True)
        return stats
    print(f"metadata: reading {len(todo)} options-chain pages "
          f"({workers} workers, {len(symbols) - len(todo)} cached)...", flush=True)
    pacer, t0, done = Pacer(), time.time(), 0
    with ThreadPoolExecutor(max_workers=max(1, min(2, workers))) as ex:
        futs = {}
        for s in todo:
            futs[ex.submit(fetch_meta_us, s, tv_candidates(s, tv_map), as_of,
                           get, pacer, backoff)] = s
            time.sleep(IN.META_STAGGER)
        for fut in as_completed(futs):
            s = futs[fut]
            try:
                entry = fut.result()
            except Exception as e:                       # noqa: BLE001
                entry = {"opt": None, "why": f"{type(e).__name__}"}
            done += 1
            old = book.get(s) or {}
            if entry.get("opt") is None and old.get("opt"):
                continue          # unknown today: last week's expiry list still serves
            entry["checked"] = as_of.isoformat()
            book[s] = entry
            if done % META_CKPT_EVERY == 0:
                save_meta(meta, path)
                print(f"  {done}/{len(todo)}  ({time.time() - t0:.0f}s, "
                      f"throttle waits {pacer.throttled})", flush=True)
    meta["built"] = as_of.isoformat()
    save_meta(meta, path)
    n_ok = sum(1 for s in todo if (book.get(s) or {}).get("opt"))
    n_unk = sum(1 for s in todo if (book.get(s) or {}).get("opt") is None)
    stats.update(throttle_waits=pacer.throttled, breaker=pacer.tripped,
                 seconds=round(time.time() - t0, 1), with_chain=n_ok, unknown=n_unk)
    print(f"metadata done: {n_ok} with a chain, {len(todo) - n_ok - n_unk} without, "
          f"{n_unk} unknown ({stats['seconds']:.0f}s, throttle waits "
          f"{pacer.throttled}{', BREAKER TRIPPED' if pacer.tripped else ''})", flush=True)
    return stats


# ---------------------------------------------------------------- expiries

def plan_expiries(exps, as_of: dt.date, buckets: bool = False) -> dict | None:
    """The IBKR engine's legs — near = nearest expiry >=21d, far = nearest >=55d —
    plus the two expiries bracketing 30 days for the constant-maturity read."""
    live = sorted((IN._dte(e, as_of), int(e)) for e in set(exps)
                  if IN._dte(e, as_of) >= 0)
    if not live:
        return None
    near = next((p for p in live if p[0] >= EO.NEAR_MIN_DTE), live[-1])
    far = next((p for p in live if p[0] >= EO.FAR_MIN_DTE), None)
    if far is not None and far[1] == near[1]:
        far = None
    below = [p for p in live if CM_MIN_DTE <= p[0] <= IN.NEAR_TARGET_DTE]
    above = [p for p in live if p[0] >= IN.NEAR_TARGET_DTE]
    cm = [p[1] for p in ((below[-1] if below else None), (above[0] if above else None))
          if p is not None]
    pull = [near[1]] + ([far[1]] if far else [])
    for e in cm:
        if e not in pull:
            pull.append(e)
    if buckets:
        for floor in STORE_BUCKETS:
            b = next((p for p in live if p[0] >= floor), None)
            if b and b[1] not in pull:
                pull.append(b[1])
    return {"near": near[1], "near_dte": near[0],
            "far": far[1] if far else None, "far_dte": far[0] if far else None,
            "cm": cm, "pull": pull}


# ---------------------------------------------------------------- pulls

def fetch_spots(tv_by_sym: dict, scan=None, batch: int = 400) -> dict:
    """{symbol: TradingView delayed last price} — the same clock as the chain."""
    if scan is None:
        import tv_source
        scan = tv_source.scan
    out, items = {}, list(tv_by_sym.items())
    for i in range(0, len(items), batch):
        part = items[i:i + batch]
        try:
            res = scan([tv for _s, tv in part], columns=("name", "close"))
        except Exception as e:                           # noqa: BLE001
            print(f"  spot scan failed ({type(e).__name__}) — panel closes used "
                  f"for {len(part)} names", flush=True)
            continue
        for s, tv in part:
            c = (res.get(tv) or {}).get("close")
            if isinstance(c, (int, float)) and c > 0:
                out[s] = float(c)
    return out


def pull_chains(plan: dict, scan=IN.scan_chunk, chunk: int = SCAN_CHUNK,
                pause: float = IN.SCAN_PAUSE, sleep=time.sleep) -> pd.DataFrame:
    """plan: {symbol: {"tv", "root", "pull": [exps]}} -> every contract returned,
    with a `symbol` column. One POST at a time; a chunk that comes back empty is
    retried, and names missing from a chunk are re-asked one by one."""
    items = sorted(plan.items())
    root_to_sym = {d["root"]: s for s, d in items}

    def ask(batch, tries):
        und = dict.fromkeys(d["tv"] for _s, d in batch)
        pairs = [(d["root"], e) for _s, d in batch for e in d["pull"]]
        for attempt in range(tries):
            df = scan(und, pairs)
            if len(df):
                return df
            if attempt + 1 < tries:
                sleep(SCAN_RETRY_PAUSE * (attempt + 1))
        return pd.DataFrame()

    frames, short, t0 = [], [], time.time()
    for i in range(0, len(items), chunk):
        batch = items[i:i + chunk]
        df = ask(batch, tries=3)
        got = set(df["root"]) if len(df) else set()
        if len(df):
            frames.append(df)
        short += [(s, d) for s, d in batch if d["root"] not in got]
        sleep(pause)
    retried = 0
    for s, d in short[:SCAN_SECOND_PASS_MAX]:
        df = ask([(s, d)], tries=1)
        if len(df):
            frames.append(df)
            retried += 1
        sleep(pause)
    if not frames:
        print(f"  scan2: NO rows returned ({time.time() - t0:.0f}s)", flush=True)
        return pd.DataFrame()
    out = pd.concat(frames, ignore_index=True)
    out["symbol"] = out["root"].map(root_to_sym)
    out = out.dropna(subset=["symbol"])
    for col in ("strike", "expiration", "bid", "ask", "iv", "bid_iv", "ask_iv",
                "delta", "gamma", "theta", "vega", "rho", "theoPrice"):
        out[col] = pd.to_numeric(out[col], errors="coerce")
    out = out.dropna(subset=["strike", "expiration"])
    out["expiration"] = out["expiration"].astype(int)
    print(f"  scan2: {len(out):,} contracts for {out['symbol'].nunique()} of "
          f"{len(items)} underlyings ({time.time() - t0:.0f}s; {len(short)} short, "
          f"{retried} recovered one by one)", flush=True)
    return out


def band_filter(chains: pd.DataFrame, spots: dict, band=STRIKE_BAND) -> pd.DataFrame:
    """Keep strikes within `band` x spot (drops the 0.5 / 2500 junk strikes)."""
    if chains.empty:
        return chains
    spot = chains["symbol"].map(spots)
    keep = (chains["strike"] >= band[0] * spot) & (chains["strike"] <= band[1] * spot)
    out = chains[keep].copy()
    out["spot"] = out["symbol"].map(spots)
    return out


# ---------------------------------------------------------------- chain math

_YF_COLS = ["strike", "impliedVolatility", "bid", "ask", "lastPrice",
            "openInterest", "volume", "delta", "theoPrice"]


def implied_forward(exp_df: pd.DataFrame, spot: float, n: int = FWD_STRIKES):
    """Put-call-parity forward for one expiry: the median of K + (call mid - put
    mid) over the strikes nearest spot that quote two-sided on BOTH sides.

    WHY. TradingView's per-contract IVs are solved with no carry (measured
    2026-10-13, NVDA 25 DTE: call IV 33.7 vs put IV 30.7 at the SAME 225 strike,
    and its `iv` column jumps 2.2 vol points across the money because it reads the
    OTM side). Averaging the two sides cancels that at the money, but every
    put-minus-call column (skew, skew_25d) would sit ~3 points low at 25 days and
    ~5 at 67. Pricing both sides off the forward the market itself implies removes
    the gap. None when no strike near spot is two-sided on both sides."""
    v = exp_df.dropna(subset=["strike"])
    v = v[(v["bid"] > 0) & (v["ask"] >= v["bid"])
          & ((v["strike"] / spot - 1).abs() <= IN.ATM_BAND)]
    mid = ((v["bid"] + v["ask"]) / 2).groupby([v["strike"], v["option-type"]]).first()
    mid = mid.unstack("option-type")
    if "call" not in mid.columns or "put" not in mid.columns:
        return None
    mid = mid.dropna(subset=["call", "put"])
    if mid.empty:
        return None
    near = mid.loc[sorted(mid.index, key=lambda k: abs(k - spot))[:n]]
    fwd = float(np.median(near.index.to_numpy(float) + near["call"] - near["put"]))
    return fwd if abs(fwd / spot - 1) <= FWD_MAX_DEV else None


def _vol_market(r) -> bool:
    """A real two-sided VOL market on one contract: TradingView could solve an IV
    for the bid AND the ask, and the two are within max(20 vol points, 25% of the
    IV) of each other.

    A positive bid is not enough. Measured 2026-10-13 on MARS: every near-money
    contract showed a bid, but markets were 2.60 wide on a 2.50 option, bid_iv
    was unsolvable, and the resulting 'ATM IV' read 85% against an IBKR 30-day IV
    of 43%. A bid with no vol in it is a placeholder, not a quote."""
    try:
        bi, ai, iv = float(r.get("bid_iv")), float(r.get("ask_iv")), float(r.get("iv"))
    except (TypeError, ValueError):
        return False
    if not (np.isfinite(bi) and np.isfinite(ai) and np.isfinite(iv)):
        return False
    return 0 <= ai - bi <= max(IN.IV_QUOTE_MAX_SPREAD, IV_SPREAD_REL * iv)


def _gated_iv(r) -> float | None:
    """TradingView's IV for one contract, or None unless it has a live two-sided
    price market (engine_options_india._contract_iv, strict) AND a two-sided vol
    market (_vol_market)."""
    return IN._contract_iv(r, strict=True) if _vol_market(r) else None


def contract_ivs(exp_df: pd.DataFrame, spot: float | None,
                 years: float | None) -> tuple[list, str, float | None]:
    """(per-row IV in decimal, basis, forward) for one expiry.

    Either way _gated_iv is the gate: a live TWO-SIDED market in price and in
    vol, and a sane TradingView IV. A strike that is only offered has no IV here.
    basis "parity": the IV is inverted from the bid/ask mid against the parity
    forward, so calls and puts agree at a strike. A solve more than 10 vol points
    from TradingView's own IV is discarded.
    basis "tv": no forward could be read; TradingView's IV is used as served (the
    put-minus-call columns are then withheld by the caller)."""
    recs = exp_df.to_dict("records")
    fwd = implied_forward(exp_df, spot) if (spot and years and years > 0) else None
    if fwd is None:
        return [_gated_iv(r) for r in recs], "tv", None
    out = []
    for r in recs:
        anchor = _gated_iv(r)
        iv = None
        if anchor is not None:
            iv = EO.implied_vol_from_price(
                "C" if r["option-type"] == "call" else "P", fwd, float(r["strike"]),
                (float(r["bid"]) + float(r["ask"])) / 2, years)
            if iv is not None and abs(iv - anchor) > IN.IV_QUOTE_MAX_DEV:
                iv = None
        out.append(iv)
    return out, "parity", fwd


def yf_frames(exp_df: pd.DataFrame, spot: float | None = None,
              years: float | None = None):
    """One expiry of TradingView rows -> (calls, puts, info) in the yfinance frame
    vocabulary the US math reads. info = {"basis", "fwd"} (see contract_ivs).

    lastPrice, openInterest and volume are NaN: the feed does not carry them, and
    a zero would be a claim."""
    v = exp_df.dropna(subset=["strike"]).copy()
    ivs, basis, fwd = contract_ivs(v, spot, years) if len(v) else ([], "tv", None)
    v["impliedVolatility"] = pd.to_numeric(pd.Series(ivs, index=v.index, dtype=object),
                                           errors="coerce")
    for c in ("lastPrice", "openInterest", "volume"):
        v[c] = np.nan
    for c in ("delta", "theoPrice"):
        if c not in v.columns:
            v[c] = np.nan
    v = v.sort_values("strike")
    calls = v.loc[v["option-type"] == "call", _YF_COLS].reset_index(drop=True)
    puts = v.loc[v["option-type"] == "put", _YF_COLS].reset_index(drop=True)
    return calls, puts, {"basis": basis, "fwd": fwd}


def _atm_iv(calls: pd.DataFrame, puts: pd.DataFrame, spot: float):
    """ATM IV (%) off strikes within +/-15% of spot only, so an unquoted ATM
    region returns None instead of an IV interpolated out of far-OTM marks."""
    lo, hi = spot * (1 - IN.ATM_BAND), spot * (1 + IN.ATM_BAND)
    c = calls[(calls["strike"] >= lo) & (calls["strike"] <= hi)]
    p = puts[(puts["strike"] >= lo) & (puts["strike"] <= hi)]
    return EO.atm_iv_pct(c, p, spot)


def _iso(e) -> str:
    e = str(int(e))
    return f"{e[:4]}-{e[4:6]}-{e[6:]}"


def _book(frame: pd.DataFrame, spot: float) -> list[dict]:
    """Quote-book rows for options_raw: strike, bid, ask, iv (%). oi / vol are
    null — TradingView has neither."""
    rows = []
    lo, hi = BOOK_BAND[0] * spot, BOOK_BAND[1] * spot
    for r in frame.itertuples(index=False):
        if not (lo <= r.strike <= hi):
            continue
        b, a, iv = r.bid, r.ask, r.impliedVolatility
        rows.append({
            "k": float(r.strike),
            "bid": float(b) if pd.notna(b) and b > 0 else None,
            "ask": float(a) if pd.notna(a) and a > 0 else None,
            "iv": round(float(iv) * 100, 2)
                  if pd.notna(iv) and EO.IV_ROW_LO < iv < EO.IV_ROW_HI else None,
            "oi": None, "vol": None,
        })
    return rows


def _years(exp, quote_date: dt.date) -> float:
    """Time to expiry for the IV solve — from the day the quotes were struck."""
    return max(IN._dte(exp, quote_date), 0.5) / 365.0


def chain_summary(sym: str, spot: float, chain: pd.DataFrame, as_of: dt.date,
                  quote_date: dt.date | None = None) -> dict:
    """One underlying's pulled contracts -> the summary dict the IBKR engine
    keeps per chain (near_iv, skew, exp_move, quote book, ...), same keys.

    near_dte / far_dte are anchored on `as_of` (the price panel's session),
    exactly as the IBKR engine anchors them, so near_dte + as_of reproduces the
    expiry date downstream. The IV solve and the 30-day constant-maturity
    diagnostic use the true quote date."""
    quote_date = quote_date or as_of
    plan = plan_expiries(chain["expiration"].unique(), as_of)
    if plan is None or not spot or spot <= 0:
        return {"no_chain": True, "why": "no live expiry"}
    by_exp = {int(e): g for e, g in chain.groupby("expiration")}
    frames = {}

    def fr(exp):
        if exp not in frames:
            frames[exp] = yf_frames(by_exp[exp], spot, _years(exp, quote_date))
        return frames[exp]

    near, far = plan["near"], plan["far"]
    ncalls, nputs, ninfo = fr(near)
    out = {"no_chain": False, "source": "tv", "spot": float(spot),
           "near_exp": _iso(near), "near_dte": plan["near_dte"],
           "far_exp": _iso(far) if far else None, "far_dte": plan["far_dte"],
           "n_contracts_ret": int(len(chain)), "near_iv_src": "tv",
           "iv_basis": ninfo["basis"], "fwd": common.rnd(ninfo["fwd"], 4)}
    out["near_iv"] = _atm_iv(ncalls, nputs, spot)
    # Straddle off real two-sided quotes or nothing — TradingView's theoretical
    # price is a model mark, not a market. And only when the "ATM" strike really
    # is at the money: on a $4 stock with $2.50 strike steps the nearest straddle
    # is half intrinsic value, which is not an expected move.
    em, spread, k = EO.straddle_stats(ncalls, nputs, spot)
    if k is not None and abs(k / spot - 1) > ATM_STRIKE_MAX_DEV:
        em = None
    out["exp_move"], out["atm_spread_pct"], out["atm_strike"] = em, spread, k
    # Smile columns need an ATM anchor; the put-minus-call ones also need
    # parity-consistent IVs (see implied_forward).
    out["skew"] = out["skew_25d"] = out["call_wing"] = None
    if out["near_iv"] is not None:
        out["call_wing"] = EO.call_wing_pct(ncalls, spot, plan["near_dte"])
        if ninfo["basis"] == "parity":
            out["skew"] = EO.skew_pct(ncalls, nputs, spot)
            out["skew_25d"] = EO.skew_delta_pct(ncalls, nputs, spot, plan["near_dte"])
    out["n_near_calls"], out["n_near_puts"] = int(len(ncalls)), int(len(nputs))

    # far leg: a two-sided ATM market or nothing (every IV here is two-sided)
    out["far_iv"] = None
    if far is not None and far in by_exp:
        fcalls, fputs, _ = fr(far)
        out["far_iv"] = _atm_iv(fcalls, fputs, spot)

    # 30-day constant-maturity ATM IV (diagnostic; the like-for-like number
    # against IBKR's 30-day model IV). Not a row column.
    pts = []
    for e in dict.fromkeys(plan["cm"] + [near]):
        if e in by_exp:
            c, p, _ = fr(e)
            pts.append((IN._dte(e, quote_date), _atm_iv(c, p, spot)))
    out["iv30_cm"] = IN.interp_iv30(pts)

    out["book"] = {"near": {"exp": _iso(near), "dte": plan["near_dte"],
                            "calls": _book(ncalls, spot), "puts": _book(nputs, spot)}}
    if far is not None and far in by_exp:
        fcalls, fputs, _ = fr(far)
        out["book"]["far"] = {"exp": _iso(far), "dte": plan["far_dte"],
                              "calls": _book(fcalls, spot), "puts": _book(fputs, spot)}

    # Positioning: not served. Explicit nulls, same keys the IBKR summary carries.
    out.update({"oi_total": None, "opt_vol": None, "pc_ratio": None,
                "top_calls": [], "top_puts": [], "top_calls_long": [],
                "top_puts_long": [], "max_pain": None, "max_pain_exp": None,
                "max_pain_dte": None})
    return out


def store_frame(sym: str, spot: float, chain: pd.DataFrame, as_of: dt.date,
                quote_date: dt.date | None = None) -> pd.DataFrame:
    """Per-strike frame in the chain-store shape engine_options_ibkr.save_chain_snapshot
    writes (and engine_options_strategies reads). openInterest / volume / lastPrice are
    NaN, never 0."""
    quote_date = quote_date or as_of
    parts = []
    for exp, g in chain.groupby("expiration"):
        dte = IN._dte(exp, as_of)
        calls, puts, _ = yf_frames(g, spot, _years(exp, quote_date))
        for frame, right in ((calls, "C"), (puts, "P")):
            if not len(frame):
                continue
            f = frame.drop(columns=["theoPrice"]).copy()
            f["expiry"], f["dte"], f["right"] = str(int(exp)), int(dte), right
            parts.append(f)
    if not parts:
        return pd.DataFrame()
    out = pd.concat(parts, ignore_index=True)
    out["symbol"], out["as_of"], out["spot"] = sym, str(as_of), float(spot)
    out["src"] = "tv"
    return out


# ---------------------------------------------------------------- carried inputs

def load_oi_carry(path=OI_SNAPSHOT) -> tuple[str | None, dict]:
    """(snapshot date, {symbol: {oi_total, pc_ratio}}) from the last IBKR full run."""
    try:
        snap = json.loads(Path(path).read_text())
    except Exception:
        return None, {}
    out = {}
    for s, v in (snap.get("symbols") or {}).items():
        if isinstance(v, dict) and v.get("oi_total") is not None:
            out[s] = {"oi_total": v.get("oi_total"), "pc_ratio": v.get("pc_ratio")}
    return snap.get("as_of"), out


def load_iv_hist(as_of: dt.date, path=IV_HIST_PARQUET,
                 max_age_days: int = IV_HIST_MAX_AGE_D) -> tuple[dict, dict]:
    """({symbol: iv-rank columns}, {symbol: (last bar date, last iv)}).

    The rank columns are only returned for symbols whose IBKR IV history has a
    bar within `max_age_days` of as_of — a rank off a month-old IV is not a rank."""
    try:
        hist = pd.read_parquet(path)
    except Exception:
        return {}, {}
    if hist.empty:
        return {}, {}
    from fetch_iv_history import iv_stats                 # pure function, no socket
    hist["date"] = pd.to_datetime(hist["date"])
    stats, last = {}, {}
    floor = pd.Timestamp(as_of) - pd.Timedelta(days=max_age_days)
    for sym, g in hist.sort_values("date").groupby("symbol"):
        s = g.set_index("date")["iv"].dropna()
        if s.empty:
            continue
        last[sym] = (s.index[-1].date(), float(s.iloc[-1]))
        if s.index[-1] >= floor:
            st = iv_stats(s)
            if st:
                stats[sym] = st
    return stats, last


# ---------------------------------------------------------------- rows

def assemble_rows(phase1: dict, summaries: dict, closes: dict, universe: pd.DataFrame,
                  as_of: dt.date, iv_stats: dict | None = None,
                  oi_carry: dict | None = None, oi_as_of: str | None = None) -> list[dict]:
    """Phase-1 rows + chain summaries -> options.json rows. Mirrors
    engine_options_ibkr.assemble() field for field; iv_src is 'tv'."""
    iv_stats, carry = iv_stats or {}, oi_carry
    out = []
    for sym in sorted(phase1):
        row = dict(phase1[sym])
        row.update(iv_stats.get(sym, {}))
        ch = summaries.get(sym)
        if ch and not ch.get("no_chain"):
            row["iv30"] = common.rnd(ch.get("near_iv"))
            row["iv_src"] = "tv" if row["iv30"] is not None else None
            row["near_dte"], row["far_dte"] = ch["near_dte"], ch["far_dte"]
            if ch.get("near_iv") is not None and ch.get("far_iv") is not None:
                row["term_slope"] = common.rnd(ch["far_iv"] - ch["near_iv"])
            row["skew"] = common.rnd(ch.get("skew"))
            row["skew_25d"] = common.rnd(ch.get("skew_25d"))
            row["call_wing"] = common.rnd(ch.get("call_wing"))
            row["exp_move"] = common.rnd(ch.get("exp_move"))
            row["atm_spread_pct"] = common.rnd(ch.get("atm_spread_pct"))
            near_exp = dt.date.fromisoformat(ch["near_exp"])
            sess_n = max(int(np.busday_count(as_of, near_exp)), 1)
            close = closes.get(sym)
            if close is not None:
                row["emp_move"] = common.rnd(EO.emp_move_pct(close, sess_n))
                row["emp_move_mean"] = common.rnd(EO.emp_move_mean_pct(close, sess_n))
            if row.get("emp_move_mean") is not None and row["exp_move"]:
                row["straddle_edge"] = common.rnd(row["emp_move_mean"] / row["exp_move"])
            if row["iv30"] is not None and row.get("rv20") is not None:
                row["vrp"] = common.rnd(row["iv30"] - row["rv20"])
            ed = None
            if sym in universe.index:
                try:
                    ed = dt.date.fromisoformat(
                        str(universe.loc[sym, "earnings_date"]).strip()[:10])
                except ValueError:
                    ed = None
            row["earnings_inside"] = bool(ed is not None and as_of <= ed <= near_exp)
        # positioning: null, or carried from the last IBKR snapshot WITH its date
        row["oi_total"] = row["opt_vol"] = row["pc_ratio"] = None
        if carry is not None:
            row["oi_as_of"] = None
            c = carry.get(sym)
            if c and ch and not ch.get("no_chain"):
                row["oi_total"], row["pc_ratio"] = c["oi_total"], c["pc_ratio"]
                row["oi_as_of"] = oi_as_of
        row["strategy"] = EO.strategy_tag(row)
        row.pop("_trend_up", None)
        out.append(row)
    return out


def iv_sanity(rows: list[dict], summaries: dict, iv_last: dict,
              min_date: dt.date) -> dict:
    """TV ATM IV vs IBKR's 30-day model IV, for names whose IBKR bar is >= min_date."""
    recs = []
    for r in rows:
        s = r["symbol"]
        hit = iv_last.get(s)
        ch = summaries.get(s) or {}
        if not hit or hit[0] < min_date or r.get("iv30") is None:
            continue
        cm = ch.get("iv30_cm")
        recs.append({"symbol": s, "ibkr_iv": round(hit[1], 2), "ibkr_date": str(hit[0]),
                     "tv_iv30": r["iv30"], "tv_iv30_cm": common.rnd(cm),
                     "near_dte": r.get("near_dte"),
                     "d_near": round(r["iv30"] - hit[1], 2),
                     "d_cm": round(cm - hit[1], 2) if cm is not None else None})
    if not recs:
        return {"n": 0}
    d = pd.DataFrame(recs)
    cm = d.dropna(subset=["d_cm"])
    worst = cm.reindex(cm["d_cm"].abs().sort_values(ascending=False).index).head(5)
    rho = (float(cm[["tv_iv30_cm", "ibkr_iv"]].corr(method="spearman").iloc[0, 1])
           if len(cm) >= 5 else None)
    return {
        "n": int(len(d)), "n_cm": int(len(cm)),
        "median_abs_diff_cm": common.rnd(cm["d_cm"].abs().median()),
        "median_diff_cm": common.rnd(cm["d_cm"].median()),
        "p90_abs_diff_cm": common.rnd(cm["d_cm"].abs().quantile(0.9)),
        "median_abs_diff_near": common.rnd(d["d_near"].abs().median()),
        "median_diff_near": common.rnd(d["d_near"].median()),
        "spearman_cm": common.rnd(rho, 3),
        "worst5_cm": worst[["symbol", "tv_iv30_cm", "ibkr_iv", "d_cm", "near_dte"]]
                     .to_dict("records"),
    }


def candidate_qa(rows: list[dict], summaries: dict, partial: bool,
                 vix: float | None = None, sanity: dict | None = None) -> tuple[bool, list]:
    checks = []

    def check(cond, msg):
        checks.append({"ok": bool(cond), "check": msg})
        print(f"  [{'PASS' if cond else 'FAIL'}] {msg}", flush=True)

    n_tv = sum(1 for r in rows if r.get("iv_src") == "tv" and r.get("iv30") is not None)
    if not partial:
        check(n_tv >= MERGE_FLOOR, f"TV-chain rows {n_tv} >= {MERGE_FLOOR}")
    ivs = [r["iv30"] for r in rows if r.get("iv30") is not None]
    check(all(EO.IV_LO <= v <= EO.IV_HI for v in ivs),
          f"all non-null iv30 in [{EO.IV_LO}, {EO.IV_HI}] (n={len(ivs)})")
    syms = [r["symbol"] for r in rows]
    check(len(syms) == len(set(syms)), "no duplicate symbols")
    check(all(r.get("opt_vol") is None for r in rows), "opt_vol null on every row")
    try:
        json.dumps(common._clean(rows), allow_nan=False)
        check(True, "json.dumps(allow_nan=False) succeeds")
    except (ValueError, TypeError) as e:
        check(False, f"json.dumps(allow_nan=False) failed: {e}")
    spy = (summaries.get("SPY") or {}).get("iv30_cm")
    if spy is not None and vix is not None:
        check(abs(spy - vix) <= QA_SPY_VIX_TOL,
              f"SPY 30d ATM IV ({spy:.2f}) within +/-{QA_SPY_VIX_TOL:.0f} of VIX "
              f"({vix:.2f})")
    if sanity and sanity.get("n_cm", 0) >= 50:
        m = sanity["median_abs_diff_cm"]
        check(m is not None and m <= 5.0,
              f"median |TV 30d IV - IBKR 30d model IV| = {m} <= 5.0 vol pts "
              f"(n={sanity['n_cm']})")
    return all(c["ok"] for c in checks), checks


# ---------------------------------------------------------------- merge

def _lock_holder(lock_dir=LOCK_DIR) -> int | None:
    """PID holding run_options.sh's lock, if it is alive."""
    try:
        pid = int((Path(lock_dir) / "pid").read_text().strip())
        os.kill(pid, 0)
        return pid
    except Exception:
        return None


def _ibkr_done_sessions(state_dir=STATE_DIR) -> list[str]:
    """US sessions the IBKR ladder marked done (any suffix on the marker counts)."""
    out = []
    for p in Path(state_dir).glob("options_US_*.done*"):
        d = p.name[len("options_US_"):][:10]
        try:
            dt.date.fromisoformat(d)
            out.append(d)
        except ValueError:
            pass
    return sorted(out)


def rebuild_price_rows(rows: list[dict], as_of_str: str) -> list[dict]:
    """Non-US rows (KOSPI, Hang Seng …) have no chain source here: they are price-derived
    only, and the IBKR engine rebuilds them from the panel on every run. Rebuild them the
    same way, so a merge does not leave them at the old file's values under the new date.
    Same names as the live file; a name whose bars cannot be read keeps its old row."""
    syms = [r["symbol"] for r in rows]
    if not syms:
        return rows
    universe = common.load_universe()
    long = pd.read_parquet(config.OHLCV_PARQUET, filters=[("symbol", "in", syms)])
    long["date"] = pd.to_datetime(long["date"])
    panel = common._panel_from_long(long)
    phase1 = {s: EO.phase1_row(s, panel[s], universe, as_of_str)
              for s in syms if s in panel and len(panel[s]) >= 80}
    fresh = {r["symbol"]: r for r in assemble_rows(
        phase1, {}, {}, universe, dt.date.fromisoformat(as_of_str))}
    return [fresh.get(r["symbol"], r) for r in rows]


def merge_live(cand_path=CAND_PATH, live_path=LIVE_PATH, *, now=None,
               state_dir=STATE_DIR, lock_dir=LOCK_DIR, backup_dir=BACKUP_DIR,
               floor: int = MERGE_FLOOR, min_pct: int = MERGE_MIN_PCT,
               ignore_lock: bool = False, dry_run: bool = False,
               rebuild_non_us=None) -> dict:
    """Replace the US rows of the live options.json with the candidate's — only
    when every guard holds. Non-US rows are carried over untouched unless
    `rebuild_non_us` (rows, as_of) -> rows is given; the CLI passes
    rebuild_price_rows. Atomic.

    Guards (any failure leaves the live file byte-for-byte as it was):
      G1 candidate is a complete, QA-passed TradingView build
      G2 live as_of is OLDER than the settled US session
      G3 candidate as_of is NEWER than live as_of (or it is a later TradingView
         pull replacing an earlier TradingView board of the same as_of)
      G4 the IBKR ladder has not marked the candidate's quote session (or a later
         one) done — an IBKR snapshot of that session is never overwritten
      G5 the candidate carries enough TV-chain rows (floor, and % of live IV rows)
      G6 the candidate was built recently
      G7 no other options run holds the lock
    """
    def refuse(code, why, **kw):
        print(f"MERGE REFUSED [{code}]: {why}", flush=True)
        return {"merged": False, "guard": code, "why": why, **kw}

    cand_path, live_path = Path(cand_path), Path(live_path)
    try:
        cand = json.loads(cand_path.read_text())
    except Exception as e:                               # noqa: BLE001
        return refuse("G1", f"candidate unreadable ({type(e).__name__})")
    try:
        live = json.loads(live_path.read_text())
    except Exception as e:                               # noqa: BLE001
        return refuse("G1", f"live options.json unreadable ({type(e).__name__}) — "
                            "refusing to create it from a fallback")
    if "cols" in live:
        return refuse("G1", "live options.json is columnar — not handled here")
    if cand.get("source") != "tradingview" or not cand.get("rows"):
        return refuse("G1", "candidate is not a TradingView build")
    if cand.get("partial"):
        return refuse("G1", "candidate is a partial (--limit / --symbols) run")
    if not cand.get("qa_ok"):
        return refuse("G1", "candidate did not pass its own QA")

    live_as_of = str(live.get("us_as_of") or live.get("as_of") or "")[:10]
    cand_as_of = str(cand.get("as_of") or "")[:10]
    settled = market_calendar.last_settled_us_session(now).date().isoformat()
    facts = {"live_as_of": live_as_of, "cand_as_of": cand_as_of, "settled": settled}
    if not live_as_of or not cand_as_of:
        return refuse("G1", "missing as_of", **facts)
    if not live_as_of < settled:
        return refuse("G2", f"live US rows ({live_as_of}) are not older than the "
                            f"settled session ({settled})", **facts)
    tv_refresh = (cand_as_of == live_as_of
                  and live.get("us_source") == "tradingview"
                  and str(cand.get("quote_time_utc") or "") > str(live.get("quote_time_utc") or "~"))
    if not (cand_as_of > live_as_of or tv_refresh):
        return refuse("G3", f"candidate ({cand_as_of}) is not newer than live "
                            f"({live_as_of})", **facts)
    qs = str(cand.get("quote_session") or cand_as_of)[:10]
    done = [d for d in _ibkr_done_sessions(state_dir) if d >= qs]
    if done:
        return refuse("G4", f"IBKR already refreshed session {done[-1]} "
                            f"(candidate quotes are {qs})", **facts)

    live_rows = [r for r in live.get("rows", []) if isinstance(r, dict)]
    is_us = lambda r: "." not in str(r.get("symbol", ""))
    live_iv = sum(1 for r in live_rows if is_us(r) and r.get("iv30") is not None)
    cand_us = [r for r in cand["rows"] if is_us(r)]
    n_tv = sum(1 for r in cand_us if r.get("iv_src") == "tv" and r.get("iv30") is not None)
    need = max(floor, live_iv * min_pct // 100)
    facts.update(tv_rows=n_tv, live_iv_rows=live_iv, need=need)
    if n_tv < need:
        return refuse("G5", f"candidate has {n_tv} TV-chain rows, needs {need} "
                            f"(floor {floor}, {min_pct}% of {live_iv} live IV rows)",
                      **facts)
    try:
        built = pd.Timestamp(cand.get("quote_time_utc"))
        ref = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
        ref = ref.tz_localize("UTC") if ref.tzinfo is None else ref.tz_convert("UTC")
        age_h = (ref - built).total_seconds() / 3600
    except Exception:
        return refuse("G6", "candidate has no readable quote_time_utc", **facts)
    if age_h > MERGE_MAX_AGE_H or age_h < -1:
        return refuse("G6", f"candidate is {age_h:.1f}h old (max {MERGE_MAX_AGE_H}h)",
                      **facts)
    holder = None if ignore_lock else _lock_holder(lock_dir)
    if holder is not None and holder != os.getppid():
        return refuse("G7", f"another options run holds the lock (pid {holder})",
                      **facts)

    keep = [r for r in live_rows if not is_us(r)]          # India / Asia / Europe: as is
    non_us_as_of = str(live.get("non_us_as_of") or live.get("as_of"))[:10]
    non_us_note = f" Non-US rows are unchanged from the {non_us_as_of} IBKR file."
    if rebuild_non_us is not None and keep:
        try:
            keep = rebuild_non_us(keep, cand_as_of)
            non_us_as_of = cand_as_of
            non_us_note = " Non-US rows are price-derived only, rebuilt from the same panel."
        except Exception as e:                           # noqa: BLE001
            print(f"  WARN non-US rows not rebuilt ({type(e).__name__}: {e}) — kept as "
                  f"they were, dated {non_us_as_of}", flush=True)
    dropped = sorted({r["symbol"] for r in live_rows if is_us(r)}
                     - {r["symbol"] for r in cand_us})
    rows = sorted(keep + cand_us, key=lambda r: str(r["symbol"]))
    payload = {k: v for k, v in live.items() if k not in ("rows", "method", "as_of")}
    payload.update({
        "as_of": cand_as_of,
        "method": cand.get("method", METHOD) + non_us_note,
        "rows": rows,
        "us_source": "tradingview", "us_as_of": cand_as_of,
        "non_us_as_of": non_us_as_of,
        "quote_session": qs, "quote_state": cand.get("quote_state"),
        "quote_time_utc": cand.get("quote_time_utc"),
        "oi_as_of": cand.get("oi_as_of"),
    })
    text = json.dumps(common._clean(payload), separators=(",", ":"), allow_nan=False)
    facts.update(us_rows=len(cand_us), non_us_rows=len(keep),
                 dropped_us=dropped[:20], n_dropped_us=len(dropped))
    if dry_run:
        print(f"MERGE DRY-RUN OK: would write {len(rows)} rows "
              f"({len(cand_us)} US from TradingView, {len(keep)} non-US kept), "
              f"as_of {live_as_of} -> {cand_as_of}", flush=True)
        return {"merged": False, "dry_run": True, **facts}
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    bak = backup_dir / f"options.json.pre_tv_{live_as_of}_{time.strftime('%Y%m%d-%H%M%S')}"
    shutil.copy2(live_path, bak)
    tmp = live_path.with_name(live_path.name + ".tv_tmp")
    tmp.write_text(text)
    os.replace(tmp, live_path)
    print(f"MERGED: {live_path} now {len(rows)} rows ({len(cand_us)} US from "
          f"TradingView, {len(keep)} non-US kept), as_of {live_as_of} -> {cand_as_of}; "
          f"backup {bak}", flush=True)
    return {"merged": True, "backup": str(bak), **facts}


def promote_raw(symbols, src_dir=RAW_DIR, dst_dir=LIVE_RAW_DIR) -> int:
    """Copy the candidate's per-symbol summaries into data/options_raw/ so the
    picks and Model Lab engines read today's TradingView quote book. Only called
    after a successful merge."""
    src_dir, dst_dir = Path(src_dir), Path(dst_dir)
    dst_dir.mkdir(parents=True, exist_ok=True)
    n = 0
    for s in symbols:
        src = src_dir / f"{s}.json"
        if not src.exists():
            continue
        tmp = dst_dir / f".{s}.json.tv_tmp"
        shutil.copy2(src, tmp)
        os.replace(tmp, dst_dir / f"{s}.json")
        n += 1
    return n


# ---------------------------------------------------------------- main

def newest_chains(chains_dir=CHAINS_DIR) -> Path | None:
    """Newest FULL day; a --limit / --symbols pull is kept as <day>.partial.parquet."""
    files = sorted(p for p in Path(chains_dir).glob("*.parquet")
                   if ".partial" not in p.name)
    return files[-1] if files else None


def _write_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(common._clean(obj), separators=(",", ":"), allow_nan=False))
    os.replace(tmp, path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--limit", type=int, default=0, help="first N names (smoke test)")
    ap.add_argument("--symbols", default="", help="comma list instead of the universe")
    ap.add_argument("--oi", choices=("carry", "null"), default="carry")
    ap.add_argument("--refresh-meta", action="store_true")
    ap.add_argument("--assemble-only", nargs="?", const="latest", default=None,
                    metavar="SESSION", help="no network: rebuild from chains/<SESSION>.parquet")
    ap.add_argument("--emit-chain-store", action="store_true",
                    help="also write chain_history/<day>/<SYM>.parquet (adds far/leaps expiries)")
    ap.add_argument("--merge-live", action="store_true",
                    help="after the run, guarded merge into web/data/options.json")
    ap.add_argument("--merge-only", action="store_true", help="merge the newest candidate; no run")
    ap.add_argument("--promote-raw", action="store_true",
                    help="with a successful merge: copy options_raw/<SYM>.json into data/options_raw/")
    ap.add_argument("--dry-run", action="store_true", help="merge guards only, write nothing live")
    ap.add_argument("--ignore-lock", action="store_true")
    args = ap.parse_args(argv)

    if args.merge_only:
        res = merge_live(dry_run=args.dry_run, ignore_lock=args.ignore_lock,
                         rebuild_non_us=rebuild_price_rows)
        if res.get("merged") and args.promote_raw:
            cand = json.loads(CAND_PATH.read_text())
            n = promote_raw([r["symbol"] for r in cand["rows"] if r.get("iv_src") == "tv"])
            print(f"promoted {n} raw chain summaries -> {LIVE_RAW_DIR}", flush=True)
        return 0 if (res.get("merged") or res.get("dry_run")) else 3

    t_start = time.time()
    universe = common.load_universe()
    as_of_str = common.load_meta()["as_of"]
    as_of = dt.date.fromisoformat(as_of_str)
    clock = quote_clock()
    print(f"as_of {as_of_str} (price panel); quotes: session {clock['quote_session']} "
          f"{clock['quote_state']}", flush=True)
    panel = load_us_panel(universe)
    syms = us_universe(universe, panel)
    n_universe = len(syms)
    partial = False
    if args.symbols:
        want = {s.strip().upper() for s in args.symbols.split(",") if s.strip()}
        syms, partial = [s for s in syms if s in want], True
    if args.limit:
        syms, partial = syms[:args.limit], True
    print(f"universe: {n_universe} US names (IBKR gate); this run {len(syms)}", flush=True)

    phase1, closes = {}, {}
    for s in syms:
        df = panel[s]
        phase1[s] = EO.phase1_row(s, df, universe, as_of_str)
        closes[s] = df["close"]

    stats = {"meta": None, "scan_seconds": None}
    if args.assemble_only:
        src = (newest_chains() if args.assemble_only == "latest"
               else CHAINS_DIR / f"{args.assemble_only}.parquet")
        if not src or not src.exists():
            print(f"FATAL: no chains parquet to assemble from ({src})", flush=True)
            return 1
        chains = pd.read_parquet(src)
        chains = chains[chains["symbol"].isin(syms)]
        if chains.empty:
            print(f"FATAL: {src.name} holds no contracts for this run's names", flush=True)
            return 1
        clock.update(quote_session=str(chains["quote_session"].iloc[0]),
                     quote_state=str(chains["quote_state"].iloc[0]),
                     quote_time_utc=str(chains["quote_time_utc"].iloc[0]))
        spots = chains.groupby("symbol")["spot"].first().to_dict()
        meta_book = load_meta().get("symbols", {})
        print(f"ASSEMBLE-ONLY from {src.name}: {len(chains):,} contracts, no network",
              flush=True)
    else:
        tv_map = load_tv_map()
        meta = load_meta()
        stats["meta"] = refresh_meta(syms, tv_map, as_of, meta, force=args.refresh_meta)
        meta_book = meta["symbols"]
        plan = {}
        for s in syms:
            e = meta_book.get(s) or {}
            if not e.get("opt"):
                continue
            p = plan_expiries(e["exps"], as_of, buckets=args.emit_chain_store)
            if p:
                plan[s] = {"tv": e["tv"], "root": e["root"], "pull": p["pull"]}
        print(f"pull plan: {len(plan)} underlyings, "
              f"{sum(len(d['pull']) for d in plan.values())} (root, expiry) pairs",
              flush=True)
        spots = fetch_spots({s: d["tv"] for s, d in plan.items()})
        for s in plan:
            spots.setdefault(s, float(closes[s].iloc[-1]))
        t0 = time.time()
        chains = pull_chains(plan)
        stats["scan_seconds"] = round(time.time() - t0, 1)
        if chains.empty:
            print("FATAL: scan2 returned no rows — candidate not written", flush=True)
            return 1
        chains = band_filter(chains, spots)
        chains["as_of"] = as_of_str
        for k in ("quote_session", "quote_state", "quote_time_utc"):
            chains[k] = clock[k]
        CHAINS_DIR.mkdir(parents=True, exist_ok=True)
        dest = CHAINS_DIR / (f"{clock['quote_session']}"
                             f"{'.partial' if partial else ''}.parquet")
        chains.to_parquet(dest, index=False)
        print(f"wrote {dest} ({len(chains):,} contracts)", flush=True)

    quote_date = dt.date.fromisoformat(clock["quote_session"])
    summaries, bad_spot = {}, []
    by_sym = {s: g for s, g in chains.groupby("symbol")}
    for s in syms:
        g = by_sym.get(s)
        if g is None or g.empty:
            e = meta_book.get(s) or {}
            summaries[s] = {"no_chain": True,
                            "why": ("no listed options" if e.get("opt") is False
                                    else e.get("why") or "no contracts returned")}
            continue
        spot, pc = float(spots[s]), float(closes[s].iloc[-1])
        if pc > 0 and abs(spot / pc - 1) > SPOT_MAX_DEV:
            bad_spot.append(s)
            summaries[s] = {"no_chain": True,
                            "why": f"TV spot {spot} vs panel close {pc}: wrong instrument?"}
            continue
        try:
            summaries[s] = chain_summary(s, spot, g, as_of, quote_date)
        except Exception as e:                           # noqa: BLE001
            print(f"  WARN {s}: {type(e).__name__}: {e}", flush=True)
            summaries[s] = {"no_chain": True, "why": f"summary failed: {type(e).__name__}"}

    iv_stats, iv_last = load_iv_hist(as_of)
    oi_as_of, oi_carry = (load_oi_carry() if args.oi == "carry" else (None, None))
    rows = assemble_rows(phase1, summaries, closes, universe, as_of, iv_stats,
                         oi_carry, oi_as_of)
    n_chain = sum(1 for s in syms if not summaries[s].get("no_chain"))
    n_tv = sum(1 for r in rows if r.get("iv_src") == "tv" and r.get("iv30") is not None)
    no_chain = {s: summaries[s].get("why") for s in syms if summaries[s].get("no_chain")}
    print(f"rows {len(rows)}: chain returned for {n_chain}, iv30 from TV on {n_tv}, "
          f"no chain {len(no_chain)}", flush=True)

    # per-symbol summaries (the shape picks / Model Lab read) and optional chain store
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for s in syms:
        ch = summaries[s]
        if ch.get("no_chain"):
            continue
        raw = {"symbol": s, "date": as_of_str, **ch,
               "quote_session": clock["quote_session"], "quote_state": clock["quote_state"]}
        if oi_carry and s in oi_carry:
            raw.update(oi_total=oi_carry[s]["oi_total"], pc_ratio=oi_carry[s]["pc_ratio"],
                       oi_as_of=oi_as_of)
        _write_json(RAW_DIR / f"{s}.json", raw)
    if args.emit_chain_store:
        d = STORE_DIR / as_of_str
        d.mkdir(parents=True, exist_ok=True)
        n = 0
        for s in syms:
            if summaries[s].get("no_chain"):
                continue
            f = store_frame(s, float(spots[s]), by_sym[s], as_of, quote_date)
            if len(f):
                f.to_parquet(d / f"{s}.parquet", index=False)
                n += 1
        print(f"chain store: {n} per-symbol frames -> {d}", flush=True)

    # sanity vs IBKR's own 30-day IV history, then the candidate's QA
    sanity = iv_sanity(rows, summaries, iv_last, min_date=as_of)
    if sanity.get("n"):
        print(f"IV sanity vs IBKR 30d model IV (n={sanity['n']}): median |diff| "
              f"{sanity['median_abs_diff_cm']} (30d interpolated), "
              f"{sanity['median_abs_diff_near']} (near expiry); median signed "
              f"{sanity['median_diff_cm']}; Spearman {sanity['spearman_cm']}", flush=True)
        for w in sanity["worst5_cm"]:
            print(f"    {w['symbol']:6s} TV {w['tv_iv30_cm']:7.2f}  IBKR {w['ibkr_iv']:7.2f}"
                  f"  diff {w['d_cm']:+7.2f}  near_dte {w['near_dte']}", flush=True)
    vix = None
    try:
        mac = pd.read_parquet(config.DATA_DIR / "macro_series.parquet",
                              columns=["symbol", "date", "close"])
        v = mac[mac["symbol"] == "^VIX"].sort_values("date")
        vix = float(v["close"].iloc[-1]) if len(v) else None
    except Exception:
        pass
    print("\n=== QA ===", flush=True)
    qa_ok, checks = candidate_qa(rows, summaries, partial, vix, sanity)

    extra = {"source": "tradingview", "update_mode": "delayed_streaming_900",
             "partial": partial, "qa_ok": qa_ok, "oi_mode": args.oi, "oi_as_of": oi_as_of,
             "n_us": len(rows), "n_tv_chain": n_tv, **clock}
    # a smoke run must never replace the full candidate the merge reads
    cand_path = CAND_PATH.with_suffix(".partial.json") if partial else CAND_PATH
    common.write_json(cand_path, rows, METHOD, as_of_str, extra=extra)

    runtime = round(time.time() - t_start, 1)
    summary = {
        "as_of": as_of_str, **clock, "partial": partial, "runtime_s": runtime,
        "universe": n_universe, "attempted": len(syms), "chain_returned": n_chain,
        "tv_iv_rows": n_tv, "no_chain": no_chain, "spot_mismatch": bad_spot,
        "contracts": int(len(chains)), "meta": stats["meta"],
        "scan_seconds": stats["scan_seconds"],
        "iv_basis": dict(collections.Counter(
            summaries[s].get("iv_basis") for s in syms if not summaries[s].get("no_chain"))),
        "filled": {c: sum(1 for r in rows if r.get(c) is not None)
                   for c in ("iv30", "term_slope", "skew", "skew_25d", "call_wing",
                             "exp_move", "straddle_edge", "atm_spread_pct", "iv_rank",
                             "oi_total")},
        "strategy": dict(collections.Counter(r["strategy"] for r in rows)),
        "oi_mode": args.oi, "oi_as_of": oi_as_of,
        "iv_sanity": sanity, "qa_ok": qa_ok, "qa": checks,
    }
    if args.merge_live:
        res = merge_live(dry_run=args.dry_run, ignore_lock=args.ignore_lock,
                         rebuild_non_us=rebuild_price_rows)
        summary["merge"] = res
        if res.get("merged") and args.promote_raw:
            n = promote_raw([r["symbol"] for r in rows if r.get("iv_src") == "tv"])
            summary["merge"]["raw_promoted"] = n
            print(f"promoted {n} raw chain summaries -> {LIVE_RAW_DIR}", flush=True)
    summary_path = SUMMARY_PATH.with_suffix(".partial.json") if partial else SUMMARY_PATH
    _write_json(summary_path, summary)
    print(f"\nwrote {summary_path}\nruntime: {runtime:.0f}s", flush=True)
    if not qa_ok:
        return 1
    if args.merge_live and not (summary["merge"].get("merged")
                                or summary["merge"].get("dry_run")):
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
