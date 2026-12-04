"""Wing pricing: what the option market charges for a tail vs what the tape delivers.

WHY THIS EXISTS
---------------
Every other number on the options tab describes the AT-THE-MONEY vol (iv30, vrp,
term_slope, exp_move). None of them price the trade actually being put on — a
far-OTM call. For that the question is not "is 30-day vol rich", it is "does this
name reach +2 standard deviations more often than the option is priced for".

Black-Scholes prices a wing off a single constant sigma. Real names do not move
lognormally: vol clusters, so the barrier that is 2sd away under today's 20-day
realized vol is often 1sd away three weeks later. That gap is measurable, and it
is what a wing buyer is really buying.

THE DECOMPOSITION
-----------------
    wing_edge = SHAPE x VOL

  SHAPE  empirical P(touch a barrier z sd away within the option's life)
         / lognormal P(same), where "sd" uses the vol that prevailed AT THE TIME
         of each observation, not today's. Normalising by then-current vol is the
         whole point: it strips out the vol REGIME and leaves the distribution's
         SHAPE — fat tails and drift. A naive empirical/implied ratio does not do
         this and mostly reports "vol was higher in 2023" (it ranked CFG at 13x
         purely because its 3y window contains the 2023 regional-bank episode
         while its IV today is 22%).

  VOL    median realized vol over the option's remaining life / today's iv30.
         Below 1 = IV sits above what the name went on to realize = the premium
         seller's edge. This is the term SHAPE deliberately removes, put back in
         explicitly so the two forces are readable separately.

MEASURED ON THIS PANEL (139 names with IV, ~16-session horizon, 3y, 2026-08-13)
------------------------------------------------------------------------------
  SHAPE at 2.0sd   UP 2.07 [1.75, 2.46]   DOWN 1.91 [1.44, 2.46]
  SHAPE at 2.5sd   UP 3.65 [3.03, 4.39]   DOWN 3.75 [2.74, 4.90]
  VOL              median 0.84 (p25 0.72, p75 0.97)

CIs are moving-block bootstrap, 21-day blocks, CLUSTERED BY DATE over 100,035
observations on 742 dates — the same standard that killed the candlestick and
chart-pattern tabs, applied here because 16-session forward windows sampled daily
across 139 cross-correlated names are nowhere near independent.

The both-wings test is the one that matters and it is why this is not just the
bull market: drift fattens only the UPSIDE, vol-clustering fattens BOTH. At 2sd
and 2.5sd the two wings are statistically indistinguishable and both exclude 1,
so the fat tail is a genuine distributional property, not 2023-26 drift. At 1.5sd
the down wing's CI does include 1 (0.97) and the up wing's does not — that gap IS
drift, and it is the honest reason not to read the 1.5sd row as a tail statement.

Net at the 2sd wing: 2.07 x 0.84 = ~1.7. The fat tail more than paid for the
variance risk premium on this sample.

WHAT THIS IS NOT
----------------
  * Not a P&L backtest. Touching a strike is not the same as making money on the
    option: it ignores the premium paid, the path, and whether you would actually
    have sold into the touch. Read wing_edge as a PRICING diagnostic — "is this
    wing dear or cheap versus the tape" — never as an expected return.
  * The sample is 2023-08 -> 2026-08, one regime. SHAPE is regime-normalised by
    construction, which is the defence, but it is not a claim about 2008.
  * iv30 is a 30-day constant-maturity model IV applied at the near expiry's
    actual dte (22-36d here). Small mismatch, unavoidable until the term
    structure is fetched per name.
  * Barrier probabilities use intraday HIGH/LOW, so they price an American-style
    touch. A European option that finishes below the barrier after touching it
    pays nothing.

Run:  python3 pipeline/engine_options_wings.py   ->  web/data/options_wings.json
"""
import datetime as dt
import json
import sys
from math import erf, log, sqrt
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
import config

LOOKBACK = 756          # ~3y of sessions behind each name's empirical distribution
MIN_OBS = 120           # fewer forward windows than this -> no wing row
VOL_FLOOR = 0.02        # annualized RV below 2% is a data artifact, not a stock
ZS = (1.5, 2.0, 2.5)    # barriers, in sd of (vol_at_the_time x sqrt(T))
Z_HEADLINE = 2.0        # the barrier wing_edge is quoted at
BOOT_REPS = 2000
BLOCK = 21              # bootstrap block length in trading days


def _norm_cdf(z: float) -> float:
    return 0.5 * (1.0 + erf(z / sqrt(2.0)))


def p_touch_lognormal(z: float) -> float:
    """P(a driftless GBM touches a barrier z sd away before expiry).

    Reflection principle: P(max log-return >= z*sigma*sqrt(T)) = 2*N(-z). Driftless
    is the right null here — it is what a wing is priced off — and the both-wings
    test above is what establishes the empirical excess is not simply drift.
    """
    return min(1.0, 2.0 * _norm_cdf(-z))


def wing_row(sym: str, g: pd.DataFrame, opt_row: dict) -> dict | None:
    """SHAPE (both wings) + VOL factor for one name, or None if too little data."""
    g = g.sort_values("date")
    close = g["close"].to_numpy(float)
    high = g["high"].to_numpy(float)
    low = g["low"].to_numpy(float)
    n = len(close)
    dte = opt_row.get("near_dte") or 30
    horizon = max(int(round(dte * 5 / 7)), 1)        # calendar days -> sessions
    years = dte / 365.0
    iv = (opt_row.get("iv30") or 0) / 100.0
    if n < 300 or iv <= 0:
        return None

    logret = pd.Series(np.log(close)).diff()
    rv_then = (logret.rolling(20).std() * sqrt(252)).to_numpy()   # vol AT THE TIME
    fwd_max = pd.Series(high).rolling(horizon).max().shift(-horizon + 1).to_numpy()
    fwd_min = pd.Series(low).rolling(horizon).min().shift(-horizon + 1).to_numpy()
    fwd_rv = ((logret.rolling(horizon).std() * sqrt(252))
              .shift(-horizon + 1).to_numpy())                    # vol OVER THE LIFE

    start = max(260, n - LOOKBACK)
    idx = [i for i in range(start, n - horizon)
           if np.isfinite(fwd_max[i]) and np.isfinite(fwd_min[i])
           and np.isfinite(rv_then[i]) and rv_then[i] > VOL_FLOOR]
    if len(idx) < MIN_OBS:
        return None

    sd = np.array([rv_then[i] * sqrt(years) for i in idx])
    z_up = np.array([log(fwd_max[i] / close[i]) for i in idx]) / sd
    z_dn = np.array([-log(fwd_min[i] / close[i]) for i in idx]) / sd
    realized = np.array([fwd_rv[i] for i in idx if np.isfinite(fwd_rv[i])])

    row = {
        "symbol": sym,
        "name": opt_row.get("name"), "sector": opt_row.get("sector"),
        "close": opt_row.get("close"), "iv30": opt_row.get("iv30"),
        "iv_src": opt_row.get("iv_src"), "rv20": opt_row.get("rv20"),
        "near_dte": dte, "horizon": horizon, "n_obs": len(idx),
        "days_to_earnings": opt_row.get("days_to_earnings"),
        "oi_total": opt_row.get("oi_total"),
        "atm_spread_pct": opt_row.get("atm_spread_pct"),
        "vol_factor": (common.rnd(float(np.median(realized)) / iv, 2)
                       if len(realized) > 60 else None),
        "deal_pinned": deal_pinned(close),
    }
    for z in ZS:
        p = p_touch_lognormal(z)
        tag = str(z).replace(".", "")
        row[f"shape_up{tag}"] = common.rnd(float((z_up >= z).mean()) / p, 2)
        row[f"shape_dn{tag}"] = common.rnd(float((z_dn >= z).mean()) / p, 2)
    # headline: the 2sd call wing, both forces multiplied
    hz = str(Z_HEADLINE).replace(".", "")
    shape, vol = row[f"shape_up{hz}"], row["vol_factor"]
    row["wing_edge"] = common.rnd(shape * vol, 2) if (shape and vol) else None
    # wing symmetry: down-shape ÷ up-shape at 2sd. ~1 = both tails fat (a genuine
    # distributional property); well below 1 = the up-tail is drift, not tails.
    dn2 = row.get(f"shape_dn{hz}")
    row["wing_sym"] = common.rnd(dn2 / shape, 2) if (shape and dn2) else None
    # the barrier expressed in today's money, so the row names a real strike
    row["wing_strike_pct"] = common.rnd(
        (np.exp(Z_HEADLINE * iv * sqrt(years)) - 1) * 100, 1)
    row["wing_strike"] = (common.rnd(opt_row["close"] *
                                     (1 + row["wing_strike_pct"] / 100), 2)
                          if opt_row.get("close") else None)
    return row


def deal_pinned(close: np.ndarray) -> bool:
    """Is this name pinned to a pending all-cash deal price?

    Caught by AES on 2026-08-14: it topped the cheap-wing list at 11.35 with
    RV20 of 4.2% and a close frozen at $14.70-14.73 for weeks. That is not a
    quiet utility, it is a stock trading at an announced takeout price.

    Deal stocks break the entire premise of this engine. Their forward
    distribution is not a diffusion — it is a step function: the deal closes at
    $X (return ~0) or it breaks and the stock gaps down. The 3-year empirical
    window still holds the name's normal pre-announcement trading, so SHAPE is
    computed off a regime that no longer exists, while today's IV reflects the
    pin. The ratio of the two is arithmetic, not an edge, and no wing model
    prices what a far-OTM call on a deal stock actually is: a bet on a topping
    bid. Exclude them rather than rank them.

    Rule: recent realized vol has collapsed to a small fraction of this name's
    own trailing-year normal, AND price is confined to a very tight band.
    Both conditions, so an ordinarily calm stock is not swept up.
    """
    if len(close) < 280:
        return False
    lr = pd.Series(np.log(close)).diff()
    rv = (lr.rolling(20).std() * sqrt(252))
    recent = float(rv.iloc[-1])
    normal = float(rv.iloc[-252:-21].median())
    if not (np.isfinite(recent) and np.isfinite(normal)) or normal <= 0:
        return False
    tail = close[-20:]
    band = (tail.max() - tail.min()) / np.median(tail)
    return recent < 0.30 * normal and band < 0.04


def verdict(row: dict) -> str:
    """One word per name. Liquidity gates first — an edge you cannot trade is not one."""
    if row.get("deal_pinned"):
        return "deal_pinned"       # step function, not a diffusion — see deal_pinned()
    oi, spread = row.get("oi_total"), row.get("atm_spread_pct")
    if (oi is not None and oi < 5000) or (spread is not None and spread > 12):
        return "untradeable"
    e, earn = row.get("wing_edge"), row.get("days_to_earnings")
    if e is None:
        return "no_read"
    if earn is not None and 0 <= earn <= row.get("near_dte", 30):
        # an earnings print inside the option's life makes the 3y unconditional
        # distribution the wrong reference — most of those windows had no event
        return "earnings_inside"
    # PER-NAME drift check — the pooled both-wings test cannot do this job.
    # Pooled, both wings are fat (2.07 up / 1.91 down at 2sd), which is what
    # establishes fat tails over drift IN AGGREGATE. But a SINGLE name can carry a
    # fat up-wing and a thin down-wing, and that combination is not a tail property
    # at all — it is a stock that trended hard over the 3y window, so upside
    # excursions look fat and downside ones look thin. AEP (3.61 up / 0.75 down) and
    # RGTI (3.21 / 0.62) both topped the cheap list on exactly that pattern. Buying
    # their calls is a momentum bet wearing a volatility costume: it may well work,
    # but it is not the claim "this wing is underpriced", so it gets its own label
    # rather than a rank. Compare ABBV (3.03 / 1.99) — fat on both sides, genuine.
    up, dn = row.get("shape_up20"), row.get("shape_dn20")
    if up is not None and dn is not None and up >= 1.5 and dn < 1.0:
        return "drift_driven"
    if e >= 1.5:
        return "wing_cheap"
    if e <= 0.8:
        return "wing_rich"
    return "fair"


def date_clustered_ci(panel: pd.DataFrame, z: float, col: str,
                      reps: int = BOOT_REPS, seed: int = 7) -> tuple:
    """95% CI on the pooled SHAPE factor, moving-block bootstrap over DATES.

    Overlapping forward windows across correlated names are not independent; the
    project's candle/chartpat audits measured the SE inflation at 1.7-2.4x. Blocks
    are drawn over the date axis so an entire market-wide day moves together.
    """
    p = p_touch_lognormal(z)
    days = np.sort(panel["date"].unique())
    di = {d: i for i, d in enumerate(days)}
    by_day = {i: grp for i, grp in panel.assign(
        _i=panel["date"].map(di)).groupby("_i")}
    n_blocks = int(np.ceil(len(days) / BLOCK))
    starts = np.arange(0, max(1, len(days) - BLOCK))
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(reps):
        picks = rng.choice(starts, size=n_blocks, replace=True)
        ii = np.concatenate([np.arange(s, min(s + BLOCK, len(days))) for s in picks])
        frames = [by_day[i] for i in ii if i in by_day]
        if not frames:
            continue
        s = pd.concat(frames)
        out.append(float((s[col] >= z).mean()) / p)
    lo, hi = np.percentile(out, [2.5, 97.5])
    return round(float(lo), 2), round(float(hi), 2)


METHOD = (
    "wing_edge = SHAPE x VOL, the two forces that set a far-OTM option's value, "
    "measured separately so they can be read separately. SHAPE = empirical "
    "probability of TOUCHING a barrier 2 standard deviations away within the near "
    "expiry, divided by the driftless-lognormal probability of the same (2*N(-z), "
    "reflection principle). Crucially the barrier is measured in standard deviations "
    "of the volatility that prevailed AT THE TIME of each historical observation, not "
    "today's — that normalisation strips the vol REGIME out and leaves the "
    "distribution's SHAPE, which is what Black-Scholes gets wrong. A naive "
    "empirical-vs-implied ratio skips this and mostly reports that vol used to be "
    "higher. VOL = median realized vol over the option's remaining life divided by "
    "today's iv30; below 1 means IV sits above what the name went on to realize, which "
    "is the premium seller's edge and the exact term SHAPE removes. Barriers use "
    "intraday high/low, so these are American-style TOUCH probabilities. Measured on "
    "this panel (139 names, ~16-session horizon, 3y): SHAPE at 2sd is 2.07 [1.75, 2.46] "
    "on the call wing and 1.91 [1.44, 2.46] on the put wing; at 2.5sd, 3.65 [3.03, 4.40] "
    "and 3.75 [2.74, 4.90]. "
    "VOL runs 0.84 median. CIs are moving-block bootstrap, 21-day blocks, clustered by "
    "DATE across 100,035 observations on 742 dates — the same standard that retired the "
    "candlestick and chart-pattern tabs, applied because overlapping forward windows on "
    "correlated names are far from independent. THE BOTH-WINGS TEST IS THE POINT: drift "
    "fattens only the upside, vol-clustering fattens both, and at 2sd and 2.5sd the two "
    "wings are statistically indistinguishable with both CIs excluding 1 — so the fat "
    "tail is a distributional property, not 2023-26 bull drift. At 1.5sd the put wing's "
    "CI does include 1 while the call wing's does not; that asymmetry IS drift, so the "
    "1.5sd row is not a tail statement. LIMITS: this is a PRICING diagnostic, not a "
    "P&L backtest — a touch is not a profit, it ignores the premium paid, the path, and "
    "whether you would have sold into it. The sample is one regime (SHAPE's "
    "regime-normalisation is the defence, not a claim about 2008). Names with earnings "
    "inside the option's life are tagged separately because the unconditional 3y "
    "distribution is the wrong reference for them. Liquidity gates run before any edge "
    "is shown: sampled OI < 5,000 or ATM spread > 12% of mid = untradeable, full stop."
)


def main():
    opt_path = config.WEB_DATA_DIR / "options.json"
    opt = json.loads(opt_path.read_text())
    as_of = opt["as_of"]
    src = {r["symbol"]: r for r in opt["rows"]
           if r.get("iv30") and r.get("near_dte")}
    print(f"options.json {as_of}: {len(opt['rows'])} rows, "
          f"{len(src)} with iv30 + horizon", flush=True)
    if not src:
        print("no rows carry an IV — nothing to price. "
              "Fix the chain/IV coverage first.", flush=True)
        return 1

    long = pd.read_parquet(config.OHLCV_PARQUET,
                           columns=["symbol", "date", "close", "high", "low"])
    long = long[long["symbol"].isin(src)]
    long["date"] = pd.to_datetime(long["date"])

    rows, panel = [], []
    for sym, g in long.groupby("symbol"):
        r = wing_row(sym, g, src[sym])
        if r is None:
            continue
        r["verdict"] = verdict(r)
        rows.append(r)
        # keep the raw z-scores for the pooled, date-clustered CI
        gg = g.sort_values("date")
        panel.append(_z_panel(gg, src[sym]))
    if not rows:
        print("no name had enough history", flush=True)
        return 1
    P = pd.concat([p for p in panel if p is not None], ignore_index=True)

    print(f"\npriced {len(rows)} names   pooled obs {len(P):,} "
          f"over {P['date'].nunique()} dates", flush=True)
    pooled = {}
    for z in ZS:
        tag = str(z).replace(".", "")
        up = float((P["z_up"] >= z).mean()) / p_touch_lognormal(z)
        dn = float((P["z_dn"] >= z).mean()) / p_touch_lognormal(z)
        ci_u = date_clustered_ci(P, z, "z_up")
        ci_d = date_clustered_ci(P, z, "z_dn")
        pooled[f"z{tag}"] = {"z": z, "lognormal_pct": round(100 * p_touch_lognormal(z), 2),
                             "shape_up": round(up, 2), "ci_up": list(ci_u),
                             "shape_dn": round(dn, 2), "ci_dn": list(ci_d),
                             "both_wings_fat": bool(ci_u[0] > 1 and ci_d[0] > 1)}
        print(f"  z={z}sd  UP {up:.2f} [{ci_u[0]}, {ci_u[1]}]   "
              f"DOWN {dn:.2f} [{ci_d[0]}, {ci_d[1]}]   "
              f"{'BOTH WINGS FAT' if ci_u[0] > 1 and ci_d[0] > 1 else 'up-only (drift)'}",
              flush=True)

    out = {"as_of": as_of, "method": METHOD, "pooled": pooled,
           "rows": [common._clean(r) for r in rows]}
    dest = config.WEB_DATA_DIR / "options_wings.json"
    dest.write_text(json.dumps(out, separators=(",", ":")))
    print(f"\nwrote {dest}  rows={len(rows)}", flush=True)

    tally = pd.Series([r["verdict"] for r in rows]).value_counts()
    print("\nverdicts:\n" + tally.to_string())
    cheap = sorted((r for r in rows if r["verdict"] == "wing_cheap"),
                   key=lambda r: -(r["wing_edge"] or 0))[:10]
    if cheap:
        print("\ntop wing_cheap (2sd call; liquid, no earnings inside, both wings fat):")
        for r in cheap:
            print(f"  {r['symbol']:6s} {r['wing_edge']:5.2f} = shape {r['shape_up20']:.2f}"
                  f" x vol {r['vol_factor']:.2f}  sym {r['wing_sym']:.2f}"
                  f"   +{r['wing_strike_pct']:.0f}%"
                  f" -> {r['wing_strike']}   iv {r['iv30']:.0f} rv {r['rv20']:.0f}")
    drift = sorted((r for r in rows if r["verdict"] == "drift_driven"),
                   key=lambda r: -(r["wing_edge"] or 0))[:6]
    if drift:
        print("\nexcluded as drift_driven (up-wing fat, down-wing thin -> trend, not tails):")
        for r in drift:
            print(f"  {r['symbol']:6s} up {r['shape_up20']:.2f} / dn {r['shape_dn20']:.2f}"
                  f"  sym {r['wing_sym']:.2f}   (would have ranked {r['wing_edge']:.2f})")
    return 0


def _z_panel(g: pd.DataFrame, opt_row: dict):
    """Per-observation standardized excursions, for the pooled bootstrap."""
    close = g["close"].to_numpy(float)
    high = g["high"].to_numpy(float)
    low = g["low"].to_numpy(float)
    dates = g["date"].to_numpy()
    n = len(close)
    dte = opt_row.get("near_dte") or 30
    horizon = max(int(round(dte * 5 / 7)), 1)
    years = dte / 365.0
    if n < 300:
        return None
    logret = pd.Series(np.log(close)).diff()
    rv_then = (logret.rolling(20).std() * sqrt(252)).to_numpy()
    fwd_max = pd.Series(high).rolling(horizon).max().shift(-horizon + 1).to_numpy()
    fwd_min = pd.Series(low).rolling(horizon).min().shift(-horizon + 1).to_numpy()
    start = max(260, n - LOOKBACK)
    idx = [i for i in range(start, n - horizon)
           if np.isfinite(fwd_max[i]) and np.isfinite(fwd_min[i])
           and np.isfinite(rv_then[i]) and rv_then[i] > VOL_FLOOR]
    if len(idx) < MIN_OBS:
        return None
    sd = np.array([rv_then[i] * sqrt(years) for i in idx])
    return pd.DataFrame({
        "date": pd.to_datetime([dates[i] for i in idx]),
        "z_up": np.array([log(fwd_max[i] / close[i]) for i in idx]) / sd,
        "z_dn": np.array([-log(fwd_min[i] / close[i]) for i in idx]) / sd,
    })


if __name__ == "__main__":
    sys.exit(main())
