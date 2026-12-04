#!/usr/bin/env python3
"""M-005 — export the live Options Picks as a ranked outputs.csv for the model hub.

Run from the dashboard root:   python3 models/M-005/export_outputs.py

Reads  web/data/options_picks.json  (the engine's own feed; no network, no chain calls)
       web/data/options.json        (optional: the current M-004 tag for the underlying)
Writes models/M-005/outputs.csv     one row per LIVE pick, ranked
       models/M-005/outputs_meta.json  {"as_of": ...} — the hub's snapshot stamp

Ranking replicates engine_options_picks.conviction(): measured regime edge first
(cheap = how far below the audited 10th IV percentile; rich = VRP above the audited
8-point line, capped at 1.0), then the breakeven-vs-typical-move tie-break, never R:R.
`screen` is true for every exported pick — the engine has already applied its gates,
one-per-sector rule and 10-session cooldown, so what it publishes IS the screen.

Exits 0 whatever happens: a missing feed writes nothing and says so in one line.
"""
import csv
import json
import os
import sys

CHEAP_PCTILE = 10.0          # engine_options_picks.CHEAP_PCTILE
RICH_VRP = 8.0               # engine_options_picks.RICH_VRP
HERE = os.path.dirname(os.path.abspath(__file__))
OUT_CSV = os.path.join(HERE, "outputs.csv")
OUT_META = os.path.join(HERE, "outputs_meta.json")

COLS = ["symbol", "name", "sector", "as_of", "conviction", "screen", "thesis",
        "structure", "vol_regime", "direction", "expiry", "dte", "strikes", "cost",
        "debit_credit", "breakeven", "px_src", "max_profit", "max_loss", "rr",
        "be_move_ratio", "iv_pctile", "vrp", "wing_edge", "gex_regime", "tag_now",
        "verdict", "ret_pct", "sessions_since"]


def conviction(p):
    """engine_options_picks.conviction() collapsed to one sortable number."""
    edge = 0.0
    ivp, vrp = p.get("iv_pctile"), p.get("vrp")
    if p.get("vol_regime") == "cheap" and ivp is not None:
        edge = (CHEAP_PCTILE - ivp) / CHEAP_PCTILE
    elif p.get("vol_regime") == "rich" and vrp is not None:
        edge = min((vrp - RICH_VRP) / 10.0, 1.0)
    bmr = p.get("be_move_ratio")
    return round(edge - 1e-4 * (bmr if bmr is not None else 9.9), 6)


def strikes_text(legs):
    out = []
    for lg in legs or []:
        k = lg.get("strike")
        k = int(k) if isinstance(k, (int, float)) and float(k).is_integer() else k
        out.append(f"{lg.get('side')} {k}{lg.get('right')}")
    return " / ".join(out)


def main():
    root = os.getcwd()
    src = os.path.join(root, "web", "data", "options_picks.json")
    if not os.path.exists(src):
        print(f"M-005 export: {src} not found — no outputs written")
        return 0
    try:
        feed = json.load(open(src))
    except Exception as e:
        print(f"M-005 export: could not read options_picks.json ({e}) — no outputs written")
        return 0

    tags = {}
    opt = os.path.join(root, "web", "data", "options.json")
    if os.path.exists(opt):
        try:
            tags = {r["symbol"]: r.get("strategy") for r in json.load(open(opt)).get("rows", [])}
        except Exception:
            tags = {}

    rows = []
    for p in feed.get("rows", []):
        if p.get("expired"):
            continue
        stance = "sell_premium" if p.get("debit_credit") == "credit" else "long_premium"
        structure = p.get("strategy")
        rows.append({
            "symbol": p.get("symbol"), "name": p.get("name"), "sector": p.get("sector"),
            "as_of": p.get("as_of"), "conviction": conviction(p), "screen": True,
            "thesis": f"{structure} · {p.get('vol_regime')} vol · {stance}",
            "structure": structure, "vol_regime": p.get("vol_regime"),
            "direction": p.get("direction"), "expiry": p.get("exp_date"), "dte": p.get("exp_dte"),
            "strikes": strikes_text(p.get("legs")), "cost": p.get("net"),
            "debit_credit": p.get("debit_credit"),
            "breakeven": " / ".join(str(b) for b in (p.get("breakevens") or [])),
            "px_src": p.get("px_src"), "max_profit": p.get("max_profit"),
            "max_loss": p.get("max_loss"), "rr": p.get("rr"),
            "be_move_ratio": p.get("be_move_ratio"), "iv_pctile": p.get("iv_pctile"),
            "vrp": p.get("vrp"), "wing_edge": p.get("wing_edge"),
            "gex_regime": p.get("gex_regime"), "tag_now": tags.get(p.get("symbol")),
            "verdict": p.get("verdict"), "ret_pct": p.get("ret_pct"),
            "sessions_since": p.get("sessions_since")})

    rows.sort(key=lambda r: r["conviction"], reverse=True)
    with open(OUT_CSV, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows)
    as_of = feed.get("as_of") or (max((r["as_of"] for r in rows if r["as_of"]), default=None))
    json.dump({"as_of": as_of, "n_live": len(rows), "n_feed": len(feed.get("rows", []))},
              open(OUT_META, "w"))
    print(f"M-005 export: {len(rows)} live picks -> models/M-005/outputs.csv (as_of {as_of})")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:                                    # never break run_all
        print(f"M-005 export: failed ({e}) — no outputs written")
        sys.exit(0)
