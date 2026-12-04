"""Multi-leg option structure evaluator — pricing, greeks, and two probabilities.

WHY THIS EXISTS
---------------
The Options tab could describe a CHAIN but not a TRADE. engine_options_picks.py
emitted one structure per name from a hand-written handful; the ~30 named
structures a trader actually chooses between (verticals, straddles, butterflies,
condors, calendars, jade lizards, synthetics) had no representation at all.

They do not need thirty engines. Every one of them is a list of legs over the
same four primitives (long/short x call/put) at different strikes and expiries,
so ONE payoff evaluator plus a table of templates covers the whole surface. That
is what this module is.

THE TWO PROBABILITIES, AND WHY BOTH SHIP
----------------------------------------
Every broker screen — TradingView's "Win rate" included — reports the
RISK-NEUTRAL probability, backed out of the option's own implied vol. It is
internally consistent and, by construction, contains NO EDGE: it is the number
that makes the option's price fair. Ranking trades by it just sorts cheap
lottery tickets against expensive near-certainties, and a book run off it earns
the risk-free rate minus costs.

The number that can carry edge is the EMPIRICAL one: how often this underlying
ACTUALLY finished beyond the structure's breakevens over the same horizon, in
its own price history. The gap between the two is the only honest edge estimate
available here:

    edge = P_empirical(payoff > 0) - P_model(payoff > 0)

This is the same move engine_options_wings.py already makes for the wings
(SHAPE = empirical touch / lognormal touch) and that straddle_edge makes for the
ATM straddle (emp_move_mean / exp_move), generalised to an arbitrary payoff.

WHAT THIS MODULE DOES NOT DO
----------------------------
  * It does not backtest the STRUCTURE. That needs historical option CHAINS,
    which nothing in this project stores (checked 2026-08-29: both the
    checkpoint and options_raw/ keep summaries only). Empirical POP is measured
    on the UNDERLYING's realised distribution, which is real data and is where
    the edge claim lives — but the entry price of the structure is today's, not
    a historical one, so this is a forward-looking estimate and not a P&L test.
  * It assumes European exercise. US single-stock options are American; the
    early-exercise premium shows up mainly on deep ITM puts and on calls into a
    dividend. Index ETFs (SPY/QQQ/IWM) are American too; cash-settled SPX is not.
  * Dividends default to zero unless a yield is passed.
"""
import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

SQRT2PI = math.sqrt(2.0 * math.pi)


# ---------------------------------------------------------------- BS core

def _n_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / SQRT2PI


def _n_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def bs_greeks(right: str, S: float, K: float, iv: float, T: float,
              r: float = 0.0, q: float = 0.0) -> dict | None:
    """Full Black-Scholes greek set for ONE option, per share.

    Units are the ones a desk quotes, not the raw partials, because mixing the
    two is how greeks get added up wrong:
        delta   per $1 of spot
        gamma   delta change per $1 of spot
        theta   per CALENDAR DAY (the raw partial is per year)
        vega    per 1 VOL POINT (i.e. per 0.01 of iv)
        rho     per 1 percentage point of rate
    Multiply by 100 x contracts for a position in a standard US contract.
    """
    if not all(np.isfinite(x) for x in (S, K, iv, T)):
        return None
    if S <= 0 or K <= 0 or iv <= 0 or T <= 0:
        return None
    sig_t = iv * math.sqrt(T)
    d1 = (math.log(S / K) + (r - q + 0.5 * iv * iv) * T) / sig_t
    d2 = d1 - sig_t
    disc_r, disc_q = math.exp(-r * T), math.exp(-q * T)
    nd1, nd2 = _n_cdf(d1), _n_cdf(d2)
    pdf = _n_pdf(d1)

    gamma = disc_q * pdf / (S * sig_t)
    vega = S * disc_q * pdf * math.sqrt(T) / 100.0
    if right == "C":
        price = S * disc_q * nd1 - K * disc_r * nd2
        delta = disc_q * nd1
        theta = (-(S * disc_q * pdf * iv) / (2 * math.sqrt(T))
                 - r * K * disc_r * nd2 + q * S * disc_q * nd1) / 365.0
        rho = K * T * disc_r * nd2 / 100.0
    else:
        price = K * disc_r * _n_cdf(-d2) - S * disc_q * _n_cdf(-d1)
        delta = -disc_q * _n_cdf(-d1)
        theta = (-(S * disc_q * pdf * iv) / (2 * math.sqrt(T))
                 + r * K * disc_r * _n_cdf(-d2) - q * S * disc_q * _n_cdf(-d1)) / 365.0
        rho = -K * T * disc_r * _n_cdf(-d2) / 100.0
    return {"price": price, "delta": delta, "gamma": gamma,
            "theta": theta, "vega": vega, "rho": rho}


# ---------------------------------------------------------------- legs

@dataclass
class Leg:
    """One option leg. `qty` is signed: +1 long one contract, -1 short one.

    `price` is what the leg actually trades at (mid of the real book when there
    is one). It is kept separate from the model price so that cost, and
    therefore every breakeven, comes off the MARKET rather than off the model.
    """
    right: str            # "C" | "P" | "S" (S = underlying share leg)
    strike: float
    dte: int
    qty: float
    price: float          # per share; for "S" legs this is the share price
    iv: float = float("nan")
    multiplier: int = 100
    expiry: str = ""            # YYYYMMDD from the chain, so a row names a DATE

    def intrinsic(self, S: float) -> float:
        if self.right == "S":
            return S
        if self.right == "C":
            return max(0.0, S - self.strike)
        return max(0.0, self.strike - S)


@dataclass
class Structure:
    name: str
    legs: list[Leg]
    tags: list[str] = field(default_factory=list)

    # ---- cost and payoff ------------------------------------------------
    def net_cost(self) -> float:
        """Per-share net debit (>0) or credit (<0), before commission."""
        return sum(l.qty * l.price for l in self.legs)

    def payoff(self, S: float) -> float:
        """P&L per share at EXPIRY of the shortest-dated leg.

        Legs that outlive that expiry are valued at intrinsic, which UNDERSTATES
        a calendar's value (the back leg still carries time premium). Calendars
        are flagged `needs_model_exit` for exactly that reason — read their
        payoff as a floor, not an estimate.
        """
        return sum(l.qty * l.intrinsic(S) for l in self.legs) - self.net_cost()

    def payoff_vec(self, S):
        """Vectorised payoff over an array of spots.

        The scalar version was the whole runtime: breakevens, max/min and both
        probability estimates each sweep thousands of spots, and at ~26M scalar
        payoff calls per 900 rows the board took 3.6 s/symbol — far too slow for
        the 30-minute intraday cadence this is meant to feed. Same arithmetic,
        one numpy pass per leg.
        """
        S = np.asarray(S, dtype=float)
        tot = np.zeros_like(S)
        for l in self.legs:
            if l.right == "S":
                tot += l.qty * S
            elif l.right == "C":
                tot += l.qty * np.maximum(0.0, S - l.strike)
            else:
                tot += l.qty * np.maximum(0.0, l.strike - S)
        return tot - self.net_cost()

    def greeks(self, S: float, r: float = 0.0, q: float = 0.0) -> dict:
        """Position greeks, summed over legs, in CONTRACT units (x multiplier).

        A share leg contributes delta only: 1.0 per share, and no gamma, theta,
        vega or rho. That is the whole point of a synthetic — see NEUTRAL_NOTES.
        """
        tot = {"delta": 0.0, "gamma": 0.0, "theta": 0.0, "vega": 0.0, "rho": 0.0}
        for l in self.legs:
            if l.right == "S":
                tot["delta"] += l.qty * l.multiplier
                continue
            g = bs_greeks(l.right, S, l.strike, l.iv, l.dte / 365.0, r, q)
            if g is None:
                continue
            for k in tot:
                tot[k] += l.qty * g[k] * l.multiplier
        return tot

    # ---- shape ----------------------------------------------------------
    def breakevens(self, S: float, lo: float = 0.0, hi: float = 4.0,
                   n: int = 4000) -> list[float]:
        """Spots where payoff crosses zero, found by scanning a grid.

        A grid rather than algebra because the payoff is a sum of kinks whose
        ordering changes with the template; the scan is correct for any leg set
        including ratios, which closed-form breakeven formulas are not.
        """
        xs = np.linspace(S * lo, S * hi, n)
        ys = self.payoff_vec(xs)
        out = []
        for i in range(len(xs) - 1):
            y0, y1 = ys[i], ys[i + 1]
            if y0 == 0.0:
                out.append(float(xs[i]))
            elif y0 * y1 < 0:
                t = abs(y0) / (abs(y0) + abs(y1))
                out.append(float(xs[i] + t * (xs[i + 1] - xs[i])))
        return sorted(set(round(v, 4) for v in out))

    def max_loss_profit(self, S: float, lo: float = 0.0,
                        hi: float = 4.0, n: int = 4000) -> tuple[float, float]:
        """(max_loss, max_profit) per share over the scanned band.

        Reported as floats even when the true answer is unbounded; the caller
        decides whether an edge-of-band extreme means "infinite". Scanning to
        3x spot rather than to infinity is deliberate — an unbounded number is
        not a risk measure anyone can size against.
        """
        # The payoff is piecewise linear and bends only at strikes, so its extremes
        # sit at a strike or a band edge. A grid alone steps over the strike: an
        # iron butterfly's max profit read $1,840 against its $1,845 credit.
        xs = np.linspace(S * lo, S * hi, n)
        ks = [l.strike for l in self.legs if l.right != "S" and S * lo <= l.strike <= S * hi]
        if ks:
            xs = np.concatenate([xs, np.asarray(ks, dtype=float)])
        ys = self.payoff_vec(xs)
        return float(ys.min()), float(ys.max())

    def unbounded(self, S: float) -> dict:
        """Whether loss/profit grow without limit. ONLY THE UPSIDE EVER CAN.

        Spot cannot go below zero, so every structure's downside is bounded by
        its payoff at S=0 — a long put's gain caps at strike minus premium, a
        short put's loss at the same figure. The only genuinely unbounded tail is
        S -> infinity, and it is reachable only through a naked short call (loss)
        or a naked long call (profit).

        THIS TOOK THREE GOES AND EACH WRONG ONE PRINTED SOMETHING FALSE ON THE
        BOARD. First the downside slope test had its sign inverted, so every long
        strangle advertised an unbounded LOSS when its risk is the premium.
        Fixing the sign was not enough: the scan band began at 0.20*S, where a
        long put is still gaining, so "not yet flat" read as "never flat" and the
        same rows then advertised unbounded GAIN. Neither survives asking the
        question the right way round, which is not about slopes at an arbitrary
        band edge but about which tail is actually reachable.
        """
        hi0, hi1 = S * 3.99, S * 4.00
        slope_hi = float(self.payoff_vec(np.array([hi1]))[0]
                         - self.payoff_vec(np.array([hi0]))[0])
        tol = 1e-6 * max(1.0, S)
        return {"loss_unbounded": bool(slope_hi < -tol),
                "profit_unbounded": bool(slope_hi > tol)}


# ---------------------------------------------------------------- probability

def model_pop(st: Structure, S: float, iv: float, dte: int,
              r: float = 0.0, n: int = 20000) -> float | None:
    """RISK-NEUTRAL P(payoff > 0) under a lognormal at `iv`.

    This is the number every broker screen shows. It carries NO EDGE by
    construction — it is what makes the option's price fair. It ships only so
    the empirical number can be read against it; never rank on it alone.
    """
    if not (iv > 0 and dte > 0 and S > 0):
        return None
    T = dte / 365.0
    sig_t = iv * math.sqrt(T)
    # risk-neutral drift, so this matches what the option price implies
    mu = (r - 0.5 * iv * iv) * T
    z = np.random.default_rng(7).standard_normal(n)      # fixed seed = stable UI
    paths = S * np.exp(mu + sig_t * z)
    return float((st.payoff_vec(paths) > 0).mean())


def empirical_pop(st: Structure, S: float, closes, dte: int,
                  iv: float | None = None, r: float = 0.0,
                  dedrift: bool = True, vol_normalize: bool = True) -> dict | None:
    """P(payoff > 0) from the underlying's OWN realised `dte`-day returns.

    `closes` is a chronological price series. Every overlapping dte-session
    window becomes one scenario: apply that window's realised return to today's
    spot, evaluate the payoff, count the wins.

    DEDRIFT IS ON BY DEFAULT AND THAT IS THE LOAD-BEARING CHOICE.
    Measured on NVDA 2026-08-29, raw: a 13-day ATM long call scored 44.5%
    empirical against 31.6% model, a +12.8pp "edge", and the bull call spread
    +13.7pp. Both numbers are almost entirely DRIFT. NVDA rose roughly tenfold
    over the 2,551-bar sample, so every upside structure wins in-sample and the
    ranking degenerates into "which stock went up most in the last decade" —
    which is not a tradeable edge, it is hindsight.

    Dedrifting re-centres the realised log-return distribution on the
    RISK-NEUTRAL drift (r - sigma^2/2)*T before applying it, so what is being
    compared is the SHAPE of the distribution — fat tails, skew, vol clustering
    — against the lognormal the option is priced off. That is precisely the
    normalisation engine_options_wings.py already applies to the wings, and for
    the same reason its docstring gives: "a naive empirical-vs-implied ratio
    skips this and mostly reports that vol used to be higher".

    Pass dedrift=False only to answer the different question "what would this
    have paid in-sample", and never to rank.

    OVERLAPPING WINDOWS ARE NOT INDEPENDENT, so `pop` is an honest point
    estimate but its standard error is NOT sqrt(p(1-p)/n): the effective sample
    is nearer n/dte, which is what `n_eff` reports. A moving-block bootstrap —
    the standard this project already holds its other tabs to — belongs here
    before any of this is ranked on in anger.
    """
    c = np.asarray([x for x in np.asarray(closes, dtype=float) if np.isfinite(x)])
    if c.size < dte + 30 or dte <= 0 or S <= 0:
        return None
    with np.errstate(divide="ignore", invalid="ignore"):
        log_r = np.log(c[dte:] / c[:-dte])
    keep = np.isfinite(log_r)

    # ---- VOL-REGIME NORMALISATION ------------------------------------------
    # Without this the comparison is rigged. The option is priced at TODAY's
    # implied vol, while the raw empirical distribution is unconditional over
    # ~10 years and carries every regime the name ever traded in. On a name
    # whose current IV sits below its long-run realised vol, every long-premium
    # structure then scores a large fake edge — measured 2026-08-30, TSLA long
    # strangles came out at +27pp on exactly this artifact.
    #
    # So each historical window is standardised by the vol that prevailed AT THE
    # TIME and re-scaled to the vol being paid today. What survives is the SHAPE
    # of the distribution — fat tails, skew, vol clustering — which is the thing
    # Black-Scholes gets wrong and the only thing that can carry edge. This is
    # the same normalisation engine_options_wings.py applies to the wings, and
    # its docstring gives the reason in one line: a naive empirical-vs-implied
    # ratio "mostly reports that vol used to be higher".
    #
    # FIXED 2026-08-30 — THE PER-WINDOW RESCALE ALONE DID THE OPPOSITE.
    # Measured across 213 symbol-expiry pairs on the live board, the rescaled
    # distribution came out a MEDIAN 1.28x WIDER than the implied one it was
    # supposed to match (p10 1.15, p90 1.51) and wider in 213 of 213 cases. So
    # every long-vol structure on the board scored a large fake edge: 100% of
    # 960 rows positive, median +9.4pp, long straddles/strangles/strips/straps
    # holding all the top ranks. On ABBV the width ratio was 1.53x and it
    # reproduced the entire quoted edge on its own — 0.0924 implied sd -> 31.6%
    # POP, 0.1414 inflated sd -> 51.2% POP, against the board's own 31.3% and
    # 52.1%. Excess kurtosis of that distribution was 0.3, i.e. no fat-tail
    # story was involved at all. It was a variance error start to finish.
    #
    # CAUSE: vol_at is a NOISY, MEAN-REVERTING estimate and it sits in a
    # DENOMINATOR. A quiet trailing 20 days makes vol_at small, so iv/vol_at is
    # large — and a quiet trailing 20 days is also precisely when the next dte
    # days come in more volatile than vol_at implies. The estimation error and
    # the mean reversion push the same way instead of cancelling, and the scale
    # factor was uncapped (3.5x observed on ABBV).
    #
    # THE FIX IS IN THREE PARTS, EACH SEPARATELY DEFENSIBLE:
    #   1. WINSORISE the denominator at its own 5th/95th percentile, so a
    #      handful of unusually quiet windows cannot manufacture tails.
    #   2. MOMENT-MATCH: after standardising, rescale the WHOLE distribution so
    #      its standard deviation is EXACTLY iv*sqrt(T). This is what makes the
    #      comparison against P(model) apples-to-apples, and it removes the
    #      level error by construction rather than by hoping the per-window
    #      rescale lands there. What survives to carry edge is then purely the
    #      SHAPE — skew and kurtosis — which is the thing Black-Scholes gets
    #      wrong and the only thing that ever could carry edge.
    #   3. MARTINGALE DEDRIFT (below): shift so E[S_T] equals S*exp(rT)
    #      EXACTLY, measured on the sample, instead of assuming the lognormal
    #      identity mu = rT - sigma^2/2. On a fat-tailed sample that identity
    #      leaves residual POSITIVE drift, which quietly favours calls, strips
    #      and every other upside structure.
    vol_at = None
    if vol_normalize and iv is not None and iv > 0:
        with np.errstate(divide="ignore", invalid="ignore"):
            d1 = np.diff(np.log(c))
        w = 20
        if d1.size >= w + dte:
            roll = pd.Series(d1).rolling(w).std(ddof=1).to_numpy() * math.sqrt(252)
            # vol as known at the START of each dte-window
            vol_at = roll[w - 1:][:log_r.size] if roll.size >= log_r.size else None
            if vol_at is not None and vol_at.size == log_r.size:
                ok = keep & np.isfinite(vol_at) & (vol_at > 1e-6)
                if ok.sum() >= 30:
                    # (1) winsorised denominator
                    lo, hi = np.percentile(vol_at[ok], [5, 95])
                    v = np.clip(vol_at, lo, hi)
                    scale = np.where(ok, iv / v, 1.0)
                    log_r = np.where(ok, log_r * scale, log_r)
                    keep = ok
    log_r = log_r[keep]
    if log_r.size < 30:
        return None

    T = dte / 365.0
    # (2) MOMENT-MATCH. Only meaningful when there is an iv to match TO; with
    # no iv the sample keeps its own width and the old behaviour stands.
    sd_ratio = None
    if vol_normalize and iv is not None and iv > 0:
        cur = float(np.std(log_r, ddof=1))
        target_sd = iv * math.sqrt(T)
        if cur > 1e-9:
            sd_ratio = float(cur / target_sd)      # what the bias WAS, per row
            mu0 = float(np.mean(log_r))
            log_r = mu0 + (log_r - mu0) * (target_sd / cur)

    drift_removed = None
    if dedrift:
        # (3) MARTINGALE DEDRIFT. The measure the option is priced under has
        # E[S_T] = S*exp(rT). Enforce that on the SAMPLE rather than assuming
        # lognormality, so the empirical and risk-neutral probabilities are
        # computed under the same forward.
        m = float(np.mean(np.exp(log_r)))
        if m > 0:
            drift_removed = float(math.log(m) - r * T)
            log_r = log_r - drift_removed
        else:                                       # unreachable in practice
            sig = float(np.std(log_r, ddof=1)) if iv is None else iv * math.sqrt(T)
            drift_removed = float(np.mean(log_r) - ((r * T) - 0.5 * sig * sig))
            log_r = log_r - drift_removed

    terminal = S * np.exp(log_r)
    pay = st.payoff_vec(terminal)
    return {"pop": float((pay > 0).mean()),
            "ev": float(pay.mean()),                 # per share, at today's cost
            "p05": float(np.percentile(pay, 5)),
            "p95": float(np.percentile(pay, 95)),
            "n": int(log_r.size),
            "n_eff": int(max(1, log_r.size // max(1, dte))),
            "dedrift": bool(dedrift), "vol_normalized": bool(vol_normalize),
            # sd_ratio is the width error the moment-match CORRECTED on this row
            # (rescaled sd / implied sd, pre-correction). It is shipped so the
            # bias can be monitored per row instead of re-measured by hand.
            "sd_ratio": sd_ratio,
            "drift_removed_log": drift_removed}


# ---------------------------------------------------------------- neutrality

# A structure counts as neutral in a greek when its NET exposure is small
# against the GROSS the legs carry — |sum(g)| / sum|g|. Scale-free by
# construction, which an absolute threshold is not: 0.5 vega is nothing on a
# $50k condor and everything on a $500 call. Delta is the exception and is
# judged per contract-equivalent, because "delta-neutral" has an absolute
# meaning (no share exposure) that a ratio would hide.
NEUTRAL_RATIO = 0.15          # net <= 15% of gross -> flat in that greek
DELTA_NEUTRAL_PER_CONTRACT = 12.0


def neutrality(st: Structure, S: float, r: float = 0.0) -> dict:
    """Which greeks this structure is actually flat in, and the honest caveat.

    THE ONE RELATIONSHIP THAT CANNOT BE DODGED. The Black-Scholes PDE ties the
    greeks together:

        theta + 0.5 * sigma^2 * S^2 * gamma + r*S*delta = r*V

    Delta-hedge it and it collapses to theta = -0.5 * sigma^2 * S^2 * gamma.
    Theta and gamma are the SAME QUANTITY with opposite signs, so:

      * long gamma ALWAYS costs theta. There is no convex structure that decays
        in your favour, at any strike, in any market.
      * a theta-neutral position is, at low rates, also gamma-neutral — it has
        no convexity left, and what remains is a leveraged share position. The
        synthetic proves it: long ATM call + short ATM put = delta 100, and
        gamma, theta and vega all exactly zero, because put-call parity makes it
        the stock. That IS "only delta in my favour", and its cost is that you
        own the stock's full downside.

    So "vega and theta neutral" is achievable and useful, but it is a CHOICE OF
    WHAT TO OWN, not a way to get something for nothing:

      vega-neutral, theta~0, delta-directional   -> vertical spread, synthetic.
          Pure direction. The options are financing, not the edge.
      vega-neutral, theta POSITIVE, delta-neutral -> short gamma. You are paid
          to carry move risk. This is the variance-risk-premium harvest, and it
          is the only one of the three with a measured premium behind it on this
          platform (see options_audit: VRP > 8 is worth +1.18 vol points).
      vega-neutral, theta-neutral, gamma POSITIVE -> forbidden by the PDE at
          low rates. If a screen offers it, the greeks are stale or wrong.
    """
    per_leg = []
    for l in st.legs:
        if l.right == "S":
            per_leg.append({"delta": l.qty * l.multiplier, "gamma": 0.0,
                            "theta": 0.0, "vega": 0.0, "rho": 0.0})
            continue
        g = bs_greeks(l.right, S, l.strike, l.iv, l.dte / 365.0, r)
        if g is None:
            continue
        per_leg.append({k: l.qty * g[k] * l.multiplier
                        for k in ("delta", "gamma", "theta", "vega", "rho")})
    net = {k: sum(d[k] for d in per_leg) for k in
           ("delta", "gamma", "theta", "vega", "rho")}
    gross = {k: sum(abs(d[k]) for d in per_leg) for k in net}
    n_contracts = max(1.0, sum(abs(l.qty) for l in st.legs if l.right != "S"))

    out = {"greeks": net, "gross": gross}
    for k in ("gamma", "theta", "vega"):
        out[f"{k}_neutral"] = bool(gross[k] > 1e-12 and
                                   abs(net[k]) / gross[k] <= NEUTRAL_RATIO)
        out[f"{k}_ratio"] = (abs(net[k]) / gross[k]) if gross[k] > 1e-12 else 0.0
    out["delta_neutral"] = bool(abs(net["delta"]) <=
                                DELTA_NEUTRAL_PER_CONTRACT * n_contracts)
    # Sign labels are what a reader actually acts on — "theta positive" says you
    # are PAID to wait, which is the whole reason to prefer one of these.
    out["theta_sign"] = "positive" if net["theta"] > 0 else "negative"
    out["vega_sign"] = "long_vol" if net["vega"] > 0 else "short_vol"
    out["gamma_sign"] = "long_gamma" if net["gamma"] > 0 else "short_gamma"
    return out


# ---------------------------------------------------------------- templates

# Each template returns a leg spec as (right, strike_selector, dte_selector, qty).
# strike_selector is a target ABS DELTA (calls positive, puts negative) or the
# literal "ATM"; the chain picker snaps it to a real listed strike.
TEMPLATES: dict[str, dict] = {
    "long_call":        {"dir": "bullish", "legs": [("C", "ATM", "near", +1)]},
    "short_call":       {"dir": "bearish", "legs": [("C", "ATM", "near", -1)]},
    "long_put":         {"dir": "bearish", "legs": [("P", "ATM", "near", +1)]},
    "short_put":        {"dir": "bullish", "legs": [("P", 0.30, "near", -1)]},
    "covered_call":     {"dir": "neutral", "legs": [("S", None, None, +1),
                                                     ("C", 0.30, "near", -1)]},
    "protective_put":   {"dir": "bullish", "legs": [("S", None, None, +1),
                                                     ("P", 0.30, "near", +1)]},
    "bull_call_spread": {"dir": "bullish", "legs": [("C", "ATM", "near", +1),
                                                     ("C", 0.25, "near", -1)]},
    "bear_call_spread": {"dir": "bearish", "legs": [("C", 0.35, "near", -1),
                                                     ("C", 0.15, "near", +1)]},
    "bear_put_spread":  {"dir": "bearish", "legs": [("P", "ATM", "near", +1),
                                                     ("P", 0.25, "near", -1)]},
    "bull_put_spread":  {"dir": "bullish", "legs": [("P", 0.35, "near", -1),
                                                     ("P", 0.15, "near", +1)]},
    "long_straddle":    {"dir": "neutral", "legs": [("C", "ATM", "near", +1),
                                                     ("P", "ATM", "near", +1)]},
    "short_straddle":   {"dir": "neutral", "legs": [("C", "ATM", "near", -1),
                                                     ("P", "ATM", "near", -1)]},
    "long_strangle":    {"dir": "neutral", "legs": [("C", 0.25, "near", +1),
                                                     ("P", 0.25, "near", +1)]},
    "short_strangle":   {"dir": "neutral", "legs": [("C", 0.25, "near", -1),
                                                     ("P", 0.25, "near", -1)]},
    "iron_condor":      {"dir": "neutral", "legs": [("P", 0.10, "near", +1),
                                                     ("P", 0.25, "near", -1),
                                                     ("C", 0.25, "near", -1),
                                                     ("C", 0.10, "near", +1)]},
    "iron_butterfly":   {"dir": "neutral", "legs": [("P", 0.15, "near", +1),
                                                     ("P", "ATM", "near", -1),
                                                     ("C", "ATM", "near", -1),
                                                     ("C", 0.15, "near", +1)]},
    # Wings straddle the ATM body (fixed 2026-10-23). They were 0.35 and 0.15,
    # i.e. both on the SAME side of the body, which builds two credit spreads
    # (seen: FANG +1 C220 / -2 C195 / +1 C230, a 2,174 credit), not a butterfly.
    "call_butterfly":   {"dir": "neutral", "legs": [("C", 0.65, "near", +1),
                                                     ("C", "ATM", "near", -2),
                                                     ("C", 0.35, "near", +1)]},
    "put_butterfly":    {"dir": "neutral", "legs": [("P", 0.35, "near", +1),
                                                     ("P", "ATM", "near", -2),
                                                     ("P", 0.65, "near", +1)]},
    "jade_lizard":      {"dir": "bullish", "legs": [("P", 0.30, "near", -1),
                                                     ("C", 0.25, "near", -1),
                                                     ("C", 0.12, "near", +1)]},
    "calendar_call":    {"dir": "neutral", "legs": [("C", "ATM", "near", -1),
                                                     ("C", "ATM", "far", +1)],
                         "needs_model_exit": True},
    "synthetic_long":   {"dir": "bullish", "legs": [("C", "ATM", "near", +1),
                                                     ("P", "ATM", "near", -1)]},
    "synthetic_short":  {"dir": "bearish", "legs": [("C", "ATM", "near", -1),
                                                     ("P", "ATM", "near", +1)]},
    "strip":            {"dir": "bearish", "legs": [("C", "ATM", "near", +1),
                                                     ("P", "ATM", "near", +2)]},
    "strap":            {"dir": "bullish", "legs": [("C", "ATM", "near", +2),
                                                     ("P", "ATM", "near", +1)]},
}

# Which greek profile each template is REACHED FOR. Not computed — this is the
# intent, and evaluate() checks the realised greeks against it so a template
# whose strikes were snapped badly is caught rather than trusted.
INTENT = {
    "vega_neutral":   {"bull_call_spread", "bear_call_spread", "bear_put_spread",
                       "bull_put_spread", "synthetic_long", "synthetic_short"},
    "theta_positive": {"short_put", "short_call", "covered_call", "iron_condor",
                       "iron_butterfly", "short_straddle", "short_strangle",
                       "jade_lizard", "bear_call_spread", "bull_put_spread",
                       "call_butterfly", "put_butterfly", "calendar_call"},
    "theta_neutral":  {"synthetic_long", "synthetic_short"},
    "long_gamma":     {"long_call", "long_put", "long_straddle", "long_strangle",
                       "strip", "strap"},
}


# ---------------------------------------------------------------- chain -> legs

# Expiry buckets a template can ask for. The ladder runs to a year because the
# owner trades out to 12 months; a structure is evaluated at EVERY bucket the
# chain can fill, because the same template is a different trade at 30 and at
# 300 days (theta and vega both scale with sqrt(T), and the empirical window
# that has to justify it grows with it).
EXPIRY_BUCKETS = {"near": 21, "mid": 55, "far": 120, "leaps": 300}

# Liquidity gates, applied BEFORE any edge number is computed or shown. A
# structure you cannot get out of has no expected value worth ranking, and the
# short legs are the binding ones — you can abandon a long option, never a short.
MIN_LEG_OI = 250            # per leg
MIN_SHORT_LEG_OI = 1000     # short legs must be exitable
MAX_LEG_SPREAD_PCT = 15.0   # (ask-bid)/mid


def chain_by_expiry(df) -> dict:
    """DataFrame from chain_history -> {expiry: {"dte": int, "C": [...], "P": [...]}}."""
    out: dict = {}
    for (exp, right), g in df.groupby(["expiry", "right"], sort=False):
        e = out.setdefault(str(exp), {"dte": int(g["dte"].iloc[0]), "C": [], "P": []})
        for rec in g.to_dict("records"):
            e[str(right)].append(rec)
    for e in out.values():
        for k in ("C", "P"):
            e[k].sort(key=lambda r: float(r.get("strike") or 0))
    return out


def resolve_expiries(chain: dict, buckets=EXPIRY_BUCKETS) -> dict:
    """bucket name -> expiry key, the nearest listed expiry at or beyond its floor."""
    got = {}
    for name, floor in buckets.items():
        cands = [(v["dte"], k) for k, v in chain.items() if v["dte"] >= floor]
        if cands:
            got[name] = min(cands)[1]
    return got


def _mid(row) -> float:
    """Executable mark for one contract: bid/ask mid, else last. NaN if neither."""
    b = float(row.get("bid") or float("nan"))
    a = float(row.get("ask") or float("nan"))
    if np.isfinite(b) and np.isfinite(a) and b > 0 and a >= b:
        return 0.5 * (b + a)
    l = float(row.get("lastPrice") or float("nan"))
    return l if np.isfinite(l) and l > 0 else float("nan")


def _spread_pct(row) -> float:
    b = float(row.get("bid") or float("nan"))
    a = float(row.get("ask") or float("nan"))
    if not (np.isfinite(b) and np.isfinite(a) and b > 0 and a >= b):
        return float("nan")       # no book (off-session) -> unknown, not zero
    m = 0.5 * (b + a)
    return 100.0 * (a - b) / m if m > 0 else float("nan")


def _row_iv(row) -> float:
    v = float(row.get("impliedVolatility") or float("nan"))
    return v if np.isfinite(v) and 0.01 < v < 4.5 else float("nan")


def pick_strike(rows, S: float, dte: int, right: str, selector,
                r: float = 0.0):
    """Snap a template's strike SELECTOR to a real listed strike.

    `selector` is either "ATM" or a target ABSOLUTE delta (0.25 = the 25-delta
    wing). Delta is computed from each contract's own stored IV rather than
    fetched, exactly as engine_options._bs_delta already does, so this works on
    any chain the engine has ever written including retroactively.

    Returns None when the sampled strikes do not bracket the target. That is
    deliberate and it is why some structures will be missing on some names: the
    chain sampler requests strikes near spot plus round numbers, so on a low-vol
    name the 10-delta wing simply is not in the fetched set, and INVENTING it by
    extrapolating off the sampled smile would be fabricating a tradeable price.
    """
    live = [x for x in rows if np.isfinite(_row_iv(x)) and np.isfinite(_mid(x))]
    if not live:
        return None
    if selector == "ATM":
        return min(live, key=lambda x: abs(float(x["strike"]) - S))
    target = float(selector)
    best, best_d = None, None
    for x in live:
        g = bs_greeks(right, S, float(x["strike"]), _row_iv(x), dte / 365.0, r)
        if g is None:
            continue
        d = abs(abs(g["delta"]) - target)
        if best_d is None or d < best_d:
            best, best_d = x, d
    # refuse to pass off a 45-delta contract as the 25-delta wing
    if best is None or best_d is None or best_d > 0.12:
        return None
    return best


def _sel_position(right: str, sel) -> float:
    """Where a selector sits against spot, in delta units: <0 below, >0 above.

    A 25-delta call sits above spot (+0.25), a 25-delta put below it (-0.25),
    ATM at 0 for either right. Ordering legs by this gives the strike order the
    template was written for.
    """
    d = 0.5 if sel == "ATM" else float(sel)
    return (0.5 - d) if right == "C" else (d - 0.5)


def strike_layout_problem(spec, strikes) -> str | None:
    """Why the snapped strikes do not form the template's shape, or None if they do.

    On a thin banked chain (1-3 strikes per expiry) distinct target deltas snap to
    the SAME listed strike: a jade lizard's two call legs both at 15.0 cancel and
    leave a naked short put under the lizard's name; a butterfly's wing lands on
    its body; a call spread has zero width. Same story when two targets land in
    the wrong order. Within one expiry, legs at different selector positions must
    sit at strictly ordered strikes; legs at the same position (an ATM straddle,
    an iron butterfly's body) may share one. Different expiries are not compared:
    a calendar's two ATM legs are meant to share a strike.
    """
    seen, by_exp = set(), {}
    for (right, sel, _b, _q), (k, exp) in zip(spec, strikes):
        if right == "S":
            continue
        if (right, exp, k) in seen:
            return f"two legs on the same contract {right} {k:g} {exp}"
        seen.add((right, exp, k))
        by_exp.setdefault(exp, []).append((_sel_position(right, sel), k, right))
    for exp, pts in by_exp.items():
        for pa, ka, ra in pts:
            for pb, kb, rb in pts:
                if pa < pb and not ka < kb:
                    return (f"strikes out of order at {exp}: {ra} {ka:g} should "
                            f"sit below {rb} {kb:g}")
    return None


def build_structure(name: str, tmpl: dict, chain: dict, S: float,
                    expiries: dict, r: float = 0.0) -> tuple:
    """(Structure, diagnostics) or (None, reason). Legs priced off the real book.

    Returns (None, reason) when the chain cannot supply distinct, correctly
    ordered strikes for the template (strike_layout_problem): the structure is
    skipped at that expiry rather than shipped under a name it does not have.
    """
    legs, worst_spread, min_oi, min_short_oi = [], 0.0, None, None
    for right, sel, bucket, qty in tmpl["legs"]:
        if right == "S":
            legs.append(Leg("S", float("nan"), 0, qty, S))
            continue
        exp = expiries.get(bucket)
        if exp is None:
            return None, f"no expiry for bucket {bucket}"
        node = chain[exp]
        row = pick_strike(node[right], S, node["dte"], right, sel, r)
        if row is None:
            return None, f"no strike near {sel}-delta {right} at {bucket}"
        px, iv = _mid(row), _row_iv(row)
        if not (np.isfinite(px) and np.isfinite(iv)):
            return None, "leg has no usable price or IV"
        oi = float(row.get("openInterest") or 0)
        sp = _spread_pct(row)
        if np.isfinite(sp):
            worst_spread = max(worst_spread, sp)
        min_oi = oi if min_oi is None else min(min_oi, oi)
        if qty < 0:
            min_short_oi = oi if min_short_oi is None else min(min_short_oi, oi)
        legs.append(Leg(right, float(row["strike"]), node["dte"], qty, px, iv,
                        expiry=str(exp)))
    if not legs:
        return None, "no legs"
    why = strike_layout_problem(tmpl["legs"], [(l.strike, l.expiry) for l in legs])
    if why:
        return None, why
    return Structure(name, legs), {
        "worst_spread_pct": worst_spread if worst_spread > 0 else None,
        "min_leg_oi": min_oi, "min_short_leg_oi": min_short_oi,
        "dte": max(l.dte for l in legs if l.right != "S"),
    }


def liquidity_verdict(diag: dict) -> tuple[bool, str]:
    """Tradeable or not, and why not. Runs before any edge number is computed."""
    if diag.get("min_leg_oi") is not None and diag["min_leg_oi"] < MIN_LEG_OI:
        return False, f"leg OI {diag['min_leg_oi']:.0f} < {MIN_LEG_OI}"
    if (diag.get("min_short_leg_oi") is not None
            and diag["min_short_leg_oi"] < MIN_SHORT_LEG_OI):
        return False, (f"short-leg OI {diag['min_short_leg_oi']:.0f} < "
                       f"{MIN_SHORT_LEG_OI} — you could not get out")
    sp = diag.get("worst_spread_pct")
    if sp is not None and np.isfinite(sp) and sp > MAX_LEG_SPREAD_PCT:
        return False, f"widest leg spread {sp:.1f}% > {MAX_LEG_SPREAD_PCT}%"
    return True, ""
