# Short Interest — research assessment (2026-08-18)

Question asked: IBKR shows a short-interest metric; can stock movement be read from it,
and if so where does it belong in the dashboard? Nothing deployed — research only.

## Verdict in one line

The metric is real and it works, but **the sign is the opposite of the popular reading**
and **IBKR is not where you can get it**. High short interest predicts *under*performance,
not a squeeze. Free FINRA data supplies it; the IBKR API does not.

## 1. Is the premise wrong?

Partly. Two separate claims are tangled together.

**"Short interest tells you something about forward returns."** Correct, and measured
below on your own data: t = -11.2 over 270,867 observations.

**"High short interest means a squeeze is coming."** Wrong on average. The squeeze is the
tail, not the expectation. GME 2021-02 and AMC 2021-05 both show up in the top decile of
this dataset — and both are swamped by the hundreds of high-short names that simply kept
falling. Top-decile names beat SPY over 21 sessions only **42.4%** of the time vs **45.9%**
for everything else.

## 2. What was measured

FINRA consolidated short interest, 132 settlement dates, 2021-01-15 → 2026-07-31, joined to
`data/ohlcv.parquet`. 270,867 observations, 2,981 symbols.

Three design choices that decide whether the number is real:

- **Entry is the publication date, not the settlement date.** FINRA disseminates ~7-8
  business days after settlement. Ranking on settlement date is look-ahead and would have
  inflated every figure here. Entry = settlement + 9 business days, snapped to the next bar.
- **Normalisation is float-free.** Days-to-cover = short shares / own ADV20. Historic float
  isn't available, so any "% of float" figure would silently apply today's share count to a
  2021 observation.
- **Tails are handled, not hand-picked.** One unadjusted reverse-split row (AZUL 2025-04-28,
  +56,150% in 21 days) was on its own large enough to flip the sign of an entire decile.
  Impossible returns (>500%) are dropped as data errors; survivors are winsorised per date at
  1/99 so no legitimate squeeze can dominate a mean either.

## 3. Result — days to cover, 21-session alpha vs SPY

| decile | n | alpha21 | t | median |
|---|---|---|---|---|
| 1 (lowest SI) | 27,147 | -0.15% | -2.0 | -0.50% |
| 2 | 27,076 | -0.18% | -2.8 | -0.61% |
| 3 | 27,071 | -0.19% | -3.0 | -0.61% |
| 4 | 27,078 | -0.29% | -4.5 | -0.75% |
| 5 | 27,095 | -0.44% | -6.9 | -0.90% |
| 6 | 27,055 | -0.49% | -7.4 | -1.00% |
| 7 | 27,067 | -0.53% | -7.9 | -1.01% |
| 8 | 27,082 | -0.75% | -10.7 | -1.20% |
| 9 | 27,066 | -0.78% | -10.8 | -1.29% |
| **10 (highest SI)** | 27,130 | **-1.33%** | **-17.2** | -1.84% |

**D10 - D1 = -1.19%, t = -11.16.** Monotonic in mean *and* median across all ten deciles —
it is not one tail doing the work.

**Stability.** Negative in 5 of 6 calendar years: 2021 -2.07 (t -7.5), 2022 -1.39 (t -5.7),
2023 -1.23 (t -5.5), 2024 -1.49 (t -6.4), 2025 -1.10 (t -4.4). 2026 YTD is +0.60 (t +1.7,
not significant) — the first year the sign has flipped, worth watching.

**Train/test.** Train 2021-23 -1.55% (t -10.8); test 2024-26 -0.83% (t -5.3). Survives out of
sample at roughly half the magnitude — the usual decay of a published anomaly.

**Survives in liquid names.** Within >$50M/day names only, quintiles run
-0.06 / -0.20 / -0.41 / -0.70 / **-1.10%** (t -16.3). This is *not* a microcap-only artifact,
which is the standard objection.

**Change in short interest is noise.** ΔSI deciles: D10-D1 t = -1.14. Only the *level*
carries information. Do not build anything on the change.

## 4. The limits — read these before building

- **Magnitude is modest.** -1.19% over 21 sessions between the extreme deciles. This is a
  filter or a veto, not an entry signal, and not a standalone strategy.
- **It is stale by construction.** Biweekly, published ~8 business days late. By entry the
  data describes a position from two to three weeks earlier. (FINRA has proposed weekly
  reporting at a 5-day lag; not yet in force.)
- **Underpowered on your own watchlist.** Restricted to the 38 watchlist names FINRA covers
  (4,188 obs): Q4-Q1 = -0.64%, **t = -1.24 — not significant**. Direction is consistent
  (Q4 median -0.88%, the worst of the four) but 38 names cannot carry the result. The
  broad-tape edge does not transfer to a concentrated AI list on this evidence.
- **US-listed only.** FINRA does not cover the Nifty 500 or the Asia names. Of the 4,576
  symbol universe this can populate roughly the 3,000 US names that matched. India and Asia
  tabs get nothing.

## 5. Data sources — what actually exists

**IBKR does not expose short interest through the API.** This is the key correction.

| source | gives | usable? |
|---|---|---|
| IBKR tick 46 + 89 (generic 236) | shortable *shares available to borrow* | yes, but it is borrow supply, not short interest |
| IBKR fee/borrow rate | — | not a documented tick type |
| IBKR Securities Lending Dashboard | utilisation, shares on loan, SI indicators | **GUI only** — licensed feed, no API |
| IBKR MCP `short_selling_analysis` | availability + margin | availability only; Gateway also currently down (port 4001, connected:false) |
| IBKR FTP (ftp3) | historical shortable file | unreachable — port 21 times out |
| TradingView scanner | `short_interest`, `short_interest_ratio`, `days_to_cover` | **all return null**; only float works |
| **FINRA consolidated SI API** | shares short, prior, ADV, days-to-cover, change% | **free, unauthenticated, works, history to 2014** |
| **FINRA Reg SHO daily** | daily short *volume*, 12,197 symbols | free, daily — fresher, untested |

The metric you are looking at in IBKR lives in the Securities Lending Dashboard, which is a
licensed third-party feed rendered in the TWS GUI. It cannot be scripted. The free FINRA API
gives the same underlying number with deeper history and no per-use billing.

## 6. Where it belongs — recommendation

**Not a new tab.** A short-interest tab is detail without an action attached.

1. **Columns on the Swing tab.** Swing is the per-symbol master screen (7,635 rows) and
   already carries descriptive columns of exactly this kind. Add `dtc` and `si_date`.
   Sortable, filterable, null for every non-US name.
2. **A column on Picks — not a gate.** This follows your own precedent that `rvol5` and
   `gap5d` are columns, not gates. Ship it visible, measure whether excluding the top DTC
   decile actually improves picks alpha, and only then consider gating. On the broad-tape
   numbers a top-decile veto is worth about -0.48% of avoided alpha in the test period
   (t -4.2), but that has not been measured *inside the picks screen*, which is the only
   test that would justify a gate.
3. **Worth testing next: Reg SHO daily short volume.** Free, daily, 12,197 symbols, no
   8-day lag. It measures a different thing (flow, not stock) and may well dominate biweekly
   SI on freshness alone. Untested here.

## Reproduce

Scratch scripts: `fetch_si.py` (paginated FINRA pull, per-date checkpoint, restartable),
`fetch_range.py` (parallel year-range worker), `analyse_si.py` (join + decile + stability).
132 raw settlement files in `si_raw/`. Joined panel: `si_joined.parquet`.
