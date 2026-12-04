"""M-027 SPEC amendment A1 — placebo-calibrated robustness read (post-outcome; can only withdraw a pass).

1. Deterministic re-run of m027_validate (folds cached) -> results.json; its decisive fields must equal
   results_run1.json exactly (printed).
2. K persistent placebos (one fixed random number per symbol each) on the SAME evaluation populations: per
   (horizon, group) kappa = sd of their NW t over the test window; paired kappa from placebo-minus-placebo pairs.
3. Calibrated t = t / kappa, p two-sided normal, BH q = 0.10 over the same two families -> artifacts/calibration.json
   and a section appended to results_tables.md.
Run detached: nohup python3 models/M-027/code/m027_calibrate.py > models/M-027/artifacts/calibrate.log 2>&1 &
"""
import json
import math
import sys

import numpy as np
import pandas as pd
from scipy import stats

import m027_common as C
import m027_validate as V

K = 200
SEED0 = 20261100


def compare_runs():
    a = json.loads((C.ART / "results_run1.json").read_text())
    b = json.loads((C.ART / "results.json").read_text())
    worst, flips = 0.0, 0
    for fam in ("ic", "paired"):
        for ra, rb in zip(a["families"][fam], b["families"][fam]):
            for k in ("t", "mean", "p"):
                x, y = ra.get(k), rb.get(k)
                if x is None and y is None:
                    continue
                if (x is None) != (y is None):
                    worst = float("inf")
                    continue
                worst = max(worst, abs(float(x) - float(y)))
            flips += int(bool(ra.get("bh")) != bool(rb.get("bh")))
    same_dec = a["decision"] == b["decision"]
    return {"max_abs_diff_decisive": worst, "bh_flips": flips, "decision_identical": same_dec}


def placebo_ts(e, hm, seeds):
    syms = np.array(sorted(e.symbol.unique()))
    t_by_group = {g: [] for g in ["POOLED"] + C.SECTORS}
    pooled_series = []
    for sd in seeds:
        rng = np.random.default_rng(sd)
        e["_x"] = e.symbol.map(pd.Series(rng.standard_normal(len(syms)), index=syms))
        e["_r"] = C.within_rank(e, "_x")
        ic, _ = V.corr_by(e, "_r", "tr", "date")
        ic = ic.sort_index()
        pooled_series.append(ic)
        t_by_group["POOLED"].append(C.summarize(V.window(ic.to_frame("ic"), "test").ic, hm)["t"])
        sic, sn = V.corr_by(e, "_r", "tr", ["date", "sector"])
        sic = sic.where(sn >= C.MIN_NAMES_CELL).unstack("sector")
        for s in C.SECTORS:
            if s in sic:
                t_by_group[s].append(C.summarize(V.window(sic[[s]].rename(columns={s: "ic"}), "test").ic, hm)["t"])
    pair_t = []
    for i in range(0, len(pooled_series) - 1, 2):
        d = pooled_series[i] - pooled_series[i + 1]
        pair_t.append(C.summarize(V.window(d.to_frame("d"), "test").d, hm)["t"])
    return t_by_group, pair_t


def kappa(ts):
    x = np.array([t for t in ts if t is not None and np.isfinite(t)], dtype=float)
    if len(x) < 20:
        return None
    return {"kappa": float(np.std(x, ddof=1)), "n": int(len(x)), "share_abs_gt_1_96": float(np.mean(np.abs(x) > 1.96)),
            "crit_abs_95": float(np.quantile(np.abs(x), 0.95)), "abs_t": np.abs(x).tolist()}


def p_norm(t):
    return float(2 * stats.norm.sf(abs(t))) if t is not None and np.isfinite(t) else None


def main():
    C.log("A1 step 1: deterministic re-run of validate")
    V.main()
    cmp_ = compare_runs()
    C.log(f"re-run vs run 1: {cmp_}")
    p = pd.read_parquet(C.ART / "panel.parquet")
    p["date"] = pd.to_datetime(p.date).astype("datetime64[ns]")
    cal = {"K": K, "seed0": SEED0, "rerun_vs_run1": cmp_, "kappa": {}, "kappa_pair": {}}
    for h, cfg in C.HORIZONS.items():
        hm = cfg["months"]
        e = V.eval_population(p, h)
        s = e[e.m001_p.notna()].copy()
        n = s.groupby(["date", "sector"]).symbol.transform("size")
        s = s[n >= C.MIN_NAMES_CELL].copy()
        s["tr"] = V.cell_rank(s, cfg["col"])
        for name, pop in (("main", e), ("m001", s)):
            C.log(f"A1 step 2: {K} placebos, {h}, population {name} ({len(pop):,} rows)")
            tg, tp = placebo_ts(pop, hm, range(SEED0, SEED0 + K))
            cal["kappa"][f"{h}|{name}"] = {g: kappa(v) for g, v in tg.items()}
            cal["kappa_pair"][f"{h}|{name}"] = kappa(tp)
    R = json.loads((C.ART / "results.json").read_text())
    ic_rows, pair_rows = [], []
    for r in R["families"]["ic"]:
        pop = "m001" if r["variant"] == "B_M001" else "main"
        kk = (cal["kappa"][f"{r['h']}|{pop}"].get(r["group"]) or {})
        k = kk.get("kappa")
        tc = (r["t"] / k) if (r.get("t") is not None and k) else None
        emp = ((1 + sum(1 for a in kk.get("abs_t", []) if a >= abs(r["t"]))) / (1 + len(kk.get("abs_t", [])))
               if (r.get("t") is not None and kk) else None)
        ic_rows.append({**r, "kappa": k, "t_cal": tc, "p_cal": p_norm(tc), "p_emp": emp})
    for r in R["families"]["paired"]:
        pop = "m001" if r["b"] == "B_M001" else "main"
        kk = cal["kappa_pair"][f"{r['h']}|{pop}"] or {}
        k = kk.get("kappa")
        tc = (r["t"] / k) if (r.get("t") is not None and k) else None
        pair_rows.append({**r, "kappa": k, "t_cal": tc, "p_cal": p_norm(tc)})
    rej, q = C.bh([r["p_cal"] if r["p_cal"] is not None else np.nan for r in ic_rows])
    for r, a, b in zip(ic_rows, rej, q):
        r["bh_cal"], r["q_cal"] = bool(a), (float(b) if np.isfinite(b) else None)
    rej, q = C.bh([r["p_cal"] if r["p_cal"] is not None else np.nan for r in pair_rows])
    for r, a, b in zip(pair_rows, rej, q):
        r["bh_cal"], r["q_cal"] = bool(a), (float(b) if np.isfinite(b) else None)
    dec = R["decision"]
    champ = dec["champion"]
    cell = next(r for r in ic_rows if r["h"] == "12m" and r["variant"] == champ and r["group"] == "POOLED")
    signal_cal = bool(dec["signal"] and cell["bh_cal"] and (cell["mean"] or 0) > 0)
    beats_cal = {}
    for b in C.BASELINES:
        r = next(x for x in pair_rows if x["h"] == "12m" and x["a"] == champ and x["b"] == b)
        beats_cal[b] = bool(dec["beats"][b] and r["bh_cal"] and (r["mean"] or 0) > 0)
    placebo_cal = [f"{r['group']}|{r['h']}" for r in ic_rows if r["variant"] == "P_RAND" and r["bh_cal"]]
    edges_cal = [r["group"] for r in ic_rows if r["h"] == "12m" and r["variant"] == champ and r["group"] != "POOLED"
                 and r["bh_cal"] and (r["mean"] or 0) > 0]
    cal["families"] = {"ic": ic_rows, "paired": pair_rows}
    cal["decision_cal"] = {"signal": signal_cal, "beats": beats_cal, "placebo_passes": placebo_cal,
                           "sector_edges": edges_cal,
                           "rating": "FIT WITH CONDITIONS" if (signal_cal and all(beats_cal.values())) else "NOT FIT"}
    for d in list(cal["kappa"].values()) + list(cal["kappa_pair"].values()):
        for v in (d.values() if isinstance(d, dict) and "kappa" not in d else [d]):
            if isinstance(v, dict):
                v.pop("abs_t", None)
    (C.ART / "calibration.json").write_text(json.dumps(C.jsonable(cal), indent=1))
    import m027_report
    m027_report.write_tables(R)
    m027_report.append_calibration(cal)
    C.log(f"A1 done: calibrated decision {cal['decision_cal']}")


if __name__ == "__main__":
    sys.exit(main())
