# M-013 — Pre-open Gap Board — Development Document

Model ID: M-013 · Version: v1 · Owner: Digant · Date: 2026-09-03 · Tier: 4 (Low × Low)
Status: production · Code: `pipeline/engine_gap.py` · Data: `web/data/gap.json`

## 1. Purpose, business need and use
Flags, before the US bell, which gapping names (>=$50M/day) sit in a historically
reversal-prone band, which extended gap-ups are better faded/avoided, and which are
context. Built specifically because the obvious version — buy the biggest gap-ups — is a
measured loser on 2.1M liquid US name-days (2018-2026), and gets WORSE the better the setup
looked beforehand. Same-day discretionary read only; not sized, not auto-traded, not fed
into any other model. Materiality **Low**.

## 2. Data, methodology, how built
Inputs: TradingView premarket fields (~15-min delayed), prior close, 200-DMA, RS6, ATR%.
Buckets: **reversal** = -8%<=gap<=-3%, above the 200-DMA, RS6>=60, ATR%>=4
(`REV_GAP_LO/HI`, `REV_MIN_RS6`, `REV_MIN_ATR`); **fade** = gap>=+5% (`FADE_GAP`). Ranked on
`gap_atr` (gap / the name's own ATR%) — not `gap_usd`/`atr_usd` — because percent-ATR is the
version the backtest shows predicts anything (ATR%<2.5 vs >6 spans 3.8%→51.5% touch odds;
ATR$<$3 vs >$10 spans only 15.0%→23.4%, mostly a price filter). `engine_gap.py` assigns
buckets, sorts (reversal first, then fade by size), writes `gap.json` with counts/session
state, and snapshots a dated file to `data/gap_history/` so the premarket-vs-realised-open
drift becomes measurable over time.

## 3. Performance and limitations
Reversal band: +1.14% alpha/10d (n=8,642, ±0.44 — 2 s.e., the strongest finding in this
codebase's own research). Naive gap-up >+15%: -1.18% same-day (n=1,382). Limitations: the
backtest measures the OPEN gap; the live board reads the PREMARKET indication, a different
and thinner number, and the drift between them is recorded per row but not yet quantified
(young history); single regime (2018-2026, US only); no forward scoreboard for the live
board itself.

## 4. Classification, frequency, change log
Model · rule: bands were tuned on the 2.1M-name-day study (fitted_to_data), and the board
labels which side to trade (decision use) — built explicitly because the naive design
measured a loss. Scoring intraday (`run_gap.sh` every 15 min, 20:00-22:45 SGT Mon-Fri, US
pre-open); retrain n/a (bands set once, 2026-08-15, revisited only on a fresh re-audit).

**Change log** — 2026-08-15: initial build, after the naive-version measurement.
