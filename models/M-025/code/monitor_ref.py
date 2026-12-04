"""M-025 input-drift reference (experiments.log E015): PSI bands from each champion input's OWN history.

Why not the rule-of-thumb PSI 0.10 / 0.25: the champion inputs (VIX's trailing-year percentile, SPY's 21-session
return) are persistent market-state series. Against the training deciles, their rolling 252-session PSI is above
0.25 in about 60 % of all 2007-2026 windows (63-session windows: 95 %+), so fixed thresholds would sit permanently
amber. The band is therefore the input's own rolling-252 PSI distribution over the training rows:
watch = above its p95, breach = above its maximum (something the 26-year record never showed).

  python3 models/M-025/code/monitor_ref.py      # after every --refit (model_regime.py --refit calls it)

Writes artifacts/monitor_ref.json. Pure numpy on the local store (TradingView bars), no network.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ART = HERE.parent / "artifacts"
PARAMS = ART / "params_v1.json"
OUT = ART / "monitor_ref.json"
WINDOW = 252
BINS = 10
FLOOR = 1e-4
INPUTS = ("vix_pct1y", "spy_ret21")          # B1's two inputs


def md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def edges_from(ref: np.ndarray, bins: int = BINS) -> np.ndarray:
    """Inner decile edges of the reference (len bins-1); bin k = searchsorted(edges, x, 'right')."""
    return np.unique(np.quantile(ref, np.linspace(0, 1, bins + 1)[1:-1]))


def shares(x: np.ndarray, inner: np.ndarray) -> np.ndarray:
    k = np.searchsorted(inner, x, side="right")
    return np.bincount(k, minlength=len(inner) + 1) / max(len(x), 1)


def psi(ref_share: np.ndarray, cur_share: np.ndarray) -> float:
    r = np.clip(np.asarray(ref_share, float), FLOOR, None)
    c = np.clip(np.asarray(cur_share, float), FLOOR, None)
    return float(((c - r) * np.log(c / r)).sum())


def rolling_psi(x: np.ndarray, inner: np.ndarray, ref_share: np.ndarray, window: int = WINDOW) -> np.ndarray:
    """PSI of every trailing `window` block of x (finite values only, in order) against ref_share."""
    x = x[np.isfinite(x)]
    if len(x) < window:
        return np.array([])
    k = np.searchsorted(inner, x, side="right")
    oh = np.zeros((len(x), len(inner) + 1))
    oh[np.arange(len(x)), k] = 1.0
    cs = np.vstack([np.zeros(len(inner) + 1), np.cumsum(oh, axis=0)])
    cnt = cs[window:] - cs[:-window]
    c = np.clip(cnt / window, FLOOR, None)
    r = np.clip(ref_share, FLOOR, None)
    return ((c - r) * np.log(c / r)).sum(axis=1)


def build(panel=None, params=None) -> dict:
    import regime_data as D
    params = params if params is not None else json.loads(PARAMS.read_text())
    panel = panel if panel is not None else D.build_panel(D.load_raw(), with_flags=False)
    lo, hi = params["train_first"], params["train_last_label"]
    tr = panel.loc[(panel.index >= lo) & (panel.index <= hi)]
    out = {"model": "M-025", "built_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "params_md5": md5(PARAMS) if PARAMS.exists() else None, "reference": f"training rows {lo}..{hi}",
           "window": WINDOW, "bins": BINS, "floor": FLOOR,
           "rule": "watch = psi_252 above the p95 of its own rolling-252 history on the training rows; "
                   "breach = above that history's maximum; support = training min..max of the input",
           "inputs": {}}
    for col in INPUTS:
        x = tr[col].to_numpy(float)
        x = x[np.isfinite(x)]
        inner = edges_from(x)
        rs = shares(x, inner)
        roll = rolling_psi(x, inner, rs)
        q = {f"p{int(p * 100)}": round(float(np.quantile(roll, p)), 4) for p in (0.5, 0.9, 0.95, 0.99)}
        out["inputs"][col] = {"n_ref": int(len(x)), "inner_edges": [round(float(e), 6) for e in inner],
                              "ref_share": [round(float(s), 6) for s in rs], "rolling_psi": q,
                              "rolling_psi_max": round(float(roll.max()), 4),
                              "share_above_0.25": round(float((roll > 0.25).mean()), 3),
                              "support": [round(float(x.min()), 6), round(float(x.max()), 6)]}
    return out


def write(ref: dict, path: Path = OUT) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(ref, indent=1))
    os.replace(tmp, path)


def assess(ref: dict | None, panel, params_md5: str | None = None) -> dict | None:
    """Tonight's drift read for --score: psi over the latest WINDOW finite values of each input."""
    if not ref:
        return None
    res = {"window": ref["window"], "reference": ref["reference"], "rule": ref["rule"], "inputs": {}}
    if params_md5 and ref.get("params_md5") and params_md5 != ref["params_md5"]:
        res["note"] = "monitor_ref.json was built for other params; rerun models/M-025/code/monitor_ref.py"
    for col, r in ref["inputs"].items():
        if col not in panel.columns:
            continue
        x = panel[col].to_numpy(float)
        x = x[np.isfinite(x)][-ref["window"]:]
        if len(x) < ref["window"]:
            res["inputs"][col] = {"psi_252": None, "status": "not measurable (short history)"}
            continue
        v = psi(np.asarray(r["ref_share"]), shares(x, np.asarray(r["inner_edges"])))
        p95, mx = r["rolling_psi"]["p95"], r["rolling_psi_max"]
        last = float(x[-1])
        lo, hi = r["support"]
        res["inputs"][col] = {"psi_252": round(v, 4), "p95": p95, "max": mx,
                              "status": "breach" if v > mx else ("watch" if v > p95 else "normal"),
                              "in_support": bool(lo <= last <= hi)}
    st = [v.get("status") for v in res["inputs"].values()]
    res["status"] = "breach" if "breach" in st else ("watch" if "watch" in st else "normal")
    if any(v.get("in_support") is False for v in res["inputs"].values()):
        res["status"] = "breach"
        res["support_note"] = "an input is outside its 2000-2026 training range"
    return res


def main():
    ref = build()
    write(ref)
    for c, r in ref["inputs"].items():
        print(f"{c}: rolling-252 PSI p50 {r['rolling_psi']['p50']} p95 {r['rolling_psi']['p95']} "
              f"max {r['rolling_psi_max']} (share > 0.25: {r['share_above_0.25']})")
    print("monitor_ref.json written")


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(HERE))
    main()
