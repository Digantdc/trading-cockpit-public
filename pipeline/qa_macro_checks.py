#!/usr/bin/env python3
"""qa_macro_checks.py — C19-C23: the Macro insight layer and its corrected feeds.

NUMBERING. The engagement plan (macro_insights/GAP_ANALYSIS.md P0-9/P0-14)
called these C18-C22; a peer session shipped C18 first (qa_stale_series.py,
ohlcv per-symbol staleness, 2026-09-25 18:22), so they ship shifted by one:
plan C18 -> C19 freshness, C19 -> C20 value sanity, C20 -> C21 cross-face,
C21 -> C22 insight integrity, C22 -> C23 size budget. Two checks never share
an id (cockpit/health.py keys its RED alerts by id).

Imported by qa_checks.py (same read-only contract: never imports an engine;
reads web/data/*.json, data/*.parquet, data/insights_basetable.json and the
pipeline/xasset_symbols.json registry; writes nothing). Keyed to the Macro
Insights engagement (2026-09-25, macro_insights/GAP_ANALYSIS.md R8, P0-9,
P0-14, critic items 10 and 19):

  C19  freshness + session coverage per series: fx.json / macro.json /
       commodities.json / crypto.json rows, the stores behind them
       (fx_series, macro_series, commodity_curves), macro_insights.json
       freshness[] re-aged today, and data/xasset_history.parquet against the
       registry's expected_lag_days.  Historical catch: FX missing 68
       weekdays, BTC 21 of 77 days, ATR/carry frozen since 09-01 on screen.
  C20  value sanity: v <= 0, |d1D| > 8 sigma (trailing, today excluded), a
       d1D taken across a missing session, the 2Y-5Y curve impossibility
       (TW02Y 4.50 over TW05Y 1.84, co-flagged with C17), a commodity row
       whose price is not its own curve front, an adjusted futures level
       <= 0 used as a price (Brent back-adjusted to -55).
  C21  cross-face agreement: BTC / CL / GOLD d1D on Gauges vs Crypto /
       Commodities within 0.05 pp on the same settled session; FX crosses
       on Gauges vs the FX board; one instrument, one row (^NSEI/NIFTY).
  C22  insight integrity: every label in macro_insights.json equals the
       basetable's (same rule_hash); every VALIDATED row passes the gate
       (n_eff >= 20, n_episodes >= 10, q <= 0.10, CI excludes 0, halves
       agree); basetable <= 10 days; a verdict word needs a VALIDATED term;
       no verdict term rests on a stale input.
  C23  size budget: macro_insights.json <= 150 KB; no published web/ file
       > 25 MiB (Cloudflare Pages rejects the whole deploy).

BURN-IN. All five are AMBER-only through MI_BURN_IN_UNTIL (2026-10-09, ten
sessions): the gate is already chronically RED and blocks the 06:15 publish,
so a brand-new check must earn trust before it can hold a publish back. Each
finding still carries its native severity; a native RED is emitted as AMBER
with a note until the date passes, then as RED.
"""
import datetime as dt
import json
import math
import os
from collections import Counter, defaultdict

import numpy as np
import pandas as pd

try:
    from market_calendar import is_us_session          # leaf module, allowed
except Exception:                                      # pragma: no cover
    def is_us_session(ts):
        return pd.Timestamp(ts).dayofweek < 5

try:
    import yield_guard                                  # leaf module, allowed
except Exception:                                      # pragma: no cover
    yield_guard = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MI_BURN_IN_UNTIL = dt.date(2026, 10, 9)
BURN_IN_NOTE = (f" [burn-in through {MI_BURN_IN_UNTIL}: emitted AMBER; "
                f"reads RED from {MI_BURN_IN_UNTIL + dt.timedelta(days=1)}]")

FEED_MAX_BYTES = 150 * 1024          # macro_insights.json budget (FEED_SCHEMA §2)
PAGES_CAP = 25 * 1024 * 1024         # Cloudflare Pages per-file cap (26,214,400 B)
PAGES_WARN = 24 * 1024 * 1024
BASETABLE_MAX_DAYS = 10
DEFAULT_LAG = 2                      # business days, the registry's daily default
SWING_AMBER, SWING_RED = 5, 10       # ATR / carry store age (DESIGN_fx P0 "fx_store_age")
COVER_N = 20                         # trailing sessions examined for holes
SIGMA_K = 8.0                        # |d1D| > 8 sigma
SIGMA_N = 60                         # prior returns behind sigma
AGREE_PP, AGREE_RED_PP = 0.05, 0.25  # cross-face d1D tolerance, pp
CURVE_DEV = 1.0                      # pp; mirrors engine_fx.CURVE_DEV
CURVE_BASE = (310, 60)               # sessions 310..60 before the latest
N_EFF_MIN, N_EPISODES_MIN, Q_MAX = 20, 10, 0.10   # insights_lib VALIDATED gate

# Registry kinds whose close is a PRICE (v <= 0 impossible, pct returns) vs a
# level in percentage points (differences). Everything else (COT, on-chain,
# breadth, sentiment, monthly macro) is a count or a report and sits out C20.
PRICE_KINDS = {"future", "etf", "crypto", "equity_index", "equity", "fx",
               "fx_index", "vol_index", "commodity_index", "commodity_spot"}
DIFF_KINDS = {"rate", "rate_spread"}
REPORT_KINDS = {"cot", "macro_weekly", "macro_monthly", "sentiment"}
US_PREFIXES = {"AMEX", "NASDAQ", "NYSE", "NYSEARCA", "ARCA", "BATS", "CBOE",
               "SP", "DJ"}

# macro.json row `tv` -> data/macro_series.parquet ticker. A mirror of
# engine_macro.TV_MAP + TV_LINK_EXTRA (qa never imports an engine); NSE:/BSE:
# rows are stored under their own TV ticker. A row missing here is counted as
# "unmapped" and sits out the store checks — it never produces a finding.
MACRO_TV_TO_STORE = {
    "CME_MINI:ES1!": "ES=F", "CME_MINI:NQ1!": "NQ=F", "CME_MINI:RTY1!": "RTY=F",
    "CBOT:ZN1!": "ZN=F", "AMEX:SPY": "SPY", "NASDAQ:QQQ": "QQQ",
    "NASDAQ:SMH": "SMH", "AMEX:IWM": "IWM", "NASDAQ:SOX": "^SOX",
    "NASDAQ:NDX": "^NDX", "SP:SPX": "^GSPC", "DJ:DJI": "^DJI",
    "TVC:IXIC": "^IXIC", "TVC:RUT": "^RUT", "CBOE:VIX": "^VIX",
    "CBOE:VIX3M": "^VIX3M", "CBOE:VVIX": "^VVIX", "TVC:MOVE": "^MOVE",
    "AMEX:HYG": "HYG", "AMEX:LQD": "LQD", "TVC:US03MY": "^IRX",
    "TVC:US02Y": "2YY=F", "TVC:US05Y": "^FVX", "TVC:US10Y": "^TNX",
    "TVC:US30Y": "^TYX", "NYMEX:CL1!": "CL=F", "COMEX:GC1!": "GC=F",
    "TVC:DXY": "DX-Y.NYB", "INDEX:BTCUSD": "BTC-USD", "KRX:KOSPI": "^KS11",
    "TWSE:IX0001": "^TWII", "TVC:NI225": "^N225", "TVC:HSI": "^HSI",
}
# Session calendar a macro row is held to when its own symbol is not in the
# xasset store: TradingView's own bars for a same-venue instrument. A day the
# reference printed is a session; a day it did not is a holiday, never a hole.
MACRO_REF_BY_CLS = {"Futures": "NYMEX:CL1!", "Rates": "TVC:US10Y",
                    "Index/ETF": "SP:SPX", "Volatility": "CBOE:VIX",
                    "Credit": "AMEX:HYG", "Commodity": "NYMEX:CL1!",
                    "Crypto": "INDEX:BTCUSD"}
MACRO_REF_BY_REGION = {"India": "NSE:NIFTY", "India Index": "NSE:NIFTY",
                       "India Sector": "NSE:NIFTY", "India Ratio": "NSE:NIFTY"}

# Same-instrument pairs across faces (C21): Gauges symbol -> (feed, key field, key)
C21_PAIRS = {"CL": ("commodities.json", "root", "CL"),
             "GOLD": ("commodities.json", "root", "GC")}


# ------------------------------------------------------------------ helpers

def _num(x):
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    return x if math.isfinite(x) else None


def _date(s):
    if s is None:
        return None
    if isinstance(s, dt.datetime):
        return s.date()
    if isinstance(s, dt.date):
        return s
    try:
        return dt.date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


def bdays(a, b):
    """Business days (Mon-Fri) from a to b, the insights_lib.freshness rule."""
    if a is None or b is None:
        return None
    return int(np.busday_count(a, b)) if b >= a else -int(np.busday_count(b, a))


def cdays(a, b):
    if a is None or b is None:
        return None
    return (b - a).days


def _ex(items, k=6):
    items = list(items)
    more = f" (+{len(items) - k} more)" if len(items) > k else ""
    return "; ".join(str(i) for i in items[:k]) + more


def _runs(holes, cand):
    """Group holes into runs of consecutive candidate sessions."""
    pos = {d: i for i, d in enumerate(cand)}
    idx = sorted(pos[h] for h in holes if h in pos)
    runs, cur = [], []
    for i in idx:
        if cur and i != cur[-1] + 1:
            runs.append(cur)
            cur = []
        cur.append(i)
    if cur:
        runs.append(cur)
    return [[cand[i] for i in r] for r in runs]


def _prev_weekday(d):
    d = d - dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


def _weekdays_back(end, n):
    out, d = [], end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= dt.timedelta(days=1)
    return out[::-1]


def _legs(pair):
    return [c for c in str(pair or "").split("/") if c and c != "USD"]


# ---------------------------------------------------------------- context

class Ctx:
    """Paths, today, burn-in state and lazily loaded inputs for C19-C23.

    `paths` overrides any single input by its file name (fixtures, tests):
    e.g. {"fx.json": "/tmp/x/fx.json", "fx_series.parquet": "..."}."""

    def __init__(self, root=ROOT, today=None, burn_in=None, paths=None):
        self.root = root
        self.web = os.path.join(root, "web", "data")
        self.data = os.path.join(root, "data")
        self.today = today or dt.date.today()
        self.burn_in = (self.today <= MI_BURN_IN_UNTIL) if burn_in is None else burn_in
        self.paths = dict(paths or {})
        self._c = {}
        self.native = Counter()        # (cid, native severity) -> n
        self.emitted = defaultdict(lambda: "OK")

    # -- paths ------------------------------------------------------------
    def path(self, name):
        if name in self.paths:
            return self.paths[name]
        if name == "xasset_symbols.json":
            return os.path.join(self.root, "pipeline", name)
        if name == "web_root":
            return os.path.join(self.root, "web")
        if name.endswith(".parquet") or name == "insights_basetable.json":
            return os.path.join(self.data, name)
        return os.path.join(self.web, name)

    # -- reporting --------------------------------------------------------
    def add(self, rep, cid, sev, dataset, market, measured, threshold, verdict):
        self.native[(cid, sev)] += 1
        if sev == "RED" and self.burn_in:
            sev, verdict = "AMBER", verdict + BURN_IN_NOTE
        order = {"OK": 0, "AMBER": 1, "RED": 2}
        if order[sev] > order[self.emitted[cid]]:
            self.emitted[cid] = sev
        rep.add(cid, sev, dataset, market, measured, threshold, verdict)

    # -- loaders ----------------------------------------------------------
    def json(self, name):
        key = ("json", name)
        if key not in self._c:
            try:
                with open(self.path(name)) as fh:
                    self._c[key] = json.load(fh)
            except Exception:                              # noqa: BLE001
                self._c[key] = None
        return self._c[key]

    def reg(self):
        j = self.json("xasset_symbols.json") or {}
        return j.get("symbols") or {}

    def parquet(self, name, columns=None, filters=None):
        key = ("pq", name, tuple(columns or ()), repr(filters))
        if key not in self._c:
            p = self.path(name)
            try:
                self._c[key] = (pd.read_parquet(p, columns=columns, filters=filters)
                                if os.path.exists(p) else None)
            except Exception:                              # noqa: BLE001
                self._c[key] = None
        return self._c[key]

    def xfinal(self):
        """Final bars of the cross-asset store: symbol, date (python date), close."""
        if "xfinal" not in self._c:
            df = self.parquet("xasset_history.parquet",
                              columns=["symbol", "session_date", "close", "final"])
            if df is None:
                self._c["xfinal"] = None
            else:
                df = df[df["final"].astype(bool)].copy()
                df["date"] = pd.to_datetime(df["session_date"]).dt.date
                self._c["xfinal"] = df[["symbol", "date", "close"]].sort_values(
                    ["symbol", "date"])
        return self._c["xfinal"]

    def xseries(self, sym):
        """date -> close (final bars) for one store symbol, or None."""
        if "xs" not in self._c:
            df = self.xfinal()
            self._c["xs"] = ({} if df is None else
                             {s: pd.Series(g["close"].values, index=list(g["date"]))
                              for s, g in df.groupby("symbol", sort=False)})
        return self._c["xs"].get(sym)

    def xdates(self, sym):
        s = self.xseries(sym)
        return None if s is None else list(s.index)

    def store_dates(self, name, key_col, date_col):
        """{key: set(dates)} for a long store (fx_series, macro_series)."""
        k = ("sd", name)
        if k not in self._c:
            df = self.parquet(name, columns=[key_col, date_col])
            if df is None:
                self._c[k] = None
            else:
                d = pd.to_datetime(df[date_col]).dt.date
                self._c[k] = {s: set(g) for s, g in d.groupby(df[key_col])}
        return self._c[k]


# ============================================================== C19

def _feed_age_rows(ctx, rows, lag_of, cal_of):
    """[(label, age, lag)] for rows whose age exceeds their expected lag."""
    out = []
    for label, d, key in rows:
        lag = lag_of(key)
        age = cdays(d, ctx.today) if cal_of(key) else bdays(d, ctx.today)
        if age is None:
            out.append((label, None, lag))
        elif age > lag:
            out.append((label, age, lag))
    return out


def _report_age(rep, ctx, cid, dataset, stale, n_total, what):
    """One AMBER/RED row for a list of (label, age, lag); returns n clean."""
    if not stale:
        return 1
    red = [s for s in stale if s[1] is None or s[1] > 2 * s[2]]
    sev = "RED" if red else "AMBER"
    ctx.add(rep, cid, sev, dataset, None, f"{len(stale)} of {n_total} stale",
            "age <= expected lag (RED > 2x)",
            f"{len(stale)} of {n_total} {what} are older than their expected lag "
            f"(business days; calendar days for 24/7 series) as of {ctx.today}: "
            + _ex(f"{lbl} {('no date' if a is None else f'{a}d')} vs {lag}d"
                  for lbl, a, lag in sorted(stale, key=lambda s: -(s[1] or 999)))
            + ". A value this old is shown as current.")
    return 0


def c19_freshness(rep, ctx):
    """C19 — per-series age vs expected lag, and session coverage (holes)."""
    reg = ctx.reg()
    today = ctx.today
    n_ok = 0

    def lag_of(sym):
        r = reg.get(sym) or {}
        return int(r.get("expected_lag_days") or DEFAULT_LAG)

    def cal_of(sym):
        return (reg.get(sym) or {}).get("session_rule") == "utc"

    # ---- fx.json rows + swing block ---------------------------------------
    fx = ctx.json("fx.json")
    if not isinstance(fx, dict):
        ctx.add(rep, "C19", "AMBER", "fx.json", None, "missing", "present",
                "fx.json did not load; FX freshness was not checked.")
    else:
        env = _date(fx.get("as_of"))
        rows = fx.get("rows") or []
        items = [(r.get("pair"), _date(r.get("last_date")) or env,
                  "FX_IDC:" + str(r.get("pair") or "").replace("/", ""))
                 for r in rows]
        n_ok += _report_age(rep, ctx, "C19", "fx.json",
                            _feed_age_rows(ctx, items, lag_of, lambda k: False),
                            len(rows), "FX board rows")
        miss, old = [], []
        for r in rows:
            for key, val in (("atr_as_of", "atr_pct"), ("carry_as_of", "carry")):
                if _num(r.get(val)) is None:
                    continue                     # blank by design (no input / too old)
                a = _date(r.get(key))
                if a is None:
                    miss.append(f"{r.get('pair')} {val}")
                    continue
                age = bdays(a, today)
                if age > SWING_AMBER:
                    old.append((f"{r.get('pair')} {val} {a}", age))
        if miss:
            ctx.add(rep, "C19", "RED", "fx.json", None, f"{len(miss)} undated",
                    "every ATR/carry value carries its as_of",
                    f"{len(miss)} FX swing values (ATR %, carry) have no as_of stamp, so "
                    f"nothing can tell a frozen store from a live one (the 09-01 freeze): "
                    + _ex(miss) + ".")
        if old:
            sev = "RED" if any(a > SWING_RED for _, a in old) else "AMBER"
            ctx.add(rep, "C19", sev, "fx.json", None, f"{len(old)} old",
                    f"ATR/carry <= {SWING_AMBER} sessions (RED > {SWING_RED})",
                    f"{len(old)} FX swing values rest on ATR/carry inputs older than "
                    f"{SWING_AMBER} business days: " + _ex(f"{s} ({a}d)" for s, a in old)
                    + ". fetch_fx_swing.py must run before engine_fx in the close run.")
        if not miss and not old:
            n_ok += 1

        # ---- fx_series coverage: FX_IDC prints every weekday -------------
        sd = ctx.store_dates("fx_series.parquet", "symbol", "date")
        legs = sorted({c for r in rows for c in _legs(r.get("pair"))})
        if sd is None:
            ctx.add(rep, "C19", "AMBER", "fx_series.parquet", None, "missing", "-",
                    "fx_series.parquet did not load; FX session coverage not checked.")
        else:
            holes, stale = [], []
            for c in legs:
                ds = sd.get(c)
                if not ds:
                    holes.append(f"{c} absent")
                    continue
                last = max(ds)
                cand = _weekdays_back(last, COVER_N)
                miss_d = [d for d in cand if d not in ds]
                if miss_d:
                    holes.append(f"{c} {len(miss_d)} ({', '.join(d.strftime('%m-%d') for d in miss_d[:5])})")
                if bdays(last, today) > DEFAULT_LAG:
                    stale.append((c, bdays(last, today), DEFAULT_LAG))
            if holes:
                ctx.add(rep, "C19", "AMBER", "fx_series.parquet", None,
                        f"{len(holes)} legs with holes", f"0 missing weekdays in last {COVER_N}",
                        f"{len(holes)} of {len(legs)} currencies miss weekday sessions in "
                        f"their last {COVER_N} (TradingView FX_IDC prints every weekday, so "
                        f"each is a lost session, the R1 wall-clock failure): "
                        + _ex(holes) + ".")
            else:
                n_ok += 1
            n_ok += _report_age(rep, ctx, "C19", "fx_series.parquet",
                                [(c, a, l) for c, a, l in stale], len(legs),
                                "FX store currencies")

    # ---- macro.json rows + macro_series coverage --------------------------
    mj = ctx.json("macro.json")
    if not isinstance(mj, dict):
        ctx.add(rep, "C19", "AMBER", "macro.json", None, "missing", "present",
                "macro.json did not load; Gauges freshness was not checked.")
    else:
        env = _date(mj.get("as_of"))
        rows = mj.get("rows") or []
        items = [(r.get("symbol"), _date(r.get("asof")) or env, r.get("tv"))
                 for r in rows]
        crypto_tv = {r.get("tv") for r in rows if r.get("cls") == "Crypto"}
        n_ok += _report_age(rep, ctx, "C19", "macro.json",
                            _feed_age_rows(ctx, items, lag_of,
                                           lambda k: cal_of(k) or k in crypto_tv),
                            len(rows), "Gauges rows")
        flagged = [r.get("symbol") for r in rows if r.get("stale")]
        for blk, b in (mj.get("block_asof") or {}).items():
            flagged += [f"{blk}:{s}" for s in (b or {}).get("stale") or []]
        if flagged:
            ctx.add(rep, "C19", "AMBER", "macro.json", None, f"{len(flagged)} stale",
                    "engine stale flags empty",
                    f"engine_macro marks {len(flagged)} Gauges row(s) stale: "
                    + _ex(flagged) + ".")
        else:
            n_ok += 1
        holes, unmapped, checked = _macro_store_holes(ctx, rows)
        if holes:
            ctx.add(rep, "C19", "AMBER", "macro_series.parquet", None,
                    f"{len(holes)} series with holes",
                    f"0 missing sessions in last {COVER_N} (TV reference calendar)",
                    f"{len(holes)} of {checked} Gauges series miss sessions their "
                    f"TradingView reference instrument printed: " + _ex(holes) + ".")
        elif checked:
            n_ok += 1

    # ---- commodities.json rows + curve archive ----------------------------
    cm = ctx.json("commodities.json")
    if not isinstance(cm, dict):
        ctx.add(rep, "C19", "AMBER", "commodities.json", None, "missing", "present",
                "commodities.json did not load; Commodities freshness not checked.")
    else:
        env = _date(cm.get("session_date")) or _date(cm.get("as_of"))
        rows = cm.get("rows") or []
        items = [(r.get("root"), _date(r.get("session_date")) or env,
                  r.get("delta_symbol")) for r in rows]
        n_ok += _report_age(rep, ctx, "C19", "commodities.json",
                            _feed_age_rows(ctx, items, lag_of, lambda k: False),
                            len(rows), "commodity rows")
        arc = ctx.parquet("commodity_curves.parquet",
                          columns=["session_date", "root"])
        if arc is None or arc.empty:
            ctx.add(rep, "C19", "AMBER", "commodity_curves.parquet", None, "missing",
                    "present", "commodity_curves.parquet (the dated-curve archive) is "
                    "missing or empty; the archive is not growing.")
        else:
            ad = pd.to_datetime(arc["session_date"]).dt.date
            sessions = set(ad)
            last = max(sessions)
            probs = []
            if env and last < env:
                probs.append(f"latest archived session {last} < feed session {env}")
            roots_last = set(arc.loc[ad == last, "root"])
            gone = sorted({r.get("root") for r in rows} - roots_last)
            if gone:
                probs.append(f"roots missing from the {last} archive: {', '.join(gone)}")
            ref = ctx.xdates("NYMEX:CL1!") or []
            first = min(sessions)
            miss_d = [d for d in ref if first <= d <= last and d not in sessions]
            if miss_d:
                probs.append(f"{len(miss_d)} CME session(s) never archived: "
                             + ", ".join(str(d) for d in miss_d[:5]))
            if probs:
                ctx.add(rep, "C19", "AMBER", "commodity_curves.parquet", None,
                        f"{len(probs)} issue(s)", "one archived curve per CME session",
                        "Commodity curve archive is not keeping pace: " + "; ".join(probs)
                        + f" ({len(sessions)} session(s) archived since {first}).")
            else:
                n_ok += 1

    # ---- crypto.json snapshot ----------------------------------------------
    cr = ctx.json("crypto.json")
    if not isinstance(cr, dict):
        ctx.add(rep, "C19", "AMBER", "crypto.json", None, "missing", "present",
                "crypto.json did not load; Crypto freshness not checked.")
    else:
        a = _date(cr.get("as_of"))
        age = cdays(a, today)
        fetched = cr.get("fetched_at_utc")
        if age is None or age > 1:
            sev = "RED" if age is None or age > 3 else "AMBER"
            ctx.add(rep, "C19", sev, "crypto.json", None,
                    f"{age}d" if age is not None else "undated", "<= 1 calendar day",
                    f"crypto.json snapshot is dated {a} ({age} calendar days before "
                    f"{today}; fetched {fetched}) - a 24/7 market shown a day or more late.")
        else:
            n_ok += 1

    # ---- macro_insights.json freshness[] re-aged today --------------------
    n_ok += _c19_insights(rep, ctx, reg)

    # ---- xasset_history.parquet: age vs registry + coverage ---------------
    n_ok += _c19_xasset(rep, ctx, reg)

    rep.ok_summary("C19", n_ok, "Macro freshness/coverage groups")


def _macro_ref(ctx, row):
    """Reference calendar (sorted dates) for one macro.json row, or None.

    TradingView's own bars for the row's instrument (or a same-venue one). The
    US board is an NYSE-session board: engine_macro deliberately keeps no bar
    on an NYSE holiday even where Globex/ICE printed one (Labor Day ES, DXY),
    so for US/Global rows other than crypto those days are not sessions."""
    tv = row.get("tv")
    d = ctx.xdates(tv) if tv else None
    if not d:
        ref = (MACRO_REF_BY_REGION.get(row.get("region"))
               or MACRO_REF_BY_CLS.get(row.get("cls")))
        d = ctx.xdates(ref) if ref else None
    if d and row.get("region") in ("United States", "Global") and row.get("cls") != "Crypto":
        d = [x for x in d if is_us_session(pd.Timestamp(x))]
    return d or None


def _macro_store_sym(row, store):
    tv = row.get("tv") or ""
    s = MACRO_TV_TO_STORE.get(tv) or (tv if tv in store else None)
    return s if s in store else None


def _macro_store_holes(ctx, rows):
    store = ctx.store_dates("macro_series.parquet", "symbol", "date")
    if store is None:
        return [], len(rows), 0
    holes, unmapped, checked = [], 0, 0
    for r in rows:
        sym = _macro_store_sym(r, store)
        ref = _macro_ref(ctx, r)
        a = _date(r.get("asof"))
        if not sym or not ref or a is None:
            unmapped += 1
            continue
        cand = [d for d in ref if d <= a][-COVER_N:]
        if not cand:
            unmapped += 1
            continue
        checked += 1
        miss_d = [d for d in cand if d not in store[sym]]
        if miss_d:
            holes.append(f"{r.get('symbol')} ({sym}) {len(miss_d)}: "
                         + ", ".join(d.strftime("%m-%d") for d in miss_d[:4]))
    return holes, unmapped, checked


def _c19_insights(rep, ctx, reg):
    feed = ctx.json("macro_insights.json")
    if not isinstance(feed, dict):
        ctx.add(rep, "C19", "AMBER", "macro_insights.json", None, "missing", "present",
                "macro_insights.json did not load; insight freshness not checked.")
        return 0
    today = ctx.today
    n_ok = 0
    stale_rows, status_bad, stale_lists = [], [], []
    for face, b in (feed.get("faces") or {}).items():
        if not isinstance(b, dict):
            continue
        st = b.get("status")
        if st != "ok":
            status_bad.append((face, st))
        if b.get("stale"):
            stale_lists.append(f"{face}: {', '.join(map(str, b['stale'][:4]))}")
        for fr in b.get("freshness") or []:
            inp, lag = fr.get("input"), _num(fr.get("expected_lag"))
            a = _date(fr.get("as_of"))
            if lag is None:
                continue
            cal = (reg.get(inp) or {}).get("session_rule") == "utc"
            age = None if a is None else (cdays(a, today) if cal else bdays(a, today))
            if age is None or age > lag:
                stale_rows.append((f"{face}:{inp}", age, int(lag)))
    if status_bad:
        sev = "RED" if any(s == "failed" for _, s in status_bad) else "AMBER"
        ctx.add(rep, "C19", sev, "macro_insights.json", None, f"{len(status_bad)} face(s)",
                "status ok", "Insight face block(s) not current - the assembler kept a "
                "last good block or the engine failed: "
                + _ex(f"{f} {s}" for f, s in status_bad) + ".")
    else:
        n_ok += 1
    if stale_lists:
        ctx.add(rep, "C19", "AMBER", "macro_insights.json", None, f"{len(stale_lists)} face(s)",
                "stale[] empty", "Insight faces list stale inputs: "
                + _ex(stale_lists) + ".")
    else:
        n_ok += 1
    n_ok += _report_age(rep, ctx, "C19", "macro_insights.json", stale_rows,
                        sum(len((b or {}).get("freshness") or [])
                            for b in (feed.get("faces") or {}).values()),
                        "insight input freshness rows (re-aged today)")
    built = _date(feed.get("built_at_utc"))
    if built is None or bdays(built, today) > DEFAULT_LAG:
        ctx.add(rep, "C19", "AMBER", "macro_insights.json", None,
                f"built {built}", f"<= {DEFAULT_LAG} business days",
                f"macro_insights.json was built {built}; every freshness row in it was "
                f"judged at build time, so the whole feed is itself stale.")
    else:
        n_ok += 1
    return n_ok


def _c19_xasset(rep, ctx, reg):
    df = ctx.xfinal()
    if df is None:
        ctx.add(rep, "C19", "AMBER", "xasset_history.parquet", None, "missing", "present",
                "data/xasset_history.parquet did not load; cross-asset freshness not checked.")
        return 0
    today = ctx.today
    n_ok = 0
    stale, holes = [], []
    groups = defaultdict(list)
    active = []
    for sym, r in reg.items():
        if r.get("active") is False or ctx.xseries(sym) is None:
            continue
        active.append(sym)
        if r.get("kind") not in REPORT_KINDS:
            groups[(sym.split(":")[0], r.get("session_rule"))].append(sym)
    missing = [s for s, r in reg.items()
               if r.get("active") is not False and ctx.xseries(s) is None]
    for sym in active:
        r = reg[sym]
        last = ctx.xdates(sym)[-1]
        lag = int(r.get("expected_lag_days") or DEFAULT_LAG)
        age = cdays(last, today) if r.get("session_rule") == "utc" else bdays(last, today)
        if age > lag:
            stale.append((sym, age, lag))
    for s in missing:
        stale.append((f"{s} (no final bar)", None, int((reg[s] or {}).get("expected_lag_days") or 2)))
    n_ok += _report_age(rep, ctx, "C19", "xasset_history.parquet", stale,
                        len(active) + len(missing), "active registry series")
    # coverage: expected days = weekdays (+ weekends if the series prints them),
    # US holidays skipped for US venues, and a day most same-venue peers skipped
    # is a holiday. Flag >= 2 separate runs of holes or one run > 7 sessions
    # (a holiday cluster is one run; wall-clock stamping scatters holes).
    share = {}
    for g, syms in groups.items():
        if len(syms) >= 3:
            cnt = Counter(d for s in syms for d in ctx.xdates(s)[-120:])
            share[g] = {d: n / len(syms) for d, n in cnt.items()}
    for g, syms in groups.items():
        for sym in syms:
            ds = ctx.xdates(sym)
            dset = set(ds[-200:])
            last = ds[-1]
            lo, hi = last - dt.timedelta(days=120), last - dt.timedelta(days=28)
            wk = [lo + dt.timedelta(days=i) for i in range((hi - lo).days + 1)]
            wk = [d for d in wk if d.weekday() >= 5]
            weekends = bool(wk) and sum(d in dset for d in wk) >= 0.5 * len(wk)
            us = g[0] in US_PREFIXES and g[1] == "exchange_local"
            cand, d = [], last
            while len(cand) < COVER_N and d > last - dt.timedelta(days=60):
                if (weekends or d.weekday() < 5) and (not us or is_us_session(pd.Timestamp(d))):
                    cand.append(d)
                d -= dt.timedelta(days=1)
            cand = cand[::-1]
            sh = share.get(g)
            miss_d = [x for x in cand if x not in dset and (sh is None or sh.get(x, 0) >= 0.5)]
            if not miss_d:
                continue
            runs = _runs(miss_d, cand)
            if len(runs) >= 2 or max(len(x) for x in runs) > 7:
                holes.append(f"{sym} {len(miss_d)} in {len(runs)} runs ("
                             + ", ".join(x.strftime("%m-%d") for x in miss_d[:5]) + ")")
    if holes:
        ctx.add(rep, "C19", "AMBER", "xasset_history.parquet", None,
                f"{len(holes)} series", f">=2 hole runs or a run >7 in last {COVER_N}",
                f"{len(holes)} cross-asset series have scattered missing sessions (days "
                f"their venue peers printed): " + _ex(holes) + ". The store re-reads "
                f"TradingView's last 20 bars nightly, so a hole that survives is usually "
                f"TradingView's own gap - thin at the source; any insight reading it "
                f"rests on sparse prints (seed_xasset_history.py --topup re-pulls to confirm).")
    else:
        n_ok += 1
    return n_ok


# ============================================================== C20

def _spark_sigma_z(spark, chg, pts):
    s = [x for x in (spark or []) if _num(x) is not None]
    if chg is None or len(s) < 22:
        return None
    a = np.asarray(s, float)
    if pts:
        d = np.diff(a)
    else:
        if (a <= 0).any():
            return None
        d = np.diff(a) / a[:-1] * 100.0
    prior = d[:-1][-SIGMA_N:]
    if len(prior) < 20:
        return None
    sd = float(np.std(prior, ddof=1))
    if not sd or not math.isfinite(sd):
        return None
    return chg / sd


def _returns(ctx, sym, kind=None):
    """Daily change series for a store symbol: roll-free for futures with an
    @adj twin (adj.diff()/unadj.shift(), never pct_change on an adjusted
    level), differences for rate kinds, pct returns otherwise."""
    s = ctx.xseries(sym)
    if s is None or len(s) < 30:
        return None
    s = s.astype(float)
    adj = ctx.xseries(sym + "@adj")
    if adj is not None and len(adj) >= 30:
        a = adj.astype(float).reindex(s.index)
        r = (a.diff() / s.shift(1)) * 100.0
        return r.dropna()
    if kind in DIFF_KINDS:
        return s.diff().dropna()
    if (s <= 0).any():
        s = s[s > 0]
    return (s.pct_change() * 100.0).dropna()


def c20_value_sanity(rep, ctx):
    """C20 — impossible or implausible values on the feeds and stores."""
    n_ok = 0
    reg = ctx.reg()
    fx = ctx.json("fx.json") or {}
    mj = ctx.json("macro.json") or {}
    cm = ctx.json("commodities.json") or {}
    cr = ctx.json("crypto.json") or {}

    # ---- (a) v <= 0 -------------------------------------------------------
    bad_px, bad_soft = [], []
    for r in fx.get("rows") or []:
        v = _num(r.get("last"))
        if v is not None and v <= 0:
            bad_px.append(f"fx {r.get('pair')} last {v}")
    for r in mj.get("rows") or []:
        v = _num(r.get("last"))
        if v is None:
            continue
        if r.get("cls") == "Rates":
            if v in (-1.0, 0.0):
                bad_px.append(f"macro {r.get('symbol')} last {v} (sentinel)")
        elif v <= 0:
            bad_px.append(f"macro {r.get('symbol')} last {v}")
    for r in cm.get("rows") or []:
        v = _num(r.get("price"))
        if v is not None and v <= 0:
            bad_px.append(f"commodities {r.get('root')} price {v}")
        for leg, t in ((r.get("term") or {}).items()):
            if isinstance(t, dict) and _num(t.get("close")) is not None and t["close"] <= 0:
                bad_soft.append(f"commodities {r.get('root')} {leg} {t.get('contract')} {t['close']}")
    for r in cr.get("rows") or []:
        for k in ("price", "cap_usd"):
            v = _num(r.get(k))
            if v is not None and v <= 0:
                bad_soft.append(f"crypto {r.get('symbol')} {k} {v}")
    ms = ctx.parquet("macro_series.parquet", columns=["symbol", "date", "close"])
    if ms is not None and len(ms):
        rate_syms = {MACRO_TV_TO_STORE.get(r.get("tv")) for r in mj.get("rows") or []
                     if r.get("cls") == "Rates"}
        nonpos = ms[(ms["close"] <= 0) & ~ms["symbol"].isin(rate_syms)]
        sent = ms[ms["symbol"].isin(rate_syms) & ms["close"].isin([-1.0])]
        for _, x in pd.concat([nonpos, sent]).head(8).iterrows():
            bad_px.append(f"macro_series {x['symbol']} {pd.Timestamp(x['date']).date()} {x['close']}")
    xf = ctx.xfinal()
    if xf is not None:
        for sym, r in reg.items():
            if r.get("kind") not in PRICE_KINDS or r.get("active") is False:
                continue
            s = ctx.xseries(sym)
            if s is not None and len(s) and float(s.iloc[-1]) <= 0:
                bad_soft.append(f"xasset {sym} {s.index[-1]} {float(s.iloc[-1])}")
    if bad_px:
        ctx.add(rep, "C20", "RED", "macro feeds", None, len(bad_px), "every price > 0",
                f"{len(bad_px)} shown price(s) or stored bars are <= 0 - a sentinel or "
                f"unit slip stored as a price (the IBKR -1.0 VVIX case): " + _ex(bad_px) + ".")
    if bad_soft:
        ctx.add(rep, "C20", "AMBER", "macro feeds", None, len(bad_soft), "> 0",
                f"{len(bad_soft)} secondary value(s) <= 0 (curve legs, coin fields, "
                f"store closes): " + _ex(bad_soft) + ".")
    if not bad_px and not bad_soft:
        n_ok += 1

    # ---- (b) |d1D| > 8 sigma (trailing sigma, today excluded) ------------
    big = []
    for r in fx.get("rows") or []:
        z = _spark_sigma_z(r.get("spark"), _num(r.get("chg1d")), False)
        if z is not None and abs(z) > SIGMA_K:
            big.append(f"fx {r.get('pair')} {r.get('chg1d'):+}% = {z:+.1f}sd")
    for r in mj.get("rows") or []:
        z = _spark_sigma_z(r.get("spark"), _num(r.get("chg1d")), r.get("unit") == "pts")
        if z is not None and abs(z) > SIGMA_K:
            big.append(f"macro {r.get('symbol')} {r.get('chg1d'):+} = {z:+.1f}sd")
    for r in cm.get("rows") or []:
        sym, chg = r.get("delta_symbol"), _num(r.get("chg_1d"))
        sd_ = _date(r.get("session_date")) or _date(cm.get("session_date"))
        rr = _returns(ctx, sym) if sym else None
        if rr is None or chg is None or sd_ is None:
            continue
        prior = rr[[d < sd_ for d in rr.index]].iloc[-SIGMA_N:]
        if len(prior) >= 20:
            sdv = float(prior.std(ddof=1))
            if sdv and abs(chg / sdv) > SIGMA_K:
                big.append(f"commodities {r.get('root')} {chg:+}% = {chg / sdv:+.1f}sd")
    if xf is not None:
        for sym, r in reg.items():
            kind = r.get("kind")
            if (kind not in PRICE_KINDS and kind not in DIFF_KINDS) or r.get("active") is False:
                continue
            rr = _returns(ctx, sym, kind)
            if rr is None or len(rr) < SIGMA_N // 2 + 1:
                continue
            prior = rr.iloc[-SIGMA_N - 1:-1]
            sdv = float(prior.std(ddof=1))
            z = float(rr.iloc[-1]) / sdv if sdv and math.isfinite(sdv) else None
            if z is not None and abs(z) > SIGMA_K:
                big.append(f"xasset {sym} {rr.index[-1]} {float(rr.iloc[-1]):+.2f} = {z:+.1f}sd")
    if big:
        ctx.add(rep, "C20", "AMBER", "macro feeds", None, len(big),
                f"|d1D| <= {SIGMA_K:.0f} x trailing-{SIGMA_N} sd",
                f"{len(big)} one-session move(s) beyond {SIGMA_K:.0f} standard deviations "
                f"of the prior {SIGMA_N} sessions - a bad print, a re-point or a roll until "
                f"shown otherwise: " + _ex(big) + ".")
    else:
        n_ok += 1

    # ---- (c) d1D taken across a missing session ---------------------------
    across = []
    sd = ctx.store_dates("fx_series.parquet", "symbol", "date")
    if sd is not None:
        env = _date(fx.get("as_of"))
        for r in (fx.get("rows") or []) + [x for x in (mj.get("rows") or [])
                                          if str(x.get("tv", "")).startswith("FX_IDC:")]:
            pair = r.get("pair") or r.get("symbol")
            if _num(r.get("chg1d")) is None or "/" not in str(pair):
                continue
            d = _date(r.get("last_date")) or _date(r.get("asof")) or env
            if d is None:
                continue
            prev = _prev_weekday(d)
            gone = [c for c in _legs(pair) if c in sd and prev not in sd[c]]
            if gone:
                across.append(f"{pair} d1D {r.get('chg1d'):+} on {d}: {'/'.join(gone)} "
                              f"has no {prev} print")
    store = ctx.store_dates("macro_series.parquet", "symbol", "date")
    if store is not None:
        for r in mj.get("rows") or []:
            if _num(r.get("chg1d")) is None:
                continue
            sym = _macro_store_sym(r, store)
            ref = _macro_ref(ctx, r)
            a = _date(r.get("asof"))
            if not sym or not ref or a is None:
                continue
            prior = [d for d in ref if d < a]
            if prior and prior[-1] not in store[sym]:
                across.append(f"{r.get('symbol')} d1D {r.get('chg1d'):+} on {a}: "
                              f"{sym} has no {prior[-1]} bar")
    if across:
        ctx.add(rep, "C20", "RED", "fx.json/macro.json", None, len(across),
                "d1D never spans a missing session",
                f"{len(across)} one-day change(s) span a missing session, so a 2-day move "
                f"is shown as 1D (USD/KRW +0.75 vs TV -0.05; US10Y '+25bp'): "
                + _ex(across) + ".")
    else:
        n_ok += 1

    # ---- (d) 2Y curve impossibility, with C17 -----------------------------
    n_ok += _c20_curve(rep, ctx, fx)

    # ---- (e) commodity row price is not its own curve front ---------------
    bad_c, bad_id = [], []
    for r in cm.get("rows") or []:
        t = r.get("term") or {}
        f = t.get("front") if isinstance(t.get("front"), dict) else None
        if not f:
            bad_c.append(f"{r.get('root')} has no curve front")
            continue
        if r.get("contract") is None:
            bad_c.append(f"{r.get('root')} row names no contract (curve front {f.get('contract')})")
        elif r.get("contract") != f.get("contract"):
            bad_c.append(f"{r.get('root')} row {r.get('contract')} vs front {f.get('contract')}")
        p, fc = _num(r.get("price")), _num(f.get("close"))
        if p is not None and fc is not None and abs(p - fc) > 1e-9 * max(1.0, abs(fc)):
            bad_c.append(f"{r.get('root')} price {p} vs front close {fc}")
        if r.get("session_date") and f.get("session_date") and r["session_date"] != f["session_date"]:
            bad_c.append(f"{r.get('root')} session {r['session_date']} vs front {f['session_date']}")
        cmp_ = t.get("cmp") if isinstance(t.get("cmp"), dict) else None
        b = _num(t.get("basis_pct"))
        if cmp_ and b is not None and _num(cmp_.get("close")) and fc:
            want = 100.0 * (cmp_["close"] / fc - 1.0)
            if abs(want - b) > 0.01:
                bad_id.append(f"{r.get('root')} basis {b} vs {want:.3f} recomputed")
        ry = _num(t.get("roll_yield_annualized_pct"))
        if ry is not None and abs(ry) >= 50 and not t.get("roll_flag"):
            bad_id.append(f"{r.get('root')} roll/yr {ry} unflagged")
    if bad_c:
        ctx.add(rep, "C20", "RED", "commodities.json", None, len(bad_c),
                "price = settle of the row's own curve front",
                f"{len(bad_c)} commodity row(s) mix contracts - the price, the curve and "
                f"the change must describe ONE contract (R5): " + _ex(bad_c) + ".")
    if bad_id:
        ctx.add(rep, "C20", "AMBER", "commodities.json", None, len(bad_id),
                "basis = cmp/front - 1; |roll/yr| >= 50 flagged",
                f"{len(bad_id)} curve identity issue(s): " + _ex(bad_id) + ".")
    if not bad_c and not bad_id:
        n_ok += 1

    # ---- (f) adjusted futures level <= 0 used as a price -------------------
    adj_syms = [s for s, r in reg.items() if r.get("adj_of")]
    neg_hist, neg_now, used = [], [], []
    for a in adj_syms:
        s = ctx.xseries(a)
        if s is None or not len(s):
            continue
        if float(s.min()) <= 0:
            neg_hist.append(f"{a} min {float(s.min()):.1f}")
        if float(s.iloc[-1]) <= 0:
            neg_now.append(f"{a} {s.index[-1]} {float(s.iloc[-1])}")
    for src, rows, key, px, dkey in (
            ("commodities", cm.get("rows") or [], "delta_symbol", "price", "session_date"),
            ("macro", mj.get("rows") or [], "tv", "last", "asof")):
        for r in rows:
            sym = r.get(key)
            a, u = ctx.xseries(f"{sym}@adj"), ctx.xseries(sym)
            d, p = _date(r.get(dkey)), _num(r.get(px))
            if a is None or u is None or d is None or p is None or d not in a.index \
                    or d not in u.index:
                continue
            av, uv = float(a.loc[d]), float(u.loc[d])
            if abs(av - uv) > 1e-4 * abs(uv) and abs(p - av) <= 1e-9 * max(1.0, abs(av)):
                used.append(f"{src} {r.get('root') or r.get('symbol')} {p} = {sym}@adj "
                            f"(unadjusted {uv})")
    if used:
        ctx.add(rep, "C20", "RED", "commodities/macro", None, len(used),
                "prices are unadjusted settles",
                f"{len(used)} shown price(s) equal a back-ADJUSTED level, not the contract's "
                f"settle: " + _ex(used) + ".")
    if neg_now:
        ctx.add(rep, "C20", "AMBER", "xasset_history.parquet", None, len(neg_now),
                "latest adjusted level > 0",
                f"{len(neg_now)} back-adjusted series now sit at or below zero, so any level "
                f"use (range, percentile, pct_change) is invalid: " + _ex(neg_now) + ".")
    if not used and not neg_now:
        n_ok += 1
    ctx.adj_note = (f"{len(neg_hist)} back-adjusted series dip <= 0 in history ("
                    + _ex(neg_hist, 4) + "): returns must be adj.diff()/unadj.shift(), "
                    "never pct_change on the level") if neg_hist else ""
    rep.ok_summary("C20", n_ok, "Macro value-sanity groups"
                   + (f" ({ctx.adj_note})" if ctx.adj_note else ""))


def _c20_curve(rep, ctx, fx):
    """2Y-5Y spread this far from its own norm = a bad print (engine_fx rule).
    Co-flags C17, which catches the one-session step; this catches a level
    the curve says is impossible even when it arrived without a step."""
    df = ctx.parquet("macro_history.parquet", columns=["date", "symbol", "close"])
    if df is None or df.empty:
        ctx.add(rep, "C20", "AMBER", "macro_history.parquet", None, "missing", "-",
                "macro_history.parquet did not load; the 2Y curve check did not run.")
        return 0
    df = df[df["symbol"].str.match(r"^TVC:[A-Z]{2}(02Y|05Y|10Y)$", na=False)]
    df = df.dropna(subset=["close"])
    df["date"] = pd.to_datetime(df["date"])
    wide = {s: g.set_index("date")["close"].sort_index() for s, g in df.groupby("symbol")}
    carry_ccy = {}
    for r in (fx or {}).get("rows") or []:
        if r.get("carry_as_of"):
            for c in _legs(r.get("pair")):
                carry_ccy.setdefault(c, r.get("carry_as_of"))
    bad, n = [], 0
    for sym in sorted(s for s in wide if s.endswith("02Y")):
        iso = sym[4:6]
        ref_sym = next((x for x in (f"TVC:{iso}05Y", f"TVC:{iso}10Y") if x in wide), None)
        if ref_sym is None:
            continue
        ref = wide[ref_sym]
        s2 = yield_guard.despike(wide[sym]) if yield_guard else wide[sym]
        r2 = yield_guard.despike(ref) if yield_guard else ref
        spread = (s2 - r2).dropna()
        hist = spread.iloc[-CURVE_BASE[0]:-CURVE_BASE[1]]
        if len(hist) < 60:
            continue
        n += 1
        base, now = float(hist.median()), float(spread.iloc[-1])
        if abs(now - base) >= CURVE_DEV:
            c17 = ""
            if yield_guard is not None:
                st = yield_guard.recent_step(s2)
                c17 = f"; C17 step {st['bp']:+d}bp on {st['date']}" if st else "; no C17 step"
            bad.append(f"{sym} {float(s2.iloc[-1]):.2f}% minus {ref_sym} = {now:+.2f}pp vs a "
                       f"norm of {base:+.2f}pp ({spread.index[-1].date()}){c17}")
    if bad:
        ctx.add(rep, "C20", "AMBER", "macro_history.parquet", None, len(bad),
                f"|2Y-5Y spread - norm| < {CURVE_DEV}pp",
                f"{len(bad)} 2Y yield(s) sit where the curve says they cannot - a vendor "
                f"re-point, not a market move (engine_fx walks carry back to the last "
                f"consistent print): " + _ex(bad) + ".")
        return 0
    return 1 if n else 0


# ============================================================== C21

def _find(rows, key, val):
    return next((r for r in rows or [] if r.get(key) == val), None)


def c21_cross_face(rep, ctx):
    """C21 — one instrument, one number, on every face."""
    n_ok = 0
    mj = ctx.json("macro.json") or {}
    cm = ctx.json("commodities.json") or {}
    cr = ctx.json("crypto.json") or {}
    fx = ctx.json("fx.json") or {}
    mrows = mj.get("rows") or []
    off, notes = [], []

    def cmp(label, a, b, basis):
        if a is None or b is None:
            return
        gap = abs(a - b)
        if gap > AGREE_PP:
            off.append((gap, f"{label} {a:+.2f} vs {b:+.2f} ({basis}, {gap:.2f}pp)"))

    # ---- BTC -------------------------------------------------------------
    g = _find(mrows, "symbol", "BTC")
    c = _find(cr.get("rows"), "symbol", "BTC")
    if g and c:
        ga, gchg = _date(g.get("asof")), _num(g.get("chg1d"))
        settled = _num(c.get("chg_1d_settled"))
        win = _num(cr.get("chg_1d_window_hours"))
        if settled is not None:
            cmp("BTC d1D Gauges vs Crypto(settled)", gchg, settled, f"session {ga}")
        elif _date(cr.get("as_of")) == ga and (win is None or win >= 23.5):
            cmp("BTC d1D Gauges vs Crypto", gchg, _num(c.get("chg_1d")), f"UTC day {ga}")
        else:
            s = ctx.xseries("INDEX:BTCUSD")
            if s is not None and ga in s.index:
                i = list(s.index).index(ga)
                if i >= 1:
                    tv = 100.0 * (float(s.iloc[i]) / float(s.iloc[i - 1]) - 1.0)
                    cmp("BTC d1D Gauges vs TV settled bar", gchg, tv, f"UTC day {ga}")
            notes.append(f"Crypto BTC 1D is the in-progress UTC day {cr.get('as_of')} "
                         f"({win}h) - not the same window as Gauges {ga}; Gauges checked "
                         f"against TradingView's settled INDEX:BTCUSD bar instead")
    # ---- CL / GOLD vs Commodities -----------------------------------------
    for gsym, (_, key, val) in C21_PAIRS.items():
        g = _find(mrows, "symbol", gsym)
        c = _find(cm.get("rows"), key, val)
        if not g or not c:
            continue
        ga = _date(g.get("asof"))
        cd_ = _date(c.get("session_date")) or _date(cm.get("session_date")) or _date(cm.get("as_of"))
        if ga != cd_:
            # a staleness symptom (one feed is behind; C19 ages both) - AMBER
            off.append((AGREE_PP + 0.001, f"{gsym} shows session {ga} on Gauges but {cd_} on "
                        f"Commodities - two different days under one 1D label"))
            continue
        csym = c.get("delta_symbol")
        if csym and g.get("tv") and csym != g.get("tv"):
            # Roll window: Commodities has moved to the next contract (CL2! = CLZ) while
            # Gauges' 1! is still the expiring month, so the two 1Ds are two instruments
            # (2026-10-15: CL1! +3.03 vs CL2! +2.77, both right, blocked the close publish).
            # Gauges is held to TradingView's settled bar of its own symbol instead.
            s = ctx.xseries(g.get("tv"))
            if s is not None and ga in s.index:
                i = list(s.index).index(ga)
                if i >= 1:
                    tv = 100.0 * (float(s.iloc[i]) / float(s.iloc[i - 1]) - 1.0)
                    cmp(f"{gsym} d1D Gauges vs TV settled bar", _num(g.get("chg1d")), tv,
                        f"session {ga}")
            notes.append(f"{gsym} Gauges {g.get('tv')} vs Commodities {csym} (roll window, "
                         f"different contracts; Gauges checked against its own settled bar)")
            continue
        cmp(f"{gsym} d1D Gauges vs Commodities", _num(g.get("chg1d")),
            _num(c.get("chg_1d")), f"session {ga}")
        gl, cp = _num(g.get("last")), _num(c.get("price"))
        if g.get("tv") == c.get("delta_symbol") and gl and cp and abs(gl / cp - 1) > 0.0005:
            off.append((AGREE_RED_PP + 1, f"{gsym} level {gl} vs {cp} on the same symbol "
                        f"{g.get('tv')} and session"))
    # ---- FX crosses on Gauges vs the FX board ------------------------------
    fxrows = {r.get("pair"): r for r in fx.get("rows") or []}
    for g in mrows:
        if not str(g.get("tv", "")).startswith("FX_IDC:"):
            continue
        f = fxrows.get(g.get("symbol"))
        if not f:
            continue
        ga, fa = _date(g.get("asof")), _date(f.get("last_date")) or _date(fx.get("as_of"))
        if ga != fa:
            notes.append(f"{g.get('symbol')} Gauges {ga} vs FX {fa} (different sessions, not compared)")
            continue
        cmp(f"{g.get('symbol')} d1D Gauges vs FX", _num(g.get("chg1d")),
            _num(f.get("chg1d")), f"session {ga}")
        gl, fl = _num(g.get("last")), _num(f.get("last"))
        if gl and fl and abs(gl / fl - 1) > 0.0005:
            off.append((AGREE_RED_PP + 1, f"{g.get('symbol')} level {gl} vs {fl}"))
    if off:
        red = any(gap > AGREE_RED_PP for gap, _ in off)
        ctx.add(rep, "C21", "RED" if red else "AMBER", "macro vs crypto/commodities/fx",
                None, len(off), f"same session, d1D within {AGREE_PP}pp (RED > {AGREE_RED_PP})",
                f"{len(off)} instrument(s) read differently on two Macro faces (the "
                f"cross-tab alignment rule): " + _ex(t for _, t in sorted(off, reverse=True))
                + ".")
    else:
        n_ok += 1
    # ---- one instrument, one row --------------------------------------------
    dup = []
    seen = defaultdict(list)
    for r in mrows:
        if r.get("tv"):
            seen[r["tv"]].append(r.get("symbol"))
    dup += [f"{tv} x{len(s)} ({', '.join(map(str, s))})" for tv, s in seen.items() if len(s) > 1]
    lvl = [(r.get("symbol"), r.get("unit"), _num(r.get("last")), _num(r.get("chg1d")), r.get("tv"))
           for r in mrows if _num(r.get("last"))]
    for i in range(len(lvl)):
        for j in range(i + 1, len(lvl)):
            a, b = lvl[i], lvl[j]
            if a[4] == b[4] or a[1] != b[1] or a[3] is None or b[3] is None:
                continue
            if abs(a[2] / b[2] - 1) < 0.0002 and abs(a[3] - b[3]) < 0.02:
                dup.append(f"{a[0]} ~ {b[0]} ({a[2]} / {b[2]})")
    if dup:
        ctx.add(rep, "C21", "RED", "macro.json", None, len(dup), "one row per instrument",
                f"{len(dup)} instrument(s) appear twice on Gauges, so two rows can show two "
                f"different numbers for one thing (^NSEI -1.14 vs NIFTY -1.64): "
                + _ex(dup) + ".")
    else:
        n_ok += 1
    rep.ok_summary("C21", n_ok, "cross-face agreement groups"
                   + (" (" + _ex(notes, 3) + ")" if notes else ""))


# ============================================================== C22

def _excl0(ci):
    return (isinstance(ci, (list, tuple)) and len(ci) == 2 and _num(ci[0]) is not None
            and _num(ci[1]) is not None and (ci[0] > 0 or ci[1] < 0))


def validated_gate(e):
    """Reasons a row labelled VALIDATED fails the house gate ([] = passes)."""
    why = []
    if (_num(e.get("n_eff")) or 0) < N_EFF_MIN:
        why.append(f"n_eff {e.get('n_eff')} < {N_EFF_MIN}")
    if (_num(e.get("n_episodes")) or 0) < N_EPISODES_MIN:
        why.append(f"episodes {e.get('n_episodes')} < {N_EPISODES_MIN}")
    q = _num(e.get("q_bh"))
    if q is None or q > Q_MAX:
        why.append(f"q {e.get('q_bh')} > {Q_MAX}")
    if not _excl0(e.get("ci")):
        why.append(f"95% CI {e.get('ci')} spans 0")
    d, h = _num(e.get("diff")), e.get("split_half")
    if d is None or not isinstance(h, (list, tuple)) or len(h) != 2 \
            or any(_num(x) is None for x in h) or d == 0 \
            or any(np.sign(x) != np.sign(d) for x in h):
        why.append(f"halves {h} disagree with diff {e.get('diff')}")
    if e.get("ci_nonoverlap") is not None and not _excl0(e.get("ci_nonoverlap")):
        why.append("non-overlapping CI spans 0")
    w, wr = e.get("wilson"), _num(e.get("wilson_ref"))
    if isinstance(w, (list, tuple)) and len(w) == 2 and wr is not None \
            and _num(w[0]) is not None and _num(w[1]) is not None \
            and not (w[0] > wr or w[1] < wr):
        why.append("Wilson interval spans the reference rate")
    if e.get("post_hoc"):
        why.append("post-hoc")
    return why


def _term_inputs(inp):
    return [t.strip() for t in str(inp or "").replace(";", ",").split(",") if t.strip()]


def c22_insight_integrity(rep, ctx):
    """C22 — labels are code-assigned from the basetable and honour the gate."""
    feed = ctx.json("macro_insights.json")
    bt = ctx.json("insights_basetable.json")
    if not isinstance(feed, dict) or not isinstance(bt, dict):
        ctx.add(rep, "C22", "AMBER", "macro_insights.json/basetable", None, "missing",
                "both present", "macro_insights.json or data/insights_basetable.json did "
                "not load; insight labels were not audited.")
        return
    reg = ctx.reg()
    today = ctx.today
    bev = bt.get("evidence") or {}
    n_ok = 0
    # ---- basetable age ------------------------------------------------------
    m = _date(bt.get("measured_at"))
    age = cdays(m, today)
    if age is None or age > BASETABLE_MAX_DAYS:
        ctx.add(rep, "C22", "RED" if age is None or age > 2 * BASETABLE_MAX_DAYS else "AMBER",
                "insights_basetable.json", None, f"{age}d" if age is not None else "undated",
                f"<= {BASETABLE_MAX_DAYS} days",
                f"The base-rate table was measured {m} ({age} days ago); the weekly "
                f"re-measure (measure_macro_baserates.py) has stopped.")
    else:
        n_ok += 1
    # ---- labels: feed == basetable, same rule_hash -------------------------
    mism, hashx, orphan = [], [], []
    for face, b in (feed.get("faces") or {}).items():
        for k, e in ((b or {}).get("evidence") or {}).items():
            if e.get("label") == "FACT" or e.get("method") == "arithmetic":
                continue
            be = bev.get(k)
            if be is None:
                orphan.append(f"{face}:{k}")
            elif be.get("rule_hash") != e.get("rule_hash"):
                hashx.append(f"{face}:{k}")
            elif be.get("label") != e.get("label"):
                mism.append(f"{face}:{k} feed {e.get('label')} vs basetable {be.get('label')}")
    if mism or orphan:
        ctx.add(rep, "C22", "RED", "macro_insights.json", None, len(mism) + len(orphan),
                "every label = basetable label",
                f"{len(mism) + len(orphan)} insight label(s) are not the basetable's "
                f"code-assigned label: " + _ex(mism + [f"{o} not in basetable" for o in orphan])
                + ".")
    if hashx:
        ctx.add(rep, "C22", "AMBER", "macro_insights.json", None, len(hashx),
                "rule_hash = basetable",
                f"{len(hashx)} evidence row(s) carry a rule_hash the basetable does not - "
                f"the rule changed after it was measured: " + _ex(hashx) + ".")
    if not (mism or orphan or hashx):
        n_ok += 1
    # ---- the VALIDATED gate, on the basetable and on the feed -------------
    viol = []
    for k, e in bev.items():
        if e.get("label") == "VALIDATED":
            w = validated_gate(e)
            if w:
                viol.append(f"basetable:{k} ({', '.join(w)})")
    for face, b in (feed.get("faces") or {}).items():
        for k, e in ((b or {}).get("evidence") or {}).items():
            if e.get("label") == "VALIDATED":
                # the assembler slims evidence to fit 150 KB; a field it dropped
                # is read from the basetable row it was labelled from
                base = bev.get(k) if (bev.get(k) or {}).get("rule_hash") == e.get("rule_hash") else {}
                w = validated_gate({**(base or {}), **e})
                if w:
                    viol.append(f"{face}:{k} ({', '.join(w)})")
    if viol:
        ctx.add(rep, "C22", "RED", "insights labels", None, len(viol),
                "VALIDATED: n_eff>=20, episodes>=10, q<=0.10, CI excl 0, halves agree",
                f"{len(viol)} row(s) labelled VALIDATED fail the house gate: " + _ex(viol) + ".")
    else:
        n_ok += 1
    # ---- verdict words, tested_null, findings, stale terms ------------------
    word, tnull, find, stale_t = [], [], [], []
    for face, b in (feed.get("faces") or {}).items():
        b = b or {}
        ev = b.get("evidence") or {}
        v = b.get("verdict") or {}
        terms = v.get("terms") or []
        lab = {t.get("id"): (bev.get(t.get("id")) or ev.get(t.get("id")) or {}).get("label")
               for t in terms}
        if v.get("label") and "VALIDATED" not in lab.values():
            word.append(f"{face} '{v.get('label')}' (terms {', '.join(f'{k}={x}' for k, x in lab.items())})")
        for k in b.get("tested_null") or []:
            lb = (bev.get(k) or ev.get(k) or {}).get("label")
            if lb != "NULL":
                tnull.append(f"{face}:{k}={lb}")
        for f in b.get("findings") or []:
            if f.get("evidence_id") not in ev:
                find.append(f"{face}:{f.get('id')}->{f.get('evidence_id')}")
        stale_in = set(map(str, b.get("stale") or []))
        for t in terms:
            for inp in _term_inputs(t.get("input")):
                why = None
                if inp in stale_in:
                    why = "listed stale by the face"
                elif inp in reg:
                    s = ctx.xseries(inp)
                    lag = int(reg[inp].get("expected_lag_days") or DEFAULT_LAG)
                    if s is None or not len(s):
                        why = "no final bar in the store"
                    else:
                        last = s.index[-1]
                        a = (cdays(last, today) if reg[inp].get("session_rule") == "utc"
                             else bdays(last, today))
                        if a > lag:
                            why = f"last final bar {last} ({a}d > {lag}d)"
                if why:
                    stale_t.append(f"{face}:{t.get('id')} input {inp} {why}")
    if word:
        ctx.add(rep, "C22", "RED", "macro_insights.json", None, len(word),
                "a verdict word needs a VALIDATED term",
                f"{len(word)} face verdict(s) carry a verdict word with no VALIDATED term "
                f"behind it (the rule: state line, no word): " + _ex(word) + ".")
    if tnull or find:
        ctx.add(rep, "C22", "AMBER", "macro_insights.json", None, len(tnull) + len(find),
                "tested_null = NULL rows; findings cite evidence",
                "Insight cross-references broken: "
                + _ex([f"tested_null {x}" for x in tnull] + [f"finding {x} missing" for x in find])
                + ".")
    if stale_t:
        ctx.add(rep, "C22", "AMBER", "macro_insights.json", None, len(stale_t),
                "verdict terms read fresh inputs",
                f"{len(stale_t)} verdict term(s) rest on a stale input, so the headline is "
                f"read off an old value: " + _ex(stale_t) + ".")
    if not (word or tnull or find or stale_t):
        n_ok += 1
    rep.ok_summary("C22", n_ok, "insight integrity groups")


# ============================================================== C23

def _published(rel):
    """Mirror build_public.sh's rsync excludes: *.bak, *.bak_*, mock/, .DS_Store."""
    base = os.path.basename(rel)
    return not (".bak" in base or base == ".DS_Store"
                or rel.startswith("mock/") or "/mock/" in rel)


def c23_sizes(rep, ctx, cap=PAGES_CAP, warn=PAGES_WARN, feed_max=FEED_MAX_BYTES):
    n_ok = 0
    p = ctx.path("macro_insights.json")
    if os.path.exists(p):
        size = os.path.getsize(p)
        if size > feed_max:
            ctx.add(rep, "C23", "AMBER", "macro_insights.json", None,
                    f"{size / 1024:.1f} KB", f"<= {feed_max / 1024:.0f} KB",
                    f"macro_insights.json is {size / 1024:.1f} KB, over its "
                    f"{feed_max / 1024:.0f} KB budget - slim the face tables or load the "
                    f"evidence separately (build_macro_insights slim levels).")
        else:
            n_ok += 1
    web = ctx.path("web_root")
    over, near = [], []
    for dp, dn, fns in os.walk(web):
        dn[:] = [d for d in dn if d != "mock"]
        for fn in fns:
            full = os.path.join(dp, fn)
            rel = os.path.relpath(full, web)
            if not _published(rel):
                continue
            try:
                size = os.path.getsize(full)
            except OSError:
                continue
            if size <= warn:
                continue
            eff = size
            if size > cap and rel.startswith("data/") and fn.endswith(".json") \
                    and size > 20 * 1024 * 1024:
                try:                              # build_public step 6 compacts these
                    with open(full, encoding="utf-8") as fh:
                        eff = len(json.dumps(json.load(fh), separators=(",", ":"),
                                             ensure_ascii=False).encode("utf-8"))
                except Exception:                            # noqa: BLE001
                    eff = size
            (over if eff > cap else near).append(
                f"{rel} {size / 1048576:.1f} MiB" + (f" ({eff / 1048576:.1f} compacted)"
                                                     if eff != size else ""))
    if over:
        ctx.add(rep, "C23", "RED", "web/", None, len(over), "<= 25 MiB per file",
                f"{len(over)} published file(s) exceed Cloudflare Pages' 25 MiB cap, which "
                f"fails the WHOLE deploy: " + _ex(over) + ". Shrink at the writer.")
    if near:
        ctx.add(rep, "C23", "AMBER", "web/", None, len(near), "< 24 MiB headroom",
                f"{len(near)} published file(s) within 1 MiB of the 25 MiB Pages cap (or "
                f"only under it after build_public compaction): " + _ex(near) + ".")
    if not over and not near:
        n_ok += 1
    rep.ok_summary("C23", n_ok, "size-budget checks")


# ============================================================== driver

def run_all(rep, today=None, burn_in=None, paths=None, root=ROOT):
    """Run C19-C23 into `rep` (qa_checks.Report). One crashing check never
    blanks the others: it becomes an AMBER row naming the exception."""
    ctx = Ctx(root=root, today=today, burn_in=burn_in, paths=paths)
    for cid, fn in (("C19", c19_freshness), ("C20", c20_value_sanity),
                    ("C21", c21_cross_face), ("C22", c22_insight_integrity),
                    ("C23", c23_sizes)):
        try:
            fn(rep, ctx)
        except Exception as e:                             # noqa: BLE001
            ctx.add(rep, cid, "AMBER", "(check crashed)", None, type(e).__name__, "-",
                    f"{cid} raised {type(e).__name__}: {e} - the check did not complete.")
    return ctx


# ============================================================ self-test

FIXTURE_DIR = os.path.join(ROOT, "data", "qa_fixtures", "macro_prefix_2026-09-25")


class _Rep:
    def __init__(self):
        self.checks = []

    def add(self, cid, sev, dataset, market, measured, threshold, verdict):
        self.checks.append(dict(id=cid, severity=sev, dataset=dataset, market=market,
                                measured=measured, threshold=threshold, verdict=verdict))

    def ok_summary(self, cid, n, what):
        if n:
            self.add(cid, "OK", "(summary)", None, n, "-", f"{n} {what} passed.")


def self_test(root=ROOT, fixture_dir=FIXTURE_DIR):
    """Replay C19-C22 against the archived pre-fix Macro feeds (fx/macro/
    commodities/crypto.json + fx_series/macro_series as they stood before the
    2026-09-25 fixes) and a tampered copy of the live insight feed. Burn-in is
    switched OFF so each must go RED natively; then the same fixture with
    burn-in ON must emit no RED at all. Returns {name: passed}."""
    import tempfile
    res = {}
    if not os.path.isdir(fixture_dir):
        return {"C19-C21/prefix_fixture_present": False}
    paths = {n: os.path.join(fixture_dir, n) for n in os.listdir(fixture_dir)}
    ctx = Ctx(root=root, today=dt.date(2026, 9, 25), burn_in=False, paths=paths)
    rep = _Rep()
    for fn in (c19_freshness, c20_value_sanity, c21_cross_face):
        fn(rep, ctx)

    def red(r, cid, needle):
        return any(c["id"] == cid and c["severity"] == "RED" and needle in c["verdict"]
                   for c in r.checks)
    res["C19/fx_swing_undated"] = red(rep, "C19", "no as_of stamp")
    res["C20/d1D_across_hole"] = red(rep, "C20", "span a missing session")
    res["C20/commodity_contract_mix"] = red(rep, "C20", "mix contracts")
    res["C21/cl_gap+nifty_dup"] = red(rep, "C21", "CL d1D") and red(rep, "C21", "NSE:NIFTY x2")

    live = Ctx(root=root)
    feed = live.json("macro_insights.json")
    ok21 = False
    if isinstance(feed, dict):
        feed = json.loads(json.dumps(feed))
        hit = next(((f, k) for f, b in (feed.get("faces") or {}).items()
                    for k, e in ((b or {}).get("evidence") or {}).items()
                    if e.get("label") == "NULL"), None)
        if hit:
            e = feed["faces"][hit[0]]["evidence"][hit[1]]
            e["label"], e["n_eff"] = "VALIDATED", 5
            with tempfile.TemporaryDirectory() as td:
                p = os.path.join(td, "macro_insights.json")
                with open(p, "w") as fh:
                    json.dump(feed, fh)
                r21 = _Rep()
                c22_insight_integrity(r21, Ctx(root=root, burn_in=False,
                                               paths={"macro_insights.json": p}))
                ok21 = (red(r21, "C22", "not the basetable") and
                        red(r21, "C22", "fail the house gate"))
    res["C22/tampered_label"] = ok21

    rb = _Rep()
    cb = Ctx(root=root, today=dt.date(2026, 9, 25), burn_in=True, paths=paths)
    for fn in (c19_freshness, c20_value_sanity, c21_cross_face):
        fn(rb, cb)
    res["C19-C23/burn_in_amber_only"] = (not any(c["severity"] == "RED" for c in rb.checks)
                                         and any("burn-in" in c["verdict"] for c in rb.checks))
    return res
