# M-003 · Valuation Lens Suite — Development Document

**Code:** `pipeline/engine_valuation_models.py` → `web/data/valuation_models.json`
**Face:** Companies tab ◇ Models (+ the ▦ Metrics ride-along)
**Version:** v2 (2026-09-02) · **Status:** production, context-only
**Class:** model · structural (fitted routing and evidence gate)

---

## 1. Purpose and intended use

Give every name a second and third read on valuation beside ◆ Capital's reverse DCF, expressed in
the same grammar the owner already reads there: **implied versus delivered, and the difference is a
Hurdle**. A dividend payer is judged on dividends, a bank on book, a cyclical on mid-cycle earnings,
a loss-maker on its asset floor — instead of one DCF that half the tape breaks.

Used as **research context inside the 70% value sleeve** (3-6 months and longer). The per-row Read is
descriptive. Nothing here enters a screen, a rank or a size.

## 2. Business need and materiality

◆ Capital runs one model across the whole tape and it is undefined without positive free cash flow
and structurally invalid where borrowing is the business, so it thins out sector by sector:
**Financials 0% covered, Real Estate 0%, Utilities 24.7%, Health Care 33.4%**. The Utilities sector
median on the Capital face was being built from 22 of 89 names. The owner asked for the best model
per business type behind a dropdown, localhost first.

Materiality is **Medium**: the face informs the largest sleeve but nothing is auto-sized, auto-screened
or auto-exited, and it feeds no other model.

## 3. Data and inputs

| Source | What it gives | Point-in-time? |
|---|---|---|
| TradingView scanner, one POST per market (flat subscription) | price, EV, market cap, TTM and fiscal-history revenue / EPS / EBITDA / DPS, book and tangible book, gross profit, CFO, FCF, beta, sector | No — snapshot; cached under `RAW_MAX_AGE_H = 12` h, `HIST_KEEP = 8` fiscal entries |
| `web/data/valuation.json` (M-002) | `wacc`, `roic`, `implied_x`, `req_cagr`, `hurdle` as reference fields; and the DCF functions themselves | No |
| `web/data/fundamentals.json` (T-001) | composites, margins, growth, percentiles, the route inputs | No — TTM-preferred with FY fallback, `bs_basis` / `cf_basis` markers |
| `valuation-models/split_results_v2.json` | `lens_tier[route][lens]` — the evidence tier that gates all heat | Yes, but US-only |

No Yahoo, no per-use-billed feed. The engine **imports** `forward_ev`, `_fade_path`,
`terminal_value` and `terminal_g` out of `fetch_valuation` rather than re-implementing them, so a
forward DCF run here can never drift from the reverse solve shown on ◆ Capital. The panel is today's
listings with history attached, so it is survivorship-biased in the same direction everywhere.

`dps_g5` is a real DPS CAGR on 5,797 rows after the scanner column
`dps_common_stock_prim_issue_fy_h` was probed and accepted; 510 rows fall back to an EPS CAGR under a
`dps_g_basis` marker.

## 4. Target and horizon

There is **no target variable and no forward horizon in production**. Each lens produces a Hurdle in
percentage points and its within-route percentile. The only forward window in the system is inside
the validation panel: a 1-year forward return from a 30-June scoring date, used to decide whether a
lens may render heat.

## 5. Methodology — the eight lenses

| Lens | Implied number | Delivered number | Hurdle |
|---|---|---|---|
| **D** Dividend | `ddm_g_impl = (coe·P − D0)/(P + D0)` — exact Gordon inversion | 5y DPS CAGR | `div_hurdle` (+ `div_fund_gap` vs `g_sust = ROE×(1−payout)`) |
| **B** Book | `roe_impl = g + P/B×(coe−g)`; banks/insurers/lenders use P/TBV → `rote_impl` | ROE / ROTCE | `roe_hurdle` (pp) |
| **C** Cycle | `pe_norm = P / eps_n7` (median of ≤7 fiscal EPS) | route × market peer median P/E | `norm_prem`; EV twin `n5_prem` on `ebitda_n5`; state column `cycle_pos = EPS_ttm/eps_n7` |
| **P** Peers | own route multiple (bank P/TBV, insurer P/CFO, utility EV/EBITDA, staples/health/industrial EV/GP, …) | peer median of the same | `mult_prem`; plus `gvm = growth %ile − multiple %ile` and `peg_hurdle` |
| **E** Earnings power | `epv_ev = (EBIT(1−tax)/wacc)/EV` | — | `growth_share = 1 − epv_ev`, clipped 0-100 |
| **G** Graham | `graham_g_impl = ((P·Y/(4.4·EPS)) − 8.5)/2`, `Y = max(rf+1pp, 4.4%)` | 5y EPS CAGR | `graham_hurdle` |
| **K** CAP | `cap_years = MVA/EVA` where `EVA = (roic − wacc)×IC`, `MVA = EV − IC` | — | implied advantage period in years, capped at 60 → "perpetual" |
| **F** Floor | `max(NCAV/sh, net cash/sh) ÷ P` | — | `floor_pct`; `below_floor` at ≥ 100 |

**Routing.** 18 business routes, each with a `(primary, secondary)` lens — `bank B,C · insurer P,B ·
assetmgr P,E · lender G,B · reit B,D · bdc B,— · developer P,K · utility D,C · staples D,P · energy
C,D · health P,E · industrial K,P · consdisc G,K · comm D,K · it K,E · materials C,K · biotech_loss
F,— · spac F,—`. Two overlays: high revenue volatility forces **C** first unless the name is
high-growth; high growth forces **E** first with **P** second. `ONE_SIDED = {E, K}`.

**Read (`vdict`).** Always computed, from the primary lens hurdle `H` and its within-route percentile:
Demanding if `H>0` and `h_pct≥70`; Priced low if `H<0` and `h_pct≤30`; Peak earnings / Trough on
`cycle_pos`; Turnaround bet on `cap_state`; Below IC; Floor; else In line. Live counts:
Demanding 3,067 · In line 3,018 · Priced low 2,722 · Turnaround bet 1,000 · Below IC 331 ·
Peak earnings 303 · Trough 159 · Floor 19.

**Heat.** Only `Hurdle` and `H %ile` shade, and only where `lenses[].evidence[route] == 'edge'`.
Today that is lens C on banks and utilities and nowhere else.

## 6. The 19 fair-value models

The `MODELS` block still computes nineteen fair values — `dcf_fv, epv, ddm, rim, graham, pe_n7,
cca_ebitda, cca_ebitda_n5, cca_sales, cca_gp, cca_pe, cca_pb, cca_cfo, cca_fcf, peg, ptbv, pnav,
ncav, eva` — grouped as discounted cash flow, dividend/residual income, rule of thumb, normalised
multiples, peer comparables, warranted multiple, and asset floor. After the owner amendment of
2026-09-02 they are **context only, never a verdict**: only the row's own lens model is rendered
(`LENS_FV`: D→ddm, B→ptbv or rim on `book_basis`, C→pe_n7 or cca_ebitda_n5 on `cycle_basis`, E→epv,
G→graham, K→eva, F→ncav, P→the route multiple's model), greyed, at the end of the lens band. Peer
medians need `MIN_PEER_N = 8`. Unbuildable models moved to the Guide, read from the payload's own
`not_buildable[]`.

## 7. How it was built

`pipeline/engine_valuation_models.py`, 1,738 lines → `valuation_models.json`, 13.7 MB, 10,619 rows,
178 s cold / 8 s cached, `version: 2`. Constants: `MIN_PEER_N = 8`, `HIST_KEEP = 8`,
`RAW_MAX_AGE_H = 12`, `UP_CLIP = (−95.0, 500.0)`. Blocks: `ROUTES`, `LENSES` / `LENS_H` / `LENS_FV`,
`ROUTE_LENS`, `ROUTE_MULT`, `ONE_SIDED`, `MODELS`. Coverage per lens (all / US):
P 93.0/90.7 · B 84.5/88.5 · C 83.2/71.7 · G 71.1/56.8 · E 68.0/54.1 · D 59.4/42.8 · F 45.5/35.7 ·
K 32.2/30.2 %. Auto-lens assignment: P 2,546 · C 2,453 · E 1,548 · K 1,132 · B 888 · G 775 · D 695 ·
F 473 · none 109.

Three shipped deviations from `LENS_SPEC.md`, forced by the payload and recorded in
`valuation-models/STATE.md`: P's hurdle is `mult_prem` (so Peer prem carries the heat and PEG hurdle
is a plain second hurdle beside it); MVA/IC is not shipped so the K band shows a `State` chip;
NCAV/sh and Net cash/sh are not shipped so the F band is Floor % · Below floor · FV.

## 8. Assumptions

* Peer medians are meaningful once a route × market cell holds 8 names.
* A **business route** is a better unit than a GICS sector — "Financials" is 40% banks, 20% BDCs and
  SPACs, 16% insurance, 13% asset managers and 9% leasing.
* Inverting a valuation identity says something about embedded expectations even where no forward
  test exists. (Section 10 records that the split test did **not** support the stronger version of
  this claim.)
* On the validation panel only, five proxies are stated in `split_results_v2.json`: COE = 10Y UST at
  the scoring date + 5% × beta with beta held constant per name; WACC ≈ COE (no cost-of-debt history,
  so levered names' `cap_years` is understated); EBIT ≈ net income grossed up at 21%, so NOPAT
  collapses to net income and levered ROIC is understated; g = 3% flat; EV = mcap + total debt with
  no cash netted, which pushes cash-rich names' `growth_share` and `cap_years` up.

## 9. Limitations

* **No forward-return claim.** Nothing on this face has a measured base rate in production.
* Lens **F is untestable** — no NCAV, current-liability or net-cash history exists in any feed.
* Lens **K** is defined on 22% of company-years (EVA>0 **and** MVA>0) and is not built on the seven
  financial routes by spec.
* **`growth_share` is backwards** as an attractiveness ranking (§10), and 29.4% of company-years sit
  clipped at exactly 100, 99.9% of them loss-makers — one giant tie.
* `cycle_pos` goes negative in a loss year (6.8% of defined company-years) and, oriented
  lower-is-better, those names sort to the top as "deepest trough".
* Four routes — `bdc`, `spac`, `biotech_loss`, `developer` — never reach the 25-name cell minimum, so
  every validation cell on them is untested.
* The evidence tiers are **US-derived** and are applied to all 20 markets.
* Peer-relative metrics (`norm_prem`, `n5_prem`, `mult_prem`) are monotone transforms of the raw
  multiple inside a scoring cell: the premium framing is presentation, not information.

## 10. Testing done

A grid of **106 cells was frozen in `split_validate_v2.py` and written to `split_results_v2.json`
before a single IC was computed**. Panel: 22,282 US company-years, fy2017-2024, 3,183 symbols,
18 routes, 30-June scoring date. Split: train fy2017-20 / test fy2021-24. Cell minimum 25 names.
Every metric is scored as `metric × orient`, so a positive IC always means the lens ranks the way
`LENS_SPEC` claims; a significantly negative t is an `investigate`, never a sign flip. Heat requires
**test-half t ≥ 2 AND Benjamini-Hochberg q = 0.10** across the whole grid (75 tests scored, runtime
1.5 s).

What it returned:

* **0 of 16 scored primary-lens hurdles keep edge** — 5 weak, 11 none, 0 investigate.
* **The hurdles that looked best in the train half are the ones that died**: communications' dividend
  hurdle t 5.85 → 0.28; banks' ROTE hurdle 3.82 → 0.59; utilities' dividend hurdle 1.86 → 0.84;
  energy's normalised P/E premium 1.39 → 0.42. On the full sample four of those five would have
  shipped as evidence.
* **Two edge cells in the entire grid**, both cross-lens `norm_prem`: banks (test IC 0.228, t 10.23,
  +17.3 pp/yr) and utilities (IC 0.235, t 16.27, +19.2 pp/yr). Inside a route-year `norm_prem` is a
  strictly monotone transform of `P / median-7y-EPS` (verified, rank ρ = 1.000), so these are v1's
  normalised-multiple facts wearing a new label. **Inverting a model into a hurdle created no new
  predictive content.**
* Best primary anywhere: insurers' P/CFO premium, test IC 0.226, t 3.33, +24.6 pp/yr — a real number
  that still fails BH against a 75-test grid.
* **`gvm` is the one broadly consistent field**: Q5−Q1 positive in **14 of 14** routes (mean
  +10.4 pp/yr), test IC positive in 13 of 14 — and **no route clears the bar**. The routes are not
  independent draws, so the sign count is descriptive, not a test.
* **`growth_share` is actively backwards in PM units**: rank IC ≈ 0 but Q5−Q1 negative in 14 of 14
  routes, mean −10.7 pp/yr.
* `cycle_pos` ranks nothing (2 weak against 12 none); `cap_years` earns `weak` on no route as a primary.

## 11. Performance

| Metric | Value |
|---|---|
| Primary-lens hurdles with test-half edge | **0 of 16 scored** (5 weak · 11 none) |
| Edge cells across the `lens_tier` map | **2 of 82** (2 edge · 18 weak · 36 none · 26 untested) |
| Best primary (insurer P/CFO premium) | test IC 0.226, t 3.33, +24.6 pp/yr — fails BH |
| Best cell anywhere (utilities `norm_prem`) | test IC 0.235, t 16.27, +19.2 pp/yr |
| `gvm` consistency | Q5−Q1 positive 14/14 routes, mean +10.4 pp/yr, 0 clear BH |
| `growth_share` as a ranking | Q5−Q1 negative 14/14 routes, mean −10.7 pp/yr |

## 12. Classification reasoning — why this is a model

* **T0 complex — yes.** Not arithmetic and not a fixed deterministic rule: eight algebraic inversions,
  an 18-route routing table with two overlays, per-route × per-lens evidence gating, and 19 fair-value
  models, run over 10,619 names in 20 markets.
* **T1 estimates an unknown — yes.** Every headline number is an *implied* quantity — the growth,
  ROE, advantage period or multiple the price must be assuming. None is observable; each exists only
  conditional on assumptions the engine supplies (`coe`, `wacc`, `g`, `tax`, the peer median).
* **T2 theory with assumptions that could be wrong — yes.** Gordon growth, residual income,
  earnings-power value, Graham's 1962 formula, and an EVA/MVA advantage period. The split test
  measured exactly how wrong: 0 of 16 primaries survived.
* **fitted_to_data — yes.** Two objects are fitted rather than assumed: the route→lens assignment
  (chosen by measured information coefficient) and the per-(route, lens) evidence tier that gates all
  heat. Both come from a data panel; under the platform rule that data-selected parameters are fitted
  parameters, `fitted_to_data = true`.
* **T3 changes a decision — yes.** The Read and the heat decide which names get research attention in
  the 70% sleeve.

**Verdict: `model · structural`** — not `ml` (nothing is trained; the fitting is selection, not
estimation) and not `rule` (the outputs are solved quantities, not thresholds). Note the asymmetry
with M-002: this card's `fitted_to_data` is true for a *stronger* reason — a whole grid of cells was
scored and only the survivors are allowed to render.

## 13. Frequency and operations

Scored **daily**: `run_all.sh` 22:30 SGT (all markets), refreshed by `run_close_refresh.sh` on the
06:15-09:15 SGT settled-close ladder and `run_india_morning.sh` at 12:00 SGT. Scanner pull is reused
if it is under 12 hours old; `--refresh` forces it. Data refresh daily.
**Retrain: annual** in the enum sense — no coefficients are estimated, and the two fitted objects are
re-derived only by re-running the pre-registered split when a new fiscal year lands on the panel.
Re-running the grid on the same panel after reading the test half is out of bounds.
Revalidation 12 months. Deploy hold (`.deploy-hold`) stands; the face is localhost-only.

## 14. Change log

| Version | Date | Change |
|---|---|---|
| v1 | 2026-09-02 | ◇ Models built as the comparison surface beside ◆ Capital: 19 fair-value models on every name, per-route tiers from the August full-sample study, consensus / agreement / dispersion / score columns |
| — | 2026-09-02 | v1 split validation run (`split_results.json`, 62 cells): one route survives its own gate; consensus loses 13 routes to 2 against the best single model |
| **v2** | 2026-09-02 | Owner rejected fair values and consensus columns. Every model re-expressed Capital-style as 8 lenses with auto-routing; consensus columns deleted wholesale (not commented out); tiers re-derived from the pre-registered v2 split; fair values survive only as grey context for the row's own lens model; three documented deviations from LENS_SPEC |
