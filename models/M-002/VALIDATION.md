# M-002 · Capital reverse-DCF & ROIC engine — Validation Report

| | |
|---|---|
| **Model** | M-002 · Capital reverse-DCF & ROIC engine (`pipeline/fetch_valuation.py`) |
| **Version reviewed** | v3 (2026-08-25 build, tape of 2026-09-01/02) |
| **Validation date** | 2026-09-01 |
| **Validator** | Internal review, independent of the nightly build |
| **Rating** | **FIT FOR LIMITED USE — RELIABLE WITH CONDITIONS** |
| **Next validation** | 2027-09 (12 months, tier 2 since policy 1.5 / D-001 on 2026-10-26; was 2027-03 at tier 1) or earlier on any trigger in §7 |

---

## 1. Scope

What was reviewed: the reverse-DCF inversion (`Req g`, `Exit ×`, `Perp g`, `Hurdle`), the forward
DCF that shares its fade path, `ROIC − WACC`, the cost-of-debt family (`CoD`, `CoD New`, `Spread`)
and the five verdict chips shown on the Companies ◆ Capital face. Out of scope: the fundamentals
pipeline that feeds it (T-001), the cost-of-capital assumption table (T-002) and the lens suite that
imports its machinery (M-003) — each carries its own card.

The question the validation asked is the model's own claim, not a stronger one: *does this correctly
describe what a price already assumes, and is the description stable enough to act on?* The engine
makes **no forward-return claim**, so none was tested against a return benchmark; the absence of that
test is itself the top finding.

## 2. Evidence reviewed

| Evidence | What it is | Weight given |
|---|---|---|
| `CAPITAL_METRICS_AUDIT.md` | Metric-by-metric audit, 2026-08-23, against a live 3,509-row US `valuation.json`, a fresh 6,800-row scanner pull and 6 new SEC `frames` calls | Primary; every number measured, not asserted |
| `CAPITAL_DCF_ASSESSMENT.md` | Design/workflow assessment — what the inversion can and cannot answer | Primary for conceptual soundness |
| `HURDLE_BASE_ANALYSIS.md` | Out-of-sample window study, 20y of fiscal revenue, 3,491 US names, 9,100 matched observations across 1,979 names | Primary for the parameter selection |
| `REVERSE_DCF_EXPLAINED.md` | Worked derivation for two named companies | Replication source |
| `DATA_CONSISTENCY_FINDINGS.md` + `qa_checks.py` / `qa_report.json` | 13-check nightly consistency suite over 26 datasets | Data quality |
| `COUNTRY_METRICS_AUDIT.md` (Tier 2 #6) | Sector-aggregate estimator bias that leaks into the aggregate DCF | Secondary |
| Code read of `fetch_valuation.py` | `_fade_path`, `forward_ev`, `terminal_value`, `terminal_g`, `roic_net`, the bisection | Independent re-derivation |

Independent work done by the validator rather than relied on: the mid-year terminal discounting
exponent was re-derived from scratch and confirmed correct, and the shared-`_fade_path` round-trip
identity was re-run. Everything measured on a historical panel (beta perturbation, the horizon
comparison, the window study) was **relied on from the developer's own studies** — reliance is
declared in §6.

## 3. Findings by severity

### HIGH — 1

**H1 · No forward-return validation exists for any Capital column or chip.**
Not one of `Req g`, `Hurdle`, `Exit ×`, `ROIC − WACC` or the five verdict chips has a measured base
rate: no "names printing `Priced low` returned X over N months versus a matched control". The panel
needed to run one (`valuation_history.parquet`) only began accumulating on 2026-08-22, so the
earliest honest read is roughly 2027-08 for a 12-month horizon. **What changes:** nothing on the face
may enter an automatic screen, ranking rule or sizing rule; the chips stay descriptive. **What would
close it:** a forward-return study on the accumulating history with a sector- and size-matched
control, run at the same horizon the 70% value sleeve actually holds (3-6 months and longer).

### MEDIUM — 3

**M1 · The levels are far less precise than the face renders them.**
The inversion is well-conditioned in *rank* and badly conditioned in *level*: implied growth is
WACC-leveraged at roughly 7.7 : 1, so plausible beta estimation error alone puts a band of about
±8-11pp around a printed `Req g` or `Hurdle`, and **5.2% of rows change the sign of `Hurdle`** under
beta noise before any modelling error is counted. Rank survives it (Spearman 0.979-0.998 under the
same perturbation). The face prints one decimal place. *What changes:* render ranks/bands and state
the precision limit on the face; never quote a single-name level to a decimal, and never read the
sign of `Hurdle` for one name as a fact.

**M2 · The cost-of-debt family is definitionally inconsistent and thinly covered.**
`CoD` divides interest on *all* indebtedness by *long-term debt only* — numerator and denominator are
different debt, so the rate is overstated for names with material short-term borrowings. `CoD New`
and `Spread`, the sharper marginal-cost read and the one genuinely novel column, cover **2.3%** of
the tape. `credit_warn` is effectively a decile threshold wearing an absolute label. *What changes:*
fix the debt base, demote `Spread` to a badge at that coverage, and do not read `credit_warn` as a
credit opinion.

**M3 · The two inversions run different effective models on fast growers.**
`FADE_CAP` clips the explicit path at 25% growth and binds on **18.9%** of the tape; for those names
it moves `Exit ×` by −34.5% while leaving `Req g` untouched. The two columns therefore stop being two
views of one model exactly where growth expectations are highest. *What changes:* read `Exit ×` and
`Req g` together only outside the clipped set; the clip should be flagged on the row.

### LOW — 3

**L1 · Growth and the discount rate remain one equation in two unknowns.** `Req g`'s Spearman
against WACC is +0.573, so part of "demanding" is simply "risky". The break-even-WACC companion (one
more bisection on existing machinery) would make the confound visible on the row. Open.

**L2 · The sector-aggregate DCF inherits an upward bias.** It is fed a cap-weighted *mean* ROIC
rather than the Sum/Sum form, so aggregate `Exit ×` / `Req g` / `Hurdle` are biased in the same
direction as the country-board weighted family (`COUNTRY_METRICS_AUDIT` Tier 2 #6). Single-name rows
are unaffected.

**L3 · Silent input defaults and a survivorship-biased universe.** 405 rows with no TTM revenue
growth are handed 5% with no flag; the universe is today's listings only, so any future backtest on
it will read optimistic unless the panel is rebuilt point-in-time.

### Resolved during the review period (not counted above)

The v2 correction — **the terminal must fund its own growth** — removed the one real economic error.
The old terminal assumed reinvestment was free, overstating terminal cash flow by 50% at a 12% ROIC
and by 339% at 5%, biased hardest against exactly the capital-hungry names the face was calling
cheap. Shipped effect on the live tape: median `Req g` 1.6% → 16.4%, median `Hurdle` −5.9pp → +8.7pp,
**281 of 918** negative hurdles flipped positive. The half-year exit-multiple roll (+4.2% at the
median, 60 of 1,083 negative `Re-rate` rows flipped) and two duplicate-column bugs (`beta5`/`beta1`)
were fixed in the same version.

## 4. Replication and controls

* **Round-trip identity.** Forward and reverse share one `_fade_path`, asserted every night:
  median error **3.97e-15 over 1,240 rows** at the v2 build and **4.2e-15 over 3,158 rows** at the
  reviewed build. This is a continuous replication test and the strongest control on the face.
* **Worked replication.** Every number in `REVERSE_DCF_EXPLAINED` was re-derived from raw inputs for
  two named companies and matched the shipped `valuation.json`.
* **Mid-year discounting.** Re-derived independently; correct as implemented.
* **Guard behaviour.** A bisection that hits a bound is **nulled, not reported** — the engine
  produces a blank rather than a bounded answer. Verified in code; this is the right failure mode.
* **Data quality.** `qa_checks.py`, 2026-09-01 full run: **1 RED · 6 AMBER · 12 OK across 26
  datasets**. The RED was a known SEC-family blackout (five US columns 100% null against a ~40%
  baseline) caused by a `NameError`, not a data problem; the 2026-09-02 file shows `sbc_rev` 46.0%,
  `fcf_sbc_yield` 67.5% and `debt_raised_pct` 40.3% restored. Scanner throttles that return HTTP 200
  with nulls are guarded upstream by `MIN_SCAN_ROWS = 3000` and `MIN_KEEP_FRAC = 0.5`.
* **Parameter selection was measured, not conventional.** The 5y Hurdle base won out-of-sample on
  ranking power (Spearman **0.222** vs **0.178** for TTM, on 9,100 matched observations), and the 7y
  explicit horizon was chosen from four measured variants. That these parameters were *selected on
  data* is why `classification.tests.fitted_to_data` is true even though nothing is trained.

## 5. Conceptual soundness

Reverse-first is the right design for a 10,631-name tape: it removes the analyst's growth guess,
which is the single largest source of variance in a conventional DCF, and replaces it with a solved
quantity that can be argued about. The masking of Financials and Real Estate is correct — enterprise
free cash flow is not meaningful for them. The remaining conceptual gap is structural rather than a
defect: one equation cannot separate growth from the discount rate (L1), and roughly half the
universe carries negative free cash flow, where the inversion is undefined or degenerate.

## 6. Reliance

**May rely on:**
* Within-sector **rank-ordering** on `Req g`, `Hurdle` and `Exit ×` (rank is stable at Spearman
  0.979-0.998 under beta perturbation).
* The model as a **description of embedded expectations** — the prompt for a research argument in the
  70% value sleeve, sized and timed by the analyst.
* **`ROIC − WACC` as a first gate**: below zero, growth subtracts value and the price columns answer
  a question that does not matter yet.

**May not rely on:**
* Any **level** quoted to a decimal — the honest band is roughly ±8-11pp from beta error alone.
* The **sign** of `Hurdle` for a single name (5.2% of rows flip on beta noise).
* Any **verdict chip as a forward-return claim** — none of the five has a measured base rate.
* **Financials, Real Estate** (masked) or the negative-free-cash-flow half of the universe.
* Automatic **sizing, entry or exit**, and any use inside an **options** screen, where the model's
  horizon does not exist.

**Declared reliance on developer work:** the beta-perturbation, horizon-comparison and revenue-window
results were relied on as reported rather than re-run. They are internally consistent with the live
tape and with the code read, but they have not been independently reproduced.

## 7. Conditions and next-validation triggers

| ID | Condition | Status |
|---|---|---|
| C1 | No Capital column enters an automatic screen or sizing rule until a forward-return test on `valuation_history.parquet` exists | **open** — earliest read 2027-08 |
| C2 | `Req g` / `Hurdle` rendered as ranks or bands, with the ±8-11pp precision limit stated on the face | partially done — note in the guide, one-decimal rendering remains |
| C3 | Fix the CoD debt-base mismatch; demote `cod_spread` to a badge at 2.3% coverage | open (audit §4.1-4.3) |
| C4 | Replace the cap-weighted mean ROIC in the sector-aggregate DCF with the Sum/Sum form | open (`COUNTRY_METRICS_AUDIT` Tier 2 #6) |
| C5 | Add the break-even-WACC companion so the growth-vs-risk confound is visible on the row | open — one more bisection on existing machinery |
| C6 | Keep `qa_checks` C3/C8 in the nightly path — the SEC family blacked out for a week in 2026-08 unnoticed | check done, `run_all.sh` wiring open |

**Re-validate before the 6-month date if any of these occur:** the fade path, terminal rule, ERP
table or `FADE_CAP` changes; the universe or the market-cap floors move materially; the round-trip
assertion or `qa_checks` C8 fails on two consecutive nights; the SEC-frames coverage drops below the
~40% baseline again; a forward-return study becomes runnable (that study **replaces** this rating
rather than supplementing it); or any Capital column is proposed for an automatic rule, which voids
C1 and requires a fresh review first.

## 8. Rating rationale

**FIT FOR LIMITED USE.** The engine does what it says it does: the arithmetic is verified, the one
economic error found has been fixed and measured, the inversion replicates to machine precision, and
the ranking is stable enough to organise research across 20 markets. What it does not have is any
evidence that the ordering it produces predicts anything. That gap is not a defect of the build — the
model never claimed forward returns — but it is exactly the gap that separates "reliable description"
from "usable signal", and the conditions above are written to keep the face on the right side of it
until the history is long enough to test.
