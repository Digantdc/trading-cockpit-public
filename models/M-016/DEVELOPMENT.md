# M-016 — Candlestick Pattern Scanner — Development Document

Model ID: M-016 · Version: v1 · Owner: Digant · Date: 2026-09-03 · Tier: 4 (Low × Low)
Status: context-only · Code: `pipeline/engine_candles.py` · Data: `web/data/candles.json`

## 1. Purpose, business need and use
Detects 13 classic 1-3 bar candlestick patterns quantitatively (ATR units, prior-move
gated) and attaches this detector's OWN measured, control-matched forward-outcome record —
not textbook lore. Context only on the Candlesticks tab ("what printed, not what to do");
the tab explicitly redirects decisions to Highs & Lows or Swing. Materiality **Low**: the
2026-07-15 audit found none of 13 patterns beat a matched control.

## 2. Methodology and how built
Each pattern requires a prior-move gate measured on the bar BEFORE the pattern's own first
bar (a hammer only counts after an actual decline), defined in ATR(14)/range units
(`BODY_MIN_ATR=0.5`, `DOJI_BODY_FRAC=0.10`, `HAMMER_MULT=2.0`, etc.). Odds layer: forward
10/20-session outcome, pooled pattern x 200-SMA side, hierarchical EB own->region
(>=30 events, `REGION_MIN`)->global. `edge10` is measured IN the pattern's own claimed
direction (bull: up10-base_up10; bear: base_up10-up10) so positive always means "did what
it claims". `PATTERN_BARS`/`SPECIFICITY` tie-break 3-bar > 2-bar > 1-bar patterns
completing on the same bar; live rows = completion within `LIVE_WIN=3` sessions.

## 3. Performance and limitations
**2026-07-15 audit**: all 13 patterns vs a matched control (same prior-move gate, trend x
200-SMA side x regime x region), CIs clustered by date. Edges span -1.9pp to +1.3pp; **0 of
15 tests survive multiple-testing correction**; Hammer and Three White Soldiers measure
INVERTED. Naive (non-clustered) testing would have falsely passed 6 of 13 patterns —
overlapping 10-day windows inflate standard errors ~1.7x (hammer's 25,485 events act like
~6,200 independent ones). Fib-zone location context was separately audited (2026-07-10, no
edge) and is never attached to a probability.

## 4. Classification, frequency, change log
Model · rule: EB-pooled edge10 implies forward drift (T1/T2), still shown as context (T3)
despite the null audit result — hence context-only, not removed. Scoring daily
(`run_all.sh`); retrain n/a (geometry constants set once; EB odds recompute automatically
every run; the audit is a one-time correctness re-test, not a periodic refit).

**Change log** — 2026-07-10: Fib-zone audited, no edge, kept as location context only.
2026-07-15: full 13-pattern matched-control audit; 0 of 15 tests survive correction.
