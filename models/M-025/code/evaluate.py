"""M-025 evaluation of walk-forward predictions (development or hold-out).

  python3 models/M-025/code/evaluate.py dev       -> artifacts/results_dev.json (+ prints the scoreboard)
  python3 models/M-025/code/evaluate.py freeze    -> applies SPEC's champion rule to results_dev.json and
                                                     writes artifacts/champion_frozen.json (once)
  python3 models/M-025/code/evaluate.py holdout   -> artifacts/results_holdout.json (needs the frozen champion)
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ART = HERE.parent / "artifacts"
sys.path.insert(0, str(HERE))
import metrics as MX  # noqa: E402
import regime_models as RM  # noqa: E402

V = RM.VARIANTS
MODELS = ["M1", "M2", "M3", "M4", "M5"]
MIX = ["M2", "M3", "M4", "M5"]
Q_MAX = 0.10


def _r(x, n=4):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), n)


def boot_index(n, n_boot=MX.N_BOOT, block=MX.BLOCK, seed=MX.SEED):
    rng = np.random.default_rng(seed)
    return np.stack([MX._block_indices(n, block, rng) for _ in range(n_boot)])


def score_block(df: pd.DataFrame, variants, IX=None, with_reliability=True) -> dict:
    """Metrics for each variant on the rows of df (all variants non-NaN on these rows)."""
    y = df["y"].to_numpy(float)
    n = len(y)
    IX = boot_index(n) if IX is None else IX
    base = float(y.mean())
    out = {"n": n, "base_rate": _r(base), "episodes": MX.episodes(y), "variants": {}}
    bri = {v: (df[f"p_{v}"].to_numpy(float) - y) ** 2 for v in variants}
    b0 = bri["B0"] if "B0" in bri else None
    for v in variants:
        p = df[f"p_{v}"].to_numpy(float)
        bs_brier = bri[v][IX].mean(axis=1)
        row = {"brier": _r(bri[v].mean(), 5), "brier_ci": [_r(x, 5) for x in np.percentile(bs_brier, [2.5, 97.5])],
               "auc": None if v == "B0" else _r(MX.auc(p, y)),       # B0 is constant within a fold
               "logloss": _r(MX.logloss(p, y)), "mean_p": _r(p.mean())}
        if b0 is not None:
            bss = 1 - bri[v].mean() / b0.mean()
            bs_bss = 1 - bs_brier / b0[IX].mean(axis=1)
            row["bss"] = _r(bss)
            row["bss_ci"] = [_r(x) for x in np.percentile(bs_bss, [2.5, 97.5])]
        if v != "B0":
            aucs = np.array([MX.auc(p[ix], y[ix]) for ix in IX[:500]])     # 500 draws: AUC CI
            row["auc_ci"] = [_r(x) for x in np.nanpercentile(aucs, [2.5, 97.5])]
            if with_reliability:
                rel, ece = MX.reliability(p, y)
                a, b = MX.calib_slope(p, y)
                row.update({"ece": _r(ece), "calib_intercept": _r(a), "calib_slope": _r(b), "reliability": rel,
                            "deciles": MX.decile_table(p, y)})
        out["variants"][v] = row
    return out


def paired(df, a, b, metric="brier"):
    y = df["y"].to_numpy(float)
    pa, pb = df[f"p_{a}"].to_numpy(float), df[f"p_{b}"].to_numpy(float)
    if metric == "brier":
        t = MX.paired_test((pa - y) ** 2, (pb - y) ** 2, df["date"])
        return {"a": a, "b": b, "metric": "brier", "diff": t["mean_diff"], "ci95": t["ci95_boot"], "p": t["p"],
                "p_boot": t["p_boot"], "p_nw": t["p_nw"], "p_month": t["p_month"], "n": t["n"],
                "a_better": bool(t["mean_diff"] < 0)}
    bs = MX.boot_auc({a: pa, b: pb}, y)
    d = MX.auc(pa, y) - MX.auc(pb, y)
    return {"a": a, "b": b, "metric": "auc", "diff": d, "ci95": list(MX.boot_ci(bs[a] - bs[b])),
            "p": MX.boot_diff_p(bs[a], bs[b], d), "n": int(len(y)), "a_better": bool(d > 0)}


def family(df):
    """SPEC test family T1..T10 (champion vs B2 is added after the champion is known)."""
    pairs = [("M1", "B0"), ("M1", "B1")] + [(m, "M1") for m in MIX] + [(m, "B1") for m in MIX]
    out = {}
    for metric in ("brier", "auc"):
        tests = [paired(df, a, b, metric) for a, b in pairs]
        q = MX.bh([t["p"] for t in tests])
        for t, qq in zip(tests, q):
            t["q_bh"] = float(qq)
        out[metric] = tests
    return out


def stability(diag: dict) -> dict:
    """Transition-matrix and state-ordering stability across folds."""
    years = sorted(diag, key=int)
    res = {}
    for K in (2, 3):
        key = f"hmm{K}"
        A = np.array([diag[y][key]["transmat"] for y in years])
        dg = np.array([np.diag(a) for a in A])
        r = np.array([diag[y][key]["r_y"] for y in years])
        vix = np.array([diag[y][key]["means_vix"] for y in years])
        consistent = [bool(int(np.argmax(rr)) == K - 1) for rr in r]   # stress state (highest VIX) = highest rate
        res[key] = {
            "years": [int(y) for y in years],
            "diag_by_fold": np.round(dg, 4).tolist(),
            "diag_range": np.round(dg.max(axis=0) - dg.min(axis=0), 4).tolist(),
            "diag_mean": np.round(dg.mean(axis=0), 4).tolist(),
            "durations_by_fold": np.round(1 / np.maximum(1 - dg, 1e-9), 1).tolist(),
            "offdiag_max_range": _r(float((A.max(axis=0) - A.min(axis=0)).max())),
            "readout_r_by_fold": np.round(r, 4).tolist(),
            "state_vix_by_fold": vix.tolist(),
            "stress_consistent_share": _r(float(np.mean(consistent))),
            "monotone_rates_share": _r(float(np.mean([bool(np.all(np.diff(rr) > 0)) for rr in r]))),
            "restart_ll_spread_max": _r(max(diag[y][key]["restart_ll_spread"] for y in years), 2),
            "n_iter_max": int(max(diag[y][key]["n_iter"] for y in years)),
            "S_f_pass": bool((dg.max(axis=0) - dg.min(axis=0)).max() < 0.05 and np.mean(consistent) >= 0.9),
        }
    for K in (2, 3):
        key = f"gmm{K}"
        r = np.array([diag[y][key]["r_y"] for y in years])
        w = np.array([diag[y][key]["weights"] for y in years])
        res[key] = {"weights_by_fold": np.round(w, 4).tolist(), "readout_r_by_fold": np.round(r, 4).tolist(),
                    "stress_consistent_share": _r(float(np.mean([int(np.argmax(rr)) == K - 1 for rr in r])))}
    coefs = pd.DataFrame({y: diag[y]["logit_coef_y"] for y in years}).T
    res["logit_coef"] = {"by_fold": coefs.round(3).to_dict(orient="list"),
                         "sign_flips": {c: int((np.sign(coefs[c]) != np.sign(coefs[c].iloc[-1])).sum())
                                        for c in coefs.columns}}
    return res


def per_year(df, variants):
    rows = []
    for Y, g in df.groupby("year"):
        y = g["y"].to_numpy(float)
        r = {"year": int(Y), "n": int(len(g)), "base": _r(y.mean()), "episodes": MX.episodes(y)}
        for v in variants:
            p = g[f"p_{v}"].to_numpy(float)
            if np.isnan(p).all():
                continue
            r[f"brier_{v}"] = _r(MX.brier(p, y), 5)
            r[f"auc_{v}"] = _r(MX.auc(p, y))
            r[f"meanp_{v}"] = _r(p.mean())
        rows.append(r)
    return rows


def periods(df, variants, cuts=(("2007-2009", 2007, 2009), ("2010-2019", 2010, 2019), ("2020-2023", 2020, 2023),
                                 ("2024+", 2024, 2100))):
    out = {}
    for name, a, b in cuts:
        g = df[(df.year >= a) & (df.year <= b)]
        if len(g) < 100:
            continue
        out[name] = score_block(g, variants, with_reliability=False)
    return out


def decomposition(df, variants):
    """Descriptive: AUC of each variant against the two legs separately (same rows)."""
    out = {}
    for leg in ("y_spy", "y_vix"):
        yy = df[leg].to_numpy(float)
        out[leg] = {"base": _r(yy.mean()), **{v: _r(MX.auc(df[f"p_{v}"].to_numpy(float), yy)) for v in variants
                                               if v != "B0"}}
    return out


def criteria(sb, fam):
    """SPEC success criteria for each model variant."""
    q = {(t["a"], t["b"]): t for t in fam["brier"]}
    out = {}
    for m in ["B1"] + MODELS:
        v = sb["variants"][m]
        sa = v["bss_ci"][0] is not None and v["bss_ci"][0] > 0
        sb_ = (v["auc"] or 0) >= 0.70 and (v["bss"] or 0) >= 0.10
        tb1 = q.get((m, "B1"))
        sc = bool(tb1 and tb1["a_better"] and tb1["q_bh"] <= Q_MAX) if m != "B1" else None
        if m == "B1":                                   # family holds M1 vs B1: B1 beats M1 if 'B better'
            t = q.get(("M1", "B1"))
            sd = bool(t and not t["a_better"] and t["q_bh"] <= Q_MAX)
        else:
            tm1 = q.get((m, "M1"))
            sd = bool(tm1 and tm1["a_better"] and tm1["q_bh"] <= Q_MAX) if m != "M1" else None
        se = (v.get("ece") is not None and v["ece"] <= 0.05 and v.get("calib_slope") is not None
              and 0.75 <= v["calib_slope"] <= 1.25)
        out[m] = {"S_a_skill": bool(sa), "S_b_useful": bool(sb_), "S_c_beyond_persistence": sc,
                  "S_d_beats_logistic": sd, "S_e_calibrated": bool(se)}
    return out


def evaluate(tag="dev"):
    df = pd.read_parquet(ART / f"oos_{tag}.parquet")
    diag = json.loads((ART / f"folds_{tag}_diag.json").read_text())
    main = df[(df.label == "y") & df.y.notna()].sort_values("date").reset_index(drop=True)
    core = [v for v in V if v != "B2"]
    IX = boot_index(len(main))
    res = {"tag": tag, "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "dates": [str(main.date.iloc[0].date()), str(main.date.iloc[-1].date())],
           "snapshot": diag["snapshot"], "features": diag["features"]}
    res["pooled"] = score_block(main, core, IX)
    res["family"] = family(main)
    res["criteria"] = criteria(res["pooled"], res["family"])
    # B2 sub-period (rows where the incumbent exists)
    sub = main[main.p_B2.notna()].reset_index(drop=True)
    if len(sub) > 250:
        res["b2_subperiod"] = {"dates": [str(sub.date.iloc[0].date()), str(sub.date.iloc[-1].date())],
                               **score_block(sub, V, with_reliability=False)}
        res["b2_subperiod"]["tests_brier"] = {m: paired(sub, m, "B2", "brier") for m in ["B1"] + MODELS}
        res["b2_subperiod"]["tests_auc"] = {m: paired(sub, m, "B2", "auc") for m in ["B1"] + MODELS}
    res["per_year"] = per_year(main, V)
    res["periods"] = periods(main, core)
    res["decomposition"] = decomposition(main, core)
    s1 = df[(df.label == "y_s1") & df.y.notna()].sort_values("date").reset_index(drop=True)
    res["sensitivity_S1"] = score_block(s1, core, with_reliability=False)
    res["stability"] = stability(diag["diag"])
    (ART / f"results_{tag}.json").write_text(json.dumps(res, indent=1, default=float))
    return res


def freeze():
    """Apply SPEC's champion rule to the DEVELOPMENT results; write champion_frozen.json once."""
    out = ART / "champion_frozen.json"
    if out.exists():
        raise SystemExit("champion_frozen.json already exists — the rule is applied once.")
    res = json.loads((ART / "results_dev.json").read_text())
    cr, pv = res["criteria"], res["pooled"]["variants"]
    # SPEC: 'lowest development-OOS Brier among VARIANTS passing S-a' -> B1 and M1..M5 (B0 cannot pass S-a;
    # B2 exists only from 2010 and is not scored on the full development rows)
    cands = [m for m in ["B1"] + MODELS if cr[m]["S_a_skill"]]
    best = min(cands, key=lambda m: pv[m]["brier"]) if cands else None
    if best is not None and best != "M1" and not cr[best]["S_d_beats_logistic"]:
        champ, why = "M1", f"lowest Brier {best} does not beat M1 at BH q <= {Q_MAX}; M1 by parsimony"
    elif best is None:
        champ, why = "M1", "no variant passes S-a; M1 kept as the documented baseline (verdict NOT FIT)"
    else:
        champ, why = best, "lowest development-OOS Brier among S-a passers" + (
            "" if best == "M1" else f" and beats M1 at BH q <= {Q_MAX}")
    st = res["stability"]["hmm3"]
    state_source = "M3" if st["S_f_pass"] else "bands"
    # champion vs B2 joins the Brier family -> BH over 11
    t11 = res.get("b2_subperiod", {}).get("tests_brier", {}).get(champ)
    fam = res["family"]["brier"]
    ps = [t["p"] for t in fam] + ([t11["p"]] if t11 else [])
    q11 = MX.bh(ps)
    doc = {"frozen_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "champion": champ,
           "why": why, "lowest_brier_variant": best, "state_source": state_source,
           "state_rule": "HMM-3 filtered argmax (calm/caution/stress)" if state_source == "M3"
           else "bands of the champion p: <0.25 calm, 0.25-0.50 elevated, >=0.50 risk-off likely",
           "s_f": {"hmm3_diag_range": st["diag_range"], "stress_consistent_share": st["stress_consistent_share"]},
           "champion_vs_B2": ({**t11, "q_bh_11": float(q11[-1])} if t11 else None),
           "family_q_with_t11": [float(x) for x in q11[:len(fam)]]}
    out.write_text(json.dumps(doc, indent=1, default=float))
    print(json.dumps(doc, indent=1, default=float))


def print_board(res):
    pv = res["pooled"]["variants"]
    print(f"{res['tag']} {res['dates']} n={res['pooled']['n']} base={res['pooled']['base_rate']} "
          f"episodes={res['pooled']['episodes']}")
    print(f"{'var':4s} {'brier':>8s} {'bss':>7s} {'bss_ci':>17s} {'auc':>6s} {'auc_ci':>15s} {'ece':>6s} {'slope':>6s}")
    for v, r in pv.items():
        print(f"{v:4s} {r['brier']:8.5f} {r.get('bss') or 0:7.4f} {str(r.get('bss_ci')):>17s} "
              f"{r['auc'] if r['auc'] is not None else float('nan'):6.3f} {str(r.get('auc_ci')):>15s} "
              f"{r.get('ece') or float('nan'):6.3f} {r.get('calib_slope') or float('nan'):6.2f}")
    for metric in ("brier", "auc"):
        print(f"-- family ({metric})")
        for t in res["family"][metric]:
            print(f"   {t['a']} vs {t['b']}: diff={t['diff']:+.5f} p={t['p']:.4f} q={t['q_bh']:.4f} "
                  f"{'A better' if t['a_better'] else 'B better'}")


def main(argv):
    mode = argv[1] if len(argv) > 1 else "dev"
    if mode == "freeze":
        freeze()
        return
    if mode == "holdout" and not (ART / "champion_frozen.json").exists():
        raise SystemExit("REFUSED: freeze the champion first.")
    res = evaluate(mode)
    print_board(res)


if __name__ == "__main__":
    main(sys.argv)
