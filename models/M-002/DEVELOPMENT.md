# M-002 · Capital reverse-DCF & ROIC engine — Development Document

**ID** M-002 · **version** v3 (2026-08-25) · **owner/developer** Digant (sole) · **class** model ·
structural (§9) · **tier** 2 (Medium × Medium; High before the policy-1.5 structural discount, D-001) · **status** production ·
**code** `pipeline/fetch_valuation.py` (2,070 lines) + `pipeline/markets.py` (T-002) ·
**output** `web/data/valuation.json`, 10,631 rows / 20 markets, plus a nightly append to
`data/valuation_history.parquet` · **document date** 2026-09-03, compiled from evidence dated
2026-08-22 → 2026-09-02.

## 1. Purpose and intended use
For every listed name with positive free cash flow, invert today's enterprise value into the
assumption that would justify it, and set that against what the business has delivered: **Req g**
(the 7-year revenue CAGR the price requires), **Exit ×** (the EV/EBITDA the terminal implies),
**Perp g** (the perpetuity rate the residual demands), **Hurdle** (`Req g −` trailing 5y revenue
CAGR — must it accelerate or decelerate?), **ROIC − WACC**, and one verdict chip per row:
`demanding` / `priced_low` / `terminal_bet` / `burns_capital` / `credit_warn`.

**Decision supported.** Whether a name deserves a multi-month equity position in the 70% value
sleeve, and how large. Concretely: a name chipped `burns_capital` leaves the buy list even when its
price looks undemanding, because growth there subtracts value.
**Out of scope.** Entries and exits (Highs & Lows / Swing own those); the 5% options sleeve — an
expectations gap closes over one to three years and cannot pay inside an option's life; Financials
and Real Estate (masked); the 51% of the tape with negative free cash flow.

## 2. Business need and materiality
A forward DCF across 10,631 names ranks the assumption generator, not the companies. Reversing the
direction removes the analyst's opinion from the arithmetic: the output is a *claim about the
business* that can be checked against evidence rather than a fair value to be argued about. Nothing
else on the platform answers "what would have to be true" across the whole tape.

**Materiality is High under the written policy on two separate triggers** — it feeds another model
(M-003 imports its DCF machinery and republishes its `rdcf_*` columns) and it informs the 70% value
sleeve, which is ≥25% of capital. The counter-reading is Medium: every position is human-reviewed,
nothing is auto-sized or auto-exited, and equity positions are reversible. Until 2026-10-26 the card
applied the policy literally (High → **tier 1**, 6-month revalidation). **Decided 2026-10-26 (D-001):**
the owner amended the policy (v1.5) with a structural discount — a structural model that declares no
fitted parameters (`classification.fitted_parameters = "none"`; the two data-selected design choices are
listed as `frozen_choices`) and human-reviewed use (`materiality.human_reviewed = true`) drops High →
Medium. The card now carries `base_rating: High`, `rating: Medium`, so M-002 sits in **tier 2**: 12-month
revalidation, monthly PSI + outcome loop, no challenger requirement.

## 3. Data and inputs
| Source | Fields | PIT | Caveat |
|---|---|---|---|
| TradingView scanner (one call per market) | EV, mcap, TTM revenue/FCF/EBIT/EBITDA, debt, equity, assets, β5, β1, 20y fiscal revenue array | no | survivorship-biased (today's listings); a throttle returns HTTP 200 with nulls — guarded upstream by `MIN_SCAN_ROWS=3000` / `MIN_KEEP_FRAC=0.5` |
| SEC XBRL `frames` (US) | quarterly interest expense, debt instalments, SBC | yes | `cod_marg`/`cod_spread` exist on 2.3% of the US tape by construction; the family was 100% null 2026-08-25 → 2026-09-01 on a `NameError`, restored in the 2026-09-02 run |
| `TVC:xx10Y` via `markets.py` | risk-free rate; terminal bar `rf − 0.70pp`, floor 1.00% | no | cached with a 7-day staleness limit; the basis used is logged |
| `data/valuation_history.parquet` | nightly append of the numeric fields | yes | started 2026-08-22 — first 12-month read is 2027-08 |

Rows join to `universe.csv`'s GICS-11 buckets at each market's own USD cap floor (Singapore
USD 150M, others USD 300M), so no name appears on Rotation with empty Capital columns.

**Exclusions, in order:** sector mask → negative FCF nulled (51%) → EBITDA < 5% of revenue or
negative EV nulls the multiples → bisection finishing on a `[−50%, +150%]` bound nulled, never
reported at the bound → WACC spread < 3pp flagged → `FDep < 30%` flagged. **Valid population:**
profitable, cash-generative, non-financial listed companies above the cap floor — 48.1% of US rows
carry Req g, 42.4% Exit ×, and only 13% carry both present *and* unflagged.

## 4. Target and horizon
No label and no forecast. The "target" is an identity: find the input that makes the model reproduce
the observed price. Horizon = a 7-year explicit period plus a perpetuity, chosen from four measured
variants; the best-scoring alternative was rejected because it relabelled an assumption as a forecast.

## 5. Methodology
1. **Discount rate** `WACC = CoE·E/V + CoD·(1−t)·D/V`, clipped `[5%, 20%]`; `CoE = rf + β5·ERP`,
   per-market ERP (5.00% US → 7.20% India) and statutory tax (21% US · 25.17% India · 30.62% Japan ·
   16.5% HK). A second WACC on β1 is computed and never used to value anything — it is a badge.
2. **Explicit path** current FCF grown at the company's own TTM revenue growth, clamped
   `(−5%, +25%)`, fading linearly to the terminal bar over `PROJ_YEARS = 7`, with a symmetric margin
   fade toward the NOPAT margin so capex intensity is not frozen forever.
3. **Discounting** mid-year; the terminal is discounted at `(1+w)^(N−0.5)`, re-derived from first
   principles and exactly right for mid-year flows.
4. **Terminal funds its own growth** `FCF_t = NOPAT·(1 − g_t / ROIC_t)`, `ROIC_t` fading halfway from
   the company's own ROIC toward WACC (`TERMINAL_ROIC_FADE=0.5`, `ROIC_CAP=0.60`,
   `MAX_REINVEST=0.95`). Before v2 this was `FCF_t = NOPAT`, i.e. infinite ROIC.
5. **Two inversions on one machine.** *Solve A* holds the explicit path and reads the residual
   terminal as an exit multiple and a perpetuity rate (`implied_perp_g`). *Solve B* holds the
   terminal bar and bisects the starting growth `g0` reproducing EV (`implied_g0`, 48 iterations),
   reported as the 7-year CAGR `Req g`.
6. **Delivered baseline** `Hurdle = Req g −` trailing 5y revenue CAGR, `5y → 3y → TTM` ladder with a
   basis marker, plus a revenue-volatility flag capped at the ten most recent observations.
7. **Capital return** `ROIC = EBIT·(1−t) / (debt + equity − cash)`, floored capital base, capped
   result; `ROIC − WACC` is the spread.
8. **Verdict** deliberately conservative: `burns_capital` outranks `priced_low` (26% of `priced_low`
   rows earned below their cost of capital) and `credit_warn` fills only rows with no other read.

## 6. How it was built
`scan()` → `sec_block()`/`cost_of_debt_q()` → `derive()` → `reverse_dcf()` (`_fade_path` ·
`forward_ev` · `implied_g0` · `terminal_value` · `implied_perp_g`) → `_path_cagr`/`_rev_history` →
`mask_by_sector()` → `pct_ranks()` → `verdict()`. Constants: `ERP=0.05`, `RF_FALLBACK=0.0471`,
`PROJ_YEARS=7`, `TERMINAL_G_BAR=0.04`, `TERMINAL_ROIC_FADE=0.5`, `ROIC_CAP=0.60`,
`MAX_REINVEST=0.95`, `FDEP_FLOOR=0.30`, `FADE_FLOOR/FADE_CAP=(−0.05, 0.25)`,
`MIN_WACC_SPREAD=0.01`, `MIN_EBITDA_MARGIN=0.05`, `MAX_EBITDA_MULT=100`,
`MASK_SECTORS={Financials, Real Estate}`.

## 7. Assumptions and limitations
Full lists are in `MODEL_CARD.json` (`development.assumptions`, `development.limitations`). The
three that matter most: **the terminal ROIC fade (0.5) is a convention, not a measurement** — after
WACC it is the largest lever on Req g; **trailing growth is optimistic by 1-2pp** against the next
five years in every window tested, and 405 rows with no TTM revenue growth are silently handed 5%;
**nothing here has been tested against forward returns** — the history file needed to do it began
accruing 2026-08-22.

## 8. Testing and performance
Nightly round-trip assertion (feed `req_g0` back through the forward path, must return EV within
0.5%): **4.2e-15 median error over 3,158 rows**. Mid-year terminal exponent re-derived
independently. Beta perturbation β ~ N(0, 0.20): Spearman **Req g 0.979** (decile churn 36.5%,
top-decile survival 90%), **Exit × 0.998**, FDep 1.000, Perp g 0.985, Hurdle 0.980 — and the Hurdle
**sign** flips on 5.2% of rows. Level sensitivity: **+7.73pp of Req g per +1pp of WACC** (p90
+11.89pp). Horizon bake-off over four variants. Out-of-sample base-window selection: 5y beats TTM on
Spearman **0.222 vs 0.178** and MAE **0.102 vs 0.142** over 9,100 matched observations / 1,979
names. Revenue-persistence base rates from SEC frames (2,607 filers): 9.6% sustained >25% growth
over four years, 93.8% of the 25-50% bucket decelerated. `qa_checks.py` C8 asserts
`wacc ∈ [0.05, 0.20]`, `implied_x > 0` and `req_cagr` inside its own fade band on every nightly file.
Live coverage 2026-09-02 (US): Req g 48.1% · Exit × 42.4% · ROIC 65.0% · WACC 98.2%; chips
`terminal_bet` 825 · `priced_low` 499 · `demanding` 209 · `credit_warn` 120 · `burns_capital` 80.
**Forward-return performance: not measured.**

## 9. Classification reasoning — why this is a model, not a tool
The owner's prior is that a DCF is a tool that calculates. **On the arithmetic alone that is
correct**, and the platform's own rule says so: *classify the estimation step, not the arithmetic
wrapper*. A DCF where the analyst types the growth rate, the discount rate and the terminal multiple
is a **calculator** — it converts the analyst's inputs into dollars and adds no estimate of its own.
Were this a per-name panel valuing a shortlist off assumptions the owner supplied, it would be a
tool and this would be a `T-` card. That is not what runs nightly. The four tests, in order:

* **T0 complex — yes.** SR 26-2 excludes simple arithmetic, spreadsheets and fixed deterministic
  rules. This is a 48-iteration bisection inverting a 7-year fade path with a self-funding terminal
  and a margin fade, over 10,631 names in 20 markets, on per-market assumption tables.
* **T1 estimates an unknown — yes, and this is the decisive test.** The outputs are *implied*
  quantities: what the market must be assuming. They are unobservable and exist only conditional on
  assumptions the engine itself supplies. Given a fade path, a terminal ROIC and an ERP the
  arithmetic is deterministic — but **nobody supplies them**. The engine generates the fade path
  from the company's own trailing revenue growth, generates the terminal ROIC by a fade rule of its
  own, sets the ERP from a table it owns and the terminal bar from the sovereign curve. Each is an
  estimate of an uncertain quantity, and the output is only as good as they are.
* **T2 theory with assumptions that could be wrong — yes, demonstrably.** CAPM, a Gordon terminal, a
  linear fade, a margin fade, a reinvestment identity. And they *were* wrong: until 2026-08-23 the
  terminal assumed zero reinvestment, overstating terminal cash flow by 50% at a 12% ROIC and 339%
  at 5% — biased hardest against exactly the capital-hungry names the face was calling cheap. A tool
  cannot be wrong that way; only a model can.
* **fitted_to_data — yes, narrowly.** The 5y Hurdle base was selected out-of-sample on ranking power
  (0.222 vs 0.178), the 7y horizon from four measured variants, and the terminal spread rule
  (`rf − 0.70pp`) calibrated against the independently derived US 4.00% bar. Data-selected
  parameters count as fitted parameters under the platform test.
* **T3 changes a decision — yes.** Five verdict chips drive buy-list membership in the 70% sleeve.

**Verdict: `model · structural`** — not `ml` (nothing is trained), not `rule` (the output is a solved
quantity, not a threshold). The honest summary of the disagreement: the owner is classifying *the
DCF*; the platform is classifying *the assumption generator wrapped around it*. If the owner still
reads it as a tool, `classification.override` exists for exactly this —
`{"class": "tool", "by": "owner", "date": "…", "why": "…"}` flips the class and the inventory row
without touching code. Note the consequence: as a tool it would be a `calculator` with
`review_as_model = true` (material and input-sensitive), so the governance burden barely moves —
what changes is the label.

## 10. Frequency and operations
Scored **daily**: `run_all.sh` 22:30 SGT (all markets), refreshed by `run_close_refresh.sh` on the
06:15-09:15 SGT settled-close ladder and `run_india_morning.sh` at 12:00 SGT. Data refresh daily.
**Retrain n/a** — no fitted coefficients; the two data-selected parameters are revisited only on a
re-audit (semi-annual). Revalidation 12m at tier 2 (6m at tier 1 until D-001, 2026-10-26). Nightly controls: the round-trip assertion and
`qa_checks.py` C3 / C7 / C8 — **`qa_checks.py` is not yet wired into `run_all.sh`**.

## 11. Change log
| Version | Date | Change |
|---|---|---|
| v1 | 2026-08-22 | ◆ Capital built as the third face of Sector Rotation: reverse DCF, shared `_fade_path`, round-trip assertion, FDep, sector masking |
| v2 | 2026-08-23 | Terminal funds its own growth (median Req g 1.6% → 16.4%, 281/918 negative hurdles flipped); `ROIC−WACC` + `burns_capital`; `g Gap` dropped; exit-multiple half-year roll; per-market ERP/tax/terminal-bar table |
| v3 | 2026-08-25 | Hurdle re-based on a trailing 5y revenue CAGR (5y→3y→TTM ladder + basis marker); Req g shown as the 7y CAGR; revenue-volatility flag with a 10-observation recency cap; β5 retained, β1 surfaced as a disagreement badge |
| — | 2026-09-01/02 | SEC-family `NameError` fixed; `qa_checks.py` (13 checks incl. C8 DCF identities) seeded |
| — | 2026-10-26 | Governance only, nothing it computes changed (no version bump): policy 1.5 structural discount (D-001) — materiality High → Medium (`base_rating` High kept), tier 1 → 2, revalidation 6m → 12m; `fitted_parameters: none` + `frozen_choices` declared |
