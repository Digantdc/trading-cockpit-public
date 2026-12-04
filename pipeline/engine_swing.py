"""Swing-entry quality metrics — one row per symbol, plus a backtested
composite Setup Score.

The score is a weighted blend of relative strength, trend quality, volume
accumulation, base tightness and pullback positioning. It is validated by
computing it daily over the past ~4 years across the whole universe and
measuring forward 10-session outcomes by score decile; the decile stats are
what the dashboard reports (honest pooled base rates, not assertions).
"""
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import common
import fetch_short_interest

# Empirically re-weighted (2026-07): momentum-style components (RS 1/3m, trend
# efficiency, volume accumulation, tight bases) tested FLAT over fwd-10-session
# outcomes; the monotonic edge is vol-expansion + pullback depth + long-term RS
# ("quality dip"). Re-measured on the ~1,200-name multi-market grid x 1000 days:
# decile 10 vs 1: up 56.9% vs 51.8%, median +1.03% vs +0.25%, exp_r 1.41 vs 1.13.
WEIGHTS = {"bbw_exp": 0.5, "pull_depth": 0.3, "rs6": 0.2}
BACKTEST_DAYS = 1000


def pivots(panel):
    close = pd.DataFrame({s: df["close"] for s, df in panel.items()})
    # drop thin calendar rows (e.g. an Asia-only session before the US day
    # closes) so cross-sectional ranks and "last bar" always align on days
    # when the bulk of the universe actually traded
    keep = close.notna().mean(axis=1) >= 0.4
    close = close[keep]
    high = pd.DataFrame({s: df["high"] for s, df in panel.items()})[keep]
    low = pd.DataFrame({s: df["low"] for s, df in panel.items()})[keep]
    vol = pd.DataFrame({s: df["volume"] for s, df in panel.items()})[keep]
    # the kept grid is the union of US+Asia calendars, so every symbol has NaN
    # holes on its home-market holidays and one hole kills every rolling
    # window/shift that spans it; bridge with a bounded ffill (limit stops
    # delisted names from resurrecting) and zero holiday volume (close.diff()==0
    # on filled bars, so up/down-day volume masks are unaffected)
    true_last = close.apply(lambda s: s.last_valid_index())
    close, high, low = close.ffill(limit=10), high.ffill(limit=10), low.ffill(limit=10)
    vol = vol.fillna(0)
    return close, high, low, vol, true_last


def atr_matrix(close, high, low, n=14):
    pc = close.shift(1)
    tr = np.maximum(high - low, np.maximum((high - pc).abs(), (low - pc).abs()))
    return tr.ewm(alpha=1.0 / n, adjust=False).mean()


def components(close, high, low, vol):
    """All component matrices, each 0-100, date x symbol."""
    xrank = lambda m: m.rank(axis=1, pct=True) * 100
    rs1 = xrank(close / close.shift(21) - 1)
    rs3 = xrank(close / close.shift(63) - 1)
    er = (close - close.shift(20)).abs() / close.diff().abs().rolling(20).sum()
    trend = xrank(er * np.sign(close - close.shift(20)))
    up = close.diff() > 0
    volacc = xrank(vol.where(up, 0).rolling(20).sum()
                   / vol.where(~up, 0).rolling(20).sum().replace(0, np.nan))
    bbw = (4 * close.rolling(20).std()) / close.rolling(20).mean()
    bbw_pct = bbw.rolling(252, min_periods=100).rank(pct=True) * 100
    atr_m = atr_matrix(close, high, low)
    pull_atr = (high.rolling(20).max() - close) / atr_m
    pull_depth = xrank(pull_atr.clip(0, 6))
    rs6 = xrank(close / close.shift(126) - 1)
    score = (WEIGHTS["bbw_exp"] * bbw_pct + WEIGHTS["pull_depth"] * pull_depth
             + WEIGHTS["rs6"] * rs6)
    return {"rs1": rs1, "rs3": rs3, "trend_er": er, "volacc_raw": vol.where(up, 0).rolling(20).sum()
            / vol.where(~up, 0).rolling(20).sum().replace(0, np.nan),
            "bbw_pctile": bbw_pct, "pull_atr": pull_atr, "atr_m": atr_m,
            "score": score}


def main():
    t0 = time.time()
    panel = common.load_panel()
    uni = common.load_universe()
    bench = common.load_benchmarks()
    si_map = fetch_short_interest.load()   # US-listed only; others stay null
    meta = common.load_meta()
    as_of = meta["as_of"]

    close, high, low, vol, true_last = pivots(panel)
    comp = components(close, high, low, vol)
    score = comp["score"]

    # ---------------- backtest the score by decile
    bt = score.tail(BACKTEST_DAYS + 11).iloc[:-11]  # need 10 fwd sessions + entry
    fwd_ret = (close.shift(-10) / close - 1) * 100
    fwd_max = high[::-1].rolling(10, min_periods=10).max()[::-1].shift(-1)
    fwd_min = low[::-1].rolling(10, min_periods=10).min()[::-1].shift(-1)
    mfe = (fwd_max - close) / comp["atr_m"]
    mae = (fwd_min - close) / comp["atr_m"]

    idx = bt.index
    flat = pd.DataFrame({
        "score": bt.values.ravel(),
        "ret": fwd_ret.loc[idx].values.ravel(),
        "mfe": mfe.loc[idx].values.ravel(),
        "mae": mae.loc[idx].values.ravel(),
    }).dropna(subset=["score", "ret"])
    flat["decile"] = pd.qcut(flat["score"], 10, labels=False) + 1
    dec = flat.groupby("decile").agg(
        n=("ret", "size"), up10=("ret", lambda s: (s > 0).mean() * 100),
        med_ret=("ret", "median"), mfe=("mfe", "median"), mae=("mae", "median"))
    dec["exp_r"] = dec["mfe"] / dec["mae"].abs()
    dec_edges = flat.groupby("decile")["score"].max().values
    print("score decile table (fwd 10 sessions, "
          f"{len(flat):,} obs over last {BACKTEST_DAYS} sessions):")
    print(dec.round(2).to_string())

    # ---------------- current rows
    spy = bench["SPY"]["close"]
    sector_etf_ret = {etf: float(b["close"].iloc[-1] / b["close"].iloc[-64] - 1) * 100
                      for etf, b in bench.items() if etf.startswith("XL")}
    ret126_all = (close.iloc[-1] / close.iloc[-127] - 1)
    rs6_rank = ret126_all.rank(pct=True) * 100

    sma50 = close.rolling(50).mean().iloc[-1]
    sma200 = close.rolling(200).mean().iloc[-1]

    rows = []
    stale_cut = close.index[-4]  # true last bar within 3 sessions, else skip
    for sym in close.columns:
        c = close[sym]
        if pd.isna(true_last[sym]) or true_last[sym] < stale_cut or c.dropna().shape[0] < 300:
            continue
        df = panel[sym]
        u = uni.loc[sym] if sym in uni.index else None
        sector = u["sector"] if u is not None else None
        etf = config.SECTOR_ETF.get(sector)
        ret63 = float(c.iloc[-1] / c.iloc[-64] - 1) * 100 if np.isfinite(c.iloc[-64]) else None
        rs_sector = (ret63 - sector_etf_ret[etf]) if (etf in sector_etf_ret and ret63 is not None) else None

        # gap follow-through, past 252 sessions
        o, pc = df["open"].tail(253), df["close"].shift(1).tail(253)
        gap = (o / pc - 1)
        gaps = gap[gap.abs() > 0.01].dropna()
        gf = None
        if len(gaps) >= 5:
            wins = 0
            cl = df["close"]
            for d, g in gaps.items():
                i = df.index.get_loc(d)
                if i + 3 >= len(df):
                    continue
                move = cl.iloc[i + 3] / pc.loc[d] - 1
                wins += (move > g) if g > 0 else (move < g)
            gf = wins / len(gaps) * 100

        # --- "is this name in play right now" (2026-08-15)
        # Deliberately DESCRIPTIVE, not gates. Measured over 4,608 picks
        # 2018-2026: a >5% gap on >2.5x volume inside the last 5 sessions raises
        # the +10%-touch rate (46.6% -> 50.4%) but moves mean alpha by +0.16pp
        # against a 2se of 2.42pp, i.e. nothing, while median alpha gets WORSE
        # (-0.96% -> -1.71%). A fresh gap means more travel in both directions,
        # not more edge — worth SEEING before you size, never worth screening on.
        # rvol5 is the only one of the family with a suggestive sign (top quartile
        # +1.55% mean alpha vs -0.19% bottom, diff +1.33pp on 2se 2.08pp — still
        # short of significance, so it stays a column too).
        v = df["volume"]
        v_base = v.shift(5).rolling(20).mean().iloc[-1]
        rvol5 = float(v.tail(5).mean() / v_base) if (v_base and v_base > 0) else None
        g5 = (df["open"] / df["close"].shift(1) - 1).tail(5) * 100
        rv_d = (v / v.rolling(20).mean().shift(1)).tail(5)
        ev = g5[(g5.abs() > 5) & (rv_d > 2.5)]
        gap5d = float(ev.iloc[ev.abs().values.argmax()]) if len(ev) else None

        obv_s = common.obv(df["close"], df["volume"]).tail(20)
        x = np.arange(len(obv_s))
        obv_slope = float(np.polyfit(x, obv_s.values, 1)[0] / max(df["volume"].tail(20).mean(), 1))

        s_now = float(score[sym].iloc[-1]) if np.isfinite(score[sym].iloc[-1]) else None
        decile = int(np.searchsorted(dec_edges, s_now) + 1) if s_now is not None else None
        decile = min(decile, 10) if decile else None

        pull_now = float(comp["pull_atr"][sym].iloc[-1])
        rs1_now = float(comp["rs1"][sym].iloc[-1])
        rs3_now = float(comp["rs3"][sym].iloc[-1])
        bbwp_now = float(comp["bbw_pctile"][sym].iloc[-1])
        er_now = float(comp["trend_er"][sym].iloc[-1])
        va_now = float(comp["volacc_raw"][sym].iloc[-1]) if np.isfinite(comp["volacc_raw"][sym].iloc[-1]) else None
        c_now, s50, s200 = float(c.iloc[-1]), float(sma50[sym]), float(sma200[sym])

        if pull_now < 1 and rs3_now > 70 and bbwp_now < 40:
            setup = "breakout_ready"
        elif rs3_now > 60 and 2 <= pull_now <= 5 and c_now > s50 and (va_now or 0) > 1:
            setup = "pullback_buy"
        elif bbwp_now < 15 and er_now < 0.25:
            setup = "coiled_base"
        elif rs1_now < 15 and rs6_rank[sym] > 50 and c_now < s50 and c_now > s200:
            setup = "oversold_reversal"
        else:
            setup = "none"

        avv, avval = common.avg_vol_val(df, sym=sym)

        # Short interest. Days-to-cover uses this engine's own ADV20 so the
        # denominator matches every other volume figure on the row. Both
        # measures are shown: dtc has the longer validated record, si_pct is
        # stronger in the recent sample and is the number people quote.
        si = si_map.get(sym)
        si_pct = si_dtc = si_chg = None
        si_date = None
        if si is not None:
            si_date = si.settle
            if si.shares_out and si.shares_out > 0:
                si_pct = si.si / si.shares_out * 100
            if avv and avv > 0:
                si_dtc = si.si / avv
            if si.si_prev and si.si_prev > 0:
                si_chg = (si.si / si.si_prev - 1) * 100

        d = dec.loc[decile] if decile in dec.index else None
        rows.append({
            "symbol": sym,
            "name": u["name"] if u is not None else sym,
            "sector": sector,
            "close": common.rnd(c_now),
            "avg_vol20": common.rnd(avv, 0), "avg_val20": common.rnd(avval, 0),
            "days_to_earnings": common.days_to_earnings(uni, sym, as_of),
            "rs_1m": common.rnd(rs1_now, 0), "rs_3m": common.rnd(rs3_now, 0),
            "rs_6m": common.rnd(float(rs6_rank[sym]), 0),
            "rs_sector": common.rnd(rs_sector, 1),
            "trend_eff": common.rnd(er_now),
            "pullback_atr": common.rnd(pull_now, 1),
            "bbw_pctile": common.rnd(bbwp_now, 0),
            "vol_accum": common.rnd(va_now),
            "obv_slope": common.rnd(obv_slope, 3),
            "gap_follow": common.rnd(gf, 0),
            "rvol5": common.rnd(rvol5, 2),
            "gap5d": common.rnd(gap5d, 1),
            "atr_pct": common.rnd(float(comp["atr_m"][sym].iloc[-1]) / c_now * 100, 1),
            "si_pct": common.rnd(si_pct, 2),
            "si_dtc": common.rnd(si_dtc, 1),
            "si_chg": common.rnd(si_chg, 1),
            "si_date": si_date,
            "setup": setup,
            "score": common.rnd(s_now, 1),
            "score_hold10": common.rnd(float(d["exp_r"]), 2) if d is not None else None,
            "score_up10": common.rnd(float(d["up10"]), 1) if d is not None else None,
            "score_exp10": common.rnd(float(d["med_ret"]), 2) if d is not None else None,
        })
        # present-or-absent, like rotation.json: fetch_today_tv's earnings guard
        # flags a few hundred of 15k rows, and isNil() reads a missing key as null
        if common.earnings_estimated(uni, sym):
            rows[-1]["earn_est"] = True

    method = (
        "Entry-readiness metrics for every name in the multi-market universe (not signal-gated). RS 1/3/6M = return "
        "percentile vs the full universe; Sector RS = 3M return minus the sector ETF's. Trend Eff "
        "= Kaufman efficiency ratio (20d). Pullback = distance below the 20-day high in ATRs. "
        "BBW%ile = Bollinger-band width vs own 1y (low = coiled). VolAcc = 20d up-day/down-day "
        "volume. GapFollow = % of past-1y >1% gaps that kept going over 3 sessions. Setup tags: "
        "breakout_ready (pullback<1 ATR, RS3M>70, BBW%<40), pullback_buy (RS3M>60, 2-5 ATR "
        "pullback, >SMA50, VolAcc>1), coiled_base (BBW%<15, TrendEff<0.25), oversold_reversal "
        "(RS1M<15, RS6M>50, between SMA200 and SMA50). Score = 50% BBW-expansion percentile + "
        "30% pullback-depth rank + 20% 6M RS — weights chosen empirically: momentum components "
        "(RS 1-3M, trend efficiency, volume accumulation, tight bases) tested FLAT over forward "
        "10-session outcomes, while vol-expansion + deep pullback + intact long-term RS was "
        "monotonic (decile 10 vs 1: up 56.9% vs 51.8%, median +1.03% vs +0.25%, exp_r 1.41 vs "
        "1.13). SI% = shares sold short as a % of shares outstanding; DTC = short shares / "
        "ADV20 (\"days to cover\"); SIchg = change vs the prior period. FINRA, US-listed only, "
        "published ~8 business days after the settlement date shown. Measured on this universe "
        "(2021-2026, 270,867 observations, entering on the PUBLICATION date so the lag is paid): "
        "the highest days-to-cover decile ran -1.33% 21-session alpha vs SPY and the lowest "
        "-0.15%, monotonic across all ten deciles, D10-D1 t = -11.2, and it holds out of sample "
        "(2024-26 t = -5.3) and among >$50M/day names (t = -16.3). Read it as a headwind on a "
        "long, NOT as a squeeze setup - top-decile names beat SPY only 42.4% of the time vs "
        "45.9% for the rest. SIchg is shown for context but does NOT predict (t = -1.1): only "
        "the level carries information. Staleness is tolerable because DTC autocorrelates 0.976 "
        "period-to-period. On this dashboard's own watchlist names the effect was NOT "
        "significant (t = -1.2) - it is a broad-tape filter, not a watchlist signal. "
        "Score R/Up%/Exp are the measured stats of the stock's CURRENT score decile over "
        "the last 4 years x ~1,200 multi-market names (in-sample, survivorship-biased). Not "
        "investment advice."
    )
    common.write_json(config.WEB_DATA_DIR / "swing.json", rows, method, as_of)
    tags = pd.Series([r["setup"] for r in rows]).value_counts()
    print("setup tags:", tags.to_dict())
    top = sorted(rows, key=lambda r: -(r["score"] or 0))[:10]
    print("top-10 by score:", [(r["symbol"], r["score"], r["setup"]) for r in top])
    print(f"runtime {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
