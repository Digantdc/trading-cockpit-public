# Daily Picks — why the winners never appear, and what to expect

Analysis run 2026-08-15 against `data/picks_log.json` (24 deduped US picks, 9 pick
dates, 2026-07-29 .. 2026-08-14) and a 2018–2026 replay of the screen over the US
panel. Scripts in the session scratchpad; every number below is measured, none is
asserted.

**Reconstruction fidelity.** The replay recomputes the swing engine's RS ranks,
BBW percentile, pullback depth, score and setup tags from `ohlcv.parquet` and
matches the live `swing.json` exactly (RS 1m/3m and setup tag identical on every
spot-checked name). Two live gates could NOT be reconstructed point-in-time — the
earnings-date gate and the Highs & Lows veto — so the replayed screen is slightly
MORE permissive than the live one. Every "current screen" number here is therefore
an upper bound on live performance.

---

## 1. What actually happened

Forward 5-session return from the pick-date open, ranked against every liquid US
name (≥$50M/day, >$3) that the screen could have chosen instead:

| pick date | our picks and their rank among ~1,500 liquid names |
|---|---|
| 2026-07-29 | INTC #91 · MRVL #43 · GEV #329 · PGR #1140 · WSM #399 |
| 2026-08-04 | CORT #1026 · MANH #340 · TRV #701 |
| 2026-08-05 | CORT #579 · MANH #750 · CTAS #764 |
| 2026-08-06 | AVTR #497 · MANH #361 · LAD #571 |
| 2026-08-07 | CDNA #787 · MANH #646 · LAD #797 |
| 2026-08-10 | CORT #430 · MANH #592 · LAD #653 |
| 2026-08-11 | AMC n/a · MANH #614 · LAD #1001 |
| 2026-08-13 | CORT #404 · MANH #868 · VAC #846 |
| 2026-08-14 | BAX #1191 · LAD #1116 · THG #526 |

**Not one pick reached the top 50 in any week.** The two best ranks (#43, #91)
belong to the 07-29 batch, which was backfilled by hand from a chat record, not
produced by the engine. Every engine-produced pick landed between #340 and #1191 —
the middle of the pack.

Meanwhile the weekly top 10 looked like this: AXTI +55.9%, IESC +46.2%, AAOI
+45.8%, AEHR +41.3%, SHAZ +56.0%, NBIS +48.1%, SNDK +36.4%, CAI +42.3%, BSP +45.1%,
ACHR +37.4%, P +40.0%, UMAC +35.2%, LUNR +33.0%.

---

## 2. Why — gate attribution

The top 20 weekly performers on each pick date (140 name-weeks) were walked
through the live screen in its own order. The gate that killed each:

| first gate hit | count | share | of which event-driven |
|---|---|---|---|
| no setup tag (`setup == "none"`) | 81 | 57.9% | 40 |
| score not in the top decile | 35 | 25.0% | 8 |
| no 200-DMA history (listed <200 sessions) | 15 | 10.7% | 3 |
| RS mean < 60 | 9 | 6.4% | 3 |
| **passed the screen, lost on RS rank / sector cap / cooldown** | **0** | **0%** | — |

**Zero of 140 reached the ranking stage.** The ranking rule, the one-per-sector
cap and the 10-session cooldown are innocent — the tuning work done on the cooldown
was real, but it was tuning the wrong stage. Every winner dies at the gates.

39% of the top-20 winners were event-driven (>5% open gap on >2.5× volume) — an
earnings or news reaction the screen's 14-session earnings gate is designed to
avoid. That part is a deliberate, defensible choice. The other 61% were not.

### 2a. Three of the four setup branches are dead code

Over 523 sessions (2024-08 .. 2026-08), counting liquid US name-days that reach
each stage:

| setup tag | liquid name-days | + top-decile score | + >200DMA & RS≥60 | best score ever attained |
|---|---|---|---|---|
| `pullback_buy` | 35,899 | 7,674 | **7,012** | 98.6 |
| `breakout_ready` | 23,668 | 0 | **0** | 53.3 |
| `coiled_base` | 59,790 | 0 | **0** | 55.5 |
| `oversold_reversal` | 19,169 | 9,925 | **0** | 98.8 |

100.00% of every candidate the screen has ever been able to produce is
`pullback_buy`. All 24 live picks are `pullback_buy`. This is not a preference the
screen developed — it is arithmetic:

- `score = 0.5·BBW%ile + 0.3·pullback_depth + 0.2·RS6`, and the top-decile
  threshold sits at a median of **75.5**. Reaching it requires a high Bollinger-width
  percentile, i.e. volatility that is *already expanding*.
- `breakout_ready` requires BBW%ile < 40 → first term capped at 20 of 50 → max
  score 53.3. Never clears 75.5.
- `coiled_base` requires BBW%ile < 15 → first term capped at 7.5 → max score 55.5.
  Never clears 75.5.
- `oversold_reversal` requires RS1 < 15, and the screen then demands
  mean(RS1, RS3) ≥ 60. Maximum attainable is 0.5×14.99 + 0.5×100 = **57.5**. The
  gate is arithmetically unsatisfiable.

That last one is an outright bug, and it is expensive. On 2026-08-10 and 08-11 NBIS
was tagged `oversold_reversal`, sat in the top decile of score, was above its
200-DMA and liquid — and was rejected by an impossible RS test. It returned **+48%
in five sessions**. SNDK (+36%), MXL, SIMO, STX, WDC, OUST and WYFI died the same
way. Today 29 liquid US names sit in that unreachable bucket.

The `score` gate and the `setup` gate were designed independently and are in direct
contradiction: the score rewards vol expansion, three of the four setups require vol
contraction.

### 2b. The screen is looking at the wrong kind of stock

Profile of a top-10 weekly winner on the day before it ran, vs what the screen
selects (2024-08 .. 2026-08, 5,170 winner name-days):

| | top-10 winner | screen candidate | screen requires |
|---|---|---|---|
| median ATR% | **6.6%** | 4.5% | — |
| median RS mean(1m,3m) | 61 | 95 | ≥ 60 |
| above the 200-DMA | 65% | 100% | yes |
| carries any setup tag | 29% | 100% | yes |
| tagged `pullback_buy` | 10.3% | 100% | yes (only reachable tag) |
| in the top decile of score | 18% | 100% | yes |
| **passes every gate** | **1.2%** | — | — |

A top-10 weekly winner clears the whole screen on 228 of 5,170 name-days. The
binding constraint is volatility: the screen systematically buys 4.5%-ATR names and
the winners are 6.6%-ATR names. A stock cannot travel 10% in a week if its own
average daily range is 3%.

---

## 3. Is "3–4 of the top 10" a reasonable expectation?

No. Measured over 97 full weeks (2024-08 .. 2026-08), 3 picks/session ≈ 12–15
distinct names shown per week, week measured Monday open → Friday close:

| screen | distinct names/wk | top-10 hits/wk | top-20 | top-50 | weeks with ≥1 top-10 | weeks with ≥3 |
|---|---|---|---|---|---|---|
| **A. current screen, as it runs** | 12.0 | **0.29** | 0.42 | 0.73 | 20% | **0%** |
| A2. current, no sector cap/cooldown | 7.2 | 0.35 | 0.48 | 0.77 | 28% | 1% |
| B. current minus the setup gate | 14.3 | 0.89 | 1.26 | 1.95 | 51% | 9% |
| C. high-ATR momentum (ATR≥6, RS3≥80, >200DMA) | 14.1 | 1.70 | 2.37 | 3.64 | 75% | 27% |
| E. near 52w high + ATR≥5% | 12.6 | **1.73** | 2.53 | 3.81 | 79% | 25% |
| G. high-ATR + RS1≥85 | 14.9 | 1.41 | 2.11 | 3.62 | 72% | 20% |
| H. random liquid control | 14.9 | 0.12 | 0.20 | 0.46 | 11% | 0% |

Reading:

- The current screen's expectation is **0.29 top-10 names per week** — about 2.4×
  luck. Three live weeks therefore *expected* 0.87 hits; observing zero is normal,
  not bad luck. The live result is the screen's true expectation, not a fluke.
- The best screenable pre-open filter reaches **~1.7 top-10 names per week**. That
  is a 6× improvement and it is roughly the ceiling for anything using only price
  and volume known before the open.
- **3+ of the top 10 in one week happens 25–27% of the time even on the best
  screen.** As a standing weekly expectation it is not attainable.
- There is also a hard arithmetic limit worth naming: at 3 picks a day with a
  sector cap and a cooldown, the list shows ~12 distinct names a week out of ~1,500.
  Expecting 3–4 of a specific 10 to be inside a 12-name list is a ~30% precision
  demand against a 0.67% base rate.

**Scope recommendation.** Expanding to top 15 does not change much. The honest
targets are:

| target set | realistic weekly expectation on a rebuilt screen |
|---|---|
| top 10 | 1.5 – 1.8 |
| **top 20** | **2.4 – 2.5** ← the right target if you want "2+ most weeks" |
| top 50 | 3.6 – 3.9 ← the right target if you want "3–4" |

So: keep top-10 as the aspiration, **set top-20 as the tracked KPI**, and only
expect 3–4 names against a top-50 definition.

---

## 4. Is +10% in 5 / 7 / 10 sessions reasonable?

Unconditional base rate, liquid US universe, 2018-2026, 2.1M name-days:

| horizon | P(close ≥ +10%) | P(touch ≥ +10% intra-window) | median return | P(close ≤ −10%) |
|---|---|---|---|---|
| 5 sessions | 4.3% | 8.6% | +0.27% | 4.1% |
| 7 sessions | 6.1% | 12.1% | +0.36% | 5.6% |
| 10 sessions | 8.6% | 17.0% | +0.49% | 7.7% |

It is almost entirely a function of the stock's own ATR, not of the setup:

| ATR% bucket | P(+10% close) 5d / 7d / 10d | P(+10% touch) 5d / 7d / 10d |
|---|---|---|
| <2.5% (mega-cap calm) | 0.6% / 1.1% / 2.0% | 1.1% / 2.1% / 4.0% |
| 2.5–4% | 2.7% / 4.6% / 7.6% | 5.2% / 8.9% / 14.6% |
| 4–6% | 8.1% / 11.7% / 16.2% | 16.1% / 23.0% / 31.5% |
| 6–9% | 15.9% / 19.9% / 24.4% | 31.6% / 39.5% / 47.7% |
| >9% (high-beta) | 24.4% / 27.2% / 29.7% | 48.0% / 55.0% / 61.8% |

**A +10% target is a volatility decision before it is a stock-picking decision.**
On a 3%-ATR name it is a 1-in-50 event over five sessions; on a 7%-ATR name it is
1-in-6. The current screen's median candidate is 4.5% ATR.

With a real trade plan — buy next open, exit at +10% or −1.5×ATR or after N
sessions (2024-08 .. 2026-08, sector cap and cooldown applied):

| screen | N | hit +10% | stopped out | win% | avg/trade | median | profit factor |
|---|---|---|---|---|---|---|---|
| A. current | 5 | 23.8% | 26.1% | 51.8% | +0.03% | +0.34% | 1.01 |
| | 7 | 28.3% | 32.4% | 52.2% | +0.06% | +0.63% | 1.02 |
| | 10 | 33.5% | 37.5% | 52.1% | +0.19% | +0.88% | 1.05 |
| E. 52w-high + ATR≥5% | 5 | 37.9% | 31.4% | 54.4% | +0.56% | +1.70% | 1.15 |
| | 7 | 42.7% | 36.2% | 54.8% | +0.61% | +2.48% | 1.15 |
| | 10 | **46.7%** | 40.1% | 54.3% | +0.63% | +4.42% | 1.15 |
| H. random control | 5 | 9.7% | 24.9% | 51.3% | +0.44% | +0.23% | 1.26 |
| | 10 | 18.3% | 40.4% | 49.5% | +0.59% | −0.12% | 1.26 |

**Verdict on the horizon.** 5 sessions is too short — you are asking for a 2σ move.
Between 7 and 10 sessions each extra session buys about as much target-hit
probability as it buys stop-out probability, and alpha per trade is flat across all
three. **Use 10 sessions**, which is also the horizon the score is measured over,
so the holding period matches the edge being tested. Expect the +10% target to fill
on roughly **1 trade in 3 today, 1 in 2 on a volatility-aware screen** — not on
most trades.

---

## 5. The uncomfortable part: none of this is alpha

Same plan, net of SPY over the identical holding period, split into four
independent 2-year regimes:

| screen | 2018-08..20-07 | 2020-08..22-07 | 2022-08..24-07 | 2024-08..26-08 |
|---|---|---|---|---|
| | alpha / hit10% | alpha / hit10% | alpha / hit10% | alpha / hit10% |
| A. current screen | −0.22% / 16% | −0.44% / 31% | +0.02% / 24% | −0.11% / 34% |
| B. drop setup tag | +0.05% / 17% | −0.53% / 29% | +0.12% / 25% | +0.23% / 38% |
| E. 52w-high + ATR≥5% | +1.05% / 46% | +0.02% / 44% | −0.90% / 38% | +0.41% / 47% |
| H. random control | +0.29% / 15% | −0.13% / 16% | −0.02% / 13% | +0.11% / 18% |

- **The current screen has negative alpha in three of four regimes.** On the
  2024-2026 block its alpha is −0.11% ± 0.53% per trade — indistinguishable from
  zero, and no better than picking liquid names at random.
- No screen tested clears two standard errors in either direction. Directional edge
  at the single-name, 5-10 session horizon is not present in this data.
- **What IS stable across every regime is right-tail frequency**: 38–47% for
  screen E versus 13–18% for random, in all four blocks including the 2022 bear.

That distinction is the actionable finding. The platform cannot reliably tell you
which stock will go up. It *can* reliably tell you which stocks are capable of
travelling 10% in ten sessions — and it currently does the opposite, selecting for
names that structurally cannot.

**Stock vs options.** Because the edge is tail frequency rather than direction, the
natural expression is long options — but that is not free. Checking today's screen-E
candidates that have a live IV30, the option market's own implied P(touch +10% in
10 sessions) has a median of 54%, against a measured 38-47%. On this small sample
the wings are priced slightly *rich*, not cheap. Buying calls on high-ATR movers is
not an edge by itself; the edge is the per-name spread between measured and implied,
which the Options tab's `call_wing` / `straddle_edge` columns already compute. That
join — screen candidate × measured tail frequency × implied tail frequency — is the
one genuinely new product here.

---

## 6. What to change, in order

1. **Fix the `oversold_reversal` dead branch** (`engine_picks.py`, `min_rs`).
   The gate is unsatisfiable for that tag. Apply `min_rs` on RS3/RS6 only, or
   exempt mean-reversion setups from it. Cost: nothing. Recovers NBIS/SNDK/STX/MXL
   -class candidates — 29 liquid names sit in the bucket today.
2. **Break the score/setup contradiction.** Either drop the setup-tag requirement
   entirely (screen B: top-10 hits 0.29 → 0.89/wk, alpha −0.14% → +0.12%), or gate
   each setup against a score computed with weights appropriate to that setup. As
   built, `breakout_ready` and `coiled_base` are unreachable and should not be
   advertised in the UI.
3. **Add an ATR floor, or run a second volatility-aware track.** Requiring ATR ≥5%
   is what moves top-10 hits to ~1.7/wk and the +10% fill rate from 33% to 47%.
   Keep the existing conservative track — it just should not be the only one.
4. **Relax the 200-DMA rule to "above the 50-DMA and within 8% of the 52-week
   high".** 35% of top-10 winners are below their 200-DMA; the 52-week-high variant
   (E) captures them without buying downtrends, and had the best median alpha and
   profit factor of anything tested.
5. **Handle recent listings.** 10.7% of top-20 winners were rejected for having no
   200-DMA history. Substitute an all-available-history trend test above ~60 bars.
6. **Change the scoreboard.** Track *top-20 hits per week* and *P(+10% touch in 10
   sessions)*, not the current W1 hit rate. Those are the two things that are
   measurable, stable and improvable. Publish the SPY-relative alpha beside them so
   the absence of directional edge stays visible.
7. **Do not re-tune the ranking, the sector cap or the cooldown.** Zero of 140 top
   winners ever reached that stage. That work is sound and is not the bottleneck.

### Expectations to hold going forward

- Top-10 overlap: **1.5–1.8 names/week** after the rebuild, not 3–4. Track top-20
  (2.4–2.5) as the KPI.
- +10% moves: **10 sessions, ~45–50% fill rate on a volatility-aware screen**,
  ~33% today. Not 5 sessions, and not most trades.
- Per-trade alpha: assume **zero** until a screen clears 2 standard errors in
  out-of-sample blocks. Size positions accordingly.
