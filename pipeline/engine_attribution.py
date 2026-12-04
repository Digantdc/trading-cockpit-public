"""pipeline/engine_attribution.py -> web/data/attribution.json

Return attribution: split every name's 1-month and 3-month return into a
MARKET component, a SECTOR component and a RESIDUAL. Answers "did this move,
or did its tape move" (ROADMAP_2026H2.md Sec.4C-3 / Sec.5 model 7) — the
question the momentum columns cannot, because a raw 1M/3M return does not
say how much of it any given name actually chose.

DEFINITIONS
  market_component = beta_mkt * R_mkt          (R_mkt = the name's own
                      listing market's realised return over the window)
  sector_component = beta_sec * (R_sec - R_mkt) (R_sec = the name's own GICS
                      sector's realised return over the SAME window, in the
                      SAME market; beta_sec is the SECOND-STAGE loading on
                      the sector's move net of the market, i.e. "how much of
                      this name's market-adjusted move tracks its sector's
                      market-adjusted move")
  residual          = total_return - market_component - sector_component
                      (a PLUG, not a regression residual — see IDENTITY below)

beta_mkt and beta_sec are estimated by a two-stage OLS on daily SIMPLE
returns (not log — matching engine_rotation.py's own documented choice, so a
portfolio interpretation stays additive): stage 1 regresses the stock's
daily return on the market's; stage 2 regresses the STAGE-1 RESIDUAL on the
sector's daily EXCESS-of-market return, so a name never gets double credit
for a move its whole market already explains.

WHY THIS DOES NOT CIRCULARLY EXPLAIN A STOCK WITH ITSELF (two distinct forms)
1. TEMPORAL — beta is estimated on data STRICTLY BEFORE the window being
   attributed, never on it. Both betas come from ONE fixed estimation window:
   the 252 trading sessions ending immediately before the 3-MONTH attribution
   window starts (i.e. ending 63 sessions before the name's own last trading
   day). Since the 1-month window is the most recent 21 sessions of that same
   63-session span, this single estimation window precedes BOTH the 1M and
   3M windows being decomposed — there is no session on which beta is fit
   AND attributed. This is what the task means by "estimate beta on data
   before the window being attributed, or the decomposition is circular."
2. COMPOSITIONAL — the market/sector "tape" for name i EXCLUDES name i
   itself (a leave-one-out, cap-weighted composite: for every date, i's own
   weighted contribution is subtracted from both the numerator and the
   denominator of the weighted-average return before i's own beta is
   estimated or i's own attribution is computed). Without this, a mega-cap
   would be regressed partly against its own move — material for names that
   are a large share of a small market (a Nordic or Singapore large-cap),
   negligible but still removed for a diversified market like the US.

IDENTITY. `residual` is DEFINED as whatever is left after subtracting the
two components from the realised total return, so
  total_return == market_component + sector_component + residual
holds by construction, not by a regression fit — an attribution that does
not add up is worse than none, so this is asserted per row while building
the output AND re-verified in bulk, to floating-point tolerance, across every
written row (see the run's printed report and `identity_check` in the JSON).

WHAT total_return IS. The name's OWN realised close-to-close return over its
OWN last 21 / 63 trading sessions (position-based on its own calendar, not
the joined regression frame) — this is what a Momentum-style column would
show, independent of any regression machinery, so an attribution is always
checked against a number recognisable on its own.

CAVEATS (read before trusting a row)
- Weights are TODAY's market cap / free-float cap (from fundamentals.json,
  already FX-normalised to USD — one source of truth for size across this
  platform), held static over the whole lookback. This platform's
  fundamentals are not yet point-in-time before 2026-08-22 (ROADMAP_2026H2.md
  Sec.5), so a name that re-rated sharply within the window has a
  composite built on a weight that was not actually true throughout it.
  A name absent from fundamentals.json (no mcap) gets a nominal weight of
  1.0 — negligible next to real caps in the billions, which effectively
  excludes it from MOVING the composite while it still receives its own row.
- A sector composite is built only for a (market, sector) pair with at least
  MIN_SECTOR_N names; below that a name gets a MARKET-ONLY (2-way) split —
  sector_component is null, residual absorbs whatever would have been
  sector-specific, and the identity still holds (2 terms instead of 3). Flag:
  `has_sector`.
- A name needs EST_WIN + WIN_3M (315) trading sessions of usable, dated
  overlap with its market's composite to get ANY row; thinly-traded or
  recently-listed names are silently absent rather than shipped on a window
  that quietly regressed shorter than its label (the same discipline
  engine_rotation.py documents for its own beta columns).
- The window used for beta estimation and the window used for the realised
  R_mkt / R_sec figures both come from the INNER-JOINED daily frame (dates
  where the stock, market composite and — if used — sector composite all
  have a value); `total_return` comes from the stock's OWN raw closes and
  can in rare cases (a handful of missing composite days inside an
  otherwise-liquid name) span a session or two more than the joined window.
  This never breaks the identity (residual absorbs it); it can very slightly
  blur which exact sessions market_component "is for" on an illiquid name.
- No two-way (date x symbol) clustering, no transaction costs, no dividends
  in the return (close-to-close price return, matching every other momentum
  figure already on this platform).
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import common
import share_classes

WIN_1M = 21
WIN_3M = 63
EST_WIN = 252
TRIM_DAYS = 650          # calendar days of ohlcv kept in memory: >= EST_WIN+WIN_3M
                          # (315) trading sessions with generous slack for holidays
MIN_MARKET_N = 20        # below this a "market" composite is not a market
MIN_SECTOR_N = 6         # >=5 OTHER names besides the subject
TOP_N = 10


def _ols_beta(x, y):
    """(beta, r2) of y ~ a + beta*x by OLS, or (None, None) if x has no
    variance. r2 in [0, 1] via the squared correlation (equivalent to the
    usual SSE/SST form for a single-regressor OLS fit)."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if len(x) < 2:
        return None, None
    vx = float(np.var(x, ddof=1))
    if not (np.isfinite(vx) and vx > 0):
        return None, None
    cov = float(np.cov(x, y, ddof=1)[0, 1])
    beta = cov / vx
    vy = float(np.var(y, ddof=1))
    if not (np.isfinite(vy) and vy > 0):
        return beta, 0.0
    corr = cov / np.sqrt(vx * vy)
    return beta, float(np.clip(corr * corr, 0.0, 1.0))


def _weight_map():
    """symbol -> (mcap, mcap_ff) in USD, read directly from the fundamentals
    snapshot. Independent re-read of the same JSON engine_rotation.py's own
    `_mcap_map` uses (fundamentals.json is a data artifact, not code — this
    keeps the two engines decoupled, per lane rules, while still using the
    ONE source of truth for size the rest of the platform already agreed on:
    fetch_fundamentals divides local cap by the live FX rate before writing,
    so every market's cap is already comparable here.

    COMPOSITE WEIGHTS COUNT EACH COMPANY ONCE (2026-09-17): a second listing
    (dup_lines.json `symbols`) weighs 0.0 — it still gets its own row, against
    a tape it no longer moves — and an A+H line weighs its CLASS cap (`split`
    w_cap), so ICBC moves the Hong Kong tape by its H-shares only."""
    path = config.WEB_DATA_DIR / "fundamentals.json"
    if not path.exists():
        print("  NOTE: no fundamentals.json — falling back to equal weights everywhere")
        return {}
    try:
        rows = json.loads(path.read_text()).get("rows") or {}
    except Exception as e:                                     # noqa: BLE001
        print(f"  NOTE: fundamentals.json unreadable ({type(e).__name__}) — "
              "falling back to equal weights everywhere")
        return {}
    dups, split = share_classes.load_lines()
    out = {}
    for k, v in rows.items():
        if not v.get("mcap"):
            continue
        if k in dups:
            out[k] = (0.0, 0.0)
            continue
        w = (split.get(k) or {}).get("w_cap") or 1.0
        out[k] = (v["mcap"] * w, v["mcap_ff"] * w if v.get("mcap_ff") else None)
    return out


def _weight_of(wraw, sym):
    """Free-float first, full cap second, nominal 1.0 for a name with no cap —
    and an explicit 0.0 for a second listing, which `or` would turn into 1.0."""
    mc, ff = wraw.get(sym, (None, None))
    if mc == 0.0:
        return 0.0
    return ff or mc or 1.0


def _build_excl(ret_df, w):
    """T x N daily-return DataFrame, weight Series aligned to its columns ->
    T x N DataFrame of the LEAVE-ONE-OUT weighted-average composite return:
    column j at row t is the weighted mean of every OTHER column present at
    t. Fully vectorised: one pass builds the full weighted sum/weight, then
    every column's exclusion is that column's own contribution subtracted
    back out (no per-symbol loop needed for this step)."""
    present = ret_df.notna()
    wp = present.mul(w, axis=1)
    contrib = ret_df.fillna(0.0).mul(w, axis=1)
    num = contrib.sum(axis=1)
    den = wp.sum(axis=1)
    excl_num = num.values[:, None] - contrib.values
    excl_den = den.values[:, None] - wp.values
    with np.errstate(divide="ignore", invalid="ignore"):
        excl = excl_num / excl_den
    return pd.DataFrame(excl, index=ret_df.index, columns=ret_df.columns)


def run():
    t0 = time.time()
    long = pd.read_parquet(config.OHLCV_PARQUET, columns=["symbol", "date", "close"])
    long["date"] = pd.to_datetime(long["date"])
    as_of = long["date"].max()
    cutoff = as_of - pd.Timedelta(days=TRIM_DAYS)
    long = long[long["date"] >= cutoff]
    long = long.sort_values(["symbol", "date"])
    long = long[~long.duplicated(["symbol", "date"], keep="last")]
    print(f"ohlcv trimmed to {len(long):,} rows since {cutoff.date()} ({time.time()-t0:.1f}s)")

    uni = common.load_universe()
    wraw = _weight_map()

    market_counts = uni["region"].value_counts()
    markets_ok = market_counts[market_counts >= MIN_MARKET_N].index.tolist()
    print(f"markets: {len(markets_ok)} clear the {MIN_MARKET_N}-name floor "
          f"(of {uni['region'].nunique()} region labels)")

    rows = []
    market_summary = {}
    id_err = {"1m": 0.0, "3m": 0.0}

    for region in markets_ok:
        syms = uni.index[uni["region"] == region].tolist()
        sub = long[long["symbol"].isin(syms)]
        if sub.empty:
            continue
        piv = sub.pivot(index="date", columns="symbol", values="close").sort_index()
        ret = piv.pct_change(fill_method=None)
        cols = list(ret.columns)
        if len(cols) < MIN_MARKET_N:
            continue
        w = pd.Series({s: _weight_of(wraw, s) for s in cols})
        mkt_excl = _build_excl(ret, w)

        sector_of = uni["sector"].reindex(cols)
        sec_excl = pd.DataFrame(index=ret.index, columns=cols, dtype=float)
        for sec, members in sector_of.groupby(sector_of).groups.items():
            members = [m for m in members if m in cols]
            if len(members) < MIN_SECTOR_N:
                continue
            sec_excl[members] = _build_excl(ret[members], w[members])

        n_hist = n_sec = 0
        for sym in cols:
            s = ret[sym]
            m = mkt_excl[sym]
            has_sector = sec_excl[sym].notna().any()
            if has_sector:
                frame = pd.concat([s.rename("s"), m.rename("m"),
                                   sec_excl[sym].rename("sec")], axis=1).dropna()
            else:
                frame = pd.concat([s.rename("s"), m.rename("m")], axis=1).dropna()
            if len(frame) < EST_WIN + WIN_3M:
                continue
            n_hist += 1
            est = frame.iloc[-(WIN_3M + EST_WIN):-WIN_3M]
            beta_mkt, r2_mkt = _ols_beta(est["m"], est["s"])
            if beta_mkt is None:
                continue
            beta_sec = r2_sec = None
            if has_sector:
                resid_est = est["s"] - beta_mkt * est["m"]
                sec_excess_est = est["sec"] - est["m"]
                beta_sec, r2_sec = _ols_beta(sec_excess_est, resid_est)
                if beta_sec is not None:
                    n_sec += 1

            px = piv[sym].dropna()
            out = {"symbol": sym, "market": region,
                   "sector": (sector_of.get(sym) if pd.notna(sector_of.get(sym)) else None),
                   "beta_mkt": common.rnd(beta_mkt, 2), "r2_mkt": common.rnd(r2_mkt * 100, 1),
                   "beta_sec": common.rnd(beta_sec, 2) if beta_sec is not None else None,
                   "r2_sec": common.rnd(r2_sec * 100, 1) if r2_sec is not None else None,
                   "has_sector": bool(beta_sec is not None)}
            for lbl, win in (("1m", WIN_1M), ("3m", WIN_3M)):
                if len(px) < win + 1:
                    continue
                attr_win = frame.iloc[-win:]
                total = float(px.iloc[-1] / px.iloc[-1 - win] - 1)
                r_mkt = float((1 + attr_win["m"]).prod() - 1)
                mkt_c = beta_mkt * r_mkt
                if beta_sec is not None:
                    r_sec = float((1 + attr_win["sec"]).prod() - 1)
                    sec_c = beta_sec * (r_sec - r_mkt)
                else:
                    sec_c = 0.0
                resid_c = total - mkt_c - sec_c
                err = abs(total - (mkt_c + sec_c + resid_c))
                assert err < 1e-7, f"{sym} {lbl}: identity broke by {err:.3e}"
                id_err[lbl] = max(id_err[lbl], err)
                out[f"ret_{lbl}"] = common.rnd(total * 100, 3)
                out[f"mkt_{lbl}"] = common.rnd(mkt_c * 100, 3)
                out[f"sec_{lbl}"] = common.rnd(sec_c * 100, 3) if beta_sec is not None else None
                out[f"resid_{lbl}"] = common.rnd(resid_c * 100, 3)
            if "ret_1m" in out or "ret_3m" in out:
                rows.append(out)

        market_summary[region] = {"n_universe": len(cols), "n_attributed": n_hist,
                                   "n_with_sector": n_sec}
        print(f"  {region:<14} names={len(cols):<5} attributed={n_hist:<5} "
              f"with_sector_beta={n_sec}")

    print(f"total rows: {len(rows):,}  ({time.time()-t0:.0f}s)")

    # ---- bulk re-verification of the identity, independent of the per-row assert
    rdf = pd.DataFrame(rows)
    for lbl in ("1m", "3m"):
        tot = rdf[f"ret_{lbl}"].astype(float)
        mkt = rdf[f"mkt_{lbl}"].astype(float)
        sec = rdf[f"sec_{lbl}"].astype(float).fillna(0.0)
        res = rdf[f"resid_{lbl}"].astype(float)
        err = (tot - (mkt + sec + res)).abs()
        print(f"  bulk identity check {lbl}: max|err|={err.max():.2e} "
              f"over {err.notna().sum():,} rows (rounded-to-3dp figures)")

    # ---- cross-sectional variance shares, per market, per horizon
    for region, summ in market_summary.items():
        g = rdf[rdf["market"] == region]
        for lbl in ("1m", "3m"):
            gg = g[g["has_sector"] & g[f"ret_{lbl}"].notna()]
            if len(gg) < 10:
                summ[f"var_share_{lbl}"] = None
                continue
            a = gg[f"mkt_{lbl}"].astype(float)
            b = gg[f"sec_{lbl}"].astype(float)
            c = gg[f"resid_{lbl}"].astype(float)
            tot = gg[f"ret_{lbl}"].astype(float)
            v_tot = float(tot.var(ddof=1))
            if not (np.isfinite(v_tot) and v_tot > 0):
                summ[f"var_share_{lbl}"] = None
                continue
            v_a, v_b, v_c = float(a.var(ddof=1)), float(b.var(ddof=1)), float(c.var(ddof=1))
            cross = v_tot - v_a - v_b - v_c
            summ[f"var_share_{lbl}"] = {
                "market": round(v_a / v_tot, 4), "sector": round(v_b / v_tot, 4),
                "residual": round(v_c / v_tot, 4), "cross_terms": round(cross / v_tot, 4),
                "n": int(len(gg)),
            }

    # ---- top movers, for eyeballing
    top_residuals = {}
    for lbl in ("1m", "3m"):
        gg = rdf[rdf[f"resid_{lbl}"].notna()].sort_values(f"resid_{lbl}")
        cols = ["symbol", "market", "sector", f"ret_{lbl}", f"mkt_{lbl}", f"sec_{lbl}", f"resid_{lbl}"]
        top_residuals[lbl] = {
            "most_negative": gg.head(TOP_N)[cols].to_dict("records"),
            "most_positive": gg.tail(TOP_N)[cols].sort_values(f"resid_{lbl}", ascending=False)[cols].to_dict("records"),
        }

    method = (
        f"Per-symbol split of the {WIN_1M}- and {WIN_3M}-session (~1M/~3M) return "
        "into MARKET, SECTOR and RESIDUAL components, all in PERCENT. market = "
        "beta_mkt * (own market's realised return over the window); sector = "
        "beta_sec * (own sector's return minus the market's, over the same "
        "window) — beta_sec is a SECOND-STAGE loading net of the market, so "
        "sector never double-counts what the market already explains; residual "
        "= ret - market - sector, DEFINED as the remainder so the three always "
        "sum to the total (asserted per row, re-verified in bulk — see the run "
        "log). Both betas are estimated ONCE per name on the 252 trading "
        f"sessions ending {WIN_3M} sessions before its own last trading day — "
        "strictly before both windows being attributed, so there is no "
        "look-ahead. Each name's market/sector 'tape' is a cap-weighted "
        "(free-float first, full cap second, else an equal nominal weight; a "
        "second listing of a company weighs zero and an A+H line its share-class "
        "cap, so each company moves its tape once) "
        "composite of every OTHER name in its own listing market / GICS "
        f"sector-in-market (leave-one-out, so a name is never partly explained "
        f"by itself); a sector needs >= {MIN_SECTOR_N} names to get its own "
        "composite, else sector is null and residual absorbs it (has_sector "
        "flags this). r2_mkt/r2_sec (0-100) are the estimation-window fit "
        "quality of each stage — trust a beta more when its r2 is not tiny. "
        f"A name needs >= {EST_WIN + WIN_3M} sessions of history to appear at "
        "all. Weights are TODAY's fundamentals snapshot, not point-in-time. "
        "Close-to-close price return, no dividends, no transaction costs."
    )
    extra = {
        "windows": {"est_win": EST_WIN, "win_1m": WIN_1M, "win_3m": WIN_3M,
                    "min_market_n": MIN_MARKET_N, "min_sector_n": MIN_SECTOR_N},
        "markets": market_summary,
        "top_residuals": top_residuals,
        "identity_check": {"max_abs_err_1m": id_err["1m"], "max_abs_err_3m": id_err["3m"]},
    }
    out_path = config.WEB_DATA_DIR / "attribution.json"
    common.write_json(out_path, rows, method, as_of, extra=extra)
    print(f"total runtime {time.time()-t0:.0f}s")


if __name__ == "__main__":
    run()
