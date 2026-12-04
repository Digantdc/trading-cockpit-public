# T-007 — IV history fetch · Development

**ID** T-007 · **Class** Tool · data · **Status** production · **Version** v1 (2026-08-14) · **Region** US
**Code** `pipeline/fetch_iv_history.py` → `data/iv_history.parquet` · **Owner** Digant

## 1. Purpose and use

Hold a **consistent daily 30-day implied-vol series per US underlying**, so the tab can compute a real IV rank
and percentile — and so any volatility rule can be measured at all.

Feeds `iv_rank` / `iv_pctile` on the Options tab, the whole panel behind the tag audit (**T-006**), the AR(1)
reversion and percentile cells in the lens suite (**M-006**), and the IV-percentile branches of the strategy
tags (**M-004**).

## 2. Business need

IV rank is the most-used number on any vol desk and the options tab did not have one. It shipped `rv_pctile`
(realised-vol percentile) as an honest stand-in, with a plan to accrue real IV history one daily snapshot at a
time. That plan could not get there: after six weeks it held **12 irregular snapshots** whose IV coverage swung
between 3 and 602 names, because each snapshot was a by-product of the 14-hour chain walk and inherited every
one of its failures.

## 3. Data and inputs

IB Gateway historical data only: `reqHistoricalData` with `whatToShow="OPTION_IMPLIED_VOLATILITY"`, daily bars,
up to 2 years per symbol. This is IBKR's daily **30-day model IV on the UNDERLYING**.

**Cost model:** historical data under the flat subscription — it consumes none of the ~100 streaming
market-data lines the chain walk fights over, needs no per-contract OPRA entitlement, and fires no
per-use-charged request.

## 4. Methodology

One request per underlying; the daily bar's close is stored as `iv` alongside `hv`, keyed on (`symbol`,
`date`), appended into a single parquet that **resumes rather than rebuilds**. No smoothing, no interpolation,
no forward-fill: a missing session stays missing.

## 5. How it was built

`pipeline/fetch_iv_history.py`, run from `run_options.sh` after the chain walk. Measured against the live
Gateway on 2026-08-14: **12/12 symbols, 0.84 s/symbol, no pacing violations**, 251 daily bars for `"1 Y"` and
501 for `"2 Y"`. A full 620-symbol backfill is ~9 minutes — against a 14.5-hour chain walk that produced 139
usable IVs.

## 6. Assumptions and limitations

Assumptions: IBKR's 30-day constant-maturity model IV is a stable, comparable definition across names and time
· a daily close of that series is the right granularity for a percentile and a 21-session forward study · an
append-only store is safe because the vendor never revises history.

Limits: **survivorship** — 621 names as of today, no delisted backfill, which is the bias that most flatters
short-vol research built on this store · **two years maximum**, so strict 252-session percentiles exist only
over the most recent portion and cannot be split into two full halves (this is what forces "one regime" onto
every options study here) · IV on the **underlying**, not on a contract, so every downstream vol-point number
is an upper bound · a wedged Gateway simply produces no new rows, and the store's max date is the only
detector.

## 7. Testing done

Correctness review only — no predictive test applies to a vendor time series. Store shape **312,967 × 4**
(`symbol`, `date`, `iv`, `hv`), **621 symbols**, date range **2024-08-14 → 2026-09-01**, 2.2 MB on disk, all
read against the live file; the documented throughput measurement was checked against the code's own note.

## 8. Classification reasoning (T0-T3)

**T0 already fails**: a vendor time series copied to disk with no transformation is simple, deterministic data
movement. It estimates nothing (T1 fails too) and assumes nothing beyond the vendor's own IV definition.
⇒ **Tool · data**, on every limb of the test. `review_as_model` false: it is Low materiality and Low
complexity, and its one consequential property (survivorship) is disclosed in the cards that consume it.

## 9. Frequency and operations

**Scoring** daily via the `run_options.sh` ladder, appended after the chain walk; the store resumes on rc=0 and
never restarts from scratch. **Data refresh** daily · **Retrain** n/a (no fitted parameters) ·
**Revalidation** 24m · **Monitoring** row and symbol counts per run plus the max date in the parquet — a stale
max date is the signal that the Gateway is wedged.

## 10. Change log

| Version | Date | Change |
|---|---|---|
| v1 | 2026-08-14 | Replaced the failed daily-snapshot accrual with a direct historical pull; measured 0.84 s/symbol with no pacing violations. |
