#!/usr/bin/env python3
"""M-028 walk-forward evaluation (SPEC.md; protocol details in experiments.log E003).

  python3 models/M-028/code/evaluate.py            # walk-forward + supplementary; hold-out NOT computed
  python3 models/M-028/code/evaluate.py --final    # adds the hold-out read and the verdict (run once, logged first)

Reads models/M-028/artifacts/panel.parquet (code/panel.py). Writes artifacts/results_{wf,final}.json and, with
--final, artifacts/adopted.json (what pipeline/model_country_rr.py scores) plus docs/RESULTS_M-028_v1.md.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
MODEL = HERE.parent
sys.path.insert(0, str(HERE))
import panel as PN  # noqa: E402

HORIZONS = PN.HORIZONS
MIN_N = 15
MIN_TRAIN = 96
EMBARGO = 21
HOLDOUT_START = pd.Timestamp("2024-01-31")
WF_END = pd.Timestamp("2023-12-31")
ALPHAS = (0.1, 1.0, 10.0, 100.0)
INNER_VAL = 36
COST = 0.0025
NW_LAG = {63: 2, 126: 5}
BLOCK = {63: 3, 126: 6}
N_BOOT, SEED = 2000, 28
Q_BH, MIN_GAIN, T_B1 = 0.10, 0.03, 2.0
FIXED = ("B1", "B2", "V1", "V2", "V3", "V5")
VARIANTS = ("V1", "V2", "V3", "V4", "V5")
RULES = ("B1", "B2", "V1", "V2", "V3", "V4", "V5")
ZF = ("mom12_1", "mom6_1", "carry", "real", "slope", "tot")
V4_FEATURES = ("z_mom12_1", "z_carry", "z_real", "z_slope", "z_tot")
DESC = {"B1": "12-1 momentum of the USD composite", "B2": "2Y carry rank (policy fallback)",
        "B3": "equal weight", "V1": "z mom12-1 + z carry", "V2": "V1 + z real rate + z slope",
        "V3": "V2 + z ToT momentum", "V4": "pooled ridge on V3 features", "V5": "z mom6-1 + z carry"}


# ------------------------------------------------------------------ scores
def add_scores(panel: pd.DataFrame) -> pd.DataFrame:
    p = panel.copy()
    for f in ZF:
        p[f"z_{f}"] = PN.zscore(p, f)
    p["B1"] = p["mom12_1"].where(p["in_pop"])
    p["B2"] = p["z_carry"]
    p["V1"] = p["z_mom12_1"] + p["z_carry"]
    p["V2"] = p["V1"] + p["z_real"] + p["z_slope"]
    p["V3"] = p["V2"] + p["z_tot"]
    p["V5"] = p["z_mom6_1"] + p["z_carry"]
    return p


def centred_rank(y: pd.Series, dates: pd.Series) -> pd.Series:
    g = y.groupby(dates)
    n = g.transform("count")
    return (g.rank(method="average") - 0.5) / n - 0.5


def spearman(a: np.ndarray, b: np.ndarray) -> float:
    ok = np.isfinite(a) & np.isfinite(b)
    if ok.sum() < 3:
        return np.nan
    ra = pd.Series(a[ok]).rank().values
    rb = pd.Series(b[ok]).rank().values
    if ra.std() == 0 or rb.std() == 0:
        return np.nan
    return float(np.corrcoef(ra, rb)[0, 1])


# ------------------------------------------------------------------ calendar helpers
def session_index(panel_dates, sessions: pd.DatetimeIndex) -> dict:
    pos = {d: i for i, d in enumerate(sessions)}
    return {d: pos[d] for d in panel_dates}


def eval_dates(p: pd.DataFrame, h: int) -> pd.DatetimeIndex:
    n = p[np.isfinite(p[f"y{h}"])].groupby("date").size()
    return pd.DatetimeIndex(n[n >= MIN_N].index)


def training_dates(dates: pd.DatetimeIndex, year: int, h: int, sess_pos: dict, sessions: pd.DatetimeIndex):
    """Evaluation dates whose label window ends >= EMBARGO sessions before the last US session of year-1."""
    prior = sessions[sessions < pd.Timestamp(f"{year}-01-01")]
    if len(prior) == 0:
        return pd.DatetimeIndex([])
    cut = len(prior) - 1 - EMBARGO
    keep = [d for d in dates if d < prior[-1] and sess_pos[d] + h <= cut]
    return pd.DatetimeIndex(keep)


def first_test_year(p, sess_pos, sessions) -> int:
    ed = {h: eval_dates(p, h) for h in HORIZONS}
    for y in range(int(min(d.min().year for d in ed.values())) + 1, 2024):
        if all(len(training_dates(ed[h], y, h, sess_pos, sessions)) >= MIN_TRAIN for h in HORIZONS):
            return y
    raise RuntimeError("no year with enough training dates")


# ------------------------------------------------------------------ V4 ridge
def ridge_fit(X: np.ndarray, u: np.ndarray, alpha: float) -> np.ndarray:
    k = X.shape[1]
    return np.linalg.solve(X.T @ X + alpha * np.eye(k), X.T @ u)


def mean_ic(p: pd.DataFrame, dates, score: np.ndarray, h: int) -> float:
    """Mean per-date Spearman IC of a full-length score array over the given dates."""
    sub = p.assign(_s=score).loc[p["date"].isin(dates)]
    ics = [spearman(g["_s"].values, g[f"y{h}"].values) for _, g in sub.groupby("date")]
    return float(np.nanmean(ics)) if ics else np.nan


def walk_forward_v4(p: pd.DataFrame, h: int, test_years, sess_pos, sessions):
    """Expanding-window ridge, refit each January; returns (scores on test dates, per-year fit log)."""
    ed = eval_dates(p, h)
    ycol = f"y{h}"
    rows = p[np.isfinite(p[ycol]) & p["in_pop"]].copy()
    rows["u"] = centred_rank(rows[ycol], rows["date"])
    out = pd.Series(np.nan, index=p.index)
    log = []
    for yr in test_years:
        tr = training_dates(ed, yr, h, sess_pos, sessions)
        test = ed[(ed.year == yr)] if yr < 2024 else p.loc[p["date"].dt.year == yr, "date"].unique()
        test = pd.DatetimeIndex(test)
        if len(tr) == 0 or len(test) == 0:
            continue
        # alpha on the last INNER_VAL training dates, inner train purged + embargoed before them
        val = tr[-INNER_VAL:]
        v0 = sess_pos[val[0]]
        itr = pd.DatetimeIndex([d for d in tr if sess_pos[d] + h <= v0 - EMBARGO])
        best = None
        for a in ALPHAS:
            R = rows[rows["date"].isin(itr)]
            b = ridge_fit(R[list(V4_FEATURES)].values, R["u"].values, a)
            ic = mean_ic(p, val, np.where(p["date"].isin(val) & p["in_pop"], p[list(V4_FEATURES)].fillna(0).values @ b, np.nan), h)
            if best is None or ic >= best[1] - 1e-12:
                best = (a, ic)
        R = rows[rows["date"].isin(tr)]
        beta = ridge_fit(R[list(V4_FEATURES)].values, R["u"].values, best[0])
        m = p["date"].isin(test) & p["in_pop"]
        out[m] = p.loc[m, list(V4_FEATURES)].fillna(0).values @ beta
        log.append({"year": int(yr), "n_train_dates": int(len(tr)), "train_last": str(tr[-1].date()),
                    "alpha": best[0], "inner_val_ic": round(best[1], 4),
                    "beta": dict(zip(V4_FEATURES, np.round(beta, 5).tolist()))})
    return out, log


# ------------------------------------------------------------------ per-date metrics
def per_date(p: pd.DataFrame, score: str, h: int, dates) -> pd.DataFrame:
    ycol = f"y{h}"
    sub = p[p["date"].isin(dates) & np.isfinite(p[ycol]) & np.isfinite(p[score])]
    recs, prev_top, prev_bot = [], None, None
    for d, g in sub.groupby("date", sort=True):
        g = g.sort_values([score, "market"], ascending=[False, True])
        n = len(g)
        k = n // 3
        top, bot = list(g["market"].iloc[:k]), list(g["market"].iloc[-k:])
        yt, yb = g[ycol].iloc[:k].mean(), g[ycol].iloc[-k:].mean()
        recs.append({"date": d, "n": n, "ic": spearman(g[score].values, g[ycol].values),
                     "spread": yt - yb, "excess_ew": yt - g[ycol].mean(),
                     "to_top": turnover(prev_top, top), "to_bot": turnover(prev_bot, bot)})
        prev_top, prev_bot = top, bot
    df = pd.DataFrame(recs).set_index("date") if recs else pd.DataFrame(
        columns=["n", "ic", "spread", "excess_ew", "to_top", "to_bot"])
    for c in ("to_top", "to_bot"):
        if len(df) > 1:
            df.loc[df.index[0], c] = df[c].iloc[1:].mean()
    df["net_spread"] = df["spread"] - COST * (h / 21.0) * (df["to_top"] + df["to_bot"])
    return df


def turnover(prev, cur) -> float:
    if prev is None:
        return np.nan
    w0 = {m: 1.0 / len(prev) for m in prev}
    w1 = {m: 1.0 / len(cur) for m in cur}
    return 0.5 * sum(abs(w1.get(m, 0.0) - w0.get(m, 0.0)) for m in set(w0) | set(w1))


# ------------------------------------------------------------------ inference
def nw_se(x, lag: int) -> float:
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n < 3:
        return np.nan
    e = x - x.mean()
    s = e @ e / n
    for l in range(1, min(lag, n - 1) + 1):
        s += 2.0 * (1.0 - l / (lag + 1.0)) * (e[l:] @ e[:-l]) / n
    return math.sqrt(max(s, 0.0) / n)


def mbb_se(x, block: int, n_boot: int = N_BOOT, seed: int = SEED) -> float:
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n < 2 * block:
        return np.nan
    rng = np.random.default_rng(seed)
    nb = int(math.ceil(n / block))
    starts = rng.integers(0, n - block + 1, size=(n_boot, nb))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(n_boot, -1)[:, :n]
    return float(x[idx].mean(axis=1).std(ddof=1))


def stat(x, h: int) -> dict:
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if len(x) == 0:
        return {"mean": None, "se": None, "se_nw": None, "se_bb": None, "t": None, "n": 0}
    a, b = nw_se(x, NW_LAG[h]), mbb_se(x, BLOCK[h])
    se = np.nanmax([a, b]) if np.isfinite([a, b]).any() else np.nan
    m = float(x.mean())
    return {"mean": round(m, 5), "se": None if not np.isfinite(se) else round(float(se), 5),
            "se_nw": None if not np.isfinite(a) else round(a, 5), "se_bb": None if not np.isfinite(b) else round(b, 5),
            "t": None if not np.isfinite(se) or se == 0 else round(m / se, 3), "n": int(len(x))}


def norm_sf(z: float) -> float:
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def bh(pvals: dict, q: float = Q_BH) -> dict:
    keys = [k for k, v in pvals.items() if v is not None and np.isfinite(v)]
    m = len(keys)
    order = sorted(keys, key=lambda k: pvals[k])
    adj, prev = {}, 1.0
    for rank in range(m, 0, -1):
        k = order[rank - 1]
        prev = min(prev, pvals[k] * m / rank)
        adj[k] = prev
    return {k: {"p": pvals[k], "q": round(adj[k], 5) if k in adj else None,
                "reject": bool(k in adj and adj[k] <= q)} for k in pvals}


def summarize(df: pd.DataFrame, h: int) -> dict:
    if df.empty:
        return {"n_dates": 0}
    yrs = df.groupby(df.index.year)
    return {"n_dates": int(len(df)), "first": str(df.index[0].date()), "last": str(df.index[-1].date()),
            "mean_n_markets": round(float(df["n"].mean()), 1),
            "ic": stat(df["ic"], h), "spread": stat(df["spread"], h), "net_spread": stat(df["net_spread"], h),
            "excess_ew": stat(df["excess_ew"], h),
            "turnover_top": round(float(df["to_top"].mean()), 4), "turnover_bot": round(float(df["to_bot"].mean()), 4),
            "hit_rate": round(float((df["spread"] > 0).mean()), 4),
            "hit_rate_by_year": {int(y): round(float((g["spread"] > 0).mean()), 3) for y, g in yrs},
            "ic_by_year": {int(y): round(float(g["ic"].mean()), 4) for y, g in yrs}}


def compare(dfv: pd.DataFrame, dfb: pd.DataFrame, h: int) -> dict:
    j = dfv[["ic"]].join(dfb[["ic"]], rsuffix="_b", how="inner").dropna()
    d = (j["ic"] - j["ic_b"]).values
    s = stat(d, h)
    p = norm_sf(s["t"]) if s["t"] is not None else None
    return {**s, "p_one_sided": None if p is None else round(p, 5)}


# ------------------------------------------------------------------ supplementary reads
def univariate(p: pd.DataFrame, h: int, dates) -> dict:
    out = {}
    for f in ZF:
        ics = []
        for d, g in p[p["date"].isin(dates)].groupby("date"):
            ics.append(spearman(g[f].values, g[f"y{h}"].values))
        out[f] = stat(ics, h)
    return out


def feature_corr(p: pd.DataFrame, dates) -> dict:
    cols = list(ZF)
    mats = []
    for d, g in p[p["date"].isin(dates) & p["in_pop"]].groupby("date"):
        r = g[cols].rank().corr().values
        mats.append(r)
    m = np.nanmean(np.stack(mats), axis=0)
    return {a: {b: round(float(m[i, j]), 3) for j, b in enumerate(cols)} for i, a in enumerate(cols)}


def terciles(p: pd.DataFrame, score: str, h: int, dates) -> dict:
    sub = p[p["date"].isin(dates) & np.isfinite(p[f"y{h}"]) & np.isfinite(p[score])].copy()
    sub["q"] = sub.groupby("date")[score].rank(pct=True, method="first")
    sub["t3"] = np.select([sub["q"] <= 1 / 3, sub["q"] <= 2 / 3], ["bottom", "middle"], "top")
    return {k: round(float(v), 5) for k, v in sub.groupby("t3")[f"y{h}"].mean().items()}


# ------------------------------------------------------------------ main run
def run(panel: pd.DataFrame, sessions: pd.DatetimeIndex, final: bool = False) -> dict:
    p = add_scores(panel)
    sess_pos = session_index(p["date"].unique(), sessions)
    fty = first_test_year(p, sess_pos, sessions)
    wf_years = list(range(fty, WF_END.year + 1))
    ho_years = [2024, 2025, 2026] if final else []
    res = {"first_test_year": fty, "min_n": MIN_N, "holdout_computed": bool(final), "horizons": {}}
    for h in HORIZONS:
        ed = eval_dates(p, h)
        wf = ed[(ed >= pd.Timestamp(f"{fty}-01-01")) & (ed <= WF_END)]
        ho = ed[ed >= HOLDOUT_START] if final else pd.DatetimeIndex([])
        sup = ed[ed <= WF_END]
        v4, v4log = walk_forward_v4(p, h, wf_years + ho_years, sess_pos, sessions)
        p["V4"] = v4
        R = {"eval_dates": {"first": str(ed[0].date()), "n": int(len(ed))},
             "wf_window": [str(wf[0].date()), str(wf[-1].date()), int(len(wf))], "v4_fits": v4log,
             "walk_forward": {}, "holdout": {}, "vs_B1_wf": {}, "vs_B1_holdout": {}, "supplementary_2004_2023": {},
             "univariate_wf": univariate(p, h, wf), "univariate_2004_2013": univariate(p, h, sup[sup.year <= 2013]),
             "terciles_wf": {}, "terciles_holdout": {}}
        per = {}
        for r in RULES:
            per[r] = per_date(p, r, h, wf)
            R["walk_forward"][r] = summarize(per[r], h)
            R["terciles_wf"][r] = terciles(p, r, h, wf)
            if r in FIXED:
                R["supplementary_2004_2023"][r] = summarize(per_date(p, r, h, sup), h)
        for v in VARIANTS:
            R["vs_B1_wf"][v] = compare(per[v], per["B1"], h)
        if final:
            perh = {}
            for r in RULES:
                perh[r] = per_date(p, r, h, ho)
                R["holdout"][r] = summarize(perh[r], h)
                R["terciles_holdout"][r] = terciles(p, r, h, ho)
            for v in VARIANTS:
                R["vs_B1_holdout"][v] = compare(perh[v], perh["B1"], h)
        R["feature_corr_wf"] = feature_corr(p, wf)
        res["horizons"][str(h)] = R
        res.setdefault("_per_date", {})[str(h)] = {r: per[r] for r in RULES}
    pv = {f"{v}@{h}": res["horizons"][str(h)]["vs_B1_wf"][v]["p_one_sided"] for h in HORIZONS for v in VARIANTS}
    res["bh"] = bh(pv)
    if final:
        res["verdict"] = verdict(res)
    return res


def verdict(res: dict) -> dict:
    adopted = []
    for h in HORIZONS:
        H = res["horizons"][str(h)]
        for v in VARIANTS:
            gain = H["vs_B1_wf"][v]["mean"]
            q = res["bh"][f"{v}@{h}"]["q"]
            ho_net = (H["holdout"].get(v) or {}).get("net_spread", {}).get("mean")
            if gain is not None and gain >= MIN_GAIN and q is not None and q <= Q_BH and ho_net is not None and ho_net > 0:
                adopted.append({"rule": v, "horizon": h, "gain_vs_B1": gain, "q": q, "holdout_net_spread": ho_net,
                                "wf_t": H["walk_forward"][v]["ic"]["t"]})
    b1 = []
    for h in HORIZONS:
        H = res["horizons"][str(h)]
        t = H["walk_forward"]["B1"]["ic"]["t"]
        hic = H["holdout"]["B1"]["ic"]["mean"]
        hnet = H["holdout"]["B1"]["net_spread"]["mean"]
        ok = t is not None and t >= T_B1 and hic is not None and hic > 0 and hnet is not None and hnet > 0
        b1.append({"horizon": h, "wf_t": t, "holdout_ic": hic, "holdout_net_spread": hnet, "displayable": bool(ok)})
    if adopted:
        best = max(adopted, key=lambda a: a["wf_t"] or -9)
        return {"rating": "FIT WITH CONDITIONS", "headline": f"{best['rule']} beats 12-1 momentum at h={best['horizon']}",
                "rule": best["rule"], "horizon": best["horizon"], "adopted": adopted, "b1": b1, "display": True}
    ok = [b for b in b1 if b["displayable"]]
    if ok:
        best = max(ok, key=lambda b: b["wf_t"])
        return {"rating": "FIT WITH CONDITIONS", "headline": "nothing beats 12-1 momentum of the composites; "
                f"B1 itself is displayable at h={best['horizon']}", "rule": "B1", "horizon": best["horizon"],
                "adopted": [], "b1": b1, "display": True}
    return {"rating": "NOT FIT", "headline": "nothing beats 12-1 momentum of the composites, and 12-1 momentum itself "
            "does not clear the display bar", "rule": "B1", "horizon": None, "adopted": [], "b1": b1, "display": False}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--panel", default=str(MODEL / "artifacts" / "panel.parquet"))
    ap.add_argument("--final", action="store_true", help="compute the hold-out and the verdict")
    a = ap.parse_args(argv)
    panel = pd.read_parquet(a.panel)
    S = PN.series_map(PN.load_long({PN.SPX}))
    sessions = PN.us_sessions(S)
    res = run(panel, sessions, final=a.final)
    per = res.pop("_per_date")
    tag = "final" if a.final else "wf"
    meta = json.loads(Path(a.panel).with_suffix(".meta.json").read_text()) if Path(a.panel).with_suffix(".meta.json").exists() else {}
    res["stamp"] = {"run_utc": pd.Timestamp.now("UTC").isoformat()[:19], "panel_meta_data": meta.get("data"),
                    "panel_code_sha256_16": meta.get("code_sha256_16"),
                    "evaluate_sha256_16": PN.file_sha(Path(__file__)), "seed": SEED,
                    "python": sys.version.split()[0], "numpy": np.__version__, "pandas": pd.__version__}
    out = MODEL / "artifacts" / f"results_{tag}.json"
    out.write_text(json.dumps(res, indent=1, default=str))
    rows = []
    for h, d in per.items():
        for r, df in d.items():
            rows.append(df.assign(rule=r, h=int(h)).reset_index())
    pd.concat(rows).to_csv(MODEL / "artifacts" / f"per_date_{tag}.csv", index=False)
    print(f"wrote {out}")
    for h in HORIZONS:
        H = res["horizons"][str(h)]
        print(f"h={h} WF {H['wf_window']}")
        for r in RULES:
            s = H["walk_forward"][r]
            line = (f"  {r}: IC {s['ic']['mean']:+.3f} (se {s['ic']['se']:.3f}, t {s['ic']['t']:+.2f})  "
                    f"spread {s['spread']['mean']:+.4f} net {s['net_spread']['mean']:+.4f}  TO {s['turnover_top']:.2f}  "
                    f"hit {s['hit_rate']:.2f}")
            if r in VARIANTS:
                c = H["vs_B1_wf"][r]
                line += f"  vsB1 {c['mean']:+.3f} p {c['p_one_sided']:.3f} q {res['bh'][f'{r}@{h}']['q']:.3f}"
            if a.final:
                ho = H["holdout"][r]
                line += f"  | HO IC {ho['ic']['mean']:+.3f} net {ho['net_spread']['mean']:+.4f} (n {ho['n_dates']})"
            print(line)
    if a.final:
        print("VERDICT:", json.dumps(res["verdict"], default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
