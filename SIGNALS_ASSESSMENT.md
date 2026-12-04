# ◆ Signals lane (L4) — engines + scoreboards assessment

Written 2026-09-01 against the live tape (web/data/*.json built 2026-08-31/09-01),
the picks/options logs in data/, and edge-lab
`results/final_verdicts.json` (frozen 2026-07-18) + `results/deciles_v1.csv`.
Every number below was measured today with python over those files, not quoted.
Scope: MA, Swing, Highs&Lows, Volume, Candles, ChartPat, Gap, Picks, IBD, Paper,
Options Picks scoreboard. READ-ONLY audit; this file is the only artifact.

---

## Verdict up front

**The engines are honest in their method strings and dishonest in their cells.**
Nearly every long-form `method` text admits "in-sample / descriptive / not
validated" — and then the column tooltips say "Backtested", the heat maps color
deviations from a base rate as if they were signal, and one refuted in-sample
number is still a **hard gate that deletes 90% of the Daily Picks candidate list**.
Specifically:

1. **The swing score gate is the worst live defect.** edge-lab's final verdict on
   `swing_score` is NO MEASURED EDGE with sign instability (D10−D1 up-rate:
   train **−1.14pp**, test **+2.51pp** in v1; v2 test +1.39pp, p=0.480, fails BH).
   Yet `engine_picks.py:512` still requires `score_up10 == best-in-pool`: today that
   passes 320 of 3,261 US names (9.8%) and, measured against the track's *other*
   gates, deletes **112 of 125 otherwise-qualified candidates (90%)**. 73 of the 83
   picks ever logged came through this gate. §2
2. **Five tabs ship in-sample pool rates dressed as validation** (swing decile
   table, MA hold/up odds, volume pool_up20, highlow strength/pool, chartpat
   brk/up rates). edge-lab re-tested most of the underlying families: 77 of 83
   metrics NO MEASURED EDGE, and `pennant_brk` is **INVERTED** (−9.88pp OOS,
   survives BH) while 32 live pennant rows still print up10 ≈ 50% as a breakout
   stat with no inversion flag. The candles tab is the one honest exception and
   should be the template. §1
3. **The Highs & Lows tab hides the platform's only confirmed edges.** edge-lab
   CONFIRMED `low_from_below` snapback (+6.15pp, p=0.018, pre-registered) and
   `ath_low_from_above` (−11.26pp, p<0.001) — both live on this tab, rendered
   identically to the 16 no-edge buckets. §1.4
4. **Options Picks n=0 was a plumbing freeze, not a scoring bug** — the engine only
   runs after a successful chain walk (`run_options.sh:202`); the Gateway wedge
   froze the 2026-08-14 write (6 picks, all `sessions_since=0` → `too_early` →
   `{"n": 0}`) for 17 days. It self-healed 2026-09-01 (n=6 of 12, hit 33.3%,
   median −$62) but the design that let it freeze — and the intrinsic-only
   "failed" verdicts on 11-day-old 45-DTE structures — both need fixing. §4
5. **IBD Bases is measurably negative and the tab never says so**: live median
   alpha W1/W2/W3 = **−0.75 / −1.77 / −2.46**, alpha hit rates 38–42%, and
   `ibdScoreboardHtml` renders red cells with no cohort sentence. §5
6. **The Daily Picks scoreboard is computed and never rendered** — engine_picks.py
   writes it (:820-847), no app.js code reads `picks` env.scoreboard (only IBD,
   Paper, opicks strips exist). W2 hit 67.9% (n=28) and W4's misleading 100%
   (n=5) are both invisible. §6
7. **All scoreboard stats ship without CIs** on overlapping, date-clustered data.
   One shared `pipeline/inference.py` (§3) fixes this everywhere at once.

---

## §1 Inventory — in-sample tables shipped as if validation

| # | Number | Built at | What it actually is | UI shows it as | edge-lab verdict |
|---|---|---|---|---|---|
| 1.1 | swing `score_up10/hold10/exp10` | engine_swing.py:96-118, attached :248-250 | Decile means over the last 1000 sessions, **overlapping** fwd-10 windows, deciles cut on the same sample, weights themselves chosen on this data (:22-27); refit nightly | app.js:2626-2627 "**Backtested**: … decile range 51.8–56.9%", heat centered at 54.4; Home card :8966-8977 "weights what actually predicted forward returns" | `swing_score` NO MEASURED EDGE; sign flips (train −1.14 / test +2.51pp); all components (bbw_pctile, pull_atr, rs*, volacc, er20) individually NO EDGE |
| 1.2 | MA `hold10/20, up10/20, exp10/20` | engine_ma.py:143-156 pool over full 10y event history, EB-blend :199-204 | Pooled base rates incl. the outcome bars; today 12,189 active episodes, up10 spans only **48.4–53.4** (median 51.4) on pools of 262k–739k events | app.js:1062-1066 "% of similar past signals…", green/red heat around 50/55 | ema_cross ×4 and stack ×7 all NO MEASURED EDGE |
| 1.3 | volume `pool_up20/pool_exp20` | engine_volume.py:298-309, full event history | Region→global EB pool rate of climax events; 43,192 live rows | app.js:2678 heat [55,8]; Home card :9054 | **Not re-tested** by edge-lab (only `volacc`, no edge). Untested ≠ validated |
| 1.4 | highlow `strength`, `pool_rate`, `up10/20` | engine_highlow.py logistic fit on full history; EB :286-287 | In-sample per-direction logistic prob + pooled rates; live median pool_rate 59.9, strength 50.45 (n=978) | app.js:2565-2572 "model probability", "Measured drift" | 16 buckets NO EDGE, **but 2 CONFIRMED**: snapback `low_from_below` pooled +6.15pp (pre-registered, p=0.018) and `ath_low_from_above` −11.26pp. Tab does not badge them |
| 1.5 | candles `edge10` etc. | engine_candles.py:447-461 | EB-blended own-direction edge; live median **−0.3pp**, span −22..+30 = per-symbol noise | app.js:2730 says exactly that ("no pattern beats its control… deliberately not color-coded") | 14/14 NO MEASURED EDGE — **UI already honest; the template** |
| 1.6 | chartpat `brk_rate/up10/exp10` | pooled full history | Pooled breakout stats | app.js:2787-2789 carry the "drift, not signal" caveat — good — but **no pennant flag**; 32 live pennant rows print up10 50.2 | `pennant_brk` **INVERTED LEAN** −9.88pp OOS, survives BH; other 8 brk + 9 form NO EDGE |
| 1.7 | gap buckets ±bands | engine_gap.py:1-80 study | **Single grid search 2018-26, no holdout**; ±0.44 is the discovery sample's own 2 s.e. | app.js:3648 sells "+1.14 ±0.44 … only setup that clears two standard errors" as platform-validated | **Not in edge-lab's tested families.** Testable from 2000 (open/prev-close needs only OHLC) — route in §8 |
| 1.8 | picks scoreboard W4 100% | engine_picks.py:820-847 | n=5 cell | not rendered at all (§6) | — |

**Honest relabels (exact text, ADOPT):**
- app.js:2627 `Dec Up 10d` → tooltip: *"IN-SAMPLE decile average, refit nightly on
  the last 1000 sessions (overlapping windows, survivorship-biased universe).
  Out-of-sample re-test (edge-lab, 2000→2026): NO MEASURED EDGE — the D10−D1 gap
  was −1.1pp in train and +2.5pp in test. Description of the recent tape, not odds."*
  Same treatment for :2626 `Dec R 10d` and the Home card tip :8966.
- app.js:1064 MA `Up 10d` → append: *"Pooled description of 10y of history — the
  edge-lab re-test of MA cross and stack families found no out-of-sample edge.
  The full spread across every MA × side is 48–53%: read posture, not probability."*
  Drop the green/red heat on up10/up20 (keep it on hold10, which is a definitional
  stat, not an edge claim).
- app.js:2787 chartpat pennant rows: add a row-level chip `INVERTED (OOS)` when
  `pattern=='pennant' && status=='breakout'`, tooltip: *"edge-lab 2000→2026:
  pennant breakouts resolved −9.9pp AGAINST the breakout direction out of sample
  (survives multiple-testing correction). The textbook read is refuted here."*
- app.js:2571 highlow: badge the two confirmed buckets: chip `VALIDATED` on rows
  where (kind=low & approach=from_below) → *"+6.2pp vs pool, pre-registered
  edge-lab test, p=0.018"*; and (kind=ath_low & from_above) → the −11.3pp text.
  Everything else gets *"descriptive pool rate — no measured OOS edge"* appended.
- app.js:3648 gap `Read` tooltip: replace "the only setup … clears two standard
  errors" with *"+1.14pp ±0.44 IN THE DISCOVERY SAMPLE (2018-26 grid search, no
  holdout). Pre-registered out-of-sample re-test pending in edge-lab; until it
  reports, treat as a strong candidate, not a validated edge."*

## §2 The Daily Picks swing-score gate

Mechanics: engine_swing.py computes the nightly in-sample decile table; every
symbol carries its decile's stats. engine_picks.py:497 requires `score_up10 is
not None`, :512 `use_score_gate` (default True, quality_dip only) requires
`score_up10 >= best_in_pool − up10_tol` (US tol=0 → equality with the best bucket).

**Measured today (2026-09-01 tape):** US pool 3,261; best bucket 54.4 holds 320
names (9.8%). Applying every quality_dip gate *except* the score gate leaves 125
candidates; adding it leaves 13 — **112 names (90%) die on the score gate alone**.
The in-sample bucket spread it keys on is 4.6pp (49.8→54.4) against an OOS truth
of +1.4pp, p=0.48, sign-unstable. Historically 73 of 83 logged picks
(2026-07-29→09-01) came through this gate; a full counterfactual replay of what
it excluded needs the nightly decile-table history, which is not persisted — a
reason in itself to log it (§6 Picks).

**Recommendation (in order):**
1. **Remove the gate now** (flip `use_score_gate` default for quality_dip; keep
   ATR≥4%, >200-DMA, liquidity, earnings, H&L veto, RS floor — the gates whose
   rationale is structural, and the H&L veto which now rests on a CONFIRMED
   metric). Removal of a gate resting on a refuted metric is repair, not a new
   model — no validation slot needed. Update the tab's `trackDesc`, which
   currently calls it "the number with an edge behind it" (app.js:3392).
2. **Replace the ranking, not with another composite:** rank the freed candidates
   on mean(RS) as today. Do NOT substitute another unvalidated score.
3. **Shadow-validate before any new gate**: log both variants nightly (gate-on /
   gate-off) in picks_log with a `variant` field, forward-score both through the
   existing scorer, decide after ≥60 sessions of live OOS data with the §3
   date-clustered CI. This is the only route that isn't another in-sample replay.

## §3 Shared inference module — `pipeline/inference.py` (new file, ~120 lines)

One module so every scoreboard and pool stat carries the same honest error bars.

```python
# pipeline/inference.py  — date-clustered uncertainty for scoreboards & pools
def block_bootstrap(values, dates, stat="mean", block=21, n_boot=2000, seed=0):
    """Moving-block bootstrap ON THE DATE AXIS: unique sorted dates -> all
    overlapping 21-date blocks -> resample blocks with replacement to span ->
    each draw keeps EVERY observation on its drawn dates (preserves
    cross-sectional correlation and the 10-session overlap). -> (lo, hi)."""
def rate_ci(hits, dates, floor=30, **kw) -> dict   # {'v','lo','hi','n','n_dates','wide'}
def mean_ci(vals, dates, floor=30, **kw) -> dict   # same shape, mean or median
def neg_streak(cohort_means_by_date, k=5) -> bool  # last k resolved cohorts < 0
def mt_note(n_cells) -> str  # "N cells shown; ~N/20 clear 2 s.e. by chance (BH applies)"
```

Contract: stats are ADDED as sibling keys (`up10_ci: [lo,hi]`, `up10_wide: true`)
never replacing the scalar, so no renderer breaks. `wide` (n<floor) means the UI
renders the interval instead of the point — a badge, not a hidden number.
Renderer: one `ciCell(v, ci, wide)` helper in app.js; wide cells print
"44–100%" style ranges in muted type.

**Adopting call-sites (exact functions):**
- `engine_ibd.scoreboard` (engine_ibd.py:572) — every w1..w4/now cell
- `engine_picks.scoreboard` (engine_picks.py:820)
- `engine_paper.scoreboard` (engine_paper.py:178)
- `engine_options_picks.scoreboard` (engine_options_picks.py:554)
- swing decile table (engine_swing.py:111-118) — per-decile up10 CI (the 21×
  overlap makes iid s.e. ~2-4× too tight here; the CI will visibly overlap
  across deciles, which is exactly the honest display)
- MA pool (engine_ma.py:144-152), highlow `pool_rate` (engine_highlow.py:286),
  volume blend (engine_volume.py:298-309), candles (engine_candles.py:447-461),
  gap bands block (engine_gap.py)
- `neg_streak` + `mt_note` feed the IBD strip (§5) and any tab showing >5 rate cells.

Validation route for the module itself: simulation coverage test committed as a
unit test — null data with injected date-block correlation; the 95% CI must cover
the true rate 93–97% of the time; iid bootstrap included in the test to document
its under-coverage. No UI claim depends on it beyond width.

## §4 Options Picks scoreboard n=0 — diagnosis and fix

**Diagnosis (measured):** `data/options_picks_log.json` held 6 entries, all
`as_of=2026-08-14`. The engine is invoked ONLY at run_options.sh:202, after the
chain walk; the Gateway wedge (08-14→09-01) meant it never re-ran, so
options_picks.json stayed the 08-14 write, in which every pick had
`sessions_since=0` → verdict `too_early` (engine_options_picks.py:548-550) →
`scoreboard() -> {"n": 0}` (:555-557). The UI then said "No structure has been
scored yet" (app.js:3629) for 17 days — technically true, structurally silent.
Self-healed 2026-09-01: 12 rows, n=6 scored, hit 33.3%, median −$62 (long_call
0/4, both credit structures green).

**Fix spec (ADOPT):**
1. **Decouple scoring from the Gateway**: add
   `python3 pipeline/engine_options_picks.py --score` to run_all.sh's nightly
   tail. Scoring needs only the price panel + the log (score_forward :511) — it
   must never freeze because the options fetch did.
2. In `--score` mode take `as_of` from the panel's max US date, not
   options.json's `as_of` (:612) — today the file stamps 08-31 data written 09-01,
   and a stale options.json would mis-state `days_to_exp` (:545-547).
3. **Grade only expired structures in the headline n**: a 45-DTE spread marked
   `failed` on intrinsic value at day 11 is mis-graded — long premium carries its
   time value invisibly (the 4 long_calls are "failed" while un-expired).
   Keep working/failed as a *provisional* row state, but the scoreboard's hit
   rate should be computed over `expired` rows (there are 0 today — say so:
   "0 of 12 expired; provisional read on 6: …"). qa_checks.py:1048-1052 already
   RED-flags the current n-vs-expired mismatch, so the fix also clears C10.
4. n<30 wide-CI badge from §3 (n will sit below 30 for months; the by-strategy
   chips at app.js:3630-3631 currently print "hit 100%" off n=1).

## §5 IBD scoreboard — say the cohort is losing

Live (web/data/ibd.json, as_of 08-31, bases n=89): median alpha
W1 **−0.75** / W2 **−1.77** / W3 **−2.46** / W4 −1.49; alpha hit rates
38.3/40.0/41.7/38.8; "now" −3.48 at 35.8%. Breakdowns are flat-to-IBD's-favour
(W3 +1.29, 56.2%). The strip (app.js:1822-1900) colors cells and gates small n
(IBD_MIN_N=10 "prov." flags) but never states the cohort verdict; qa_checks.py
:1015-1019 already computes the all-three-negative test for QA only.

**Display change (exact text, ADOPT):** verdict line at the top of
`ibdScoreboardHtml` when §3's `neg_streak`/all-negative test fires, e.g. for
bases today: *"⚠ THIS COHORT IS UNDERPERFORMING: the median base call has
trailed SPY at every horizon — −0.8% (W1), −1.8% (W2), −2.5% (W3) — and only
38–42% of calls beat the market. On this record, following IBD bases has cost
alpha; the scoreboard exists to say so."* Green mirror-text when it flips
(*"cohort is beating SPY at every horizon"*). Same one-liner added to the Home
IBD card. Alphas get §3 CIs so the sentence can honestly add "(CI excludes 0)"
or "(within noise)" — with n≈60-80 per cell the W2/W3 deficits likely clear.

## §6 Per-tab gap sheets (≤5 bullets, all measured today)

**MA** · up10 heat implies signal on a 48.4–53.4 span (§1.2 relabel) · no CI on
pool cells (§3) · `n_tests` shows the 262k–739k POOL n, not the symbol's own
(tests_own exists but the odds cell cites the pool) · edge-lab stack/cross
verdicts absent from method text.
**Swing** · "Backtested" tooltips (§1.1) · nightly decile table not persisted —
no history to audit the gate against (log dec_edges+dec to data/swing_decile_log/)
· score drives Home card ranking (:8968) after being dropped from Metrics views
for exactly this defect · decile CIs (§3).
**Highs&Lows** · the 2 CONFIRMED edges un-badged (§1.4) · `strength` is an
in-sample logistic prob with no OOS AUC shown · pool_rate lacks CI · snapback
verdict (+6.15pp) not in method text.
**Volume** · never re-tested by edge-lab — say so in the method line ("descriptive;
climax events not OOS-tested") · pool_up20 heat [55,8] implies odds · no CI.
**Candles** · already the honest template; only gap: edge10's noise span (−22..+30)
could carry the §3 wide badge per row (n_own is tiny for most symbols).
**ChartPat** · pennant inversion flag (§1.6) · brk_rate/tgt_rate lack CI · method
text omits the 0/36-vs-matched-control result the tooltips cite.
**Gap** · "clears two standard errors" overclaim (§1.7) · discovery-sample grid
never re-tested — route registered in §8 · premarket-vs-open drift is recorded
(engine_gap header) but no drift stat is displayed yet · only 30 rows/day — fine,
but bucket counts get n badges.
**Picks** · scoreboard never rendered — add a strip (reuse paperTop pattern
:2198) with §3 CIs and n-floors (W4 "100%" is n=5) · score gate (§2) · variant
shadow logging (§2.3) · thesis text "measured 10-day up-odds" needs the
in-sample qualifier.
**IBD** · cohort verdict line (§5) · alpha CIs · breakdowns' positive W3 deserves
the same sentence in green — symmetry is the credibility.
**Paper** · scoreboard cells lack CI/n-floor (n=28ish per horizon) · verdict
counts fine otherwise; smallest gap sheet on the board.
**Options Picks** · §4 items 1-4 · strip's by-strategy chips off n=1 · `as_of`
stamp (§4.2).

## §7 Bayesian upgrade path — replacing fixed EB_M=20

Current: `common.eb_blend` (common.py:232-236) shrinks every symbol's record
toward its pool with a universal M=20 pseudo-observations (config.py:17), used by
engine_ma:199, engine_volume:298-309, engine_highlow:286-287, engine_candles:447-461.
M=20 is ad-hoc: the right shrinkage depends on how much symbols genuinely differ
within a pool, which varies by family.

**Design:** beta-binomial empirical Bayes per pool. For each pool (e.g. ma×side),
estimate (α, β) from the member (k_i, n_i) by method of moments on the
overdispersion; posterior mean = (k+α)/(n+α+β) — i.e. the SAME formula with
M̂=α+β **estimated per pool** instead of 20 everywhere. Homogeneous pool → large
M̂ (own records are noise); heterogeneous → small M̂. Continuous cells (exp10/20)
get the James-Stein analogue. ~40 lines in inference.py (`fit_beta_binom(pool)`,
`shrink(k, n, ab)`), engines swap `eb_blend` for it behind a flag.

**Validation route (required before it touches the UI):** chronological split —
fit priors on events ≤2015, score 2021→2026 outcomes (edge-lab v2 convention);
metric = OOS log-loss + Brier of the blended probability vs (a) fixed M=20,
(b) pool-rate-only, (c) raw own-rate; date-clustered bootstrap CI on the loss
difference; BH across the 5 engine families. Adopt per family only where the
log-loss improvement's CI excludes zero; otherwise keep M=20 (it is at least
simple). This is a probability-accuracy claim, so a proper scoring rule — never
hit-rate — is the yardstick.

## §8 ADOPT / REJECT

**ADOPT**
1. Remove the picks score gate (§2.1) — repair of a refuted dependency.
2. `pipeline/inference.py` + CI/badge adoption at the 10 call-sites (§3).
3. Options Picks: `--score` in run_all.sh, panel-dated as_of, expired-only
   headline n (§4) — clears QA C10.
4. IBD cohort verdict strip, symmetric green/red (§5).
5. Daily Picks scoreboard strip with CIs (§6).
6. Honest relabels §1: swing/MA/gap tooltips, pennant INVERTED chip, highlow
   VALIDATED badges — the candles tab is the house style to copy.
7. Persist the nightly swing decile table (audit trail for §2.3's shadow test).
8. Beta-binomial/James-Stein shrinkage behind the §7 OOS log-loss gate.
9. Register the gap grid as a pre-registered edge-lab hypothesis (band −5..−3 +
   filters, H1 = test alpha ≥ +0.5pp, 2000-15 train / 2021-26 test, date-clustered
   p, BH with peers). Open-gap events need only OHLC — the v2 panel covers it.

**REJECT**
1. Any new composite technical score as a screen gate — swing_score's OOS sign
   flip is the standing counterexample; gates must rest on structural rationale
   or a CONFIRMED edge-lab verdict.
2. Relabeling-by-deletion (dropping the swing decile columns entirely): the
   in-sample table is useful DESCRIPTION and the honest label is cheaper than
   the information loss. Candles proves the pattern works.
3. Re-validating the gate by replaying 2018-26 with variants — that is a second
   grid search on the discovery sample; only the shadow log (§2.3) or edge-lab
   OOS counts.
4. Ranking options structures by R:R (already rejected in-engine; keep it out of
   the scoreboard strip too).
5. A "fix" that back-edits Options Picks' 08-14 verdicts — append-only logs stay
   append-only; the correction is prospective (expired-only grading).
6. Per-symbol logistic "strength" upgrades (more features, calibration) on the
   highlow tab — 16/18 buckets have no OOS edge; invest nothing until the two
   confirmed buckets have their own badged display.
7. iid bootstrap / naive Wilson intervals for scoreboard cells — overlapping
   windows and date clustering make them systematically too tight (§3's unit
   test documents it).

## §9 Validation routes (one line per proposed model, house rule)

| Proposal | Route |
|---|---|
| Gate removal (§2.1) | none needed (repair); tab copy updated to match |
| Any replacement gate | 60+ sessions live shadow A/B via picks_log `variant`, §3 CI |
| inference.py | simulation coverage unit test (93–97% target) |
| Beta-binomial / James-Stein (§7) | chrono split ≤2015 → 2021-26, OOS log-loss+Brier vs M=20, date-clustered CI, BH across families |
| Gap grid (§1.7/§8.9) | pre-registered edge-lab H1, v2 split from 2000, date-clustered p, BH |
| Highlow VALIDATED badges | already validated (edge-lab CONFIRMED, pre-registered snapback) — badge cites the verdict file |
| Pennant INVERTED chip | already validated (INVERTED LEAN, survives BH) |
| IBD/Picks/Paper/Options strips | display of measured history — no model claim; CIs from §3 |
