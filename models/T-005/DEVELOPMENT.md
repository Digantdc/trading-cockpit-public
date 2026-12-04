# T-005 — Options chain / IV / OI pipeline (IBKR + NSE) · Development

**ID** T-005 · **Class** Tool · data · **Status** production · **Version** v1 (2026-08-14) · **Region** US + IN
**Code** `pipeline/engine_options_ibkr.py` (US) · `pipeline/engine_options_india.py` (NSE) ·
shared pure math in `pipeline/engine_options.py`
**Outputs** `web/data/options.json` · `web/data/oi.json` · `web/data/options_india.json` · **Owner** Digant

## 1. Purpose and use

Produce **one options row per name per session** — chain-derived IV, term slope, skew, straddle economics,
empirical move and whatever liquidity can be observed — as the single upstream snapshot every options model on
the dashboard reads. Displayed directly on the Options and OI tabs; consumed by **M-004, M-005, M-006, M-007,
M-009 and M-010**.

## 2. Data and inputs

**US.** IB Gateway `127.0.0.1:4001` via `ib_async`, `clientId` 12 (workers 20+i). Market data **type 1** (live
OPRA when entitled) else **type 3** (15-min delayed); underlying spot from the delayed stock snapshot. IBKR
open interest is **exchange end-of-day**.

**India.** Two anonymous TradingView channels: the symbol page's embedded `optionsInfo` block (expiries, lot
size, exercise style) and `scanner.tradingview.com/options/scan2` (bid/ask, IV, `bid_iv`/`ask_iv`, greeks,
`theoPrice`). Entitlement is 15-min-delayed NSE_DLY, pulled after the 15:30 IST close so it resolves to settled
EOD.

**Both.** Underlying OHLCV from the dashboard panel (`EMP_LOOKBACK` 756 sessions) — survivorship-biased to
today's listings.

## 3. Methodology

Per name: choose a near expiry (`NEAR_MIN_DTE` 21; India `NEAR_TARGET_DTE` 30 with `MIN_NEAR_DTE` 7) and a far
expiry (`FAR_MIN_DTE` 55; India `FAR_TARGET_DTE` 75 / `FAR_MIN_DTE` 50), read the ATM strikes and compute
`atm_iv_pct`, term slope (India clipped at `|TERM_SLOPE_MAX|` 15 to drop stale far-month artifacts),
`skew_pct`, `skew_delta_pct`, `call_wing_pct`, `straddle_stats`, `gamma_profile` and the empirical move.
IV is accepted only inside `IV_LO`/`IV_HI` **3-300**; India additionally requires the `bid_iv`/`ask_iv` mid
within `IV_QUOTE_MAX_SPREAD` 0.20 and within `IV_QUOTE_MAX_DEV` 0.10 of TradingView's own `iv`, with the ATM
read inside `ATM_BAND` ±15% of spot. OI books span `OI_MAX_DTE` 365 / `OI_NEAR_DTE` 90.

**Sampling (US).** IBKR has no bulk-chain endpoint, so per expiry the engine requests the strikes nearest spot
plus round-number strikes in a band around spot (where OI walls sit). **`oi_total`, `opt_vol` and `pc_ratio`
are sums over sampled contracts and undercount full-chain totals**; `max_pain` built on them is demoted to ⚠.

## 4. How it was built

`engine_options.py` holds the thresholds and the pure Phase-1 math; `engine_options_ibkr.py` imports it
**unchanged** and drives the Gateway walk (`BATCH` 75 concurrent market-data lines, `CKPT_EVERY` 10,
FULL/LEAN/FAST strike budgets with `LEAN_AFTER_MIN` 85 projected minutes triggering lean mode,
`SECDEF_TIMEOUT` 8s × `SECDEF_TRIES` 2, `SECDEF_ABORT_STREAK` 25 aborting a dead Gateway, `DEAD_ERRORS`
ignored per contract, `oi_snapshot.json` carrying the last full run's OI), resumable from
`data/options_ibkr_checkpoint.json`. `engine_options_india.py` caches F&O metadata (`META_MAX_AGE_DAYS` 6,
`META_MAX_DTE` 120, `STRIKE_BAND` 0.30) and pulls chains in `SCAN_CHUNK` 25 underlyings per POST with
`SCAN_PAUSE` 0.30s, banking raw chains in `data/india_options_chains/` and a daily IV snapshot in
`data/options_history_india/`.

**Governance note.** `gex_1pct_musd`, `gex_regime`, `gamma_flip` and `gamma_peak_strike` are computed in this
file but are **governed under M-010** — the dealer-sign assumption is not this tool's claim.

## 5. Assumptions and limitations

Sampled strikes represent where OI sits · a 30-day model IV stands in for a thin chain's ATM IV · NSE data
pulled post-15:30 IST is settled EOD · the last full OI snapshot is a fair carry-forward.

Limits: OI sampled and present on **127** of 4,021 US rows · NSE has **no OI, contract volume or LTP** (null by
design, a frozen vendor finding) · IV on **614** of 4,021 US rows, a coverage ceiling every downstream model
inherits · live vs delayed quotes change the ATM spread the gates read · a **wedged Gateway reports healthy**
while contract lookups hang, and only a restart clears it · **no historical chain is stored**, so spread,
straddle price and OI cannot be reconstructed for a past date.

## 6. Testing done

Correctness review only, appropriate for a data tool: schema lockstep between the two engines (India emits the
US schema so `app.js` merges them), live-feed row and coverage counts, and each engine's `method` string
checked against its code. No predictive test — there is nothing here to predict.

## 7. Performance (live feed, as_of 2026-08-31)

| Output | Rows | Notes |
|---|---:|---|
| `web/data/options.json` | 4,021 | 614 with `iv30`, 127 with `oi_total` |
| `web/data/oi.json` | 1,227 | sampled books |
| `web/data/options_india.json` | 208 | 0 with OI, volume or LTP |

## 8. Classification reasoning (T0-T3)

T0 passes (a resumable two-vendor walk with a sampling scheme is not simple arithmetic), but **T1 fails**:
every published field is a market-observed quantity — a quote, an IV, an open interest — or a deterministic
formula over one. Nothing here estimates an unknown. The first "no" stops the test ⇒ **Tool · data**. The
fields that *do* estimate something (tags, gamma sign) are carded separately as M-004 and M-010.
`review_as_model` is **false**, but see the T-005 validation note on sampled OI as a downstream hard gate.

## 9. Frequency and operations

**US:** `run_options.sh`, launchd ladder 21:35 / 22:05 / 22:35 / 23:35 / 00:35 / 01:35 / 02:35 / 03:35 / 04:35 /
05:05 SGT behind an NY-clock phase gate (DST-proof) and a lock, with escalating alerts.
**India:** `run_india_morning.sh` 12:00 SGT. **Data refresh** daily · **Retrain** n/a (no fitted parameters) ·
**Revalidation** 24m · **Monitoring** per-run coverage prints plus the dashboard freshness banner; the Gateway
wedge alert is the real operational control.

## 10. Change log

| Version | Date | Change |
|---|---|---|
| v1 | 2026-08-14 | IBKR replaced the retired yfinance engine as the US source, keeping the identical output schema and importing the same pure math; the India engine emits the same schema so the two grids merge. |
