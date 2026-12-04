"""Candlestick pattern scanner — 13 classic 1-3 bar patterns, measured odds only.

Detection runs over the FULL history of every symbol (>=300 bars) so each pattern
has a real event pool; the rows written out are only the patterns whose COMPLETION
bar falls in the last 3 sessions of that symbol's data (days_ago 0-2).

Every pattern is defined quantitatively in ATR(14) units (no eyeballing, no
textbook hand-waving) and carries a textbook prior-move gate, so a "hammer" only
counts after an actual decline and a "shooting star" only after a rise. The
gate is measured on the bar BEFORE the pattern's first bar, so the pattern bars
themselves never contribute to the context that qualifies them.

Odds layer: for every historical event we measure the forward 10/20-session
outcome (entry = completion close), then pool by pattern x side of the 200-SMA and
blend hierarchically own -> region -> global with empirical Bayes (same structure
as engine_volume.py; region layer requires >=30 events, else we fall straight back
to global). The headline column is edge10, measured IN THE PATTERN'S OWN DIRECTION:
bull patterns score up10 - base_up10, bear patterns score base_up10 - up10 (their
down-rate vs the stock's own down-rate). Positive therefore always means "the candle
did what it claims"; negative means it inverted. The honest "does this candle beat
the stock's own drift" test.

Fib zone is location context ONLY — fib levels measured no edge on this universe
(2026-07-10 audit) — so no probability is ever attached to it.
"""
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import common

MIN_BARS = 300            # symbols with less history are skipped entirely
LIVE_WIN = 3              # completion bar within the last 3 sessions -> a row
REGION_MIN = 30           # min events in a region bucket before we trust it
BASE_M = 20               # EB prior weight for the symbol's own base rate
REGIME_MIN = 30           # min events before a regime-conditioned rate is shown

# ---- pattern geometry parameters (all body/shadow sizes in ATR(14) or range units)
BODY_MIN_ATR = 0.5        # "real body" floor for engulf / piercing / soldiers
BIG_BODY_ATR = 0.8        # bar 1 of a star must be a decisive body
STAR3_BODY_ATR = 0.5      # bar 3 of a star: opposite decisive body
SMALL_BODY_ATR = 0.3      # star middle bar
HARAMI_BIG_ATR = 0.5      # prior "mother" body of a harami
HARAMI_INNER = 0.5        # inside body must be <= this fraction of the mother body
SHADOW_FRAC = 0.3         # "small shadow" = <= 30% of the bar's range
HAMMER_MULT = 2.0         # lower shadow >= 2x body
DOJI_BODY_FRAC = 0.10     # |body| <= 10% of range
DOJI_RANGE_ATR = 0.8      # ... and the range itself must be a real day
GATE1 = 1.5               # 1-bar reversals: prior 10-bar move gate (ATR)
GATE2 = 1.0               # 2/3-bar patterns: prior 5-bar move gate (ATR)
TREND_CTX_ATR = 2.0       # pullback / extended threshold for trend_ctx

# bars consumed by each pattern (precedence: 3-bar > 2-bar > 1-bar on the same bar)
PATTERN_BARS = {
    "morning_star": 3, "evening_star": 3, "three_white": 3, "three_black": 3,
    "bull_engulf": 2, "bear_engulf": 2, "piercing": 2, "dark_cloud": 2,
    "harami_bull": 2, "harami_bear": 2,
    "hammer": 1, "shooting_star": 1, "doji": 1,
}
# tiebreak when two patterns of the same length complete on the same bar
SPECIFICITY = ["morning_star", "evening_star", "three_white", "three_black",
               "bull_engulf", "bear_engulf", "piercing", "dark_cloud",
               "harami_bull", "harami_bear", "hammer", "shooting_star", "doji"]
SPEC_RANK = {p: i for i, p in enumerate(SPECIFICITY)}
PATTERN_DIR = {
    "hammer": "bull", "shooting_star": "bear",
    "bull_engulf": "bull", "bear_engulf": "bear",
    "morning_star": "bull", "evening_star": "bear",
    "piercing": "bull", "dark_cloud": "bear",
    "harami_bull": "bull", "harami_bear": "bear",
    "three_white": "bull", "three_black": "bear",
    "doji": None,             # context-implied, filled per event
}
FIB_BANDS = ["<23.6", "23.6–38.2", "38.2–50", "50–61.8", "61.8–78.6", ">78.6"]


# ---------------------------------------------------------------- helpers

def _shift(a: np.ndarray, k: int) -> np.ndarray:
    """a[i-k] aligned to i (NaN-filled head)."""
    out = np.full(len(a), np.nan)
    if k < len(a):
        out[k:] = a[:len(a) - k]
    return out


def _fwd(c, h, l, A, hor):
    """Vectorized twin of common.fwd_outcomes over every bar (verified identical
    against common.fwd_outcomes in _verify_fwd below). Entry = close of bar i."""
    n = len(c)
    exit_c = np.full(n, np.nan)
    if hor < n:
        exit_c[:n - hor] = c[hor:]
    hs, ls = pd.Series(h), pd.Series(l)
    hmax = hs.rolling(hor).max().shift(-hor).values     # max high of bars i+1..i+hor
    lmin = ls.rolling(hor).min().shift(-hor).values
    with np.errstate(invalid="ignore", divide="ignore"):
        bad = ~(np.isfinite(A) & (A > 0) & (c > 0))
        ret = (exit_c / c - 1.0) * 100.0
        mfe = (hmax - c) / A
        mae = (lmin - c) / A
    ret[bad] = np.nan
    mfe[bad] = np.nan
    mae[bad] = np.nan
    return ret, mfe, mae


def _fib_zone(df: pd.DataFrame, i: int, close: float):
    """Which retracement band of the dominant 1y swing the completion close sits in.
    CONTEXT ONLY — no odds are attached to this anywhere in the engine."""
    swing = common.dominant_swing(df.iloc[:i + 1])
    if swing is None:
        return None
    lv = common.fib_levels(swing)                       # {ratio_pct: price}
    ratios = sorted(lv)                                 # 23.6 .. 78.6
    up = swing["direction"] == "up"
    # up-swing: levels descend from the high, deeper retracement = lower price
    # down-swing: levels ascend from the low, deeper retracement = higher price
    zone = FIB_BANDS[-1]
    shallow = True
    for j, r in enumerate(ratios):
        beyond = close < lv[r] if up else close > lv[r]
        if not beyond:                                  # not yet past this ratio
            zone = FIB_BANDS[j]
            shallow = False
            break
    if shallow:
        zone = FIB_BANDS[-1]
    return zone


def _masks(o, h, l, c, A, n):
    """All 13 pattern masks, vectorized. Returns dict pattern -> bool array."""
    body = c - o
    ab = np.abs(body)
    rng = h - l
    upsh = h - np.maximum(o, c)
    losh = np.minimum(o, c) - l
    bull = body > 0
    bear = body < 0

    with np.errstate(invalid="ignore", divide="ignore"):
        ok = np.isfinite(A) & (A > 0) & (rng > 0)

        # prior-move context, in ATRs, as of bar j
        def pm(L):
            out = np.full(n, np.nan)
            if L < n:
                out[L:] = (c[L:] - c[:n - L]) / A[L:]
            return out
        pm10, pm5 = pm(10), pm(5)

        # --- previous-bar views (b1 = bar i-1, b2 = bar i-2)
        o1, c1, b1, ab1 = _shift(o, 1), _shift(c, 1), _shift(body, 1), _shift(ab, 1)
        A1 = _shift(A, 1)
        o2, c2, b2, ab2 = _shift(o, 2), _shift(c, 2), _shift(body, 2), _shift(ab, 2)
        A2 = _shift(A, 2)
        rng1, rng2 = _shift(rng, 1), _shift(rng, 2)
        upsh1, losh1 = _shift(upsh, 1), _shift(losh, 1)
        upsh2, losh2 = _shift(upsh, 2), _shift(losh, 2)
        body_hi = np.maximum(o, c)
        body_lo = np.minimum(o, c)
        bh1, bl1 = _shift(body_hi, 1), _shift(body_lo, 1)
        bh2, bl2 = _shift(body_hi, 2), _shift(body_lo, 2)
        mid1 = (o1 + c1) / 2.0            # midpoint of the prior real body
        mid2 = (o2 + c2) / 2.0            # midpoint of bar 1 of a 3-bar star

        m = {}
        # ---------------- 1-bar reversals (gate: prior 10-bar move, bar i-1)
        g_dn1 = _shift(pm10, 1) <= -GATE1
        g_up1 = _shift(pm10, 1) >= GATE1

        m["hammer"] = (ok & g_dn1 & (ab > 0) & (losh >= HAMMER_MULT * ab)
                       & (upsh <= SHADOW_FRAC * rng)
                       & (body_lo >= l + (2.0 / 3.0) * rng))
        m["shooting_star"] = (ok & g_up1 & (ab > 0) & (upsh >= HAMMER_MULT * ab)
                              & (losh <= SHADOW_FRAC * rng)
                              & (body_hi <= l + (1.0 / 3.0) * rng))
        doji_shape = ok & (ab <= DOJI_BODY_FRAC * rng) & (rng >= DOJI_RANGE_ATR * A)
        m["doji"] = doji_shape & (g_dn1 | g_up1)   # flat-context dojis are noise -> dropped

        # ---------------- 2-bar (gate: prior 5-bar move as of bar i-2)
        g_dn2 = _shift(pm5, 2) <= -GATE2
        g_up2 = _shift(pm5, 2) >= GATE2
        big_body = ab >= BODY_MIN_ATR * A          # skip micro-bars

        engulf = (body_lo <= bl1) & (body_hi >= bh1)
        m["bull_engulf"] = ok & g_dn2 & bull & (b1 < 0) & engulf & big_body
        m["bear_engulf"] = ok & g_up2 & bear & (b1 > 0) & engulf & big_body

        prior_big_bear = b1 <= -BODY_MIN_ATR * A1
        prior_big_bull = b1 >= BODY_MIN_ATR * A1
        m["piercing"] = (ok & g_dn2 & bull & prior_big_bear & big_body
                         & (o < c1)                 # opens below the prior close
                         & (c > mid1) & (c < o1))   # past the midpoint, not a full engulf
        m["dark_cloud"] = (ok & g_up2 & bear & prior_big_bull & big_body
                           & (o > c1)
                           & (c < mid1) & (c > o1))

        mother_bear = b1 <= -HARAMI_BIG_ATR * A1
        mother_bull = b1 >= HARAMI_BIG_ATR * A1
        inside = (body_hi <= bh1) & (body_lo >= bl1) & (ab <= HARAMI_INNER * ab1)
        m["harami_bull"] = ok & g_dn2 & bull & mother_bear & inside
        m["harami_bear"] = ok & g_up2 & bear & mother_bull & inside

        # ---------------- 3-bar stars (gate: prior 5-bar move as of bar i-3)
        g_dn3 = _shift(pm5, 3) <= -GATE2
        g_up3 = _shift(pm5, 3) >= GATE2
        small_mid = ab1 <= SMALL_BODY_ATR * A1
        bh1_arr, bl1_arr = bh1, bl1

        # "gapping / holding beyond": the middle body must hold in the FAR half of bar 1
        # (its whole body past bar 1's body midpoint) — a literal price gap is not
        # required, US/Asia daily bars rarely gap and the strict version fires on only
        # 0.02% of bars, far below the sanity floor (see report).
        m["morning_star"] = (ok & g_dn3
                             & (b2 <= -BIG_BODY_ATR * A2)      # bar 1: decisive down
                             & small_mid                        # bar 2: small body ...
                             & (bh1_arr <= mid2)                # ... holding below bar-1 midpoint
                             & (body >= STAR3_BODY_ATR * A)     # bar 3: decisive up
                             & (c > mid2))                      # ... closing back past that midpoint
        m["evening_star"] = (ok & g_up3
                             & (b2 >= BIG_BODY_ATR * A2)
                             & small_mid
                             & (bl1_arr >= mid2)
                             & (body <= -STAR3_BODY_ATR * A)
                             & (c < mid2))

        # ---------------- 3-bar continuation (no prior-move gate: these ARE the move)
        big3 = ab >= BODY_MIN_ATR * A
        big3_1 = ab1 >= BODY_MIN_ATR * A1
        big3_2 = ab2 >= BODY_MIN_ATR * A2
        bull3 = bull & (_shift(bull, 1) == 1) & (_shift(bull, 2) == 1)
        bear3 = bear & (_shift(bear, 1) == 1) & (_shift(bear, 2) == 1)
        rising = (c > c1) & (c1 > c2)
        falling = (c < c1) & (c1 < c2)
        small_up = ((upsh <= SHADOW_FRAC * rng) & (upsh1 <= SHADOW_FRAC * rng1)
                    & (upsh2 <= SHADOW_FRAC * rng2))
        small_dn = ((losh <= SHADOW_FRAC * rng) & (losh1 <= SHADOW_FRAC * rng1)
                    & (losh2 <= SHADOW_FRAC * rng2))
        m["three_white"] = ok & bull3 & big3 & big3_1 & big3_2 & rising & small_up
        m["three_black"] = ok & bear3 & big3 & big3_1 & big3_2 & falling & small_dn

    for k in m:
        m[k] = np.nan_to_num(m[k], nan=False).astype(bool)
    return m, pm10


def _verify_fwd(panel, seed=7, n_check=400):
    """Assert the vectorized forward-outcome arrays equal common.fwd_outcomes."""
    rng = np.random.default_rng(seed)
    syms = [s for s, d in panel.items() if len(d) >= MIN_BARS]
    checked = 0
    for sym in rng.choice(syms, size=min(40, len(syms)), replace=False):
        df = panel[sym]
        A = common.atr(df).values
        ret, mfe, mae = _fwd(df["close"].values, df["high"].values,
                             df["low"].values, A, 10)
        for i in rng.integers(250, len(df) - 12, size=n_check // 40):
            i = int(i)
            fo = common.fwd_outcomes(df, i, 10, float(A[i]))
            if fo is None:
                continue
            assert abs(fo["ret"] - ret[i]) < 1e-6, (sym, i, fo["ret"], ret[i])
            assert abs(fo["mfe_atr"] - mfe[i]) < 1e-6, (sym, i)
            assert abs(fo["mae_atr"] - mae[i]) < 1e-6, (sym, i)
            checked += 1
    print(f"fwd_outcomes parity check: {checked} events identical to common.fwd_outcomes")


# ---------------------------------------------------------------- scan

def scan():
    t0 = time.time()
    panel = common.load_panel()
    uni = common.load_universe()
    reg_map = uni["region"].where(uni["region"].notna(), None).to_dict()
    meta = common.load_meta()
    as_of = meta["as_of"]
    regime_df = common.build_regime()
    cur_regime = common.regime_on(regime_df, pd.Timestamp(as_of))

    cols = {k: [] for k in ["symbol", "pattern", "side200", "regime",
                            "up10", "up20", "ret10", "ret20", "mfe10", "mae10"]}
    live = []
    base_k = {}       # symbol -> (own up10 days, own n days) for the unconditional rate
    raw_counts = {p: 0 for p in PATTERN_BARS}     # every detection, incl. immature ones
    total_bars = 0

    for sym, df in panel.items():
        n = len(df)
        if n < MIN_BARS:
            continue
        o = df["open"].values.astype(float)
        h = df["high"].values.astype(float)
        l = df["low"].values.astype(float)
        c = df["close"].values.astype(float)
        A = common.atr(df).values
        total_bars += n

        s200 = df["close"].rolling(200).mean().values
        side = np.where(np.isfinite(s200), np.where(c > s200, "above", "below"), None)
        rv = common.rvol(df["volume"], 20).values
        reg = regime_df["regime"].reindex(df.index, method="ffill").fillna("neutral").values

        ret10, mfe10, mae10 = _fwd(c, h, l, A, 10)
        ret20, mfe20, mae20 = _fwd(c, h, l, A, 20)
        up10, up20 = ret10 > 0, ret20 > 0

        # symbol's own unconditional 10-day up-rate (every bar, whole history)
        vr = np.isfinite(ret10)
        base_k[sym] = (float(up10[vr].sum()), float(vr.sum()))

        masks, pm10 = _masks(o, h, l, c, A, n)
        mature = np.isfinite(ret10) & np.isfinite(ret20)   # both horizons resolved
        has_side = np.array([s is not None for s in side])

        for pat, mask in masks.items():
            k = PATTERN_BARS[pat]
            ctx = _shift(pm10, k)                          # prior 10-bar move, pre-pattern
            valid = mask & has_side & np.isfinite(ctx)
            raw_counts[pat] += int(valid.sum())

            pool_idx = np.where(valid & mature)[0]
            if len(pool_idx):
                cols["symbol"].append(np.full(len(pool_idx), sym, dtype=object))
                cols["pattern"].append(np.full(len(pool_idx), pat, dtype=object))
                cols["side200"].append(side[pool_idx].astype(object))
                cols["regime"].append(reg[pool_idx].astype(object))
                cols["up10"].append(up10[pool_idx])
                cols["up20"].append(up20[pool_idx])
                cols["ret10"].append(ret10[pool_idx])
                cols["ret20"].append(ret20[pool_idx])
                cols["mfe10"].append(mfe10[pool_idx])
                cols["mae10"].append(mae10[pool_idx])

            live_idx = np.where(valid)[0]
            live_idx = live_idx[live_idx >= n - LIVE_WIN]
            for i in live_idx:
                i = int(i)
                cx = float(ctx[i])
                if pat == "doji":
                    d = "bull" if cx <= -GATE1 else "bear"
                else:
                    d = PATTERN_DIR[pat]
                live.append({
                    "symbol": sym, "i": i, "pattern": pat, "dir": d,
                    "bars": k,
                    "days_ago": int((n - 1) - i),
                    "trend_ctx": ("pullback" if cx <= -TREND_CTX_ATR
                                  else "extended" if cx >= TREND_CTX_ATR else "flat"),
                    "side200": side[i],
                    "rvol": float(rv[i]) if np.isfinite(rv[i]) else None,
                    "atr_pct": (float(A[i] / c[i] * 100.0)
                                if np.isfinite(A[i]) and c[i] > 0 else None),
                })

    if not any(len(v) for v in cols.values()):
        raise SystemExit("no candlestick events detected — check the detectors")

    hist = pd.DataFrame({k: np.concatenate(v) for k, v in cols.items()})
    hist["up10"] = hist["up10"].astype(bool)
    hist["up20"] = hist["up20"].astype(bool)
    hist["region"] = hist["symbol"].map(lambda s: reg_map.get(s) or "—")
    print(f"bars scanned: {total_bars:,}   pooled events: {len(hist):,}"
          f"   ({time.time()-t0:.0f}s)")

    # ---------------- pools: pattern x side200, own -> region -> global
    gstats = hist.groupby(["pattern", "side200"]).agg(
        up10_rate=("up10", "mean"), up20_rate=("up20", "mean"),
        exp10=("ret10", "median"), exp20=("ret20", "median"), n=("up10", "size"))
    gexp_r = hist.groupby(["pattern", "side200"]).apply(
        lambda g: common.exp_r(g["mfe10"].values, g["mae10"].values),
        include_groups=False)

    rstats = hist.groupby(["region", "pattern", "side200"]).agg(
        up10_sum=("up10", "sum"), up20_sum=("up20", "sum"),
        exp10=("ret10", "median"), exp20=("ret20", "median"), n=("up10", "size"))
    rexp_r = hist.groupby(["region", "pattern", "side200"]).apply(
        lambda g: common.exp_r(g["mfe10"].values, g["mae10"].values),
        include_groups=False)

    own = hist.groupby(["symbol", "pattern", "side200"]).agg(
        k10=("up10", "sum"), k20=("up20", "sum"), n=("up10", "size"))

    # regime-conditioned pool (global; measured, not blended)
    gregime = hist.groupby(["pattern", "side200", "regime"]).agg(
        up10_rate=("up10", "mean"), n=("up10", "size"))

    # global unconditional 10-day up-rate (the prior for each symbol's own base rate)
    tot_k = sum(v[0] for v in base_k.values())
    tot_n = sum(v[1] for v in base_k.values())
    glob_base = tot_k / tot_n * 100.0
    print(f"global unconditional up10 (all bars): {glob_base:.1f}%")

    # ---------------- live rows (precedence: 3-bar > 2-bar > 1-bar on the same bar)
    best = {}
    for e in live:
        key = (e["symbol"], e["i"])
        cur = best.get(key)
        if cur is None or (-e["bars"], SPEC_RANK[e["pattern"]]) < (
                -cur["bars"], SPEC_RANK[cur["pattern"]]):
            best[key] = e
    live_rows = sorted(best.values(), key=lambda e: (e["symbol"], e["i"]))
    print(f"live events: {len(live)} raw -> {len(live_rows)} after precedence")

    rows = []
    for e in live_rows:
        sym = e["symbol"]
        df = panel[sym]
        u = uni.loc[sym] if sym in uni.index else None
        avv, avval = common.avg_vol_val(df, 20, sym=sym)
        region = reg_map.get(sym) or "—"
        pat, s2 = e["pattern"], e["side200"]

        gkey, rkey, okey = (pat, s2), (region, pat, s2), (sym, pat, s2)
        up10 = up20 = exp10 = exp20 = exp_r10 = None
        n_pool, n_own, scope = 0, 0, "global"

        if gkey in gstats.index:
            g = gstats.loc[gkey]
            g10, g20 = float(g["up10_rate"]) * 100.0, float(g["up20_rate"]) * 100.0
            if okey in own.index:
                k10 = float(own.loc[okey, "k10"])
                k20 = float(own.loc[okey, "k20"])
                n_own = int(own.loc[okey, "n"])
            else:
                k10 = k20 = 0.0

            prior10, prior20 = g10, g20
            exp10, exp20 = float(g["exp10"]), float(g["exp20"])
            exp_r10 = gexp_r.get(gkey)
            n_pool = int(g["n"])

            # region layer: shrink the region rate toward global, then use it as the
            # prior the symbol's own record shrinks toward. The symbol's own events are
            # removed from the region counts so its record isn't double-weighted.
            if rkey in rstats.index and int(rstats.loc[rkey, "n"]) >= REGION_MIN:
                r = rstats.loc[rkey]
                n_reg = float(r["n"]) - n_own
                if n_reg > 0:
                    prior10 = common.eb_blend(float(r["up10_sum"]) - k10, n_reg, g10)
                    prior20 = common.eb_blend(float(r["up20_sum"]) - k20, n_reg, g20)
                    scope = "region"
                    n_pool = int(r["n"])
                    exp10, exp20 = float(r["exp10"]), float(r["exp20"])
                    exp_r10 = rexp_r.get(rkey, exp_r10)

            b10 = common.eb_blend(k10, n_own, prior10)
            b20 = common.eb_blend(k20, n_own, prior20)
            up10 = float(min(100.0, max(0.0, b10))) if np.isfinite(b10) else None
            up20 = float(min(100.0, max(0.0, b20))) if np.isfinite(b20) else None

        # symbol's own unconditional base rate, EB-blended toward the global one
        k_b, n_b = base_k.get(sym, (0.0, 0.0))
        base_up10 = common.eb_blend(k_b, n_b, glob_base, m=BASE_M) if n_b else None
        # Edge is measured IN THE PATTERN'S OWN DIRECTION, so + always means "the
        # pattern did what it claims". A raw up10 - base_up10 would score a bearish
        # pattern highest precisely when it FAILED (price rose anyway) and the
        # frontend would paint that green. Bear patterns are therefore scored on
        # their down-rate: (100 - up10) - (100 - base_up10) == base_up10 - up10.
        edge10 = None
        if up10 is not None and base_up10 is not None and np.isfinite(base_up10):
            edge10 = (up10 - base_up10) if e["dir"] == "bull" else (base_up10 - up10)

        # current-regime pool (global, measured, no blend; hidden if thin)
        up10_reg = None
        rgkey = (pat, s2, cur_regime)
        if rgkey in gregime.index and int(gregime.loc[rgkey, "n"]) >= REGIME_MIN:
            up10_reg = float(gregime.loc[rgkey, "up10_rate"]) * 100.0

        rows.append({
            # ---- common fields
            "symbol": sym,
            "name": (u["name"] if u is not None else sym),
            "sector": (u["sector"] if u is not None else None),
            "close": common.rnd(df["close"].iloc[-1], 2),
            "avg_vol20": common.rnd(avv, 0),
            "avg_val20": common.rnd(avval, 0),
            "days_to_earnings": common.days_to_earnings(uni, sym, as_of),
            # ---- event
            "region": (region if region != "—" else None),
            "pattern": pat,
            "dir": e["dir"],
            "days_ago": e["days_ago"],
            "trend_ctx": e["trend_ctx"],
            "side200": s2,
            "rvol": common.rnd(e["rvol"], 2),
            "atr_pct": common.rnd(e["atr_pct"], 1),
            "fib_zone": _fib_zone(df, e["i"], float(df["close"].iloc[e["i"]])),
            # ---- measured odds
            "n_own": n_own,
            "n_pool": n_pool,
            "up10": common.rnd(up10, 1),
            "up20": common.rnd(up20, 1),
            "exp10": common.rnd(exp10, 1),
            "exp20": common.rnd(exp20, 1),
            "exp_r10": common.rnd(exp_r10, 2),
            "base_up10": common.rnd(base_up10, 1),
            "edge10": common.rnd(edge10, 1),
            "up10_regime": common.rnd(up10_reg, 1),
            "regime": cur_regime,
            "pool_scope": scope,
        })

    method = (
        "Each pattern is defined quantitatively in ATR(14) units, never by eye: hammer = "
        "lower shadow >= 2x the body with an upper shadow <= 30% of the range and the body "
        "in the top third, printed after a 10-bar decline of at least 1.5 ATR (shooting star "
        "is the mirror after a 1.5 ATR rise); engulfing = a real body >= 0.5 ATR that fully "
        "covers the prior opposite body after a >= 1 ATR counter-move over the prior 5 bars; "
        "morning/evening star = a >= 0.8 ATR body, then a <= 0.3 ATR body holding entirely "
        "beyond that bar's body midpoint, then a >= 0.5 ATR opposite body closing back past "
        "the same midpoint (no literal price gap is required — daily bars rarely gap and the "
        "strict-gap version fires on 0.02% of bars); piercing/dark cloud "
        "= the same but closing only past the midpoint of the prior >= 0.5 ATR body without "
        "engulfing it; harami = a body <= half of the prior >= 0.5 ATR opposite body and "
        "contained inside it; doji = body <= 10% of a range that is itself >= 0.8 ATR, kept "
        "only when it follows a 1.5 ATR move (its direction is implied by that context, "
        "bullish after a decline); three white soldiers / black crows = three same-colour "
        "bodies >= 0.5 ATR each closing beyond the last with shadows <= 30% of range. Every "
        "prior-move gate is measured on the bar BEFORE the pattern starts, so the pattern's "
        "own bars never manufacture the context that qualifies them, and where several "
        "patterns complete on one bar the most specific (3-bar > 2-bar > 1-bar) is listed. "
        "All odds are measured base rates from every historical occurrence in this universe "
        "(entry = the completion close): events are pooled by pattern x side of the 200-day "
        "SMA, the region pool is shrunk toward the global pool (a region needs >= 30 events "
        "or it is skipped), and the symbol's own record is then empirical-Bayes blended "
        "toward that prior with M=20 pseudo-observations — R or G in the Pool column tells "
        "you which layer backed the number. Edge10 is the headline and is measured in the "
        "pattern's OWN direction: a bullish candle scores its 10-day up-rate minus that "
        "stock's own unconditional up-rate, a bearish candle scores the mirror (its down-rate "
        "minus the stock's own down-rate). Positive therefore always means the candle did "
        "what it claims and negative means it inverted — a bullish candle on a name that "
        "rises 56% of the time anyway shows a near-zero edge. Treat anything inside +/-2pp "
        "as noise. Up 10d stays the RAW up-rate, so on a bearish row a high Up 10d and a "
        "negative Edge10 are the same fact: the pattern failed. Fib zone is shown as "
        "location context only; fib levels measured no edge on this universe (2026-07-10 "
        "audit). These are in-sample, survivorship-biased base rates, not investment advice."
    )

    # ---------------- sanity checks before writing
    for r in rows:
        for f in ("up10", "up20", "base_up10", "up10_regime"):
            assert r[f] is None or 0 <= r[f] <= 100, (r["symbol"], f, r[f])
        assert r["dir"] in ("bull", "bear"), r
        assert r["days_ago"] in (0, 1, 2), r
        assert r["pool_scope"] in ("region", "global"), r
        assert r["fib_zone"] is None or r["fib_zone"] in FIB_BANDS, r

    extra = {
        "pattern_counts": {p: int(raw_counts[p]) for p in PATTERN_BARS},
        "n_events": int(len(hist)),
        "regime": cur_regime,
    }
    common.write_json(config.WEB_DATA_DIR / "candles.json", rows, method, as_of, extra)

    # ---------------- report
    print("\nper-pattern historical events / % of bars / pooled global up10 / up20:")
    for p in SPECIFICITY:
        sub = hist[hist["pattern"] == p]
        pct = raw_counts[p] / total_bars * 100.0 if total_bars else 0.0
        flag = "" if 0.1 <= pct <= 2.0 else "  <-- OUTSIDE 0.1-2% BAND"
        u10 = sub["up10"].mean() * 100 if len(sub) else float("nan")
        u20 = sub["up20"].mean() * 100 if len(sub) else float("nan")
        print(f"  {p:<14} {raw_counts[p]:>7,}  {pct:5.2f}%   "
              f"up10 {u10:5.1f}%  up20 {u20:5.1f}%{flag}")
    if rows:
        rdf = pd.DataFrame(rows)
        print("\nlive rows by pattern:")
        print(rdf["pattern"].value_counts().to_string())
        print(f"\nmedian edge10 by pattern:\n"
              f"{rdf.groupby('pattern')['edge10'].median().round(1).to_string()}")
        print(f"\npool scope: {rdf['pool_scope'].value_counts().to_dict()}")
    print(f"\nregime now: {cur_regime}   runtime {time.time()-t0:.0f}s")
    return rows


if __name__ == "__main__":
    if "--check-fwd" in sys.argv:
        _verify_fwd(common.load_panel())
    scan()
