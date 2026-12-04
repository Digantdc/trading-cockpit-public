"""M-026 validator checks (G5), run AFTER the registered evaluation and reported OUTSIDE its BH family:

  C1 shared-denominator control for the decision-economics proxy: log(model/implied) vs log(y/implied) is correlated
     by construction whenever the implied proxy is noisy, so the same IC is computed for no-skill forecasts
     (a constant, B3, B2); only the model's IC IN EXCESS of those controls is evidence.
  C2 paired tests inside the IV era: is the IV stack adding anything over its own stage-A input? (S1 vs A3, S3 vs A3)
  C3 IV timing sanity: IV30 on T-1 must be pre-release for after-close reporters (no drop on T-1 vs T-2).
  C4 weekend artefact of the brief's formula: B1 scales with sqrt(calendar days), so Monday reactions get sqrt(3);
     a fairer level benchmark B1t = k' x IV30 x sqrt(1/365) x sqrt(2/pi) (fold-fitted k', trading-day dte) is raced.
  C5 lead-time decay + train/serve skew: features rebuilt through the SCORING path (upcoming rows) at leads of 1, 5
     and 10 sessions before the reaction, for 2025-07..2026-10 IV-era events, scored by fits trained before
     2025-06-24; lead 1 must reproduce the panel's own features.
  C6 crush challenger stability: KG vs K1 by quarter.

    python3 m026_checks.py      -> artifacts/checks.json  (~1-2 min)
"""
from __future__ import annotations

import json
import time

import numpy as np
import pandas as pd

from m026_common import (ART, EMBARGO_DAYS, IVH, SEED, block_bootstrap_rel, cluster_mean_test, halfnormal_q,
                         atomic_write_json, implied_move_brief, jsonable, pinball3, spearman)
from m026_models import IV_NUM, MOVE_NUM, GBMQuant, ScaledImplied, StackIV
from m026_validate import TUNING, compare, load_panel, read_folds

IV_START = pd.Timestamp("2025-01-01")


def _merged():
    df = load_panel()
    p1 = read_folds("p1").drop(columns=["cutoff"])
    p2 = read_folds("p2")
    d = df.merge(p1, on="rid", how="inner").merge(p2.drop(columns=["cutoff"]), on="rid", how="left")
    d["cutoff"] = read_folds("p1").set_index("rid").loc[d.rid, "cutoff"].to_numpy()
    return df, d


def c1_shared_denominator(d):
    ivw = (d.reaction_date >= IV_START).to_numpy()
    out = {}
    y = d.y_move.to_numpy(float)
    for den in ("B1x", "B1k"):
        b = d[f"{den}_pt"].to_numpy(float)
        res = {}
        const = np.nanmedian(y[ivw])
        fc = {"S1": d.S1_q50, "A3": d.A3_q50, "S3": d.S3_q50, "B3 (no name info)": d.B3_q50,
              "B2 (name median)": d.B2_q50, "constant (pooled median)": pd.Series(np.full(len(d), const))}
        ok_all = ivw & np.isfinite(b) & (b > 0) & (y > 0)
        for k, s in fc.items():
            ok_all &= np.isfinite(s.to_numpy(float))
        for k, s in fc.items():
            x = np.log(s.to_numpy(float)[ok_all] / b[ok_all])
            yy = np.log(y[ok_all] / b[ok_all])
            edge = (b - y)[ok_all]
            cut = np.quantile(x, [1 / 3, 2 / 3]) if np.ptp(x) > 0 else None
            if cut is not None:
                t = np.digitize(x, cut)
                spread = float(edge[t == 0].mean() - edge[t == 2].mean())
            else:
                spread = float("nan")
            res[k] = {"ic": spearman(x, yy), "spread_low_minus_high": spread}
        res["_n"] = int(ok_all.sum())
        # the honest number: IC of log(model / B3) on log(y / implied)? no - the increment over the best control
        res["_increment_S1_over_best_control"] = res["S1"]["ic"] - max(res["B3 (no name info)"]["ic"],
                                                                     res["B2 (name median)"]["ic"],
                                                                     res["constant (pooled median)"]["ic"]
                                                                     if np.isfinite(res["constant (pooled median)"]["ic"])
                                                                     else -1)
        out[den] = res
    return out


def c2_paired(d):
    ivw = (d.reaction_date >= IV_START).to_numpy()
    out = []
    for m, b in (("S1", "A3"), ("S3", "A3"), ("A3", "A1"), ("S1", "S3")):
        for met in ("MAE", "pinball"):
            out.append(compare(d, "y_move", m, b, met, ivw, "iv_era_2025+"))
    head = (d.reaction_date >= pd.Timestamp("2024-01-01")).to_numpy()
    for met in ("MAE", "pinball"):
        out.append(compare(d, "y_move", "A3", "A1", met, head, "headline_2024+"))
    return out


def c3_iv_timing(df):
    iv = pd.read_parquet(IVH)
    iv = iv[np.isfinite(iv.iv) & (iv.iv > 0)]
    by = {s: (g.date.to_numpy().astype("datetime64[D]"), g.iv.to_numpy(float)) for s, g in iv.groupby("symbol")}
    rows = df[df.iv_era]
    out = {}
    for sess, g in rows.groupby("session"):
        r1, r2 = [], []
        for e in g.itertuples(index=False):
            ivd, ivv = by.get(e.symbol, (None, None))
            if ivd is None:
                continue
            j = np.searchsorted(ivd, np.datetime64(pd.Timestamp(e.tm1).date(), "D"))
            if 1 <= j < len(ivd) and ivd[j] == np.datetime64(pd.Timestamp(e.tm1).date(), "D"):
                r1.append(ivv[j] / ivv[j - 1])
        out[sess] = {"n": len(r1), "median_iv_T1_over_T2": float(np.median(r1)) if r1 else None,
                     "median_crush_R_over_T1": float(np.median(g.y_crush.dropna())) if len(g) else None}
    return out


def c4_weekend(df, d):
    ivw = (d.reaction_date >= IV_START).to_numpy()
    out = {"by_dte": {}}
    y = d.y_move.to_numpy(float)
    for lab, msk in (("dte=1", d.dte.to_numpy() <= 1.5), ("dte>=3", d.dte.to_numpy() >= 2.5)):
        ok = ivw & msk & np.isfinite(d.B1k_pt.to_numpy(float)) & np.isfinite(d.S1_q50.to_numpy(float))
        out["by_dte"][lab] = {"n": int(ok.sum()), "mean_y": float(y[ok].mean()),
                              "mean_B1k": float(d.B1k_pt.to_numpy(float)[ok].mean()),
                              "MAE_B1k": float(np.mean(np.abs(y[ok] - d.B1k_pt.to_numpy(float)[ok]))),
                              "MAE_S1": float(np.mean(np.abs(y[ok] - d.S1_q50.to_numpy(float)[ok]))),
                              "MAE_A3": float(np.mean(np.abs(y[ok] - d.A3_q50.to_numpy(float)[ok])))}
    # B1t: trading-day benchmark, k' fitted per fold on the fold's IV-era training rows (as B1k)
    df = df.copy()
    df["B1t"] = implied_move_brief(df.iv.to_numpy(float), np.ones(len(df)))
    cut = sorted(d.cutoff.unique())
    cs = [pd.Timestamp(c) for c in cut]
    q = {k: np.full(len(d), np.nan) for k in ("q25", "q50", "q75")}
    pos = {r: i for i, r in enumerate(d.rid.to_numpy())}
    for i, c in enumerate(cs):
        nxt = cs[i + 1] if i + 1 < len(cs) else pd.Timestamp("2027-01-01")
        tr = df[(df.reaction_date < c - pd.Timedelta(days=EMBARGO_DAYS)) & df.iv_era & np.isfinite(df.B1t)]
        te = df[(df.reaction_date >= c) & (df.reaction_date < nxt)]
        if len(tr) < 200 or te.empty:
            continue
        p = ScaledImplied("B1t").fit(tr).predict(te)
        idx = [pos[r] for r in te.rid if r in pos]
        sel = te.rid.isin(pos).to_numpy()
        for k in q:
            q[k][idx] = p[k].to_numpy(float)[sel]
    d = d.copy()
    for k in q:
        d[f"B1t_{k}"] = q[k]
    d["B1t_pt"] = d["B1t_q50"]
    out["races_vs_B1t"] = [compare(d, "y_move", m, "B1t", met, ivw, "iv_era_2025+ (post-hoc B1t)")
                           for m in ("S1", "A3", "S3") for met in ("MAE", "pinball")]
    out["races_vs_B1t"].append(compare(d, "y_move", "B1k", "B1t", "MAE", ivw, "iv_era_2025+ (post-hoc B1t)"))
    return out


def c5_lead_time(df, cfg):
    """Features rebuilt through the upcoming (scoring) path at leads 1/5/10 sessions; fits trained before 2025-06-24."""
    from m026_panel import (ledger_events, load_bars, load_iv, load_ledger, load_sessions, load_static,
                            upcoming_frame)
    from m026_score import Cal
    p1 = read_folds("p1")[["rid", "A3_q50"]].rename(columns={"A3_q50": "a_q50"})
    c = pd.Timestamp("2025-07-01")
    train = df[df.reaction_date < c - pd.Timedelta(days=EMBARGO_DAYS)]
    test = df[(df.reaction_date >= c) & df.iv_era].copy()
    a3 = GBMQuant(MOVE_NUM, cfg).fit(train)
    t2 = train.merge(p1, on="rid", how="inner")
    s1tr = t2[t2.iv_era & np.isfinite(t2.B1x) & np.isfinite(t2.B1) & np.isfinite(t2.a_q50)]
    s1 = StackIV().fit(s1tr)
    b1k = ScaledImplied("B1").fit(s1tr)
    sess, spy_rv = load_sessions()
    cal = Cal(sess)
    L = load_ledger()
    bars = load_bars(sorted(test.symbol.unique()))
    ivs = load_iv()
    sector, mcap = load_static()
    out = {"n_test_events": int(len(test)), "fit_train_rows": int(len(train)), "s1_train_rows": int(len(s1tr))}
    skew = None
    for lead in (1, 5, 10):
        tg = test[["symbol", "event_date", "reaction_date", "session", "report_date", "fiscal_period", "rid"]].copy()
        rpos = np.searchsorted(sess, tg.reaction_date.to_numpy().astype("datetime64[D]"))
        tg["as_of"] = pd.to_datetime(sess[np.maximum(rpos - lead, 0)])
        frames = []
        for a, g in tg.groupby("as_of"):
            f = upcoming_frame(g, a, ledger=L, bars=bars, ivs=ivs, sess=sess, spy_rv=spy_rv, sector=sector, mcap=mcap)
            if len(f):
                f = f.merge(g[["symbol", "event_date", "rid"]], on=["symbol", "event_date"], how="left")
                frames.append(f)
        F = pd.concat(frames, ignore_index=True)
        F = F.merge(test[["rid", "y_move"]], on="rid", how="inner")
        R = F.reaction_date.to_numpy().astype("datetime64[D]")
        F["B1"] = implied_move_brief(F.iv.to_numpy(float), [float((r - cal.before(r)) / np.timedelta64(1, "D"))
                                                            for r in R])
        A = a3.predict(F)
        F["a_q50"] = A.q50.to_numpy(float)
        S = s1.predict(F)
        K = b1k.predict(F)
        y = F.y_move.to_numpy(float)
        ok = np.isfinite(S.q50.to_numpy(float)) & np.isfinite(K.q50.to_numpy(float))
        wk = F.reaction_date.dt.isocalendar()
        week = (wk["year"].astype(int) * 100 + wk["week"].astype(int)).to_numpy()
        rec = {"n": int(ok.sum())}
        for nm, P in (("A3", A), ("S1", S), ("B1k", K)):
            rec[f"MAE_{nm}"] = float(np.mean(np.abs(y[ok] - P.q50.to_numpy(float)[ok])))
            rec[f"pinball3_{nm}"] = float(np.mean(pinball3(y[ok], P.q25.to_numpy(float)[ok], P.q50.to_numpy(float)[ok],
                                                           P.q75.to_numpy(float)[ok])))
        dS = np.abs(y[ok] - S.q50.to_numpy(float)[ok]) - np.abs(y[ok] - K.q50.to_numpy(float)[ok])
        rec["S1_vs_B1k_MAE"] = cluster_mean_test(dS, week[ok])
        rec["S1_vs_B1k_rel"] = 1 - np.abs(y[ok] - S.q50.to_numpy(float)[ok]).sum() / \
            np.abs(y[ok] - K.q50.to_numpy(float)[ok]).sum()
        out[f"lead_{lead}"] = rec
        if lead == 1:
            P0 = test.set_index("rid")
            cols = ["prev_med8", "prev_disp8", "n_prev", "base_vol", "pre21", "days_since_last", "log_mcap_pit",
                    "log_adv63", "mkt_rv21", "iv", "iv_pctile", "iv_hv", "iv_runup", "iv_pre", "B1x"]
            G = F.set_index("rid")
            common = G.index.intersection(P0.index)
            skew = {}
            for k in cols:
                a_, b_ = G.loc[common, k].to_numpy(float), P0.loc[common, k].to_numpy(float)
                both = np.isfinite(a_) & np.isfinite(b_)
                skew[k] = {"n": int(both.sum()), "max_abs_diff": float(np.max(np.abs(a_[both] - b_[both])))
                           if both.any() else None,
                           "nan_mismatch": int((np.isfinite(a_) != np.isfinite(b_)).sum())}
    out["train_serve_skew_lead1"] = skew
    return out


def c6_crush_stability(d):
    ivw = (d.reaction_date >= IV_START) & np.isfinite(d.y_crush) & np.isfinite(d.KG_pt) & np.isfinite(d.K1_pt)
    g = d[ivw]
    out = {}
    for c, x in g.groupby("cutoff"):
        y = x.y_crush.to_numpy(float)
        out[c] = {"n": int(len(x)), "MAE_KG": float(np.mean(np.abs(y - x.KG_pt))),
                  "MAE_K1": float(np.mean(np.abs(y - x.K1_pt))), "MAE_KO": float(np.mean(np.abs(y - x.KO_pt)))}
    return out


def main():
    t0 = time.time()
    cfg = json.loads(TUNING.read_text())["chosen"]
    df, d = _merged()
    res = {"C1_shared_denominator": c1_shared_denominator(d), "C2_paired": c2_paired(d), "C3_iv_timing": c3_iv_timing(df),
           "C4_weekend": c4_weekend(df, d), "C6_crush_by_fold": c6_crush_stability(d)}
    res["C5_lead_time"] = c5_lead_time(df, cfg)
    res["runtime_s"] = round(time.time() - t0, 1)
    atomic_write_json(ART / "checks.json", jsonable(res), indent=1)
    print(json.dumps(jsonable(res), indent=1)[:6000])


if __name__ == "__main__":
    main()
