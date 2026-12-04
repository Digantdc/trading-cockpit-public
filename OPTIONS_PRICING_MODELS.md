# Options pricing models — assessment and build recommendation
*2026-08-30. Written against the live state of `options.json` (as_of 2026-08-14) and
`engine_options_ibkr.py`.*

---

## Verdict

**1. No options pricing model will make you money, and none of them is supposed to.**
A pricing model is a *ruler and a risk calculator*, not a forecaster. Its two jobs are
(a) converting a dollar price into an implied volatility so that two different contracts
become comparable, and (b) telling you what you are exposed to. Every model below takes
volatility as an *input*. None of them tells you what volatility will be. Your P&L comes
from the volatility forecast and the risk premium you collect or pay — the formula is the
ruler, not the signal. Any pitch that a "better model" finds underpriced options is
selling you a ruler and calling it a map.

**2. Your binding constraint is not model choice. It is that the data a model would
consume has never reached a published file.** Measured on the live file, of 2,181 rows:

| Column | Populated (all rows) | Of rows that even have IV30 |
|---|---|---|
| `iv30` | 25% | 100% |
| `term_slope` | **1%** | 4% |
| `skew` | **2%** | 8% |
| `skew_25d` | **0%** | 1% |
| `call_wing` | **0%** | 1% |
| `atm_spread_pct` | **0%** | 0% |

And of the 567 rows carrying any IV at all, 512 are `model` — IBKR's single 30-day
constant-maturity number on the *underlying*, which has no strike dimension at all — against
just **55** derived from a real chain. **As published, you have no volatility surface.** You
have one volatility number for 55 names. Every model in Part 1 that is worth anything needs a
surface; the ones that don't are the ones you already have.

**This is a capture failure, not an entitlement one, and it is already fixed in code.** The
account *does* hold OPRA — the earlier "no OPRA" diagnosis in the engine comments and the
tab's method text was wrong, corrected 2026-08-29 against Account Management screenshots.
The real cause was `probe_live_options()` testing one hardcoded symbol, NVDA, whose boolean
gated the entire run to delayed data and was then cached into the checkpoint. NVDA was the
worst possible choice: it alone returned Error 10089 while a dozen other liquid names
answered normally in the same session. Both that probe and the missing per-contract IV were
fixed on 2026-08-29 — `implied_vol_from_price` now inverts Black–Scholes on the option's own
price (bid/ask mid in session, settlement close outside) and was verified on live chains at
**~95% of contracts filling**, with `gex` / `gamma_flip` / `gamma_peak` populating for the
first time.

So the table above is a photograph of the *pre-fix* 2026-08-14 file, which is the newest one
that exists. The surface machinery is written, tested against live chains, and has simply
never survived a full run into a published file. `atm_spread_pct` is the one genuine
exception: it needs a live quote book and is correctly null outside session hours, so it
will stay blank until a run lands *during* US market hours rather than merely on a weekday.

**3. The fix is already written and has never run.** `engine_options_ibkr.py:609` builds a
per-expiry quote book (strike, bid, ask, iv, oi, vol — ~40 rows/symbol) and was added
2026-08-15. **No raw chain file on disk contains it**, because the last successful full run
was 2026-08-14, the day before. `engine_options_picks.py:430` reads `raw["book"]["near"]`
and has been getting `None` for its entire existence — which is why Options Picks shows
6 rows and prices structures theoretically rather than off real quotes.

### Ranked shortlist

| # | Do this | Effort | Why it's ranked here |
|---|---|---|---|
| 1 | **Land one successful in-session full run** so `book` and the 2026-08-29 IV fixes persist | zero code | Everything below is blocked on it. Two weeks of already-written, already-verified capture code has never reached a published file. |
| 2 | **Earnings-jump decomposition** (Part 4, Example 1) | ~40 lines | Highest value per unit of work on the whole list. Needs two IVs and two DTEs, which you *already collect*. Turns your validated −23% IV-crush finding into a per-name, forward-looking number. |
| 3 | **Bjerksund-Stensland pricer + IV inversion** | ~120 lines | Your options are American on dividend-paying stocks. Black-Scholes is the wrong formula for them and you are currently inverting IV through it. |
| 4 | **Constrained smile fit** (quadratic-in-log-moneyness, SVI later) | ~150 lines | Turns 5–15 sampled strikes into a clean curve, which is what makes "is this contract rich" answerable at all. |
| 5 | **Get Spread % populated** | falls out of #1 | A gate your own playbook calls first and that has never once fired. Needs a live quote book, so only an *in-session* run can produce it. |
| 6 | Everything else in Part 1 | months | Not applicable to your data or your holding period. Reasons in the table. |

---

## Part 1 — Every model, plainly

Jargon defined as it appears. **Implied volatility (IV)** = the volatility number you must
feed a formula to make it output the price the market is actually showing. It is not a
forecast; it is a price quoted in different units.

### A. The ruler

**1. Black–Scholes–Merton (1973)**
*Says:* the stock drifts and diffuses with one constant volatility forever; returns are
lognormal; there are no jumps; you can hedge continuously at no cost.

- **Pros:** closed form, instant, and *invertible* — you can go price → IV and back. Greeks
  are analytic. Most importantly it is the **quoting language of the entire options market**:
  when a trader says "I bought 24 vol", they mean the BS input, not a belief about BS.
- **Cons:** every assumption is false. Real returns have fat tails. Real markets show a
  **volatility smile** — plot IV against strike and it curves upward at the wings instead of
  being flat, which is the market telling you it does not believe the lognormal assumption.
  BS is also formally wrong for American options (see B).
- **Verdict for you: keep it, but only as the unit converter.** Never as a fair-value oracle.

### B. American exercise and dividends

Every US single-stock option you trade is **American** — exercisable any day, not just at
expiry — and most of your value-sleeve names pay dividends. Early exercise has real value
on calls just before a dividend and on deep in-the-money puts. BS prices neither.

**2. Binomial / trinomial trees (Cox–Ross–Rubinstein, 1979)**
*Says:* chop time into steps; at each step the stock goes up or down; work backwards,
checking at every node whether exercising now beats holding.

- **Pros:** handles early exercise and *discrete* dividends naturally, which is exactly your
  case. Intuitive enough to debug. It is essentially what IBKR itself uses for its model
  greeks on US equity options.
- **Cons:** slow to converge (needs hundreds of steps for stable greeks); greeks are noisy
  unless you compute them off the tree's own nodes; still one volatility per tree.
- **Verdict: viable, but heavier than you need for a daily batch.**

**3. Bjerksund–Stensland (2002) / Barone-Adesi–Whaley (1987)**
*Says:* closed-form *approximations* to the American price — a European price plus an early-
exercise premium term.

- **Pros:** ~100× faster than a tree, accurate to a few cents for typical equity parameters,
  and invertible for IV. Roughly 100 lines of Python.
- **Cons:** an approximation; degrades for very deep ITM options and large dividends.
- **Verdict: this is the right pricer for your pipeline.** Tree only if you later need
  precision on a dividend-heavy deep ITM leg.

### C. Surface fitters — descriptive, not dynamic

These do not model *how* the stock moves. They describe today's smile so you can
interpolate it, sanity-check it, and detect which contracts sit off it.

**4. SVI / SSVI (Gatheral)** — "Stochastic Volatility Inspired"
*Says:* fit total variance across strikes with a 5-parameter formula per expiry, shaped to
be arbitrage-free.

- **Pros:** **what most equity desks actually store their surface in.** Robust to sparse
  strikes, fast, and there are published conditions guaranteeing no butterfly or calendar
  arbitrage — meaning the fitted surface can't imply a negative probability somewhere.
- **Cons:** purely descriptive — it tells you today's smile, never how it will move. 5
  parameters wants ~8+ strikes per expiry to be stable.
- **Verdict: the right target for you, with a caveat.** With 5–15 sampled strikes, start
  with a **constrained quadratic in log-moneyness** (3 parameters: level, slope, curvature)
  and graduate to SVI once the book capture proves it gives you enough strikes.

**5. Local volatility (Dupire, 1994)**
*Says:* volatility is a deterministic function of spot and time, σ(S,t), reverse-engineered
so the model reproduces *every* option price on the surface exactly.

- **Pros:** fits today's surface perfectly by construction. The standard first layer for
  pricing exotics on a desk.
- **Cons:** needs a **dense, clean, arbitrage-free surface** — you have 55 names with one
  number each. And its forward dynamics are known to be wrong: it predicts the smile
  flattens as spot moves, while real smiles are far stickier.
- **Verdict: not applicable.** Needs a hundred times the data you capture, to price
  instruments you don't trade.

### D. Dynamic models — volatility has its own life

**6. Heston (1993)**
*Says:* variance follows its own mean-reverting random process, correlated with the stock.
That correlation (usually negative) *generates* the skew instead of assuming it.

- **Pros:** economically sensible — mean reversion and vol-of-vol are real. Semi-closed-form
  via characteristic functions, so it's fast enough to calibrate. Good across term structure.
- **Cons:** 5 parameters, and calibration is genuinely unstable — the error surface is
  multi-modal, so two very different parameter sets fit today equally well and disagree
  tomorrow. Structurally **cannot fit short-dated skew**: no pure diffusion can make a
  1-week smile as steep as the market's, because a continuous process can't produce enough
  short-horizon tail.
- **Verdict: no.** You would spend weeks on calibration infrastructure to obtain a number
  you have no use for at a weeks-to-months holding period.

**7. SABR (Hagan et al., 2002)**
*Says:* forward price and its volatility both diffuse; 4 parameters (α level, β backbone,
ρ correlation/skew, ν vol-of-vol).

- **Pros:** the market standard for *interpolating a single expiry's smile*, especially in
  rates. Famous closed-form IV approximation, so it's instant. Parameters are intuitive.
- **Cons:** it is a per-expiry smile interpolator, not a term-structure model. The Hagan
  expansion can produce arbitrage at low strikes and long tenors.
- **Verdict: a reasonable alternative to SVI for layer 2**, but SVI's arbitrage conditions
  are better documented for equities. Pick one; don't build both.

**8. Jump-diffusion (Merton 1976; Kou 2002; Bates 1996 = Heston + jumps)**
*Says:* the stock diffuses *and* occasionally jumps by a random amount.

- **Pros:** explains the steep short-dated skew that diffusions cannot. And economically it
  is simply *true* for single names.
- **Cons:** in the general case, jump frequency and jump size are barely separately
  identifiable from option prices — many combinations fit.
- **Verdict: the general version, no. The special case, yes, and it is your best idea.**
  When the jump date is *known* — earnings — the identification problem vanishes and the
  model collapses to arithmetic you can do on two numbers. See Part 4, Example 1. This is
  the one place on this entire list where a real pricing model earns its keep in your setup.

**9. Variance Gamma / CGMY / Lévy models**
*Says:* drop the diffusion entirely; price moves are pure jumps of many sizes.

- **Pros:** fit fat tails with few parameters; tractable via characteristic functions.
- **Cons:** no vol-of-vol dynamics; awkward for anything path-dependent; thin practical
  advantage over jump-diffusion for listed equity options.
- **Verdict: no. Academic interest only, for you.**

**10. Rough volatility (Gatheral–Jaisson–Rosenbaum 2014; rough Bergomi)**
*Says:* volatility is far more jagged than a standard random walk — a fractional process
with Hurst exponent H ≈ 0.1.

- **Pros:** the strongest empirical fit anyone has to how the *term structure of skew*
  actually decays (roughly T^−0.4), which classical stochastic vol gets wrong. Genuinely the
  current frontier, and now in production at several banks.
- **Cons:** no closed form. Needs Monte Carlo or a trained neural approximator. Calibration
  is a research project, not a feature.
- **Verdict: no.** Correct, important, and irrelevant to a directional trader on a
  weeks-to-months horizon.

**11. Stochastic-local volatility (SLV)**
*Says:* a Heston-style stochastic backbone with a local-vol correction layered on top, so it
fits today's surface exactly *and* has believable forward dynamics.

- **Pros:** **this is the actual production workhorse** for exotics on equity derivatives
  desks — barriers, autocallables, cliquets.
- **Cons:** heavy calibration; only pays off for path-dependent products.
- **Verdict: no. You trade listed vanillas.** Worth knowing the name because it is the
  honest answer to "what do the quants run".

### E. No model at all

**12. Empirical / non-parametric forward distributions**
*Says:* skip the stochastic process. Ask what this stock has actually done over the next
N days, in matched conditions, across all available history.

- **Pros:** no distributional assumption to be wrong about. Directly answers the question
  you care about. **This is already your comparative advantage** — it is what edge-lab and
  the whole dashboard do, and it is where every measured edge you own came from.
- **Cons:** needs long history; non-stationary (regimes change); says nothing about *why*,
  so it can't extrapolate to conditions the sample never contained.
- **Verdict: this stays your forecast layer.** The pricing model's job is to translate the
  market's opinion into the same units so the two can be compared. That comparison is the
  trade.

---

## Part 2 — What options desk quants actually use

Split by function, because "quant" covers four different jobs:

**Listed equity vol market-making** (closest to your instruments, furthest from your style):
BS as the quoting language; a surface parameterization (SVI/SSVI or a proprietary spline)
for interpolation and arbitrage control; trees or PDE for American exercise and discrete
dividends. **The model does not pick their trades.** It keeps thousands of quotes mutually
consistent and computes the hedge. Their edge is the bid-ask spread and inventory
management, neither of which is available to you.

**Exotics / structured products:** local vol for the first pass, **stochastic-local vol** in
production, Monte Carlo with Longstaff–Schwartz least-squares regression for American and
path-dependent payoffs. Rough vol increasingly for vol-of-vol-sensitive books.

**Volatility relative value / vol arb** (the closest thing to a "model-driven" P&L):
variance risk premium, implied-vs-realized with a *good* realized estimator — Yang–Zhang or
Garman–Klass, which use the open/high/low/close instead of just closes and are several times
more efficient — plus skew and term-structure RV and **dispersion** (index vol against the
vol of its components). Note that almost none of that is a pricing model. It is a set of
*relative-value measurements* built on top of one shared ruler.

**Systematic / retail-scale:** BS, a smile fit, and an empirical distribution. Which is
exactly the stack recommended below.

**The single most important thing to take from this section:** desks **calibrate to the
market and hedge**. They do not use the model to decide direction. When a desk says an
option is mispriced, they mean mispriced *relative to other options on the same surface* —
a statement about internal consistency, which they can arbitrage because they trade both
legs at institutional cost. The retail version of "the model says it's cheap" is almost
always "my volatility input disagrees with the market's", which is a forecast, not a
model result.

---

## Part 3 — What fits your use case

Your constraints, stated honestly:

- **OPRA is held, but the pipeline only touches the chain once a day.** You get real
  per-contract quotes *during* a session and settlement marks outside one. That is plenty
  for a daily smile fit and useless for anything tick-driven — and it means the fit quality
  of every column below depends on whether the run landed in-session or after the close.
- **Daily batch, not intraday.** Your pipeline runs on a schedule; nothing needs to
  re-price tick by tick.
- **5% of capital in options, mixed structures, out to 8–9 months.**
- **American options on dividend-paying US single names.**
- **A validated empirical research pipeline** — genuinely rare, and your actual edge.

Those constraints eliminate, by themselves: local vol, Heston, Bates, Lévy, rough vol, SLV.
Not because they're wrong — because they consume a live dense surface you will never have,
to price dynamics that don't matter over a three-month hold.

What's left is a three-layer stack:

**Layer 1 — the ruler.** Bjerksund–Stensland for American options with discrete dividends,
with BS retained purely as the IV unit converter. Gives you honest deltas, an IV inversion
that isn't systematically biased by ignoring early exercise, and a fair-value reference.

**Layer 2 — the smile.** A constrained fit across strikes, per expiry, per name. Start with
quadratic-in-log-moneyness (level / slope / curvature), move to SVI when strike counts
support it. This is what makes *"is this specific contract rich?"* answerable — because the
honest comparison is against **the same name's own smile**, not against another company.

**Layer 3 — the forecast.** Your empirical forward distribution. Unchanged. This is the only
layer that carries alpha, and you already own it.

**The trade that falls out of the stack:** compare the implied distribution (layers 1–2)
against the empirical distribution (layer 3), *strike by strike* rather than only at the
money. You already do this at ATM — that's VRP. Extending it to the wings is the natural
next step and is aimed squarely at the structures you actually trade. No desk dashboard
gives you that, because desks care about hedging their book, not about whether a
25-delta call is cheap versus its own history.

---

## Part 4 — Worked examples

### Example 1 — Earnings-jump decomposition (highest value, lowest effort)

**The idea in one sentence:** if one expiry lands *before* earnings and another lands
*after*, the difference between their implied volatilities is the market's price for the
earnings move alone — and you can extract it as a single percentage.

**Definitions.** *Variance* = volatility squared. Variance is additive over time, which
volatility is not: two independent 1% days give variance 2×(1%²), so the two-day vol is
1%×√2 = 1.41%, not 2%. *DTE* = days to expiry. A scheduled event adds a lump of variance to
every expiry that contains it, and nothing to expiries that don't.

**Setup (illustrative numbers):**
- Expiry A: 10 DTE, lands **before** earnings. IV_A = 32%
- Expiry B: 24 DTE, lands **after** earnings. IV_B = 48%

**Step 1 — the ordinary, non-event volatility** is the clean expiry: σ_diffusive = 32%.

**Step 2 — total variance priced into B** (time in years, 24/365 = 0.06575):
0.48² × 0.06575 = 0.2304 × 0.06575 = **0.015150**

**Step 3 — the ordinary variance B would have had with no earnings:**
0.32² × 0.06575 = 0.1024 × 0.06575 = **0.006733**

**Step 4 — the earnings lump is the difference:**
0.015150 − 0.006733 = **0.008417**

**Step 5 — take the square root to get back to a percentage move:**
√0.008417 = **0.0917 → the market is pricing a 9.2% one-day earnings move.**

**Step 6 — the actual trade question.** Your `emp_move_mean` column already holds this
name's average absolute earnings move from history — say it is **6.1%**. Then:

> **Event Edge = 9.2 / 6.1 = 1.51** — the market is charging roughly 50% more for this
> event than the stock has historically delivered.

That number is directly actionable, it is comparable across every name on the board, and it
connects to a finding you have already validated: IV falls an average **−23% of peak on day
one** across 134 AI-cohort events. **Every input is a field you already collect** (`near_iv`,
`far_iv`, `near_dte`, `far_dte`, `earnings_inside`, `emp_move_mean`).

*Caveat, stated plainly:* this needs the two expiries to genuinely straddle the event. When
both contain earnings the decomposition is unidentified and must return null rather than a
number. Today `near_dte`/`far_dte` are populated on 20% of IV-carrying rows, so this ships
sparse until item 1 on the shortlist lands.

### Example 2 — Rich or cheap against the name's own smile

Suppose after fitting one expiry you have: ATM IV 30%, and the fitted curve says a strike
15% out of the money "should" sit at 34.2% (wings are always higher — that's the smile).
The actual mark on that strike inverts to **38.5%**.

- **Residual = 38.5 − 34.2 = +4.3 vol points rich** against its own name's smile.

That is a genuinely different statement from "38.5% is higher than 30%", which is just the
smile doing what smiles do. It is also different from comparing 38.5% to another company's
IV, which compares two businesses rather than two contracts. **The residual against the
name's own fitted curve is the only cross-sectionally honest richness measure** available
without an entitlement upgrade — and it needs the quote book from shortlist item 1.

### Example 3 — Why the delta on a far-OTM call is not what you think

**Delta** = how much the option price moves per $1 of stock. It is widely read as "the
probability of finishing in the money". Under BS those are nearly the same number. Under a
real smile they are not, and the gap is largest on far-OTM, longer-dated contracts.

A 15%-OTM call priced at ATM vol 30% might show delta 0.18. Priced correctly on the smile at
38.5%, the same strike shows delta ≈ 0.25. Same contract, same day — the difference is
purely which volatility you fed the ruler. If position sizing runs off a flat-vol
delta, it **understates the directional exposure of every wing position**, and the error
grows with time to expiry (largest for 8–9 month structures).

This is the clearest case for layers 1–2 that isn't about finding edge at all. It is about
knowing the position.

---

## Part 5 — New dashboard, or new metrics?

**Recommendation: no new tab for pricing models. Add columns to the existing Options tab,
and add exactly one new *view* — later, and only for the per-contract question.**

Reasoning:

**A pricing model is plumbing, not a view.** Nobody looks at a "Black-Scholes tab". The
model's output is a handful of numbers that belong next to the numbers they qualify. A
separate tab would split one decision across two screens.

**The Open Interest tab just taught this lesson expensively.** It carried ten rows per
symbol because it mixed a **per-contract** question into a **per-symbol** board, and the
result was 1,451 rows in which no two companies could be compared. Options data has exactly
this same trap: IV30, VRP and Event Edge are per-symbol; a smile residual is per-contract.
**Putting per-contract rows on a per-symbol board is precisely the mistake we just spent
this session undoing.**

### Phase 1 — capture (no UI change at all)
Land one successful full run so `book` persists. Verify a raw file contains
`book.near.calls[]` with real bid/ask/iv. **Nothing below can be built or even tested until
this is true**, and it has been silently false for two weeks.

### Phase 2 — three columns on the existing Options tab (all per-symbol)

**Not a fourth: wing VRP already exists and works.** `wing_edge` on Options Picks is
"what the 2σ call is worth versus what the tape actually delivers" (SHAPE × VOL), it is
populated 6/6 on the current file, and it is one of the few things here with measured
support behind it. `call_wing` (IV(25Δ call) − IV(ATM)) is the cost half of the same pair
on the Options tab. Nothing new is needed on the wing — it needs *population*, not columns,
which is Phase 1 again.


| Column | What it is | Source |
|---|---|---|
| **Earn IV** | implied one-day earnings move, % (Example 1) | two-expiry decomposition |
| **Event Edge** | Earn IV ÷ `emp_move_mean` — >1 = market charging more than history has delivered | ratio |
| **Ex-Earn IV** | IV30 with the earnings lump removed — the ongoing premium, separated from the event | same decomposition |
| **Spread %** | resurrect it — currently 0% populated, and your playbook gates on it first | quote book |

Ship all four **without** a measured-edge tag, consistent with how the rest of the board
labels unvalidated columns. Event Edge in particular *looks* like a signal and has no
forward base rate attached yet; measuring it is a separate piece of work, and the 134-event
IV-crush dataset is the natural place to start.

### Phase 3 — one new view, only if you want the drill-down
A **per-contract smile view for a single name**: strikes on the x-axis, IV on the y-axis, the
fitted curve drawn through them, each real contract plotted as a point coloured by its
residual (Example 2). That is a *chart*, not a table, and it answers a question no existing
tab does — "which specific contract on this name is mispriced against its own curve". Reached
by clicking a symbol, not as a top-level tab, so it never competes with the cross-company
boards.

**What I would not build:** a model-comparison tab, a Heston/SABR calibration surface, or
anything showing a "theoretical fair value" next to a market price. The last one is actively
dangerous — it reads as a signal, and it is only ever a restatement of your own volatility
input.

---

## Honest limitations

- Everything in Phases 2–3 is blocked on a capture that has never reached a published
  file. The 2026-08-29 fixes were verified on live chains at ~95% contract fill, so the
  expected coverage is measured rather than guessed — but it was measured mid-session on a
  probe, not across a full 150-name walk. The first successful run is also the real
  measurement.
- The `close`-mark IV inversion added 2026-08-29 uses r=0 and no dividend. That is under a
  vol point at 30 days but biases the 8–9 month leg you care most about — which the
  Bjerksund–Stensland pricer in shortlist item 3 fixes as a side effect.
- Outside session hours the marks are settlements, not trades, so an illiquid strike
  inherits a stale consensus. A smile fit must weight by open interest or reject thin
  strikes, or it will fit noise. This is the strongest argument for running the fit off an
  **in-session** capture: `atm_spread_pct` and any tradeability gate are only real then.
- **None of the proposed columns has a measured forward base rate.** They are better
  *measurements*, not proven edges. Whether Event Edge predicts anything is an edge-lab
  question, and should be answered there before it is traded.
