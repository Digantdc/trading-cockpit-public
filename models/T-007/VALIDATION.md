# T-007 — IV history fetch · Correctness review

**Date** 2026-09-03 · **Reviewer** Internal model-risk review (desk lane O1)
**Status — n/a (tool): reviewed for correctness, not validated for predictive use.**
A vendor time series copied to disk has no forward outcome to score.

## Scope and evidence

`pipeline/fetch_iv_history.py` and the live store `data/iv_history.parquet` — 312,967 rows × 4 columns
(`symbol`, `date`, `iv`, `hv`), 621 symbols, 2024-08-14 → 2026-09-01, 2.2 MB — read against the code and
against the throughput measurement documented in the module header.

**It does exactly one thing correctly and cheaply**, and it replaced a snapshot-accrual plan that had produced
12 irregular files in six weeks. No transformation, no interpolation, no forward-fill; missing sessions stay
missing, which is the right choice for a percentile input.

## Findings

**Medium — survivorship is the single most consequential property of this store**, because every short-vol
result on the dashboard is computed on it: 621 names as of today, nothing delisted since 2024-08 backfilled.
It is disclosed in T-006 and M-006 but appears nowhere in the parquet or on any UI surface.

**Low — the two-year ceiling is what forces "one regime" onto every options study built on it.** A one-off
longer pull, if the vendor allows it, would change what M-006's pre-registered grid can claim.

**Low — no integrity check on the store.** Nothing asserts that a symbol's series is monotonic in date or free
of duplicate rows after a resume.

**Low — the store's max date is the de facto staleness detector** (currently 2026-09-01) and is not surfaced
on the freshness banner alongside the tabs it feeds.

## Reliance

**May rely on** the store as a consistent daily 30-day IV series for the names it holds, and on missing values
meaning "not observed".
**May not rely on** it as a survivorship-free panel, as a source of contract-level (strike/expiry) IV, or for
any window longer than two years.

## Next review trigger

A longer history becoming available, an integrity check being added, a change of vendor field, or 24 months.
