"""Independent replication of the champion's headline (G5, lesson 12) — written separately from
regime_data.py / regime_models.py / walkforward.py, reading the raw parquet directly with pandas and
fitting statsmodels' unpenalised Logit per fold.

Pre-stated tolerance (written before the first run, experiments.log E013):
  |Brier_repl - Brier_harness| <= 0.002 and |AUC_repl - AUC_harness| <= 0.01 on the development rows.

  python3 models/M-025/code/replicate_b1.py   -> artifacts/replication_b1.json
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.stats import mannwhitneyu

HERE = Path(__file__).resolve().parent
ART = HERE.parent / "artifacts"
STORE = HERE.parents[2] / "data" / "xasset_history.parquet"


def main():
    raw = pd.read_parquet(STORE, columns=["symbol", "session_date", "close", "final"],
                          filters=[("symbol", "in", ["AMEX:SPY", "CBOE:VIX"])])
    raw = raw[raw["final"]]
    spy = raw[raw.symbol == "AMEX:SPY"].groupby("session_date")["close"].last().sort_index()
    vix = raw[raw.symbol == "CBOE:VIX"].groupby("session_date")["close"].last().sort_index()
    # label, written from the SPEC sentence (not from regime_data.build_labels)
    q80 = vix.rolling(252).quantile(0.8)                     # trailing 252 incl. the day
    hot = (vix > q80).where(q80.notna())
    hot_on_spy = hot.reindex(spy.index).ffill(limit=3)
    fwd = spy.shift(-21) / spy - 1
    hot_fwd = hot_on_spy.shift(-21)
    y = pd.Series(np.where((fwd < -0.05) | (hot_fwd == 1), 1.0, 0.0), spy.index)
    y[fwd.isna() | hot_fwd.isna()] = np.nan
    # features
    pct = vix.rolling(252).apply(lambda w: np.mean(w <= w[-1]), raw=True)
    f1 = pct.reindex(spy.index).ffill(limit=3)
    f2 = spy / spy.shift(21) - 1
    df = pd.DataFrame({"y": y, "f1": f1, "f2": f2}).loc["2000-01-03":].dropna(subset=["f1", "f2"])
    pos = np.arange(len(df))
    preds = []
    for Y in range(2007, 2024):
        c = int(df.index.searchsorted(pd.Timestamp(f"{Y}-01-01")))
        e = int(df.index.searchsorted(pd.Timestamp(f"{Y + 1}-01-01")))
        tr = df.iloc[: c - 21].dropna(subset=["y"])
        fit_rows = df.iloc[:c]
        mu, sd = fit_rows[["f1", "f2"]].mean(), fit_rows[["f1", "f2"]].std(ddof=0)
        Xtr = sm.add_constant((tr[["f1", "f2"]] - mu) / sd)
        m = sm.Logit(tr["y"], Xtr).fit(disp=False)
        te = df.iloc[c:e]
        p = m.predict(sm.add_constant((te[["f1", "f2"]] - mu) / sd, has_constant="add"))
        preds.append(pd.DataFrame({"p": p, "y": te["y"]}))
    r = pd.concat(preds).dropna()
    brier = float(np.mean((r.p - r.y) ** 2))
    u = mannwhitneyu(r.p[r.y == 1], r.p[r.y == 0]).statistic
    auc = float(u / ((r.y == 1).sum() * (r.y == 0).sum()))
    h = json.loads((ART / "results_dev.json").read_text())["pooled"]["variants"]["B1"]
    out = {"n": int(len(r)), "brier_repl": round(brier, 5), "auc_repl": round(auc, 4),
           "brier_harness": h["brier"], "auc_harness": h["auc"],
           "d_brier": round(brier - h["brier"], 5), "d_auc": round(auc - h["auc"], 4),
           "tolerance": {"brier": 0.002, "auc": 0.01},
           "pass": bool(abs(brier - h["brier"]) <= 0.002 and abs(auc - h["auc"]) <= 0.01),
           "differences_by_design": "statsmodels unpenalised Logit vs sklearn L2 C=1; scaler s.d. ddof=0 in both"}
    (ART / "replication_b1.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
