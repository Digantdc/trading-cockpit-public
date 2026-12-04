"""Agent FX -> web/data/fx.json — currency tracker (cross-rate board + metrics rows).

Keeps data/fx_series.parquet (27 currencies as units per 1 USD, one row per FX
SESSION) current from TradingView and emits:
  - board: 27x26 cross-rate matrix (rate = quote per 1 base, chg over 1D..60M)
  - rows:  26 pairs per numeraire (USD, SGD, INR) with momentum, range, vol,
           stretch, trend, ATR and carry stats
  - blocks: per-block as-of dates (levels / ATR / carry) and the hole list

Session dating (rebuilt 2026-09-25, GAP_ANALYSIS R1/R2/R3):
  * Levels are TradingView FX_IDC DAILY BARS pulled over the anonymous chart
    websocket, filed under the session date TradingView labels the bar with
    (the bar opens ~22:00 UTC the evening before, so bar-open + 8h lands on the
    session day). Only SETTLED bars (bar-open + 24h <= now) are written. Each
    run upserts the trailing HEAL_BARS settled bars, so a missed or failed run
    heals itself on the next one. The old path filed the scanner quote under
    today_utc() at run time: a run after 08:00 SGT put session D under D+1 and
    lost D for good (68 weekdays missing by 2026-09-24).
  * No US-holiday gate: FX trades on US holidays and TradingView serves a bar
    for every weekday (checked over 1,904 sessions back to 2019-06).
  * The scanner quote is only a fallback for a leg whose websocket pull failed,
    and only in the 3 hours after a session settles, when the live quote IS
    that session's close. It is overwritten by the next run's heal.
  * Every change is counted in SESSIONS on the weekday calendar, never in rows,
    and never across a hole: if either end of a window has no print the change
    is blank and the row carries a `flag` saying why.
  * Carry reads the live 2Y (1Y where no 2Y) sovereign yields in
    data/macro_history.parquet, falling back to data/fx_yields.parquet for the
    curves macro_history does not carry (MX, BR, TH, MY, ID, PH, VN, NZ); both
    pass the shared yield_guard spike/step rule. ATR comes from
    data/fx_pairs_ohlc.parquet (refreshed by fetch_fx_swing.py). Both blocks
    blank themselves when their inputs are older than STALE_SESSIONS, so a
    frozen store can never be shown as current again.

CLI: python3 pipeline/engine_fx.py [--heal-bars N] [--no-ws]
     --heal-bars 1900 is the one-time deep backfill (2026-09-25).
"""
import argparse
import asyncio
import datetime as dt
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
import tv_source
import tv_ws_history
import yield_guard

# Home currencies (USD, SGD, INR) lead the board; the rest follow by region.
# Grouped by region so the board can band its headers. AMER leads because USD is
# the numeraire every cross triangulates through and its row is the most-read one;
# APAC follows (the home region, and the biggest block); EMEA closes.
CURRENCIES = ["USD", "CAD", "MXN", "BRL",                              # AMER
              "SGD", "INR", "JPY", "CNY", "CNH", "HKD", "KRW", "TWD",  # APAC
              "THB", "MYR", "IDR", "PHP", "VND", "PKR", "AUD", "NZD",
              "EUR", "GBP", "CHF", "SEK", "DKK", "NOK", "PLN"]        # EMEA

# Legs quoted as "ccy per 1 USD" (USDXXX) and the majors quoted the other way
# round ("USD per 1 ccy", XXXUSD — inverted after fetch).
USD_BASE_CCY = ["JPY", "CNY", "CNH", "HKD", "KRW", "TWD", "CAD", "MXN", "BRL", "PKR",
                "THB", "MYR", "IDR", "PHP", "VND", "NZD", "CHF", "SGD", "INR",
                "SEK", "DKK", "NOK", "PLN"]
USD_QUOTE_CCY = ["EUR", "GBP", "AUD"]
TV_USD_BASE = {c: f"FX_IDC:USD{c}" for c in USD_BASE_CCY}
TV_USD_QUOTE = {c: f"FX_IDC:{c}USD" for c in USD_QUOTE_CCY}
TV_LEGS = {**TV_USD_BASE, **TV_USD_QUOTE}

FX_SERIES_PARQUET = config.DATA_DIR / "fx_series.parquet"
# True-range metrics need highs and lows, which the close-only series store has
# never carried. TradingView quotes the board crosses directly (FX_IDC:BASEQUOTE),
# so ATR is computed on the REAL cross bars rather than approximated from two USD
# legs — the ratio of two daily highs is not the high of the cross.
FX_PAIRS_OHLC = config.DATA_DIR / "fx_pairs_ohlc.parquet"
# 2-year government yields per currency (fallback store; macro_history first).
FX_YIELDS = config.DATA_DIR / "fx_yields.parquet"
MACRO_HISTORY = config.DATA_DIR / "macro_history.parquet"
ATR_LEN = 14
FX_JSON = config.WEB_DATA_DIR / "fx.json"

# ---- session dating --------------------------------------------------------
BAR_SECONDS = 86400                       # a daily FX bar is open 24h
SESSION_SHIFT = dt.timedelta(hours=8)     # bar open (~22:00 UTC eve) + 8h = session day
HEAL_BARS = 20                            # trailing settled bars upserted every run
KEEP_SESSIONS = 2600                      # ~10y cap; the 60M board horizon needs 1,260
SCANNER_WINDOW_H = 3                      # scanner quote == session close only this soon after settle
STALE_SESSIONS = 5                        # ATR / carry inputs older than this are blanked
SNAP = 3                                  # >=1M windows may start up to 3 sessions earlier
WS_GAP = 0.6                              # seconds between websocket sessions (one at a time)
WS_MAX_CONSEC_ERR = 5

# Currency -> TVC country prefix for government-yield symbols (TVC:<cc><tenor>).
# EUR uses the German curve (the euro benchmark); CNH prices off the same
# onshore CGB curve as CNY (no offshore government curve on TV); PKR has no
# curve on TradingView at all and is deliberately absent (blank carry).
YIELD_CC = {
    "USD": "US", "CAD": "CA", "MXN": "MX", "BRL": "BR",
    "SGD": "SG", "INR": "IN", "JPY": "JP", "CNY": "CN", "CNH": "CN",
    "HKD": "HK", "KRW": "KR", "TWD": "TW", "THB": "TH", "MYR": "MY",
    "IDR": "ID", "PHP": "PH", "VND": "VN", "AUD": "AU", "NZD": "NZ",
    "EUR": "DE", "GBP": "GB", "CHF": "CH",
    "SEK": "SE", "DKK": "DK", "NOK": "NO", "PLN": "PL",
}
# Carry proxy is the 2y point; where a market has no 2y on TV fall back to the
# nearest tenor (1y first — MXN/MYR/IDR/NOK live there).
TENOR_LADDER = ["02Y", "01Y", "03Y", "05Y", "10Y"]

# Region of each currency — the single source of truth. The board bands its
# columns off the CURRENCIES order (already grouped); the rows table sections off
# the `region` field each row carries.
REGION = {
    "USD": "AMER", "CAD": "AMER", "MXN": "AMER", "BRL": "AMER",
    "SGD": "APAC", "INR": "APAC", "JPY": "APAC", "CNY": "APAC", "CNH": "APAC",
    "HKD": "APAC", "KRW": "APAC", "TWD": "APAC", "THB": "APAC", "MYR": "APAC",
    "IDR": "APAC", "PHP": "APAC", "VND": "APAC", "PKR": "APAC", "AUD": "APAC",
    "NZD": "APAC",
    "EUR": "EMEA", "GBP": "EMEA", "CHF": "EMEA", "SEK": "EMEA",
    "DKK": "EMEA", "NOK": "EMEA", "PLN": "EMEA",
}
REGION_ORDER = ["AMER", "APAC", "EMEA"]

# The three numeraires the table can be viewed in. Fixing ONE denominator for
# every row is what makes the table readable: with the numeraire always the
# BASE, every row reads the same way and the reciprocal duplicate disappears.
NUMERAIRES = ["USD", "SGD", "INR"]


def _row_pairs():
    out = []
    for num in NUMERAIRES:
        for reg in REGION_ORDER:
            for c in CURRENCIES:
                if REGION.get(c) != reg or c == num:
                    continue
                out.append((num, c))
    return out


ROW_PAIRS = _row_pairs()

# Board change horizons: label -> trading-session lookback.
BOARD_HORIZONS = {"1D": 1, "1W": 5, "1M": 21, "3M": 63, "6M": 126,
                  "12M": 252, "24M": 504, "36M": 756, "48M": 1008, "60M": 1260}

METHOD = (
    f"Levels are TradingView FX_IDC daily closes (interbank composite, indicative mid, not "
    f"tradeable) for {len(CURRENCIES)} currencies, filed under the FX session each bar belongs "
    "to; every run re-reads the last 20 settled sessions, so a missed run heals on the next one. "
    "All crosses are triangulated through USD (A/B = B-per-USD divided by A-per-USD), so a cross "
    "may differ a pip or two from a directly quoted rate. Changes are counted in FX sessions "
    "(Mon-Fri; 1W=5, 1M=21, 12M=252, 60M=1260), never in stored rows. A change is left BLANK, "
    "and the row says why in `flag`, when either end of the window has no print; windows of a "
    "month or longer may start up to 3 sessions earlier if the exact start day is missing. "
    "Board: rate = units of the column currency per 1 unit of the row currency. Rows: each "
    "currency vs USD, vs SGD and vs INR. chg1d/5d/1m/3m/6m = % change over 1, 5, 21, 63, 126 "
    "sessions; ytd = since the last session of last year; rng52w = where the latest rate sits "
    "in its 52-week range (0 = at the low, 100 = at the high); rv20 = annualized volatility of "
    "the last 20 one-session log returns (a return spanning a missing session is dropped), in "
    "%; z90 = distance of the latest rate from its 90-session mean in standard deviations; "
    "vs50d/vs200d = % above/below the 50- and 200-session averages; trend is 'up' when rate > "
    "SMA50 > SMA200, 'down' when rate < SMA50 < SMA200, else 'flat' (a description of the "
    "standing direction, not a forecast); spark = the last 60 closes. SWING BLOCK: atr_pct = "
    "ATR(14) as a % of the pair's own last close, computed on the pair's OWN TradingView bars "
    "(FX_IDC:BASEQUOTE, or the reciprocal - ATR% is inversion-invariant) because the ratio of "
    "two daily highs is not the high of the cross; move_atr = the 21-session move divided by "
    "that ATR. carry = the base currency's 2-year government yield minus the quote's (long the "
    "pair earns it), carry_20d = the same scaled to a 20-session hold. Yields are TVC:xx02Y "
    "(another tenor where no 2Y exists, carried as carry_tenor), read from the live sovereign "
    "curve store; one-session vendor spikes are dropped and a level that steps >=100bp in a "
    "session within the last 60 is treated as a vendor re-point, so the pre-step level is used "
    "and the row is flagged. PKR has no curve on TradingView (blank). ATR and carry blank "
    "themselves when their inputs are more than 5 sessions older than the levels; blocks.* "
    "carries each block's as-of date."
)


def sig(x, digits=5):
    """Round to `digits` significant figures via common.rnd; NaN/inf -> None."""
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(f) or f == 0:
        return None if not np.isfinite(f) else 0.0
    nd = digits - 1 - int(math.floor(math.log10(abs(f))))
    return common.rnd(f, max(0, min(nd, 10)))


# ---------------------------------------------------------------- sessions

def session_date(ts) -> pd.Timestamp:
    """TradingView FX daily-bar open (epoch s) -> the session date TV labels it
    with. The bar opens ~22:00 UTC the evening before its session."""
    d = (dt.datetime.fromtimestamp(float(ts), dt.timezone.utc) + SESSION_SHIFT).date()
    return pd.Timestamp(d)


def last_settled_session(now=None) -> pd.Timestamp:
    """Newest weekday session whose bar has closed at `now` (UTC epoch s)."""
    now = time.time() if now is None else now
    cur = (dt.datetime.fromtimestamp(now, dt.timezone.utc) + dt.timedelta(hours=2)).date()
    d = pd.Timestamp(cur) - pd.Timedelta(days=1)       # the session in progress is `cur`
    while d.dayofweek >= 5:
        d -= pd.Timedelta(days=1)
    return d


def ws_pull_sequential(symbols, n_bars, gap=WS_GAP, max_consec_err=WS_MAX_CONSEC_ERR,
                       timeout=30, retries=1, now=None):
    """Daily bars over the anonymous TV chart websocket, ONE socket at a time.
    Stops after `max_consec_err` consecutive symbol failures (the rest are
    reported failed). Returns (long df [symbol, ts, date, open, high, low,
    close, settled], failed symbols). `date` is the session date."""
    now = time.time() if now is None else now
    rows, failed, consec = [], [], 0
    symbols = list(dict.fromkeys(symbols))
    for i, sym in enumerate(symbols):
        if consec >= max_consec_err:
            print(f"WARN ws: {consec} consecutive failures — stopping, "
                  f"{len(symbols) - i} symbols not attempted")
            failed.extend(symbols[i:])
            break
        bars = {}
        for _ in range(retries + 1):
            try:
                bars = asyncio.run(asyncio.wait_for(
                    tv_ws_history._ws_pull(sym, n_bars), timeout=timeout))
            except Exception as e:                       # noqa: BLE001 transport
                print(f"  ws {sym}: {type(e).__name__} {str(e)[:80]}")
                bars = {}
            if bars:
                break
            time.sleep(gap)
        if not bars:
            consec += 1
            failed.append(sym)
        else:
            consec = 0
            for ts, v in bars.items():
                rows.append({"symbol": sym, "ts": float(ts), "date": session_date(ts),
                             "open": float(v[1]), "high": float(v[2]),
                             "low": float(v[3]), "close": float(v[4]),
                             "settled": float(ts) + BAR_SECONDS <= now})
        time.sleep(gap)
    df = pd.DataFrame(rows, columns=["symbol", "ts", "date", "open", "high", "low",
                                     "close", "settled"])
    if not df.empty:
        df = (df.drop_duplicates(["symbol", "date"], keep="last")
                .sort_values(["symbol", "date"]).reset_index(drop=True))
    return df, failed


# ---------------------------------------------------------------- fetch

def load_stored():
    """Persisted history layer: raw observations (NaN where no print)."""
    if not FX_SERIES_PARQUET.exists():
        return pd.DataFrame()
    long = pd.read_parquet(FX_SERIES_PARQUET)
    wide = long.pivot(index="date", columns="symbol", values="value").sort_index()
    wide.index = pd.to_datetime(wide.index).normalize()
    return wide[[c for c in CURRENCIES if c in wide.columns]]


def fetch_ws_legs(n_bars):
    """Settled FX_IDC daily closes for the 26 USD legs, as ccy-per-USD wide by
    session date. Returns (wide, failed_ccys)."""
    inv = {v: k for k, v in TV_LEGS.items()}
    df, failed = ws_pull_sequential(list(TV_LEGS.values()), n_bars)
    failed_ccy = [inv[s] for s in failed]
    if df.empty:
        return pd.DataFrame(), failed_ccy
    df = df[df["settled"]]
    df = df.assign(ccy=df["symbol"].map(inv))
    df["value"] = np.where(df["ccy"].isin(USD_QUOTE_CCY), 1.0 / df["close"], df["close"])
    wide = df.pivot(index="date", columns="ccy", values="value").sort_index()
    return wide, failed_ccy


def fetch_tv_today(ccys=None):
    """TradingView scanner quote (ccy per USD) for the given legs (default all 26)."""
    want = {c: s for c, s in TV_LEGS.items() if ccys is None or c in ccys}
    quotes, missing = tv_source.live_closes(want, "FX")
    return {c: (1.0 / v if c in TV_USD_QUOTE else v)
            for c, v in quotes.items()}, missing


def build_wide(heal_bars=HEAL_BARS, use_ws=True, now=None):
    """stored parquet, upserted with the trailing settled websocket bars (ws
    wins every cell it carries); scanner fallback only for failed legs inside
    the post-settle window. Returns (raw obs wide, legs info)."""
    now = time.time() if now is None else now
    stored = load_stored()
    ws_wide, failed = (fetch_ws_legs(heal_bars) if use_ws
                       else (pd.DataFrame(), [c for c in TV_LEGS]))
    frames = [f for f in (ws_wide, stored) if not f.empty]
    assert frames, "no FX history at all: parquet missing and websocket failed"
    wide = ws_wide.combine_first(stored) if not ws_wide.empty else stored.copy()

    src = {c: ("ws" if c not in failed else "store") for c in TV_LEGS}
    settled = last_settled_session(now)
    close_ts = (settled + pd.Timedelta(hours=22)).tz_localize("UTC").timestamp()
    if failed and 0 <= now - close_ts < SCANNER_WINDOW_H * 3600:
        quotes, _miss = fetch_tv_today(failed)
        for c, v in quotes.items():
            if v and v > 0:
                wide.loc[settled, c] = v
                src[c] = "scanner"
    elif failed:
        print(f"WARN legs without a websocket bar and outside the scanner window: {failed}")

    wide = wide[wide.index.dayofweek < 5]                 # FX has no weekend session
    wide = wide[wide.index <= settled]                    # never an unsettled session
    wide = wide.sort_index().tail(KEEP_SESSIONS)
    wide["USD"] = 1.0
    print(f"layers: stored {len(stored)}d | ws {len(ws_wide)}d x "
          f"{ws_wide.shape[1] if not ws_wide.empty else 0} legs"
          f"{f' (failed {failed})' if failed else ''} | "
          f"scanner {[c for c, s in src.items() if s == 'scanner'] or 'unused'}")
    return wide[[c for c in CURRENCIES if c in wide.columns]], {"src": src, "failed": failed}


def sanity_check(wide):
    last = wide.ffill().iloc[-1]
    usdinr = last["INR"] / last["USD"]
    usdjpy = last["JPY"] / last["USD"]
    usdsgd = last["SGD"] / last["USD"]
    eurusd = last["USD"] / last["EUR"]
    assert 80 <= usdinr <= 110, f"USD/INR out of range: {usdinr}"
    assert 120 <= usdjpy <= 200, f"USD/JPY out of range: {usdjpy}"
    assert 1.2 <= usdsgd <= 1.5, f"USD/SGD out of range: {usdsgd}"
    assert 0.9 <= eurusd <= 1.3, f"EUR/USD out of range: {eurusd}"
    return usdinr, usdjpy, usdsgd, eurusd


def save_series(wide):
    """Whole-store rewrite of RAW observations only (no forward-filled cells:
    a filled cell is indistinguishable from a real print once saved)."""
    idx = wide.index.name or "index"
    long = (wide.reset_index().melt(id_vars=idx, var_name="symbol", value_name="value")
            .rename(columns={idx: "date"}).dropna())
    long = long[["symbol", "date", "value"]].sort_values(["symbol", "date"])
    FX_SERIES_PARQUET.parent.mkdir(parents=True, exist_ok=True)
    # Row-count floor (2026-09-01): one failed read of the store once let a
    # single day's panel wipe six years of history.
    common.guarded_to_parquet(long, FX_SERIES_PARQUET, index=False)
    print(f"wrote {FX_SERIES_PARQUET}  rows={len(long):,}")


# ---------------------------------------------------------------- calendar

def session_frame(wide):
    """Reindex raw obs onto the full weekday calendar (TradingView serves a bar
    for every weekday), ending at the newest session at least half the legs
    printed. Returns (obs on calendar, holes = sessions with no print at all)."""
    counts = wide.drop(columns="USD").notna().sum(axis=1)
    last = counts[counts >= 0.5 * (wide.shape[1] - 1)].index.max()
    cal = pd.bdate_range(wide.index.min(), last)
    obs = wide.reindex(cal)
    obs.loc[:, "USD"] = 1.0
    none = obs.drop(columns="USD").isna().all(axis=1)
    holes = list(obs.index[none])
    obs.loc[none, "USD"] = np.nan
    return obs, holes


def cross(frame, base, quote):
    """Series: units of `quote` per 1 `base`."""
    return frame[quote] / frame[base]


def chg_sessions(s, n, snap=0):
    """% change over n SESSIONS on the calendar-indexed obs series `s`.
    Returns (value, reason). Blank when the end has no print (stale leg) or the
    start has none (hole) — windows >= 1M may slide the start back `snap`
    sessions to the nearest print."""
    if len(s) <= n:
        return None, None
    end = s.iloc[-1]
    if not np.isfinite(end):
        return None, "stale"
    i0 = len(s) - 1 - n
    for k in range(snap + 1):
        if i0 - k < 0:
            break
        v0 = s.iloc[i0 - k]
        if np.isfinite(v0) and v0 > 0:
            return common.rnd((float(end) / float(v0) - 1) * 100, 2), None
    return None, f"no print {s.index[i0].date()}"


def build_board(obs):
    matrix = {}
    for b in CURRENCIES:
        row = {}
        for q in CURRENCIES:
            if q == b:
                continue
            s = cross(obs, b, q)
            last = s.dropna()
            chg = {h: chg_sessions(s, n, 0 if n <= 5 else SNAP)[0]
                   for h, n in BOARD_HORIZONS.items()}
            row[q] = {"rate": sig(last.iloc[-1], 5) if len(last) else None, "chg": chg}
        matrix[b] = row
    return {"codes": CURRENCIES, "horizons": list(BOARD_HORIZONS),
            "matrix": matrix}


def ytd_change(s):
    """Since the last print of the previous calendar year (blank if that print
    is more than 5 sessions before year-end, or the leg is stale)."""
    if not np.isfinite(s.iloc[-1]):
        return None
    last_date = s.index[-1]
    prior = s[s.index.year < last_date.year]
    pv = prior.dropna()
    if pv.empty or len(prior) - 1 - prior.index.get_loc(pv.index[-1]) > 5:
        return None
    return common.rnd((float(s.iloc[-1]) / float(pv.iloc[-1]) - 1) * 100, 2)


# ---------------------------------------------------------------- swing inputs

def load_pair_bars() -> dict:
    """FX_IDC:BASEQUOTE -> OHLC frame, for the true-range metrics."""
    if not FX_PAIRS_OHLC.exists():
        return {}
    df = pd.read_parquet(FX_PAIRS_OHLC)
    df["date"] = pd.to_datetime(df["date"])
    return {k.split(":")[-1]: g.sort_values("date")
            for k, g in df.groupby("symbol")}


CURVE_DEV = 1.0      # pp: carry-tenor minus 5Y spread this far from its norm = bad print
CURVE_BASE = (310, 60)  # baseline window: sessions 310..60 before the latest


def _curve_ok(spread, when, base):
    return (base is None or when not in spread.index
            or abs(float(spread.loc[when]) - base) < CURVE_DEV)


def _guarded_level(s, ref=None):
    """Latest trustworthy yield from a date-indexed series, through the shared
    yield_guard rule (spike / step), then a CURVE check against `ref` (the same
    country's 5Y): the carry-tenor minus 5Y spread has never moved more than
    ~0.55pp off its trailing median on a real curve (US/SG/IN/JP/KR/DE since
    2024), while TW02Y's re-point put it 2.9pp off (2Y 4.50 over 5Y 1.84).
    A print that breaks the curve is walked back to the newest consistent one.
    Returns (level, as_of Timestamp, note or None)."""
    s = yield_guard.despike(s.dropna().sort_index())
    if s.empty:
        return None, None, None
    lvl, asof, note = float(s.iloc[-1]), s.index[-1], None
    step = yield_guard.recent_step(s)
    if step is not None:
        before = s[s.index < pd.Timestamp(step["date"])]
        if not before.empty:
            lvl, asof = float(before.iloc[-1]), before.index[-1]
            note = yield_guard.note(step, "carry uses the level before it")
    if ref is not None:
        r = yield_guard.despike(ref.dropna().sort_index())
        spread = (s - r).dropna()
        hist = spread.iloc[-CURVE_BASE[0]:-CURVE_BASE[1]]
        base = float(hist.median()) if len(hist) >= 60 else None
        if not _curve_ok(spread, asof, base):
            ok = [d for d in spread.index if d <= asof and _curve_ok(spread, d, base)]
            bad = float(spread.loc[asof])
            if ok:
                lvl, asof = float(s.loc[ok[-1]]), ok[-1]
            else:
                return None, None, None
            note = (f"curve check: carry tenor minus 5Y = {bad:+.2f}pp vs a norm of "
                    f"{base:+.2f}pp - a vendor bad print, not a market move; carry uses "
                    f"the {asof.date()} level")
    return lvl, asof, note


def load_yields(upto=None) -> dict:
    """currency -> {y, tenor, as_of, src, note}. Live sovereign curves from
    macro_history first; fx_yields (fetch_fx_swing) for curves it lacks or
    when it is fresher. Both through the yield_guard spike/step rule and the
    2Y-5Y curve check. `upto` (the levels session) drops later prints, so carry
    is never dated after the FX levels it sits beside (macro_history carries
    the in-progress bar)."""
    mh = {}
    if MACRO_HISTORY.exists():
        import pyarrow.dataset as pads
        want = [f"TVC:{cc}{t}" for cc in set(YIELD_CC.values()) for t in TENOR_LADDER]
        t = (pads.dataset(MACRO_HISTORY)
             .to_table(filter=pads.field("symbol").isin(want)).to_pandas())
        t["date"] = pd.to_datetime(t["date"]).dt.normalize()
        if upto is not None:
            t = t[t["date"] <= pd.Timestamp(upto)]
        mh = {k: g.set_index("date")["close"].sort_index() for k, g in t.groupby("symbol")}
    fy = {}
    if FX_YIELDS.exists():
        y = pd.read_parquet(FX_YIELDS)
        y["date"] = pd.to_datetime(y["date"]).dt.normalize()
        if upto is not None:
            y = y[y["date"] <= pd.Timestamp(upto)]
        fy = {c: g for c, g in y.groupby("ccy")}

    out = {}
    for ccy, cc in YIELD_CC.items():
        cands = []
        ref5 = mh.get(f"TVC:{cc}05Y")
        for t in TENOR_LADDER:
            s = mh.get(f"TVC:{cc}{t}")
            if s is not None and len(s.dropna()):
                cands.append(("macro_history", t, s, ref5 if t != "05Y" else None))
                break
        g = fy.get(ccy)
        if g is not None and len(g):
            ft = str(g["tenor"].iloc[-1])
            cands.append(("fx_yields", ft,
                          g[g["tenor"] == ft].set_index("date")["yld"],
                          ref5 if ft != "05Y" else None))
        best = None
        for srcname, tenor, s, ref in cands:
            lvl, asof, note = _guarded_level(s, ref)
            if lvl is None:
                continue
            # prefer the fresher source; macro_history wins a tie (checked first)
            if best is None or asof > best["as_of"]:
                best = {"y": lvl, "tenor": tenor, "as_of": asof, "src": srcname, "note": note}
        if best:
            out[ccy] = best
    return out


def atr_pct_for(bars: pd.DataFrame | None):
    """ATR(14) as a % of the pair's own last close, and the bars' last date."""
    if bars is None or len(bars) < ATR_LEN + 1:
        return None, None
    h, l, c = bars["high"], bars["low"], bars["close"].shift(1)
    tr = pd.concat([h - l, (h - c).abs(), (l - c).abs()], axis=1).max(axis=1)
    a = tr.rolling(ATR_LEN).mean().iloc[-1]
    last = float(bars["close"].iloc[-1])
    if not (pd.notna(a) and last):
        return None, None
    return common.rnd(float(a) / last * 100.0, 2), bars["date"].iloc[-1]


def sessions_between(a, b) -> int:
    """Weekday sessions after date a up to and including date b."""
    if a is None or b is None:
        return 10 ** 6
    return int(np.busday_count(pd.Timestamp(a).date() + dt.timedelta(days=1),
                               pd.Timestamp(b).date() + dt.timedelta(days=1)))


def build_row(obs, base, quote, bars=None, ylds=None):
    s = cross(obs, base, quote)                       # calendar-indexed, NaN = no print
    s_obs = s.dropna()
    lev = s.ffill(limit=3).dropna()                   # levels only; never for changes
    last = float(s_obs.iloc[-1])
    last_date = s_obs.index[-1]
    session = obs.index[-1]
    flags = []
    if last_date < session:
        flags.append(f"stale: last print {last_date.date()}")

    w52 = lev.tail(252)
    lo, hi = float(w52.min()), float(w52.max())
    rng52w = common.rnd((last - lo) / (hi - lo) * 100, 1) if hi > lo else None

    # one-session log returns; a return spanning a missing session is NaN and dropped
    logret = np.log(s / s.shift(1)).iloc[-20:].dropna()
    rv20 = (common.rnd(float(logret.std(ddof=1)) * math.sqrt(252) * 100, 2)
            if len(logret) >= 15 else None)

    w90 = lev.tail(90)
    mu, sd = float(w90.mean()), float(w90.std(ddof=1))
    z90 = common.rnd((last - mu) / sd, 2) if sd > 0 else None

    sma50 = float(lev.tail(50).mean()) if len(lev) >= 50 else np.nan
    sma200 = float(lev.tail(200).mean()) if len(lev) >= 200 else np.nan
    vs50d = common.rnd((last / sma50 - 1) * 100, 2) if np.isfinite(sma50) else None
    vs200d = common.rnd((last / sma200 - 1) * 100, 2) if np.isfinite(sma200) else None

    if np.isfinite(sma50) and np.isfinite(sma200) and last > sma50 > sma200:
        trend = "up"
    elif np.isfinite(sma50) and np.isfinite(sma200) and last < sma50 < sma200:
        trend = "down"
    else:
        trend = "flat"

    chg = {}
    for key, n in (("chg1d", 1), ("chg5d", 5), ("chg1m", 21), ("chg3m", 63), ("chg6m", 126)):
        v, why = chg_sessions(s, n, 0 if n <= 5 else SNAP)
        chg[key] = v
        if why and why != "stale":
            flags.append(f"{key} blank: {why}")

    # ---- swing block: a movement unit, and the cost of holding -------------
    # A handful of crosses are not quoted directly on TradingView in this
    # direction; ATR as a PERCENT is invariant under inversion, so the
    # reciprocal pair's bars give the same figure.
    bk = (bars or {})
    pb = bk.get(f"{base}{quote}")
    if pb is None:
        pb = bk.get(f"{quote}{base}")
    atrp, atr_asof = atr_pct_for(pb)
    if atrp is not None and sessions_between(atr_asof, session) > STALE_SESSIONS:
        flags.append(f"ATR blank: pair bars end {atr_asof.date()}")
        atrp = None
    chg1m = chg["chg1m"]
    move_atr = (common.rnd(chg1m / atrp, 1)
                if (atrp and chg1m is not None and atrp > 0) else None)

    # Carry: long the BASE of a pair is long base rates and short quote rates.
    yb, yq = (ylds or {}).get(base), (ylds or {}).get(quote)
    carry = carry_20d = tenor = carry_asof = None
    if yb and yq:
        carry_asof = min(yb["as_of"], yq["as_of"])
        if sessions_between(carry_asof, session) > STALE_SESSIONS:
            flags.append(f"carry blank: yield data ends {carry_asof.date()}")
        else:
            carry = common.rnd(yb["y"] - yq["y"], 2)       # annualised %
            # worth over a 20-session hold — comparable to chg1m beside it
            carry_20d = common.rnd(carry * 20.0 / 252.0, 2)
            tenor = yb["tenor"] if yb["tenor"] == yq["tenor"] else f"{yb['tenor']}/{yq['tenor']}"
            for c, y in ((base, yb), (quote, yq)):
                if y.get("note"):
                    flags.append(f"{c} yield: {y['note']}")

    return {
        "pair": f"{base}/{quote}", "base": base, "quote": quote,
        "last": sig(last, 5),
        "chg1d": chg["chg1d"], "chg5d": chg["chg5d"],
        "chg1m": chg1m, "chg3m": chg["chg3m"],
        "chg6m": chg["chg6m"], "ytd": ytd_change(s),
        "rng52w": rng52w, "rv20": rv20, "z90": z90,
        "atr_pct": atrp, "move_atr": move_atr,
        "carry": carry, "carry_20d": carry_20d, "carry_tenor": tenor,
        "vs50d": vs50d, "vs200d": vs200d, "trend": trend,
        "spark": [sig(v, 5) for v in lev.tail(60)],
        "last_date": str(last_date.date()),
        "atr_as_of": str(atr_asof.date()) if atrp is not None and atr_asof is not None else None,
        "carry_as_of": str(carry_asof.date()) if carry is not None else None,
        "flag": "; ".join(flags) if flags else None,
    }


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--heal-bars", type=int, default=HEAL_BARS,
                    help="settled websocket bars to upsert (1900 = deep backfill)")
    ap.add_argument("--no-ws", action="store_true", help="skip the websocket heal")
    args = ap.parse_args()
    t0 = time.time()
    wide, legs = build_wide(args.heal_bars, use_ws=not args.no_ws)
    print(f"merged {wide.shape[0]} sessions x {wide.shape[1]} currencies "
          f"({wide.index[0].date()} .. {wide.index[-1].date()})")

    missing = [c for c in CURRENCIES if c not in wide.columns]
    assert not missing, f"missing currencies after fetch: {missing}"

    usdinr, usdjpy, usdsgd, eurusd = sanity_check(wide)
    save_series(wide)

    obs, holes = session_frame(wide)
    session = obs.index[-1]
    recent_holes = [str(d.date()) for d in holes if d >= session - pd.Timedelta(days=90)]
    if recent_holes:
        print(f"WARN sessions with no FX print at all in the last 90 days: {recent_holes}")
    stale_legs = {c: str(obs[c].last_valid_index().date()) for c in CURRENCIES
                  if c != "USD" and obs[c].last_valid_index() < session}

    board = build_board(obs)
    bars, ylds = load_pair_bars(), load_yields(upto=session)
    print(f"swing layer: OHLC for {len(bars)} pairs | yields for {len(ylds)} currencies")
    rows = []
    for b, q in ROW_PAIRS:
        r = build_row(obs, b, q, bars, ylds)
        # the numeraire is always the base, so the row is about the QUOTE
        r["num"] = b
        r["subject"] = q
        r["region"] = REGION.get(q)
        rows.append(r)
    as_of = str(session.date())

    atr_dates = [r["atr_as_of"] for r in rows if r["atr_as_of"]]
    carry_dates = [r["carry_as_of"] for r in rows if r["carry_as_of"]]
    blocks = {
        "levels": {"as_of": as_of, "source": "TradingView FX_IDC daily bars (settled, session-dated)",
                   "legs_src": legs["src"], "stale_legs": stale_legs,
                   "holes_90d": recent_holes},
        "atr": {"as_of": max(atr_dates) if atr_dates else None,
                "oldest": min(atr_dates) if atr_dates else None,
                "n_blank": sum(r["atr_pct"] is None for r in rows),
                "source": "data/fx_pairs_ohlc.parquet (fetch_fx_swing.py)"},
        "carry": {"as_of": max(carry_dates) if carry_dates else None,
                  "oldest": min(carry_dates) if carry_dates else None,
                  "n_blank": sum(r["carry"] is None for r in rows),
                  "yields": {c: {"y": round(v["y"], 3), "tenor": v["tenor"],
                                 "as_of": str(v["as_of"].date()), "src": v["src"],
                                 **({"note": v["note"]} if v["note"] else {})}
                             for c, v in sorted(ylds.items())}},
    }
    common.write_json(FX_JSON, rows, METHOD, as_of,
                      extra={"board": board, "blocks": blocks,
                             "n_currencies": len(CURRENCIES),
                             "rows_per_view": len(CURRENCIES) - 1})

    # ------------------------------------------------------------ QC
    payload = json.load(open(FX_JSON))                       # valid JSON round-trip
    m = payload["board"]["matrix"]
    n_cells = sum(len(v) for v in m.values())
    N = len(CURRENCIES)
    assert len(payload["board"]["codes"]) == N
    assert len(m) == N and n_cells == N * (N - 1), f"board {len(m)} bases / {n_cells} cells"
    assert all(len(v) == N - 1 for v in m.values())
    assert all(set(c["chg"]) == set(BOARD_HORIZONS)          # every horizon present
               for row in m.values() for c in row.values())
    null60 = [(b, q) for b, row in m.items() for q, c in row.items()
              if c["chg"]["60M"] is None and b not in stale_legs and q not in stale_legs]
    assert not null60, f"60M horizon has nulls on fresh legs: {null60[:5]}"
    assert len(payload["rows"]) == len(ROW_PAIRS), len(payload["rows"])
    assert all(r["last"] is not None for r in payload["rows"]), "null last in rows"
    assert all(len(r["spark"]) == 60 for r in payload["rows"])

    n_flag = sum(1 for r in payload["rows"] if r.get("flag"))
    print(f"\nQC OK: board {N}x{N - 1} ({n_cells} cells), rows={len(payload['rows'])}, "
          f"flagged rows={n_flag}, stale legs={stale_legs or 'none'}")
    print(f"blocks: levels {as_of} | atr {blocks['atr']['oldest']}..{blocks['atr']['as_of']} "
          f"(blank {blocks['atr']['n_blank']}) | carry {blocks['carry']['oldest']}.."
          f"{blocks['carry']['as_of']} (blank {blocks['carry']['n_blank']})")
    print(f"sanity: USD/INR={usdinr:.3f}  USD/JPY={usdjpy:.2f}  "
          f"USD/SGD={usdsgd:.4f}  EUR/USD={eurusd:.4f}")
    print("\nsample rows:")
    for pair in ("USD/SGD", "USD/INR", "SGD/INR", "USD/KRW", "USD/JPY"):
        r = next(x for x in payload["rows"] if x["pair"] == pair)
        print(" ", json.dumps({k: v for k, v in r.items() if k != "spark"}))
    print(f"\nruntime {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
