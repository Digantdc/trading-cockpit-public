# M-014 — Swing Setup Score — Development Document

Model ID: M-014 · Version: v1 · Owner: Digant · Date: 2026-09-03 · Tier: 3 (Low × Medium)
Status: retired to heuristic · Code: `pipeline/engine_swing.py` · Data: `web/data/swing.json`

## 1. Purpose, business need and use
A 0-100 composite entry-readiness score (RS, trend efficiency, volume accumulation,
Bollinger-width expansion, pullback depth) with decile-conditioned forward-10-session base
rates, so entry quality is scanned as one number backed by measured evidence rather than 5
separate reads or an asserted formula. **Now context-only on the Swing tab**: dropped from
M-011's Daily Picks scoring on 2026-08-15 after sign-flipping out-of-sample. Materiality
**Low** — no live screening decision currently depends on it.

## 2. Methodology and how built
`pipeline/engine_swing.py`: `WEIGHTS = {bbw_exp: 0.5, pull_depth: 0.3, rs6: 0.2}`, re-fit
2026-07 after the original momentum-style blend (RS 1m/3m, trend efficiency, volume
accumulation, tight bases) tested FLAT over forward 10-session outcomes on the same
~1,200-name multi-market grid x 1000 days. `pivots()`/`components()` build the 0-100
cross-sectional component percentiles; WEIGHTS blend them; a rolling `BACKTEST_DAYS=1000`
window supplies the decile base-rate table shown on the tab.

## 3. Performance, limitations, classification
In-sample re-weight test: decile 10 vs 1 up-rate 56.9% vs 51.8%, median 10d return +1.03%
vs +0.25%, exp_r 1.41 vs 1.13 — a real but modest separation. **Sign-flips out-of-sample**
(inventory record); this is why it was removed from M-011's scoring 2026-08-15, and the
specific failure mode has not been diagnosed in reviewed evidence. Model · ml: fitted
weights + decile stats estimate forward outperformance (T1/T2), but decision use (T3) is
now weak — display-only, no screen consumes it.

## 4. Frequency and change log
Scoring daily (`run_all.sh`/close-refresh/India-morning). Retrain n/a — WEIGHTS were re-fit
once (2026-07) and no further retraining is planned unless reinstated; monitoring quarterly
outcome check (tier-3 default).

**Change log** — 2026-07: re-weighted to vol-expansion/pullback/RS6. 2026-08-15: dropped
from M-011's Daily Picks scoring after sign-flipping out-of-sample; downgraded to a
context-only heuristic.
