# Accel window study — 2026-09-28

**Question.** Accel was RS 1m − RS 6m. For a 1–2 week swing hold, should the windows be shorter —
RS 1M − RS 2M/3M, or RS 1W/2W − RS 1M?

**Verdict.** No window pair forecasts the next 1–2 weeks. The old RS 1m − RS 6m was the one that
was actively misleading: slightly negative in all 12 test cells. **Accel is now RS 2W − RS 1M**
(`engine_rotation.py`). It averages about zero, which makes it the least misleading variant, and
its windows match the holding period. It is labelled on the site as a description, not a forecast.

## Method
- Prices from `data/ohlcv.parquet` (TradingView), 2016-07 → 2026-09, one date per week (513 US dates).
- Percentiles are taken within each market over every name, the same way the engine ranks them.
  Scoring is on the liquid names only: US at $10M/day and at $50M/day (the dashboard gate), and
  the top 40% by turnover in 17 other markets.
- Forward return: buy at the next open, sell at the close 5 or 10 sessions later.
- Score: rank IC (Spearman) for each date, then Newey-West t. Also the top-minus-bottom
  quintile spread, the same test inside leaders (Mom Score ≥ 70), and week-to-week rank stability.
- Split: discovery 2016–2022 and holdout 2023–2026. Benjamini–Hochberg correction across every
  variant tested.
- Variants: 11 overlapping pairs (RS S − RS L) and 11 back-to-back pairs (the recent S window
  against the stretch before it), for S ∈ {1W, 2W, 1M} and L ∈ {1M, 2M, 3M, 6M}. Also plain RS
  levels, sector-level Accel, and Accel measured relative to the name's sector (`accel_study2.py`).

## Results (rank IC; 0.01 ≈ a top-minus-bottom quintile gap of 0.1% per hold)

| variant | US 1W disc | US 1W hold | US 2W disc | US 2W hold | exUS 1W disc | exUS 1W hold | exUS 2W disc | exUS 2W hold | stability |
|---|---|---|---|---|---|---|---|---|---|
| **RS 1m − RS 6m (old)** | −0.010 | −0.011 | −0.010 | −0.008 | −0.011 | −0.009 | −0.014 | −0.005 | 0.79 |
| **RS 2W − RS 1M (new)** | +0.005 | +0.000 | +0.011 | −0.005 | −0.001 | −0.006 | +0.005 | −0.006 | 0.31 |
| RS 1W − RS 1M | −0.003 | +0.002 | +0.005 | +0.000 | −0.003 | −0.007 | +0.005 | −0.007 | 0.25 |
| RS 2W − RS 2M | −0.001 | −0.007 | +0.003 | −0.010 | −0.004 | −0.012 | −0.001 | −0.008 | 0.58 |
| RS 2W − RS 3M | −0.004 | −0.004 | −0.001 | −0.001 | −0.007 | −0.008 | −0.005 | −0.002 | 0.63 |
| RS 1M − RS 3M | −0.008 | −0.005 | −0.011 | +0.006 | −0.006 | −0.005 | −0.011 | +0.002 | 0.72 |
| RS 1W level | −0.019 | −0.006 | −0.008 | −0.006 | −0.017 | −0.013 | −0.015 | −0.009 | −0.02 |
| RS 1M level | −0.013 | −0.008 | −0.015 | −0.006 | −0.012 | −0.006 | −0.020 | −0.003 | 0.72 |

(US = $10M/day liquid names. The $50M gate gives the same picture, and the old definition is
negative in all 4 of its cells there too.)

- **Shortening the long leg (6M → 1M/2M/3M)** removes most of the negative drag, but no version
  turns positive in both periods. The old Accel correlated +0.54 with RS 1m. In effect it was
  "1-month winners", and 1-month winners mildly give back over the next 1–2 weeks.
- **Shortening the short leg (1M → 1W/2W)** gives no gain in the holdout, and the ranking gets
  noisy: RS 1W alone keeps almost nothing week to week.
- **Head-to-head against the old definition:** RS 2W − RS 1M beats it in discovery
  (paired t 1.3–2.1) but not significantly in the holdout (t −0.1 to 0.8). No variant beats it
  significantly in the holdout.
- **Sector-level Accel** (the sector's RS 2W − RS 1M) is the only construct positive in all 4 US
  cells (IC +0.007 to +0.023, t up to 2.7). But it is negative in the ex-US holdout, so it did
  not replicate and is not implemented. It is a US-only lead.
- **Inside leaders** (Mom Score ≥ 70) the most extended names do worse over the next 1–2 weeks
  (ex-US t −3 to −5, US weaker). This matches swing-odds-model Q1 (2026-09-07), which found Accel
  IC −0.0004 and a mild 1–4 week reversal.

## Caveats
The universe is today's listed names, so there is survivorship bias; it affects every variant
alike. The discovery and holdout periods have overlapping regimes. IC magnitudes of 0.01 are
far below trading costs whatever their sign.

## Reproduce
```
python3 docs/studies/accel_windows/accel_study.py <outdir>     # ~10 min, all markets
python3 docs/studies/accel_windows/accel_study2.py <outdir2>   # sector / residual variants
python3 docs/studies/accel_windows/summarize.py <outdir> disc,hold "US liquid" 5,10
python3 docs/studies/accel_windows/paired.py <outdir> OV_1m_6m,OV_2w_1m,...
```
