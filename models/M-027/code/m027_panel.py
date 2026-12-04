"""M-027 panel builder (G1): monthly point-in-time formations -> artifacts/panel.parquet + panel_meta.json.

Outcome-blind: this file assembles features, routes and labels; it never correlates a feature with a label.
Inputs are read-only (see SPEC §2). Run: python3 pipeline/model_us_ranker.py panel   (~1-2 min)
"""
import json

import numpy as np
import pandas as pd

import m027_common as C

DS_COLS = ["symbol", "date", "close", "dv63", "vol_252", "mom_12_1", "fwd_126", "fwd_252", "delisted", "mcap",
           "price_raw", "elig", "elig_1usd", "equity", "gw", "intang", "cash", "ltd", "std", "assets", "ni_ttm",
           "ni_fy", "cfo_ttm", "gp_ttm", "ebit_ttm", "div_ttm", "div_y", "tbm", "ey", "ebit_ev", "roa", "gpa",
           "accr", "sh_chg"]


def load_base():
    d = pd.read_parquet(C.F_DATASET, columns=DS_COLS)
    d["date"] = pd.to_datetime(d["date"]).astype("datetime64[ns]")
    return d


def sector_map(symbols):
    """symbol -> (sector, industry, is_bank, sic, source). Survivors via tv_hist gics (else valuation_models.json),
    delisted TICKER~Dyyyy via the SEC delisting register's SIC."""
    tv = pd.read_pickle(C.F_TVHIST)
    tv = tv[tv.symbol.notna()].copy()
    tv["k"] = tv.symbol.astype(str).str.replace(".", "-", regex=False)
    tvm = tv.drop_duplicates("k").set_index("k")[["gics", "industry"]]
    vm = {}
    try:
        rows = json.loads(C.F_VALMODELS.read_text()).get("rows", {})
        vm = {str(k).replace(".", "-"): (v.get("sector"), v.get("industry")) for k, v in rows.items()
              if v.get("market") == "US"}
    except Exception:
        pass
    reg = pd.read_csv(C.F_DELIST, usecols=["ticker", "filed", "sic", "cause"])
    reg["y"] = reg.filed.astype(str).str[:4]
    reg_ty = reg.drop_duplicates(["ticker", "y"]).set_index(["ticker", "y"])
    reg_t = reg.drop_duplicates("ticker").set_index("ticker")
    out = {}
    for s in symbols:
        if "~D" in s:
            t, y = s.split("~D", 1)
            r = reg_ty.loc[(t, y)] if (t, y) in reg_ty.index else (reg_t.loc[t] if t in reg_t.index else None)
            if r is None:
                out[s] = (None, None, False, None, "none", None)
                continue
            sic = r["sic"]
            sec = C.sic_to_gics(sic)
            bank = (sec == "Financials") and (int(sic) in C.BANK_SIC if pd.notna(sic) else False)
            out[s] = (sec, f"SIC {int(sic)}" if pd.notna(sic) else None, bank, sic, "sic", r["cause"])
            continue
        if s in tvm.index and isinstance(tvm.at[s, "gics"], str) and tvm.at[s, "gics"] in C.SECTORS:
            sec, ind = tvm.at[s, "gics"], tvm.at[s, "industry"]
            src = "tv_hist"
        elif s in vm and vm[s][0] in C.SECTORS:
            sec, ind = vm[s]
            src = "valuation_models"
        else:
            out[s] = (None, None, False, None, "none", None)
            continue
        out[s] = (sec, ind, (sec == "Financials") and (ind in C.BANK_INDUSTRIES), None, src, None)
    return out


def _fy_series(frame, val, end, window, name):
    """First-reported value per fiscal-year end, advancing years only, rolling median over the last `window`."""
    f = frame.dropna(subset=[val, end]).sort_values(["symbol", "filed"])
    f = f.drop_duplicates(["symbol", end], keep="first")
    f = f[f[end] >= f.groupby("symbol")[end].cummax()].copy()
    f[name] = f.groupby("symbol")[val].transform(lambda s: s.rolling(window, min_periods=3).median())
    return f[["symbol", "filed", end, name]].rename(columns={end: name + "_end"})


def normalised_fields():
    """Per-symbol fiscal-year series AS FIRST REPORTED -> rolling medians, stamped at the first filing date."""
    pf = pd.read_parquet(C.F_PITFUND, columns=["symbol", "filed", "ni_fy", "ni_fy_end", "ebit_fy", "ebit_fy_end",
                                                "da_fy", "da_fy_end"])
    pf["filed"] = pd.to_datetime(pf.filed).astype("datetime64[ns]")
    ni = _fy_series(pf, "ni_fy", "ni_fy_end", 7, "ni_n7")
    eb = pf.dropna(subset=["ebit_fy", "da_fy", "ebit_fy_end", "da_fy_end"])
    eb = eb[eb.ebit_fy_end == eb.da_fy_end].copy()
    eb["ebitda_fy"] = eb.ebit_fy + eb.da_fy
    eb = eb.rename(columns={"ebit_fy_end": "ebitda_fy_end"})
    ebn = _fy_series(eb, "ebitda_fy", "ebitda_fy_end", 5, "ebitda_n5")
    return ni, ebn


def asof_join(panel, f, name, stale_days=455):
    f = f.dropna(subset=[name]).sort_values("filed")
    j = pd.merge_asof(panel[["symbol", "date"]].reset_index().sort_values("date"), f, left_on="date",
                      right_on="filed", by="symbol", direction="backward", tolerance=pd.Timedelta(days=500))
    end = pd.to_datetime(j[name + "_end"], unit="D")
    v = j[name].where((j.date - end).dt.days <= stale_days)
    return pd.Series(v.values, index=j["index"].values).reindex(panel.index)


def hurdle_join(panel):
    h = pd.read_pickle(C.F_HARNESS)[["symbol", "fy", "t0", "hurdle"]].dropna(subset=["hurdle"])
    h["t0"] = pd.to_datetime(h.t0).astype("datetime64[ns]")
    h = h.sort_values("t0")
    j = pd.merge_asof(panel[["symbol", "date"]].reset_index().sort_values("date"), h, left_on="date",
                      right_on="t0", by="symbol", direction="backward", tolerance=pd.Timedelta(days=365))
    j = j.set_index("index").reindex(panel.index)
    return j["hurdle"], j["t0"]


def spy_forward(dates):
    b = pd.read_parquet(C.F_BENCH, columns=["symbol", "date", "close"])
    s = b[b.symbol == "SPY"].copy()
    s["date"] = pd.to_datetime(s.date).astype("datetime64[ns]")
    s = s.sort_values("date").reset_index(drop=True)
    dv, cv = s.date.values, s.close.values.astype(float)
    out = {}
    for d in pd.DatetimeIndex(sorted(set(dates))):
        i = np.searchsorted(dv, np.datetime64(d), side="right") - 1
        row = {}
        for h, cfg in C.HORIZONS.items():
            k = i + cfg["sessions"]
            ok = i >= 0 and (d - pd.Timestamp(dv[i])).days <= 7 and k < len(cv)
            row[h] = (cv[k] / cv[i] - 1.0) if ok else np.nan
        out[d] = row
    return out


def m001_join(panel):
    m = pd.read_parquet(C.F_M001, columns=["fd", "symbol", "p"])
    m["ym"] = pd.to_datetime(m.fd).dt.to_period("M")
    m = m.drop_duplicates(["symbol", "ym"])
    j = panel[["symbol", "ym"]].reset_index().merge(m[["symbol", "ym", "p"]], on=["symbol", "ym"], how="left")
    return j.set_index("index")["p"].reindex(panel.index)


def build(write=True):
    C.log("load deep-value-lab dataset")
    d = load_base()
    n_all = len(d)
    u = d[d.elig & d.elig_1usd & (d.mcap >= C.MCAP_MIN) & (d.dv63 >= C.DV_MIN) & (d.date >= C.FIRST_FORMATION)].copy()
    C.log(f"rows {n_all:,} -> universe (elig, >=$1, mcap>=300M, dv63>=1M, >=2012) {len(u):,}")
    smap = sector_map(sorted(u.symbol.unique()))
    sm = pd.DataFrame.from_dict(smap, orient="index", columns=["sector", "industry", "is_bank", "sic", "sec_src",
                                                               "delist_cause"])
    u = u.join(sm, on="symbol")
    no_sec = u.sector.isna()
    C.log(f"sector unknown on {no_sec.sum():,} rows ({u.loc[no_sec, 'symbol'].nunique()} symbols) -> dropped")
    u = u[~no_sec].copy()
    cnt = u.groupby("date").size()
    keep_dates = cnt[cnt >= C.MIN_NAMES_DATE].index
    u = u[u.date.isin(keep_dates)].reset_index(drop=True)
    C.log(f"dates with >= {C.MIN_NAMES_DATE} names: {len(keep_dates)} ({keep_dates.min().date()}..{keep_dates.max().date()})")
    u["ym"] = u.date.dt.to_period("M")
    u["route"] = [C.route_of(s, b) for s, b in zip(u.sector, u.is_bank)]

    C.log("normalised multi-year fields from pit_fund (as first reported)")
    ni, ebn = normalised_fields()
    u["ni_n7"] = asof_join(u, ni, "ni_n7")
    u["ebitda_n5"] = asof_join(u, ebn, "ebitda_n5")
    m = u.mcap.where(u.mcap > 0)
    debt = u.ltd.fillna(0) + u["std"].fillna(0)
    ev = (m + debt - u.cash.fillna(0))
    ev = ev.where(ev > 0)
    u["nep7"] = u.ni_n7 / m
    u["y2"] = np.where(u.sector == "Utilities", u.ebitda_n5 / ev, np.where(u.sector == "Consumer Staples",
                                                                        u.gp_ttm / ev, np.nan))
    C.log("reverse-DCF hurdle from the harness panel (annual, July..June carry)")
    u["hurdle"], u["hurdle_t0"] = hurdle_join(u)

    C.log("labels: sector medians, SPY windows")
    spy = spy_forward(u.date.unique())
    for h, cfg in C.HORIZONS.items():
        col = cfg["col"]
        med = u.groupby(["date", "sector"])[col].transform("median")
        u[f"med_{h}"] = med
        u[f"exc_{h}"] = u[col] - med
        u[f"spy_{h}"] = u.date.map(lambda x: spy[x][h])
        u[f"exs_{h}"] = u[col] - u[f"spy_{h}"]
    u["m001_p"] = m001_join(u)
    rng = np.random.default_rng(C.SEED_PLACEBO)
    syms = np.array(sorted(u.symbol.unique()))
    u["rand"] = u.symbol.map(dict(zip(syms, rng.standard_normal(len(syms)))))

    C.log("within-cell ranks and components")
    u = add_components(u)
    meta = profile(u, n_all)
    if write:
        C.ART.mkdir(parents=True, exist_ok=True)
        u.drop(columns=["ym"]).to_parquet(C.ART / "panel.parquet", index=False)
        (C.ART / "panel_meta.json").write_text(json.dumps(C.jsonable(meta), indent=1))
        C.log(f"wrote {C.ART / 'panel.parquet'} rows {len(u):,}")
    return u, meta


def add_components(u):
    """Sub-ranks within (date, sector, route) for routed inputs; baselines within (date, sector). SPEC §4-§5."""
    for k, (col, sign) in C.SUB.items():
        by = ("date", "sector") if k in ("mom", "ep") else ("date", "sector", "route")
        u[f"r_{k}"] = C.within_rank(u, col, by=by, sign=sign)
    bank, yld, dcf = u.route.eq("bank"), u.route.eq("yield"), u.route.eq("dcf")
    val = pd.Series(np.nan, index=u.index)
    val[bank] = u.loc[bank, ["r_tbm", "r_nep7"]].mean(axis=1)
    val[yld] = u.loc[yld, ["r_divy", "r_y2"]].mean(axis=1)
    val[dcf] = u.loc[dcf, "r_hurdle"].where(u.loc[dcf, "r_hurdle"].notna(), u.loc[dcf, "r_ebit_ev"])
    u["val_fallback"] = dcf & u.r_hurdle.isna() & u.r_ebit_ev.notna()
    u["VAL"] = val
    qual = pd.Series(np.nan, index=u.index)
    for rt, subs in C.QUAL_SUBS.items():
        msk = u.route.eq(rt)
        qual[msk] = u.loc[msk, [f"r_{s}" for s in subs]].mean(axis=1)
    u["QUAL"] = qual
    u["LVOL"] = u.r_vol
    u["MOM"] = u.r_mom
    u["EP"] = u.r_ep
    comp = u[["VAL", "QUAL", "LVOL"]]
    u["s_V_EQ"] = comp.mean(axis=1).where(comp.notna().sum(axis=1) >= 2)
    comp4 = u[["VAL", "QUAL", "LVOL", "MOM"]]
    u["s_V_EQMOM"] = comp4.mean(axis=1).where(comp4.notna().sum(axis=1) >= 3)
    u["s_V_ROUTE"] = u.VAL
    u["s_B_MOM"] = u.MOM
    u["s_B_EP"] = u.EP
    if "m001_p" in u:
        u["s_B_M001"] = u.m001_p
    if "rand" in u:
        u["s_P_RAND"] = u.rand
    return u


def profile(u, n_all):
    """G1 profile: per field, per route, per year coverage; universe by sector-year; survivorship coverage."""
    yr = u.date.dt.year
    cov = {}
    for k, (col, _) in C.SUB.items():
        cov[k] = {rt: {int(y): round(float(v), 3) for y, v in g.groupby(yr[g.index])[col].apply(
            lambda s: s.notna().mean()).items()} for rt, g in u.groupby("route")}
    reg = pd.read_csv(C.F_DELIST, usecols=["ticker", "filed", "cause"])
    reg["y"] = reg.filed.astype(str).str[:4].astype(int)
    dl_syms = u.loc[u.delisted, "symbol"].unique()
    present = pd.Series([s.split("~D")[0] + "|" + s.split("~D")[1] for s in dl_syms])
    reg["key"] = reg.ticker.astype(str) + "|" + reg.y.astype(str)
    reg_w = reg[(reg.y >= 2012) & (reg.y <= 2025)]
    return {
        "rows_dataset": n_all, "rows_universe": len(u), "symbols": int(u.symbol.nunique()),
        "dates": int(u.date.nunique()), "first_date": u.date.min(), "last_date": u.date.max(),
        "last_matured_12m": u.loc[u.fwd_252.notna(), "date"].max(),
        "names_per_date_by_year": {int(y): float(v) for y, v in u.groupby(yr).apply(
            lambda g: g.groupby("date").size().median()).items()},
        "names_by_sector_median": {s: float(v) for s, v in u.groupby(["sector", "date"]).size().groupby(
            level=0).median().items()},
        "names_by_route_median": {s: float(v) for s, v in u.groupby(["route", "date"]).size().groupby(
            level=0).median().items()},
        "sector_source": u.drop_duplicates("symbol").sec_src.value_counts().to_dict(),
        "coverage_by_route_year": cov,
        "components_cov": {c: round(float(u[c].notna().mean()), 3) for c in ["VAL", "QUAL", "LVOL", "MOM", "EP",
                                                                           "s_V_EQ", "m001_p", "hurdle"]},
        "val_fallback_share_dcf_by_year": {int(y): round(float(v), 3) for y, v in u[u.route.eq("dcf")].groupby(
            yr)["val_fallback"].mean().items()},
        "survivorship": {
            "delisted_symbols_in_universe": int(len(dl_syms)),
            "delisted_rows_share": round(float(u.delisted.mean()), 4),
            "register_delistings_2012_2025": int(len(reg_w)),
            "register_by_cause": reg_w.cause.value_counts().to_dict(),
            "register_present_in_universe": int(reg_w.key.isin(set(present)).sum()),
            "present_by_cause": reg_w[reg_w.key.isin(set(present))].cause.value_counts().to_dict(),
        },
        "m001_overlap_rows": int(u.m001_p.notna().sum()),
        "m001_overlap_dates": int(u.loc[u.m001_p.notna(), "date"].nunique()),
        "spy_label_dates_12m": int(u.loc[u.spy_12m.notna(), "date"].nunique()),
    }


if __name__ == "__main__":
    build()
