#!/usr/bin/env python3
"""pipeline/build_moves.py -> web/data/moves/  (Competitor Analysis > Moves: "why did it move?")

The QUANT layer of the Moves tab, for EVERY company on the tape (rotation universe, 22 markets). No LLM, no
network: every input is a file the close run already wrote (TradingView/IBKR-derived). Contract with the UI:
state/briefs/mv-data.md. Research dossiers (state/mv/out/M*.json, schema state/briefs/mv-schema.md) are
validated and merged into web/data/moves/co/<SYM>.json.

OUTPUTS
  web/data/moves/s/<nn>.json   {"as_of", "rows": {SYM: rec}}  -- 256 shards, the same FNV-1a shard_of as
                               pipeline/fetch_financials.py, so the UI reuses the fin-shard fetch pattern.
  web/data/moves/index.json    movers board (columnar), industry-group board, research coverage, backdrop.
  web/data/moves/co/<SYM>.json validated dossier + "q" (that symbol's quant rec).
  data/moves_base.parquet      base-rate table (10y, rebuilt weekly or with --rebuild-base).
  data/moves_fwd_history.parquet  forward-P/E snapshot per (symbol, date), appended every run, so fwd P/E
                               becomes point-in-time once a 1-month-old snapshot exists.

METHOD (all returns are simple close-to-close price returns in PERCENT, on each name's OWN trading calendar)
  ret    1d / 1w=5 / 1m=21 / 3m=63 / 6m=126 / 1y=252 sessions; ytd from the last close of the prior year
         (same definitions as engine_rotation.ret_over / ytd_ret).
  z      window return / (daily sigma over the 252 sessions BEFORE the window x sqrt(n)).
  pct    share (0-100) of the name's own rolling same-length moves over up to 5 years whose |move| is smaller
         than today's |move|; windows that end inside the current window are left out; null below 2y history.
  attr   3-stage attribution on daily simple returns (extends engine_attribution.py's 2-stage method):
           market   = beta_m x R_m
           sector   = beta_s x (R_s - R_m)
           industry = beta_i x (R_i - R_s)
           own      = total - market - sector - industry   (a PLUG: the identity holds exactly, also on the
                                                            rounded figures written to the file)
         R_m = the name's listing market, cap-weighted (free float first), LEAVE-ONE-OUT (engine_attribution's
         weights: a second listing weighs 0, an A+H line its class cap). R_s = same-market GICS sector, same
         construction, >= 6 names (else sector = 0, se = null). R_i = same-market INDUSTRY, EQUAL-weight,
         excluding the stock, >= 5 other names with data that day (else that day uses the sector's return; a
         group with < 6 names has no industry series: ind = 0, ie = null). Stage 1 regresses the stock on R_m,
         stage 2 the stage-1 residual on (R_s - R_m), stage 3 the stage-2 residual on (R_i - R_s). ONE estimation
         window: the 252 sessions ending 63 sessions before the last day (>= 126 needed), i.e. strictly before
         all three windows (as engine_attribution). Betas are CLIPPED to [-1, 3] (a fitted beta outside that
         range on daily data is almost always a bad print or a thin name). Composite inputs are winsorised to
         [-60%, +150%] per day so a bad print in one line cannot move a whole market; dates on which fewer than
         half the market's usual count traded (stray/misdated bars) are dropped from that market's calendar.
         lead = the component holding >= 50% of the sum of |components|, else "mixed:<top>+<second>".
  peers  up to 8 same-market same-industry names by market cap (second listings excluded); rank = this
         stock's 1m rank among all same-market same-industry names (1 = best).
  days   the top <= 8 sessions of the last 63 by |daily z| (sigma = the 3m window's) that reach 1.5 sigma
         (always at least the top 3), sorted by |z| desc:
         ex = day % minus the market composite's day %, rv = volume / prior 50-session average, gap = open vs
         prior close, earn = a report within +-1 session (US ledger names; null where we only estimate dates).
  val    multiples are ANCHORED to TradingView's snapshot (fundamentals.json / valuation.json) and moved back in
         time with point-in-time TTM figures from the fin shards (a quarter counts from its report date in the
         SEC earnings ledger, else period end + 45 days) and our own closes:
           pe_D   = pe_f x (px_D/px_f) x (EPS_f / EPS_D)           (null when the TTM EPS at D is <= 0)
           ps_D   = ps_f x (px_D/px_f) x (Rev_f / Rev_D)
           ev_s_D = (px_D/px_f + netdebt_f/mcap_f + d_debt) x ps_f x Rev_f / Rev_D
           fcf_y_D = fcf_y_f x (px_f/px_D) x (FCF_D / FCF_f)
           ev_ebitda, req_g = valuation_history snapshots (daily since 2026-08-22), EV re-priced to the date.
           fpe_D  = px_D / today's forward EPS (basis "today's forward EPS") until moves_fwd_history holds a
                    snapshot within 7 days of D (basis "point-in-time").
           mc_D   = mcap_f x (px_D/px_f)   US dollars (TradingView's cap at fund_d; today's FX for non-US lines)
         Share count is held at today's (dilution is not modelled). chg = % change now vs 1m for mc/pe/fpe/ps/ev_s/
         ev_ebitda and the CHANGE IN PERCENTAGE POINTS for fcf_y and req_g (a % change of a yield or a growth
         rate is not meaningful). hist = month-end values over 3 years (>= 12 needed): p = percentile of now.
  base   for every name, every 21 sessions back over 10 years (non-overlapping), the trailing 21-session excess
         return vs its market (non-leave-one-out composite) is bucketed (<= -30, -30..-20, -20..-10, -10..+10,
         +10..+20, +20..+30, >= +30) x earnings in window (y/n) x region (US / Asia / Europe+other); forward 21-
         and 63-session excess returns give n, median, p25, p75 and hit (% > 0). Survivor-biased: lines delisted
         before the store began are missing.

CLI
  python3 pipeline/build_moves.py              build everything
  python3 pipeline/build_moves.py --check      validate state/mv/out (exit 1 on any error)
  python3 pipeline/build_moves.py --sym A,B    partial build: only those symbols' rows, merged into shards
  python3 pipeline/build_moves.py --rebuild-base
  python3 pipeline/build_moves.py --due [--max N] [--max-lanes L]   research queue -> state/mv/due.json (+ lanes)
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import re
import resource
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config                                                    # noqa: E402
import share_classes                                             # noqa: E402
from engine_attribution import _ols_beta, _weight_map, _weight_of, MIN_SECTOR_N  # noqa: E402

ROOT = config.ROOT
OUT_DIR = config.WEB_DATA_DIR / "moves"
SHARD_DIR = OUT_DIR / "s"
CO_DIR = OUT_DIR / "co"
INDEX_JSON = OUT_DIR / "index.json"
BASE_PARQUET = config.DATA_DIR / "moves_base.parquet"
FWD_HIST = config.DATA_DIR / "moves_fwd_history.parquet"
FIN_DIR = config.WEB_DATA_DIR / "fin"
MV_OUT = ROOT / "state" / "mv" / "out"
DUE_JSON = ROOT / "state" / "mv" / "due.json"
EDD_INDEX = config.WEB_DATA_DIR / "edd" / "index.json"

N_SHARDS = 256
WINS = {"1d": 1, "1w": 5, "1m": 21, "3m": 63, "6m": 126, "1y": 252}
Z_WINS = ("1d", "1w", "1m", "3m")
PCT_WINS = ("1w", "1m", "3m")
ATTR_WINS = ("1w", "1m", "3m")
EST_WIN = 252
MIN_EST = 126
MIN_SIGMA_N = 60
BETA_LO, BETA_HI = -1.0, 3.0
MIN_IND_OTHERS = 5
COMP_CLIP = (-0.6, 1.5)
SPARSE_FRAC = 0.5
CHART_N = 70
DAYS_LOOKBACK = 63
DAYS_TOP = 8
DAYS_MIN_N = 3
DAYS_MIN_Z = 1.5
RV_N = 50
PEERS_N = 8
PCT_SESSIONS = 1260
PCT_MIN = 504
HIST_MONTHS = 36
HIST_MIN = 12
REPORT_LAG = 45
EST_SPIKE = 2.0           # volume spike that confirms an estimated (non-ledger) report date
LEDGER_SLACK = 10
SNAP_TOL = 7
GATE_VAL = 50e6           # the Markets tab's default $/day gate (web/app.js DEFAULT_VAL)
GROUP_FLOOR = 2e6         # leaderboards never go below this (web/app.js LEADER_MIN_VAL)
GROUP_MIN_N = 5
RECENT_DAYS = 820         # calendar days of OHLCV: >= 315 sessions + slack, 1y weekly, ytd
LONG_DAYS = 5 * 366 + 60  # closes for the 5y percentile and the 3y month-end history
BASE_YEARS = 10
BASE_MAX_AGE_DAYS = 7
BASE_STEP = 21
BASE_MIN_N = 30
DUE_OWN = 15.0
DUE_Z = 2.5
DUE_AGE_DAYS = 14
LANE_SIZE = 4                     # companies per research lane (--due --max-lanes)
BD_AGE_DAYS = 10                  # backdrop older than this gets a refresh lane when >= 2 lanes are allowed
INFLIGHT_H = 3                    # a lane plan this young may still be running: its companies are not re-planned
FIRST_MKT = "US"                  # research lanes take this market's due names first
WIDE_MCAP_US = 10e9               # research universe also takes US companies above this market cap (USD) …
WIDE_MCAP_INTL = 25e9             # … and companies elsewhere above this one
WATCHLIST_DIR = ROOT.parent / "watchlist"   # the owner's TradingView list exports (outside the repo; optional)
DUE_DIR = ROOT / "state" / "mv" / "due"
QKEYS = ("sym", "name", "mkt", "sec", "ind", "ccy", "px", "d", "ret", "z", "pct", "vol", "attr", "peers", "peer_med",
         "rank", "days", "val", "pos", "base", "earn", "auto")

BUCKET_LABELS = ["≤ −30%", "−30…−20%", "−20…−10%", "−10…+10%", "+10…+20%", "+20…+30%", "≥ +30%"]
ASIA = {"China", "Japan", "India", "Hong Kong", "Taiwan", "Korea", "Singapore", "Australia"}
LEAD_NAMES = ("mkt", "sec", "ind", "own")
SUFFIX_CCY = {".NS": "INR", ".BO": "INR", ".KS": "KRW", ".KQ": "KRW", ".T": "JPY", ".TW": "TWD",
              ".TWO": "TWD", ".HK": "HKD", ".AS": "EUR", ".L": "GBX", ".ST": "SEK", ".TO": "CAD",
              ".V": "CAD", ".SI": "SGD", ".DE": "EUR", ".PA": "EUR", ".SW": "CHF", ".MI": "EUR",
              ".MC": "EUR", ".CO": "DKK", ".OL": "NOK", ".WA": "PLN", ".HE": "EUR", ".AX": "AUD",
              ".SS": "CNY", ".SZ": "CNY"}

T0 = time.time()


def log(msg):
    print(f"[{time.time() - T0:6.1f}s] {msg}", flush=True)


# ----------------------------------------------------------------------------------------------- small helpers

def fnv1a(s):
    h = 0x811C9DC5
    for b in s.encode("utf-8"):
        h ^= b
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h


def shard_of(sym):
    """Identical to pipeline/fetch_financials.shard_of (parity asserted in tests)."""
    return f"{fnv1a(sym) & (N_SHARDS - 1):02x}"


def fin_(x):
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def rnd(x, nd=2):
    f = fin_(x)
    return None if f is None else round(f, nd)


def sig4(x):
    f = fin_(x)
    return None if f is None else float(f"{f:.4g}")


def clean(o):
    """JSON-safe copy: numpy scalars -> python, NaN/inf -> None, integral floats -> int (shorter files)."""
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (bool, np.bool_)):
        return bool(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (float, np.floating)):
        f = float(o)
        if not math.isfinite(f):
            return None
        if f.is_integer() and abs(f) < 2 ** 53:
            return int(f)
        return f
    if isinstance(o, np.datetime64):
        return str(o)[:10]
    return o


def dumps(o):
    return json.dumps(clean(o), separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def write_atomic(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def d64(s):
    if s is None or (isinstance(s, float) and not math.isfinite(s)):
        return None
    try:
        v = np.datetime64(str(s)[:10], "D")
    except (ValueError, TypeError):
        return None
    return None if np.isnat(v) else v


def iso(d):
    return None if d is None else str(d)[:10]


def ret_pct(a, b):
    """% change from b to a (a/b - 1), None on bad input."""
    a, b = fin_(a), fin_(b)
    if a is None or b is None or b <= 0 or a <= 0:
        return None
    return (a / b - 1.0) * 100.0


def region_grp(region):
    if region == "US":
        return "US"
    return "Asia" if region in ASIA else "Europe+other"


def bucket_of(x):
    """Trailing 1M excess (%) -> bucket index 0..6. Edges: <=-30 | (-30,-20] | (-20,-10] | (-10,+10) |
    [+10,+20) | [+20,+30) | >=+30 — symmetric around zero."""
    x = fin_(x)
    if x is None:
        return None
    if x <= -30:
        return 0
    if x <= -20:
        return 1
    if x <= -10:
        return 2
    if x < 10:
        return 3
    if x < 20:
        return 4
    if x < 30:
        return 5
    return 6


def lead_of(comps):
    """comps {mkt, sec, ind, own} -> 'own' | ... | 'mixed:own+sec'."""
    vals = [(k, abs(fin_(comps.get(k)) or 0.0)) for k in LEAD_NAMES]
    tot = sum(v for _, v in vals)
    if tot <= 0:
        return None
    vals.sort(key=lambda kv: -kv[1])
    if vals[0][1] / tot >= 0.5:
        return vals[0][0]
    return f"mixed:{vals[0][0]}+{vals[1][0]}"


def sigma_before(rs, w):
    """Std of the (up to) 252 daily returns BEFORE the last w returns; None if < MIN_SIGMA_N."""
    if len(rs) <= w:
        return None
    seg = rs[max(0, len(rs) - w - EST_WIN):len(rs) - w]
    seg = seg[np.isfinite(seg)]
    if len(seg) < MIN_SIGMA_N:
        return None
    s = float(np.std(seg, ddof=1))
    return s if s > 0 else None


def pct_rank(c5, n, cur):
    """Percentile (0-100) of |cur| among |rolling n-session returns| of closes c5 over up to 5 years,
    excluding windows that end inside the current window. None below 2 years of history."""
    if cur is None or len(c5) < PCT_MIN + n:
        return None
    c = c5[-(PCT_SESSIONS + n):]
    with np.errstate(divide="ignore", invalid="ignore"):
        r = c[n:] / c[:-n] - 1.0
    hist = r[:-n] if n > 0 else r
    hist = hist[np.isfinite(hist)]
    if len(hist) < 50:
        return None
    return float(np.mean(np.abs(hist) < abs(cur)) * 100.0)


def attribute(c, lv_m, lv_s, lv_i, has_sec, has_ind, wins=(5, 21, 63)):
    """3-stage attribution. c = own closes; lv_* = composite LEVELS sampled on the same own dates.
    Returns (betas, {w: {...fractions...}}) or None when the estimation window is too short."""
    c = np.asarray(c, float)
    n = len(c)
    rs = c[1:] / c[:-1] - 1.0
    rm = lv_m[1:] / lv_m[:-1] - 1.0
    rsec = lv_s[1:] / lv_s[:-1] - 1.0
    rind = lv_i[1:] / lv_i[:-1] - 1.0
    W = max(wins)
    if len(rs) < W + MIN_EST:
        return None
    sl = slice(max(0, len(rs) - W - EST_WIN), len(rs) - W)
    es, em, esec, eind = rs[sl], rm[sl], rsec[sl], rind[sl]
    ok = np.isfinite(es) & np.isfinite(em) & np.isfinite(esec) & np.isfinite(eind)
    if ok.sum() < MIN_EST:
        return None
    es, em, esec, eind = es[ok], em[ok], esec[ok], eind[ok]
    bm, _ = _ols_beta(em, es)
    if bm is None:
        return None
    bm = float(np.clip(bm, BETA_LO, BETA_HI))
    res = es - bm * em
    bs = bi = None
    if has_sec:
        xs = esec - em
        b, _ = _ols_beta(xs, res)
        if b is not None:
            bs = float(np.clip(b, BETA_LO, BETA_HI))
            res = res - bs * xs
            if has_ind:
                xi = eind - esec
                b, _ = _ols_beta(xi, res)
                if b is not None:
                    bi = float(np.clip(b, BETA_LO, BETA_HI))
    out = {}
    for w in wins:
        if n <= w or not (c[-1 - w] > 0):
            continue
        tot = c[-1] / c[-1 - w] - 1.0
        Rm = lv_m[-1] / lv_m[-1 - w] - 1.0
        Rs = lv_s[-1] / lv_s[-1 - w] - 1.0
        Ri = lv_i[-1] / lv_i[-1 - w] - 1.0
        mkt = bm * Rm
        sec = bs * (Rs - Rm) if bs is not None else 0.0
        ind = bi * (Ri - Rs) if bi is not None else 0.0
        out[w] = {"tot": tot, "mkt": mkt, "sec": sec, "ind": ind, "own": tot - mkt - sec - ind,
                  "Rm": Rm, "Rs": Rs if bs is not None else None, "Ri": Ri if bi is not None else None}
    return (bm, bs, bi), out


def attr_record(win_out, betas, names):
    """Fractions -> the rounded % record. own is re-plugged from the ROUNDED parts, so the identity holds
    exactly on the numbers a reader sees."""
    bm, bs, bi = betas
    tot = rnd(win_out["tot"] * 100, 2)
    mkt = rnd(win_out["mkt"] * 100, 2)
    sec = rnd(win_out["sec"] * 100, 2) if bs is not None else 0.0
    ind = rnd(win_out["ind"] * 100, 2) if bi is not None else 0.0
    own = round(tot - mkt - sec - ind, 2)
    rec = {"tot": tot, "mkt": mkt, "sec": sec, "ind": ind, "own": own,
           "bm": names[0], "se": names[1] if bs is not None else None,
           "ie": names[2] if bi is not None else None,
           "bm_r": rnd(win_out["Rm"] * 100, 2),
           "se_r": rnd(win_out["Rs"] * 100, 2) if win_out["Rs"] is not None else None,
           "ie_r": rnd(win_out["Ri"] * 100, 2) if win_out["Ri"] is not None else None,
           "beta_m": rnd(bm, 2), "beta_s": rnd(bs, 2), "beta_i": rnd(bi, 2)}
    rec["lead"] = lead_of(rec)
    return rec


def loo_cw(R, w):
    """Leave-one-out weighted composite (numpy port of engine_attribution._build_excl, plus a guard that
    returns NaN where no OTHER name traded)."""
    present = np.isfinite(R)
    Rv = np.where(present, R, 0.0)
    W = np.broadcast_to(w[None, :], R.shape)
    wp = np.where(present, W, 0.0)
    contrib = Rv * W
    num = contrib.sum(1, keepdims=True)
    den = wp.sum(1, keepdims=True)
    others = present.sum(1, keepdims=True) - present
    with np.errstate(divide="ignore", invalid="ignore"):
        ex = (num - contrib) / (den - wp)
    bad = (others <= 0) | ~np.isfinite(ex) | ((den - wp) <= 1e-12 * np.maximum(den, 1e-300))
    ex[bad] = np.nan
    return ex


def loo_ew(R, min_others=MIN_IND_OTHERS):
    present = np.isfinite(R)
    Rv = np.where(present, R, 0.0)
    s = Rv.sum(1, keepdims=True)
    cnt = present.sum(1, keepdims=True)
    ex_n = cnt - present
    with np.errstate(divide="ignore", invalid="ignore"):
        ex = (s - Rv) / ex_n
    ex[ex_n < min_others] = np.nan
    return ex


def levels(ret):
    return np.cumprod(1.0 + np.nan_to_num(ret, nan=0.0), axis=0)


# -------------------------------------------------------------------------------------------------- price store

class Bars:
    """Columnar OHLCV sorted by (symbol, date), deduped keep-last; get(sym) -> slice."""

    def __init__(self, cols, since, symbols=None):
        filters = [("date", ">=", pd.Timestamp(str(since)))]
        if symbols is not None:
            filters.append(("symbol", "in", sorted(symbols)))
        t = pq.read_table(config.OHLCV_PARQUET, columns=["symbol", "date"] + list(cols), filters=filters,
                          read_dictionary=["symbol"])
        symcat = pd.Categorical(t.column("symbol").to_pandas())
        cats = [str(x) for x in symcat.categories]
        code = np.asarray(symcat.codes, dtype=np.int32)
        date = t.column("date").to_numpy().astype("datetime64[D]")
        data = {c: t.column(c).to_numpy().astype(np.float64) for c in cols}
        del t, symcat
        # canonical symbol order so codes are stable
        order_names = np.argsort(np.array(cats, dtype=object))
        remap = np.empty(len(cats), np.int32)
        remap[order_names] = np.arange(len(cats), dtype=np.int32)
        code = remap[code]
        self.syms = [cats[i] for i in order_names]
        o = np.lexsort((np.arange(len(code)), date, code))
        code, date = code[o], date[o]
        data = {c: v[o] for c, v in data.items()}
        keep = np.ones(len(code), bool)
        if len(code) > 1:
            keep[:-1] = (code[1:] != code[:-1]) | (date[1:] != date[:-1])
        self.code, self.date = code[keep], date[keep]
        self.cols = {c: v[keep] for c, v in data.items()}
        self.idx = {s: i for i, s in enumerate(self.syms)}
        self.bounds = np.searchsorted(self.code, np.arange(len(self.syms) + 1))
        self.n = len(self.code)

    def get(self, sym):
        i = self.idx.get(sym)
        if i is None:
            return None
        a, b = self.bounds[i], self.bounds[i + 1]
        return slice(a, b) if b > a else None

    @property
    def last_date(self):
        return self.date.max() if self.n else None


# ------------------------------------------------------------------------------------------------- input loaders

def load_json(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except Exception:                                            # noqa: BLE001
        return default


def load_universe():
    u = pd.read_csv(config.UNIVERSE_CSV, dtype={"symbol": str})
    u = u[~u["symbol"].duplicated(keep="first")]
    out = {}
    for r in u.itertuples(index=False):
        out[r.symbol] = {"name": r.name if isinstance(r.name, str) else r.symbol,
                         "sector": r.sector if isinstance(r.sector, str) else None,
                         "industry": r.industry if isinstance(r.industry, str) else None,
                         "region": r.region if isinstance(r.region, str) else None,
                         "earn": r.earnings_date if isinstance(r.earnings_date, str) else None}
    return out


def load_rotation():
    d = load_json(config.WEB_DATA_DIR / "rotation.json", {}) or {}
    rows = d.get("rows") or []
    if isinstance(rows, dict):
        rows = list(rows.values())
    if rows and isinstance(rows[0], list):
        cols = d.get("cols") or []
        rows = [dict(zip(cols, r)) for r in rows]
    return {r["symbol"]: r for r in rows if isinstance(r, dict) and r.get("symbol")}


def load_fin(symbols=None):
    """sym -> compact fin record with PIT-ready arrays (newest first)."""
    out = {}
    for f in sorted(FIN_DIR.glob("[0-9a-f][0-9a-f].json")):
        d = load_json(f, {}) or {}
        for s, r in d.items():
            if symbols is not None and s not in symbols:
                continue
            q = r.get("q") or {}
            ql = r.get("ql") or []
            if not ql or not q:
                continue
            ends = []
            for i, lab in enumerate(ql):
                ends.append(_label_end(lab, r.get("qe") if i == 0 else None))
            out[s] = {"ends": ends, "cur": r.get("cur"), "lc": r.get("lc"),
                      **{k: list(q.get(k) or []) for k in ("eps", "rev", "ebitda", "fcf", "debt")}}
    return out


_MON = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct",
                                     "Nov", "Dec"], 1)}


def _label_end(lab, qe=None):
    m = re.match(r"^([A-Za-z]{3})-(\d{2})$", str(lab or ""))
    if not m or m.group(1) not in _MON:
        return d64(qe)
    mon, yy = _MON[m.group(1)], 2000 + int(m.group(2))
    end = (np.datetime64(f"{yy:04d}-{mon:02d}", "M") + 1).astype("datetime64[D]") - 1
    qd = d64(qe)
    if qd is not None and abs(int((qd - end).astype(int))) <= 31:
        return qd
    return end


def ttm(arr, i):
    """TTM sum of quarters i..i+3 (newest-first arrays) or None."""
    if i is None or i + 4 > len(arr):
        return None
    vals = [fin_(x) for x in arr[i:i + 4]]
    if any(v is None for v in vals):
        return None
    return float(sum(vals))


def load_ledger():
    """US SEC 8-K ledger -> sym -> {"ev": sorted event dates (reaction session), "rep": report dates,
    "next": next expected date}."""
    p = config.DATA_DIR / "earnings_ledger.parquet"
    if not p.exists():
        return {}
    e = pd.read_parquet(p, columns=["symbol", "report_date", "reaction_date", "period_end", "kind",
                                    "primary", "status"])
    e = e[e["primary"].fillna(False) & (e["kind"] == "quarterly")]
    out = {}
    for s, g in e.groupby("symbol"):
        rep = g[g["status"] == "reported"]
        ev = rep["reaction_date"].fillna(rep["report_date"]).dropna().values.astype("datetime64[D]")
        rd = rep["report_date"].dropna().values.astype("datetime64[D]")
        pe = rep["period_end"].values.astype("datetime64[D]")
        nxt = g[g["status"] == "expected"]["report_date"].dropna().values.astype("datetime64[D]")
        rd_all = rep["report_date"].values.astype("datetime64[D]")
        out[s] = {"ev": np.sort(ev), "rep": rd_all, "pend": pe, "next": nxt.min() if len(nxt) else None}
    return out


def known_dates(fin, led):
    """When each fin quarter became public: the ledger's report date (period end within 10 days), else
    period end + 45 days."""
    out = []
    pend = (led or {}).get("pend")
    rep = (led or {}).get("rep")
    ok = None
    if pend is not None and len(pend):
        ok = ~np.isnat(pend) & ~np.isnat(rep)
        pend, rep = pend[ok], rep[ok]
    for e in fin["ends"]:
        if e is None:
            out.append(None)
            continue
        kd = None
        if ok is not None and len(pend):
            hit = np.nonzero(np.abs((pend - e).astype(int)) <= LEDGER_SLACK)[0]
            if len(hit):
                kd = rep[hit[0]]
        out.append(kd if kd is not None else e + REPORT_LAG)
    return out


def pit_i(kd, D):
    """Index (newest first) of the newest quarter known at date D."""
    if D is None:
        return None
    for i, k in enumerate(kd):
        if k is not None and k <= D:
            return i
    return None


def load_series(path, cols, date_col="date"):
    """parquet -> sym -> (dates D, {col: values}) sorted by date."""
    if not Path(path).exists():
        return {}
    df = pd.read_parquet(path, columns=["symbol", date_col] + cols).dropna(subset=[date_col])
    df = df.sort_values(["symbol", date_col])
    out = {}
    for s, g in df.groupby("symbol", sort=False):
        out[s] = (g[date_col].values.astype("datetime64[D]"), {c: g[c].to_numpy(float) for c in cols})
    return out


def load_fx():
    try:
        fx = pd.read_parquet(config.DATA_DIR / "fx_series.parquet")
        return fx.sort_values("date").groupby("symbol")["value"].last().to_dict()
    except Exception:                                            # noqa: BLE001
        return {}


def fx_factor(cur, lc, fx):
    """Multiply a report-currency per-share figure by this to get listing price units (pence aware)."""
    if not cur or not lc:
        return None
    mult = 1.0
    if lc == "GBX":
        lc, mult = "GBP", 100.0
    if cur == lc:
        return mult
    a, b = fx.get(lc), fx.get(cur)
    if lc == "USD":
        a = 1.0
    if cur == "USD":
        b = 1.0
    if not a or not b:
        return None
    return a / b * mult


def ccy_of(sym, fin):
    if fin and fin.get("lc"):
        return fin["lc"]
    for suf, c in SUFFIX_CCY.items():
        if sym.endswith(suf):
            return c
    return "USD"


# ----------------------------------------------------------------------------------------------- research layer

DIRECTIONS = {"down", "up"}
REACTIONS = {"overreaction", "fair", "underreaction", "unclear"}
THESES = {"improved", "intact", "dented", "broken"}
STANCES = {"attractive", "wait", "avoid", "stretched"}
CONVICTIONS = {"high", "medium", "low"}
DRIVER_TYPES = set("macro rates fx commodity sector sub_sector peer earnings guidance customer competition product "
                   "contract regulation legal financing dilution management analyst flows positioning index "
                   "technical valuation short_report m_and_a supply_chain geopolitics other".split())
LEVELS = {"macro", "sector", "sub_sector", "company", "flows"}
IMPACTS = {"neg", "pos"}
DURABILITY = {"one_off", "cyclical", "structural"}
TL_KINDS = {"company", "peer", "macro", "sector", "analyst", "flows"}
VALIDITY = {"valid", "partly_valid", "overblown", "unproven"}
PRICED = {"fully", "partly", "not"}
SEV = {"h", "m", "l"}
ACTIONS = {"upgrade", "downgrade", "init", "reiterate", "pt_cut", "pt_raise"}
LINKS = {"peer", "customer", "supplier", "competitor"}
TIERS = {"primary", "tier1", "tier2"}
REGIMES = {"risk_off", "rotation", "risk_on", "mixed"}
BD_KINDS = {"macro", "policy", "sector", "earnings", "flows"}
BANNED_HOSTS = ("x.com", "twitter.com", "reddit.com", "stocktwits.com", "facebook.com", "tiktok.com",
                "instagram.com", "t.me", "youtube.com")
TOP_KEYS = {"sym", "name", "as_of", "window", "direction", "headline", "summary", "verdict", "drivers", "timeline",
            "concerns", "bull", "bear", "fundamentals_vs_price", "flows", "readacross", "pm_questions",
            "catalysts", "sources"}
COUNTS = {"drivers": (3, 7), "timeline": (5, 12), "concerns": (3, 6), "bull": (3, 5), "bear": (3, 5),
          "pm_questions": (5, 8), "catalysts": (2, 5)}
RE_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
RE_RANGE = re.compile(r"^\d{4}-\d{2}-\d{2}/\d{4}-\d{2}-\d{2}$")
RE_PERIOD = re.compile(r"^\d{4}(-\d{2}(-\d{2})?|-Q[1-4]|-H[12])?$")


def _is_date(s):
    if not isinstance(s, str) or not RE_DATE.match(s):
        return False
    return d64(s) is not None


def _host(u):
    m = re.match(r"^https?://([^/:?#]+)", str(u or ""), re.I)
    return (m.group(1).lower() if m else "")


def _check_sources(doc, errs, warns, where):
    ids = set()
    srcs = doc.get("sources")
    if not isinstance(srcs, list) or not srcs:
        errs.append(f"{where}: sources missing or empty")
        return ids
    for i, s in enumerate(srcs):
        if not isinstance(s, dict):
            errs.append(f"{where}: sources[{i}] not an object")
            continue
        sid = s.get("id")
        if not isinstance(sid, str) or not re.match(r"^s\d+$", sid):
            errs.append(f"{where}: sources[{i}] bad id {sid!r}")
        elif sid in ids:
            errs.append(f"{where}: duplicate source id {sid}")
        ids.add(sid)
        if s.get("tier") not in TIERS:
            errs.append(f"{where}: source {sid} bad tier {s.get('tier')!r}")
        url = s.get("url")
        if not isinstance(url, str) or not re.match(r"^https?://", url):
            errs.append(f"{where}: source {sid} bad url")
        else:
            h = _host(url)
            if any(h == b or h.endswith("." + b) for b in BANNED_HOSTS):
                errs.append(f"{where}: source {sid} is social media ({h}) — never evidence")
        if s.get("date") not in (None, "") and not _is_date(s.get("date")):
            warns.append(f"{where}: source {sid} date {s.get('date')!r} not YYYY-MM-DD")
        if not s.get("title") or not s.get("pub"):
            warns.append(f"{where}: source {sid} missing title/pub")
    return ids


def _check_refs(items, ids, errs, warns, where, required=True):
    if not isinstance(items, list):
        return
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            errs.append(f"{where}[{i}] not an object")
            continue
        src = it.get("src")
        if src is None or src == []:
            (errs if required else warns).append(f"{where}[{i}] cites no source")
            continue
        if not isinstance(src, list):
            errs.append(f"{where}[{i}] src must be a list")
            continue
        for sid in src:
            if sid not in ids:
                errs.append(f"{where}[{i}] cites unknown source {sid!r}")


def _enum(v, allowed, errs, where):
    if v not in allowed:
        errs.append(f"{where}: {v!r} not in {sorted(allowed)}")


def validate_dossier(d, known_syms=None):
    """-> (errors, warnings). Unknown extra keys are allowed (warned at the top level only)."""
    errs, warns = [], []
    if not isinstance(d, dict):
        return ["dossier is not an object"], warns
    sym = d.get("sym")
    where = str(sym or "?")
    if not isinstance(sym, str) or not sym:
        errs.append("sym missing")
    elif known_syms is not None and sym not in known_syms:
        errs.append(f"{where}: sym not on the tape (universe)")
    for k in TOP_KEYS:
        if k not in d:
            errs.append(f"{where}: missing key {k}")
    extra = set(d) - TOP_KEYS
    if extra:
        warns.append(f"{where}: extra keys {sorted(extra)}")
    if not _is_date(d.get("as_of")):
        errs.append(f"{where}: as_of not YYYY-MM-DD")
    w = d.get("window") or {}
    if not isinstance(w, dict):
        errs.append(f"{where}: window not an object")
        w = {}
    for k in ("from", "to"):
        if not _is_date(w.get(k)):
            errs.append(f"{where}: window.{k} not YYYY-MM-DD")
    if fin_(w.get("move_pct")) is None:
        errs.append(f"{where}: window.move_pct not a number")
    if not w.get("label"):
        warns.append(f"{where}: window.label missing")
    _enum(d.get("direction"), DIRECTIONS, errs, f"{where}: direction")
    if not isinstance(d.get("headline"), str) or not d.get("headline"):
        errs.append(f"{where}: headline missing")
    if not isinstance(d.get("summary"), list) or not d.get("summary"):
        errs.append(f"{where}: summary must be a non-empty list")
    v = d.get("verdict") or {}
    if not isinstance(v, dict):
        errs.append(f"{where}: verdict not an object")
        v = {}
    _enum(v.get("reaction"), REACTIONS, errs, f"{where}: verdict.reaction")
    _enum(v.get("thesis"), THESES, errs, f"{where}: verdict.thesis")
    _enum(v.get("stance"), STANCES, errs, f"{where}: verdict.stance")
    _enum(v.get("conviction"), CONVICTIONS, errs, f"{where}: verdict.conviction")
    for k in ("reaction_why", "trigger", "kill"):
        if not v.get(k):
            errs.append(f"{where}: verdict.{k} missing")
    if not isinstance(v.get("why"), list) or not v.get("why"):
        errs.append(f"{where}: verdict.why must be a non-empty list")
    ids = _check_sources(d, errs, warns, where)
    drivers = d.get("drivers") if isinstance(d.get("drivers"), list) else []
    seen = set()
    share = 0.0
    for i, dr in enumerate(drivers):
        if not isinstance(dr, dict):
            continue
        did = dr.get("id")
        if not isinstance(did, str) or not re.match(r"^d\d+$", did) or did in seen:
            errs.append(f"{where}: drivers[{i}] bad/duplicate id {did!r}")
        seen.add(did)
        _enum(dr.get("type"), DRIVER_TYPES, errs, f"{where}: drivers[{i}].type")
        _enum(dr.get("level"), LEVELS, errs, f"{where}: drivers[{i}].level")
        _enum(dr.get("impact"), IMPACTS, errs, f"{where}: drivers[{i}].impact")
        _enum(dr.get("durability"), DURABILITY, errs, f"{where}: drivers[{i}].durability")
        if not isinstance(dr.get("new_info"), bool):
            errs.append(f"{where}: drivers[{i}].new_info must be true/false")
        sh = fin_(dr.get("share"))
        if sh is None or not (0 <= sh <= 100):
            errs.append(f"{where}: drivers[{i}].share must be 0-100")
        else:
            share += sh
        dt = dr.get("date")
        if dt not in (None, "") and not (_is_date(dt) or (isinstance(dt, str) and RE_RANGE.match(dt))):
            errs.append(f"{where}: drivers[{i}].date {dt!r} not a date or date/date range")
    if drivers and not (70 <= share <= 130):
        warns.append(f"{where}: driver shares sum to {share:.0f} (expected ≈ 100)")
    _check_refs(drivers, ids, errs, warns, f"{where}: drivers")
    tl = d.get("timeline") if isinstance(d.get("timeline"), list) else []
    for i, t in enumerate(tl):
        if isinstance(t, dict):
            if not _is_date(t.get("d")):
                errs.append(f"{where}: timeline[{i}].d not YYYY-MM-DD")
            _enum(t.get("kind"), TL_KINDS, errs, f"{where}: timeline[{i}].kind")
    _check_refs(tl, ids, errs, warns, f"{where}: timeline")
    cs = d.get("concerns") if isinstance(d.get("concerns"), list) else []
    seen = set()
    for i, c in enumerate(cs):
        if not isinstance(c, dict):
            continue
        cid = c.get("id")
        if not isinstance(cid, str) or not re.match(r"^c\d+$", cid) or cid in seen:
            errs.append(f"{where}: concerns[{i}] bad/duplicate id {cid!r}")
        seen.add(cid)
        _enum(c.get("validity"), VALIDITY, errs, f"{where}: concerns[{i}].validity")
        _enum(c.get("priced_in"), PRICED, errs, f"{where}: concerns[{i}].priced_in")
        _enum(c.get("sev"), SEV, errs, f"{where}: concerns[{i}].sev")
    _check_refs(cs, ids, errs, warns, f"{where}: concerns")
    _check_refs(d.get("bull"), ids, errs, warns, f"{where}: bull")
    _check_refs(d.get("bear"), ids, errs, warns, f"{where}: bear")
    _check_refs(d.get("pm_questions"), ids, errs, warns, f"{where}: pm_questions", required=False)
    fl = d.get("flows") if isinstance(d.get("flows"), dict) else {}
    aa = fl.get("analyst_actions") if isinstance(fl.get("analyst_actions"), list) else []
    for i, a in enumerate(aa):
        if isinstance(a, dict):
            _enum(a.get("action"), ACTIONS, errs, f"{where}: analyst_actions[{i}].action")
            if not _is_date(a.get("d")):
                errs.append(f"{where}: analyst_actions[{i}].d not YYYY-MM-DD")
    _check_refs(aa, ids, errs, warns, f"{where}: analyst_actions", required=False)
    for i, r in enumerate(d.get("readacross") or []):
        if isinstance(r, dict):
            _enum(r.get("link"), LINKS, errs, f"{where}: readacross[{i}].link")
    for i, c in enumerate(d.get("catalysts") or []):
        if isinstance(c, dict):
            dc = c.get("d")
            if not (isinstance(dc, str) and (RE_PERIOD.match(dc) or RE_RANGE.match(dc))):
                warns.append(f"{where}: catalysts[{i}].d {dc!r} not a date/quarter")
    fvp = d.get("fundamentals_vs_price") if isinstance(d.get("fundamentals_vs_price"), dict) else {}
    if fvp and fvp.get("est_chg_pct") is not None and fin_(fvp.get("est_chg_pct")) is None:
        errs.append(f"{where}: fundamentals_vs_price.est_chg_pct must be a number or null")
    for k, (lo, hi) in COUNTS.items():
        n = len(d.get(k) or []) if isinstance(d.get(k), list) else 0
        if not (lo <= n <= hi):
            warns.append(f"{where}: {k} has {n} items (brief: {lo}–{hi})")
    # verdict discipline (mv-schema.md)
    if v.get("stance") == "attractive":
        bad = []
        if v.get("thesis") not in ("intact", "improved"):
            bad.append("thesis must be intact/improved")
        if d.get("direction") == "down" and v.get("reaction") not in ("overreaction", "unclear"):
            bad.append("reaction must be overreaction/unclear")
        if any(isinstance(c, dict) and c.get("validity") == "valid" and c.get("sev") == "h"
               and c.get("priced_in") == "not" for c in cs):
            bad.append("an unresolved high-severity valid concern (priced_in=not) is open")
        if bad:
            errs.append(f"{where}: stance 'attractive' breaks verdict discipline: " + "; ".join(bad))
    if v.get("stance") == "stretched" and d.get("direction") == "down":
        warns.append(f"{where}: stance 'stretched' is meant for up-moves")
    txt = json.dumps({k: d.get(k) for k in ("headline", "summary", "verdict")}).lower()
    if "price target" in txt or "fair value" in txt:
        warns.append(f"{where}: mentions a price target / fair value in the verdict text")
    return errs, warns


def validate_backdrop(b):
    errs, warns = [], []
    if not isinstance(b, dict):
        return ["backdrop is not an object"], warns
    where = "backdrop"
    if not _is_date(b.get("as_of")):
        errs.append(f"{where}: as_of not YYYY-MM-DD")
    if not b.get("headline"):
        errs.append(f"{where}: headline missing")
    _enum(b.get("regime"), REGIMES, errs, f"{where}: regime")
    ids = _check_sources(b, errs, warns, where)
    seen = set()
    for i, t in enumerate(b.get("themes") or []):
        if not isinstance(t, dict):
            continue
        tid = t.get("id")
        if not isinstance(tid, str) or not re.match(r"^t\d+$", tid) or tid in seen:
            errs.append(f"{where}: themes[{i}] bad/duplicate id {tid!r}")
        seen.add(tid)
        _enum(t.get("dir"), IMPACTS, errs, f"{where}: themes[{i}].dir")
    _check_refs(b.get("themes"), ids, errs, warns, f"{where}: themes")
    for i, t in enumerate(b.get("timeline") or []):
        if isinstance(t, dict):
            if not _is_date(t.get("d")):
                errs.append(f"{where}: timeline[{i}].d not YYYY-MM-DD")
            _enum(t.get("kind"), BD_KINDS, errs, f"{where}: timeline[{i}].kind")
    _check_refs(b.get("timeline"), ids, errs, warns, f"{where}: timeline")
    for i, s in enumerate(b.get("sub_sectors") or []):
        if isinstance(s, dict):
            _enum(s.get("dir"), IMPACTS, errs, f"{where}: sub_sectors[{i}].dir")
    _check_refs(b.get("sub_sectors"), ids, errs, warns, f"{where}: sub_sectors", required=False)
    return errs, warns


def load_research(known_syms=None, verbose=True):
    """-> (valid dossiers newest-per-symbol {sym: doc}, backdrop or None, n_errors, report lines)."""
    lines, nerr = [], 0
    best = {}
    for f in sorted(glob.glob(str(MV_OUT / "M*.json"))):
        try:
            doc = json.loads(Path(f).read_text())
        except Exception as e:                                   # noqa: BLE001
            lines.append(f"ERROR {Path(f).name}: unreadable JSON ({e.__class__.__name__}: {e})")
            nerr += 1
            continue
        items = doc if isinstance(doc, list) else [doc]
        for d in items:
            errs, warns = validate_dossier(d, known_syms)
            tag = f"{Path(f).name}:{(d or {}).get('sym') if isinstance(d, dict) else '?'}"
            for w in warns:
                lines.append(f"warn  {tag}: {w}")
            for e in errs:
                lines.append(f"ERROR {tag}: {e}")
            nerr += len(errs)
            if errs:
                continue
            s = d["sym"]
            if s not in best or str(d["as_of"]) >= str(best[s]["as_of"]):
                best[s] = d
    backdrop = None
    bp = MV_OUT / "backdrop.json"
    if bp.exists():
        try:
            b = json.loads(bp.read_text())
            errs, warns = validate_backdrop(b)
            for w in warns:
                lines.append(f"warn  backdrop.json: {w}")
            for e in errs:
                lines.append(f"ERROR backdrop.json: {e}")
            nerr += len(errs)
            if not errs:
                backdrop = b
        except Exception as e:                                   # noqa: BLE001
            lines.append(f"ERROR backdrop.json: unreadable JSON ({e})")
            nerr += 1
    if verbose:
        for ln in lines:
            print("  " + ln)
    return best, backdrop, nerr, lines


# --------------------------------------------------------------------------------------------------- base rates

def build_base(uni, wraw, ledger, fin, as_of):
    """10y base-rate table -> BASE_PARQUET (aggregated; small)."""
    log("base: reading 10y closes")
    since = as_of - np.timedelta64(BASE_YEARS * 366 + 120, "D")
    syms = {s for s, u in uni.items() if u.get("region")}
    bars = Bars(["close"], since)
    by_region = {}
    for s in syms:
        by_region.setdefault(uni[s]["region"], []).append(s)
    grp_l, bkt_l, earn_l, f1_l, f3_l = [], [], [], [], []
    first_date = None
    for region, rsyms in sorted(by_region.items()):
        rsyms = [s for s in rsyms if bars.get(s) is not None]
        if len(rsyms) < 20:
            continue
        cal, M = _matrix(bars, rsyms, ["close"])
        C = M["close"]
        keep = _dense_dates(C)
        cal, C = cal[keep], C[keep]
        R = np.full_like(C, np.nan)
        with np.errstate(divide="ignore", invalid="ignore"):
            R[1:] = C[1:] / C[:-1] - 1.0
        Rc = np.clip(R, *COMP_CLIP)
        w = np.array([_weight_of(wraw, s) for s in rsyms])
        present = np.isfinite(Rc)
        with np.errstate(divide="ignore", invalid="ignore"):
            comp = np.where(present, Rc, 0.0) @ w / (present @ w)
        comp[~np.isfinite(comp)] = 0.0
        L = np.cumprod(1.0 + comp)
        g = region_grp(region)
        for j, s in enumerate(rsyms):
            p = np.nonzero(np.isfinite(C[:, j]) & (C[:, j] > 0))[0]
            n = len(p)
            if n < 2 * BASE_STEP + 2:
                continue
            c, lv, dts = C[p, j], L[p], cal[p]
            e = np.arange(n - 1 - BASE_STEP, BASE_STEP - 1, -BASE_STEP)
            if len(e) == 0:
                continue
            x = (c[e] / c[e - BASE_STEP] - 1.0) - (lv[e] / lv[e - BASE_STEP] - 1.0)
            f1 = (c[e + BASE_STEP] / c[e] - 1.0) - (lv[e + BASE_STEP] / lv[e] - 1.0)
            e3 = np.minimum(e + 63, n - 1)
            f3 = np.where(e + 63 <= n - 1, (c[e3] / c[e] - 1.0) - (lv[e3] / lv[e] - 1.0), np.nan)
            ev, cov = _event_dates(s, uni, ledger, fin)
            if ev is None:
                earn = np.full(len(e), -1, np.int8)
            else:
                d0, d1 = dts[e - BASE_STEP], dts[e]
                k0 = np.searchsorted(ev, d0, side="right")
                k1 = np.searchsorted(ev, d1, side="right")
                earn = (k1 > k0).astype(np.int8)
                earn[(d0 < cov[0]) | (d1 > cov[1])] = -1
            ok = np.isfinite(x) & np.isfinite(f1) & (np.abs(x) < 3) & (np.abs(f1) < 3) & \
                ~(np.abs(np.nan_to_num(f3)) > 5)
            if not ok.any():
                continue
            fd = dts[0]
            first_date = fd if first_date is None or fd < first_date else first_date
            bk = np.array([bucket_of(v * 100) for v in x[ok]], np.int8)
            grp_l.append(np.full(ok.sum(), {"US": 0, "Asia": 1, "Europe+other": 2}[g], np.int8))
            bkt_l.append(bk)
            earn_l.append(earn[ok])
            f1_l.append(f1[ok])
            f3_l.append(f3[ok])
        log(f"base: {region:<12} {len(rsyms)} names")
    del bars
    G, B, E = np.concatenate(grp_l), np.concatenate(bkt_l), np.concatenate(earn_l)
    F1, F3 = np.concatenate(f1_l), np.concatenate(f3_l)
    rows = []
    for gi, gname in enumerate(("US", "Asia", "Europe+other")):
        for b in range(7):
            for ek, emask in (("y", E == 1), ("n", E == 0), ("any", np.ones(len(E), bool))):
                m = (G == gi) & (B == b) & emask
                r = {"grp": gname, "bucket": b, "earn": ek}
                for lab, F in (("f1", F1), ("f3", F3)):
                    v = F[m]
                    v = v[np.isfinite(v)] * 100.0
                    r[f"{lab}_n"] = int(len(v))
                    if len(v):
                        r[f"{lab}_med"] = float(np.median(v))
                        r[f"{lab}_p25"] = float(np.percentile(v, 25))
                        r[f"{lab}_p75"] = float(np.percentile(v, 75))
                        r[f"{lab}_hit"] = float(np.mean(v > 0) * 100)
                    else:
                        r.update({f"{lab}_med": np.nan, f"{lab}_p25": np.nan, f"{lab}_p75": np.nan,
                                  f"{lab}_hit": np.nan})
                rows.append(r)
    df = pd.DataFrame(rows)
    df["built"] = str(as_of)
    df["first"] = str(first_date) if first_date is not None else None
    df["samples"] = int(len(F1))
    tmp = BASE_PARQUET.with_name(BASE_PARQUET.name + ".tmp")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, BASE_PARQUET)
    log(f"base: {len(F1):,} samples -> {BASE_PARQUET.name}")
    return df


def load_base(uni, wraw, ledger, fin, as_of, rebuild=False):
    if not rebuild and BASE_PARQUET.exists():
        age = (time.time() - BASE_PARQUET.stat().st_mtime) / 86400
        if age <= BASE_MAX_AGE_DAYS:
            return pd.read_parquet(BASE_PARQUET)
    return build_base(uni, wraw, ledger, fin, as_of)


def base_block(base, region, x_pct, earn_in):
    if base is None or x_pct is None or region is None:
        return None
    b = bucket_of(x_pct)
    g = region_grp(region)
    sub = base[(base["grp"] == g) & (base["bucket"] == b)]
    if sub.empty:
        return None
    ek = None if earn_in is None else ("y" if earn_in else "n")
    row = None
    if ek is not None:
        r = sub[sub["earn"] == ek]
        if not r.empty and int(r.iloc[0]["f1_n"]) >= BASE_MIN_N:
            row = r.iloc[0]
    if row is None:
        r = sub[sub["earn"] == "any"]
        if r.empty:
            return None
        row = r.iloc[0]
        ek = "any"
    elabel = {"y": "earnings in window", "n": "no earnings in window", "any": "with or without earnings"}[ek]
    first = str(row.get("first") or "")[:4]
    label = f"{g} · 1M excess {BUCKET_LABELS[b]} · {elabel} · since {first} · survivor-biased sample"

    def blk(lab):
        n = int(row[f"{lab}_n"])
        return {"n": n, "med": rnd(row[f"{lab}_med"], 2), "p25": rnd(row[f"{lab}_p25"], 2),
                "p75": rnd(row[f"{lab}_p75"], 2), "hit": rnd(row[f"{lab}_hit"], 1)} if n else None
    return {"label": label, "n": int(row["f1_n"]), "bucket": b, "f1m": blk("f1"), "f3m": blk("f3")}


# ------------------------------------------------------------------------------------------------ region frames

def _matrix(bars, syms, cols):
    sls = [bars.get(s) for s in syms]
    alld = np.concatenate([bars.date[sl] for sl in sls if sl is not None])
    cal = np.unique(alld)
    M = {c: np.full((len(cal), len(syms)), np.nan) for c in cols}
    for j, sl in enumerate(sls):
        if sl is None:
            continue
        di = np.searchsorted(cal, bars.date[sl])
        for c in cols:
            M[c][di, j] = bars.cols[c][sl]
    return cal, M


def _dense_dates(C):
    cnt = np.isfinite(C).sum(1)
    if len(cnt) == 0:
        return np.ones(0, bool)
    med = np.median(cnt[cnt > 0]) if (cnt > 0).any() else 0
    return cnt >= SPARSE_FRAC * med


def _event_dates(sym, uni, ledger, fin):
    """(sorted event dates, (coverage start, coverage end)) or (None, None). US SEC ledger first; else fin
    quarter ends + 45 days (basis 'est')."""
    led = ledger.get(sym)
    if led is not None and len(led["ev"]):
        ev = led["ev"]
        return ev, (ev[0] - 100, np.datetime64("2100-01-01"))
    f = fin.get(sym)
    if f:
        ends = [e for e in f["ends"] if e is not None]
        if ends:
            ev = np.sort(np.array([e + REPORT_LAG for e in ends], dtype="datetime64[D]"))
            return ev, (ev[0] - 100, ev[-1] + 120)
    return None, None


def region_frames(bars, rsyms, uni, wraw):
    cal, M = _matrix(bars, rsyms, ["open", "high", "low", "close", "volume"])
    keep = _dense_dates(M["close"])
    cal = cal[keep]
    M = {k: v[keep] for k, v in M.items()}
    C = M["close"]
    R = np.full_like(C, np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        R[1:] = C[1:] / C[:-1] - 1.0
    R[~np.isfinite(R)] = np.nan
    Rc = np.clip(R, *COMP_CLIP)
    w = np.array([_weight_of(wraw, s) for s in rsyms], float)
    Em = loo_cw(Rc, w)
    Es = Em.copy()
    Ei = None
    has_sec = np.zeros(len(rsyms), bool)
    has_ind = np.zeros(len(rsyms), bool)
    secs = {}
    inds = {}
    for j, s in enumerate(rsyms):
        u = uni[s]
        if u.get("sector"):
            secs.setdefault(u["sector"], []).append(j)
        if u.get("sector") and u.get("industry"):
            inds.setdefault((u["sector"], u["industry"]), []).append(j)
    for sec, js in secs.items():
        if len(js) >= MIN_SECTOR_N:
            js = np.array(js)
            Es[:, js] = loo_cw(Rc[:, js], w[js])
            has_sec[js] = True
    Ei = Es.copy()
    for (sec, ind), js in inds.items():
        if len(js) >= MIN_IND_OTHERS + 1:
            js = np.array(js)
            js = js[has_sec[js]]
            if len(js) < MIN_IND_OTHERS + 1:
                continue
            ew = loo_ew(Rc[:, js])
            fill = np.isnan(ew)
            ew[fill] = Es[:, js][fill]
            Ei[:, js] = ew
            has_ind[js] = True
    Lm, Ls, Li = levels(Em), levels(Es), levels(Ei)
    del Em, Es, Ei, R, Rc
    return {"cal": cal, "M": M, "Lm": Lm, "Ls": Ls, "Li": Li, "has_sec": has_sec, "has_ind": has_ind}


# ------------------------------------------------------------------------------------------------- per-name rec

def big_days(c, o, v, dts, rm, sigma, ev_pos, unknown_false=False):
    n = len(c)
    k0 = max(1, n - DAYS_LOOKBACK)
    ks = np.arange(k0, n)
    if len(ks) == 0:
        return []
    r = c[ks] / c[ks - 1] - 1.0
    z = r / sigma if sigma else np.full(len(ks), np.nan)
    key = np.abs(z) if sigma else np.abs(r)
    key = np.nan_to_num(key, nan=-1)
    top = np.argsort(-key, kind="stable")[:DAYS_TOP]
    if sigma:   # "big" days: >= DAYS_MIN_Z sigma, but always the top DAYS_MIN_N so a calm name still shows some
        top = [t for i, t in enumerate(top) if i < DAYS_MIN_N or key[t] >= DAYS_MIN_Z]
    out = []
    for t in top:
        k = int(ks[t])
        prior = v[max(0, k - RV_N):k]
        prior = prior[np.isfinite(prior) & (prior > 0)]
        rv = v[k] / prior.mean() if len(prior) >= 10 and np.isfinite(v[k]) else None
        gap = (o[k] / c[k - 1] - 1.0) * 100 if np.isfinite(o[k]) and o[k] > 0 else None
        earn = None
        if ev_pos is not None:
            hit = any(abs(k - e) <= 1 for e in ev_pos)
            # ledger names: a sure True/False; estimated dates: True when a volume-confirmed date is near, else
            # unknown (null) — never a confident False
            earn = True if hit else (None if unknown_false else False)
        out.append({"d": iso(dts[k]), "r": rnd(r[t] * 100, 2), "z": rnd(z[t], 2) if sigma else None,
                    "ex": rnd((r[t] - rm[k - 1]) * 100, 2) if np.isfinite(rm[k - 1]) else None,
                    "rv": rnd(rv, 2), "gap": rnd(gap, 2), "earn": earn})
    return out


def refine_est(ev, dts, v):
    """Snap estimated report dates (quarter end + 45 days) to the session with the largest volume spike
    (volume / prior-50 average >= EST_SPIKE) between quarter end + 15 and + 75 days, when one exists in our
    bars. -> (dates, confirmed flags)."""
    out, conf = [], []
    for e in ev:
        qe = e - REPORT_LAG
        lo_k = int(np.searchsorted(dts, qe + 15, side="left"))
        hi_k = int(np.searchsorted(dts, qe + 75, side="right"))
        best, best_rv = None, 0.0
        for k in range(max(lo_k, 10), min(hi_k, len(dts))):
            prior = v[max(0, k - RV_N):k]
            prior = prior[np.isfinite(prior) & (prior > 0)]
            if len(prior) < 10 or not np.isfinite(v[k]):
                continue
            rv = v[k] / prior.mean()
            if rv > best_rv:
                best, best_rv = k, rv
        if best is not None and best_rv >= EST_SPIKE:
            out.append(dts[best])
            conf.append(True)
        else:
            out.append(e)
            conf.append(False)
    order = np.argsort(np.array(out, dtype="datetime64[D]"), kind="stable")
    return np.array(out, dtype="datetime64[D]")[order], np.array(conf, bool)[order]


def rsi14(c):
    if len(c) < 30:
        return None
    d = np.diff(c[-300:])
    up, dn = np.where(d > 0, d, 0.0), np.where(d < 0, -d, 0.0)
    a_up, a_dn = up[:14].mean(), dn[:14].mean()
    for i in range(14, len(d)):
        a_up = (a_up * 13 + up[i]) / 14
        a_dn = (a_dn * 13 + dn[i]) / 14
    if a_dn == 0:
        return 100.0 if a_up > 0 else 50.0
    return 100 - 100 / (1 + a_up / a_dn)


def weekly(c, dts):
    c, dts = c[-252:], dts[-252:]
    wid = (dts.astype("int64") + 3) // 7
    last = np.ones(len(wid), bool)
    last[:-1] = wid[1:] != wid[:-1]
    return {"dates": [iso(x) for x in dts[last]], "px": [sig4(x) for x in c[last]]}


def snap_at(series, D, basis_lag=1):
    """valuation_history snapshot nearest D (snapshot date - basis_lag = its price basis), within SNAP_TOL."""
    if series is None or D is None:
        return None, None
    dates, vals = series
    if not len(dates):
        return None, None
    basis = dates - basis_lag
    k = int(np.argmin(np.abs((basis - D).astype(int))))
    if abs(int((basis[k] - D).astype(int))) > SNAP_TOL:
        return None, None
    return k, basis[k]


def val_block(F, V, vh, fin, kd, fx, px_of, d_now, d_m1, d_m3, fund_d, fwd_snaps, months):
    """Valuation now / 1m / 3m (see module docstring). px_of(D) -> close on or before D (own calendar)."""
    pts = {"now": d_now, "m1": d_m1, "m3": d_m3}
    px_f = px_of(fund_d) if fund_d is not None else None
    if px_f is None:
        px_f = px_of(d_now)
    F = F or {}
    pe_f, fpe_f, ps_f = fin_(F.get("pe")), fin_(F.get("fwd_pe")), fin_(F.get("ps"))
    evs_f, fcy_f = fin_(F.get("ev_s")), fin_(F.get("fcf_yield"))
    nd_ratio = (evs_f / ps_f - 1.0) if (evs_f and ps_f and ps_f > 0 and evs_f > 0) else None
    mc_f = fin_(F.get("mcap"))                       # US dollars at the fundamentals close (fund_d)
    i_f = pit_i(kd, fund_d) if fin else None

    def q(key, i):
        return ttm(fin[key], i) if fin and i is not None else None

    E_f, Rv_f, Eb_f, Fc_f = q("eps", i_f), q("rev", i_f), q("ebitda", i_f), q("fcf", i_f)
    debt_f = fin_(fin["debt"][i_f]) if fin and i_f is not None and i_f < len(fin["debt"]) else None
    fxk = fx_factor(fin.get("cur"), fin.get("lc"), fx) if fin else None

    def at(D, px_D):
        if px_D is None or px_f is None:
            return {}
        m = px_D / px_f
        i = pit_i(kd, D) if fin else None
        E, Rv, Eb, Fc = q("eps", i), q("rev", i), q("ebitda", i), q("fcf", i)
        debt = fin_(fin["debt"][i]) if fin and i is not None and i < len(fin["debt"]) else None
        o = {}
        if E is not None and E > 0:
            if pe_f and pe_f > 0 and E_f and E_f > 0:
                o["pe"] = pe_f * m * E_f / E
            elif fxk:
                o["pe"] = px_D / (E * fxk)
        if ps_f and ps_f > 0:
            if Rv and Rv > 0 and Rv_f and Rv_f > 0:
                o["ps"] = ps_f * m * Rv_f / Rv
            elif D == fund_d or i == i_f:
                o["ps"] = ps_f * m
        if nd_ratio is not None and ps_f:
            dd = 0.0
            if debt is not None and debt_f is not None and Rv_f and Rv_f > 0:
                dd = (debt - debt_f) / (ps_f * Rv_f)
            ev_rel = m + nd_ratio + dd
            if ev_rel > 0:
                if Rv and Rv > 0 and Rv_f and Rv_f > 0:
                    o["ev_s"] = ev_rel * ps_f * Rv_f / Rv
                elif i == i_f:
                    o["ev_s"] = ev_rel * ps_f
        if fcy_f is not None:
            if Fc is not None and Fc_f not in (None, 0.0):
                o["fcf_y"] = fcy_f / m * Fc / Fc_f
            elif i == i_f:
                o["fcf_y"] = fcy_f / m
        if mc_f and mc_f > 0:
            o["mc"] = mc_f * m                       # today's share count x the close at D (today's FX)
        o["_m"], o["_i"], o["_Eb"] = m, i, Eb
        return o

    out = {}
    for k, D in pts.items():
        out[k] = at(D, px_of(D) if D is not None else None)
    # EV/EBITDA + implied growth from valuation_history snapshots (EV re-priced to the date)
    ev_now_val = fin_((V or {}).get("ev_ebitda_now"))
    for k, D in pts.items():
        o = out[k]
        if not o:
            continue
        kk, basis = snap_at(vh, D)
        if kk is not None:
            vals = vh[1]
            eb = fin_(vals["ev_ebitda_now"][kk])
            px_b = px_of(basis)
            if eb is not None and eb > 0 and px_b:
                mb = px_b / px_f
                fac = (o["_m"] + nd_ratio) / (mb + nd_ratio) if nd_ratio is not None and (mb + nd_ratio) > 0 \
                    else o["_m"] / mb
                o["ev_ebitda"] = eb * fac
            rg = fin_(vals["req_g0"][kk])
            if rg is not None:
                o["req_g"] = rg
        if "ev_ebitda" not in o and k == "now" and ev_now_val and ev_now_val > 0:
            fac = (o["_m"] + nd_ratio) / (1 + nd_ratio) if nd_ratio is not None and (1 + nd_ratio) > 0 else o["_m"]
            o["ev_ebitda"] = ev_now_val * fac
    # ratio fallback for EV/EBITDA at m1/m3 from shard EBITDA
    now = out.get("now") or {}
    for k in ("m1", "m3"):
        o = out[k]
        if o and "ev_ebitda" not in o and now.get("ev_ebitda") and now.get("_Eb") and o.get("_Eb") \
                and now["_Eb"] > 0 and o["_Eb"] > 0 and nd_ratio is not None:
            ev_ratio = (o["_m"] + nd_ratio) / (now["_m"] + nd_ratio) if (now["_m"] + nd_ratio) > 0 else None
            if ev_ratio and ev_ratio > 0:
                o["ev_ebitda"] = now["ev_ebitda"] * ev_ratio * now["_Eb"] / o["_Eb"]
    # forward P/E: today's forward EPS, or a point-in-time snapshot when one exists
    basis = "today's forward EPS"
    fwd_eps_today = (px_f / fpe_f) if (fpe_f and fpe_f > 0 and px_f) else None
    for k, D in pts.items():
        o = out[k]
        if not o:
            continue
        snap = None
        if k != "now" and fwd_snaps is not None and D is not None:
            sd, se = fwd_snaps
            if len(sd):
                j = int(np.argmin(np.abs((sd - D).astype(int))))
                if abs(int((sd[j] - D).astype(int))) <= SNAP_TOL and se[j] and se[j] > 0:
                    snap = se[j]
        pxD = px_of(D)
        if snap is not None and pxD:
            o["fpe"] = pxD / snap
            basis = "point-in-time"
        elif fwd_eps_today and pxD:
            o["fpe"] = pxD / fwd_eps_today
    keys = ("mc", "pe", "fpe", "ps", "ev_s", "ev_ebitda", "fcf_y", "req_g")
    res = {}
    for k in ("now", "m1", "m3"):
        res[k] = {kk: (sig4(out[k].get(kk)) if kk == "mc" else rnd(out[k].get(kk), 2)) for kk in keys} \
            if out[k] else {kk: None for kk in keys}
    chg = {}
    for kk in keys:
        a, b = res["now"].get(kk), res["m1"].get(kk)
        if kk in ("fcf_y", "req_g"):
            chg[kk] = rnd(a - b, 2) if a is not None and b is not None else None
        else:
            chg[kk] = rnd((a / b - 1) * 100, 1) if a and b and a > 0 and b > 0 else None
    res["chg"] = chg
    # 3y month-end history of pe and ev_s
    hist = {"pe": None, "ev_s": None}
    if months is not None and fin and px_f:
        mdates, mpx = months
        vals = {"pe": [], "ev_s": []}
        for D, pxD in zip(mdates, mpx):
            o = at(D, pxD)
            for kk in vals:
                if o.get(kk) is not None and o[kk] > 0:
                    vals[kk].append(o[kk])
        for kk, arr in vals.items():
            nowv = res["now"].get(kk)
            if len(arr) >= HIST_MIN and nowv is not None:
                a = np.array(arr)
                hist[kk] = {"p": rnd(np.mean(a < nowv) * 100, 0), "lo": rnd(a.min(), 2),
                            "med": rnd(np.median(a), 2), "hi": rnd(a.max(), 2), "n": len(a)}
    res["hist"] = hist
    res["basis"] = {"fpe": basis}
    return res


def month_ends(dts, c, as_of):
    """Last session of each COMPLETED month over the last HIST_MONTHS months."""
    if not len(dts):
        return None
    mid = dts.astype("datetime64[M]")
    last = np.ones(len(mid), bool)
    last[:-1] = mid[1:] != mid[:-1]
    cur_m = as_of.astype("datetime64[M]")
    sel = last & (mid < cur_m) & (mid >= cur_m - HIST_MONTHS)
    return dts[sel], c[sel]


def auto_line(rec):
    r = (rec.get("ret") or {}).get("1m")
    if r is None:
        r = (rec.get("ret") or {}).get("1w")
        if r is None:
            return "Not enough price history for a read yet."
        return f"{'Fell' if r < 0 else 'Rose'} {abs(r):.0f}% in a week (too little history for a 1-month read)."
    a = (rec.get("attr") or {}).get("1m")
    z = (rec.get("z") or {}).get("1m")
    pct = (rec.get("pct") or {}).get("1m")
    since = rec.get("_since")
    if abs(r) < 3:
        head = f"Little changed over the month ({r:+.1f}%)"
    else:
        head = f"{'Fell' if r < 0 else 'Rose'} {abs(r):.0f}% in a month"
    share_txt = None
    if a and abs(r) >= 3:
        tot = a["tot"]
        tape = a["mkt"] + a["sec"] + a["ind"]
        if tot == 0 or tot * tape <= 0 or abs(tape) < 0.15 * abs(tot):
            share_txt = "almost all of it its own"
            if tot * tape < 0 and abs(tape) >= 2:
                share_txt = f"against its market and group ({tape:+.1f}%), all of it its own"
        else:
            sh = tape / tot
            if sh > 1.15:
                share_txt = (f"less than its market and group would imply ({tape:+.1f}%), so "
                             + ("it held up better on its own" if r < 0 else "it lagged on its own"))
            elif sh >= 0.85:
                share_txt = "in line with its market and group, little of it its own"
            else:
                fr = min(((0.25, "1/4"), (1 / 3, "1/3"), (0.5, "half"), (2 / 3, "2/3"), (0.75, "3/4")),
                         key=lambda t: abs(t[0] - sh))[1]
                share_txt = f"about {fr} of it the market and its group, the rest its own"
    size_txt = None
    if z is not None:
        if abs(z) >= 1:
            size_txt = f"a {abs(z):.1f}σ move"
            if pct is not None:
                size_txt += f", larger than {pct:.0f}% of its 1-month moves" + (f" since {since}" if since else "")
        else:
            size_txt = "a normal-sized move for this stock"
    parts = head + (f" — {share_txt}" if share_txt else "")
    if size_txt:
        parts += f"; {size_txt}"
    parts += "."
    parts = re.sub(r"(?<![\w.])-(?=\d)", "\u2212", parts)     # typographic minus in the plain-English line
    if ((rec.get("earn") or {}).get("in") or {}).get("1m"):
        parts += " Earnings fell inside the window."
    return parts


def build_rec(sym, j, fr, ctx):
    uni, rot, fund = ctx["uni"], ctx["rot"], ctx["fund"]
    u = uni[sym]
    cal, M = fr["cal"], fr["M"]
    col = M["close"][:, j]
    p = np.nonzero(np.isfinite(col) & (col > 0))[0]
    if len(p) < 2:
        return None
    c = col[p]
    o, h, lo, v = M["open"][p, j], M["high"][p, j], M["low"][p, j], M["volume"][p, j]
    dts = cal[p]
    n = len(c)
    lv_m, lv_s, lv_i = fr["Lm"][p, j], fr["Ls"][p, j], fr["Li"][p, j]
    has_sec, has_ind = bool(fr["has_sec"][j]), bool(fr["has_ind"][j])
    rs = c[1:] / c[:-1] - 1.0
    rm = lv_m[1:] / lv_m[:-1] - 1.0
    rot_r = rot.get(sym) or {}
    fin = ctx["fin"].get(sym)
    led = ctx["ledger"].get(sym)
    region = u["region"]
    rec = {"sym": sym, "name": rot_r.get("name") or u["name"], "mkt": region, "sec": u.get("sector"),
           "ind": u.get("industry"), "ccy": ccy_of(sym, fin), "px": sig4(c[-1]), "d": iso(dts[-1])}
    ret = {k: rnd(ret_pct(c[-1], c[-1 - w]), 2) if n > w else None for k, w in WINS.items()}
    yr = dts[-1].astype("datetime64[Y]")
    prev = c[dts.astype("datetime64[Y]") < yr]
    ret["ytd"] = rnd(ret_pct(c[-1], prev[-1]), 2) if len(prev) else None
    rec["ret"] = ret
    z = {}
    for k in Z_WINS:
        w = WINS[k]
        s = sigma_before(rs, w)
        z[k] = rnd((ret[k] / 100) / (s * math.sqrt(w)), 2) if s and ret.get(k) is not None else None
    rec["z"] = z
    c5d = ctx["long"].get(sym)
    pct = {}
    since = None
    if c5d is not None:
        c5 = ctx["long"].cols["close"][c5d]
        d5 = ctx["long"].date[c5d]
        for k in PCT_WINS:
            r_ = ret.get(k)
            pct[k] = rnd(pct_rank(c5, WINS[k], r_ / 100 if r_ is not None else None), 0)
        if len(c5) >= PCT_MIN:
            since = str(d5[max(0, len(d5) - PCT_SESSIONS - WINS["1m"])])[:4]
    else:
        pct = {k: None for k in PCT_WINS}
    rec["pct"] = pct
    rec["_since"] = since
    sd = np.std(rs[-252:][np.isfinite(rs[-252:])], ddof=1) if n > 20 else None
    rec["vol"] = {"d": rnd(sd * 100, 2) if sd else None, "ann": rnd(sd * 100 * math.sqrt(252), 1) if sd else None}
    names = (f"{region} market", f"{region} {u.get('sector')}" if u.get("sector") else None,
             f"{region} {u.get('industry')}" if u.get("industry") else None)
    at = attribute(c, lv_m, lv_s, lv_i, has_sec, has_ind, tuple(WINS[k] for k in ATTR_WINS))
    attr = {}
    if at is not None:
        betas, wo = at
        for k in ATTR_WINS:
            w = WINS[k]
            attr[k] = attr_record(wo[w], betas, names) if w in wo else None
    else:
        attr = {k: None for k in ATTR_WINS}
    rec["attr"] = attr
    # earnings
    ev, cov = _event_dates(sym, uni, ctx["ledger"], ctx["fin"])
    lb = "ledger" if (led is not None and len(led["ev"])) else ("est" if ev is not None else None)
    last = None
    last_rx = None
    ev_pos = None
    as_of = dts[-1]
    conf = None
    if lb == "est":
        ev, conf = refine_est(ev, dts, v)
    if ev is not None:
        sel = ev >= dts[0]
        if lb == "est":
            sel &= conf          # only volume-confirmed estimated dates mark big-move days
        ev_pos = [int(np.searchsorted(dts, e, side="left")) for e in ev[sel]]
        ev_pos = [x for x in ev_pos if x < n]
        past = ev[ev <= as_of]
        if len(past):
            last = past[-1]
            confirmed = lb == "ledger" or bool(conf[ev <= as_of][-1])
            if confirmed:
                k = int(np.searchsorted(dts, last, side="left"))
                if 1 <= k < n:
                    last_rx = rnd((c[k] / c[k - 1] - 1) * 100, 2)
            if lb == "ledger":
                rep = led["rep"]
                rp = rep[rep <= as_of]
                last = rp.max() if len(rp) else last
    nxt = None
    if led is not None and led.get("next") is not None and led["next"] > as_of:
        nxt = led["next"]
    elif d64(u.get("earn")) is not None and d64(u.get("earn")) > as_of:
        nxt = d64(u.get("earn"))
    ein = {}
    for k in ATTR_WINS:
        w = WINS[k]
        if ev is None or n <= w:
            ein[k] = None
        else:
            d0 = dts[-1 - w]
            ein[k] = bool(((ev > d0) & (ev <= as_of)).any())
    rec["earn"] = {"last": iso(last), "next": iso(nxt), "last_rx": last_rx, "in": ein, "lb": lb}
    # big-move days
    sig3 = sigma_before(rs, 63)
    if sig3 is None and len(rs) > 25:
        sig3 = float(np.nanstd(rs, ddof=1)) or None
    rec["days"] = big_days(c, o, v, dts, rm, sig3, ev_pos, unknown_false=(lb == "est"))
    # chart
    m = min(CHART_N, n)
    base_px = c[-m]
    rec["chart"] = {"dates": [iso(x) for x in dts[-m:]], "px": [sig4(x) for x in c[-m:]],
                    "mkt": [sig4(base_px * x / lv_m[-m]) for x in lv_m[-m:]],
                    "sec": [sig4(base_px * x / lv_s[-m]) for x in lv_s[-m:]] if has_sec else None,
                    "ind": [sig4(base_px * x / lv_i[-m]) for x in lv_i[-m:]] if has_ind else None,
                    "wk": weekly(c, dts)}
    # valuation

    def px_of(D):
        if D is None:
            return None
        k = int(np.searchsorted(dts, D, side="right")) - 1
        return float(c[k]) if k >= 0 else None
    d_m1 = dts[-1 - 21] if n > 21 else None
    d_m3 = dts[-1 - 63] if n > 63 else None
    kd = known_dates(fin, led) if fin else []
    months = None
    if c5d is not None:
        months = month_ends(ctx["long"].date[c5d], ctx["long"].cols["close"][c5d], as_of)
    rec["val"] = val_block(fund.get(sym), ctx["valu"].get(sym), ctx["vh"].get(sym), fin, kd, ctx["fx"], px_of,
                           as_of, d_m1, d_m3, ctx["fund_d"], ctx["fwd"].get(sym), months)
    rec["val"]["peer"] = None
    # positioning
    si_row = ctx["si"].get(sym)
    si = fin_(rot_r.get("si_pct"))
    si_prev = si_chg = None
    if si_row is not None and si is not None and si_row[0] and si_row[1]:
        si_prev = si * si_row[1] / si_row[0]
        si_chg = (si_row[0] / si_row[1] - 1) * 100
    sma = lambda k: float(np.mean(c[-k:])) if n >= k else None       # noqa: E731
    s50, s200 = sma(50), sma(200)
    hi52 = np.nanmax(h[-252:]) if n >= 20 else None
    lo52 = np.nanmin(lo[-252:]) if n >= 20 else None
    young = n < 252
    ivs = ctx["iv"].get(sym)
    iv_now = iv_1m = None
    if ivs is not None:
        idates, ivals = ivs[0], ivs[1]["iv"]
        k = int(np.searchsorted(idates, as_of, side="right")) - 1
        if k >= 0 and (as_of - idates[k]).astype(int) <= SNAP_TOL and np.isfinite(ivals[k]):
            iv_now = ivals[k]
        if d_m1 is not None:
            k = int(np.searchsorted(idates, d_m1, side="right")) - 1
            if k >= 0 and (d_m1 - idates[k]).astype(int) <= SNAP_TOL and np.isfinite(ivals[k]):
                iv_1m = ivals[k]
    opt = ctx["opt"].get(sym) or {}
    oi = ctx["oi"].get(sym) or {}
    rec["pos"] = {"si": rnd(si, 2), "si_prev": rnd(si_prev, 2), "si_chg": rnd(si_chg, 1),
                  "dtc": rnd(rot_r.get("si_dtc"), 1), "rsi14": rnd(rsi14(c), 1),
                  "vs50": rnd(ret_pct(c[-1], s50), 2) if s50 else None,
                  "vs200": rnd(ret_pct(c[-1], s200), 2) if s200 else None,
                  "dd52": rnd((c[-1] / hi52 - 1) * 100, 2) if hi52 and hi52 > 0 and not young else None,
                  "rng52": rnd((c[-1] - lo52) / (hi52 - lo52), 2) if hi52 and lo52 is not None and hi52 > lo52
                  and not young else None,
                  "iv": rnd(iv_now, 1), "iv_1m": rnd(iv_1m, 1), "iv_rank": rnd(opt.get("iv_rank"), 1),
                  "skew": rnd(opt.get("skew_25d"), 2), "pc": rnd(opt.get("pc_ratio") if opt.get("pc_ratio") is not None else oi.get("pc_ratio"), 2),
                  "beta": rnd(rot_r.get("beta_1y"), 2)}
    a1 = attr.get("1m")
    x_ex = (a1["tot"] - a1["bm_r"]) if a1 and a1.get("bm_r") is not None else \
        (ret["1m"] - (lv_m[-1] / lv_m[-22] - 1) * 100 if n > 21 and ret.get("1m") is not None else None)
    rec["base"] = base_block(ctx["base"], region, x_ex, ein.get("1m"))
    rec["_val20"] = fin_(rot_r.get("avg_val20"))
    rec["_mcap"] = fin_((fund.get(sym) or {}).get("mcap")) or fin_(rot_r.get("mcap"))
    return rec


def peers_pass(recs, uni, dups, fund=None):
    """Peers, peer medians, industry rank, peer valuation medians — per market x industry."""
    groups = {}
    for s, r in recs.items():
        key = (r["mkt"], r["ind"])
        if r["ind"]:
            groups.setdefault(key, []).append(s)
    for key, members in groups.items():
        ranked = sorted([s for s in members if recs[s]["ret"].get("1m") is not None],
                        key=lambda s: -recs[s]["ret"]["1m"])
        pos = {s: i + 1 for i, s in enumerate(ranked)}
        by_cap = sorted([s for s in members if s not in dups], key=lambda s: -(recs[s].get("_mcap") or 0))
        for s in members:
            r = recs[s]
            twin = ((fund or {}).get(s) or {}).get("dup_of")
            peers = [x for x in by_cap if x != s and x != twin][:PEERS_N]
            r["peers"] = [[x, recs[x]["name"], recs[x]["ret"].get("1w"), recs[x]["ret"].get("1m"),
                           recs[x]["ret"].get("3m")] for x in peers]
            med = {}
            for k in ("1w", "1m", "3m"):
                vals = [recs[x]["ret"].get(k) for x in peers if recs[x]["ret"].get(k) is not None]
                med[k] = rnd(np.median(vals), 2) if vals else None
            r["peer_med"] = med
            r["rank"] = [pos[s], len(ranked)] if s in pos and len(ranked) >= 2 else None
            pv = {}
            for k in ("pe", "fpe", "ev_s"):
                vals = [recs[x]["val"]["now"].get(k) for x in peers if recs[x]["val"]["now"].get(k)]
                vals = [v for v in vals if v and v > 0]
                pv[k] = rnd(np.median(vals), 2) if len(vals) >= 3 else None
            r["val"]["peer"] = pv
    for s, r in recs.items():
        r.setdefault("peers", [])
        r.setdefault("peer_med", {"1w": None, "1m": None, "3m": None})
        r.setdefault("rank", None)
        if r["val"].get("peer") is None:
            r["val"]["peer"] = {"pe": None, "fpe": None, "ev_s": None}


# ------------------------------------------------------------------------------------------------------- outputs

PUBLIC_DROP = ("_since", "_val20", "_mcap")


def public_rec(r):
    return {k: v for k, v in r.items() if k not in PUBLIC_DROP}


def fill_rx(dossier, bars):
    sl = bars.get(dossier["sym"])
    if sl is None:
        return
    dts, c = bars.date[sl], bars.cols["close"][sl]
    for t in dossier.get("timeline") or []:
        if isinstance(t, dict) and t.get("rx") is None:
            D = d64(t.get("d"))
            if D is None:
                continue
            k = int(np.searchsorted(dts, D, side="left"))
            if 1 <= k < len(c):
                t["rx"] = rnd((c[k] / c[k - 1] - 1) * 100, 2)


def spy_returns():
    try:
        b = pd.read_parquet(config.BENCHMARKS_PARQUET)
    except Exception:                                            # noqa: BLE001
        return None, None
    s = b[b["symbol"] == "SPY"].sort_values("date").drop_duplicates("date", keep="last")
    c = s["close"].to_numpy(float)
    dts = s["date"].values.astype("datetime64[D]")
    out = {k: rnd(ret_pct(c[-1], c[-1 - WINS[k]]), 2) if len(c) > WINS[k] else None
           for k in ("1d", "1w", "1m", "3m")}
    return out, (dts, c)


BOARD_COLS = ["sym", "name", "mkt", "sec", "ind", "mcap_usd", "r1d", "r1w", "r1m", "r3m", "z1m", "mkt1m", "sec1m",
              "ind1m", "own1m", "own1w", "lead1m", "fpe_chg", "req_g_chg", "dd52", "res", "stance",
              # superset (2026-11-19): lets the Movers window chips show the split for 1W and 3M too
              "z1w", "z3m", "mkt1w", "sec1w", "ind1w", "lead1w", "mkt3m", "sec3m", "ind3m", "own3m", "lead3m",
              "val"]


def board_row(r, stance):
    a = r.get("attr") or {}

    def g(w, k):
        return (a.get(w) or {}).get(k)
    mc = r.get("_mcap")
    return [r["sym"], r["name"], r["mkt"], r["sec"], r["ind"], rnd(mc / 1e6, 0) * 1e6 if mc else None,
            r["ret"].get("1d"), r["ret"].get("1w"), r["ret"].get("1m"), r["ret"].get("3m"), r["z"].get("1m"),
            g("1m", "mkt"), g("1m", "sec"), g("1m", "ind"), g("1m", "own"), g("1w", "own"), g("1m", "lead"),
            r["val"]["chg"].get("fpe"), r["val"]["chg"].get("req_g"), r["pos"].get("dd52"),
            1 if r.get("res") else 0, stance,
            r["z"].get("1w"), r["z"].get("3m"), g("1w", "mkt"), g("1w", "sec"), g("1w", "ind"), g("1w", "lead"),
            g("3m", "mkt"), g("3m", "sec"), g("3m", "ind"), g("3m", "own"), g("3m", "lead"),
            rnd((r.get("_val20") or 0) / 1e6, 1) if r.get("_val20") else None]


def groups_board(recs):
    g = {}
    for s, r in recs.items():
        if not r["ind"] or (r.get("_val20") or 0) < GROUP_FLOOR or r["ret"].get("1m") is None:
            continue
        g.setdefault((r["mkt"], r["ind"]), []).append(r)
    out = []
    for (mkt, ind), rs in g.items():
        if len(rs) < GROUP_MIN_N:
            continue
        secs = pd.Series([r["sec"] for r in rs]).mode()
        med = {}
        for k in ("1w", "1m", "3m"):
            v = [r["ret"].get(k) for r in rs if r["ret"].get(k) is not None]
            med[k] = rnd(np.median(v), 2) if v else None
        best = max(rs, key=lambda r: r["ret"]["1m"])
        worst = min(rs, key=lambda r: r["ret"]["1m"])
        out.append({"mkt": mkt, "ind": ind, "sec": secs.iloc[0] if len(secs) else None, "n": len(rs),
                    "med1w": med["1w"], "med1m": med["1m"], "med3m": med["3m"],
                    "best": [best["sym"], best["ret"]["1m"]], "worst": [worst["sym"], worst["ret"]["1m"]]})
    out.sort(key=lambda x: (x["med1m"] if x["med1m"] is not None else 0))
    return out


INDEX_METHOD = (
    "Moves quant layer (pipeline/build_moves.py). Returns are simple close-to-close price returns in %, on each "
    "name's own calendar (1w=5, 1m=21, 3m=63 sessions). z = window return / (daily sigma over the 252 sessions "
    "before the window x sqrt(n)). pct = share of the name's own rolling same-length moves over up to 5y that were "
    "smaller (null under 2y). attr = 3-stage split: market (beta_m x R_m) + sector (beta_s x (R_s - R_m)) + "
    "industry (beta_i x (R_i - R_s)) + own (the plug: the four always sum to the total, exactly, on the rounded "
    "numbers). R_m / R_s are leave-one-out cap-weighted composites of the listing market / GICS sector in that "
    "market; R_i is the equal-weight return of the same-market industry excluding the stock (>= 5 others). Betas "
    "come from the 252 sessions before the 3M window, clipped to [-1, 3]. lead = the part holding >= 50% of the "
    "sum of |parts|, else 'mixed:a+b'. Valuation now/1m/3m: TradingView's multiples moved back in time with "
    "point-in-time TTM figures (report date, else quarter end + 45 days) and our closes; fwd P/E uses today's "
    "forward EPS until a point-in-time snapshot exists (val.basis.fpe). chg is % for multiples and percentage "
    "points for fcf_y and req_g. Short interest si is % of shares outstanding (FINRA, US). Base rates: 10y of "
    "non-overlapping 21-session windows, trailing excess vs market bucketed, forward 21/63-session excess; "
    "survivor-biased. board = names at the Markets tab's $50M/day gate plus every researched name (val = 20-day "
    "average $ value in $M); groups = market x industry with >= 5 names above $2M/day. Research view only — not "
    "personal advice; no price targets or fair values.")


def write_outputs(recs, research, backdrop, spy, spy_series, as_of, bars, partial_syms=None):
    SHARD_DIR.mkdir(parents=True, exist_ok=True)
    CO_DIR.mkdir(parents=True, exist_ok=True)
    for f in OUT_DIR.rglob("*.json.tmp*"):     # leftovers of a crashed run must never ship
        f.unlink(missing_ok=True)
    for s, r in recs.items():
        r["res"] = s in research
    by_shard = {}
    targets = recs if partial_syms is None else {s: recs[s] for s in partial_syms if s in recs}
    for s, r in targets.items():
        by_shard.setdefault(shard_of(s), {})[s] = public_rec(r)
    sizes = 0
    for nn in [f"{i:02x}" for i in range(N_SHARDS)]:
        rows = by_shard.get(nn, {})
        path = SHARD_DIR / f"{nn}.json"
        if partial_syms is not None:
            if not rows:
                continue
            old = load_json(path, {}) or {}
            merged = dict(old.get("rows") or {})
            merged.update(rows)
            rows = merged
        txt = dumps({"as_of": str(as_of), "rows": dict(sorted(rows.items()))})
        write_atomic(path, txt)
        sizes += len(txt.encode())
    # research dossiers -> co/<SYM>.json
    written = set()
    for s, d in research.items():
        if partial_syms is not None and s not in partial_syms:
            continue
        doc = json.loads(json.dumps(d))
        fill_rx(doc, bars)
        if s in recs:
            doc["q"] = public_rec(recs[s])
        fn = s.replace("/", "_") + ".json"
        write_atomic(CO_DIR / fn, dumps(doc))
        written.add(fn)
    if partial_syms is None:
        for f in CO_DIR.glob("*.json"):
            if f.name not in written:
                f.unlink()
    if partial_syms is not None:
        return sizes, None
    cov = {}
    for s, d in research.items():
        v = d.get("verdict") or {}
        cov[s] = {"stance": v.get("stance"), "reaction": v.get("reaction"), "thesis": v.get("thesis"),
                  "headline": d.get("headline"), "as_of": d.get("as_of"), "window": d.get("window")}
    board = [board_row(r, (cov.get(s) or {}).get("stance")) for s, r in recs.items()
             if (r.get("_val20") or 0) >= GATE_VAL or s in research]
    board.sort(key=lambda row: -abs(row[BOARD_COLS.index("own1m")] or 0))
    bd = None
    if backdrop is not None:
        bd = json.loads(json.dumps(backdrop))
        if spy_series is not None:
            sd, sc = spy_series
            for t in bd.get("timeline") or []:
                if isinstance(t, dict) and t.get("mkt_rx") is None:
                    D = d64(t.get("d"))
                    if D is None:
                        continue
                    k = int(np.searchsorted(sd, D, side="left"))
                    if 1 <= k < len(sc):
                        t["mkt_rx"] = rnd((sc[k] / sc[k - 1] - 1) * 100, 2)
    idx = {"as_of": str(as_of), "n": len(recs), "gate": GATE_VAL, "method": INDEX_METHOD, "spy": spy,
           "board": {"cols": BOARD_COLS, "rows": board}, "groups": groups_board(recs), "cov": cov,
           "backdrop": bd}
    # research queue (from the last --due run) so the UI can say "queued for research"
    dq = load_json(DUE_JSON, {}) or {}
    idx["due"] = {r["sym"]: {"reason": r.get("reason"), "as_of": dq.get("as_of")}
                  for r in (dq.get("rows") or []) if isinstance(r, dict) and r.get("sym") and r["sym"] not in cov}
    txt = dumps(idx)
    write_atomic(INDEX_JSON, txt)
    return sizes, len(txt.encode())


def append_fwd_history(fund, fund_d, px_at):
    rows = []
    for s, F in fund.items():
        fpe = fin_(F.get("fwd_pe"))
        px = px_at(s, fund_d)
        rows.append({"symbol": s, "date": pd.Timestamp(str(fund_d)), "px": px, "fwd_pe": fpe,
                     "fwd_eps": (px / fpe) if (px and fpe and fpe > 0) else None,
                     "fy1": fin_(F.get("fy1")), "pe": fin_(F.get("pe")), "ps": fin_(F.get("ps")),
                     "ev_s": fin_(F.get("ev_s")), "basis": F.get("fwd_basis")})
    new = pd.DataFrame(rows)
    if FWD_HIST.exists():
        old = pd.read_parquet(FWD_HIST)
        new = pd.concat([old, new], ignore_index=True)
    new = new.drop_duplicates(["symbol", "date"], keep="last").sort_values(["symbol", "date"])
    tmp = FWD_HIST.with_name(FWD_HIST.name + ".tmp")
    new.to_parquet(tmp, index=False)
    os.replace(tmp, FWD_HIST)
    return len(new)


def load_fwd_snaps(today_d):
    """sym -> (dates, fwd_eps) of snapshots strictly before today (today's own snapshot is the 'now')."""
    if not FWD_HIST.exists():
        return {}
    df = pd.read_parquet(FWD_HIST, columns=["symbol", "date", "fwd_eps", "basis"]).dropna(subset=["fwd_eps"])
    df = df[df["date"].values.astype("datetime64[D]") < today_d]
    out = {}
    for s, g in df.groupby("symbol"):
        out[s] = (g["date"].values.astype("datetime64[D]"), g["fwd_eps"].to_numpy(float))
    return out


# ----------------------------------------------------------------------------------------------------------- due

def run_due(max_n=None, max_lanes=None):
    idx = load_json(INDEX_JSON, None)
    if not idx:
        print("no web/data/moves/index.json yet — run the build first")
        return 1
    research, backdrop, _, _ = load_research(None, verbose=False)
    focus = set((load_json(EDD_INDEX, {}) or {}).get("uni") or []) | set(research) | watchlist_syms(idx)
    cand = focus | large_caps(idx)
    rows = []
    as_of = d64(idx.get("as_of"))
    shards = {}
    for s in sorted(cand):
        nn = shard_of(s)
        if nn not in shards:
            shards[nn] = (load_json(SHARD_DIR / f"{nn}.json", {}) or {}).get("rows") or {}
        r = shards[nn].get(s)
        if not r:
            continue
        a1 = (r.get("attr") or {}).get("1m") or {}
        own = a1.get("own")
        z1 = (r.get("z") or {}).get("1m")
        if not ((own is not None and abs(own) >= DUE_OWN) or (z1 is not None and abs(z1) >= DUE_Z)):
            continue
        d = research.get(s)
        reason = None
        if d is None:
            reason = "no dossier"
        else:
            age = int((as_of - d64(d["as_of"])).astype(int)) if as_of is not None and d64(d["as_of"]) else 999
            lab = str((d.get("window") or {}).get("label") or "1M").upper()
            k = {"1W": "1w", "1M": "1m", "3M": "3m", "1D": "1d"}.get(lab, "1m")
            now_mv, then_mv = (r.get("ret") or {}).get(k), fin_((d.get("window") or {}).get("move_pct"))
            if age > DUE_AGE_DAYS:
                reason = f"dossier {age} days old"
            elif now_mv is not None and then_mv is not None and (
                    (now_mv * then_mv > 0 and abs(now_mv) - abs(then_mv) >= 10) or
                    (now_mv * then_mv < 0 and abs(now_mv) >= DUE_OWN)):
                reason = f"move grew ({then_mv:+.1f}% -> {now_mv:+.1f}% {lab})"
        if reason:
            rows.append({"sym": s, "name": r.get("name"), "mkt": r.get("mkt"), "ind": r.get("ind"),
                         "r1m": (r.get("ret") or {}).get("1m"), "own1m": own, "z1m": z1, "reason": reason,
                         "dossier_as_of": (d or {}).get("as_of"), "tier": 0 if s in focus else 1})
    rows.sort(key=lambda x: -max(abs(x["own1m"] or 0), abs(x["r1m"] or 0)))
    if max_n:
        rows = rows[:max_n]
    out = {"as_of": idx.get("as_of"), "rule": f"|own 1m| >= {DUE_OWN} or |z 1m| >= {DUE_Z}; dossier missing, "
           f"> {DUE_AGE_DAYS} days old, or the move grew >= 10pp", "n": len(rows), "rows": rows}
    if max_lanes:
        out.update(plan_lanes(rows, research, backdrop, idx, shards, as_of, max_lanes))
    write_atomic(DUE_JSON, json.dumps(clean(out), indent=1, ensure_ascii=False))
    if max_lanes:
        bd = out.get("backdrop")
        print(f"{len(rows)} due → lanes " + (", ".join(f"{ln['id']} ({' '.join(ln['syms'])})" for ln in out["lanes"])
                                            or "none")
              + f" · backdrop: {bd['id'] + ' (' + str(bd['age']) + ' days old)' if bd else 'fresh'}"
              + f" · waiting: {len(out['waiting'])}" + (f" · in flight elsewhere: {len(out['inflight'])}" if out['inflight'] else ""))
        return 0
    print(f"due: {len(rows)} names -> {DUE_JSON.relative_to(ROOT)}")
    for x in rows[:15]:
        print(f"  {x['sym']:<12} own1m={x['own1m']}  z1m={x['z1m']}  {x['reason']}")
    return 0


def _board_rows(idx):
    b = idx.get("board") or {}
    return [dict(zip(b.get("cols") or [], r)) for r in b.get("rows") or []]


def large_caps(idx):
    out = set()
    for r in _board_rows(idx):
        cap = r.get("mcap_usd") or 0
        if cap >= (WIDE_MCAP_US if r.get("mkt") == "US" else WIDE_MCAP_INTL):
            out.add(r["sym"])
    return out


def watchlist_syms(idx):
    """Symbols on the owner's TradingView watchlist exports (EXCH:TICKER tokens), matched to ours through the
    TradingView ticker of each board name. Only used to choose and order research; never written to web output."""
    files = sorted(WATCHLIST_DIR.glob("*.txt")) if WATCHLIST_DIR.is_dir() else []
    if not files:
        return set()
    try:
        from build_company_profiles import tv_ticker
    except Exception:                                   # noqa: BLE001
        return set()
    toks = set()
    for f in files:
        for tok in re.split(r"[,\s]+", f.read_text(errors="ignore")):
            if ":" in tok and not tok.startswith("#"):
                toks.add(tok.strip().upper())
    us = {t.split(":", 1)[1] for t in toks}
    out = set()
    for r in _board_rows(idx):
        s = r["sym"]
        tv = tv_ticker(s).upper()
        if (":" in tv and tv in toks) or (":" not in tv and r.get("mkt") == "US" and tv in us):
            out.add(s)
    return out


def plan_lanes(rows, research, backdrop, idx, shards, as_of, max_lanes):
    """Split the due list into research lanes of <= LANE_SIZE companies (largest movers spread round-robin) plus,
    when the backdrop is stale and >= 2 lanes are allowed, one backdrop lane. Each lane gets a grounding file
    state/mv/due/<id>.in.json (our quant numbers + the previous dossier) and a ready-to-send agent prompt."""
    import datetime as _dt
    tag = _dt.date.today().strftime("%Y%m%d")
    DUE_DIR.mkdir(parents=True, exist_ok=True)
    # A plan younger than INFLIGHT_H may belong to lanes still running (another run, or this run's earlier batch):
    # keep its file and leave its companies out of new lanes. Older plans that never wrote are dropped.
    inflight, now_t = set(), time.time()
    for f in DUE_DIR.glob("*.in.json"):
        out_f = MV_OUT / f.name.replace(".in.json", ".json")
        age = now_t - f.stat().st_mtime
        if age > 21 * 86400 or (age > INFLIGHT_H * 3600 and not out_f.exists()):
            f.unlink()
            continue
        if age <= INFLIGHT_H * 3600 and f.name.startswith("M"):
            # written or not: a written dossier with a schema slip is fixed by the run that owns the lane
            inflight |= set(((load_json(f, {}) or {}).get("companies") or {}).keys())
        if age <= INFLIGHT_H * 3600 and f.name.startswith("B") and not (MV_OUT / "backdrop.new.json").exists():
            inflight.add("__backdrop__")
    rows = [x for x in rows if x["sym"] not in inflight]
    used = {f.name.replace(".in.json", "") for f in DUE_DIR.glob("*.in.json")}

    def free_id(prefix):
        k = 1
        while f"{prefix}{tag}-{k}" in used or (MV_OUT / f"{prefix}{tag}-{k}.json").exists():
            k += 1
        used.add(f"{prefix}{tag}-{k}")
        return f"{prefix}{tag}-{k}"

    as_s = str(as_of) if as_of is not None else idx.get("as_of")
    frm = str(as_of - np.timedelta64(29, "D")) if as_of is not None else "the last month"
    bd_age = None
    if backdrop and d64(backdrop.get("as_of")) is not None and as_of is not None:
        bd_age = int((as_of - d64(backdrop["as_of"])).astype(int))
    n_co, bd_lane = max_lanes, None
    if max_lanes >= 2 and "__backdrop__" not in inflight and (not backdrop or (bd_age is not None and bd_age >= BD_AGE_DAYS)):
        n_co -= 1
        bid = free_id("B")
        grp = [g for g in (idx.get("groups") or []) if isinstance(g, dict) and g.get("med1m") is not None]
        us = sorted((g for g in grp if g.get("mkt") == "US"), key=lambda g: g["med1m"])
        bc = (idx.get("board") or {}).get("cols") or []
        brd = [dict(zip(bc, r)) for r in (idx.get("board") or {}).get("rows") or []]
        movers = sorted((b for b in brd if b.get("mkt") == "US" and b.get("r1m") is not None),
                        key=lambda b: -abs(b["r1m"]))[:25]
        ground = {"as_of": as_s, "spy": idx.get("spy"), "us_groups_worst_1m": us[:12], "us_groups_best_1m": us[-8:],
                  "other_groups_worst_1m": sorted((g for g in grp if g.get("mkt") != "US"),
                                                  key=lambda g: g["med1m"])[:10],
                  "us_biggest_1m_moves": [{k: b.get(k) for k in ("sym", "name", "ind", "r1m", "own1m", "lead1m")}
                                          for b in movers],
                  "prev_as_of": (backdrop or {}).get("as_of")}
        write_atomic(DUE_DIR / f"{bid}.in.json", json.dumps(clean(ground), indent=1, ensure_ascii=False))
        bd_lane = {"id": bid, "age": bd_age, "prompt": (
            f"Refresh the market backdrop for the Moves tab. Follow state/briefs/mv-backdrop.md with these changes: "
            f"the window is now {frm} → {as_s} (the last 1M) plus the last week; our own numbers (SPY returns, the "
            f"worst and best industry groups, the biggest US movers) are in state/mv/due/{bid}.in.json — use them "
            f"instead of state/mv/screen.json. The previous backdrop is state/mv/out/backdrop.json (as_of "
            f"{(backdrop or {}).get('as_of')}): keep its events that are still inside the last 3 months, re-check its "
            f"themes, add what is new. Write the result to state/mv/out/backdrop.new.json (NOT backdrop.json) and "
            f"validate it parses as JSON. Do not write a state/LANE file: put a 5-line report in your final reply.")}
    # owner 2026-11-19: US names first (stable sort keeps biggest moves first within each group); lanes are filled
    # in order, so a market's names share a lane (same sources) and US names are never the ones left waiting
    rows = sorted(rows, key=lambda x: (x.get("tier", 0), x.get("mkt") != FIRST_MKT))   # focus names first, US first within
    pick = rows[: n_co * LANE_SIZE]
    lanes = []
    for j in range(0, len(pick), LANE_SIZE):
        chunk = pick[j:j + LANE_SIZE]
        lid = free_id("M")
        comp = {}
        for x in chunk:
            s = x["sym"]
            r = (shards.get(shard_of(s)) or {}).get(s) or {}
            comp[s] = {"reason": x["reason"], "quant": {q: r.get(q) for q in QKEYS if q in r},
                       "prev": research.get(s)}
        write_atomic(DUE_DIR / f"{lid}.in.json", json.dumps(clean({"as_of": as_s, "companies": comp}),
                                                            ensure_ascii=False))
        syms = [x["sym"] for x in chunk]
        lanes.append({"id": lid, "syms": syms, "prompt": (
            f"LANE={lid}, companies {' '.join(syms)}. Follow state/briefs/mv-research.md with these changes: your "
            f"grounding numbers are in state/mv/due/{lid}.in.json (our own returns, attribution, valuation, "
            f"positioning and base rates per company, as_of {as_s}) — use them instead of state/mv/screen.json. A "
            f"company whose \"prev\" there is not null already has a dossier: update it (re-check every driver, "
            f"concern and the verdict against what happened since; keep what still holds; new as_of and window). "
            f"Output state/mv/out/{lid}.json. Do not write a state/LANE file: put the report (one line per company "
            f"with its verdict, plus gaps) in your final reply.")})
    return {"lanes": lanes, "backdrop": bd_lane, "waiting": [x["sym"] for x in rows[n_co * LANE_SIZE:]],
            "inflight": sorted(s for s in inflight if not s.startswith("__"))}


# ---------------------------------------------------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--sym", default=None)
    ap.add_argument("--rebuild-base", action="store_true")
    ap.add_argument("--due", action="store_true")
    ap.add_argument("--max", type=int, default=None)
    ap.add_argument("--max-lanes", type=int, default=None, help="with --due: plan <= N research lanes")
    a = ap.parse_args(argv)

    if a.check:
        uni = load_universe()
        best, backdrop, nerr, lines = load_research(set(uni))
        nfiles = len(glob.glob(str(MV_OUT / "M*.json")))
        print(f"check: {nfiles} lane file(s), {len(best)} valid dossier(s), backdrop "
              f"{'ok' if backdrop else ('absent' if not (MV_OUT / 'backdrop.json').exists() else 'INVALID')}, "
              f"{nerr} error(s), {sum(1 for ln in lines if ln.startswith('warn'))} warning(s)")
        return 1 if nerr else 0
    if a.due:
        return run_due(a.max, a.max_lanes)

    log("loading inputs")
    uni = load_universe()
    rot = load_rotation()
    fund_doc = load_json(config.WEB_DATA_DIR / "fundamentals.json", {}) or {}
    fund = fund_doc.get("rows") or {}
    fund_d = d64(fund_doc.get("as_of"))
    valu = (load_json(config.WEB_DATA_DIR / "valuation.json", {}) or {}).get("rows") or {}
    wraw = _weight_map()
    dups, _ = share_classes.load_lines(warn=lambda m: None)
    partial = None
    if a.sym:
        partial = {s.strip() for s in a.sym.split(",") if s.strip()}
        bad = [s for s in partial if s not in uni]
        if bad:
            print(f"unknown symbol(s): {bad}")
            partial -= set(bad)
        if not partial:
            return 2
    stop = {s for s, r in rot.items() if r.get("ls") in ("gone", "moved", "merged")}
    tape = [s for s in uni if uni[s].get("region") and s not in stop]
    regions_needed = None if partial is None else {uni[s]["region"] for s in partial}
    if regions_needed is not None:
        tape = [s for s in tape if uni[s]["region"] in regions_needed]
    ledger = load_ledger()
    fin = load_fin(set(tape))
    log(f"fin records {len(fin):,}  ledger {len(ledger):,}")
    vh = load_series(config.DATA_DIR / "valuation_history.parquet", ["req_g0", "ev_ebitda_now"])
    iv = load_series(config.DATA_DIR / "iv_history.parquet", ["iv"])
    si = {}
    try:
        sdf = pd.read_parquet(config.DATA_DIR / "short_interest.parquet")
        si = {r.symbol: (fin_(r.si), fin_(r.si_prev)) for r in sdf.itertuples(index=False)}
    except Exception:                                            # noqa: BLE001
        pass

    def rows_of(name):
        d = load_json(config.WEB_DATA_DIR / name, {}) or {}
        rr = d.get("rows") or []
        if rr and isinstance(rr[0], list):
            rr = [dict(zip(d.get("cols") or [], x)) for x in rr]
        return {x["symbol"]: x for x in rr if isinstance(x, dict) and x.get("symbol")}
    opt, oi = rows_of("options.json"), rows_of("oi.json")
    fx = load_fx()

    log("reading prices")
    bars = Bars(["open", "high", "low", "close", "volume"], np.datetime64("today") - RECENT_DAYS,
                symbols=set(tape) if partial is not None else None)
    as_of = bars.last_date
    long = Bars(["close"], as_of - LONG_DAYS, symbols=set(tape) if partial is not None else None)
    log(f"prices: recent {bars.n:,} rows, 5y {long.n:,} rows, as_of {as_of}")
    if partial is None:
        base = load_base(uni, wraw, ledger, fin, as_of, rebuild=a.rebuild_base)
    else:   # a partial build never (re)builds the base: its fin/ledger inputs are partial too
        base = pd.read_parquet(BASE_PARQUET) if BASE_PARQUET.exists() else None
    fwd = load_fwd_snaps(fund_d if fund_d is not None else as_of)
    ctx = {"uni": uni, "rot": rot, "fund": fund, "valu": valu, "fin": fin, "ledger": ledger, "vh": vh, "iv": iv,
           "si": si, "opt": opt, "oi": oi, "fx": fx, "long": long, "base": base, "fund_d": fund_d, "fwd": fwd}

    by_region = {}
    for s in tape:
        if bars.get(s) is not None:
            by_region.setdefault(uni[s]["region"], []).append(s)
    recs = {}
    for region, rsyms in sorted(by_region.items(), key=lambda kv: -len(kv[1])):
        rsyms = sorted(rsyms)
        fr = region_frames(bars, rsyms, uni, wraw)
        n0 = len(recs)
        for j, s in enumerate(rsyms):
            try:
                r = build_rec(s, j, fr, ctx)
            except Exception as e:                               # noqa: BLE001
                print(f"  WARN {s}: {e.__class__.__name__}: {e}")
                r = None
            if r is not None:
                recs[s] = r
        del fr
        log(f"{region:<12} {len(rsyms):>5} names -> {len(recs) - n0} recs")
    peers_pass(recs, uni, dups, fund)
    research, backdrop, nerr, _ = load_research(set(uni), verbose=True)
    if nerr:
        print(f"  NOTE: {nerr} research validation error(s) — invalid dossiers were skipped")
    for s, r in recs.items():
        r["res"] = s in research
        r["auto"] = auto_line(r)
    spy, spy_series = spy_returns()
    sizes, isize = write_outputs(recs, research, backdrop, spy, spy_series, as_of, bars, partial)
    if partial is None and fund_d is not None:
        def px_at(s, D):
            sl = bars.get(s)
            if sl is None:
                return None
            dts = bars.date[sl]
            k = int(np.searchsorted(dts, D, side="right")) - 1
            return float(bars.cols["close"][sl][k]) if k >= 0 else None
        nh = append_fwd_history(fund, fund_d, px_at)
        log(f"fwd history: {nh:,} rows")
    # identity check on the written numbers
    worst = 0.0
    for r in recs.values():
        for w, x in (r.get("attr") or {}).items():
            if x:
                worst = max(worst, abs(x["tot"] - (x["mkt"] + x["sec"] + x["ind"] + x["own"])))
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_gb = peak / 1e9 if sys.platform == "darwin" else peak / 1e6
    tot_mb = sum(f.stat().st_size for f in OUT_DIR.rglob("*.json")) / 1e6 if OUT_DIR.exists() else 0
    n_attr = sum(1 for r in recs.values() if (r.get("attr") or {}).get("1m"))
    log(f"DONE recs={len(recs):,} attr1m={n_attr:,} researched={len(research)} identity_max_err={worst:.2e} "
        f"shards={sizes / 1e6:.1f}MB index={(isize or 0) / 1e6:.2f}MB moves/ total={tot_mb:.1f}MB "
        f"peak_rss={peak_gb:.2f}GB runtime={time.time() - T0:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
