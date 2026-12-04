#!/usr/bin/env python3
"""M-008 outputs exporter — Strategy Board, best template per symbol.

Run from the dashboard root:  python3 models/M-008/export_outputs.py
Reads   web/data/options_strategies.json (pipeline/engine_options_strategies.py)
Writes  models/M-008/outputs.csv

The board ships up to 8 structure x expiry rows per symbol. The MRM outputs view is a
per-name shortlist, so this collapses to ONE row per symbol: the highest edge_pp among
rows that (a) carry an edge at all and (b) cleared the n_eff >= 40 evidence gate, so a
far/leaps row whose empirical probability rests on 1-4 independent windows can never
represent a name. Ranking is edge_pp = P_emp - P_model in percentage points.

`screen` is the engine's liquidity gate (options_structures.liquidity_verdict): every
leg OI >= 250, short-leg OI >= 1000, widest leg spread <= 15% of mid. A row that fails
is exported but flagged False, never silently rescored.

NOT VALIDATED: entry is today's price, exit is modelled at expiry intrinsic, and no
forward P&L test of any structure exists.
"""
import csv
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SRC = os.path.join(ROOT, "web", "data", "options_strategies.json")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "outputs.csv")

COLS = ["symbol", "name", "sector", "edge_pp", "screen", "thesis", "as_of",
        "structure", "bucket", "dte", "expiry", "direction", "p_emp", "p_model",
        "n_eff", "sd_ratio", "ev_lot", "ev_on_risk", "net_cost", "max_loss",
        "max_profit", "credit", "theta_on_risk", "vega_on_risk", "gate", "close"]

MIN_N_EFF = 40          # engine_options_strategies.MIN_N_EFF


def main():
    try:
        d = json.load(open(SRC))
    except Exception as e:
        print(f"M-008: no outputs — could not read web/data/options_strategies.json ({e})")
        return 0
    rows = d.get("rows") or []
    as_of = d.get("as_of") or ""
    best = {}
    for r in rows:
        e = r.get("edge_pp")
        if e is None or r.get("thin_history") or not r.get("evidenced"):
            continue
        ne = r.get("n_eff")
        if ne is not None and ne < MIN_N_EFF:
            continue
        sym = r.get("symbol")
        if sym is None:
            continue
        cur = best.get(sym)
        if cur is None or e > (cur.get("edge_pp") or -99):
            best[sym] = r
    keep = []
    for sym, r in best.items():
        o = {k: r.get(k) for k in COLS if k in r}
        o["symbol"] = sym
        o["as_of"] = as_of
        o["screen"] = bool(r.get("tradeable"))
        o["thesis"] = (f"{r.get('structure')} {r.get('bucket')} "
                       f"· P_emp {r.get('p_emp')} vs P_model {r.get('p_model')}")
        keep.append(o)
    keep.sort(key=lambda r: -(r.get("edge_pp") or -99))
    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
        w.writeheader()
        for r in keep:
            w.writerow(r)
    n_scr = sum(1 for r in keep if r["screen"])
    print(f"M-008: {len(keep)} symbols (best template each, from {len(rows)} board rows), "
          f"{n_scr} pass the liquidity gate, as_of {as_of} -> models/M-008/outputs.csv")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"M-008: exporter failed softly ({e})")
        sys.exit(0)
