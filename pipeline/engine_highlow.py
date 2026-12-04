"""Prior 100d / 250d / all-time high-low retest scanner.

Event: close enters ±1 ATR of a prior extreme (level frozen 10 sessions back)
after being >1 ATR away; approach = the side the prior out-of-band close sat on
(from above / from below). Label (what Strength predicts): the level breaking —
at a prior high, a close ≥ level + 0.5 ATR within 10 sessions; at a prior low,
a close ≤ level − 0.5 ATR (a BREAKDOWN, i.e. bearish). Strength = per-direction
logistic models over the full event history — a single shared model was
anti-calibrated on lows (one dist_atr weight cannot serve both directions, and
approach side carries first-order signal). Pool = raw base rate for duration ×
direction × kind × regime, EB-blended with the stock's own record.
up10/up20/exp20 = measured forward drift of the duration × direction × approach
bucket (region-aware when the region bucket has ≥100 events, else global).
"""
import datetime as dt
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import common

LEVELS = [("100d", 100), ("250d", 250), ("ath", None)]

# per-direction models: is_high dropped (constant within a direction),
# from_above added (approach side — the anti-calibration fix)
FEATURES = ["dur_250d", "dur_ath", "from_above", "is_retest", "reg_risk_on",
            "reg_risk_off", "rvol", "touches", "range10_atr", "vol_vs_60d", "dist_atr"]
FEATURE_LABELS = {
    "dur_250d": "250d duration", "dur_ath": "ATH duration",
    "from_above": "Approached from above",
    "is_retest": "Retest (vs first test)", "reg_risk_on": "Market regime (risk-on)",
    "reg_risk_off": "Market regime (risk-off)", "rvol": "Relative volume",
    "touches": "Prior touches", "range10_atr": "10-bar range (ATRs)",
    "vol_vs_60d": "Volatility vs 60d ago", "dist_atr": "Distance to level (ATRs)",
}

DRIFT_MIN_REGION = 100   # min events for the region-specific drift bucket

# Coefficient audit trail (M-012): one line per direction per run. Both models
# are re-fitted every run, so this file is the only record of which weights
# scored which day. Lives under models/ (tracked), not data/ (git-ignored).
COEF_HISTORY = config.ROOT / "models" / "M-012" / "coef_history.jsonl"


def fit_record(direction, scaler, clf, yd, te, p_hold, auc, cutoff) -> dict:
    """The full production specification of one direction's model + its holdout.

    Scaler mean/scale are persisted with the weights because the production
    model scores StandardScaler-transformed features: coefficients alone cannot
    reproduce a Strength. Holdout AUC/Brier describe the train-only copy on the
    last 548 days (already predicted above), NOT the full-data refit that
    scores today's rows. The version is data date + sha256 of the spec.
    """
    spec = {"intercept": round(float(clf.intercept_[0]), 6),
            "coef": {f: round(float(c), 6) for f, c in zip(FEATURES, clf.coef_[0])},
            "scaler_mean": {f: round(float(m), 6) for f, m in zip(FEATURES, scaler.mean_)},
            "scaler_scale": {f: round(float(s), 6) for f, s in zip(FEATURES, scaler.scale_)}}
    sha = hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:12]
    yh = yd[te].astype(float)
    return {"direction": direction, "sha": sha,
            "n_events": int(len(yd)), "n_holdout": int(te.sum()),
            "holdout_from": str(pd.Timestamp(cutoff).date()),
            "base_rate": round(float(yd.mean()), 4),
            "holdout_auc": round(float(auc), 4),
            "holdout_brier": round(float(np.mean((p_hold - yh) ** 2)), 4),
            **spec}


def append_coef_history(fits: dict, as_of: str, n_labeled: int) -> None:
    """One line per direction -> models/M-012/coef_history.jsonl. Never fails the run."""
    run_at = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    try:
        COEF_HISTORY.parent.mkdir(parents=True, exist_ok=True)
        with COEF_HISTORY.open("a") as fh:
            for rec in fits.values():
                fh.write(json.dumps({"run_at": run_at, "as_of": str(as_of)[:10],
                                     "n_labeled_total": n_labeled, **rec},
                                    separators=(",", ":")) + "\n")
    except OSError as e:
        print(f"WARN: could not append {COEF_HISTORY.name} ({e})")


def fwd_extreme(s: pd.Series, h: int, kind: str) -> pd.Series:
    """Max/min of the NEXT h values (excluding today)."""
    rev = s[::-1]
    roll = rev.rolling(h, min_periods=h)
    out = (roll.max() if kind == "max" else roll.min())[::-1].shift(-1)
    return out


def feat_frame(d: pd.DataFrame) -> pd.DataFrame:
    """Model feature matrix for a frame of events (same clips as scoring)."""
    return pd.DataFrame({
        "dur_250d": (d["dur"] == "250d").astype(float),
        "dur_ath": (d["dur"] == "ath").astype(float),
        "from_above": d["from_above"].astype(float),
        "is_retest": (d["retest_kind"] == "retest").astype(float),
        "reg_risk_on": (d["regime"] == "risk_on").astype(float),
        "reg_risk_off": (d["regime"] == "risk_off").astype(float),
        "rvol": d["rvol"].clip(0, 5),
        "touches": d["touches"].clip(0, 20).astype(float),
        "range10_atr": d["range10_atr"].fillna(d["range10_atr"].median()).clip(0, 20),
        "vol_vs_60d": d["vol_vs_60d"].clip(0.2, 5),
        "dist_atr": d["dist_atr"].clip(-1, 1),
    })[FEATURES]


def ma_snapshot(df: pd.DataFrame) -> dict:
    """Last-bar values of the major MAs used for the near_ma tag."""
    c = df["close"]
    return {"EMA8": common.ema(c, 8).iloc[-1], "EMA21": common.ema(c, 21).iloc[-1],
            "EMA50": common.ema(c, 50).iloc[-1], "SMA100": common.sma(c, 100).iloc[-1],
            "SMA200": common.sma(c, 200).iloc[-1]}


def nearest_ma(mas: dict, level: float, tol: float):
    """Name of the MA closest to `level` and within ±tol of it, else None."""
    if not (np.isfinite(tol) and tol > 0):
        return None
    best, best_d = None, tol
    for name, v in mas.items():
        if np.isfinite(v) and abs(float(v) - level) <= best_d:
            best, best_d = name, abs(float(v) - level)
    return best


def scan():
    t0 = time.time()
    panel = common.load_panel()
    uni = common.load_universe()
    meta = common.load_meta()
    as_of = meta["as_of"]
    regime_df = common.build_regime()
    cur_regime = common.regime_on(regime_df, pd.Timestamp(as_of))

    events = []
    for sym, df in panel.items():
        n = len(df)
        if n < 300:
            continue
        close, high, low, vol = df["close"], df["high"], df["low"], df["volume"]
        atr_s = common.atr(df)
        rvol_s = common.rvol(vol)
        reg_s = regime_df["regime"].reindex(df.index, method="ffill").fillna("neutral")
        range10 = (high.rolling(10).max() - low.rolling(10).min()) / atr_s
        vol60 = atr_s / atr_s.shift(60)
        fwd_max10 = fwd_extreme(close, 10, "max")
        fwd_min10 = fwd_extreme(close, 10, "min")
        prev_c = close.shift(1)                          # approach side: prior close
        c10, c20 = close.shift(-10), close.shift(-20)    # forward closes for drift pools

        for dur, win in LEVELS:
            hi_lvl = (high.shift(10).cummax() if win is None
                      else high.shift(10).rolling(win).max())
            lo_lvl = (low.shift(10).cummin() if win is None
                      else low.shift(10).rolling(win).min())
            for direction, lvl in (("high", hi_lvl), ("low", lo_lvl)):
                # skip ATH rows where the "prior ATH" duplicates the 250d level info:
                # keep all; dedup happens in active-row selection
                dist = (close - lvl) / atr_s
                in_band = dist.abs() <= 1.0
                was_out = (~in_band).shift(1, fill_value=True)
                mask = (in_band & was_out).values
                idxs = np.where(mask)[0]
                if len(idxs) == 0:
                    continue
                touch_no = np.zeros(len(idxs))
                # touches counted per level regime: reset when the level changes >0.1%
                lv = lvl.values
                cnt, last_lv = 0, np.nan
                touch_count = {}
                for j, i in enumerate(idxs):
                    key = round(float(lv[i]), 2) if np.isfinite(lv[i]) else None
                    if key is None:
                        touch_no[j] = 0
                        continue
                    c0 = touch_count.get(key, 0)
                    touch_no[j] = c0
                    touch_count[key] = c0 + 1
                for j, i in enumerate(idxs):
                    if not (np.isfinite(lv[i]) and np.isfinite(atr_s.iloc[i]) and atr_s.iloc[i] > 0):
                        continue
                    if direction == "high":
                        lab = fwd_max10.iloc[i] >= lv[i] + 0.5 * atr_s.iloc[i] if np.isfinite(fwd_max10.iloc[i]) else None
                    else:
                        lab = fwd_min10.iloc[i] <= lv[i] - 0.5 * atr_s.iloc[i] if np.isfinite(fwd_min10.iloc[i]) else None
                    c_i = float(close.iloc[i])
                    events.append({
                        "symbol": sym, "i": i, "last": i >= n - 2, "is_last_bar": i == n - 1,
                        "date": df.index[i], "dur": dur, "direction": direction,
                        "level_price": float(lv[i]), "dist_atr": float(dist.iloc[i]),
                        "from_above": bool(prev_c.iloc[i] > lv[i]) if np.isfinite(prev_c.iloc[i])
                                      else bool(dist.iloc[i] > 0),
                        "touches": int(touch_no[j]),
                        "retest_kind": "test" if touch_no[j] == 0 else "retest",
                        "regime": reg_s.iloc[i],
                        "rvol": float(rvol_s.iloc[i]) if np.isfinite(rvol_s.iloc[i]) else 1.0,
                        "range10_atr": float(range10.iloc[i]) if np.isfinite(range10.iloc[i]) else np.nan,
                        "vol_vs_60d": float(vol60.iloc[i]) if np.isfinite(vol60.iloc[i]) else 1.0,
                        "label": lab,
                        "fwd_up10": float(c10.iloc[i] > c_i) if np.isfinite(c10.iloc[i]) else np.nan,
                        "fwd_up20": float(c20.iloc[i] > c_i) if np.isfinite(c20.iloc[i]) else np.nan,
                        "fwd_ret20": float(c20.iloc[i] / c_i - 1) * 100
                                     if np.isfinite(c20.iloc[i]) and c_i > 0 else np.nan,
                    })

    evdf = pd.DataFrame(events)
    rg = uni["region"].map(lambda r: "US" if r == "US" else "nonUS")
    evdf["region_group"] = evdf["symbol"].map(rg).fillna("nonUS")
    evdf["approach"] = np.where(evdf["from_above"], "above", "below")
    print(f"events: {len(evdf):,} ({time.time()-t0:.0f}s)")

    # ---- per-direction logistic models on labeled history
    hist = evdf[(~evdf["last"]) & evdf["label"].notna()].copy()
    hist["label"] = hist["label"].astype(bool)
    n_labeled = len(hist)
    if len(hist) > 200_000:
        hist = hist.sample(200_000, random_state=7).sort_index()

    # audit trail: break rate by direction × approach (why from_above is in the model)
    side = hist.groupby(["direction", "approach"])["label"].agg(["mean", "size"])
    print("break rate by direction × approach:")
    for (d, a), r in side.iterrows():
        print(f"  {d:>4s} from {a:>5s}: {r['mean']*100:5.1f}%  (n={int(r['size']):,})")

    cutoff = hist["date"].max() - pd.Timedelta(days=548)   # ~18-month calibration holdout
    models, aucs, fits = {}, {}, {}
    for direction in ("high", "low"):
        sub = hist[hist["direction"] == direction]
        Xd, yd = feat_frame(sub), sub["label"].values
        te = (sub["date"] >= cutoff).values
        scaler = StandardScaler().fit(Xd[~te])
        clf = LogisticRegression(max_iter=1000).fit(scaler.transform(Xd[~te]), yd[~te])
        p = clf.predict_proba(scaler.transform(Xd[te]))[:, 1]
        aucs[direction] = roc_auc_score(yd[te], p)
        clf_full = LogisticRegression(max_iter=1000).fit(scaler.transform(Xd), yd)
        models[direction] = (scaler, clf_full)
        fits[direction] = fit_record(direction, scaler, clf_full, yd, te, p,
                                     aucs[direction], cutoff)
        # holdout calibration by predicted tercile — lows must be monotonic
        terc = pd.qcut(p, 3, labels=False, duplicates="drop")
        cal = pd.DataFrame({"pred": p * 100, "real": yd[te] * 100.0}).groupby(terc).mean()
        cal_str = " | ".join(f"{r.pred:.1f}->{r.real:.1f}" for r in cal.itertuples())
        print(f"{direction}s: holdout AUC {aucs[direction]:.3f}, base {yd.mean()*100:.1f}%, "
              f"n={len(yd):,} (holdout {int(te.sum()):,}); calib terciles pred->real: {cal_str}")
        coefs = dict(zip(FEATURES, clf_full.coef_[0]))
        print("  coefs:", " · ".join(f"{FEATURE_LABELS[f]} {coefs[f]:+.2f}"
                                     for f in sorted(coefs, key=lambda f: -abs(coefs[f]))))

    append_coef_history(fits, as_of, n_labeled)

    # ---- pools (break base rates for pool_rate / hold10_regime)
    pool = hist.groupby(["dur", "direction", "retest_kind", "regime"])["label"].agg(["mean", "size"])
    pool_nr = hist.groupby(["dur", "direction", "retest_kind"])["label"].agg(["mean", "size"])
    own = hist.groupby(["symbol", "dur", "direction"])["label"].agg(["sum", "count"])

    # ---- measured drift pools (duration × direction × approach), region-aware:
    # US/nonUS bucket when it has ≥100 events, else the global bucket
    drift = evdf[(~evdf["last"]) & np.isfinite(evdf["fwd_ret20"])]
    agg = dict(up10=("fwd_up10", "mean"), up20=("fwd_up20", "mean"),
               exp20=("fwd_ret20", "median"), n=("fwd_ret20", "size"))
    drift_g = drift.groupby(["dur", "direction", "approach"]).agg(**agg)
    drift_r = drift.groupby(["region_group", "dur", "direction", "approach"]).agg(**agg)

    # ---- active rows (event in last 2 sessions), dedup: prefer ath > 250d > 100d per (sym, direction, ~level)
    act = evdf[evdf["last"]].copy()
    rows = []
    rank = {"ath": 0, "250d": 1, "100d": 2}
    act = act.sort_values(by="dur", key=lambda s: s.map(rank))
    seen = set()
    snap = {}   # per-symbol last-bar MA values, ATR and dominant swing
    for _, ev in act.iterrows():
        sym = ev["symbol"]
        key = (sym, ev["direction"], round(ev["level_price"], 1))
        if key in seen:
            continue
        seen.add(key)
        scaler_d, clf_d = models[ev["direction"]]
        z = scaler_d.transform(pd.DataFrame([{
            "dur_250d": float(ev["dur"] == "250d"), "dur_ath": float(ev["dur"] == "ath"),
            "from_above": float(ev["from_above"]),
            "is_retest": float(ev["retest_kind"] == "retest"),
            "reg_risk_on": float(ev["regime"] == "risk_on"),
            "reg_risk_off": float(ev["regime"] == "risk_off"),
            "rvol": min(ev["rvol"], 5), "touches": float(min(ev["touches"], 20)),
            "range10_atr": min(ev["range10_atr"], 20) if np.isfinite(ev["range10_atr"]) else 5.0,
            "vol_vs_60d": min(max(ev["vol_vs_60d"], 0.2), 5),
            "dist_atr": float(np.clip(ev["dist_atr"], -1, 1)),
        }])[FEATURES])
        strength = float(clf_d.predict_proba(z)[0, 1] * 100)
        contribs = sorted(zip(FEATURES, (clf_d.coef_[0] * z[0])),
                          key=lambda t: -abs(t[1]))[:3]
        try:
            pr = pool.loc[(ev["dur"], ev["direction"], ev["retest_kind"], cur_regime)]
        except KeyError:
            pr = None
        base = pool_nr.loc[(ev["dur"], ev["direction"], ev["retest_kind"])]
        k, cnt = own.loc[(sym, ev["dur"], ev["direction"])] if (sym, ev["dur"], ev["direction"]) in own.index else (0, 0)
        gkey = (ev["dur"], ev["direction"], ev["approach"])
        rkey = (ev["region_group"],) + gkey
        if rkey in drift_r.index and drift_r.loc[rkey, "n"] >= DRIFT_MIN_REGION:
            dr = drift_r.loc[rkey]
        else:
            dr = drift_g.loc[gkey] if gkey in drift_g.index else None
        if sym not in snap:
            dfp = panel[sym]
            snap[sym] = (ma_snapshot(dfp), float(common.atr(dfp).iloc[-1]),
                         common.dominant_swing(dfp))
        mas, atr_last, sw = snap[sym]
        u = uni.loc[sym] if sym in uni.index else None
        avv, avval = common.avg_vol_val(panel[sym], sym=sym)
        rows.append({
            "symbol": sym,
            "name": u["name"] if u is not None else sym,
            "sector": u["sector"] if u is not None else None,
            "close": common.rnd(panel[sym]["close"].iloc[-1]),
            "avg_vol20": common.rnd(avv, 0), "avg_val20": common.rnd(avval, 0),
            "days_to_earnings": common.days_to_earnings(uni, sym, as_of),
            "level_type": f"{ev['dur']}_{ev['direction']}",
            "level_price": common.rnd(ev["level_price"]),
            "dist_atr": common.rnd(ev["dist_atr"]),
            "approach": ev["approach"],
            "retest_kind": ev["retest_kind"],
            "rvol": common.rnd(ev["rvol"]),
            "touches": int(ev["touches"]),
            "strength": common.rnd(strength, 1),
            "pool_rate": common.rnd(common.eb_blend(k, cnt, base["mean"] * 100), 1),
            "hold10_regime": common.rnd(common.eb_blend(k, cnt, pr["mean"] * 100), 1) if pr is not None and pr["size"] >= 30 else None,
            "up10": common.rnd(dr["up10"] * 100, 1) if dr is not None else None,
            "up20": common.rnd(dr["up20"] * 100, 1) if dr is not None else None,
            "exp20": common.rnd(dr["exp20"], 1) if dr is not None else None,
            "near_ma": nearest_ma(mas, float(ev["level_price"]), atr_last),
            "swing_dir": sw["direction"] if sw else None,
            "swing_age_d": int(sw["age_d"]) if sw else None,
            "top_drivers": [{"feature": FEATURE_LABELS[f], "contrib": common.rnd(v)}
                            for f, v in contribs],
            "regime": cur_regime,
        })

    method = (
        "A test = close entering ±1 ATR of a prior 100-day, 250-day or all-time high/low (level "
        "frozen 10 sessions back) after being >1 ATR away; Approach = the side the stock came "
        "from (from above = price was beyond the level before entering the band — at a high "
        "usually mechanical momentum, at a low a true support test). Strength = per-direction "
        "logistic-model probability that the level BREAKS within 10 sessions (a close ≥0.5 ATR "
        f"beyond it), trained on {len(hist):,} events incl. approach side (holdout AUC highs "
        f"{aucs['high']:.2f}, lows {aucs['low']:.2f}): at a high a break is a bullish breakout, "
        "but at a LOW it is a bearish BREAKDOWN — high strength on a low-test is a warning, not "
        "an attraction. Up10/Up20 = share of similar historical events (duration × direction × "
        "approach; the US/non-US bucket when it holds ≥100 events, else global) whose close was "
        "higher 10/20 sessions later, and Exp20 = that bucket's median 20-session return. Pool = "
        "raw break base rate for duration × direction × test/retest, EB-blended with the stock's "
        "own record (M=20); Regime% restricts that pool to the current market regime. All rates "
        "are in-sample and survivorship-biased; not investment advice."
    )
    for r in rows:
        for k2 in ("strength", "pool_rate", "hold10_regime", "up10", "up20"):
            assert r[k2] is None or 0 <= r[k2] <= 100
    # latest fit summary next to as_of/method. Deliberately NOT under "meta":
    # app.js hydrateMeta() reads a top-level meta as a per-symbol table.
    fit = {"as_of": str(as_of)[:10], "n_labeled_total": n_labeled,
           "history": "models/M-012/coef_history.jsonl",
           **{d: {k: v for k, v in r.items() if k not in ("scaler_mean", "scaler_scale")}
              for d, r in fits.items()}}
    common.write_json(config.WEB_DATA_DIR / "highlow.json", rows, method, as_of,
                      extra={"fit": fit})
    print(f"active rows: {len(rows)}")
    if rows:
        rdf = pd.DataFrame(rows)
        print(rdf.groupby("level_type").size())
        print("approach:", rdf["approach"].value_counts().to_dict(),
              "| swing_dir:", rdf["swing_dir"].value_counts(dropna=False).to_dict(),
              "| near_ma non-null:", int(rdf["near_ma"].notna().sum()))
    print(f"runtime {time.time()-t0:.0f}s")


if __name__ == "__main__":
    scan()
