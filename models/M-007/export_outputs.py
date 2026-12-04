#!/usr/bin/env python3
"""M-007 outputs exporter — wing pricing SHAPE x VOL, ranked.

Run from the dashboard root:  python3 models/M-007/export_outputs.py
Reads   web/data/options_wings.json   (written by pipeline/engine_options_wings.py)
Writes  models/M-007/outputs.csv      (read by the MRM engine's build_outputs)

Ranking is wing_edge descending, but two families of row are REMOVED rather than
ranked low, because for them the ratio is arithmetic and not a pricing read:

  deal_pinned   price frozen at an announced takeout — the forward distribution is a
                step function, not a diffusion, so the 3y SHAPE window describes a
                regime that no longer exists (engine_options_wings.deal_pinned).
  drift_driven  fat up-wing with a thin down-wing (shape_up20 >= 1.5 and
                shape_dn20 < 1.0) — a stock that trended, not a fat tail. The engine
                labels this only when the liquidity gate has not already fired, so
                the same rule is re-applied here to rows tagged `untradeable`,
                otherwise a drift name outranks every genuine one.

`screen` is the engine's own verdict == "wing_cheap": wing_edge >= 1.5 AFTER the
liquidity gate (OI >= 5000, ATM spread <= 12%) and the earnings-inside gate.
This is a PRICING diagnostic, never a sizing signal.
"""
import csv
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SRC = os.path.join(ROOT, "web", "data", "options_wings.json")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "outputs.csv")

COLS = ["symbol", "name", "sector", "wing_edge", "screen", "thesis", "as_of",
        "verdict", "shape_up20", "shape_dn20", "wing_sym", "vol_factor",
        "iv30", "rv20", "near_dte", "horizon", "n_obs", "wing_strike",
        "wing_strike_pct", "oi_total", "atm_spread_pct", "days_to_earnings"]

DRIFT_UP_MIN = 1.5      # engine_options_wings.verdict()
DRIFT_DN_MAX = 1.0


def wing_note(row):
    """The up/down wing sentence — wing_sym = shape_dn20 / shape_up20 at 2sd."""
    s = row.get("wing_sym")
    if s is None:
        return "one-sided read (no wing symmetry)"
    if s >= 1.25:
        return f"down wing fatter (sym {s:.2f})"
    if s <= 0.80:
        return f"up wing fatter — drift risk (sym {s:.2f})"
    return f"wings balanced (sym {s:.2f})"


def main():
    try:
        d = json.load(open(SRC))
    except Exception as e:
        print(f"M-007: no outputs — could not read web/data/options_wings.json ({e})")
        return 0
    rows = d.get("rows") or []
    as_of = d.get("as_of") or ""
    keep = []
    for r in rows:
        v = r.get("verdict")
        if v in ("deal_pinned", "drift_driven"):
            continue
        up, dn = r.get("shape_up20"), r.get("shape_dn20")
        if up is not None and dn is not None and up >= DRIFT_UP_MIN and dn < DRIFT_DN_MAX:
            continue                              # drift, whichever label fired first
        if r.get("wing_edge") is None:
            continue
        o = {k: r.get(k) for k in COLS if k in r}
        o["symbol"] = r.get("symbol")
        o["as_of"] = as_of
        o["screen"] = (v == "wing_cheap")
        o["thesis"] = (f"SHAPE {r.get('shape_up20')} x VOL {r.get('vol_factor')} "
                       f"· {wing_note(r)}")
        keep.append(o)
    keep.sort(key=lambda r: -(r.get("wing_edge") or 0))
    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
        w.writeheader()
        for r in keep:
            w.writerow(r)
    n_scr = sum(1 for r in keep if r["screen"])
    print(f"M-007: {len(keep)} rows ({len(rows)} before deal/drift exclusions), "
          f"{n_scr} wing_cheap, as_of {as_of} -> models/M-007/outputs.csv")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:                        # never break the nightly runner
        print(f"M-007: exporter failed softly ({e})")
        sys.exit(0)
