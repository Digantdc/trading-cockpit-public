#!/usr/bin/env python3
"""rv_promotion_monitor.py -- M-019 promotion gate (decision D-008, owner-approved 2026-10-26).

THE DECISION. M-019's 21-session realised-vol forecast stays in SHADOW (Options Scanner
columns RV fcst 21d / VRP model only) until the first 60 matured LIVE sessions show it beating
the naive 20-session RV out of sample on the Scanner's own universe. Production VRP, Exp Move
and the Strategy Board P(model) keep their rv20 basis until then; nothing here touches them.

WHAT THIS ADDS (on top of model_rv_deploy.py's rolling-60 monitor, which mixes in the
embargoed backfill and re-reads a moving window):
  1. data/rv_promotion_sessions.csv -- APPEND-ONLY, one `issued` row per live as-of session the
     night it is first seen (count, mean forecast / naive / EWMA) and one `matured` row once its
     21-session target has closed (mean realised RV21, QLIKE of fcst_21 and of naive_21, the
     date-clustered loss differential, pool / extension split). Rows are never rewritten; a
     rerun skips any (event, asof) already present.
  2. data/rv_promotion_status.json -- rebuilt every run from (1): matured-session count, the
     cumulative interim read, the PRE-REGISTERED gate evaluation and two series the model card
     charts (monitoring_series on models/M-019-rv-forecaster/MODEL_CARD.json).

WHAT COUNTS. A session = an as-of date issued live (src=live) with >= MIN_POOL_ROWS pool rows
carrying both har_21 and naive_21 -- one-symbol stragglers (a stale name issued at its own last
bar) are logged as thin and never counted. Only ON-TIME rows are scored -- issued by the run
whose data date IS the row's as-of date. A late re-issue (a symbol with no newer bar,
re-forecast days later by a refit that has seen more matured targets, which overwrites the
original in the parquet log) is dropped, so every scored number is the one that was on the
page that night. A session matures when >= MATURE_SHARE of its scored rows have a realised RV21, or when
MATURE_LAG_DAYS calendar days have passed (then it is scored on what has matured).

THE GATE (pre-registered here, 2026-10-26, before any live session has matured). Evaluated on
the FIRST 60 counted sessions in as-of order -- never on a moving window, never re-run with
more sessions to rescue a miss:
  ELIGIBLE  all of: (a) pooled QLIKE ratio fcst_21 / naive_21 < 1.00 over the full Scanner
            universe; (b) one-sided Diebold-Mariano p < 0.05 that fcst_21 has the lower QLIKE --
            date-clustered loss differential (one value per session), Newey-West Bartlett L = 20,
            Harvey-Leybourne-Newbold correction, model_rv.dm_test; (c) neither segment loses to
            naive (pool har_21 ratio < 1.00, extension fcst_21 ratio < 1.00); (d) no `breach` line
            in the last 5 rolling-monitor lines (data/rv_forecast_monitor.csv).
  FAIL      ratio >= 1.00, or one-sided p < 0.05 that NAIVE is better.
  EXTEND    anything else: one further evaluation on the first 120 sessions with the same
            rules, where EXTEND becomes FAIL. No third look.
ELIGIBLE does not promote anything by itself: it opens the promotion change (M-019 v2.0 and the
VRP / Exp Move / Strategy Board consumers), which ships through the normal change path.

    python3 pipeline/rv_promotion_monitor.py           # standalone: rebuild targets, update
    python3 pipeline/rv_promotion_monitor.py --status  # print the status file

Nightly it runs inside `model_rv.py --deploy` (model_rv_deploy.deploy), after the forecast log
is written; a failure there is a warning and never blocks the forecast files.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402

SESSIONS_CSV = config.DATA_DIR / "rv_promotion_sessions.csv"
STATUS_JSON = config.DATA_DIR / "rv_promotion_status.json"
FORECAST_LOG = config.DATA_DIR / "rv_forecast_log.parquet"
MONITOR_CSV = config.DATA_DIR / "rv_forecast_monitor.csv"

DECISION = "D-008"
REGISTERED = "2026-10-26"
H = 21                      # forecast horizon, sessions
NEED = 60                   # first evaluation: the first 60 counted sessions
NEED_EXT = 120              # the one extension
DM_L = H - 1                # Newey-West bandwidth (overlap-implied minimum)
ALPHA = 0.05
MIN_POOL_ROWS = 100         # a session needs this many scoreable pool rows to count
MATURE_SHARE = 0.90
MATURE_LAG_DAYS = 45        # calendar days after which a session is scored on what matured
BREACH_LOOKBACK = 5

COLS = ["event", "asof", "recorded_at", "data_asof", "first_issued", "counted",
        "n", "n_pool", "n_ext", "n_late",
        "mean_fcst", "mean_har_pool", "mean_naive", "mean_ewma",
        "n_scored", "n_scored_pool", "n_scored_ext", "mean_actual",
        "qlike_fcst", "qlike_naive", "loss_diff", "win_share",
        "qlike_har_pool", "qlike_naive_pool", "qlike_fcst_ext", "qlike_naive_ext"]

RULE = {
    "decision": DECISION,
    "registered": REGISTERED,
    "population": ("every options.json name the nightly --deploy issues (the Scanner universe): "
                   "pool rows score har_21, extension rows score fcst_21 = ewma_21; naive = "
                   "trailing 20-session RV (what rv20 assumes)"),
    "session": (f"a live as-of date with >= {MIN_POOL_ROWS} scoreable pool rows, scored only on "
                "rows issued by the run whose data date is that as-of date; matures 21 trading sessions after issue"),
    "evaluate_at": f"the first {NEED} counted matured sessions (in as-of order); one extension to the first {NEED_EXT}",
    "eligible": ("(a) pooled QLIKE ratio fcst_21/naive_21 < 1.00; (b) one-sided Diebold-Mariano p "
                 f"< {ALPHA} (date-clustered, Newey-West L={DM_L}, HLN) that fcst_21 has the lower "
                 "QLIKE; (c) pool har_21 and extension fcst_21 ratios both < 1.00; (d) no breach "
                 f"in the last {BREACH_LOOKBACK} rolling-monitor lines"),
    "fail": f"ratio >= 1.00, or one-sided p < {ALPHA} that naive is better",
    "extend": f"anything else -> one more evaluation at {NEED_EXT}, where extend becomes fail",
    "on_eligible": ("open the promotion change (M-019 v2.0; VRP / Exp Move / Strategy Board "
                    "P(model) switch to fcst_21) through the normal change path"),
    "on_fail": "stay shadow; rerun the full race (python3 pipeline/model_rv.py) and revalidate the spec",
}


# ---------------------------------------------------------------- helpers
def _qlike(actual_pts, fcst_pts) -> np.ndarray:
    a = (np.asarray(actual_pts, float) / 100.0) ** 2
    f = (np.asarray(fcst_pts, float) / 100.0) ** 2
    return a / f - np.log(a / f) - 1.0


def _f(x, nd=5):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return round(x, nd) if math.isfinite(x) else None


def _day(x) -> str:
    return pd.Timestamp(x).strftime("%Y-%m-%d")


def _write_text_atomic(path: Path, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def read_sessions(path: Path | None = None) -> pd.DataFrame:
    path = Path(path) if path else SESSIONS_CSV
    if not path.exists():
        return pd.DataFrame(columns=COLS)
    df = pd.read_csv(path)
    return df.reindex(columns=COLS)


def append_rows(rows: list[dict], path: Path | None = None) -> int:
    """Append-only: rows whose (event, asof) already exist are skipped, nothing is rewritten."""
    path = Path(path) if path else SESSIONS_CSV
    if not rows:
        return 0
    old = read_sessions(path)
    have = set(zip(old["event"].astype(str), old["asof"].astype(str)))
    new = [r for r in rows if (r["event"], r["asof"]) not in have]
    if not new:
        return 0
    df = pd.DataFrame(new).reindex(columns=COLS)
    path.parent.mkdir(parents=True, exist_ok=True)
    head = not path.exists() or path.stat().st_size == 0
    with path.open("a") as fh:
        df.to_csv(fh, header=head, index=False)
    return len(new)


# ---------------------------------------------------------------- per-session records
def mark_late(log: pd.DataFrame) -> pd.DataFrame:
    """late = the row was issued by a run whose data date is AFTER the row's own as-of date: a
    symbol with no newer bar, re-forecast (and, in the parquet log, overwritten) by a refit
    that had seen more matured targets. Such a row is not what was on the page that night."""
    lg = log.copy()
    lg["asof"] = pd.to_datetime(lg["asof"]).astype("datetime64[ns]")
    run_date = lg.groupby(lg["issued"].astype(str))["asof"].transform("max")
    lg["late"] = lg["asof"] < run_date
    return lg


def _first_issue_rows(g: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """The session's on-time rows (see mark_late); the late re-issues are dropped."""
    late = g["late"].astype(bool) if "late" in g.columns else pd.Series(False, index=g.index)
    return g[~late], int(late.sum())


def issued_record(asof, g: pd.DataFrame, data_asof, run_at: str) -> dict:
    g1, late = _first_issue_rows(g)
    if g1.empty:                       # every row of this as-of date is a late re-issue
        return {"event": "issued", "asof": _day(asof), "recorded_at": run_at,
                "data_asof": _day(data_asof), "first_issued": None, "counted": False,
                "n": 0, "n_pool": 0, "n_ext": 0, "n_late": late}
    pool = g1[g1["pool"].astype(bool)]
    pool_ok = pool.dropna(subset=["har_21", "naive_21"])
    return {"event": "issued", "asof": _day(asof), "recorded_at": run_at,
            "data_asof": _day(data_asof), "first_issued": str(g1["issued"].astype(str).min()),
            "counted": bool(len(pool_ok) >= MIN_POOL_ROWS),
            "n": int(len(g1)), "n_pool": int(len(pool_ok)), "n_ext": int((~g1["pool"].astype(bool)).sum()),
            "n_late": late,
            "mean_fcst": _f(g1["fcst_21"].mean(), 3), "mean_har_pool": _f(pool["har_21"].mean(), 3),
            "mean_naive": _f(g1["naive_21"].mean(), 3), "mean_ewma": _f(g1["ewma_21"].mean(), 3)}


def matured_record(asof, g: pd.DataFrame, targets: pd.DataFrame, data_asof, run_at: str,
                   force: bool = False) -> dict | None:
    """The session's score once its targets have closed; None while it is still maturing."""
    g1, late = _first_issue_rows(g)
    sc = g1.dropna(subset=["fcst_21", "naive_21"])
    if sc.empty:
        return None
    m = sc.merge(targets, on=["symbol", "asof"], how="left")
    have = m["actual"].notna()
    if not force and have.mean() < MATURE_SHARE:
        return None
    m = m[have & (m["actual"] > 0) & (m["fcst_21"] > 0) & (m["naive_21"] > 0)]
    if m.empty:
        return None
    a = m["actual"].to_numpy(float)
    q_f = _qlike(a, m["fcst_21"].to_numpy(float))
    q_n = _qlike(a, m["naive_21"].to_numpy(float))
    pool = m["pool"].astype(bool).to_numpy()
    pm = m[pool].dropna(subset=["har_21"])
    q_hp = _qlike(pm["actual"].to_numpy(float), pm["har_21"].to_numpy(float)) if len(pm) else np.array([])
    q_np = _qlike(pm["actual"].to_numpy(float), pm["naive_21"].to_numpy(float)) if len(pm) else np.array([])
    pool_ok = g1[g1["pool"].astype(bool)].dropna(subset=["har_21", "naive_21"])
    return {"event": "matured", "asof": _day(asof), "recorded_at": run_at,
            "data_asof": _day(data_asof), "first_issued": str(g1["issued"].astype(str).min()),
            "counted": bool(len(pool_ok) >= MIN_POOL_ROWS),
            "n": int(len(g1)), "n_pool": int(len(pool_ok)), "n_ext": int((~g1["pool"].astype(bool)).sum()),
            "n_late": late,
            "n_scored": int(len(m)), "n_scored_pool": int(pool.sum()), "n_scored_ext": int((~pool).sum()),
            "mean_actual": _f(a.mean(), 3), "mean_fcst": _f(m["fcst_21"].mean(), 3),
            "mean_naive": _f(m["naive_21"].mean(), 3),
            "qlike_fcst": _f(q_f.mean()), "qlike_naive": _f(q_n.mean()),
            "loss_diff": _f((q_n - q_f).mean()), "win_share": _f((q_f < q_n).mean(), 4),
            "qlike_har_pool": _f(q_hp.mean()) if len(q_hp) else None,
            "qlike_naive_pool": _f(q_np.mean()) if len(q_np) else None,
            "qlike_fcst_ext": _f(q_f[~pool].mean()) if (~pool).any() else None,
            "qlike_naive_ext": _f(q_n[~pool].mean()) if (~pool).any() else None}


def session_rows(log: pd.DataFrame, targets: pd.DataFrame, data_asof, done: pd.DataFrame,
                 run_at: str | None = None) -> list[dict]:
    """New `issued` / `matured` rows for every live session not yet recorded."""
    run_at = run_at or time.strftime("%Y-%m-%dT%H:%M")
    lg = mark_late(log[log["src"].astype(str) == "live"])
    if lg.empty:
        return []
    tg = targets[["symbol", "asof", "actual"]].copy()
    tg["asof"] = pd.to_datetime(tg["asof"]).astype("datetime64[ns]")
    have = set(zip(done["event"].astype(str), done["asof"].astype(str)))
    out = []
    data_asof = pd.Timestamp(data_asof)
    for asof, g in lg.groupby("asof", sort=True):
        d = _day(asof)
        if ("issued", d) not in have:
            out.append(issued_record(asof, g, data_asof, run_at))
        if ("matured", d) not in have:
            force = (data_asof - pd.Timestamp(asof)).days >= MATURE_LAG_DAYS
            rec = matured_record(asof, g, tg, data_asof, run_at, force=force)
            if rec:
                out.append(rec)
    return out


# ---------------------------------------------------------------- the gate
def _dm_one_sided(d: np.ndarray, M=None) -> dict:
    """One-sided DM on the per-session loss differential d = QLIKE(naive) - QLIKE(fcst)
    (positive = forecast better), via model_rv.dm_test so the validated implementation is the
    one used. p_fcst: H0 fcst no better; p_naive: H0 naive no better."""
    if M is None:
        import model_rv as M
    n = len(d)
    idx = pd.Series(pd.RangeIndex(n))
    r = M.dm_test(pd.Series(d), pd.Series(np.zeros(n)), idx, H)
    stat = r.get("dm_stat")
    if stat is None:
        return {"dm_stat": None, "p_fcst_better": None, "p_naive_better": None, "n_sessions": n,
                "note": r.get("note")}
    p2 = float(r["p_value"])
    p_f = p2 / 2 if stat > 0 else 1 - p2 / 2
    return {"dm_stat": round(float(stat), 4), "p_fcst_better": _f(p_f, 6),
            "p_naive_better": _f(1 - p_f, 6), "n_sessions": n, "bandwidth_L": r.get("bandwidth_L")}


def _pooled(rows: pd.DataFrame, num: str, den: str, w: str) -> float | None:
    r = rows.dropna(subset=[num, den, w])
    if r.empty:
        return None
    wn = r[w].astype(float)
    a, b = float((r[num].astype(float) * wn).sum()), float((r[den].astype(float) * wn).sum())
    return _f(a / b, 4) if b > 0 else None


def summarise(m: pd.DataFrame, M=None) -> dict:
    """Cumulative read over a set of matured counted sessions."""
    if m.empty:
        return {"n_sessions": 0}
    dm = _dm_one_sided(m["loss_diff"].astype(float).to_numpy(), M) if len(m) >= 30 else \
        {"dm_stat": None, "p_fcst_better": None, "p_naive_better": None, "n_sessions": len(m),
         "note": "fewer than 30 sessions -- no DM"}
    return {"n_sessions": int(len(m)), "window": [str(m["asof"].iloc[0]), str(m["asof"].iloc[-1])],
            "n_rows": int(m["n_scored"].sum()),
            "qlike_fcst": _f((m["qlike_fcst"] * m["n_scored"]).sum() / m["n_scored"].sum()),
            "qlike_naive": _f((m["qlike_naive"] * m["n_scored"]).sum() / m["n_scored"].sum()),
            "ratio_fcst_naive": _pooled(m, "qlike_fcst", "qlike_naive", "n_scored"),
            "ratio_pool_har_naive": _pooled(m, "qlike_har_pool", "qlike_naive_pool", "n_scored_pool"),
            "ratio_ext_fcst_naive": _pooled(m, "qlike_fcst_ext", "qlike_naive_ext", "n_scored_ext"),
            "sessions_fcst_wins": _f((m["loss_diff"].astype(float) > 0).mean(), 4),
            "mean_actual": _f((m["mean_actual"] * m["n_scored"]).sum() / m["n_scored"].sum(), 3),
            "mean_fcst": _f((m["mean_fcst"] * m["n_scored"]).sum() / m["n_scored"].sum(), 3),
            "dm": dm}


def _recent_breach(path: Path | None = None, k: int = BREACH_LOOKBACK) -> bool | None:
    path = Path(path) if path else MONITOR_CSV
    try:
        st = pd.read_csv(path)["status"].astype(str).tail(k)
    except (OSError, ValueError, KeyError):
        return None
    return bool((st == "breach").any())


def evaluate(s: dict, breach: bool | None, final: bool) -> dict:
    ratio = s.get("ratio_fcst_naive")
    dm = s.get("dm") or {}
    pf, pn = dm.get("p_fcst_better"), dm.get("p_naive_better")
    rp, re_ = s.get("ratio_pool_har_naive"), s.get("ratio_ext_fcst_naive")
    checks = {
        "a_ratio_lt_1": ratio is not None and ratio < 1.0,
        "b_dm_p_lt_alpha": pf is not None and pf < ALPHA,
        "c_segments_lt_1": (rp is not None and rp < 1.0) and (re_ is None or re_ < 1.0),
        "d_no_recent_breach": breach is False,
    }
    if all(checks.values()):
        verdict = "eligible"
    elif (ratio is not None and ratio >= 1.0) or (pn is not None and pn < ALPHA):
        verdict = "fail"
    else:
        verdict = "fail" if final else "extend"
    return {"verdict": verdict, "checks": checks}


def projected_dates(counted_asofs: list[str]) -> dict:
    """When the 60th / 120th counted session is issued and matures: its real as-of date once it
    exists, else the last counted session plus the sessions still needed, on the NYSE calendar.
    An estimate -- it assumes no further missed --deploy nights (a missed night is a session
    lost for good, which pushes both dates out by one session)."""
    try:
        from market_calendar import NYSECalendar
        bday = pd.offsets.CustomBusinessDay(calendar=NYSECalendar())
    except Exception:                                    # calendar unavailable -> weekdays
        bday = pd.offsets.BDay()
    out = {}
    if not counted_asofs:
        return out
    k, last = len(counted_asofs), pd.Timestamp(counted_asofs[-1])
    for need in (NEED, NEED_EXT):
        nth = pd.Timestamp(counted_asofs[need - 1]) if k >= need else last + (need - k) * bday
        out[f"session_{need}_asof"] = _day(nth)
        out[f"session_{need}_matures"] = _day(nth + H * bday)
    out["assumes"] = "every remaining NYSE session is issued by the nightly --deploy"
    return out


def build_status(sessions: pd.DataFrame, data_asof, breach: bool | None, M=None) -> dict:
    iss = sessions[sessions["event"] == "issued"].copy()
    mat = sessions[sessions["event"] == "matured"].copy()
    mat = mat[mat["counted"].astype(str).str.lower() == "true"].sort_values("asof")
    iss_c = iss[iss["counted"].astype(str).str.lower() == "true"].sort_values("asof")
    n = int(len(mat))
    first = iss_c["asof"].iloc[0] if len(iss_c) else None
    gate = {"state": "accruing", "evaluations": []}
    for need, final in ((NEED, False), (NEED_EXT, True)):
        if n < need:
            break
        s = summarise(mat.head(need), M)
        e = evaluate(s, breach, final)
        gate["evaluations"].append({"at": need, **e, "summary": s})
        gate["state"] = e["verdict"]
        if e["verdict"] != "extend":
            break
    # series for the card: cumulative matured count by the data date it was recorded on, and
    # each matured session's own QLIKE ratio
    ser_n = {}
    if n:
        cum = mat.sort_values(["data_asof", "asof"]).groupby("data_asof").size().cumsum()
        ser_n = {str(k): int(v) for k, v in cum.items()}
    ser_r = {str(r["asof"]): _f(float(r["qlike_fcst"]) / float(r["qlike_naive"]), 4)
             for _, r in mat.iterrows() if float(r["qlike_naive"] or 0) > 0}
    ser_i = {str(a): i + 1 for i, a in enumerate(iss_c["asof"])}   # counted sessions issued so far
    return {
        "as_of": _day(data_asof), "built": time.strftime("%Y-%m-%dT%H:%M"),
        "model_id": "M-019", "decision": DECISION, "rule": RULE,
        "sessions_issued_live": int(len(iss)), "sessions_counted": int(len(iss_c)),
        "first_counted_asof": first, "matured_counted": n, "need": NEED,
        "progress": f"{n} / {NEED} matured live sessions",
        "projection": projected_dates([str(a) for a in iss_c["asof"]]),
        "interim": summarise(mat, M) if n else {"n_sessions": 0,
                                                "note": "no live session has matured yet"},
        "recent_breach": breach,
        "gate": gate,
        "series": {"issued_live_sessions": ser_i, "matured_live_sessions": ser_n,
                   "session_qlike_ratio": ser_r},
    }


# ---------------------------------------------------------------- entry points
def update(log: pd.DataFrame, targets: pd.DataFrame, data_asof, M=None,
           sessions_path: Path | None = None, status_path: Path | None = None,
           monitor_path: Path | None = None) -> dict:
    """Nightly hook: append new session rows, rebuild the status file, return the status."""
    done = read_sessions(sessions_path)
    added = append_rows(session_rows(log, targets, data_asof, done), sessions_path)
    st = build_status(read_sessions(sessions_path), data_asof, _recent_breach(monitor_path), M)
    st["rows_added"] = added
    _write_text_atomic(Path(status_path) if status_path else STATUS_JSON,
                       json.dumps(st, indent=1, allow_nan=False))
    return st


def _targets_from_panel(M) -> tuple[pd.DataFrame, pd.Timestamp]:
    import model_rv_deploy as D
    universe = M.select_universe(use_cache=True)
    pool = universe["equities"] + universe["indices"]
    panel = pd.concat([M.build_panel(universe["equities"], source="ohlcv"),
                       M.build_panel(universe["indices"], source="benchmarks")], ignore_index=True)
    ext = D.build_extension([s for s in D.options_symbols() if s not in set(pool)], M)
    cols = ["symbol", "date", f"rv_fwd_{H}"]
    src = panel[cols] if ext.empty else pd.concat([panel[cols], ext[cols]], ignore_index=True)
    tg = src.rename(columns={"date": "asof", f"rv_fwd_{H}": "actual"}).dropna(subset=["actual"])
    return tg, pd.Timestamp(panel["date"].max())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="M-019 promotion gate (D-008)")
    ap.add_argument("--status", action="store_true", help="print the status file and exit")
    args = ap.parse_args(argv)
    if args.status:
        print(STATUS_JSON.read_text() if STATUS_JSON.exists() else "no status yet")
        return 0
    import model_rv as M
    tg, data_asof = _targets_from_panel(M)
    st = update(pd.read_parquet(FORECAST_LOG), tg, data_asof, M)
    print(f"M-019 gate: {st['progress']}, state {st['gate']['state']}, +{st['rows_added']} rows "
          f"-> {SESSIONS_CSV.name}, {STATUS_JSON.name}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
