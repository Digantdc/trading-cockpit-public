#!/usr/bin/env python3
"""monitor_psi.py — input drift (PSI) for the Tier 1-3 production models + feature importance from saved fits (lane D3).

    python3 pipeline/monitor_psi.py                  # compute -> web/data/model_monitor.json (atomic write)
    python3 pipeline/monitor_psi.py --check          # compute and print the table; writes nothing
    python3 pipeline/monitor_psi.py --only M-021,M-012   # a subset; on a write the other models are carried from the old file
    python3 pipeline/monitor_psi.py --out PATH       # write somewhere else (scratch runs, tests)
    python3 pipeline/monitor_psi.py --explain        # print the `explain` blocks built from the saved fits; writes nothing
    python3 pipeline/monitor_psi.py --write-cards    # compute both, then upsert `monitoring` + `explain` on each card
                                                     # (snapshot to state/snapshots/, md5 check, anchored edit, validator before/after)

WHAT IS MEASURED. PSI is M-001's implementation, verbatim (psi() below = growth-model/code/global/monitor_global.py and
code/exp/monitor_panel_v4.py): 10 quantile bins cut on the reference, a discrete guard (< 25 distinct reference values ->
compare on the value set), proportions clipped at 1e-4, no value below 100 rows a side. Bands are policy.json psi_bands
(watch > 0.10, breach > 0.25), read at run time. Per model:
  * reference = the window the card names (development.period.train), 60 scoring dates spread evenly across it, every row
    of each date (whole cross-sections, so within-date ranks can be rebuilt). A card that names no window, or a window
    with no data on disk, gets a labelled fallback (reference.source says which);
  * now = the latest scoring date, plus the last scoring date of each of the 3 prior months (the `panel` months, so the
    policy's psi_sustained rule can be read the same way the engine reads monitoring_v2);
  * basis = what the model consumes. Rank-input models (M-001, M-021, M-022, M-023) are measured on within-date ranks,
    rebuilt exactly as their scorers build them (ranks over the date's population; date-level inputs as an expanding
    percentile). Rank PSI is structurally ~0, so a breach there means a coverage / eligibility defect; the raw-level PSI
    of the same columns is carried as context.raw_* (regime information, not an input shift);
  * scope (the trigger's): cross-sectional inputs and the score. Date-level inputs (one value per date: VIX, breadth,
    calendar) are excluded and read as a level percentile (context.regime); level-like inputs (< 40 distinct values per
    date: counts, flags, sector-level) are measured on raw values and reported outside the scope, as M-001's panel does;
  * score PSI = the saved fit's score on the reference rows vs on today's rows (predict only, never a refit), where the
    fit is on disk; a replication check against the model's own published scores is recorded in notes;
  * null_share = share of null cells over the model's inputs at the latest date (null_share_ref = the same on the reference).
Models without a reference table on disk (M-011 Daily Picks, M-024 Bottleneck) are given a FROZEN BASELINE: the first run
freezes the decile edges of today's inputs into this file (reference.frozen) and later runs measure against them
(status "baseline" until then). M-012 refits on its full event history each run and persists only the scaler: its binary
inputs are measured exactly against the training shares (scaler_mean); its continuous inputs get a standardised mean
shift (context.smd), never a PSI.

EXPLAIN. Feature importance from the models' own saved fits, never a refit: mean |TreeSHAP| for tree models (M-001 from
the results/shap_v4.json artifact of the saved RandomForest; M-023 and the M-022 global boosters via xgboost pred_contribs)
and |coefficient x feature s.d.| for the logistics (M-012 per direction, M-021). M-022's US champion is refit every
run and its booster is never saved (models/final_m022_meta.joblib is metadata only), so the US list is not explained.

Runtime ~30-60 s for the PSI pass (duckdb column-pruned reads; nothing loads a whole dataset). No network, no IBKR.
"""
import ast, bisect, hashlib, json, math, os, re, sys, tempfile, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent                                              # sp500-dashboard
TV = Path(os.environ.get("MRM_PROJECTS_ROOT") or ROOT.parent)   # the folder the model repos sit in
MRM = TV / "model-risk-platform"
OUT = ROOT / "web" / "data" / "model_monitor.json"
SNAP_DIR = ROOT / "state" / "snapshots"
N_REF_DATES = 60          # reference = this many scoring dates spread across the card's window
N_PRIOR_MONTHS = 3        # panel months before the latest date (psi_sustained needs 3 consecutive)
BINS = 10
MIN_ROWS = 100            # psi() returns None below this on either side (M-001's guard)
LEVEL_LIKE_NUNIQUE = 40   # median distinct values per date below this -> level-like (M-001 v5 monitor)
MAX_REF_NULL = 0.5        # a feature whose reference is mostly null is read as context, outside the scope
TIE_SHARE = 0.10          # ... or whose largest within-date tie holds >= 10% of names (capped counts: days-since-X)
SGT = timezone(timedelta(hours=8))
SOURCE = "web/data/model_monitor.json"
MODEL_IDS = ["M-001", "M-004", "M-005", "M-011", "M-012", "M-013", "M-021", "M-022", "M-023", "M-024"]
MINUS = "−"


def log(msg):
    print(f"[monitor_psi {time.strftime('%H:%M:%S')}] {msg}", file=sys.stderr, flush=True)


# ------------------------------------------------------------------------------------------------ PSI (M-001's)
def psi(a, c, bins=10):
    """PSI with the v4 discrete guard: inputs with < 25 distinct baseline values (counts, flags -> rank ties) are compared on their value set."""
    a = a[~np.isnan(a)]; c = c[~np.isnan(c)]
    if len(a) < 100 or len(c) < 100: return None
    ua = np.unique(a)
    if len(ua) < 25:
        vals = np.unique(np.concatenate([ua, np.unique(c)])); pa = np.array([(a == v).mean() for v in vals]); pc = np.array([(c == v).mean() for v in vals])
    else:
        qs = np.unique(np.quantile(a, np.linspace(0, 1, bins + 1))); qs[0], qs[-1] = -np.inf, np.inf
        pa = np.histogram(a, qs)[0] / len(a); pc = np.histogram(c, qs)[0] / len(c)
    pa = np.clip(pa, 1e-4, 1); pc = np.clip(pc, 1e-4, 1); return float(np.sum((pc - pa) * np.log(pc / pa)))


def _arr(x):
    return np.asarray(pd.to_numeric(pd.Series(x), errors="coerce"), dtype=float) if not isinstance(x, np.ndarray) else x.astype(float)


def psi_props(pa, pc):
    """the closing line of psi() on two proportion vectors (same 1e-4 clip)."""
    pa = np.clip(np.asarray(pa, float), 1e-4, 1); pc = np.clip(np.asarray(pc, float), 1e-4, 1)
    return float(np.sum((pc - pa) * np.log(pc / pa)))


def psi_binary(p_ref, n_ref, c):
    """PSI of a 0/1 input whose reference is known only by its share p_ref over n_ref training rows (a Bernoulli is fully
    described by its mean, so this is exact). Same guard and clip as psi()."""
    c = _arr(c); c = c[~np.isnan(c)]
    if p_ref is None or n_ref < MIN_ROWS or len(c) < MIN_ROWS: return None
    q = float((c > 0.5).mean())
    return psi_props([1 - p_ref, p_ref], [1 - q, q])


def freeze_bins(a, bins=BINS):
    """decile edges + proportions of a reference sample, stored so later runs can measure against it (frozen baseline).
    Mirrors psi(): the discrete guard stores the value set instead of edges."""
    a = _arr(a); a = a[~np.isnan(a)]
    if len(a) < MIN_ROWS: return None
    ua = np.unique(a)
    if len(ua) < 25:
        return {"values": [float(v) for v in ua], "props": [round(float((a == v).mean()), 6) for v in ua], "n": int(len(a))}
    qs = np.unique(np.quantile(a, np.linspace(0, 1, bins + 1)))
    inner = [float(x) for x in qs[1:-1]]
    pa = np.histogram(a, np.concatenate([[-np.inf], inner, [np.inf]]))[0] / len(a)
    return {"edges": inner, "props": [round(float(p), 6) for p in pa], "n": int(len(a))}


def psi_frozen(fz, c):
    c = _arr(c); c = c[~np.isnan(c)]
    if not fz or len(c) < MIN_ROWS: return None
    if "values" in fz:
        ref = {float(v): float(p) for v, p in zip(fz["values"], fz["props"])}
        vals = np.unique(np.concatenate([np.array(fz["values"], float), np.unique(c)]))
        pa = np.array([ref.get(float(v), 0.0) for v in vals]); pc = np.array([(c == v).mean() for v in vals])
    else:
        e = np.concatenate([[-np.inf], np.array(fz["edges"], float), [np.inf]])
        pa = np.array(fz["props"], float); pc = np.histogram(c, e)[0] / len(c)
    return psi_props(pa, pc)


def policy():
    try:
        return json.load(open(MRM / "pipeline" / "policy.json"))
    except Exception:
        return {}


def bands(pol=None):
    b = (pol if pol is not None else policy()).get("psi_bands") or {}
    return {"watch": float(b.get("watch", 0.10)), "breach": float(b.get("breach", 0.25))}


def band(v, b):
    if v is None or (isinstance(v, float) and math.isnan(v)): return "not_measurable"
    return "breach" if v > b["breach"] else "watch" if v > b["watch"] else "ok"


def r4(v):
    return None if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))) else round(float(v), 4)


# ------------------------------------------------------------------------------------------------ cards
def card_paths():
    """{id: Path} for every card the engine registers: explicit registry entries + the dashboard include glob."""
    out = {}
    try:
        reg = json.load(open(MRM / "pipeline" / "models_registry.json"))
    except Exception:
        reg = {"models": []}
    for e in reg.get("models", []):
        p = TV / e["path"] / e.get("card", "MODEL_CARD.json")
        if p.exists(): out[e["id"]] = p
    for p in sorted((ROOT / "models").glob("*/MODEL_CARD.json")):
        try:
            cid = json.load(open(p)).get("id")
        except Exception:
            continue
        if cid and cid not in out: out[cid] = p
    return out


def load_card(mid):
    p = card_paths().get(mid)
    return (json.load(open(p)), p) if p else ({}, None)


def is_retired(card):
    """Same words as validate_card.status_kind -> 'retired'. A retired model is not monitored (D-007, 2026-10-26:
    M-021); its card keeps the last monitoring block this script wrote, as the record."""
    s = str((card or {}).get("status") or "").lower()
    return any(k in s for k in ("retire", "decommission", "archiv", "deprecat", "sunset"))


def tier_of(card, pol):
    key = f"{(card.get('materiality') or {}).get('rating')}|{(card.get('complexity') or {}).get('rating')}"
    return (pol.get("tier_matrix") or {}).get(key, 3)


def _side(x, end):
    x = x.strip()
    if re.fullmatch(r"\d{4}-\d{2}", x):
        t = pd.Timestamp(x + "-01"); return (t + pd.offsets.MonthEnd(0)) if end else t
    if re.fullmatch(r"\d{4}", x):
        return pd.Timestamp(f"{x}-12-31") if end else pd.Timestamp(f"{x}-01-01")
    return None


def parse_window(s):
    """'2009-01→2025-08' / '2018→2026' -> (first day, last day); None for 'not stated' and anything else."""
    if not isinstance(s, str): return None
    parts = re.split(r"\s*(?:→|->)\s*", s.strip())
    if len(parts) != 2: return None
    a, b = _side(parts[0], False), _side(parts[1], True)
    return (a, b) if a is not None and b is not None and a <= b else None


def card_window(card):
    per = ((card.get("development") or {}).get("period") or {})
    return per.get("train"), parse_window(per.get("train")), per


# ------------------------------------------------------------------------------------------------ data access
def _duck():
    import duckdb
    con = duckdb.connect()
    con.execute("SET threads TO 4")
    return con


def read_dates(path, datecol, where=""):
    q = f'SELECT DISTINCT "{datecol}" AS d FROM read_parquet(?) {("WHERE " + where) if where else ""} ORDER BY 1'
    return pd.DatetimeIndex(_duck().execute(q, [str(path)]).df()["d"])


def read_rows(path, datecol, cols, dates, where=""):
    sel = ", ".join(f'"{c}"' for c in [datecol] + list(cols))
    q = (f'SELECT {sel} FROM read_parquet(?) WHERE "{datecol}" IN (SELECT unnest(?::TIMESTAMP[]))'
         + (f" AND ({where})" if where else ""))
    df = _duck().execute(q, [str(path), [pd.Timestamp(x).to_pydatetime() for x in dates]]).df()
    return df.rename(columns={datecol: "date"})


def date_level_history(path, datecol, cols, where=""):
    """per date over the WHOLE table: first non-null value and distinct count of each candidate date-level column."""
    if not cols: return pd.DataFrame()
    parts = ", ".join(f'any_value("{c}") AS "v__{c}", count(DISTINCT "{c}") AS "n__{c}"' for c in cols)
    q = (f'SELECT "{datecol}" AS date, {parts} FROM read_parquet(?) {("WHERE " + where) if where else ""} '
         f'GROUP BY 1 ORDER BY 1')
    return _duck().execute(q, [str(path)]).df()


def expanding_pct(vals):
    """date-level input transform of the M-021 / M-022 scorers (wf_swing / wf_m022 rank_transform): the share of PRIOR
    dates with a lower value, once 30 prior dates exist."""
    seen, out = [], np.full(len(vals), np.nan, dtype="float32")
    for i, v in enumerate(np.asarray(vals, dtype="float64")):
        if len(seen) >= 30 and not np.isnan(v): out[i] = bisect.bisect_left(seen, v) / len(seen)
        if not np.isnan(v): bisect.insort(seen, v)
    return out


def spread(dates, n=N_REF_DATES):
    dates = list(dates)
    if len(dates) <= n: return dates
    idx = np.unique(np.linspace(0, len(dates) - 1, n).round().astype(int))
    return [dates[i] for i in idx]


def cur_dates(dates, after=None, n_prior=N_PRIOR_MONTHS):
    """the latest date + the last date of each of the n_prior calendar months before it (all later than `after`)."""
    d = pd.DatetimeIndex(sorted(set(pd.DatetimeIndex(dates))))
    if not len(d): return []
    last = d.max(); per = d.to_period("M"); lp = last.to_period("M"); out = [last]
    for k in range(1, n_prior + 1):
        sel = d[per == (lp - k)]
        if len(sel): out.append(sel.max())
    return sorted(x for x in out if after is None or x > after)


def ds(x):
    return str(pd.Timestamp(x).date())


def rel(p):
    p = Path(p)
    try:
        return str(p.relative_to(TV))
    except ValueError:
        return str(p)


def _json(path):
    try:
        return json.load(open(path))
    except Exception:
        return None


# ------------------------------------------------------------------------------------------------ the evaluator
def top_tie_share(ref, f):
    """median over the reference dates of the largest within-date tie block's share of names."""
    s = ref[["date", f]].dropna()
    if s.empty: return 0.0
    c = s.groupby(["date", f]).size()
    return float((c.groupby(level=0).max() / s.groupby("date").size()).median())


def classify(ref, feats):
    """regime_level (<= 1 distinct value on every date); level_like (median distinct values per date < 40 — M-001's rule
    for counts / flags / sector-level inputs — or a within-date tie block holding >= 10% of names, e.g. a days-since count
    capped at its window: ranks of such inputs move with the tie structure, not the population, M-001 v4 note N-06);
    otherwise cross_sectional."""
    nun = ref.groupby("date")[feats].nunique()
    mx, med = nun.max(), nun.median()
    out = {}
    for f in feats:
        if mx[f] <= 1: out[f] = "regime_level"
        elif med[f] < LEVEL_LIKE_NUNIQUE or top_tie_share(ref, f) >= TIE_SHARE: out[f] = "level_like"
        else: out[f] = "cross_sectional"
    return out


def model_inputs(df, feats, kinds, basis, regime_inputs=None, f32=False):
    """the matrix the model scores: within-date ranks (rank basis) or the values as stored (input / raw basis)."""
    if basis != "rank":
        return df[feats].astype("float64")
    X = pd.DataFrame(index=df.index)
    nonreg = [f for f in feats if kinds[f] != "regime_level"]
    vals = df[nonreg].astype("float32") if f32 else df[nonreg]
    if nonreg:
        X[nonreg] = vals.groupby(df["date"].values).rank(pct=True).astype("float32")
    for f in feats:
        if kinds[f] == "regime_level":
            X[f] = (df["date"].map(regime_inputs[f]).astype("float32")
                    if regime_inputs is not None and f in regime_inputs else np.float32("nan"))
    return X[feats]


def longest_run(months, seqs, level):
    """engine_models._longest_run on the panel: the longest run of consecutive months above `level` for one series."""
    best = (0, None, None)
    for name, seq in seqs:
        run, start = 0, None
        for i, v in enumerate(seq):
            if v is not None and float(v) > level:
                if run == 0: start = months[i]
                run += 1
                if run > best[0]: best = (run, name, start)
            else:
                run, start = 0, None
    return best


def panel_status(panel, b):
    """policy reading of a panel, as engine_models.eval_triggers reads monitoring_v2: psi_breach = the worst in-scope cell
    over the panel months (breach > 0.25, watch > 0.10); psi_sustained = the longest run of months above 0.10 for one
    in-scope series (fires at 3). Status by the policy's severities: psi_breach red -> "breach"; a sustained run, or any
    in-scope month above 0.10 -> "watch"."""
    months = panel.get("months") or []
    seqs = [(f["name"], f["psi"]) for f in panel.get("features") or [] if f.get("kind") == "cross_sectional"]
    seqs.append(("score", panel.get("score_psi") or []))
    cells = [(n, months[i], v) for n, seq in seqs for i, v in enumerate(seq) if v is not None and i < len(months)]
    if not cells:
        return {"psi_breach": {"state": "not_measurable"}, "psi_sustained": {"state": "not_measurable"}}, "not_measurable", \
            "no in-scope PSI could be computed"
    n, mon, v = max(cells, key=lambda c: c[2])
    run, rn, since = longest_run(months, seqs, b["watch"])
    pb = {"state": band(v, b), "value": r4(v), "feature": n, "month": mon}
    pst = {"state": "breach" if run >= 3 else "watch" if run >= 2 else "ok", "value": run, "feature": rn, "since": since}
    status = "breach" if pb["state"] == "breach" else "watch" if (pb["state"] == "watch" or pst["state"] == "breach") else "ok"
    why = [f"worst in-scope month: {n} {v:.3f} @ {mon}"]
    if run >= 2: why.append(f"{rn} above {b['watch']} for {run} consecutive month(s) from {since}")
    return {"psi_breach": pb, "psi_sustained": pst}, status, "; ".join(why)


def evaluate(m, b):
    feats, ref, cur, basis = m["features"], m["ref"], m["cur"], m["basis"]
    kinds = classify(ref, feats)
    kinds.update({k: v for k, v in (m.get("kinds") or {}).items() if k in kinds})
    months = sorted(cur["date"].unique())
    latest = months[-1]
    X_ref = model_inputs(ref, feats, kinds, basis, m.get("regime_inputs"), m.get("rank_f32", False))
    X_cur = model_inputs(cur, feats, kinds, basis, m.get("regime_inputs"), m.get("rank_f32", False))
    raw_ref, raw_cur = (m.get("raw_ref"), m.get("raw_cur")) if basis == "input" else (ref, cur)
    raw_cols = set(raw_ref.columns) - {"date", "symbol"} if raw_ref is not None else set()
    cur_masks = {d: (cur["date"] == d).values for d in months}
    raw_masks = {d: (raw_cur["date"] == d).values for d in months} if raw_cur is not None else {}
    rows, panel_feats = [], []
    for f in feats:
        k = kinds[f]
        if k == "regime_level":
            continue
        seq = []
        for d in months:
            if k == "level_like":                            # judged on raw values, outside the scope (M-001 v4 panel)
                v = psi(_arr(raw_ref[f]), _arr(raw_cur.loc[raw_masks[d], f])) if f in raw_cols else None
            else:
                v = psi(_arr(X_ref[f]), _arr(X_cur.loc[cur_masks[d], f]))
            seq.append(r4(v))
        rp = None
        if k == "cross_sectional" and basis in ("rank", "input") and f in raw_cols:
            rp = r4(psi(_arr(raw_ref[f]), _arr(raw_cur.loc[raw_masks[latest], f])))
        lat = cur.loc[cur_masks[latest], f]
        null_ref = float(ref[f].isna().mean())
        thin = k == "cross_sectional" and null_ref > MAX_REF_NULL
        row = {"feature": f, "psi": seq[-1], "kind": "thin_reference" if thin else k,
               "basis": "raw" if (k == "level_like" or basis == "raw") else basis,
               "null_now": r4(float(lat.isna().mean())) if len(lat) else None, "null_ref": r4(null_ref)}
        if rp is not None: row["raw_psi"] = rp
        if k == "level_like" and f not in raw_cols: row["why"] = "level-like; raw values not in the table"
        elif k == "level_like": row["why"] = ("level-like (few distinct values per date, or a capped count with a >= 10% tie): "
                                              "raw values, outside the scope")
        elif thin: row["why"] = f"reference {null_ref:.0%} null: read as context, outside the scope"
        rows.append(row)
        panel_feats.append({"name": f, "kind": row["kind"], "psi": seq})
    score_seq, score_note = [None] * len(months), m.get("score_note")
    if m.get("score"):
        try:
            s_ref = m["score"](X_ref)
            score_seq = [r4(psi(np.asarray(s_ref, float), np.asarray(m["score"](X_cur.loc[cur_masks[d]]), float)))
                         for d in months]
        except Exception as e:                                          # a broken fit never sinks the run
            score_note = f"score PSI failed: {type(e).__name__}: {e}"[:240]
    labels = [ds(d) for d in months]
    panel = {"months": labels, "features": panel_feats, "score_psi": score_seq}
    triggers, status, reason = panel_status(panel, b)
    scope = [r for r in rows if r["kind"] == "cross_sectional" and r["psi"] is not None]
    if score_seq[-1] is not None:
        scope.append({"feature": "score", "psi": score_seq[-1], "kind": "score", "basis": "saved fit's score"})
    scope.sort(key=lambda r: -r["psi"])
    outside = sorted([r for r in rows if r["kind"] in ("level_like", "thin_reference")],
                     key=lambda r: -(r["psi"] if r["psi"] is not None else -1))
    reg = []
    for f in feats:
        if kinds[f] != "regime_level": continue
        v = cur.loc[cur_masks[latest], f].dropna()
        rv = ref.groupby("date")[f].first().dropna()
        if len(v) and len(rv) >= 10:
            reg.append({"feature": f, "level_pct": r4(float((rv.values < float(v.iloc[0])).mean())), "value": r4(float(v.iloc[0]))})
    reg.sort(key=lambda r: -abs((r["level_pct"] if r["level_pct"] is not None else 0.5) - 0.5))
    raw_top = sorted([r for r in rows if r.get("raw_psi") is not None], key=lambda r: -r["raw_psi"])[:5]
    lat_all = cur.loc[cur_masks[latest], feats]
    out = {
        "psi_max": scope[0]["psi"] if scope else None, "worst_feature": scope[0]["feature"] if scope else None,
        "status": status, "status_reason": reason, "triggers": triggers,
        "score_psi": score_seq[-1],
        "psi_by_feature": scope[:8],
        "outside_scope": outside[:6],
        "null_share": r4(float(lat_all.isna().values.mean())) if len(lat_all) else None,
        "null_share_ref": r4(float(ref[feats].isna().values.mean())),
        "sustained_months": triggers["psi_sustained"].get("value") or 0,
        "scored_at": ds(latest), "n_now": int(cur_masks[latest].sum()),
        "coverage": {"features": len(feats), "cross_sectional": sum(1 for f in feats if kinds[f] == "cross_sectional"),
                     "level_like": sum(1 for f in feats if kinds[f] == "level_like"),
                     "regime_level": sum(1 for f in feats if kinds[f] == "regime_level"),
                     "measured_in_scope": len(scope),
                     "thin_reference": [r["feature"] for r in rows if r["kind"] == "thin_reference"]},
        "context": {"raw_psi_max": raw_top[0]["raw_psi"] if raw_top else None,
                    "raw_top": [{"feature": r["feature"], "raw_psi": r["raw_psi"]} for r in raw_top],
                    "regime": reg[:5]},
        "panel": panel,
    }
    if score_note: out["score_note"] = score_note
    return out


# ------------------------------------------------------------------------------------------------ model loaders
def _ref_cur(path, datecol, cols, window, where="", fallback=None):
    dates = read_dates(path, datecol, where)
    lo, hi = window
    win = [d for d in dates if lo <= d <= hi]
    if not win and fallback:
        lo, hi = fallback; win = [d for d in dates if lo <= d <= hi]
    rd = spread(win)
    cd = cur_dates(dates, after=hi)
    df = read_rows(path, datecol, cols, rd + cd, where)
    return df[df["date"].isin(rd)].reset_index(drop=True), df[df["date"].isin(cd)].reset_index(drop=True), rd


def _reference(card, rd, ref, table, source="card development.period.train", window_text=None, **extra):
    txt, _, _ = card_window(card)
    return {"window": window_text or txt, "source": source, "table": table, "dates": len(rd),
            "first": ds(min(rd)) if rd else None, "last": ds(max(rd)) if rd else None, "rows": int(len(ref)), **extra}


def _date_level_inputs(path, datecol, kinds, feats, where=""):
    """expanding-percentile model inputs of the date-level features, over every date of the table (as the scorers do);
    a candidate that turns out to vary within some date is handed back as cross-sectional."""
    cand = [f for f in feats if kinds[f] == "regime_level"]
    h = date_level_history(path, datecol, cand, where)
    inputs, demote = {}, []
    for f in cand:
        if h[f"n__{f}"].max() > 1:
            demote.append(f); continue
        inputs[f] = pd.Series(expanding_pct(h[f"v__{f}"].astype("float64").values), index=pd.DatetimeIndex(h["date"]))
    return inputs, demote


def load_m001(card):
    import joblib
    gm = TV / "growth-model"; path = gm / "data" / "dataset_global_v5.parquet"
    b4 = joblib.load(gm / "models" / "final_y150_v4.joblib")
    feats = list(b4["features"]); names = __import__("pyarrow.parquet", fromlist=["x"]).ParquetFile(path).schema_arrow.names
    raw = [f for f in feats if f in names]
    _, win, _ = card_window(card)
    ref, cur, rd = _ref_cur(path, "fdate", ["symbol"] + ["f_" + f for f in feats] + raw, win, "market = 'US'")
    def split(df):
        X = df[["date", "symbol"]].copy()
        for f in feats: X[f] = df["f_" + f].astype("float64")
        R = df[["date", "symbol"] + raw].copy()
        return X, R
    Xr, Rr = split(ref); Xc, Rc = split(cur)
    med = b4["train_medians"]
    def score(X): return b4["model"].predict_proba(X[feats].fillna(med))[:, 1]
    notes = ["inputs are within-cohort ranks (pre-ranked f_* columns of dataset_global_v5, US cohorts): rank PSI is "
             "structurally ~0 and a breach means a coverage defect; context.raw_* = raw-level PSI (regime)",
             f"serving fit: models/final_y150_v4.joblib (fit_cutoff {b4.get('fit_cutoff')}); v5 global champion: none (v4 serves)"]
    try:   # replication: our score of the latest US cohort vs the published s150_raw
        st = pd.read_csv(gm / "results" / "scores_today_v5.csv", usecols=["symbol", "market", "fdate", "s150_raw"])
        st = st[st.market == "US"]
        last = Xc["date"].max()
        if len(st) and pd.Timestamp(st.fdate.max()) == last:
            mine = pd.Series(score(Xc[Xc["date"] == last]), index=Xc.loc[Xc["date"] == last, "symbol"].values)
            j = st.set_index("symbol")["s150_raw"].reindex(mine.index).dropna()
            notes.append(f"score replication vs scores_today_v5.csv s150_raw (US, {ds(last)}): max |diff| "
                         f"{float((mine.reindex(j.index) - j).abs().max()):.2e} over {len(j)} names")
    except Exception as e:
        notes.append(f"score replication skipped: {type(e).__name__}")
    return {"features": feats, "ref": Xr, "cur": Xc, "basis": "input", "raw_ref": Rr, "raw_cur": Rc, "score": score,
            "reference": _reference(card, rd, ref, rel(path) + " (market = US)", fit_cutoff=b4.get("fit_cutoff")),
            "notes": notes}


def _load_rank_model(card, path, feats, score=None, score_note=None, where="", notes=()):
    _, win, _ = card_window(card)
    ref, cur, rd = _ref_cur(path, "fdate", ["symbol"] + feats, win, where)
    kinds = classify(ref, feats)
    inputs, demote = _date_level_inputs(path, "fdate", kinds, feats, where)
    return {"features": feats, "ref": ref, "cur": cur, "basis": "rank", "regime_inputs": inputs,
            "kinds": {f: "cross_sectional" for f in demote}, "score": score, "score_note": score_note,
            "reference": _reference(card, rd, ref, rel(path)), "notes": list(notes)}


def load_m021(card):
    import joblib
    sm = TV / "swing-odds-model"; path = sm / "data" / "dataset_swing.parquet"
    s = joblib.load(sm / "models" / "final_y_p5_h10.joblib"); feats = list(s["feats"])
    med = pd.Series(s.get("impute_medians") or {})
    def score(X): return s["model"].predict_proba(X[feats].fillna(med).fillna(0.5))[:, 1]
    m = _load_rank_model(card, path, feats, score, notes=[
        "inputs are within-date ranks (wf_swing.rank_transform rebuilt here: ranks over every row of the date, date-level "
        "inputs as an expanding percentile); rank PSI is structurally ~0, context.raw_* = raw-level PSI (regime)",
        f"saved fit: models/final_y_p5_h10.joblib ({s.get('kind')}, fitted {s.get('fitted')}, trained through {s.get('train_through')})"])
    try:   # replication vs the published score
        st = pd.read_csv(sm / "results" / "scores_today.csv")
        col = next((c for c in ("score", "p", "prob") if c in st.columns), None)
        last = m["cur"]["date"].max(); c = m["cur"]
        if col:
            k = classify(m["ref"], feats); k.update(m["kinds"])
            X = model_inputs(c, feats, k, "rank", m["regime_inputs"])
            mine = pd.Series(score(X[(c["date"] == last).values]), index=c.loc[c["date"] == last, "symbol"].values)
            j = st.set_index("symbol")[col].reindex(mine.index).dropna()
            m["notes"].append(f"score replication vs results/scores_today.csv {col} ({ds(last)}): max |diff| "
                              f"{float((mine.reindex(j.index) - j).abs().max()):.2e} over {len(j)} names")
    except Exception as e:
        m["notes"].append(f"score replication skipped: {type(e).__name__}")
    return m


def load_m022(card):
    import joblib
    se = TV / "swing-excess-ranker"; path = se / "data" / "dataset_m022.parquet"
    meta = joblib.load(se / "models" / "final_m022_meta.joblib"); feats = list(meta["feats"])
    return _load_rank_model(card, path, feats, None,
                            score_note=("score PSI not measurable: the US champion (xgb_A) is refit every run and its booster "
                                        "is never saved (models/final_m022_meta.joblib holds metadata only)"),
                            notes=["inputs are within-date ranks (wf_m022.rank_transform by fdate, rebuilt here); rank PSI is "
                                   "structurally ~0, context.raw_* = raw-level PSI (regime)",
                                   f"champion {meta.get('champion', {}).get('config')} ({meta.get('kind')}), fitted "
                                   f"{meta.get('fitted')}, trained through {meta.get('train_through')}; non-US shadow blocs "
                                   "(dataset_global.parquet) are not in this reading"])


def _m023_boosters():
    import xgboost as xgb
    md = TV / "next-day-upside-ranker" / "models"; man = json.load(open(md / "manifest.json")); bs = []
    for k, info in man["seed_models"].items():
        bst = xgb.Booster(); bst.load_model(str(md / info["file"])); bs.append(bst)
    return man, bs


def load_m023(card):
    nd = TV / "next-day-upside-ranker"; path = nd / "data" / "dataset_m023.parquet"
    man, bs = _m023_boosters(); feats = list(man["features"])
    def score(X): return np.mean([bst.inplace_predict(np.ascontiguousarray(X[feats].values, dtype=np.float32)) for bst in bs], axis=0)
    _, win, _ = card_window(card)
    dates = read_dates(path, "date", "t2 = 1")
    rd = spread([d for d in dates if win[0] <= d <= win[1]])
    snaps = sorted((nd / "results" / "shadow").glob("snap_*.parquet"))
    if not snaps: raise FileNotFoundError("no results/shadow/snap_*.parquet")
    snap = pd.read_parquet(snaps[-1]); snap = snap[snap["t2"].astype(bool)].copy()
    snap["date"] = pd.to_datetime(snap["date"]); latest = snap["date"].max()
    prior = [d for d in cur_dates(list(dates) + [latest], after=win[1]) if d < latest]
    df = read_rows(path, "date", ["symbol"] + feats, rd + prior, "t2 = 1")
    ref = df[df["date"].isin(rd)].reset_index(drop=True)
    cur = pd.concat([df[df["date"].isin(prior)], snap[["date", "symbol"] + feats]], ignore_index=True)
    notes = ["inputs are within-date ranks over the t2 population (features_m023.rank_within_date: float32, average, pct); "
             "rank PSI is structurally ~0, context.raw_* = raw-level PSI (regime)",
             f"latest = the shadow decision-time snapshot {snaps[-1].name}; prior months from dataset_m023.parquet",
             "saved fit: models/x6_s{1,2,3}.json (3-seed XGBoost, mean prediction); status SHADOW / NOT FIT"]
    try:
        k = {f: "cross_sectional" for f in feats}
        Xs = model_inputs(snap.assign(date=latest), feats, k, "rank", None, True)
        notes.append(f"score replication vs the snapshot's own x6: max |diff| {float(np.abs(score(Xs) - snap['x6'].values).max()):.2e} "
                     f"over {len(snap)} names")
    except Exception as e:
        notes.append(f"score replication skipped: {type(e).__name__}")
    return {"features": feats, "ref": ref, "cur": cur, "basis": "rank", "rank_f32": True, "score": score,
            "reference": _reference(card, rd, ref, rel(path) + " (t2 rows)"), "notes": notes}


def _opt_history(dates_filter=None):
    files = sorted((ROOT / "data" / "options_history").glob("*.csv"))
    parts = []
    for p in files:
        d = pd.Timestamp(p.stem)
        if dates_filter is not None and not dates_filter(d): continue
        x = pd.read_csv(p)
        x = x[~x["symbol"].astype(str).str.contains(r"\.", regex=True)]           # US option names (the tagged book)
        x["date"] = d; parts.append(x)
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


OPT_FEATS = ["iv30", "rv20", "vrp", "term_slope", "skew"]


def _load_opt(card, mid):
    txt, win, per = card_window(card)
    h = _opt_history()
    dates = sorted(h["date"].unique())
    source, wtxt = "card development.period.train", txt
    if win is None:
        asof = pd.Timestamp(per.get("as_of")) if per.get("as_of") else None
        win = (pd.Timestamp("1900-01-01"), asof) if asof is not None else None
        source = (f"fallback: the card names no training window; reference = every options_history session on disk up to the "
                  f"card's development as_of ({per.get('as_of')})")
        wtxt = f"(not stated) → {per.get('as_of')}"
    rd = [d for d in dates if win[0] <= d <= win[1]]
    cd = cur_dates(dates, after=win[1])
    ref = h[h["date"].isin(rd)].reset_index(drop=True); cur = h[h["date"].isin(cd)].reset_index(drop=True)
    feats = [f for f in OPT_FEATS if f in h.columns]
    return {"features": feats, "ref": ref, "cur": cur, "basis": "raw", "kinds": {f: "cross_sectional" for f in feats},
            "reference": _reference(card, rd, ref, "sp500-dashboard/data/options_history/*.csv (US names)", source,
                                    window_text=wtxt, coverage=f"{len(rd)} sessions on disk inside the window"),
            "notes": ["rule engine: PSI of its INPUT columns as snapshotted daily (data/options_history = the options.json "
                      "fields iv30, rv20, vrp, term_slope, skew); straddle_edge, atm_spread_pct, oi_total and iv_pctile have "
                      "no history on disk and are not measured"]}


def load_m004(card): return _load_opt(card, "M-004")


def load_m005(card):
    m = _load_opt(card, "M-005")
    m["notes"].append("M-005 reads M-004's inputs (options.json) plus oi.json and options_wings.json; the last two keep no history")
    return m


def load_m013(card):
    files = sorted((ROOT / "data" / "gap_history").glob("gap_*.json"))
    parts = []
    for p in files:
        rows = _json(p)
        rows = rows.get("rows") if isinstance(rows, dict) else rows
        if not rows: continue
        x = pd.DataFrame(rows); x["date"] = pd.Timestamp(p.stem.replace("gap_", "")); parts.append(x)
    h = pd.concat(parts, ignore_index=True)
    for f in ("gap", "gap_atr", "premarket_vol"): h[f] = pd.to_numeric(h.get(f), errors="coerce")
    # the board lists |gap| >= 3%; which SIDE dominates is the market's overnight move (one value per day), so the sizes are
    # measured and the side is read as a date-level level (context.regime), as the policy reads market-wide rows
    h["abs_gap"] = h["gap"].abs(); h["abs_gap_atr"] = h["gap_atr"].abs()
    h["share_gap_up"] = h.groupby("date")["gap"].transform(lambda s: float((s > 0).mean()))
    feats = ["abs_gap", "abs_gap_atr", "premarket_vol", "share_gap_up"]
    txt, win, _ = card_window(card)
    # a board day holds ~45 names (median), so one day fails the 100-row guard most days and swings with that morning's
    # market move: "now" is the latest month of board days (20 sessions — the policy's monthly cadence)
    days = sorted(h["date"].unique()); now = days[-min(20, max(1, len(days) // 2)):]
    ref = h[~h["date"].isin(now) & (h["date"].between(*win) if win else True)].reset_index(drop=True)
    cur = h[h["date"].isin(now)].reset_index(drop=True)
    cur["date"] = days[-1]                                # one "now" bucket, dated by the scored day
    rd = sorted(ref["date"].unique())
    return {"features": feats, "ref": ref, "cur": cur, "basis": "raw",
            "kinds": {f: "cross_sectional" for f in feats if f != "share_gap_up"},
            "reference": _reference(card, rd, ref, "sp500-dashboard/data/gap_history/gap_*.json",
                                    "card window 2018→2026: its 2.1M name-day backtest is not on disk, so the reference is the "
                                    "board's own days on disk inside that window, before the scored month",
                                    now_sessions=f"{ds(min(now))}..{ds(max(now))} ({len(now)} board days pooled)"),
            "notes": ["rule engine: PSI of the board's INPUT columns among the names on it (premarket gap size in % and in "
                      "ATRs, premarket volume); the up/down mix is a market-wide daily level (context.regime). Above-200DMA, "
                      "RS6 and ATR% are not kept in gap_history and are not measured",
                      "Tier 4 (Low/Low): the policy asks for annual / on-trigger monitoring only"]}


# ------------------------------------------------------------------------------------------------ M-012 (saved scaler)
M012_BINARY = ["dur_250d", "dur_ath", "from_above", "is_retest"]
M012_REGIME = ["reg_risk_on", "reg_risk_off"]
M012_CONT = ["rvol", "touches", "dist_atr"]          # range10_atr, vol_vs_60d are not in highlow.json


def m012_fits():
    p = ROOT / "models" / "M-012" / "coef_history.jsonl"
    last = {}
    for line in open(p):
        line = line.strip()
        if not line: continue
        r = json.loads(line); last[r["direction"]] = r
    return last


def m012_frame():
    d = _json(ROOT / "web" / "data" / "highlow.json") or {}
    x = pd.DataFrame(d.get("rows") or [])
    lt = x["level_type"].astype(str)
    f = pd.DataFrame({
        "direction": np.where(lt.str.endswith("_high"), "high", np.where(lt.str.endswith("_low"), "low", None)),
        "dur_250d": lt.str.startswith("250d").astype(float), "dur_ath": lt.str.startswith("ath").astype(float),
        "from_above": (x["approach"] == "above").astype(float), "is_retest": (x["retest_kind"] == "retest").astype(float),
        "reg_risk_on": (x["regime"] == "risk_on").astype(float), "reg_risk_off": (x["regime"] == "risk_off").astype(float),
        "rvol": pd.to_numeric(x["rvol"], errors="coerce").clip(0, 5),
        "touches": pd.to_numeric(x["touches"], errors="coerce").clip(0, 20),
        "dist_atr": pd.to_numeric(x["dist_atr"], errors="coerce").clip(-1, 1)})
    return f, d.get("as_of")


def eval_m012(card, b):
    fits = m012_fits(); f, as_of = m012_frame()
    rows, panel, smd = [], [], []
    for direction in ("high", "low"):
        fit = fits.get(direction)
        if not fit: continue
        g = f[f["direction"] == direction]; n_ref = int(fit.get("n_events") or 0)
        for c in M012_BINARY + M012_REGIME:
            v = r4(psi_binary(float(fit["scaler_mean"][c]), n_ref, g[c].values)) if c in M012_BINARY else None
            k = "cross_sectional" if c in M012_BINARY else "regime_level"
            if k == "cross_sectional":
                rows.append({"feature": f"{c} ({direction}s)", "psi": v, "kind": k, "basis": "share vs training share",
                             "share_now": r4(float(g[c].mean())) if len(g) else None,
                             "share_ref": r4(float(fit["scaler_mean"][c])), "null_now": 0.0, "null_ref": 0.0})
                panel.append({"name": f"{c} ({direction}s)", "kind": k, "psi": [v]})
        for c in M012_CONT:
            mu, sd = float(fit["scaler_mean"][c]), float(fit["scaler_scale"][c])
            vals = g[c].dropna()
            if len(vals) and sd > 0:
                smd.append({"feature": f"{c} ({direction}s)", "smd": r4((float(vals.mean()) - mu) / sd),
                            "mean_now": r4(float(vals.mean())), "mean_ref": r4(mu)})
    scope = [r for r in rows if r["psi"] is not None]
    worst = max(scope, key=lambda r: r["psi"]) if scope else None
    rows.sort(key=lambda r: -(r["psi"] if r["psi"] is not None else -1))
    smd.sort(key=lambda r: -abs(r["smd"] or 0))
    fit_asof = (fits.get("high") or {}).get("as_of")
    panel_ = {"months": [as_of], "features": panel, "score_psi": [None]}
    triggers, status, reason = panel_status(panel_, b)
    return {
        "psi_max": worst["psi"] if worst else None, "worst_feature": worst["feature"] if worst else None,
        "status": status, "triggers": triggers,
        "status_reason": reason + "; continuous inputs read as a standardised mean shift (context.smd), not PSI",
        "score_psi": None, "score_note": "score PSI not measurable: the reference score distribution is not persisted",
        "psi_by_feature": rows[:8], "outside_scope": [],
        "null_share": r4(float(f[M012_BINARY + M012_CONT].isna().values.mean())) if len(f) else None,
        "null_share_ref": None, "sustained_months": 0, "scored_at": as_of, "n_now": int(len(f)),
        "coverage": {"features": 11, "cross_sectional": 4 * 2, "level_like": 0, "regime_level": 2 * 2,
                     "measured_in_scope": len(scope), "not_measurable": ["range10_atr", "vol_vs_60d"]},
        "context": {"smd": smd[:6], "regime": [{"feature": "regime (today)", "share_risk_on": r4(float(f["reg_risk_on"].mean())) if len(f) else None}]},
        "panel": panel_,
        "reference": {"window": "the full event history each run refits on (the card names no window)",
                      "source": "the saved fits: models/M-012/coef_history.jsonl scaler_mean / scaler_scale (training share / s.d.)",
                      "table": "sp500-dashboard/models/M-012/coef_history.jsonl", "fit_as_of": fit_asof,
                      "rows": {d: int((fits.get(d) or {}).get("n_events") or 0) for d in ("high", "low")}},
        "notes": ["the engine refits both direction models on the full event history every run and persists only the "
                  "coefficients and the scaler, so the training distribution is known by its mean and s.d.: the 0/1 inputs "
                  "are measured exactly (a Bernoulli is its mean), the continuous ones by a standardised mean shift",
                  "now = the active retests in web/data/highlow.json; range10_atr and vol_vs_60d are not published there"]}


# ------------------------------------------------------------------------------------------------ frozen baselines
def _frozen_eval(mid, cur, feats, scored_at, table, prev, b, why):
    prev_ref = ((prev.get("models") or {}).get(mid) or {}).get("reference") or {}
    frozen = prev_ref.get("frozen") if prev_ref.get("kind") == "frozen_baseline" else None
    rows, panel = [], []
    if frozen and frozen.get("bins") and str(scored_at) <= str(frozen.get("date")):
        prev_m = (prev.get("models") or {}).get(mid) or {}            # no newer data since the freeze: keep the baseline
        out = {k: v for k, v in prev_m.items() if k not in ("seconds",)}
        out.update(status="baseline", status_reason=(f"baseline frozen from {frozen.get('date')}; no newer data yet "
                                                     f"(inputs dated {scored_at})"), reference=prev_ref)
        return out
    if frozen and frozen.get("bins"):
        for f in feats:
            v = r4(psi_frozen(frozen["bins"].get(f), cur[f].values))
            rows.append({"feature": f, "psi": v, "kind": "cross_sectional", "basis": "raw vs frozen bins",
                         "null_now": r4(float(cur[f].isna().mean())), "null_ref": (frozen.get("null") or {}).get(f)})
            panel.append({"name": f, "kind": "cross_sectional", "psi": [v]})
        scope = [r for r in rows if r["psi"] is not None]
        worst = max(scope, key=lambda r: r["psi"]) if scope else None
        triggers, status, reason = panel_status({"months": [scored_at], "features": panel, "score_psi": [None]}, b)
        reason += f" (vs the baseline frozen {frozen.get('date')})"
        ref = prev_ref
    else:
        bins = {f: freeze_bins(cur[f].values) for f in feats}
        ref = {"kind": "frozen_baseline", "window": f"frozen {scored_at}", "source": why, "table": table,
               "rows": int(len(cur)), "frozen": {"date": scored_at, "bins": bins,
                                                 "null": {f: r4(float(cur[f].isna().mean())) for f in feats}}}
        worst, status, reason = None, "baseline", (f"baseline frozen from {scored_at}; the first drift reading comes on the "
                                                   f"next run with newer data")
        triggers = {"psi_breach": {"state": "not_measurable"}, "psi_sustained": {"state": "not_measurable"}}
    rows.sort(key=lambda r: -(r["psi"] if r["psi"] is not None else -1))
    return {"psi_max": worst["psi"] if worst else None, "worst_feature": worst["feature"] if worst else None,
            "status": status, "status_reason": reason, "triggers": triggers, "score_psi": None, "psi_by_feature": rows[:8],
            "outside_scope": [],
            "null_share": r4(float(cur[feats].isna().values.mean())) if len(cur) else None,
            "null_share_ref": None, "sustained_months": 0, "scored_at": scored_at, "n_now": int(len(cur)),
            "coverage": {"features": len(feats), "cross_sectional": len(feats), "level_like": 0, "regime_level": 0,
                         "measured_in_scope": sum(1 for r in rows if r["psi"] is not None)},
            "context": {}, "panel": {"months": [scored_at], "features": panel, "score_psi": [None]}, "reference": ref}


def eval_m011(card, b, prev):
    d = _json(ROOT / "web" / "data" / "swing.json") or {}
    x = pd.DataFrame(d.get("rows") or [])
    feats = [f for f in ("atr_pct", "rs_1m", "rs_3m", "rs_6m", "bbw_pctile", "score_up10", "vol_accum", "days_to_earnings") if f in x.columns]
    for f in feats: x[f] = pd.to_numeric(x[f], errors="coerce")
    out = _frozen_eval("M-011", x, feats, d.get("as_of"), "sp500-dashboard/web/data/swing.json", prev, b,
                       "the card's 2018-08→2026-08 backtest inputs are not on disk and swing.json keeps no history; "
                       "baseline = the screen's input columns over the whole swing.json universe on the frozen date")
    out["notes"] = ["rule engine: PSI of the screen's INPUT columns in web/data/swing.json (RS 1/3/6m, ATR%, Bollinger-width "
                    "percentile, measured up-odds, volume accumulation, days to earnings); RS columns are percentiles, so "
                    "their PSI is structurally small"]
    return out


def eval_m024(card, b, prev):
    bb = TV / "bottleneck-beneficiary-model"
    x = pd.read_csv(bb / "results" / "outputs_today_v1.csv")
    meta = _json(bb / "results" / "outputs_meta_v1.json") or {}
    x = x[x["in_universe"].astype(str).str.lower() == "true"].copy()
    x["themes_n"] = x["themes"].fillna("").astype(str).map(lambda s: len([t for t in s.split("|") if t]))
    feats = [f for f in ("score", "dvol_m", "mcap_b", "themes_n", "rpo_accel") if f in x.columns]
    for f in feats: x[f] = pd.to_numeric(x[f], errors="coerce")
    as_of = meta.get("as_of") or meta.get("scored_at") or meta.get("date")
    if not as_of:
        as_of = datetime.fromtimestamp((bb / "results" / "outputs_today_v1.csv").stat().st_mtime, SGT).date().isoformat()
    out = _frozen_eval("M-024", x, feats, str(as_of)[:10], "bottleneck-beneficiary-model/results/outputs_today_v1.csv", prev, b,
                       "the card names no training window (test 2016→2025, a dated filings rule with no fit) and no "
                       "historical input table is on disk; baseline = today's universe members")
    out["notes"] = ["rule: PSI of its INPUT columns over the universe members (M-001 score that orders them, $ volume and "
                    "market cap behind the floors, theme count, RPO acceleration)"]
    return out


# ------------------------------------------------------------------------------------------------ run
LOADERS = {"M-001": load_m001, "M-004": load_m004, "M-005": load_m005, "M-013": load_m013,
           "M-021": load_m021, "M-022": load_m022, "M-023": load_m023}


def run(only=None, prev=None):
    pol = policy(); b = bands(pol); prev = prev or {}
    models, timings = {}, {}
    for mid in MODEL_IDS:
        if only and mid not in only: continue
        t0 = time.time()
        card, cpath = load_card(mid)
        if is_retired(card):
            log(f"{mid}: retired ({str(card.get('status'))[:40]!r}) — not monitored"); continue
        head = {"name": card.get("name"), "tier": tier_of(card, pol),
                "class": (card.get("classification") or {}).get("subtype"), "status_card": card.get("status")}
        try:
            if mid in LOADERS:
                m = LOADERS[mid](card)
                res = evaluate(m, b)
                res["reference"] = m["reference"]; res["basis"] = m["basis"]; res["notes"] = m.get("notes", [])
                if m.get("score_note") and "score_note" not in res: res["score_note"] = m["score_note"]
            elif mid == "M-012":
                res = eval_m012(card, b); res["basis"] = "raw"
            elif mid == "M-011":
                res = eval_m011(card, b, prev); res["basis"] = "raw"
            elif mid == "M-024":
                res = eval_m024(card, b, prev); res["basis"] = "raw"
            else:
                continue
        except Exception as e:
            log(f"{mid}: FAILED {type(e).__name__}: {e}")
            res = {"psi_max": None, "status": "error", "status_reason": f"{type(e).__name__}: {e}"[:300],
                   "psi_by_feature": [], "null_share": None, "reference": None, "scored_at": None}
        timings[mid] = round(time.time() - t0, 1)
        models[mid] = {**head, **res, "seconds": timings[mid]}
        log(f"{mid}: {models[mid].get('status')} psi_max={models[mid].get('psi_max')} ({timings[mid]}s)")
    return models, b


def scope_block(pol, models):
    """the production Tier 1-3 models the Hub counts, and which of them this monitor covers."""
    req, out = [], {}
    from_status = lambda s: any(k in str(s or "").lower() for k in ("prod", "live", "monitoring", "deployed", "steady"))
    for mid, p in sorted(card_paths().items()):
        c = _json(p) or {}
        if (c.get("classification") or {}).get("class") == "tool" or str(mid).startswith("T-"): continue
        if from_status(c.get("status")) and tier_of(c, pol) <= 3: req.append(mid)
    return {"production_tier_1_3": req, "covered": [m for m in req if m in models],
            "not_covered": [m for m in req if m not in models],
            "also_monitored": [m for m in models if m not in req],
            "note": "models outside this monitor (structural valuation and options engines, M-019's own outcome monitor) "
                    "have no input table wired here yet"}


def assemble(models, b, prev=None, only=None):
    prev = prev or {}
    if only and prev.get("models"):
        for mid, v in prev["models"].items():
            if mid not in models: models[mid] = v
    pol = policy()
    dates = [m.get("scored_at") for m in models.values() if m.get("scored_at")]
    return {"as_of": max(dates) if dates else None,
            "generated": datetime.now(SGT).isoformat(timespec="seconds"),
            "method": ("PSI (M-001's implementation: 10 reference-quantile bins, discrete guard, 1e-4 clip, >= 100 rows a side) "
                       "of each model's inputs on its latest scoring date vs the window its card names; scope = cross-"
                       "sectional inputs + the saved fit's score; date-level inputs read as levels; bands from policy.json"),
            "bands": b, "writer": "pipeline/monitor_psi.py",
            "scope": scope_block(pol, models),
            "models": {k: models[k] for k in sorted(models)}}


def write_atomic(path, obj):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix="." + path.name + ".", suffix=".tmp")
    with os.fdopen(fd, "w") as fh:
        json.dump(obj, fh, separators=(",", ":"), allow_nan=False)
    os.chmod(tmp, 0o644)                                  # mkstemp makes 0600; web/data files are world-readable
    os.replace(tmp, path)


def print_table(doc):
    print(f"model_monitor  as_of={doc.get('as_of')}  bands watch>{doc['bands']['watch']} breach>{doc['bands']['breach']}")
    print(f"{'model':7} {'T':>1} {'scored':10} {'psi_max':>7} {'status':14} {'worst':26} {'score':>6} {'raw_max':>7} "
          f"{'null now/ref':>12} {'mon':>3}  reference")
    for mid, m in doc["models"].items():
        ref = m.get("reference") or {}
        ctx = m.get("context") or {}
        nn = m.get("null_share"); nr = m.get("null_share_ref")
        print(f"{mid:7} {m.get('tier') or '':>1} {str(m.get('scored_at') or '-'):10} "
              f"{'-' if m.get('psi_max') is None else format(m['psi_max'], '.3f'):>7} {str(m.get('status')):14} "
              f"{str(m.get('worst_feature') or '-')[:26]:26} {'-' if m.get('score_psi') is None else format(m['score_psi'], '.3f'):>6} "
              f"{'-' if ctx.get('raw_psi_max') is None else format(ctx['raw_psi_max'], '.3f'):>7} "
              f"{('-' if nn is None else format(nn, '.3f')) + '/' + ('-' if nr is None else format(nr, '.3f')):>12} "
              f"{len((m.get('panel') or {}).get('months') or []):>3}  {str(ref.get('window'))[:34]} ({ref.get('dates', '-')}d)")
    sc = doc.get("scope") or {}
    print(f"scope: production T1-3 {len(sc.get('production_tier_1_3', []))} · covered {sc.get('covered')} · "
          f"not covered {sc.get('not_covered')} · also monitored {sc.get('also_monitored')}")


# ------------------------------------------------------------------------------------------------ explain (saved fits)
def _dir(rho):
    return "+" if rho is not None and rho > 0.15 else MINUS if rho is not None and rho < -0.15 else "~"


def _spearman(x, y):
    s = pd.DataFrame({"x": x, "y": y}).dropna()
    if len(s) < 30 or s["x"].nunique() < 2 or s["y"].nunique() < 2: return None
    return float(s["x"].rank().corr(s["y"].rank()))


def _shap_block(contrib, X, feats, top=10):
    imp = np.abs(contrib).mean(axis=0)
    tot = float(imp.sum()) or 1.0
    order = np.argsort(-imp)[:top]
    return [{"name": feats[j], "importance": round(float(imp[j]), 6), "share_pct": round(100 * float(imp[j]) / tot, 1),
             "direction": _dir(_spearman(X[:, j], contrib[:, j]))} for j in order]


def explain_m001():
    gm = TV / "growth-model"; p = gm / "results" / "shap_v4.json"; fit = gm / "models" / "final_y150_v4.joblib"
    d = _json(p)
    if not d or not fit.exists():
        return {"status": "skipped", "reason": "results/shap_v4.json or models/final_y150_v4.joblib missing"}
    fit_saved = datetime.fromtimestamp(fit.stat().st_mtime, SGT)
    ts = pd.Timestamp(d.get("ts")).tz_localize(SGT) if d.get("ts") else None
    rows = sorted(d.get("all_features") or d.get("top20_shap") or [], key=lambda r: -float(r.get("mean_abs_shap") or 0))[:10]
    return {"method": "mean |SHAP| (TreeExplainer) of the saved RandomForest; inputs are within-cohort percentile ranks, "
                      "direction = sign of the Spearman correlation between a feature's rank and its SHAP value",
            "as_of": str(d.get("ts", ""))[:10], "fit": "models/final_y150_v4.joblib (v4 RF, serving every market under v5)",
            "sample": (d.get("sample") or {}).get("global"), "source": "growth-model/results/shap_v4.json",
            **({"note": "artifact older than the saved fit — re-run code/exp/shap_v4.py"} if ts is not None and ts < fit_saved else {}),
            "features": [{"name": r["feature"], "importance": round(float(r["mean_abs_shap"]), 6),
                          "share_pct": round(float(r.get("shap_share_pct") or 0), 1),
                          "direction": _dir(r.get("direction_spearman"))} for r in rows]}


def _labels_m012():
    try:
        tree = ast.parse(open(ROOT / "pipeline" / "engine_highlow.py").read())
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "FEATURE_LABELS" for t in node.targets):
                return ast.literal_eval(node.value)
    except Exception:
        pass
    return {}


def explain_m012():
    fits = m012_fits(); labels = _labels_m012(); rows = []
    for direction in ("high", "low"):
        fit = fits.get(direction)
        if not fit: continue
        for f, c in fit["coef"].items():
            rows.append({"name": f, "label": labels.get(f, f), "model": direction, "importance": round(abs(float(c)), 6),
                         "direction": "+" if c > 0 else MINUS if c < 0 else "~"})
    rows.sort(key=lambda r: -r["importance"])
    h = fits.get("high") or {}
    return {"method": "|coefficient x feature s.d.| of the saved per-direction logistic fits: the coefficients act on "
                      "StandardScaler inputs whose scale is the training s.d., so the standardised coefficient is that product; "
                      "direction = coefficient sign (a higher input raises the odds the level breaks)",
            "as_of": h.get("as_of"), "fit": f"models/M-012/coef_history.jsonl (sha high {h.get('sha')}, low "
                                            f"{(fits.get('low') or {}).get('sha')}; refit every run)",
            "features": rows[:10]}


def explain_m021():
    import joblib
    p = TV / "swing-odds-model" / "models" / "final_y_p5_h10.joblib"
    if not p.exists(): return {"status": "skipped", "reason": "models/final_y_p5_h10.joblib missing"}
    s = joblib.load(p); pipe = s["model"]
    lr = pipe.named_steps.get("logisticregression"); sc = pipe.named_steps.get("standardscaler")
    coef = lr.coef_[0]; feats = list(s["feats"])
    # coef acts on (x - mean) / scale: per raw-rank unit it is coef / scale, times the training s.d. (= scale) -> coef
    imp = np.abs(coef / sc.scale_ * sc.scale_)
    order = np.argsort(-imp)[:10]
    twins = sorted({tuple(sorted((feats[i], feats[j]))) for i in order for j in range(len(feats))
                    if i != j and abs(coef[i] - coef[j]) < 1e-9 and abs(sc.scale_[i] - sc.scale_[j]) < 1e-9})
    extra = ({"note": "identical after the within-date rank transform, so the L2 penalty splits one weight between them: "
                      + "; ".join(f"{a} = {b}" for a, b in twins)} if twins else {})
    return {"method": "|coefficient x feature s.d.| of the saved logistic pipeline (StandardScaler -> LogisticRegression); "
                      "inputs are within-date ranks; direction = coefficient sign, conditional on the other inputs", **extra,
            "as_of": str(s.get("fitted", ""))[:10], "fit": f"models/final_y_p5_h10.joblib (C={lr.C}, trained through "
                                                           f"{s.get('train_through')}, {s.get('n_train'):,} rows)",
            "features": [{"name": feats[j], "importance": round(float(imp[j]), 6),
                          "direction": "+" if coef[j] > 0 else MINUS if coef[j] < 0 else "~"} for j in order]}


def explain_m022():
    import xgboost as xgb
    se = TV / "swing-excess-ranker"
    meta_g = _json(se / "models" / "global_G_pooled_meta.json") or {}
    files = [se / "models" / f"global_G_pooled_s{s}.ubj" for s in (meta_g.get("seeds") or [7, 11, 23])]
    note_us = ("US list not explained: the champion xgb_A is refit every run by code/score_m022.py and its booster is never "
               "saved (models/final_m022_meta.joblib is metadata only); persisting it would let this block cover the US list")
    if not all(p.exists() for p in files):
        return {"status": "skipped", "reason": note_us + "; global boosters missing too"}
    feats = (_json(se / "results" / "global" / "dataset_global_meta.json") or {}).get("features")
    path = se / "data" / "dataset_global.parquet"
    dmax = pd.Timestamp(_duck().execute('SELECT max(fdate) FROM read_parquet(?)', [str(path)]).fetchone()[0])
    q = (f'SELECT * FROM (SELECT {", ".join(chr(34) + f + chr(34) for f in feats)} FROM read_parquet(?) WHERE fdate >= ?) '
         f'USING SAMPLE 6000 ROWS (reservoir, 7)')                 # filter first, then sample
    X = _duck().execute(q, [str(path), (dmax - pd.Timedelta(days=10)).to_pydatetime()]).df()[feats].astype("float32")
    dm = xgb.DMatrix(X, missing=np.nan)
    contrib = None
    for p in files:
        bst = xgb.Booster(); bst.load_model(str(p))
        c = bst.predict(dm, pred_contribs=True)[:, :-1]
        contrib = c if contrib is None else contrib + c
    contrib /= len(files)
    return {"method": "mean |TreeSHAP| (xgboost pred_contribs) of the 3-seed mean of the saved boosters; direction = sign of "
                      "the Spearman correlation between the input rank and its SHAP value",
            "as_of": meta_g.get("fitted", "")[:10], "scope": "global G_pooled boosters (non-US SHADOW lists, 22 markets)",
            "fit": f"models/global_G_pooled_s*.ubj (trained through {meta_g.get('train_through')})",
            "sample": f"{len(X):,} rows from the last 10 days of data/dataset_global.parquet (to {ds(dmax)})",
            "note": note_us, "features": _shap_block(contrib, X.values, feats)}


def explain_m023():
    nd = TV / "next-day-upside-ranker"
    man, bs = _m023_boosters(); feats = list(man["features"])
    snaps = sorted((nd / "results" / "shadow").glob("snap_*.parquet"))
    snap = pd.read_parquet(snaps[-1]); snap = snap[snap["t2"].astype(bool)].copy(); snap["date"] = pd.to_datetime(snap["date"])
    X = model_inputs(snap, feats, {f: "cross_sectional" for f in feats}, "rank", None, True).values.astype(np.float32)
    import xgboost as xgb
    if any(bst.feature_names and list(bst.feature_names) != feats for bst in bs):
        return {"status": "skipped", "reason": "booster feature order differs from manifest.json features"}
    dm = xgb.DMatrix(X, missing=np.nan, feature_names=feats)
    contrib = np.mean([bst.predict(dm, pred_contribs=True)[:, :-1] for bst in bs], axis=0)
    return {"method": "mean |TreeSHAP| (xgboost pred_contribs) of the 3-seed mean of the saved boosters on today's ranked "
                      "inputs; direction = sign of the Spearman correlation between the input rank and its SHAP value",
            "as_of": ds(snap["date"].max()), "fit": "models/x6_s{1,2,3}.json (manifest " + str(man.get("created", ""))[:10] + ")",
            "sample": f"{len(X):,} t2 names in {snaps[-1].name}", "features": _shap_block(contrib, X, feats)}


EXPLAINERS = {"M-001": explain_m001, "M-012": explain_m012, "M-021": explain_m021, "M-022": explain_m022, "M-023": explain_m023}


def explain_all(only=None):
    out = {}
    for mid, fn in EXPLAINERS.items():
        if only and mid not in only: continue
        t0 = time.time()
        try:
            out[mid] = fn()
        except Exception as e:
            out[mid] = {"status": "skipped", "reason": f"{type(e).__name__}: {e}"[:300]}
        log(f"explain {mid}: {'ok' if 'features' in out[mid] else out[mid].get('reason')} ({time.time() - t0:.1f}s)")
    return out


# ------------------------------------------------------------------------------------------------ card edits
def _md5(b):
    return hashlib.md5(b).hexdigest()


def _top_key_span(text, key, unit):
    """(value_start, value_end) of a top-level key written at the card's indent; the anchor must match exactly once."""
    pat = re.compile(r"\n" + re.escape(unit) + re.escape(json.dumps(key)) + r": ")
    hits = list(pat.finditer(text))
    if len(hits) != 1: return None, len(hits)
    start = hits[0].end()
    _, end = json.JSONDecoder().raw_decode(text, start)
    return (start, end), 1


def _ser(val, unit, ensure_ascii):
    return json.dumps(val, indent=len(unit), ensure_ascii=ensure_ascii).replace("\n", "\n" + unit)


def upsert_card(path, blocks, snap_dir=SNAP_DIR, stamp=None, dry=False):
    """Add or refresh top-level keys on a MODEL_CARD.json without touching any other byte: snapshot, md5 check, anchored
    replacement (or insertion before the final brace), parse-back equality, atomic replace."""
    path = Path(path); raw = path.read_bytes(); text = raw.decode("utf-8"); h0 = _md5(raw)
    obj = json.loads(text)
    m = re.search(r"\n( +)\"", text); unit = m.group(1) if m else "  "
    ensure_ascii = not any(ord(ch) > 127 for ch in text)
    new = text
    for key, val in blocks.items():
        if key in obj:
            span, n = _top_key_span(new, key, unit)
            if span is None: raise RuntimeError(f"{path}: anchor for {key!r} matched {n} times (need exactly 1)")
            new = new[:span[0]] + _ser(val, unit, ensure_ascii) + new[span[1]:]
        else:
            body = new.rstrip(); close = len(body) - 1
            if body[close] != "}": raise RuntimeError(f"{path}: does not end with a closing brace")
            prev = new[:close].rstrip(); ws = new[len(prev):close]
            new = prev + ",\n" + unit + json.dumps(key) + ": " + _ser(val, unit, ensure_ascii) + ws + new[close:]
    back = json.loads(new)
    if {k: v for k, v in back.items() if k not in blocks} != {k: v for k, v in obj.items() if k not in blocks}:
        raise RuntimeError(f"{path}: an unrelated key changed — aborted")
    if any(back.get(k) != json.loads(json.dumps(v)) for k, v in blocks.items()):
        raise RuntimeError(f"{path}: a written block does not read back — aborted")
    if list(back.keys())[:len(obj)] != [k for k in obj.keys()][:len(obj)] and not all(k in obj for k in blocks):
        raise RuntimeError(f"{path}: key order changed — aborted")
    if dry or new == text: return {"path": str(path), "changed": new != text, "snapshot": None}
    snap_dir.mkdir(parents=True, exist_ok=True)
    stamp = stamp or datetime.now(SGT).strftime("%Y%m%d-%H%M%S")
    cid = obj.get("id", path.parent.name)
    snap = snap_dir / f"{stamp}_D3_{cid}_MODEL_CARD.json"
    snap.write_bytes(raw)
    if _md5(path.read_bytes()) != h0: raise RuntimeError(f"{path}: changed on disk since it was read — aborted")
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".MODEL_CARD.", suffix=".tmp")
    with os.fdopen(fd, "wb") as fh: fh.write(new.encode("utf-8"))
    os.chmod(tmp, path.stat().st_mode & 0o777)
    os.replace(tmp, path)
    return {"path": str(path), "changed": True, "snapshot": str(snap), "md5_before": h0, "md5_after": _md5(new.encode("utf-8"))}


def validate(path):
    import subprocess
    r = subprocess.run([sys.executable, str(MRM / "pipeline" / "validate_card.py"), str(path)], capture_output=True, text=True)
    return r.returncode, r.stdout.strip().splitlines()


def monitoring_block(m):
    return {"psi_max": m.get("psi_max"), "status": m.get("status"), "as_of": m.get("scored_at"), "source": SOURCE}


def write_cards(doc, expl, dry=False):
    paths = card_paths(); stamp = datetime.now(SGT).strftime("%Y%m%d-%H%M%S"); res = []
    for mid, m in doc["models"].items():
        p = paths.get(mid)
        if not p or m.get("status") == "error": continue
        blocks = {"monitoring": monitoring_block(m)}
        e = expl.get(mid)
        if e and "features" in e: blocks["explain"] = e
        rc0, v0 = validate(p)
        r = upsert_card(p, blocks, stamp=stamp, dry=dry)
        rc1, v1 = validate(p)
        r.update({"id": mid, "keys": list(blocks), "validator_before": v0[-1] if v0 else "", "validator_after": v1[-1] if v1 else "",
                  "validator_same": (rc0, v0) == (rc1, v1)})
        if r.get("snapshot") and not r["validator_same"]:            # the validator must not move: put the card back
            raw = Path(r["snapshot"]).read_bytes()
            fd, tmp = tempfile.mkstemp(dir=str(Path(p).parent), prefix=".MODEL_CARD.", suffix=".tmp")
            with os.fdopen(fd, "wb") as fh: fh.write(raw)
            os.chmod(tmp, Path(p).stat().st_mode & 0o777); os.replace(tmp, p)
            r["rolled_back"] = True; r["validator_diff"] = sorted(set(v1) ^ set(v0))[:6]
        res.append(r)
        log(f"card {mid}: {'changed' if r['changed'] else 'unchanged'} {list(blocks)}; validator {r['validator_after']}"
            f"{'' if r['validator_same'] else ' (CHANGED vs before)'}")
    return res


def main(argv):
    only = None
    if "--only" in argv:
        only = set(argv[argv.index("--only") + 1].split(","))
    out = Path(argv[argv.index("--out") + 1]) if "--out" in argv else OUT
    if "--explain" in argv and "--write-cards" not in argv:
        print(json.dumps(explain_all(only), indent=1, ensure_ascii=False))
        return 0
    t0 = time.time()
    prev = _json(out) or {}
    models, b = run(only, prev)
    doc = assemble(models, b, prev, only)
    log(f"PSI pass {time.time() - t0:.1f}s")
    if "--check" in argv:
        print_table(doc)
        return 0
    write_atomic(out, doc)
    print_table(doc)
    log(f"wrote {out} ({out.stat().st_size / 1024:.1f} KB)")
    if "--write-cards" in argv:
        res = write_cards(doc, explain_all(only), dry="--dry" in argv)
        print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
