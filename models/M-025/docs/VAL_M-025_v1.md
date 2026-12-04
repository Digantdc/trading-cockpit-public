# M-025 Regime Model — validation report v1

Date 2026-10-16, addendum 2026-10-19 (F8, F9) · validator: self-validated in a separate challenge pass of the build
session (lane E1).
Independence is by role and step separation only (spec frozen first, champion frozen before the hold-out,
challenges run after the freeze and unable to change it); an independent reviewer has NOT looked at it.

## Rating

**FIT WITH CONDITIONS** for the stated use — a calibrated context probability on the Macro Risk-gauges face
and the Home regime read — using the champion **B1 (two-input persistence logistic)**.
**NOT FIT** as predictors: M1 (11-input logistic) and M2–M5 (HMM 2/3, Gaussian mixture 2/3). The HMM-3 state
may be shown as a descriptive label only.

Verdict in one line: no regime model beats the logistic baseline out of sample; the 2-input persistence
logistic beats them all (walk-forward skill 0.12, AUC 0.71, slope 1.04), and its skill is mostly the VIX leg.

## What was done (as performed)

| lane | work | result |
|---|---|---|
| Conceptual soundness | target vs decision; HMM/mixture vs a relative-VIX label; readout design | finding F2, F3 |
| Data | point-in-time timing of every input (same session / FRED +1 / FX next session); unit tests that changing the future never changes past features; S5TH defect | pass; S5TH replaced before fitting |
| Implementation | HMM vs brute-force likelihood (exact), numba vs numpy paths (1e-12), statsmodels Markov-switching replication (means ±0.05, stay-probabilities ±0.01); independent rebuild of B1 from the raw parquet with statsmodels (pre-stated tolerance ±0.002 Brier, ±0.01 AUC) | pass: Brier 0.15703 vs 0.15705, AUC 0.7118 vs 0.7118 |
| Performance | walk-forward 2007–2023 + one-shot hold-out 2024–26; three dependence-robust tests, BH | B1 only variant with skill (CI 0.06–0.18) |
| Calibration | 10 bins, deciles, slope/intercept, ECE, on untouched data | B1 ECE 0.022, slope 1.04; M1 slope 0.48 |
| Robustness | label neighbours (−4/−6 %, Q75/Q85, each leg alone), stronger L2 on M1, two-cell lookup, HMM on the persistence inputs | ranking unchanged in every case |
| Governance | spec md5, experiments.log written before each run, champion frozen once, hold-out refused before the freeze | pass; one disclosed code correction (E007) |

## Validator challenges (post-freeze; descriptive; `artifacts/challenges.json`)

| challenge | result (development, 2007–2023) | reading |
|---|---|---|
| Label −4 % / −6 % / Q75 / Q85 | B1 skill 0.10 / 0.14 / 0.16 / 0.09; M1 0.02 / 0.04 / 0.09 / −0.02; B1 better each time (p ≤ 0.03) | not a knife-edge label artefact |
| SPY −5 % leg as the only label | B1 skill 0.01, AUC 0.59; M1 −0.05 | almost no drawdown skill (F1) |
| VIX leg as the only label | B1 skill 0.15, AUC 0.74 | this is where the skill lives |
| M1 with C = 0.1 / 0.01 | skill 0.04 / 0.07, slope 0.53 / 0.73; still worse than B1 (q 0.013 / 0.048) | tuning the baseline would not change the verdict |
| Two-cell lookup P(y given today's label state) | skill 0.09, AUC 0.59; worse than B1 (q 0.04) | B1's continuous inputs add value |
| HMM-2 / HMM-3 on the two persistence inputs | skill 0.07 / 0.10, AUC 0.64 / 0.68, slope 1.11 / 1.03; HMM-3 vs B1 q 0.099 | the 11-input panel, not the HMM method, drove the failure; dynamics add nothing beyond the inputs |

Benchmarks that beat the champion: none. Recorded for v2 (would need its own pre-registration and fresh
data): an HMM on relative inputs comes within 0.003 Brier of B1.

## Findings

| id | severity | finding | owner | due | status |
|---|---|---|---|---|---|
| F1 | Medium | The skill is almost all the VIX-relative leg (SPY-leg AUC 0.59, skill 0.01). Read as "drawdown odds", the number would mislead. | Digant | before wiring | open — calibration_note and verdict say so; captions must too (C1) |
| F2 | Medium | The HMM-3 state is stable (stay-probability ranges ≤ 0.009) but not predictive: out of sample the "caution" state was followed by risk-off less often than "calm" (13 % vs 20 %), stress 44 %; hold-out calm 32 %, stress 27 %. State probabilities are near 0/1 on 93 % of days. | Digant | before any base-rate conditioning | open (C3) |
| F3 | Medium | The 11-input logistic and all four regime models are NOT FIT (no skill CI above 0, calibration slopes 0.48–0.71, M1 coefficients change sign across folds). The brief's premise — that a regime model would replace hand thresholds — is not supported by this evidence. | Digant | — | closed by decision: not published as probabilities |
| F4 | Medium | Hold-out (8 episodes) skill 0.08 with CI −0.04 to 0.17: direction holds, power is low. Forward record starts 2026-10-15; first maturity 2026-11-13. | Digant | 2027-01 (63 matured rows) | open (C2) |
| F5 | Low | Against the incumbent six-flag count (2010–2023) B1 is not reliably better on Brier (p 0.66); AUC +0.07 (p 0.07). Its value is calibration, 26-year history and two inputs, not better ranking. | Digant | — | accepted |
| F6 | Low | Band-level calibration: 0.2–0.3 bin over-predicts (0.25 → 0.19), top bin under-predicts (0.53 → 0.62); overall ECE 0.022. | Digant | next refit | accepted; watch in monitoring |
| F7 | Low | Self-validated; no independent reviewer. | Digant | before decision use beyond context | open (C5) |
| F8 | Low | The monitoring plan's PSI rule of thumb (0.10 / 0.25) cannot be used on persistent market-state inputs: the rolling 252-session PSI of the two champion inputs against the training deciles exceeds 0.25 in 61 % / 58 % of 2007–2026 windows, so the monitor would sit permanently amber. | Digant | 2026-10-19 | closed: bands from each input's own history (p95 watch, maximum breach), `code/monitor_ref.py`, read nightly |
| F9 | Medium | Documented control not implemented: the panel forward-fills VIX up to 3 sessions, so a lagging VIX bar produced an "ok" score and a forward-ledger row built on a stale input (DEV §10/§11 promised status "stale" and no row). Also no kill switch existed beyond editing the schedule. | Digant | 2026-10-19 | closed: stale-input guard, `models/M-025/SUSPENDED` kill switch, 4 new tests (E015) |

Counts: High 0 · Medium 5 · Low 4 (F8 and F9 raised and closed 2026-10-19; `docs/CHG_M-025_2026-10-19.md`).

## Conditions

- **C1** Context only: no sizing, no automatic gate. Any caption states the target, that the skill is mostly
  "VIX elevated against its past year a month ahead", and the historical range (about 0.07–0.59).
- **C2** Forward scoreboard (`forward/ledger.csv`, nightly): monthly review from 63 matured rows (~2027-01);
  forward skill below 0 for two consecutive monthly reads over the last 126 matured rows → suspend and
  re-validate; calibration-in-the-large gap above 0.10 → recalibration review.
- **C3** The HMM-3 state is descriptive. Conditioning platform base-rate cells on it requires its own
  pre-registered test (the roadmap's "every base-rate cell becomes regime-conditioned" is NOT delivered by v1).
- **C4** Quarterly refit on the frozen spec (`python3 pipeline/model_regime.py --refit`) with a change memo;
  re-validation in 12 months or on any trigger.
- **C5** An independent review session before the number is used for anything beyond context (e.g. as
  M-001's regime gate or a sleeve-size input).

## Reliance

May be relied on: the development and hold-out comparison as reported; B1's probability as a calibrated
context read of the 21-session risk-off odds as defined. Must not: treat it as a crash or drawdown forecast;
size positions from it; read the HMM state as forward odds; apply it outside the US (SPY/VIX); quote M1–M5
probabilities as forecasts.

## Sections

- **Conceptual soundness.** The label is relative (VIX against its trailing year) while HMM/mixture states
  are absolute fear levels — a mismatch that explains why stable states fail to rank the label. A persistence
  model is the right benchmark for a persistent label and it wins. The readout (state-conditional base rates
  from filtered probabilities) is sound and causal.
- **Data quality.** All inputs are TradingView bars from the local store; SPY/VIX same-session; FRED +1
  business day; FX/futures next session. Coverage 100 % of sessions after 2000-01-03. S5TH defect handled.
- **Back-testing.** Expanding walk-forward, yearly refits, label purge, 17 development folds, one-shot hold-out.
  Overlap handled by block bootstrap (63), Newey-West (42) and month clusters; the largest p is used; BH q ≤ 0.10.
- **Calibration.** B1 is level-valid within 0.07–0.59 (slope 1.04, intercept −0.05, ECE 0.022); rank-valid
  (AUC 0.71). M1–M5 are neither (slopes 0.48–0.71).
- **Governance.** Spec frozen (md5 9b3d96cf…), experiments.log written ahead of every run, champion frozen once
  (`artifacts/champion_frozen.json`), hold-out code refuses to run before it. Post-validation production-path
  hardening (E015, 2026-10-19: stale-input guard, kill-switch file, drift bands) changed no parameter or metric. Card auto-discovered by the Model Hub
  registry (`sp500-dashboard/models/*/MODEL_CARD.json`).
