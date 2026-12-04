#!/usr/bin/env python3
"""M-025 regime model — thin runner. Model code and the validation record live in models/M-025/.

  python3 pipeline/model_regime.py --score    # nightly (< 60 s): web/data/regime.json + forward ledger row
  python3 pipeline/model_regime.py --refit    # quarterly retrain on the frozen spec -> models/M-025/artifacts/params_v1.json
  python3 pipeline/model_regime.py --check    # validate web/data/regime.json against the contract

Reads data/xasset_history.parquet only (TradingView bars, final), no network, no IBKR. --score never raises:
on an error it keeps the last good numbers, marks status 'failed' with the error, and exits 0.
status: 'ok' | 'stale' (VIX's last close older than the SPY session used, or the newest session more than
2 weekdays behind the run date: no ledger row) | 'suspended' (kill switch: the file models/M-025/SUSPENDED
exists; p_riskoff_21d is withheld, the ledger keeps a shadow row) | 'failed'.

What it publishes (SPEC: models/M-025/SPEC.md): p_riskoff_21d = P(SPY's 21-session return < -5 % OR VIX at
t+21 above its trailing-year 80th percentile | the close of t), from the frozen champion (artifacts/
champion_frozen.json), plus the HMM-3 filtered state as a DESCRIPTIVE regime label, every variant's
probability for the forward scoreboard, and the scoreboard summary once forecasts mature.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
import traceback
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
M025 = ROOT / "models" / "M-025"
CODE = M025 / "code"
for p in (str(CODE), str(Path(__file__).resolve().parent)):
    if p not in sys.path:
        sys.path.insert(0, p)

import regime_data as D  # noqa: E402
import regime_models as RM  # noqa: E402
import hmm as HMM  # noqa: E402
import monitor_ref as MON  # noqa: E402

PARAMS = M025 / "artifacts" / "params_v1.json"
RESULTS_DEV = M025 / "artifacts" / "results_dev.json"
RESULTS_HO = M025 / "artifacts" / "results_holdout.json"
OUT_JSON = ROOT / "web" / "data" / "regime.json"
LEDGER = M025 / "forward" / "ledger.csv"
MONITOR_REF = M025 / "artifacts" / "monitor_ref.json"      # input-drift bands (code/monitor_ref.py, E015)
SUSPEND_FLAG = M025 / "SUSPENDED"                           # kill switch: exists -> publication suspended
STALE_AGE_BDAYS = 2        # newest session more than 2 weekdays behind the run date -> stale (holiday/pre-close = 1)
REQUIRED = ("as_of", "p_riskoff_21d", "state", "state_label", "features_used", "model_version", "calibration_note")
LEDGER_COLS = ["as_of", "logged_utc", "model_version", "champion", "p_champion"] + [f"p_{v}" for v in RM.VARIANTS] + [
    "state", "state_label", "p_stress", "matures_est", "y", "y_spy", "y_vix", "r21", "matured_on"]
TARGET_TEXT = ("risk-off = SPY's 21-session return below -5% OR VIX's close 21 sessions ahead above the 80th "
               "percentile of its trailing year (252 closes)")


def _utc():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _atomic_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False, default=float))
    os.replace(tmp, path)


def _atomic_csv(path: Path, df: pd.DataFrame):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    df.to_csv(tmp, index=False)
    os.replace(tmp, path)


def _r(x, n=4):
    try:
        return None if x is None or not np.isfinite(float(x)) else round(float(x), n)
    except Exception:
        return None


def _key(d, K):
    return d[K] if K in d else d[str(K)]


# ------------------------------------------------------------------ scoring core
def compute(panel: pd.DataFrame, params: dict) -> dict:
    """All variant probabilities and the HMM state at the last panel session."""
    F = params["features"]
    fit = params["fit"]
    pc = tuple(params["persist_cols"])
    X = panel[F].to_numpy(float)
    T = len(panel)
    last = T - 1
    flag = panel["flag_count"].to_numpy(float) if "flag_count" in panel.columns else None
    p, states = RM.predict_fold(fit, X, np.array([last]), flag=flag, persist_cols=pc, label="y", e=T)
    champ = params["champion"]
    probs = {k: _r(v[0], 4) for k, v in p.items()}
    st3 = states.get("M3")
    labels = RM.STATE_LABELS[3]
    if st3 is not None and np.isfinite(st3[0]).all():
        sp = st3[0]
        state = int(np.argmax(sp))
    else:
        sp, state = None, None
    m3r = fit["labels"]["y"]["M3"]["r"]
    complete_champ = bool(np.isfinite(X[last, list(pc)]).all()) if champ in ("B1",) else bool(
        np.isfinite(X[last]).all())
    return {"probs": probs, "p": probs.get(champ), "state": state,
            "state_label": labels[state] if state is not None else None,
            "state_probs": {labels[i]: _r(sp[i], 4) for i in range(3)} if sp is not None else None,
            "state_forward_rate": {labels[i]: _r(m3r[i], 4) for i in range(3)},
            "complete_champion_inputs": complete_champ, "complete_state_inputs": bool(np.isfinite(X[last]).all()),
            "inputs": {c: _r(panel[c].iloc[last], 4) for c in F}}


def _bands(p):
    if p is None:
        return None
    return "calm" if p < 0.25 else ("elevated" if p < 0.50 else "risk-off likely")


def freshness(raw: dict, as_of: pd.Timestamp) -> dict:
    out = {}
    for k, s in raw.items():
        if s is None or len(s) == 0:
            out[D.SYM.get(k, k)] = None
            continue
        last = s.index[-1]
        out[D.SYM.get(k, k)] = {"last": str(last.date()), "lag_bdays": int(np.busday_count(last.date(), as_of.date()))}
    return out


def staleness(raw: dict, as_of: pd.Timestamp, today) -> tuple:
    """(age_bdays, reasons). Stale when VIX's last final close is older than the SPY session used as as_of (the
    panel forward-fills VIX up to 3 sessions, which would silently reuse a lagging bar), or when as_of is more than
    STALE_AGE_BDAYS weekdays behind the run date (a dead store). A US holiday or a run before the US close gives 1."""
    reasons = []
    vix = raw.get("vix")
    vix = vix.dropna() if vix is not None else None
    if vix is None or not len(vix):
        reasons.append("no CBOE:VIX close in the store")
    elif vix.index[-1] < as_of:
        reasons.append(f"CBOE:VIX last final close {vix.index[-1].date()} is older than the SPY session {as_of.date()}")
    td = pd.Timestamp(today).date()
    age = max(0, int(np.busday_count((as_of + pd.Timedelta(days=1)).date(), td)))
    if age > STALE_AGE_BDAYS:
        reasons.append(f"newest SPY session {as_of.date()} is {age} weekdays behind the run date {td}")
    return age, reasons


# ------------------------------------------------------------------ forward ledger
def update_ledger(ledger: Path, panel: pd.DataFrame, row: dict) -> pd.DataFrame:
    if ledger.exists():
        led = pd.read_csv(ledger, dtype={"as_of": str})
    else:
        led = pd.DataFrame(columns=LEDGER_COLS)
    if row["as_of"] not in set(led["as_of"].astype(str)):
        new = pd.DataFrame([row], columns=LEDGER_COLS)
        led = new if led.empty else pd.concat([led, new], ignore_index=True)
    # fill matured outcomes (the label at as_of exists once session as_of+21 has closed)
    lab = panel[["y", "y_spy", "y_vix", "r21"]]
    idx = panel.index
    for i, r in led.iterrows():
        if pd.notna(r.get("y")) and str(r.get("y")) != "":
            continue
        t = pd.Timestamp(r["as_of"])
        if t in lab.index and pd.notna(lab.at[t, "y"]):
            pos = idx.get_loc(t)
            led.at[i, "y"] = lab.at[t, "y"]
            led.at[i, "y_spy"] = lab.at[t, "y_spy"]
            led.at[i, "y_vix"] = lab.at[t, "y_vix"]
            led.at[i, "r21"] = round(float(lab.at[t, "r21"]), 5)
            led.at[i, "matured_on"] = str(idx[pos + D.H].date())
    led = led[LEDGER_COLS]
    _atomic_csv(ledger, led)
    return led


def scoreboard(led: pd.DataFrame, champion: str) -> dict:
    led = led.copy()
    for c in [f"p_{v}" for v in RM.VARIANTS] + ["y"]:
        led[c] = pd.to_numeric(led[c], errors="coerce")
    m = led[led["y"].notna()]
    out = {"started": str(led["as_of"].min()) if len(led) else None, "logged": int(len(led)),
           "matured": int(len(m)), "champion": champion,
           "next_matures": (str(led.loc[led["y"].isna(), "matures_est"].min()) if led["y"].isna().any() else None),
           "note": "daily forecasts with 21-session windows overlap: roughly one independent outcome per 21 rows; "
                   "no verdict before 63 matured rows (3 months)"}
    if len(m):
        y = m["y"].to_numpy(float)
        out["base_rate"] = _r(y.mean())
        out["brier"] = {v: _r(np.mean((m[f"p_{v}"].to_numpy(float) - y) ** 2), 5) for v in RM.VARIANTS
                        if m[f"p_{v}"].notna().all()}
        b0 = out["brier"].get("B0")
        bc = out["brier"].get(champion)
        out["bss_champion"] = _r(1 - bc / b0) if b0 and bc is not None and b0 > 0 else None
        out["verdict"] = "too early" if len(m) < 63 else ("champion ahead of climatology" if (out["bss_champion"] or 0) > 0
                                                         else "champion NOT ahead of climatology")
    else:
        out["verdict"] = "no forecast has matured yet"
    return out


# ------------------------------------------------------------------ the document
def calibration_note(dev: dict | None, ho: dict | None, champ: str) -> str:
    try:
        v = dev["pooled"]["variants"][champ]
        h = ho["pooled"]["variants"][champ] if ho else None
        s = (f"Walk-forward 2007-2023 (n={dev['pooled']['n']:,} sessions, {dev['pooled']['episodes']} risk-off "
             f"episodes): Brier {v['brier']:.3f} vs {dev['pooled']['variants']['B0']['brier']:.3f} for the base rate "
             f"(skill {v['bss']:.2f}, 95% CI {v['bss_ci'][0]:.2f} to {v['bss_ci'][1]:.2f}), AUC {v['auc']:.2f}, "
             f"calibration slope {v['calib_slope']:.2f}, ECE {v['ece']:.3f}.")
        if h:
            s += (f" Hold-out 2024-2026 (n={ho['pooled']['n']}, {ho['pooled']['episodes']} episodes): skill "
                  f"{h['bss']:.2f} (CI {h['bss_ci'][0]:.2f} to {h['bss_ci'][1]:.2f}), AUC {h['auc']:.2f}.")
        s += " Probabilities are level-valid between about 0.05 and 0.55; the model rarely says more."
        return s
    except Exception:
        return "validation record unavailable"


def build_doc(params, comp, as_of, fresh, sb, status, dev, ho) -> dict:
    champ = params["champion"]
    p = comp["p"]
    use_state = params.get("state_source") == "M3"
    vd = dev["pooled"]["variants"] if dev else {}
    doc = {
        "schema": "regime/v1", "model_id": "M-025", "model_version": params["model_version"],
        "generated_utc": _utc(), "status": status, "as_of": str(as_of.date()),
        "horizon_sessions": D.H, "target": TARGET_TEXT,
        "p_riskoff_21d": p,
        "base_rate": _r(params["fit"]["labels"]["y"]["base"]),
        "champion": {"id": champ, "name": RM.NAMES.get(champ, champ)},
        "state": comp["state"] if use_state else None,
        "state_label": (comp["state_label"] if use_state else _bands(p)),
        "state_source": ("HMM-3 filtered regime of the 11-input gauge panel (descriptive; forward odds are "
                         "p_riskoff_21d)" if use_state else "bands of p_riskoff_21d"),
        "state_probs": comp["state_probs"] if use_state else None,
        "state_forward_rate": comp["state_forward_rate"] if use_state else None,
        "features_used": ["vix_pct1y", "spy_ret21"] if champ == "B1" else params["features"],
        "state_features": params["features"],
        "inputs": comp["inputs"],
        "variants": comp["probs"],
        "verdict": ("No regime model (HMM 2/3 states, Gaussian mixture 2/3) beats the logistic baseline out of "
                    "sample, and the 11-input logistic baseline does not beat the base rate with confidence. "
                    "A two-input persistence logistic (VIX's percentile in its trailing year + SPY's 21-session "
                    "return) beats them all and is the published probability."),
        "calibration_note": calibration_note(dev, ho, champ),
        "validation": {"rating": "FIT WITH CONDITIONS (context only; self-validated)",
                       "dev": {k: vd.get(k, {}).get("brier") for k in RM.VARIANTS if k in vd},
                       "dev_auc": {k: vd.get(k, {}).get("auc") for k in RM.VARIANTS if k in vd},
                       "docs": "models/M-025/docs/DEV_M-025_v1.md, VAL_M-025_v1.md"},
        "scoreboard": sb,
        "freshness": fresh,
        "train": {"first": params["train_first"], "last_label": params["train_last_label"],
                  "fitted_utc": params["fitted_at_utc"]},
    }
    if not comp["complete_state_inputs"]:
        doc["state_note"] = "one or more state inputs missing at as_of; the state is propagated from the last complete day"
    return doc


def score(raw=None, params=None, out_json: Path = OUT_JSON, ledger: Path = LEDGER, today=None,
          with_flags: bool | None = None, monitor_ref: Path | None = MONITOR_REF,
          suspend_flag: Path | None = SUSPEND_FLAG) -> dict:
    t0 = time.time()
    params = params if params is not None else json.loads(PARAMS.read_text())
    injected = raw is not None
    raw = raw if injected else D.load_raw()
    wf = (not injected) if with_flags is None else with_flags     # B2's six flags only from the real store
    panel = D.build_panel(raw, with_flags=wf)
    if "flag_count" not in panel.columns:
        panel["flag_count"] = np.nan
    as_of = panel.index[-1]
    comp = compute(panel, params)
    age, reasons = staleness(raw, as_of, today if today is not None else dt.date.today())
    if not (comp["complete_champion_inputs"] and comp["p"] is not None):
        reasons.insert(0, "a champion input is missing at as_of")
    fresh_ok = not reasons                                  # the ledger only takes rows built on fresh inputs
    suspended = suspend_flag is not None and Path(suspend_flag).exists()
    status = "suspended" if suspended else ("ok" if fresh_ok else "stale")
    fresh = freshness(raw, as_of)
    row = {"as_of": str(as_of.date()), "logged_utc": _utc(), "model_version": params["model_version"],
           "champion": params["champion"], "p_champion": comp["p"],
           **{f"p_{v}": comp["probs"].get(v) for v in RM.VARIANTS},
           "state": comp["state"], "state_label": comp["state_label"],
           "p_stress": (comp["state_probs"] or {}).get("stress"),
           "matures_est": str(np.busday_offset(as_of.date(), D.H, roll="forward")),
           "y": None, "y_spy": None, "y_vix": None, "r21": None, "matured_on": None}
    led = update_ledger(ledger, panel, row) if fresh_ok else (
        pd.read_csv(ledger, dtype={"as_of": str}) if ledger.exists() else pd.DataFrame(columns=LEDGER_COLS))
    sb = scoreboard(led, params["champion"])
    dev = json.loads(RESULTS_DEV.read_text()) if RESULTS_DEV.exists() else None
    ho = json.loads(RESULTS_HO.read_text()) if RESULTS_HO.exists() else None
    doc = build_doc(params, comp, as_of, fresh, sb, status, dev, ho)
    doc["age_bdays"] = age
    doc["stale_reasons"] = reasons
    if suspended:
        doc["p_riskoff_21d"] = None
        try:
            why = Path(suspend_flag).read_text().strip()
        except Exception:
            why = ""
        doc["suspended_reason"] = (why or "publication suspended by the owner (kill switch)")[:300]
    try:
        ref = json.loads(Path(monitor_ref).read_text()) if monitor_ref is not None and Path(monitor_ref).exists() else None
        doc["monitoring"] = MON.assess(ref, panel, MON.md5(PARAMS) if PARAMS.exists() else None) if ref else None
    except Exception as e:                                  # drift read is advisory; never blocks the score
        doc["monitoring"] = {"status": "unavailable", "error": f"{type(e).__name__}: {e}"}
    doc["runtime_s"] = round(time.time() - t0, 2)
    _atomic_json(out_json, doc)
    return doc


def fit_params_for_test(raw: dict, n_restarts: int = 1) -> dict:
    """Small production-shaped params dict from synthetic data (unit tests only)."""
    panel = D.build_panel(raw, with_flags=False)
    F = [c for c in D.CANDIDATES if c not in ("rv21_log", "hy_oas")]
    X = panel[F].to_numpy(float)
    ok = ~np.isnan(X).any(axis=1)
    first = int(np.argmax(ok))
    panel = panel.iloc[first:]
    X = X[first:]
    old = RM.N_RESTARTS
    RM.N_RESTARTS = n_restarts
    try:
        fit = RM.fit_fold(X, {"y": panel["y"].to_numpy(float)}, len(panel), flag=None,
                          vix_col=F.index("vix_log"), persist_cols=(F.index("vix_pct1y"), F.index("spy_ret21")))
    finally:
        RM.N_RESTARTS = old
    return {"model_version": "test", "fitted_at_utc": _utc(), "features": F,
            "persist_cols": [F.index("vix_pct1y"), F.index("spy_ret21")], "vix_col": F.index("vix_log"),
            "champion": "B1", "state_source": "M3", "train_first": str(panel.index[0].date()),
            "train_last_label": str(panel.index[-22].date()), "fit": fit}


def check(path: Path = OUT_JSON) -> list:
    errs = []
    try:
        d = json.loads(path.read_text())
    except Exception as e:
        return [f"unreadable: {e}"]
    for k in REQUIRED:
        if k not in d:
            errs.append(f"missing {k}")
    p = d.get("p_riskoff_21d")
    if d.get("status") == "ok" and not (isinstance(p, (int, float)) and 0 <= p <= 1):
        errs.append(f"p_riskoff_21d out of range: {p}")
    if len(json.dumps(d)) > 20_000:
        errs.append("regime.json larger than 20 KB")
    return errs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--score", action="store_true")
    g.add_argument("--refit", action="store_true")
    g.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    if a.refit:
        import walkforward as W
        W.final_fit()
        MON.write(MON.build())                                  # drift bands follow the new training window
        print("monitor_ref.json rebuilt")
        return 0
    if a.check:
        errs = check()
        print("regime.json OK" if not errs else "\n".join(errs))
        return 1 if errs else 0
    try:
        doc = score()
        print(f"M-025 regime: as_of {doc['as_of']} p_riskoff_21d={doc['p_riskoff_21d']} state={doc['state_label']} "
              f"status={doc['status']} ({doc['runtime_s']}s)")
    except Exception as e:                                       # never break the nightly
        print(f"ERROR model_regime --score: {type(e).__name__}: {e}", file=sys.stderr)
        traceback.print_exc()
        try:
            prev = json.loads(OUT_JSON.read_text()) if OUT_JSON.exists() else {}
        except Exception:
            prev = {}
        prev.update({"status": "failed", "error": f"{type(e).__name__}: {e}", "generated_utc": _utc()})
        for k in REQUIRED:
            prev.setdefault(k, None)
        _atomic_json(OUT_JSON, prev)
    return 0


if __name__ == "__main__":
    sys.exit(main())
