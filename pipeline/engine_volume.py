"""Volume Climax scanner — HVQ / HVY / HVE record-volume bars.

Event: a daily bar whose volume beats every prior day in the quarter window
(the base tier HVQ). Using the current bar EXCLUDED from every prior window
(`.shift(1)`):

    qmax = volume.rolling(63).max().shift(1)      # prior-quarter max
    ymax = volume.rolling(252).max().shift(1)     # prior-year max
    emax = volume.shift(1).expanding().max()      # prior all-time max

A bar is an event when `volume >= qmax`. Its tier (highest reached):
  HVE  volume >= emax (all-time record; only if the symbol has >=400 bars)
  HVY  else if volume >= ymax
  HVQ  else

One row is emitted per event whose event_date falls in the trailing 252
sessions of `as_of` (a symbol may produce several rows). Each row carries the
event's price/MA context and an empirical forward base-rate layer pooled over
the FULL event history (every event ever), then attached back to the active
trailing-12m rows — same structure as engine_highlow.py.
"""
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import common

ACTIVE_WIN = 252          # trailing sessions that become rows (~12 months)
MO_WINDOWS = [(3, 63), (6, 126), (9, 189), (12, 252)]
MA_SPECS = [
    ("EMA8", "ema", 8), ("EMA21", "ema", 21), ("EMA50", "ema", 50),
    ("SMA100", "sma", 100), ("SMA200", "sma", 200),
]
MIN_BARS = 300
HVE_MIN_BARS = 400
POOL_SAMPLE = 200_000     # cap history used for pooling (like highlow)
REGION_EXP_MIN = 30       # min region-bucket events before trusting its own median move


def _bar_type(chg_pct: float, close_loc: float) -> str:
    if chg_pct > 0 and close_loc >= 0.6:
        return "accum"
    if chg_pct < 0 and close_loc <= 0.4:
        return "distrib"
    return "neutral"


def _near_ma(event_close: float, ma_vals: dict, atr_val: float):
    """Nearest MA within +/-1 ATR of the event close. Returns (name, dist_atr)."""
    if not np.isfinite(atr_val) or atr_val <= 0 or not np.isfinite(event_close):
        return None, None
    best_name, best_dist = None, None
    for name, mv in ma_vals.items():
        if mv is None or not np.isfinite(mv):
            continue
        dist = (event_close - mv) / atr_val
        if abs(dist) <= 1.0 and (best_dist is None or abs(dist) < abs(best_dist)):
            best_name, best_dist = name, dist
    return best_name, best_dist


def scan():
    t0 = time.time()
    panel = common.load_panel()
    uni = common.load_universe()
    reg_map = uni["region"].where(uni["region"].notna(), None).to_dict()
    meta = common.load_meta()
    as_of = meta["as_of"]
    regime_df = common.build_regime()

    events = []          # every event ever (full history), for pooling
    active_raw = []      # trailing-12m events -> become rows

    for sym, df in panel.items():
        n = len(df)
        if n < MIN_BARS:
            continue
        openp, high, low, close, vol = (
            df["open"], df["high"], df["low"], df["close"], df["volume"])
        fwd = common.FwdOutcomes(df, (10, 20))   # see common.FwdOutcomes

        # rolling prior-window maxima (current bar excluded via shift)
        qmax = vol.rolling(63).max().shift(1)
        ymax = vol.rolling(252).max().shift(1)
        emax = vol.shift(1).expanding().max()

        # a bar must have positive volume to be a record
        is_event = (vol > 0) & (vol >= qmax)
        idxs = np.where(is_event.values)[0]
        if len(idxs) == 0:
            continue

        # shared per-bar series (compute once)
        atr_s = common.atr(df)
        rvol_s = common.rvol(vol, 20)
        prior_close = close.shift(1)
        chg_s = (close / prior_close - 1.0) * 100.0
        gap_s = (openp / prior_close - 1.0) * 100.0
        rng = (high - low)
        close_loc_s = ((close - low) / rng).where(rng > 0, np.nan)

        ma_series = {}
        for name, kind, span in MA_SPECS:
            ma_series[name] = (common.sma(close, span) if kind == "sma"
                               else common.ema(close, span))
        sma200 = ma_series["SMA200"]
        sma200_slope_up = sma200 > sma200.shift(20)

        roll_low252 = low.rolling(252, min_periods=20).min()
        roll_high252 = high.rolling(252, min_periods=20).max()

        reg_s = regime_df["regime"].reindex(df.index, method="ffill").fillna("neutral")

        allow_hve = n >= HVE_MIN_BARS
        vv, ev_arr = vol.values, vol.values
        qv, yv, ev_max = qmax.values, ymax.values, emax.values

        for i in idxs:
            v = vv[i]
            # tier (highest reached)
            if allow_hve and np.isfinite(ev_max[i]) and v >= ev_max[i]:
                tier = "HVE"
            elif np.isfinite(yv[i]) and v >= yv[i]:
                tier = "HVY"
            else:
                tier = "HVQ"

            ev_close = float(close.iloc[i])
            atr_val = float(atr_s.iloc[i])
            cl = float(close_loc_s.iloc[i]) if np.isfinite(close_loc_s.iloc[i]) else np.nan
            chg = float(chg_s.iloc[i]) if np.isfinite(chg_s.iloc[i]) else np.nan
            btype = _bar_type(chg if np.isfinite(chg) else 0.0,
                              cl if np.isfinite(cl) else 0.5)

            # trend 4-state from 200-DMA position + slope
            s200 = float(sma200.iloc[i]) if np.isfinite(sma200.iloc[i]) else np.nan
            if np.isfinite(s200):
                above = ev_close > s200
                rising = bool(sma200_slope_up.iloc[i])
                if above and rising:
                    trend = "uptrend"
                elif (not above) and (not rising):
                    trend = "downtrend"
                elif above and (not rising):
                    trend = "rollover"
                else:
                    trend = "recovery"
            else:
                trend = None

            # forward outcomes for this event (own realized returns)
            fo10 = fwd.at(i, 10, atr_val)
            fo20 = fwd.at(i, 20, atr_val)

            rec = {
                "symbol": sym, "i": int(i),
                "region": reg_map.get(sym),
                "tier": tier, "bar_type": btype, "trend": trend,
                "up20": (fo20["up"] if fo20 else None),
                "ret20": (fo20["ret"] if fo20 else None),
            }
            events.append(rec)

            days_ago = (n - 1) - i
            if days_ago >= ACTIVE_WIN:
                continue

            # ----- this event becomes an active row: gather full context
            ma_vals = {name: (float(s.iloc[i]) if np.isfinite(s.iloc[i]) else None)
                       for name, s in ma_series.items()}
            near_name, near_dist = _near_ma(ev_close, ma_vals, atr_val)

            # 52w range position
            lo52 = float(roll_low252.iloc[i]) if np.isfinite(roll_low252.iloc[i]) else np.nan
            hi52 = float(roll_high252.iloc[i]) if np.isfinite(roll_high252.iloc[i]) else np.nan
            if np.isfinite(lo52) and np.isfinite(hi52) and hi52 > lo52:
                rng52 = (ev_close - lo52) / (hi52 - lo52) * 100.0
                rng52 = float(min(100.0, max(0.0, rng52)))
            else:
                rng52 = None

            # mo_bucket: smallest window whose lookback contains the event
            mo_bucket = None
            for mo, w in MO_WINDOWS:
                if days_ago < w:
                    mo_bucket = mo
                    break
            if mo_bucket is None:
                mo_bucket = 12

            # post-event 5-bar mean rvol
            if i + 5 < n:
                post = rvol_s.iloc[i + 1: i + 6]
                post = post[np.isfinite(post)]
                post_rvol5 = float(post.mean()) if len(post) == 5 else None
            else:
                post_rvol5 = None

            rvol_v = float(rvol_s.iloc[i]) if np.isfinite(rvol_s.iloc[i]) else None
            gap_v = float(gap_s.iloc[i]) if np.isfinite(gap_s.iloc[i]) else None

            active_raw.append({
                "symbol": sym, "i": int(i),
                "event_date": df.index[i],
                "days_ago": int(days_ago),
                "mo_bucket": int(mo_bucket),
                "tier": tier,
                "rvol": rvol_v,
                "vol": int(v),
                "dol_vol": int(ev_close * v),
                "event_price": ev_close,
                "chg_pct": chg if np.isfinite(chg) else None,
                "gap_pct": gap_v,
                "close_loc": cl if np.isfinite(cl) else None,
                "bar_type": btype,
                "near_ma": near_name,
                "near_ma_dist_atr": near_dist,
                "trend": trend,
                "rng52w_pos": rng52,
                "post_rvol5": post_rvol5,
                "fwd10": (fo10["ret"] if fo10 else None),
                "fwd20": (fo20["ret"] if fo20 else None),
                "regime": common.regime_on(regime_df, df.index[i]),
            })

    evdf = pd.DataFrame(events)
    print(f"total events (full history): {len(evdf):,}  ({time.time()-t0:.0f}s)")

    # ---- pools over full event history (events with a realized fwd20 outcome)
    hist = evdf[evdf["up20"].notna() & evdf["trend"].notna()].copy()
    hist["up20"] = hist["up20"].astype(bool)
    hist["region"] = hist["region"].fillna("—")
    if len(hist) > POOL_SAMPLE:
        hist = hist.sample(POOL_SAMPLE, random_state=7).sort_index()

    # global pool (tier x type x trend) — the top-level prior
    pool_stats = hist.groupby(["tier", "bar_type", "trend"]).agg(
        up_rate=("up20", "mean"),
        exp20=("ret20", "median"),
        n=("up20", "size"),
    )
    # region pool (region x tier x type x trend) — the market-specific layer.
    # Korean record-volume bars resolve very differently from US/Taiwan ones, so
    # the base rate is pooled within the name's own market first.
    region_stats = hist.groupby(["region", "tier", "bar_type", "trend"]).agg(
        up_sum=("up20", "sum"),
        exp20=("ret20", "median"),
        n=("up20", "size"),
    )
    own_stats = hist.groupby(["symbol", "tier", "bar_type", "trend"])["up20"].agg(
        ["sum", "count"])

    # ---- n_events_12m per symbol (any tier, trailing 252 sessions)
    n_events_12m = {}
    for r in active_raw:
        n_events_12m[r["symbol"]] = n_events_12m.get(r["symbol"], 0) + 1

    # ---- build final rows (identity computed on LATEST bar)
    rows = []
    for r in active_raw:
        sym = r["symbol"]
        df = panel[sym]
        u = uni.loc[sym] if sym in uni.index else None
        avv, avval = common.avg_vol_val(df, 20, sym=sym)

        region = reg_map.get(sym) or "—"
        gkey = (r["tier"], r["bar_type"], r["trend"])
        rkey = (region, r["tier"], r["bar_type"], r["trend"])
        okey = (sym, r["tier"], r["bar_type"], r["trend"])
        pool_up20 = pool_exp20 = None
        pool_n = 0
        pool_scope = "global"
        if gkey in pool_stats.index:
            gps = pool_stats.loc[gkey]
            global_rate = float(gps["up_rate"]) * 100.0
            global_exp = float(gps["exp20"])

            # this symbol's own record in the bucket
            if okey in own_stats.index:
                k_own = float(own_stats.loc[okey, "sum"])
                n_own = float(own_stats.loc[okey, "count"])
            else:
                k_own, n_own = 0.0, 0.0

            # hierarchical prior: shrink the region's rate toward the global rate,
            # then use that as the prior the symbol's own record shrinks toward.
            # Region counts EXCLUDE this symbol so its record isn't double-weighted.
            if rkey in region_stats.index:
                rps = region_stats.loc[rkey]
                pool_n = int(rps["n"])
                k_reg = float(rps["up_sum"]) - k_own
                n_reg = float(rps["n"]) - n_own
                if n_reg > 0:
                    region_prior = common.eb_blend(k_reg, n_reg, global_rate)
                    pool_scope = region
                else:
                    region_prior = global_rate
                pool_exp20 = (float(rps["exp20"]) if int(rps["n"]) >= REGION_EXP_MIN
                              else global_exp)
            else:
                region_prior = global_rate
                pool_n = int(gps["n"])
                pool_exp20 = global_exp

            blended = common.eb_blend(k_own, n_own, region_prior)
            pool_up20 = float(min(100.0, max(0.0, blended))) if np.isfinite(blended) else None

        rows.append({
            # identity (latest bar)
            "symbol": sym,
            "name": (u["name"] if u is not None else sym),
            "sector": (u["sector"] if u is not None else None),
            "region": (region if region != "—" else None),
            "close": common.rnd(df["close"].iloc[-1], 2),
            "avg_vol20": common.rnd(avv, 0),
            "avg_val20": common.rnd(avval, 0),
            "days_to_earnings": common.days_to_earnings(uni, sym, as_of),
            # event core
            "tier": r["tier"],
            "event_date": str(r["event_date"])[:10],
            "days_ago": r["days_ago"],
            "mo_bucket": r["mo_bucket"],
            "rvol": common.rnd(r["rvol"], 2),
            "vol": r["vol"],
            "dol_vol": r["dol_vol"],
            "event_price": common.rnd(r["event_price"], 2),
            "chg_pct": common.rnd(r["chg_pct"], 1),
            "gap_pct": common.rnd(r["gap_pct"], 1),
            "close_loc": common.rnd(r["close_loc"], 2),
            "bar_type": r["bar_type"],
            # price/level context
            "near_ma": r["near_ma"],
            "near_ma_dist_atr": common.rnd(r["near_ma_dist_atr"], 2),
            "trend": r["trend"],
            "rng52w_pos": common.rnd(r["rng52w_pos"], 0),
            # conviction
            "n_events_12m": int(n_events_12m.get(sym, 1)),
            "post_rvol5": common.rnd(r["post_rvol5"], 2),
            # forward layer
            "fwd10": common.rnd(r["fwd10"], 1),
            "fwd20": common.rnd(r["fwd20"], 1),
            "pool_up20": common.rnd(pool_up20, 1),
            "pool_exp20": common.rnd(pool_exp20, 1),
            "pool_n": pool_n,
            "pool_scope": pool_scope,
            "regime": r["regime"],
        })

    method = (
        "A volume-climax bar is a day whose share volume beat every prior day in "
        "its lookback window (the current bar excluded): HVQ = highest volume of "
        "the last quarter (63 sessions), HVY = highest of the last year (252 "
        "sessions), HVE = highest ever (only for names with >=400 bars of "
        "history); the tier shown is the highest reached. Near MA is the moving "
        "average (EMA 8/21/50 or SMA 100/200) sitting within +/-1 ATR of "
        "the event close, i.e. the level price was resting on when the volume "
        "printed. accum = an up day that closed in the top 40% of its range "
        "(buyers won); distrib = a down day that closed in the bottom 40% "
        "(sellers won); else neutral. Base Up20 is the measured share of "
        "historically similar events (same tier x bar-type x trend) that closed "
        "higher 20 sessions later, pooled first within the name's own market "
        "(region) and shrunk toward the global pool, then empirical-Bayes "
        "blended (M=20) with this name's own record; Base Exp20 is that pool's "
        "median 20-session move and N is the size of the region pool behind it. "
        "Markets differ materially (Korean climaxes resolve far more bearishly "
        "than US or Taiwanese ones), which is why the base rate is market-aware. "
        "These are in-sample, survivorship-biased base rates, not investment advice."
    )

    # verification asserts before writing
    for r in rows:
        assert r["pool_up20"] is None or 0 <= r["pool_up20"] <= 100, r
        if r["rng52w_pos"] is not None:
            assert 0 <= r["rng52w_pos"] <= 100, r

    # THE LARGEST FILE THE DASHBOARD SHIPS, and on 2026-09-01 it crossed
    # Cloudflare Pages' 25 MiB per-file cap (25.97 MiB) when India went from 524
    # to 1,080 names — which fails the ENTIRE deploy, not just this file.
    #
    # This file holds one row per climax EVENT, so its row count is a MULTIPLE of
    # its symbol count: 45,329 rows describing 10,187 companies, 4.45 rows each.
    # Seven of the 34 columns are properties of the COMPANY, not the event, so
    # they were being written 4.45 times over — `name`, `sector` and `region`
    # alone repeat ~35,000 times to say nothing new. meta_fields lifts them into
    # a table keyed by symbol that app.js folds back in at parse time; write_json
    # verifies they really are constant per symbol before lifting, and raises
    # rather than silently keeping one row's value for all of them.
    #
    # 25.97 -> 19.80 MiB, which restores ~5 MiB of headroom instead of the ~1.5%
    # that dropping nulls alone bought. Scales with the universe rather than
    # against it: every market added from here writes its metadata once.
    common.write_json(config.WEB_DATA_DIR / "volume.json", rows, method, as_of,
                      compact=True, columnar=True,
                      meta_fields=["name", "sector", "region", "close",
                                   "avg_vol20", "avg_val20", "days_to_earnings"])

    # ---- report
    print(f"active rows (trailing 12m): {len(rows)}")
    if rows:
        rdf = pd.DataFrame(rows)
        print("tier distribution:")
        print(rdf["tier"].value_counts().to_string())
    print(f"runtime {time.time()-t0:.0f}s")
    return rows


if __name__ == "__main__":
    scan()
