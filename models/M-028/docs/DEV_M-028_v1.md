# M-028 Country Relative-Return Ranker — development document v1 (2026-10-19, lane E4)

**Outcome: NOT FIT.** Nothing beats 12-1 momentum of the composites, and 12-1 momentum itself has no out-of-sample
edge: walk-forward 2014–2023 rank IC −0.005 ± 0.045 at 63 sessions, −0.026 ± 0.057 at 126 (120 month-ends each).
No ranking file is written to `web/data/`; a shadow ranking and a forward ledger live in `models/M-028/forward/`.
Numbers: `docs/RESULTS_M-028_v1.md` (generated from `artifacts/results_final.json`). Run log: `experiments.log` E000–E006.

## 1. Purpose and decision (SPEC.md, frozen before any data was pulled)
- Decision: each month-end, which of the 22 Cockpit markets the owner leans toward (top third) or away from (bottom
  third) in the country sleeve for the next quarter to half-year, against the cap-weighted world. Context only; it
  never sizes or places a position. Tier 3; would surface on the Macro 🌐 Countries board and the Macro verdict strip.
- Target: y_i(t,h) = USD price return of composite i over the next h US sessions minus the back-drifted cap-weighted
  world return, h ∈ {63, 126}. The forecast is the rank of y across the markets. Every rank metric is invariant to the
  world-return approximation, which only moves the level of y.
- Success criterion (pre-stated): a variant is adopted only if its out-of-sample mean IC beats B1 by ≥ 0.03 with
  BH q ≤ 0.10 and its hold-out top-minus-bottom spread is positive after costs. Otherwise the headline is
  "nothing beats 12-1 momentum of the composites", and either B1 or nothing is displayed.

## 2. Data (G1)
- All data is TradingView, read from disk; 0 IBKR requests and nothing usage-billed. The deep pull (79 symbols,
  `data/deep_phase{1,2,3}.parquet`, 2026-10-19) supplies history. The live stores (`xasset_history` final bars,
  `macro_history`, `fx_series`) supply the latest bars, and on a shared symbol-date the live store wins.
- Gate re-run: PASS. Only Denmark's OMXC25 is under 15 years; the all-share price index OMXCPI covers it
  (`docs/INVENTORY_2026-10-19_deep.md`).
- Composite rule (SPEC). Use the first local PRICE index whose span with its FX leg is ≥ 15 years, else the
  iShares ETF. The result is 20 index × FX_IDC composites plus two ETFs:
  - Norway uses ENOR (2012+), because OBX is a total-return index.
  - Australia uses EWA, because the socket serves ASX:XJO only from 2016-09.
  - Germany uses DAXK, the price twin of the total-return DAX.
  - China uses USDCNY, not CNH; the UK uses GBPUSD, not BXY (the bad 2022-09-30 bar).
  - ETF bars are split-adjusted only, so they are price returns, consistent with the indexes.
- Panel: 430 month-ends 1990-12..2026-09. Evaluation dates need ≥ 15 markets, which holds from 2004-09-30
  (2000–2004 has 10–11 markets and lacks the euro area and Japan). There are 22 markets from 2013, so the walk-forward
  window always has 22.
- QC before any outcome was read:
  - Every monthly |log return| > 25 % falls in a real episode (1994 Poland, 1998, 2008-10, 2020-03, 2026-03/04 Korea).
    The Korea move is confirmed by two independent TradingView symbols.
  - FX_IDC legs show 0 bad days against engine_fx.
  - Hand trace: Japan 2020-03-31 = 18916.94 / 107.507 = 175.96; carry, real rate and slope were recomputed by hand.
  - UK 2017-06-30 momentum and r63 were recomputed independently.

## 3. Features (G2) — known at t, expected sign + for all, pre-registered (E002)
| Feature | Definition | Lag / PIT rule |
|---|---|---|
| mom12_1 (B1) | P(t−21)/P(t−252) − 1, US-session offsets | closes ≤ t−21 |
| mom6_1 (V5) | P(t−21)/P(t−126) − 1 | closes ≤ t−21 |
| carry (B2) | 2Y of the currency − US 2Y (euro: DE02Y; Norway: NO01Y); fallback policy-rate differential | yields at t−1, ≤ 14 d old |
| real | policy rate − CPI YoY (euro: ECONOMICS:EUINTR) | policy strictly before t, ≤ 200 d; CPI ref ≤ t−45 d |
| slope | own 10Y − the carry 2Y (euro members include the spread over Bunds) | t−1 |
| tot | 6-month log change of ECONOMICS:xxTOT (India annual → excluded) | ref ≤ t−75 d |

- Cross-sectional rank correlation over the walk-forward window: carry ~ real +0.35, carry ~ slope −0.34,
  mom12_1 ~ mom6_1 +0.62, and mom ~ tot +0.20. Other pairs are under 0.3 in absolute value.
- Univariate IC in both sub-periods is within ±0.08 for every feature. The real rate is negative in both sub-periods
  (h63 t −1.4 / −1.5), opposite to its pre-registered sign. It was not flipped (that would be post hoc); it is noted
  for v2.

## 4. Rules raced (≤ 10 tests) and training protocol (G3, E003)
- Baselines: B1 12-1 momentum; B2 carry; B3 equal weight (IC 0; the long-only top-third excess is reported).
- Variants are per-date z-scores (winsorised ±3, missing → 0):
  - V1 = z mom + z carry.
  - V2 = V1 + z real + z slope.
  - V3 = V2 + z ToT.
  - V4 = ridge (no intercept) on the V3 features against the centred percentile rank of y. Alpha comes from
    {0.1, 1, 10, 100}, chosen on the last 36 training dates; the ridge is refit each January.
  - V5 = z mom6-1 + z carry.
- Walk-forward: expanding window. The first test year is 2014 (the first year with ≥ 96 purged training dates at both
  horizons).
  - Purge: training date t is kept iff session(t)+h ≤ the last session of the prior year − 21 (this also applies the
    one-month embargo).
  - The hold-out (2024-01-31 on) was read once with `--final` (E005).
- Inference: one observation per date. The s.e. is the larger of Newey-West (lag 2 | 5) and a moving-block bootstrap
  (block 3 | 6, 2,000 draws, seed 28). BH runs over the 10 variant × horizon tests against B1.
- Reproduction (≈ 40 s in total):
  - `python3 models/M-028/code/panel.py` (3.5 s)
  - `python3 models/M-028/code/evaluate.py [--final]`
  - `python3 models/M-028/code/report.py`
  - Environment: Python 3.13, numpy and pandas as stamped in results_final.json.

## 5. Results (G4) — full tables in RESULTS_M-028_v1.md
| Rule | WF IC h63 (t) | WF IC h126 (t) | vs B1 h63 (BH q) | HO IC h63 / h126 |
|---|---|---|---|---|
| B1 12-1 momentum | −0.005 (−0.10) | −0.026 (−0.46) | — | +0.024 / +0.050 |
| B2 carry | +0.004 (+0.11) | +0.001 (+0.02) | — | −0.030 / −0.068 |
| V1 | +0.006 (+0.17) | −0.002 (−0.05) | +0.011 (0.56) | −0.035 / −0.079 |
| V2 | −0.027 (−0.88) | −0.055 (−1.24) | −0.022 (0.70) | −0.055 / −0.052 |
| V3 | +0.003 (+0.10) | −0.022 (−0.47) | +0.008 (0.58) | −0.043 / −0.023 |
| V4 ridge | +0.023 (+0.62) | +0.023 (+0.50) | +0.028 (0.56) | +0.049 / −0.024 |
| V5 | +0.026 (+0.79) | +0.015 (+0.30) | +0.031 (0.56) | +0.001 / −0.004 |

- Spreads: top-minus-bottom third spreads are within ±0.75 % per horizon, and net of costs within ±1.35 %. Top-third
  turnover is 0.07–0.24 per month. Per-year hit rates swing from 0.08 to 0.83 with no persistence (B1's yearly IC
  ranges from −0.23 to +0.22).
- Supplementary read, never for adoption: the fixed rules over all 232 dates from 2004-09 to 2023-12, which include
  2008 and 2011–12, are all within |t| ≤ 1.06.
- Power: s.e. ≈ 0.045 at h63, so the minimum detectable IC at 80 % power (one-sided 5 %) is ≈ 0.11. A true gain of
  0.03 over momentum cannot be seen in 120 overlapping month-ends. This is absence of evidence of a small edge, not
  proof that none exists.
- Calibration: not measurable. The output is rank-only, and no level or probability is claimed.

## 6. Assumptions and limitations (register)
| # | Assumption | Assessment |
|---|---|---|
| A1 | Price returns only | Dividend-yield gaps (~1–4 %/y across markets) bias y levels; ranks compared on the same target, so the race is fair (VAL V-3) |
| A2 | Cap weights back-drifted from 2026-10-16 by price, issuance ignored | Level of y only; rank metrics invariant |
| A3 | As-of joins ≤ 14 d; non-synchronous closes | Features use ≤ t−1 / t−21 data, so no feature sees the target window; the replication found the cut-off immaterial (10–30 d, or none: identical) |
| A4 | ECONOMICS series are revised values, not vintages | Lags 45 / 75 d; no edge was found, so no leak-inflated claim is at stake |
| A5 | One composite per market for all history (ETF for NO/AU) | ETFs trade in US hours; Norway enters only from 2013 |
| A6 | Euro markets share DE02Y and the ECB rate | No carry dispersion inside the euro area; their slope includes sovereign spreads |
| A7 | TradingView index history is point-in-time | Index levels are not restated; survivorship does not apply to national composites |

## 7. Implementation and outputs (G6)
- `pipeline/model_country_rr.py --score` (~4 s; the limit is 30 s).
  - It builds the panel with live tails: twin returns chain-link deep-only legs (FX_IDC → FXS, DAXK → DAX,
    OMXCPI → OMXC25, ENOR → OBX × NOK). The tail length per market is reported.
  - It scores every rule at the latest complete month-end and writes `forward/country_rr_shadow.json`
    (schema country_rr/1: as_of, horizon, rows[market, rank, score, components top 3, etf, composite, scores],
    status, scoreboard).
  - It upserts `forward/ledger.csv` with one row per market and month-end, as issued.
  - It writes `web/data/country_rr.json` only when `artifacts/adopted.json` carries display=true and a rating of
    FIT / FIT WITH CONDITIONS, and the kill switch `models/M-028/SUSPENDED` is absent.
  - It never raises; failures record status 'failed'. `--check` validates the contract.
- Not scheduled. run_*.sh and pipeline.toml are untouched.
- Tests (synthetic, no network):
  - `tests/test_m028_build.py` (21) covers as-of rules, the chain-link, composite choice, exact momentum and returns,
    the world-return identity, purge/embargo, BH, NW/bootstrap, ridge recovery and the runner contract (NOT FIT never
    writes web/data; suspended; never raises; scoreboard).
  - `tests/test_m028_inventory.py` has 16.

## 8. Monitoring and re-open triggers
The scoreboard in every `--score` computes the forward mean IC of each rule's AS-ISSUED ledger scores once the labels
mature (first h63 maturity is about 2026-12-29). Re-open only through a new SPEC (v2), and only if a rule's forward IC
is ≥ 0.10 with t ≥ 2 after ≥ 24 matured month-ends, or a genuinely new input arrives: valuation (CAPE / earnings
yield vs own history) once ≥ 5 years of snapshots exist, or a total-return version of the target. Never re-test v1's
rules on the same data with flipped signs.
