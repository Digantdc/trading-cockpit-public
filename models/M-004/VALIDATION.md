# M-004 — Options strategy tags (US + NSE) · Validation report

**Date** 2026-09-03 · **Validator** Internal model-risk review (desk lane O1) — evidence review, code read and
live-feed replication; the audit itself was not re-run.
**Rating — FIT FOR LIMITED USE, US vol branches only; NOT VALIDATED on NSE**
**Findings** High 1 · Medium 3 · Low 3

## 1. Scope

In scope: the tag rule in `pipeline/engine_options.py`, its application on US rows via
`engine_options_ibkr.py` and on NSE rows via `engine_options_india.py`, the thresholds and their provenance,
and the evidence behind each branch. Out of scope: the upstream chain pipeline (T-005), the IV history store
(T-007), the audit harness itself (T-006) and the dealer-gamma fields (M-010) — each carded separately.

## 2. Evidence reviewed

- `web/data/options_audit.json` (T-006), published run as_of 2026-07-31 — 141,296 symbol-days / 604 names,
  baseline +1.33 vol pts, 21-day moving-block bootstrap clustered by date.
- `OPTIONS_ASSESSMENT.md` and `OPTIONS_METRICS_GUIDE.md`.
- `valuation-models/OPTION_LENSES_VALIDATION.md` + `option_lenses_validation.json` — an independent,
  pre-registered, chronologically split replication on a wider 297,173 symbol-day panel.
- The live feeds `web/data/options.json` (4,021 rows) and `web/data/options_india.json` (208 rows).
- Source read of both engines' threshold constants and of `strategy_tag()`.

Nothing was independently recomputed; threshold values, precedence order, branch conditions and live tag
counts were verified against the code and the current feed.

## 3. Findings

### High

**H-1 — The NSE tags are a fork of the retired pre-audit rule, with no validation.**
`engine_options_india.py` keeps its own constants and has drifted from the audited US values: `TH_SP_RVPCT =
60.0` (retired on US 2026-08-14) and `TH_ILLIQ_SPREAD = 8.0` against 12.0. NSE also has no open interest at
all, so `avoid_illiquid` runs on the spread gate alone. The audit never covered NSE and no India measurement
of any kind exists. Same tag names, different rule, no evidence.
*Change required:* either align the India engine with the audited thresholds or rename the NSE tags so the
fork is visible on the grid (C2).

### Medium

**M-1 — `neutral` conflates "no data" with "no signal" on 85% of US rows.** 3,407 of 4,021 US rows carry no
IV and fall through to `neutral`, indistinguishable from an assessed row. *Change:* emit `no_data` (or null)
where the vol fields are absent (C1).

**M-2 — `pre_earnings_iv` fires on rows that carry no IV.** 82 of 91 live tags sit on rows with no `iv30`:
the branch needs only an earnings date, so it names an IV condition it never observed. *Change:* gate the
branch on the presence of an IV, or rename it to what it measures (C3).

**M-3 — The evidence base is one vol regime with no split and no multiplicity correction.** The published
audit is ~11 months, eight rules, no Benjamini-Hochberg — in a house that applies one everywhere else. The
independent lens panel later split the same estimator and found the audit's largest cell (`IV %ile ≤ 10`,
+2.76) **sign-flips between halves** (train −0.21 / test +3.18) and is tiered "none". *Change:* re-run T-006
with a chronological split before any further threshold is set on it (C4).

### Low

**L-1 — `avoid_illiquid`'s OI leg effectively never fires:** `oi_total` is present on 127 rows and is sampled,
so the tag is in practice a spread gate.
**L-2 — Threshold sensitivity is documented rather than tested:** reverting `TH_SP_RVPCT` restores the old tag
in one line, and the combined-leg CI [+0.26, +4.49] overlaps the VRP-alone CI [+0.54, +2.07] so heavily that
neither variant is demonstrably better. No sensitivity run exists for the 5-21 day earnings window.
**L-3 — No monitoring** beyond the pipeline's own coverage prints.

## 4. Section notes

**Conceptual soundness.** The precedence order is right for the use: liquidity is a veto, an event distorts
every vol read, and richness/cheapness is the decision. Scoring the tag against `vol_pnl` rather than stock
direction is the correct outcome for a premium decision. The weak link is honesty at the edges — `neutral` and
`pre_earnings_iv` both claim more than the data supports.

**Data quality.** IV coverage is binding: 614 of 4,021 US rows carry `iv30`, 127 carry `oi_total`. The IV
history behind `iv_pctile` is survivorship-filtered (621 names in today's universe, no delisted backfill) —
exactly the bias that flatters short-vol rules. NSE has no OI, no contract volume and no LTP.

**Implementation.** US thresholds live in one place and are imported unchanged — good. The India engine's
private copies are the defect (H-1).

**Replication.** The current US snapshot returns 46 `sell_premium`, 4 `long_premium`, 80 `avoid_illiquid`,
91 `pre_earnings_iv`; NSE returns 25 `long_premium`, 6 `avoid_illiquid`, 0 `sell_premium` — consistent with
the forked constants and the missing OI.

**Backtesting.** One outcome window (21 sessions), one regime. The wider lens panel agrees in sign and keeps
the VRP branch on the **test half** at +1.50 [+0.83, +2.40], which is the strongest support this tag family
has. The audit's combined-leg result (+2.69 [+0.26, +4.49]) is too wide to distinguish from the VRP leg alone.

**Benchmarking.** The right benchmark — always sell premium — is built into the estimator, so a tag must beat
doing nothing rather than merely be positive. The lens work adds a second: a HAR-forecast hurdle ranks vol
richness better than the raw VRP (IC 0.1259 vs 0.1026), so `vrp > 8` is not the best available line (M-006).

**Sensitivity / Monitoring / Governance.** See L-2, L-3. Governance is otherwise better than most of the
dashboard: the thresholds, their retirement and the revert path are documented in-code. The NSE fork was the
governance gap until this card.

## 5. Reliance

**May rely on**
- `sell_premium` as a premium-richness flag on US names carrying a live IV (614 of 4,021 rows).
- The underlying vol fields (`vrp`, `iv_pctile`, `iv_rank`) as ranking inputs — measured by both the audit and
  the independent lens panel.
- `avoid_illiquid` as a hard exclusion: a conservative filter is safe even untested.

**May not rely on**
- `neutral` as an assessment — 3,407 US rows and every NSE name without vol fields fall through to it.
- NSE tags as if the US evidence applied: different thresholds, no OI, no measurement.
- `pre_earnings_iv` as a statement about IV; the branch fires off the earnings date alone.
- `long_premium` as a standalone entry: only its `VRP < 2` leg is measured, and it fires on 4 names.

## 6. Conditions

| ID | Condition | Status |
|---|---|---|
| C1 | Split the tag from the data state: emit `no_data`/null where vol fields are absent instead of `neutral`. | open |
| C2 | Align `engine_options_india.py` with the audited thresholds, or rename the NSE tags so the fork is visible. | open |
| C3 | Gate `pre_earnings_iv` on the presence of an IV, or rename it to what it measures. | open |
| C4 | Re-run T-006 with a chronological split and a multiplicity correction before setting any further threshold. | open |

## 7. Next validation trigger

Whichever comes first: (a) the IV history covers a second, materially different vol regime; (b) any threshold
is changed; (c) the NSE fork is aligned or re-scoped; (d) 12 months from this date.
