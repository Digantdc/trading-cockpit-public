"""Options engine sourced from Interactive Brokers -> web/data/options.json + oi.json.

Drop-in alternative to engine_options.py (yfinance): identical output schema,
identical Phase-1 math (imported from engine_options), identical strategy
tagging and oi.json "two books" logic — but chains, quotes, IV and OI come
from IB Gateway (127.0.0.1:4001, clientId=12) via ib_async.

Differences vs the yfinance engine, stated in `method`:
  * Quotes/IV are live OPRA when the account is entitled (market data type 1),
    otherwise 15-min delayed (type 3). Underlying spot is the delayed stock
    snapshot. IBKR open interest is exchange end-of-day.
  * IBKR has no bulk-chain endpoint, so OI books are SAMPLED: per expiry we
    request the strikes nearest spot plus round-number strikes in a band
    around spot (where OI walls sit). oi_total / opt_vol / pc_ratio are sums
    over the sampled contracts and undercount full-chain totals.

Run:  /Library/Frameworks/Python.framework/Versions/3.13/bin/python3 \
          pipeline/engine_options_ibkr.py
Resume: reruns skip symbols already in data/options_ibkr_checkpoint.json
(same as_of date). Delete that file to force a full refetch.
"""
import datetime as dt
import glob
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import common
# reuse the yfinance engine's pure math so both engines stay in lockstep
from engine_options import (
    NEAR_MIN_DTE, FAR_MIN_DTE, OI_MAX_DTE, OI_NEAR_DTE, IV_LO, IV_HI,
    atm_iv_pct, straddle_stats, skew_pct, skew_delta_pct, call_wing_pct,
    gamma_profile, fill_iv_from_prices, IV_ROW_LO, IV_ROW_HI,
    max_pain_strike, _chain_sums,
    _top_oi, phase1_row, strategy_tag, emp_move_pct, emp_move_mean_pct,
)

from ib_async import IB, Stock, Option

# ---------------------------------------------------------------- constants

HOST, PORT = "127.0.0.1", 4001
CLIENT_ID = int(os.environ.get("IBKR_OPT_CLIENTID", "12"))   # workers use 20+i
# Single-process defaults are sized so md lines + qualify burst + 1 probe = 100, the
# TWS per-account ceiling on simultaneous API requests (owner, 2026-09-16). The
# parallel driver overrides both per worker from its own budget.
BATCH = int(os.environ.get("IBKR_OPT_BATCH", "60"))   # concurrent md lines/batch
# Option-contract qualification burst (reqContractDetails fan-out per call). TWS
# accepts ~100 simultaneous API requests per account, so the parallel driver sizes
# this so N workers x (md lines + qualify burst + probe) stays under that cap
# (owner, 2026-09-16). Single-process default: 60 md + 39 qualify + 1 probe = 100.
QCHUNK = int(os.environ.get("IBKR_OPT_QCHUNK", "39"))   # contracts per qualify call
                                # 75 safe off-hours/uncontended; drop to 50 if the
                                # account's line limit (~100 base) throttles (err 10197)
CKPT_EVERY = 10                 # checkpoint every N symbols
PROGRESS_EVERY = 25
LEAN_AFTER_MIN = 85             # projected runtime (min) that triggers lean mode

# strike-slot budget per symbol (a slot = one strike = 1 call + 1 put)
FULL = dict(front=16, metric_near=6, metric_far=4, near_cap=20, long_cap=20)
LEAN = dict(front=12, metric_near=5, metric_far=3, near_cap=12, long_cap=12)
# FAST (daily): IV-metric strikes only, no OI books/max-pain -> ~3x fewer contracts.
# OI fields are carried forward from the last full run's snapshot (see OI_SNAPSHOT).
FAST = dict(front=0, metric_near=6, metric_far=4, near_cap=0, long_cap=0)

FAST_MODE = os.environ.get("IBKR_OPT_FAST") == "1"
OI_SNAPSHOT = config.DATA_DIR / "oi_snapshot.json"   # last full run's OI per symbol
OI_SNAPSHOT_MIN = 100   # fewer symbols than this is a failed walk, not a snapshot (2026-11-19)
# OI/positioning fields carried forward in fast mode (slow-moving, end-of-day):
OI_CARRY = ("oi_total", "opt_vol", "pc_ratio", "max_pain", "max_pain_exp",
            "max_pain_dte", "top_calls", "top_puts", "top_calls_long", "top_puts_long")

# batch wait windows (seconds)
WAIT_STK = (2.0, 8.0)
WAIT_OPT_LIVE = (1.5, 5.5)
WAIT_OPT_DELAYED = (4.0, 15.0)   # delayed usopt closes/OI need ~6-10s to tick in
# How long the health gate waits for a price on NVDA before calling the US
# market-data farms down. A live farm answers a delayed stock snapshot in ~1-2s;
# 20s is generous enough that a slow morning is not mistaken for an outage.
FARM_PROBE_WAIT = 20.0

NOISE_ERRORS = {2103, 2104, 2105, 2106, 2107, 2108, 2119, 2158, 321, 10167,
                10091}   # 10091 = "partial data needs subscription" — close/OI still tick

# secdef (reqSecDefOptParams) failure handling — see fetch_chain_ibkr
SECDEF_TIMEOUT = float(os.environ.get("IBKR_SECDEF_TIMEOUT", "8"))   # s per attempt; healthy answers in <1s
SECDEF_TRIES = int(os.environ.get("IBKR_SECDEF_TRIES", "2"))         # reconnect-and-retry count, then give up on the symbol
# IBKR_OPT_NO_SWEEP=1 skips re-attempting errored symbols — on checkpoint load AND in the
# end-of-run retry sweep (a re-kick that
# only wants the names still missing, while a cluster of secdef hangs would cost ~16s each).
NO_SWEEP = os.environ.get("IBKR_OPT_NO_SWEEP") == "1"
SECDEF_ABORT_STREAK = 25    # consecutive symbols failing -> Gateway is down, abort
# 2026-09-16: a timeout streak is only a wedge if a KNOWN-GOOD underlying hangs too. TWS
# was measured hanging reqSecDefOptParams for specific names (NFLX, NEE, NOW answered
# nothing in 75s while AAPL, MU, MPC answered in 0.3s on the same fresh connection), and a
# cluster of such names in one todo list aborted every run of the 2026-09-15 session as a
# false "wedge". The control probe below separates the two cases.
SECDEF_CONTROL = ("AAPL", "SMART", "USD")
DEAD_ERRORS = {200, 354, 10089, 10090, 10168}   # contract dead for this request

CKPT_PATH = config.DATA_DIR / os.environ.get(
    "IBKR_OPT_CKPT", "options_ibkr_checkpoint.json")   # workers use per-slice files


# ---------------------------------------------------------------- ib session

class Session:
    def __init__(self):
        self.ib = IB()
        self.dead: set[int] = set()          # id(ticker) of errored requests
        self.gated: set[int] = set()         # id(ticker) hit live-data gating
        self.err_counts: dict[int, int] = {}
        self.secdef_fail_streak = 0          # consecutive secdef timeouts -> abort
        self.stock_quotes = True             # False: API withholds stock quotes (see gate)
        self.ib.errorEvent += self._on_error

    def _on_error(self, reqId, code, msg, *args):
        self.err_counts[code] = self.err_counts.get(code, 0) + 1
        if code in DEAD_ERRORS:
            t = self.ib.wrapper.reqId2Ticker.get(reqId)
            if t is not None:
                self.dead.add(id(t))
                if code in (354, 10089, 10090, 10168):
                    self.gated.add(id(t))

    def connect(self):
        for attempt in range(1, 6):
            try:
                self.ib.connect(HOST, PORT, clientId=CLIENT_ID,
                                readonly=True, timeout=25)
                self.ib.RequestTimeout = 45
                return
            except Exception as e:
                print(f"  connect attempt {attempt} failed: {e}", flush=True)
                time.sleep(12 * attempt)
        raise RuntimeError("cannot connect to IB Gateway on 127.0.0.1:4001")

    def ensure(self):
        if not self.ib.isConnected():
            print("  reconnecting to gateway...", flush=True)
            try:
                self.ib.disconnect()
            except Exception:
                pass
            self.connect()

    # ---------------- batched snapshots ----------------

    def _ready_stock(self, t) -> bool:
        if id(t) in self.dead:
            return True
        return any(np.isfinite(x) and x > 0
                   for x in (t.last, t.close, t.bid, t.ask))

    def _ready_opt(self, t) -> bool:
        if id(t) in self.dead:
            return True
        has_px = (t.modelGreeks is not None or
                  any(np.isfinite(x) and x > 0 for x in (t.last, t.close)) or
                  (np.isfinite(t.bid) and np.isfinite(t.ask) and t.ask > 0))
        has_oi = (np.isfinite(t.callOpenInterest) or
                  np.isfinite(t.putOpenInterest))
        return has_px and has_oi

    def snapshot(self, contracts, mdtype, wait, generic="100,101", opt=True):
        """Request `contracts` concurrently, wait for fill, cancel, return tickers."""
        self.ensure()
        self.ib.reqMarketDataType(mdtype)
        tickers = [self.ib.reqMktData(c, generic, False, False)
                   for c in contracts]
        lo, hi = wait
        ready = self._ready_opt if opt else self._ready_stock
        t0 = time.time()
        while True:
            self.ib.sleep(0.25)
            el = time.time() - t0
            if el >= hi:
                break
            if el >= lo:
                n = sum(1 for t in tickers if ready(t))
                if n >= math.ceil(0.92 * len(tickers)):
                    break
        for c in contracts:
            try:
                self.ib.cancelMktData(c)
            except Exception:
                pass
        return tickers


# ---------------------------------------------------------------- helpers

def spot_from_ticker(t) -> float | None:
    if np.isfinite(t.bid) and np.isfinite(t.ask) and t.bid > 0 and t.ask >= t.bid:
        return float((t.bid + t.ask) / 2)
    for x in (t.last, t.close):
        if np.isfinite(x) and x > 0:
            return float(x)
    return None


def hist_bar_close(ib, contract, what: str = "TRADES", timeout: float = 12.0) -> float | None:
    """Close of the newest daily bar from IBKR's historical farm (ushmds).

    In session that bar is today's, still forming, so TRADES gives a current spot and
    OPTION_IMPLIED_VOLATILITY gives IBKR's 30-day model IV — the same number tick 106
    streams. Used when the API withholds stock quotes (see gateway_health_gate)."""
    try:
        bars = ib.reqHistoricalData(contract, "", "2 D", "1 day", what, True,
                                    timeout=timeout)
    except Exception:
        return None
    x = bars[-1].close if bars else None
    return float(x) if x is not None and np.isfinite(x) and x > 0 else None


def contract_iv(t) -> float:
    """Model IV; fall back to average of bid/ask IVs, then last IV (decimal)."""
    mg = t.modelGreeks
    if mg and mg.impliedVol and np.isfinite(mg.impliedVol) and mg.impliedVol > 0:
        return float(mg.impliedVol)
    ivs = [g.impliedVol for g in (t.bidGreeks, t.askGreeks)
           if g and g.impliedVol and np.isfinite(g.impliedVol) and g.impliedVol > 0]
    if ivs:
        return float(np.mean(ivs))
    lg = t.lastGreeks
    if lg and lg.impliedVol and np.isfinite(lg.impliedVol) and lg.impliedVol > 0:
        return float(lg.impliedVol)
    return np.nan


def ticker_row(t, right: str, dead: set) -> dict | None:
    """One chain row in the yfinance frame vocabulary; None if no data at all."""
    if id(t) in dead:
        return None
    oi = t.callOpenInterest if right == "C" else t.putOpenInterest
    bid = float(t.bid) if np.isfinite(t.bid) and t.bid > 0 else np.nan
    ask = float(t.ask) if np.isfinite(t.ask) and t.ask > 0 else np.nan
    last = next((float(x) for x in (t.last, t.close)
                 if np.isfinite(x) and x > 0), np.nan)
    iv = contract_iv(t)
    vol = float(t.volume) if np.isfinite(t.volume) and t.volume >= 0 else 0.0
    oi = float(oi) if np.isfinite(oi) and oi >= 0 else np.nan
    if not any(np.isfinite(x) for x in (bid, ask, last, iv, oi)):
        return None
    return {"strike": float(t.contract.strike), "impliedVolatility": iv,
            "bid": bid, "ask": ask, "lastPrice": last,
            "openInterest": 0.0 if not np.isfinite(oi) else oi,
            "volume": vol}


def third_friday(d: dt.date) -> bool:
    return d.weekday() == 4 and 15 <= d.day <= 21


def _roundness(k: float) -> int:
    for i, m in enumerate((100, 50, 25, 10, 5, 2.5, 1)):
        if abs(k / m - round(k / m)) < 1e-6:
            return i
    return 7


def pick_strikes(strikes: list[float], spot: float, n: int,
                 lo: float = 0.65, hi: float = 1.5) -> list[float]:
    """~Half nearest-to-spot, rest round-number strikes in the band (OI walls)."""
    band = [k for k in strikes if lo * spot <= k <= hi * spot]
    if not band:
        band = sorted(strikes, key=lambda k: abs(k - spot))[:n]
    nearest = sorted(band, key=lambda k: abs(k - spot))[:max(2, n // 2)]
    rest = sorted(set(band) - set(nearest),
                  key=lambda k: (_roundness(k), abs(k - spot)))
    return sorted(set(nearest) | set(rest[:max(0, n - len(nearest))]))


def delta_strikes(strikes: list[float], spot: float, iv: float, dte: int,
                  deltas=(0.25, 0.40)) -> list[float]:
    """Strikes bracketing the given call/put deltas, sized by the name's own vol.

    The chain sampler used to target the wings at a FIXED +-5% of spot. That is why
    skew_25d and call_wing came back on 7 and 8 rows out of 2,181: 5% out is ~1.3
    standard deviations on a 20%-vol name (well past 25 delta, so the smile is never
    bracketed) and ~0.3 sd on a 90%-vol name (nowhere near it). A fixed percentage
    cannot hit a fixed delta across names whose vols differ by 5x.

    Inverting Black-Scholes for the strike at a target call delta:
        N(d1) = delta  ->  d1 = N^-1(delta)
        ln(K/S) = 0.5*sig^2*T - d1*sig*sqrt(T)
    Two strikes are requested per target (the ones either side) so the IV can be
    INTERPOLATED to the exact delta rather than extrapolated, which is what
    _iv_at_delta refuses to do.
    """
    if not strikes or spot <= 0 or iv <= 0 or dte <= 0:
        return []
    years = dte / 365.0
    sig_t = iv * math.sqrt(years)
    out = set()
    for d in deltas:
        d1 = _inv_norm(d)
        for side in (1.0, -1.0):          # call side and put side of the smile
            k = spot * math.exp(0.5 * sig_t * sig_t - side * d1 * sig_t)
            below = [x for x in strikes if x <= k]
            above = [x for x in strikes if x >= k]
            if below:
                out.add(max(below))
            if above:
                out.add(min(above))
    return sorted(out)


def _inv_norm(p: float) -> float:
    """Inverse standard normal CDF (Acklam's rational approximation, |err| < 1e-9)."""
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00]
    pl, ph = 0.02425, 1 - 0.02425
    if p < pl:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / \
               ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    if p > ph:
        q = math.sqrt(-2 * math.log(1 - p))
        return -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / \
                ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)
    q = p - 0.5
    r = q * q
    return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q / \
           (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1)


def nearest_strikes(strikes: list[float], spot: float, n: int) -> list[float]:
    return sorted(sorted(strikes, key=lambda k: abs(k - spot))[:n])


# ---------------------------------------------------------------- chain plan

def plan_symbol(exps: list[str], strikes: list[float], spot: float,
                as_of: dt.date, budget: dict, iv_hint: float | None = None):
    """Expiry selection identical to engine_options.fetch_chain; returns
    (parsed, near, far, plan) where plan = {exp_str: set(strikes)}."""
    parsed = []
    for e in exps:
        try:
            d = dt.datetime.strptime(e, "%Y%m%d").date()
        except ValueError:
            continue
        dte = (d - as_of).days
        if dte >= 0:
            parsed.append((e, d, dte))
    if not parsed:
        return None
    parsed.sort(key=lambda x: x[2])
    near = next((p for p in parsed if p[2] >= NEAR_MIN_DTE), parsed[-1])
    far = next((p for p in parsed if p[2] >= FAR_MIN_DTE), None)
    if far is not None and far[0] == near[0]:
        far = None

    plan: dict[str, set] = {}
    def add(exp, ks):
        plan.setdefault(exp, set()).update(ks)

    front = parsed[0]
    add(front[0], nearest_strikes(strikes, spot, budget["front"]))
    add(near[0], nearest_strikes(strikes, spot, budget["metric_near"]))
    add(near[0], nearest_strikes(strikes, 0.95 * spot, 2))   # legacy 5% skew targets
    add(near[0], nearest_strikes(strikes, 1.05 * spot, 2))   # (kept: `skew` column)
    # vol-scaled targets so 25-delta is BRACKETED, not missed — see delta_strikes.
    # 40 delta is included as well: it is the usual short strike of a bull call
    # spread and the usual overwrite strike, so the spread economics can be priced
    # off real quotes instead of interpolated from far away.
    if iv_hint:
        add(near[0], delta_strikes(strikes, spot, iv_hint, near[2]))
        if far is not None:
            add(far[0], delta_strikes(strikes, spot, iv_hint, far[2], deltas=(0.25,)))
    if far is not None:
        add(far[0], nearest_strikes(strikes, spot, budget["metric_far"]))

    core = {front[0], near[0]} | ({far[0]} if far else set())
    near_others = [p for p in parsed
                   if p[2] <= OI_NEAR_DTE and p[0] not in core]
    # monthlies first (that's where near-book OI walls live), then weeklies
    near_others.sort(key=lambda p: (not third_friday(p[1]), p[2]))
    used = 0
    for p in near_others:
        n = 8 if third_friday(p[1]) else 4
        n = min(n, budget["near_cap"] - used)
        if n <= 0:
            break
        add(p[0], pick_strikes(strikes, spot, n, 0.7, 1.4))
        used += n

    long_others = [p for p in parsed
                   if OI_NEAR_DTE < p[2] <= OI_MAX_DTE and p[0] not in core]
    if long_others:
        per = max(3, min(8, budget["long_cap"] // len(long_others)))
        used = 0
        for p in long_others:
            n = min(per, budget["long_cap"] - used)
            if n <= 0:
                break
            add(p[0], pick_strikes(strikes, spot, n, 0.6, 1.6))
            used += n
    return parsed, near, far, plan


# ---------------------------------------------------------------- per symbol

CHAIN_STORE = config.DATA_DIR / "chain_history"


def save_chain_snapshot(sym: str, as_of: dt.date, spot: float, fetched: dict) -> None:
    """Append today's full per-strike chain to data/chain_history/<date>.parquet.

    One row per contract: symbol, expiry, dte, right, strike, bid, ask, last,
    iv, open interest, volume, plus the spot it was measured against. That is
    everything a structure backtest needs and nothing it does not.

    Written per SYMBOL-day into a per-day directory rather than one growing
    file, so a run that dies halfway leaves a readable partial day instead of a
    corrupt archive, and so a bad day can be dropped by deleting a directory.
    """
    rows = []
    for exp, (dte, cdf, pdf) in fetched.items():
        for frame, right in ((cdf, "C"), (pdf, "P")):
            if frame is None or not len(frame):
                continue
            f = frame.copy()
            f["expiry"], f["dte"], f["right"] = exp, dte, right
            rows.append(f)
    if not rows:
        return
    out = pd.concat(rows, ignore_index=True)
    out["symbol"], out["as_of"], out["spot"] = sym, str(as_of), float(spot)
    d = CHAIN_STORE / str(as_of)
    d.mkdir(parents=True, exist_ok=True)
    out.to_parquet(d / f"{sym}.parquet", index=False)


def _secdef_control_ok(sess: Session) -> bool:
    """True when the control underlying answers reqSecDefOptParams inside SECDEF_TIMEOUT —
    i.e. the Gateway secdef path is alive and a timeout streak is symbol-specific."""
    ib = sess.ib
    prev, ib.RequestTimeout = ib.RequestTimeout, SECDEF_TIMEOUT
    try:
        c = Stock(*SECDEF_CONTROL)
        ib.qualifyContracts(c)
        return bool(c.conId) and bool(ib.reqSecDefOptParams(c.symbol, "", "STK", c.conId))
    except Exception:                                # noqa: BLE001
        return False
    finally:
        ib.RequestTimeout = prev


def fetch_chain_ibkr(sess: Session, sym: str, ib_sym: str, con_id: int,
                     spot: float, as_of: dt.date, budget: dict,
                     live_opts: bool, opt_exchange: str = "SMART",
                     currency: str = "USD", iv_hint: float | None = None) -> dict:
    """Same summary-dict shape as engine_options.fetch_chain."""
    ib = sess.ib
    sess.ensure()
    # reqSecDefOptParams is the whole run's single point of failure: it is one
    # request per symbol, and when the Gateway has silently lost its uplink to
    # IBKR (error 1100) it does not fail — it HANGS until RequestTimeout. On
    # 2026-08-13 that produced 426 of 620 symbols dying with "secdef failed: "
    # (empty message == asyncio TimeoutError) at ~45s each: ~5.3 hours of the
    # 14.5-hour runtime spent waiting on a dead socket, and 26% chain coverage.
    # Fix: a short per-attempt timeout, a reconnect between attempts, and a
    # hard error budget so a dead Gateway aborts the run instead of grinding
    # through 600 timeouts and publishing a mostly-null dashboard.
    params = None
    for attempt in range(SECDEF_TRIES):
        prev, ib.RequestTimeout = ib.RequestTimeout, SECDEF_TIMEOUT
        try:
            params = ib.reqSecDefOptParams(ib_sym, "", "STK", con_id)
            sess.secdef_fail_streak = 0
            break
        except Exception as e:
            if attempt == SECDEF_TRIES - 1:
                sess.secdef_fail_streak += 1
                if sess.secdef_fail_streak >= SECDEF_ABORT_STREAK:
                    if _secdef_control_ok(sess):
                        print(f"  secdef: {sess.secdef_fail_streak} consecutive timeouts but "
                              f"{SECDEF_CONTROL[0]} answers — symbol-specific TWS hangs, not a "
                              f"wedge; marking {sym} failed and continuing", flush=True)
                        sess.secdef_fail_streak = 0
                        raise RuntimeError(f"secdef failed: {type(e).__name__} {e}") from e
                    raise SystemExit(
                        f"ABORT: {sess.secdef_fail_streak} consecutive secdef timeouts and the "
                        f"{SECDEF_CONTROL[0]} control hangs too — TWS is not answering "
                        f"reqSecDefOptParams at all. Two causes look identical from here: the secdef "
                        f"service is dark (2026-09-16: contract lookups and market data kept working, "
                        f"it came back on its own within the hour, a restart is not needed) or the "
                        f"Gateway is wedged (needs a full restart, re-auth never clears it). Run "
                        f"pipeline/gateway_watch.py — SECDEF_DOWN vs WEDGED — before doing anything; "
                        f"the checkpoint keeps everything fetched so far.") from e
                raise RuntimeError(f"secdef failed: {type(e).__name__} {e}") from e
            sess.ensure()
        finally:
            ib.RequestTimeout = prev
    venue = [p for p in params if p.exchange == opt_exchange]
    if not venue:
        return {"no_chain": True}
    # US: tradingClass == symbol; HK: tradingClass differs (0005.HK -> "HKB"),
    # so fall back to the param set with the most expiries.
    p = next((x for x in venue if x.tradingClass == ib_sym),
             max(venue, key=lambda x: len(x.expirations)))
    strikes = sorted(float(k) for k in p.strikes if k and k > 0)
    if not strikes or not p.expirations:
        return {"no_chain": True}

    planned = plan_symbol(sorted(p.expirations), strikes, spot, as_of, budget,
                          iv_hint=iv_hint)
    if planned is None:
        return {"no_chain": True}
    parsed, near, far, plan = planned
    dte_of = {e: d for e, _dd, d in parsed}

    contracts, meta = [], []
    for exp, ks in plan.items():
        for k in sorted(ks):
            for right in ("C", "P"):
                contracts.append(Option(ib_sym, exp, k, right, opt_exchange,
                                        currency=currency,
                                        tradingClass=p.tradingClass))
                meta.append((exp, k, right))

    # ib_async refuses market-data requests on conId-less contracts ("can't be
    # hashed") — qualify in batches; drops strike/expiry combos that don't exist.
    sess.ensure()
    for i in range(0, len(contracts), QCHUNK):
        try:
            ib.qualifyContracts(*contracts[i:i + QCHUNK])
        except Exception:
            pass
    pairs = [(c, m) for c, m in zip(contracts, meta) if c.conId]
    if not pairs:
        # zero qualifications out of a full plan means disconnect/gateway trouble,
        # not a missing chain — raise so the symbol is retried, never no_chain'd
        raise RuntimeError(f"qualify returned 0/{len(contracts)} contracts")
    contracts, meta = (list(x) for x in zip(*pairs))

    mdtype = 1 if live_opts else 3
    wait = WAIT_OPT_LIVE if live_opts else WAIT_OPT_DELAYED
    rows_by_exp: dict[str, dict[str, list]] = {}
    n_returned = 0
    for i in range(0, len(contracts), BATCH):
        chunk, cmeta = contracts[i:i + BATCH], meta[i:i + BATCH]
        tickers = sess.snapshot(chunk, mdtype, wait, generic="100,101", opt=True)
        for t, (exp, k, right) in zip(tickers, cmeta):
            row = ticker_row(t, right, sess.dead)
            if row is None:
                continue
            n_returned += 1
            side = "calls" if right == "C" else "puts"
            rows_by_exp.setdefault(exp, {"calls": [], "puts": []})[side].append(row)
        sess.dead.clear()
        sess.ib.sleep(0.3)

    fetched = {}                       # exp -> (dte, calls_df, puts_df)
    for exp, sides in rows_by_exp.items():
        cols = ["strike", "impliedVolatility", "bid", "ask", "lastPrice",
                "openInterest", "volume"]
        cdf = pd.DataFrame(sides["calls"], columns=cols)
        pdf = pd.DataFrame(sides["puts"], columns=cols)
        if len(cdf) or len(pdf):
            fetched[exp] = (dte_of[exp], cdf, pdf)
    if near[0] not in fetched:
        raise RuntimeError(f"near chain empty for {sym}")

    # ---- fill the IV the feed did not send -------------------------------
    # modelGreeks arrive empty whenever the run is on delayed data (type 3) — off
    # session, during a feed outage, or when the live probe came back negative —
    # and each per-contract IV downstream of them was then published null. NOTE:
    # this is NOT an entitlement gap. The account holds OPRA (NP,L1); the two-week
    # "no OPRA" diagnosis was a single-symbol probe failure, see probe_live_options.
    # The price IS in hand either way (bid/ask in session, the settlement close
    # outside it), and a price with a strike, a spot and a maturity is an implied
    # vol — so invert for it. Counted before and after so the row can say which
    # of the two it is rather than passing an inverted surface off as a streamed
    # one. See engine_options.implied_vol_from_price for what r=0 costs.
    def _n_streamed(exp):
        n = 0
        for frame in fetched[exp][1:]:
            if frame is None or not len(frame):
                continue
            iv = pd.to_numeric(frame["impliedVolatility"], errors="coerce")
            n += int(((iv > IV_ROW_LO) & (iv < IV_ROW_HI)).sum())
        return n

    near_streamed = _n_streamed(near[0])
    n_filled, n_unfillable = fill_iv_from_prices(fetched, spot)

    # ---- bank the FULL per-strike chain -----------------------------------
    # Everything downstream of here is a SUMMARY: the checkpoint and
    # options_raw/ keep near_iv, skew, oi_total and the top-5 OI strikes, and
    # the ~100 contracts actually fetched are thrown away. That is why nothing
    # on this platform can backtest a STRUCTURE — options_audit.py says so
    # outright ("exp_move, straddle_edge, atm_spread_pct and oi_total need
    # historical option CHAINS, which are not stored by anyone here"), and no
    # IBKR subscription sells that history back. The only way to ever have it is
    # to start keeping it, and the marginal cost is one small parquet per
    # symbol-day. Failures are swallowed: a disk problem must never cost a run
    # that already has its chain in memory.
    try:
        save_chain_snapshot(sym, as_of, spot, fetched)
    except Exception as e:                       # noqa: BLE001 - never fatal
        print(f"    chain snapshot {sym}: skipped ({type(e).__name__})", flush=True)

    iso = lambda e: f"{e[:4]}-{e[4:6]}-{e[6:]}"
    out = {"no_chain": False, "spot": spot,
           "near_exp": iso(near[0]), "near_dte": near[2],
           "far_exp": iso(far[0]) if far else None,
           "far_dte": far[2] if far else None,
           "n_contracts_req": len(contracts), "n_contracts_ret": n_returned,
           "iv_inverted": n_filled, "iv_unfillable": n_unfillable,
           # "chain" = the near expiry carried streamed greeks; "close" = its IV
           # was inverted out of prices by this engine.
           "near_iv_src": "chain" if near_streamed else "close"}

    _, ncalls, nputs = fetched[near[0]]
    out["near_iv"] = atm_iv_pct(ncalls, nputs, spot)
    out["exp_move"], out["atm_spread_pct"], out["atm_strike"] = \
        straddle_stats(ncalls, nputs, spot)
    out["skew"] = skew_pct(ncalls, nputs, spot)
    out["skew_25d"] = skew_delta_pct(ncalls, nputs, spot, near[2])
    out["call_wing"] = call_wing_pct(ncalls, spot, near[2])
    out["n_near_calls"], out["n_near_puts"] = len(ncalls), len(nputs)

    out["far_iv"] = None
    if far is not None and far[0] in fetched:
        _, fcalls, fputs = fetched[far[0]]
        out["far_iv"] = atm_iv_pct(fcalls, fputs, spot)

    oi = vol = call_oi = put_oi = 0
    call_chains, put_chains = [], []
    for exp, (dte, calls, puts) in fetched.items():
        if dte > OI_MAX_DTE:
            continue
        c_oi, c_vol = _chain_sums(calls)
        p_oi, p_vol = _chain_sums(puts)
        call_oi += c_oi
        put_oi += p_oi
        oi += c_oi + p_oi
        vol += c_vol + p_vol
        call_chains.append((iso(exp), dte, calls))
        put_chains.append((iso(exp), dte, puts))
    out["oi_total"] = oi
    out["opt_vol"] = vol
    out["pc_ratio"] = round(put_oi / call_oi, 2) if call_oi > 0 else None

    near_book = lambda ch: [x for x in ch if x[1] <= OI_NEAR_DTE]
    long_book = lambda ch: [x for x in ch if x[1] > OI_NEAR_DTE]
    out["top_calls"] = _top_oi(near_book(call_chains), spot)
    out["top_puts"] = _top_oi(near_book(put_chains), spot)
    out["top_calls_long"] = _top_oi(long_book(call_chains), spot)
    out["top_puts_long"] = _top_oi(long_book(put_chains), spot)

    # QUOTE BOOK for the near (and far) expiry — strike, bid, ask, iv, oi, vol.
    # Added 2026-08-15 for engine_options_picks: pricing a spread needs the two legs'
    # actual quotes, and nothing downstream had them. oi.json keeps only the top-5 OI
    # strikes per side and options.json keeps scalars, so a structure could only ever
    # have been priced theoretically. ~40 rows/symbol, which is cheap next to a chain.
    def _book(frame):
        rows = []
        for _, r in frame.dropna(subset=["strike"]).iterrows():
            b, a = r.get("bid"), r.get("ask")
            iv = float(r.get("impliedVolatility") or 0)
            rows.append({
                "k": float(r["strike"]),
                "bid": float(b) if b is not None and np.isfinite(b) and b > 0 else None,
                "ask": float(a) if a is not None and np.isfinite(a) and a > 0 else None,
                "iv": round(iv * 100, 2) if IV_ROW_LO < iv < IV_ROW_HI else None,
                "oi": int(pd.to_numeric(r.get("openInterest"), errors="coerce") or 0),
                "vol": int(pd.to_numeric(r.get("volume"), errors="coerce") or 0),
            })
        return sorted(rows, key=lambda x: x["k"])
    out["book"] = {}
    for _tag, _exp in (("near", near[0]), ("far", far[0] if far else None)):
        if _exp and _exp in fetched:
            _d, _c, _p = fetched[_exp]
            out["book"][_tag] = {"exp": iso(_exp), "dte": _d,
                                 "calls": _book(_c), "puts": _book(_p)}

    # dealer gamma: needs the FULL sampled frames, which only exist here — oi.json
    # persists just the top-5 strikes per side, so this cannot be done downstream.
    out.update(gamma_profile(fetched, spot))

    front = parsed[0][0]
    if front in fetched:
        _, fr_calls, fr_puts = fetched[front]
        out["max_pain"] = max_pain_strike(fr_calls, fr_puts)
        out["max_pain_exp"], out["max_pain_dte"] = iso(front), fetched[front][0]
    else:
        out["max_pain"] = out["max_pain_exp"] = out["max_pain_dte"] = None
    return out


# ---------------------------------------------------------------- checkpoint

def load_ckpt(as_of_str: str) -> dict:
    if CKPT_PATH.exists():
        try:
            ck = json.loads(CKPT_PATH.read_text())
            if ck.get("as_of") == as_of_str:
                # errored symbols are re-attempted on resume — unless IBKR_OPT_NO_SWEEP=1,
                # which keeps them so a re-kick assembles what is banked instead of
                # walking a cluster of TWS secdef hangs again (2026-09-16)
                if not NO_SWEEP:
                    ck["chains"] = {s: v for s, v in ck["chains"].items()
                                    if not (isinstance(v, dict) and "error" in v)}
                else:
                    n_err = sum(1 for v in ck["chains"].values() if isinstance(v, dict) and "error" in v)
                    if n_err:
                        print(f"  checkpoint: keeping {n_err} errored symbols un-retried (IBKR_OPT_NO_SWEEP=1)", flush=True)
                ck.setdefault("ivs", {})
                return ck
            print(f"checkpoint is for {ck.get('as_of')}, ignoring (now {as_of_str})")
        except Exception:
            pass
    return {"as_of": as_of_str, "live_options": None, "spots": {}, "chains": {},
            "ivs": {}}


def save_ckpt(ck: dict):
    tmp = CKPT_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(common._clean(ck), separators=(",", ":")))
    os.replace(tmp, CKPT_PATH)


def model_iv_pct(ck: dict, sym: str):
    """The underlying's 30-day model IV (tick 106) in %, or None when it is missing or
    outside the IV_LO..IV_HI sanity band.

    WHY (2026-11-12). Chain IVs are range-checked where they are computed, but this
    fallback was not, and assemble()'s QC asserts the band over every row. On the
    night of 11-11 one out-of-band model IV failed that assert on all four rungs
    (04:30, 05:28, 05:30 SGT and the offline fallback), each run threw away a
    384-chain walk and restored the previous board. One bad tick now costs one
    null cell, not the board."""
    iv_u = (ck.get("ivs") or {}).get(sym)
    if not iv_u:
        return None
    v = common.rnd(iv_u * 100)
    if v is None or not (IV_LO <= v <= IV_HI):
        print(f"  model IV for {sym} = {v} outside {IV_LO}-{IV_HI} — left null", flush=True)
        return None
    return v


def write_oi_snapshot(chains, as_of_str):
    """Full run: persist each symbol's slow-moving OI/positioning fields so the
    fast daily runs can carry them forward instead of re-fetching OI books."""
    snap = {"as_of": as_of_str,
            "symbols": {s: {k: ch.get(k) for k in OI_CARRY}
                        for s, ch in chains.items() if ch and not ch.get("no_chain")}}
    # 2026-11-19: an offline assemble over a stale checkpoint wrote a 0-symbol snapshot dated
    # 11-18; the gate restored oi.json but not this file, so the next rung saw "snapshot already
    # carries 11-18", walked FAST and carried forward nothing (max_pain/oi_chg 100% null).
    # A snapshot thinner than OI_SNAPSHOT_MIN never replaces the last good one.
    if len(snap["symbols"]) < OI_SNAPSHOT_MIN:
        print(f"OI snapshot NOT written: {len(snap['symbols'])} symbols < {OI_SNAPSHOT_MIN} — "
              f"keeping the previous one", flush=True)
        return
    OI_SNAPSHOT.write_text(json.dumps(common._clean(snap), separators=(",", ":")))
    print(f"wrote OI snapshot: {len(snap['symbols'])} symbols -> {OI_SNAPSHOT.name}",
          flush=True)


def overlay_oi_snapshot(chains):
    """Fast run: copy OI fields from the last full run's snapshot onto today's
    IV-only chains. Returns the snapshot's as_of date (None if no snapshot yet)."""
    if not OI_SNAPSHOT.exists():
        print("WARN: no OI snapshot yet — run a full pass first; OI columns sparse today",
              flush=True)
        return None
    snap = json.loads(OI_SNAPSHOT.read_text())
    src, n = snap.get("symbols", {}), 0
    for s, ch in chains.items():
        if ch and not ch.get("no_chain") and s in src:
            ch.update(src[s])
            n += 1
    print(f"carried OI forward for {n} symbols (OI as of {snap.get('as_of')})", flush=True)
    return snap.get("as_of")


# ---------------------------------------------------------------- main

METHOD = (
    "Data source: Interactive Brokers API (IB Gateway). Option quotes/IV are live "
    "OPRA when the account is entitled, otherwise 15-min delayed (API market data "
    "type 3); underlying spot is the delayed stock snapshot; open interest is IBKR "
    "exchange end-of-day; computed in-session, so quotes are intraday, not a close "
    "snapshot. Whenever a run lands on DELAYED data (type 3) — outside session hours, "
    "during an IBKR feed outage, or when the live-data probe comes back negative — "
    "per-contract quotes/greeks do not stream and prices fall back to option closing "
    "prices. On the 2026-08-14 chain that left term_slope 98.9% null, skew 97.8%, "
    "skew_25d 99.7%, call_wing 99.6%, c_iv 81.5%, p_iv 83.5% and the whole gamma block "
    "absent. CORRECTED 2026-08-29: this was previously described here as a missing OPRA "
    "subscription. It is not — the account holds OPRA (US Options Exchanges) (NP,L1) plus "
    "the US Equity and Options Add-On Streaming Bundle. The run was downgrading itself "
    "because the live-data probe tested ONE hardcoded symbol, NVDA, which is the single "
    "name that errors on this account (10089, NASDAQ.NMS/TOP/ALL) while a dozen others "
    "answer normally; the probe now tries five symbols across different listing venues. "
    "The price is in hand either way, so the engine also "
    "INVERTS Black-Scholes on it for the IV the feed would not send (bisection, r=0 and no "
    "dividend to match the delta/gamma already computed here; rejected when the mark is at "
    "or below intrinsic, above the no-arbitrage cap, or solves to the edge of the 1-450% "
    "bracket — those stay null, because a null is honest and a floored smile is fabricated). "
    "iv_src now takes three values: 'chain' = streamed greeks, 'close' = inverted by this "
    "engine out of the option's own price, 'model' = the underlying's 30-day model IV (tick "
    "106) used when no chain came back at all. 'chain' and 'close' are both real chain IV on "
    "the same scale; only 'model' is the different-scale number the paragraph below is about. "
    "Two cautions specific to 'close': r=0 costs well under a vol point at 30 days but biases "
    "the 90-day far leg, so read term_slope as a SHAPE and not a level; and outside session "
    "hours the inversion runs on SETTLEMENT marks, which are a consensus, not a trade, so an "
    "illiquid strike settles stale and its IV inherits that — the OI and spread gates are the "
    "defence. American exercise is ignored throughout, which shows up as slightly high IV on "
    "deep ITM puts. atm_spread_pct still needs a live quote book and stays null off-session. "
    "IV metrics use the nearest expiries >=21d ('near', ~30d) and >=55d "
    "('far'): iv30 = spot-bracketing call+put IV distance-weighted toward the closest "
    "strikes (per-contract IV = IBKR model greeks, falling back to bid/ask IV average, then "
    "to the Black-Scholes inversion above; nulled outside 3-300%); term_slope = far minus near ATM IV; skew = IV(put ~5% OTM) "
    "minus IV(call ~5% OTM) at the near expiry — note this is FIXED-PERCENT moneyness, "
    "so for a 90%-vol name 5% OTM is nearly ATM while for a 15%-vol name it is two "
    "standard deviations out; the column is therefore not comparable across names and "
    "is being migrated to delta-based (25d put minus 25d call) skew. exp_move = near ATM "
    "straddle mid / spot; emp_move = MEDIAN |close-to-close move| over the same number "
    "of sessions in the past 3y (the typical move), and emp_move_mean is the MEAN of the "
    "same distribution. straddle_edge = emp_move_mean / exp_move, because a straddle pays "
    "|S_T-K| and so prices an EXPECTED move: comparing it to a median understated the "
    "empirical side by the median/mean ratio of a fat-tailed absolute-return distribution, "
    "measured at 0.82 on this panel. That -18% haircut was applied to every straddle_edge "
    "before 2026-08-14 (median edge 0.76, and `long_premium` fired once in 2,183 rows "
    "because its 1.05 gate was really demanding 1.28); on the corrected mean the same 162 "
    "chains give a median edge of 0.94 with 28% above 1.05. iv_src says whether iv30 came "
    "off real option quotes ('chain') or is the underlying's 30-day model IV ('model'), "
    "AND THE TWO ARE NOT ON THE SAME SCALE — measured 2026-08-14 on the 45 symbols "
    "carrying both, chain IV runs a median 1.57 vol points ABOVE model IV (mean +2.34, "
    "ratio 1.041, p90 +4.69, largest +13.4 on AMBA). The gap is expiry-dependent: +2.65 "
    "median when the near expiry is <=25 days versus +1.21 beyond 35, which is what you "
    "would expect since model IV is a fixed 30-day constant-maturity read while chain IV "
    "sits at the actual near expiry and picks up short-dated event premium. Cross-sectional "
    "RANKING is unaffected (Spearman 0.990), so screening and sorting are safe; LEVEL-based "
    "reads are not. Concretely, vrp on a 'model' row is conservative by roughly 1.5-2.5 vol "
    "points, so a model row that clears the VRP > 8 sell_premium gate is a STRONGER signal "
    "than a chain row that clears it — the tag under-fires on model rows and never "
    "over-fires, which is the safe direction. No offset is applied: 45 observations is far "
    "too thin to fit a correction that visibly varies with expiry. "
    "vrp = iv30 - rv20 (annualized close-close realized vol from "
    "the local price panel, not IBKR). rv_pctile ranks today's RV20 against its own "
    "trailing year and is the honest proxy for IV-rank until the daily IV snapshots "
    "accruing in options_history build real IV history. IBKR has no bulk-chain "
    "endpoint, so chains are SAMPLED per expiry (strikes nearest spot plus round-number "
    "strikes in a band): oi_total, opt_vol and pc_ratio are sums over sampled contracts "
    "and undercount full-chain totals. Strategy tags (precedence avoid_illiquid > "
    "pre_earnings_iv > sell_premium > long_premium > neutral): avoid_illiquid = total "
    "OI < 5,000 or ATM spread > 12% of mid; pre_earnings_iv = earnings in 5-21 days; "
    "sell_premium = " "VRP > 8 pts and no earnings before near expiry. Its former RV20-percentile > 60 leg was "
    "RETIRED 2026-08-14 by engine_options_audit.py. Full-universe measurement (134,604 symbol"
    "-days, 602 symbols, +1.09 vol-pt always-sell baseline, date-clustered bootstrap): VRP > "
    "8 alone +1.18 [+0.45, +1.98] EDGE; RV-percentile > 60 alone -0.08 [-0.63, +0.71] nothing"
    "; both together +2.31 [+0.07, +4.80], which clears zero but only barely. An earlier HALF"
    "-sample run had the combined tag insignificant and that is what first justified the reti"
    "rement; at full sample that justification no longer holds as stated. The remaining case "
    "is narrower and is a judgement call: the RV leg has no standalone edge in either sample,"
    " VRP-alone is the more robust result (lower bound +0.45 over 35,834 observations versus "
    "+0.07 over 5,838), the combined lower bound would not survive multiple-testing correctio"
    "n across the audit's 8 tests, and the two CIs overlap so heavily that there is no eviden"
    "ce the combination BEATS VRP alone. Retiring the leg trades a marginally-significant sig"
    "nal on few names for a robustly-significant one on many; the opposite choice is defensib"
    "le and is a one-line revert. PROVISIONAL: ~11 months, one regime, no train/test split. "
    "long_premium = VRP < 2 pts, straddle_edge > 1.05 and close > SMA50 > SMA200. "
    "Hong Kong single-stock options (SEHK, HKD) are included: the market-implied "
    "expected move (from ATM option prices) is reliable, but IBKR serves no computed "
    "IV for HK equities (iv30/vrp/term_slope/skew null) and delivers HK open interest "
    "inconsistently over the API off-hours, so oi_total/pc_ratio are often null and "
    ".HK rows are mostly tagged neutral."
)

METHOD_OI = (
    "GAMMA (added 2026-08-15): gex_1pct_musd is net dealer dollar-gamma per 1% move in "
    "spot, $m, over expiries <=90d only (gamma scales ~1/sqrt(T), so LEAPS carry almost "
    "none and folding them in would dilute the number without adding information). "
    "Positive = dealers must sell strength and buy weakness to stay hedged, which DAMPENS "
    "moves and is what a pin actually is; negative = the reverse, which AMPLIFIES moves "
    "and is why a name can trend violently through strikes that look like walls. "
    "gamma_flip is the spot at which net gamma crosses zero, located by re-pricing the "
    "whole profile across a +-25% grid; gamma_peak_strike is the strike carrying the most "
    "absolute dollar gamma, i.e. the densest hedging flow. THE SIGN CONVENTION IS AN "
    "ASSUMPTION, NOT A MEASUREMENT: open interest never records who is long and who is "
    "short, since every contract has both sides. Dealers-long-calls/short-puts is a "
    "heuristic drawn from typical customer flow and it INVERTS for covered-call ETFs and "
    "heavily overwritten single names, where customers are net call sellers. LEVELS ARE "
    "UNDERSTATED because the chain is sampled, so compare a name against its own history "
    "rather than against other names; the profile SHAPE and the flip level survive the "
    "sampling better than the magnitude does, since gamma concentrates near spot and the "
    "sampler is centred there. MAX PAIN is retained but is a FOLK METRIC and unvalidated "
    "here: it assumes every contract is held to expiry and ignores that open interest has "
    "two sides, and no forward test of convergence exists in this project because there is "
    "no stored daily-OI history to run one against. Prefer gamma_peak_strike. oi_chg is the "
    "change in total OI since the previous snapshot -- the LEVEL of OI is mostly stale, so "
    "what got OPENED is the news; vol_oi above 1 means more contracts traded today than the "
    "entire standing book, i.e. new positioning rather than churn; oi_notional_musd restates "
    "OI as notional so a wall on a $5 stock and one on a $500 stock are comparable. "
    "Data source: Interactive Brokers API (IB Gateway), computed in-session; open "
    "interest is IBKR exchange end-of-day (intraday reads show the prior session's "
    "positioning); quotes/IV live OPRA when entitled, else 15-min delayed. IBKR has "
    "no bulk-chain endpoint, so each expiry is SAMPLED: strikes nearest spot plus "
    "round-number strikes in a band around spot (where OI walls sit); totals "
    "undercount the full chain. Top 5 strikes per side ranked by open interest, in "
    "two books: NEAR = every expiry out to 90 days including front weeklies — this "
    "is where gamma/pinning dynamics live, so its rank-1 strikes are the tradeable "
    "call/put walls; LONG = 90-365 days — LEAPS and institutional positioning "
    "(stock replacement, hedges, long spreads); long-dated OI is sticky and has "
    "~zero pin power, which is why the books are kept separate. Expiries past 365d "
    "are excluded. Dist = strike vs spot in %. Max pain = the strike minimizing "
    "total intrinsic payout to option holders at the FRONT expiry (the truly "
    "nearest, even a weekly); MP dist = how far spot is from it. P/C OI = put/call "
    "OI across the sampled <=365d window (>1.3 put-heavy, <0.7 call-heavy). "
    "US-listed symbols plus any Hong Kong single-stock options (SEHK) whose OI the "
    "IBKR API actually delivered — HK OI is served inconsistently off-hours, so most "
    ".HK names are absent here even when their expected-move shows in the scanner; "
    "other foreign listings (KRX/TSE/TWSE) have no IBKR-reachable single-stock "
    "options from this account. Positioning map, not a signal: no forward base rates yet."
)


def gateway_health_gate(sess: Session) -> None:
    """Fail fast if the Gateway is connected but has no uplink to IBKR.

    `ib.isConnected()` only proves the local socket is up. A Gateway whose
    session to IBKR has dropped (error 1100 — "Connectivity between IBKR and
    Trader Workstation has been lost") accepts the connection and then answers
    nothing: on 2026-08-14 reqContractDetails("NVDA") timed out against exactly
    that state, which is the same failure that had already cost the 2026-08-13
    run 69% of its symbols. Two cheap probes — a server clock read and one
    contract lookup on the most liquid US name there is — separate "market is
    closed" from "the uplink is dead" in under 15 seconds.
    """
    ib = sess.ib
    prev, ib.RequestTimeout = ib.RequestTimeout, 10
    try:
        try:
            ib.reqCurrentTime()
        except Exception as e:
            raise SystemExit(f"ABORT: Gateway did not answer reqCurrentTime "
                             f"({type(e).__name__}) — socket up, uplink down. "
                             f"FULLY RESTART the Gateway (re-auth does not clear "
                             f"this) and rerun; pipeline/gateway_watch.py will "
                             f"confirm the state first.") from e
        probe = Stock("NVDA", "SMART", "USD")
        try:
            ib.qualifyContracts(probe)
        except Exception as e:
            raise SystemExit(f"ABORT: contract lookup for NVDA timed out "
                             f"({type(e).__name__}) — the Gateway has lost its "
                             f"IBKR uplink (error 1100). This is the WEDGED "
                             f"signature: every health probe still says OK while "
                             f"lookups hang, and only a FULL RESTART clears it. "
                             f"RE-AUTHENTICATION DOES NOT — that advice stood here "
                             f"for weeks and cost several sessions. Confirm with "
                             f"pipeline/gateway_watch.py, then rerun.") from e
        if not probe.conId:
            raise SystemExit("ABORT: NVDA did not resolve — Gateway uplink is "
                             "unhealthy. FULLY RESTART the Gateway; re-auth alone "
                             "does not clear a wedge. pipeline/gateway_watch.py "
                             "classifies the state.")
    finally:
        ib.RequestTimeout = prev

    # ---- market-data farms, not just the uplink (2026-08-29) --------------
    # The two probes above BOTH pass while no market data can be fetched at all.
    # They ride the secdefsg and hfarm servers, and IBKR takes the DATA farms down
    # separately: observed this morning, mid-run, repeatedly —
    #   "connected: hfarm; secdefsg.  not connected: usopt; usfarm; apachmds; ushmds"
    # with the uplink flapping 1100/1102 underneath. reqCurrentTime answered,
    # NVDA resolved, and the IV backfill still stalled at 200/625 because ushmds
    # was gone. A chain walk started in that state is the 2026-08-13 failure again:
    # hours spent harvesting timeouts, with a "healthy" gate in the log above it.
    #
    # The honest test is functional — ask for a price on the most liquid name there
    # is and see whether one arrives. usfarm down means nothing comes back, in
    # session or out of it, so this separates "the market is shut" (a close still
    # arrives) from "the feed is shut" (nothing does).
    ib.reqMarketDataType(3)
    t = ib.reqMktData(probe, "", False, False)
    for _ in range(int(FARM_PROBE_WAIT / 0.25)):
        ib.sleep(0.25)
        if spot_from_ticker(t) is not None:
            break
    px = spot_from_ticker(t)
    try:
        ib.cancelMktData(probe)
    except Exception:
        pass
    if px is None:
        # A silent STOCK quote is not proof the farms are down (2026-09-14). With TWS
        # on :4001 this account got IBKR 2186 ("real-time market data requires
        # additional subscription for API") on NVDA, JPM and SPY and no delayed ticks
        # either, while in the same minute an NVDA option streamed LIVE with greeks,
        # EURUSD streamed and daily bars carried today's price. This gate aborted
        # every in-session rung from 09-10 on, over a feed the chain walk never
        # uses. So ask the farms the walk DOES use before calling the feed dead: a
        # daily bar (ushmds) for a spot, then one near-ATM option quote (usopt).
        opx = _option_farm_probe(sess, probe)
        if opx is None:
            raise SystemExit(
                f"ABORT: no market data for NVDA after {FARM_PROBE_WAIT:.0f}s — the "
                f"Gateway is connected but its US market-data farms are not (IBKR "
                f"weekend/nightly reset, or a lost usfarm/ushmds/usopt session; the "
                f"Gateway log shows which). Nothing useful can be fetched in this "
                f"state, so nothing is overwritten. The ladder retries on its own.")
        sess.stock_quotes = False
        print(f"  gateway health: OK via options (NVDA option {opx:.2f} answered) — "
              f"stock quotes are withheld from the API (IBKR 2186: no API stock "
              f"subscription), so spots and 30d IVs come from IBKR daily bars",
              flush=True)
        return
    print(f"  gateway health: OK (clock + contract lookup + NVDA {px:.2f} answered)",
          flush=True)


def _option_farm_probe(sess: Session, stk) -> float | None:
    """Price of one near-ATM call on `stk`, struck off a daily-bar spot. None when
    either the historical or the options farm stays silent."""
    ib = sess.ib
    spot = hist_bar_close(ib, stk)
    if not spot:
        return None
    try:
        params = ib.reqSecDefOptParams(stk.symbol, "", "STK", stk.conId)
        p = next((x for x in params if x.exchange == "SMART"
                  and x.tradingClass == stk.symbol), None)
        today = dt.date.today()
        exps = sorted(e for e in (p.expirations if p else [])
                      if (dt.datetime.strptime(e, "%Y%m%d").date() - today).days >= 1)
        if not exps or not p.strikes:
            return None
        # p.strikes is the union over EVERY expiry, so the strike nearest spot need not
        # be listed on the one asked for (first cut: NVDA 212 on the 09-16 weekly,
        # Error 200, probe None -> false ABORT). A monthly carries the full ladder,
        # and the roundest strikes near spot are on it.
        monthly = [e for e in exps if third_friday(dt.datetime.strptime(e, "%Y%m%d").date())]
        near = [k for k in p.strikes if abs(k - spot) <= 0.05 * spot] or list(p.strikes)
        opt = None
        for k in sorted(near, key=lambda k: (_roundness(k), abs(k - spot)))[:3]:
            c = Option(stk.symbol, (monthly or exps)[0], k, "C", "SMART",
                       currency="USD", tradingClass=stk.symbol)
            ib.qualifyContracts(c)
            if c.conId:
                opt = c
                break
        if opt is None:
            return None
        ib.reqMarketDataType(3)
        t = ib.reqMktData(opt, "", False, False)
        for _ in range(int(FARM_PROBE_WAIT / 0.25)):
            ib.sleep(0.25)
            if spot_from_ticker(t) is not None:
                break
        ib.cancelMktData(opt)
        return spot_from_ticker(t)
    except Exception:
        return None


# Symbols the live probe tries, in order. DIVERSE BY LISTING VENUE on purpose:
# NYSE, NASDAQ and an ARCA-listed ETF, so one venue's entitlement or feed problem
# cannot speak for the whole account. See probe_live_options for why that matters.
LIVE_PROBE_SYMS = ("SPY", "AAPL", "BAC", "MSFT", "NVDA")


def _probe_one_live(sess: Session, sym: str, as_of: dt.date) -> bool | None:
    """True = live OPRA confirmed on `sym`; False = answered but delayed;
    None = could not be tested (no spot, no chain, error) — NOT evidence."""
    ib = sess.ib
    try:
        stk = Stock(sym, "SMART", "USD")
        ib.qualifyContracts(stk)
        if not stk.conId:
            return None
        spot = None
        if sess.stock_quotes:
            ib.reqMarketDataType(3)
            st = ib.reqMktData(stk, "", False, False)
            for _ in range(32):
                ib.sleep(0.25)
                if spot_from_ticker(st):
                    break
            ib.cancelMktData(stk)
            spot = spot_from_ticker(st)
        spot = spot or hist_bar_close(ib, stk)
        if not spot:
            return None                     # no underlying price: tells us nothing
        params = ib.reqSecDefOptParams(sym, "", "STK", stk.conId)
        p = next((x for x in params if x.exchange == "SMART"
                  and x.tradingClass == sym), None)
        if p is None or not p.expirations or not p.strikes:
            return None
        exps = sorted(e for e in p.expirations
                      if (dt.datetime.strptime(e, "%Y%m%d").date() - as_of).days >= 1)
        if not exps:
            return None
        atm = min(p.strikes, key=lambda k: abs(k - spot))
        opt = Option(sym, exps[0], atm, "C", "SMART", currency="USD",
                     tradingClass=sym)
        ib.qualifyContracts(opt)            # unqualified contracts can't be requested
        if not opt.conId:
            return None
        sess.dead.clear()
        sess.gated.clear()
        [t] = sess.snapshot([opt], 1, (1.5, 8.0), generic="100,101", opt=True)
        gated = id(t) in sess.gated
        sess.dead.clear()
        if gated:
            return False                    # IBKR explicitly refused live -> delayed
        return bool(t.marketDataType == 1 and
                    (t.modelGreeks is not None or
                     any(np.isfinite(x) and x > 0 for x in (t.bid, t.last, t.close))))
    except Exception as e:
        print(f"    live probe {sym}: inconclusive ({type(e).__name__})", flush=True)
        return None


def probe_live_options(sess: Session, as_of: dt.date) -> bool:
    """True if live OPRA option data works on this account.

    WHY THIS IS A LIST AND NOT ONE SYMBOL (2026-08-29). This used to probe NVDA
    and nothing else, and its answer gates the ENTIRE run: `live_opts` picks
    market data type 1 vs 3 and, with it, WAIT_OPT_LIVE (1.5-5.5s) vs
    WAIT_OPT_DELAYED (4-15s) for every contract of every symbol. So one symbol
    having a bad moment silently downgraded the whole session to delayed data —
    no greeks, no bid/ask, roughly 3x slower, and every IV-derived column null.
    Worse, the result is cached into the checkpoint, so the downgrade persisted
    across the run and any resume off that checkpoint.

    NVDA was the worst possible choice for it. Measured on this account
    2026-08-29: NVDA alone returned `Error 10089 ... NVDA NASDAQ.NMS/TOP/ALL` and
    an empty ticker while AAPL, MSFT, AMD, SOFI, WOLF, TSLA, PLTR, CAT, KO, XOM,
    JNJ and UNH all answered normally in the same session. The account DOES hold
    `OPRA (US Options Exchanges) (NP,L1)` plus the US Equity and Options Add-On
    Streaming Bundle, so "no OPRA entitlement" — which is what the old probe's
    False was read to mean, and what the tab's method text asserted for two weeks
    — was never true. A per-symbol failure was being reported as an account fact.

    Now: try several symbols across DIFFERENT listing venues and take the first
    confirmed live answer. Distinguish three outcomes, because two of them were
    previously collapsed into "delayed":
      True  - live data confirmed
      False - IBKR answered and explicitly gated us to delayed (a real entitlement
              or subscription answer)
      None  - could not be tested at all (no spot, no chain, exception). NOT
              evidence of anything, and must never by itself downgrade the run.
    Only an explicit False from at least one symbol, with no True anywhere, is
    taken as "delayed". All-inconclusive keeps the previous answer if the
    checkpoint has one, and otherwise falls back to delayed but says so loudly.
    """
    seen_false = False
    for sym in LIVE_PROBE_SYMS:
        r = _probe_one_live(sess, sym, as_of)
        if r is True:
            print(f"  live options probe: LIVE OPRA confirmed on {sym}", flush=True)
            return True
        if r is False:
            seen_false = True
            print(f"    live probe {sym}: answered DELAYED (gated)", flush=True)
    if seen_false:
        print("  live options probe: IBKR gated every symbol to delayed — "
              "check the OPRA subscription in Account Management", flush=True)
    else:
        print("  live options probe: INCONCLUSIVE on every symbol (market shut, "
              "feed down, or chains unavailable) — falling back to delayed for "
              "this run only; this is NOT an entitlement finding", flush=True)
    return False

def ib_route(sym: str):
    """(ib_stock_symbol, stock_exchange, opt_exchange, currency) for a universe symbol.
    US: SMART/USD, BRK-B -> 'BRK B'. Hong Kong: SEHK/HKD, 0005.HK -> '5' (SEHK drops
    leading zeros, matching app.js HKEX numbering). Other foreign listings have no
    IBKR-reachable single-stock options from this account and are gated out upstream."""
    if sym.endswith(".HK"):
        return str(int(sym[:-3])), "SEHK", "SEHK", "HKD"
    if sym.endswith(".TO"):
        # Montreal (MX) is where every Canadian equity option lists; TSE is the
        # stock venue. This account already carries the Canadian Exchange Group
        # and Montreal Derivatives bundle "Fee Waived", so the data has been paid
        # for all along and was simply never routed. Store convention turns dots
        # into dashes upstream (CCL.B -> CCL-B), so undo that for IBKR.
        return sym[:-3].replace("-", " "), "TSE", "MX", "CAD"
    return sym.replace("-", " "), "SMART", "SMART", "USD"


# How many Canadian names get a chain walk when IBKR_OPT_CA=1.
CA_OPT_MAX = int(os.environ.get("IBKR_OPT_CA_MAX", "60"))


def _ca_candidates(symbols, rows) -> list[str]:
    """Canadian names worth walking, ranked by 20-day dollar volume.

    Montreal lists options on a few hundred TSX names, but only a few dozen carry
    an open-interest book worth reading. INDEX MEMBERSHIP IS THE WRONG FILTER
    here -- what predicts a usable chain is turnover, which phase 1 has already
    computed for every symbol as avg_val20. Venture (.V) is excluded outright:
    MX lists no options on it.
    """
    ca = [s for s in symbols if s.endswith(".TO")]
    ranked = sorted(ca, key=lambda x: -(rows.get(x, {}).get("avg_val20") or 0))
    return ranked[:CA_OPT_MAX]


def chain_symbol_set(symbols, rows) -> tuple[list[str], list[str]]:
    """(us_syms, chain_syms) -- which symbols get a live chain walk this run.

    US is always on. HK and Canada are opt-in PER MARKET so that a routing that
    has not yet been proved against a live Gateway cannot disturb the US run,
    which is the one every tab depends on. Derived in one place because both the
    walker and assemble() need the identical answer, and they used to compute it
    from two copies of the same expression.
      IBKR_OPT_HK=1  Hong Kong (SEHK)   -- OI unreliable over the API off-hours
      IBKR_OPT_CA=1  Canada  (TSE/MX)   -- entitled and free, routing unproven
    """
    us = [s for s in symbols if "." not in s]
    out = list(us)
    if os.environ.get("IBKR_OPT_HK") == "1":
        out += [s for s in symbols if s.endswith(".HK")]
    if os.environ.get("IBKR_OPT_CA") == "1":
        out += _ca_candidates(symbols, rows)
    return us, out


# The broad whole-market membership lists written by fetch_us_universe /
# fetch_intl_universe. They are NOT index membership -- they are "every listed
# company in this market" -- so they must never widen the options universe.
# Grown alongside universe.csv's own market additions (Canada/Singapore
# 2026-08-23, Europe 2026-08-30) -- keep this in sync with asia_indices.json's
# "*_Listed" keys or the next new market leaks straight back in (see W0-6).
BROAD_LISTS = {
    "US_Listed", "US_ADR", "JP_Listed", "KR_Listed", "HK_Listed", "TW_Listed",
    "CA_Listed", "SG_Listed", "IN_Listed", "GB_Listed", "DE_Listed", "FR_Listed",
    "CH_Listed", "NL_Listed", "IT_Listed", "ES_Listed", "SE_Listed", "DK_Listed",
    "NO_Listed", "PL_Listed", "FI_Listed",
}

# $/day avg 20-session dollar volume in the underlying -- the liquidity floor
# for the default ("tight") universe gate below. MEASURED 2026-09-04 over the
# full US tape (see state/LANE_W0_D.md): $400M lands the liquidity-only slice
# at 292 names, in line with OPTIONS_ASSESSMENT.md item 8's "~300 real
# candidates" estimate. Override with IBKR_OPT_MIN_VAL.
OPT_UNIVERSE_MIN_VAL = float(os.environ.get("IBKR_OPT_MIN_VAL", 400e6))


def _proven_chain_symbols() -> set:
    """Symbols data/chain_history/*.parquet shows ACTUALLY returned real
    per-contract option data before (iv_src 'chain' or 'close' -- a live quote
    or a same-day inversion of the option's own price, either way real chain
    data; NOT 'model', which is IBKR's underlying-only estimate used when no
    chain came back at all). The strongest local evidence of optionability
    available, and it needs no Gateway to read. Only one day is on disk today
    (2026-08-31, 127 symbols) -- thin, but it is real observation, not a guess,
    and every one of those 127 is preserved by the union below regardless of
    where it falls on the liquidity floor."""
    out = set()
    for f in glob.glob(str(config.DATA_DIR / "chain_history" / "*.parquet")):
        try:
            df = pd.read_parquet(f, columns=["symbol", "iv_src"])
        except Exception:
            continue
        out |= set(df.loc[df["iv_src"].isin(["chain", "close"]), "symbol"])
    return out


def _index_tag_names() -> set:
    idx_path = config.DATA_DIR / "asia_indices.json"
    return set(json.loads(idx_path.read_text()).keys()) if idx_path.exists() else set()


def _watchlist_symbols(universe) -> set:
    """Owner's personal TradingView watchlist tags -- NOT index membership.

    universe.csv's "lists" column is overloaded: fetch_intl_universe writes
    each non-US row's INDEX name into it (e.g. 'KOSPI_200', 'Hang_Seng'), the
    same string this engine already reads directly off asia_indices.json, not
    a personal watchlist. Filtering by region==US would have been wrong,
    though -- the owner has at least one Asia-facing personal list
    ('10_Asia_AI_Supply_Chain') that DOES tag non-US symbols (24 of them
    pipe-joined with their index tag, e.g. '10_Asia_AI_Supply_Chain|KOSPI_200'
    on 000660.KS/SK Hynix). So this splits multi-tag cells on '|' and keeps a
    symbol if ANY tag is not a known index name, matching every personal list
    (also catches a handful of India-region tags such as 'India_ETFs' that
    are not obviously personal -- kept anyway per the same never-drop rule;
    it is a handful of ETF tickers, immaterial next to the point of this
    gate)."""
    lists = universe["lists"] if "lists" in universe.columns else None
    if lists is None:
        return set()
    index_names = _index_tag_names()
    out = set()
    for s, v in lists.items():
        if not isinstance(v, str) or not v.strip():
            continue
        tags = {t.strip() for t in v.split("|") if t.strip()}
        if tags - index_names:
            out.add(s)
    return out


def _dollar_vol_20d(panel: dict) -> dict:
    """{symbol -> mean(close * volume) over the last 20 sessions in `panel`}."""
    out = {}
    for sym, df in panel.items():
        if df is None or df.empty:
            continue
        v = (df["close"] * df["volume"]).tail(20).mean()
        if pd.notna(v):
            out[sym] = float(v)
    return out


def options_universe_wide(universe):
    """The pre-2026-09-04 design (BROAD_LISTS bug fixed): real index
    membership (S&P 500, Nasdaq 100, Dow 30, KOSPI 200, Nikkei 225, Taiwan 50,
    Hang Seng, the Nifty family) plus watchlists, any market, no liquidity
    floor. Opt in with IBKR_OPT_UNIVERSE=wide -- see `options_universe` for why
    this is no longer the default."""
    idx_path = config.DATA_DIR / "asia_indices.json"
    idx = json.loads(idx_path.read_text()) if idx_path.exists() else {}
    core = set()
    for k, syms in idx.items():
        if k not in BROAD_LISTS:
            core |= set(syms)
    core |= _watchlist_symbols(universe)
    return core


def options_universe(universe, panel=None):
    """Symbols this engine is allowed to touch.

    REWRITTEN 2026-09-04 (W0-6, see OPTIONS_ASSESSMENT.md item 8 and
    state/LANE_W0_D.md). The previous version unioned in every asia_indices.json
    key except six BROAD_LISTS names; that list predated the Canada/Singapore
    (08-23) and Europe (08-30) whole-tape additions, so their "*_Listed" keys
    were never excluded and leaked in as if they were index membership --
    measured 4,594 names, 20 non-US markets, including Singapore (194 names,
    which has NO single-stock options at all) and Europe/Canada (which
    ib_route() cannot route -- only .HK and .TO are special-cased, everything
    else falls through to a wrong SMART/USD lookup). Those rows can never
    return a chain; they only inflated options.json with empty-by-construction
    rows and bloated the walk. India is dropped outright: it already has its
    own engine (engine_options_india.py, TradingView NSE data) -- doing it
    here too would double up on the same wrong non-US routing for no benefit.

    DEFAULT ("tight"): US-listed, and one of --
      - avg 20-day dollar volume in the underlying >= OPT_UNIVERSE_MIN_VAL, or
      - data/chain_history/*.parquet shows IBKR actually returned a real chain
        for it before (see _proven_chain_symbols), or
      - it is on one of the owner's watchlists (see _watchlist_symbols) --
        never silently dropped, same guarantee the old code gave, preserved
        here unconditionally and NOT restricted to US: universe.csv's "lists"
        column also carries non-US index tags (KOSPI_200 etc.), which
        _watchlist_symbols filters out by name, but the owner's own
        "10_Asia_AI_Supply_Chain" list tags real non-US symbols too (e.g.
        SK Hynix, TSMC) and those still have to survive.
    MEASURED 2026-09-04 (full US tape, 3,647 names): 292 clear the liquidity
    floor alone, matching OPTIONS_ASSESSMENT.md item 8's "~300 real
    candidates" estimate; +146 watchlist-only adds (93 US -- mostly sub-floor
    names such as ADTN, a live position -- +53 non-US, e.g. the
    "10_Asia_AI_Supply_Chain" names above) +54 chain-evidence-only adds (e.g.
    AOSL, COHU, BRUN -- proven real chains, on no watchlist) = 492 (with the
    US-only subset at 439) -- an 89% cut from the current 4,594 and a ~21-29%
    cut from the ~620 US names actually chain-walked today. 100% of the 127
    chain_history-confirmed names survive by construction; 62.5% of the 621
    iv_history.parquet names do (iv_history is IBKR's MODEL IV on the
    underlying, not literal chain proof -- a much broader, weaker signal that
    covers plenty of names nowhere near liquid enough to trade options on, so
    well under 100% here is expected, not a red flag -- the largest names it
    drops (TFC/IDXX/FICO, $284-292M/day) sit just under the floor).

    WIDENING BACK: set IBKR_OPT_UNIVERSE=wide for the old index+watchlist
    design (options_universe_wide, any market, no floor), or override
    OPT_UNIVERSE_MIN_VAL / IBKR_OPT_MIN_VAL to move the tight floor -- neither
    needs a code change.
    """
    watchlist = _watchlist_symbols(universe)
    if os.environ.get("IBKR_OPT_UNIVERSE") == "wide":
        return options_universe_wide(universe)

    if "region" not in universe.columns:
        return options_universe_wide(universe)   # no region column -- can't go tight
    us = set(universe.index[universe["region"] == "US"])
    if panel is None:
        panel = common.load_panel()
    dvol = _dollar_vol_20d(panel)
    liquid = {s for s in us if dvol.get(s, 0.0) >= OPT_UNIVERSE_MIN_VAL}
    proven = _proven_chain_symbols() & us
    return liquid | proven | watchlist


def main():
    t_start = time.time()
    panel = common.load_panel()
    universe = common.load_universe()
    meta = common.load_meta()
    as_of_str = meta["as_of"]
    as_of = dt.date.fromisoformat(as_of_str)
    core = options_universe(universe, panel)
    n_all = len(panel)
    panel = {s: df for s, df in panel.items() if s in core}
    print(f"loaded panel: {len(panel)} symbols of {n_all} "
          f"(gated to {len(core)} names, universe="
          f"{os.environ.get('IBKR_OPT_UNIVERSE', 'tight')}), as_of {as_of_str}",
          flush=True)

    # ---- phase 1: OHLCV-derived, all symbols (identical to yf engine) ----
    rows, closes, panel_spots = {}, {}, {}
    for sym, df in panel.items():
        if len(df) < 80:
            continue
        rows[sym] = phase1_row(sym, df, universe, as_of_str)
        closes[sym] = df["close"]
        panel_spots[sym] = float(df["close"].iloc[-1])
    print(f"phase 1 done: {len(rows)} rows ({time.time() - t_start:.0f}s)", flush=True)

    symbols = sorted(rows)
    us_syms, chain_syms = chain_symbol_set(symbols, rows)
    print(f"phase 2 (IBKR): {len(us_syms)} US + "
          f"{len(chain_syms) - len(us_syms)} non-US symbols of {len(symbols)}",
          flush=True)

    ck = load_ckpt(as_of_str)

    # ASSEMBLE-ONLY: build the JSON from whatever the checkpoint already holds and
    # touch no network at all. Added 2026-08-15 after a Gateway sec-def outage killed
    # a run mid-walk: 150 chains (88 carrying gamma) were sitting in the merged
    # checkpoint, and the normal path would have discarded the whole night's work
    # because its health gate — correctly — refuses to run against a dead uplink.
    # Fetching and assembling are separate jobs and only the first needs IBKR.
    if os.environ.get("IBKR_OPT_ASSEMBLE_ONLY") == "1":
        good_n = sum(1 for v in ck["chains"].values()
                     if isinstance(v, dict) and not v.get("no_chain") and "error" not in v)
        print(f"ASSEMBLE-ONLY: {good_n} usable chains from checkpoint, no network",
              flush=True)
        return assemble(ck, rows, symbols, closes, panel_spots, universe,
                        as_of, as_of_str, bool(ck.get("live_options")))

    sess = Session()
    sess.connect()
    print(f"connected to gateway (clientId={CLIENT_ID})", flush=True)
    gateway_health_gate(sess)

    if ck.get("live_options") is None:
        live_opts = probe_live_options(sess, as_of)
        # Persist ONLY a positive result. A False can come from a shut market or a
        # feed outage just as easily as from a missing subscription, and writing it
        # into the checkpoint made a transient downgrade sticky for the whole run
        # and for every resume off that checkpoint. Re-probing costs ~10s.
        if live_opts:
            ck["live_options"] = True
    else:
        live_opts = bool(ck["live_options"])
    print(f"option market data: {'LIVE (type 1)' if live_opts else 'DELAYED (type 3)'}",
          flush=True)

    # ---- qualify stocks + delayed spots (batched) -------------------------
    todo = [s for s in chain_syms if s not in ck["chains"]]
    # Parallel workers: each takes a disjoint slice of the shared todo list so N
    # symbols are in flight at once (shared account line budget). Workers seed their
    # checkpoint from the main one, fetch-only, then the coordinator merges + assembles.
    W = int(os.environ.get("IBKR_OPT_WORKERS", "1"))
    wi = int(os.environ.get("IBKR_OPT_WORKER", "0"))
    if W > 1:
        todo = todo[wi::W]
        print(f"  worker {wi}/{W}: {len(todo)} symbols this slice", flush=True)
    limit = int(os.environ.get("IBKR_OPT_LIMIT", "0"))
    if limit:
        todo = todo[:limit]
        print(f"  SMOKE TEST: limiting to {len(todo)} symbols", flush=True)
    routes = {s: ib_route(s) for s in todo}       # (ib_sym, stk_exch, opt_exch, ccy)
    stk = {s: Stock(routes[s][0], routes[s][1], routes[s][3]) for s in todo}
    for i in range(0, len(todo), BATCH):
        chunk = [stk[s] for s in todo[i:i + BATCH]]
        try:
            sess.ib.qualifyContracts(*chunk)
        except Exception:
            for c in chunk:
                try:
                    sess.ib.qualifyContracts(c)
                except Exception:
                    pass
    qualified = [s for s in todo if stk[s].conId]
    unqual = [s for s in todo if not stk[s].conId]
    if unqual:
        print(f"  unqualified stocks -> no_chain: {unqual}", flush=True)
        for s in unqual:
            ck["chains"][s] = {"no_chain": True, "why": "stock not qualified"}

    need_spot = [s for s in qualified if s not in ck["spots"]]
    if not sess.stock_quotes:
        # Quotes withheld (gate above): one TRADES + one IV daily bar per name,
        # ~1s each, instead of a batch of quote requests that would never fill.
        print(f"fetching {len(need_spot)} spots + 30d IVs from daily bars "
              f"(stock quotes withheld from the API)...", flush=True)
        for n, s in enumerate(need_spot, 1):
            sess.ensure()
            sp = hist_bar_close(sess.ib, stk[s])
            ck["spots"][s] = sp if sp else panel_spots.get(s)
            iv = hist_bar_close(sess.ib, stk[s], "OPTION_IMPLIED_VOLATILITY")
            if iv is not None and 0.01 < iv < 4.0:
                ck["ivs"][s] = float(iv)
            if n % BATCH == 0:
                save_ckpt(ck)
        need_spot = []
    else:
        print(f"fetching {len(need_spot)} delayed spots...", flush=True)
    for i in range(0, len(need_spot), BATCH):
        chunk = need_spot[i:i + BATCH]
        tickers = sess.snapshot([stk[s] for s in chunk], 3, WAIT_STK,
                                generic="106", opt=False)   # 106 = 30d model IV
        for s, t in zip(chunk, tickers):
            sp = spot_from_ticker(t)
            ck["spots"][s] = sp if sp else panel_spots.get(s)
            iv = t.impliedVolatility
            if iv is not None and np.isfinite(iv) and 0.01 < iv < 4.0:
                ck["ivs"][s] = float(iv)
        sess.dead.clear()
        sess.ib.sleep(0.3)
    save_ckpt(ck)
    print(f"spots done ({time.time() - t_start:.0f}s)", flush=True)

    # ---- per-symbol chains -------------------------------------------------
    budget = dict(FAST if FAST_MODE else FULL)
    lean = False
    done_before = len([s for s in chain_syms if s in ck["chains"]])
    t_loop = time.time()
    n_done_this_run = 0
    for s in qualified:
        if s in ck["chains"]:
            continue
        spot = ck["spots"].get(s) or panel_spots.get(s)
        if not spot or spot <= 0:
            ck["chains"][s] = {"no_chain": True, "why": "no spot"}
            continue
        ib_sym, _stk_exch, opt_exch, ccy = routes[s]
        try:
            ch = fetch_chain_ibkr(sess, s, ib_sym, stk[s].conId,
                                  float(spot), as_of, budget, live_opts,
                                  opt_exch, ccy,
                                  iv_hint=ck.get("ivs", {}).get(s))
            ck["chains"][s] = ch
        except Exception as e:
            ck["chains"][s] = {"error": str(e)[:200]}
        n_done_this_run += 1
        if n_done_this_run % CKPT_EVERY == 0:
            save_ckpt(ck)
        if n_done_this_run % PROGRESS_EVERY == 0:
            rate = (time.time() - t_loop) / n_done_this_run
            left = (len(qualified) - n_done_this_run) * rate   # this run's own workload
            proj_total = (time.time() - t_start + left) / 60
            print(f"  chains {n_done_this_run}/{len(qualified)} this run  "
                  f"{rate:.1f}s/sym  ETA {left/60:.0f}m  "
                  f"(proj total {proj_total:.0f}m)", flush=True)
            if not lean and not FAST_MODE and proj_total > LEAN_AFTER_MIN:
                budget = dict(LEAN)
                lean = True
                print("  -> switching to LEAN contract budget", flush=True)
    save_ckpt(ck)

    # one retry sweep over hard errors
    errs = [s for s in chain_syms
            if isinstance(ck["chains"].get(s), dict) and "error" in ck["chains"][s]]
    if errs and NO_SWEEP:
        print(f"retry sweep SKIPPED (IBKR_OPT_NO_SWEEP=1): {len(errs)} errored symbols left as-is", flush=True)
        errs = []
    if errs:
        print(f"retry sweep over {len(errs)} errored symbols", flush=True)
        for s in errs:
            spot = ck["spots"].get(s) or panel_spots.get(s)
            ib_sym, _stk_exch, opt_exch, ccy = routes.get(s, ib_route(s))
            try:
                ck["chains"][s] = fetch_chain_ibkr(
                    sess, s, ib_sym, stk[s].conId if s in stk and stk[s].conId
                    else 0, float(spot), as_of, budget, live_opts, opt_exch, ccy)
            except Exception as e:
                ck["chains"][s] = {"error": str(e)[:200]}
        save_ckpt(ck)

    if os.environ.get("IBKR_OPT_WORKER") is not None:   # fetch-only: coordinator merges
        sess.ib.disconnect()
        ngood = sum(1 for v in ck["chains"].values()
                    if isinstance(v, dict) and not v.get("no_chain") and "error" not in v)
        print(f"WORKER {wi} DONE: {ngood} good chains -> {CKPT_PATH.name}", flush=True)
        return 0

    sess.ib.disconnect()
    return assemble(ck, rows, symbols, closes, panel_spots, universe,
                    as_of, as_of_str, live_opts, sess, t_start)


def assemble(ck, rows, symbols, closes, panel_spots, universe,
             as_of, as_of_str, live_opts, sess=None, t_start=None):
    """Checkpoint -> options.json + oi.json. Pure local work, no IBKR calls."""
    # re-derived here rather than passed in, so the QC block reads the same whether
    # the caller walked the chains or is assembling a checkpoint after an outage
    us_syms, chain_syms = chain_symbol_set(symbols, rows)
    chains = {s: (None if not isinstance(v, dict) or "error" in v else v)
              for s, v in ck["chains"].items()}

    # ---- fast/full OI split -------------------------------------------------
    oi_as_of = as_of_str
    if FAST_MODE:
        # daily run fetched IV metrics only; carry OI/positioning forward from the
        # last full run so the OI tab and OI columns stay populated (clearly dated).
        oi_as_of = overlay_oi_snapshot(chains)
    # (full run writes the snapshot after assembly, once OI is fresh — see below)

    # ---- assembly: identical to engine_options.main ------------------------
    config.OPTIONS_RAW_DIR.mkdir(parents=True, exist_ok=True)
    earn_dates = {}
    for sym in symbols:
        ed = str(universe.loc[sym, "earnings_date"]) if sym in universe.index else ""
        try:
            earn_dates[sym] = dt.date.fromisoformat(ed.strip()[:10])
        except ValueError:
            earn_dates[sym] = None

    # ---- true IV rank, from the IBKR IV-history backfill ------------------
    # rv_pctile (REALIZED-vol percentile) was only ever a stand-in for this.
    # fetch_iv_history.py pulls IBKR's daily 30-day model IV per underlying —
    # measured 2026-08-14 at 0.84s/symbol, so the whole universe is a ~9-minute
    # job, versus the 14.5-hour chain walk that was supposed to accrue it one
    # snapshot at a time and had produced 12 irregular snapshots in six weeks.
    try:
        from fetch_iv_history import iv_stats_by_symbol
        iv_hist = iv_stats_by_symbol()
    except Exception as e:                       # never let this take the run down
        print(f"  IV history unavailable ({type(e).__name__}: {e}) — "
              f"iv_rank/iv_pctile stay null, rv_pctile still ships", flush=True)
        iv_hist = {}
    if iv_hist:
        print(f"  IV history: rank/percentile for {len(iv_hist)} symbols", flush=True)

    n_ok = 0
    for sym in symbols:
        row, ch = rows[sym], chains.get(sym)
        row.update(iv_hist.get(sym, {}))
        if ch is None or ch.get("no_chain"):
            # No chain — but the underlying's own 30-day model IV (tick 106) was
            # fetched in the spot pass and costs nothing more. Before 2026-08-14
            # this fallback lived INSIDE the chain branch, so every symbol whose
            # chain errored had its IV silently discarded: the 2026-08-13 run held
            # 477 usable model IVs in the checkpoint and published 139. iv30 alone
            # still gives vrp and the IV-vs-RV read, which is most of the tab.
            iv_u = model_iv_pct(ck, sym)
            if iv_u is not None:
                row["iv30"] = iv_u
                row["iv_src"] = "model"         # underlying model IV, no chain
                if row["rv20"] is not None:
                    row["vrp"] = common.rnd(row["iv30"] - row["rv20"])
            continue
        n_ok += 1
        row["iv30"] = common.rnd(ch["near_iv"])
        # "chain" = streamed greeks; "close" = inverted by this engine out of the
        # option's own price. Both are real chain IV and both are on the same
        # scale; only "model" is the different-scale underlying number.
        row["iv_src"] = ch.get("near_iv_src") or "chain"
        if row["iv30"] is None:                 # no OPRA API entitlement: use the
            row["iv30"] = model_iv_pct(ck, sym)  # underlying's 30d model IV (tick 106)
            row["iv_src"] = "model" if row["iv30"] is not None else None
        row["near_dte"], row["far_dte"] = ch["near_dte"], ch["far_dte"]
        if ch["near_iv"] is not None and ch["far_iv"] is not None:
            row["term_slope"] = common.rnd(ch["far_iv"] - ch["near_iv"])
        row["skew"] = common.rnd(ch["skew"])
        row["skew_25d"] = common.rnd(ch.get("skew_25d"))
        row["call_wing"] = common.rnd(ch.get("call_wing"))
        row["exp_move"] = common.rnd(ch["exp_move"])
        row["atm_spread_pct"] = common.rnd(ch["atm_spread_pct"])
        row["oi_total"], row["opt_vol"] = ch["oi_total"], ch["opt_vol"]
        row["pc_ratio"] = ch["pc_ratio"]
        sessions = int(np.busday_count(as_of, dt.date.fromisoformat(ch["near_exp"])))
        sess_n = max(sessions, 1)
        row["emp_move"] = common.rnd(emp_move_pct(closes[sym], sess_n))
        # straddle_edge compares like with like: a straddle prices E|move| (a MEAN),
        # so the empirical side must be the mean too. The old median-based ratio
        # carried a mechanical -18% haircut. See emp_move_mean_pct.
        row["emp_move_mean"] = common.rnd(emp_move_mean_pct(closes[sym], sess_n))
        if row["emp_move_mean"] is not None and row["exp_move"]:
            row["straddle_edge"] = common.rnd(row["emp_move_mean"] / row["exp_move"])
        if row["iv30"] is not None and row["rv20"] is not None:
            row["vrp"] = common.rnd(row["iv30"] - row["rv20"])
        ed = earn_dates[sym]
        row["earnings_inside"] = bool(
            ed is not None and as_of <= ed <= dt.date.fromisoformat(ch["near_exp"]))
        raw = {"symbol": sym, "date": as_of_str, "source": "ibkr", **ch}
        (config.OPTIONS_RAW_DIR / f"{sym}.json").write_text(
            json.dumps(common._clean(raw), separators=(",", ":")))

    for sym in symbols:
        rows[sym]["strategy"] = strategy_tag(rows[sym])
        rows[sym].pop("_trend_up", None)

    # ---- oi.json (two books) ----------------------------------------------
    # day-over-day OI change. The LEVEL of open interest is mostly stale — a strike
    # can carry 200k contracts that stopped meaning anything months ago. What is news
    # is the CHANGE: contracts opened since the last snapshot. Null on the first run
    # after a snapshot rewrite, and null for any symbol absent from the prior file.
    oi_delta = {}
    try:
        if OI_SNAPSHOT.exists():
            prev = json.loads(OI_SNAPSHOT.read_text())
            # snapshot layout is {"as_of":..., "symbols": {sym: {OI_CARRY...}}}
            pmap = prev.get("symbols", {}) if isinstance(prev, dict) else {}
            for s, pv in pmap.items():
                cur = chains.get(s)
                if isinstance(pv, dict) and cur and cur.get("oi_total") and pv.get("oi_total"):
                    oi_delta[s] = int(cur["oi_total"] - pv["oi_total"])
    except Exception as e:
        print(f"  OI delta unavailable ({type(e).__name__}) — oi_chg stays null", flush=True)

    oi_rows = []
    for sym in symbols:
        ch = chains.get(sym)
        if not ch or ch.get("no_chain"):
            continue
        if not ch.get("oi_total"):     # no OI delivered (e.g. HK off-hours) -> keep
            continue                   # it out of the positioning tab entirely
        base = rows[sym]
        spot = ch.get("spot") or panel_spots[sym]
        mp = ch.get("max_pain")
        pc = ch.get("pc_ratio")
        bias = (None if pc is None else
                "put_heavy" if pc > 1.3 else "call_heavy" if pc < 0.7 else "balanced")
        shared = {
            "symbol": sym, "name": base["name"], "sector": base["sector"],
            "close": base["close"],
            "oi_bias": bias, "pc_ratio": pc,
            "max_pain": mp, "max_pain_exp": ch.get("max_pain_exp"),
            "mp_dist_pct": (common.rnd((mp - spot) / spot * 100, 1)
                            if mp is not None and spot > 0 else None),
            "oi_total": ch.get("oi_total"),
            "oi_notional_musd": (common.rnd(ch["oi_total"] * 100 * spot / 1e6, 1)
                                 if ch.get("oi_total") and spot else None),
            "opt_vol": ch.get("opt_vol"),
            # volume/OI: >1 means today's trading exceeded the whole standing book at
            # these strikes, i.e. NEW positioning rather than churn in an old one
            "vol_oi": (common.rnd(ch["opt_vol"] / ch["oi_total"], 2)
                       if ch.get("oi_total") and ch.get("opt_vol") else None),
            "gex_1pct_musd": ch.get("gex_1pct_musd"),
            "gex_regime": ch.get("gex_regime"),
            "gamma_flip": ch.get("gamma_flip"),
            "gamma_flip_dist_pct": ch.get("gamma_flip_dist_pct"),
            "gamma_peak_strike": ch.get("gamma_peak_strike"),
            "gamma_peak_dist_pct": ch.get("gamma_peak_dist_pct"),
            "oi_chg": oi_delta.get(sym),
            "avg_val20": base["avg_val20"],
            "days_to_earnings": base["days_to_earnings"],
        }
        for book, ckey, pkey in (("near", "top_calls", "top_puts"),
                                 ("long", "top_calls_long", "top_puts_long")):
            tc, tp = ch.get(ckey) or [], ch.get(pkey) or []
            for i in range(max(len(tc), len(tp))):
                c = tc[i] if i < len(tc) else {}
                pp = tp[i] if i < len(tp) else {}
                oi_rows.append({**shared, "book": book, "rank": i + 1,
                    "c_strike": c.get("strike"), "c_exp": c.get("exp"),
                    "c_dist_pct": c.get("dist_pct"), "c_oi": c.get("oi"),
                    "c_vol": c.get("vol"), "c_iv": c.get("iv"),
                    "p_strike": pp.get("strike"), "p_exp": pp.get("exp"),
                    "p_dist_pct": pp.get("dist_pct"), "p_oi": pp.get("oi"),
                    "p_vol": pp.get("vol"), "p_iv": pp.get("iv"),
                })
    live_note = ("Quotes/IV this run: LIVE OPRA (type 1)." if live_opts else
                 "Quotes/IV this run: 15-min DELAYED (type 3).")
    if not FAST_MODE:
        write_oi_snapshot(chains, as_of_str)     # fresh OI -> save for fast runs
    fast_note = ("" if not FAST_MODE else
                 f" FAST daily run: iv30/term_slope/skew/exp_move are today's; the OI "
                 f"columns (oi_total, pc_ratio, max_pain, OI books) are carried forward "
                 f"from the last full run ({oi_as_of}).")
    common.write_json(config.WEB_DATA_DIR / "oi.json", oi_rows,
                      METHOD_OI + " " + live_note + fast_note, oi_as_of or as_of_str)

    # ---- daily IV snapshot --------------------------------------------------
    config.OPTIONS_HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    hist = pd.DataFrame([{
        "symbol": s, "date": as_of_str, "iv30": rows[s]["iv30"],
        "rv20": rows[s]["rv20"], "vrp": rows[s]["vrp"],
        "term_slope": rows[s]["term_slope"], "skew": rows[s]["skew"],
    } for s in symbols])
    hist_path = config.OPTIONS_HISTORY_DIR / f"{as_of_str}.csv"
    hist.to_csv(hist_path, index=False)
    print(f"wrote {hist_path} ({len(hist)} rows)", flush=True)

    # ---- envelope ------------------------------------------------------------
    out_rows = [rows[s] for s in symbols]
    coverage = n_ok / max(len(chain_syms), 1) * 100
    method = METHOD + " " + live_note + fast_note
    if coverage < 60:
        method += (f" NOTE: only {coverage:.0f}% of chains fetched successfully this "
                   "run; missing IV fields render as null.")
    common.write_json(config.WEB_DATA_DIR / "options.json", out_rows, method, as_of_str)

    # ---- QC -----------------------------------------------------------------
    print("\n=== QC ===")
    loaded = json.loads((config.WEB_DATA_DIR / "options.json").read_text())
    r = pd.DataFrame(loaded["rows"])
    print(f"rows: {len(r)}  (panel symbols: {len(symbols)})")
    n_iv = int(r["iv30"].notna().sum())
    print(f"chain coverage: {n_ok}/{len(chain_syms)} US+HK symbols ({coverage:.1f}%), "
          f"iv30 non-null: {n_iv} ({n_iv / len(r) * 100:.1f}%)")
    bad_pct = r["rv_pctile"].dropna()
    assert bad_pct.between(0, 100).all(), "rv_pctile out of [0,100]"
    ivs = r["iv30"].dropna()
    assert ivs.between(IV_LO, IV_HI).all(), "iv30 outside sanity range"
    assert not r["symbol"].duplicated().any(), "duplicate symbols"
    txt = (config.WEB_DATA_DIR / "options.json").read_text()
    assert "NaN" not in txt and "Infinity" not in txt, "NaN leaked into JSON"
    txt2 = (config.WEB_DATA_DIR / "oi.json").read_text()
    assert "NaN" not in txt2 and "Infinity" not in txt2, "NaN leaked into oi.json"
    print("range checks passed (rv_pctile 0-100, iv30 3-300, no NaN leakage)")
    print("\ntag distribution:")
    print(r["strategy"].value_counts().to_string())
    for col in ("iv30", "vrp", "straddle_edge", "exp_move", "skew", "term_slope"):
        print(f"median {col}: {r[col].median():.2f}  (n={int(r[col].notna().sum())})")
    err_syms = [s for s in chain_syms
                if isinstance(ck['chains'].get(s), dict) and 'error' in ck['chains'][s]]
    print(f"\nerrored symbols ({len(err_syms)}): {err_syms[:20]}")
    if sess is not None:
        print(f"ib error code counts: {dict(sorted(sess.err_counts.items()))}")
    print(f"\nruntime: {time.time() - t_start:.0f}s" if t_start
          else "\nruntime: n/a (assemble-only, no fetch)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
