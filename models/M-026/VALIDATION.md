# M-026 Earnings-move and IV-crush model (US) — validation report v1

Date 2026-10-19 · tier Medium/Medium · rating **FIT WITH CONDITIONS** (scope below) · developer and validator: lane
E2b, separate passes, plus an independent re-implementation by a separate agent that never read the model code (§4).
Registered numbers: `artifacts/results_tables.md`; validator checks C1-C6: `artifacts/checks.json`
(`code/m026_checks.py`, run after the registered evaluation and outside its BH family).

## 0. Verdict and reliance

| output | may be relied on for | must not be used for |
|---|---|---|
| `exp_move_model_pct`, `band_q25`/`band_q75` | the expected SIZE of the reaction-day move and a middle-50% band, issued at the T-1 close | direction; sizing a position on its own; names flagged `confidence: low` |
| `ratio_model_vs_implied` | a screen: which names to price by hand because the model and the IV30 proxy disagree | a sell/buy-premium rule — no traded-straddle benchmark exists, and most of its ranking power is mechanical (C1) |
| `crush_ratio_expected` (K1) | the name's typical IV30 crush on the reaction session (descriptive) | a forecast claim: the registered crush model failed to beat it |
| `crush_ratio_kg` | context only (challenger) | anything until its forward record decides |

## 1. Scope and as-performed record

Work actually done: read SPEC (frozen 2026-10-16, md5 unchanged); re-ran the whole pipeline from a clean folder (E11)
and confirmed every registered number equals the first run (1,817 result fields compared; only timings differ);
challenged the method (§2); ran six validator checks (C1-C6); commissioned an independent re-implementation of the
targets, population filters, history features, out-of-sample integrity and headline losses (§4); tested the production
path end to end (28 unit tests incl. a synthetic saved-fit bundle and an on-disk scoreboard maturing a past release,
a live `--score` run, and coverage of every calendar and optionable row).

## 2. Conceptual soundness

- Target and decision match: the sleeve trades the size of the event move and the IV drop; both targets are defined on
  the close-to-close window a straddle held from T-1 to R would see.
- Quantile loss on a log target is the right family for a skewed, non-negative target where the decision needs a
  band; the OLS (A1) and point GBM (A2) are the brief's comparators. Champion chosen on 2021-23 only.
- Benchmarks: the brief's IV formula on T-1 is a one-day diffusion move (√(2/π)·IV30·√(1/365)); comparing a model with
  it alone would be a straw man, so the SPEC added k-calibrated (B1k) and IV-excess (B1x) versions before any fit.
  Validator addition (post hoc, C4): the formula uses calendar days, so Monday reactions get √3 — B1k overstates them
  70% (126 releases). A trading-day version (B1t) is the fairest IV30 benchmark; the model's edge over it is 2.8% MAE.
- Conceptual gap that cannot be closed with data on disk: the market's implied move is the straddle, not IV30. IV30
  blends 30 days of ordinary variance with the event. Every "beats implied" statement here is about IV30 proxies.

## 3. Data, leakage and implementation tests

| test | result |
|---|---|
| Point-in-time features (code review + replication T2) | features use bars/IV ≤ T-1 and earlier releases only; the replication re-derived prev_med8 independently (§4) |
| IV timing (C3): is IV30 at T-1 pre-release for after-close reporters? | median IV(T-1)/IV(T-2) = 1.007 after-close, 1.009 before-open — no drop before R; median crush 0.81 / 0.82 on R |
| Out-of-sample stacking | S1 trains on pass-1 out-of-sample A3 predictions; folds embargo 7 days |
| Label-shuffle control (2024Q1) | A3 on shuffled labels pinball 2.15, worse than B3 2.03; real A3 1.89 |
| Train/serve skew (C5) | features rebuilt through the scoring path at lead 1 vs the panel, 2,830 releases × 15 features: max difference 0 after E11 (normal-day vol differed by up to 0.40 pp before the upcoming release's own reaction day was masked — found and fixed here) |
| Reproducibility | clean re-run identical; seed 26; code md5 `b60d1829…` stamped on panel, results and saved fit |

## 4. Independent replication

A separate agent re-implemented the checks from the raw files with its own code, reading only SPEC.md for definitions
(never the model code). Scripts and outputs are kept in `validation_replication/` (run each with `python3 -I`).
Tolerances were fixed before it ran.

| check | n | max difference | result |
|---|---|---|---|
| T1 targets and IV benchmarks: T-1, y_move, y_crush, B1, iv_pre, B1x, dte | 60 releases (30 with crush) | 0.0 on every field; T-1 60/60 exact; NaN patterns identical | PASS |
| T2 history feature prev_med8 | 30 releases with ≥ 4 prior | 0.0; n_prev 30/30 | PASS |
| T3 population filters (price, liquidity, start date, data guards) | 200 rows (100 in, 100 out) | 200/200 agree | PASS |
| T4 headline losses + week-clustered t: A3 vs B2/B3 (2024+), A3 vs B1k/B1x MAE and pinball, KO/KG vs K1 (2025+) | 7 required; all 53 registered tests also checked | means 4.7e-7, rel. improvement 4.5e-7, t 5.0e-7 — the 6-decimal rounding of results.json | PASS |
| T5 out-of-sample integrity: every fold row inside [cutoff, next cutoff); B3 from that fold's training rows only | 32 fold files, 57,503 rows; B3 on all 42,916 pass-1 rows | 0 violations; B3 difference 0.0 | PASS |

Beyond the brief it also rebuilt the whole panel (82,445 measurable releases: same row set, every target, feature,
population flag and IV benchmark exact), the per-fold k of B1k (MAE-optimal, 2.93 falling to 2.37 as IV-era data
accrue), K0-K2 on every crush fold, the BH-adjusted p-values and all 53 "beats" flags, and the decision booleans.
Not re-derived: the fitted models' predictions (taken as given; their joins, windows and baselines were checked),
today's market caps, and the IBKR IV / TradingView bar values themselves (treated as ground truth). Its one labelling
finding is V-7.

## 5. Performance against the benchmarks

Registered family (53 comparisons, BH q = 0.05), shipped model A3:

| window | baseline | MAE model / base (pp) | MAE change [95% CI] | pinball change | BH p |
|---|---|---|---|---|---|
| 2024-26 (22,044) | B2 name 8-release median | 4.34 / 4.49 | −3.4% [−2.6, −4.2] | −4.5% | < 0.001 |
| 2024-26 (22,044) | B3 sector × size rate | 4.36 / 4.60 | −5.1% [−4.6, −5.6] | −6.0% | < 0.001 |
| 2025-26 (3,914) | B1 brief IV move | 3.58 / 4.35 | −17.8% | −26.0% | < 0.001 |
| 2025-26 (3,914) | B1k k × IV move | 3.58 / 3.72 | −3.8% [−2.5, −5.4] | −3.4% | < 0.001 |
| 2025-26 (3,914) | B1x IV-excess move | 3.58 / 3.94 | −9.3% [−6.9, −11.8] | −5.6% | < 0.001 |
| 2025-26, post hoc | B1t trading-day IV move | 3.58 / 3.68 | −2.8% [−1.6, −4.1] | −2.3% | p < 0.001 (unadjusted) |

Validator benchmark comparisons that beat or tie the champion, recorded even though not adopted: S3 (A3 + IV block) is
0.1% better on MAE (p 0.50); A2 ties on 2021 only. Segments: A3 beats B2 and B3 in every size bucket, session and sector
in 2024-26 (vs B2 from −1.9% Health Care to −7.6% Communication Services) and in every calendar year 2021-26.

## 6. Calibration

- A3 [q25, q75] coverage 2024-26: 0.473 (2024 0.46, 2025 0.47, 2026 0.49); by predicted-size quintile 0.467-0.476; by
  sector 0.449-0.501; by session 0.468-0.488. Passes the SPEC bar (45-55% overall and every year) at its lower edge.
- Share of outcomes above q50: 0.531 → the median runs about 3 points low; the band is slightly narrow. Level-valid
  as a median within those limits; rank-valid (higher q50 ↔ larger moves in every quintile).
- B2's empirical band covers only 0.38; B1's half-normal band 0.23.
- Crush K1 band covers 0.61 (too wide); KG 0.47.

## 7. Robustness

- By year: A3 lowest MAE of A3/B2/B3 in each of 2021-26; error level rises with the regime (2.94 pp in 2021 to 4.41 in
  2025) for every model alike.
- Lead time (C5, one fit trained before 2025-06-24, tested on 2,830 releases 2025-07→2026-10): A3 MAE 3.67 / 3.68 /
  3.67 pp at 1 / 5 / 10 sessions before R vs B1k 3.78 / 3.79 / 3.80 — the forecast does not decay over two weeks.
  S1 3.74 at every lead; S1 vs B1k only 1.0-1.6% (p 0.19 / 0.11 / 0.06).
- Stacking adds nothing (C2): S1 vs A3 MAE +0.8% (p 0.17), pinball 0.0%; S1 vs S3 +1.25% worse (p 0.01).
- Crush challenger by fold (C6): KG below K1 in all 7 full quarterly folds 2025Q1-2026Q3 (e.g. 0.054 vs 0.070 in
  2026Q2).
- Decision-economics proxy (C1): IC of log(model/implied) on log(actual/implied) = 0.20 (A3, B1k denominator);
  no-skill controls on the same rows: constant −0.01, sector × size 0.15, name median 0.17. Increment ≈ +0.03 to +0.05.

## 8. Findings

| id | severity | finding | owner | due | status |
|---|---|---|---|---|---|
| V-1 | Medium | The registered IV stack S1 adds nothing over its stage-A input A3, inherits the √(calendar days) weekend inflation (126 Monday reactions: S1/A3 1.39×, MAE 3.79 vs 3.31) and was weaker in the lead-time test | Digant | 2027-01-31 | mitigated by overlay OV-1 (ship A3); S1 logged as challenger |
| V-2 | Medium | No traded-straddle benchmark: "beats implied" holds against IV30 proxies only; edge vs the fairest proxy 2.8% MAE | Digant | 2027-03-31 | open — condition C-2 |
| V-3 | Low | Crush challenger KG beats all crush baselines (−17.1% vs K1, all 7 folds) but was not the registered candidate | Digant | 2027-01-31 | open — shown as crush_ratio_kg; promote on the forward record |
| V-4 | Low | Survivor universe; today's sector and share count | Digant | — | accepted, stated |
| V-5 | Low | Band slightly narrow (coverage 0.47, 53% above q50) | Digant | next retrain | accepted; monitor thresholds 0.42-0.58 |
| V-6 | Low | Train/serve skew in normal-day vol (≤ 0.40 pp) | — | — | closed in E11 (max difference 0) |
| V-7 | Low | `decision.band_cover_headline` in results.json is S1's 2025+ IV-era coverage (0.502), not the 2024+ headline; the shipped A3 2024+ coverage is 0.473 (lowest year 0.456) and also passes the 45-55% bar | Digant | next code change | open — label only; documents quote the A3 figure |

## 9. Conditions (tracked in MODEL_CARD.json `validation.conditions`)

- C-1 Shadow only until ≥ 300 matured forward events show the model still beating `implied_move_cal_pct`
  (week-clustered p < 0.05). Owner Digant, 2027-01-31.
- C-2 No sell/buy-premium rule keyed on `ratio_model_vs_implied` until a straddle-based test exists (chain_history
  covering one full earnings season). Owner Digant, 2027-03-31.
- C-3 OV-1 expires 2027-01-31: re-decide S1 vs A3 on the forward record (`a_q50`, `s1_q50` are logged per issue).

## 10. Pre-mortem

| failure | plausibility × impact | control |
|---|---|---|
| The model looks better than the market only because IV30 is a bad proxy | high × high | C-2; ratio labelled a screen; V-2 |
| A regime of bigger moves (like 2024-25) makes the median too low | medium × medium | coverage + above-q50 thresholds on the forward scoreboard |
| Wrong reaction session (filing time misread) → wrong T-1 | low × high | ledger acceptance times; confidence flags; scoreboard matches the actual release ±5 days |
| Stale inputs (bars/IV not refreshed) silently reused | medium × medium | JSON stamps `as_of`, `iv_date`; scoreboard reports issue lead; card asks for a 3-weekday staleness check |
| Upcoming date wrong (TV estimate) | medium × low | `date_basis` + `date_estimated` flag; the forward scorer re-matches to the filed release |
