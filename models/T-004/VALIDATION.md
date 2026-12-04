# T-004 · Sector rotation & leaderboard — Correctness Review

**Status:** `n/a` — a tool. Reviewed for correctness, **not validated for predictive use**. No
rotation read has a measured forward base rate, and none is claimed on the face. ·
**Review date:** 2026-08-31 · **Reviewer:** internal

## Scope

`pipeline/engine_rotation.py`: the eight return windows, the own-sector and own-region median
benchmarks, the sector breadth and advance/decline counts, and the liquidity floor. Out of scope: the
Companies tab rendering, and the country roll-up built on these rows (T-003).

## Evidence reviewed

`SIGNALS_ASSESSMENT.md` (the platform-wide finding on in-sample tables), `DATA_CONSISTENCY_FINDINGS.md`
(qa_checks C1 / C6 / C12), `COUNTRY_METRICS_AUDIT.md` (which consumed `rotation.json` directly), and a
code read of the file.

## Findings

**MEDIUM — no forward-return test exists for any rotation or relative-strength read.** The
platform-wide finding is that several tabs ship in-sample pool rates dressed as validation; this
file's own method strings do not make that mistake, but any tooltip implying that a rotation read
*predicts* would be asserting something nothing supports. *What would close it:* a pre-registered
forward test of sector-median relative strength against a matched control, on the same panel the Picks
screen uses.

**MEDIUM — sector labelling is a correctness dependency, not a cosmetic one.** TradingView industry
strings misfile roughly 85 names into the wrong GICS sector; `sector_overrides.py` corrects them on
every run. A misfiled name changes its own rank **and** its sector's median, so a lapse in the
overrides is a silent data error that propagates into the leaderboard and into T-003.

**LOW — no dividend add-back.** Returns come from the price parquet, so "total return" is a price
return wherever closes are unadjusted; cross-market comparisons of dividend-heavy sectors are biased
low.

**LOW — thin cells are invisible.** Tiny regions can produce a sector median over very few
constituents, and the empty-slice warnings are suppressed to keep the cron log clean, so a thin cell
does not announce itself on the face.

**LOW — floor alignment.** The roughly USD 300M liquidity floor must stay aligned with the universe's
own per-market floor. The same failure mode left 48 Singapore names on this board with empty
fundamentals in 2026-08.

## What the review confirmed as correct

Benchmarks are constituent medians computed in-file, so the engine needs no external benchmark feed
and behaves identically in every market — the design choice that makes 20-market coverage possible at
all. Zero network calls, so the board cannot go stale independently of the price tape. `qa_checks`
C1 / C6 / C12 pass on the 2026-09-01 full run. And indirectly but strongly: the country-board audit
rebuilt the entire 20-market aggregation in Python from `rotation.json` and reproduced the shipped
board exactly, which is the best available evidence that these rows are what they claim to be.

## Rating and reliance

**Rating: FIT FOR PURPOSE (tool) — descriptive use only.** CAN rely on the return windows, the
own-sector and own-region ranks, breadth and advance/decline as an accurate description of what has
already happened, and on `rotation.json` as the base row set other faces join to. CANNOT rely on any
rotation read as a forward signal, on a sector median from a thin cell, or on cross-market comparisons
of dividend-heavy sectors.

## Next-review triggers

A momentum threshold is tuned on data and shipped as a rule (that would reclassify the file as a rule
**model** under rule (b), not a tool); the timeframe set or the liquidity floor changes; a forward
test is run; the sector-override list stops being applied; or `qa_checks` C1 / C6 / C12 fails for this
dataset on two consecutive nights.
