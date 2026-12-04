#!/usr/bin/env python3
"""model_rv_deploy.py -- nightly deploy mode for M-019, the realized-vol forecaster.

Entry point: `python3 pipeline/model_rv.py --deploy`. The code lives here so the validated
model file only gains a flag; `python3 pipeline/model_rv_deploy.py` runs the same thing.

WHAT --deploy DOES -- no walk-forward race, no card/doc rewrite, ~15 s on the full set:
  1. select_universe()     the CACHED validated pool (data/rv_universe.json: top-300 liquid US
                           names + 6 index ETFs). Never re-ranked here, so the fit population
                           is exactly the one the walk-forward validated.
  2. build_panel()         that pool, plus every symbol in web/data/options.json outside it
                           (the "extension"). The HAR fit is POOLED -- one regression per
                           horizon across all pool symbols -- so its coefficients apply to any
                           name with 22+ bars; extension rows never enter the fit.
  3. deployed_forecasts()  refit on all matured pool history; forecasts for pool + extension.
  4. data/rv_forecast.parquet (the full run's schema) and web/data/rv_forecast.json:
        {as_of, model_id, method, run:{...}, rows:[{symbol, har_5, har_21, har_63, naive_21,
         ewma_21, asof, fcst_21, pool}]}
     one row per symbol at its own latest bar, 1 dp, vol points (same units as iv30/rv20).
     fcst_21 is the 21-session forecast a consumer should use: har_21 inside the pool,
     ewma_21 outside it -- the 2025-26 out-of-population check (oop_check below) found EWMA
     beat the pooled HAR on names outside the pool, while HAR beat EWMA inside it.
     (Top-level key is `run`, never `meta`: app.js hydrateMeta() treats `meta` as per-symbol.)
  5. Monitoring: today's issued forecasts go to data/rv_forecast_log.parquet, and one line per
     data date to data/rv_forecast_monitor.csv: QLIKE of har_21 vs realised RV21 over the
     latest 60 MATURED as-of sessions (an as-of date matures 21 sessions after issue), its
     ratio to naive rv20, and ok/watch/breach against the validated walk-forward ratio.
     It scores forecasts AS ISSUED, never a refit. The first run seeds the log with an
     embargoed backfill (src=backfill: HAR fit only on targets that had matured before the
     first backfill date) so the monitor has a baseline from day one; live rows take over
     as the window rolls forward. A monitoring failure never blocks the forecast files.
  6. Promotion gate (D-008, 2026-10-26): rv_promotion_monitor.update() appends one `issued`
     and, 21 sessions later, one `matured` row per LIVE as-of session to the append-only
     data/rv_promotion_sessions.csv and rebuilds data/rv_promotion_status.json (matured-session
     count, QLIKE fcst_21 vs naive, the pre-registered 60-session evaluation). Production VRP /
     Exp Move / Strategy Board stay on rv20 until that gate reads eligible.

Other entry points (not nightly):
    python3 pipeline/model_rv_deploy.py --oop-check    # out-of-population check, ~10 s
    python3 pipeline/model_rv_deploy.py --stamp-card   # deploy status/changelog/monitoring
                                                       # plan onto MODEL_CARD.json, no race
model_rv.write_model_card() applies the same stamp on a full re-run, so a fresh race does not
silently revert the card to validated-not-deployed.
"""
from __future__ import annotations

import argparse
import hashlib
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

DEPLOY_DATE = "2026-10-16"
CARD_STATUS = "deployed (shadow columns)"
CARD_VERSION = "v1.2"
PROMOTION_DATE = "2026-10-26"     # D-008: shadow until the 60-session QLIKE gate passes

OUT_JSON = config.WEB_DATA_DIR / "rv_forecast.json"
FORECAST_LOG = config.DATA_DIR / "rv_forecast_log.parquet"
MONITOR_CSV = config.DATA_DIR / "rv_forecast_monitor.csv"
OPTIONS_JSON = config.WEB_DATA_DIR / "options.json"

STALE_DAYS = 10             # calendar days: a symbol whose last bar is older stays out of the JSON
MONITOR_H = 21
MONITOR_WINDOW = 60         # matured as-of sessions per monitor line
WATCH_MARGIN = 0.10         # ratio above the validated one by more than this -> watch
BACKFILL_SESSIONS = 90      # first run only: 60-session window + 21 to mature + slack
REFERENCE_RATIO_FALLBACK = 0.7449   # walk-forward HAR/naive QLIKE, h=21 (card, 2026-09-04)

JSON_FIELDS = ("har_5", "har_21", "har_63", "naive_21", "ewma_21")
LOG_COLS = ["symbol", "asof", "har_21", "naive_21", "ewma_21", "fcst_21", "pool", "src", "issued"]
MONITOR_COLS = ["run_at", "data_asof", "h", "window_start", "window_end", "n_dates", "live_share",
                "pool_n", "pool_symbols", "qlike_har", "qlike_naive", "qlike_ewma",
                "ratio_har_naive", "ratio_har_ewma", "bias_pct",
                "ext_n", "ext_symbols", "ext_qlike_fcst", "ext_qlike_naive", "ext_ratio_fcst_naive",
                "coverage", "reference_ratio", "status"]

METHOD = (
    "M-019 realized-vol forecaster, SHADOW columns (status: deployed (shadow columns), "
    f"{DEPLOY_DATE}). Annualised realised vol forecasts in vol points (same units as iv30/rv20) "
    "over the next 5/21/63 trading sessions, one row per symbol at its latest bar (asof). "
    "har_* = pooled HAR-RV (Corsi: log RV on 1/5/22-session lags, Duan smearing) refit nightly "
    "on the validated pool (top-300 liquid US + 6 index ETFs; walk-forward 2021-26 QLIKE 0.745x "
    "naive at 21 sessions). naive_21 = trailing 20-session RV (what rv20 assumes); ewma_21 = "
    "RiskMetrics EWMA(0.94). pool=false rows are options.json names outside the pool: har_* "
    "applies the pool's coefficients out of population, so fcst_21 = ewma_21 there (EWMA beat "
    "HAR out of population in a 2025-26 holdout) and fcst_21 = har_21 in the pool. "
    "VRP model = iv30 - fcst_21.")


def _model_rv():
    import model_rv
    return model_rv


# ---------------------------------------------------------------- small IO helpers
def _tmp(path: Path) -> Path:
    return path.with_name(f".{path.name}.{os.getpid()}.tmp")


def _write_text_atomic(path: Path, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = _tmp(path)
    tmp.write_text(text)
    os.replace(tmp, path)


def _write_parquet_atomic(df: pd.DataFrame, path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = _tmp(path)
    df.to_parquet(tmp, index=False)
    os.replace(tmp, path)


def _r1(x):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return round(x, 1) if math.isfinite(x) else None


def _f(x, nd=4):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return round(x, nd) if math.isfinite(x) else None


def _ns(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s).astype("datetime64[ns]")


# ---------------------------------------------------------------- inputs
def options_symbols(path: Path | None = None) -> list[str]:
    """Every symbol in web/data/options.json (row list, columnar {cols, rows} or mixed)."""
    p = Path(path) if path else OPTIONS_JSON
    try:
        env = json.loads(p.read_text())
    except (OSError, ValueError):
        return []
    rows = env.get("rows") if isinstance(env, dict) else None
    if not isinstance(rows, list):
        return []
    cols = env.get("cols")
    i = cols.index("symbol") if isinstance(cols, list) and "symbol" in cols else None
    syms = []
    for r in rows:
        if isinstance(r, dict):
            syms.append(r.get("symbol"))
        elif isinstance(r, list) and i is not None and len(r) > i:
            syms.append(r[i])
    return sorted({s for s in syms if isinstance(s, str) and s})


def build_extension(symbols: list[str], M) -> pd.DataFrame:
    """Panel rows for symbols outside the fit pool: data/ohlcv.parquet first, then
    data/benchmarks.parquet for any it lacks. Empty frame when there is nothing to add."""
    if not symbols:
        return pd.DataFrame()
    parts = []
    try:
        p = M.build_panel(symbols, source="ohlcv")
        if len(p):
            parts.append(p)
    except Exception as e:                       # an empty or odd selection must not kill deploy
        print(f"  extension: ohlcv panel failed ({type(e).__name__}: {e})", flush=True)
    found = set(parts[0]["symbol"].unique()) if parts else set()
    missing = [s for s in symbols if s not in found]
    if missing:
        try:
            bsyms = set(pd.read_parquet(config.BENCHMARKS_PARQUET, columns=["symbol"])["symbol"])
            inb = [s for s in missing if s in bsyms]
            if inb:
                parts.append(M.build_panel(inb, source="benchmarks"))
        except Exception as e:
            print(f"  extension: benchmarks panel failed ({type(e).__name__}: {e})", flush=True)
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


# ---------------------------------------------------------------- outputs
def latest_rows(deployed: pd.DataFrame, pool: set, ref_date, stale_days: int = STALE_DAYS):
    """One row per symbol at ITS latest as-of date: har_5/21/63, naive_21, ewma_21, fcst_21,
    pool. Fields stay aligned to that one date (null where a model had no forecast that day).
    Symbols whose last bar is more than `stale_days` before `ref_date` are dropped and listed."""
    d = deployed[deployed["horizon"].isin((5, 21, 63))]
    last = d.groupby("symbol")["asof"].max()
    d = d[d["asof"].to_numpy() == d["symbol"].map(last).to_numpy()]
    key = d["model"].astype(str) + "_" + d["horizon"].astype(str)
    wide = d.assign(key=key).pivot_table(index="symbol", columns="key", values="forecast",
                                         aggfunc="last")
    out = pd.DataFrame(index=wide.index)
    for f in JSON_FIELDS:
        out[f] = wide[f] if f in wide.columns else np.nan
    out["asof"] = last.reindex(out.index)
    out["pool"] = out.index.isin(list(pool))
    out["fcst_21"] = np.where(out["pool"], out["har_21"], out["ewma_21"])
    out = out.rename_axis("symbol").reset_index()
    out = out.dropna(subset=list(JSON_FIELDS), how="all")
    cutoff = pd.Timestamp(ref_date) - pd.Timedelta(days=stale_days)
    stale = sorted(out.loc[out["asof"] < cutoff, "symbol"].tolist())
    out = out[out["asof"] >= cutoff].sort_values("symbol").reset_index(drop=True)
    return out, stale


def build_json(latest: pd.DataFrame, as_of: str, run: dict) -> dict:
    rows = []
    for r in latest.to_dict("records"):
        row = {"symbol": r["symbol"]}
        for f in JSON_FIELDS:
            row[f] = _r1(r[f])
        row["asof"] = pd.Timestamp(r["asof"]).strftime("%Y-%m-%d")
        row["fcst_21"] = _r1(r["fcst_21"])
        row["pool"] = bool(r["pool"])
        rows.append(row)
    return {"as_of": as_of, "model_id": "M-019", "method": METHOD, "run": run, "rows": rows}


# ---------------------------------------------------------------- monitoring
def backfill_seed(panel: pd.DataFrame, ext: pd.DataFrame | None, pool: set, M, issued: str,
                  sessions: int = BACKFILL_SESSIONS, h: int = MONITOR_H) -> pd.DataFrame | None:
    """First run only: what --deploy WOULD have issued over the last `sessions` pool sessions,
    from ONE HAR fit embargoed at the first backfill date d0 (training rows need their whole
    h-session target window before d0), so no backfilled number used information from on or
    after its own as-of date. naive/EWMA need no fit and are point-in-time by construction."""
    dates = np.sort(panel["date"].unique())
    if len(dates) <= sessions:
        return None
    d0 = pd.Timestamp(dates[-sessions])
    train = panel[(panel[f"date_fwd_{h}"] < d0) & panel[f"rv_fwd_{h}"].notna()]
    fit = M.fit_har(train, h)
    if fit is None:
        return None
    src = panel if ext is None or ext.empty else pd.concat([panel, ext], ignore_index=True)
    src = src[src["date"] >= d0]
    seed = pd.DataFrame({"symbol": src["symbol"].to_numpy(), "asof": src["date"].to_numpy(),
                         "har_21": M.predict_har(src, fit), "naive_21": src["rv20"].to_numpy(),
                         "ewma_21": src["ewma_pts"].to_numpy()})
    seed["pool"] = seed["symbol"].isin(list(pool))
    seed["fcst_21"] = np.where(seed["pool"], seed["har_21"], seed["ewma_21"])
    for c in ("har_21", "naive_21", "ewma_21", "fcst_21"):
        seed[c] = seed[c].astype(float).round(3)
    seed = seed.dropna(subset=["har_21", "naive_21", "ewma_21"], how="all")
    seed["src"] = "backfill"
    seed["issued"] = issued
    return seed[LOG_COLS]


def update_log(latest: pd.DataFrame, issued: str, seed: pd.DataFrame | None = None,
               path: Path | None = None) -> pd.DataFrame:
    """Append today's issued forecasts (one per symbol) to the as-issued log, deduped on
    (symbol, asof) keeping the newest issue. Seeds from `seed` when no log exists yet."""
    path = Path(path) if path else FORECAST_LOG
    new = latest[["symbol", "asof", "har_21", "naive_21", "ewma_21", "fcst_21", "pool"]].copy()
    new["src"] = "live"
    new["issued"] = issued
    if path.exists():
        old = pd.read_parquet(path)
    elif seed is not None and len(seed):
        old = seed
    else:
        old = None
    log = new[LOG_COLS] if old is None else pd.concat([old.reindex(columns=LOG_COLS), new[LOG_COLS]],
                                                      ignore_index=True)
    log["asof"] = _ns(log["asof"])
    log["pool"] = log["pool"].astype(bool)
    log = (log.drop_duplicates(["symbol", "asof"], keep="last")
              .sort_values(["asof", "symbol"]).reset_index(drop=True))
    _write_parquet_atomic(log, path)
    return log


def reference_ratio(card: dict | None, h: int = MONITOR_H) -> float:
    """The validated walk-forward HAR/naive QLIKE ratio at horizon h, read from the card."""
    try:
        for r in card["development"]["performance"]["scoreboard"]:
            if int(r["horizon"]) == h and r["model"] == "har" and r.get("qlike_ratio_to_naive"):
                return float(r["qlike_ratio_to_naive"])
    except (KeyError, TypeError, ValueError):
        pass
    return REFERENCE_RATIO_FALLBACK


def _status(ratio: float | None, ref: float) -> str:
    if ratio is None or not math.isfinite(ratio):
        return "n/a"
    if ratio <= ref + WATCH_MARGIN:
        return "ok"
    return "watch" if ratio < 1.0 else "breach"


def monitor_line(log: pd.DataFrame, targets: pd.DataFrame, reference: float, coverage,
                 data_asof, M, h: int = MONITOR_H, window: int = MONITOR_WINDOW) -> dict | None:
    """Score the as-issued log against matured targets (symbol, asof, actual = realised RV_h
    in vol points, clipped exactly as in validation). Pool: har_21 vs naive_21 vs ewma_21 over
    the latest `window` matured pool as-of dates. Extension rows: fcst_21 vs naive_21 over the
    same date span. None when nothing has matured yet."""
    lg = log.copy()
    lg["asof"] = _ns(lg["asof"])
    tg = targets[["symbol", "asof", "actual"]].copy()
    tg["asof"] = _ns(tg["asof"])
    m = lg.merge(tg, on=["symbol", "asof"], how="inner")
    m = m[m["actual"].notna()]
    pool_m = m[m["pool"].astype(bool)].dropna(subset=["har_21", "naive_21"])
    if pool_m.empty:
        return None
    dates = np.sort(pool_m["asof"].unique())[-window:]
    w0, w1 = pd.Timestamp(dates[0]), pd.Timestamp(dates[-1])
    pw = pool_m[pool_m["asof"].isin(dates)]
    a = pw["actual"].to_numpy(float)
    q_har = float(np.mean(M.qlike(a, pw["har_21"].to_numpy(float))))
    q_nv = float(np.mean(M.qlike(a, pw["naive_21"].to_numpy(float))))
    pe = pw.dropna(subset=["ewma_21"])
    q_ew = (float(np.mean(M.qlike(pe["actual"].to_numpy(float), pe["ewma_21"].to_numpy(float))))
            if len(pe) else float("nan"))
    ratio = q_har / q_nv if q_nv > 0 else float("nan")
    ext = m[(~m["pool"].astype(bool)) & (m["asof"] >= w0) & (m["asof"] <= w1)]
    ext = ext.dropna(subset=["fcst_21", "naive_21"])
    if len(ext):
        ea = ext["actual"].to_numpy(float)
        e_f = float(np.mean(M.qlike(ea, ext["fcst_21"].to_numpy(float))))
        e_n = float(np.mean(M.qlike(ea, ext["naive_21"].to_numpy(float))))
    else:
        e_f = e_n = float("nan")
    return {
        "run_at": time.strftime("%Y-%m-%dT%H:%M"),
        "data_asof": pd.Timestamp(data_asof).strftime("%Y-%m-%d"),
        "h": h, "window_start": w0.strftime("%Y-%m-%d"), "window_end": w1.strftime("%Y-%m-%d"),
        "n_dates": int(len(dates)),
        "live_share": _f((pw["src"] == "live").mean(), 3),
        "pool_n": int(len(pw)), "pool_symbols": int(pw["symbol"].nunique()),
        "qlike_har": _f(q_har, 5), "qlike_naive": _f(q_nv, 5), "qlike_ewma": _f(q_ew, 5),
        "ratio_har_naive": _f(ratio), "ratio_har_ewma": _f(q_har / q_ew if q_ew > 0 else None),
        "bias_pct": _f(100.0 * (pw["actual"].mean() / pw["har_21"].mean() - 1.0), 2),
        "ext_n": int(len(ext)), "ext_symbols": int(ext["symbol"].nunique()) if len(ext) else 0,
        "ext_qlike_fcst": _f(e_f, 5), "ext_qlike_naive": _f(e_n, 5),
        "ext_ratio_fcst_naive": _f(e_f / e_n if e_n > 0 else None),
        "coverage": _f(coverage, 4), "reference_ratio": _f(reference),
        "status": _status(ratio, reference),
    }


def append_monitor(line: dict, path: Path | None = None) -> None:
    """One line per data date: a rerun on the same data date replaces that date's line."""
    path = Path(path) if path else MONITOR_CSV
    new = pd.DataFrame([line]).reindex(columns=MONITOR_COLS)
    if path.exists():
        old = pd.read_csv(path)
        if "data_asof" in old.columns:
            old = old[old["data_asof"].astype(str) != str(line["data_asof"])]
        df = pd.concat([old.reindex(columns=MONITOR_COLS), new], ignore_index=True)
    else:
        df = new
    _write_text_atomic(path, df.to_csv(index=False))


def _load_card(M) -> dict | None:
    try:
        return json.loads((M.MODEL_DIR / "MODEL_CARD.json").read_text())
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- deploy
def deploy(args=None, M=None) -> int:
    M = M or _model_rv()
    t0 = time.time()
    n = getattr(args, "n_symbols", None) or M.N_LIQUID_DEFAULT
    sy = getattr(args, "symbols", None)
    explicit = [s.strip() for s in sy.split(",") if s.strip()] if sy else None
    universe = M.select_universe(n=n, explicit=explicit, use_cache=True)   # never re-ranked here
    pool_list = universe["equities"] + universe["indices"]
    pool = set(pool_list)
    eq = M.build_panel(universe["equities"], source="ohlcv")
    ix = M.build_panel(universe["indices"], source="benchmarks")
    panel = pd.concat([eq, ix], ignore_index=True)
    opt_syms = options_symbols()
    if not opt_syms:
        print(f"  WARNING: no symbols read from {OPTIONS_JSON} -- extension skipped, "
              "pool rows only", file=sys.stderr, flush=True)
    ext_syms = [s for s in opt_syms if s not in pool]
    ext = build_extension(ext_syms, M)
    print(f"  deploy: pool {len(pool_list)} symbols ({len(panel):,} rows) + extension "
          f"{ext['symbol'].nunique() if len(ext) else 0}/{len(ext_syms)} options.json names "
          f"outside it ({len(ext):,} rows), {time.time() - t0:.1f}s", flush=True)

    fits: dict = {}
    deployed = M.deployed_forecasts(panel, universe, extra=ext if len(ext) else None, fits_out=fits)
    _write_parquet_atomic(deployed, M.OUT_PARQUET)
    data_asof = pd.Timestamp(panel["date"].max())
    latest, stale = latest_rows(deployed, pool, data_asof)
    issued = time.strftime("%Y-%m-%d")
    print(f"    wrote {M.OUT_PARQUET} ({len(deployed):,} rows), {time.time() - t0:.1f}s", flush=True)

    mon, mon_err = None, None
    log = targets = None
    in_opt = latest["symbol"].isin(opt_syms) & latest["fcst_21"].notna()
    coverage = (int(in_opt.sum()) / len(opt_syms)) if opt_syms else None
    try:
        seed = None if FORECAST_LOG.exists() else backfill_seed(panel, ext, pool, M, issued)
        log = update_log(latest, issued, seed)
        cols = ["symbol", "date", f"rv_fwd_{MONITOR_H}"]
        tsrc = panel[cols] if ext.empty else pd.concat([panel[cols], ext[cols]], ignore_index=True)
        targets = (tsrc.rename(columns={"date": "asof", f"rv_fwd_{MONITOR_H}": "actual"})
                       .dropna(subset=["actual"]))
        mon = monitor_line(log, targets, reference_ratio(_load_card(M)), coverage, data_asof, M)
        if mon:
            append_monitor(mon)
            print(f"    monitor: {mon['window_start']}..{mon['window_end']} ({mon['n_dates']} dates, "
                  f"live share {mon['live_share']}): HAR/naive QLIKE {mon['ratio_har_naive']} "
                  f"(ref {mon['reference_ratio']}) -> {mon['status']}", flush=True)
        else:
            print("    monitor: no matured targets in the log yet -- no line", flush=True)
    except Exception as e:                       # shadow monitoring never blocks the forecasts
        mon_err = f"{type(e).__name__}: {e}"
        print(f"  MONITOR FAILED (forecast files unaffected): {mon_err}", file=sys.stderr, flush=True)

    gate, gate_err = None, None
    if log is not None and targets is not None:
        try:                                     # D-008 promotion gate: never blocks the forecasts
            import rv_promotion_monitor as RPM
            # gate files live beside the forecast log (data/ in production, a temp dir in tests)
            gate = RPM.update(log, targets, data_asof, M,
                              sessions_path=FORECAST_LOG.with_name(RPM.SESSIONS_CSV.name),
                              status_path=FORECAST_LOG.with_name(RPM.STATUS_JSON.name),
                              monitor_path=MONITOR_CSV)
            print(f"    promotion gate (D-008): {gate['progress']}, state {gate['gate']['state']} "
                  f"(+{gate['rows_added']} rows -> {RPM.SESSIONS_CSV.name})", flush=True)
        except Exception as e:
            gate_err = f"{type(e).__name__}: {e}"
            print(f"  PROMOTION GATE FAILED (forecast files unaffected): {gate_err}",
                  file=sys.stderr, flush=True)

    def _fit(fit):
        if not fit:
            return None
        b = [round(float(x), 4) for x in fit["beta"]]
        return {"b0": b[0], "b_1d": b[1], "b_5d": b[2], "b_22d": b[3],
                "smear": round(float(fit["smear"]), 4), "n_train": int(fit["n_train"])}

    run = {
        "generated": time.strftime("%Y-%m-%dT%H:%M"),
        "status": CARD_STATUS,
        "units": "annualised realised vol, vol points",
        "pool_n": len(pool_list), "pool_rule": universe.get("rule"), "pool_asof": universe.get("asof"),
        "ext_n": int((~latest["pool"]).sum()), "options_symbols": len(opt_syms),
        "coverage_options": _f(coverage, 4), "stale_dropped": stale,
        "har_fit": {str(h): _fit(fits.get(h)) for h in M.HORIZONS},
        "monitor": ({k: mon[k] for k in ("window_start", "window_end", "ratio_har_naive",
                                         "reference_ratio", "status", "live_share")}
                    if mon else ({"error": mon_err} if mon_err else None)),
        "promotion": ({"decision": "D-008", "progress": gate["progress"],
                       "state": gate["gate"]["state"], "matured": gate["matured_counted"],
                       "need": gate["need"],
                       "est_matures": (gate.get("projection") or {}).get("session_60_matures")}
                      if gate else ({"error": gate_err} if gate_err else None)),
        "runtime_s": round(time.time() - t0, 1),
    }
    env = build_json(latest, data_asof.strftime("%Y-%m-%d"), run)
    _write_text_atomic(OUT_JSON, json.dumps(env, separators=(",", ":"), allow_nan=False))
    print(f"    wrote {OUT_JSON} ({len(env['rows'])} rows: {int(latest['pool'].sum())} pool + "
          f"{run['ext_n']} extension; {len(stale)} stale dropped; options.json coverage "
          f"{run['coverage_options']}), as_of {env['as_of']}", flush=True)
    print(f"Done (--deploy) in {time.time() - t0:.1f}s.", flush=True)
    return 0


# ---------------------------------------------------------------- out-of-population check
def oop_check(cut: str = "2025-01-01", M=None) -> pd.DataFrame:
    """The check behind fcst_21's pool/extension split: fit the pooled HAR on the validated
    pool using only targets that matured before `cut`, then score every as-of date from `cut`
    on, for the pool and for options.json names outside it (US / non-US by data/universe.csv
    region). QLIKE pooled over (symbol, date); dates_har_wins = share of dates whose
    cross-sectional mean QLIKE favours HAR over naive. One holdout, not the walk-forward + DM
    protocol -- evidence for a deploy choice, not a validation."""
    M = M or _model_rv()
    cutoff = pd.Timestamp(cut)
    universe = M.select_universe(use_cache=True)
    pool = set(universe["equities"] + universe["indices"])
    panel = pd.concat([M.build_panel(universe["equities"], source="ohlcv"),
                       M.build_panel(universe["indices"], source="benchmarks")], ignore_index=True)
    ext = build_extension([s for s in options_symbols() if s not in pool], M)
    region = pd.read_csv(config.UNIVERSE_CSV).set_index("symbol")["region"].to_dict()
    pops = [("pool", panel)]
    if len(ext):
        us = ext["symbol"].map(lambda s: region.get(s) == "US").to_numpy(bool)
        pops += [("ext_US", ext[us]), ("ext_nonUS", ext[~us])]
    rows = []
    for h in M.HORIZONS:
        train = panel[(panel[f"date_fwd_{h}"] < cutoff) & panel[f"rv_fwd_{h}"].notna()]
        fit = M.fit_har(train, h)
        for name, df in pops:
            te = df[(df["date"] >= cutoff) & df[f"rv_fwd_{h}"].notna()].copy()
            if te.empty or fit is None:
                continue
            te["har"] = M.predict_har(te, fit)
            te = te.dropna(subset=["har", "rv20", "ewma_pts"])
            a = te[f"rv_fwd_{h}"].to_numpy(float)
            ql = {k: M.qlike(a, te[c].to_numpy(float))
                  for k, c in (("har", "har"), ("naive", "rv20"), ("ewma", "ewma_pts"))}
            wins = pd.Series(ql["naive"] - ql["har"]).groupby(te["date"].to_numpy()).mean()
            qh, qn, qe = (float(np.mean(ql[k])) for k in ("har", "naive", "ewma"))
            rows.append({"h": h, "pop": name, "n_sym": int(te["symbol"].nunique()), "n": int(len(te)),
                         "qlike_har": round(qh, 4), "qlike_naive": round(qn, 4),
                         "qlike_ewma": round(qe, 4), "har/naive": round(qh / qn, 3),
                         "har/ewma": round(qh / qe, 3),
                         "dates_har_wins": round(float((wins > 0).mean()), 3)})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- model card stamp
CHANGELOG = {
    "v": "v1.1", "date": DEPLOY_DATE,
    "summary": ("Deployed as shadow columns (owner-approved). New `model_rv.py --deploy` "
                "(pipeline/model_rv_deploy.py): nightly refit of the pooled HAR on the validated "
                "pool; forecasts for the pool plus every options.json name (pool=false rows, "
                "fcst_21 = EWMA there after an out-of-population check); web/data/rv_forecast.json "
                "for the Options Scanner; an as-issued forecast log and a rolling-60-session QLIKE "
                "monitor (data/rv_forecast_monitor.csv). Target, spec and walk-forward record "
                "unchanged."),
}
CHANGELOG_V12 = {
    "v": "v1.2", "date": PROMOTION_DATE,
    "summary": ("Decision D-008 (owner-approved 2026-10-26): stays SHADOW; promotion to the "
                "production VRP / Exp Move / Strategy Board basis waits for a pre-registered gate "
                "on the first 60 matured LIVE sessions. New pipeline/rv_promotion_monitor.py, run "
                "by --deploy: append-only per-session record data/rv_promotion_sessions.csv "
                "(issued forecast means; once matured, realised RV21, QLIKE of fcst_21 and naive "
                "rv20, the loss differential, pool/extension split) and data/rv_promotion_status.json "
                "(count, interim read, gate verdict, card series). Forecasts, outputs and every "
                "production number unchanged."),
    "decision": "D-008",
}
CHANGELOGS = (CHANGELOG, CHANGELOG_V12)
PROMO_LIMIT = ("Promotion gate (D-008, registered 2026-10-26): shadow until the FIRST 60 matured live "
               "sessions (as-issued, on-time rows only; the backfill never counts) show fcst_21 beating "
               "naive rv20 on QLIKE over the whole Scanner universe -- pooled ratio < 1, one-sided "
               "date-clustered DM (NW L=20, HLN) p < 0.05, pool and extension ratios each < 1, no recent "
               "monitor breach; else one extension to 120, then fail. First live session 2026-10-15; "
               "the 60th matures ~2027-02-10 if no night is missed. data/rv_promotion_status.json.")
MON_LIMIT = ("Monitoring (designed 2026-10-16, see `monitoring`): rolling-60-session QLIKE of the "
             "forecasts as issued. The thresholds are judgement-set, not calibrated, and 60 sessions "
             "of overlapping 21-session windows hold only ~3 independent periods -- act on the "
             "persistence rules, not on one line.")
EXT_LIMIT = ("Extension (2026-10-16): --deploy also applies the pooled coefficients to every "
             "options.json name outside the pool (pool=false rows). Holdout 2025-01..2026-10 (fit on "
             "targets matured before 2025), h=21: HAR/naive QLIKE 0.82 on 167 US names and 0.99 on "
             "53 non-US names, but EWMA beat HAR there (HAR/EWMA 1.18 US, 1.21 non-US vs 0.94 in the "
             "pool) -- so fcst_21 = ewma_21 outside the pool. Rerun: python3 "
             "pipeline/model_rv_deploy.py --oop-check.")
IDX_LIMIT = ("Index level bias (2026-10-16): on the 6 index ETFs the pooled HAR over-forecasts the "
             "level (2025-26 holdout mean 22.4 vs realised 18.8 vol pts) yet still wins on QLIKE "
             "(0.81x naive, 0.80x EWMA), which forgives over-forecasts; a VRP-model reading "
             "(iv30 - fcst_21) on index ETFs therefore runs ~3-4 vol pts low.")


def monitoring_plan(ref: float) -> dict:
    hi = ref + WATCH_MARGIN
    return {
        "designed": DEPLOY_DATE,
        "metric": ("QLIKE (variance scale, Patton 2011) of the issued har_21 against realised RV21, "
                   "pooled over (symbol, as-of date); headline = its ratio to naive rv20 QLIKE on "
                   "the same rows"),
        "population": ("validated pool (top-300 liquid US + 6 index ETFs); options.json names "
                       "outside the pool are scored separately on fcst_21 (ext_* columns)"),
        "window": "latest 60 matured as-of sessions; an as-of date matures 21 trading sessions after issue",
        "point_in_time": ("scores forecasts as issued (data/rv_forecast_log.parquet, one row per "
                          "symbol per run), never a refit; the first run seeded the log with an "
                          "embargoed backfill (src=backfill)"),
        "writer": "python3 pipeline/model_rv.py --deploy -> data/rv_forecast_monitor.csv, one line per data date",
        "reference_ratio": round(ref, 4),
        "thresholds": {"ok": f"ratio <= {hi:.3f} (validated {ref:.3f} + {WATCH_MARGIN})",
                       "watch": f"{hi:.3f} < ratio < 1.000",
                       "breach": "ratio >= 1.000: HAR no better than naive rv20 over the window"},
        "actions": [
            "5 consecutive breach lines: take the model columns off the Scanner (back to the "
            "rv20-based VRP) and open a revalidation",
            "20 consecutive watch lines: rerun the full race (python3 pipeline/model_rv.py) and "
            "compare with this card",
            "coverage below 0.90 of options.json symbols, or no new line for 3 weekdays: check "
            "the --deploy job",
        ],
        "caveat": ("60 sessions of overlapping 21-session windows hold only ~3 independent "
                   "periods; act on the persistence rules, not on one line"),
        "promotion": _promotion_plan(),
    }


def _promotion_plan() -> dict:
    """The D-008 gate as written on the card (rules live in rv_promotion_monitor.RULE)."""
    import rv_promotion_monitor as RPM
    return {**RPM.RULE,
            "record": "data/rv_promotion_sessions.csv (append-only: one issued + one matured row per live session)",
            "status_file": "data/rv_promotion_status.json (rebuilt nightly by --deploy)",
            "writer": "python3 pipeline/model_rv.py --deploy -> rv_promotion_monitor.update()",
            "test": ("model_rv.dm_test on the per-session loss differential QLIKE(naive) - "
                     "QLIKE(fcst_21), one-sided; the rolling-60 line above is a drift alarm, not "
                     "this test"),
            "first_live_session": "2026-10-15",
            "est_60th_matures": "2027-02-10 (NYSE calendar, no missed nights)"}


def stamp_deploy(card: dict) -> dict:
    """Write the deploy status, changelog entry and monitoring plan onto a card dict, in place.
    Idempotent (replace, never append twice); used by --stamp-card and by
    model_rv.write_model_card() so a full re-run keeps them."""
    ref = reference_ratio(card)
    card["status"] = CARD_STATUS
    card["version"] = CARD_VERSION
    stamped = {c["v"] for c in CHANGELOGS}
    vers = [v for v in (card.get("versions") or [])
            if not (isinstance(v, dict) and v.get("v") in stamped)]
    card["versions"] = vers + [dict(c) for c in CHANGELOGS]
    card.setdefault("summary", {})["used_for"] = [
        "Shadow columns for the Options Scanner via web/data/rv_forecast.json (RV fcst 21d, "
        "VRP model = iv30 - fcst_21, Exp Move model), beside the rv20-based columns -- not an "
        "input to any decision yet"]
    f = card.setdefault("frequency", {})
    f["scoring"] = "nightly"
    f["scoring_note"] = ("python3 pipeline/model_rv.py --deploy (no race; ~6 s measured 2026-10-16); the schedule "
                         "lives in pipeline.toml [groups.model_rv]")
    f["retrain_note"] = ("HAR coefficients are refit nightly by --deploy on the same pooled spec "
                         "(all matured pool history); the spec itself is re-raced annually, or "
                         "on a monitor breach")
    f["monitoring"] = (f"nightly rolling-60-session QLIKE of issued har_21 vs matured RV21, ratio "
                       f"to naive (ok <= {ref + WATCH_MARGIN:.3f}, breach >= 1.000) -> "
                       f"data/rv_forecast_monitor.csv. Promotion gate (D-008): the first 60 matured "
                       f"live sessions must show fcst_21 QLIKE < naive (one-sided DM p < 0.05, both "
                       f"segments < 1) -> data/rv_promotion_status.json; see `monitoring.promotion`")
    card["monitoring"] = monitoring_plan(ref)
    ours = {"M-019 gate: live sessions issued (cumulative; each matures 21 sessions later)",
            "M-019 gate: matured live sessions (need 60)",
            "M-019 gate: QLIKE fcst_21 / naive per matured session (< 1 = model better)"}
    series = [x for x in (card.get("monitoring_series") or [])
              if not (isinstance(x, dict) and x.get("name") in ours)]
    card["monitoring_series"] = series + [
        {"name": "M-019 gate: live sessions issued (cumulative; each matures 21 sessions later)",
         "file": "../../data/rv_promotion_status.json", "key": "series.issued_live_sessions"},
        {"name": "M-019 gate: matured live sessions (need 60)",
         "file": "../../data/rv_promotion_status.json", "key": "series.matured_live_sessions"},
        {"name": "M-019 gate: QLIKE fcst_21 / naive per matured session (< 1 = model better)",
         "file": "../../data/rv_promotion_status.json", "key": "series.session_qlike_ratio"}]
    card.setdefault("classification", {})["rationale"] = (
        "T0-T3: fitted HAR-RV coefficients estimating an unknown forward quantity. Deployed "
        "2026-10-16 as shadow Scanner columns only; no strategy tag, pick or price consumes "
        "it (decision_use=False).")
    card.setdefault("materiality", {})["rationale"] = (
        "Shadow columns only since 2026-10-16: shown beside rv20/vrp on the Options Scanner and "
        "consumed by no strategy tag, pick, wing price or Strategy Board number. Would become "
        "Medium-High if adopted into VRP/wing pricing, which already show measured edges.")
    card["outputs_note"] = (
        "data/rv_forecast.parquet: symbol, asof, horizon, forecast, model -- trailing ~400 "
        "calendar days of as-of forecasts per model/horizon from the deployed (full-history) "
        "fit, not the backtest record; --deploy extends it to every options.json name. "
        "web/data/rv_forecast.json (--deploy): one row per symbol -- har_5/21/63, naive_21, "
        "ewma_21, fcst_21, pool, asof (1 dp). data/rv_forecast_log.parquet: issued forecasts; "
        "data/rv_forecast_monitor.csv: the rolling QLIKE monitor.")
    links = card.setdefault("links", {})
    links["deploy_code"] = "pipeline/model_rv_deploy.py"
    links["deploy_json"] = "web/data/rv_forecast.json"
    links["monitor_csv"] = "data/rv_forecast_monitor.csv"
    dev = card.setdefault("development", {})
    dev["use"] = ("Deployed 2026-10-16 as SHADOW columns: the nightly `model_rv.py --deploy` writes "
                  "web/data/rv_forecast.json for the Options Scanner (RV fcst 21d, VRP model = "
                  "iv30 - fcst_21, Exp Move model) beside the existing rv20-based columns. Not an "
                  "input to any strategy tag, pick, wing price or Strategy Board P(model) yet.")
    lim = [x for x in (dev.get("limitations") or [])
           if not str(x).startswith(("No monitoring/drift plan", "Monitoring (designed", "Extension (",
                                     "Index level bias ("))]
    lim = [x for x in lim if not str(x).startswith("Promotion gate (D-008")]
    dev["limitations"] = lim + [MON_LIMIT, EXT_LIMIT, IDX_LIMIT, PROMO_LIMIT]
    val = card.setdefault("validation", {})
    for c in val.get("conditions") or []:
        if not isinstance(c, dict):
            continue
        if c.get("id") == "C1":
            c["status"] = ("open -- plan designed and implemented 2026-10-16 (`monitoring`; "
                           "--deploy writes data/rv_forecast_monitor.csv); close after 60 live "
                           "sessions of lines")
        elif c.get("id") == "C3":
            c["status"] = ("open -- 2026-10-16 out-of-population holdout (development.limitations, "
                           "Extension): the pooled HAR does not transfer cleanly outside the pool, "
                           "so fcst_21 uses EWMA there")
    conds = val.setdefault("conditions", [])
    c4 = {"id": "C4",
          "text": ("D-008: promote fcst_21 into the production VRP / Exp Move / Strategy Board "
                   "P(model) only after the first 60 matured live sessions pass the pre-registered "
                   "QLIKE gate (monitoring.promotion)."),
          "status": "open -- accruing since 2026-10-15; rv_promotion_status.json carries the count"}
    for i, c in enumerate(conds):
        if isinstance(c, dict) and c.get("id") == "C4":
            c4["status"] = c.get("status") or c4["status"]
            conds[i] = c4
            break
    else:
        conds.append(c4)
    vs = val.setdefault("summary", {})
    new_must = ("Use the model columns for sizing or pricing before the D-008 promotion gate reads "
                "eligible (data/rv_promotion_status.json) or while the monitor reads breach, or "
                "read har_* on pool=false rows as validated (use fcst_21).")
    must = [x for x in (vs.get("must_not") or []) if not str(x).startswith(
        ("Deploy any model here without also designing the monitoring plan", "Use the model columns"))]
    vs["must_not"] = [new_must] + must
    new_top = ("No High findings. Deployed 2026-10-16 as shadow columns only (nightly --deploy, "
               "as-issued QLIKE monitor); live use in VRP/wing pricing remains a separate, "
               "un-taken decision, and C1-C3 stay open.")
    top = [x for x in (vs.get("top_findings") or [])
           if "validated-not-deployed" not in str(x) and not str(x).startswith("No High findings. Deployed")]
    vs["top_findings"] = ([new_top] + top)[:3]
    val.setdefault("sections", {})["governance"] = (
        "Deployed 2026-10-16 as shadow columns on owner approval: nightly --deploy with an "
        "as-issued forecast log and a rolling-60-session QLIKE monitor; no decision rule "
        "consumes the forecast; C1-C3 remain open. D-008 (2026-10-26): stays shadow behind a "
        "pre-registered 60-session promotion gate (C4).")
    return card


def stamp_card(M=None) -> int:
    """Stamp the existing MODEL_CARD.json in place (no race). Optimistic concurrency: the
    write is abandoned if the file changed between read and write."""
    M = M or _model_rv()
    p = M.MODEL_DIR / "MODEL_CARD.json"
    raw = p.read_bytes()
    before = hashlib.md5(raw).hexdigest()
    card = stamp_deploy(json.loads(raw))
    text = json.dumps(card, indent=1)
    if hashlib.md5(p.read_bytes()).hexdigest() != before:
        print(f"  {p} changed while stamping -- not written; rerun", file=sys.stderr)
        return 1
    _write_text_atomic(p, text)
    print(f"  stamped {p}: status={card['status']} version={card['version']} "
          f"(md5 before {before})", flush=True)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="M-019 deploy mode (see the module docstring)")
    ap.add_argument("--n-symbols", type=int, default=None)
    ap.add_argument("--symbols", type=str, default=None, help="comma-separated pool override")
    ap.add_argument("--oop-check", action="store_true", help="out-of-population check, then exit")
    ap.add_argument("--cut", default="2025-01-01", help="holdout start for --oop-check")
    ap.add_argument("--stamp-card", action="store_true", help="stamp MODEL_CARD.json, then exit")
    args = ap.parse_args(argv)
    if args.oop_check:
        pd.set_option("display.width", 160)
        print(oop_check(args.cut).to_string(index=False))
        return 0
    if args.stamp_card:
        return stamp_card()
    return deploy(args)


if __name__ == "__main__":
    sys.exit(main())
