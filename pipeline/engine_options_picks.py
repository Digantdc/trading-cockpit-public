"""Options Picks — a structure, not just a name.

WHAT THIS IS
Daily Picks answers "which stock". This answers "which OPTION, and which STRUCTURE",
which is a different question: the same bullish view is expressed by a long call when
vol is cheap and by a bull put spread when vol is rich, and getting that backwards
costs more than picking the wrong name.

It deliberately does NOT enumerate every spread by reward/risk the way a strategy
finder does. Ranking structures on R/R alone just surfaces the widest, least likely
spreads — a 10:1 payout is 10:1 because it almost never pays. Here the ANALYSIS picks
the structure and the strikes, and R/R is reported as a consequence, not a selector.

THE DECISION ORDER (and what each step actually rests on)

  1. GATES — liquidity, an IV, a chain. Hard filters, no judgement.
  2. VOL REGIME — from iv_pctile and vrp. **These are the only two inputs in this
     engine with a MEASURED forward edge**. The figures quoted in reasons and METHOD are
     READ from web/data/options_audit.json at run time (2026-10-26, after D-005: they
     used to be hard-coded from the 2026-08-14 audit and went stale). Audit of
     2026-09-24, 175,722 symbol-days, +1.65 always-sell baseline: iv_pctile<=10 buy
     +1.91 [+0.16,+4.03]; vrp>8 sell +1.28 [+0.54,+1.98]; vrp<2 buy +0.55 [+0.10,+0.92].
     Everything else below adjusts a structure the regime has already chosen.
  3. DIRECTION — trend descriptors (close vs SMA50/SMA200). **NOT MEASURED.** The
     edge-lab re-validation found momentum and MA-stack inputs flat or sign-flipping
     out-of-sample. Direction here is a lean, and it is labelled as one.
  4. STRUCTURE — the regime x direction table below.
  5. STRIKES — real chain strikes at delta targets, snapped to gamma_peak_strike when
     that sits inside the structure's range.
  6. PRICING — off real bid/ask when a quote book exists, else Black-Scholes theo.
     `px_src` says which, always.

STRUCTURE TABLE

  cheap vol + bullish    -> long_call            own convexity while it is cheap
  cheap vol + neutral    -> long_straddle        only if straddle_edge > 1
  fair vol  + bullish    -> bull_call_spread     pay fair for the long, finance with a wing
  rich vol  + bullish    -> bull_put_spread      collect rich premium, defined risk, bullish
  rich vol  + neutral    -> iron_condor          sell both sides, defined risk
  rich vol  + bearish    -> bear_call_spread
  cheap vol + bearish    -> long_put

WING ADJUSTMENTS (Tier B — sound, unmeasured)
  wing_edge > 1.3  the wing is UNDERPRICED, so it is a bad thing to be short: a
                   bull_call_spread is downgraded toward long_call.
  wing_edge < 0.8  the wing is RICH: spreads are upgraded, the short leg is a good sale.
  call_wing > 0    call side bid -> selling it pays above ATM -> favours spreads.
  short_gamma      dealer hedging AMPLIFIES moves -> favours long premium.
  long_gamma       hedging DAMPENS -> favours short premium and pins the short strike.

WHAT IS NOT VALIDATED
No structure here has been tested against forward P&L. The vol-regime call has a
measured basis; the direction, the strike choice and the structure mapping do not.
This tab tracks itself forward for exactly that reason — same as Daily Picks, which
also shipped before it had a scoreboard. Read `verdict` and the scoreboard, not the
R/R column, to decide whether it works.

Run:  python3 pipeline/engine_options_picks.py            # pick + score + write
      python3 pipeline/engine_options_picks.py --dry      # screen only, log nothing
      python3 pipeline/engine_options_picks.py --score    # re-score, no new picks
"""
import argparse
import datetime as dt
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
import config

LOG_PATH = config.DATA_DIR / "options_picks_log.json"
OUT_PATH = config.WEB_DATA_DIR / "options_picks.json"

MIN_OI = 5000            # liquidity gate: sampled OI below this = untradeable
MAX_SPREAD = 12.0        # ATM bid-ask as % of mid
MIN_VAL = 10e6           # $/day in the underlying
MIN_DTE, MAX_DTE = 14, 70
COOLDOWN_SESSIONS = 10   # same bar Daily Picks measured; see PICKS_STATE.md
MAX_PICKS = 6
# thresholds match what was actually MEASURED in the audit, not round numbers
CHEAP_PCTILE, RICH_PCTILE = 10.0, 90.0
CHEAP_VRP, RICH_VRP = 2.0, 8.0

# The measured edges the reasons quote come from the audit file itself, so a re-run of
# engine_options_audit.py can never leave the site citing old numbers (D-005 follow-up).
AUDIT_PATH = Path(__file__).resolve().parent.parent / "web" / "data" / "options_audit.json"
AUDIT_RULES = {"cheap_ivp": "IV %ile <= 10 (cheap vol)", "rich_ivp": "IV %ile >= 90 (rich vol)",
               "rich_vrp": "leg: VRP > 8 alone", "cheap_vrp": "long_premium vol leg (VRP<2)"}


def _load_audit(path=AUDIT_PATH):
    try:
        a = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}, {}
    rows = {str(r.get("rule", "")).strip(): r for r in a.get("rows") or [] if isinstance(r, dict)}
    return {k: rows.get(v) for k, v in AUDIT_RULES.items()}, a


AUDIT, AUDIT_META = _load_audit()


def measured(key, who):
    """'measured +1.91 vol pts to buyers' from the current audit, or an honest 'no measured edge'."""
    r = AUDIT.get(key)
    if not r or r.get("verdict") != "EDGE" or r.get("edge_vol_pts") is None:
        return "no measured edge in the current audit"
    return f"measured {r['edge_vol_pts']:+.2f} vol pts to {who}"


def _cell(key):
    r = AUDIT.get(key)
    if not r or r.get("edge_vol_pts") is None:
        return "n/a"
    lo, hi = (r.get("ci95") or [None, None])[:2]
    return f"{r['edge_vol_pts']:+.2f}" + (f" [{lo:+.2f},{hi:+.2f}]" if lo is not None and hi is not None else "")


# ------------------------------------------------------------------ pricing

def _nd(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs_price(right, S, K, iv, years, r=0.0):
    """Black-Scholes price. Used only when no real quote exists — see px_src."""
    if min(S, K, iv, years) <= 0:
        return None
    sig = iv * math.sqrt(years)
    d1 = (math.log(S / K) + (r + 0.5 * iv * iv) * years) / sig
    d2 = d1 - sig
    if right == "C":
        return S * _nd(d1) - K * math.exp(-r * years) * _nd(d2)
    return K * math.exp(-r * years) * _nd(-d2) - S * _nd(-d1)


def bs_delta(right, S, K, iv, years, r=0.0):
    if min(S, K, iv, years) <= 0:
        return None
    d1 = (math.log(S / K) + (r + 0.5 * iv * iv) * years) / (iv * math.sqrt(years))
    return _nd(d1) if right == "C" else _nd(d1) - 1


def strike_at_delta(S, iv, years, target, right="C"):
    """Strike whose delta is `target` (target given as a positive number)."""
    if min(S, iv, years) <= 0:
        return None
    from engine_options_ibkr import _inv_norm
    d1 = _inv_norm(target if right == "C" else 1 - target)
    sig = iv * math.sqrt(years)
    return S * math.exp(0.5 * sig * sig - d1 * sig)


def leg_quote(book, right, K, S, iv, years):
    """(mid, src) for one leg: real quote when the book has it, else BS theo."""
    if book:
        rows = book.get("calls" if right == "C" else "puts") or []
        hit = min(rows, key=lambda x: abs(x["k"] - K), default=None)
        if hit and abs(hit["k"] - K) < 1e-6:
            b, a = hit.get("bid"), hit.get("ask")
            if b and a and a >= b:
                return (b + a) / 2, "quote"
            liv = (hit.get("iv") or 0) / 100
            if liv > 0:
                return bs_price(right, S, K, liv, years), "theo_leg_iv"
    return bs_price(right, S, K, iv, years), "theo"


# ------------------------------------------------------------------ structures

def build_structure(kind, S, iv, years, strikes, book, gamma_peak=None):
    """Concrete legs + payoff geometry for one structure kind.

    Strikes come from the REAL chain ladder (`strikes`), chosen by delta target and
    then snapped to gamma_peak_strike when that sits inside the structure's range —
    the densest hedging flow is the strike most likely to pin, which is exactly where
    a short leg wants to be.
    """
    def near(target_k):
        return min(strikes, key=lambda k: abs(k - target_k)) if strikes else None

    def snap_short(k, lo, hi):
        if gamma_peak and lo < gamma_peak < hi and gamma_peak in strikes:
            return gamma_peak
        return k

    legs = []
    if kind == "long_call":
        k = near(strike_at_delta(S, iv, years, 0.45, "C"))
        legs = [("BUY", "C", k, 1)]
    elif kind == "long_put":
        k = near(strike_at_delta(S, iv, years, 0.45, "P"))
        legs = [("BUY", "P", k, 1)]
    elif kind == "long_straddle":
        k = near(S)
        legs = [("BUY", "C", k, 1), ("BUY", "P", k, 1)]
    elif kind == "bull_call_spread":
        kl = near(strike_at_delta(S, iv, years, 0.45, "C"))
        ks = near(snap_short(strike_at_delta(S, iv, years, 0.20, "C"), kl, S * 3))
        if kl is None or ks is None or ks <= kl:
            return None
        legs = [("BUY", "C", kl, 1), ("SELL", "C", ks, 1)]
    elif kind == "bear_call_spread":
        ks = near(snap_short(strike_at_delta(S, iv, years, 0.30, "C"), S, S * 3))
        kl = near(strike_at_delta(S, iv, years, 0.12, "C"))
        if kl is None or ks is None or kl <= ks:
            return None
        legs = [("SELL", "C", ks, 1), ("BUY", "C", kl, 1)]
    elif kind == "bull_put_spread":
        ks = near(snap_short(strike_at_delta(S, iv, years, 0.30, "P"), 0, S))
        kl = near(strike_at_delta(S, iv, years, 0.15, "P"))
        if kl is None or ks is None or kl >= ks:
            return None
        legs = [("SELL", "P", ks, 1), ("BUY", "P", kl, 1)]
    elif kind == "iron_condor":
        pc = near(strike_at_delta(S, iv, years, 0.25, "P"))
        pf = near(strike_at_delta(S, iv, years, 0.12, "P"))
        cc = near(strike_at_delta(S, iv, years, 0.25, "C"))
        cf = near(strike_at_delta(S, iv, years, 0.12, "C"))
        if None in (pc, pf, cc, cf) or pf >= pc or cf <= cc:
            return None
        legs = [("SELL", "P", pc, 1), ("BUY", "P", pf, 1),
                ("SELL", "C", cc, 1), ("BUY", "C", cf, 1)]
    if not legs or any(l[2] is None for l in legs):
        return None

    net, srcs = 0.0, set()
    priced = []
    for side, right, K, qty in legs:
        px, src = leg_quote(book, right, K, S, iv, years)
        if px is None:
            return None
        srcs.add(src)
        sign = 1 if side == "BUY" else -1
        net += sign * px * qty
        priced.append({"side": side, "right": right, "strike": round(K, 2),
                       "qty": qty, "px": round(px, 2)})

    # payoff on a grid, which handles every structure without special cases
    grid = np.linspace(max(0.01, S * 0.4), S * 1.8, 1400)
    pay = np.zeros_like(grid)
    for side, right, K, qty in legs:
        intr = np.maximum(grid - K, 0) if right == "C" else np.maximum(K - grid, 0)
        pay += (1 if side == "BUY" else -1) * intr * qty
    pnl = (pay - net) * 100
    max_p, max_l = float(pnl.max()), float(pnl.min())
    # A long call / put / straddle has UNBOUNDED profit, so "max profit" is whatever
    # the payoff grid was truncated at and any R:R computed from it is an artifact of
    # that choice, not a property of the trade. The first version of this printed
    # R:R 35.10 on a CSX long call purely because the grid stopped at 1.8x spot.
    # Report the bound as unknown and let breakeven-vs-typical-move carry the quality
    # read instead (see be_move_ratio).
    unbounded = kind in ("long_call", "long_put", "long_straddle")
    sign_change = np.where(np.diff(np.sign(pnl)) != 0)[0]
    bes = sorted({round(float(grid[i] + (grid[i + 1] - grid[i]) *
                              abs(pnl[i]) / (abs(pnl[i]) + abs(pnl[i + 1]))), 2)
                  for i in sign_change})
    out_st = {
        "kind": kind, "legs": priced,
        "net": round(net, 2),
        "debit_credit": "debit" if net > 0 else "credit",
        "max_profit": None if unbounded else round(max_p, 0),
        "max_loss": round(max_l, 0),
        "rr": (None if unbounded or max_l >= 0 else round(abs(max_p / max_l), 2)),
        "unbounded": unbounded,
        "breakevens": bes[:2],
        "px_src": "quote" if srcs == {"quote"} else
                  ("mixed" if "quote" in srcs else "theo"),
        "width": (round(abs(priced[1]["strike"] - priced[0]["strike"]), 2)
                  if len(priced) >= 2 else None),
    }
    return out_st


def be_move_ratio(st, S, emp_move_mean):
    """How far the stock must travel to break even, vs how far it TYPICALLY travels.

    The honest quality read for a long-premium structure, and it works for bounded
    ones too. R:R cannot do this job: it is undefined when profit is unbounded and,
    where it is defined, a high number just means the target is far away. This asks
    the question that actually decides a long option — is the breakeven inside the
    move this name normally makes over this horizon?

    <1 = breakeven is nearer than the typical move (favourable).
    >1 = the stock has to do something unusual just to get you flat.
    Uses emp_move_mean (the MEAN |move|), which is the like-for-like counterpart of
    an option price — see engine_options.emp_move_mean_pct.
    """
    if not st.get("breakevens") or not emp_move_mean or S <= 0:
        return None
    need = min(abs(b - S) / S * 100 for b in st["breakevens"])
    return round(need / emp_move_mean, 2)


# ------------------------------------------------------------------ selection

def classify(row):
    """(vol_regime, direction, reasons[]) — regime is measured, direction is not."""
    r = []
    ivp, vrp = row.get("iv_pctile"), row.get("vrp")

    # CONFLICT between the two measured signals -> stand aside.
    # They answer different questions and can genuinely disagree: iv_pctile is vol
    # versus this name's OWN HISTORY, vrp is vol versus what the stock is ACTUALLY
    # DOING now. ALB on 2026-08-14 sat at iv_pctile 0 (cheapest of its year) with
    # vrp +8.8 (implied nearly 9 vol points above realized) — cheap by one measure and
    # rich by the other. The first version checked cheap first and silently bought a
    # straddle on the strength of check ORDER. Two measured signals pointing opposite
    # ways is not a buy signal with a caveat, it is an absence of a read, and the
    # engine now declines rather than manufacturing a trade.
    if (ivp is not None and vrp is not None and
            ((ivp <= CHEAP_PCTILE and vrp > RICH_VRP) or
             (ivp >= RICH_PCTILE and vrp < CHEAP_VRP))):
        return "conflict", row.get("_dir") or "neutral", [
            f"IV %ile {ivp:.0f} and VRP {vrp:+.1f} disagree — cheap against its own "
            f"year, rich against what the stock is realizing. No clean read; stood aside"]

    regime = "fair"
    if (ivp is not None and ivp <= CHEAP_PCTILE) or (vrp is not None and vrp < CHEAP_VRP):
        regime = "cheap"
        if ivp is not None and ivp <= CHEAP_PCTILE:
            r.append(f"IV %ile {ivp:.0f} — bottom of its own year ({measured('cheap_ivp', 'buyers')})")
        if vrp is not None and vrp < CHEAP_VRP:
            r.append(f"VRP {vrp:+.1f} — implied barely above realized ({measured('cheap_vrp', 'buyers')})")
    elif (ivp is not None and ivp >= RICH_PCTILE) or (vrp is not None and vrp > RICH_VRP):
        regime = "rich"
        if vrp is not None and vrp > RICH_VRP:
            r.append(f"VRP {vrp:+.1f} — implied well above realized ({measured('rich_vrp', 'sellers')})")
        if ivp is not None and ivp >= RICH_PCTILE:
            r.append(f"IV %ile {ivp:.0f} — top of its own year ({measured('rich_ivp', 'sellers')})")
    direction = row.get("_dir") or "neutral"
    return regime, direction, r


def choose_kind(regime, direction, row):
    """Structure from regime x direction, then the wing/gamma adjustments."""
    base = {
        ("cheap", "bull"): "long_call", ("cheap", "bear"): "long_put",
        ("cheap", "neutral"): "long_straddle",   # gated on straddle_edge below
        ("fair", "bull"): "bull_call_spread", ("fair", "bear"): "bear_call_spread",
        ("fair", "neutral"): None,
        ("rich", "bull"): "bull_put_spread", ("rich", "bear"): "bear_call_spread",
        ("rich", "neutral"): "iron_condor",
        ("conflict", "bull"): None, ("conflict", "bear"): None,
        ("conflict", "neutral"): None,
    }.get((regime, direction))
    notes = []
    # the docstring promised this gate and the first version did not implement it:
    # a long straddle is only a trade if the options have historically UNDERPRICED
    # the move, otherwise cheap vol alone just means cheap-for-a-reason
    if base == "long_straddle":
        se = row.get("straddle_edge")
        if se is None or se <= 1.0:
            return None, ["straddle_edge <= 1 — options have not underpriced this "
                          "name's moves, so cheap vol alone is not a reason to own it"]
    we = row.get("wing_edge")
    if base == "bull_call_spread" and we is not None and we > 1.3:
        base = "long_call"
        notes.append(f"wing_edge {we:.2f} — the strike a spread would SELL is underpriced, "
                     f"so the short leg is the wrong side; taken as an outright long instead")
    elif base == "long_call" and we is not None and we < 0.8:
        base = "bull_call_spread"
        notes.append(f"wing_edge {we:.2f} — the wing is rich, so it is worth selling "
                     f"against the long leg")
    cw = row.get("call_wing")
    if cw is not None and cw > 0 and base in ("long_call",):
        notes.append(f"call wing {cw:+.1f} vol pts over ATM — call side is bid, "
                     f"which argues for financing with a spread")
    gx = row.get("gex_regime")
    if gx == "short_gamma" and base in ("bull_put_spread", "iron_condor"):
        notes.append("short dealer gamma — hedging AMPLIFIES moves, which is hostile "
                     "to short premium; size accordingly")
    if gx == "long_gamma" and base in ("bull_call_spread", "iron_condor"):
        notes.append("long dealer gamma — hedging dampens moves and pins the short strike")
    if row.get("earnings_inside") or (row.get("days_to_earnings") is not None
                                      and 0 <= row["days_to_earnings"] <= (row.get("near_dte") or 30)):
        notes.append("EARNINGS INSIDE the expiry — IV crush averages −23% of peak on day one "
                     "across 134 measured AI-cohort events; long premium is exposed")
    return base, notes


def thesis_text(row, regime, direction, kind, reasons, notes, st):
    bits = [f"{row['symbol']}: vol is {regime.upper()}"]
    if reasons:
        bits.append("; ".join(reasons))
    bits.append(f"direction lean {direction.upper()} (trend descriptor, NOT a measured signal)")
    legs = " / ".join(f"{l['side']} {l['strike']:g}{l['right']}" for l in st["legs"])
    bits.append(f"structure {kind.replace('_',' ')} — {legs}, "
                f"{st['debit_credit']} {abs(st['net']):.2f}")
    if st.get("rr"):
        bits.append(f"max +{st['max_profit']:.0f} / {st['max_loss']:.0f}, R:R {st['rr']:.2f}")
    if st["breakevens"]:
        bits.append("breakeven " + " & ".join(f"{b:g}" for b in st["breakevens"]))
    if notes:
        bits.append("CAVEATS: " + "; ".join(notes))
    bits.append(f"prices are {st['px_src']}")
    return ". ".join(bits) + "."


# ------------------------------------------------------------------ main

def load_inputs():
    opt = json.loads((config.WEB_DATA_DIR / "options.json").read_text())
    rows = {r["symbol"]: dict(r) for r in opt["rows"]}
    try:
        oi = json.loads((config.WEB_DATA_DIR / "oi.json").read_text())
        for r in oi["rows"]:
            t = rows.get(r["symbol"])
            if t is not None:
                for k in ("gex_regime", "gex_1pct_musd", "gamma_flip",
                          "gamma_peak_strike", "oi_notional_musd"):
                    t.setdefault(k, r.get(k))
    except Exception:
        pass
    try:
        w = json.loads((config.WEB_DATA_DIR / "options_wings.json").read_text())
        for r in w["rows"]:
            t = rows.get(r["symbol"])
            if t is not None:
                for k in ("wing_edge", "wing_sym", "shape_up15", "shape_up20",
                          "vol_factor", "verdict"):
                    t[k] = r.get(k)
    except Exception:
        pass
    return opt["as_of"], rows


def trend_dir(close: pd.Series):
    if len(close) < 200:
        return "neutral"
    c = float(close.iloc[-1])
    s50, s200 = float(close.rolling(50).mean().iloc[-1]), float(close.rolling(200).mean().iloc[-1])
    if c > s50 > s200:
        return "bull"
    if c < s50 < s200:
        return "bear"
    return "neutral"


def screen(as_of_str, rows, panel):
    as_of = dt.date.fromisoformat(as_of_str)
    out, skipped = [], {}
    for sym, r in rows.items():
        if r.get("iv30") is None or not r.get("near_dte"):
            continue
        if not (MIN_DTE <= r["near_dte"] <= MAX_DTE):
            continue
        if (r.get("oi_total") or 0) < MIN_OI:
            continue
        sp = r.get("atm_spread_pct")
        if sp is not None and sp > MAX_SPREAD:
            continue
        if (r.get("avg_val20") or 0) < MIN_VAL:
            continue
        if sym not in panel:
            continue
        raw_p = config.OPTIONS_RAW_DIR / f"{sym}.json"
        if not raw_p.exists():
            continue
        raw = json.loads(raw_p.read_text())
        book = (raw.get("book") or {}).get("near")
        strikes = sorted({x["k"] for x in (book or {}).get("calls", [])} |
                         {x["k"] for x in (book or {}).get("puts", [])})
        if not strikes:
            # No quote book yet. Prefer the REAL strikes the chain walk already saw
            # (top OI strikes, max pain, gamma peak) and only pad with a ladder.
            # The first version synthesized with step = 10^floor(log10(S))/4, which is
            # a $25 increment on a $133 stock: ALB's straddle got struck at 125 against
            # a 133 spot and priced like a deep-ITM call, which is how it produced an
            # absurd breakeven ratio of 0.25. Real listed increments are ~$1 under $50,
            # $2.50 to $100, $5 to $250, $10 to $500.
            S = r["close"]
            real = {x.get("strike") for x in (raw.get("top_calls") or [])
                    + (raw.get("top_puts") or []) if x.get("strike")}
            for k in (raw.get("max_pain"), r.get("gamma_peak_strike")):
                if k:
                    real.add(float(k))
            step = 1.0 if S < 50 else 2.5 if S < 100 else 5.0 if S < 250 else \
                   10.0 if S < 500 else 25.0
            lo, hi = S * 0.6, S * 1.6
            ladder = {round(x * step, 2)
                      for x in range(int(lo / step), int(hi / step) + 1)}
            strikes = sorted({k for k in real | ladder if lo <= k <= hi})
        r["_dir"] = trend_dir(panel[sym]["close"])
        regime, direction, reasons = classify(r)
        kind, notes = choose_kind(regime, direction, r)
        if kind is None:
            skipped.setdefault(regime if regime == "conflict" else "no_structure",
                               []).append(sym)
            continue
        S, iv, years = r["close"], r["iv30"] / 100, r["near_dte"] / 365
        st = build_structure(kind, S, iv, years, strikes, book,
                             gamma_peak=r.get("gamma_peak_strike"))
        if st is None:
            continue
        out.append({
            "symbol": sym, "name": r.get("name"), "sector": r.get("sector"),
            "close": r["close"], "as_of": as_of_str,
            "vol_regime": regime, "direction": direction, "strategy": kind,
            "exp_dte": r["near_dte"],
            "exp_date": str(as_of + dt.timedelta(days=int(r["near_dte"]))),
            "iv30": r.get("iv30"), "iv_pctile": r.get("iv_pctile"),
            "iv_rank": r.get("iv_rank"), "vrp": r.get("vrp"),
            "straddle_edge": r.get("straddle_edge"), "wing_edge": r.get("wing_edge"),
            "call_wing": r.get("call_wing"), "gex_regime": r.get("gex_regime"),
            "gamma_peak_strike": r.get("gamma_peak_strike"),
            "days_to_earnings": r.get("days_to_earnings"),
            "atm_spread_pct": r.get("atm_spread_pct"), "oi_total": r.get("oi_total"),
            **{k: st[k] for k in ("legs", "net", "debit_credit", "max_profit",
                                 "max_loss", "rr", "unbounded", "breakevens",
                                 "px_src", "width")},
            "be_move_ratio": be_move_ratio(st, r["close"], r.get("emp_move_mean")),
            "emp_move_mean": r.get("emp_move_mean"),
            "thesis": thesis_text(r, regime, direction, kind, reasons, notes, st),
            "caveats": notes,
        })
    # rank: measured regime conviction first, then structure quality
    def conviction(p):
        ivp = p.get("iv_pctile")
        edge = 0.0
        if p["vol_regime"] == "cheap" and ivp is not None:
            edge = (CHEAP_PCTILE - ivp) / CHEAP_PCTILE
        elif p["vol_regime"] == "rich" and p.get("vrp") is not None:
            edge = min((p["vrp"] - RICH_VRP) / 10, 1.0)
        # tie-break on breakeven-vs-typical-move (lower is better), never on R:R
        bmr = p.get("be_move_ratio")
        return (edge, -(bmr if bmr is not None else 9.9))
    out.sort(key=conviction, reverse=True)
    for k, v in sorted(skipped.items()):
        print(f"  skipped {len(v)} on {k}" + (f": {v[:8]}" if k == 'conflict' else ""))
    seen, picks = set(), []
    for p in out:
        if p["sector"] in seen:
            continue
        seen.add(p["sector"])
        picks.append(p)
        if len(picks) >= MAX_PICKS:
            break
    return picks


SPLITS_PATH = config.DATA_DIR / "run_state" / "split_events.json"
_splits: dict = {}


def split_scale(sym, d0):
    """Factor a price saved on session `d0` is divided by after bar_repair.py has moved the
    price store to a post-split basis (same rule as engine_ibd and engine_models split_scale)."""
    if "ev" not in _splits:
        try:
            _splits["ev"] = json.loads(SPLITS_PATH.read_text())
        except (OSError, ValueError):
            _splits["ev"] = {}
    f = 1.0
    for e in _splits["ev"].get(sym) or []:
        lb, k = e.get("last_bar_before"), e.get("factor")
        if lb and k and pd.Timestamp(d0) <= pd.Timestamp(lb):
            f *= float(k)
    return f


def rebase_for_split(p, k):
    """Restate a logged pick after a k-for-1 split the way an open contract is adjusted:
    prices and strikes / k, contracts x k, so every dollar figure (net, max profit, max
    loss, P&L) is unchanged. Without it a pre-split entry is compared with a post-split
    close: SNDK's 2026-10-20 condor would have read -93% after its 8:1 split of
    2026-11-20. Takes score_forward's copy; the log itself stays append-only."""
    def div(x):
        return round(x / k, 4) if isinstance(x, (int, float)) else x

    def mul(q):
        q = round(q * k, 4)
        return int(q) if float(q).is_integer() else q
    for f in ("close", "width", "gamma_peak_strike"):
        if f in p:
            p[f] = div(p[f])
    if p.get("breakevens"):
        p["breakevens"] = [div(b) for b in p["breakevens"]]
    p["legs"] = [{**l, "strike": div(l["strike"]), "px": div(l.get("px")), "qty": mul(l["qty"])}
                 for l in p["legs"]]
    p["split_factor"] = k
    if p.get("thesis"):
        p["thesis"] = (f"[Share split since this pick, factor {k:g}: the prices and strikes in "
                       f"this note are pre-split.] {p['thesis']}")
    return p


def score_forward(log, panel, as_of_str):
    """Underlying move + where the structure would land if expiry were today."""
    as_of = dt.date.fromisoformat(as_of_str)
    scored = []
    for e in log:
        p = dict(e)
        sym = p["symbol"]
        if sym not in panel:
            p["verdict"] = "no_data"
            scored.append(p)
            continue
        k = split_scale(sym, p["as_of"])
        if k != 1.0:
            p = rebase_for_split(p, k)
        c = panel[sym]["close"]
        entry = dt.date.fromisoformat(p["as_of"])
        after = c[c.index.date > entry]
        p["sessions_since"] = int(len(after))
        p["close_now"] = round(float(c.iloc[-1]), 2)
        p["ret_pct"] = round((p["close_now"] / p["close"] - 1) * 100, 2)
        if len(after):
            p["hi_since"] = round(float(after.max()), 2)
            p["lo_since"] = round(float(after.min()), 2)
            p["mfe_pct"] = round((p["hi_since"] / p["close"] - 1) * 100, 2)
            p["mae_pct"] = round((p["lo_since"] / p["close"] - 1) * 100, 2)
        # intrinsic value of the structure at today's spot = where it lands if
        # expiry were now. Not a mark-to-market (that needs live quotes); it is the
        # honest "has the thesis paid" read and it is labelled as such.
        S = p["close_now"]
        intr = 0.0
        for l in p["legs"]:
            v = max(S - l["strike"], 0) if l["right"] == "C" else max(l["strike"] - S, 0)
            intr += (1 if l["side"] == "BUY" else -1) * v * l["qty"]
        pnl = (intr - p["net"]) * 100
        p["pnl_if_expiry_now"] = round(pnl, 0)
        p["pnl_pct_of_risk"] = (round(pnl / abs(p["max_loss"]) * 100, 1)
                                if p.get("max_loss") else None)
        exp = dt.date.fromisoformat(p["exp_date"])
        p["days_to_exp"] = (exp - as_of).days
        p["expired"] = p["days_to_exp"] <= 0
        p["verdict"] = ("too_early" if p["sessions_since"] < 3 else
                        "working" if pnl > 0 else "failed")
        scored.append(p)
    return scored


def scoreboard(rows):
    done = [r for r in rows if r.get("verdict") in ("working", "failed")]
    if not done:
        return {"n": 0}
    pnl = [r["pnl_if_expiry_now"] for r in done]
    pct = [r["pnl_pct_of_risk"] for r in done if r.get("pnl_pct_of_risk") is not None]
    by_kind = {}
    for r in done:
        by_kind.setdefault(r["strategy"], []).append(r["pnl_if_expiry_now"])
    return {
        "n": len(done), "n_total": len(rows),
        "hit_rate": round(100 * sum(1 for x in pnl if x > 0) / len(pnl), 1),
        "median_pnl": round(float(np.median(pnl)), 0),
        "mean_pnl": round(float(np.mean(pnl)), 0),
        "median_pct_of_risk": round(float(np.median(pct)), 1) if pct else None,
        "best": round(max(pnl), 0), "worst": round(min(pnl), 0),
        "by_strategy": {k: {"n": len(v), "hit": round(100*sum(1 for x in v if x>0)/len(v), 1),
                            "median": round(float(np.median(v)), 0)}
                        for k, v in sorted(by_kind.items())},
        "verdicts": {v: sum(1 for r in rows if r.get("verdict") == v)
                     for v in ("working", "failed", "too_early", "no_data")},
    }


METHOD = (
    "One STRUCTURE per name, not just a name. The vol regime decides whether to buy or "
    "sell premium and it is the only part of this engine with a MEASURED basis: iv_pctile "
    f"and vrp, audited {AUDIT_META.get('as_of', '—')} over {AUDIT_META.get('n_symbol_days') or 0:,} symbol-days against a "
    f"{AUDIT_META.get('baseline_vol_pnl') or 0:+.2f} vol-point always-sell baseline with a date-clustered bootstrap "
    f"(iv_pctile<=10 buy {_cell('cheap_ivp')}; vrp>8 sell {_cell('rich_vrp')}; vrp<2 buy {_cell('cheap_vrp')}). The "
    "DIRECTION lean is a trend descriptor (close vs SMA50/SMA200) and is NOT measured — "
    "the edge-lab re-validation found momentum and MA-stack inputs flat or sign-flipping "
    "out of sample. Structure follows regime x direction; wing_edge, call_wing and the "
    "dealer-gamma regime then adjust it (a wing that is UNDERPRICED is a bad thing to be "
    "short, so a spread degrades to an outright long; a RICH wing upgrades an outright to "
    "a spread). Strikes are real chain strikes chosen by delta target and snapped to "
    "gamma_peak_strike when it falls inside the structure, because the densest hedging "
    "flow is where a short strike is most likely to pin. Prices come from real bid/ask "
    "when the chain's quote book exists and from Black-Scholes otherwise — px_src always "
    "says which, and a 'theo' row has NOT been checked against a tradeable market. R:R is "
    "reported as a CONSEQUENCE of the structure, never used to rank: sorting spreads by "
    "reward/risk just surfaces the widest, least likely ones. Ranking is by regime "
    "conviction, one name per sector, "
    f"{COOLDOWN_SESSIONS}-session cooldown per name (the bar Daily Picks measured). "
    "SCORING: pnl_if_expiry_now is the structure's intrinsic value at today's spot minus "
    "what it cost — where it LANDS if expiry were today, not a mark-to-market, which "
    "would need live quotes. NOTHING HERE IS VALIDATED: no structure has been tested "
    "against forward P&L, which is why the log is append-only and the scoreboard tracks "
    "itself forward. Read the scoreboard, not the R:R column."
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--score", action="store_true")
    a = ap.parse_args()

    as_of, rows = load_inputs()
    panel = common.load_panel()
    log = json.loads(LOG_PATH.read_text()) if LOG_PATH.exists() else []

    if not a.score:
        picks = screen(as_of, rows, panel)
        print(f"screen {as_of}: {len(picks)} picks")
        for p in picks:
            rr = f"R:R {p['rr']:.2f}" if p.get("rr") else "R:R unbounded"
            bmr = (f"BE/typical {p['be_move_ratio']:.2f}"
                   if p.get("be_move_ratio") else "BE/typical n/a")
            print(f"  {p['symbol']:6s} {p['vol_regime']:5s} {p['direction']:7s} "
                  f"{p['strategy']:18s} {rr:14s} {bmr:18s} {p['px_src']}")
        if not a.dry:
            have = {(e["symbol"], e["as_of"]) for e in log}
            recent = {e["symbol"] for e in log
                      if (dt.date.fromisoformat(as_of) -
                          dt.date.fromisoformat(e["as_of"])).days < COOLDOWN_SESSIONS * 1.5}
            added = 0
            for p in picks:
                if (p["symbol"], as_of) in have or p["symbol"] in recent:
                    continue
                log.append(p)
                added += 1
            LOG_PATH.write_text(json.dumps(log, separators=(",", ":")))
            print(f"logged {added} new (log now {len(log)})")
        if a.dry:
            return 0

    scored = score_forward(log, panel, as_of)
    sb = scoreboard(scored)
    OUT_PATH.write_text(json.dumps(common._clean({
        "as_of": as_of, "method": METHOD, "rows": scored,
        "scoreboard": sb, "n_picks": len(scored)}), separators=(",", ":")))
    print(f"wrote {OUT_PATH}  rows={len(scored)}")
    print(f"scoreboard: {json.dumps(sb)[:400]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
