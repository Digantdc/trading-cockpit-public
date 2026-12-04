# M-028 Country Relative-Return Ranker — validation report v1 (2026-10-19)

**Rating: NOT FIT.** None of the pre-registered rules beats 12-1 momentum. The lowest BH q is 0.565 against a
required 0.10. Momentum itself fails the display bar: walk-forward t is −0.10 at h63 and −0.46 at h126, against a
required ≥ 2.0. Reliance is none. The shadow ranking is descriptive and kept only for forward tracking.

As performed:
- A self-validation pass across seven lanes, in a separate step after the build.
- An independent replication of the headline baseline. It ran in a separate session that wrote its own code (two
  implementations), read the raw parquets and imported nothing from `models/M-028/code/`.
- Evidence files: SPEC.md, experiments.log E000–E006, artifacts/results_final.json, docs/RESULTS_M-028_v1.md.

## Lanes
1. **Conceptual soundness.**
   - The target is the rank of each market's USD return minus the world return over 63/126 sessions. That matches the
     decision (lean toward or away for a quarter to a half-year).
   - Monthly rebalancing with overlapping labels is handled by date-clustered inference.
   - The candidate signals (time-series/cross-sectional momentum, carry, real rates, curve slope, terms of trade) are
     the standard ones for country allocation.
   - Gap: valuation relative to each market's own history, the best-documented country predictor, could not be
     tested. The platform holds valuation snapshots only from 2026-08-22 (V-4).
2. **Data.**
   - Point-in-time rules are designed in, not audited in:
     - Features use closes ≤ t−21 (momentum) or ≤ t−1 (yields).
     - Policy rates are taken strictly before t; CPI is lagged 45 days and terms of trade 75 days.
     - Staleness is capped at 14 days.
   - Composite choices follow the frozen preference rule, and each is flagged in panel.meta.json.
   - QC: no unexplained month-end spike. FX legs show 0 bad days against engine_fx. ETF bars are split-adjusted only,
     so they are price returns. Two rows were traced by hand.
   - Residual issues:
     - ECONOMICS series are revised values, not vintages (A4).
     - The target is price-only (V-3).
     - The euro FX leg (FX_IDC:EURUSD) starts 2003-09, so the euro markets enter in 2004-09.
3. **Implementation.**
   - Independent replication of B1's mean IC, PASS at a stated tolerance of 0.01:
     | Window | h | Replicated | Developer |
     |---|---|---|---|
     | Walk-forward | 63 | −0.0047 | −0.005 |
     | Walk-forward | 126 | −0.0265 | −0.026 |
     | Hold-out | 63 | +0.0242 | +0.024 |
     | Hold-out | 126 | +0.0503 | +0.050 |
   - The largest difference is 0.0005. Date counts are identical (120/120/30/27), and the UK 2017-06-30 momentum
     value matches exactly.
   - Leakage canaries:
     - Score = realised y gives IC +1.000 and score = −y gives −1.000, so the alignment is correct.
     - The previous quarter's return gives +0.029, plausible for weak continuation.
   - 37 unit tests pass.
   - A post-read robustness edit to panel.py was checked: the rebuilt panel is identical (max |Δ| 0 on every column).
4. **Performance.**
   - Every rule is null in every window:
     - Walk-forward 2014–23: 120 dates.
     - Hold-out 2024–26: 30 dates (h63) and 27 (h126).
     - Supplementary 2004–23, never for adoption: 232 dates, covering 2008 and 2011–12.
   - Yearly ICs flip sign without persistence (B1 h63 ranges from −0.23 to +0.22).
   - Hold-out B1 is mildly positive (+0.024 and +0.050). With 27–30 overlapping dates that is well inside noise
     (naive t +0.5 and +0.9).
5. **Calibration.** Not measurable: the output is rank-only and no level or probability is claimed. Tercile means
   are flat. For B1 at h63 the top third averages −0.0077, the middle −0.0061 and the bottom −0.0058.
6. **Robustness.**
   - As-of cut-off: 10, 14, 21 and 30 days, or no cut-off, give identical B1 ICs to 5 decimals; 7 days moves them by
     ≤ 0.0022 (replication).
   - Both horizons are null.
   - The 6-1 momentum sensitivity (V5) is null.
   - V4's ridge alpha varied from 0.1 to 100 across refits with no effect on the conclusion.
   - Momentum and carry ICs keep their (near-zero) level with and without 2008 and 2011–12 in the window.
7. **Governance.**
   - SPEC frozen before any data was pulled (sha in E000).
   - Every run is logged before it executes.
   - Trial count: 5 variants × 2 horizons, tested against B1 with BH correction, plus 3 baselines. Nothing else was
     compared.
   - The hold-out was read once (E005).
   - The NOT FIT result writes no web/data file, and the runner enforces this. Tests cover it, and `--check` flags a
     web file written below FIT WITH CONDITIONS.
   - The card, development document and monitoring are in place. Tier 3, materiality Low.

## Findings
| ID | Severity | Finding | Owner | Due / status |
|---|---|---|---|---|
| V-1 | High | No rule beats 12-1 momentum, and momentum has no out-of-sample edge (WF IC −0.005 / −0.026) | Digant | Accepted: model NOT used; shadow only |
| V-2 | Medium | Low power: s.e. 0.045 / 0.057 means minimum detectable IC ≈ 0.11 / 0.14 (80 %, one-sided 5 %); the adoption bar of +0.03 is undetectable | Digant | Forward ledger review 2028-10 |
| V-3 | Medium | Price-return target; dividend-yield gaps of ~1–4 %/y across markets and issuance are ignored. Fair for the race, wrong for total-return levels | Digant | v2: total-return composites or a yield adjustment |
| V-4 | Medium | Valuation vs own history (the documented country signal) is untestable: snapshots only since 2026-08-22 | Digant | v2 once ≥ 5 y of snapshots exist |
| V-5 | Low | Real-rate IC is negative in both sub-periods (t −1.4 / −1.5), opposite to the pre-registered + sign; not flipped | Digant | Any v2 pre-registers the sign and is judged forward only |
| V-6 | Low | Live-tail chain-links are tested only synthetically; the first real use is when the static deep pull ages | Digant | Check `live_tails` in the shadow file after the next nightly refresh |
| V-7 | Low (platform) | Euro members' ECONOMICS:xxINTR stop at 2025-09-11, so the Countries board's euro policy rate is 13 months old (M-028 uses EUINTR) | main session | Shared engine; not edited |
| V-8 | Low (platform) | world_cap.json Italy per_usd 1.0 (fetch_world_cap.py `or 1.0` fallback) → Italy cap ~11 % low; affects only the level of y | main session | Shared fetcher; not edited |

## Reliance
- May use: the record as evidence that simple momentum, carry and macro ranks of the 22 composites carried no
  measurable 3–6 month relative-return information from 2004 to 2023; the shadow ledger for forward tracking.
- Must not: display or act on the shadow ranking as a forecast; claim a country-rotation edge from any variant; flip
  the real-rate sign and re-test on the same data.
- Re-open: only through a v2 SPEC, triggered by the forward scoreboard (IC ≥ 0.10 with t ≥ 2 after ≥ 24 matured
  month-ends) or a new input class (valuation history, total-return composites).
