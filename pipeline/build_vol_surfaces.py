#!/usr/bin/env python3
"""build_vol_surfaces.py — implied-vol surfaces per US name -> web/data/vol_surfaces.json.

Source: the surface-grade chain data/surface_chains/<session>.parquet (TradingView, every listed
strike on 6-8 expiries; pipeline/engine_surface_chains.py). A name falls back to the IBKR walk's
data/chain_history/<same session>.parquet (src "ibkr") when TradingView has no usable expiry for it
or fewer than the walk. With no surface chain banked at all, the newest chain_history day is used.

Schema = web/lab3d/data/vol_surfaces.json (state/briefs/lab3d-lab.md, Data 1) plus `src`,
`coverage` and `method` at the top and `src` per name:
  {"as_of", "prev_as_of", "m": [0.70 .. 1.30], "src", "coverage": {...}, "method",
   "names": {SYM: {"spot", "dte": [...], "expiry": [...], "iv": [[13 per expiry, % 1dp | null]],
                   "chg": [[IV pts vs prev_as_of, same expiry and node | null]],
                   "pts": [[m 3dp, dte, iv% 1dp], ...], "src": "tv" | "ibkr",
                   "read": {"atm30", "put10", "call10", "term", "n_quotes"}}}}

Cleaning (the lab's rules, copied from pipeline/build_lab3d.py so production does not import a
localhost prototype; tests/test_build_vol_surfaces.py checks the two stay identical):
OTM only (put K<S, call K>S; the strike nearest spot averages put and call), dte >= 3,
0.02 < iv < 3.0, drop a quote > 4 MADs from its expiry's fitted quadratic smile in log(K/S)
(MAD floor 1.5 IV pts), keep expiries with >= 4 clean quotes. Grid nodes interpolate linearly in
log(m) between quoted strikes only; a node more than half a step outside the quoted range is
null. Never extrapolated, never smoothed across expiries.
prev_as_of = the 5th earlier banked file of the same source (else the earliest earlier one);
chg only where both days have the node.

Usage: python3 pipeline/build_vol_surfaces.py [--out PATH] [--source tv|ibkr|auto] [--dry-run]
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import sys
import time

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TV_DIR = os.path.join(ROOT, "data", "surface_chains")
IB_DIR = os.path.join(ROOT, "data", "chain_history")
OUT = os.path.join(ROOT, "web", "data", "vol_surfaces.json")
M_GRID = [round(0.70 + 0.05 * i, 2) for i in range(13)]       # 0.70 .. 1.30
HALF = 0.025                                                   # half a grid step in m
PTS_NODES = [round(0.675 + 0.025 * i, 3) for i in range(27)]   # pts thinning: nearest quote per 2.5% node
MAX_BYTES = 3_000_000
COLS = ["symbol", "expiry", "dte", "strike", "right", "iv", "spot", "iv_src"]

METHOD = (
    "Implied volatility by strike / spot (m) and days to expiry, from closing option quotes. "
    "Source 'tv': TradingView's OPRA chain (15-minute delayed, settled after the close), every "
    "listed strike on 6-8 expiries (nearest >= 7 days, monthlies to ~100 days, then ~6 / 9 / 12 "
    "months); each contract's IV is solved from its bid/ask mid against the expiry's put-call-"
    "parity forward and needs a two-sided market. Source 'ibkr': the IB Gateway walk's sampled "
    "chain (IVs largely from last-trade prices), used only where it kept more usable expiries. Out-of-the-money quotes only (puts below "
    "spot, calls above, both averaged at the money); quotes more than 4 MADs off the expiry's "
    "fitted smile are dropped; grid values are linear between quoted strikes, never extrapolated "
    "or smoothed across expiries. atm30 = ATM IV at 30 days (linear in sqrt(days) between the "
    "bracketing expiries); put10 / call10 = IV at 0.90 / 1.10 minus atm30; term = longest minus "
    "shortest expiry ATM IV. chg = IV points versus prev_as_of on the same expiry and node."
)


def _r(v, n=1):
    return None if v is None or not np.isfinite(v) else round(float(v), n)


# ---------------------------------------------------------------- cleaning (= build_lab3d.py)
def _clean_chain(df):
    """OTM quotes per (symbol, expiry): put K<S, call K>S, average put+call at the strike nearest spot."""
    d = df[(df["dte"] >= 3) & (df["iv"] > 0.02) & (df["iv"] < 3.0) & df["spot"].gt(0) & df["strike"].gt(0)].copy()
    d["dte"] = d["dte"].astype(int)
    d["iv_src"] = d["iv_src"].fillna("chain").astype(str)
    out = []
    for (sym, exp), g in d.groupby(["symbol", "expiry"], sort=False):
        S = float(g["spot"].iloc[0])
        ks = np.sort(g["strike"].unique())
        katm = ks[np.argmin(np.abs(ks - S))]
        rows = []
        for k, gk in g.groupby("strike"):
            if k == katm:
                iv = gk["iv"].mean()
                src = "/".join(sorted(set(gk["iv_src"])))
            elif k < S:
                p = gk[gk["right"] == "P"]
                if p.empty:
                    continue
                iv, src = p["iv"].mean(), "/".join(sorted(set(p["iv_src"])))
            else:
                c = gk[gk["right"] == "C"]
                if c.empty:
                    continue
                iv, src = c["iv"].mean(), "/".join(sorted(set(c["iv_src"])))
            rows.append((float(k), float(iv), src))
        if not rows:
            continue
        iv = np.array([r[1] for r in rows])
        x = np.log(np.array([r[0] for r in rows]) / S)
        res = iv - np.polyval(np.polyfit(x, iv, 2), x) if len(iv) >= 5 else iv - np.median(iv)
        res = res - np.median(res)
        keep = np.abs(res) <= 4 * max(np.median(np.abs(res)), 0.015)
        rows = [r for r, k in zip(rows, keep) if k]
        if len(rows) < 4:
            continue
        for k, v, src in rows:
            out.append((sym, exp, int(g["dte"].iloc[0]), S, k, v, src))
    return pd.DataFrame(out, columns=["symbol", "expiry", "dte", "spot", "strike", "iv", "src"])


def _interp_row(ms, ivs):
    """IV on M_GRID by linear interpolation in log(m) between quoted strikes only. A node within half a grid
    step outside the quoted range takes the edge quote; further out = None (never extrapolated)."""
    order = np.argsort(ms)
    ms, ivs = np.asarray(ms)[order], np.asarray(ivs)[order]
    lx = np.log(ms)
    lo, hi = ms[0], ms[-1]
    row = []
    for m in M_GRID:
        if m < lo - HALF - 1e-9 or m > hi + HALF + 1e-9:
            row.append(None)
        elif m <= lo:
            row.append(float(ivs[0]))
        elif m >= hi:
            row.append(float(ivs[-1]))
        else:
            row.append(float(np.interp(math.log(m), lx, ivs)))
    return row


def _at30(dtes, rows, mi):
    """IV at grid column mi interpolated to 30 DTE, linear in sqrt(DTE) between the bracketing expiries that
    have a value there; None if 30 DTE is not bracketed."""
    pairs = [(d, r[mi]) for d, r in zip(dtes, rows) if r[mi] is not None]
    below = [p for p in pairs if p[0] <= 30]
    above = [p for p in pairs if p[0] >= 30]
    if not below or not above:
        return None
    (d0, v0), (d1, v1) = below[-1], above[0]
    if d0 == d1:
        return v0
    t = (math.sqrt(30) - math.sqrt(d0)) / (math.sqrt(d1) - math.sqrt(d0))
    return v0 + (v1 - v0) * t


# ---------------------------------------------------------------- surfaces
def _thin_pts(ms, ivs, dte):
    """[m, dte, iv%] for quotes inside the grid; at most one per 2.5% node (the nearest quote)."""
    inside = [(float(m), float(v)) for m, v in zip(ms, ivs) if M_GRID[0] - HALF <= m <= M_GRID[-1] + HALF]
    if len(inside) > len(PTS_NODES):
        picked = {}
        for node in PTS_NODES:
            j = min(range(len(inside)), key=lambda i: abs(inside[i][0] - node))
            picked[j] = inside[j]
        inside = [picked[j] for j in sorted(picked)]
    return [[round(m, 3), int(dte), round(v * 100, 1)] for m, v in sorted(inside)]


def surfaces(df: pd.DataFrame) -> dict:
    """Chain rows -> {symbol: {spot, expiry, dte, iv rows, pts, n_quotes}}."""
    if df is None or df.empty:
        return {}
    c = _clean_chain(df)
    c["m"] = c["strike"] / c["spot"]
    res = {}
    for sym, g in c.groupby("symbol"):
        exps = sorted(g["expiry"].unique())
        rows, dtes, pts, nq = [], [], [], []
        for e in exps:
            ge = g[g["expiry"] == e]
            dte = int(ge["dte"].iloc[0])
            rows.append(_interp_row(ge["m"].values, ge["iv"].values * 100))
            dtes.append(dte)
            nq.append(int(len(ge)))
            pts += _thin_pts(ge["m"].values, ge["iv"].values, dte)
        res[sym] = dict(spot=float(g["spot"].iloc[0]), expiry=[str(e) for e in exps], dte=dtes, iv=rows,
                        pts=pts, n_quotes=int(len(g)), nq_exp=nq)
    return res


def _files(d):
    return sorted(glob.glob(os.path.join(d, "20??-??-??.parquet")))


def _prev_of(files, cur):
    earlier = [f for f in files if os.path.basename(f) < os.path.basename(cur)]
    if not earlier:
        return None
    return earlier[-5] if len(earlier) >= 5 else earlier[0]


def _read(path):
    if not path or not os.path.exists(path):
        return None
    d = pd.read_parquet(path, columns=COLS)
    d["expiry"] = d["expiry"].astype(str)
    return d


def _day(path):
    return os.path.basename(path)[:10] if path else None


def build(source="auto", tv_dir=TV_DIR, ib_dir=IB_DIR):
    tv_files, ib_files = _files(tv_dir), _files(ib_dir)
    use_tv = source in ("auto", "tv") and tv_files
    if source == "tv" and not tv_files:
        raise SystemExit("no surface chain banked (data/surface_chains/*.parquet)")
    if use_tv:
        cur_tv = tv_files[-1]
        as_of = _day(cur_tv)
        prev_tv = _prev_of(tv_files, cur_tv)
        cur_ib = os.path.join(ib_dir, f"{as_of}.parquet") if source == "auto" else None
        prev_as_of = _day(prev_tv)
        prev_ib = os.path.join(ib_dir, f"{prev_as_of}.parquet") if (cur_ib and prev_as_of) else None
    else:
        if not ib_files:
            raise SystemExit("no chain banked at all")
        cur_tv = prev_tv = None
        cur_ib = ib_files[-1]
        as_of = _day(cur_ib)
        prev_ib = _prev_of(ib_files, cur_ib)
        prev_as_of = _day(prev_ib)
    tv_cur, tv_prev = surfaces(_read(cur_tv)), surfaces(_read(prev_tv))
    ib_cur, ib_prev = surfaces(_read(cur_ib)), surfaces(_read(prev_ib))
    i90, i100, i110 = M_GRID.index(0.9), M_GRID.index(1.0), M_GRID.index(1.1)
    names, nq_exp = {}, {}
    for sym in sorted(set(tv_cur) | set(ib_cur)):
        # TradingView wins unless the IBKR walk kept MORE usable expiries for this name (thin / very
        # high-IV names whose TV markets fail the two-sided gate; measured 2026-10-20: MARS, CIFR).
        if sym in tv_cur and (sym not in ib_cur or len(tv_cur[sym]["dte"]) >= len(ib_cur[sym]["dte"])):
            s, p, src = tv_cur[sym], tv_prev.get(sym), "tv"
        else:
            s, p, src = ib_cur[sym], ib_prev.get(sym), "ibkr"
        nq_exp[sym] = s["nq_exp"]
        pmap = dict(zip(p["expiry"], p["iv"])) if p else {}
        chg = []
        for e, row in zip(s["expiry"], s["iv"]):
            pr = pmap.get(e)
            chg.append([_r(a - b) if (pr is not None and a is not None and b is not None) else None
                        for a, b in zip(row, pr or [None] * len(row))])
        atm = _at30(s["dte"], s["iv"], i100)
        p90, c110 = _at30(s["dte"], s["iv"], i90), _at30(s["dte"], s["iv"], i110)
        atm_rows = [(d, r[i100]) for d, r in zip(s["dte"], s["iv"]) if r[i100] is not None]
        term = atm_rows[-1][1] - atm_rows[0][1] if len(atm_rows) >= 2 else None
        names[sym] = {
            "spot": round(s["spot"], 4), "dte": s["dte"], "expiry": s["expiry"],
            "iv": [[_r(v) for v in r] for r in s["iv"]], "chg": chg, "pts": s["pts"], "src": src,
            "read": {"atm30": _r(atm), "put10": _r(p90 - atm) if (p90 is not None and atm is not None) else None,
                     "call10": _r(c110 - atm) if (c110 is not None and atm is not None) else None,
                     "term": _r(term), "n_quotes": s["n_quotes"]},
        }
    cov = coverage(names, nq_exp)
    srcs = {n["src"] for n in names.values()}
    top_src = "+".join(x for x in ("tv", "ibkr") if x in srcs) or "none"
    return {"as_of": as_of, "prev_as_of": prev_as_of, "m": M_GRID, "src": top_src, "coverage": cov,
            "method": METHOD, "names": names}


def coverage(names: dict, nq_exp: dict | None = None) -> dict:
    if not names:
        return {"names": 0}
    nq_exp = nq_exp or {}
    grade = [sum(q >= 10 for q in nq_exp.get(s, [])) for s in names]
    ne = [len(n["dte"]) for n in names.values()]
    nq = [n["read"]["n_quotes"] for n in names.values()]
    nodes = sum(len(n["iv"]) * len(M_GRID) for n in names.values())
    nulls = sum(v is None for n in names.values() for r in n["iv"] for v in r)
    cn = sum(v is None for n in names.values() for r in n["chg"] for v in r)
    # a fixed reference grid: 13 nodes x 6 expiries per name; empty = no expiry or a null node
    ref = sum(sum(v is not None for v in r) for n in names.values() for r in n["iv"][:6])
    return {"names": len(names), "names_tv": sum(n["src"] == "tv" for n in names.values()),
            "names_ibkr": sum(n["src"] == "ibkr" for n in names.values()),
            "median_expiries": float(np.median(ne)), "median_quotes": float(np.median(nq)),
            "names_ge6_expiries": int(sum(x >= 6 for x in ne)),
            "names_ge6_expiries_10q": int(sum(x >= 6 for x in grade)),
            "median_expiries_10q": float(np.median(grade)) if grade else 0.0,
            "null_node_share": round(nulls / max(1, nodes), 3),
            "empty_ref_grid_share": round(1 - ref / (len(names) * 6 * len(M_GRID)), 3),
            "null_chg_share": round(cn / max(1, nodes), 3),
            "atm30_present": sum(n["read"]["atm30"] is not None for n in names.values())}


def write(obj, out=OUT):
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, separators=(",", ":"), allow_nan=False)
    size = os.path.getsize(tmp)
    if size > MAX_BYTES:
        os.unlink(tmp)
        raise SystemExit(f"vol_surfaces.json would be {size / 1e6:.2f} MB > {MAX_BYTES / 1e6:.1f} MB cap — not written")
    os.replace(tmp, out)
    return size


def inputs(source="auto", tv_dir=TV_DIR, ib_dir=IB_DIR):
    """The files build() reads for the CURRENT day (prev days never change once written)."""
    tv_files, ib_files = _files(tv_dir), _files(ib_dir)
    if source in ("auto", "tv") and tv_files:
        cur = [tv_files[-1]]
        if source == "auto":
            cur.append(os.path.join(ib_dir, os.path.basename(tv_files[-1])))
        return [f for f in cur if os.path.exists(f)]
    return ib_files[-1:]


def up_to_date(out, source="auto", tv_dir=TV_DIR, ib_dir=IB_DIR) -> bool:
    """True when `out` is newer than every current input and than this script (ladder rungs
    re-run the step; an unchanged input costs no rebuild)."""
    if not os.path.exists(out):
        return False
    t = os.path.getmtime(out)
    deps = inputs(source, tv_dir, ib_dir) + [os.path.abspath(__file__)]
    return all(os.path.getmtime(f) < t for f in deps)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--source", choices=("auto", "tv", "ibkr"), default="auto")
    ap.add_argument("--dry-run", action="store_true", help="print coverage, write nothing")
    ap.add_argument("--force", action="store_true", help="rebuild even when no input changed")
    a = ap.parse_args(argv)
    t0 = time.time()
    if not a.dry_run and not a.force and up_to_date(a.out, a.source):
        print(f"vol_surfaces: {os.path.relpath(a.out, ROOT)} is newer than its inputs — nothing to rebuild")
        return 0
    obj = build(a.source)
    c = obj["coverage"]
    msg = (f"vol_surfaces: {c.get('names', 0)} names (tv {c.get('names_tv', 0)}, ibkr {c.get('names_ibkr', 0)}) "
           f"as_of {obj['as_of']} vs {obj['prev_as_of']}; median {c.get('median_expiries')} expiries / "
           f"{c.get('median_quotes')} quotes; >=6 expiries {c.get('names_ge6_expiries')} "
           f"(with >=10 quotes each {c.get('names_ge6_expiries_10q')}); null nodes "
           f"{c.get('null_node_share')}; empty 13x6 grid {c.get('empty_ref_grid_share')}; atm30 {c.get('atm30_present')}")
    if a.dry_run:
        print(msg + f" (dry run, {time.time() - t0:.1f}s)")
        return 0
    size = write(obj, a.out)
    print(msg + f"; wrote {os.path.relpath(a.out, ROOT)} ({size / 1024:.0f} KB) in {time.time() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
