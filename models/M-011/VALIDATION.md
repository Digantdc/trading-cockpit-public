# M-011 — Daily Picks: Two-Track Screen — Validation Report

Model ID: M-011 · Version validated: v1 · Validator: internal model-risk review (lane S)
Date: 2026-09-03 · Tier: 2 · Scope: initial registration review (not an independent 7-lane
validation). Materials: PICKS_GAP_ANALYSIS.md, PICKS_STATE.md, `engine_picks.py` source, a
live re-run of the exporter against today's `picks.json`. No code/data access beyond the
local repo; the 2018-2026 replay itself was not independently recomputed.

## 1. Executive summary
**Purpose**: initial registration validation of the two-track screen shipped 2026-08-15.
**Scope**: the shipped rule cascade and its own cited evidence; not a re-run of the
underlying backtest. **Limitations of this validation**: replay scripts were scratch and no
longer runnable; live post-rebuild history is a few weeks, too short to check the replay
out of sample. **Conclusion**: fit for limited use as a reach/volatility selector, not as a
directional signal. **Rating**: FIT FOR LIMITED USE. **Reliance**: on PICKS_GAP_ANALYSIS.md's
own replay and on the live `picks.json`/`picks_log.json`, both spot-checked against code
rather than rebuilt. **Findings**: 0 High, 2 Medium, 1 Low (below).

## 2. Conceptual soundness
Sound and honestly framed: the 2026-08-15 audit explicitly reframed the screen from an
implied directional pick to a reach/touch-frequency selector, and the `momentum` track's
own rationale text says so. The two-track split (mean-reversion vs trend-continuation) maps
cleanly onto measured evidence rather than intuition.

## 3. Data quality and appropriateness
Frozen-snapshot design avoids the "stale live re-read" defect the IBD tab once had. The
~1,700-name panel (S&P 500 + Nifty + watchlists) is materially narrower than the full
scanner universe Fundamentals/Capital use — a coverage limitation, not a data defect, but
it means a strong scanner-visible name outside the panel is structurally unreachable.

## 4. Implementation review
`engine_picks.py`'s PICK/SCORE split and its reuse of `engine_ibd.score_entry` were read
against the live `picks.json` schema; fields (rank, track, track_label, rationale, W1-W4)
are present and populated as documented. Not independently re-run end to end.

## 5. Findings

| ID | Sev | Observation | Risk if unaddressed | Recommendation |
|---|---|---|---|---|
| M-1 | Medium | Headline lift (1.95 vs 0.24 top-50 hits/wk; 38-47% vs 13-18% touch) is an in-sample replay over the SAME window used to pick the thresholds. | Overstates confidence in the rebuild before live confirmation. | Track live top-20-hits/wk and touch-rate separately once enough pick dates accrue. |
| M-2 | Medium | 2 of the audit's 7 recommendations (recent-listing trend substitute; top-20/touch-rate scoreboard) are not confirmably shipped. | UI still reports W1-W4 hit-rate/alpha, not the recommended KPIs; recent listings stay unreachable. | Confirm status of PICKS_GAP_ANALYSIS.md §6 items 5-6; ship or drop them explicitly. |
| L-1 | Low | India uses the US-fit thresholds; no separate India backtest exists. | Unknown whether ATR/RS floors transfer to the NSE tape. | Run a dedicated India replay before scaling the India leg. |

## 6. Rating and reliance
**Rating: FIT FOR LIMITED USE.** May rely on: the daily longlist as a reach/volatility
selector for human-reviewed 25%-sleeve entries; the frozen rationale as a point-in-time
record; the Track scoreboard as a genuine forward record of picks actually logged. May NOT
rely on: any pick as a directional forecast (no design clears 2 s.e. of SPY alpha in any of
4 regime blocks); "3-4 of a specific week's top-10" as an expectation (top-20, 2.4-2.5/wk,
is the realistic KPI); the headline lift numbers as out-of-sample or live-confirmed.

## 7. Conditions
- **C1** (open) — Track live top-20-hits/week and touch-rate once enough post-2026-08-15
  pick dates accrue, to confirm the replay out of sample.
- **C2** (open) — Confirm or ship PICKS_GAP_ANALYSIS.md §6 items 5 (recent-listing
  substitute) and 6 (scoreboard redefinition).
- **C3** (done) — Never present a pick as directional in the UI; the `momentum` rationale
  already states the reach framing explicitly.

## 8. Next-validation trigger
Re-validate at 12 months (tier-2 default) or sooner if: (a) live top-20/touch-rate data
accrues enough to test C1, (b) the screen's thresholds are re-tuned on a fresh audit, or
(c) the India leg is scaled meaningfully (see L-1).
