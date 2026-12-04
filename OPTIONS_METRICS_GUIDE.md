# Options + OI dashboard — every metric, what it's for, and whether it's actually useful

**Date:** 2026-08-15 · Companion to `OPTIONS_ASSESSMENT.md` (which covers *why* the rebuild
happened). This one answers: what is on the two tabs now, what does each number mean, which
strategy does it serve, and **is it real or is it decoration.**

---

## 0. A framing error I made, and the correction

I built the wing engine around "buy a far-OTM call" and called it *"the only metric that
prices the trade you actually put on."* That was my assumption about how you trade, and it
was too narrow. You also run bull call spreads — buy ATM, sell far OTM — and pick structure
from the analysis.

That changes the *reading* of the metrics, not the metrics themselves, and the direction of
the correction is important:

**A cheap wing is good news for a buyer and bad news for a spread.** In a bull call spread
the far-OTM call is the leg you **sell**. If `wing_edge > 1` — the tape reaches that strike
more often than the option is priced for — then you are **selling something underpriced**.
That is the wrong leg to be short. The exact number I built to find attractive long wings is
also the number that tells you when a call spread's short strike is a bad sale.

So `wing_edge` is not a "buy far-OTM calls" screen. It is a **wing valuation**, and which
side of it you want depends on your structure. Same for skew, gamma and VRP. Section 2 maps
every metric to every structure rather than assuming one.

---

## 1. Verdict — what is actually useful

Of ~30 columns across the two tabs, here is the honest tiering. This is the section to read
if you read nothing else.

### Tier A — MEASURED forward edge (3 metrics)

These are the only ones with a measured, date-clustered, out-of-sample-ish result against a
real outcome variable. Everything else is reasoning, not evidence.

| metric | direction | edge vs baseline | 95% CI |
|---|---|---|---|
| **IV %ile ≤ 10** | BUY vol | **+2.57 vol pts** | [+1.54, +4.50] |
| **VRP > 8** | SELL vol | **+1.18 vol pts** | [+0.45, +1.98] |
| **VRP < 2** | BUY vol | **+0.71 vol pts** | [+0.31, +1.11] |

Scored as `iv30 − realized vol over the next 21 sessions`, against a **+1.09 vol-pt
always-sell baseline** — a rule must beat *always selling*, not merely make money, because
the variance risk premium means the baseline is already positive. Moving-block bootstrap,
21-day blocks, clustered by date, 134,604 symbol-days / 602 symbols.

**Caveat that matters:** ~11 months, one regime, no train/test split, 8 tests with no
Benjamini-Hochberg. This is a first audit, not a validated edge. Treat as candidate signals.

### Tier B — structurally sound, unmeasured (8 metrics)

Correct finance, correct units, no forward test here. Use them to *choose structure and
strike*, not to decide whether to trade.

`iv30` · `straddle_edge` (units fixed) · `term_slope` · `skew_25d` · `call_wing` ·
`gex_regime` / `gamma_flip` / `gamma_peak_strike`

### Tier C — decorative, weak, or measured-useless (9 metrics)

| metric | status |
|---|---|
| **`rv_pctile`** | **MEASURED NO EDGE** (−0.24, CI spans zero). Was starred as "the regime switch". Demoted. |
| **`iv_rank`** | **MEASURED NO EDGE** (−0.31, CI ~6× wider than percentile's). Rank divides by a hi-lo range one spike sets. Use `iv_pctile`. |
| **`max_pain` / `mp_dist_pct`** | Folk metric. Assumes every contract is held to expiry, ignores that OI has two sides. Untestable here — no stored daily-OI history. |
| **`pc_ratio`** | Put/call *open interest* cannot see who bought vs sold. Not sentiment. |
| **`oi_total`** (as a level) | Stale — a strike can carry 200k contracts that stopped meaning anything months ago. Fine as a liquidity gate only. |
| **`emp_move`** (median) | Superseded by `emp_move_mean` for anything involving a straddle. Context only. |
| **`opt_vol`** (as a level) | Sampled sum, undercounts unevenly. |
| **`skew`** (fixed-5%) | Not comparable across names — 5% out is 0.3 sd on a 90%-vol name, 1.3 sd on a 20%-vol name. |
| **`rv20` / `rv60`** | Inputs, not signals. |

**Summary: 3 measured, 8 structural, 9 context-or-noise.** A dashboard is not better for
having 30 columns. It is better for knowing which 3 you can lean on.

---

## 2. Metric → strategy map

The correction from §0, made concrete. Read down your structure, not across the table.

| Metric | Long call / put | **Bull call spread** (buy ATM, sell far OTM) | Short put / put spread | Straddle / strangle | Calendar / diagonal | Covered call |
|---|---|---|---|---|---|---|
| **`iv_pctile`** ≤10 | **BUY signal** (Tier A) | Helps the long leg, hurts the short leg — net **mildly positive**, the ATM leg is bigger vega | ≤10 argues against selling | **BUY** | Low front vol favours owning the front | ≤10 = bad time to overwrite |
| **`iv_pctile`** ≥90 | argues against | favours it — you finance a rich long with a richer short | **SELL signal** | **SELL** | — | ≥90 = good overwrite |
| **`vrp` > 8** | argues against buying | mildly against | **Tier A sell** | favours short vol | — | favours overwriting |
| **`vrp` < 2** | **Tier A buy** | favours | against | favours long vol | — | against |
| **`straddle_edge`** >1 | options underprice the move → favours long | favours the long leg | against selling | **primary read** | — | against |
| **`call_wing`** (25Δ call IV − ATM IV) | more negative = cheaper wing to buy | **THE key number.** More **positive** = the strike you SELL is richer = better spread economics | — | — | — | more positive = better premium |
| **`wing_edge`** >1 | wing underpriced → **good to buy** | **BAD** — your short strike is underpriced, wrong leg to be short | — | — | — | bad to overwrite there |
| **`wing_edge`** <0.8 | wing rich → avoid buying | **GOOD** — short strike is rich | — | — | — | good overwrite strike |
| **`shape_up15`** (1.5sd) | — | **use this one, not 2.0sd** — a call spread's short strike usually sits ~1–1.5 sd out | — | — | — | matches typical overwrite distance |
| **`term_slope`** | negative = front elevated, avoid owning front | — | — | — | **primary read** — but see §4, use forward vol | — |
| **`skew_25d`** | puts vs calls relative cost | tells you whether call side is bid | positive = puts expensive to buy, good to sell | — | — | — |
| **`gex_regime`** | short-gamma = moves amplify, favours long premium | long-gamma near your short strike = pin risk **helps** you | long-gamma = dampened, favours short | short-gamma favours long vol | — | long-gamma helps |
| **`gamma_peak_strike`** | — | **pick your short strike at/near it** — densest hedging flow, strongest pin | — | — | — | best overwrite strike |
| **`days_to_earnings`** | earnings inside = IV crush risk | crush hits both legs, partially self-hedging | — | crush kills long straddles | — | — |
| **`atm_spread_pct`** | gate first | gate first — you cross twice | gate | gate | gate | gate |

**The three rows that change most for spreads vs outright longs** are `wing_edge`,
`call_wing` and `shape_up15`. For an outright long you want a cheap wing. For a spread you
want a **rich** wing to sell and you want the short strike where gamma pins it.

---

## 3. Options tab — every metric

Fill counts are from the live 2026-08-15 publish (2,181 rows; chain coverage 150/620 after
the Gateway outage, so chain-derived columns are thin — see §5).

### Volatility level and rank

| column | fill | what it is | why it matters |
|---|---|---|---|
| `iv30` | 567 | ATM implied vol, ~30d, annualized % | The price of optionality. Everything else is relative to it. |
| `iv_src` | 567 | `chain` (real quotes) or `model` (IBKR tick-106 on the underlying) | **Not the same scale**: chain IV runs a median +1.57 vol pts above model IV, +2.65 when the near expiry is <25d. Ranking is unaffected (Spearman 0.990); **level reads are not**. |
| `iv_rank` | 614 | position in own 1y hi-lo range | ⚠ **Measured no edge.** One spike sets the range you divide by. |
| **`iv_pctile`** | 614 | share of the past year spent below today's IV | ★ **Tier A.** The regime switch. ≤10 = cheapest decile of this name's own vol. |
| `iv_chg_5d` | 614 | 5-session change in IV, vol pts | Direction of travel. Level says what vol costs; this says which way it's moving — the actual P&L driver on a long-premium position. |
| `rv20` / `rv60` | 2181 | realized vol, 20/60 sessions | Inputs. |
| `rv_pctile` | 2181 | realized-vol percentile | ⚠ **Measured no edge** (−0.24). Was the old IV-rank proxy. Superseded. |

### The variance risk premium

| column | fill | what it is | why it matters |
|---|---|---|---|
| **`vrp`** | 567 | `iv30 − rv20` | ★ **Tier A both ways**: >8 sell (+1.18), <2 buy (+0.71). |

**Known weakness:** trailing RV is a biased forecast of *future* RV because vol
mean-reverts, and it mixes horizons (30d IV vs 20d RV). A HAR-RV forecast would turn VRP
from a description into an expected-P&L estimate. Not built — flagged in §6.

### Expected vs actual movement

| column | fill | what it is | why it matters |
|---|---|---|---|
| `exp_move` | 140 | ATM straddle ÷ spot, % | What the market charges for the move to near expiry. |
| `emp_move` | 2181 | **median** \|move\| over the same horizon, 3y | The typical move. Context. |
| `emp_move_mean` | 2181 | **mean** \|move\| | The like-for-like counterpart of a straddle, which prices E\|move\|. |
| **`straddle_edge`** | 140 | `emp_move_mean ÷ exp_move` | >1 = options historically underpriced this name's moves. **Units bug fixed 2026-08-14** — it used the median against a mean-priced instrument, a flat −18% haircut. Median edge went 0.76 → 0.90, and `long_premium` went from firing once in 2,183 rows to 4. |

### Surface shape

| column | fill | what it is | why it matters |
|---|---|---|---|
| `term_slope` | 25 | IV(far) − IV(near) | Negative = front elevated = event risk. **Use forward vol instead** (§6). |
| `skew` | 47 | IV(5% OTM put) − IV(5% OTM call) | ⚠ Fixed-percent moneyness → not comparable across names. |
| `skew_25d` | **7** | IV(25Δ put) − IV(25Δ call) | Desk standard. Delta computed from stored IV, so it works on any chain the engine wrote. **Nearly empty — see §5.** |
| `call_wing` | **8** | IV(25Δ call) − IV(ATM) | **The spread-seller's number.** What you're paid above ATM for the strike you sell. **Nearly empty — see §5.** |

### Wing pricing (`options_wings.json`, 117 rows)

`wing_edge = SHAPE × VOL`, decomposed so the two forces read separately.

- **SHAPE** = empirical P(touch a barrier z sd away inside the option's life) ÷ lognormal
  P(same), with the barrier measured in **the vol that prevailed at the time of each
  observation** — that strips out the vol regime and leaves the distribution's shape.
- **VOL** = realized vol over the option's life ÷ today's IV. <1 = the premium seller's edge.

**Measured**, date-clustered bootstrap, ~100k observations over 742 dates:

| barrier | lognormal | SHAPE up | SHAPE down |
|---|---|---|---|
| 1.5 sd | 13.4% | 1.41 [1.24, 1.63] | 1.20 [0.97, 1.46] |
| 2.0 sd | 4.6% | **2.07 [1.75, 2.46]** | **1.91 [1.44, 2.46]** |
| 2.5 sd | 1.2% | **3.65 [3.03, 4.40]** | **3.75 [2.74, 4.90]** |

**Why both wings matter:** drift fattens only the upside; vol-clustering fattens both. At
2.0 and 2.5 sd the wings are statistically indistinguishable and both exclude 1 — so the fat
tail is a distributional property, not 2023-26 bull drift. At 1.5 sd the put wing's CI
includes 1 and the call wing's does not; **that asymmetry is drift**, which is exactly why
the 1.5 sd row (the one relevant to your spread's short strike) should be read as a trend
statement, not a tail statement.

**Two exclusions found by inspecting the ranked list rather than trusting it:**
- `deal_pinned` — AES topped the list at 11.35 while pinned at a $14.70 takeout price. Deal
  stocks are step functions, not diffusions.
- `drift_driven` — a fat up-wing with a thin down-wing (AEP 3.52/0.72, CEG 2.37/0.62) is a
  stock that trended, not a fat tail. 12 names excluded.

**`wing_edge` is a PRICING diagnostic, not an expected return.** A touch is not a profit: it
ignores the premium paid, the path, and whether you'd have sold into the touch. Never size
off it.

---

## 4. OI tab — every metric

1,451 rows. The tab used to show *where* positions sit and nothing about what they oblige
the other side to *do*. That was the biggest gap and it's what the gamma layer fixes.

| column | fill | what it is | why it matters |
|---|---|---|---|
| **`gex_regime`** | 853 | long_gamma / short_gamma | ★ Read this **before** the walls. Long gamma: dealers sell strength and buy weakness → **moves dampen**, and that is what a pin actually is. Short gamma: the reverse → **moves amplify**, which is why a name can trend violently straight through strikes that look like resistance. **A wall in a short-gamma name is not a wall.** Live split: 544 long / 309 short. |
| `gex_1pct_musd` | 853 | net dealer $-gamma per 1% move, $m | The size behind the regime. ≤90d only — gamma scales ~1/√T, LEAPS carry almost none. |
| `gamma_flip` | 366 | spot where net gamma crosses zero | The regime boundary. Above it hedging stabilises, below it destabilises. It moves as the book changes — **it is not a support line**. |
| **`gamma_peak_strike`** | 853 | strike with the most absolute $-gamma | Densest hedging flow = the real pin candidate, and **the best short strike for a call spread or an overwrite**. Better than max pain: it weights by gamma dealers must actually hedge, not by raw intrinsic value. |
| `oi_notional_musd` | 1451 | OI × 100 × spot | A 200k-contract wall on a $5 stock and 20k on a $500 stock are the same bet; the raw count makes the first look 10× bigger. |
| `vol_oi` | **29** | today's volume ÷ standing OI | >1 = more traded today than the entire existing book = new positioning, not churn. Best quick "is something happening here" filter. **Empty — Friday after-hours, see §5.** |
| `oi_chg` | **0** | OI change vs prior snapshot | The level of OI is mostly stale; what got *opened* is the news. **Empty — see §5.** |
| `max_pain` / `mp_dist_pct` | 1441 | strike minimising intrinsic payout | ⚠ **Folk metric, demoted.** Assumes all OI held to expiry; ignores that OI has two sides. Use `gamma_peak_strike`. |
| `pc_ratio` / `oi_bias` | 1451 | put/call OI ratio | ⚠ Cannot see who bought vs sold. Positioning colour only. |
| `c_strike` / `c_oi` / `c_iv` etc. | ~1450 | top-5 OI strikes per side, near and long books | The walls themselves. Near book (≤90d) has pin power; long book is sticky institutional positioning with ~zero pull. |

### ⚠ The gamma caveat you must not skip

**The sign is an ASSUMPTION, not a measurement.** Open interest never records who is long
and who is short — every contract has both sides. The convention used (dealers long calls,
short puts) is a heuristic from typical customer flow, and it **inverts** for covered-call
ETFs and heavily overwritten single names where customers are net call *sellers*.

**Levels are understated** because the chain is sampled. Gamma concentrates near spot and
the sampler is centred there, so the profile *shape* and the flip level survive sampling
better than the magnitude. **Compare a name against its own history, not against other
names.**

---

## 5. What is empty right now, and why

The 2026-08-15 run hit a **Gateway sec-def outage** ~150 of 620 symbols in. The abort guard
fired correctly (verified: secdef failed at both 8s and 20s from a fresh connection while
existing market-data streams kept flowing). Consequences:

| column | fill | cause | fix |
|---|---|---|---|
| `skew_25d` | 7 | **Real limitation.** The chain sampler doesn't reach far enough out for 25 delta on most names, and the code correctly refuses to extrapolate off the sampled smile. | Widen the strike band — a sampling-budget change, not a math fix. |
| `call_wing` | 8 | Same. | Same. |
| `atm_spread_pct` | 0 | After-hours: no live bid/ask. | In-session run. |
| `vol_oi` | 29 | Friday after-hours, option volume ≈ 0. | In-session run. |
| `oi_chg` | 0 | First run in the new snapshot format — **and I had a real bug**, reading key `chains` instead of `symbols`. Fixed. | Populates next run. |
| chain columns generally | 150/620 | Gateway outage. | `./run_options_fix.sh` resumes from checkpoint, fetches only the ~470 missing. |

**Be blunt about this: two of the metrics most relevant to your spread trading —
`call_wing` and `skew_25d` — are effectively not working yet.** They are correct code
against a chain sample that is too narrow. That is the single highest-value fix outstanding.

---

## 6. What I'd actually change next, in order

1. **Widen the strike sample** so `call_wing` / `skew_25d` populate. These are the spread
   trader's core numbers and they're at 7–8 rows. Highest value.
2. **Add `shape_up15` to the options tab** and label it as the call-spread short-strike
   read. The wing engine already computes it; it just isn't surfaced.
3. **Forward vol** between the two expiries — `√[(σ²far·Tfar − σ²near·Tnear)/(Tfar − Tnear)]`
   — instead of raw `term_slope`. That is what a calendar actually buys.
4. **HAR-RV forecast for VRP** so it compares IV to a *forecast* of realized vol rather than
   a trailing one. Turns VRP into an expected-P&L estimate.
5. **Earnings-implied move** — back out the earnings jump by comparing the expiry containing
   earnings against the one that doesn't. You have `days_to_earnings` but not the number
   that matters.
6. **A spread P&L backtest.** Everything in Tier B is unmeasured. `wing_edge` and
   `call_wing` should be tested against actual spread returns, not touch probabilities.
7. **Re-run the audit with a chronological train/test split** once IV history is long enough.

---

## 7. Honest bottom line

The tab went from **94% empty cells and a units bug in its headline column** to a working
instrument with three measured signals and a dealer-positioning layer. That is real progress.

But: **three of ~30 columns have measured forward edge, and the audit behind them is
provisional** — one regime, no train/test split, no multiple-testing correction. The gamma
layer is standard desk practice and structurally sound, but it is **unvalidated here** and
rests on a dealer-sign assumption that can invert. The two columns most relevant to your
spread trading are 97% empty.

Trade off `iv_pctile`, `vrp` and liquidity gates. Use `gex_regime`, `gamma_peak_strike`,
`straddle_edge` and `call_wing` to pick structure and strike **once you've decided to
trade**. Treat everything in Tier C as context. And don't size off `wing_edge` — it prices
a barrier, not a P&L.
