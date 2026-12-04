# Does the reverse-DCF predict forward returns? — Route A result

**Date:** 2026-09-04 · **Status:** Route A (historical proxy) complete and scored · **Author:** W3 lane L
**Design:** CAPITAL_IMPROVEMENTS_SPEC.md §1.1 (Route A) · **Module:** `pipeline/study_dcf_forward.py` (study only, not wired into any run script) · **Data:** `archive/valmodel-study/panel_dcf_forward.pkl` (21,397 name-years) · **Scores:** `archive/valmodel-study/dcf_forward_scores.csv` (624 rows) · **Corroborating check:** `archive/valmodel-study/dcf_forward_rowlevel_ci.csv`

---

## Verdict up front

**Not proven. Zero cells in the entire pre-registered 624-row grid clear Benjamini-Hochberg significance at q=0.10 — in the full 8-year sample or in the decisive fy2021-2024 test half.** That includes all six reverse-DCF columns (`Exit x`, `Hurdle`, `Req g`, `Perp g`, `Re-rate`, `ROIC-WACC`) **and** the naive trailing-P/E baseline the task asked this study to beat. The best-looking single cell in the whole grid (Communication Services, `Perp g`, test half, 12m: t=+6.53, nominal p=0.007 on only 4 years) is exactly the kind of result multiplicity correction exists to catch — it corrects to q=0.86, indistinguishable from noise, once weighed against the 207 other tests it was drawn alongside. The random-number placebo column landed 6 of the 20 nominally-"significant" (pre-correction) cells in the full sample, and BH zeroed out every one of them along with everything else. That is the testing procedure working as designed, not a failure to find signal by bad luck.

**This is an underpowered null, not a proof of zero effect, and the write-up says exactly how much to trust it.** The design has only 8 independent annual observations (4 in the decisive test half) by construction — CAPITAL_IMPROVEMENTS_SPEC.md's own words, "one IC per non-overlapping window ⇒ clustering by construction" — and most point estimates for the six DCF columns are correctly signed with hit rates of 62-100%, just too small and too imprecisely measured by 4-8 data points to clear a two-sided bar once corrected for testing 8 metrics × 13 groups × 2 horizons at once. **Per the pre-registered decision rule (CAPITAL_IMPROVEMENTS_SPEC.md §1.2), every one of the six columns demotes to descriptive-only pending Route B.** None of this authorizes editing `web/app.js` — that call belongs to the spec owner; this document is the evidence for it.

**How much to trust it, given the look-ahead exposure:** the ranking test itself (which company beats which within the same year) is not exposed to forward leakage — no row ever uses data from a later fiscal year than its own. What it IS exposed to is (a) a single current beta applied across all 8 years, and (b) fundamentals as TradingView's 2026 vintage currently records them rather than as originally filed. Both of those push toward a **more flattering** read of the engine's skill than a true point-in-time system would get (see §3). Since the result is null anyway, that contamination cannot be hiding a real effect — it can only mean the true result is *at least as null* as what is reported here, not less.

---

## 1. What was tested, in one paragraph

`pipeline/study_dcf_forward.py` re-runs the **live, imported** `reverse_dcf()` (from `pipeline/fetch_valuation.py`, unmodified) at eight historical fiscal year-ends (fy2017-2024), using only inputs a point-in-time snapshot could plausibly have shown: TradingView's 20-year fiscal history arrays sliced at each fy, SEC year-end book equity, the actual daily 10-year Treasury yield on each evaluation date (not a constant), and daily close prices. It scores the resulting `Exit x` / `Hurdle` / `Req g` / `Perp g` / `Re-rate` / `ROIC-WACC` columns against what the stock actually did next — 6-month and 12-month total return, in excess of both SPY and the matching GICS SPDR sector ETF — via within-sector-year Spearman rank correlation, exactly as `archive/valmodel-study/score.py` already does for the platform's other candidate valuation metrics. Every metric, grouping, horizon, split and decision rule was written into the module's docstring **before this script was first run**; nothing was added after seeing a result.

| | |
|---|---|
| Universe | 3,495 US names (TradingView scan, 2026-08-23 vintage), all 11 GICS sectors |
| Fiscal window | fy2017-2024 (8 years) — fy2025 excluded, its 12m forward window has not happened yet |
| Name-years reconstructed | 21,397 (2,276 in fy2017 rising to 3,030 in fy2024) |
| Evaluated / scored on | 30 June of fy+1 (six-month filing lag) / 6m → 31-Dec fy+1, 12m → 30-Jun fy+2 |
| Forward-return coverage | 99.4% (6m and 12m alike) |
| Chronological split | TRAIN fy2017-2020 (reported, decides nothing — no free parameter is fit here) / **TEST fy2021-2024 (decisive)** |
| Metrics (8, pre-declared, sign-oriented "higher = more attractive") | `value_hurdle`, `value_reqg`, `value_exitx`, `value_rerate`, `value_perpg` (all `−` the engine's raw column, "cheap" hypothesis); `value_roicspread` (`+`, quality hypothesis); `value_pe` (baseline, trailing E/P); `value_random` (placebo, seed 20260904) |
| Grouping (13) | 11 GICS sectors (benchmark-invariant — see §4) + POOLED-NAIVE (vs SPY) + POOLED-SECTOR-NEUTRAL (per-sector ICs combined by Fisher z) |
| Grid | 8 × 13 × 2 horizons = **208 tests**, run for each of {full, train, test} = 624 rows total |
| Multiplicity control | Benjamini-Hochberg, q=0.10, via the shared `pipeline/inference.py` (built by a concurrent lane; adopted mid-build once it existed — see §5) |
| Decision rule | test-half IC t ≥ 2, BH-significant, correct sign → column's current UI treatment stands. Anything else → demote to descriptive-only (CAPITAL_IMPROVEMENTS_SPEC.md §1.2) |

---

## 2. Headline table — POOLED-SECTOR-NEUTRAL (all 11 sectors combined, controlling for sector composition)

Full sample is descriptive; **test half is the only one that decides anything.** `t` is the Student-t statistic of the (up to 8, or up to 4) yearly ICs — one IC per non-overlapping annual window is date-clustering by construction, per the spec's own language. `q` is the BH-adjusted p-value across the full 208-test family for that half.

| Metric | Half | Horizon | n yrs | IC | t | q (BH) | hit rate | Q5−Q1 (pp/yr, 95% CI) |
|---|---|---|---|---|---|---|---|---|
| Hurdle | test | 12m | 4 | **−0.012** | −0.88 | 0.86 | 50% | −2.0 [−12.2, +8.1] |
| Req g (CAGR) | test | 12m | 4 | +0.021 | +1.52 | 0.86 | 50% | −0.3 [−6.4, +5.9] |
| Exit x | test | 12m | 4 | +0.051 | +1.40 | 0.86 | 75% | +4.4 [−3.9, +12.7] |
| Re-rate | test | 12m | 4 | +0.037 | +1.08 | 0.86 | 75% | −0.9 [−28.4, +26.7] |
| Perp g | test | 12m | 4 | +0.031 | +1.30 | 0.86 | 100% | +2.9 [−7.8, +13.6] |
| ROIC−WACC | test | 12m | 4 | **−0.011** | −0.23 | 0.97 | 50% | −24.0 [−57.2, +9.1] |
| P/E baseline (E/P) | test | 12m | 4 | +0.025 | +1.14 | 0.86 | 75% | −26.0 [−68.4, +16.3] |
| Random control | test | 12m | 4 | +0.009 | +1.23 | 0.86 | 75% | +3.0 [−2.3, +8.2] |

6-month test-half numbers tell the same story (best case Perp g t=+1.82, q=0.86; nothing clears 2.0). Full-sample (descriptive, 8 years) is directionally similar and slightly more favorable in places — Req g 6m reaches t=+2.08 (nominal p=0.076) — but even its BEST q-value anywhere in the 208-cell full-sample family is **0.34**, more than 3x the q=0.10 bar. The complete 624-row table, including all 11 individual sectors, is in `archive/valmodel-study/dcf_forward_scores.csv`.

**Two columns print the wrong sign on the decisive slice** (Hurdle and ROIC-WACC, both weakly negative where the pre-registered hypothesis is positive). Per the pre-commitment against silent sign-flipping (spec §1.2), these are flagged, not flipped — and since neither is BH-significant, "investigate" here means "noise," not "the metric works backwards." Full-sample Hurdle is correctly signed (t≈+1 to +1.4 depending on horizon), so the test-half sign flip is consistent with sampling noise on n=4, not a stable reversal.

---

## 3. The BH correction, demonstrated rather than asserted

The full-sample family (204 of 208 cells reported a p-value) produced **20 cells with a nominal p<0.05** — a number that, read naively, would look like a promising batch of "discoveries." **Six of those twenty are the random-number placebo column** (Utilities 6m t=3.65 p=0.008; POOLED_NAIVE 12m t=3.50 p=0.010; Communication Services 12m t=3.32 p=0.013; Materials 6m t=3.29 p=0.013; POOLED_SECTOR_NEUTRAL 12m t=2.89 p=0.023; Materials 12m t=2.55 p=0.038) — proof that a chunk of the raw "significant" list is exactly the noise floor the multiplicity correction exists to remove, not signal. BH correctly reduces the entire twenty-cell list to q≥0.34; nothing survives. On the test half only 4 of 198 scoreable cells even reach nominal p<0.05, and the tightest of those (Communication Services `Perp g`, discussed in the verdict) corrects to q=0.86.

This is the single clearest piece of evidence in this study: **the testing procedure is calibrated.** A placebo with zero information content produces exactly the kind of one-off nominal hits a 208-test sweep should produce by chance, and the correction removes them alongside the real candidates on equal footing — which is also why none of the six DCF columns can claim an exemption. They were tested on the same terms as the metric that was built to fail.

---

## 4. Corroborating check — `pipeline/inference.py`, and a regime observation

`pipeline/inference.py` (built by a concurrent lane partway through this build) supplies `benjamini_hochberg` (adopted directly, §3 above) and clustered `mean_ci`/`diff_ci` estimators for scoreboard-style data — many rows sharing a large number of dates. This study has the opposite shape: thousands of rows sharing only 4-8 dates total, which is exactly the regime `inference.py`'s own docstring warns its sandwich/bootstrap machinery is not built for ("if G is small, under ~20 dates, NEITHER estimator is trustworthy"). So the primary significance test above stays the year-level Student-t (the spec's own prescribed method, and the more conservative choice at this sample size). As a **corroborating, not primary**, check, `inference.mean_ci` was run on pooled row-level excess returns for the top/bottom quintile of each metric at the single decisive slice (test half, 12m, POOLED-SECTOR-NEUTRAL), clustering on fiscal year — the only axis this design has:

| Metric | Q5 (top quintile) mean exc. return | Q1 (bottom) mean exc. return | Spread |
|---|---|---|---|
| Hurdle | +1.5% [−3.0%, +6.0%] | +3.6% [−5.0%, +12.1%] | −2.1pp |
| ROIC−WACC | +0.0% [−2.8%, +2.9%] | **+24.5% [+2.9%, +46.2%]** | **−24.5pp** |
| P/E baseline | +5.1% [−2.7%, +12.8%] | **+31.8% [−0.9%, +64.4%]** | −26.7pp |
| Random control | +9.9% [−3.8%, +23.7%] | +7.0% [−6.9%, +20.9%] | +2.9pp |

Full table: `archive/valmodel-study/dcf_forward_rowlevel_ci.csv`.

The bottom-quintile (i.e., *worst*-ROIC-spread, *most-expensive*-by-P/E) group's confidence interval clears zero on the **positive** side for both ROIC-WACC and the P/E baseline — the opposite of what either metric's hypothesis predicts. Read together with §1's null year-level ICs for the same two columns, the most defensible interpretation is a **regime effect specific to fy2021-2024**, not a discovered edge: the naive value baseline failing exactly the same way the DCF columns fail is the tell that this is about the test window (a period this platform's own Home/Macro work elsewhere characterizes as dominated by a narrow set of high-multiple, high-perceived-growth names), not a property unique to the reverse-DCF's construction. This is reported as context for interpreting the null, **not** as a discovered subgroup where the metric "actually works" — no regime-conditional subgroup was pre-registered, and none is being proposed now. It is also a caution against over-reading the row-level check itself: it is sensitive to a handful of large-return name-years in a way the rank-based IC is not, which is exactly why it is reported as corroborating rather than primary.

---

## 5. Point-in-time honesty — condensed (full detail in the module docstring)

**Clean — no forward leakage, no plausible restatement:** evaluation price, market cap and forward returns (all from `data/ohlcv.parquet`); the risk-free rate and terminal-growth bar (actual daily `TVC:US10Y` close on each evaluation date, from `data/macro_history.parquet` — **not** a constant, ranging 0.66% (Jun-2020) to 4.40% (Jun-2024) across the eight origins, which is why the model's own WACC floor binds on 47% of the tape in fy2020 and 0.1% in fy2024 — a real, economically sensible artifact of the low-rate era, not a bug); statutory tax rate (35% pre-2018, 21% after, point-in-time correct for the NOPAT-margin fade target).

**Contaminated, exposure stated and bounded:**
- **Beta is today's, held constant back through all 8 years** — no historical beta series exists in this dataset. This is the largest single look-ahead item. Mitigant (not a fix): HURDLE_BASE_ANALYSIS.md separately measured this platform's own rank stability under beta noise at Spearman 0.979-0.998, and every test here is ordinal.
- **Fundamentals are read from a 2026-vintage history array.** No row ever uses a *later* fiscal year's data than its own (no forward leakage), but a "2017" figure is TradingView's *current* record of 2017, which can differ from what was actually filed in 2018 (M&A recasts, discontinued-ops reclassification, ASC 606 phase-in). This project has no point-in-time fundamentals database — that is precisely why `valuation_history.parquet` only goes back 14 days — so this cannot be fixed here, only disclosed.
- **EV = mcap + debt, cash not netted** (no historical cash series exists) — overstates EV, and therefore overstates required growth/multiples, specifically for cash-rich mega-caps.
- **ROIC proxy** = NOPAT-proxy / (debt + SEC book equity), also not net of cash — same direction of bias, same population.
- **EBIT proxy** = NI(fy) / (1 − statutory tax), per the spec's instruction. Algebraic note found while building this: `_fade_path` re-multiplies by the same (1 − tax) to compute NOPAT, so the two operations cancel exactly and the terminal margin target this proxy actually produces is **net margin**, not true NOPAT margin (which would add back after-tax interest) — a conservative bias, understating terminal margins for indebted names. Sensitivity-checked against the spec's alternate proxy (EBITDA − |capex|): Spearman rank agreement **0.740** (n=18,627), a moderate-to-strong but not perfect concordance between the two proxies.
- **Cost of debt** has no historical series at all here; every row falls back to the imported engine's own built-in (risk-free + 2%) rather than a company-specific spread.
- **Survivorship**: today's 3,495-name universe only. A name that was acquired, delisted or went bankrupt between fy2017 and today is absent from every year of the study, not just its last one.

**Net reading:** nothing here can manufacture a false positive by leaking the future into the past. What the exposures above CAN do is make the engine look more skillful than a true point-in-time system would — a single current beta and current-vintage fundamentals let the model "see" a company's eventual, settled shape earlier than a real 2018 investor could have. Since the actual result is a clean null, that contamination is not hiding behind the finding; if anything it makes the null slightly conservative in the engine's favor.

---

## 6. Coverage and what did / did not run

- `dcf_ok` (the reverse-DCF actually solved) covered 1,760-2,307 of 2,276-3,030 name-years per fiscal year (77-78% consistently); `Hurdle` 1,700-2,205; `ROIC-WACC` 1,909-2,579 (~84-86%, stable across years); `Exit x` roughly half the tape in most years (thin EBITDA margins and the ±100% growth-guard bind, same as the live engine).
- Utilities (665 name-years across 8 years, the thinnest sector) drops below the 25-name-per-year floor for several metric/year cells, especially on the test half — those cells report `n_years<3` and are excluded from BH rather than forced. This was anticipated in the pre-registration and is not a result being hidden; it is visible directly in the CSV.
- 198 of 208 test-half cells and 204 of 208 full-sample cells cleared the reporting floor and produced a real number — the grid is not starved for data, it is starved for independent *years* (structural, not fixable within Route A's design).
- Share-count fallback to today's count (rather than the point-in-time EPS-implied count) fired on only 0.8-1.6% of rows per year — low, as expected.

---

## 7. What this means for the Capital face, and what happens next

Per the pre-committed decision rule, **all six columns (`Exit x`, `Hurdle`, `Req g`, `Perp g`, `Re-rate`, `ROIC-WACC`) fail to clear the bar for their current UI treatment** on Route A's evidence. This document is the input to that decision, not the decision itself — CAPITAL_IMPROVEMENTS_SPEC.md §1.2 lays out the specific relabeling/demotion per column, and applying it to `web/app.js` is explicitly out of this lane's scope (hard constraint) and belongs with the spec owner.

**This is Route A only.** CAPITAL_IMPROVEMENTS_SPEC.md §1.1 pre-registers Route B — a genuine prospective test on `data/valuation_history.parquet`, which held 14 daily snapshots as of this study (started 2026-08-22), nowhere near its first 3-month readout (~2026-11-22). Route B is not exposed to either of Route A's two real contamination sources (a single current beta, current-vintage fundamentals) because it will score the actual daily-snapshot value against what the price actually does next, with nothing to restate. **Route A's null does not resolve the question — it removes the "nobody has ever checked" excuse and hands the spec owner a demote-pending-Route-B call, backed by a specific, quantified account of how much to trust it.**

The §1.1 pre-registration is explicit that Route A "never gets to overrule Route B" — this write-up does not ask it to.

---

## Files produced

- `pipeline/study_dcf_forward.py` — the study module (not a pipeline stage; run by hand: `python3 pipeline/study_dcf_forward.py`)
- `archive/valmodel-study/panel_dcf_forward.pkl` — the reconstructed 21,397-row point-in-time panel
- `archive/valmodel-study/dcf_forward_scores.csv` — all 624 (metric × group × horizon × half) score rows
- `archive/valmodel-study/dcf_forward_rowlevel_ci.csv` — the `inference.py` row-level corroborating check
- `DCF_FORWARD_VALIDATION.md` — this document
- `state/LANE_W3_L.md` — lane summary for `WAVE_BUILD_STATE.md`
