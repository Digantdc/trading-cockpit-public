"""Validator challenges (G5) — run AFTER the champion was frozen; descriptive, they cannot change it.

  A  label sensitivity: B1 vs M1 vs base rate under neighbouring label definitions (-4 %/-6 %, Q75/Q85,
     each leg alone)
  B  benchmark the developer did not tune: M1 with stronger L2 (C = 0.1, 0.01)
  C  the simplest persistence: P(y | the label's own state today), a two-cell lookup per fold
  D  alternative regime spec: HMM-2/3 on the two persistence inputs only (relative features)

  python3 models/M-025/code/challenges.py   -> artifacts/challenges.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ART = HERE.parent / "artifacts"
sys.path.insert(0, str(HERE))
import metrics as MX  # noqa: E402
import regime_data as D  # noqa: E402
import regime_models as RM  # noqa: E402
import walkforward as W  # noqa: E402

YEARS = W.DEV_YEARS


def label(raw, drop, q):
    spy = raw["spy"].dropna()
    vix = raw["vix"].dropna()
    qq = vix.rolling(252, min_periods=252).quantile(q)
    st = (vix > qq).astype(float).where(qq.notna()).reindex(spy.index, method="ffill", limit=3)
    r21 = spy.shift(-21) / spy - 1
    ys = (r21 < drop).astype(float).where(r21.notna())
    yv = st.shift(-21)
    return {"both": ((ys == 1) | (yv == 1)).astype(float).where(ys.notna() & yv.notna()), "spy": ys, "vix": yv}


def walk(X, y, fitter, idx):
    """Generic expanding walk-forward for a fitter(Ztrain, ytrain, Zall, c, e) -> p on [c, e)."""
    out = []
    for Y in YEARS:
        c, e = W.fold_bounds(idx, Y)
        sc = RM.fit_scaler(X[:c])
        Z = RM.apply_scaler(sc, X)
        lab = np.arange(0, c - 21)
        p = fitter(Z, y, lab, c, e)
        out.append(pd.DataFrame({"p": p, "y": y[c:e]}, index=idx[c:e]))
    return pd.concat(out)


def logit_fitter(cols, C=1.0):
    from sklearn.linear_model import LogisticRegression

    def f(Z, y, lab, c, e):
        ok = ~np.isnan(y[lab])
        m = LogisticRegression(C=C, max_iter=5000).fit(Z[lab][ok][:, cols], y[lab][ok])
        return m.predict_proba(Z[c:e][:, cols])[:, 1]
    return f


def base_fitter(Z, y, lab, c, e):
    return np.full(e - c, np.nanmean(y[lab]))


def lookup_fitter(state):
    def f(Z, y, lab, c, e):
        s, yy = state[lab], y[lab]
        ok = ~(np.isnan(s) | np.isnan(yy))
        rate = {k: float(yy[ok][s[ok] == k].mean()) for k in (0.0, 1.0)}
        st = state[c:e]
        return np.array([rate.get(v, np.nanmean(yy)) if not np.isnan(v) else np.nan for v in st])
    return f


def hmm_fitter(cols, K):
    import hmm as HMM

    def f(Z, y, lab, c, e):
        m = HMM.GaussianHMM(K, reg_covar=RM.REG, n_iter=RM.N_ITER, tol=RM.TOL, n_restarts=RM.N_RESTARTS,
                            seed=RM.SEED).fit(Z[:c][:, cols])
        m.reorder(np.argsort(m.means_[:, 0]))
        filt = m.filter(Z[:e][:, cols])
        r, _ = RM.readout(filt[lab], y[lab])
        return filt[c:e] @ np.asarray(r)
    return f


def score(df_map):
    """Brier/AUC/BSS for several aligned prediction frames; paired test of each vs the first two keys."""
    keys = list(df_map)
    base = df_map[keys[0]]
    ok = base.y.notna()
    for k in keys:
        ok &= df_map[k].p.notna()
    y = base.y[ok].to_numpy(float)
    b0 = None
    out = {"n": int(ok.sum()), "base_rate": round(float(y.mean()), 4), "rows": {}}
    for k in keys:
        p = df_map[k].p[ok].to_numpy(float)
        br = float(np.mean((p - y) ** 2))
        if k == "B0":
            b0 = br
        out["rows"][k] = {"brier": round(br, 5), "auc": None if k == "B0" else round(MX.auc(p, y), 4),
                          "bss": None if b0 is None else round(1 - br / b0, 4)}
        if k not in ("B0",) and "B1" in df_map and k != "B1":
            pb = df_map["B1"].p[ok].to_numpy(float)
            t = MX.paired_test((p - y) ** 2, (pb - y) ** 2, base.index[ok])
            out["rows"][k]["vs_B1"] = {"diff": round(t["mean_diff"], 5), "p": round(t["p"], 4)}
    return out


def main():
    raw = D.load_raw()
    panel = D.build_panel(raw, with_flags=False)
    F = W.frozen_features()
    X = panel[F].to_numpy(float)
    idx = panel.index
    pc = [F.index("vix_pct1y"), F.index("spy_ret21")]
    res = {}
    # A label sensitivity
    A = {}
    for name, drop, q, leg in (("primary(-5%,Q80)", -0.05, 0.80, "both"), ("-4%,Q80", -0.04, 0.80, "both"),
                               ("-6%,Q80", -0.06, 0.80, "both"), ("-5%,Q75", -0.05, 0.75, "both"),
                               ("-5%,Q85", -0.05, 0.85, "both"), ("SPY leg only", -0.05, 0.80, "spy"),
                               ("VIX leg only", -0.05, 0.80, "vix")):
        y = label(raw, drop, q)[leg].reindex(idx).to_numpy(float)
        A[name] = score({"B0": walk(X, y, base_fitter, idx), "B1": walk(X, y, logit_fitter(pc), idx),
                         "M1": walk(X, y, logit_fitter(list(range(len(F)))), idx)})
        print("A", name, A[name]["base_rate"], {k: (v["bss"], v["auc"]) for k, v in A[name]["rows"].items()}, flush=True)
    res["A_label_sensitivity"] = A
    y = panel["y"].to_numpy(float)
    # B regularisation, C stronger lookup, D relative-input HMM
    frames = {"B0": walk(X, y, base_fitter, idx), "B1": walk(X, y, logit_fitter(pc), idx),
              "M1_C1": walk(X, y, logit_fitter(list(range(len(F))), 1.0), idx),
              "M1_C0.1": walk(X, y, logit_fitter(list(range(len(F))), 0.1), idx),
              "M1_C0.01": walk(X, y, logit_fitter(list(range(len(F))), 0.01), idx),
              "lookup_y_now": walk(X, y, lookup_fitter(panel["y_now"].to_numpy(float)), idx),
              "HMM2_rel": walk(X, y, hmm_fitter(pc, 2), idx),
              "HMM3_rel": walk(X, y, hmm_fitter(pc, 3), idx)}
    res["BCD"] = score(frames)
    for k, f in frames.items():
        if k == "B0":
            continue
        ok = f.y.notna() & f.p.notna()
        a, b = MX.calib_slope(f.p[ok].to_numpy(float), f.y[ok].to_numpy(float))
        res["BCD"]["rows"][k]["calib_slope"] = round(b, 3)
    ps = [v["vs_B1"]["p"] for k, v in res["BCD"]["rows"].items() if "vs_B1" in v]
    qs = MX.bh(ps)
    for (k, v), q in zip([(k, v) for k, v in res["BCD"]["rows"].items() if "vs_B1" in v], qs):
        v["vs_B1"]["q_bh"] = round(float(q), 4)
    (ART / "challenges.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res["BCD"], indent=1))


if __name__ == "__main__":
    main()
