"""G2 feature audit on the FIRST training window only (labels matured before the first test year).

Pruning rule (SPEC.md): walk CANDIDATES in priority order; drop a candidate whose |Spearman| with an
already-kept feature exceeds 0.85 on the first training window. Univariate AUCs are reported for the
record (training data only); they do not choose features.

  python3 models/M-025/code/feature_audit.py   -> artifacts/feature_audit.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import regime_data as D  # noqa: E402

FIRST_TEST = "2007-01-01"
RHO_MAX = 0.85


def auc(score: np.ndarray, y: np.ndarray) -> float:
    from scipy.stats import rankdata
    ok = ~(np.isnan(score) | np.isnan(y))
    s, t = score[ok], y[ok]
    n1 = t.sum()
    n0 = len(t) - n1
    if n1 == 0 or n0 == 0:
        return float("nan")
    r = rankdata(s)
    return float((r[t == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def first_train_window(panel: pd.DataFrame, first_test: str = FIRST_TEST) -> pd.DataFrame:
    idx = panel.index
    c = idx.searchsorted(pd.Timestamp(first_test))          # first test session position
    last_train = c - D.H - 1                                  # t + 21 < c
    return panel.iloc[: max(last_train + 1, 0)]


def prune(train: pd.DataFrame, cands, rho_max: float = RHO_MAX):
    rho = train[cands].corr(method="spearman")
    kept, dropped = [], {}
    for c in cands:
        hit = [k for k in kept if abs(rho.loc[c, k]) > rho_max]
        if hit:
            dropped[c] = {"with": hit[0], "rho": round(float(rho.loc[c, hit[0]]), 3)}
        else:
            kept.append(c)
    return kept, dropped, rho


def main():
    panel = D.build_panel(with_flags=False)
    tr = first_train_window(panel).dropna(subset=D.CANDIDATES + ["y"])
    kept, dropped, rho = prune(tr, D.CANDIDATES)
    y = tr["y"].to_numpy(float)
    half = tr.index < pd.Timestamp("2004-01-01")
    uni = {}
    for c in D.CANDIDATES:
        x = tr[c].to_numpy(float)
        uni[c] = {
            "mean": round(float(np.nanmean(x)), 4), "sd": round(float(np.nanstd(x)), 4),
            "auc_train": round(auc(x, y), 4),
            "auc_2000_03": round(auc(x[half], y[half]), 4),
            "auc_2004_06": round(auc(x[~half], y[~half]), 4),
            "expected_sign": D.FEATURE_DOC[c][3],
            "doc": D.FEATURE_DOC[c],
        }
    out = {
        "window": [str(tr.index[0].date()), str(tr.index[-1].date())], "n_rows": int(len(tr)),
        "base_rate": round(float(y.mean()), 4), "rho_max": RHO_MAX,
        "kept": kept, "dropped": dropped,
        "spearman": {a: {b: round(float(rho.loc[a, b]), 3) for b in D.CANDIDATES} for a in D.CANDIDATES},
        "univariate": uni,
    }
    p = HERE.parent / "artifacts" / "feature_audit.json"
    p.write_text(json.dumps(out, indent=1))
    print(json.dumps({k: out[k] for k in ("window", "n_rows", "base_rate", "kept", "dropped")}, indent=1))
    for c in D.CANDIDATES:
        u = uni[c]
        print(f"{c:15s} auc_train={u['auc_train']:.3f}  00-03={u['auc_2000_03']:.3f}  04-06={u['auc_2004_06']:.3f}"
              f"  sign={u['expected_sign']}")


if __name__ == "__main__":
    main()
