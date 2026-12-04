# T-008 — IBD Scoreboard — Development Document

Tool ID: T-008 · Version: v1 · Owner: Digant · Date: 2026-09-03 · Tier: 4 (Low × Low)
Status: production · Code: `pipeline/engine_ibd.py` · Data: `web/data/ibd.json`

## 1. Purpose, business need and use
Scores every stock Investor's Business Daily flagged — Bases & Breakouts (bullish, scored
long) and Breakdowns (bearish, scored short, a falling stock = a win) — forward on real
prices, so the owner can read whether IBD's own calls actually worked rather than trusting
the newsletter's framing. Monitoring/research only: not a screen, not sized, not fed into
any other model. Materiality **Low**.

## 2. Methodology and how built
Entry = close of the first session ON OR AFTER the email date (no lookahead); the email's
own `action_date` close is carried separately as `signal_close`, the gap as
`entry_slip_pct`. Horizons W1-W4 = 5/10/15/20 trading sessions (`HORIZONS`), null until
elapsed — never zero, avoiding the retired IBD tab's old "stale state shown as current"
defect. Alpha vs SPY (`BENCH`) and vs the name's own GICS-sector SPDR ETF (`SECTOR_ETF`,
11 sectors). Working/failed split uses a noise band (`FLAT_ATR_MULT=0.5`,
`FLAT_MIN/MAX_PCT=0.5/3.0`), not a bare sign test. `pipeline/engine_ibd.py`:
`sector_lookup()` (universe.csv first, `IBD_GICS` hand-maintained dict for the rest) ->
`build_history()` (two-source price blend) -> `score_entry()` (shared with
`engine_paper.py` and `engine_picks.py`'s SCORE mode).

## 3. Data, limitations, correctness notes
Price history blends the main OHLCV panel with the IBKR-sourced IBD store
(`data/ibd_ohlcv.parquet`) — the deeper, still-updating store wins; no reconciliation check
between the two sources' adjustment bases was found in reviewed evidence. Sector coverage
for names outside `universe.csv` relies on the hand-maintained `IBD_GICS` dict — a new IBD
name not yet added carries no verified sector until patched. Sector alpha subtracts the raw
SPDR ETF return rather than a beta-adjusted one, so it can conflate sector beta with
stock-specific performance.

## 4. Classification, frequency, change log
Tool · report: T0/T1 fail — a deterministic report of realized outcomes on calls a third
party already made, not a fitted estimate of an unknown. Scoring daily (`run_all.sh`);
retrain n/a (no fitted parameters).

**Change log** — initial registration 2026-09-03; no prior dated card existed.
