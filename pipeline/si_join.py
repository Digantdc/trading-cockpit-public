"""FINRA short interest onto the Markets tape (rotation.json) -- lane C1, 2026-10-13.

engine_rotation.py calls attach() on its final records just before the write.
Four keys on United States rows, ABSENT (not null) everywhere else and wherever
a value is missing: app.js isNil() reads a missing key exactly as a null, and
~13k non-US rows x four nulls would cost ~0.75 MB for nothing (the engine's
beta block drops its nulls for the same reason).

  si_pct     short shares / shares outstanding x 100, 2 dp. swing.json's
             definition, same arithmetic and rounding (engine_swing.py main(),
             "Short interest" block). The denominator is TradingView's
             total_shares_outstanding_current fetched alongside the FINRA file
             (fetch_short_interest.py), i.e. shares OUTSTANDING, not free float.
  si_dtc     short shares / the row's ADV20, 1 dp. The engine parks the
             unrounded common.avg_vol_val() figure on each record as `_avv` --
             the number engine_swing divides by -- so both tabs print the same
             value for the same symbol. Falls back to the published avg_vol20.
  si_decile  1..10 by si_dtc, 10 = most days to cover. CUT POINTS are set on
             the US rows that clear the tape's default liquidity gate
             (avg_val20 >= $50M/day: app.js DEFAULT_VAL, and the floor
             engine_picks screens US at) whose reading is from the newest
             settlement in the file. Every US row with an si_dtc is then placed
             against those cuts, so a name under the gate reads "this deep into
             the liquid tape's distribution" instead of going blank. Ranked on
             the PUBLISHED (1 dp) si_dtc, so a sort on Days Cvr and a sort on the
             decile never disagree; a value sitting on a cut takes the lower
             decile (bins are (lo, hi]).
  si_date    the FINRA settlement date the reading describes (YYYY-MM-DD),
             ~8 business days before FINRA published it.

Evidence (facts registry si_dtc_decile_underperformance; SHORT_INTEREST_ASSESSMENT.md):
days-to-cover decile spread D10 - D1 = -1.19% 21-session alpha vs SPY, t -11.16,
monotonic, negative 5 of 6 years, holds above $50M/day. The LEVEL informs; the
change in SI is noise (t -1.1) and is deliberately not carried onto this tape.

attach() computes everything before touching a record, so an exception leaves
the records exactly as they came in -- the engine ships the tape without the
four keys rather than a half-join.
"""
from pathlib import Path

import numpy as np
import pandas as pd

import config

PATH = config.DATA_DIR / "short_interest.parquet"
US_REGION = "United States"
GATE_USD = 50e6          # app.js DEFAULT_VAL; engine_picks MARKETS["US"]["min_val"]
MIN_RANKED = 100         # fewer gated readings than this -> no deciles at all
COLS = ("si_pct", "si_dtc", "si_decile", "si_date")
ADV_KEY = "_avv"         # unrounded ADV20 scratch key set by engine_rotation


def _num(x):
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return f if np.isfinite(f) else None


def _rnd(x, nd):
    """common.rnd(), restated so this module stays import-light."""
    f = _num(x)
    return round(f, nd) if f is not None else None


def load(path=None):
    """symbol -> (si, shares_out | None, settle 'YYYY-MM-DD') at each symbol's
    LATEST settlement. Empty dict when the file is absent."""
    p = Path(path) if path is not None else PATH
    if not p.exists():
        return {}
    d = pd.read_parquet(p, columns=["symbol", "si", "shares_out", "settle"])
    d = d.dropna(subset=["symbol", "si", "settle"]).copy()
    d["settle"] = d["settle"].astype(str).str[:10]
    d = d.sort_values(["symbol", "settle"]).drop_duplicates("symbol", keep="last")
    return {s: (float(si), _num(so), st)
            for s, si, so, st in zip(d["symbol"], d["si"], d["shares_out"], d["settle"])}


def measures(si, shares_out, avv):
    """(si_pct, si_dtc), unrounded -- engine_swing's arithmetic exactly."""
    si_pct = si / shares_out * 100 if shares_out and shares_out > 0 else None
    si_dtc = si / avv if avv and avv > 0 else None
    return si_pct, si_dtc


def decile_cuts(values, min_n=MIN_RANKED):
    """Nine inner cut points (10th..90th percentile), or None when the
    population is under min_n."""
    v = np.asarray([x for x in values if x is not None], dtype=float)
    if len(v) < min_n:
        return None
    return [float(q) for q in np.quantile(v, np.arange(1, 10) / 10.0)]


def decile_of(x, cuts):
    """1..10 against nine ascending cuts; a value ON a cut takes the lower decile."""
    return int(np.searchsorted(np.asarray(cuts, dtype=float), x, side="left")) + 1


def attach(records, si_map=None, gate=GATE_USD, min_n=MIN_RANKED):
    """Add si_pct / si_dtc / si_decile / si_date to the US records IN PLACE and
    return a summary (rotation.json writes it as `si_deciles`). The scratch
    ADV_KEY is read, never removed -- the caller pops it."""
    if si_map is None:
        si_map = load()
    newest = max((v[2] for v in si_map.values()), default=None)

    # phase 1 -- compute; nothing below touches a record until phase 2
    upd, n_us, n_pct = {}, 0, 0
    pool = []                     # published si_dtc of the gated, newest-settlement rows
    for i, rec in enumerate(records):
        if rec.get("region") != US_REGION:
            continue
        n_us += 1
        hit = si_map.get(rec.get("symbol"))
        if hit is None:
            continue
        si, shares_out, settle = hit
        avv = _num(rec.get(ADV_KEY))
        if avv is None:
            avv = _num(rec.get("avg_vol20"))
        si_pct, si_dtc = measures(si, shares_out, avv)
        u = {"si_pct": _rnd(si_pct, 2), "si_dtc": _rnd(si_dtc, 1), "si_date": settle}
        n_pct += u["si_pct"] is not None
        if u["si_dtc"] is not None:
            val = _num(rec.get("avg_val20"))
            if settle == newest and val is not None and val >= gate:
                pool.append(u["si_dtc"])
        upd[i] = u
    cuts = decile_cuts(pool, min_n=min_n)
    for u in upd.values():
        if cuts is not None and u["si_dtc"] is not None:
            u["si_decile"] = decile_of(u["si_dtc"], cuts)

    # phase 2 -- apply; absent, not null
    for i, u in upd.items():
        rec = records[i]
        for k in COLS:
            if u.get(k) is not None:
                rec[k] = u[k]

    n_dtc = sum(1 for u in upd.values() if u["si_dtc"] is not None)
    return {
        "settle": newest,
        "gate_usd": int(gate),
        "n_us": n_us,
        "n_si": len(upd),
        "n_pct": n_pct,
        "n_dtc": n_dtc,
        "n_ranked": len(pool),
        "n_decile": sum(1 for u in upd.values() if u.get("si_decile") is not None),
        "cuts": [round(c, 2) for c in cuts] if cuts is not None else None,
        "basis": ("si_decile = 1..10 by si_dtc (10 = most days to cover); cut points "
                  "are the 10th..90th percentiles of si_dtc over US rows with "
                  "avg_val20 >= gate_usd at the newest settlement; every US row with "
                  "an si_dtc is placed against them; a value on a cut takes the lower "
                  "decile. si_pct = short shares / shares outstanding x 100; si_dtc = "
                  "short shares / ADV20; si_date = FINRA settlement date."),
    }


def describe(info):
    """One log line for the engine's run output."""
    if not info:
        return "none"
    cov = 100.0 * info["n_dtc"] / info["n_us"] if info["n_us"] else 0.0
    cuts = info["cuts"]
    return (f"settle {info['settle']} - si_dtc on {info['n_dtc']}/{info['n_us']} US rows "
            f"({cov:.0f}%), si_pct on {info['n_pct']}; deciles on {info['n_decile']} "
            f"(cuts from {info['n_ranked']} rows >= ${info['gate_usd'] / 1e6:.0f}M/day"
            + (f", D10 above {cuts[-1]:g} days)" if cuts else ", too few to rank)"))
