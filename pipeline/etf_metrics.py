#!/usr/bin/env python3
"""ETF returns, risk and trend metrics (ETFs tab, Lane B).

IN   data/etf/bars.parquet  [sym, date, tr, px, volume] (fetch_etf_bars.py)
OUT  data/etf/metrics.json  {as_of, generated, ..., m: {tvsym: {<55 contract keys>}}}
     data/etf/weekly.parquet [sym, date, tr, px] -- last session of each week, <= 16 years

DEFINITIONS (brief section 5; every value a fraction, 0.12 = +12%):
  * t = the as_of session = the benchmark's (AMEX:SPY) last bar; the session
    calendar is SPY's. A fund that did not trade on a session carries its last
    close (forward fill), so an illiquid fund's no-trade day is a 0% day.
  * Window return R(w) = TR(t) / TR(anchor) - 1; anchor = the last session on or
    before t - w (1W/2W/3W = 7/14/21 days, 1M/3M/6M calendar months, 1Y..15Y
    calendar years); YTD anchor = the last session of the prior year; 1D = the
    previous session. NULL when the fund's first bar is after the anchor date
    (a fund younger than the window never gets a partial window).
  * Per year (2Y+) = (1+R)^(1/years) - 1. Since launch from the first bar; its
    per-year figure (asl) is NULL under one year (no annualising part-years).
  * p-keys: the same windows on the split-adjusted price (px).
  * vol1y = stdev(daily log TR returns, last 252) x sqrt(252). mdd = worst
    peak-to-trough on TR inside the window (1Y, 5Y, all history). cdd = TR / max
    TR to date - 1.
  * shp3y = (CAGR3y - cash3y) / vol3y, cash = AMEX:BIL's 3Y CAGR; srt3y uses the
    downside deviation of daily simple returns below the daily cash rate,
    averaged over ALL days. beta1y / corr1y vs SPY daily TR simple returns (last
    252). upc3y / dnc3y: last 36 complete calendar months, months when SPY rose
    (fell): fund's annualised geometric return / SPY's (1.0 = 100%).
  * h52 / l52 = px vs the highest / lowest CLOSE of the last year (the scanner's
    52-week figures use intraday highs/lows).
  * ma50 / ma200 = px / SMA - 1; rsi = Wilder RSI(14) on px, 0-100 (an index, not
    a fraction); mom = TR(t-21) / TR(t-252) - 1 (12-1 momentum, sessions);
    rs1m / rs3m = (1+R_fund)/(1+R_SPY) - 1 on TR.
DATA REPAIRS AND FLAGS (compute time only -- bars.parquet stays TradingView's):
  * EX-DATE LAG: TradingView's dividends-adjusted series lags on the ex-date (tr ==
    px across it until TradingView back-adjusts, so the ex-day TR shows the price
    drop and misses the dividend). A fund whose scanner ex-date E
    (dividend_ex_date_recent in data/etf/scan.json; its UTC date) is among its last
    5 bars and whose tr/px ratio does NOT change from the bar before E to E gets tr
    on every date < E multiplied by f = 1 - amount / px[bar before E] -- the factor
    TradingView applies when it catches up. A ratio that already changes across E =
    applied by TradingView, left alone. Counts in metrics.json "exdiv".
  * STALE: a fund whose last bar is > 5 sessions behind the as_of gets NO metrics
    (its window ends would be forward-filled guesses; the build falls back to
    TradingView's own figures for it); listed in "stale" with its last bar date,
    and its weekly series stops at that bar.
  * DQ: one-day moves > 50% that the next bar reverses by at least half (log terms;
    the fetch_etf_bars.py data-guard rule) are FLAGGED, never fixed: "dq" {sym:
    [[date, move, next], ...]} lists every flagged date from the fund's first bar to
    the as_of -- the since-launch figures (rsl, mdda, cdd) span all of it, so every
    such date is inside a computed window.
MARKETS (phase 2, 2026-11-06, state/briefs/etf-asia.md decision 7). bars.parquet also holds the
JP, KR, TW, HK and IN funds; compute() runs ONCE PER MARKET on that market's funds, with that
market's benchmark (etf_common.MARKETS: TSE:1306, KRX:069500, TWSE:0050, HKEX:2800,
NSE:NIFTYBEES) as calendar, as_of and the reference for beta / corr / capture / RS. Cash for
Sharpe / Sortino: AMEX:BIL in the US; elsewhere the market's candidate cash fund only when its
own daily history passes CASH_OK (>= 3 years, 3Y CAGR 0-10%/yr, 1Y vol < 3%, worst 1Y drawdown
> -2%, no data-guard flag); otherwise a cash rate of 0, said in metrics.json markets[ID].cash.
metrics.json "m" stays keyed by TradingView symbol for every market; "markets" {ID: {as_of,
bench, cash, n, anchors, stale_n, ...}}; the top-level as_of / bench / cash / anchors are the US's.
CLI:  python3 pipeline/etf_metrics.py [--validate] [--root DIR]
"""
import argparse
import datetime as dt
import json
import os
import resource
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import etf_common as ec  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ETF_DIR = ROOT / "data" / "etf"
BENCH = "AMEX:SPY"
CASH = "AMEX:BIL"
WEEKLY_YEARS = 16
STALE_SESSIONS = 5
GUARD_MOVE = 0.5           # data guard (= fetch_etf_bars.GUARD_*): one-day move > 50% ...
GUARD_REVERSE = 0.5        # ... whose next bar undoes at least half of it (log terms)
DQ_NET_MAX = 0.05          # dq: the two-day net move a glitch leaves (jump then near-exact undo)
DQ_ABSURD_UP, DQ_ABSURD_DOWN = 3.0, -0.95   # dq: one-day moves no ETF makes on real trading
EXDIV_SESSIONS = 5         # ex-date lag repaired when the ex-date is among the last 5 bars

# window suffix -> anchor spec
WINDOWS = [("1d", ("prev", 1)), ("1w", ("days", 7)), ("2w", ("days", 14)), ("3w", ("days", 21)),
           ("1m", ("months", 1)), ("3m", ("months", 3)), ("6m", ("months", 6)), ("ytd", ("ytd", 0)),
           ("1y", ("years", 1)), ("2y", ("years", 2)), ("3y", ("years", 3)), ("5y", ("years", 5)),
           ("10y", ("years", 10)), ("15y", ("years", 15))]
ANNUAL = [("2y", 2), ("3y", 3), ("5y", 5), ("10y", 10), ("15y", 15)]
KEYS = ([f"r{w}" for w, _ in WINDOWS] + ["rsl"]
        + [f"a{w}" for w, _ in ANNUAL] + ["asl"]
        + [f"p{w}" for w, _ in WINDOWS] + ["psl"]
        + ["vol1y", "mdd1y", "mdd5y", "mdda", "cdd", "beta1y", "corr1y", "shp3y", "srt3y",
           "upc3y", "dnc3y", "h52", "l52"]
        + ["ma50", "ma200", "rsi", "mom", "rs1m", "rs3m"])
ROUND = {"rsi": 2, "beta1y": 4, "corr1y": 4, "shp3y": 4, "srt3y": 4, "upc3y": 4, "dnc3y": 4}


# ---------------------------------------------------------------- calendar
def anchor_date(as_of, spec):
    """Calendar date the window reaches back to (None for 'prev', handled by row)."""
    kind, k = spec
    t = pd.Timestamp(as_of)
    if kind == "days":
        return t - pd.Timedelta(days=k)
    if kind == "months":
        return t - pd.DateOffset(months=k)
    if kind == "years":
        return t - pd.DateOffset(years=k)
    if kind == "ytd":
        return pd.Timestamp(t.year - 1, 12, 31)
    return None


def anchor_row(cal, date):
    """Index of the last session on/before `date` in sorted datetime64 `cal`; -1 if none."""
    return int(np.searchsorted(cal, np.datetime64(pd.Timestamp(date), "ns"), side="right")) - 1


def window_anchor(cal, t, spec):
    """(row, date) of a window's anchor; row -1 when the calendar is too short."""
    if spec[0] == "prev":
        r = t - spec[1]
        return (r, pd.Timestamp(cal[r])) if r >= 0 else (-1, None)
    d = anchor_date(cal[t], spec)
    return anchor_row(cal[: t + 1], d), d


def month_complete(as_of):
    """True when the as_of session is the month's last weekday (next weekday is in the next month)."""
    d = pd.Timestamp(as_of) + pd.Timedelta(days=1)
    while d.weekday() >= 5:
        d += pd.Timedelta(days=1)
    return d.month != pd.Timestamp(as_of).month


def month_end_rows(cal, t):
    """Rows of the last session of each COMPLETE calendar month up to row t."""
    c = pd.DatetimeIndex(cal[: t + 1])
    key = c.year * 12 + c.month
    last = np.r_[key[1:] != key[:-1], True]
    rows = np.nonzero(last)[0]
    if not month_complete(cal[t]):
        rows = rows[rows != t]
    return rows


# ------------------------------------------------------------ array helpers
def ffill2d(a, block=512):
    """Forward fill along axis 0 in place, column blocks to bound temporaries."""
    T = a.shape[0]
    ar = np.arange(T)[:, None]
    for j in range(0, a.shape[1], block):
        sub = a[:, j:j + block]
        idx = np.where(np.isnan(sub), 0, ar)
        np.maximum.accumulate(idx, axis=0, out=idx)
        filled = np.take_along_axis(sub, idx, axis=0)
        # leading NaNs stay NaN: idx 0 with NaN at row 0
        a[:, j:j + block] = filled
    return a


def max_drawdown(x):
    """Worst peak-to-trough (<= 0) along axis 0 of a (T, N) level array."""
    peak = np.fmax.accumulate(x, axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.nanmin(x / peak - 1.0, axis=0) if x.shape[0] else np.full(x.shape[1], np.nan)


def ann_geo(r, axis=0):
    """Annualised geometric mean of monthly returns."""
    n = r.shape[axis]
    return np.prod(1.0 + r, axis=axis) ** (12.0 / n) - 1.0


def capture_ratios(rf, rb):
    """Up / down capture of monthly fund returns rf (M, N) vs benchmark rb (M,)."""
    out = []
    for mask in (rb > 0, rb < 0):
        if mask.sum() == 0:
            out.append(np.full(rf.shape[1], np.nan))
            continue
        gb = ann_geo(rb[mask])
        gf = ann_geo(rf[mask])
        out.append(gf / gb if gb != 0 else np.full(rf.shape[1], np.nan))
    return out[0], out[1]


def rsi_last(P, n=14):
    """Wilder RSI(n) at the last row of each column of a (K, N) price array (TV's
    ta.rsi: RMA seeded with the SMA of the first n changes)."""
    d = np.diff(P, axis=0)
    N = P.shape[1]
    cnt = np.zeros(N)
    su, sd = np.zeros(N), np.zeros(N)
    au, ad = np.full(N, np.nan), np.full(N, np.nan)
    for row in d:
        v = ~np.isnan(row)
        up = np.where(v, np.maximum(row, 0.0), 0.0)
        dn = np.where(v, np.maximum(-row, 0.0), 0.0)
        seed = v & (cnt < n)
        su[seed] += up[seed]
        sd[seed] += dn[seed]
        cnt[v] += 1
        just = v & (cnt == n)
        au[just], ad[just] = su[just] / n, sd[just] / n
        rec = v & (cnt > n)
        au[rec] = (au[rec] * (n - 1) + up[rec]) / n
        ad[rec] = (ad[rec] * (n - 1) + dn[rec]) / n
    with np.errstate(divide="ignore", invalid="ignore"):
        rsi = np.where(ad == 0, 100.0, np.where(au == 0, 0.0, 100.0 - 100.0 / (1.0 + au / ad)))
    rsi[np.isnan(au)] = np.nan
    return rsi


# -------------------------------------------------------------------- core
def _since_launch(df, as_of):
    """Per-fund since-launch figures from the long frame (all history)."""
    out = {}
    for col, key in (("tr", "tr"), ("px", "px")):
        s = df[["code", "date", col]].dropna()
        s = s[s[col] > 0]
        g = s.groupby("code", sort=True)
        first = g[col].first()
        last = g[col].last()
        fdate = g["date"].first()
        ldate = g["date"].last()
        res = pd.DataFrame({"first": first, "last": last, "fdate": fdate, "ldate": ldate})
        if key == "tr":
            cm = g[col].cummax()
            dd = (s[col] / cm - 1.0).groupby(s["code"]).min()
            res["mdda"] = dd
            res["cdd"] = last / g[col].max() - 1.0
        out[key] = res
    return out


def load_divs(path):
    """{tvsym: (ex_date, amount)} from scan.json rows: dividend_ex_date_recent (epoch s; its
    UTC date is the ex-date) and dividend_amount_recent ($ per share)."""
    try:
        rows = json.loads(Path(path).read_text(encoding="utf-8")).get("rows") or {}
    except (OSError, ValueError, AttributeError):
        return {}
    out = {}
    for s, r in rows.items():
        e = (r or {}).get("dividend_ex_date_recent")
        a = (r or {}).get("dividend_amount_recent")
        if (isinstance(e, (int, float)) and not isinstance(e, bool) and e > 0
                and isinstance(a, (int, float)) and not isinstance(a, bool) and a > 0):
            out[s] = (pd.Timestamp(int(e), unit="s").normalize(), float(a))
    return out


def fix_exdiv_lag(df, divs, code_of, n_sessions=EXDIV_SESSIONS):
    """Repair TradingView's ex-date lag in place (see DATA REPAIRS). `df` is the long frame
    sorted by (code, date) with columns code/date/tr/px; `divs` {sym: (ex_date, amount)}.
    Returns {"adjusted": {sym: [ex_date, amount, f]}, "applied": n, "unusable": n}."""
    out = {"adjusted": {}, "applied": 0, "unusable": 0}
    if not divs or df.empty:
        return out
    code = df["code"].to_numpy()
    dates = df["date"].to_numpy()
    px = df["px"].to_numpy(dtype=float)
    tr = df["tr"].to_numpy(dtype=float, copy=True)
    ids = np.arange(len(code_of), dtype=code.dtype)       # same dtype: no per-call array cast
    lo_b, hi_b = np.searchsorted(code, ids, side="left"), np.searchsorted(code, ids, side="right")
    for s, (ex, amt) in divs.items():
        j = code_of.get(s)
        if j is None:
            continue
        a, b = int(lo_b[j]), int(hi_b[j])
        if b - a < 2:
            continue
        e = a + int(np.searchsorted(dates[a:b], np.datetime64(pd.Timestamp(ex), "ns"), side="left"))
        if e >= b or e <= a or e < b - n_sessions:
            continue                                  # ex-date not among the last n bars
        p0, t0, p1, t1 = px[e - 1], tr[e - 1], px[e], tr[e]
        ok = bool(np.all(np.isfinite([p0, t0, p1, t1]))) and min(p0, t0, p1, t1) > 0
        frac = amt / p0 if ok else np.nan
        if not (ok and 0 < frac < 0.5):
            out["unusable"] += 1
            continue
        step = (t1 / p1) / (t0 / p0) - 1.0
        if abs(step) < min(1e-6, 0.1 * frac):         # ratio unchanged: TradingView lags
            f = 1.0 - frac
            tr[a:e] *= f
            out["adjusted"][str(s)] = [str(pd.Timestamp(ex).date()), round(float(amt), 6),
                                       round(float(f), 8)]
        else:
            out["applied"] += 1
    df["tr"] = tr
    return out


def guard_dq(df):
    """Data-guard flags on each fund's own bars (the fetch_etf_bars.guard_flags rule): a
    one-day move > GUARD_MOVE that the next bar reverses by >= GUARD_REVERSE of it in log
    terms, px first then tr. `df` sorted by (code, date). Returns {code: [[date, move,
    next], ...]} -- one entry per date (the px move when both series flag it)."""
    out = {}
    if df.empty:
        return out
    code = df["code"].to_numpy()
    dates = df["date"].to_numpy()
    same_prev = np.r_[False, code[1:] == code[:-1]]
    same_next = np.r_[code[1:] == code[:-1], False]
    seen = set()
    for col in ("px", "tr"):
        x = df[col].to_numpy(dtype=float)
        with np.errstate(divide="ignore", invalid="ignore"):
            l1 = np.log(x / np.r_[np.nan, x[:-1]])          # move into bar i
            l2 = np.r_[l1[1:], np.nan]                        # move into bar i+1
            big = same_prev & same_next & (np.abs(np.expm1(l1)) > GUARD_MOVE)
            rev = (np.sign(l2) == -np.sign(l1)) & (np.abs(l1 + l2) <= GUARD_REVERSE * np.abs(l1))
            # 2026-11-03 (main session): the loose rule above also caught REAL crisis days on leveraged and crypto
            # funds (SOXL +55%/-25% on 2025-04-09, UVXY on 2024-08-05, March 2020). A glitch has a different
            # signature: the next bar undoes the jump almost exactly (net two-day move within +-5%), or the move is
            # impossible for an ETF in one day (>= +300% or <= -95%). Only those are flagged.
            net = np.expm1(l1 + l2)
            m1 = np.expm1(l1)
            glitch = (np.abs(net) <= DQ_NET_MAX) | (m1 >= DQ_ABSURD_UP) | (m1 <= DQ_ABSURD_DOWN)
        for i in np.nonzero(big & rev & glitch)[0]:
            key = (int(code[i]), dates[i])
            if key in seen:
                continue
            seen.add(key)
            out.setdefault(int(code[i]), []).append(
                [str(pd.Timestamp(dates[i]).date()), round(float(np.expm1(l1[i])), 4),
                 round(float(np.expm1(l2[i])), 4)])
    for v in out.values():
        v.sort(key=lambda e: e[0])
    return out


def compute(df, bench=BENCH, cash=CASH, as_of=None, weekly_years=WEEKLY_YEARS, log=print,
            divs=None, only=None):
    """Metrics for every fund in a long frame [sym, date, tr, px].
    divs: {sym: (ex_date, amount)} from the scanner (load_divs) for the ex-date lag repair.
    only: restrict to these symbols (one market of a multi-market store; filtered in ONE copy).
    cash: the cash fund's symbol, or a number = a fixed yearly cash rate (0.0 when a market has
    no usable cash fund).
    Returns (m: {sym: {KEYS}}, info: dict, weekly: DataFrame[sym, date, tr, px]);
    info["stale"], info["dq"] and info["exdiv"] carry the data rules' output."""
    t_start = time.time()
    if only is not None:
        df = df.loc[df["sym"].isin(list(only)), ["sym", "date", "tr", "px"]]
    else:
        df = df[["sym", "date", "tr", "px"]].copy()
    df["sym"] = df["sym"].astype("category").cat.remove_unused_categories()
    df["date"] = pd.to_datetime(df["date"]).astype("datetime64[ns]")
    for c in ("tr", "px"):
        df.loc[~(df[c] > 0), c] = np.nan             # non-positive / NaN = missing
    syms = np.asarray(df["sym"].cat.categories, dtype=object)
    df["code"] = df["sym"].cat.codes.astype(np.int32)
    ca, da = df["code"].to_numpy(), df["date"].to_numpy()
    if len(df) > 1 and not np.all((np.diff(ca) > 0)
                                  | ((np.diff(ca) == 0) & (np.diff(da) > np.timedelta64(0, "ns")))):
        # per-fund slices must be contiguous and date-ordered (first/last, guard, ex-date)
        df = (df.sort_values(["code", "date"], kind="stable")
                .drop_duplicates(["code", "date"], keep="last").reset_index(drop=True))
    del ca, da
    N = len(syms)
    code_of = {s: i for i, s in enumerate(syms)}

    # calendar = benchmark sessions (fallback: union of dates)
    if bench in code_of:
        cal = np.sort(df.loc[df["code"] == code_of[bench], "date"].unique())
    else:
        cal = np.sort(df["date"].unique())
    if as_of is not None:
        cal = cal[cal <= np.datetime64(pd.Timestamp(as_of), "ns")]
    if not len(cal):
        raise ValueError("empty calendar")
    as_of_ts = pd.Timestamp(cal[-1])
    keep = df["date"].to_numpy() <= np.datetime64(as_of_ts, "ns")
    if not keep.all():
        df = df[keep].reset_index(drop=True)
    del keep
    exdiv = fix_exdiv_lag(df, divs, code_of)          # TradingView ex-date lag (compute time)
    guard = guard_dq(df)                               # jump-and-reverse flags (never fixed)

    sl = _since_launch(df, as_of_ts)
    first_tr = np.full(N, np.datetime64("NaT"), dtype="datetime64[ns]")
    first_px = first_tr.copy()
    last_any = first_tr.copy()
    first_tr[sl["tr"].index.to_numpy()] = sl["tr"]["fdate"].to_numpy()
    first_px[sl["px"].index.to_numpy()] = sl["px"]["fdate"].to_numpy()
    last_any[sl["tr"].index.to_numpy()] = sl["tr"]["ldate"].to_numpy()

    # wide window: >= 16y + slack so the 15Y anchor and weekly 16Y fit
    w0 = as_of_ts - pd.DateOffset(years=max(16, weekly_years)) - pd.Timedelta(days=20)
    calw = cal[cal >= np.datetime64(w0, "ns")]
    T = len(calw)
    t = T - 1
    row_of = pd.Index(calw)
    inwin = df[df["date"] >= calw[0]]
    ri = row_of.get_indexer(inwin["date"])
    ok = ri >= 0
    dropped_offcal = int((~ok).sum())
    ci = inwin["code"].to_numpy()[ok]
    ri = ri[ok]
    X = np.full((T, N), np.nan)          # TR
    P = np.full((T, N), np.nan)          # price
    X[ri, ci] = inwin["tr"].to_numpy()[ok]
    P[ri, ci] = inwin["px"].to_numpy()[ok]
    del inwin, ri, ci, ok
    # seed row 0 with each fund's last value before the window
    pre = df[df["date"] < calw[0]]
    if len(pre):
        for arr, col in ((X, "tr"), (P, "px")):
            lastv = pre.dropna(subset=[col]).groupby("code")[col].last()
            cidx = lastv.index.to_numpy()
            hole = np.isnan(arr[0, cidx])
            arr[0, cidx[hole]] = lastv.to_numpy()[hole]
    del pre
    ffill2d(X)
    ffill2d(P)

    res = {k: np.full(N, np.nan) for k in KEYS}
    anchors = {}
    for w, spec in WINDOWS:
        a, d = window_anchor(calw, t, spec)
        anchors[w] = (a, d)
        if a < 0 or d is None:
            continue
        dd = np.datetime64(pd.Timestamp(d), "ns")
        with np.errstate(divide="ignore", invalid="ignore"):
            r_tr = X[t] / X[a] - 1.0
            r_px = P[t] / P[a] - 1.0
        res[f"r{w}"] = np.where(first_tr <= dd, r_tr, np.nan)
        res[f"p{w}"] = np.where(first_px <= dd, r_px, np.nan)
    for w, yrs in ANNUAL:
        with np.errstate(invalid="ignore"):
            res[f"a{w}"] = (1.0 + res[f"r{w}"]) ** (1.0 / yrs) - 1.0

    # since launch (all history)
    for key, rk, ak in (("tr", "rsl", "asl"), ("px", "psl", None)):
        s = sl[key]
        idx = s.index.to_numpy()
        with np.errstate(divide="ignore", invalid="ignore"):
            res[rk][idx] = s["last"].to_numpy() / s["first"].to_numpy() - 1.0
        if ak:
            yrs = (as_of_ts - pd.to_datetime(s["fdate"])).dt.days.to_numpy() / 365.25
            with np.errstate(invalid="ignore", divide="ignore"):
                av = (1.0 + res[rk][idx]) ** (1.0 / np.where(yrs > 0, yrs, np.nan)) - 1.0
            res[ak][idx] = np.where(yrs >= 1.0, av, np.nan)
    res["mdda"][sl["tr"].index.to_numpy()] = sl["tr"]["mdda"].to_numpy()
    res["cdd"][sl["tr"].index.to_numpy()] = sl["tr"]["cdd"].to_numpy()

    b = code_of.get(bench)
    have_b = b is not None

    # ---- last-252-session block: vol1y, beta1y, corr1y, mom
    if T > 252:
        d252 = np.datetime64(calw[t - 252], "ns")
        ok252 = first_tr <= d252
        Xs = X[t - 252:t + 1]
        with np.errstate(divide="ignore", invalid="ignore"):
            lr = np.log(Xs[1:] / Xs[:-1])
            sr = Xs[1:] / Xs[:-1] - 1.0
        res["vol1y"] = np.where(ok252, np.std(lr, axis=0, ddof=1) * np.sqrt(252), np.nan)
        if have_b:
            rb = sr[:, b]
            if np.all(np.isfinite(rb)):
                fm = sr - sr.mean(axis=0)
                bm = rb - rb.mean()
                cov = (fm * bm[:, None]).sum(axis=0) / (len(rb) - 1)
                vb = (bm ** 2).sum() / (len(rb) - 1)
                vf = (fm ** 2).sum(axis=0) / (len(rb) - 1)
                with np.errstate(divide="ignore", invalid="ignore"):
                    res["beta1y"] = np.where(ok252, cov / vb, np.nan)
                    res["corr1y"] = np.where(ok252, cov / np.sqrt(vf * vb), np.nan)
        with np.errstate(divide="ignore", invalid="ignore"):
            res["mom"] = np.where(ok252, X[t - 21] / X[t - 252] - 1.0, np.nan)
        del Xs, lr, sr

    # ---- 1Y / 5Y drawdowns, 52-week high/low
    for w, key in (("1y", "mdd1y"), ("5y", "mdd5y")):
        a, d = anchors[w]
        if a >= 0:
            okw = first_tr <= np.datetime64(pd.Timestamp(d), "ns")
            res[key] = np.where(okw, max_drawdown(X[a:t + 1]), np.nan)
    a1, d1 = anchors["1y"]
    if a1 >= 0:
        ok1 = first_px <= np.datetime64(pd.Timestamp(d1), "ns")
        Ps = P[a1:t + 1]
        with np.errstate(divide="ignore", invalid="ignore"):
            res["h52"] = np.where(ok1, P[t] / np.nanmax(Ps, axis=0) - 1.0, np.nan)
            res["l52"] = np.where(ok1, P[t] / np.nanmin(Ps, axis=0) - 1.0, np.nan)

    # ---- 3Y block: Sharpe, Sortino (cash = BIL 3Y CAGR; a number = that fixed yearly rate)
    a3, d3 = anchors["3y"]
    cash3y = None
    if isinstance(cash, (int, float)) and not isinstance(cash, bool):
        cash3y = float(cash)
    elif cash in code_of and np.isfinite(res["a3y"][code_of[cash]]):
        cash3y = float(res["a3y"][code_of[cash]])
    if a3 >= 0 and cash3y is not None:
        ok3 = first_tr <= np.datetime64(pd.Timestamp(d3), "ns")
        Xs = X[a3:t + 1]
        with np.errstate(divide="ignore", invalid="ignore"):
            lr = np.log(Xs[1:] / Xs[:-1])
            sr = Xs[1:] / Xs[:-1] - 1.0
            vol3 = np.std(lr, axis=0, ddof=1) * np.sqrt(252)
            excess = res["a3y"] - cash3y
            mar = (1.0 + cash3y) ** (1.0 / 252) - 1.0
            dd = np.sqrt(np.mean(np.minimum(sr - mar, 0.0) ** 2, axis=0)) * np.sqrt(252)
            res["shp3y"] = np.where(ok3 & (vol3 > 0), excess / vol3, np.nan)
            res["srt3y"] = np.where(ok3 & (dd > 0), excess / dd, np.nan)
        del Xs, lr, sr

    # ---- up / down capture, last 36 complete months
    if have_b:
        me = month_end_rows(calw, t)
        if len(me) >= 37:
            me = me[-37:]
            M = X[me]
            with np.errstate(divide="ignore", invalid="ignore"):
                rm = M[1:] / M[:-1] - 1.0
            okm = first_tr <= np.datetime64(calw[me[0]], "ns")
            rb = rm[:, b]
            if np.all(np.isfinite(rb)):
                with np.errstate(divide="ignore", invalid="ignore"):
                    up, dn = capture_ratios(rm, rb)
                res["upc3y"] = np.where(okm, up, np.nan)
                res["dnc3y"] = np.where(okm, dn, np.nan)

    # ---- trend on px: SMAs, RSI
    for n, key in ((50, "ma50"), (200, "ma200")):
        if T >= n:
            okn = first_px <= np.datetime64(calw[t - n + 1], "ns")
            with np.errstate(divide="ignore", invalid="ignore"):
                res[key] = np.where(okn, P[t] / P[t - n + 1:t + 1].mean(axis=0) - 1.0, np.nan)
    K = min(T, 500)
    rsi = rsi_last(P[T - K:])
    okr = first_px <= np.datetime64(calw[max(0, t - 14)], "ns")
    res["rsi"] = np.where(okr & (T > 14), rsi, np.nan)

    # ---- relative strength vs SPY
    if have_b:
        for w in ("1m", "3m"):
            with np.errstate(invalid="ignore"):
                res[f"rs{w}"] = (1.0 + res[f"r{w}"]) / (1.0 + res[f"r{w}"][b]) - 1.0

    # ---- stale funds: last bar > STALE_SESSIONS sessions behind the as_of -> no metrics
    lastpos = np.searchsorted(cal, last_any, side="right") - 1
    behind = (len(cal) - 1) - lastpos
    stale_mask = (behind > STALE_SESSIONS) & ~np.isnat(last_any)
    stale = {str(syms[j]): str(pd.Timestamp(last_any[j]).date())
             for j in np.nonzero(stale_mask)[0]}

    # ---- weekly series for charts (last session of each week, <= weekly_years)
    wk_from = np.datetime64(as_of_ts - pd.DateOffset(years=weekly_years), "ns")
    cw = pd.DatetimeIndex(calw)
    per = cw.to_period("W-SUN")
    lastwk = np.r_[per[1:] != per[:-1], True]
    wrows = np.nonzero(lastwk & (calw >= wk_from))[0]
    WX, WP = X[wrows], P[wrows]
    wdates = calw[wrows]
    valid = (wdates[:, None] >= first_tr[None, :]) & np.isfinite(WX)
    valid &= ~stale_mask[None, :] | (wdates[:, None] <= last_any[None, :])
    rr, cc = np.nonzero(valid)
    weekly = pd.DataFrame({
        "sym": pd.Categorical.from_codes(cc.astype(np.int32), categories=syms),
        "date": wdates[rr], "tr": WX[rr, cc], "px": WP[rr, cc]})
    weekly = weekly.sort_values(["sym", "date"], kind="stable").reset_index(drop=True)

    # ---- assemble (stale funds excluded: see DATA REPAIRS)
    m = {}
    has_data = (~np.isnat(first_tr) | ~np.isnat(first_px)) & ~stale_mask
    for j in np.nonzero(has_data)[0]:
        row = {}
        for k in KEYS:
            v = res[k][j]
            row[k] = round(float(v), ROUND.get(k, 6)) if np.isfinite(v) else None
        m[str(syms[j])] = row
    # dq: flagged dates inside a computed window = from the first bar to the as_of
    as_of_s = str(as_of_ts.date())
    dq = {}
    for j, flags in guard.items():
        s = str(syms[j])
        if s not in m:
            continue
        lo = min(str(pd.Timestamp(x).date()) for x in (first_tr[j], first_px[j]) if not np.isnat(x))
        keep_f = [f for f in flags if lo <= f[0] <= as_of_s]
        if keep_f:
            dq[s] = keep_f
    info = {
        "as_of": str(as_of_ts.date()), "n": len(m), "bench": bench,
        "cash": {"sym": cash if isinstance(cash, str) else None,
                 "a3y": None if cash3y is None else round(cash3y, 6)},
        "sessions": int(len(cal)), "window_sessions": int(T), "dropped_offcal": dropped_offcal,
        "anchors": {w: (str(pd.Timestamp(calw[a]).date()) if a >= 0 else None)
                    for w, (a, _) in anchors.items()},
        "first": {str(syms[j]): str(pd.Timestamp(first_tr[j]).date())
                  for j in np.nonzero(~np.isnat(first_tr))[0]},
        "stale": stale, "weekly_rows": int(len(weekly)),
        "dq": dq, "exdiv": exdiv,
        "compute_s": round(time.time() - t_start, 1),
    }
    return m, info, weekly


# -------------------------------------------------------------------- I/O
def _atomic_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def _atomic_parquet(df, path):
    path = Path(path)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    df.to_parquet(tmp, index=False, compression="zstd")
    os.replace(tmp, path)


def peak_rss_mb():
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(r / (1024 * 1024) if sys.platform == "darwin" else r / 1024, 0)


UND_KEYS = ["r1d", "r1w", "r2w", "r3w", "r1m", "r3m", "r6m", "rytd", "r1y", "vol1y", "mdd1y"]


def underlying_metrics(funds_df, root, as_of, log=print):
    """Returns of the STOCKS single-stock leveraged funds multiply (data/etf/und/bars.parquet,
    fetch_etf_bars.py --update --und), computed by the same compute() on the funds' calendar
    (SPY sessions) and as_of, so a fund's decay compares like with like.
    -> {stock_tvsym: {UND_KEYS}} ({} when the store is absent). Their own ex-date lag is not
    repaired (no scanner dividends for stocks): it can move a window by one session's dividend
    only when the window starts or ends on an ex-date."""
    p = Path(root) / "und" / "bars.parquet"
    if not p.exists():
        return {}
    u = pd.read_parquet(p, columns=["sym", "date", "tr", "px"])
    u["sym"] = u["sym"].astype(str)
    syms = sorted(set(u["sym"]))
    ref = funds_df[funds_df["sym"].isin([BENCH, CASH])].copy()      # calendar + cash from the funds
    ref["sym"] = ref["sym"].astype(str)
    um, _, _ = compute(pd.concat([u, ref], ignore_index=True), as_of=as_of, log=lambda *a, **k: None)
    out = {s: {k: um[s].get(k) for k in UND_KEYS} for s in syms if s in um}
    log(f"etf_metrics: {len(out)} underlying stocks (single-stock funds) on the same calendar")
    return out


CASH_OK = {"a3y_lo": 0.0, "a3y_hi": 0.10, "vol1y_max": 0.03, "mdd1y_min": -0.02}


def check_cash(df_m, cand, bench, as_of=None):
    """Is `cand` usable as the market's cash rate? Computed on [bench, cand] alone (cheap).
    -> {"sym", "ok", "a3y", "note"}; ok needs >= 3y of history (a3y not null), a3y within
    CASH_OK, 1Y vol and drawdown of a cash fund, and no data-guard flag."""
    out = {"sym": cand, "ok": False, "a3y": None}
    if not cand:
        out["note"] = "no local cash/T-bill fund listed: Sharpe/Sortino use a cash rate of 0"
        return out
    sub = df_m.loc[df_m["sym"].isin([bench, cand]), ["sym", "date", "tr", "px"]]
    sub["sym"] = sub["sym"].astype(str)
    if cand not in set(sub["sym"]):
        out["note"] = f"{cand} has no daily bars: Sharpe/Sortino use a cash rate of 0"
        return out
    try:
        m, info, _ = compute(sub, bench=bench, cash=0.0, as_of=as_of, log=lambda *a, **k: None)
    except ValueError as e:
        out["note"] = f"{cand}: {e}: cash rate 0"
        return out
    c = m.get(cand) or {}
    a3, vol, mdd = c.get("a3y"), c.get("vol1y"), c.get("mdd1y")
    out.update(a3y=a3, vol1y=vol, mdd1y=mdd)
    why = []
    if a3 is None:
        why.append("under 3 years of daily history")
    elif not (CASH_OK["a3y_lo"] <= a3 <= CASH_OK["a3y_hi"]):
        why.append(f"3Y total return {a3:.2%}/yr does not look like a short rate")
    if vol is None or vol > CASH_OK["vol1y_max"]:
        why.append(f"1Y volatility {vol if vol is None else f'{vol:.2%}'} too high for cash")
    if mdd is None or mdd < CASH_OK["mdd1y_min"]:
        why.append(f"1Y drawdown {mdd if mdd is None else f'{mdd:.2%}'} too deep for cash")
    if (info.get("dq") or {}).get(cand):
        why.append("data-guard flags in its history")
    if why:
        out["note"] = f"{ec.plain(cand)} rejected ({'; '.join(why)}): Sharpe/Sortino use a cash rate of 0"
    else:
        out["ok"] = True
        out["note"] = f"cash = {ec.plain(cand)} 3Y total return {a3:.2%}/yr"
    return out


def run(root=None, as_of=None):
    root = Path(root) if root else ETF_DIR
    t0 = time.time()
    df = pd.read_parquet(root / "bars.parquet", columns=["sym", "date", "tr", "px"])
    t_read = time.time() - t0
    # one market at a time: compute(only=...) copies just that market's rows (peak ~ the US run's)
    df["sym"] = df["sym"].astype("category")
    syms_by_mk = {}
    for sym in df["sym"].cat.categories:
        syms_by_mk.setdefault(ec.market_of(sym), set()).add(str(sym))
    divs = load_divs(root / "scan.json")
    m_all, weekly_parts, mk_info, dq_all, stale_all, first_all = {}, [], {}, {}, {}, {}
    exdiv_all = {"adjusted": {}, "applied": 0, "unusable": 0}
    info_us, und = None, {}
    for M in ec.MARKETS:
        mk = M["id"]
        syms = syms_by_mk.get(mk)
        if not syms:
            continue
        if M["bench"] not in syms:
            print(f"etf_metrics: {mk}: benchmark {M['bench']} has no bars - {mk} skipped "
                  f"({len(syms)} funds fall back to TradingView's figures)")
            continue
        if mk == "US":
            cash, cash_info = M["cash"], None
        else:
            cash_info = check_cash(df, M.get("cash"), M["bench"], as_of)
            cash = M["cash"] if cash_info["ok"] else 0.0
        m, info, weekly = compute(df, bench=M["bench"], cash=cash, as_of=as_of,
                                  divs=divs, log=lambda *a, **k: None, only=syms)
        if mk == "US":
            info_us = info
            und = underlying_metrics(df, root, info["as_of"])
            cash_info = {"sym": M["cash"], "ok": info["cash"]["a3y"] is not None,
                         "a3y": info["cash"]["a3y"]}
        m_all.update(m)
        weekly["sym"] = weekly["sym"].astype(str)
        weekly_parts.append(weekly)
        dq_all.update(info["dq"])
        stale_all.update(info["stale"])
        first_all.update(info["first"])
        exdiv_all["adjusted"].update(info["exdiv"]["adjusted"])
        exdiv_all["applied"] += info["exdiv"]["applied"]
        exdiv_all["unusable"] += info["exdiv"]["unusable"]
        mk_info[mk] = {"as_of": info["as_of"], "n": info["n"], "bench": M["bench"], "cash": cash_info,
                       "sessions": info["sessions"], "anchors": info["anchors"],
                       "stale_n": len(info["stale"]), "dq_n": len(info["dq"]),
                       "exdiv_adjusted_n": len(info["exdiv"]["adjusted"]),
                       "compute_s": info["compute_s"]}
        print(f"etf_metrics: {mk}: {info['n']} funds as of {info['as_of']} vs {M['bench']}; "
              f"cash {cash_info.get('note') or cash_info.get('a3y')}; stale {len(info['stale'])}; "
              f"dq {len(info['dq'])}; ex-date lag repaired {len(info['exdiv']['adjusted'])}; "
              f"{info['compute_s']}s")
    del df
    if info_us is None:
        raise ValueError("no US benchmark bars (AMEX:SPY) - metrics not written")
    weekly = pd.concat(weekly_parts, ignore_index=True) if weekly_parts else pd.DataFrame(
        columns=["sym", "date", "tr", "px"])
    weekly["sym"] = weekly["sym"].astype("category")
    info = dict(info_us, n=len(m_all), stale=stale_all, first=first_all, dq=dq_all, exdiv=exdiv_all,
                weekly_rows=int(len(weekly)))
    payload = {"as_of": info["as_of"], "generated": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
               "v": 1, "keys": KEYS, "bench": info["bench"], "cash": info["cash"], "n": info["n"],
               "anchors": info["anchors"], "markets": mk_info, "stale": info["stale"], "first": info["first"],
               "dq": info["dq"],
               "exdiv": {"adjusted_n": len(info["exdiv"]["adjusted"]),
                         "applied_n": info["exdiv"]["applied"],
                         "unusable_n": info["exdiv"]["unusable"],
                         "adjusted": info["exdiv"]["adjusted"]},
               "m": m_all, "und_keys": UND_KEYS, "und": und}
    _atomic_bytes(root / "metrics.json",
                  json.dumps(payload, separators=(",", ":"), allow_nan=False).encode())
    _atomic_parquet(weekly, root / "weekly.parquet")
    info["read_s"] = round(t_read, 1)
    info["total_s"] = round(time.time() - t0, 1)
    info["peak_rss_mb"] = peak_rss_mb()
    info["markets"] = mk_info
    print(f"etf_metrics: {info['n']} funds in {len(mk_info)} markets (US as of {info['as_of']}); weekly "
          f"{info['weekly_rows']} rows; stale {len(info['stale'])}; off-calendar bars dropped (US) "
          f"{info['dropped_offcal']}; dq flags on {len(info['dq'])} funds; ex-date lag repaired "
          f"{len(info['exdiv']['adjusted'])} (TradingView already applied {info['exdiv']['applied']}); "
          f"US cash 3Y {info['cash']['a3y']}; read {info['read_s']}s total {info['total_s']}s; "
          f"peak RSS {info['peak_rss_mb']} MB")
    return payload, info


# --------------------------------------------------------------- validation
VALIDATE = ["AMEX:SPY", "NASDAQ:QQQ", "AMEX:SCHD", "AMEX:JEPI", "NASDAQ:TLT", "AMEX:GLD",
            "NASDAQ:TQQQ", "NASDAQ:SOXL", "NASDAQ:SQQQ", "NASDAQ:IBIT"]


def _scan_fields(syms, fields):
    import ssl
    import urllib.request
    try:
        import certifi
        ctx = ssl.create_default_context(cafile=certifi.where())
    except ImportError:  # pragma: no cover
        ctx = ssl.create_default_context()
    body = json.dumps({"symbols": {"tickers": list(syms)}, "columns": list(fields)}).encode()
    req = urllib.request.Request("https://scanner.tradingview.com/america/scan", data=body, headers={
        "Content-Type": "application/json", "User-Agent": "Mozilla/5.0",
        "Origin": "https://www.tradingview.com", "Referer": "https://www.tradingview.com/"})
    with urllib.request.urlopen(req, timeout=60, context=ctx) as r:
        payload = json.load(r)
    return {d["s"]: dict(zip(fields, d["d"])) for d in payload.get("data", [])}


def validate(root=None, live=False):
    """r1y vs the scanner's nav_total_return.1Y (<= 1pp) and p1y vs Perf.Y (<= 0.5pp)
    for VALIDATE; coverage of r1y / r5y among funds aged >= 1y / 5y (launch_date)."""
    root = Path(root) if root else ETF_DIR
    met = json.loads((root / "metrics.json").read_text())
    m = met["m"]
    scan = None
    if not live and (root / "scan.json").exists():
        scan = json.loads((root / "scan.json").read_text()).get("rows")
    fields = ["nav_total_return.1Y", "Perf.Y", "close", "close[1]", "launch_date", "time"]
    if scan is None:
        scan = _scan_fields(VALIDATE, fields)
    print(f"metrics as_of {met['as_of']}  (scanner values are live at the scan time)")
    print(f"{'fund':<12}{'r1y':>9}{'navTR1Y':>9}{'d_pp':>7}  {'p1y':>9}{'Perf.Y':>9}{'d_pp':>7}  verdict")
    rows = []
    for s in VALIDATE:
        mm, sc = m.get(s) or {}, scan.get(s) or {}
        r1y, p1y = mm.get("r1y"), mm.get("p1y")
        nav, perf = sc.get("nav_total_return.1Y"), sc.get("Perf.Y")
        d1 = None if r1y is None or nav is None else 100 * r1y - nav
        d2 = None if p1y is None or perf is None else 100 * p1y - perf
        ok = (d1 is not None and abs(d1) <= 1.0) and (d2 is not None and abs(d2) <= 0.5)
        f = lambda v, pct=True: "   n/a" if v is None else (f"{100 * v:8.2f}%" if pct else f"{v:8.2f}%")
        g = lambda v: "   n/a" if v is None else f"{v:+6.2f}"
        print(f"{s:<12}{f(r1y)}{f(nav, False)}{g(d1)}  {f(p1y)}{f(perf, False)}{g(d2)}  "
              f"{'OK' if ok else 'CHECK'}")
        rows.append({"sym": s, "r1y": r1y, "nav1y": nav, "d_tr_pp": d1, "p1y": p1y, "perf_y": perf,
                     "d_px_pp": d2, "ok": ok})
    # coverage
    allscan = None
    if (root / "scan.json").exists():
        allscan = json.loads((root / "scan.json").read_text()).get("rows") or {}
    cov = {}
    if allscan:
        as_of = pd.Timestamp(met["as_of"])
        for yrs, key in ((1, "r1y"), (5, "r5y")):
            aged = [s for s, r in allscan.items() if isinstance(r.get("launch_date"), (int, float))
                    and as_of - pd.Timestamp(int(r["launch_date"]), unit="s") >= pd.Timedelta(days=int(365.25 * yrs) + 3)]
            have = [s for s in aged if (m.get(s) or {}).get(key) is not None]
            cov[key] = {"aged": len(aged), "with": len(have),
                        "pct": round(100 * len(have) / max(1, len(aged)), 1)}
        cov["in_bars"] = {"universe": len(allscan), "with_metrics": sum(1 for s in allscan if s in m)}
        print("coverage:", json.dumps(cov))
    return rows, cov


def main(argv=None):
    ap = argparse.ArgumentParser(description="ETF metrics -> data/etf/metrics.json + weekly.parquet")
    ap.add_argument("--root", help="data dir (default data/etf)")
    ap.add_argument("--as-of", help="compute as of this date (default: last SPY bar)")
    ap.add_argument("--validate", action="store_true", help="compare with scanner fields after computing")
    ap.add_argument("--validate-only", action="store_true")
    ap.add_argument("--live", action="store_true", help="validate against a live scanner call")
    a = ap.parse_args(argv)
    if not a.validate_only:
        run(a.root, a.as_of)
    if a.validate or a.validate_only:
        validate(a.root, live=a.live)
    return 0


if __name__ == "__main__":
    sys.exit(main())
