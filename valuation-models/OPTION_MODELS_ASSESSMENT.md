# Option pricing models — the exhaustive survey, what fits this book, and the Model Lab v2 build (2026-09-02)

## 0. The prompt, sharpened
> The Model Lab tab runs five faces (Pricer, Smile, Event, Density, Edge) that are scattered and not actionable. Survey
> every option pricing model — rulers, surface descriptors, dynamic models, volatility forecasters, decision layers — say
> what each computes, needs, is good and bad at, and whether it matters for a 5% options sleeve trading near-the-money
> spreads and 8-9-month multi-leg structures on US names. Then rebuild the Model Lab the way ◆ Capital and ◇ Models were
> built: one face, one dropdown, every model inverted into "what the option price implies vs what the underlying has
> delivered → hurdle → Read", heat only where measured, localhost first.

## 1. Verdict in five lines
1. **No pricing model makes money; the volatility forecast and the premium do.** Every model takes vol as an input. The
   only things on this tab with measured forward edge are two *Vol* cells: sell when VRP > 8 (+1.27 vol pts over
   always-selling, CI +0.54 to +2.07) and buy when IV sits in its bottom decile (+2.76, CI +1.57 to +4.53). Both are
   provisional pending the pre-registered forward test.
2. **The five faces are the right measurements in the wrong shape.** Pricer, Smile, Event, Density and Edge each hold one
   or two numbers that matter; nothing tells the reader which to act on. They become six *lenses* on one row.
3. **Coverage, not model choice, is the binding constraint.** Smile and Density fields populate on 20% of names, Event on
   23%, because the per-contract book has persisted for only three sessions. The face must say "no book" rather than
   print zeros, and the calendar decides when Skew/Surface/Event can be validated.
4. **Two models earn a place they did not have: a realised-vol forecaster (HAR-RV) and IV mean reversion (AR(1)).** The
   raw VRP compares implied vol with *past* realised vol; the hurdle should compare it with *forecast* realised vol, and
   both are testable today on 24 months of IV history and 10 years of OHLCV.
5. **Nothing here shows a theoretical price next to a market price as a verdict.** That is the fair-value mistake in
   options clothing: it restates the vol input and reads as a signal.

## 2. Every model, plainly (what it is · needs · strength · weakness · relevance here · becomes)
### A. Rulers — turn a price into a comparable number (implied vol) and a risk (greeks)
| Model | Needs | Strength | Weakness | Relevance | Becomes |
|---|---|---|---|---|---|
| Black-Scholes-Merton | S, K, T, r, q, σ | the common ruler; closed-form greeks | European, constant vol, continuous dividends | the IV every other number is quoted in | X lens greeks, IV inversion |
| Black-76 | forward, σ | futures/rates options | not for single stocks | none here | — |
| Binomial CRR / Leisen-Reimer / trinomial | same + steps | American exercise, discrete dividends, exact enough | slow at scale, oscillates (CRR) | the correct engine for American puts on payers | superseded by BjS for speed |
| Barone-Adesi-Whaley / **Bjerksund-Stensland 2002** | same | analytic American approximation, ms per contract | approximation error near ex-div | **shipped** (Pricer): early-exercise premium, ex-div risk | X lens |
| Roll-Geske-Whaley | discrete dividend schedule | exact American call with one dividend | one dividend only | Pricer already uses Black's approximation on the real ex-div schedule | X lens (dividend basis) |
| Finite differences (Crank-Nicolson) | PDE grid | any payoff, American, barriers | engineering cost | none for listed vanillas | — |
| Monte Carlo / Longstaff-Schwartz | paths | path-dependent, multi-asset, American by regression | slow, noisy greeks | none for vanillas | — |
### B. Surface descriptors — describe the smile and what it implies, no dynamics
| Model | Needs | Strength | Weakness | Relevance | Becomes |
|---|---|---|---|---|---|
| Quadratic / cubic smile in log-moneyness | 5-15 strikes | robust on sparse strikes; residual per contract | no arbitrage guarantee, flat wings | **shipped** (Smile) on 20% of names | F lens |
| SVI / SSVI (Gatheral) | 8+ strikes per expiry | arbitrage-free parametric surface, term-consistent | overfits sparse chains; needs the book to deepen | upgrade path when strikes justify it (roadmap §4) | F lens later |
| Local volatility (Dupire) | full arbitrage-free surface | exact fit to vanillas | unstable on sparse data, wrong dynamics | none | — |
| Breeden-Litzenberger density | fitted call curve | the market's whole implied distribution, model-free | numerically fragile, wing-dependent | **shipped** (Density): P(±10%) vs empirical | S lens |
| Model-free implied variance (VIX method) / variance-swap strike | full strip | the fair variance a swap pays | needs the strip; single names rarely have it | context only | — |
| Put-call parity implied borrow/dividend | call/put pairs | what the market charges for borrow and expects in dividends | needs clean quotes | useful diagnostic, not built | later |
### C. Dynamic models — volatility has its own process
| Model | Needs | Strength | Weakness | Relevance | Becomes |
|---|---|---|---|---|---|
| Heston | calibration to a surface | closed-form-ish, stochastic vol, skew from correlation | 5 parameters on 10 strikes = noise; term structure poorly fit | none: the data cannot support calibration | — |
| SABR | per-expiry smile | desk standard for smile interpolation, stable | per-expiry only; no jump | interpolation alternative to the quadratic | F lens later |
| Merton / Kou / Bates jump-diffusion | surface + jump params | earnings gaps are jumps | unidentifiable without deep books | the *idea* is shipped as the two-expiry jump decomposition | E lens |
| Variance Gamma / CGMY / Lévy | surface | fat tails and skew with few parameters | unstable; exotic-desk tool | none | — |
| Rough volatility (rBergomi) | high-frequency RV | best fit to short-dated ATM skew | research-grade; no pricing closed form | none | — |
| Stochastic-local vol | both | exotics consistency | engineering-heavy | none | — |
| GARCH option pricing (Duan; Heston-Nandi) | daily returns | prices options from a return model, no surface | fits poorly to real smiles | none as a pricer; GARCH survives as a forecaster (D) | — |
### D. Volatility forecasters — the part that pays
| Model | Needs | Strength | Weakness | Relevance | Becomes |
|---|---|---|---|---|---|
| Close-to-close RV, Parkinson, Garman-Klass, **Yang-Zhang** | OHLC | YZ captures overnight gaps the close-only estimate hides | window choice | **shipped** (Edge: RV YZ vs CC gap) | V lens delivered |
| EWMA (RiskMetrics λ 0.94) | closes | one line, adaptive | no mean reversion | fallback forecaster | V lens |
| GARCH(1,1) / GJR | closes | mean-reverting, leverage effect (GJR) | estimation noise on 600 names | candidate in the validation | V lens if it wins |
| **HAR-RV (Corsi)** | daily RV | the practitioner's forecaster; beats GARCH out of sample in most tests | needs RV history (have 10y) | **new**: rv_fcst | V lens delivered |
| IV mean reversion AR(1) | IV history | measured half-lives per name (MU 108 sessions, ORCL 40) | regime breaks | **new**: expected IV in 21 sessions | T lens |
| Earnings-jump decomposition | two expiries straddling the date | separates the gap from the ongoing premium; turns the −23% crush finding into a per-name number | needs both expiries populated | **shipped** (Event) on 23% | E lens |
| Variance risk premium models | IV, RV | the premium is the only persistent edge in the asset class | conditional on regime | **measured** cells | V lens |
### E. Decision layer
| Model | Needs | Strength | Weakness | Relevance | Becomes |
|---|---|---|---|---|---|
| Expected value / Kelly on an empirical distribution | bootstrapped returns | sizes a structure honestly | distribution choice drives it | Strategy Board already prices structures on p_emp vs p_model | stays on Strategy Board |
| Empirical tails vs risk-neutral tails | density + history | "the market charges 9% for a −10% move that has happened 5% of the time" | short histories, survivorship | **shipped** (Density edge_up10/dn10) | S lens |
| Wing edge (SHAPE × VOL) | wings.json | measured support; the far-OTM question his old book asked | 126 names | shipped | S lens |
| Merton distance-to-default | equity vol, leverage | credit-style tail read | not an options-trading tool | later, on Companies | — |

## 3. Best lens by situation (the "which model for which company" question, for options it is which lens for which trade)
| Trade | Primary lens | Second read | Measured? |
|---|---|---|---|
| Selling premium (covered calls, credit spreads) | **Vol**: IV vs forecast RV, IV percentile | Term: expected reversion | yes (VRP > 8 sell cell) |
| Buying premium / long vol | **Vol**: bottom-decile IV | Term: depressed vs own mean | yes (IV%ile ≤ 10 buy cell) |
| Earnings plays either side | **Event**: implied vs delivered earnings move | Vol ex-earnings | not yet (needs banked seasons, ≈ Nov 2026) |
| Near-ATM bull-call spreads, 1-3 months | Vol + **Surface** (is the long leg rich vs its own curve) | Exercise & carry (Θ/Vega) | surface untested (3 sessions of books) |
| 8-9-month multi-leg | **Term & reversion** + **Exercise** (American premium, ex-div risk on the short leg) | Skew & tails for the wings | reversion testable now on iv_history |
| Far-OTM calls (retired) | **Skew & tails**: RN P(+10%) vs empirical; wing edge | — | wing edge measured; density untested |
| Any trade | **Gate**: spread %, OI, volume — first, always | — | playbook rule |

## 4. Design — one face, six lenses (spec: OPTION_LENS_SPEC.md)
Identity (frozen) | Gate | Read · IV30 | Lens · <name>: Implied · Delivered · Hurdle · H %ile · context | Cross-lens (IV30,
IV %ile, VRP, Event edge, Skew 25Δ, Wing edge, Θ/Vega, Spread %). Auto = Event when earnings sit inside the far expiry and
the decomposition exists, else Vol. Reads: Vol rich / Vol cheap / Event rich / Event cheap / Puts rich / Calls cheap /
Vol elevated / Vol depressed / Contract rich / Fair / Illiquid / Ruler. The five old faces are retired into the lenses.
Rejected: a Heston/SABR calibration surface (data cannot support it), a model-price-vs-market column as a verdict, a
per-contract table on the per-symbol board (the OI-tab lesson). Kept for later: a per-name smile chart on click (roadmap §4).

## 5. Validation — what is measured, what is gated
Measured now (options_audit.json, 141k symbol-days, date-clustered block bootstrap, baseline-relative): VRP > 8 sell,
IV %ile ≤ 10 buy. Pre-registered and run in this build (OPTION_LENSES_VALIDATION.md): HAR-RV vs EWMA vs naive RV20
(Mincer-Zarnowitz, QLIKE, chronological out-of-sample); vol hurdle on forecast RV vs raw VRP as a predictor of vol P&L;
AR(1) reversion forecast of the 21-session IV change; the two measured cells re-scored on a chronological split.
Calendar-gated: Event (first banked earnings season), Skew/Surface/Density (3, 6, 12 months of chain history).
