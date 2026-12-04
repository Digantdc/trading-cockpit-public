#!/usr/bin/env python3
"""build_options_desk.py — data for the Options Desk tab (#odesk; lane P of state/OPTIONS_DESK_STATE.md).

Writes web/data/odesk/index.json (one ROW per focus name: the Desk board) and web/data/odesk/<SYM>.json
(one file per name: expiries, chain, surface, IV history, realized-vol cone, closes, earnings, dealer gamma,
OI by strike, ranked structures, live picks). The schema is the contract in OPTIONS_DESK_STATE.md §4 —
field names are fixed; fields may be added (index.skipped, <SYM>.trimmed are additions). OWNER RULE (2026-10-24,
"never publish my books"): nothing about holdings enters index.json or <SYM>.json — the positions tier is folded into
ai_core / other by sector; the held list goes to web/data/odesk/_local.json, which build_public.sh excludes.

Reads files already on disk only — no IBKR, no network:
  data/chain_history/<latest>.parquet (+ data/surface_chains/<same day>.parquet when it exists)
  web/data/options.json, oi.json, options_strategies.json, options_picks.json, earnings_moves.json
  data/iv_history.parquet, data/ohlcv.parquet (closes; data/benchmarks.parquet as a fallback)
  pipeline/odesk_focus.json (the focus universe; a name in two tiers keeps the first)

    python3 pipeline/build_options_desk.py                     # full build
    python3 pipeline/build_options_desk.py --symbols NVDA,MU   # quick run: those files only, index untouched
    python3 pipeline/build_options_desk.py --dry               # coverage only, writes nothing

run_options.sh calls it after the strategy board (and in tv_fallback) behind `|| echo WARN`; it exits 1 only
when no name could be built, and then leaves the previous index.json in place.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parent))
from options_structures import bs_greeks  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
WEB = ROOT / "web" / "data"
OUT = ROOT / "web" / "data" / "odesk"
FOCUS = ROOT / "pipeline" / "odesk_focus.json"

TIERS = ("ai_core", "positions", "other")          # focus-file tiers; "positions" NEVER reaches the public files
PUBLIC_TIERS = ("ai_core", "other")
AI_SECTORS = ("Information Technology", "Communication Services", "ETF")
M_NODES = [round(0.70 + 0.05 * i, 2) for i in range(13)]       # moneyness nodes 0.70 .. 1.30
NODE_HALF = 0.025                                              # a node takes a quote within +-2.5%
RV_WINDOWS = [10, 20, 30, 60, 90, 120]
CONE_SESSIONS = 504                                            # "the last 2 years"
IV_HIST_N = 252
PX_HIST_N = 90
R_PCT = 4.0                                                    # no US 3-month yield on disk (checked 2026-10-23)
MAX_FILE = 60 * 1024
IV_LO, IV_HI = 0.02, 3.0                                       # usable IV band (2%..300%), the lab3d rule

CHAIN_COLS = ["date", "symbol", "expiry", "dte", "strike", "right", "bid", "ask", "mid", "last", "iv",
              "oi", "volume", "delta", "spot", "iv_src"]
NUM_COLS = ("dte", "strike", "bid", "ask", "mid", "last", "iv", "oi", "volume", "delta", "spot")

# The contract (OPTIONS_DESK_STATE.md §4). No holdings field, ever.
ROW_KEYS = ("sym", "name", "sector", "tier", "spot", "iv30", "iv_src", "iv_rank", "iv_pctile",
            "iv_chg_5d", "rv20", "rv60", "vrp", "term_slope", "skew_25d", "call_wing", "exp_move", "near_dte",
            "near_expiry", "emp_move_mean", "straddle_edge", "days_to_earnings", "earnings_inside",
            "report_date", "earn_move_q50", "earn_implied", "gex_regime", "gex_1pct_musd", "gamma_flip",
            "gamma_flip_dist_pct", "gamma_peak_strike", "pc_ratio", "oi_total", "opt_vol", "atm_spread_pct",
            "liquidity", "n_exp", "n_quotes", "surface_ok", "vol_state", "term_state", "score", "reasons", "best")
BEST_KEYS = ("structure", "direction", "bucket", "dte", "expiry", "credit", "net_cost", "max_loss",
             "max_profit", "p_emp", "p_model", "edge_pp", "ev_on_risk", "evidenced", "tradeable")
GAMMA_KEYS = ("gex_1pct_musd", "gex_regime", "gamma_flip", "gamma_flip_dist_pct", "gamma_peak_strike",
              "gamma_peak_dist_pct", "max_pain", "oi_bias", "pc_ratio", "oi_total", "opt_vol", "c_strike",
              "p_strike", "c_oi", "p_oi")
OPT_PASS = ("iv30", "iv_src", "iv_rank", "iv_pctile", "iv_chg_5d", "rv20", "rv60", "vrp", "term_slope",
            "skew_25d", "call_wing", "exp_move", "near_dte", "emp_move_mean", "straddle_edge",
            "days_to_earnings", "earnings_inside", "atm_spread_pct", "oi_total", "opt_vol", "pc_ratio")
ROUND = {"spot": 2, "iv30": 1, "iv_rank": 1, "iv_pctile": 1, "iv_chg_5d": 1, "rv20": 1, "rv60": 1, "vrp": 1,
         "term_slope": 1, "skew_25d": 1, "call_wing": 1, "exp_move": 1, "emp_move_mean": 1, "straddle_edge": 2,
         "earn_move_q50": 1, "earn_implied": 1, "gex_1pct_musd": 1, "gamma_flip": 2, "gamma_flip_dist_pct": 1,
         "gamma_peak_strike": 2, "pc_ratio": 2, "atm_spread_pct": 1}
INTS = ("near_dte", "days_to_earnings", "oi_total", "opt_vol", "n_exp", "n_quotes")

METHOD = (
    "Options Desk feed, built from files already on disk (no IBKR or network calls of its own) by "
    "pipeline/build_options_desk.py at the tail of run_options.sh. Universe = pipeline/odesk_focus.json; a name in "
    "two tiers keeps the first; a name with no banked chain on the chain date is skipped and listed in `skipped`. "
    "UNITS: iv/vol in vol points (1 dp), prices in $ (2 dp), pct in % (1 dp), oi/volume in contracts; r = the "
    "risk-free rate in % (4.0 fixed: no US 3-month yield on disk). "
    "CHAIN = data/chain_history/<chain_date>.parquet, unioned with data/surface_chains/<same day>.parquet when it "
    "exists (one row per contract: the row with a finite IV and mid wins, then the chain_history row). A contract's "
    "price is its bid/ask mid when quoted, else its last (settlement close) - the strategy board's leg-pricing rule; "
    "delta is the chain's own when present, else options_structures.bs_greeks from the contract's own IV (T = "
    "dte/365, r below, no dividends) - the same deltas pick the 25-delta quotes. spot = the chain's spot. "
    "EXPIRIES: ATM strike = the strike nearest spot where both rights carry a usable IV (2-300%; failing that, both "
    "rights priced); atm_iv = mean of the call and put IV there; straddle_px = call price + put price there; "
    "exp_move_pct = straddle_px / spot x 100; put25_iv / call25_iv = IV of the OTM put (strike below spot) / OTM call "
    "(above) whose |delta| is nearest 0.25, null when none lies within 0.15-0.35; skew_25d = put25_iv - call25_iv; "
    "n_quotes = contracts with a usable IV; c_oi/p_oi/c_vol/p_vol = the expiry's summed call/put open interest and "
    "volume. "
    "SURFACE: moneyness m = strike/spot on nodes 0.70-1.30 step 0.05; per expiry (dte >= 3) OTM quotes only (puts "
    "below spot, calls above, call and put averaged at the strike nearest spot); quotes > 4 MADs from the expiry's "
    "fitted smile (quadratic in log m at >= 5 quotes, MAD floor 1.5 pts) are dropped - the build_lab3d rule - and "
    "expiries left with < 4 quotes are dropped. A node takes the IV of the nearest quote within +-2.5% of it, else "
    "null: never interpolated. pts = every quote used within the node range, [m, dte, iv]. surface_ok = >= 3 surface "
    "expiries and >= 25% of their nodes filled. "
    "IV_HIST = data/iv_history.parquet, last 252 sessions to the chain date. RV_CONE: annualised close-to-close vol "
    "(std of daily % changes x sqrt 252, as rv20) over 10/20/30/60/90/120-session windows; min/q25/med/q75/max of "
    "every window ending in the last 504 sessions; now = the latest. PX_HIST = the last 90 closes to the chain date. "
    "ROW: options.json fields verbatim (re-rounded); skew_25d and exp_move fall back to the desk's own near-expiry "
    "value (else the expiry nearest 30 DTE) when options.json has none; dealer-gamma fields from oi.json; "
    "report_date, earn_move_q50 (the earnings model's median move) and earn_implied (the implied event move) from "
    "earnings_moves.json; near_expiry = the banked expiry at near_dte. liquidity: 'avoid' if oi_total < 5,000 or "
    "atm_spread_pct > 12; 'thin' if atm_spread_pct > 4, oi_total < 20,000 or oi unknown; else 'ok' (a null spread "
    "is not counted). vol_state: 'rich' if vrp >= 8 (a measured edge to sellers, see options_audit.json); 'cheap' if iv_pctile <= 10 "
    "or vrp <= -2 (a measured edge to buyers, see options_audit.json); else 'fair' = no measured edge. term_state: 'inverted' if term_slope "
    "(far minus near ATM IV) <= -3, 'steep' if >= 3, else 'flat'. best = the name's strategy-board row with "
    "best DEFINED-RISK tradeable row (not a synthetic), short-vol when vol is rich / long-vol when cheap, lowest sym_rank; best.open_alt = the engine's overall top row when it is a different, uncapped one. "
    "SCORE 0-100, additive then clamped (-10 when the best structure trades against the vol verdict): +25 rich or cheap vol, +10 more when extreme (rich: vrp >= 15 or "
    "iv_pctile >= 95; cheap: vrp <= -15 or iv_pctile <= 5); +20 if best is evidenced with edge_pp >= 2 (+10 more at "
    ">= 5); +10 term inverted or steep; +10 earnings within 21 days; -25 liquidity avoid, -10 thin; -15 "
    "earnings inside the near expiry while vol is rich (short premium into an event). reasons = the plain-English "
    "drivers, largest first (<= 6). Nothing here is a forecast or a fair value: the score ranks where a measured "
    "edge or a decision exists today."
)
NAME_METHOD = ("Field definitions and units: web/data/odesk/index.json `method`. iv in vol points, prices in $, "
               "pct in %, chain rows = [strike, right, bid, ask, mid, last, iv, oi, vol, delta].")


# ---------------------------------------------------------------- small helpers
def _f(v):
    """float, or None for None/NaN/inf/bools/non-numbers."""
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _r(v, n=1):
    x = _f(v)
    return None if x is None else round(x, n)


def _i(v):
    x = _f(v)
    return None if x is None else int(round(x))


def _dumps(obj) -> str:
    return json.dumps(obj, separators=(",", ":"), allow_nan=False,
                      default=lambda o: o.item() if hasattr(o, "item") else str(o))


def write_json(path: Path, obj) -> int:
    """Atomic write (tmp + os.replace). Returns the byte size."""
    text = _dumps(obj)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp{os.getpid()}")
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)
    return len(text.encode("utf-8"))


def file_name(sym: str) -> str:
    return re.sub(r"[/ ]", "-", sym) + ".json"


def _rows(name: str):
    """(top-level dict, rows) of a web/data JSON file; ({}, []) when unreadable."""
    p = WEB / name
    try:
        j = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"  note: {name} unreadable ({e.__class__.__name__}) — its fields stay null")
        return {}, []
    rows = j.get("rows", []) if isinstance(j, dict) else (j if isinstance(j, list) else [])
    return (j if isinstance(j, dict) else {}), [r for r in rows if isinstance(r, dict)]


def _pub_tier(t):
    """A tier name that may appear in public files: the focus file's positions tier never does."""
    return "other" if t == "positions" else t


def load_focus(path: Path | None = None):
    """(ordered names, tier of each name, held set). A name in two tiers keeps the first."""
    j = json.loads(Path(path or FOCUS).read_text(encoding="utf-8"))
    order, tier_of, held = [], {}, set()
    for t in TIERS:
        for s in j.get(t, []) or []:
            s = str(s).strip()
            if not s:
                continue
            if t == "positions":
                held.add(s)
            if s not in tier_of:
                tier_of[s] = t
                order.append(s)
    return order, tier_of, held


# ---------------------------------------------------------------- chain
def chain_day(day: str | None = None) -> str | None:
    days = sorted(p.stem for p in (DATA / "chain_history").glob("*.parquet")
                  if re.fullmatch(r"\d{4}-\d\d-\d\d", p.stem))
    if day:
        return day if day in days else None
    return days[-1] if days else None


def norm_chain(df: pd.DataFrame, src: str) -> pd.DataFrame:
    d = df.copy()
    for c in CHAIN_COLS:
        if c not in d.columns:
            d[c] = np.nan
    d = d[CHAIN_COLS].copy()
    d["symbol"] = d["symbol"].astype(str)
    d["right"] = d["right"].astype(str).str.upper().str[:1]
    exp = d["expiry"].astype(str).str.replace("-", "", regex=False).str[:8]
    d["expiry"] = pd.to_datetime(exp, format="%Y%m%d", errors="coerce").dt.strftime("%Y-%m-%d")
    for c in NUM_COLS:
        d[c] = pd.to_numeric(d[c], errors="coerce").astype(float)
    d = d[d["expiry"].notna() & d["strike"].gt(0) & d["right"].isin(["C", "P"]) & d["dte"].notna()]
    d["src"] = src
    return d


def union_chains(base: pd.DataFrame | None, extra: pd.DataFrame | None) -> pd.DataFrame:
    """One row per (symbol, expiry, strike, right): the row with a finite IV AND mid wins, then one with either,
    then the chain_history row (base is listed first and the sort is stable)."""
    parts = [x for x in (base, extra) if x is not None and len(x)]
    if not parts:
        return pd.DataFrame(columns=CHAIN_COLS + ["src"])
    d = pd.concat(parts, ignore_index=True)
    d["_q"] = d["iv"].gt(0).astype(int) + d["mid"].gt(0).astype(int)
    d["_o"] = np.arange(len(d))
    d = d.sort_values(["_q", "_o"], ascending=[False, True], kind="mergesort")
    d = d.drop_duplicates(["symbol", "expiry", "strike", "right"], keep="first")
    d = d.drop(columns=["_q", "_o"])
    return d.sort_values(["symbol", "expiry", "strike", "right"], kind="mergesort").reset_index(drop=True)


def load_chain(day: str, syms):
    """(union chain for syms, spot per symbol, source label)."""
    want = set(syms)
    base = pd.read_parquet(DATA / "chain_history" / f"{day}.parquet")
    base = norm_chain(base[base["symbol"].astype(str).isin(want)], "chain_history")
    extra, label = None, "chain_history"
    sp = DATA / "surface_chains" / f"{day}.parquet"
    if sp.exists():
        try:
            e = pd.read_parquet(sp)
            extra = norm_chain(e[e["symbol"].astype(str).isin(want)], "surface_chains")
            label = "chain_history+surface_chains"
        except Exception as ex:                       # noqa: BLE001 — never fatal: the base chain still builds
            print(f"  note: {sp.name} unreadable ({ex.__class__.__name__}) — chain_history only")
    spot = {}
    for frame in (extra, base):                       # base last, so it wins where both exist
        if frame is None or not len(frame):
            continue
        s = frame[frame["spot"].gt(0)].groupby("symbol")["spot"].median()
        spot.update({k: float(v) for k, v in s.items()})
    return union_chains(base, extra), spot, label


def bs_delta(right: str, S: float, K: float, iv: float, dte: float, r_pct: float) -> float:
    """Delta from options_structures.bs_greeks (iv as a fraction, T = dte/365, r as a decimal, no dividends);
    NaN when the inputs are unusable."""
    g = bs_greeks(right, float(S), float(K), float(iv), float(dte) / 365.0, r_pct / 100.0)
    return float(g["delta"]) if g else float("nan")


def prep_symbol(g: pd.DataFrame, S: float, r_pct: float) -> pd.DataFrame:
    """Adds px (mid, else last) and delta_f (own delta, else BS from the contract's usable IV)."""
    g = g[g["dte"] >= 1].copy()
    mid, last = g["mid"].to_numpy(float), g["last"].to_numpy(float)
    g["px"] = np.where(mid > 0, mid, np.where(last > 0, last, np.nan))
    own = g["delta"].to_numpy(float)
    g["delta_f"] = [o if math.isfinite(o) else (bs_delta(rt, S, k, v, d, r_pct) if IV_LO < v < IV_HI else np.nan)
                    for o, rt, k, v, d in zip(own, g["right"], g["strike"].to_numpy(float), g["iv"].to_numpy(float),
                                              g["dte"].to_numpy(float))]
    g["dte"] = g["dte"].astype(int)
    return g


def _pick25(q: pd.DataFrame):
    if q.empty:
        return None
    a = q["delta_f"].abs()
    ok = a.between(0.15, 0.35)
    if not ok.any():
        return None
    q = q[ok]
    i = (q["delta_f"].abs() - 0.25).abs().idxmin()
    return float(q.at[i, "iv"]) * 100


def expiry_block(ge: pd.DataFrame, S: float):
    """One expiries[] entry (None when the expiry has neither a usable IV nor a price)."""
    iv = ge["iv"].to_numpy(float)
    ivok = (iv > IV_LO) & (iv < IV_HI)
    has_px = np.isfinite(ge["px"].to_numpy(float))
    if not ivok.any() and not has_px.any():
        return None
    q = ge[ivok]
    both = set(q.loc[q["right"] == "C", "strike"]) & set(q.loc[q["right"] == "P", "strike"])
    if not both:
        p = ge[has_px]
        both = set(p.loc[p["right"] == "C", "strike"]) & set(p.loc[p["right"] == "P", "strike"])
    atm = min(both, key=lambda k: (abs(k - S), k)) if both else None
    atm_iv = straddle = None
    if atm is not None:
        at = ge[ge["strike"] == atm]
        c = at[at["right"] == "C"].iloc[0]
        p = at[at["right"] == "P"].iloc[0]
        ivs = [x for x in (c["iv"], p["iv"]) if IV_LO < x < IV_HI]
        atm_iv = float(np.mean(ivs)) * 100 if ivs else None
        if math.isfinite(c["px"]) and math.isfinite(p["px"]):
            straddle = float(c["px"] + p["px"])
    p25 = _pick25(q[(q["right"] == "P") & (q["strike"] < S)])
    c25 = _pick25(q[(q["right"] == "C") & (q["strike"] > S)])
    calls, puts = ge[ge["right"] == "C"], ge[ge["right"] == "P"]
    return {
        "expiry": str(ge["expiry"].iloc[0]), "dte": int(ge["dte"].iloc[0]),
        "atm_strike": _r(atm, 2), "atm_iv": _r(atm_iv, 1), "straddle_px": _r(straddle, 2),
        "exp_move_pct": _r(straddle / S * 100 if straddle and S else None, 1),
        "put25_iv": _r(p25, 1), "call25_iv": _r(c25, 1),
        "skew_25d": _r(_r(p25, 1) - _r(c25, 1) if p25 is not None and c25 is not None else None, 1),
        "n_quotes": int(ivok.sum()),
        "c_oi": int(calls["oi"].fillna(0).sum()), "p_oi": int(puts["oi"].fillna(0).sum()),
        "c_vol": int(calls["volume"].fillna(0).sum()), "p_vol": int(puts["volume"].fillna(0).sum()),
    }


def chain_block(g: pd.DataFrame):
    out = []
    for exp, ge in g.groupby("expiry", sort=True):
        rows = []
        for t in ge.sort_values(["strike", "right"], kind="mergesort").itertuples(index=False):
            iv = t.iv if (t.iv == t.iv and t.iv > 0) else None
            if iv is None and _f(t.last) is None and _f(t.mid) is None and not (t.oi > 0):
                continue
            rows.append([_r(t.strike, 2), t.right, _r(t.bid, 2), _r(t.ask, 2), _r(t.mid, 2), _r(t.last, 2),
                         _r(iv * 100, 1) if iv is not None else None, _i(t.oi), _i(t.volume), _r(t.delta_f, 2)])
        if rows:
            out.append({"expiry": str(exp), "dte": int(ge["dte"].iloc[0]), "rows": rows})
    return out


def oi_by_strike(g: pd.DataFrame):
    if g.empty:
        return []
    d = g.assign(oi=g["oi"].fillna(0), volume=g["volume"].fillna(0))
    pv = d.pivot_table(index="strike", columns="right", values=["oi", "volume"], aggfunc="sum", fill_value=0)
    out = []
    for k in sorted(pv.index):
        def v(col, rt):
            return int(pv.at[k, (col, rt)]) if (col, rt) in pv.columns else 0
        row = [_r(k, 2), v("oi", "C"), v("oi", "P"), v("volume", "C"), v("volume", "P")]
        if any(row[1:]):
            out.append(row)
    return out


# ---------------------------------------------------------------- surface (rule copied from build_lab3d)
def clean_otm(g: pd.DataFrame, S: float):
    """OTM quotes per expiry: puts K<S, calls K>S, put+call averaged at the strike nearest spot; outliers > 4 MADs
    from the expiry's fitted smile dropped; expiries with < 4 quotes left dropped. Copied from
    build_lab3d._clean_chain (2026-10-23) so the desk does not depend on the localhost lab.
    Returns [(expiry, dte, strike, iv_decimal)]."""
    d = g[(g["dte"] >= 3) & (g["iv"] > IV_LO) & (g["iv"] < IV_HI)]
    out = []
    for exp, ge in d.groupby("expiry", sort=True):
        ks = np.sort(ge["strike"].unique())
        katm = ks[np.argmin(np.abs(ks - S))]
        rows = []
        for k, gk in ge.groupby("strike"):
            if k == katm:
                iv = gk["iv"].mean()
            elif k < S:
                p = gk[gk["right"] == "P"]
                if p.empty:
                    continue
                iv = p["iv"].mean()
            else:
                c = gk[gk["right"] == "C"]
                if c.empty:
                    continue
                iv = c["iv"].mean()
            rows.append((float(k), float(iv)))
        if len(rows) < 4:
            continue
        iv = np.array([x[1] for x in rows])
        x = np.log(np.array([x[0] for x in rows]) / S)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            res = iv - np.polyval(np.polyfit(x, iv, 2), x) if len(iv) >= 5 else iv - np.median(iv)
        res = res - np.median(res)
        keep = np.abs(res) <= 4 * max(np.median(np.abs(res)), 0.015)
        rows = [r for r, k in zip(rows, keep) if k]
        if len(rows) < 4:
            continue
        dte = int(ge["dte"].iloc[0])
        out.extend((str(exp), dte, k, v) for k, v in rows)
    return out


def surface_block(clean, S: float):
    by = {}
    for exp, dte, k, v in clean:
        by.setdefault((exp, dte), []).append((k / S, v))
    expiry, dtes, grid, pts = [], [], [], []
    for key in sorted(by):
        q = sorted(by[key])
        ms = np.array([a for a, _ in q])
        ivs = np.array([b for _, b in q])
        row = []
        for m in M_NODES:
            dist = np.abs(ms - m)
            j = int(np.argmin(dist))
            row.append(round(float(ivs[j]) * 100, 1) if dist[j] <= NODE_HALF + 1e-9 else None)
        expiry.append(key[0])
        dtes.append(int(key[1]))
        grid.append(row)
        for a, b in q:
            if M_NODES[0] - NODE_HALF - 1e-9 <= a <= M_NODES[-1] + NODE_HALF + 1e-9:
                pts.append([round(float(a), 3), int(key[1]), round(float(b) * 100, 1)])
    return {"m": list(M_NODES), "dte": dtes, "expiry": expiry, "iv": grid, "pts": pts}


def surface_ok(surf) -> bool:
    n = len(surf["dte"])
    if n < 3:
        return False
    filled = sum(v is not None for row in surf["iv"] for v in row)
    return filled >= 0.25 * n * len(M_NODES)


# ---------------------------------------------------------------- history blocks
def iv_hist_block(h: pd.DataFrame | None):
    if h is None or h.empty:
        return {"dates": [], "iv": [], "hv": []}
    h = h.tail(IV_HIST_N)
    return {"dates": [d.strftime("%Y-%m-%d") for d in h["date"]],
            "iv": [_r(v, 1) for v in h["iv"]], "hv": [_r(v, 1) for v in h["hv"]]}


def rv_cone(close):
    """Annualised close-to-close vol (std of daily % changes x sqrt 252, as rv20) per window: distribution of every
    window ending in the last CONE_SESSIONS sessions + the latest value."""
    c = np.asarray(close, dtype=float)
    c = c[np.isfinite(c) & (c > 0)]
    out = {"windows": list(RV_WINDOWS), "min": [], "q25": [], "med": [], "q75": [], "max": [], "now": []}
    ret = pd.Series(c).pct_change()
    for w in RV_WINDOWS:
        s = ret.rolling(w).std(ddof=1) * math.sqrt(252) * 100
        tail = s.iloc[-CONE_SESSIONS:].dropna().to_numpy()
        q = np.percentile(tail, [0, 25, 50, 75, 100]) if len(tail) >= 20 else [None] * 5
        for key, v in zip(("min", "q25", "med", "q75", "max"), q):
            out[key].append(_r(v, 1))
        out["now"].append(_r(s.iloc[-1], 1) if len(s) else None)
    return out


def px_hist_block(px: pd.DataFrame | None):
    if px is None or px.empty:
        return {"dates": [], "close": []}
    t = px.tail(PX_HIST_N)
    return {"dates": [d.strftime("%Y-%m-%d") for d in t["date"]], "close": [_r(v, 2) for v in t["close"]]}


def _read_symbols(path: Path, want, day: str) -> pd.DataFrame:
    """symbol/date/close rows of `want` from a symbol-sorted panel parquet: only row groups whose symbol
    statistics can hold a wanted name are read, one at a time, filtered in Arrow (the full panel is 775 MB);
    history is cut to ~3.5 years before the chain day (the cone needs 504 + 120 sessions)."""
    pf = pq.ParquetFile(path)
    md = pf.metadata
    si = pf.schema_arrow.get_field_index("symbol")
    vs = pa.array(sorted(set(want)), type=pa.string())
    lo = pd.Timestamp(day) - pd.Timedelta(days=1280)
    parts = []
    for i in range(md.num_row_groups):
        st = md.row_group(i).column(si).statistics
        if st is not None and st.has_min_max and not any(st.min <= w <= st.max for w in want):
            continue
        t = pf.read_row_group(i, columns=["symbol", "date", "close"])
        t = t.filter(pc.is_in(t["symbol"].cast(pa.string()), value_set=vs))
        if t.num_rows:
            parts.append(t.to_pandas())
    d = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["symbol", "date", "close"])
    d["date"] = pd.to_datetime(d["date"])
    return d[d["date"] >= lo]


def load_closes(syms, day: str):
    want = list(syms)
    frames = []
    try:
        frames.append(_read_symbols(DATA / "ohlcv.parquet", want, day))
    except Exception as e:                            # noqa: BLE001
        print(f"  note: ohlcv.parquet unreadable ({e.__class__.__name__}) — no closes")
    got = set(frames[0]["symbol"]) if frames else set()
    miss = [s for s in want if s not in got]
    if miss and (DATA / "benchmarks.parquet").exists():
        try:
            frames.append(_read_symbols(DATA / "benchmarks.parquet", miss, day))
        except Exception:                             # noqa: BLE001
            pass
    if not frames:
        return {}
    d = pd.concat(frames, ignore_index=True)
    d["date"] = pd.to_datetime(d["date"])
    d = d[(d["date"] <= pd.Timestamp(day)) & d["close"].gt(0)]
    d = d.sort_values(["symbol", "date"]).drop_duplicates(["symbol", "date"], keep="last")
    return {s: g.reset_index(drop=True) for s, g in d.groupby("symbol", sort=False)}


def load_iv_hist(syms, day: str):
    try:
        h = pd.read_parquet(DATA / "iv_history.parquet", columns=["symbol", "date", "iv", "hv"],
                            filters=[("symbol", "in", list(syms))])
    except Exception as e:                            # noqa: BLE001
        print(f"  note: iv_history.parquet unreadable ({e.__class__.__name__}) — iv_hist empty")
        return {}
    h["date"] = pd.to_datetime(h["date"])
    h = h[h["date"] <= pd.Timestamp(day)].sort_values(["symbol", "date"])
    h = h.drop_duplicates(["symbol", "date"], keep="last")
    return {s: g.reset_index(drop=True) for s, g in h.groupby("symbol", sort=False)}


# ---------------------------------------------------------------- verdict rules
def liquidity(oi_total, spread) -> str:
    oi, sp = _f(oi_total), _f(spread)
    if (oi is not None and oi < 5000) or (sp is not None and sp > 12):
        return "avoid"
    if oi is None or oi < 20000 or (sp is not None and sp > 4):
        return "thin"
    return "ok"


def vol_state(vrp, iv_pctile) -> str:
    v, p = _f(vrp), _f(iv_pctile)
    if v is not None and v >= 8:
        return "rich"
    if (p is not None and p <= 10) or (v is not None and v <= -2):
        return "cheap"
    return "fair"


def term_state(slope) -> str:
    s = _f(slope)
    if s is None:
        return "flat"
    return "inverted" if s <= -3 else "steep" if s >= 3 else "flat"


def pick_best(rows, vol_state=None):
    """The best DEFINED-RISK tradeable row (lowest sym_rank, then rank); if the engine's overall top row has an
    unbounded loss and outranks it, that row rides along as best["open_alt"] (shown as the uncapped alternative).
    The owner runs a 5% options sleeve: an uncapped structure is never the headline. None when nothing is tradeable."""
    t = [r for r in rows if r.get("tradeable") is True]
    if not t:
        return None
    key = lambda r: (_f(r.get("sym_rank")) if _f(r.get("sym_rank")) is not None else 1e9,
                     _f(r.get("rank")) if _f(r.get("rank")) is not None else 1e18)
    ranked = sorted(t, key=key)
    top = ranked[0]
    defined = [r for r in ranked if r.get("loss_unbounded") is not True
               and r.get("structure") not in ("synthetic_long", "synthetic_short")]   # stock substitutes, not option views
    # coherent with the verdict: rich vol -> a short-vol structure, cheap vol -> a long-vol one, when one is tradeable
    want = {"rich": "short_vol", "cheap": "long_vol"}.get(vol_state)
    if want:
        fit = [r for r in defined if r.get("vega_sign") == want]
        defined = fit or defined
    b = defined[0] if defined else top
    out = {k: b.get(k) for k in BEST_KEYS}
    out["open_alt"] = ({k: top.get(k) for k in BEST_KEYS} if b is not top else None)
    out["fit"] = (want is None) or (b.get("vega_sign") in (None, want))   # False = the only tradeable rows trade AGAINST the vol verdict (unknown sign = no verdict)
    return out


def _day(s):
    try:
        d = dt.date.fromisoformat(str(s)[:10])
        return f"{d:%b} {d.day}"
    except ValueError:
        return str(s)


def score_row(row: dict, held: bool = False):   # held is accepted for callers but never scored or written
    """(score 0-100, reasons[]). Additive points, documented in METHOD."""
    parts = []
    vs, vrp, pct = row.get("vol_state"), _f(row.get("vrp")), _f(row.get("iv_pctile"))
    if vs == "rich":
        parts.append((25, f"Options rich: implied vol {vrp:.1f} pts above realized — sellers' edge"))
        if vrp >= 15:
            parts.append((10, f"Extreme premium: VRP +{vrp:.1f} (15+ is the top bucket)"))
        elif pct is not None and pct >= 95:
            parts.append((10, f"Extreme: IV in the top {100 - pct:.0f}% of its year"))
    elif vs == "cheap":
        if pct is not None and pct <= 10:
            parts.append((25, f"Options cheap: IV in the bottom {max(pct, 1):.0f}% of its year — buyers' edge"))
        else:
            parts.append((25, f"Options cheap: implied vol {abs(vrp):.1f} pts below realized — buyers' edge"))
        if vrp is not None and vrp <= -15:
            parts.append((10, f"Extreme discount: VRP {vrp:.1f}"))
        elif pct is not None and pct <= 5:
            parts.append((10, "Extreme: IV at the very bottom of its 1-year range"))
    best = row.get("best")
    edge = _f(best.get("edge_pp")) if best else None
    if best and best.get("evidenced") is True and edge is not None and edge >= 2:
        pe, pm = _f(best.get("p_emp")), _f(best.get("p_model"))
        odds = f" — won {pe:.0f}% in its history vs {pm:.0f}% priced" if pe is not None and pm is not None else ""
        parts.append((30 if edge >= 5 else 20,
                      f"Best: {str(best.get('structure') or '').replace('_', ' ')} {best.get('dte')}d{odds}"))
    if best and best.get("fit") is False:
        parts.append((-10, "Best structure trades against the vol verdict — no defined-risk row on the right side of vol is tradeable"))
    ts, slope = row.get("term_state"), _f(row.get("term_slope"))
    if ts == "inverted":
        parts.append((10, f"Term inverted: near IV {abs(slope):.1f} pts over far — a move is priced soon"))
    elif ts == "steep":
        parts.append((10, f"Term steep: far IV {slope:.1f} pts over near"))
    dte_e = _i(row.get("days_to_earnings"))
    if dte_e is not None and 0 <= dte_e <= 21:
        rd = row.get("report_date")
        parts.append((10, f"Earnings in {dte_e} days{f' ({_day(rd)})' if rd else ''} — decide before the report"))
    liq, oi, sp = row.get("liquidity"), _f(row.get("oi_total")), _f(row.get("atm_spread_pct"))
    if liq == "avoid":
        why = f"ATM spread {sp:.0f}% of price" if sp is not None and sp > 12 else f"only {oi:,.0f} contracts open"
        parts.append((-25, f"Avoid: {why}"))
    elif liq == "thin":
        if oi is None:
            why = "open interest unknown"
        elif sp is not None and sp > 4:
            why = f"ATM spread {sp:.0f}% of price"
        else:
            why = f"{oi:,.0f} contracts open"
        parts.append((-10, f"Thin market: {why} — size small"))
    if row.get("earnings_inside") is True and vs == "rich":
        parts.append((-15, "Earnings inside the near expiry: rich IV is partly the event — gap risk for sellers"))
    score = max(0, min(100, sum(p for p, _ in parts)))
    reasons = [t for _, t in sorted(parts, key=lambda x: -abs(x[0]))]
    if vs == "fair":
        v = f"VRP {vrp:+.1f}" if vrp is not None else "VRP n/a"
        p = f", IV pctile {pct:.0f}" if pct is not None else ""
        reasons.append(f"Vol fairly priced ({v}{p}) — no measured edge either way")
    return int(score), reasons[:6]


# ---------------------------------------------------------------- per-name assembly
def _round_row(row: dict) -> dict:
    for k, n in ROUND.items():
        if k in row:
            row[k] = _r(row[k], n)
    for k in INTS:
        if k in row:
            row[k] = _i(row[k])
    return row


def _near(expiries, near_dte):
    nd = _i(near_dte)
    if nd is None or not expiries:
        return None
    return min(expiries, key=lambda e: (abs(e["dte"] - nd), e["dte"]))


def _fallback(expiries, near, key):
    if near is not None and near.get(key) is not None:
        return near[key]
    cands = [e for e in expiries if e.get(key) is not None and e["dte"] >= 7]
    return min(cands, key=lambda e: abs(e["dte"] - 30))[key] if cands else None


def build_name(sym, g, S, ctx):
    """(ROW, per-name doc) for one symbol."""
    tier, held = ctx["tier_of"].get(sym, "other"), sym in ctx["held"]
    o = ctx["opt"].get(sym, {})
    if tier == "positions":                     # public tier by sector; the holding itself stays in _local.json
        tier = "ai_core" if str(o.get("sector") or "") in AI_SECTORS else "other"
    oi_rows = ctx["oi"].get(sym, [])
    gm = None
    if oi_rows:
        near_rows = [r for r in oi_rows if r.get("book") == "near"] or oi_rows
        gm = min(near_rows, key=lambda r: _f(r.get("rank")) if _f(r.get("rank")) is not None else 1e18)
    gm = gm or {}
    em = ctx["earn"].get(sym, {})
    strats = sorted(ctx["strat"].get(sym, []),
                    key=lambda r: _f(r.get("rank")) if _f(r.get("rank")) is not None else 1e18)
    for r in strats:
        if isinstance(r.get("legs"), str):
            try:
                r["legs"] = json.loads(r["legs"])
            except ValueError:
                r["legs"] = []

    g = prep_symbol(g, S, ctx["r"])
    expiries = [e for e in (expiry_block(ge, S) for _, ge in g.groupby("expiry", sort=True)) if e]
    surf = surface_block(clean_otm(g, S), S)
    near = _near(expiries, o.get("near_dte"))

    row = {k: None for k in ROW_KEYS}
    row.update({"sym": sym, "name": o.get("name") or (strats[0].get("name") if strats else None) or em.get("name")
                or sym, "sector": o.get("sector") or (strats[0].get("sector") if strats else None) or em.get("sector"),
                "tier": tier, "spot": S})
    for k in OPT_PASS:
        row[k] = o.get(k)
    if row["skew_25d"] is None:
        row["skew_25d"] = _fallback(expiries, near, "skew_25d")
    if row["exp_move"] is None:
        row["exp_move"] = _fallback(expiries, near, "exp_move_pct")
    for k in ("pc_ratio", "oi_total", "opt_vol"):
        if row[k] is None:
            row[k] = gm.get(k)
    if row["oi_total"] is None and len(g):
        row["oi_total"] = float(g["oi"].fillna(0).sum()) or None
    if row["days_to_earnings"] is None:
        row["days_to_earnings"] = em.get("days_to_report")
    for k in ("gex_regime", "gex_1pct_musd", "gamma_flip", "gamma_flip_dist_pct", "gamma_peak_strike"):
        row[k] = gm.get(k)
    row["near_expiry"] = near["expiry"] if near else None
    row["report_date"] = em.get("report_date")
    row["earn_move_q50"] = em.get("exp_move_model_pct")
    row["earn_implied"] = em.get("implied_event_move_pct")
    row["n_exp"] = len(expiries)
    row["n_quotes"] = int(sum(e["n_quotes"] for e in expiries))
    row["surface_ok"] = bool(surface_ok(surf))
    _round_row(row)
    row["liquidity"] = liquidity(row["oi_total"], row["atm_spread_pct"])
    row["vol_state"] = vol_state(row["vrp"], row["iv_pctile"])
    row["term_state"] = term_state(row["term_slope"])
    row["best"] = pick_best(strats, row["vol_state"])
    row["score"], row["reasons"] = score_row(row, held)

    picks = [p for p in ctx["picks"].get(sym, [])
             if p.get("expired") is not True and str(p.get("exp_date") or "9999") >= ctx["day"]]
    doc = {
        "sym": sym, "name": row["name"], "sector": row["sector"], "tier": tier, "as_of": ctx["day"],
        "chain_date": ctx["day"], "spot": row["spot"], "r": ctx["r"], "method": NAME_METHOD, "head": row,
        "expiries": expiries, "chain": chain_block(g), "surface": surf,
        "iv_hist": iv_hist_block(ctx["ivh"].get(sym)),
        "rv_cone": rv_cone(ctx["px"][sym]["close"].to_numpy(float)) if sym in ctx["px"] else rv_cone([]),
        "px_hist": px_hist_block(ctx["px"].get(sym)),
        "earnings": {"days_to": _i(em.get("days_to_report") if em.get("days_to_report") is not None
                                 else row["days_to_earnings"]),
                     "report_date": em.get("report_date"), "exp_move_q50": _r(em.get("exp_move_model_pct"), 1),
                     "band_q25": _r(em.get("band_q25"), 1), "band_q75": _r(em.get("band_q75"), 1),
                     "implied_event_move_pct": _r(em.get("implied_event_move_pct"), 1),
                     "crush_ratio_expected": _r(em.get("crush_ratio_expected"), 3), "n_events": _i(em.get("n_events"))},
        "gamma": {k: gm.get(k) for k in GAMMA_KEYS},
        "oi_by_strike": oi_by_strike(g),
        "structures": strats,
        "picks": picks,
    }
    return row, fit_size(doc)


def fit_size(doc):
    """Trim px_hist / iv_hist first, then far-from-spot chain rows and strikes, then structures, until the file
    is <= MAX_FILE. Each step taken is listed in doc['trimmed']."""
    steps = [
        ("px_hist->60", lambda d: d.update(px_hist={k: v[-60:] for k, v in d["px_hist"].items()})),
        ("iv_hist->126", lambda d: d.update(iv_hist={k: v[-126:] for k, v in d["iv_hist"].items()})),
        ("chain->0.7-1.3m", _trim_chain),
        ("oi_by_strike->0.5-1.5m", lambda d: d.update(oi_by_strike=[r for r in d["oi_by_strike"]
                                                                     if 0.5 <= r[0] / d["spot"] <= 1.5])),
        ("structures->6", lambda d: d.update(structures=d["structures"][:6])),
        ("iv_hist->63", lambda d: d.update(iv_hist={k: v[-63:] for k, v in d["iv_hist"].items()})),
    ]
    trimmed = []
    for label, fn in steps:
        if len(_dumps(doc).encode("utf-8")) <= MAX_FILE:
            break
        fn(doc)
        trimmed.append(label)
    if trimmed:
        doc["trimmed"] = trimmed
    return doc


def _trim_chain(d):
    S = d["spot"]
    for blk in d["chain"]:
        blk["rows"] = [r for r in blk["rows"] if 0.7 <= r[0] / S <= 1.3]
    d["chain"] = [b for b in d["chain"] if b["rows"]]


# ---------------------------------------------------------------- driver
def build(day=None, symbols=None, dry=False):
    t0 = time.time()
    order, tier_of, held = load_focus()
    day = chain_day(day)
    if not day:
        print("build_options_desk: no banked chain in data/chain_history — nothing to build")
        return 1
    quick = bool(symbols)
    names = list(symbols) if quick else order
    chain, spot, chain_src = load_chain(day, names)
    by_sym = {s: g for s, g in chain.groupby("symbol", sort=False)}

    _, opt_rows = _rows("options.json")
    _, oi_rows = _rows("oi.json")
    _, strat_rows = _rows("options_strategies.json")
    _, pick_rows = _rows("options_picks.json")
    _, earn_rows = _rows("earnings_moves.json")
    group = {}
    for key, rows in (("oi", oi_rows), ("strat", strat_rows), ("picks", pick_rows)):
        m = {}
        for r in rows:
            m.setdefault(str(r.get("symbol")), []).append(r)
        group[key] = m
    built_syms = [s for s in names if s in by_sym]
    ctx = {"day": day, "r": R_PCT, "tier_of": tier_of, "held": held,
           "opt": {str(r.get("symbol")): r for r in opt_rows},
           "earn": {str(r.get("symbol")): r for r in earn_rows},
           "oi": group["oi"], "strat": group["strat"], "picks": group["picks"],
           "px": load_closes(built_syms, day), "ivh": load_iv_hist(built_syms, day)}

    rows, docs, skipped = [], {}, []
    for s in names:
        if s not in by_sym:
            skipped.append({"sym": s, "tier": _pub_tier(tier_of.get(s)), "why": f"no banked chain on {day}"})
            continue
        S = spot.get(s) or _f(ctx["opt"].get(s, {}).get("close"))
        if not S:
            skipped.append({"sym": s, "tier": _pub_tier(tier_of.get(s)), "why": "no spot price"})
            continue
        try:
            row, doc = build_name(s, by_sym[s], S, ctx)
        except Exception as e:                        # noqa: BLE001 — one bad name must not cost the rest
            skipped.append({"sym": s, "tier": _pub_tier(tier_of.get(s)), "why": f"build error: {e.__class__.__name__}: {e}"})
            continue
        rows.append(row)
        docs[s] = doc
    if not rows:
        print(f"build_options_desk: no name could be built from the {day} chain — odesk/ left as it was")
        for k in skipped:
            print(f"  skipped {k['sym']}: {k['why']}")
        return 1

    rows.sort(key=lambda r: (-r["score"], r["sym"]))
    built = {r["sym"] for r in rows}
    tiers = {t: [r["sym"] for r in rows if r["tier"] == t] for t in PUBLIC_TIERS}
    index = {"as_of": day, "built_at": dt.datetime.now().isoformat(timespec="seconds"), "chain_date": day,
             "r": R_PCT, "n_names": len(rows), "tiers": tiers, "chain_src": chain_src, "method": METHOD,
             "skipped": skipped, "names": rows}

    sizes = {}
    for s, doc in docs.items():
        sizes[s] = len(_dumps(doc).encode("utf-8")) if dry else write_json(OUT / file_name(s), doc)
    idx_size = len(_dumps(index).encode("utf-8"))
    if not dry and not quick:
        idx_size = write_json(OUT / "index.json", index)
        # holdings: localhost only (build_public.sh excludes this file); never a field of index.json or <SYM>.json
        write_json(OUT / "_local.json", {"as_of": day, "held": sorted(s for s in held if s in built),
                                         "note": "localhost only — build_public.sh excludes this file"})
    coverage(index, docs, sizes, idx_size, dry, quick, time.time() - t0)
    return 0


def coverage(index, docs, sizes, idx_size, dry, quick, secs):
    rows = index["names"]
    n_exp = [r["n_exp"] for r in rows]
    n_q = [r["n_quotes"] for r in rows]
    nodes = [v for d in docs.values() for row in d["surface"]["iv"] for v in row]
    null_share = (sum(v is None for v in nodes) / len(nodes)) if nodes else None
    kb = sorted((v / 1024, s) for s, v in sizes.items())
    mode = "DRY (nothing written)" if dry else ("quick run (index.json untouched)" if quick else "written")
    print(f"build_options_desk {index['chain_date']} [{mode}] in {secs:.1f}s — chain: {index['chain_src']}")
    print(f"  names built {len(rows)} / {len(rows) + len(index['skipped'])}; skipped {len(index['skipped'])}"
          + "".join(f"\n    - {k['sym']} ({k['tier']}): {k['why']}" for k in index["skipped"]))
    print(f"  median n_exp {np.median(n_exp):.0f} (min {min(n_exp)}, max {max(n_exp)}) · median n_quotes "
          f"{np.median(n_q):.0f} (min {min(n_q)}, max {max(n_q)})")
    print(f"  surface: {sum(r['surface_ok'] for r in rows)}/{len(rows)} surface_ok · null nodes "
          + (f"{null_share * 100:.1f}% of {len(nodes)}" if null_share is not None else "n/a"))
    print(f"  liquidity {dict(pd.Series([r['liquidity'] for r in rows]).value_counts())} · vol_state "
          f"{dict(pd.Series([r['vol_state'] for r in rows]).value_counts())} · best set "
          f"{sum(r['best'] is not None for r in rows)}")
    if kb:
        print(f"  files: index {idx_size / 1024:.1f} KB · per-name min {kb[0][0]:.1f} KB ({kb[0][1]}) · median "
              f"{np.median([k for k, _ in kb]):.1f} KB · max {kb[-1][0]:.1f} KB ({kb[-1][1]}) · trimmed "
              f"{sum(1 for d in docs.values() if d.get('trimmed'))}")
    top = ", ".join(f"{r['sym']} {r['score']}" for r in rows[:8])
    print(f"  top scores: {top}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build web/data/odesk/ (Options Desk) from files on disk.")
    ap.add_argument("--symbols", help="comma list: build only these per-name files (index.json untouched)")
    ap.add_argument("--dry", action="store_true", help="print coverage only; write nothing")
    ap.add_argument("--date", help="chain date YYYY-MM-DD (default: the latest banked chain)")
    a = ap.parse_args(argv)
    syms = [s.strip() for s in a.symbols.split(",") if s.strip()] if a.symbols else None
    return build(day=a.date, symbols=syms, dry=a.dry)


if __name__ == "__main__":
    sys.exit(main())
