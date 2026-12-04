# T-005 — Options chain / IV / OI pipeline · Correctness review

**Date** 2026-09-03 · **Reviewer** Internal model-risk review (desk lane O1)
**Status — n/a (tool): reviewed for correctness, not validated for predictive use.**
A data pipeline publishes measurements, not estimates; there is no forward outcome to score it against.

## Scope and evidence

The two fetch paths, the shared Phase-1 math, the sampling scheme and the published schemas
(`web/data/options.json` 4,021 rows · `oi.json` 1,227 · `options_india.json` 208, as_of 2026-08-31), read
against the code and against `OPTIONS_ASSESSMENT.md` / `OPTIONS_METRICS_GUIDE.md`. The dealer-gamma fields it
computes are out of scope here and governed under M-010.

## Findings

**Medium — sampled open interest is a hard filter downstream.** M-005 gates on `oi_total ≥ 5,000` and M-004 on
`< 5,000`, both against a number that undercounts by construction and is present on **127 of 4,021** rows.
That is input sensitivity in a deterministic tool: a candidate for the DQM (`review_as_model`) flag if either
gate ever becomes binding rather than vestigial.

**Medium — fetching and tagging share a file on the India path.** `engine_options_india.py` keeps its own
copies of the strategy thresholds instead of importing them, and they have drifted from the audited US values
(see M-004 H-1). Separating the two would make the fork impossible.

**Low — the dealer-gamma split is invisible to a reader of `options.json`.** The fields are computed here and
governed under M-010; the card records it, the feed does not.

**Low — no historical chain is banked.** This is the root cause of three untestable lenses in M-006 and two
untestable tags in M-004. `save_chain_snapshot` has begun accruing per-strike parquets; nothing else has.

**Low — a wedged Gateway passes every health probe.** The operational control is the run ladder and the alert,
not a check inside the engine.

## Reliance

**May rely on** the published rows as a session snapshot, with nulls read as "not measured" rather than zero;
on the schema lockstep between the two engines; and on the `method` strings, which state the sampling and the
NSE gaps accurately.
**May not rely on** `oi_total`, `opt_vol`, `pc_ratio` or `max_pain` as full-chain quantities; on any NSE
liquidity field (none exists); or on the feed to reconstruct a past session's chain.

## Next review trigger

A change to the sampling scheme, a new market or vendor path, chain history becoming available, or 24 months.

## Addendum 2026-10-26 — DQM review (review_as_model = true, owner decision D-003)

**Why the flag.** Its sampled `oi_total` is a hard gate in M-004 (`avoid_illiquid` when < 5,000) and M-005 (screen
requires ≥ 5,000; a null counts as 0). Measured on the seven stored `options.json` snapshots and the 22 banked
chain days (`data/chain_history`, 2026-08-31 → 10-23); replayed with and without the OI leg.

| snapshot | rows | IV | OI | spread | M-004 tags flipped by OI alone | M-005 candidates blocked by OI alone |
|---|---|---|---|---|---|---|
| 2026-08-14 | 2,181 | 567 | 150 | 0 | 21 (1.0%) | 16 of 117 (13.7%) |
| 2026-09-15 | 440 | 355 | 356 | 85 | 25 (5.7%) | 18 of 299 (6.0%) |
| 2026-10-12 (TV fallback) | 468 | 393 | 348 | 401 | 7 (1.5%) | 31 of 224 (13.8%; 26 for null OI) |
| 2026-10-13 | 470 | 409 | 409 | 0 | 46 (9.8%) | 40 of 401 (10.0%) |
| 2026-10-15 | 476 | 415 | 414 | 0 | 39 (8.2%) | 33 of 406 (8.1%) |
| 2026-10-19 | 476 | 415 | 414 | 0 | 59 (12.4%) | 52 of 406 (12.8%) |
| **2026-10-23** | **485** | **423** | **424** | **0** | **53 (10.9%)** | **46 of 415 (11.1%)** |

On 2026-10-23 the 53 flipped tags would otherwise be 22 pre_earnings_iv, 11 sell_premium and 20 neutral. The
full M-005 screen re-run with the gate off returns the same six picks (6-pick, one-per-sector cap), and all 66
logged picks carried OI ≥ 5,070. The gate binds on ≥ 5% of names, so per D-003 it was **kept**; the owner decides.

**High — the spread input is missing.** `atm_spread_pct` is null on 485 of 485 rows; every contract banked
2026-10-13 → 10-23 has bid = ask = 0, because those walks finished 07:28–12:34 SGT, after the US close. When
bid/ask existed (9 banked days, 08-31 → 10-12) the near ATM call spread had a median of 10–21% and was > 12% on
about half the names, so a 12% spread gate would bind far more often than the OI gate does. Rating: **fit for
purpose with conditions** (restore an in-session quote book before any gate moves to spread; make null-OI
handling consistent across consumers). Materiality re-read Low → Medium; tier 3 → 2 in a scratch engine run.
