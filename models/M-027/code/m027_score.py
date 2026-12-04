"""M-027 --score: today's US names -> web/data/us_ranker.json (< 60 s, nothing fetched).

Fundamentals = the panel's latest point-in-time formation (SEC as first reported, filed <= that date), RE-PRICED to
the latest cockpit session: every per-market-cap ratio scales by close_then / close_now (both closes from
data/ohlcv.parquet, so split adjustment is consistent), EV moves by the change in market cap, and 12-1 momentum and
252-session volatility are recomputed from the same bars. The reverse-DCF hurdle is the live engine's latest
snapshot (data/valuation_history.parquet; same `reverse_dcf` the harness ran), else EBIT/EV (flag `fb`).
Scored universe = the SPEC §3 filter re-applied at today's price. Rank only; no level claim.
"""
import json
import os
import tempfile
import time

import numpy as np
import pandas as pd
import pyarrow.dataset as ds

import m027_common as C

PANEL_COLS = ["symbol", "date", "sector", "industry", "route", "is_bank", "mcap", "close", "ltd", "std", "cash",
              "tbm", "nep7", "div_y", "ey", "ebitda_n5", "gp_ttm", "ebit_ttm", "roa", "gpa", "accr", "sh_chg"]
SURFACES = [
    {"where": "Markets ▦ Fundamentals face", "file": "web/app.js", "line": 11684,
     "how": "rotFundCols(): a 'M-027 %' column beside C('f_score') at web/app.js:11738; rows joined the way "
            "mergeFundamentals does (web/app.js:10927-10951)"},
    {"where": "Markets ◆ Capital face", "file": "web/app.js", "line": 11432,
     "how": "rotValCols(): a 'M-027 %' column beside C('hurdle') at web/app.js:11474"},
    {"where": "Model Hub Outputs (#mrm/M-027/outputs)", "file": "web/app.js", "line": 21258,
     "how": "mrmOutputsHtml(); a ranked list needs models/M-027/export_outputs.py, which "
            "pipeline/export_model_outputs.py:41 would auto-run nightly (deliberately not created); the card "
            "itself is auto-discovered by model-risk-platform/pipeline/models_registry.json include[]"},
]


def _bars(symbols, since):
    d = ds.dataset(str(C.F_OHLCV))
    t = d.to_table(columns=["symbol", "date", "close", "volume"],
                   filter=(ds.field("date") >= since) & ds.field("symbol").isin(list(symbols)))
    b = t.to_pandas()
    b["date"] = pd.to_datetime(b.date).astype("datetime64[ns]")
    return b.sort_values(["symbol", "date"])


def _bar_features(b, panel_date):
    out = {}
    for s, g in b.groupby("symbol", sort=False):
        c = g.close.values.astype(float)
        v = g.volume.values.astype(float)
        dts = g.date.values
        if len(c) < 30 or not np.isfinite(c[-1]) or c[-1] <= 0:
            continue
        i0 = np.searchsorted(dts, np.datetime64(panel_date), side="right") - 1
        lr = np.diff(np.log(c[-253:])) if len(c) >= 201 else np.array([])
        out[s] = dict(last_date=pd.Timestamp(dts[-1]), close_now=c[-1],
                      close_then=c[i0] if i0 >= 0 and (panel_date - pd.Timestamp(dts[i0])).days <= 7 else np.nan,
                      vol_252=float(np.std(lr, ddof=1) * np.sqrt(252)) if len(lr) >= 200 else np.nan,
                      mom_12_1=float(c[-22] / c[-253] - 1) if len(c) >= 253 and c[-253] > 0 else np.nan,
                      dv63=float(np.nanmean((c * v)[-63:])))
    return pd.DataFrame.from_dict(out, orient="index")


def _live_hurdle(symbols):
    try:
        d = ds.dataset(str(C.F_VALHIST))
        last = d.to_table(columns=["date"]).to_pandas().date.max()
        t = d.to_table(columns=["symbol", "hurdle"], filter=ds.field("date") == last).to_pandas()
        t = t[t.symbol.isin(set(symbols))].drop_duplicates("symbol").set_index("symbol").hurdle
        return t, pd.Timestamp(last)
    except Exception:
        return pd.Series(dtype=float), None


def _results():
    try:
        return json.loads((C.ART / "results.json").read_text())
    except Exception:
        return None


def build_rows(panel_last, bars_feat, hurdle, champion="V_EQ", fit_w=None):
    """Pure function (tested): snapshot + bar features + hurdle -> scored frame."""
    u = panel_last.join(bars_feat, on="symbol", how="inner")
    u = u[np.isfinite(u.close_then) & (u.close_then > 0)].copy()
    k = u.close_now / u.close_then
    u["mcap_now"] = u.mcap * k
    for c in ("tbm", "nep7", "div_y", "ey"):
        u[c] = u[c] / k
    ev_then = u.mcap + u.ltd.fillna(0) + u["std"].fillna(0) - u.cash.fillna(0)
    ev = (ev_then + u.mcap * (k - 1)).where(lambda x: x > 0)
    u["y2"] = np.where(u.sector == "Utilities", u.ebitda_n5 / ev, np.where(u.sector == "Consumer Staples",
                                                                        u.gp_ttm / ev, np.nan))
    u["ebit_ev"] = u.ebit_ttm / ev
    u["hurdle"] = u.symbol.map(hurdle) if len(hurdle) else np.nan
    u = u[(u.mcap_now >= C.MCAP_MIN) & (u.close_now >= C.PRICE_MIN) & (u.dv63 >= C.DV_MIN)].copy()
    u["date"] = u.last_date.max()
    for key, (col, sign) in C.SUB.items():
        by = ("date", "sector") if key in ("mom", "ep") else ("date", "sector", "route")
        u[f"r_{key}"] = C.within_rank(u, col, by=by, sign=sign)
    # components (identical rules to m027_panel.add_components)
    import m027_panel
    u = m027_panel.add_components(u)
    if champion == "V_FIT" and fit_w:
        sc = pd.Series(np.nan, index=u.index)
        for rt, w in fit_w.items():
            m = u.route.eq(rt)
            X = (u.loc[m, ["VAL", "QUAL", "LVOL"]] - 0.5).fillna(0.0)
            sc[m] = X.values @ np.array([w["VAL"], w["QUAL"], w["LVOL"]])
        u["score"] = C.within_rank(u.assign(_s=sc), "_s", by=("date", "sector", "route"))
    else:
        u["score"] = u.s_V_EQ
    u = u[u.score.notna()].copy()
    u["rank_pct"] = 100 * C.within_rank(u, "score", by=("date", "sector"))
    u["decile"] = np.clip(np.ceil(u.rank_pct / 10.0), 1, 10).astype(int)
    u["mom_pct"] = 100 * u.r_mom
    return u


def contributions(row):
    """Top-5 sub-components by |weight x (rank - 0.5)| under V_EQ's equal weights (SPEC §4-§5)."""
    rt = row["route"]
    groups = {"VAL": {"bank": ["tbm", "nep7"], "yield": ["divy", "y2"],
                      "dcf": ["hurdle"] if np.isfinite(row.get("r_hurdle", np.nan)) else ["ebit_ev"]}[rt],
              "QUAL": C.QUAL_SUBS[rt], "LVOL": ["vol"]}
    avail = {g: [s for s in subs if np.isfinite(row.get(f"r_{s}", np.nan))] for g, subs in groups.items()}
    ncomp = sum(1 for v in avail.values() if v)
    out = []
    for g, subs in avail.items():
        for s in subs:
            r = float(row[f"r_{s}"])
            out.append((abs((r - 0.5) / (ncomp * len(subs))), s, r))
    out.sort(reverse=True)
    return [[s, round(100 * r)] for _, s, r in out[:5]]


def main(out=None, check=False):
    t0 = time.time()
    R = _results()
    dec = (R or {}).get("decision") or {}
    try:
        verdict = json.loads((C.ART / "verdict.json").read_text())
    except Exception:
        verdict = {}
    champion = dec.get("champion") or C.PRIMARY
    fit_w = None
    if champion == "V_FIT":
        fw = ((R or {}).get("horizons", {}).get("12m", {}).get("fit_weights") or {})
        fit_w = fw.get(sorted(fw)[-1]) if fw else None
    d = ds.dataset(str(C.ART / "panel.parquet"))
    pdate = d.to_table(columns=["date"]).to_pandas().date.max()
    panel_last = d.to_table(columns=PANEL_COLS, filter=ds.field("date") == pdate).to_pandas()
    pdate = pd.Timestamp(pdate)
    bars = _bars(panel_last.symbol.unique(), pdate - pd.Timedelta(days=420))
    bf = _bar_features(bars, pdate)
    hurdle, h_asof = _live_hurdle(panel_last.symbol.unique())
    u = build_rows(panel_last.drop(columns=["close"]), bf, hurdle, champion, fit_w)
    as_of = u.last_date.max()
    stale_px = u.last_date < as_of - pd.Timedelta(days=7)
    rows = []
    for _, r in u.sort_values(["sector", "rank_pct"], ascending=[True, False]).iterrows():
        flags = []
        if r.route == "dcf" and not np.isfinite(r.get("r_hurdle", np.nan)):
            flags.append("fb")
        if r.last_date < as_of - pd.Timedelta(days=7):
            flags.append("stale_px")
        rows.append({"symbol": r.symbol, "sector": r.sector, "route": r.route,
                     "rank_pct": round(float(r.rank_pct), 1), "decile": int(r.decile),
                     "score": round(float(r.score), 4), "mom_pct": (round(float(r.mom_pct), 1)
                                                                   if np.isfinite(r.mom_pct) else None),
                     "components": contributions(r), "as_of": r.last_date.strftime("%Y-%m-%d"),
                     "flags": flags})
    fund_age = int((as_of - pdate).days)
    headline = verdict.get("headline")
    doc = {
        "schema": 1, "model": "M-027", "name": "US 12-month sector-routed ranker",
        "status": verdict.get("rating") or dec.get("rating", "UNVALIDATED"), "headline": headline,
        "score_variant": champion, "claim": "rank only - within-sector percentile for a 12-month hold; no level, "
                                             "probability or expected-return claim",
        "as_of": as_of.strftime("%Y-%m-%d"), "fundamentals_as_of": pdate.strftime("%Y-%m-%d"),
        "fundamentals_age_days": fund_age, "fundamentals_stale": fund_age > 45,
        "hurdle_as_of": h_asof.strftime("%Y-%m-%d") if h_asof is not None else None,
        "built_at": pd.Timestamp.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "n": len(rows), "n_snapshot": int(len(panel_last)), "n_stale_px": int(stale_px.sum()),
        "routes": {"bank": "P/TBV + normalised (7y median) P/E", "yield": "dividend yield + EBITDA-5y/EV "
                   "(utilities) or GP/EV (staples)", "dcf": "reverse-DCF hurdle (live engine), else EBIT/EV"},
        "components_dict": C.LABELS,
        "fields": {"rank_pct": "within-sector percentile of score, 100 = most attractive",
                   "score": "V_EQ: mean of VAL, QUAL, LVOL within-cell ranks (0-1)",
                   "components": "top 5 sub-ranks by contribution, [key, within-cell percentile]",
                   "mom_pct": "12-1 momentum within-sector percentile (the baseline to beat)",
                   "flags": "fb = no live hurdle, EBIT/EV used; stale_px = last bar > 7 days old"},
        "excluded_inputs": {"short_interest": "not measurable historically (no FINRA history on disk); not scored"},
        "surfaces": SURFACES,
        "validation": {"frozen": {k: dec.get(k) for k in ("signal", "beats", "placebo_passes")},
                       "calibrated": {k: (verdict.get("calibrated") or {}).get(k) for k in
                                      ("signal", "beats", "placebo_passes", "sector_edges")},
                       "note": "frozen sector edges are withdrawn: the persistent placebo passes 6 sector cells "
                               "under the frozen inference (SPEC amendment A1)",
                       "docs": "models/M-027/docs/VAL_M-027_v1.md"},
        "rows": rows,
    }
    doc["runtime_s"] = round(time.time() - t0, 2)
    problems = check_doc(doc)
    if check:
        print(json.dumps({k: v for k, v in doc.items() if k != "rows"}, indent=1, default=str)[:3000])
        print(f"rows {len(rows)}; problems: {problems or 'none'}; {doc['runtime_s']} s")
        return 1 if problems else 0
    path = out or str(C.F_OUT_JSON)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".us_ranker.", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(C.jsonable(doc), fh, separators=(",", ":"))
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)
    if out is None:
        append_forward(u, doc)
    print(f"wrote {path}: {len(rows)} rows, as_of {doc['as_of']}, fundamentals {doc['fundamentals_as_of']}, "
          f"status {doc['status']}, {doc['runtime_s']} s; problems: {problems or 'none'}")
    return 1 if problems else 0


def append_forward(u, doc):
    """Forward record (monitoring): one row per (as_of, symbol) issue -> models/M-027/forward/issued.parquet.
    Matured 12 months later against the same within-sector target; dedupes on (as_of, symbol)."""
    fdir = C.MODEL_DIR / "forward"
    fdir.mkdir(parents=True, exist_ok=True)
    f = fdir / "issued.parquet"
    new = pd.DataFrame({"as_of": pd.Timestamp(doc["as_of"]), "symbol": u.symbol.values, "sector": u.sector.values,
                        "route": u.route.values, "score": u.score.values, "rank_pct": u.rank_pct.values,
                        "mom_pct": u.mom_pct.values, "close": u.close_now.values,
                        "fundamentals_as_of": pd.Timestamp(doc["fundamentals_as_of"]), "status": doc["status"]})
    if f.exists():
        old = pd.read_parquet(f)
        keep = old[~old.as_of.isin(new.as_of.unique())]
        if len(keep):
            new = pd.concat([keep, new], ignore_index=True)
    tmp = f.with_suffix(".tmp.parquet")
    new.to_parquet(tmp, index=False)
    os.replace(tmp, f)


def check_doc(doc):
    p = []
    if not doc["rows"]:
        p.append("no rows")
    for r in doc["rows"][:5000]:
        if not (0 <= r["rank_pct"] <= 100):
            p.append(f"rank_pct out of range {r['symbol']}")
            break
        if len(r["components"]) > 5:
            p.append(f"too many components {r['symbol']}")
            break
    syms = [r["symbol"] for r in doc["rows"]]
    if len(syms) != len(set(syms)):
        p.append("duplicate symbols")
    return p
