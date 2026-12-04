# T-003 · Countries board (macro, GDP and world-cap dedupe) — Development Document

**Code:** `pipeline/fetch_country_macro.py` (217 lines) → `country_macro.json` ·
`pipeline/gdp.py` (166 lines, World Bank) → `gdp.json` ·
`pipeline/fetch_world_cap.py` (270 lines, `is_primary` dedupe) → `world_cap.json`.
The country roll-up itself is computed client-side in `web/app.js` (`countryAgg` / `applyAgg`).
**Face:** Companies tab 🌐 Countries · **Class:** tool · report · **Version:** v1

## Purpose and use

Let one market be compared with another on the same basis, with the sector mix either left alone
(own-mix) or standardised to the world mix, so a claim like "India is expensive" can be checked rather
than asserted. Read as context before a market is chosen inside the 70% value sleeve. It sizes
nothing, screens nothing and feeds no engine.

## Business need

The dashboard grew to 20 markets and had no way to say which of them was cheap, profitable or growing
without confusing a country's **sector mix** with its **valuation level**.

## Data and inputs

* `rotation.json` (T-004) + `fundamentals.json` (T-001) — the company rows every market × sector cell
  is built from.
* **TradingView ECONOMICS series** — policy rate, sovereign curve, inflation and related macro. The
  symbol traps are documented in-file and are not optional reading: `ECONOMICS:xxGDG` is **not**
  `xxGDPD` (which is the GDP **deflator**, not debt); the sovereign curve starts at **1Y** because the
  3M instrument is quoted as a **price**, not a yield; external-debt series mix currencies. Every
  macro symbol must be verified against a published figure before it is displayed.
* **World Bank GDP** (`gdp.py`) — Cap/GDP and per-capita context. Annual, revised, and lagged one to
  two years against a live market cap.
* **`fetch_world_cap.py`** — `world_cap.json` for World % and Coverage, after removing double-counted
  cross-listings. The dedupe matches on TradingView `logoid` within a 1% cap window; the `is_primary`
  traps recovered roughly **$18T** of double-counted capitalisation.

## Methodology — two estimator families, chosen by a chip

| Chip | What each market × sector cell is | How cells recombine into a country row |
|---|---|---|
| **⚖ Weighted** (default) | the sector solved as **one company**: Σ market cap ÷ Σ earnings | cap-weighted **harmonic** mean for the 4 price multiples; cap-weighted **arithmetic** mean for everything else |
| **≈ Typical** | the **median company** in that sector | count-weighted arithmetic mean of those medians |

A separate **world-mix** mode holds the sector weights constant across countries, so mix and level can
be separated. `Wt %` is free-float everywhere; `Mkt Cap` stays full cap.

**On the ⚖ family the word "median" never applies.** `applyAgg()` literally overwrites every `med_*`
key with the `wt_*` aggregate before anything downstream sees it — the key names survive, the medians
do not. This matters for the headline question the board is usually asked: **India's weighted P/E is
22.2× against the US at 21.4×, but the MEDIAN Indian company is 33.4× against a US median of 22.9×.**
Two different facts; the board currently answers the first while the legend promises the second.

## Assumptions and limitations

A sector cell is a fair unit of comparison across borders. Market cap is an acceptable weight for
combining price multiples (**true**) and for combining operating ratios (**false** — this is the open
finding). A cross-listing can be identified by `logoid` within a 1% cap window. `cov_pb` does not
exist, so P/B alone is weighted by full sector cap, including names with negative or missing book
value. Cap/GDP compares a live market cap with a lagged, revised annual GDP figure.

## Testing done — a full independent replication

The entire aggregation chain was rebuilt independently in Python from `rotation.json` +
`fundamentals.json` (**10,593 merged rows, 217 market × sector cells**) and reproduced the shipped
board exactly for all 20 markets — US 21.4, India 22.2, Korea 10.5, Taiwan 20.1, Japan 15.7, HK 12.2;
All-markets row 19.0× on the board against 19.04× on the rebuild. Everything in the audit is therefore
a statement about what the code **does**, not about what it might do.

What the replication established:

* **Correct:** the four price multiples, verified to the decimal.
* **Wrong:** operating margin, return on capital, revenue growth and EPS growth, which are recombined
  on market-cap weights when the arithmetic requires **revenue**, **invested capital**,
  **prior-period revenue** and **prior-period net income** respectively.
* **Size of the error:** US operating margin reads 20.2% against a true **17.0%**; world return on
  capital reads 13.9% against **10.2%**; Korea's revenue growth 21.0% against **10.9%**; Germany's
  revenue growth flips sign, +2.2% against **−0.7%**. The All-markets row prints Op Mgn 18.35% where
  the pooled truth is 15.48%.
* **Why it always biases upward:** market cap ÷ revenue is highest exactly in the high-margin,
  high-growth sectors, so cap-weighting hands those sectors several times their true share of the
  revenue (or earnings, or capital) base. Technology carries 26.9% of world cap and nothing like 26.9%
  of world revenue — and it is the highest-margin sector on the board.
* **Rank damage:** 19% of all market pairs flip on Op Margin, 16% on Return, 13% on EPS G, 10% on
  Rev G. Korea goes #5 → #15 on margin and #6 → #15 on return; India goes #4 → **#1** on revenue
  growth.
* **Direction:** biased up in **19 of 20 markets**.

## Classification reasoning

* **T0 complex?** No — two stages of weighted averaging over observed rows.
* **T1 estimates an unknown — NO.** Every cell is an aggregation of observed company data or a
  published macro series. Nothing unobservable is solved for. First "no" ⇒ **tool**.
* **T2** no fitted parameters, no theory that could be wrong in the model sense — the open defect is a
  **choice of estimator**, not model risk.
* **T3 changes a decision — yes**, weakly: it shapes which market gets attention.

**Verdict: `tool · report`.** `feeds` is empty: the three engines here do not feed any model. The
related bias in the Capital face's aggregate DCF comes from the same estimator family being used in a
client-side sector aggregate, and is tracked as condition **C4 on M-002**, not as a dependency of this
tool.

## Frequency and operations

`gdp.py`, `fetch_world_cap.py` and `fetch_country_macro.py` run inside `run_all.sh` at 22:30 SGT; the
board itself aggregates client-side on every load. World Bank GDP is annual and cached. **Retrain
n/a** — no estimation anywhere; the open finding is corrected by changing the estimator, not by
refitting. Revalidation 24 months. Monitoring: `qa_checks` C12 GICS coverage per market, and the
`is_primary` dedupe re-checked whenever a market is added.

## Change log

| Version | Date | Change |
|---|---|---|
| v1 | 2026-08-30 | 🌐 Countries board: own-mix vs world-mix standardisation, USD toggle, per-market discount-rate columns, cross-listing dedupe via `world_cap.json`, World Bank GDP for Cap/GDP |
| — | 2026-08-31 | Estimator audit: full independent replication, weighted-family bias measured and ranked into four tiers; **nothing applied, awaiting approval** |
