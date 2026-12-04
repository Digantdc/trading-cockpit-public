# T-001 · Fundamentals pipeline & composites — Development Document

**Code:** `pipeline/fetch_fundamentals.py` (1,373 lines) → `web/data/fundamentals.json`
**Face:** Companies tab ▦ Fundamentals and ▦ Metrics · **Class:** tool · data · **Version:** v1

## Purpose and use

One internally consistent fundamentals tape for all 20 markets the dashboard tracks. Read directly on
the ▦ Fundamentals and ▦ Metrics faces, and consumed upstream by **M-002** (Capital), **M-003** (Lens
Suite) and **M-011** (Daily Picks). Nothing here estimates or predicts.

## Business need

This is the multi-market successor to `fetch_us_fundamentals.py`. Four things break at the border,
and each was measured on the live tape rather than assumed:

1. **Quarterly fields are empty outside the US.** SEBI does not require a quarterly balance sheet, so
   TradingView's `_fq` columns are 7-12% populated for Indian issuers and `free_cash_flow_ttm` is
   **1.3%**; the annual twins are 99.5-99.9%. Japan's FCF is 27.6% TTM against 100% FY, Hong Kong's
   69% against 99%.
2. **The tax rate is not 21% outside the US.** `NOPAT = EBIT × (1 − t)` sits under every ROIC on the
   tab; a flat 21% overstates Japanese ROIC by roughly 12% against its true 30.62% burden.
3. **Percentiles cannot pool across markets** — a median P/B inside Health Care is a different number
   in Seoul and in New York.
4. **Sector taxonomies are not GICS.** India shipped TradingView's raw "Finance" string, so the
   Financials mask never matched and every Indian bank rendered EV/Sales and ROIC as an operating
   company would.

## Data and inputs

One TradingView scanner POST per market (flat subscription, no per-use billing), joined to
`universe.csv`, with per-market tax and cap floors from `markets.py` (T-002) and US-only extras from
SEC XBRL frames. Every balance-sheet and cash-flow field is requested in **both** bases — TTM
preferred, FY as fallback — and the row records which it used in `bs_basis` / `cf_basis` rather than
blending two bases silently. The income statement is TTM-fresh everywhere and is never faked from FY.

`market_floor_usd()` reads the **same** floor the universe was built at, from
`fetch_intl_universe.MARKETS`, because scanning at 300M against a universe built at 150M puts every
name between the two floors on the rotation board with empty fundamentals — measured 2026-08-24:
48 of Singapore's 198 names.

## Methodology

Scan → normalise (`_local_per_usd`, `norm_us`) → join to `universe.csv` (`joins`, `sector_map`) →
ratios → percentiles → composites → mask.

* **`roic_net`** — `100 × EBIT(1−t) / (debt + equity − cash)`, invested capital **net of cash**
  because a treasury portfolio is not at work in the business. Two guards: a floor on the capital
  base (`MIN_IC_ASSETS × assets`) to remove small-denominator artefacts, and a cap (`MAX_ROIC`)
  because nobody can read the difference between 400% and 2,000% and leaving them in flattens the
  percentile scale for the rest of the sector.
* **Percentiles** — a sector × market percentile (`_p`) and a **separately labelled** global one
  (`_g`). The two are never blended. Pools below `MIN_SECTOR_N = 8` (or the global minimum) get no
  percentile at all.
* **Composites** (`composites`) — built off the `_p` percentiles so a name is compared with its
  domestic peers, each needing **≥ 2 live inputs** or it stays null: `q_score` (return, FCF
  conversion, operating margin, D/E), `v_score` (FCF yield, EBIT/EV, forward P/E, EV/S, P/B),
  `g_score` (revenue growth, EPS growth, revenue acceleration, margin delta), `qv_score` (Greenblatt:
  quality × cheapness, nothing else in it), `garp = g_score + v_score − 100` (what PEG was trying to
  be, without the ratio pathology) and `f_score`, six of Piotroski's nine tests that are reproducible
  from one scanner call, null unless ≥ 4 could be evaluated so a name with no data cannot score 0 and
  read as junk. Scores are rounded to whole points on purpose — they are averages of integer
  percentiles, so decimals are false precision.
* **Masking** — `MASK_SECTORS = {Financials, Real Estate}` nulls `MASKED_FIELDS` (EV multiples, gross
  and FCF margin, EBITDA leverage, ROIC) and the matching `MASKED_LEVELS`, so a bank's enterprise
  value cannot re-enter a sector total through the back door.

## Assumptions and limitations

Statutory marginal tax is the right rate for NOPAT; a name is best compared with its domestic sector
peers; a composite on fewer than two live inputs is not worth publishing. **The tape is a snapshot
with no point-in-time history** — the binding constraint on backtesting anything downstream. The
universe is today's listings, so it is survivorship-biased. Composites are ordinal, not cardinal.
405 rows with no TTM revenue growth receive a 5% default downstream with no flag.

## Testing done

Correctness only. `pipeline/qa_checks.py` — 13 checks, 26 datasets, ~10,400 symbols, runtime ~5 s,
read-only, pandas + stdlib. The ones that bind here: **C2** envelope contract (as_of + rows + identity
columns), **C3** null-rate drift against a frozen baseline (>5pp amber, >10pp red) plus row-count
collapse, **C5** key uniqueness and valuation/fundamentals symbol drift ≤ 5%, **C6** unit traps (the
~100× GBX pence check and a median-market-cap band per market), **C7** percentiles in [0,100] with
exact monotonicity inside 596 (US, sector) groups, **C12** GICS-11 coverage per market and join
coverage into fundamentals and valuation. Self-test gate: three archived breakage fixtures must all
go RED — they do.

Full run 2026-09-01: **1 RED · 6 AMBER · 12 OK**. The RED was the known SEC-family blackout.

## Classification reasoning

**T0 complex?** Arguably — a multi-market ETL with a fallback ladder is not a one-line spreadsheet.
But the chain stops at **T1: estimates an unknown — NO.** Every published field restates a reported
input as a ratio, a within-pool percentile, or an average of percentiles. Nothing unobservable is
solved for, no theory is applied that could be wrong in the model sense, and no parameter is fitted.
First "no" ⇒ **tool · data**. T3 is true (the tape informs decisions) but T3 alone never promotes a
tool.

**Decided 2026-10-26 (D-002): `review_as_model = true`.** This tool feeds **three** models, the
condition PRA SS1/23 uses to pull a deterministic quantitative method into model-style review. Until
then it sat at Low × Low (tier 4) with the flag false. Read as for a model, §1 returns **High** (feeds
other models); the policy-1.5 structural discount (D-001: no fitted parameters, every consumer
human-reviewed) brings it to **Medium**, so Medium × Low = **tier 3**: a dated correctness review every
24 months plus a quarterly check of the nightly QA record. The card keeps `base_rating: High`.

## Frequency and operations

Scored **daily**: `run_all.sh` 22:30 SGT (all markets), `run_close_refresh.sh` 06:15-09:15 SGT
settled-close ladder, `run_india_morning.sh` 12:00 SGT. Data refresh daily. **Retrain n/a** — nothing
is estimated; the constants are design choices reviewed on a re-audit. Correctness review every 24
months (tier 3) plus a quarterly check of the QA record. `qa_checks.py` runs every night as the publish
gate in `run_all.sh` and `run_close_refresh.sh`.

## Change log

| Version | Date | Change |
|---|---|---|
| v1 | 2026-08-23 | Multi-market rewrite: dual TTM/FY basis with `bs_basis`/`cf_basis` markers, per-market tax into `roic_net`, sector × market percentiles with a separately labelled global percentile, `market_floor_usd` reading the universe's own floor, GICS masking that fires for India |
| — | 2026-08-24 | Singapore floor mismatch found and closed (48 names with empty fundamentals) |
| — | 2026-09-01 | SEC-family `NameError` fixed; `qa_checks.py` (13 checks) and a frozen `qa_baseline.json` seeded |
| — | 2026-10-26 | Governance only (no code change): `review_as_model = true` (D-002); materiality base High → Medium by the policy-1.5 structural discount, tier 4 → 3; dated correctness review from the 2026-10-23 QA record |
