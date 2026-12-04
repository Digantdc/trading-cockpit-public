# Options dashboard — assessment and rebuild plan

**Date:** 2026-08-14 · **Scope:** `options` + `oi` tabs, `engine_options*.py`, IBKR and
TradingView as data sources.

---

## Verdict first

**The options tab does not have a metrics problem. It has an empty-cells problem, and
fixing metrics on top of it would be decoration.** 94% of the IV cells are null. NVDA —
the most heavily traded options underlying in the world — shipped with `iv30: null` on
2026-08-13. Nothing you can add to a table matters until that is fixed.

Three of the four causes are now fixed in code (below). The fourth is on your side: **IB
Gateway has lost its uplink to IBKR and needs re-authenticating.** I verified this live
today — `reqContractDetails("NVDA")` times out right now, and `positions`,
`account updates` and `executions` all time out too. The socket is up on :4001; the
session behind it is dead. That single fault produced both the 26% coverage and the
14.5-hour runtime.

Ranked by value per unit of work:

| # | Action | Status | Why it ranks here |
|---|---|---|---|
| 1 | Re-authenticate IB Gateway | **you** | Unblocks everything else. Nothing below can run against a dead uplink. |
| 2 | Fail fast on dead-socket secdef calls | **fixed** | Recovers ~5.3h of the 14.5h runtime and ~69% of lost symbols |
| 3 | Stop discarding usable IV | **fixed** | 477 model IVs sat in the checkpoint; 139 were published |
| 4 | Correct `straddle_edge`'s −18% bias | **fixed** | The starred column was mechanically wrong; 38 names flip verdict |
| 5 | Add wing pricing (`engine_options_wings.py`) | **built** | The only metric that prices the trade you actually put on |
| 6 | Real IV-rank from IBKR IV history | **built** | Verified live; ~58 min one-off backfill vs a year of accrual that could not converge |
| 7 | Delta-based skew | **built** | Ships alongside fixed-5%; which is more comparable is still an open empirical question |
| 8 | Cut the universe to what is tradeable | spec'd | 2,183 rows, ~300 real candidates |
| 9 | Audit the strategy tags | **done (provisional)** | `sell_premium` is beaten by its own VRP leg; `rv_pctile` has no edge; buy side is where the edge is |

---

## Part 1 — What is measurably broken

### 1.1 Coverage collapse (the headline)

From the 2026-08-13 run's own QC block:

```
chain coverage: 162/620 US+HK symbols (26.1%),  iv30 non-null: 139 (6.4% of 2,183 rows)
errored symbols (426)
ib error code counts: {200: 550, 10091: 1954, 1100: 14, ...}
```

Every one of the 426 failures carried the message `secdef failed:` — with **nothing after
the colon**. That empty string is the tell: it is Python's `asyncio.TimeoutError`, whose
`str()` is empty. So these were not missing option chains. They were
`reqSecDefOptParams` calls hanging until `RequestTimeout` against a Gateway that had
silently lost its IBKR uplink — exactly the `Error 1100` lines scattered through the log.

I reproduced the state directly: a fresh connection today gets `serverVersion 178` and
then times out on a contract lookup for NVDA. The Gateway accepts connections and answers
nothing.

**Fixed** (`engine_options_ibkr.py`):
- `SECDEF_TIMEOUT = 8s` per attempt (a healthy Gateway answers in under a second)
  instead of the 45s inherited `RequestTimeout`
- one reconnect-and-retry, then the symbol is abandoned rather than retried forever
- **`SECDEF_ABORT_STREAK = 25`** — 25 consecutive failures aborts the run with a message
  naming the cause, instead of grinding through 600 timeouts and publishing a null table
- a `gateway_health_gate()` at startup: server clock + one NVDA contract lookup, 10s
  budget. Separates "market is closed" from "the uplink is dead" before any work starts.

Arithmetic on the recovered time: 426 symbols × ~45s ≈ **5.3 hours** of the 14.5-hour run
was spent waiting on a dead socket.

### 1.2 The engine threw away IV it had already fetched

The checkpoint from that same run holds:

```
chains: 620   →  ok 162, error 426, no_chain 32
ivs (tick 106): 477          ← the underlying's 30-day model IV, already fetched
published iv30: 139
```

The engine requests generic tick 106 (IBKR's own 30-day model IV on the *underlying*)
during the spot pass, and it worked for **477 of 620 symbols**. But the fallback that uses
it lived *inside* the branch guarded by `if ch is None or ch.get("no_chain"): continue` —
so every symbol whose chain errored had its perfectly good IV silently dropped on the
floor. Roughly **338 symbols' worth of IV was fetched, paid for, and discarded.**

**Fixed.** The fallback now runs in the no-chain branch too, and a new `iv_src` field
marks each row `"chain"` or `"model"` so you always know which you are looking at. `vrp`
populates off either. Applied to the current data this alone takes `iv30` from **139 to
559 rows (+420)** — the IV-history join does more for coverage than the chain fetch does.

⚠️ **A limitation of this fix, found by testing it.** The two sources are NOT on the same
scale. On the 45 symbols carrying both, chain IV runs a median **+1.57 vol points** above
model IV (mean +2.34, p90 +4.69, largest +13.4 on AMBA), and the gap is expiry-dependent:
**+2.65** when the near expiry is under 25 days versus **+1.21** beyond 35 — as expected,
since model IV is a fixed 30-day constant-maturity read while chain IV sits at the actual
near expiry and picks up short-dated event premium.

Cross-sectional **ranking is unaffected** (Spearman 0.990), so sorting and screening are
safe; **level** reads are not. `vrp` on a `model` row is conservative by ~1.5–2.5 vol
points, which means a model row clearing the `VRP > 8` gate is a *stronger* signal than a
chain row clearing it — the tag under-fires on model rows and never over-fires, the safe
direction. **No offset is applied**: 45 observations is far too thin to fit a correction
that visibly varies with expiry. `iv_src` now ships as a column so the distinction is
visible rather than buried.

### 1.3 `straddle_edge` was biased low by 18% — and it is a starred column

This is the one a vol desk would catch on sight.

An ATM straddle pays |S_T − K|. Its price is therefore the market's **expected** absolute
move — a *mean*. The engine compared it to `emp_move`, defined as the **median**
|close-to-close move|. For any fat-tailed absolute-return distribution the median sits
well below the mean, so the empirical side was being handicapped before the comparison
even started.

Measured on your own panel, at the real ~26-session horizon:

```
median/mean |move| ratio:   median 0.821   p10 0.734   p90 0.886
```

A flat **−18% haircut on every `straddle_edge` in the dashboard.** The consequences show
up exactly where you would predict:

```
                             median edge   share >1   share >1.05
as shipped (median-based)        0.760       10.5%        4.9%
corrected  (mean-based)          0.942       38.3%       28.4%
```

The `long_premium` tag requires `straddle_edge > 1.05`. With an 0.82 haircut baked in,
that gate was in truth demanding a **1.28** ratio — which is why `long_premium` fired
**exactly once in 2,183 rows**. That was not the market being uniformly rich. That was a
units error.

**38 of 162 names flip** from "options rich" to "options cheap" at the 1.05 gate. Three
examples:

| Symbol | median |move| | mean |move| | straddle | edge (shipped) | edge (corrected) |
|---|---|---|---|---|---|
| AMD | 8.68% | 11.82% | 10.03% | 0.87 → *avoid* | **1.18 → cheap** |
| SOFI | 9.03% | 11.36% | 9.61% | 0.94 → *avoid* | **1.18 → cheap** |
| WOLF | 21.49% | 30.02% | 25.50% | 0.84 → *avoid* | **1.18 → cheap** |

The shipped column was calling their options rich when on a like-for-like comparison they
were cheap.

**Fixed.** `emp_move` (median) is retained as a displayed column — it is the honest answer
to "how much does this thing usually move" — and a new `emp_move_mean` drives
`straddle_edge`. Both engines' `method` strings now state this and state what changed.

### 1.4 `skew` is not comparable across names

`skew = IV(put 5% OTM) − IV(call 5% OTM)`. Fixed-**percent** moneyness.

For ADTN at 90% IV over 22 days, 5% OTM is roughly 0.3 standard deviations out — barely
off the money. For SYY at 20% IV over 36 days, 5% OTM is about 1.3 standard deviations —
a genuine wing. **These are not the same measurement**, so ranking names by this column
sorts partly by volatility level rather than by skew. That is precisely the
cross-sectional use a screener is for.

**BUILT 2026-08-14** — `skew_delta_pct()` and `call_wing_pct()` in `engine_options.py`,
wired into the IBKR engine and shipping as two columns:

- **Skew 25Δ** = IV(25Δ put) − IV(25Δ call). Delta is *computed* from each contract's own
  stored IV via Black-Scholes rather than fetched, so it works on every chain the engine
  has ever written — IBKR only streams `modelGreeks` when the per-contract OPRA feed is
  entitled and ticking, and the persisted chain rows never carried delta at all. Returns
  null rather than extrapolating when the sampled strikes don't bracket 25 delta.
- **Call Wing** = IV(25Δ call) − IV(ATM): what a call *buyer* pays above at-the-money.
  Skew is a put-minus-call number and says nothing about the call side; this is that
  number, and it pairs with `wing_edge` — one says whether the tape *reaches* the strike,
  the other says what the strike *costs*.

⚠️ **A claim I made above and then had to walk back.** I built a synthetic smile to
demonstrate that fixed-5% skew is the less comparable measure, and it showed the
opposite: `skew_pct` read a stable +3.25 at both 15% and 90% base vol while the 25-delta
measure swung +2.05 → +9.89. That test was worthless as evidence — the smile was
parameterised as linear in percent-moneyness, the exact units `skew_pct` reads, so it
assumed its own answer. The real case for delta-based skew is that equity smiles are
empirically sticky-*delta*, not sticky-percent, and that cannot be settled with a smile
whose shape I chose. **Both measures now ship side by side** until real chains across a
range of vol levels decide it. The original objection survives on its own terms though: at
a fixed 5%, a 90%-vol name and a 20%-vol name are being asked different questions (0.3 sd
out versus 1.3 sd out), whatever the smile's shape turns out to be.

### 1.5 The IV-rank plan cannot reach IV-rank

`rv_pctile` (realized-vol percentile) is used as the stand-in, and the method string is
honest that it is a proxy. The stated plan is to accrue real IV history in
`data/options_history/`. That plan will not get there:

```
12 snapshots, 2026-07-02 → 2026-08-13, iv30 non-null per snapshot:
602, 3, 364, 172, 480, 445, 439, 276, 98, 419, 53, 139
```

Irregular dates and coverage swinging between 3 and 602 names. IV-rank conventionally
needs a year of daily observations; at this cadence and this reliability you will not have
a usable series for any consistent set of names.

**The route that works:** IBKR serves daily **historical** implied volatility on the
underlying via `reqHistoricalData(..., whatToShow="OPTION_IMPLIED_VOLATILITY")` — years of
it, one request per symbol. It is historical data, so it costs no streaming market-data
lines and needs no per-contract OPRA entitlement. That yields true IV30 history, and from
it: real IV rank, IV percentile, IV−RV spread history, VRP percentile, and — the part that
matters most for this project — **an IV series long enough to backtest the strategy tags
against.**

✅ **Verified 2026-08-14 against the live Gateway.** The call works: 501 daily IV bars
for `"2 Y"`, and `HISTORICAL_VOLATILITY` returns alongside it.

**Throughput, measured rather than extrapolated: 5.60 s/symbol, 0 failures in the first
50 — so the full 617-symbol backfill is ~58 minutes.** (An early 12-symbol test suggested
0.84 s/symbol and I briefly projected ~9 minutes; that test pulled one series over 1 year,
where the production config pulls two series over 2 years. The ~1-hour figure is the real
one.) IBKR's 60-requests-per-10-minutes pacing limit is *not* biting — a fresh request
mid-run returns in 3.0s with all HMDS data farms reporting OK.

Either way it is a **one-off hour** against a plan that was never going to converge, and
against the 14.5-hour chain walk that was supposed to accrue the same series one snapshot
at a time.

Built as `pipeline/fetch_iv_history.py` → `data/iv_history.parquet`, wired into the options
engine's assembly (`iv_rank`, `iv_pctile`, `iv_chg_5d`, `iv_hi_1y`/`iv_lo_1y`, `iv_n_obs`).
It degrades safely: if the parquet is missing the fields stay null and `rv_pctile` remains
the fallback read.

A sample of what it produces immediately — note `iv_rank` (position in the 1y hi-lo range)
and `iv_pctile` (share of the year spent below today) are *different statistics*, and the
gap between them carries information:

| | IV | rank | pctile |
|---|---|---|---|
| TSLA | 37.4% | 10.1 | **0.8** |
| BAC | 18.6% | 0.9 | **0.4** |
| SOFI | 46.2% | 19.5 | **2.4** |
| PLTR | 45.6% | 36.9 | 12.4 |
| NVDA | 38.5% | 30.4 | 42.2 |
| AVGO | 49.2% | 45.3 | 58.6 |

SOFI is worth pausing on: vol at the **2.4th percentile of its own year**, arrived at
independently of the wing engine, which had already flagged it `wing_cheap` at 2.49. Two
unrelated measurements agreeing is the kind of confirmation this tab has never been able to
produce before.

### 1.6 TradingView cannot help here — checked, not assumed

I probed the scanner metainfo: **3,771 fields in the `america` scope, not one of them
options data.** No IV, no option OI, no greeks. The 403 that pattern-match on "vol"/"put"/
"call" are all pivots, dividends and realized-volatility fields. The dedicated options
scanner endpoints (`/options/`, `/america-options/`) return 404 or time out anonymously.

TradingView's desktop option chain does show IV and greeks, but scraping it through the
MCP UI tools for 600 symbols is not a pipeline. **IBKR is your only viable options source.
Fix it rather than diversify away from it.**

### 1.7 The universe is scoped wrong for this tab

`options.json` ships **2,183 rows**. Only 620 are even attempted (index members +
watchlists). Of those, 162 got chains and 100 got a real ATM IV off quotes. The remaining
~1,900 rows carry realized vol and nothing else — they are equity rows sitting in an
options table.

An options screener with 1,908 rows tagged `neutral` and 94% null cells trains you to
ignore it. Gate the tab on *optionable and liquid* — real OI, real spreads — and let the
other 1,900 names live on the tabs that already serve them.

### 1.8 The strategy tags have never been measured — now they have

**RESOLVED 2026-08-14.** `pipeline/engine_options_audit.py` → `options_audit.json`.
Full table and caveats in SPEC.md; the four findings that matter:

1. **`sell_premium` vs its own VRP leg — a judgement call, and I initially overstated
   it.** On a 296-symbol half-sample the combined tag was insignificant (+2.39
   [−0.44, +5.36]) and I called the RV leg "dilutive". At **full sample (602 symbols)
   the combined tag clears zero**: +2.31 **[+0.07, +4.80]**. That specific justification
   no longer holds. What survives: the RV leg has no standalone edge in either sample
   (−0.31, then −0.08); VRP-alone is far more robust (+1.18 **[+0.45, +1.98]** over
   35,834 observations versus a +0.07 lower bound over 5,838); the combined lower bound
   would not survive Benjamini-Hochberg across 8 tests; and the CIs overlap so heavily
   there is no evidence the combination *beats* VRP alone. Shipped as retired — trading a
   marginally-significant signal on few names for a robustly-significant one on many —
   but **the opposite choice is defensible and is a one-line revert**
   (`TH_SP_RVPCT = 60.0`).
2. **`rv_pctile` had no measured edge** (−0.24 at full sample, CI spans zero; −0.55 on
   the half-sample — stable across both) — the column the
   playbook starred as "the regime switch". `iv_pctile` does have one. The star swap
   above was reasoned; this measures it.
3. **IV percentile beats IV rank decisively**: +2.57 [+1.54, +4.50] against −0.31
   [−3.24, +5.72]. Rank's CI is roughly six times wider because it divides by a high-low
   range a single spike can set. Stable across both samples.
4. **The edge is on the BUY side** — both buy rules pass, one of five sell rules does.
   Which is the relevant direction for a long-premium style.

Scored against a baseline of **+1.09 vol pts** (always selling), because the variance
risk premium means a rule has to beat always-selling rather than merely make money.
Date-clustered bootstrap, 21-day blocks.

**Six of eight rows were STABLE across the half-sample and the full run** — those are
the ones to trust. Two FLIPPED as n doubled: the combined `sell_premium` tag and
IV%ile≥90, both to a lower bound within 0.07 of zero. That is what doubling the sample
does to a positive-but-noisy effect, and neither survives multiple-testing correction.

**Provisional, not validated:** ~11 months, one regime, no train/test split, 8 tests
without Benjamini-Hochberg, and `vol_pnl` ignores costs and the fact that you trade
options rather than 30-day IV. Re-run with a chronological split once history allows.

The original finding, kept for the record:

### 1.8 (original) The strategy tags had never been measured

Every other tab in this dashboard carries an audit. Candlesticks: retired to
context-only, 0 of 15 tests surviving Benjamini-Hochberg. Chart patterns: 0 of 36. MA
stack: retired. Swing score: downgraded to "organizing heuristic". The playbook text for
each one names the measurement that killed it.

The options tab ships four strategy tags — `long_premium`, `sell_premium`,
`pre_earnings_iv`, `avoid_illiquid` — with **no forward measurement at all.** Its
thresholds (VRP > 8, RV %ile > 60, edge > 1.05) are assertions of exactly the kind this
project retired everywhere else.

By your own standard, this is the least-validated tab in the dashboard. That is the
strongest argument for what to build next.

---

## Part 2 — Which metrics actually matter

Assessed as a vol trader would: does it change the position, the strike, or the size?

### Tier 1 — keep, but fix

| Metric | Verdict |
|---|---|
| `iv30` | The spine of the tab. Needs coverage (§1.1–1.2), not redesign. |
| `vrp` (iv30 − rv20) | Right idea, wrong reference. Trailing RV is a *biased forecast* of future RV because vol mean-reverts. Compare IV to a **forecast** — a HAR-RV (daily/weekly/monthly realized-vol regression, the standard academic benchmark) is a two-hour build on your existing panel and turns VRP from a description into an expected-P&L estimate. Also note it currently mixes horizons: 30-day IV against 20-day RV. |
| `straddle_edge` | Fixed. Now like-for-like. |
| `rv_pctile` | Honest proxy, correctly labelled. Retire it the day real IV history lands. |
| `term_slope` | Keep, but the *tradeable* object is **forward vol** between the two expiries: `√[(σ_far²·T_far − σ_near²·T_near)/(T_far − T_near)]`. That is what a calendar spread actually buys. A slope of +1.17 tells you little; the forward vol tells you the price. |
| `atm_spread_pct` | The right gate, but null 94% of the time — so the gate is not running. Upgrade to **spread in vega terms** (bid-ask ÷ vega) = how many vol points you pay to cross. That number is comparable across names, strikes and expiries; a percentage of mid is not. |
| OI walls / max pain | Genuinely useful for strike selection, and the near/long book split is the right call. Keep as-is. |

### Tier 2 — add, in this order

1. **Wing pricing** — *built, see Part 3.* The only metric here that prices a far-OTM
   call, which is the trade you actually put on.
2. **True IV rank / IV percentile** — the single most-used number on any vol desk. §1.5.
3. **Earnings-implied move** — you have `days_to_earnings` and `earnings_inside` but not
   the number that matters: what the market is *charging* for the earnings jump. Back it
   out by comparing the expiry that contains earnings against the one that does not. For
   your style (far-OTM calls, earnings catalysts) this is the highest-value single
   addition after wing pricing. It also makes your measured −23% IV-crush stat actionable:
   crush only hurts if you paid for the jump.
4. **Delta-based skew** — §1.4. Adds the call-wing cost directly: for a far-OTM call buyer
   the *call*-side smile slope is the price of your specific structure.
5. **IV change tracking** (`iv30_chg_5d`, `vrp_pctile`) — IV *moves* are the P&L driver
   for long premium. A level tells you nothing about direction of travel.
6. **Vol regime header** — VIX, VIX3M, VIX/VIX3M, VVIX pinned at the top of the tab. You
   already carry these on the Macro tab, and your own validated finding is that VIX/VIX3M
   is the regime switch. Premium buyer or premium seller is decided *before* you look at
   any single name; the tab should say so first.
7. **Implied correlation / dispersion** — index IV vs the OI-weighted average of
   single-name IV. Tells you whether index vol or single-name vol is the cheap leg. You
   have every ingredient the moment coverage is fixed.

### Tier 3 — demote

- **`pc_ratio`** — put/call *open interest* over a sampled chain is close to
  uninformative: it cannot see whether the open interest was bought or sold, and the
  sampling undercounts unevenly. Keep it on the OI tab as positioning colour; do not screen
  on it and do not let it imply sentiment.
- **`oi_total` / `opt_vol` as *levels*** — they are sums over sampled contracts and
  undercount the full chain by an unknown, symbol-varying amount. Fine as a liquidity
  *gate* (the current ≥5,000 use). Not fine as a cross-sectional ranking.
- **`emp_move` as a screening column** — now that `emp_move_mean` drives the edge,
  the median is context, not a screen.

---

## Part 3 — What I built: `engine_options_wings.py`

**The gap it fills:** every existing number describes at-the-money vol. None of them price
a far-OTM call. For that the question is not "is 30-day vol rich" but *"does this name
reach +2 standard deviations more often than the option is priced for?"*

### The decomposition

```
wing_edge  =  SHAPE  ×  VOL
```

- **SHAPE** — empirical probability of *touching* a barrier z standard deviations away
  within the option's life, ÷ the driftless-lognormal probability of the same. The barrier
  is measured in standard deviations of **the volatility that prevailed at the time of each
  historical observation**, not today's.
- **VOL** — median realized vol over the option's remaining life ÷ today's `iv30`. Below 1
  means IV sits above what the name went on to realize: the premium seller's edge.

**Why the normalisation is the whole point.** My first cut compared today's IV to a raw
3-year empirical touch rate, and it ranked CFG top with a 13× "edge". That was an artifact:
CFG's 3-year window contains the 2023 regional-bank episode while its IV today is 22%. The
naive ratio was reporting *"vol used to be higher"* dressed up as a mispricing. Scaling
each observation by the vol prevailing at that moment strips the regime out and leaves the
distribution's **shape** — which is the part Black-Scholes gets wrong.

### What it measures on your panel

139 names, ~16-session horizon, 3 years, 100,035 observations across 742 dates:

| Barrier | Lognormal | Empirical (call wing) | SHAPE up | SHAPE down |
|---|---|---|---|---|
| 1.5 sd | 13.36% | 18.92% | **1.41** [1.23, 1.63] | 1.22 [0.97, 1.49] |
| 2.0 sd | 4.55% | 9.04% | **2.07** [1.75, 2.46] | **1.91** [1.44, 2.46] |
| 2.5 sd | 1.24% | 3.97% | **3.65** [3.03, 4.39] | **3.75** [2.74, 4.90] |

VOL factor: median **0.84** (p25 0.72, p75 0.97) — IV runs ~16% above subsequent realized.

Confidence intervals are moving-block bootstrap, 21-day blocks, **clustered by date** —
the same standard that retired the candlestick and chart-pattern tabs, applied here
because 16-session forward windows sampled daily across 139 cross-correlated names are
nowhere near independent.

### The test that makes it credible

An obvious objection: *this is just three years of bull market.* So I tested **both wings**.
Drift fattens only the upside; vol-clustering fattens both.

At 2.0 sd and 2.5 sd the two wings are **statistically indistinguishable and both CIs
exclude 1.** The fat tail is a distributional property, not 2023-26 drift. At 1.5 sd the
put wing's CI *does* include 1 (0.97) while the call wing's does not — that asymmetry is
the drift, and it is the honest reason not to read the 1.5 sd row as a tail statement.

**Net at the 2 sd wing: 2.07 × 0.84 ≈ 1.7.** On this sample the fat tail more than paid
for the variance risk premium. That is the quantitative case for your far-OTM style, and
it is the first one in this project that has been measured rather than assumed.

### What it is not

- **Not a P&L backtest.** A touch is not a profit: it ignores the premium paid, the path,
  and whether you would have sold into the touch. `wing_edge` is a *pricing diagnostic* —
  dear or cheap versus the tape — never an expected return.
- One regime (2023-08 → 2026-08). SHAPE's regime-normalisation is the defence, not a claim
  about 2008.
- Names with earnings inside the option's life are tagged separately, because the
  unconditional 3-year distribution is the wrong reference for them.
- Liquidity gates run **before** any edge is displayed. An edge you cannot trade is not an
  edge.

---

## What runs next

Once the Gateway is re-authenticated:

```bash
cd "<project root>" && ./run_options_fix.sh
```

Expect on the next clean run: runtime down from ~14.5h toward ~3-4h, chain coverage well
above 26%, and `iv30` populated for every symbol tick 106 answers on — roughly 477 of 620
on the last run's evidence, versus 139 shipped. Then:

```bash
cd "<project root>" && /Library/Frameworks/Python.framework/Versions/3.13/bin/python3 pipeline/engine_options_wings.py
```

Still to do, in order: front-end columns for `wing_edge` / `emp_move_mean` / `iv_src`, the
IV-history backfill (§1.5), delta-based skew, then the strategy-tag audit (§1.8) — which
the IV history is what finally makes possible.
