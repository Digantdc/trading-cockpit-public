# ◆ Options complex — validation-first roadmap (Lane L5)

Written 2026-09-01 (00:30–01:30 IST) against the live tape: `web/data/options.json`
(as_of 2026-08-31, first post-wedge publish), `web/data/options_audit.json` (as_of
2026-07-31), `data/chain_history/2026-08-31.parquet` (first archived chain day, still
accruing tonight), `data/iv_history.parquet`, `web/data/options_picks.json` and
`web/data/options_strategies.json` (both rebuilt 2026-08-31). Every number below was
measured on those files tonight, not quoted from docs. READ-ONLY lane: this file is the
only artifact; nothing else was touched.

---

## Verdict up front

**The options complex crossed its most important threshold tonight and the roadmap should
be built around that fact: for the first time, chains persist.** 2026-08-31 is day one of
a per-contract ledger (12,089 contracts / 127 symbols and growing as tonight's ladder
runs) that nothing in this project — or any IBKR subscription — can ever backfill. That
makes the next 12 months a **calendar-gated unlock schedule**, not a feature list: what
you can validate is a strict function of how many days the store holds. Meanwhile two
things need no calendar at all and should start now: the **pre-registered forward test**
that graduates the two provisional vol-regime cells (they re-measured *stronger* tonight:
IV%ile≤10 buy **+2.76 [+1.57,+4.53]**, VRP>8 sell **+1.27 [+0.54,+2.07]** on 141k
symbol-days), and the **RV forecasting layer**, which runs on 10 years of OHLCV you
already hold. The fresh capture also silently fixed most of the hygiene sheet: the
Strategy Board's demo flag is gone (`demo: null`, 1,008 rows rebuilt from the real
store), half the Options Picks price off real quotes (`px_src` quote 6 / theo 6, was
0 real books), and `atm_spread_pct` is populated for the first time ever (126 rows).

Ranked by value per unit of work, each with its validation route and calendar gate:

| # | Build | Calendar gate | Validation route |
|---|---|---|---|
| 1 | Forward-graduate the 2 vol-regime cells (O'Brien-Fleming sequential) | **none** — iv_history accrues nightly (`run_options.sh:176`) | the forward test IS the validation; pre-registered §1 |
| 2 | RV forecast layer: EWMA vs GARCH(1,1) vs HAR-RV | **none** — 10y OHLCV on disk | Mincer-Zarnowitz + QLIKE, chronological OOS, Diebold-Mariano §2 |
| 3 | Earnings crush model Tier A (IV-path, no chains) | **none** — 24.5mo iv_history | chronological event split + date-clustered bootstrap + BH §3 |
| 4 | Quadratic smile fit + arbitrage gate (SVI later) | **none** to fit; gates §5's signals | fit-QA now; derived signals wait for §5 depth §4 |
| 5 | Structure-level backtests | **3/6/12 months** of chain_history | dated unlock schedule §5 |
| 6 | Picks/Board hygiene (2 code items left) | none | engineering QA §6 |
| 7 | Greeks capture decision: **NO** to persisting streamed greeks | — | §7 |
| 8 | Earnings crush Tier B (term-structure implied jump) | first banked earnings season ≈ Nov 2026, validate ≈ Apr 2027 | §3 |

**House rule restated because it binds everything here: no model output earns a UI slot
without edge-lab-standard validation** (chronological train/test, date-clustered
inference, BH across the family). Sections below name that route explicitly each time.

---

## §0 The tape as measured tonight

- **chain_history/2026-08-31.parquet**: 12,089 rows, 127 symbols, cols
  `date,symbol,expiry,dte,strike,right,bid,ask,mid,last,iv,oi,volume,delta,spot,iv_src`.
  Fill: iv **95.5%**, bid 92.2%, ask 99.9%, oi/volume 100%, **delta 0.0%** (schema slot,
  never filled). `iv_src`: chain 6,575 / close 5,514. Median 98 contracts and 8 expiries
  per symbol, dte 0–354. Day dir holds 180 symbol files (ladder still walking);
  `archive_chains.py` re-consolidates idempotently (`run_options.sh:195`).
- **Strike depth (SVI feasibility)**: strikes-with-IV per (symbol, expiry) — all
  expiries: median **5**, only 27.4% of 1,003 pairs ≥8. Near expiries (dte≤70): median
  **7**, 79.2% ≥5, **48.1% ≥8** (n=443 pairs). 125/127 symbols have ≥1 expiry with ≥8;
  127/127 with ≥5. Median quoted spread 14.7% of mid on bid>0 rows.
- **iv_history.parquet**: 312,348 rows, 621 symbols, **2024-08-14 → 2026-08-31 (24.5
  months)**, hv 99.4% filled. Accrues daily via `fetch_iv_history.py`.
- **options_audit.json** (as_of 2026-07-31; 141,296 symbol-days, 604 symbols; baseline
  always-sell VRP **+1.33** vol pts): IV%ile≤10 **buy +2.76 [+1.57,+4.53]** (n=7,516,
  SE≈0.755); VRP>8 **sell +1.27 [+0.54,+2.07]** (n=38,147, SE≈0.390); combined
  sell_premium +2.69 [+0.26,+4.49] but SE 1.08 — still dominated by its VRP leg;
  IV%ile≥90 sell +1.79 [+0.19,+2.98]; IV-rank≥80 and both RV-percentile rules: no
  measured edge. All PROVISIONAL: one regime, no split, no BH.
- **options.json** (as_of 2026-08-31): 4,021 rows; iv30 614 (model 487 / chain 72 /
  close 55); term_slope, skew, straddle_edge, near/far_dte 127 each;
  **atm_spread_pct 126** — populated for the first time in this tab's history;
  skew_25d 77, call_wing 91. Coverage is partial because the wedge ate most of the
  session; the full-ladder check is tonight's 21:35 IST run.
- **options_picks.json** (2026-08-31): 12 picks, px_src **quote 6 / theo 6**; forward
  scoreboard restarted: n=6 closed, hit 33.3%, median −77.2% of risk.
- **options_strategies.json** (2026-08-31): **demo: null**, 1,008 rows / 126 symbols —
  rebuilt from the real chain store, the modelled-smile banner is retired by data.
- **OHLCV panel**: 22.4M rows, 10,403 symbols, median **2,601 bars/symbol (~10.3y)**,
  OHLC 100% filled — Yang-Zhang inputs exist (`optmodels.py:435` already implements it).
- **universe.csv**: earnings_date 86.1% filled — but it is the *next* date only.
  **No historical earnings ledger exists anywhere in `data/`.** §3 has to build one.

---

## §1 Graduate the vol-regime cells — the pre-registered forward test

The two cells re-measured tonight are the strongest validated-adjacent objects in the
options complex, and they are stuck at PROVISIONAL for exactly the reasons the audit
prints (`engine_options_audit.py` header): ~24 months, one regime, no chronological
split, 8 tests, no BH. More in-sample slicing cannot fix that. A forward test can, and it
costs nothing: the outcome needs only iv_history + OHLCV, both of which accrue nightly.

**Registration (freeze on 2026-09-01, before any forward outcome exists):**

- **H1 (buy cell):** daily signal `iv_pctile ≤ 10` (trailing 252-obs percentile of the
  symbol's own iv_history), universe = symbols with ≥252 IV obs. Direction: buy vol.
- **H2 (sell cell):** `vrp > 8` where vrp = iv30 − rv20 (close-close, exactly as
  `engine_options_ibkr.py:1384` computes it — frozen even after §2 ships; forecast-VRP
  cells are a *separate* future registration).
- **Outcome:** `vol_pnl = iv30(t) − realized_vol(t+1..t+21)`, the audit's own definition
  (`engine_options_audit.py:32`), scored in the direction of the trade against the
  concurrent unconditional baseline — identical estimator, identical date-clustered
  21-day moving-block bootstrap SE. Pre-cost, and labelled so: graduation validates the
  *signal*, not a P&L; monetization is §5's business.
- **Sample cadence:** signals sampled daily at US close from 2026-09-01; first complete
  outcome 21 sessions later. The nightly audit run (`run_options.sh:201`) already builds
  this panel; a small forward-ledger script appends the frozen-rule rows.
- **Sequential design:** Lan-DeMets O'Brien-Fleming, piggybacking edge-lab's
  `code/seq_boundaries.py` verbatim. Looks every 6 calendar months; information at look
  k = 1/SE_k² from the re-measured date-clustered SE (event-count-free, self-correcting
  — the module's own design rationale). Two co-primary hypotheses at α=0.025 each
  (Bonferroni), power 0.80. Verified tonight by running the module (8-look grid):
  efficacy z = 5.54, 3.91, 3.21, 2.80, 2.54, 2.34, 2.20, 2.09; inflation factor 1.036;
  attained familywise α = 0.050, power = 0.800.
- **Registered alternative:** δ_alt = **50% of the in-sample point** (buy: 1.38 vol pts;
  sell: 0.635) — the honest haircut for effects found in-sample. Arithmetic on tonight's
  SEs (SE scales ≈ √(24.5/T) months): I_max ≈ **5.8 years** forward for the buy cell,
  ≈ **7.3 years** for the sell cell. That is the price of the haircut; the compensations
  are (a) the test is free to run, (b) **if the true effect holds at full in-sample size
  the running Z reaches the OBF boundary in the ~2-year region** (at 24 forward months
  the buy cell's expected Z ≈ 3.6 against a boundary ≈ 2.9 at that information
  fraction — an approximation, and the information-based design self-corrects), and
  (c) futility kills a dead cell early.
- **Futility:** non-binding conditional-power floor CP < 0.20 under δ_alt at each look
  (futility z-track from the same module run: −3.38, −1.56, −0.59, +0.10, +0.64, +1.10,
  +1.53, +2.09), plus a hard review at 24 months: if the forward point estimate is below
  zero at 24 months the cell drops to RETIRED regardless of CP.
- **Status wiring:** cells stay PROVISIONAL in every UI text until a boundary crossing;
  crossing → VALIDATED (or INVERTED); futility/hard-review → RETIRED. No mid-study
  threshold tuning — a changed rule is a new registration at look zero.

**Validation route: this section is one.** ADOPT: group-sequential alpha spending as the
platform's standard graduation mechanism for provisional cells.

---

## §2 RV forecasting layer — feasible now, sharpens vrp and straddle_edge

Both `vrp` (`engine_options_ibkr.py:1384`) and the straddle comparison use *trailing*
realized vol (rv20; emp_move over trailing 3y). Trailing RV is a biased forecast because
vol mean-reverts — the exact failure the Strategy Board's moment-match fix documented
(STRATEGY_BOARD_GUIDE.md §5: trailing vol in a denominator manufactured a fake +9.7pp
median edge). The layer that fixes the *level*:

- **Models (exactly three, registered):** EWMA (RiskMetrics λ=0.94 as the null
  baseline, plus fitted λ), GARCH(1,1) per-symbol MLE, HAR-RV (Corsi: daily/weekly/
  monthly RV regression — the academic benchmark at monthly horizons). All forecast
  21-session forward vol to match `vol_pnl`. Inputs: close-close RV and the Yang-Zhang
  OHLC estimator already implemented at `optmodels.py:435` (a 2× efficiency gain that is
  free — the panel carries OHLC at 100%).
- **Validation route:** chronological split — fit 2016–2023, validate 2024, test
  2024-08→2026-08 (deliberately overlapping iv_history so forecast-VRP can be re-scored
  on the same window as the audit). Mincer-Zarnowitz efficiency regression (joint
  α=0, β=1 Wald with date-clustered SEs), **QLIKE** loss (the loss that stays consistent
  under a noisy RV proxy — RMSE is not), Diebold-Mariano with date-clustered HAC for
  each model pair, pooled across symbols. No BH zoo: three registered models, one
  pre-registered extension (add GJR-GARCH only if MZ residuals show leverage asymmetry).
- **What it changes downstream:** ship `rv_fcst21` and `vrp_f = iv30 − rv_fcst21` as
  columns (unstarred, method-stringed); re-run the audit with vrp_f cells as
  **exploratory** — a vrp_f cell that beats the raw-VRP cell in-sample goes into §1's
  forward machinery as a new registration, never straight to UI. The straddle empirical
  side keeps `emp_move_mean` (it is a return-distribution object, not an RV level);
  what changes there is a companion `straddle_edge_f` using forecast vol to scale — same
  exploratory gate.
- **Calendar gate: none.** 10.3y median history is 5× what HAR needs.

ADOPT: HAR-RV, EWMA-null, GARCH(1,1), Yang-Zhang, MZ+QLIKE+DM. REJECT: model-zoo
GARCH variants beyond the registered set (multiplicity burns the power the test needs).

---

## §3 Earnings vol-crush model

**Data reality first (measured):** universe.csv carries only the *next* earnings date;
no historical ledger exists in `data/`. iv_history spans 24.5 months — roughly 8
quarters × ~604 optionable names ≈ **~4,500 candidate events**, far beyond the 134-event
AI-cohort crush study (validated finding: −23% of peak IV on day one). Two builds:

1. **Earnings-date ledger** (blocking, cheap): (a) start the forward ledger tonight —
   append `(symbol, earnings_date)` whenever a universe.csv date passes; (b) backfill
   via **EDGAR 8-K item 2.02 filing dates** (results announcements; free, house-legal,
   and the SEC_CONTACT fix just landed), cross-checked against the IV path itself — an
   8-K date with no IV drop within ±2 sessions is flagged and excluded, not trusted.
2. **Tier A model (backtestable now):** per-event IV path from iv_history — run-up slope
   (t−10→t−1), pre-event elevation (iv vs own 20d pre-window median, and iv_pctile),
   day+1 crush %, post-event half-life. Predict crush% from elevation + hv + the
   symbol's own past crushes. **Validation route:** chronological event split (train
   events ≤ 2025-12-31, test 2026), bootstrap clustered by *event date* (earnings
   cluster in calendar weeks), BH across all scorer variants tested. PROVISIONAL label
   until a forward season confirms.
3. **Tier B (chains, calendar-gated):** the term-structure implied jump — the
   variance-additivity decomposition already implemented at `optmodels.py:388`
   (`earnings_jump`) — plus the **crush-capture structure scorer**: for each event and
   each candidate structure (calendar, iron fly, double calendar priced off the banked
   chain), predicted crush capture vs cost. **Gate:** needs banked chains *around*
   events — first covered earnings season ≈ **Oct–Nov 2026**, first two-season
   validation ≈ **Apr 2027**. Nothing ships a recommendation before that; Tier B columns
   (Earn IV, Event Edge per OPTIONS_PRICING_MODELS.md Part 4) may ship earlier as
   unstarred *measurements*, consistent with how the board labels unvalidated columns.

---

## §4 Smile fitting: quadratic now, SVI when the strikes earn it

Measured feasibility: per-contract IV is 95.5% filled (no greeks needed — the fit
consumes `iv` directly), but strike depth decides the parameterization. SVI's 5
parameters want ≥8 strikes: true tonight for **48% of near-expiry pairs and 27% of all
pairs**. The 3-parameter quadratic-in-log-moneyness — already implemented with min_n=5
at `optmodels.py:253` — fits **79% of near pairs** today.

- **Do now:** run `fit_smile` per (symbol, expiry) nightly over the banked day;
  **arbitrage-quality gate** before any consumer reads a fit: Breeden-Litzenberger
  density (`optmodels.py:327`) must be non-negative over the strike range (butterfly
  check), and total variance must be non-decreasing across expiries at fixed moneyness
  (calendar check); OI-weight the fit and reject bid=0 strikes (7.8% of rows), per the
  settlement-marks caveat in OPTIONS_PRICING_MODELS.md.
- **SVI:** graduate per-expiry when ≥8 clean strikes — today that is the 125-symbol
  subset's best expiries. Do **not** widen `plan_symbol`'s strike sampling
  (`engine_options_ibkr.py:313`) yet: capture cost is the scarce resource and no §5
  backtest demands SVI precision until the store is months deep. Revisit at 6 months.
- **What it unlocks:** 25Δ skew and call_wing from the fitted curve instead of the
  2-point bracket (skew_25d fills 77/4,021 tonight; the fit version fills wherever a
  near fit passes the gate — call it ~350+ on a full ladder), clean forward-vol term
  metrics, per-contract residual richness vs own smile, and — most importantly — the
  **mark-to-model re-mark engine §5's backtests stand on**.
- **Validation route:** the fit itself is engineering QA (per-fit RMSE in vol pts,
  arb-violation counts logged nightly). Any *signal* derived from fits (skew slope,
  term richness, residual z) is a new signal family → edge-lab standard on chain_history
  depth per §5's schedule. No fit-derived signal ships starred before that.

---

## §5 Structure-level backtests — the dated unlock schedule

The store accrues ~250 trading days/year from 2026-08-31 (day dirs since 08-29; nothing
earlier exists or ever will). What each depth makes testable:

| Depth (date) | Unlocked | Why then |
|---|---|---|
| now | Cross-sectional pricing, real-quote picks, spread gates, smile fits | needs 1 day |
| **3 mo (~Dec 2026, ~63 days)** | Re-mark engine QA: yesterday's fit re-marks vs today's actual quotes, per contract — the accuracy number every later backtest inherits. First delta-hedged ATM straddle P&L *sanity read*: 3 non-overlapping 21d windows × ~127 names ≈ 380 trades but only ~60 date-clusters — direction check, no verdicts | first non-overlapping windows |
| **6 mo (~Mar 2027)** | Near-rung (21d) structure backtests with date-clustered CIs (~125 clusters); delta-hedged straddle vs vol_pnl reconciliation (does structure P&L track the §1 outcome? it should — if not, costs/path explain the gap and that gap is the real number); first fully-banked earnings season scored (§3 Tier B) | CI width becomes usable |
| **12 mo (~Sep 2027)** | Mid-rung (56d) structures; **pinning** tests vs max_pain/gamma_peak (needs ~50 banked expiry Fridays; oi is 100% filled in the store); **wing harvesting** first pass — 2.0-sd touches run ~9%/16 sessions (wing engine), so a year gives ~2,900 touch events across 127 names, enough for the SHAPE×VOL claim to face structure P&L; Strategy Board Edge column vs realized P&L — the board's own "NOTHING HERE IS VALIDATED" flag becomes testable | tails and expiries need count |

Delta-hedged straddle mechanics, stated now so the store is sufficient: daily hedge at
close using delta *computed from stored iv* (§7), re-marks at the original strike via
the day's smile fit when the sampled grid has drifted off it (strikes follow spot, so
exact-contract persistence is not guaranteed — mark-to-model is the standard answer, and
the 3-month QA measures its error before anything relies on it). Wing harvesting needs
the same plus the 25Δ fit; pinning needs OI walls + expiry-day paths, both banked.

**Validation route for every structure signal:** chronological within the store (no
train/test possible until ≥12 months — before that everything is labelled measurement),
date-clustered bootstrap, BH across the structure family. The forward Picks ledger
(§6b) is the only true out-of-sample object before Sep 2027.

---

## §6 Picks & Strategy Board hygiene — fixed automatically vs needs code

**Fixed by the capture alone (measured tonight):** Strategy Board demo flag retired
(`demo: null`; the modelled-smile banner logic at `engine_options_strategies.py:387`
correctly un-fires), board rebuilt from the real store (1,008 rows / 126 syms — the
biased top-8 inheritance noted in STRATEGY_BOARD_GUIDE.md §7 is gone); picks px_src
quote 6/12 (was 0); atm_spread_pct 126 rows (was 0% for the tab's entire life);
term_slope/skew/straddle_edge populate; false no_chain C-block cleared.

**Needs code (small, ranked):**
1. `engine_options_picks.py:430` reads only `raw["book"]["near"]` from options_raw —
   but the banked chain (`save_chain_snapshot`, `engine_options_ibkr.py:387`) carries
   bid/ask for **all** sampled expiries at 92% bid fill. Point `leg_quote`
   (:123) at the day's parquet: theo legs become quote legs everywhere the walk
   sampled, and `theo` correctly shrinks to off-session runs and unsampled strikes.
   Tonight's 6 theo picks are exactly this gap.
2. `score_forward` (:533) marks open picks at *intrinsic-if-expired-now* — honest but
   coarse. With the store, re-mark at banked mids: the scoreboard becomes realized
   options P&L, which is the only forward evidence §5 gets before 2027. Do this early;
   every day unpersisted is evidence lost.
3. Universe gating (OPTIONS_ASSESSMENT §1.7): options.json still ships 4,021 rows with
   614 iv30 — the optionable-and-liquid cut remains unimplemented. Unchanged verdict.
4. Audit extension with vrp_f cells after §2 — exploratory only (§2).

---

## §7 Greeks capture: recommend **NO** on persisting streamed greeks

The archive lane measured +10% storage to add per-contract delta. Recommend against, on
three measured grounds: (1) the schema already has a delta column and it is **0.000
filled** — IBKR modelGreeks only tick per-contract with live OPRA streaming, so a
persisted-greeks path re-introduces exactly the in-session-only fragility the 2026-08-29
close-inversion fix removed; (2) delta is *deterministically recomputable* from what the
store already holds — (iv, spot, strike, dte, right) through `optmodels.bs_greeks`
(`optmodels.py:57`), or `lr_american` (:144) where early exercise matters — so the +10%
buys no information the row does not already contain; (3) the one thing recomputation
cannot reproduce is IBKR's dividend/borrow-adjusted American model delta, which diverges
materially only deep-ITM and into dividends — a corner §5's backtests can price with the
Leisen-Reimer tree on demand. **Do:** add a `derive_greeks()` read-time helper next to
the store loader; drop or keep the dead delta column as taste dictates (it is ballast
either way). The disk cost was never the argument — 10% of a 247KB/day ledger is
trivial; dependency hygiene is.

---

## §8 REJECT list (with reasons, per this repo's culture)

| Rejected | Reason |
|---|---|
| **Heston, Bates, local vol, SLV, rough vol, Lévy/VG** | Re-affirmed per OPTIONS_PRICING_MODELS.md Part 1: they consume a dense live surface (the store's median is 5 IV strikes/expiry) to price dynamics irrelevant at weeks-months holds; calibration is unstable (Heston multi-modal; Hagan-SABR arbitrage at wings). Nothing tonight changes that verdict. |
| **SABR** | Duplicate of the SVI lane — "pick one; don't build both". SVI's equity arbitrage conditions are better documented. |
| **American-exercise refinement beyond what's built** | Bjerksund-Stensland (`optmodels.py:113`) and Leisen-Reimer (:144) exist and are wired; the residual r=0/q=0 close-inversion bias is ~1 vol pt at 30d — below every signal size in this spec. PDE/dense-tree greeks: no consumer. |
| **GARCH zoo beyond the 3 registered forecasters** | Each extra model is a BH tax on the whole family; one pre-registered extension (GJR on leverage evidence) only. |
| **ML IV-surface forecasters (neural SDE, VAE surfaces)** | 1 day of surfaces on disk; revisit at ≥12 months of chain_history, and then only against the §2 baselines. |
| **Intraday/tick vol anything** | No source under house rules without per-use billing. |
| **P/C ratio & OI totals as sentiment/ranking** | Already measured uninformative (OPTIONS_ASSESSMENT Tier 3); stay demoted to liquidity gates and positioning colour. |
| **Graduating the vol cells by more in-sample slicing** | The failure mode the audit itself documents; only §1's forward test changes their status. |
| **Widening strike sampling for SVI now** | Capture cost against no consumer until §5's 6-month gate; measured 48% near-pair SVI coverage is enough to start. |

---

## CFA/FRM/ML method-map inputs (Lane L5)

ADOPT — Lan-DeMets O'Brien-Fleming group-sequential design with non-binding conditional-
power futility (graduation mechanism for provisional cells; §1). ADOPT — Mincer-
Zarnowitz forecast-efficiency regression with date-clustered SEs (§2). ADOPT — QLIKE
loss for vol-forecast evaluation (consistent under noisy RV proxies where RMSE is not).
ADOPT — Diebold-Mariano with clustered HAC for forecast comparison. ADOPT — HAR-RV
(Corsi) / GARCH(1,1) / EWMA-null as the registered forecast set. ADOPT — Yang-Zhang OHLC
realized-vol estimator (already implemented, unused by vrp). ADOPT — variance-additivity
earnings-jump decomposition (implemented; forward-only validation). ADOPT — quadratic-
in-log-moneyness smile fit gated by Breeden-Litzenberger density non-negativity +
calendar monotonicity; SVI at ≥8 strikes. ADOPT — mark-to-model re-marks off daily smile
fits with measured re-mark error (desk convention, QA'd at 3 months). ADOPT — date-
clustered moving-block bootstrap, chronological splits, BH as the house gate (standing).
REJECT — Heston/SABR/local-vol/rough-vol/SLV calibration (no surface, no consumer).
REJECT — persisted streamed greeks (recompute from stored IV). REJECT — put/call ratio
and OI levels as signals (measured uninformative). REJECT — forecast-model and
GARCH-variant zoos (multiplicity). REJECT — in-sample re-slicing as a validation
substitute (forward test or nothing).
