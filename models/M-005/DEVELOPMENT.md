# M-005 — Options Picks structure selector · Development

**ID** M-005 · **Class** Model · rule · **Status** production (structures unvalidated) · **Version** v1 (2026-08-14)
**Code** `pipeline/engine_options_picks.py` → `web/data/options_picks.json` (+ append-only
`data/options_picks_log.json`) · **Region** US · **Owner** Digant

## 1. Purpose and use

Not *which stock* — **which option**. Given a name whose volatility is cheap or rich, choose the structure, the
expiry and the strikes that express the view, and price them.

Up to **six live proposals per session** on the Options Picks tab, one per sector, with a 10-session per-name
cooldown. Every pick is reviewed and hand-placed; nothing is auto-executed and no size is implied.

## 2. Business need

The same bullish view is a long call when vol is cheap and a bull put spread when vol is rich, and getting
that backwards costs more than picking the wrong name. Nothing else on the dashboard chooses a structure, and
the ad-hoc alternative left no record to score.

## 3. Data and inputs

| Source | Used for | Caveats |
|---|---|---|
| `web/data/options.json` (T-005 + M-004) | `iv30`, `iv_pctile`, `iv_rank`, `vrp`, `straddle_edge`, `atm_spread_pct`, `oi_total`, `days_to_earnings`, `earnings_inside` | IV on 614 of 4,021 rows; OI **sampled** and present on 127 |
| `web/data/oi.json` (M-010) | `gamma_peak_strike` for strike snapping, `gex_regime` | dealer sign is an **assumption**, not a measurement |
| `web/data/options_wings.json` (M-007) | `wing_edge`, `call_wing` | a pricing **diagnostic**; the adjustments built on it are unmeasured |
| Live chain quotes (T-005) | leg pricing; `px_src` records quote vs theo | theo = Black-Scholes whenever no book exists |

## 4. Methodology — the six-step cascade

1. **Gates.** `oi_total` ≥ `MIN_OI` **5,000**; `atm_spread_pct` ≤ `MAX_SPREAD` **12.0**; ≥ `MIN_VAL` **$10M/day**;
   an expiry inside `MIN_DTE`..`MAX_DTE` = **14-70**.
2. **Vol regime.** *cheap* if `iv_pctile` ≤ `CHEAP_PCTILE` **10** or `vrp` < `CHEAP_VRP` **2**; *rich* if
   `iv_pctile` ≥ `RICH_PCTILE` **90** or `vrp` > `RICH_VRP` **8**. These lines are inherited from the T-006 audit.
3. **Direction lean.** close vs SMA50 / SMA200 → bull / neutral / bear. **Explicitly not measured.**
4. **Structure.** regime × direction → one of `long_call`, `long_straddle` (needs `straddle_edge` > 1),
   `bull_call_spread`, `bull_put_spread`, `iron_condor`, `bear_call_spread`, `long_put`.
   Adjustments: `wing_edge` > 1.3 downgrades a spread to an outright; < 0.8 upgrades an outright to a spread;
   a positive `call_wing` favours spreads. All three are reasoning, not measurement.
5. **Strikes.** delta-targeted via `strike_at_delta()`, then snapped to `gamma_peak_strike` where one exists.
6. **Pricing.** `leg_quote()` uses the real bid/ask when a book exists, else Black-Scholes theo;
   `px_src` records which. Cost, breakeven, max profit/loss and R:R follow.

Portfolio rules: **one name per sector**, **10-session cooldown** per name, ranked by `conviction()`.
`score_forward()` / `scoreboard()` re-mark existing picks at expiry intrinsic without opening new ones.

## 5. How it was built

`pipeline/engine_options_picks.py` (`bs_price`, `bs_delta`, `strike_at_delta`, `leg_quote`, `build_structure`,
`conviction`, `score_forward`, `scoreboard`) → `web/data/options_picks.json`, with an append-only history in
`data/options_picks_log.json`. `models/M-005/export_outputs.py` re-ranks the live feed with an independent
implementation of `conviction()` and writes `outputs.csv` + `outputs_meta.json` for the platform.

## 6. Assumptions

1. The vol regime, not the direction, is the first-order driver of an option P&L — so a measured regime with
   an unmeasured direction is still worth trading.
2. Trend descriptors carry some directional information even though they were not measured on this panel.
3. A structure template is the right expression of a given regime × direction pair.
4. `gamma_peak_strike` marks a level worth snapping to (M-010's sign assumption travels with it).
5. Black-Scholes theo is an acceptable stand-in for a missing quote.

## 7. Limitations

- **No structure has been tested against forward P&L.** The mapping from regime × direction to template is
  judgement.
- Direction is explicitly unmeasured and it selects half the table (bull vs neutral vs bear).
- Wing and gamma adjustments are Tier B: sound reasoning, no measurement.
- Cost, breakeven and R:R inherit Black-Scholes theo whenever `px_src` says `theo`.
- **R:R is reported as a consequence and never ranks**: sorting spreads by payout would surface the widest,
  least likely trades.
- `straddle_edge` is null on many rows, which silently blocks `long_straddle`; `atm_spread_pct` is null on most.
- The feed carries more than one vintage, so a symbol can appear twice with different structures.

## 8. Testing done

**Structure level: none.** The vol-regime legs are inherited from `pipeline/engine_options_audit.py` (T-006),
published run `web/data/options_audit.json` as_of 2026-07-31 — 141,296 symbol-days, 604 names,
baseline **+1.33** vol pts, date-clustered 21-day block bootstrap:

| Leg used by step 2 | Edge | 95% CI |
|---|---:|---|
| `iv_pctile ≤ 10` buy premium | +2.76 | [+1.57, +4.53] |
| `vrp > 8` sell premium | +1.27 | [+0.54, +2.07] |
| `vrp < 2` buy premium | +0.72 | [+0.35, +1.11] |

(`OPTIONS_ASSESSMENT.md` quotes an earlier, smaller run of the same harness — 134,604 symbol-days, baseline
+1.09, +2.57 / +1.18 / +0.71 — same signs, overlapping CIs.)

Everything downstream of the regime is **tracked**, not tested: `score_forward()` marks each pick at expiry
intrinsic into the tab's own scoreboard.

## 9. Performance (live feed, as_of 2026-08-31)

| Metric | Value |
|---|---|
| Structures tested against forward P&L | **0 of 7** |
| Scoreboard, matured picks | n = 6 · hit rate 33.3% · median P&L −62 · median −77.2% of risk |
| Live picks in the feed | 12 across two vintages |
| Vol-regime legs (inherited) | +0.72 to +2.76 vol pts over baseline |

Six matured picks is far too small to read as a result; it is a tracking start, not evidence.

## 10. Classification reasoning (T0-T3)

| Test | Result | Why |
|---|---|---|
| **T0 complex** | pass | A six-stage cascade with ~a dozen thresholds, seven templates, delta-targeted strike solving and Black-Scholes pricing — not arithmetic, not a fixed lookup. |
| **T1 estimates unknown** | pass | It asserts which structure will pay given uncertain future vol and direction — both unobservable at decision time. |
| **T2 theory / fitted** | pass | Its vol thresholds are **audit-fitted** (rule (b)); its structure map is an untested theory about how regimes map to payoffs. |
| **T3 decision use** | pass | It names the trade: structure, strikes, expiry and price. |

⇒ **Model · rule**. Feeds nothing downstream; it is the terminal decision layer of the options stack.

## 11. Frequency and operations

- **Scoring: daily.** `run_options.sh` phase-gated ladder 21:35-05:05 SGT, plus a kickstart from every
  `run_picks.sh` rung — 16 attempts per US session. `--score` re-marks existing picks without opening new ones.
- **Data refresh: daily. Retrain: n/a** — no fitted parameters here; the vol thresholds are inherited from
  M-004/T-006 and change only when that audit is re-run.
- **Revalidation: 12m. Monitoring:** the tab's own forward scoreboard (hit rate, median P&L at expiry
  intrinsic, by structure), re-read at ≥30 matured picks.

## 12. Platform outputs

`models/M-005/export_outputs.py` (cwd = dashboard root) reads `web/data/options_picks.json` and writes
`outputs.csv` (12 rows on the current feed), ranked by `conviction`, with `screen = true` for every live
proposal — the gates, the one-per-sector rule and the cooldown **are** the screen. **The platform tracks the
UNDERLYING symbol's forward price; the structure's own P&L is not tracked there.** Read the ranked list as the
trade list, and read structure performance only from the tab's own scoreboard.

## 13. Change log

| Version | Date | Change |
|---|---|---|
| v1 | 2026-08-14 | Shipped with the audit's thresholds, the seven-structure table, wing and gamma adjustments, one-per-sector, a 10-session cooldown and an append-only log. |
