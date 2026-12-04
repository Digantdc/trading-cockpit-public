# T-004 · Sector rotation & leaderboard — Development Document

**Code:** `pipeline/engine_rotation.py` (744 lines) → `web/data/rotation.json`
**Face:** Companies tab base rows (`TABS.rotation`) + the sector leaderboard
**Class:** tool · report · **Version:** v1

## Purpose and use

A top-down bridge between the Macro tab's sector-index heatmap and the single-name scanners: which
sector money is flowing into, and which names inside it are leading or lagging. Used as the Companies
tab's base row set, as orientation for the 25% momentum swing sleeve, and as the row set the 🌐
Countries board (T-003) is rebuilt from. It is never an entry rule.

## Business need

Relative strength had to work identically across 20 markets **without buying or plumbing a benchmark
index for each one**. Solving that by computing benchmarks from the constituents themselves is the
central design decision in the file.

## Data and inputs

`data/ohlcv.parquet` only — daily history already fetched from TradingView / IBKR — plus
`universe.csv` for sector, region and the liquidity floor. **Zero network calls**, so the board cannot
go stale independently of the price tape.

Two caveats that matter. Returns are computed from the price parquet with **no dividend add-back**, so
"total return" is a price return wherever the closes are unadjusted. And sector labels are a
correctness dependency: TradingView industry strings misfile roughly 85 names into the wrong GICS
sector, corrected by `sector_overrides.py` on every run — a misfiled name changes both its own rank
and its sector's median.

## Methodology

For every liquid company, compute total returns over **1W / 2W / 3W / 1M / 3M / 6M / YTD / 1Y**, then
rank each name against **both** its own sector median and its own region median. Publish:

* `rows[]` — one per liquid company, ordered region → sector → momentum;
* `sectors[]` — one per (region, sector): medians, breadth, advance/decline, leader and laggard;
* `regions{}` — per-region median return by timeframe, i.e. that market's own baseline.

Benchmarks are **constituent medians computed here**, which is why the file needs no external
benchmark plumbing and behaves identically in the US, India, Japan, Korea, Hong Kong, Taiwan and every
market added since. Liquidity floor roughly USD 300M, matching the universe build. Empty-slice
warnings are suppressed for tiny regions where a sector's 1Y column is all-NaN.

## Assumptions and limitations

The median constituent is a fair benchmark for its own sector and region. A name's sector label is
correct (enforced by `sector_overrides.py`). The parquet is complete enough that a median over a small
sector is meaningful.

Limitations: no dividends; **no forward-return evidence for any read on the face**; small regions can
produce a sector median over very few names, and the suppressed warning means a thin cell is not
visible as thin; the liquidity floor excludes microcaps entirely; rankings are within-snapshot and are
not comparable across days without re-reading the file.

## Testing done

Correctness only. Nightly `qa_checks.py`: **C1** (all covering datasets stamp the same session, ±1
trading day), **C6** (unit traps — the ~100× GBX pence check runs against this parquet, plus a
median-market-cap sanity band per market), **C12** (GICS-11 sector coverage per market and join
coverage into fundamentals and valuation). All pass on the 2026-09-01 full run.

The strongest available check is indirect: the country-board audit consumed `rotation.json` directly,
rebuilt the whole 20-market aggregation in Python from it, and reproduced the shipped numbers exactly
— which is good evidence that the row set is what it claims to be.

## Classification reasoning

* **T0 complex?** No — percentage changes over eight windows, medians by group, ranks against those
  medians, and counts for breadth.
* **T1 estimates an unknown — NO.** Every cell is a realised total return, or a rank of one against a
  median computed from the same rows. Nothing unobservable is solved for. First "no" ⇒ **tool**.
* **T2** no theory, no fitted parameter, no tuned threshold.
* **T3 changes a decision — yes**, weakly: it directs attention within the momentum sleeve.

**Verdict: `tool · report`.** `feeds: ["T-003"]` — the Countries board is rebuilt from these rows. Note
that had the file carried a *tuned* momentum threshold, rule (b) would make it a rule **model**; it
does not, and that is precisely why it stays a tool.

## Frequency and operations

Scored **daily**: `run_all.sh` 22:30 SGT (all markets), `run_close_refresh.sh` 06:15-09:15 SGT
settled-close ladder, `run_india_morning.sh` 12:00 SGT. Data refresh daily. **Retrain n/a** — no
estimation; the timeframe set and the liquidity floor are design choices revisited on a re-audit.
Revalidation 24 months.

## Change log

| Version | Date | Change |
|---|---|---|
| v1 | 2026-08-22 | Sector-rotation / relative-strength scanner: eight-window total returns ranked against own-sector and own-region medians, sector breadth and advance/decline, leader and laggard per cell, zero network calls |
| — | 2026-08-31 | Sector-axis overrides wired in (`sector_overrides.py`), correcting roughly 85 misfiled names on every run |
