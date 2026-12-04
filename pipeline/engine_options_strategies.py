"""Options STRATEGY board — every template, every expiry bucket, ranked.

WHAT THIS IS
------------
For each symbol with a banked chain, this prices all 24 structures in
options_structures.TEMPLATES at every expiry bucket the chain can fill (near
~21d, mid ~55d, far ~120d, leaps ~300d — the owner trades out to 12 months),
gates them on liquidity, and scores each one twice:

    P_model  risk-neutral probability of profit, from the legs' own IV
    P_emp    the same probability measured on the underlying's REALISED
             distribution over the same horizon, drift-removed

and ranks on the gap. Reading order for any row is: liquidity gate, then edge,
then expectancy, then greeks. A row that fails the gate is not shown with a
worse score — it is not shown at all, because a structure you cannot exit has no
expected value worth ranking.

WHY IT READS chain_history AND NOT THE GATEWAY
---------------------------------------------
This engine touches no IBKR socket. It consumes the per-strike parquets
engine_options_ibkr.save_chain_snapshot banks each run, which means it can be
re-run, re-tuned and re-scored as often as wanted without another chain walk —
and, once the store has depth, run RETROSPECTIVELY, which is the only path this
project has to ever validating a structure. Today the store is one day deep, so
nothing here is validated; see the header of options_structures.py.

WHAT IS AND IS NOT MEASURED
---------------------------
Measured: the underlying's realised return distribution, from the local panel.
NOT measured: whether any of these structures makes money. The entry price is
today's, the exit is modelled at expiry intrinsic, and no forward P&L test
exists. Every row ships with `n_eff` and `dedrift` so the reader can see the
strength of the empirical claim rather than take the probability at face value.

Usage:
    python3 pipeline/engine_options_strategies.py                # latest banked day
    python3 pipeline/engine_options_strategies.py --date 2026-09-02
    OPT_STRAT_LIMIT=25 python3 pipeline/engine_options_strategies.py
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
import config
import options_structures as OS

OUT = config.WEB_DATA_DIR / "options_strategies.json"
# OPT_CHAIN_STORE lets this be pointed at an archive or a scratch copy without
# touching the live store — which is also how it gets tested before the real
# store has any depth.
CHAIN_STORE = Path(os.environ.get("OPT_CHAIN_STORE",
                                  config.DATA_DIR / "chain_history"))

# Empirical POP needs enough independent windows to mean anything. Overlapping
# windows make the nominal count flattering, so the gate is on n_eff (n / dte),
# not n. Below this the row still ships but carries thin_history=True and must
# not be ranked above a row that does not.
MIN_N_EFF = 40
# How many structures survive per symbol. TOP_PICKS are what the board and the
# briefing lead with; KEEP is how many stay in the file at all, so a name can
# still be opened up without shipping all ~88 of its combinations.
TOP_PICKS_PER_SYM = int(os.environ.get("OPT_STRAT_TOP", "2"))
KEEP_PER_SYM = int(os.environ.get("OPT_STRAT_KEEP", "8"))
RISK_FREE = float(os.environ.get("OPT_STRAT_RF", "0.0"))


def latest_banked_day() -> str | None:
    if not CHAIN_STORE.exists():
        return None
    days = sorted(p.name for p in CHAIN_STORE.iterdir() if p.is_dir())
    return days[-1] if days else None


def load_panel_closes(day: str | None = None) -> tuple[dict, dict]:
    """(closes, avg_val20) from the local OHLCV panel, cut at the banked day.

    POINT IN TIME: only bars dated <= `day` are used. A --date rerun (the
    retrospective path the header describes) would otherwise measure p_emp and
    avg_val20 on sessions AFTER the chain it prices: look-ahead in a validation
    run, and a mixed vintage in a regenerated board. When the banked chain is
    current (the normal nightly case) the cut changes nothing; when it is older
    than the panel, the board is measured as of the chain's own day.

    avg_val20 is 20-session mean dollar volume. It is carried on every row
    because the shared table filter drops any row without it the moment a
    dollar-liquidity threshold is set — and, more to the point, because a
    structure on a name that trades $2M a day is not a structure you can put on
    in size no matter what its chain says.
    """
    pq = pd.read_parquet(config.DATA_DIR / "ohlcv.parquet",
                         columns=["symbol", "date", "close", "volume"])
    if day:
        pq = pq[pq["date"] <= pd.Timestamp(day)]
    pq = pq.sort_values("date")
    closes, vals = {}, {}
    for sym, g in pq.groupby("symbol", sort=False):
        c = g["close"].to_numpy(dtype=float)
        closes[sym] = c
        v = g["volume"].to_numpy(dtype=float)
        n = min(20, len(c))
        if n:
            dv = c[-n:] * v[-n:]
            dv = dv[np.isfinite(dv)]
            if dv.size:
                vals[sym] = float(dv.mean())
    return closes, vals


def iso_exp(e: str) -> str | None:
    """YYYYMMDD -> YYYY-MM-DD. A board that only prints "56d" cannot be acted on."""
    e = str(e or "")
    return f"{e[:4]}-{e[4:6]}-{e[6:8]}" if len(e) == 8 and e.isdigit() else None


def load_universe_meta() -> dict:
    """symbol -> {name, sector}, so rows carry the identity columns every tab shows."""
    try:
        u = pd.read_csv(config.DATA_DIR / "universe.csv")
    except Exception:
        return {}
    return {r["symbol"]: {"name": r.get("name"), "sector": r.get("sector")}
            for r in u.to_dict("records")}


def score_one(name: str, tmpl: dict, chain: dict, expiries: dict, bucket: str,
              spot: float, closes) -> dict | None:
    """One template at one expiry bucket -> a scored row, or None if unbuildable."""
    # Re-point every leg's bucket at the one being evaluated, so the same
    # template is scored at 21, 55, 120 and 300 days rather than only where it
    # was authored. Calendars are the exception: their whole point is two
    # different expiries, so they keep the buckets the template declared.
    if tmpl.get("needs_model_exit"):
        legs = tmpl["legs"]
    else:
        legs = [(r, s, bucket, q) for (r, s, _b, q) in tmpl["legs"]]
    st, diag = OS.build_structure(name, {**tmpl, "legs": legs}, chain, spot,
                                  expiries, RISK_FREE)
    if st is None:
        return None
    ok, why = OS.liquidity_verdict(diag)
    dte = diag["dte"]
    ivs = [l.iv for l in st.legs if l.right != "S" and np.isfinite(l.iv)]
    iv_ref = float(np.mean(ivs)) if ivs else float("nan")

    pm = OS.model_pop(st, spot, iv_ref, dte, RISK_FREE) if np.isfinite(iv_ref) else None
    emp = OS.empirical_pop(st, spot, closes, dte, iv=iv_ref, r=RISK_FREE,
                           dedrift=True)
    nu = OS.neutrality(st, spot, RISK_FREE)
    ml, mp = st.max_loss_profit(spot)
    unb = st.unbounded(spot)
    bes = st.breakevens(spot)

    cost = st.net_cost()
    # UNBOUNDED LOSS HAS NO DENOMINATOR. max_loss_profit() scans a bounded price
    # grid, so it returns a FINITE worst case even for a naked short leg — and
    # dividing by that scan boundary produced numbers that read as reassuring
    # and were meaningless. Observed 2026-08-30: TXN's naked short straddle sat
    # at board rank 2 showing "a bad case costs 6% of my risk", where 6% was a
    # share of an arbitrary grid edge and the true answer is "unbounded". The
    # P&L/Risk tooltip had claimed these were blank since the column shipped;
    # they were not. Six of the fourteen unbounded rows carried a number.
    risk = (abs(ml) if (np.isfinite(ml) and ml < 0
                        and not unb["loss_unbounded"]) else None)
    ev = emp["ev"] if emp else None
    return {
        "structure": name, "bucket": bucket, "dte": dte,
        # The expiry a reader actually needs: the SHORTEST-dated leg, because
        # that is the date the position resolves on. Calendars carry two, so the
        # back leg's date is on the leg itself.
        "expiry": iso_exp(min((l.expiry for l in st.legs
                               if l.right != "S" and l.expiry), default="")),
        "direction": tmpl.get("dir"),
        "legs": [{"right": l.right, "strike": (None if l.right == "S" else l.strike),
                  "dte": l.dte, "qty": l.qty, "price": common.rnd(l.price),
                  "expiry": iso_exp(l.expiry),
                  "iv": (None if not np.isfinite(l.iv) else common.rnd(l.iv * 100))}
                 for l in st.legs],
        "net_cost": common.rnd(cost * 100),
        "credit": bool(cost < 0),
        "max_loss": (None if unb["loss_unbounded"] else common.rnd(ml * 100)),
        "max_profit": (None if unb["profit_unbounded"] else common.rnd(mp * 100)),
        "loss_unbounded": unb["loss_unbounded"],
        "profit_unbounded": unb["profit_unbounded"],
        "breakevens": [common.rnd(b) for b in bes[:4]],
        "p_model": (None if pm is None else common.rnd(pm * 100)),
        "p_emp": (None if emp is None else common.rnd(emp["pop"] * 100)),
        "edge_pp": (None if (pm is None or emp is None)
                    else common.rnd((emp["pop"] - pm) * 100)),
        # PER LOT, like net_cost / max_loss / max_profit / p05. It shipped per
        # SHARE until 2026-08-30, which put a +8.59 next to a -637 max loss on
        # the same row and read as thin expectancy against fat risk when it was
        # actually +859 against -637. One row, one currency.
        "ev_lot": (None if ev is None else common.rnd(ev * 100)),
        # unchanged: a per-share/per-share ratio is the same number per lot
        "ev_on_risk": (None if (ev is None or not risk) else common.rnd(ev / risk)),
        # the width error the moment-match corrected on this row (pre-fix
        # rescaled sd / implied sd). ~1.0 = the normalisation had nothing to do.
        "sd_ratio": (None if emp is None else common.rnd(emp.get("sd_ratio"))),
        "p05": (None if emp is None else common.rnd(emp["p05"] * 100)),
        # 5th percentile AS A FRACTION OF MAX LOSS. The dollar figure was 0.995
        # correlated with max_loss itself — the same column twice. As a share of
        # max loss it answers the question the dollar could not: how much of the
        # risk does a bad case actually consume. Long premium sits near 100%,
        # which is the point — it has no soft landing.
        "p05_pct": (None if (emp is None or not risk)
                    else common.rnd(-emp["p05"] / risk * 100)),
        "n_eff": (None if emp is None else emp["n_eff"]),
        "thin_history": bool(emp is None or emp["n_eff"] < MIN_N_EFF),
        "delta": common.rnd(nu["greeks"]["delta"]),
        "gamma": common.rnd(nu["greeks"]["gamma"]),
        "theta": common.rnd(nu["greeks"]["theta"]),
        "vega": common.rnd(nu["greeks"]["vega"]),
        "rho": common.rnd(nu["greeks"]["rho"]),
        # ---- SCALE-FREE GREEKS ------------------------------------------
        # Measured 2026-08-30: the RAW greeks rank the share price, not the
        # trade. |vega| vs close was +0.837, |theta| +0.763, |gamma| -0.692 —
        # so sorting on them mostly sorted expensive stocks to the top. Divided
        # by the risk the position actually carries they decorrelate almost
        # completely (+0.013, -0.018) and become readable as sentences:
        #   theta_on_risk  "-2.3% of my max loss decays every day"
        #   vega_on_risk   "+3.3% of my max loss per vol point"
        # Denominator is |max loss| rather than |net cost| because it is the
        # board's existing risk convention (P&L/Risk uses it) and because a
        # balanced credit structure can have a net cost near zero.
        "theta_on_risk": (None if not risk
                          else common.rnd(nu["greeks"]["theta"] / (risk * 100) * 100)),
        "vega_on_risk": (None if not risk
                         else common.rnd(nu["greeks"]["vega"] / (risk * 100) * 100)),
        # Gamma is different: dividing by risk made it WORSE (-0.566). Gamma
        # scales as 1/S, so the price level comes out by multiplying by spot,
        # which is also the standard desk convention — delta gained per 1% move.
        # That lands at +0.011 against close.
        "gamma_1pct": common.rnd(nu["greeks"]["gamma"] * spot * 0.01),
        "delta_neutral": nu["delta_neutral"], "vega_neutral": nu["vega_neutral"],
        "theta_neutral": nu["theta_neutral"], "gamma_neutral": nu["gamma_neutral"],
        "theta_sign": nu["theta_sign"], "vega_sign": nu["vega_sign"],
        "gamma_sign": nu["gamma_sign"],
        "tradeable": ok, "gate": why or None,
        # See EVIDENCE GATE below: True only where n_eff clears MIN_N_EFF.
        "evidenced": not bool(emp is None or emp["n_eff"] < MIN_N_EFF),
        "worst_spread_pct": common.rnd(diag.get("worst_spread_pct")),
        "min_short_leg_oi": diag.get("min_short_leg_oi"),
        "iv_ref": (None if not np.isfinite(iv_ref) else common.rnd(iv_ref * 100)),
    }


# ---------------------------------------------------------------- evidence gate

# EVERY EMPIRICAL NUMBER IS BLANKED WHERE THERE IS NOT ENOUGH HISTORY TO SUPPORT
# IT, rather than printed and sorted low. n_eff is history/dte, and history is
# ~2,500 bars for nearly every name, so the expiry rung decides the evidence:
#
#     near   21d -> n_eff ~119   clears MIN_N_EFF (40)   OK
#     mid    56d -> n_eff  ~44   clears MIN_N_EFF        OK, barely
#     far   126d -> n_eff  ~19   CANNOT clear it, ever   blanked
#     leaps 322d -> n_eff   ~7   CANNOT clear it, ever   blanked
#
# The far and leaps rungs were structurally incapable of clearing their own
# evidence bar at any name on any day — observed 2026-08-30, far shipped n_eff
# 2-4 and leaps shipped n_eff 1. A probability off ONE independent observation
# is not a measurement, and printing it next to a mid-rung row computed off 44
# invited exactly the comparison the number cannot support.
#
# THE ROWS ARE KEPT, NOT DROPPED. Cost, max loss, breakevens, greeks and the
# liquidity verdict are all real at 322 days and do not depend on history at
# all — and the owner's options sleeve runs out to 8-9 months, which is the
# far/leaps range. So a LEAPS row still shows what the trade IS. What it no
# longer does is claim to know how often it wins.
#
# The gate is n_eff itself rather than a bucket name, so a recently-listed name
# is caught in the near and mid rungs too.
EMPIRICAL_FIELDS = ("p_emp", "edge_pp", "ev_lot", "ev_on_risk",
                    "p05", "p05_pct", "sd_ratio")


def apply_evidence_gate(r: dict) -> dict:
    """Null the empirical columns on any row that cannot support them."""
    if not r.get("evidenced"):
        for k in EMPIRICAL_FIELDS:
            r[k] = None
    return r


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None, help="banked chain day (default: latest)")
    args = ap.parse_args()

    day = args.date or latest_banked_day()
    if not day:
        print(f"SKIP: no banked chains under {CHAIN_STORE} — this engine reads the "
              f"per-strike store that engine_options_ibkr writes each run. Nothing "
              f"to score yet; it fills on the next in-session options run.")
        return 0
    files = sorted((CHAIN_STORE / day).glob("*.parquet"))
    limit = int(os.environ.get("OPT_STRAT_LIMIT", "0"))
    if limit:
        files = files[:limit]
    if not files:
        print(f"SKIP: banked day {day} holds no symbol files.")
        return 0

    t0 = time.time()
    closes_by_sym, val_by_sym = load_panel_closes(day)
    uni = load_universe_meta()
    rows, skipped = [], {"no_closes": 0, "unbuildable": 0}
    for f in files:
        sym = f.stem
        closes = closes_by_sym.get(sym)
        if closes is None or len(closes) < 200:
            skipped["no_closes"] += 1
            continue
        df = pd.read_parquet(f)
        spot = float(df["spot"].iloc[0])
        meta = uni.get(sym, {})
        chain = OS.chain_by_expiry(df)
        expiries = OS.resolve_expiries(chain)
        # ONE ROW PER (symbol, structure, expiry) — the QA C5 key. resolve_expiries
        # maps each bucket to the nearest listed expiry at or beyond its floor, so
        # on a thin chain two buckets land on the SAME expiry (2026-09-15: mid
        # >=55d and far >=120d both resolved to the 122-DTE Jan-27 contract on
        # NTNX, UMC, URI and ROKT) and every single-expiry template was priced
        # twice, identically, under two labels: 11 duplicate rows.
        # RULE (deterministic): a colliding expiry is scored ONCE, under the
        # LONGEST bucket whose floor it clears — a 122-DTE contract is 'far', not
        # 'mid'. The two rows were identical but for the label, so no edge is
        # lost. `expiries` itself stays whole, so a calendar's declared back-month
        # bucket still resolves.
        once = {}
        for b in sorted(expiries, key=lambda b: OS.EXPIRY_BUCKETS[b]):
            once[expiries[b]] = b            # a longer floor overwrites a shorter
        eval_buckets = list(once.values())
        for name, tmpl in OS.TEMPLATES.items():
            buckets = ["near"] if tmpl.get("needs_model_exit") else eval_buckets
            for b in buckets:
                r = score_one(name, tmpl, chain, expiries, b, spot, closes)
                if r is None:
                    skipped["unbuildable"] += 1
                    continue
                apply_evidence_gate(r)
                r["symbol"] = sym
                # identity columns the shared table renderer expects on every tab
                r["name"] = meta.get("name") or sym
                r["sector"] = meta.get("sector") or ""
                r["close"] = common.rnd(spot)
                r["avg_val20"] = common.rnd(val_by_sym.get(sym))
                rows.append(r)

    # RANKING. Tradeable first, then thin-history last, then by edge. EV is the
    # tiebreak and not the primary key: EV is denominated in the structure's own
    # cost, so ranking on it alone just surfaces the biggest positions.
    rows.sort(key=lambda r: (
        not r["tradeable"], r["thin_history"],
        -(r["edge_pp"] if r["edge_pp"] is not None else -99),
        -(r["ev_on_risk"] if r["ev_on_risk"] is not None else -99)))
    # Materialise the ordering as a field. The board's default sort is a SINGLE
    # column, so without this the UI re-sorted on edge alone and floated gated,
    # thin-history rows to the top — the two things the ranking exists to push
    # down. Rank carries the whole ordering; edge_pp stays independently
    # sortable for anyone who wants it raw.
    # ---- PER-SYMBOL CAP ---------------------------------------------------
    # 24 templates x 4 expiry buckets is ~88 rows per name, and a board that
    # shows all of them is not a board. Observed 2026-08-30: SNDK alone filled
    # 35 visible rows, every one of them with NEGATIVE edge — a name with
    # nothing to offer was outshouting every name that did, purely by row count.
    #
    # So each symbol is ranked WITHIN ITSELF on the same key the board uses, the
    # best TOP_PICKS_PER_SYM are flagged as picks, and the tail beyond
    # KEEP_PER_SYM is dropped from the payload entirely. Dropping rather than
    # hiding matters: it takes the file from ~10.6k rows to ~1k, and a row that
    # is never the answer for its own name is never the answer at all.
    #
    # A symbol with NO row clearing the gates contributes nothing. That is the
    # intended outcome — "nothing here today" is a real answer and this board
    # should be able to give it.
    from collections import defaultdict
    by_sym = defaultdict(list)
    for r in rows:
        by_sym[r["symbol"]].append(r)
    kept = []
    for sym, rs in by_sym.items():
        for j, r in enumerate(rs, 1):        # rs is already in board order
            r["sym_rank"] = j
            r["top_pick"] = bool(j <= TOP_PICKS_PER_SYM and r["tradeable"]
                                 and not r["thin_history"]
                                 and (r.get("edge_pp") or -99) > 0
                                 and (r.get("ev_lot") or -99) > 0)
            if j <= KEEP_PER_SYM:
                kept.append(r)
    rows = kept
    rows.sort(key=lambda r: (
        not r["top_pick"], not r["tradeable"], r["thin_history"],
        -(r["edge_pp"] if r["edge_pp"] is not None else -99),
        -(r["ev_on_risk"] if r["ev_on_risk"] is not None else -99)))
    for i, r in enumerate(rows, 1):
        r["rank"] = i

    # A board built off a MODELLED surface must say so in the data, not only in
    # a commit message. OPT_STRAT_DEMO stamps the payload so the UI can banner
    # it and so nobody — including a later reader of this file — mistakes a
    # demonstration for a measured board.
    demo = os.environ.get("OPT_STRAT_DEMO") or None
    payload = {
        "demo": demo,
        "as_of": day,
        "generated_at": pd.Timestamp.now().isoformat(timespec="seconds"),
        "n_symbols": len({r["symbol"] for r in rows}),
        "n_rows": len(rows),
        "n_picks": sum(1 for r in rows if r["top_pick"]),
        "top_per_symbol": TOP_PICKS_PER_SYM,
        "skipped": skipped,
        "method": METHOD,
        "rows": rows,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    # Write through a temp + os.replace, the same way archive_chains.py banks the
    # ledger. A bare write_text truncates the live file first, so a browser fetch
    # landing in that window reads a half-written 1.1MB payload, fails to parse
    # and shows the tab "Engine not run yet" — a pipeline-did-not-run message for
    # a pipeline that is running right then.
    tmp = OUT.with_suffix(OUT.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, separators=(",", ":")))
    os.replace(tmp, OUT)
    n_ok = sum(1 for r in rows if r["tradeable"])
    n_pick = sum(1 for r in rows if r["top_pick"])
    print(f"wrote {OUT}  rows={len(rows)} tradeable={n_ok} picks={n_pick} "
          f"symbols={payload['n_symbols']} ({time.time() - t0:.0f}s)")
    return 0


METHOD = (
    "Every structure in options_structures.TEMPLATES priced off the BANKED per-strike "
    "chain (data/chain_history), at every expiry bucket the chain can fill: near >=21d, "
    "mid >=55d, far >=120d, leaps >=300d. Legs are priced at bid/ask MID where a book "
    "exists and at the settlement close otherwise; strikes are real listed strikes, "
    "snapped to a target delta computed from each contract's own stored IV, and a "
    "structure whose target wing was not in the sampled chain is DROPPED rather than "
    "extrapolated. TWO PROBABILITIES SHIP, and the difference is the whole point. "
    "p_model is the risk-neutral probability of profit implied by the legs' own IV -- "
    "the number every broker screen shows, including TradingView's 'Win rate'. It "
    "contains NO EDGE by construction: it is what makes the option's price fair, and a "
    "book ranked on it earns the risk-free rate minus costs. p_emp is the same "
    "probability measured on the underlying's OWN realised return distribution over the "
    "same horizon, with DRIFT REMOVED. Dedrifting is load-bearing: measured on NVDA "
    "2026-08-29, a 13-day ATM long call scored 44.5% empirical against 31.6% model, an "
    "apparent +12.8pp edge that was almost entirely the stock's decade-long uptrend "
    "(3.27% per 13-day window). Re-centred on the risk-neutral drift the same structure "
    "scores 30.9% against 31.6% -- no edge, which is the correct answer for a fairly "
    "priced option -- while the iron condor goes to +4.9pp and the short strangle +4.2pp, "
    "consistent with the variance risk premium this platform has already measured "
    "elsewhere (options_audit: VRP>8 worth +1.18 vol points over an always-sell baseline "
    "of +1.09). WIN RATE AND EXPECTANCY DISAGREE AND EV IS THE ONE THAT MATTERS: the raw "
    "short strangle above showed a 76.5% win rate with NEGATIVE expected value, which is "
    "the classic short-premium trap and the exact reason this board does not rank on "
    "probability alone. LIQUIDITY GATES RUN FIRST, before any edge number is computed: "
    "leg OI >=250, SHORT-leg OI >=1000 (you can abandon a long option, never a short "
    "one), widest leg spread <=15% of mid. A row that fails is marked untradeable and "
    "sorted to the bottom rather than being silently rescored. n_eff is the number of "
    "INDEPENDENT empirical windows (n/dte) -- overlapping windows make the nominal count "
    "flattering, so a row under 40 is flagged thin_history and never ranked above one "
    "that is not. GREEKS are full Black-Scholes per position in contract units, validated "
    "2026-08-29 against TradingView's own strategy builder on NVDA Sep-11 217.5C: delta "
    "50.67 vs 50.40, gamma 1.70 vs 1.73, vega 16.31 vs 16.37, rho 3.59 vs 3.61, with net "
    "cost, breakeven and max loss exact; theta -36.03 vs -35.06 differs because this "
    "engine prices at r=0. Neutrality is judged on NET/GROSS exposure, which is "
    "scale-free -- 0.5 vega is nothing on a condor and everything on a single call. THE "
    "PDE CONSTRAINT IS NOT NEGOTIABLE: theta = -0.5*sigma^2*S^2*gamma for a delta-hedged "
    "book, so long gamma always costs theta, a theta-neutral position is gamma-neutral at "
    "low rates (the synthetic proves it -- long ATM call plus short ATM put is delta 100 "
    "with gamma, theta and vega exactly zero, because put-call parity makes it the "
    "stock), and vega-neutral plus theta-neutral plus LONG gamma is impossible. "
    "NOTHING HERE IS VALIDATED. The entry price is today's and the exit is modelled at "
    "expiry intrinsic; no forward P&L test of any structure exists, because that needs "
    "historical option CHAINS which nothing in this project stored before 2026-08-29 and "
    "which no IBKR subscription sells back. The chain store now accrues one day per run, "
    "so that test becomes possible with time and not before. Calendars additionally "
    "value the surviving back leg at intrinsic, which understates them -- read their "
    "payoff as a floor. European exercise is assumed throughout; US equity and ETF "
    "options are American, so deep ITM puts and calls into a dividend carry an "
    "early-exercise premium this does not model."
)


if __name__ == "__main__":
    raise SystemExit(main())
