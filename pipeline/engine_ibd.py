"""IBD email tracker — did Investor's Business Daily call real moves?

Reads the curated email log (data/ibd_emails.json) and scores every stock IBD
flagged, in both directions:

  BASES AND BREAKOUTS  -> a bullish call. Scored long.
  BREAKDOWNS           -> a bearish call. Scored short (a falling stock = a win).

Anchoring rule (no lookahead): performance is measured from the close of the
FIRST SESSION ON OR AFTER the email date — the first price a reader could
actually act on. The email itself describes the *previous* session (`action_date`
in the source file), so that session's close is carried separately as
`signal_close`, and the gap between the two is reported as `entry_slip_pct` —
how much of the move was already gone before the email landed.

Horizons are the ones asked for: weeks 1-4 = 5 / 10 / 15 / 20 trading sessions
after entry. A horizon that has not elapsed yet is null, never zero.

Outputs web/data/ibd.json — one row per (email x symbol), plus a `scoreboard`
envelope block holding the aggregate hit rates that answer the actual question.

History: S&P 500 names come from data/ohlcv.parquet; everything else from
data/ibd_ohlcv.parquet (see ibd_history.py, IBKR-sourced).
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
import config
import ibd_history

OUT = config.WEB_DATA_DIR / "ibd.json"
EMAILS_JSON = config.DATA_DIR / "ibd_emails.json"
WEEK = 5                                  # trading sessions per "week"
HORIZONS = {"w1": 5, "w2": 10, "w3": 15, "w4": 20}
BENCH = "SPY"
SELL_RULE = -7.0                          # IBD's 7% loss rule, % below entry
BUY_ZONE_PCT = 5.0                        # IBD's 5% buy range above the buy point
NOW_MIN_SESSIONS = 5                      # min age for a call to enter the "now" scoreboard
# Noise band for the working/failed split. A call inside +/- (ATR% x mult) of
# unchanged has not moved further than a fraction of the stock's own typical day,
# so it is graded "flat" rather than being pushed to a side by rounding. The
# floor and cap keep a dead-quiet utility and a 12%-ATR biotech both sane.
FLAT_ATR_MULT = 0.5
FLAT_MIN_PCT = 0.5
FLAT_MAX_PCT = 3.0
MIN_BARS = 300                            # depth the IBKR store needs to be preferred
                                          # (200-SMA + 252-session 52w range + margin)

# GICS sector -> SPDR sector ETF, for a SECTOR-RELATIVE alpha alongside the SPY
# one. Stricter than SPY: IBD's calls cluster in whatever sector is leading, so a
# name can beat the market yet lag its own group — sector alpha strips the sector
# beta and isolates the actual stock pick. Series come from benchmarks.parquet
# (all 11 present, same calendar as SPY).
SECTOR_ETF = {
    "Information Technology": "XLK", "Financials": "XLF", "Health Care": "XLV",
    "Energy": "XLE", "Industrials": "XLI", "Consumer Discretionary": "XLY",
    "Consumer Staples": "XLP", "Utilities": "XLU", "Real Estate": "XLRE",
    "Materials": "XLB", "Communication Services": "XLC",
}

# GICS sectors for the IBD names that are NOT in data/universe.csv. Assigned by
# hand rather than mapped from TradingView's taxonomy: TV's scheme does not map
# one-to-one onto GICS (its "Finance" holds both Financials and Real Estate —
# DLR and EQIX are REITs — its "Utilities" holds TRGP, which is Energy, and its
# "Producer Manufacturing" splits across Industrials and Consumer Discretionary).
# Universe rows always win; this only fills the gaps, so the sector column and
# the shared sector filter stay on one taxonomy across every tab.
IBD_GICS = {
    "AGX": "Industrials", "ALAB": "Information Technology", "ALHC": "Health Care",
    "ANAB": "Health Care", "AXS": "Financials", "AZZ": "Industrials",
    "BCS": "Financials", "BURL": "Consumer Discretionary",
    "CAVA": "Consumer Discretionary", "CCEP": "Consumer Staples", "CM": "Financials",
    "CRS": "Materials",                       # specialty alloys -> Metals & Mining
    "CVE": "Energy", "DGII": "Information Technology",
    "DLO": "Financials", "ENS": "Industrials", "EZPW": "Financials",
    "FBK": "Financials", "FSS": "Industrials", "FTI": "Energy", "HALO": "Health Care",
    "HEI": "Industrials", "HG": "Financials", "JAZZ": "Health Care",
    "KB": "Financials", "LGND": "Health Care", "LINC": "Consumer Discretionary",
    "LPG": "Energy",                          # LPG shipping -> Oil & Gas Storage & Transport
    "MPLT": "Health Care", "MTCH": "Communication Services",
    "MUSA": "Consumer Discretionary",
    "NMM": "Industrials",                     # dry bulk / tanker fleet -> Marine Transportation
    "NVS": "Health Care",
    "OOMA": "Communication Services", "ORKA": "Health Care", "OUT": "Real Estate",
    "PVLA": "Health Care", "RBC": "Industrials", "RSI": "Consumer Discretionary",
    "SEI": "Energy",
    "SITM": "Information Technology", "SKWD": "Financials",
    "TECK": "Materials", "TILE": "Industrials",
    "TSEM": "Information Technology", "TWLO": "Information Technology",
    "UBS": "Financials", "WDFC": "Consumer Staples", "WTTR": "Energy",
}
INDUSTRY_JSON = config.DATA_DIR / "ibd_sectors.json"   # TV industry labels, cached


def sector_lookup() -> tuple[dict, dict]:
    """({symbol: GICS sector}, {symbol: industry}) for every IBD name.

    Sector: universe.csv (authoritative GICS) first, then IBD_GICS. Industry is
    TradingView's finer label, cached by ibd_history.fetch_industries() — it is
    display-only, so a missing cache just means blank cells.
    """
    sectors, industries = dict(IBD_GICS), {}
    try:
        u = common.load_universe()
        for sym in ibd_history.ibd_symbols():
            if sym in u.index and isinstance(u.loc[sym, "sector"], str):
                sectors[sym] = u.loc[sym, "sector"]
                ind = u.loc[sym, "industry"]
                if isinstance(ind, str):
                    industries[sym] = ind
    except Exception as e:  # noqa: BLE001 — universe is a nice-to-have here
        print(f"universe sectors unavailable: {e}")
    if INDUSTRY_JSON.exists():
        for sym, ind in json.loads(INDUSTRY_JSON.read_text()).items():
            industries.setdefault(sym, ind)
    return sectors, industries


# ------------------------------------------------------------------ history

def build_history():
    """{symbol: DataFrame(date, open, high, low, close, volume)} for every IBD name.

    common.load_panel() hands back date-indexed frames; this engine works on a
    positional `date` column so it can index sessions arithmetically.
    """
    syms = set(ibd_history.ibd_symbols())
    frames = {}

    for sym, df in common.load_panel().items():
        if sym in syms:
            frames[sym] = df.reset_index().sort_values("date").reset_index(drop=True)

    # The IBKR store covers ALL IBD names on one ADJUSTED_LAST basis and has no
    # session holes, so it is preferred wherever it is deep enough to carry every
    # metric here (200-SMA and the 252-session 52-week range). The main parquet
    # is the fallback — it reaches back 10 years but is missing 2026-07-16 for
    # most US names, which would otherwise split this tab across two calendars.
    extra = ibd_history.load_store()
    if len(extra):
        for sym, g in extra[extra["symbol"].isin(syms)].groupby("symbol"):
            g = g.sort_values("date").reset_index(drop=True)
            # ...but a deeper store that has STOPPED UPDATING must never win.
            # The IBKR store only refreshes when the options/IBD job runs, so it
            # can sit days behind the nightly panel; preferring it then scores
            # every affected name off a stale last close (INTC read 90.20 vs the
            # panel's 98.95 on 2026-08-05, four sessions behind). Depth decides
            # only among sources that are equally current.
            cur = frames.get(sym)
            if cur is None:
                frames[sym] = g
            elif len(g) >= MIN_BARS and g["date"].iloc[-1] >= cur["date"].iloc[-1]:
                frames[sym] = g
    return frames


def bench_series():
    """SPY closes, preferring the IBD store's copy but never a STALE one.

    The shared benchmarks.parquet is missing 2026-07-16; using it alone would
    compute every alpha against a benchmark that skipped a session the stocks
    did not. But the store only refreshes when the IBD/options job runs, so it
    drifts behind the nightly panel — on 2026-08-24 it held SPY through 08-17
    while every stock ran to 08-21, which silently freezes the benchmark under
    the newest anchors and flatters their alpha. Same lesson as build_history():
    depth only decides among sources that are equally current. So keep the
    store's hole-free calendar and extend it with whatever sessions the fresher
    benchmarks copy has beyond its last bar.
    """
    fresh = common.load_benchmarks().get(BENCH)
    fresh = fresh["close"] if fresh is not None and len(fresh) else pd.Series(dtype=float)
    extra = ibd_history.load_store()
    if len(extra):
        b = extra[extra["symbol"] == ibd_history.BENCH]
        if len(b) >= MIN_BARS:
            s = b.set_index("date").sort_index()["close"]
            tail = fresh[fresh.index > s.index[-1]]
            return pd.concat([s, tail]) if len(tail) else s
    return fresh


def sector_benches() -> dict:
    """{ETF: close Series} for the SPDR sector ETFs, from benchmarks.parquet.

    Used for the sector-relative alpha. These carry the benchmarks.parquet
    calendar (which is missing 2026-07-16); asof_pos absorbs that hole the same
    way it does for SPY, so a horizon landing on the gap reads the prior close.
    """
    b = common.load_benchmarks()
    out = {}
    for etf in set(SECTOR_ETF.values()):
        s = b.get(etf)
        if s is not None and len(s):
            out[etf] = s["close"]
    return out


def reference_calendar(hist: dict) -> pd.DatetimeIndex:
    """The union of every IBD symbol's session dates.

    The two history sources do not agree on which sessions exist: the main
    parquet is missing 2026-07-16 for most US names, while the IBKR-sourced
    store has it. Counting "5 sessions forward" per symbol would therefore
    compare different calendar dates across the two halves of the dashboard.
    Horizons are instead resolved to DATES on this shared calendar, and each
    symbol is then read as-of that date — so W1 means the same Tuesday for
    every row, whatever holes an individual series has.
    """
    idx = pd.DatetimeIndex([])
    for df in hist.values():
        idx = idx.union(pd.DatetimeIndex(df["date"]))
    return idx.sort_values()


def asof_pos(dates: pd.Series, target) -> tuple[int | None, int]:
    """(position of the last bar on/before `target`, sessions of staleness).

    Staleness > 0 means this symbol has no bar on the reference date and an
    older close is standing in for it — surfaced rather than hidden.
    """
    pos = dates.searchsorted(pd.Timestamp(target), side="right") - 1
    if pos < 0:
        return None, 0
    stale = 0 if dates.iloc[pos] == pd.Timestamp(target) else 1
    return int(pos), stale


# ------------------------------------------------------------------ helpers

def idx_on_or_after(dates: pd.Series, day) -> int | None:
    """Position of the first bar on/after `day`; None when the market has not
    traded since (i.e. the entry has not happened yet)."""
    pos = dates.searchsorted(pd.Timestamp(day), side="left")
    return int(pos) if pos < len(dates) else None


def idx_on_or_before(dates: pd.Series, day) -> int | None:
    pos = dates.searchsorted(pd.Timestamp(day), side="right") - 1
    return int(pos) if pos >= 0 else None


def pct(a, b):
    """% change from b to a."""
    if a is None or b in (None, 0) or not np.isfinite(a) or not np.isfinite(b):
        return None
    return (a / b - 1.0) * 100.0


def ma_block(df: pd.DataFrame, i: int) -> dict:
    """EMA 8/21 + SMA 50/100/200 at bar i, with the close's distance from each.

    IBD's own vocabulary maps onto these: the '21-day line' is the 21-EMA, the
    '50-day'/'10-week' line is the 50-SMA, and the 200-day is the 200-SMA.
    """
    close = df["close"]
    out, above = {}, []
    specs = [("ema8", common.ema(close, 8)), ("ema21", common.ema(close, 21)),
             ("sma50", common.sma(close, 50)), ("sma100", common.sma(close, 100)),
             ("sma200", common.sma(close, 200))]
    px = float(close.iloc[i])
    for name, series in specs:
        v = series.iloc[i]
        v = float(v) if pd.notna(v) else None
        out[name] = common.rnd(v, 2)
        out[f"d_{name}"] = common.rnd(pct(px, v), 2)
        if v is not None and px > v:
            above.append(name)
    out["ma_above_n"] = len(above)
    # IBD reads the 50-day as the institutional line in the sand
    s50 = out["sma50"]
    out["vs_50dma"] = ("above" if s50 is not None and px > s50
                       else "below" if s50 is not None else None)
    return out


def atr_pct(df: pd.DataFrame, i: int) -> float | None:
    a = common.atr(df).iloc[i]
    px = df["close"].iloc[i]
    return common.rnd(float(a) / float(px) * 100.0, 2) if pd.notna(a) and px else None


# ------------------------------------------------------------------ scoring

SPLITS_PATH = config.DATA_DIR / "run_state" / "split_events.json"
LEVEL_FIELDS = ("buy_point", "buy_zone_hi", "alt_entry")
_splits: dict = {}


def split_scale(sym: str, d0) -> float:
    """Factor IBD's quoted levels are divided by. bar_repair.py logs k (old store
    = k x TradingView) with the old store's last bar; a level quoted on or before
    that bar is on the old scale (same rule as engine_models.split_scale)."""
    if "ev" not in _splits:
        try:
            with open(SPLITS_PATH) as fh:
                _splits["ev"] = json.load(fh)
        except (OSError, ValueError):
            _splits["ev"] = {}
    f = 1.0
    for e in _splits["ev"].get(sym) or []:
        lb, k = e.get("last_bar_before"), e.get("factor")
        if lb and k and pd.Timestamp(d0) <= pd.Timestamp(lb):
            f *= float(k)
    return f


def score_entry(entry: dict, email: dict, df: pd.DataFrame, spy: pd.Series,
                cal: pd.DatetimeIndex, sectors: dict | None = None,
                sec_close: dict | None = None) -> dict:
    """One tracked call -> one dashboard row."""
    sym = entry["symbol"]
    section = entry["section"]
    direction = 1 if section == "bases" else -1
    email_date = pd.Timestamp(entry["email_date"])
    action_date = pd.Timestamp(email.get("action_date") or entry["email_date"])

    # IBD quotes its levels in the prices of the action session. When bar_repair
    # later re-seeds the line on a split-adjusted basis, those levels must follow
    # the bars or every trigger / 7%-rule / zone test compares two scales (APH's
    # 155.46 pivot against a ~75 adjusted close). Divide by the recorded factor,
    # as engine_models.split_scale does for persisted entry closes.
    k = split_scale(sym, action_date)
    if k != 1.0:
        entry = {**entry, **{f: common.rnd(entry[f] / k, 4) for f in LEVEL_FIELDS
                             if entry.get(f) is not None}}

    row = {
        "symbol": sym, "name": entry.get("name"), "section": section,
        "email_date": str(email_date.date()), "signal_date": str(action_date.date()),
        "subject": email.get("subject"), "pattern": entry.get("pattern"),
        "state": entry.get("state"), "stage": entry.get("stage"),
        "buy_point": entry.get("buy_point"), "buy_zone_hi": entry.get("buy_zone_hi"),
        "alt_entry": entry.get("alt_entry"), "comp": entry.get("comp"),
        "rs": entry.get("rs"), "eps_rating": entry.get("eps"),
        "atr21_pct_ibd": entry.get("atr21_pct"), "ad_rating": entry.get("ad_rating"),
        "note": entry.get("note"),
        "days_since": int((pd.Timestamp.today().normalize() - email_date).days),
        "split_factor": k if k != 1.0 else None,
    }
    for k in HORIZONS:
        row[f"ret_{k}"] = row[f"alpha_{k}"] = row[f"call_{k}"] = None

    if df is None or not len(df):
        row["verdict"] = "no_data"
        return row

    dates = df["date"]
    i_entry = idx_on_or_after(dates, email_date)
    i_sig = idx_on_or_before(dates, action_date)
    last = len(df) - 1

    # a zero-volume equity bar is a fetch artifact, not a real session (the store
    # has universe-wide zeros on 2026-07-06/07); treat those as missing so they
    # neither depress the 20-day average nor fake a 0.0 relative volume
    vol = df["volume"].replace(0, np.nan)

    if i_sig is not None:
        row["signal_close"] = common.rnd(float(df["close"].iloc[i_sig]), 2)
        row["rvol_signal"] = common.rnd(float(common.rvol(vol).iloc[i_sig]), 2)

    provisional = i_entry is None
    if provisional:                       # email landed after the last close
        i_entry = i_sig
        if i_entry is None:
            row["verdict"] = "no_data"
            return row
    row["provisional_entry"] = bool(provisional)

    # ---- W4 is the END of the tracking window, not a waypoint inside it.
    # The question this tab asks is "was IBD right over the four weeks it writes
    # about", so once 20 sessions have elapsed the row FREEZES on the W4 bar:
    # Last Px, To Date, both alphas, MFE/MAE, the MAs, state_now and the verdict
    # are all computed as of that session and never move again. Before this, a
    # nightly refresh kept re-grading settled calls off a price months past the
    # horizon — LLY's window closed at W4 yet its To Date kept drifting, so the
    # same call read differently every morning and the scoreboard's own history
    # was rewritten each night. `last_avail` keeps the real last bar so the
    # W1-W4 columns still resolve against the full series.
    last_avail = last
    cal_entry = cal.searchsorted(dates.iloc[i_entry], side="left")
    c_w4 = cal_entry + HORIZONS["w4"]
    row["window_closed"] = False
    if c_w4 < len(cal) and cal[c_w4] <= dates.iloc[last_avail]:
        j_w4, _ = asof_pos(dates, cal[c_w4])
        if j_w4 is not None and i_entry < j_w4 <= last:
            last = j_w4
            row["window_closed"] = True
            row["window_end_date"] = str(dates.iloc[last].date())
            row["bars_after_window"] = int(last_avail - last) or None

    entry_close = float(df["close"].iloc[i_entry])
    row["entry_date"] = str(dates.iloc[i_entry].date())
    row["entry_close"] = common.rnd(entry_close, 2)
    row["entry_slip_pct"] = common.rnd(pct(entry_close, row.get("signal_close")), 2)
    row["sessions_since"] = int(last - i_entry)

    # ---- price now, and the window's own high / low since the email
    px = float(df["close"].iloc[last])
    win = df.iloc[i_entry:last + 1]
    hi, lo = float(win["high"].max()), float(win["low"].min())
    up_exc, down_exc = pct(hi, entry_close), pct(lo, entry_close)
    row.update({
        "last_date": str(dates.iloc[last].date()),
        "close": common.rnd(px, 2),
        "hi_since": common.rnd(hi, 2), "lo_since": common.rnd(lo, 2),
        "hi_since_date": str(win.loc[win["high"].idxmax(), "date"].date()),
        "lo_since_date": str(win.loc[win["low"].idxmin(), "date"].date()),
        "mfe_pct": common.rnd(up_exc, 2),     # excursion up, direction-agnostic
        "mae_pct": common.rnd(down_exc, 2),   # excursion down
        # direction-aware: how far the call ever ran in its favour, and against
        "best_call_pct": common.rnd(up_exc if direction > 0 else -down_exc, 2),
        "worst_call_pct": common.rnd(down_exc if direction > 0 else -up_exc, 2),
        "range_since_pct": common.rnd((hi - lo) / entry_close * 100.0, 2),
    })

    # ---- weekly horizons, absolute and vs SPY.
    # Target dates come off the shared reference calendar so W1 is the same
    # session for every symbol regardless of gaps in its own series.
    spy_dates = pd.Series(spy.index)
    se_pos, _ = asof_pos(spy_dates, dates.iloc[i_entry])   # as-of, not exact: the
    spy_entry = spy.iloc[se_pos] if se_pos is not None else None   # benchmark may
                                                                   # skip a session
    # sector ETF for the sector-relative alpha (weekly AND To Date). Resolved once
    # here so every horizon and the To Date window share one entry anchor.
    etf = SECTOR_ETF.get((sectors or {}).get(sym))
    row["sec_etf"] = etf
    sec_s = sec_close.get(etf) if (etf and sec_close) else None
    sec_dates = pd.Series(sec_s.index) if sec_s is not None else None
    sec_entry = None
    if sec_s is not None:
        sep, _ = asof_pos(sec_dates, dates.iloc[i_entry])
        sec_entry = float(sec_s.iloc[sep]) if sep is not None else None

    stale_hits = 0
    for key, n in HORIZONS.items():
        c = cal_entry + n
        if c >= len(cal):
            continue                      # that week has not elapsed yet
        target = cal[c]
        if target > dates.iloc[last_avail]:      # the real last bar, not the frozen
            continue                            # one — W4 itself sits AT the freeze
        j, stale = asof_pos(dates, target)
        if j is None or j <= i_entry:
            continue
        stale_hits += stale
        r = pct(float(df["close"].iloc[j]), entry_close)
        row[f"ret_{key}"] = common.rnd(r, 2)
        row[f"call_{key}"] = common.rnd(r * direction if r is not None else None, 2)
        row[f"date_{key}"] = str(target.date())
        s_pos, _ = asof_pos(spy_dates, target)
        spy_j = spy.iloc[s_pos] if s_pos is not None else None
        if spy_entry is not None and spy_j is not None:
            a = r - pct(float(spy_j), float(spy_entry))
            row[f"alpha_{key}"] = common.rnd(a, 2)                    # raw vs SPY
            row[f"call_alpha_{key}"] = common.rnd(a * direction, 2)   # + = IBD right
        if sec_entry is not None:                                     # raw vs sector
            sj_pos, _ = asof_pos(sec_dates, target)
            sec_j = sec_s.iloc[sj_pos] if sj_pos is not None else None
            if sec_j is not None:
                sr = pct(float(sec_j), sec_entry)
                row[f"sec_ret_{key}"] = common.rnd(sr, 2)
                row[f"sec_alpha_{key}"] = common.rnd(r - sr, 2)
    row["stale_bars"] = stale_hits or None

    r_now = pct(px, entry_close)
    row["ret_now"] = common.rnd(r_now, 2)
    row["call_now"] = common.rnd(r_now * direction if r_now is not None else None, 2)
    sl_pos, _ = asof_pos(spy_dates, dates.iloc[last])
    spy_last = spy.iloc[sl_pos] if sl_pos is not None else None
    if spy_entry is not None and spy_last is not None:
        row["spy_ret"] = common.rnd(pct(float(spy_last), float(spy_entry)), 2)
        row["alpha_now"] = common.rnd(r_now - row["spy_ret"], 2)
        row["call_alpha_now"] = common.rnd((r_now - row["spy_ret"]) * direction, 2)

    # ---- sector-relative alpha, To Date window (same sector ETF anchor as the
    # weekly horizons above). Raw, not sign-flipped, like alpha_now.
    if sec_entry is not None:
        sl_p, _ = asof_pos(sec_dates, dates.iloc[last])
        sec_last = sec_s.iloc[sl_p] if sl_p is not None else None
        if sec_last is not None:
            row["sec_ret"] = common.rnd(pct(float(sec_last), sec_entry), 2)
            if r_now is not None:
                row["sec_alpha_now"] = common.rnd(r_now - row["sec_ret"], 2)

    # ---- moving averages and volatility on the latest bar
    row.update(ma_block(df, last))
    row["atr_pct"] = atr_pct(df, last)
    v20 = vol.iloc[max(0, last - 19):last + 1].mean()
    row["avg_vol20"] = common.rnd(float(v20), 0) if pd.notna(v20) else None
    row["avg_val20"] = common.rnd(float(v20) * px, 0) if pd.notna(v20) else None
    yr = df.iloc[max(0, last - 251):last + 1]
    hi52, lo52 = float(yr["high"].max()), float(yr["low"].min())
    row["hi_52w"] = common.rnd(hi52, 2)
    row["off_52w_hi"] = common.rnd(pct(px, hi52), 2)
    row["rng52w_pos"] = common.rnd((px - lo52) / (hi52 - lo52) * 100.0, 1) if hi52 > lo52 else None

    # ---- IBD's own rules: did the base trigger, and did it hold?
    bp = entry.get("buy_point")
    if bp:
        row["vs_bp_pct"] = common.rnd(pct(px, bp), 2)
        fwd = df.iloc[i_entry:last + 1]
        crossed = fwd.index[fwd["close"] > bp]
        if section == "bases":
            # A base is a trade once it closes through the entry — but the email
            # often REPORTS a breakout that already happened, so the close IBD
            # wrote about is itself above the buy point. Scoring only closes at
            # or after our entry bar marked those "no trigger" and quietly
            # excused the result (KEYS: broke out on the described session,
            # gapped down the next day, −11% and counted as never-fired).
            pre = (row.get("signal_close") or 0) > bp
            row["triggered_pre_entry"] = bool(pre and not len(crossed))
            row["triggered"] = bool(len(crossed) or pre)
            zone_hi = entry.get("buy_zone_hi") or bp * (1 + BUY_ZONE_PCT / 100)
            row["in_buy_zone_now"] = bool(bp <= px <= zone_hi)
            if len(crossed) or pre:
                i_trig = int(crossed[0]) if len(crossed) else i_entry
                row["trigger_date"] = str(dates.iloc[i_trig].date())
                row["days_to_trigger"] = int(i_trig - i_entry)
                post = df.iloc[i_trig:last + 1]
                row["max_gain_from_bp"] = common.rnd(pct(float(post["high"].max()), bp), 2)
                # IBD's 7% loss rule, measured from the buy point
                row["sell_rule_hit"] = bool(pct(float(post["low"].min()), bp) <= SELL_RULE)
        else:
            # the level a breakdown FAILED — closing back above it is a recovery,
            # not a trigger, so it gets its own field rather than reusing one
            row["reclaimed_entry"] = bool(len(crossed))

    if section != "bases":
        # "Recovered" = the stock LOST its 50-day line and then took it back,
        # IBD's own all-clear on a bearish call. A breakdown flagged while the
        # stock was still ABOVE the line (a round trip to its buy point, a 21-day
        # break) has nothing to take back, yet reading "above the 50-day now" as
        # a recovery graded those calls "failed" from their first session
        # whatever the price did (ONC 09-01; FCX, ERO and ABNB on 09-10/11).
        # They now get None — not applicable — and the verdict grades them on
        # their return like any other call.
        s50_in = common.sma(df["close"], 50).iloc[i_entry]
        below_in = bool(entry_close < float(s50_in)) if pd.notna(s50_in) else None
        row["below_50dma_at_entry"] = below_in
        row["recovered_50dma"] = (row.get("vs_50dma") == "above") if below_in else None

    # ---- where the stock stands against the call TODAY.
    # `state` is IBD's own word, frozen at the email date and never revisited;
    # this recomputes the same vocabulary off the latest bar so the two can be
    # read side by side (they routinely disagree — that IS the information).
    row["state_now"] = live_state(row, section, px, entry.get("buy_zone_hi"))

    # ---- the noise band. working/failed used to split at exactly 0.00%, so a
    # name a few cents under its entry was stamped "failed" while one a few
    # cents over was "working" — a coin flip dressed as a result, and on this
    # sample 38% of calls sat inside a single day's range of unchanged. Anything
    # that has not moved further than a fraction of the stock's OWN daily range
    # is now graded "flat": unresolved, not a loss. Scaled by ATR because $1 on
    # a $30 name and $1 on a $300 name are not the same event.
    atrp = row.get("atr_pct")
    band = FLAT_MIN_PCT if atrp is None else min(max(atrp * FLAT_ATR_MULT,
                                                    FLAT_MIN_PCT), FLAT_MAX_PCT)
    row["flat_band_pct"] = common.rnd(band, 2)
    flat = r_now is not None and abs(r_now) < band

    too_early = row["sessions_since"] == 0
    if section == "bases":
        row["verdict"] = (
            "too_early" if too_early
            else "no_trigger" if not row.get("triggered")   # never gave an entry to buy
            # the 7% rule is a real event on the tape, not a rounding argument,
            # so it outranks the band. It stays inside "failed" rather than
            # getting a bucket of its own — a stop-out and a slow bleed are the
            # same outcome, a loss, and both chips were red anyway. WHY a call
            # failed rides on the cell's hover instead (ANET is +2.6% from entry
            # yet failed: you sold at the stop and never saw that recovery).
            else "failed" if row.get("sell_rule_hit")
            else "flat" if flat
            else "working" if (r_now or 0) > 0 else "failed")
    else:
        # a breakdown "worked" if the stock kept falling; reclaiming a 50-day
        # line it had LOST is IBD's own all-clear, so that counts as the call
        # being over (None = called above the line, nothing to reclaim). The
        # reclaim has to clear the line by more than the noise band, though:
        # MU was anchored 0.4% under its 50-day on 2026-09-15, and any ordinary
        # up day would otherwise stamp it "failed" — the coin flip the band
        # exists to remove. A marginal reclaim falls through to the band.
        reclaimed = bool(row.get("recovered_50dma")) and (row.get("d_sma50") or 0) > band
        row["verdict"] = (
            "too_early" if too_early
            else "failed" if reclaimed
            else "flat" if flat
            else "working" if (r_now or 0) < 0 else "failed")
    return row


def live_state(row: dict, section: str, px: float, zone_hi: float | None) -> str | None:
    """Today's reading of IBD's own state vocabulary, recomputed from the latest
    bar. Mirrors the tags used in the curated email log so one colour rule serves
    both columns."""
    bp = row.get("buy_point")
    if section == "bases":
        if bp is None:
            return None
        if row.get("sell_rule_hit"):
            return "sell_rule_7pct"
        if not row.get("triggered"):
            return "approaching"          # never closed through the entry
        if px < bp:
            return "back_below"           # broke out, then lost the buy point
        return "in_buy_zone" if px <= (zone_hi or bp * (1 + BUY_ZONE_PCT / 100)) else "extended"
    if row.get("vs_50dma") is None:
        return None
    if row.get("recovered_50dma"):
        return "recovered_50dma"          # refutes the bearish call
    if row.get("vs_50dma") == "above":
        # never lost the 50-day (called above it): read the short-term line
        # instead of reporting a 50-day break that has not happened
        e21 = row.get("ema21")
        return "below_21ema" if e21 is not None and px < e21 else "above_50dma"
    s200 = row.get("sma200")
    return "below_200dma" if s200 is not None and px < s200 else "below_50dma"


# ------------------------------------------------------------------ scoreboard

def scoreboard(rows: list) -> dict:
    """Aggregate hit rates — the answer to 'do these emails call real moves?'"""
    out = {}
    for section in ("bases", "breakdowns", "all"):
        sub = [r for r in rows if section == "all" or r["section"] == section]
        blk = {"n_calls": len(sub)}
        for key in list(HORIZONS) + ["now"]:
            # "now" is an open-ended window — 0 sessions for a call that landed
            # today, 17 for one from late June — so scoring every row together
            # lets a crowd of barely-started calls sitting a hair above zero
            # dominate the hit rate. Gate it to calls with at least a week of
            # life; W1-W4 need no gate, being fixed-length by construction.
            pool = ([r for r in sub if (r.get("sessions_since") or 0) >= NOW_MIN_SESSIONS]
                    if key == "now" else sub)
            vals = [r[f"call_{key}"] for r in pool if r.get(f"call_{key}") is not None]
            # alpha_* on the row is the RAW excess over SPY (down = negative, even
            # when a falling stock is exactly what a breakdown call wanted). The
            # aggregate has to flip it the same way call_* is flipped, or the
            # breakdown section reports its alpha hit rate upside down.
            alphas = [r[f"alpha_{key}"] * (1 if r["section"] == "bases" else -1)
                      for r in pool if r.get(f"alpha_{key}") is not None]
            # sector-relative alpha, flipped the same way so + = the call was right
            # vs its own GICS sector (a stricter bar than vs SPY).
            sec_alphas = [r[f"sec_alpha_{key}"] * (1 if r["section"] == "bases" else -1)
                          for r in pool if r.get(f"sec_alpha_{key}") is not None]
            if not vals:
                blk[key] = {"n": 0}
                continue
            blk[key] = {
                "n": len(vals),
                **({"min_sessions": NOW_MIN_SESSIONS} if key == "now" else {}),
                "hit_rate": common.rnd(100.0 * sum(v > 0 for v in vals) / len(vals), 1),
                "median": common.rnd(float(np.median(vals)), 2),
                "mean": common.rnd(float(np.mean(vals)), 2),
                "best": common.rnd(max(vals), 2), "worst": common.rnd(min(vals), 2),
                "median_alpha": common.rnd(float(np.median(alphas)), 2) if alphas else None,
                "alpha_hit_rate": (common.rnd(100.0 * sum(a > 0 for a in alphas) / len(alphas), 1)
                                   if alphas else None),
                "n_sec_alpha": len(sec_alphas),
                "median_sec_alpha": common.rnd(float(np.median(sec_alphas)), 2) if sec_alphas else None,
                "sec_alpha_hit_rate": (common.rnd(100.0 * sum(a > 0 for a in sec_alphas) / len(sec_alphas), 1)
                                       if sec_alphas else None),
            }
        out[section] = blk

    bases = [r for r in rows if r["section"] == "bases" and r.get("buy_point")]
    trig = [r for r in bases if r.get("triggered")]
    out["bases"]["with_buy_point"] = len(bases)
    out["bases"]["triggered"] = len(trig)
    out["bases"]["trigger_rate"] = common.rnd(100.0 * len(trig) / len(bases), 1) if bases else None
    out["bases"]["sell_rule_hit"] = sum(1 for r in trig if r.get("sell_rule_hit"))
    out["bases"]["sell_rule_rate"] = (common.rnd(100.0 * out["bases"]["sell_rule_hit"] / len(trig), 1)
                                      if trig else None)
    brk = [r for r in rows if r["section"] == "breakdowns"]
    out["breakdowns"]["recovered_50dma"] = sum(1 for r in brk if r.get("recovered_50dma"))
    # its denominator: only a call made BELOW the 50-day can recover it
    out["breakdowns"]["recovery_eligible"] = sum(1 for r in brk if r.get("recovered_50dma") is not None)
    for section in ("bases", "breakdowns", "all"):
        sub = [r for r in rows if section == "all" or r["section"] == section]
        out[section]["verdicts"] = {
            v: sum(1 for r in sub if r.get("verdict") == v)
            for v in ("working", "flat", "failed", "no_trigger", "too_early", "no_data")}
    return out


# NYSE closures that fall inside the tracked window; used only to tell a real
# data hole apart from a legitimately dark session.
HOLIDAYS_2026 = {"2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03",
                 "2026-05-25", "2026-06-19", "2026-07-03", "2026-09-07",
                 "2026-11-26", "2026-12-25"}


def session_gaps(spy: pd.Series, start, end) -> list:
    """Weekdays inside the tracked window with no bar and no holiday to explain
    them. A hole shifts every N-session horizon by one, so it is surfaced rather
    than silently absorbed."""
    if not len(spy):
        return []
    have = {str(d.date()) for d in spy.loc[str(start):str(end)].index}
    wd = pd.bdate_range(str(start), str(end))
    return [str(d.date()) for d in wd
            if str(d.date()) not in have and str(d.date()) not in HOLIDAYS_2026]


METHOD = (
    "Every stock IBD flagged in the forwarded daily emails, scored forward. Performance is "
    "anchored on the close of the first session ON OR AFTER the email date — the first price a "
    "reader could act on — so nothing here is measured from a price that had already moved. The "
    "email describes the previous session; that session's close is shown as Signal Px and the "
    "difference is Slip, i.e. how much of the move was gone before you read about it. Weeks 1-4 "
    "are 5/10/15/20 trading sessions after entry; a week that has not elapsed is blank, never "
    "zero. W4 IS THE END OF THE TRACKING WINDOW, not a waypoint: once 20 sessions have elapsed the "
    "row FREEZES on the W4 bar — Last Px, To Date, both alphas, MFE/MAE, Hi/Lo Since, the moving "
    "averages, the live state and the Verdict are all as of that session and never move again "
    "(the row is marked FINAL and hovers give the freeze date). IBD writes about a four-week "
    "horizon, so grading a call off a price months past it was answering a question nobody asked, "
    "and it meant a settled call read differently every morning as the nightly refresh rewrote "
    "history. For a closed call To Date therefore EQUALS W4 by construction. The table's return columns (To Date, W1-W4) show the stock's OWN return, not a flipped "
    "score: for a BREAKDOWN a negative, red number is the call working (the stock fell). Only the "
    "scorecard block above the table states hit rates the other way, in was-IBD-right terms. Alpha "
    "subtracts SPY over the identical window — the "
    "honest test, since a rising tape lifts every base. Alpha Sec goes one step stricter at every "
    "horizon (W1-W4 and To Date): it subtracts the stock's own GICS-sector SPDR ETF instead of SPY, because "
    "IBD's calls cluster in whatever sector is leading — a name can beat SPY yet lag its own group, "
    "and only then has IBD actually picked the right stock. Triggered/Sell Rule apply IBD's own "
    "methodology: a base counts as triggered once it CLOSES above the buy point, and fails if it "
    "then trades 7% below that buy point at any point INTRADAY — the strict reading, so a name can "
    "show a green return today and still be marked failed because you would have been stopped out "
    "on the way, and the Verdict cell's hover says so. A base also counts as triggered when the "
    "session IBD DESCRIBED already closed "
    "above the buy point (the email is reporting a breakout that happened): scoring only closes "
    "at or after the reader's entry bar used to mark those 'no trigger' and quietly excuse the "
    "result. IBD's own word for the stock at the email date, and today's reading of it, are on "
    "the Verdict cell's hover rather than in columns of their own. VERDICT grades the call from "
    "the entry close (not from the buy point, which is why a base can sit above its buy point and "
    "still be graded on a small loss — Slip is the difference): too early = nothing has elapsed; "
    "no trigger = the buy point was never reached, so there was no entry to score and the return "
    "column shows a trade you were never told to take; failed = the call cost you, for one of "
    "three reasons the hover names — a base traded 7% below its buy point after triggering (you "
    "exited at that stop whatever the stock has done since), a breakdown name that was BELOW "
    "its 50-day line at the entry close reclaimed it by more than its noise band (a breakdown "
    "called while the stock was "
    "still above the line, such as a round trip or a 21-day break, has nothing to reclaim and "
    "is graded on its return alone), or the move went the wrong way by more than the noise "
    "band; flat = the stock "
    "has moved LESS than half its own "
    "daily ATR (floor 0.5%, cap 3%) from entry, so the call is unresolved rather than lost — "
    "before this band existed the split sat at exactly 0.00% and a name a few cents under entry "
    "was stamped 'failed'. Moving averages are the ones IBD's commentary uses: the 21-day line "
    "is the 21-EMA, the 50-day (a.k.a. 10-week) and 200-day lines are simple. Sample is small and "
    "young — a few dozen calls over four weeks is a first read, not a verdict."
)


def main():
    src = json.loads(EMAILS_JSON.read_text())
    emails = {e["date"]: e for e in src["emails"]}
    hist = build_history()
    spy = bench_series()
    cal = reference_calendar(hist)
    sectors, industries = sector_lookup()
    sec_close = sector_benches()

    rows = []
    for entry in src["entries"]:
        email = emails.get(entry["email_date"], {})
        row = score_entry(entry, email, hist.get(entry["symbol"]), spy, cal,
                          sectors, sec_close)
        row["sector"] = sectors.get(row["symbol"])
        row["industry"] = industries.get(row["symbol"])
        rows.append(row)

    rows.sort(key=lambda r: (r["email_date"], r["symbol"]), reverse=True)
    as_of = max((r.get("last_date") or "" for r in rows), default="")
    missing = sorted({r["symbol"] for r in rows if r.get("verdict") == "no_data"})
    if missing:
        print(f"WARN: no price history for {len(missing)} symbols: {', '.join(missing)}")

    gaps = session_gaps(spy, src["emails"][0]["date"], as_of) if as_of else []
    if gaps:
        print(f"WARN: {len(gaps)} trading session(s) missing from the price store: "
              f"{', '.join(gaps)} — horizons spanning them are off by that many bars")

    common.write_json(OUT, rows, METHOD, as_of or str(pd.Timestamp.today().date()),
                      extra={"scoreboard": scoreboard(rows),
                             "tracking_window": {
                                 "sessions": HORIZONS["w4"],
                                 "n_closed": sum(1 for r in rows if r.get("window_closed")),
                                 "n_open": sum(1 for r in rows if not r.get("window_closed"))},
                             "n_emails": len(src["emails"]),
                             "email_range": [src["emails"][0]["date"], src["emails"][-1]["date"]],
                             "missing_history": missing,
                             "session_gaps": gaps,
                             "curated_at": src.get("curated_at")})


if __name__ == "__main__":
    main()
