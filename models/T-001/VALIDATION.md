# T-001 · Fundamentals pipeline & composites — Correctness Review

## 2026-10-26 — dated correctness review (`review_as_model = true`, owner decision D-002)

**Status:** `reviewed` · **Rating:** FIT FOR PURPOSE — WITH CONDITIONS · **Tier:** 3 (base High because it
feeds M-002, M-003 and M-011; Medium after the policy-1.5 structural discount, D-001) · **Next review:**
2028-10-26 (24 months), first quarterly QA-record check 2027-01-26.

**Evidence:** the nightly QA record `web/data/qa_report.json` as_of 2026-10-23 (generated 2026-10-24 17:21
SGT) and a re-measure of `web/data/fundamentals.json` (15,632 rows, 22 markets, as_of 2026-10-23).

| Check | Result on the 2026-10-23 report |
|---|---|
| C2 file envelopes | OK — 29/29 |
| C3 null-rate drift | AMBER — fundamentals.json: 6 column-market rises, all Finland (surprise / rev_surp / eps_surp 10%→17%, payout 4%→11%) |
| C5 keys / symbol drift | OK — 24/24 |
| C6 unit traps | OK — 45/45 |
| C7 percentile sanity | OK — 7/7; 0 percentile cells outside 0–100 on the tape |
| C12 sector axis | AMBER — 943 of 1,117 India rows on rotation.json are not GICS-11; 23 market checks OK |

Changes since 2026-09-01: the SEC-family finding is **closed** — `qa_checks.py` now runs every night as
the publish gate in `run_all.sh` and `run_close_refresh.sh`. Rows with no revenue growth (5% default
downstream, unflagged) re-measured at 481 of 15,632 (3.1%; 405 on 2026-09-01). No point-in-time history
remains the binding limit. Conditions (card `validation.conditions`): C1 explain or clear the Finland C3
AMBER and C2 map or document India's non-GICS sector strings, both owner Digant, due 2027-01-26; C3
quarterly QA-record check and C4 market-addition re-check, standing.

---

## 2026-09-01 — first review (`review_as_model = false`)

**Status:** `n/a` — a tool. Reviewed for correctness, **not validated for predictive use**, because it
makes no prediction. · **Review date:** 2026-09-01 · **Reviewer:** internal

## Scope

The scanner pull, the TTM/FY fallback ladder, the joins to `universe.csv`, `roic_net`, the percentile
pools and the six blended composites in `pipeline/fetch_fundamentals.py`. Out of scope: the
per-market assumption table (T-002) and every model that consumes the tape.

## Evidence reviewed

`FUNDAMENTALS_ASSESSMENT.md` (design and the border failures), `DATA_CONSISTENCY_FINDINGS.md`
(the 13-check suite and its full-run results), `pipeline/qa_checks.py` + `web/data/qa_report.json`,
and a code read of the fallback ladder, `roic_net`, `pct_ranks` and `composites`.

## Findings

**MEDIUM — no point-in-time history.** Every field is today's snapshot. This is the binding
constraint on validating M-002 and M-011: neither can be backtested without a panel that does not
exist yet. *What would close it:* the accumulating history files, or a rebuilt point-in-time panel.

**MEDIUM — the SEC-derived family went dark for a week unnoticed.** `cod_marg`, `cod_spread`,
`debt_raised_pct`, `sbc_rev` and `fcf_sbc_yield` were 100% null against a ~40% baseline in 2026-08 on
a `NameError`. Nobody saw it until qa_checks C3 was written. Fixed 2026-09-01 (`sbc_rev` 46.0%,
`fcf_sbc_yield` 67.5%, `debt_raised_pct` 40.3% restored). **The check is not yet wired into
`run_all.sh`.**

**LOW — silent defaults.** 405 rows with no TTM revenue growth receive a 5% default downstream with
no flag on the row.

**LOW — composites are ordinal.** They are means of integer percentiles rounded to whole points, so
they must not be read as cardinal scores or differenced across pools.

**LOW — floor alignment is a live failure mode.** When the scan floor and the universe floor
disagreed, 48 Singapore names sat on the rotation board with empty fundamentals and empty capital
columns. `market_floor_usd()` now reads one source of truth; the alignment must be re-checked on
every market addition.

**OPEN QUESTION for the owner — `review_as_model`.** This tool feeds three models, the PRA SS1/23
condition for pulling a deterministic method into model-style review. It is inventoried at Low × Low
with the flag false, on the ground that each consumer carries its own data-quality conditions.

## What the review confirmed as correct

The dual-basis ladder records its basis rather than blending (`bs_basis` / `cf_basis`). Per-market
statutory tax is applied inside NOPAT. Percentiles never pool across markets and the global
percentile is separately labelled. Composites null out below two live inputs and `f_score` nulls
below four evaluable tests, so a data-poor name cannot read as junk. The Financials / Real Estate
mask nulls both the ratios and the levels, closing the back door into sector totals. Three archived
breakage fixtures all go RED, so the suite is known to be able to fail.

## Rating and reliance

**Rating: FIT FOR PURPOSE (tool).** CAN rely on the tape as an internally consistent snapshot for
screening and display, on the basis markers, and on the percentile pools being within-market.
CANNOT rely on it for any backtest, on composites as cardinal quantities, or on the SEC-derived
columns without checking the null rate first.

## Next-review triggers

A new market is added (floor alignment, sector taxonomy, tax rate); the composite field list or
`MIN_SECTOR_N` changes; qa_checks C3 goes RED on two consecutive nights; a point-in-time panel becomes
available, which changes what this tape can be used for; or `review_as_model` is flipped to true.
