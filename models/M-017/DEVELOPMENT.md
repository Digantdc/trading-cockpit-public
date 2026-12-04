# M-017 — MA Support/Resistance Episodes — Development Document

Model ID: M-017 · Version: v1 · Owner: Digant · Date: 2026-09-03 · Tier: 4 (Low × Low)
Status: retired (stack signal) · Code: `pipeline/engine_ma.py` · Data: `web/data/ma.json`

## 1. Purpose, business need and use
Flags when a name is testing an EMA 8/21/50 or SMA 100/200 as support/resistance (band-test
episode, EB-blended held-rate odds), and separately classifies each symbol's whole MA stack
into one of 7 alignment buckets as a trend-structure descriptor. Moving Averages tab context
only; the stack bucket is explicitly a descriptor, not an entry edge, per the tab's own
copy — it must not screen or rank names. Materiality **Low**.

## 2. Methodology and how built
Episode: close enters the +-1 ATR band around an MA after >=15 of the prior 20 closes sat
on one side; stays live while inside the band (`testing_d` = sessions in band, `new` =
absent at the prior session). Held = no close beyond 1 ATR past the (moving) MA on the
opposite side during the horizon. Pools: MA x side, EB-blended with the symbol's own record
(`tests_own`). Stack: 7 mutually-exclusive buckets by MA ordering (Bull stack = price >
EMA8 > EMA21 > EMA50 > SMA100 > SMA200, Bear stack the mirror). `pipeline/engine_ma.py`:
`scan()` computes ATR/rvol/EMA-cross state, then per MA in `MAS=(8,21,50,100,200)` builds
the band-test mask from the 15-of-20 rule.

## 3. Performance and limitations
**The stack-alignment classifier was tested on ~1.2M symbol-days and found to carry almost
no forward-return gradient — what little exists runs slightly inverse (bear stacks bounced
harder than bull stacks continued).** This is why it is RETIRED as a signal, per the
inventory record, even though the tab still displays it as a browsing filter. The
episode-level Hold/Up/Exp odds are EB base rates, not independently re-tested in this
review; the 1.2M-symbol-day backtest is undated in the evidence reviewed.

## 4. Classification, frequency, change log
Model · rule: EB-blended episode odds imply forward probability (T1/T2) and are shown as
context (T3); the stack classifier specifically failed T3 as a usable signal and is
retired. Scoring daily (`run_all.sh`); retrain n/a (MA set and band definition set once by
design; odds recompute automatically every run).

**Change log** — initial registration 2026-09-03; the stack-classifier retirement predates
this card and is recorded in the inventory without a specific date.
