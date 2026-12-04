"""M-027 walk-forward validation (G3/G4) — frozen design in SPEC.md v1.0.

Writes artifacts/folds/*.parquet (fitted-variant OOS scores, one file per variant x horizon x test year: the
checkpoint), artifacts/results.json and artifacts/results_tables.md. Run detached:
  nohup python3 pipeline/model_us_ranker.py validate > models/M-027/artifacts/validate.log 2>&1 &
"""
import hashlib
import json
import time

import numpy as np
import pandas as pd

import m027_common as C

FIT_INPUTS = ["VAL", "QUAL", "LVOL"]
GBM_INPUTS = ["r_tbm", "r_nep7", "r_divy", "r_y2", "r_hurdle", "r_ebit_ev", "r_roa", "r_gpa", "r_accr", "r_shchg",
              "r_vol"]
ROUTE_CODE = {"bank": 0, "yield": 1, "dcf": 2}


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def cell_rank(df, col, by=("date", "sector")):
    return C.within_rank(df, col, by=by)


def eval_population(p, h):
    """SPEC §5: rows with V_EQ, MOM, EP and the label present, inside (date, sector) cells of >= 20 such rows."""
    lab = C.HORIZONS[h]["col"]
    e = p[p.s_V_EQ.notna() & p.s_B_MOM.notna() & p.s_B_EP.notna() & p[lab].notna()].copy()
    n = e.groupby(["date", "sector"]).symbol.transform("size")
    e = e[n >= C.MIN_NAMES_CELL].copy()
    e["tr"] = cell_rank(e, lab)                                   # target rank within (date, sector)
    e["exc"] = e[f"exc_{h}"]
    e["exs"] = e[f"exs_{h}"]
    return e


def cutoff(year, h):
    return pd.Timestamp(f"{year - 2}-12-31") if h == "12m" else pd.Timestamp(f"{year - 1}-06-30")


def fit_variants(e, h, fold_dir):
    """Rolling-cutoff walk-forward for V_FIT (per-route OLS) and V_GBM. One checkpoint file per fold."""
    from sklearn.ensemble import HistGradientBoostingRegressor
    out = {"V_FIT": [], "V_GBM": []}
    weights = {}
    for Y in C.TEST_YEARS + [C.FWD_YEAR]:
        test = e[e.date.dt.year == Y]
        if test.empty:
            continue
        tr_set = e[(e.date >= C.FIRST_FORMATION) & (e.date <= cutoff(Y, h))]
        for var in ("V_FIT", "V_GBM"):
            f = fold_dir / f"{var}_{h}_{Y}.parquet"
            if f.exists():
                out[var].append(pd.read_parquet(f))
                if var == "V_FIT":
                    w = json.loads((fold_dir / f"{var}_{h}_{Y}.json").read_text())
                    weights[f"{h}_{Y}"] = w
                continue
            t0 = time.time()
            if var == "V_FIT":
                sc = pd.Series(np.nan, index=test.index)
                wy = {}
                for rt in ROUTE_CODE:
                    a = tr_set[tr_set.route == rt]
                    b = test[test.route == rt]
                    if len(a) < 200 or b.empty:
                        continue
                    X = (a[FIT_INPUTS] - 0.5).fillna(0.0).values
                    X = np.column_stack([np.ones(len(X)), X])
                    beta, *_ = np.linalg.lstsq(X, (a.tr - 0.5).values, rcond=None)
                    wy[rt] = dict(zip(["const"] + FIT_INPUTS, [round(float(v), 5) for v in beta]), n=int(len(a)))
                    Xb = (b[FIT_INPUTS] - 0.5).fillna(0.0).values
                    sc[b.index] = Xb @ beta[1:]
                weights[f"{h}_{Y}"] = wy
                (fold_dir / f"{var}_{h}_{Y}.json").write_text(json.dumps(wy))
                tmp = test[["symbol", "date", "sector", "route"]].copy()
                tmp["raw"] = sc
                tmp["score"] = C.within_rank(tmp, "raw", by=("date", "sector", "route"))
            else:
                Xa = tr_set[GBM_INPUTS].copy()
                Xa["route"] = tr_set.route.map(ROUTE_CODE)
                m = HistGradientBoostingRegressor(random_state=C.SEED_GBM, categorical_features=[len(GBM_INPUTS)],
                                                  **C.GBM_CFG)
                m.fit(Xa.values, tr_set.tr.values)
                Xb = test[GBM_INPUTS].copy()
                Xb["route"] = test.route.map(ROUTE_CODE)
                tmp = test[["symbol", "date", "sector", "route"]].copy()
                tmp["score"] = m.predict(Xb.values)
            tmp = tmp[["symbol", "date", "score"]]
            tmp.to_parquet(f, index=False)
            out[var].append(tmp)
            C.log(f"  fold {var} {h} {Y}: train {len(tr_set):,} rows (<= {cutoff(Y, h).date()}), "
                  f"test {len(test):,}, {time.time() - t0:.1f}s")
    res = {}
    for var, parts in out.items():
        res[var] = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["symbol", "date", "score"])
    return res, weights


def attach_scores(e, fitted):
    for v in ["B_MOM", "B_EP", "V_ROUTE", "V_EQ", "V_EQMOM", "P_RAND"]:
        e[f"x_{v}"] = e[f"s_{v}"]
    for v in ("V_FIT", "V_GBM"):
        f = fitted[v].rename(columns={"score": f"x_{v}"})
        e = e.merge(f, on=["symbol", "date"], how="left")
    return e


def rank_scores(e, variants):
    for v in variants:
        r = cell_rank(e, f"x_{v}")
        e[f"rs_{v}"] = r.fillna(0.5)                               # SPEC §5: missing inside the population -> 0.5
    return e


def corr_by(df, a, b, keys):
    g = df.assign(_ab=df[a] * df[b], _aa=df[a] ** 2, _bb=df[b] ** 2).groupby(keys)
    s = g.agg(n=(a, "size"), ma=(a, "mean"), mb=(b, "mean"), mab=("_ab", "mean"), maa=("_aa", "mean"),
              mbb=("_bb", "mean"))
    cov = s.mab - s.ma * s.mb
    den = np.sqrt((s.maa - s.ma ** 2) * (s.mbb - s.mb ** 2))
    return (cov / den.replace(0, np.nan)), s.n


def per_date(e, v):
    """Per-date statistics for one variant on population e (ranks already within (date, sector) in e)."""
    rs = f"rs_{v}"
    ic, n = corr_by(e, rs, "tr", "date")
    out = pd.DataFrame({"ic": ic, "n": n})
    sic, sn = corr_by(e, rs, "tr", ["date", "sector"])
    sic = sic.where(sn >= C.MIN_NAMES_CELL).unstack("sector")
    for s in sic.columns:
        out[f"ic|{s}"] = sic[s]
    top, bot = e[e[rs] >= 0.9], e[e[rs] <= 0.1]
    out["spread"] = top.groupby("date").exc.mean() - bot.groupby("date").exc.mean()
    out["top_exs"] = top.groupby("date").exs.mean()
    out["top_hit_spy"] = top.groupby("date").exs.apply(lambda s: (s > 0).mean() if s.notna().any() else np.nan)
    k = e.sort_values([rs, f"x_{v}"], ascending=False).groupby("date").head(C.PREC_K)
    out["prec"] = k.groupby("date").exc.apply(lambda s: (s > 0).mean())
    out["prec_base"] = e.groupby("date").exc.apply(lambda s: (s > 0).mean())
    out["prec_spy"] = k.groupby("date").exs.apply(lambda s: (s > 0).mean() if s.notna().any() else np.nan)
    out["prec_spy_base"] = e.groupby("date").exs.apply(lambda s: (s > 0).mean() if s.notna().any() else np.nan)
    out["prec_lift"] = out.prec - out.prec_base
    return out.sort_index()


def window(df, w):
    if w == "test":
        return df[df.index.year.isin(C.TEST_YEARS)]
    if w == "fwd":
        return df[df.index.year == C.FWD_YEAR]
    if w == "train":
        return df[(df.index >= C.TRAIN_DESC[0]) & (df.index <= C.TRAIN_DESC[1])]
    return df


def summarize_variant(pdx, h_months, w):
    d = window(pdx, w)
    if d.empty:
        return None
    res = {"ic": C.summarize(d.ic, h_months), "spread": C.summarize(d.spread, h_months),
           "prec_lift": C.summarize(d.prec_lift, h_months),
           "prec": float(d.prec.mean()), "prec_base": float(d.prec_base.mean()),
           "prec_spy": float(d.prec_spy.mean()) if d.prec_spy.notna().any() else None,
           "prec_spy_base": float(d.prec_spy_base.mean()) if d.prec_spy_base.notna().any() else None,
           "top_exs": float(d.top_exs.mean()) if d.top_exs.notna().any() else None,
           "top_hit_spy": float(d.top_hit_spy.mean()) if d.top_hit_spy.notna().any() else None,
           "n_rows_mean": float(d.n.mean()), "sectors": {}}
    for s in C.SECTORS:
        c = f"ic|{s}"
        if c in d:
            res["sectors"][s] = C.summarize(d[c], h_months)
    return res


def paired(ea, a, b):
    """Per-date pooled IC difference a - b on identical rows."""
    ia, _ = corr_by(ea, f"rs_{a}", "tr", "date")
    ib, _ = corr_by(ea, f"rs_{b}", "tr", "date")
    d = (ia - ib).sort_index()
    return d


def univariate(e, h_months):
    """G2: each sub-feature's within-(date, sector, route) IC vs the target rank, by route, train and test."""
    rows = []
    for k in C.SUB:
        col = f"r_{k}"
        for rt in ROUTE_CODE:
            s = e[(e.route == rt) & e[col].notna()]
            if s.empty:
                continue
            s = s.assign(_t=C.within_rank(s, "tr", by=("date", "sector", "route")),
                         _x=C.within_rank(s, col, by=("date", "sector", "route")))
            ic, n = corr_by(s, "_x", "_t", "date")
            ic = ic.where(n >= C.MIN_NAMES_CELL).dropna()
            for w in ("train", "test"):
                d = window(ic.to_frame("ic"), w).ic
                sm = C.summarize(d, h_months)
                rows.append(dict(feature=k, route=rt, window=w, mean_ic=sm["mean"], t=sm["t"],
                                 n_dates=sm["n_dates"], sign_expected="+"))
    return rows


def turnover(e, v):
    rs = f"rs_{v}"
    top = e[e[rs] >= 0.9].groupby("date").symbol.apply(set).sort_index()
    ch = [1 - len(a & b) / max(len(b), 1) for a, b in zip(top.values[:-1], top.values[1:])]
    return float(np.mean(ch)) if ch else None


def main():
    t_start = time.time()
    C.log("load panel")
    fold_dir = C.ART / "folds"
    fold_dir.mkdir(parents=True, exist_ok=True)
    p = pd.read_parquet(C.ART / "panel.parquet")
    p["date"] = pd.to_datetime(p.date).astype("datetime64[ns]")
    results = {"spec_md5": md5(C.MODEL_DIR / "SPEC.md"), "panel_md5": md5(C.ART / "panel.parquet"),
               "panel_rows": int(len(p)), "run_at": pd.Timestamp.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
               "config": {"test_years": C.TEST_YEARS, "fwd_year": C.FWD_YEAR, "bh_q": C.BH_Q,
                          "gbm": C.GBM_CFG, "seed_gbm": C.SEED_GBM, "seed_placebo": C.SEED_PLACEBO,
                          "prec_k": C.PREC_K, "min_cell": C.MIN_NAMES_CELL},
               "horizons": {}, "families": {}}
    frozen = (C.ART / "SPEC.md5").read_text().strip()
    results["spec_frozen_md5"] = frozen
    results["spec_unchanged"] = frozen == results["spec_md5"]
    ic_family, pair_family = [], []
    per_date_store = {}
    for h, cfg in C.HORIZONS.items():
        hm = cfg["months"]
        C.log(f"horizon {h}: population")
        e = eval_population(p, h)
        fitted, weights = fit_variants(e, h, fold_dir)
        e = attach_scores(e, fitted)
        main_vars = ["B_MOM", "B_EP", "V_ROUTE", "V_EQ", "V_FIT", "V_GBM", "V_EQMOM", "P_RAND"]
        e = rank_scores(e, main_vars)
        # M-001 overlap population: ranks recomputed inside the subset for every variant
        s = e[e.m001_p.notna()].copy()
        n = s.groupby(["date", "sector"]).symbol.transform("size")
        s = s[n >= C.MIN_NAMES_CELL].copy()
        s["tr"] = cell_rank(s, cfg["col"])
        s["x_B_M001"] = s.m001_p
        s = rank_scores(s, main_vars + ["B_M001"])
        hres = {"n_rows": int(len(e)), "n_dates": int(e.date.nunique()), "n_rows_m001": int(len(s)),
                "fit_weights": weights, "variants": {}, "paired": {}, "survivorship": {}, "univariate": [],
                "turnover_top_decile_monthly": {}, "by_route_V_EQ": {}}
        for v in main_vars + ["B_M001"]:
            pop = s if v == "B_M001" else e
            pdx = per_date(pop, v)
            per_date_store[(h, v)] = pdx
            hres["variants"][v] = {w: summarize_variant(pdx, hm, w) for w in ("train", "test", "fwd")}
            tst = hres["variants"][v]["test"]
            if tst:
                ic_family.append(dict(h=h, variant=v, group="POOLED", p=tst["ic"]["p"], t=tst["ic"]["t"],
                                      mean=tst["ic"]["mean"]))
                for sct in C.SECTORS:
                    sm = tst["sectors"].get(sct)
                    ic_family.append(dict(h=h, variant=v, group=sct, p=(sm or {}).get("p"), t=(sm or {}).get("t"),
                                          mean=(sm or {}).get("mean")))
        for a in C.CANDIDATES:
            for b in C.BASELINES:
                pop = s if b == "B_M001" else e
                d = paired(pop, a, b)
                tw = window(d.to_frame("d"), "test").d
                sm = C.summarize(tw, hm)
                fw = C.summarize(window(d.to_frame("d"), "fwd").d, hm)
                yrs_pos = sum(1 for v_ in sm["by_year"].values() if v_ is not None and v_ > 0)
                hres["paired"][f"{a}-{b}"] = {"test": sm, "fwd": fw, "years_positive": yrs_pos}
                pair_family.append(dict(h=h, a=a, b=b, p=sm["p"], t=sm["t"], mean=sm["mean"], yrs_pos=yrs_pos))
        for a, b in (("V_FIT", "V_EQ"), ("V_GBM", "V_EQ")):
            d = paired(e, a, b)
            hres["paired"][f"{a}-{b}"] = {"test": C.summarize(window(d.to_frame("d"), "test").d, hm),
                                          "fwd": C.summarize(window(d.to_frame("d"), "fwd").d, hm)}
        # survivorship: drop delisted names, recompute ranks inside the survivor-only population
        sv = e[~e.delisted.astype(bool)].copy()
        sv["tr"] = cell_rank(sv, cfg["col"])
        sv = rank_scores(sv, ["V_EQ", "B_MOM", "B_EP"])
        for v in ("V_EQ", "B_MOM", "B_EP"):
            a_ = window(per_date(sv, v), "test")
            b_ = hres["variants"][v]["test"]
            hres["survivorship"][v] = {"ic_survivors_only": float(a_.ic.mean()), "ic_with_delisted": b_["ic"]["mean"],
                                       "spread_survivors_only": float(a_.spread.mean()),
                                       "spread_with_delisted": b_["spread"]["mean"],
                                       "delisted_rows_test": int(e[e.date.dt.year.isin(C.TEST_YEARS)].delisted.sum())}
        for v in ("V_EQ", "B_MOM", "B_EP", "V_EQMOM"):
            hres["turnover_top_decile_monthly"][v] = turnover(e[e.date.dt.year.isin(C.TEST_YEARS)], v)
        for rt in ROUTE_CODE:
            er = e[e.route == rt].copy()
            er["tr"] = C.within_rank(er, cfg["col"], by=("date", "sector"))
            er["rs_V_EQ"] = C.within_rank(er, "x_V_EQ", by=("date", "sector")).fillna(0.5)
            er["rs_B_MOM"] = C.within_rank(er, "x_B_MOM", by=("date", "sector")).fillna(0.5)
            for v in ("V_EQ", "B_MOM"):
                ic, nn = corr_by(er, f"rs_{v}", "tr", "date")
                ic = ic.where(nn >= C.MIN_NAMES_CELL).dropna()
                hres["by_route_V_EQ"][f"{rt}|{v}"] = {w: C.summarize(window(ic.to_frame("ic"), w).ic, hm)
                                                     for w in ("train", "test", "fwd")}
        hres["univariate"] = univariate(e, hm)
        results["horizons"][h] = hres
        C.log(f"horizon {h}: done ({len(e):,} rows)")
    # ---- BH families (SPEC §7) -------------------------------------------------------------------------------
    rej, qv = C.bh([r["p"] if r["p"] is not None else np.nan for r in ic_family])
    for r, a, b in zip(ic_family, rej, qv):
        r["bh"], r["q"] = bool(a), (float(b) if np.isfinite(b) else None)
    rej2, qv2 = C.bh([r["p"] if r["p"] is not None else np.nan for r in pair_family])
    for r, a, b in zip(pair_family, rej2, qv2):
        r["bh"], r["q"] = bool(a), (float(b) if np.isfinite(b) else None)
    results["families"] = {"ic": ic_family, "paired": pair_family,
                           "ic_tests": int(sum(1 for r in ic_family if r["p"] is not None)),
                           "paired_tests": int(sum(1 for r in pair_family if r["p"] is not None))}
    results["decision"] = decide(results)
    # per-date series for the card's figures (12m pooled IC per variant)
    ser = {}
    for (h, v), d in per_date_store.items():
        ser[f"{h}|{v}"] = {k.strftime("%Y-%m-%d"): (None if not np.isfinite(x) else round(float(x), 5))
                           for k, x in d.ic.items()}
    results["series_ic"] = ser
    results["runtime_s"] = round(time.time() - t_start, 1)
    (C.ART / "results.json").write_text(json.dumps(C.jsonable(results), indent=1))
    C.log(f"wrote results.json ({results['runtime_s']} s); decision: {results['decision']['rating']}")
    import m027_report
    m027_report.write_tables(results)


def decide(R):
    """SPEC §8, mechanically."""
    h = R["horizons"]["12m"]
    fam = {(r["h"], r["variant"], r["group"]): r for r in R["families"]["ic"]}
    pfam = {(r["h"], r["a"], r["b"]): r for r in R["families"]["paired"]}
    champ = C.PRIMARY
    switch = []
    for ch in ("V_FIT", "V_GBM"):
        t = (h["paired"].get(f"{ch}-V_EQ", {}).get("test") or {}).get("t")
        m = (h["paired"].get(f"{ch}-V_EQ", {}).get("test") or {}).get("mean")
        if t is not None and m is not None and m > 0 and t >= 2:
            switch.append((t, ch))
    if switch:
        champ = sorted(switch)[-1][1]
    cell = fam.get(("12m", champ, "POOLED"), {})
    signal = bool(cell.get("mean") is not None and cell["mean"] > 0 and cell.get("bh"))
    beats = {}
    for b in C.BASELINES:
        r = pfam.get(("12m", champ, b), {})
        beats[b] = bool(r.get("mean") is not None and r["mean"] > 0 and r.get("bh") and r.get("yrs_pos", 0) >= 3)
    edges = [r["group"] for r in R["families"]["ic"] if r["h"] == "12m" and r["variant"] == champ
             and r["group"] != "POOLED" and r.get("bh") and (r.get("mean") or 0) > 0]
    invest = [f'{r["variant"]}|{r["group"]}|{r["h"]}' for r in R["families"]["ic"] if r.get("bh")
              and (r.get("mean") or 0) < 0 and r["variant"] != "P_RAND"]
    placebo = [f'{r["group"]}|{r["h"]}' for r in R["families"]["ic"] if r["variant"] == "P_RAND" and r.get("bh")]
    if signal and all(beats.values()):
        rating = "FIT WITH CONDITIONS"
    else:
        rating = "NOT FIT"
    any_beats_mom = [r for r in R["families"]["paired"] if r["b"] == "B_MOM" and r.get("bh") and (r.get("mean") or 0) > 0]
    return {"champion": champ, "challenger_switch": [c for _, c in switch], "signal": signal, "beats": beats,
            "sector_edges": edges, "investigate": invest, "placebo_passes": placebo, "rating": rating,
            "any_candidate_beats_momentum": [f'{r["a"]}|{r["h"]}' for r in any_beats_mom],
            "champion_cell": cell}


if __name__ == "__main__":
    main()
