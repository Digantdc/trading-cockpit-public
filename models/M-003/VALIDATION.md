# M-003 · Valuation Lens Suite — Validation Report

| | |
|---|---|
| **Model** | M-003 · Valuation Lens Suite, 8 lenses + 19 fair-value context models (`pipeline/engine_valuation_models.py`) |
| **Version reviewed** | v2 (2026-09-02 build, 10,619 rows / 20 markets) |
| **Validation date** | 2026-09-02 |
| **Validator** | Internal review, using the pre-registered chronological split as the primary artefact |
| **Rating** | **FIT FOR LIMITED USE — CONTEXT ONLY** |
| **Next validation** | 2027-09 (12 months) or earlier on any trigger in §7 |

---

## 1. Scope

Reviewed: the eight lens inversions (D/B/C/P/E/G/K/F), the 18-route routing table and its two
overlays, the `vdict` Read, the evidence gate that decides where heat renders, and the 19 fair-value
models now serving as grey context. Out of scope: M-002's reverse DCF and cost-of-capital inputs
(imported wholesale, own card), T-001's fundamentals composites, and the face's rendering code beyond
verifying that the gate is actually enforced.

The claim tested is the face's own: **does a lens hurdle rank forward returns within a business
route?** That question was pre-registered and answered. The answer is mostly no, and this report's job
is to make sure the face says so.

## 2. Evidence reviewed

| Evidence | What it is | Weight |
|---|---|---|
| `valuation-models/SPLIT_VALIDATION_V2.md` + `split_results_v2.json` | The pre-registered grid: 106 cells frozen **before** any IC was computed, 75 scored, 22,282 US company-years fy2017-24, 3,183 symbols, 18 routes, train fy2017-20 / test fy2021-24, heat = test t ≥ 2 **and** BH q0.10 | Primary |
| `valuation-models/SPLIT_VALIDATION.md` (v1, 62 cells) | The predecessor grid — independent cross-check on the same panel with a different metric set | Corroborating |
| `valuation-models/LENS_SPEC.md` | The frozen specification the grid was registered against | Contract |
| `VALUATION_MODEL_ASSESSMENT.md` (2026-08-23) | The full-sample study that generated the hypotheses: 25,875 company-years, 8 annual forward windows | Hypothesis source only, explicitly discounted |
| `valuation-models/STATE.md`, `VALUATION_MODELS_ASSESSMENT.md` | Build log, coverage, shipped deviations from spec | Implementation |
| Code read of `engine_valuation_models.py` | `ROUTES`, `LENSES`, `LENS_H`, `LENS_FV`, `ROUTE_LENS`, `ROUTE_MULT`, `ONE_SIDED`, `MODELS`, the tier plumbing | Independent |

**Independently re-derived by the validator:** the `lens_tier` counts, straight out of
`split_results_v2.json` — **2 edge · 18 weak · 36 none · 26 untested across 82 cells** — which match
the document. **Relied on as reported:** the ICs, t-statistics, Q5−Q1 spreads and the ρ = 1.000
monotonicity check; the grid was not re-run.

## 3. What the design gets right

The single most important thing about this model is **how it was tested**. The grid was frozen before
scoring, the orientation was fixed per metric so a positive IC always means "ranks as claimed", a
significantly negative t is an `investigate` rather than a licence to flip a sign, and the multiple-
comparison correction runs across the whole grid rather than per cell. That is the correct procedure,
and it is why the findings below can be trusted in the negative direction.

Two further design choices are right and worth recording. Routing by **business type rather than GICS
sector** is correct — "Financials" is 40% banks, 20% BDCs and SPACs, 16% insurance, 13% asset
managers and 9% leasing, and one model for all of them is indefensible. And **importing** the DCF
machinery from `fetch_valuation` instead of re-implementing it means ◇ Models cannot silently
disagree with ◆ Capital about a number both faces show.

## 4. Findings by severity

### HIGH — 1

**H1 · The face's central claim fails its own pre-registered test.**
Of the sixteen scored primary-lens hurdles, **none keeps edge on the test half**: 5 weak, 11 none, 0
investigate. Worse, the hurdles that looked strongest in the train half are precisely the ones that
died — communications' dividend hurdle t 5.85 → **0.28**, banks' ROTE hurdle 3.82 → **0.59**,
utilities' dividend hurdle 1.86 → 0.84, energy's normalised P/E premium 1.39 → 0.42. On the full
sample four of those five would have shipped as evidence. Only consumer discretionary's Graham hurdle
crosses roughly intact (1.95 → 1.37) and it is `weak`.
**What changes:** no Hurdle column may be ranked, screened or sorted on; the Read stays descriptive;
heat is gated to the two cells that earned it. All three are implemented.
**What would close it:** a pre-registered forward test on a live production panel (not a fiscal-year
reconstruction) over a horizon the value sleeve actually holds.

### MEDIUM — 2

**M1 · The only two edge cells are a relabelled v1 finding, and they sit on the wrong lens slot.**
Banks (test IC 0.228, t 10.23, +17.3 pp/yr) and utilities (IC 0.235, t 16.27, +19.2 pp/yr) both clear
t ≥ 2 and BH — on cross-lens `norm_prem`, which inside a route-year is a strictly monotone transform
of `P / median-7y-EPS` (rank ρ = 1.000). The bank cell is numerically v1's `pe_n7` cell (IC 0.229,
t 7.87) and the utility cell is the EPS cousin of v1's `cca_ebitda_n5` cell (IC 0.326, t 9.17). The
only methodological difference is that v2 uses medians where v1 used means. **Lens C is the SECONDARY
lens on both routes**, so the shipping primary carries none of the evidence, and the leaderboard's
Med hurdle column consequently shades nothing at all.
*What changes:* the face must not present the two edge cells as a discovery of the lens framework —
they are a normalised-multiple fact that predates it. Swapping the primary for the secondary on the
strength of test-half numbers is exactly the overfit the split exists to prevent, and has correctly
not been done.

**M2 · The evidence panel is US-only and leans on five stated proxies.**
Every tier gating heat on 20 markets was estimated on US company-years. The panel's proxies
(`proxies` block in `split_results_v2.json`) are: COE = 10Y UST + 5% × beta with **beta constant per
name**; **WACC ≈ COE** — no cost-of-debt history, so levered names' WACC is overstated and their
`cap_years` understated; **EBIT ≈ net income grossed up at 21%**, so NOPAT collapses to net income
with no interest add-back and levered ROIC is understated; **g = 3% flat**; **EV = mcap + total debt**
with no cash netted, pushing cash-rich names' `growth_share` and `cap_years` up. Lens K and lens E are
therefore tested under a systematically distorted version of themselves.
*What changes:* the tiers may not be quoted as evidence for a non-US name; lens K's `none` verdicts
are "not shown to work under these proxies", not "shown not to work".

### LOW — 3

**L1 · `growth_share` is backwards in PM units and must never be shaded low-is-good.** Its rank IC is
about zero (mean +0.009) but Q5−Q1 is negative in **14 of 14** routes, mean −10.7 pp/yr. Part of that
is a loss-maker effect: 29.4% of company-years sit clipped at exactly 100 and 99.9% of them are
loss-makers, one giant tie that both flattens the IC and stuffs the expensive tail. Lens E ships as a
descriptor of what the price is made of. Implemented.

**L2 · Two metrics have attractive tails made of negative earnings.** `cycle_pos` goes negative in a
loss year (6.8% of defined company-years) and, oriented lower-is-better, sorts those names to the top
as "deepest trough". `growth_share`'s cheap tail has the same problem in reverse. Both are spec
behaviour, kept deliberately, but neither tail should be read as a screen.

**L3 · Coverage is thinnest where the lens is most distinctive.** K 32.2% of rows, F 45.5%, D 59.4%
(41% of company-years by construction on the panel — payers with a five-year DPS history and a yield
≥ 0.5%). Communications' D cell is thin in names as well as dead in the test half. Four routes —
`bdc`, `spac`, `biotech_loss`, `developer` — never reach the 25-name cell minimum, so every cell on
them is untested; lens F is untestable everywhere because no feed serves NCAV, current liabilities or
a cash history.

## 5. Conceptual soundness

Expressing nineteen incompatible fair-value models in one grammar — implied versus delivered — is a
genuine improvement in legibility, and it is what made a like-for-like test possible at all. But the
validation exposes the limit of the idea: **inside a scoring cell, inverting a multiple into a
premium is a monotone transform of the multiple**, so `norm_prem`, `n5_prem` and `mult_prem` carry
exactly the information of "cheap versus its peers this year" and nothing more. The document says so
itself and claims nothing else. The one field that is legitimately two-dimensional is `gvm` (growth
percentile minus multiple percentile) — and it is also the one field that never points the wrong way:
Q5−Q1 positive in 14 of 14 routes, mean +10.4 pp/yr, test IC positive in 13 of 14 — while **no route
clears the pre-registered bar** (best: insurers t 6.90, banks 2.72, utilities 2.61, staples 2.52,
consumer discretionary 2.16, all failing BH). The routes share four years and one market factor, so
the across-route sign count is descriptive, not a test. A pooled cross-route `gvm` test is the obvious
next pre-registration and this run is not entitled to score one.

## 6. Reliance

**May rely on:**
* The lenses as **descriptions of embedded expectations** — what a price implies under a model that
  suits the business, as the opening move of a research argument.
* **Lens C `norm_prem` on banks and utilities**, the only two cells that cleared t ≥ 2 and BH out of
  sample, remembering they are a normalised-multiple fact and not a lens-framework result.
* **`gvm` as a consistency read** — "grows faster than its multiple rank" — labelled descriptive.
* Coverage, routing and the Read being what `LENS_SPEC` says, subject to the three documented
  deviations.

**May not rely on:**
* **Any Hurdle as a ranking or screening signal.** Zero of sixteen primaries survived.
* **`growth_share` as attractiveness** — it is backwards, −10.7 pp/yr across every route.
* The **fair-value and Upside columns** as a valuation opinion; they are grey context by owner
  amendment of 2026-09-02.
* The **US-derived tiers applied to a non-US name** as though they had been tested there.
* **Swapping a primary lens for its better-performing secondary** without a fresh pre-registration.
* The **August full-sample numbers** (`evidence_aug`) as evidence — they are the hypothesis list the
  split was built to discount.

## 7. Conditions and next-validation triggers

| ID | Condition | Status |
|---|---|---|
| C1 | Heat renders only where `lenses[].evidence[route] == 'edge'`; no leaderboard column shades unless the route's **primary** lens earned the tier | **done** — verified on the shipped face (JPM shades on forced C; PBF/MPC/DINO on energy shade neither) |
| C2 | `Growth share` is never heat-shaded low-is-good; lens E ships as a descriptor | **done** |
| C3 | A pooled cross-route `gvm` test is pre-registered before any pooled number is quoted | open |
| C4 | No route's primary/secondary lens is reordered on test-half evidence | open (standing) — utilities' and banks' secondaries both out-perform and have deliberately not been swapped |
| C5 | Re-run the split on a non-US panel, or state on the face that the tiers are US-derived | open |
| C6 | The two edge cells are described as normalised-multiple evidence, not as a lens-framework discovery | open — wording |

**Re-validate before the 12-month date if any of these occur:** a new fiscal year lands and the grid
is re-registered and re-run; `LENS_SPEC` changes a lens formula, an orientation or the routing table;
the tier gate is loosened, or heat is extended to a cell that did not clear BH; a pooled or non-US
test is run (that test **replaces** the relevant findings here); any hurdle column is proposed for a
screen, a rank or the Picks engine, which voids the reliance statement and requires a fresh review
first; or the peer-median floor `MIN_PEER_N` is lowered, which would change what every P and C cell
is measured against.

## 8. Rating rationale

**FIT FOR LIMITED USE — CONTEXT ONLY.** The build is careful, the arithmetic is sound, the routing is
better reasoned than the sector scheme it replaces, and the validation was run in the one way that
makes a negative result believable — pre-registered, corrected for multiplicity, and reported against
the developer's own interest. The result is that the framework's headline claim does not hold:
inverting a model into a hurdle produced no predictive content beyond the normalised multiples that
were already known to work on two routes. That is a good outcome for a *context* face and a
disqualifying one for a signal, and the rating says which of the two this is.
