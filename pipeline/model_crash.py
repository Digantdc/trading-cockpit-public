#!/usr/bin/env python3
"""pipeline/model_crash.py — CRASH-ODDS MODEL (Wave 4 model 1).

Mirror image of growth-model's Moonshot Odds Model (P(+150% in 12m)): same harness
(point-in-time monthly panel, rolling out-of-time cutoff with a 12-month embargo,
purged-OOF isotonic calibration, RandomForest), opposite tail.

TARGET — fixed here before any fitting; never altered post-hoc to improve a number.
  For symbol s and formation (observation) date t (a month-end trading day), let C_t be
  the daily CLOSING price at t. Look forward at symbol s's daily CLOSE series only (never
  the intraday high/low — the panel has them, but "measured from the observation date on
  daily closes" means the close series, so a harsher intraday-low target is deliberately
  NOT used) over the next 252 trading days, t+1 .. t+252 (t itself excluded). Let
      min_fwd = min(C_{t+1}, C_{t+2}, ..., C_{t+252})   (using however many are available)
      dd      = min_fwd / C_t - 1
  dd is the maximum peak-to-trough drawdown reachable from C_t within the forward window —
  a PATH statistic (the worst point reached at any time in the window), not the return at
  the 252-day mark. That is what "maximum drawdown ... within the next 12 months" asks for,
  and what a risk lens on a live book needs: a name that fell 45% in month 4 and recovered
  to -10% by month 12 is still a crash for anyone who was sized for it in month 4.

  Label:
    y_crash = 1   if dd <= -0.40 at any point in the AVAILABLE forward data, full window or
                  not — once a -40% drawdown is observed it is confirmed, no more data needed.
    y_crash = 0   only if the full 252-trading-day forward window was actually observed
                  (>=252 forward closes) and dd never reached -0.40 anywhere in it.
    y_crash = NaN (row dropped, not trained on, not treated as a confirmed negative) if the
                  forward window is INCOMPLETE (<252 forward closes — the symbol's price
                  history in the panel ends early, from a delisting, a halt-to-silence, or
                  simply because the observation date is too close to the end of the data)
                  AND no breach was yet observed. The true outcome is unknown and is not
                  guessed either way. This is the delisting/halt handling: a confirmed crash
                  survives truncation; an unresolved case is excluded rather than mislabeled
                  a survivor.

  This censoring-aware rule is the correct treatment in principle, but it is a small
  correction in practice here — see SURVIVORSHIP below.

SURVIVORSHIP BIAS — measured directly on data/ohlcv.parquet, not assumed:
  Of 10,988 symbols, 0 end more than 180 days before the panel's global max date, and only
  23 (0.21%) end more than 30 days early. The panel is effectively today's listed universe
  with history attached; a name that was delisted for cause, went to zero, or otherwise
  stopped trading is almost always simply ABSENT from the panel entirely, not present-then-
  truncated. An absent symbol cannot be caught by the censoring rule above because it never
  appears as a row at all. This is the same defect growth-model's Moonshot documents ("the
  price panel contains zero delisted names — all absolute returns are upper bounds"); here
  it runs the other way: measured P(crash) from this panel is a LOWER BOUND on the true
  historical crash rate, in every market and every period, because the worst outcomes
  (bankruptcy, forced delisting, being wound up) are the ones least likely to still be
  listed today and are therefore the ones most likely to be missing. This caveat is
  reported prominently in MODEL_CARD.json and must accompany any use of p_crash_12m.

FEATURES (v1, price/volume/regime only — see MODEL_CARD.json for the full rationale):
  Fundamentals (leverage, FCF margin, SBC, ...) are NOT point-in-time before 2026-08-22
  (data/valuation_history.parquet only starts accruing then), so including them in a panel
  that trains on 2003-2025 formations would be look-ahead leakage. They are deliberately
  left for v2. data/short_interest.parquet was checked and is a single current snapshot
  (one settle date, 2026-08-14, no history) — not point-in-time either, so it is excluded
  from v1 rather than tested as the task allows "only if point-in-time" (established: it
  is not). Included: realized volatility over several windows, drawdown from the 52-week
  high, distance from moving averages, momentum over several horizons, volume behaviour,
  liquidity, a market-cap-bucket proxy (see below), and market/regime controls (global and
  the symbol's own market). Market cap itself is not point-in-time pre-2026-08-22 either,
  so "market cap bucket" is proxied by each symbol's own-market dollar-volume percentile
  rank on the formation date (`cs_size`) — the same substitution Moonshot's README
  documents ("Size proxy = dollar volume, historical mcap not point-in-time"). Liquidity
  and size features are ranked WITHIN each symbol's own market (not globally in raw local-
  currency units) because data/fx_series.parquet only has FX history from 2020-02 onward —
  too short to convert 2003-2019 local-currency dollar volume to USD without look-ahead, so
  raw cross-market currency comparisons before 2020 would be meaningless. Momentum features
  (r_12m etc.) ARE ranked globally across all 20 markets in `cs_r12m` because percent
  returns are currency-invariant and need no FX conversion.

VALIDATION — chronological only, rolling cutoff, 12-month embargo, mirrors growth-model's
  train_v3.py exactly: a GATE model trained strictly before a 12-cohort (12 monthly
  formations) out-of-time test window reports the honest, never-seen numbers (AUC,
  precision/recall at top 5/10/20%, calibration deciles, per-year and per-region AUC, and a
  naive baseline that ranks purely by trailing rvol_12m, evaluated on the identical rows for
  a fair comparison). A separate FINAL model is then fit on all matured cohorts (rolling
  cutoff = today - 12 months) and calibrated via purged year-block out-of-fold isotonic
  regression (12-month embargo each side) for production scoring. No hyperparameter search
  was run for v1 — the RandomForest(depth=6, leaf=200, 400 trees, max_features=0.5) config
  is inherited unchanged from Moonshot's own 63-config bake-off, a documented scope decision
  (same problem class: large-n tabular cross-sectional/time-series with the same
  overfitting risk), not a fresh search. No formal VIF/correlation feature pruning was run
  either (RF tolerates collinearity far better than the linear model that motivated
  Moonshot's own pruning step); both are flagged as v1.1 follow-ups in MODEL_CARD.json.

OUTPUT: data/crash_odds.parquet (symbol, asof, p_crash_12m, features_version, + a few
  harmless extras), a fitted bundle + eval JSON under data/model_artifacts/crash_odds/, and
  models/M-020-crash-odds/MODEL_CARD.json (written separately from this script's own run).

RUN: designed to run detached (nohup) with checkpoint files under state/crash_model/ and
  data/_cache/crash_model/ — every phase is resumable by re-running this same script; a
  finished phase is skipped if its marker + output file already exist.
"""
import json, os, sys, time, traceback
import numpy as np
import pandas as pd
import joblib
from sklearn.ensemble import RandomForestClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import roc_auc_score, roc_curve, average_precision_score, brier_score_loss

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
CACHE = os.path.join(DATA, "_cache", "crash_model")
STATE = os.path.join(ROOT, "state", "crash_model")
ARTIFACTS = os.path.join(DATA, "model_artifacts", "crash_odds")
OUT_PARQUET = os.path.join(DATA, "crash_odds.parquet")
for d in (CACHE, STATE, ARTIFACTS):
    os.makedirs(d, exist_ok=True)

t0 = time.time()
def log(msg):
    print(f"[{time.time()-t0:7.1f}s] {msg}", flush=True)

PROGRESS = os.path.join(STATE, "progress.json")
def progress(phase, **kw):
    d = {"phase": phase, "t": time.strftime("%Y-%m-%d %H:%M:%S"), "elapsed_s": round(time.time() - t0, 1)}
    d.update(kw)
    json.dump(d, open(PROGRESS, "w"), indent=1, default=str)
    log("PROGRESS phase=" + phase + " " + " ".join(f"{k}={v}" for k, v in kw.items()))

FEATURES_VERSION = "crash_v1_pricevol"
H_MONTHS = 12
DD_THRESH = -0.40
FWD_DAYS = 252
MIN_COHORT = 300           # min eligible names across the whole 20-market panel per formation date
LIQ_PCTL_FLOOR = 0.20      # drop bottom 20% by within-market dollar volume, each formation date
MIN_HIST_DAYS = 200        # trailing history requirement (of 252) before a row is eligible
NON_FEATURE_COLS = ("fdate", "symbol", "region", "y_crash", "dd_fwd", "fwd_window_days", "fyear")
# Frozen config inherited unchanged from growth-model's own v3 bake-off (see module docstring).
CFG = dict(max_depth=6, min_samples_leaf=200, n_estimators=400, max_features=0.5,
           n_jobs=-1, random_state=7)

# Shared global formation-date calendar (calendar month-ends). Every market snaps its own
# last-trading-day-of-month to these SAME labels rather than using its own exchange
# calendar's month-end directly — 20 exchanges close out a given month on different actual
# dates (holidays differ), and labeling by each market's own date fragments what should be
# one monthly cross-sectional cohort into several near-duplicate dates a few days apart
# once many markets are active (measured: this happened, e.g. three distinct January-2017
# dates 3-7 days apart before this fix). A shared label lets cross-sectional ranks pool the
# FULL 20-market universe per true month and keeps the rolling gate window an honest 12
# calendar months rather than 12 fragments.
GLOBAL_FDATES = pd.date_range("2003-01-31", pd.Timestamp.now().normalize(), freq="ME")

def snap_to_global_fdates(idx):
    """For a market's own trading-date index, map each GLOBAL_FDATES calendar month-end to
    that market's own last actual trading day at or before it. Returns (trade_dates,
    labels): trade_dates are real values in idx (safe to reindex/sample from), labels are
    the shared GLOBAL_FDATES to key the output by. Drops month-ends before the market's
    first trading day; collapses the rare case of two labels snapping to the same trading
    date (a market closed the whole of one calendar month) onto the later label."""
    pos = idx.searchsorted(GLOBAL_FDATES, side="right") - 1
    ok = pos >= 0
    trade_dates = idx[pos[ok]]
    labels = GLOBAL_FDATES[ok]
    keep = ~pd.Series(trade_dates).duplicated(keep="last").values
    return trade_dates[keep], labels[keep]


# ---------------------------------------------------------------------------------------
# PHASE 1 — per-market point-in-time feature/label build
# ---------------------------------------------------------------------------------------
def build_market(region, syms, px):
    """One market's wide-matrix feature + label build. Returns (long_df, daily_contrib) or
    (None, None) if the market has too few symbols/history to be usable."""
    sub = px[px.symbol.isin(syms)]
    if sub.symbol.nunique() < 5:
        return None, None
    sub = sub.drop_duplicates(["symbol", "date"], keep="last").sort_values(["symbol", "date"])
    C = sub.pivot(index="date", columns="symbol", values="close").astype("float32")
    V = sub.pivot(index="date", columns="symbol", values="volume").astype("float32")
    idx = C.index
    if len(idx) < 260:
        return None, None
    R = C.pct_change(fill_method=None)

    trade_dates, fdates = snap_to_global_fdates(idx)
    if len(fdates) == 0:
        return None, None

    S = {}
    def samp(name, M):
        S[name] = M.reindex(trade_dates).set_axis(fdates).astype("float32")

    # ---- momentum ----
    for n, nm in [(21, "r_1m"), (63, "r_3m"), (126, "r_6m"), (252, "r_12m"), (504, "r_24m")]:
        samp(nm, C / C.shift(n) - 1)
    samp("r_12_1", C.shift(21) / C.shift(252) - 1)

    # ---- distance from moving averages ----
    sma50 = C.rolling(50).mean(); sma200 = C.rolling(200).mean()
    samp("px_sma50", C / sma50 - 1)
    samp("px_sma200", C / sma200 - 1)
    samp("sma50_200", sma50 / sma200 - 1)
    samp("sma200_slope", sma200 / sma200.shift(63) - 1)

    # ---- drawdown from the 52-week high ----
    hi252 = C.rolling(252, min_periods=200).max()
    px52h = C / hi252 - 1
    samp("px_52wh", px52h)
    samp("px_52wh_d3m", px52h - px52h.shift(63))
    samp("px_ath", C / C.cummax() - 1)

    # ---- realized volatility over several windows ----
    sq252 = np.sqrt(252.0)
    rv21 = R.rolling(21).std() * sq252
    samp("rvol_3m", R.rolling(63).std() * sq252)
    samp("rvol_12m", R.rolling(252, min_periods=200).std() * sq252)
    samp("downdev_12m", R.clip(upper=0).pow(2).rolling(252, min_periods=200).mean().pow(0.5) * sq252)
    dd_trail = C / C.rolling(252, min_periods=100).max() - 1
    samp("maxdd_12m", dd_trail.rolling(252, min_periods=200).min())
    samp("volvol", rv21.rolling(63).std())

    # ---- volume behaviour / liquidity ----
    dv = C * V
    dvmed63 = dv.rolling(63, min_periods=40).median()
    dvmed252 = dv.rolling(252, min_periods=200).median()
    samp("log_dv", np.log(dvmed63.where(dvmed63 > 0)))
    samp("dv_trend", dvmed63 / dvmed252.where(dvmed252 > 0) - 1)  # guard: a name with zero
        # trailing-252d median $vol (very thin, early-history names) would otherwise divide
        # by zero -> +inf and crash the RF fit; NaN here is median-imputed same as any gap
    lv = np.log1p(V)
    samp("vol_z", (lv.rolling(20).mean() - lv.rolling(252, min_periods=200).mean())
                  / lv.rolling(252, min_periods=200).std())
    ami = (R.abs() / dv.where(dv > 0)).rolling(63, min_periods=40).mean()
    samp("log_amihud", np.log(ami.where(ami > 0)))

    # ---- eligibility (trailing) ----
    histok = R.rolling(252).count() >= MIN_HIST_DAYS
    elig = (C > 0) & histok & C.notna() & dvmed63.notna()
    S["_elig"] = elig.reindex(trade_dates).set_axis(fdates).astype("float32")
    liqpct = dvmed63.reindex(trade_dates).set_axis(fdates).rank(axis=1, pct=True).astype("float32")
    S["_liqpct"] = liqpct

    # ---- forward max-drawdown label (censoring-aware, close-to-close only) ----
    cshift = C.shift(-1)                       # cshift[t] = C[t+1]
    rev = cshift.iloc[::-1]
    fwd_min = rev.rolling(FWD_DAYS, min_periods=1).min().iloc[::-1]
    fwd_cnt = rev.notna().rolling(FWD_DAYS, min_periods=1).sum().iloc[::-1]
    dd_fwd = fwd_min / C - 1
    breach = (dd_fwd <= DD_THRESH).astype("float32")
    window_complete = fwd_cnt >= FWD_DAYS
    y = breach.where(window_complete | (breach == 1))   # NaN = incomplete window, no breach yet
    S["y_crash"] = y.reindex(trade_dates).set_axis(fdates).astype("float32")
    S["dd_fwd"] = dd_fwd.reindex(trade_dates).set_axis(fdates).astype("float32")
    S["fwd_window_days"] = fwd_cnt.reindex(trade_dates).set_axis(fdates).astype("float32")

    # ---- this market's own regime (breadth / equal-weight return) ----
    above = (C > sma200).where(C.notna() & sma200.notna()).astype("float32")
    breadth = above.mean(axis=1)
    ewret_m = R.mean(axis=1).fillna(0)
    ewidx_m = (1 + ewret_m).cumprod()
    mreg = pd.DataFrame({
        "market_breadth_200": breadth,
        "market_ew_r12m": ewidx_m / ewidx_m.shift(252) - 1,
    }).reindex(trade_dates).set_axis(fdates).astype("float32")

    # ---- global regime accumulators (summed across markets outside this function) ----
    contrib = pd.DataFrame({
        "above_sum": above.sum(axis=1), "above_n": above.notna().sum(axis=1),
        "ret_sum": R.sum(axis=1), "ret_n": R.notna().sum(axis=1),
    })

    long = pd.DataFrame({k: v.stack(dropna=False) for k, v in S.items()})
    long.index.names = ["fdate", "symbol"]
    long = long.reset_index()
    long = long[(long["_elig"] == 1) & (long["_liqpct"] >= LIQ_PCTL_FLOOR)]
    long = long.drop(columns=["_elig", "_liqpct"])
    long = long.merge(mreg, left_on="fdate", right_index=True, how="left")
    long["region"] = region
    return long, contrib


def load_universe_prices():
    uni = pd.read_csv(os.path.join(DATA, "universe.csv"))[["symbol", "region"]].drop_duplicates("symbol")
    regions = sorted(uni.region.dropna().unique())
    px = pd.read_parquet(os.path.join(DATA, "ohlcv.parquet"), columns=["symbol", "date", "close", "volume"])
    sym2region = uni.set_index("symbol").region
    return regions, px, sym2region


def phase1_panel():
    marker = os.path.join(STATE, "PANEL_DONE")
    out_path = os.path.join(CACHE, "panel.parquet")
    if os.path.exists(marker) and os.path.exists(out_path):
        log("panel cached, skipping phase 1")
        return

    regions, px, sym2region = load_universe_prices()
    log(f"universe: {len(sym2region)} symbols, {len(regions)} regions -> {list(regions)}")
    global_acc = None
    frames = []
    for region in regions:
        tag = region.replace(" ", "_").replace("/", "_")
        cache_f = os.path.join(CACHE, f"mkt_{tag}.parquet")
        acc_f = os.path.join(CACHE, f"acc_{tag}.parquet")
        if os.path.exists(cache_f) and os.path.exists(acc_f):
            frames.append(pd.read_parquet(cache_f))
            acc = pd.read_parquet(acc_f)
            progress("panel_build", region=region, status="cached", rows=len(frames[-1]))
        else:
            syms = set(sym2region[sym2region == region].index)
            long, acc = build_market(region, syms, px)
            if long is None:
                progress("panel_build", region=region, status="skipped_too_few")
                continue
            long.to_parquet(cache_f, index=False)
            acc.to_parquet(acc_f)
            frames.append(long)
            progress("panel_build", region=region, rows=len(long), status="done")
        global_acc = acc if global_acc is None else global_acc.add(acc, fill_value=0)

    panel = pd.concat(frames, ignore_index=True)
    del px

    global_acc = global_acc.sort_index()
    global_acc["breadth_200"] = global_acc.above_sum / global_acc.above_n
    ew_ret = (global_acc.ret_sum / global_acc.ret_n).fillna(0)
    ewidx = (1 + ew_ret).cumprod()
    global_acc["ew_r3m"] = ewidx / ewidx.shift(63) - 1
    global_acc["ew_r12m"] = ewidx / ewidx.shift(252) - 1
    global_acc["ew_vol3m"] = ew_ret.rolling(63).std() * np.sqrt(252.0)
    global_reg = global_acc[["breadth_200", "ew_r3m", "ew_r12m", "ew_vol3m"]].copy()

    bench = pd.read_parquet(os.path.join(DATA, "benchmarks.parquet"))
    vix = bench[bench.symbol == "^VIX"].set_index("date").close
    global_reg["vix"] = vix.reindex(global_reg.index, method="ffill").astype("float32")

    panel = panel.merge(global_reg, left_on="fdate", right_index=True, how="left")
    panel["vix_missing"] = panel.vix.isna().astype("float32")

    # cross-sectional ranks: momentum globally (currency-invariant), size within-market
    panel["cs_r12m"] = panel.groupby("fdate")["r_12m"].rank(pct=True).astype("float32")
    panel["cs_size"] = panel.groupby(["fdate", "region"])["log_dv"].rank(pct=True).astype("float32")

    csize = panel.groupby("fdate")["symbol"].transform("size")
    panel = panel[csize >= MIN_COHORT].copy()

    panel.to_parquet(out_path, index=False)
    open(marker, "w").write(pd.Timestamp.now().isoformat())
    progress("panel_done", rows=int(len(panel)), symbols=int(panel.symbol.nunique()),
              regions=int(panel.region.nunique()),
              date_range=[str(panel.fdate.min().date()), str(panel.fdate.max().date())],
              base_rate=round(float(panel.y_crash.mean()), 4),
              labeled_rows=int(panel.y_crash.notna().sum()),
              censored_dropped_rows=int(panel.y_crash.isna().sum()))


# ---------------------------------------------------------------------------------------
# shared eval helpers
# ---------------------------------------------------------------------------------------
def get_features(panel):
    return [c for c in panel.columns if c not in NON_FEATURE_COLS]

def prep(df, feats, med=None):
    X = df[feats].replace([np.inf, -np.inf], np.nan)   # defensive: a stray ratio-feature
        # inf (e.g. a division by a trailing window that is all-zero for a very thin name)
        # would otherwise crash sklearn; treat it as missing, same as any other gap
    med = X.median() if med is None else med
    return X.fillna(med), med

def ks_stat(y, p):
    fpr, tpr, _ = roc_curve(y, p)
    return float(np.max(tpr - fpr))

def prec_at_k(df, p, k_frac):
    d = pd.DataFrame({"y": df["y_crash"].values, "p": p, "fd": df["fdate"].values})
    def per_date(g):
        k = max(1, int(round(len(g) * k_frac)))
        return g.sort_values("p", ascending=False).head(k)["y"].mean()
    return float(d.groupby("fd").apply(per_date).mean())

def recall_at_k(df, p, k_frac):
    d = pd.DataFrame({"y": df["y_crash"].values, "p": p, "fd": df["fdate"].values})
    def per_date(g):
        pos = g["y"].sum()
        if pos == 0:
            return np.nan
        k = max(1, int(round(len(g) * k_frac)))
        top = g.sort_values("p", ascending=False).head(k)
        return top["y"].sum() / pos
    return float(d.groupby("fd").apply(per_date).mean(skipna=True))

def calib_deciles(y, p):
    d = pd.DataFrame({"y": np.asarray(y), "p": np.asarray(p)})
    d["dec"] = pd.qcut(d.p.rank(method="first"), 10, labels=False) + 1
    g = d.groupby("dec").agg(n=("y", "size"), pred_mean=("p", "mean"), real_freq=("y", "mean"))
    return json.loads(g.round(4).to_json(orient="index"))

def evaluate(df, p, label):
    y = df["y_crash"].values
    out = {
        "label": label, "n": int(len(y)), "base_rate": round(float(np.mean(y)), 4),
        "auc": round(float(roc_auc_score(y, p)), 4), "ks": round(ks_stat(y, p), 4),
        "pr_auc": round(float(average_precision_score(y, p)), 4),
        "precision_at5": round(prec_at_k(df, p, 0.05), 4),
        "precision_at10": round(prec_at_k(df, p, 0.10), 4),
        "precision_at20": round(prec_at_k(df, p, 0.20), 4),
        "recall_at5": round(recall_at_k(df, p, 0.05), 4),
        "recall_at10": round(recall_at_k(df, p, 0.10), 4),
        "recall_at20": round(recall_at_k(df, p, 0.20), 4),
        "calibration_deciles": calib_deciles(y, p),
    }
    py = {str(k): round(float(roc_auc_score(g["y_crash"], p[df["fyear"].values == k])), 4)
          for k, g in df.groupby("fyear") if g["y_crash"].nunique() > 1}
    pr = {str(k): round(float(roc_auc_score(g["y_crash"], p[df["region"].values == k])), 4)
          for k, g in df.groupby("region") if g["y_crash"].nunique() > 1 and len(g) >= 200}
    out["per_year_auc"] = py
    out["per_region_auc"] = pr
    return out


# ---------------------------------------------------------------------------------------
# PHASE 2 — rolling gate (honest out-of-time evaluation) + naive baseline
# ---------------------------------------------------------------------------------------
def phase2_gate():
    marker = os.path.join(STATE, "GATE_DONE")
    eval_path = os.path.join(ARTIFACTS, "gate_eval.json")
    if os.path.exists(marker) and os.path.exists(eval_path):
        log("gate eval cached, skipping phase 2")
        return json.load(open(eval_path))

    panel = pd.read_parquet(os.path.join(CACHE, "panel.parquet"))
    panel["fyear"] = panel["fdate"].dt.year
    FEATS = get_features(panel)
    T = panel["fdate"].max()
    matured = panel[panel["y_crash"].notna() & (panel["fdate"] <= T - pd.DateOffset(months=H_MONTHS))].copy()
    mdates = sorted(matured["fdate"].unique())
    gate_dates = mdates[-12:]
    gate_start = gate_dates[0]
    GATE = matured[matured["fdate"].isin(gate_dates)]
    GTRAIN = matured[matured["fdate"] <= gate_start - pd.DateOffset(months=H_MONTHS)]
    log(f"T={T.date()} matured cohorts={len(mdates)} gate={pd.Timestamp(gate_start).date()}.."
        f"{pd.Timestamp(gate_dates[-1]).date()} gtrain_rows={len(GTRAIN):,} gate_rows={len(GATE):,} "
        f"feats={len(FEATS)}")

    Xg, med_g = prep(GTRAIN, FEATS)
    mg = RandomForestClassifier(**CFG).fit(Xg, GTRAIN["y_crash"].values)
    pg = mg.predict_proba(prep(GATE, FEATS, med_g)[0])[:, 1]
    gate_eval = evaluate(GATE, pg, "model")

    base_p = GATE["rvol_12m"].fillna(GATE["rvol_12m"].median()).values
    base_eval = evaluate(GATE, base_p, "naive_vol_baseline")

    base_rate = gate_eval["base_rate"]
    gates = {
        "auc_ge_060": gate_eval["auc"] >= 0.60,
        "beats_vol_baseline_auc": gate_eval["auc"] > base_eval["auc"],
        "prec20_ge_2x_base": gate_eval["precision_at20"] >= 2 * base_rate,
    }
    gates["verdict"] = "PASS" if (gates["auc_ge_060"] and gates["prec20_ge_2x_base"]) else "FAIL"

    ev = {"target": "y_crash", "horizon_months": H_MONTHS, "score_date": str(T.date()),
          "n_features": len(FEATS), "features": FEATS,
          "gate_window": [str(pd.Timestamp(gate_start).date()), str(pd.Timestamp(gate_dates[-1]).date())],
          "gtrain_rows": int(len(GTRAIN)), "gate_rows": int(len(GATE)),
          "gate_eval": gate_eval, "baseline_eval": base_eval, "gates": gates}
    json.dump(ev, open(eval_path, "w"), indent=1)
    open(marker, "w").write(pd.Timestamp.now().isoformat())
    progress("gate_done", auc=gate_eval["auc"], baseline_auc=base_eval["auc"],
              prec20=gate_eval["precision_at20"], base_prec20=base_eval["precision_at20"],
              base_rate=base_rate, verdict=gates["verdict"])
    return ev


# ---------------------------------------------------------------------------------------
# PHASE 3 — final fit (rolling cutoff) + purged-OOF calibration + score today
# ---------------------------------------------------------------------------------------
def phase3_final_and_score():
    marker = os.path.join(STATE, "FINAL_DONE")
    if os.path.exists(marker) and os.path.exists(OUT_PARQUET):
        log("final model + scores cached, skipping phase 3")
        return

    panel = pd.read_parquet(os.path.join(CACHE, "panel.parquet"))
    panel["fyear"] = panel["fdate"].dt.year
    FEATS = get_features(panel)
    T = panel["fdate"].max()
    matured = panel[panel["y_crash"].notna() & (panel["fdate"] <= T - pd.DateOffset(months=H_MONTHS))].copy()

    Xf, med_f = prep(matured, FEATS)
    mf = RandomForestClassifier(**CFG).fit(Xf, matured["y_crash"].values)
    progress("final_fit_done", rows=int(len(matured)), positives=int(matured["y_crash"].sum()))

    yrs = sorted(matured["fyear"].unique())
    oof = np.full(len(matured), np.nan)
    for yr in yrs:
        va = (matured["fyear"] == yr).values
        lo = pd.Timestamp(f"{yr}-01-01") - pd.DateOffset(months=H_MONTHS)
        hi = pd.Timestamp(f"{yr}-12-31") + pd.DateOffset(months=H_MONTHS)
        tr = ~((matured["fdate"] >= lo) & (matured["fdate"] <= hi)).values
        if tr.sum() < 5000 or matured["y_crash"].values[va].sum() < 5:
            continue
        m = RandomForestClassifier(**CFG).fit(Xf[tr], matured["y_crash"].values[tr])
        oof[va] = m.predict_proba(Xf[va])[:, 1]
        progress("oof_fold_done", year=int(yr))

    ok = ~np.isnan(oof)
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1).fit(oof[ok], matured["y_crash"].values[ok])
    oof_cal = iso.predict(oof[ok])
    cal_curve = calib_deciles(matured["y_crash"].values[ok], oof_cal)
    oof_auc = round(float(roc_auc_score(matured["y_crash"].values[ok], oof[ok])), 4)
    oof_brier = round(float(brier_score_loss(matured["y_crash"].values[ok], oof_cal)), 5)

    bundle = {"model": mf, "calibrator": iso, "features": FEATS, "family": "rf",
              "target": "y_crash", "horizon_months": H_MONTHS, "train_medians": med_f,
              "fit_cutoff": str(matured["fdate"].max().date()), "score_date": str(T.date()),
              "config": CFG, "features_version": FEATURES_VERSION,
              "protocol": "rolling: final fit on all matured cohorts (fdate <= T-12m); "
                          "isotonic calibrator on purged year-block OOF (12m embargo each side)"}
    joblib.dump(bundle, os.path.join(ARTIFACTS, "model_v1.joblib"))
    json.dump({"oof_auc": oof_auc, "oof_brier_calibrated": oof_brier,
               "oof_calibration_deciles": cal_curve, "final_train_rows": int(len(matured)),
               "final_positives": int(matured["y_crash"].sum()),
               "fit_cutoff": bundle["fit_cutoff"], "score_date": bundle["score_date"]},
              open(os.path.join(ARTIFACTS, "final_calibration.json"), "w"), indent=1)
    progress("calibration_done", oof_auc=oof_auc, oof_brier=oof_brier)

    today = panel[panel["fdate"] == T].copy()
    Xt, _ = prep(today, FEATS, med_f)
    raw = mf.predict_proba(Xt)[:, 1]
    today["p_crash_raw"] = raw
    today["p_crash_12m"] = iso.predict(raw)
    today["asof"] = T
    today["features_version"] = FEATURES_VERSION
    today["rank_pct"] = today["p_crash_12m"].rank(pct=True).astype("float32")
    out_cols = ["symbol", "asof", "region", "p_crash_12m", "p_crash_raw", "rank_pct", "features_version"]
    out = today[out_cols].sort_values("p_crash_12m", ascending=False).reset_index(drop=True)
    out.to_parquet(OUT_PARQUET, index=False)
    open(marker, "w").write(pd.Timestamp.now().isoformat())
    progress("scored_done", n=int(len(out)), score_date=str(T.date()),
              mean_p=round(float(out["p_crash_12m"].mean()), 4),
              top5_symbols=list(out.symbol.head()))


def main():
    try:
        progress("start")
        phase1_panel()
        phase2_gate()
        phase3_final_and_score()
        progress("all_done")
        log("CRASH-ODDS MODEL — all phases complete")
    except Exception as e:
        progress("FAILED", error=str(e))
        traceback.print_exc()
        raise

if __name__ == "__main__":
    main()
