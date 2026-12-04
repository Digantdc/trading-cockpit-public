"""M-026 walk-forward validation (SPEC.md): tune once on 2020 -> pass 1 (stage-A move models, every quarterly fold)
-> champion chosen on 2021-2023 -> pass 2 (IV-era stacking + crush models) -> evaluation, BH, decision -> final fit.

Detached and resumable: every fold writes artifacts/folds/p1_<cutoff>.parquet / p2_<cutoff>.parquet and is skipped
on rerun; tuning lands in artifacts/tuning.json; the evaluation in artifacts/results.json; the scoring fit in
artifacts/fit_final.joblib. Progress: artifacts/validate.log.

    python3 pipeline/model_earnings_move.py validate            # foreground
    nohup python3 pipeline/model_earnings_move.py validate > models/M-026/artifacts/validate.out 2>&1 &
"""
from __future__ import annotations

import datetime as dt
import json
import time

import numpy as np
import pandas as pd

from m026_common import (ART, EMBARGO_DAYS, FIT_FINAL, FOLDS, PANEL, PANEL_META, QS, RESULTS, SEED,
                         atomic_write_json, atomic_write_parquet, block_bootstrap_rel, bh_adjust, cluster_mean_test,
                         code_md5, coverage, jsonable, md5_file, pinball3, spearman, week_key)
from m026_models import (CRUSH_GBM, CRUSH_NUM, GBM_GRID, IV_NUM, MOVE_NUM, CrushOLS, GBMPoint, GBMQuant, OLSMove,
                         RatioBand, ScaledImplied, SectorSizeRate, StackIV, halfnormal_frame)

TUNE_TRAIN_END = pd.Timestamp("2019-12-25")
TUNE_VAL = (pd.Timestamp("2020-01-01"), pd.Timestamp("2021-01-01"))
FIRST_CUTOFF, LAST_CUTOFF = pd.Timestamp("2021-01-01"), pd.Timestamp("2026-10-01")
IV_FIRST_CUTOFF = pd.Timestamp("2025-01-01")
SELECTION = (pd.Timestamp("2021-01-01"), pd.Timestamp("2024-01-01"))
HEADLINE_START = pd.Timestamp("2024-01-01")
IV_START = pd.Timestamp("2025-01-01")
LOG = ART / "validate.log"
TUNING = ART / "tuning.json"
MIN_IV_TRAIN = 200

STAGE_A = ["A1", "A2", "A3"]


def log(msg):
    line = f"{dt.datetime.now().strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    with open(LOG, "a") as fh:
        fh.write(line + "\n")


def cutoffs():
    return list(pd.date_range(FIRST_CUTOFF, LAST_CUTOFF, freq="QS"))


def load_panel(path=PANEL):
    df = pd.read_parquet(path)
    df = df[df.in_pop].sort_values(["reaction_date", "symbol"]).reset_index(drop=True)
    df["rid"] = np.arange(len(df))
    df["week"] = week_key(df["reaction_date"].to_numpy())
    df["iv_era"] = np.isfinite(df["iv"]) & np.isfinite(df["iv_R"])
    return df


def split(df, c, nxt):
    train = df[df.reaction_date < c - pd.Timedelta(days=EMBARGO_DAYS)]
    test = df[(df.reaction_date >= c) & (df.reaction_date < nxt)]
    return train, test


def _put(out, name, frame, point=None):
    out[f"{name}_q25"] = frame["q25"].to_numpy(float)
    out[f"{name}_q50"] = frame["q50"].to_numpy(float)
    out[f"{name}_q75"] = frame["q75"].to_numpy(float)
    out[f"{name}_pt"] = (frame["q50"] if point is None else point).to_numpy(float)


# ------------------------------------------------------------------ tuning (once, before the first test fold)
def tune(df):
    if TUNING.exists():
        t = json.loads(TUNING.read_text())
        log(f"tuning: reuse {t['chosen']}")
        return t["chosen"]
    train = df[df.reaction_date < TUNE_TRAIN_END]
    val = df[(df.reaction_date >= TUNE_VAL[0]) & (df.reaction_date < TUNE_VAL[1])]
    y = val["y_move"].to_numpy(float)
    trials = []
    for i, cfg in enumerate(GBM_GRID):
        t0 = time.time()
        p = GBMQuant(MOVE_NUM, cfg).fit(train).predict(val)
        loss = float(np.mean(pinball3(y, p.q25, p.q50, p.q75)))
        trials.append({"i": i, "cfg": cfg, "val_pinball3": loss, "secs": round(time.time() - t0, 1)})
        log(f"tune {i} {cfg} pinball3={loss:.4f}")
    best = min(trials, key=lambda r: r["val_pinball3"])
    atomic_write_json(TUNING, {"train_end": str(TUNE_TRAIN_END.date()), "val": [str(TUNE_VAL[0].date()),
                      str(TUNE_VAL[1].date())], "n_train": int(len(train)), "n_val": int(len(val)),
                      "trials": trials, "n_trials": len(trials), "chosen": best["cfg"]}, indent=1)
    return best["cfg"]


# ------------------------------------------------------------------ pass 1: stage-A move models + S3 + B3, all folds
def pass1(df, cfg):
    cs = cutoffs()
    for k, c in enumerate(cs):
        nxt = cs[k + 1] if k + 1 < len(cs) else pd.Timestamp("2027-01-01")
        f = FOLDS / f"p1_{c.date()}.parquet"
        if f.exists():
            continue
        t0 = time.time()
        train, test = split(df, c, nxt)
        if test.empty:
            continue
        out = pd.DataFrame({"rid": test.rid.to_numpy(), "cutoff": str(c.date())})
        _put(out, "A1", OLSMove().fit(train).predict(test))
        _put(out, "A2", GBMPoint(MOVE_NUM, cfg).fit(train).predict(test))
        a3 = GBMQuant(MOVE_NUM, cfg).fit(train)
        _put(out, "A3", a3.predict(test))
        _put(out, "S3", GBMQuant(MOVE_NUM + IV_NUM, cfg).fit(train).predict(test))
        _put(out, "B3", SectorSizeRate().fit(train).predict(test))
        b2 = pd.DataFrame({"q25": test.b2_q25, "q50": test.b2_q50, "q75": test.b2_q75})
        _put(out, "B2", b2)
        for nm in ("B1", "B1x"):
            hf = halfnormal_frame(test, nm)
            _put(out, nm, hf, point=hf["point"])
        ivtr = train[train.iv_era & np.isfinite(train.B1)]
        if len(ivtr) >= MIN_IV_TRAIN:
            _put(out, "B1k", ScaledImplied("B1").fit(ivtr).predict(test))
        # in-sample loss of A3 on a fixed training subsample (overfitting gap)
        sub = train.sample(min(len(train), 15000), random_state=SEED)
        ps = a3.predict(sub) if k in (0, len(cs) // 2, len(cs) - 2) else None
        if ps is not None:
            out.attrs["train_pinball3_A3"] = float(np.mean(pinball3(sub.y_move, ps.q25, ps.q50, ps.q75)))
        atomic_write_parquet(out, f)
        if ps is not None:
            atomic_write_json(FOLDS / f"p1_{c.date()}_train.json",
                              {"cutoff": str(c.date()), "n_train": int(len(train)),
                               "train_pinball3_A3": out.attrs["train_pinball3_A3"]})
        log(f"pass1 {c.date()} train={len(train)} test={len(test)} ivtrain={len(ivtr)} {time.time() - t0:.0f}s")


def read_folds(prefix):
    fs = sorted(FOLDS.glob(f"{prefix}_*.parquet"))
    return pd.concat([pd.read_parquet(f) for f in fs], ignore_index=True) if fs else pd.DataFrame()


def choose_champion(df, p1):
    """Lowest mean pinball3 over the SELECTION window (2021Q1-2023Q4), common rows. A2 is point-only: ineligible."""
    m = p1.merge(df[["rid", "y_move", "reaction_date"]], on="rid")
    w = m[(m.reaction_date >= SELECTION[0]) & (m.reaction_date < SELECTION[1])]
    ok = np.ones(len(w), bool)
    for a in ("A1", "A3"):
        ok &= np.isfinite(w[f"{a}_q25"]) & np.isfinite(w[f"{a}_q75"])
    w = w[ok]
    loss = {a: float(np.mean(pinball3(w.y_move, w[f"{a}_q25"], w[f"{a}_q50"], w[f"{a}_q75"]))) for a in ("A1", "A3")}
    champ = min(loss, key=loss.get)
    return champ, {"window": [str(SELECTION[0].date()), str(SELECTION[1].date())], "n": int(len(w)),
                   "pinball3": loss, "champion": champ}


# ------------------------------------------------------------------ pass 2: IV-era models (stacking and crush)
def pass2(df, p1, champ, cfg):
    a = p1[["rid", f"{champ}_q50"]].rename(columns={f"{champ}_q50": "a_q50"})
    d = df.merge(a, on="rid", how="left")                 # OOS stage-A q50 for every row from 2021 on
    cs = [c for c in cutoffs() if c >= IV_FIRST_CUTOFF]
    allc = cutoffs()
    for c in cs:
        k = allc.index(c)
        nxt = allc[k + 1] if k + 1 < len(allc) else pd.Timestamp("2027-01-01")
        f = FOLDS / f"p2_{c.date()}.parquet"
        if f.exists():
            continue
        t0 = time.time()
        train, test = split(d, c, nxt)
        ivtr = train[train.iv_era & np.isfinite(train.a_q50)]
        out = pd.DataFrame({"rid": test.rid.to_numpy(), "cutoff": str(c.date())})
        s1tr = ivtr[np.isfinite(ivtr.B1x) & np.isfinite(ivtr.B1)]
        _put(out, "S1", StackIV().fit(s1tr).predict(test))
        _put(out, "B1xk", ScaledImplied("B1x").fit(s1tr).predict(test))          # post-freeze sensitivity
        crtr = ivtr[np.isfinite(ivtr.y_crush) & np.isfinite(ivtr.iv_pre) & np.isfinite(ivtr.B1x)]
        _put(out, "KO", CrushOLS().fit(crtr).predict(test))
        _put(out, "KG", GBMQuant(CRUSH_NUM, CRUSH_GBM, target="crush", cat=["sector", "session"])
             .fit(ivtr[np.isfinite(ivtr.y_crush)]).predict(test))
        for kname in ("K0", "K1", "K2"):
            rb = RatioBand(kname).fit(ivtr[np.isfinite(ivtr.y_crush)] if kname != "K2" else crtr)
            _put(out, kname, rb.predict(test))
        atomic_write_parquet(out, f)
        log(f"pass2 {c.date()} ivtrain={len(ivtr)} s1train={len(s1tr)} crushtrain={len(crtr)} test={len(test)} "
            f"{time.time() - t0:.0f}s")


# ------------------------------------------------------------------ evaluation
def _loss(y, d, name, metric):
    if metric == "MAE":
        return np.abs(y - d[f"{name}_pt"].to_numpy(float))
    return pinball3(y, d[f"{name}_q25"].to_numpy(float), d[f"{name}_q50"].to_numpy(float),
                    d[f"{name}_q75"].to_numpy(float))


def compare(d, ycol, m, b, metric, mask, label):
    y = d[ycol].to_numpy(float)
    lm, lb = _loss(y, d, m, metric), _loss(y, d, b, metric)
    ok = mask & np.isfinite(lm) & np.isfinite(lb) & np.isfinite(y)
    t = cluster_mean_test(lm[ok] - lb[ok], d["week"].to_numpy()[ok])
    ci = block_bootstrap_rel(lm[ok], lb[ok], d["week"].to_numpy()[ok], n_draws=2000)
    rel = 1 - lm[ok].sum() / lb[ok].sum() if ok.any() else float("nan")
    return {"window": label, "target": ycol, "model": m, "baseline": b, "metric": metric, "n": int(ok.sum()),
            "G_weeks": t["G"], "loss_model": float(lm[ok].mean()) if ok.any() else None,
            "loss_base": float(lb[ok].mean()) if ok.any() else None, "rel_improvement": float(rel),
            "rel_ci95": ci, "mean_diff": t["mean"], "se": t["se"], "t": t["t"], "p": t["p"]}


def band_table(d, ycol, names, mask, by=None):
    out = {}
    y = d[ycol].to_numpy(float)
    for nm in names:
        if f"{nm}_q25" not in d:
            continue
        lo, mid, hi = (d[f"{nm}_{q}"].to_numpy(float) for q in ("q25", "q50", "q75"))
        ok = mask & np.isfinite(lo) & np.isfinite(hi) & np.isfinite(y)
        if not ok.any():
            continue
        rec = {"n": int(ok.sum()), "cover_q25_q75": coverage(y[ok], lo[ok], hi[ok]),
               "share_above_q50": float(np.mean(y[ok] > mid[ok])),
               "mean_y_over_mean_q50": float(y[ok].mean() / mid[ok].mean())}
        if by is not None:
            g = by[ok]
            rec["by"] = {str(k): {"n": int((g == k).sum()),
                                  "cover": coverage(y[ok][g == k], lo[ok][g == k], hi[ok][g == k]),
                                  "above_q50": float(np.mean(y[ok][g == k] > mid[ok][g == k]))}
                         for k in pd.unique(g) if (g == k).sum() >= 30}
        out[nm] = rec
    return out


def ratio_skill(d, m, mask, n_boot=500):
    """Decision-economics proxy: does log(model/B1x) rank log(y/B1x)? And the mean (B1x - y) by model/implied tercile."""
    x = np.log(d[f"{m}_pt"].to_numpy(float) / d["B1x"].to_numpy(float))
    yy = np.log(d["y_move"].to_numpy(float) / d["B1x"].to_numpy(float))
    edge = (d["B1x"] - d["y_move"]).to_numpy(float)
    ok = mask & np.isfinite(x) & np.isfinite(yy) & np.isfinite(edge) & (d["y_move"].to_numpy(float) > 0)
    x, yy, edge, wk = x[ok], yy[ok], edge[ok], d["week"].to_numpy()[ok]
    if len(x) < 50:
        return {"n": int(len(x))}
    ic = spearman(x, yy)
    cut = np.quantile(x, [1 / 3, 2 / 3])
    terc = np.digitize(x, cut)
    means = [float(edge[terc == t].mean()) for t in range(3)]
    rng = np.random.default_rng(SEED)
    weeks = np.unique(wk)
    idx = {w: np.nonzero(wk == w)[0] for w in weeks}
    ics, spreads = [], []
    for _ in range(n_boot):
        pick = np.concatenate([idx[w] for w in rng.choice(weeks, len(weeks), replace=True)])
        ics.append(spearman(x[pick], yy[pick]))
        tp = terc[pick]
        ep = edge[pick]
        if (tp == 0).any() and (tp == 2).any():
            spreads.append(ep[tp == 0].mean() - ep[tp == 2].mean())
    return {"n": int(len(x)), "G_weeks": int(len(weeks)), "spearman_ic": ic,
            "ic_ci95": [float(np.nanpercentile(ics, 2.5)), float(np.nanpercentile(ics, 97.5))],
            "mean_B1x_minus_y_by_tercile_low_mid_high": means,
            "spread_low_minus_high": means[0] - means[2],
            "spread_ci95": [float(np.percentile(spreads, 2.5)), float(np.percentile(spreads, 97.5))]}


def evaluate(df, p1, p2, champ, sel):
    d = df.merge(p1, on="rid", how="inner")
    if not p2.empty:
        d = d.merge(p2.drop(columns=["cutoff"]), on="rid", how="left")
    R = d["reaction_date"]
    head = (R >= HEADLINE_START).to_numpy()
    ivw = (R >= IV_START).to_numpy()
    selw = ((R >= SELECTION[0]) & (R < SELECTION[1])).to_numpy()
    tests = []
    # registered family (BH): headline move-only vs B2/B3; IV-era vs B1/B1k/B1x; crush vs K0/K1/K2
    for m in ("A1", "A2", "A3", "S3"):
        for b in ("B2", "B3"):
            for met in ("MAE", "pinball"):
                if m == "A2" and met == "pinball":
                    continue
                tests.append(compare(d, "y_move", m, b, met, head, "headline_2024+"))
    for m in ("A1", "A2", "A3", "S1", "S3"):
        for b in ("B1", "B1k", "B1x"):
            for met in ("MAE", "pinball"):
                if m == "A2" and met == "pinball":
                    continue
                tests.append(compare(d, "y_move", m, b, met, ivw, "iv_era_2025+"))
    for m in ("KO", "KG"):
        for b in ("K0", "K1", "K2"):
            for met in ("MAE", "pinball"):
                tests.append(compare(d, "y_crush", m, b, met, ivw, "iv_era_2025+"))
    padj = bh_adjust([t["p"] for t in tests])
    for t, pa in zip(tests, padj):
        t["p_bh"] = float(pa)
        t["beats"] = bool(np.isfinite(pa) and pa < 0.05 and t["mean_diff"] < 0)
    # unregistered sensitivities (not in the BH family; reported only)
    extra = []
    for m in ("S1", champ):
        for met in ("MAE", "pinball"):
            extra.append(compare(d, "y_move", m, "B1xk", met, ivw, "iv_era_2025+ (post-freeze B1xk)"))
    for b in ("B2", "B3"):
        for met in ("MAE", "pinball"):
            extra.append(compare(d, "y_move", champ, b, met, selw, "selection_2021-2023"))
    # IV baselines among themselves, IV era (which IV benchmark is strongest?)
    ivbase = {}
    yv = d["y_move"].to_numpy(float)
    common = ivw & np.all([np.isfinite(d[f"{b}_pt"]) for b in ("B1", "B1k", "B1x", "B2", "B3", "S1", champ)], axis=0)
    for b in ("B1", "B1k", "B1x", "B1xk", "B2", "B3", "S1", "S3", champ, "A2"):
        if f"{b}_pt" not in d:
            continue
        lm = np.abs(yv - d[f"{b}_pt"].to_numpy(float))
        rec = {"MAE": float(np.nanmean(lm[common]))}
        if np.isfinite(d[f"{b}_q25"].to_numpy(float)[common]).all():
            rec["pinball3"] = float(np.mean(_loss(yv, d, b, "pinball")[common]))
            rec["cover_q25_q75"] = coverage(yv[common], d[f"{b}_q25"].to_numpy(float)[common],
                                            d[f"{b}_q75"].to_numpy(float)[common])
        ivbase[b] = rec
    ivbase["_n_common"] = int(common.sum())
    # per-year (headline + selection) for the champion vs B2/B3 on rows where all three exist
    per_year = {}
    allok = np.all([np.isfinite(d[f"{b}_pt"]) for b in (champ, "B2", "B3")], axis=0)
    for yr, g in d[allok].groupby(d[allok].reaction_date.dt.year):
        yy = g["y_move"].to_numpy(float)
        per_year[int(yr)] = {"n": int(len(g)), **{f"MAE_{b}": float(np.mean(np.abs(yy - g[f"{b}_pt"]))) for b in
                                                  (champ, "B2", "B3", "A1", "A2", "A3")},
                             **{f"pinball3_{b}": float(np.mean(_loss(yy, g, b, "pinball")))
                                for b in (champ, "B2", "B3")},
                             "cover_champion": coverage(yy, g[f"{champ}_q25"], g[f"{champ}_q75"])}
    # bands and calibration
    yrs = d["reaction_date"].dt.year.to_numpy()
    bands = {"headline_by_year": band_table(d, "y_move", [champ, "A1", "A3", "S3", "B2", "B3"], head, by=yrs),
             "iv_era": band_table(d, "y_move", ["S1", champ, "B1", "B1k", "B1x", "B1xk"], ivw, by=yrs),
             "crush_iv_era": band_table(d, "y_crush", ["KO", "KG", "K0", "K1", "K2"], ivw)}
    q = d[f"{champ}_q50"].to_numpy(float)
    okq = head & np.isfinite(q)
    if okq.any():
        quint = np.full(len(d), -1)
        quint[okq] = np.digitize(q[okq], np.quantile(q[okq], [0.2, 0.4, 0.6, 0.8]))
        bands["headline_champion_by_pred_quintile"] = band_table(d, "y_move", [champ], okq, by=quint)[champ]["by"]
        bands["headline_champion_by_sector"] = band_table(d, "y_move", [champ], okq,
                                                           by=d["sector"].to_numpy())[champ]["by"]
        bands["headline_champion_by_session"] = band_table(d, "y_move", [champ], okq,
                                                            by=d["session"].to_numpy())[champ]["by"]
    # segments: champion vs B2 / B3 MAE in the headline window
    seg = {}
    for col in ("size", "session", "sector"):
        seg[col] = {}
        for k, g in d[head & allok].groupby(col):
            if len(g) < 100:
                continue
            yy = g["y_move"].to_numpy(float)
            mc = np.mean(np.abs(yy - g[f"{champ}_pt"]))
            seg[col][str(k)] = {"n": int(len(g)), "MAE_champion": float(mc),
                                "rel_vs_B2": float(1 - mc / np.mean(np.abs(yy - g["B2_pt"]))),
                                "rel_vs_B3": float(1 - mc / np.mean(np.abs(yy - g["B3_pt"])))}
    skill = {m: ratio_skill(d, m, ivw) for m in ("S1", champ)}
    # decision (SPEC)
    T = {(t["window"], t["model"], t["baseline"], t["metric"]): t for t in tests}

    def ok_(w, m, b, met, min_rel=0.0):
        t = T.get((w, m, b, met))
        return bool(t and t["beats"] and t["rel_improvement"] >= min_rel)
    s1_beats_iv = all(ok_("iv_era_2025+", "S1", b, met, 0.02) for b in ("B1", "B1k", "B1x")
                      for met in ("MAE", "pinball"))
    champ_beats_naive = all(ok_("headline_2024+", champ, b, "MAE") for b in ("B2", "B3"))
    move_status = "FORECAST" if (s1_beats_iv and champ_beats_naive) else "DESCRIPTIVE"
    move_ship = "S1" if move_status == "FORECAST" else (champ if champ_beats_naive else "B3")
    ko_beats = all(ok_("iv_era_2025+", "KO", b, "MAE", 0.02) for b in ("K0", "K1", "K2"))
    kmae = {b: ivbase_crush_mae(d, b, ivw) for b in ("K0", "K1", "K2", "KO", "KG")}
    crush_status = "FORECAST" if ko_beats else "DESCRIPTIVE"
    crush_ship = "KO" if ko_beats else min(("K0", "K1", "K2"), key=lambda b: kmae[b]["MAE"])
    hb = bands["headline_by_year"].get(move_ship) or bands["iv_era"].get(move_ship) or {}
    cov_ok = bool(hb and 0.45 <= hb["cover_q25_q75"] <= 0.55 and
                  all(0.45 <= v["cover"] <= 0.55 for v in hb.get("by", {}).values()))
    decision = {"move_status": move_status, "move_shipped": move_ship, "s1_beats_all_iv_benchmarks": s1_beats_iv,
                "champion_beats_B2_and_B3": champ_beats_naive, "crush_status": crush_status,
                "crush_shipped": crush_ship, "ko_beats_all_crush_baselines": ko_beats,
                "band_calibrated": cov_ok, "band_cover_headline": hb.get("cover_q25_q75")}
    return {"tests": tests, "extra": extra, "iv_benchmarks_common_sample": ivbase, "per_year": per_year,
            "bands": bands, "segments": seg, "ratio_skill": skill, "crush_mae": kmae, "decision": decision,
            "selection": sel}


def ivbase_crush_mae(d, b, mask):
    y = d["y_crush"].to_numpy(float)
    p = d[f"{b}_pt"].to_numpy(float) if f"{b}_pt" in d else np.full(len(d), np.nan)
    ok = mask & np.isfinite(y) & np.isfinite(p)
    return {"n": int(ok.sum()), "MAE": float(np.mean(np.abs(y[ok] - p[ok]))) if ok.any() else float("nan"),
            "median_pred": float(np.median(p[ok])) if ok.any() else float("nan"),
            "median_actual": float(np.median(y[ok])) if ok.any() else float("nan")}


# ------------------------------------------------------------------ overfitting / controls
def controls(df, cfg, champ):
    """Train-vs-test gap at three folds, and a label-shuffle control at the 2024-01-01 cutoff."""
    out = {"train_vs_test": []}
    p1 = read_folds("p1")
    for f in sorted(FOLDS.glob("p1_*_train.json")):
        r = json.loads(f.read_text())
        m = p1[p1.cutoff == r["cutoff"]].merge(df[["rid", "y_move"]], on="rid")
        r["test_pinball3_A3"] = float(np.mean(pinball3(m.y_move, m.A3_q25, m.A3_q50, m.A3_q75)))
        out["train_vs_test"].append(r)
    c = pd.Timestamp("2024-01-01")
    train, test = split(df, c, pd.Timestamp("2024-04-01"))
    sh = train.copy()
    sh["y_move"] = np.random.default_rng(SEED).permutation(sh["y_move"].to_numpy())
    p = GBMQuant(MOVE_NUM, cfg).fit(sh).predict(test)
    b3 = SectorSizeRate().fit(train).predict(test)
    real = p1[p1.cutoff == "2024-01-01"].merge(test[["rid", "y_move"]], on="rid")
    out["shuffle_control_2024Q1"] = {
        "n": int(len(test)), "pinball3_shuffled_A3": float(np.mean(pinball3(test.y_move, p.q25, p.q50, p.q75))),
        "pinball3_B3": float(np.mean(pinball3(test.y_move, b3.q25, b3.q50, b3.q75))),
        "pinball3_real_A3": float(np.mean(pinball3(real.y_move, real.A3_q25, real.A3_q50, real.A3_q75)))}
    return out


# ------------------------------------------------------------------ importance + final fit
def importance(model, frame, n_repeats=5):
    """Permutation importance of a GBMQuant's q50 model (pinball 0.5 on the log target) on `frame`."""
    from sklearn.inspection import permutation_importance
    from m026_models import _gbm_matrix
    from m026_common import to_log
    X, _ = _gbm_matrix(frame, model.num, model.cat)
    z = to_log(frame["y_move"].to_numpy(float))
    r = permutation_importance(model.models[0.5], X, z, n_repeats=n_repeats, random_state=SEED,
                               scoring="neg_mean_absolute_error")
    names = model.feature_names()
    return sorted(({"feature": n, "mean": float(m), "sd": float(s)} for n, m, s in
                   zip(names, r.importances_mean, r.importances_std)), key=lambda x: -x["mean"])


def final_fit(df, cfg, champ, decision, p1):
    import joblib
    import sklearn
    a = p1[["rid", f"{champ}_q50"]].rename(columns={f"{champ}_q50": "a_q50"})
    d = df.merge(a, on="rid", how="left")
    iv = d[d.iv_era & np.isfinite(d.a_q50)]
    s1tr = iv[np.isfinite(iv.B1x) & np.isfinite(iv.B1)]
    crtr = iv[np.isfinite(iv.y_crush) & np.isfinite(iv.iv_pre) & np.isfinite(iv.B1x)]
    fit = {"A1": OLSMove().fit(d), "A3": GBMQuant(MOVE_NUM, cfg).fit(d), "B3": SectorSizeRate().fit(d),
           "S1": StackIV().fit(s1tr), "B1k": ScaledImplied("B1").fit(iv[np.isfinite(iv.B1)]),
           "B1xk": ScaledImplied("B1x").fit(s1tr), "KO": CrushOLS().fit(crtr),
           "KG": GBMQuant(CRUSH_NUM, CRUSH_GBM, target="crush", cat=["sector", "session"])
           .fit(iv[np.isfinite(iv.y_crush)]),
           "K0": RatioBand("K0").fit(iv[np.isfinite(iv.y_crush)]),
           "K1": RatioBand("K1").fit(iv[np.isfinite(iv.y_crush)]), "K2": RatioBand("K2").fit(crtr)}
    meta = json.loads(PANEL_META.read_text())
    stamp = {"fitted_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "champion": champ,
             "decision": decision, "cfg": cfg, "n_rows": int(len(d)), "n_iv_rows": int(len(iv)),
             "train_through": str(d.reaction_date.max().date()), "panel_snapshot": meta["snapshot"],
             "code_md5": code_md5(), "sklearn": sklearn.__version__, "seed": SEED}
    joblib.dump({"fit": fit, "stamp": stamp}, FIT_FINAL)
    # importance: OOS (fit trained before 2025-10-01, measured on the next 12 months) and on the saved fit
    c = pd.Timestamp("2025-10-01")
    tr = d[d.reaction_date < c - pd.Timedelta(days=EMBARGO_DAYS)]
    te = d[d.reaction_date >= c]
    oos = GBMQuant(MOVE_NUM, cfg).fit(tr)
    imp = {"oos_fit_before_2025-10-01_on_next_12m": importance(oos, te),
           "saved_fit_on_last_12m_in_sample": importance(fit["A3"], te),
           "ols_A1_standardised_coef": _std_coef(fit["A1"], d)}
    return stamp, imp


def _std_coef(ols, d):
    X = ols.design(d, fit=False)
    sd = X.std(axis=0)
    return sorted(({"term": n, "coef": float(b), "coef_x_sd": float(b * s)} for n, b, s in
                   zip(ols.cols, ols.beta, sd) if n != "const"), key=lambda r: -abs(r["coef_x_sd"]))


# ------------------------------------------------------------------ main
def run():
    t0 = time.time()
    ART.mkdir(parents=True, exist_ok=True)
    FOLDS.mkdir(parents=True, exist_ok=True)
    df = load_panel()
    log(f"panel rows={len(df)} iv_era={int(df.iv_era.sum())} span {df.reaction_date.min().date()}.."
        f"{df.reaction_date.max().date()}")
    cfg = tune(df)
    pass1(df, cfg)
    p1 = read_folds("p1")
    champ, sel = choose_champion(df, p1)
    log(f"champion={champ} selection={sel['pinball3']}")
    pass2(df, p1, champ, cfg)
    p2 = read_folds("p2")
    res = evaluate(df, p1.drop(columns=["cutoff"]), p2, champ, sel)
    res["controls"] = controls(df, cfg, champ)
    stamp, imp = final_fit(df, cfg, champ, res["decision"], p1)
    res["importance"] = imp
    res["final_fit"] = stamp
    res["tuning"] = json.loads(TUNING.read_text())
    res["meta"] = {"spec_md5_frozen": (ART / "SPEC.md5").read_text().strip(),
                   "spec_md5_now": md5_file(ART.parent / "SPEC.md"), "panel": json.loads(PANEL_META.read_text()),
                   "runtime_s": round(time.time() - t0, 1), "n_tests_bh_family": len(res["tests"])}
    atomic_write_json(RESULTS, jsonable(res), indent=1)
    log(f"done in {time.time() - t0:.0f}s decision={res['decision']}")
    return res


if __name__ == "__main__":
    run()
