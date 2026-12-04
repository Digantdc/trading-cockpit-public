"""Moving-average support/resistance test scanner: EMA 8/21/50 + SMA 100/200.

Event: close enters the ±1 ATR band around the MA after >=15 of the prior 20
closes sat on one side of it (above = support test, below = resistance test).
The signal is an EPISODE: it stays live while the close remains inside the
band; testing_d = sessions in the band, new = absent at the prior session.
Held: no close beyond 1 ATR past the (moving) SMA on the opposite side during
the horizon, and the final close is on the original side.
Pools: ma x side; blended with the symbol's own record (tests_own = own n).
"""
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import common

MAS = (8, 21, 50, 100, 200)   # 8/21/50 exponential, 100/200 simple; SMA 20 removed
EMA_SET = {8, 21, 50}


def scan():
    t0 = time.time()
    panel = common.load_panel()
    uni = common.load_universe()
    meta = common.load_meta()
    as_of = meta["as_of"]

    events, snaps = [], []
    n_new = n_expired = 0            # signal-set delta vs the previous session's close
    cross_state = {}                 # sym -> (dir 'bull'/'bear', sessions since last 8x21 cross)
    for sym, df in panel.items():
        n = len(df)
        if n < 260:
            continue
        close, vol = df["close"], df["volume"]
        atr_s = common.atr(df)
        # One vectorised forward-outcome table per symbol, reused by every
        # (MA x side x event x horizon) below. This loop was 1,087s of the
        # 2026-09-07 nightly and profiling put nearly all of it in the pandas
        # slicing inside fwd_outcomes, not in the MA maths.
        fwd = common.FwdOutcomes(df, config.HORIZONS)
        rvol_s = common.rvol(vol)
        c = close.values
        av = atr_s.values

        # 8x21 EMA cross state (folded in from the retired EMA 8/21 tab): current
        # direction + how many sessions since it last flipped (small = fresh cross)
        gap = (common.ema(close, 8) - common.ema(close, 21)).values
        if np.isfinite(gap[-1]):
            up_last = gap[-1] > 0
            cdays = 0
            for j in range(n - 1, -1, -1):
                if np.isfinite(gap[j]) and (gap[j] > 0) == up_last:
                    cdays += 1
                else:
                    break
            cross_state[sym] = ("bull" if up_last else "bear", cdays)

        for m in MAS:
            sma = common.ema(close, m) if m in EMA_SET else close.rolling(m).mean()
            sv = sma.values
            above = close > sma
            cnt = above.shift(1).rolling(20).sum()
            in_band = (close - sma).abs() <= atr_s
            was_out = (~in_band).shift(1, fill_value=True)
            sup_mask = (in_band & was_out & (cnt >= 15)).values
            res_mask = (in_band & was_out & (cnt <= 5)).values
            slope = (sma / sma.shift(20) - 1) * 100
            # PANDAS .iloc[i] IS ~10us; ARRAY[i] IS ~50ns. These two Series were
            # read with .iloc once per event per field AND AGAIN inside the
            # np.isfinite guard on the same line — four scalar lookups per event,
            # 2.6M calls, which profiled at 40% of this engine's entire runtime
            # (29.8s of 75s on a 1,200-symbol sample, 2026-09-08). Taking the
            # buffer once per (symbol, MA) turns each one into an array index.
            slope_v = slope.to_numpy()
            rvol_v = rvol_s.to_numpy()

            # snapshot of the last bar for EVERY symbol x MA (not signal-gated)
            if np.isfinite(sv[-1]) and np.isfinite(av[-1]) and av[-1] > 0:
                ab = above.values
                streak = 0
                for j in range(n - 1, -1, -1):
                    if np.isfinite(sv[j]) and bool(ab[j]) == bool(ab[-1]):
                        streak += 1
                    else:
                        break

                # Test EPISODE: a signal stays live while the close remains inside
                # the ±1 ATR band, provided the run's first bar was a qualifying
                # entry (>=15/20 prior closes one-sided). testing_d = run length.
                ib = in_band.values

                def episode(last):
                    t = 0
                    while last - t >= 0 and ib[last - t]:
                        t += 1
                    if t == 0:
                        return 0, None
                    s0 = last - t + 1
                    return t, ("support" if sup_mask[s0]
                               else "resistance" if res_mask[s0] else None)

                testing_d, ep_side = episode(n - 1)
                _, prev_side = episode(n - 2) if n >= 2 else (0, None)
                if ep_side is not None and ep_side != prev_side:
                    n_new += 1
                if prev_side is not None and prev_side != ep_side:
                    n_expired += 1
                snaps.append({
                    "symbol": sym, "ma": m, "pos": "above" if ab[-1] else "below",
                    "streak_d": streak, "ma_price": sv[-1],
                    "dist_atr": (c[-1] - sv[-1]) / av[-1],
                    "slope_20d": (float(slope_v[-1]) if np.isfinite(slope_v[-1]) else None),
                    "rvol": (float(rvol_v[-1]) if np.isfinite(rvol_v[-1]) else None),
                    "active_side": ep_side,
                    "testing_d": testing_d,
                    "testing_start": df.index[n - testing_d] if testing_d else None,
                    "is_new": (ep_side != prev_side) if ep_side is not None else None,
                })
            for side, mask in (("support", sup_mask), ("resistance", res_mask)):
                for i in np.where(mask)[0]:
                    if not np.isfinite(sv[i]) or not np.isfinite(av[i]) or av[i] <= 0:
                        continue
                    ev = {"symbol": sym, "ma": m, "side": side, "i": i,
                          "last": i == n - 1, "date": df.index[i],
                          "ma_price": sv[i], "dist_atr": (c[i] - sv[i]) / av[i],
                          "slope_20d": (float(slope_v[i]) if np.isfinite(slope_v[i]) else None),
                          "rvol": (float(rvol_v[i]) if np.isfinite(rvol_v[i]) else None)}
                    for h in config.HORIZONS:
                        out = fwd.at(i, h, av[i])
                        if out is None:
                            ev[f"held{h}"] = ev[f"up{h}"] = ev[f"ret{h}"] = None
                            continue
                        fc, fs = c[i + 1: i + 1 + h], sv[i + 1: i + 1 + h]
                        okf = np.isfinite(fs)
                        if side == "support":
                            held = (not np.any(fc[okf] < fs[okf] - av[i])) and fc[-1] >= (fs[-1] if np.isfinite(fs[-1]) else sv[i])
                        else:
                            held = (not np.any(fc[okf] > fs[okf] + av[i])) and fc[-1] <= (fs[-1] if np.isfinite(fs[-1]) else sv[i])
                        ev[f"held{h}"] = bool(held)
                        ev[f"up{h}"] = out["up"]
                        ev[f"ret{h}"] = out["ret"]
                        if h == 10:
                            ev["mfe10"], ev["mae10"] = out["mfe_atr"], out["mae_atr"]
                    events.append(ev)

    evdf = pd.DataFrame(events)
    print(f"events: {len(evdf):,} across {evdf['symbol'].nunique()} symbols "
          f"({time.time()-t0:.0f}s)")

    hist = evdf[~evdf["last"]]
    pool = hist.groupby(["ma", "side"]).agg(
        n=("held10", "size"),
        hold10=("held10", "mean"), hold20=("held20", "mean"),
        up10=("up10", "mean"), up20=("up20", "mean"),
        exp10=("ret10", "median"), exp20=("ret20", "median"))
    own = hist.groupby(["symbol", "ma", "side"])["held10"].agg(["sum", "count"])
    own20 = hist.groupby(["symbol", "ma", "side"])["held20"].agg(["sum", "count"])
    exp_r_pool = {k: common.exp_r(g["mfe10"].dropna().tolist(), g["mae10"].dropna().tolist())
                  for k, g in hist.groupby(["ma", "side"])}

    for (m, side), row in pool.iterrows():
        print(f"  SMA{m:>3} {side:<10} n={row['n']:>7,.0f} hold10={row['hold10']*100:5.1f}% "
              f"hold20={row['hold20']*100:5.1f}% up10={row['up10']*100:5.1f}% exp10={row['exp10']:+.2f}%")

    rows = []
    # PER-SYMBOL WORK, MEMOISED. snaps carries one row per (symbol x MA), so this
    # loop runs five times per company, and four of those five recomputed the same
    # four values: a uni.loc[] lookup, a 20-bar avg volume/value over the panel
    # frame, the last close, and the earnings-date diff. At 16,338 symbols that is
    # ~65,000 redundant panel reads. Keyed by symbol, computed once.
    _sym_cache = {}

    def _sym_facts(sym):
        got = _sym_cache.get(sym)
        if got is None:
            u = uni.loc[sym] if sym in uni.index else None
            df = panel[sym]
            avv, avval = common.avg_vol_val(df, sym=sym)
            got = (
                (u["name"] if u is not None else sym),
                (u["sector"] if u is not None and isinstance(u["sector"], str)
                 and u["sector"] else None),
                common.rnd(avv, 0), common.rnd(avval, 0),
                common.rnd(df["close"].to_numpy()[-1]),
                common.days_to_earnings(uni, sym, as_of),
            )
            _sym_cache[sym] = got
        return got

    for sn in snaps:
        sym, m, side = sn["symbol"], sn["ma"], sn["active_side"]
        u_name, u_sector, avv_r, avval_r, close_r, dte_r = _sym_facts(sym)
        cdir, cdays = cross_state.get(sym, (None, None))
        row = {
            "symbol": sym,
            "name": u_name,
            "sector": u_sector,
            "ema_cross": cdir,
            "ema_cross_days": (int(cdays) if cdays is not None else None),
            "close": close_r,
            "avg_vol20": avv_r, "avg_val20": avval_r,
            "days_to_earnings": dte_r,
            "ma": int(m), "ma_type": "EMA" if m in EMA_SET else "SMA",
            "pos": sn["pos"], "streak_d": int(sn["streak_d"]),
            "side": side, "active": side is not None,
            "testing_d": int(sn["testing_d"]),
            "testing_start": sn["testing_start"],
            "new": sn["is_new"],
            "tests_own": None,
            "ma_price": common.rnd(sn["ma_price"]),
            "dist_atr": common.rnd(sn["dist_atr"]),
            "slope_20d": common.rnd(sn["slope_20d"]),
            "rvol": common.rnd(sn["rvol"]),
            "n_tests": None, "hold10": None, "hold20": None, "up10": None,
            "up20": None, "exp10": None, "exp20": None, "exp_r10": None,
        }
        # own-history test count for ALL rows: the side a test would fire on is
        # implied by the current posture (above -> support, below -> resistance)
        side_imp = side or ("support" if sn["pos"] == "above" else "resistance")
        row["tests_own"] = (int(own.loc[(sym, m, side_imp)]["count"])
                            if (sym, m, side_imp) in own.index else 0)
        if side is not None and (m, side) in pool.index:
            p = pool.loc[(m, side)]
            k10, n10 = own.loc[(sym, m, side)] if (sym, m, side) in own.index else (0, 0)
            k20, n20 = own20.loc[(sym, m, side)] if (sym, m, side) in own20.index else (0, 0)
            row.update({
                "n_tests": int(p["n"]),
                "hold10": common.rnd(common.eb_blend(k10, n10, p["hold10"] * 100), 1),
                "hold20": common.rnd(common.eb_blend(k20, n20, p["hold20"] * 100), 1),
                "up10": common.rnd(p["up10"] * 100, 1), "up20": common.rnd(p["up20"] * 100, 1),
                "exp10": common.rnd(p["exp10"]), "exp20": common.rnd(p["exp20"]),
                "exp_r10": common.rnd(exp_r_pool.get((m, side))),
            })
        rows.append(row)

    method = (
        "Every symbol appears with its posture vs each MA — EMA 8/21/50 and SMA 100/200 — "
        "(above/below, streak of sessions on that side, distance in ATRs). The 8x21 column shows "
        "the EMA-8-vs-EMA-21 cross state (bull = 8 above 21) and sessions since it last flipped "
        "(small = a fresh cross). Odds columns fill in "
        "while a test episode is LIVE. A test begins when the close enters the ±1 ATR(14) band around the MA after "
        "≥15 of the prior 20 closes sat on one side of it (above → support, below → resistance), and stays live "
        "while the close remains inside the band. Testing = consecutive sessions inside the band (1d = began "
        "today); NEW = the signal was absent at the previous session's close, and the +new/−expired counts in the "
        "scan line compare the whole signal set the same way. "
        "“Held” = no close beyond 1 ATR past the (moving) SMA on the opposite side within the "
        "horizon and the final close on the original side. Odds pool 10 years of S&P 500 tests by "
        "SMA × side, blended with each stock's own record (empirical Bayes, M=20); Tests = that own-history "
        "sample (same MA, same side, resolved 10-day outcomes) — at 0 the odds are pure pool base rates. Odds are "
        "measured from episode-start entries and do not condition on testing length. "
        "Exp R = pooled median favorable excursion ÷ |median adverse excursion| in ATRs. In-sample "
        "base rates on current constituents (survivorship-biased); not investment advice."
    )
    for r in rows:
        for k in ("hold10", "hold20", "up10", "up20"):
            assert r[k] is None or 0 <= r[k] <= 100, f"bad {k}: {r}"
    # compact: ten odds columns (side/new/n_tests/hold*/up*/exp*) are null on
    # 75% of rows because they only populate while a test episode is LIVE, and
    # testing_start is null on another 57%. Serialising those as the literal
    # "null" cost 5.6 MiB — which pushed ma.json to 25.2 MiB on 2026-09-01 when
    # India went from 524 to 1,080 names, one step over Cloudflare Pages' 25 MiB
    # per-file cap, and that failed the ENTIRE public deploy. 25.20 -> 19.63 MiB.
    # meta_fields: this file writes EXACTLY 5.00 rows per symbol (one per MA in the
    # ladder), so every column that describes the COMPANY rather than the MA was
    # serialised five times — 10.3 MiB to say 10,305 companies' names, sectors,
    # liquidity, close, RVOL, earnings date and 8x21 cross state. Lifting the nine
    # symbol-constant columns into `meta` is the same structural fix volume.json
    # already uses; write_json verifies each one really is constant per symbol and
    # raises rather than silently rewriting rows that disagree, and app.js's
    # loadTab() folds `meta` back in at parse time, so every consumer — the tab, the
    # watchlist metric columns, build_home — sees the identical row shape.
    # 19.63 -> 11.6 MiB, which also takes the file back under the 8 MiB upload batch
    # that deploy_public.sh had to patch wrangler down to. (2026-09-03)
    common.write_json(config.WEB_DATA_DIR / "ma.json", rows, method, as_of,
                      extra={"new_count": n_new, "expired_count": n_expired},
                      compact=True, columnar=True,
                      meta_fields=["name", "sector", "close", "rvol", "avg_vol20",
                                   "avg_val20", "days_to_earnings",
                                   "ema_cross", "ema_cross_days"])
    rdf = pd.DataFrame(rows)
    print(f"rows: {len(rows)}; live episodes: {int(rdf['active'].sum())} "
          f"(+{n_new} new / -{n_expired} expired vs prior session); by ma/side:")
    print(rdf[rdf["active"]].groupby(["ma", "side"]).size() if rows else "none")
    print(f"total runtime {time.time()-t0:.0f}s")


if __name__ == "__main__":
    scan()
