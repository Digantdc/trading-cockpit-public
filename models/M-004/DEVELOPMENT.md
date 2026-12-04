# M-004 — Options strategy tags (US + NSE) · Development

**ID** M-004 · **Class** Model · rule · **Status** production · **Version** v2 (2026-08-14)
**Code** `pipeline/engine_options.py` (thresholds + pure math) · applied by `pipeline/engine_options_ibkr.py` (US)
and `pipeline/engine_options_india.py` (NSE) · **Region** US + IN · **Owner** Digant

## 1. Purpose and use

Give every optionable name a one-word volatility stance each session — `long_premium`, `sell_premium`,
`pre_earnings_iv`, `avoid_illiquid`, else `neutral` — so the reader starts from *is premium worth buying or
selling here* rather than from a price target.

Read on the Options tab (Setup / Vol / Skew groups) and in watchlist columns. It is consumed indirectly by
M-005, which re-implements the same audited thresholds as its vol regime. It is **not** a sizing input, not a
direction call and not an entry trigger.

## 2. Business need

The 5% options sleeve trades near-the-money spreads and multi-leg structures out to 8-9 months. Premium
richness dominates that P&L. Before 2026-08-14 the tab shipped four thresholds that had been asserted and
never measured, which made it the least-evidenced tab on the dashboard by the project's own standard.

## 3. Data and inputs

| Source | Used for | Point-in-time caveats |
|---|---|---|
| IB Gateway chains, quotes, IV (US) — T-005 | `iv30`, term slope, skew, straddle price, sampled OI | OI is exchange EOD **and sampled**; live vs 15-min delayed depends on entitlement |
| `data/iv_history.parquet` — T-007 | `iv_rank`, `iv_pctile`, and the audit panel | 621 names in today's universe; **no delisted backfill** |
| TradingView anonymous NSE surface — T-005 | every NSE field | **no OI, no contract volume, no LTP** (null by design) |
| Dashboard OHLCV panel | `rv20`, `rv_pctile`, empirical move (`EMP_LOOKBACK` 756) | survivorship-biased: today's listings only |

All fields are as-of the session's snapshot; nothing is revised retroactively.

## 4. Methodology — the rule

`strategy_tag(row)` evaluates in **precedence order**; the first branch that fires wins.

1. `avoid_illiquid` — sampled `oi_total` < **5,000** OR `atm_spread_pct` > **12.0** (NSE: **8.0**)
2. `pre_earnings_iv` — `days_to_earnings` inside **[5, 21]**
3. `sell_premium` — `vrp` > `TH_SP_VRP` = **8.0** (the `rv_pctile` > `TH_SP_RVPCT` = 60 leg is **retired**, `None` on US, still **60.0** on NSE)
4. `long_premium` — `vrp` < `TH_LP_VRP` = **2.0** AND `straddle_edge` > `TH_LP_EDGE` = **1.05** AND the trend leg
5. `neutral` — everything else, **including every row with no IV at all**

Supporting constants: `NEAR_MIN_DTE` 21, `FAR_MIN_DTE` 55, `OI_MAX_DTE` 365, `OI_NEAR_DTE` 90,
`EMP_LOOKBACK` 756, `IV_LO`/`IV_HI` 3/300.

`vrp = iv30 − rv20` in vol points. The tag is therefore a statement about **implied versus future realised
volatility**, which is what makes it a model rather than a restatement of its inputs.

## 5. How it was built

- `pipeline/engine_options.py` holds the thresholds and the pure Phase-1 math (`realized_vol_series`,
  `emp_move_mean_pct`, `atm_iv_pct`, `straddle_stats`, `strategy_tag`, `METHOD`).
- `pipeline/engine_options_ibkr.py` imports that math **unchanged** and applies the tag to the IBKR rows →
  `web/data/options.json`.
- `pipeline/engine_options_india.py` keeps its **own copies** of the constants and has drifted: the retired
  RV-percentile leg is still live and the spread gate is 8% rather than 12%.
- v1 (2026-08-01) asserted all four tags. v2 (2026-08-14) re-cut them on the audit output (T-006):
  the `rv_pctile > 60` leg was retired in one line (`TH_SP_RVPCT = None`) with the revert path documented in-code.

## 6. Assumptions

1. `iv30` — a 30-day constant-maturity **model** IV on the underlying — stands in for the premium actually
   quoted on a contract. No strike, expiry, spread or roll is modelled.
2. `rv20` (20-session close-to-close) proxies delivered vol over the window the seller is short.
3. Sampled open interest represents full-chain liquidity.
4. An earnings date inside 5-21 sessions distorts IV enough to suspend the vol read, regardless of whether an
   IV was observed.
5. The same rule transfers to NSE, where none of it has been measured.

## 7. Limitations

- **3,407 of 4,021 US rows carry no IV** and fall through to `neutral`; the tag cannot distinguish
  "assessed as neutral" from "no chain".
- **82 of 91 `pre_earnings_iv` tags sit on rows with no IV** — the branch needs only an earnings date, so it
  names an IV condition it never observed.
- `oi_total` is populated on **127** rows, so the OI half of `avoid_illiquid` effectively never fires; most
  `avoid_illiquid` tags come from the spread gate.
- `avoid_illiquid` is **not auditable at all** and `long_premium` only partly — spread, straddle price and OI
  are unobservable historically because no chain history is stored.
- The NSE fork runs the **pre-audit** rule on a market with no OI and no measurement of any kind.
- The audit behind the thresholds is ~11 months, one vol regime, no train/test split.

## 8. Testing done

`pipeline/engine_options_audit.py` (T-006) scores each leg as conditional mean `vol_pnl` minus the
unconditional baseline, where `vol_pnl = iv30(t) − realised vol(t+1..t+21)` in vol points, with a 21-day
moving-block bootstrap **clustered by date** (2,000 reps). Published run
(`web/data/options_audit.json`, as_of 2026-07-31): **141,296 symbol-days / 604 names**, baseline **+1.33**.

| Leg | n | Edge vs baseline | 95% CI | Verdict |
|---|---:|---:|---|---|
| `sell_premium` both legs (VRP>8 & RV%ile>60) | 6,662 | +2.69 | [+0.26, +4.49] | EDGE |
| leg: VRP > 8 alone | 38,147 | **+1.27** | [+0.54, +2.07] | EDGE |
| leg: RV %ile > 60 alone | 68,056 | **+0.01** | [−0.63, +0.66] | none → **retired** |
| `long_premium` vol leg (VRP < 2) | 61,308 | +0.72 | [+0.35, +1.11] | EDGE (partial) |
| IV %ile ≤ 10 (buy) | 7,516 | +2.76 | [+1.57, +4.53] | EDGE |
| IV %ile ≥ 90 (sell) | 27,381 | +1.79 | [+0.19, +2.98] | EDGE |
| IV rank ≥ 80 (desk default) | 10,616 | +0.68 | [−2.80, +4.08] | none |

Independent replication on a wider panel (`valuation-models/OPTION_LENSES_VALIDATION.md`, 297,173 symbol-days,
chronological split at 2025-08-23): `VRP>8 sell` keeps edge on the **test half** at **+1.50 [+0.83, +2.40]`.

## 9. Performance (live feed, as_of 2026-08-31)

| Metric | Value |
|---|---|
| US tag mix (of 614 IV-bearing rows) | 46 `sell_premium` · 4 `long_premium` · 80 `avoid_illiquid` · 91 `pre_earnings_iv` · 3,800 `neutral` (of 4,021) |
| NSE tag mix (208 rows) | 25 `long_premium` · 6 `avoid_illiquid` · 0 `sell_premium` · 177 `neutral` |
| Best-supported leg | `VRP > 8` sell, +1.27 full sample / +1.50 test half |

## 10. Classification reasoning (T0-T3)

| Test | Result | Why |
|---|---|---|
| **T0 complex** | pass | A five-branch precedence rule over estimated volatility quantities from two pipelines — not simple arithmetic, not a fixed deterministic restatement of an input. |
| **T1 estimates unknown** | pass | The tag asserts implied vol against **future** realised vol. That is an unobservable at decision time, not a restatement. |
| **T2 theory / fitted** | pass | Thresholds are fitted parameters: they were **tuned and retired on a backtest** (rule (b) of the classification policy). |
| **T3 decision use** | pass | The tag steers premium-buying vs premium-selling on the 5% sleeve and feeds M-005's vol regime. |

⇒ **Model · rule**. `review_as_model` is not needed (it is already a model). Feeds M-005.

## 11. Frequency and operations

- **Scoring: daily.** US via `run_options.sh` — a launchd ladder at 21:35/22:05/22:35/23:35/00:35/01:35/02:35/
  03:35/04:35/05:05 SGT behind an NY-clock phase gate and a lock. NSE via `run_india_morning.sh` at 12:00 SGT,
  pulled after the 15:30 IST close so the delayed feed resolves to settled EOD.
- **Data refresh: daily** (chains, IV history, OHLCV).
- **Retrain: semi-annual** in the governance sense — there are no fitted parameters other than the thresholds,
  so a "retrain" is a re-run of T-006 on extended IV history followed by re-tuning or retiring legs. Last done
  2026-08-14.
- **Revalidation: 12m. Monitoring:** monthly tag mix and IV coverage; re-run the audit when the IV history
  extends past one vol regime.

## 12. Change log

| Version | Date | Change |
|---|---|---|
| v1 | 2026-08-01 | Four asserted tags, no measurement behind any threshold. |
| v2 | 2026-08-14 | T-006 measured the vol legs on 2y of IV history. `RV %ile > 60` retired (`TH_SP_RVPCT = None`); IV-percentile columns starred; revert path documented in-code. NSE **not** updated. |
