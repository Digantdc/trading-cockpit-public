"""M-025 walk-forward harness: yearly rolling cutoff, expanding window, purge t+21 < first test session.

  python3 models/M-025/code/walkforward.py dev        # test years 2007..2023  -> artifacts/oos_dev.parquet
  python3 models/M-025/code/walkforward.py holdout    # 2024..latest; REFUSES unless champion_frozen.json exists
  python3 models/M-025/code/walkforward.py final      # production fit on every matured label -> params_v1.json

Each fold is checkpointed (artifacts/folds/<tag>_<year>.json) so an interrupted run resumes where it
stopped. Detached use: nohup python3 .../walkforward.py dev > artifacts/run_dev.log 2>&1 &
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ART = HERE.parent / "artifacts"
FOLDS = ART / "folds"
sys.path.insert(0, str(HERE))
import regime_data as D  # noqa: E402
import regime_models as RM  # noqa: E402

DEV_YEARS = list(range(2007, 2024))
HOLDOUT_FIRST = 2024
LABELS = ("y", "y_s1")
MODEL_VERSION = "M-025 v1.0"


def frozen_features():
    return json.loads((ART / "feature_audit.json").read_text())["kept"]


def atomic_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o)))
    os.replace(tmp, path)


def load_inputs(panel: pd.DataFrame | None = None):
    panel = panel if panel is not None else D.build_panel(with_flags=True)
    F = frozen_features()
    X = panel[F].to_numpy(float)
    ys = {k: panel[k].to_numpy(float) for k in LABELS}
    flag = panel["flag_count"].to_numpy(float) if "flag_count" in panel.columns else None
    return panel, F, X, ys, flag


def data_snapshot(panel: pd.DataFrame, F) -> dict:
    store = D.ROOT / "data" / "xasset_history.parquet"
    h = hashlib.md5(pd.util.hash_pandas_object(panel[F + ["y"]].round(10), index=True).values.tobytes()).hexdigest()
    st = store.stat() if store.exists() else None
    return {"store": "data/xasset_history.parquet",
            "store_mtime": dt.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds") if st else None,
            "store_bytes": st.st_size if st else None, "panel_md5": h,
            "panel_first": str(panel.index[0].date()), "panel_last": str(panel.index[-1].date()),
            "n_sessions": int(len(panel)), "n_labelled": int(panel["y"].notna().sum())}


def fold_bounds(idx: pd.DatetimeIndex, year: int):
    c = int(idx.searchsorted(pd.Timestamp(f"{year}-01-01")))
    e = int(idx.searchsorted(pd.Timestamp(f"{year + 1}-01-01")))
    return c, e


def fold_diag(fit, F, vix_col):
    """Compact per-fold diagnostics for stability reporting (original feature units for means)."""
    sc_mu, sc_sd = np.asarray(fit["scaler"]["mu"]), np.asarray(fit["scaler"]["sd"])
    out = {"c": fit["c"], "n_fit": fit["n_fit"], "n_lab": fit["n_lab"]}
    for K, hd in fit.get("hmm", {}).items():
        K = int(K)
        m = np.asarray(hd["means"]) * sc_sd + sc_mu
        out[f"hmm{K}"] = {"transmat": np.round(np.asarray(hd["transmat"]), 5).tolist(),
                          "means_vix": np.round(np.exp(m[:, vix_col]), 2).tolist(),
                          "loglik": hd["loglik"], "n_iter": hd["n_iter"],
                          "restart_ll_spread": float(np.max(hd["restart_ll"]) - np.min(hd["restart_ll"])),
                          "r_y": fit["labels"]["y"][f"M{K}"]["r"] if K == 2 else fit["labels"]["y"]["M3"]["r"]}
    for K, g in fit.get("gmm", {}).items():
        K = int(K)
        m = np.asarray(g["means"]) * sc_sd + sc_mu
        out[f"gmm{K}"] = {"weights": np.round(g["weights"], 4).tolist(),
                          "means_vix": np.round(np.exp(m[:, vix_col]), 2).tolist(),
                          "r_y": fit["labels"]["y"]["M4" if K == 2 else "M5"]["r"]}
    out["logit_coef_y"] = dict(zip(F, np.round(fit["labels"]["y"]["M1"]["coef"], 4).tolist()))
    out["base_y"] = fit["labels"]["y"]["base"]
    return out


def run(years, tag: str):
    panel, F, X, ys, flag = load_inputs()
    vix_col = F.index("vix_log")
    pcols = (F.index("vix_pct1y"), F.index("spy_ret21"))
    idx = panel.index
    rows_out = []
    diags = {}
    t_all = time.time()
    for Y in years:
        c, e = fold_bounds(idx, Y)
        if c >= len(idx) or e <= c:
            continue
        ck = FOLDS / f"{tag}_{Y}.json"
        if ck.exists():
            fit = json.loads(ck.read_text())
            fit["hmm"] = {int(k): v for k, v in fit.get("hmm", {}).items()}
            fit["gmm"] = {int(k): v for k, v in fit.get("gmm", {}).items()}
            print(f"[{tag}] {Y}: checkpoint loaded", flush=True)
        else:
            t0 = time.time()
            fit = RM.fit_fold(X, ys, c, flag=flag, vix_col=vix_col, persist_cols=pcols)
            fit["year"] = Y
            fit["fitted_at_utc"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
            atomic_json(ck, fit)
            print(f"[{tag}] {Y}: fitted in {time.time() - t0:.1f}s  n_fit={fit['n_fit']} n_lab={fit['n_lab']}",
                  flush=True)
        rows = np.arange(c, e)
        rows = rows[~np.isnan(X[rows]).any(axis=1)]
        for lab in LABELS:
            p, states = RM.predict_fold(fit, X, rows, flag=flag, persist_cols=pcols, label=lab, e=e)
            df = pd.DataFrame({f"p_{k}": v for k, v in p.items()}, index=idx[rows])
            df["label"] = lab
            df["year"] = Y
            df["y"] = ys[lab][rows]
            if lab == "y":
                for k in ("y_spy", "y_vix"):
                    df[k] = panel[k].to_numpy(float)[rows]
                df["flag_count"] = flag[rows] if flag is not None else np.nan
                for key, f in states.items():
                    df[f"st_{key}"] = f.argmax(axis=1)
                    df[f"pstress_{key}"] = f[:, -1]
            rows_out.append(df)
        diags[Y] = fold_diag(fit, F, vix_col)
    out = pd.concat(rows_out).rename_axis("date").reset_index()
    out.to_parquet(ART / f"oos_{tag}.parquet", index=False)
    atomic_json(ART / f"folds_{tag}_diag.json", {"features": F, "years": list(diags.keys()),
                                                  "diag": {str(k): v for k, v in diags.items()},
                                                  "snapshot": data_snapshot(panel, F),
                                                  "runtime_s": round(time.time() - t_all, 1)})
    print(f"[{tag}] done: {len(out)} prediction rows, {time.time() - t_all:.0f}s", flush=True)


def final_fit():
    """Production parameters: fit on every row up to the panel end (labels matured up to t+21 <= end)."""
    panel, F, X, ys, flag = load_inputs()
    vix_col = F.index("vix_log")
    pcols = (F.index("vix_pct1y"), F.index("spy_ret21"))
    T = len(panel)
    ok = ~np.isnan(X).any(axis=1)
    c = int(np.where(ok)[0].max()) + 1                     # everything observed so far
    fit = RM.fit_fold(X, {"y": ys["y"]}, c, flag=flag, vix_col=vix_col, persist_cols=pcols)
    champ = json.loads((ART / "champion_frozen.json").read_text())
    params = {"model_version": MODEL_VERSION, "fitted_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(
        timespec="seconds"), "features": F, "persist_cols": list(pcols), "vix_col": vix_col,
        "champion": champ["champion"], "state_source": champ["state_source"],
        "train_first": str(panel.index[0].date()), "train_last_feature": str(panel.index[c - 1].date()),
        "train_last_label": str(panel.index[c - 22].date()), "snapshot": data_snapshot(panel, F),
        "fit": fit, "spec_md5": (ART / "SPEC.md5").read_text().strip()}
    atomic_json(ART / "params_v1.json", params)
    print("final fit written:", ART / "params_v1.json", "c =", c, "rows", T)


def main(argv):
    mode = argv[1] if len(argv) > 1 else "dev"
    if mode == "dev":
        run(DEV_YEARS, "dev")
    elif mode == "holdout":
        if not (ART / "champion_frozen.json").exists():
            raise SystemExit("REFUSED: champion_frozen.json missing — the hold-out is evaluated only once, "
                             "after the champion is recorded from the development folds.")
        last = int(D.build_panel(with_flags=False).index[-1].year)
        run(list(range(HOLDOUT_FIRST, last + 1)), "holdout")
    elif mode == "final":
        final_fit()
    else:
        raise SystemExit(f"unknown mode {mode}")


if __name__ == "__main__":
    main(sys.argv)
