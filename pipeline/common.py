"""Shared loaders and math for all dashboard engines.

Every engine imports from here so ATR, forward outcomes, empirical-Bayes blending
and regime classification are computed identically across signal families.
fetch_with_retry (below) is the shared transient-network-retry policy for the
pipeline's HTTP fetchers (TradingView, World Bank, ...).
"""
import json
import os
import random
import threading
import socket
import sys
import time
import urllib.error
import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config


# ---------------------------------------------------------- network fetch retry

# 2026-09-03: `socket.gaierror [Errno 8] nodename nor servname provided` (DNS
# died mid-run) propagated straight out of fetch_us_universe.py, gdp.py's World
# Bank pulls and several fetch_indices.py Nifty/Wikipedia pulls with no second
# attempt, leaving that night's tape stale in several places even though the
# outage was transient. fetch_with_retry is the one place this policy lives
# now: wrap the request-building + read/parse in a zero-arg closure and call
# it through here instead of hand-rolling another try/except/sleep loop.
FETCH_RETRIES = 4
FETCH_BACKOFF = (2, 8, 30)      # seconds, before jitter; clamps at the last entry


def _transient_fetch_error(exc) -> bool:
    """True for DNS failure, timeout, connection reset, or HTTP 5xx/429 --
    all worth a retry. False for a real rejection (4xx other than 429) or any
    non-network exception (bad JSON, a parse error) -- retrying those just
    burns the whole backoff ladder on something that will never succeed."""
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code == 429 or exc.code >= 500
    return isinstance(exc, (urllib.error.URLError, socket.gaierror,
                            socket.timeout, TimeoutError, ConnectionError,
                            OSError))


def fetch_with_retry(fn, *, retries=FETCH_RETRIES, backoff=FETCH_BACKOFF,
                      label="", is_transient=_transient_fetch_error):
    """Call fn() (no arguments -- wrap the real urlopen + read/parse in a
    closure) and return its result. Retries up to `retries` times, but ONLY
    when `is_transient(exc)` is true; anything else raises immediately, no
    retry. Each retry sleeps backoff[attempt] seconds plus up to 30% jitter
    and prints a RETRY line so the cause stays visible in cron.log --
    deliberately NOT prefixed WARN:, so a blip fully absorbed by retry does
    not inflate the warning count run_status.py surfaces on the header badge.
    A failure that survives all `retries` attempts still raises normally, and
    every caller already wraps its own step in `|| echo "WARN: ... failed"`
    (or its own per-item try/except), so that existing degrade-gracefully
    behaviour is unchanged."""
    for attempt in range(retries):
        try:
            return fn()
        except Exception as e:
            if attempt == retries - 1 or not is_transient(e):
                raise
            wait = backoff[min(attempt, len(backoff) - 1)] * (1 + random.random() * 0.3)
            tag = f"{label}: " if label else ""
            print(f"RETRY: {tag}{type(e).__name__} ({e}) — attempt "
                  f"{attempt + 2}/{retries} in {wait:.1f}s")
            time.sleep(wait)


class HardDeadline(TimeoutError):
    """A call blew its wall-clock budget and was abandoned."""


def with_deadline(fn, seconds, *, label=""):
    """Run fn() and give up after `seconds` of WALL CLOCK, whatever it is doing.

    WHY THIS EXISTS, and why a urlopen timeout is not enough. On 2026-09-04 one
    fetch_valuation run took 21,789 seconds — 97.9% of that nightly — while the
    same script wrote the same 10,621 names in 249 seconds before and after it.
    Nothing in the code was slow: profiling put the whole derive() step at 4.3s,
    scaling linearly. It was a network stall, and this project has three older
    nightlies of 120, 197 and 485 minutes with the same shape.

    The mechanism is that `urlopen(..., timeout=T)` does NOT bound name
    resolution: the timeout applies to connect and read on a socket that already
    exists, while `socket.getaddrinfo` happens first and can block essentially
    forever inside the C resolver. `socket.setdefaulttimeout` does not cover it
    either. So a DNS-layer hang sails straight past every timeout the caller
    thinks it set — which is exactly the "nodename nor servname provided" family
    of errors already littering these logs.

    The only reliable bound is an outer wall clock. fn() runs on a daemon
    thread; if the budget passes we stop waiting and raise, and the stuck thread
    is abandoned rather than joined, because a thread wedged in the resolver
    cannot be interrupted from outside. Abandoning leaks one thread per stall,
    which is the right trade against losing a night: the process is a
    short-lived batch job, and a stall is rare by construction.
    """
    box = {}

    def run():
        try:
            box["v"] = fn()
        except BaseException as e:                      # noqa: BLE001
            box["e"] = e

    t = threading.Thread(target=run, daemon=True,
                         name=f"deadline-{label or 'call'}")
    t.start()
    t.join(seconds)
    if t.is_alive():
        tag = f"{label}: " if label else ""
        raise HardDeadline(
            f"{tag}abandoned after {seconds:.0f}s wall clock — the call never "
            f"returned (a DNS-layer stall does this; urlopen timeouts do not "
            f"bound name resolution)")
    if "e" in box:
        raise box["e"]
    return box.get("v")


# ---------------------------------------------------------------- loaders

PANEL_LOCK = config.DATA_DIR / ".panel_load.lock"
_OHLCV_COLS = ("open", "high", "low", "close", "volume")


class Panel:
    """dict-like symbol -> OHLCV DataFrame, built ON DEMAND from shared arrays.

    WHY THIS IS NOT A DICT OF DATAFRAMES ANY MORE. The old load_panel() returned
    16,338 separate pandas frames and that cost 4.53 GB to carry 1.65 GB of
    actual numbers — a 2.7x structural overhead, paid per engine, on a 16 GB
    machine running three engines at once. It was the reason run_all.sh's
    parallel block had to serialise its loads, and the reason the box was
    swapping (1.19 GB of swap in use, 4.7M lifetime swapouts, measured
    2026-09-08).

    Here the tape is held ONCE as six flat numpy arrays plus per-symbol
    boundaries, and panel[sym] slices a frame out of them when asked. The slices
    are VIEWS, so building one copies nothing but the small block pandas
    consolidates; the arrays are marked read-only so an accidental write raises
    instead of silently corrupting every other symbol (verified first that no
    engine writes into a panel frame).

    A small LRU keeps the last few frames, because several engines re-read
    panel[sym] after their main loop (engine_ma's snapshot pass does it five
    times per symbol). Behaviour is a faithful dict substitute for every access
    pattern in the pipeline: [], .get(), in, len(), iteration, .keys(),
    .values(), .items() — checked across all 17 callers of load_panel().
    """

    __slots__ = ("_syms", "_pos", "_dates", "_cols", "_cache", "_lru", "_cap")

    def __init__(self, syms, pos, dates, cols, cache=8):
        self._syms = syms            # tuple of symbols, sorted
        self._pos = pos              # {symbol: (start, stop)}
        self._dates = dates          # datetime64 array, whole tape
        self._cols = cols            # {name: float array, whole tape}
        self._cache, self._lru, self._cap = {}, [], cache

    def _build(self, sym):
        a, b = self._pos[sym]
        return pd.DataFrame(
            {c: self._cols[c][a:b] for c in _OHLCV_COLS},
            index=pd.DatetimeIndex(self._dates[a:b], name="date"),
            copy=False)

    def __getitem__(self, sym):
        hit = self._cache.get(sym)
        if hit is not None:
            return hit
        df = self._build(sym)                 # raises KeyError like a dict
        self._cache[sym] = df
        self._lru.append(sym)
        if len(self._lru) > self._cap:
            self._cache.pop(self._lru.pop(0), None)
        return df

    def get(self, sym, default=None):
        return self[sym] if sym in self._pos else default

    def __contains__(self, sym):
        return sym in self._pos

    def __len__(self):
        return len(self._syms)

    def __iter__(self):
        return iter(self._syms)

    def keys(self):
        return self._syms

    def values(self):
        for s in self._syms:
            yield self[s]

    def items(self):
        # through __getitem__, so an engine that re-reads panel[sym] inside the
        # same iteration (engine_ma's snapshot pass does, five times per symbol)
        # hits the cache instead of rebuilding the frame
        for s in self._syms:
            yield s, self[s]


def _panel_from_long(long):
    """Sorted, de-duplicated flat arrays + per-symbol boundaries.

    Uses pandas' own sort. AN ARRAY-ONLY BUILD WAS TRIED AND REJECTED ON
    MEASUREMENT (2026-09-08): pulling the columns out, dropping the frame and
    then np.lexsort-ing cut the BUILD PEAK from 8.03 to 5.57 GB but tripled the
    build (5.8s -> 15.8s) and left MORE resident afterwards (3.27 vs 2.27 GB,
    allocator fragmentation). With load_panel()'s flock serialising the spike,
    the worst moment across three engines is near-identical either way — 12.6 GB
    against 12.1 — so the version that builds three times faster wins.
    """
    long = long.sort_values(["symbol", "date"], kind="stable")
    sym = long["symbol"].to_numpy()
    dte = long["date"].to_numpy()
    # keep="last" on duplicate (symbol, date), matching the old
    # df[~df.index.duplicated(keep="last")] — rows are adjacent after the sort
    if len(sym) > 1:
        dup = (sym[1:] == sym[:-1]) & (dte[1:] == dte[:-1])
        keep = np.append(~dup, True)
        if not keep.all():
            sym, dte = sym[keep], dte[keep]
            long = long[keep]
    cols = {}
    for c in _OHLCV_COLS:
        # np.array(copy=True), NOT ascontiguousarray. pandas consolidates the five
        # float columns into ONE (5, N) block, so a column is a ROW of that block
        # and already C-contiguous — ascontiguousarray hands the same buffer back,
        # the view keeps the whole source frame alive (34.4M-entry object column of
        # symbol strings included), and the "leaner" panel measured 7.68 GB against
        # the 4.53 GB it was meant to replace. Copying detaches these so that
        # `del long` actually frees the frame. This one line is the whole fix.
        a = np.array(long[c].to_numpy(dtype=float), dtype=np.float64, copy=True)
        a.flags.writeable = False          # shared: a write would hit every symbol
        cols[c] = a
    dte = np.array(dte, copy=True)
    dte.flags.writeable = False
    edges = np.flatnonzero(np.append(np.append(True, sym[1:] != sym[:-1]), True)) \
        if len(sym) else np.array([0])
    syms, pos = [], {}
    for i in range(len(edges) - 1):
        a, b = int(edges[i]), int(edges[i + 1])
        syms.append(sym[a])
        pos[sym[a]] = (a, b)
    return Panel(tuple(syms), pos, dte, cols)


def load_panel():
    """symbol -> OHLCV DataFrame (date index, sorted, open/high/low/close/volume).

    Returns a Panel (see above), not a plain dict: same access patterns, a third
    of the memory. Measured 2026-09-08 at 16,338 symbols / 34.4M bars.

    The load still takes a cross-process flock, because the BUILD is briefly
    heavier than the result: the parquet frame and the arrays are alive together
    for a moment. run_all.sh starts three engines at once and without the lock
    all three hit that at the same instant. PANEL_LOAD_LOCK=0 disables it.
    """
    use_lock = os.environ.get("PANEL_LOAD_LOCK", "1") != "0"
    fh = None
    if use_lock:
        try:
            import fcntl
            PANEL_LOCK.parent.mkdir(parents=True, exist_ok=True)
            fh = open(PANEL_LOCK, "w")
            fcntl.flock(fh, fcntl.LOCK_EX)
        except Exception:                                  # noqa: BLE001
            fh = None
    try:
        long = pd.read_parquet(config.OHLCV_PARQUET)
        long["date"] = pd.to_datetime(long["date"])
        panel = _panel_from_long(long)
        del long
        return panel
    finally:
        if fh is not None:
            try:
                import fcntl
                fcntl.flock(fh, fcntl.LOCK_UN)
                fh.close()
            except Exception:                              # noqa: BLE001
                pass


def load_benchmarks():
    long = pd.read_parquet(config.BENCHMARKS_PARQUET)
    long["date"] = pd.to_datetime(long["date"])
    out = {}
    for sym, g in long.groupby("symbol"):
        df = g.set_index("date").sort_index()[["open", "high", "low", "close", "volume"]]
        out[sym] = df[~df.index.duplicated(keep="last")]
    return out


def load_universe():
    u = pd.read_csv(config.UNIVERSE_CSV, dtype={"symbol": str})
    # 2026-11-13: a hand-added rename row ("KEEL ... (ex-Bitfarms)") duplicated a
    # ticker and uni.loc[sym] turned into a frame — ma/highlow/swing/volume all
    # crashed and stranded. Keep the first row per ticker and say so.
    dup = u["symbol"].duplicated(keep="first")
    if dup.any():
        print(f"WARN load_universe: dropped {int(dup.sum())} duplicate ticker row(s): "
              f"{sorted(set(u.loc[dup, 'symbol']))[:10]}", file=sys.stderr)
        u = u[~dup]
    return u.set_index("symbol")


def load_meta():
    return json.loads(config.META_JSON.read_text())


# ------------------------------------------------------------ session stamps

def settled_session(now=None) -> str:
    """The newest US equity session that has SETTLED, by the New York clock.

    The as_of a scanner snapshot should carry. Three fetchers used to stamp
    `datetime.now(timezone.utc)` instead — the wall clock at fetch time — and
    that is not a session: it is whatever calendar day it happened to be in
    UTC when the call went out. It only looked right because the nightly runs
    at 06:15 SGT, which is 22:15 UTC the PREVIOUS day, so the fetch date fell
    on the settled close by coincidence of the +8 offset.

    Any rebuild outside that window broke the coincidence and stamped a day
    AHEAD of the session the data describes. On 2026-09-17 a manual rebuild at
    22:32 SGT (14:32 UTC, 10:32 ET, mid-session) stamped fundamentals, valuation,
    world_cap and the two files that inherit from them "2026-09-17" while the
    newest settled close was 2026-09-16. That future date became the platform's
    reference session, and nineteen files that were perfectly current were aged
    one session behind: the header badge read "26 stale" over a current tape.

    16:00 ET is the cutoff, not the 22:00 ET publish deadline run_status uses
    for `dueSession`: a file built at 18:15 ET legitimately holds THAT day's
    close, and clamping it to the publish deadline would age the nightly's own
    output. Weekends roll back to Friday; US holidays are not modelled, so a
    holiday reads one session early — the same flagging-is-safer convention
    sessionsBehind already uses.
    """
    try:
        from zoneinfo import ZoneInfo
        ny = (now or dt.datetime.now(dt.timezone.utc)).astimezone(ZoneInfo("America/New_York"))
    except Exception:                                     # noqa: BLE001
        # no tzdata: ET is UTC-4/-5, and the 4h floor errs toward the earlier
        # (safer) session rather than stamping one that has not closed yet
        ny = (now or dt.datetime.now(dt.timezone.utc)) - dt.timedelta(hours=5)
    d = ny.date()
    if ny.hour < 16:                       # today's close has not printed yet
        d -= dt.timedelta(days=1)
    while d.weekday() >= 5:                # Sat/Sun -> Friday
        d -= dt.timedelta(days=1)
    return d.isoformat()


# ---------------------------------------------------------------- indicators

def ema(s: pd.Series, span: int) -> pd.Series:
    return s.ewm(span=span, adjust=False).mean()


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n).mean()


def atr(df: pd.DataFrame, n: int = config.ATR_N) -> pd.Series:
    """Wilder ATR."""
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"],
                    (df["high"] - pc).abs(),
                    (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1.0 / n, adjust=False).mean()


def rvol(volume: pd.Series, n: int = 20) -> pd.Series:
    """Today's volume relative to the prior n-day average."""
    return volume / volume.rolling(n).mean().shift(1)


def kaufman_er(close: pd.Series, n: int = 20) -> pd.Series:
    change = (close - close.shift(n)).abs()
    path = close.diff().abs().rolling(n).sum()
    return change / path.replace(0, np.nan)


def bb_width(close: pd.Series, n: int = 20) -> pd.Series:
    mid = close.rolling(n).mean()
    sd = close.rolling(n).std()
    return (4 * sd) / mid


def obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    return (np.sign(close.diff().fillna(0)) * volume).cumsum()


def pctile_rank(window: pd.Series, value: float) -> float:
    """Percentile (0-100) of value within window (NaNs dropped)."""
    w = window.dropna()
    if len(w) == 0 or pd.isna(value):
        return np.nan
    return float((w < value).mean() * 100)


# listing-currency per USD, from engine_fx's store. Native close×volume was
# reported as "$ value" before 2026-07-21, which made the $10M liquidity gate
# ~96x too lenient for India (INR) and ~1,480x for Korea (KRW).
#
# A MISSING RATE USED TO FALL BACK TO 1.0 SILENTLY, and that is how Sweden was
# mis-sized on the day it was added (2026-08-30): fx_series.parquet carries no
# SEK series, so the $300M market-cap floor was applied as 300M SEK ~ $31M and
# the scan kept 442 names instead of 233. Nothing errored; the market was just
# wrong by a factor of ten. So a currency that IS in the table above but absent
# from the parquet now falls through to a LIVE TradingView cross, and only
# returns 1.0 after that fails too — loudly, on stderr. 1.0 is a legitimate
# answer only for USD.
_VAL_CCY = {".NS": "INR", ".BO": "INR", ".KS": "KRW", ".KQ": "KRW",
            ".T": "JPY", ".TW": "TWD", ".TWO": "TWD", ".HK": "HKD",
            ".AS": "EUR", ".L": "GBP", ".ST": "SEK", ".TO": "CAD", ".V": "CAD",
            ".SI": "SGD",
            ".DE": "EUR", ".PA": "EUR", ".SW": "CHF",
            ".MI": "EUR", ".MC": "EUR",
            ".CO": "DKK", ".OL": "NOK", ".WA": "PLN", ".HE": "EUR",
            ".AX": "AUD", ".SS": "CNY", ".SZ": "CNY"}
_FX_LATEST = None

# Suffixes whose QUOTED PRICE is in a minor unit of the listing currency. The
# London Stock Exchange quotes in PENCE while reporting market cap in POUNDS —
# TradingView passes both through unchanged — so the same row needs two
# different divisors and a single "GBP" answer is wrong for one of them.
# Getting this backwards overstates London's dollar volume by exactly 100x
# (measured 2026-08-30: $654bn/day against a true $9.0bn).
_MINOR_UNIT = {".L": 100.0}


def usd_divisor(sym) -> float:
    """Latest ccy-per-USD rate for the symbol's listing currency (1.0 = USD)."""
    global _FX_LATEST
    s = str(sym)
    ccy = next((c for suf, c in _VAL_CCY.items() if s.endswith(suf)), None)
    if ccy is None:
        return 1.0
    if _FX_LATEST is None:
        try:
            fx = pd.read_parquet(config.DATA_DIR / "fx_series.parquet")
            _FX_LATEST = fx.sort_values("date").groupby("symbol")["value"].last().to_dict()
        except Exception:
            _FX_LATEST = {}
    rate = _FX_LATEST.get(ccy)
    if rate and rate > 0:
        return float(rate)
    return _live_fx(ccy)


_LIVE_FX = {}


def _live_fx(ccy) -> float:
    """Last-resort live cross for a currency the FX parquet does not carry.

    Cached per process. Import is deliberately lazy so common.py keeps working
    with no network and no tv_source on the path — but a silent 1.0 is never
    returned without a warning, because that is the failure that mis-sizes a
    whole market without erroring.
    """
    if ccy in _LIVE_FX:
        return _LIVE_FX[ccy]
    rate = None
    try:
        import tv_source
        got = tv_source.scan([f"FX_IDC:USD{ccy}"], columns=["close"])
        v = (got.get(f"FX_IDC:USD{ccy}") or {}).get("close")
        if v and float(v) > 0:
            rate = float(v)
    except Exception:                                  # noqa: BLE001 transport only
        pass
    if rate is None:
        print(f"  ! no FX rate for {ccy} — falling back to 1.0, which will "
              f"mis-size every {ccy} figure. Add it to engine_fx.CURRENCIES.",
              file=sys.stderr)
        rate = 1.0
    _LIVE_FX[ccy] = rate
    return rate


def price_divisor(sym) -> float:
    """Divisor for a QUOTED PRICE (not a market cap) to reach USD.

    Same as usd_divisor() except where the exchange quotes in a minor unit —
    see _MINOR_UNIT. Use this for anything derived from `close`; use
    usd_divisor() for market caps and other figures already in the major unit.
    """
    s = str(sym)
    mult = next((m for suf, m in _MINOR_UNIT.items() if s.endswith(suf)), 1.0)
    return usd_divisor(s) * mult


def avg_vol_val(df: pd.DataFrame, n: int = 20, sym=None):
    """(avg volume, avg traded value in USD) over last n bars.

    Pass `sym` so non-USD listings convert at the latest FX rate; without it
    the value stays in listing currency (legacy behavior).
    """
    tail = df.tail(n)
    av = float(tail["volume"].mean())
    val = float((tail["close"] * tail["volume"]).mean())
    if sym is not None:
        val /= price_divisor(sym)     # close x volume is a PRICE product — pence-aware
    return av, val


# ---------------------------------------------------------------- outcomes

def fwd_outcomes(df: pd.DataFrame, i: int, horizon: int, atr_val: float = None):
    """Forward stats for an entry at close of bar i (positional index).

    Returns dict(ret %, up bool, mfe_atr, mae_atr) or None if fewer than
    `horizon` bars follow. mfe/mae are signed distances from entry in ATR
    units using the highest high / lowest low of the next `horizon` bars.
    """
    if i + horizon >= len(df):
        return None
    entry = float(df["close"].iloc[i])
    if atr_val is None:
        atr_val = float(atr(df).iloc[i])
    if not np.isfinite(atr_val) or atr_val <= 0 or entry <= 0:
        return None
    win = df.iloc[i + 1: i + 1 + horizon]
    exit_px = float(win["close"].iloc[-1])
    ret = (exit_px / entry - 1) * 100
    return {
        "ret": ret,
        "up": ret > 0,
        "exit": exit_px,
        "mfe_atr": (float(win["high"].max()) - entry) / atr_val,
        "mae_atr": (float(win["low"].min()) - entry) / atr_val,
    }


class FwdOutcomes:
    """Vectorised fwd_outcomes for one symbol — same answers, ~20x the speed.

    WHY THIS EXISTS. fwd_outcomes() is called once per EVENT per HORIZON, and
    four engines walk every event in ten years of history every night:
    engine_ma, engine_chartpat, engine_volume and engine_candles were 38 of the
    60 minutes of the 2026-09-07 nightly, and profiling put almost all of it
    here rather than in the signal maths (the MA/mask half extrapolates to under
    two minutes). The cost is not the arithmetic, it is doing it through pandas:
    each call slices a DataFrame, then calls .iloc[-1], .max() and .min() on the
    slice — five pandas objects built to produce three floats.

    The window is the same shape for every event, so the three reductions are
    precomputed ONCE per symbol per horizon as numpy arrays and every event
    becomes three array lookups. Measured on a 2,000-bar symbol, 331 events x 2
    horizons: 46.4ms -> 2.3ms, and 0 of 662 results differed.

    Deliberately returns the SAME dict as fwd_outcomes(), including None for an
    event whose forward window runs off the end, so a caller swaps one for the
    other with no other change. fwd_outcomes() stays for one-off callers.
    """

    __slots__ = ("_n", "_c", "_pre")

    def __init__(self, df, horizons):
        self._c = df["close"].to_numpy(dtype=float)
        hi = df["high"].to_numpy(dtype=float)
        lo = df["low"].to_numpy(dtype=float)
        self._n = len(self._c)
        self._pre = {}
        for h in horizons:
            if h <= 0 or h >= self._n:
                self._pre[h] = None
                continue
            pad = np.full(h, np.nan)
            # rolling(h) at index i+h covers bars i+1..i+h — the forward window
            fmax = pd.Series(hi).rolling(h).max().to_numpy()
            fmin = pd.Series(lo).rolling(h).min().to_numpy()
            self._pre[h] = (np.concatenate([fmax[h:], pad]),
                            np.concatenate([fmin[h:], pad]),
                            np.concatenate([self._c[h:], pad]))

    def at(self, i: int, horizon: int, atr_val: float):
        if i + horizon >= self._n:
            return None
        pre = self._pre.get(horizon)
        if pre is None:
            return None
        entry = self._c[i]
        if not np.isfinite(atr_val) or atr_val <= 0 or entry <= 0:
            return None
        fmax, fmin, fc = pre
        exit_px = float(fc[i])
        ret = (exit_px / entry - 1) * 100
        return {
            "ret": ret,
            "up": ret > 0,
            "exit": exit_px,
            "mfe_atr": (float(fmax[i]) - entry) / atr_val,
            "mae_atr": (float(fmin[i]) - entry) / atr_val,
        }


def eb_blend(k_own: float, n_own: float, pool_rate_pct: float, m: int = config.EB_M) -> float:
    """Blend a symbol's own hit rate with the pooled base rate (both -> %)."""
    if pool_rate_pct is None or not np.isfinite(pool_rate_pct):
        return np.nan
    return float((k_own + m * pool_rate_pct / 100.0) / (n_own + m) * 100.0)


def exp_r(mfes, maes):
    """R-expectancy: median favorable excursion / |median adverse excursion| (ATR units)."""
    mfes = [x for x in mfes if np.isfinite(x)]
    maes = [x for x in maes if np.isfinite(x)]
    if not mfes or not maes:
        return np.nan
    denom = abs(float(np.median(maes)))
    if denom < 1e-9:
        return np.nan
    return float(np.median(mfes)) / denom


# ---------------------------------------------------------------- regime

def build_regime() -> pd.DataFrame:
    """Date-indexed regime frame: spx_above200, vix, vix_tercile (1-3), regime.

    risk_on  = SPY > 200-DMA and VIX in lower two rolling-1y terciles
    risk_off = SPY < 200-DMA and VIX in top tercile
    neutral  = everything else
    """
    b = load_benchmarks()
    spy, vix = b["SPY"]["close"], b["^VIX"]["close"]
    above = spy > spy.rolling(200).mean()
    vix_pct = vix.rolling(252, min_periods=100).apply(
        lambda w: (w[:-1] < w[-1]).mean() * 100, raw=True)
    tercile = pd.cut(vix_pct, [-1, 33.34, 66.67, 101], labels=[1, 2, 3]).astype("float")
    df = pd.DataFrame({"spx_above200": above, "vix": vix, "vix_tercile": tercile}).dropna()
    def cls(r):
        if r.spx_above200 and r.vix_tercile <= 2:
            return "risk_on"
        if (not r.spx_above200) and r.vix_tercile == 3:
            return "risk_off"
        return "neutral"
    df["regime"] = df.apply(cls, axis=1)
    return df


def regime_on(regime_df: pd.DataFrame, date) -> str:
    """Regime class on/at the last available date <= date."""
    sub = regime_df.loc[:date]
    return str(sub["regime"].iloc[-1]) if len(sub) else "neutral"


# ---------------------------------------------------------------- swings

def dominant_swing(df: pd.DataFrame, lookback: int = 252):
    """Dominant 1y swing: the extreme high and low of the window; direction 'up'
    if the high printed after the low (retracements act as support), else 'down'.
    Returns dict(high, low, direction, swing_pct, age_d) or None."""
    win = df.tail(lookback)
    if len(win) < 60:
        return None
    hi_pos, lo_pos = int(win["high"].values.argmax()), int(win["low"].values.argmin())
    hi, lo = float(win["high"].max()), float(win["low"].min())
    if lo <= 0 or hi <= lo:
        return None
    direction = "up" if hi_pos > lo_pos else "down"
    return {
        "high": hi, "low": lo, "direction": direction,
        "swing_pct": (hi - lo) / lo * 100,
        "age_d": len(win) - 1 - max(hi_pos, lo_pos),
    }


def fib_levels(swing: dict):
    """{ratio_pct: price}. Up-swing: retracement down from high; down-swing: up from low."""
    hi, lo = swing["high"], swing["low"]
    rng = hi - lo
    if swing["direction"] == "up":
        return {r: hi - rng * r / 100.0 for r in config.FIB_RATIOS}
    return {r: lo + rng * r / 100.0 for r in config.FIB_RATIOS}


# ---------------------------------------------------------------- output

def _clean(obj):
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        f = float(obj)
        return f if np.isfinite(f) else None
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, (pd.Timestamp, dt.date, dt.datetime)):
        return str(obj)[:10]
    return obj


def rnd(x, nd=2):
    """Round to nd decimals; NaN/inf -> None."""
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return round(f, nd) if np.isfinite(f) else None


def guarded_to_parquet(df: pd.DataFrame, path, floor: float = 0.60, **to_parquet_kw):
    """Row-count floor for whole-file rewrites of a history store (2026-09-01).

    Background: engine_fx read-modify-wrote fx_series.parquet with no floor, so
    one failed read of the store let a single day's live panel overwrite six
    years of history (wiped to 27 rows, 2026-08-31). Every writer that REWRITES
    a history store — as opposed to appending — goes through here: if the new
    frame carries fewer than `floor` of the rows already on disk, the write is
    REFUSED. The frame lands in <name>.quarantine.parquet for inspection, a
    loud WARN prints, and a RuntimeError propagates so an unguarded caller
    exits nonzero instead of silently destroying history. Callers with a
    never-raise contract (tv_ws_history.patch_india_macro) catch it as they
    catch any other write failure; the store stays untouched either way.
    """
    path = Path(path)
    if path.exists():
        try:
            import pyarrow.parquet as pq
            existing = pq.ParquetFile(path).metadata.num_rows
        except Exception:
            existing = len(pd.read_parquet(path))
        if existing > 0 and len(df) < floor * existing:
            q = path.with_name(path.stem + ".quarantine.parquet")
            df.to_parquet(q, **to_parquet_kw)
            print(f"WARN: REFUSING to overwrite {path.name}: new frame has "
                  f"{len(df):,} rows vs {existing:,} on disk (floor {floor:.0%}) "
                  f"— wrote {q.name} instead. The store is unchanged; inspect "
                  f"the quarantine before forcing anything.")
            raise RuntimeError(
                f"{path.name}: rewrite refused ({len(df):,} rows < "
                f"{floor:.0%} of {existing:,})")
    df.to_parquet(path, **to_parquet_kw)


# Cloudflare Pages REFUSES any single file over 25 MiB — the whole deploy fails,
# not just that file. Warn well before the wall so the next breach is caught here
# rather than in a publish step whose failure is easy to miss.
PAGES_MAX_BYTES = 25 * 1024 * 1024
PAGES_WARN_BYTES = int(0.85 * PAGES_MAX_BYTES)


def _compact_row(r):
    """Drop null-valued keys and write integral floats without the '.0'."""
    if not isinstance(r, dict):
        return r
    out = {}
    for k, v in r.items():
        if v is None:
            continue
        if isinstance(v, float) and v.is_integer() and abs(v) < 2 ** 53:
            v = int(v)                      # 61700.0 -> 61700; same Number in JS
        out[k] = v
    return out


def expand_columnar(payload):
    """Reverse write_json(columnar=True). No-op on a normal envelope.

    THE PYTHON SIDE NEEDS THIS TOO, and that is the whole reason it exists as a
    shared helper rather than living only in app.js: build_home.py, alerts.py and
    engine_gap.py all read these files server-side, so flipping `columnar` on a
    file without this would leave the browser fine and silently blank whatever
    Home computed from it. Keyed off `cols`, so it is safe to call on anything.
    """
    if not isinstance(payload, dict):
        return payload
    cols = payload.get("cols")
    rows = payload.get("rows")
    if not isinstance(cols, list) or not isinstance(rows, list):
        return payload
    payload["rows"] = [
        {c: v for c, v in zip(cols, a) if v is not None} if isinstance(a, list) else a
        for a in rows]
    payload.pop("cols", None)
    return payload


def write_json(path: Path, rows: list, method: str, as_of: str, extra: dict = None,
               compact: bool = False, meta_fields: list = None,
               columnar: bool = False):
    """Write a dataset. compact=True shrinks the wire form without losing data.

    OPT-IN, default False, so no existing caller changes shape. Two transforms,
    both no-ops for the front-end:
      * keys whose value is null are omitted. app.js's canonical blank check is
        `v === null || v === undefined || ...`, so a missing key reads exactly
        like a null one, and no dataset field is tested with `===`/`!==` null,
        `in`, or hasOwnProperty (verified across app.js, 2026-09-01).
      * integral floats lose the trailing ".0". JSON has ONE number type and JS
        parses 61700 and 61700.0 to the same Number, so nothing downstream can
        tell the difference.
    Reach for it when a file nears PAGES_MAX_BYTES, not by default — the saving
    comes entirely from redundancy, so it buys headroom rather than fixing a file
    that is genuinely too big.

    meta_fields NAMES THE COLUMNS THAT ARE CONSTANT PER SYMBOL, and lifts them out
    of every row into a `meta` table keyed by symbol. This is the structural fix
    for a file whose row count is a MULTIPLE of its symbol count: volume.json
    carries 4.45 event rows per symbol, so `name`, `sector` and `region` were
    written 45,329 times to describe 10,187 companies.

    columnar=True IS THE STRUCTURAL FIX WHEN THE ROW COUNT ITSELF IS THE PROBLEM.
    A row array repeats every KEY NAME once per row: volume.json spends about half
    its bytes writing the same 26 strings 46,893 times. This emits
    {"cols": [...], "rows": [[...], ...]} instead — values in column order, names
    written once. Measured on volume.json 2026-09-07: 20.50 -> 8.72 MiB, -57%,
    and 12.55 MiB projected with China's 4,988 names, which is what takes the file
    back under the Pages limit.

    It composes with compact= and meta_fields= but MOSTLY SUPERSEDES compact: a
    columnar row cannot omit a null (position IS the key), so nulls come back as
    explicit entries — 3.8% of cells on volume.json, far less than the key names
    it removes. app.js expandColumnar() reverses it at parse time, keyed off the
    presence of `cols`, so a file written either way loads identically and the
    flag can be turned on per file without a front-end change.

    The values are VERIFIED constant before being lifted — a field that varies
    across a symbol's rows raises rather than silently keeping the last one, which
    would corrupt the rows it disagreed with. app.js's loadTab() folds `meta` back
    into every row at parse time (row values win on a key collision), so every
    consumer downstream sees exactly the shape it saw before.
    """
    payload = {"as_of": str(as_of)[:10], "method": method, "rows": _clean(rows)}
    if extra:
        payload.update(_clean(extra))
    if meta_fields:
        meta, varying = {}, set()
        for r in payload["rows"]:
            if not isinstance(r, dict):
                continue
            sym = r.get("symbol")
            if sym is None:
                continue
            sig = {f: r.get(f) for f in meta_fields}
            if sym in meta and meta[sym] != sig:
                varying.add(sym)
            meta[sym] = sig
        if varying:
            raise ValueError(
                f"{path.name}: meta_fields are not constant per symbol for "
                f"{len(varying)} symbols (e.g. {sorted(varying)[:3]}). Lifting "
                "them into the meta table would silently rewrite the rows that "
                "disagree — fix the engine or narrow meta_fields.")
        drop = set(meta_fields)
        payload["rows"] = [{k: v for k, v in r.items() if k not in drop}
                           if isinstance(r, dict) else r for r in payload["rows"]]
        payload["meta"] = {s: {k: v for k, v in sig.items() if v is not None}
                           for s, sig in meta.items()}
    if compact:
        payload["rows"] = [_compact_row(r) for r in payload["rows"]]
        if "meta" in payload:
            payload["meta"] = {s: _compact_row(m) for s, m in payload["meta"].items()}
    if columnar:
        # Only a LIST of dicts can be columnar. fundamentals.json and
        # valuation.json key their rows by symbol (a dict), so this is a no-op
        # there rather than a corruption — checked, not assumed.
        rws = payload["rows"]
        if isinstance(rws, list) and rws and all(isinstance(r, dict) for r in rws):
            cols = sorted({k for r in rws for k in r})
            payload["cols"] = cols
            payload["rows"] = [[r.get(c) for c in cols] for r in rws]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, separators=(",", ":")))
    n = path.stat().st_size
    print(f"wrote {path}  rows={len(rows)}  bytes={n:,}")
    if n > PAGES_WARN_BYTES:
        lvl = "EXCEEDS" if n > PAGES_MAX_BYTES else "approaching"
        print(f"  !! {path.name} is {n/1048576:.1f} MiB — {lvl} the 25 MiB "
              f"Cloudflare Pages per-file limit. A file over the limit fails the "
              f"ENTIRE deploy, leaving the last snapshot live.")


def days_to_earnings(universe: pd.DataFrame, symbol: str, as_of) -> int | None:
    try:
        ed = universe.loc[symbol, "earnings_date"]
    except KeyError:
        return None
    if pd.isna(ed) or not str(ed).strip():
        return None
    try:
        delta = (pd.Timestamp(str(ed)) - pd.Timestamp(as_of)).days
    except ValueError:
        return None
    return int(delta) if delta >= 0 else None


def earnings_estimated(universe: pd.DataFrame, symbol: str) -> bool | None:
    """True when earnings_date is fetch_today_tv's last + 13 weeks estimate rather
    than TradingView's own next date; None otherwise, so compact rows drop it."""
    try:
        v = universe.loc[symbol, "earn_est"]
    except KeyError:
        return None
    return True if str(v).strip() in ("1", "1.0") else None
