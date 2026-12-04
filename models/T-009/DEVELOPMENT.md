# T-009 — Paper Trade Tracker — Development Document

Tool ID: T-009 · Version: v1 · Owner: Digant · Date: 2026-09-03 · Tier: 4 (Low × Low)
Status: production (private) · Code: `pipeline/engine_paper.py` · Data: `web/data/paper.json`

## 1. Purpose, business need and use
Scores the owner's own simulated long entries forward on real prices — "if I had bought
this on my pick date, how did it do?" — exactly like T-008 scores IBD's calls, so past
"I would have bought this" decisions get an honest, no-lookahead forward read instead of
hindsight. Private monitoring only: not a screen, not sized, not fed into any other model.
Materiality **Low**.

## 2. Methodology and how built
Every entry is a long. Entry = close of the first real session on/after `entry_date` (no
lookahead). W1-W4 = 5/10/15/20 sessions, alpha vs SPY, sector alpha vs the name's own GICS
SPDR ETF, MFE/MAE, 52-week position, distance to 50/200-DMA, ATR% — the same fields as the
IBD Bases tab. Verdict: working/losing/too_early/no_data (no triggered/no_trigger/sell-rule
concept — the entry IS the buy). `pipeline/engine_paper.py`: `load_trades()` reads the
private log -> `build_history()` (three-tier price source: main panel, IBKR IBD store,
then a Gateway top-up only if reachable) -> `engine_ibd.score_entry(section='bases')` with
the verdict override -> `web/data/paper.json` + scoreboard. The docstring states the
Gateway top-up carries no per-request billing.

## 3. Data, limitations, correctness notes
A third price-source path (Gateway top-up) exists alongside the two T-008 already blends
(main panel, IBKR IBD store); no cross-source reconciliation across all three was found in
reviewed evidence. Sample is whatever the owner has manually logged via `paper_add.py`, not
a systematic universe, so hit rates are not comparable to a screened backtest. The same
raw (non-beta-adjusted) sector-alpha limitation noted on T-008 applies here unchanged.

## 4. Classification, frequency, change log
Tool · report: T0/T1 fail — a deterministic report of realized outcomes on the owner's own
already-made trades, reusing `engine_ibd.score_entry`. Scoring daily (`run_all.sh`);
retrain n/a (no fitted parameters).

**Change log** — initial registration 2026-09-03; no prior dated card existed.
