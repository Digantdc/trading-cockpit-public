# Options STRATEGY board — how to read it

Source: `pipeline/engine_options_strategies.py`, `pipeline/options_structures.py`.
Column tooltips live in `web/app.js` (`optstrat` tab). Data checked against
`web/data/options_strategies.json` as_of 2026-08-28 (960 rows, 120 symbols).

---

## 1. What the board actually is

For every symbol with a banked chain it prices **24 named structures** at **4 expiry
rungs** (near ~21d, mid ~55d, far ~120d, leaps ~300d) off real listed strikes, then
scores each one **twice**:

    P(model)  = probability of profit implied by the options' OWN IV   <- broker "win rate"
    P(emp)    = the same probability measured on the stock's REALISED returns
    Edge      = P(emp) - P(model)

Only the best 8 rows per symbol survive into the file. Everything below is downstream
of that ranking.

---

## 2. Every column

**The board was cut from 29 data columns to 15 on 2026-08-30.** Nine were deleted
outright, five now ship off by default. Nothing measured was lost — every removed number
is on a hover of the column that absorbed it.

### The 15 that stayed

| Column | Plain English | Exact definition | Units |
|---|---|---|---|
| **Structure** | Which strategy | One of 24 templates on real listed strikes. A red ⚠ = failed the liquidity gate | — |
| **View** | What it bets on | bullish / bearish / neutral | — |
| **Expiry** | Which rung | near ≥21d · mid ≥55d · far ≥120d · leaps ≥300d, plus actual DTE | days |
| **Edge** | Measured − implied probability | `P(emp) − P(model)`. ⚠ when Vol Fit ≥1.4. Hover: independent windows + vol fit | pp |
| **P(emp)** | How often it historically finished profitable | Own realised returns, drift removed, moment-matched to today's IV. Hover: P(model) | % |
| **Exp P&L** | Average dollar outcome | Mean payoff across those windows, net of entry cost | **$/LOT** |
| **Return/Risk** | Average outcome per dollar at risk | `Exp P&L ÷ max loss`, as a percent. Blank if loss unbounded | % |
| **Net $** | Cost to open | Debit +, **credit −** (green = you're paid), at bid/ask mid | **$/LOT** |
| **Max Loss** | Worst case at expiry | ∞ = naked short leg. Hover: what a 5th-percentile bad day costs, as a share of this | **$/LOT** |
| **Θ %/day** | How fast the clock runs | `theta ÷ max loss`. "−2.3% = each day costs 2.3% of what I can lose". Positive = paid to wait | %/day |
| **Carry** | The trade's identity in one word | **paid** = theta positive, collecting to carry move risk. **rent** = paying for convexity. Plus long/short vol | chip |
| **IV** | Vol you are paying | Mean IV across the legs | % |
| **Spread** | Round-trip execution cost | Widest leg bid/ask % of mid — **you pay it twice**. Hover: thinnest short-leg OI | % |
| **Breakeven** | Where P&L crosses zero | Found by scanning the payoff, so ratios and multi-kink structures are right | $ |
| **Legs** | The actual contracts | sign / right / strike / DTE | — |

### The 9 deleted, and where each one went

| Removed | Measurement that killed it | Folded into |
|---|---|---|
| **Liquid** | **1 distinct value on 960 rows.** The gate runs before scoring and the per-symbol cap drops every failing row, so it could only ever say "ok" | red ⚠ on **Structure** when a row does fail |
| **5th %ile** | Ran **91–100%** board-wide (median 94%, a third at exactly 100%) | hover on **Max Loss** |
| **P(model)** | `Edge = P(emp) − P(model)` — three columns, two independent numbers | hover on **P(emp)** |
| **n eff** | `history ÷ dte` with history ~2,500 bars for every name, so it restated the expiry rung (ρ −0.884 with DTE) | hover on **Edge**; a gated row now arrives blank, which says it better |
| **Vol Fit** | Real and independent, but never something to *sort* on — it qualifies the cell beside it | ⚠ + hover on **Edge** |
| **Short OI** | **94% blank** — a board this heavy in bought premium mostly has no short leg | hover on **Spread** |
| **Θ raw / ν raw / Γ raw** | Exact duplicates of the ÷risk versions; kept "for tie-out", but **Legs** already names the contracts | deleted; Legs covers it |

### The 5 that ship off by default

**Max Gain** (91% blank — most of this board is uncapped), **ν/Risk**, **Γ 1%**, **Δ**
(View states direction already: bullish median +55, bearish −43, neutral +1.5), and
**Flat In** (96% of rows are one of two states, and 426 of 429 delta-neutral rows are
exactly the rows View calls "neutral").

All five are one click away under **⚙ Columns**, and your choice sticks. This is a new
`offByDefault` flag, not the old `hideNarrow` — `hideNarrow` only fires below 1100px, so
columns "demoted" that way were still sitting in the full-width view they were demoted
out of.

### Why Θ %/day survived the greek cull

It is the only greek that changes a decision. −5%/day and −0.8%/day are a 20-session
thesis and a 120-session one, and you cannot read that off DTE alone. Vega, gamma and
delta all describe the same long-premium position that **Carry** already names in one
word.

## 3. The mental model — read a row in this order

    1. Liquid   -> gated? stop. A structure you can't exit has no EV worth ranking.
    2. Carry    -> "paid" or "rent"? This is the trade's identity in one word.
    3. Edge     -> is it big, and is n eff >= 40 behind it?
    4. EV/Risk  -> does expectancy agree with probability? (they routinely don't)
    5. 5th %ile -> can you actually sit through the bad case?
    6. Flat In  -> are you exposed to what you meant to be exposed to?

**Win rate and EV disagree, and EV is the one that pays.** The engine's own worked
example: a short strangle showed a 76.5% win rate with NEGATIVE expected value. That
is the short-premium trap in one line — win small often, lose big rarely.

**"Flat In" is a choice of what to own, not free money.** The PDE ties the greeks:

    theta = -0.5 * sigma^2 * S^2 * gamma      (for a delta-hedged book)

So long gamma ALWAYS costs theta. A theta-neutral position at low rates is also
gamma-neutral — it has no convexity left, and what remains is a leveraged share
position. The synthetic (long ATM call + short ATM put) reads ΓΘν flat with delta 100
because put-call parity makes it the stock. **Vega-neutral + theta-neutral + long gamma
is impossible.** If a screen offers it, the greeks are stale.

---

## 4. Worked example — ABBV long strangle, before and after the fix

    Spot 255.48, 56 days.  +1 Oct-23 275C @ 2.75   +1 Oct-23 240P @ 3.62
    Net $ 637 debit per lot = Max Loss.  Breakevens 233.63 / 281.37
    P(model) 31.3%   <- unchanged: this comes off the legs' own IV

                          BEFORE            AFTER
    Board rank            2 of 960          541 of 960
    P(emp)                52.1%             30.8%
    Edge                  +20.8pp           -0.5pp
    Exp P&L               +859 / lot        -2 / lot
    P&L/Risk              +1.35             -0.000
    sd_ratio              (not shipped)     1.52   <- the width error corrected
    5th %ile              -637              -637   (= full max loss)
    n eff                 44                44
    Flat In  Δ      Carry  rent, long vol

Read the "after" column. P(emp) 30.8% against P(model) 31.3% is **the correct answer for
a fairly priced listed option** — the market's number and the stock's own history agree
to half a point. The +20.8pp was `sd_ratio` 1.52 and nothing else.

Two things to notice that did *not* change. The **5th percentile equals max loss**: for a
long strangle the bad case IS total loss, because "the stock did nothing" is a common
outcome, not a rare one. And the old **P&L/Risk of 1.35 was the tell** — it claimed +135%
expected return in 56 days on an ABBV strangle. When that ratio looks like free money,
the distribution is mis-scaled; it is never the trade.

## 5. Is a green Edge better to trade?

**Yes — positive is better than negative, and that is now a real statement.** Edge is a
signed comparison: `P(emp) − P(model)`. Positive means the stock has historically
finished profitable on this payoff MORE often than the option's own IV is charging you
for; negative means less often, i.e. the option is expensive for what it delivers. There
is no reading under which negative is preferable — a negative-edge row is one you would
rather be on the other side of, and if the structure has a mirror image (sell the
vertical instead of buying it) the board will usually be showing you that mirror
separately.

**But before 2026-08-30 the column could not support that reading at all**, because it
was positive on 100% of rows. What follows is what was wrong, and what changed.

### What was wrong
`empirical_pop()` rescaled each historical window by `iv / vol_at`, where `vol_at` was
the **20-day trailing realised vol at the window's start**. The intent was to reprice
history at today's IV. It did the opposite. Measured across 213 symbol-expiry pairs:

    rescaled empirical sd / implied sd:  p10 1.15   MEDIAN 1.28   p90 1.51
    above 1.0:                           213 of 213  (100%)

The empirical distribution came out ~28% wider than the one the options were priced off,
so anything paying on a big move scored a large fake edge. Cause: `vol_at` is a **noisy,
mean-reverting** estimate sitting in a **denominator**. A quiet trailing 20 days makes
`vol_at` small, so `iv/vol_at` is large — and a quiet trailing 20 days is also exactly
when the following window comes in more volatile than `vol_at` implies. Estimation error
and mean reversion pushed the same way instead of cancelling, and the scale factor was
uncapped (3.5× observed on ABBV).

The inflation reproduced the entire edge on its own. ABBV, width ratio 1.53×:

    sd 0.0924 (implied)         -> P(profit) = 31.6%   [board P(model) 31.3%]
    sd 0.1414 (1.53x inflated)  -> P(profit) = 51.2%   [board P(emp)   52.1%]

Excess kurtosis of that distribution was 0.3 — essentially normal. No fat-tail story was
involved. It was a variance error start to finish.

### The fix — three parts, each separately defensible
1. **Winsorise the denominator** at its own 5th/95th percentile, so a handful of
   unusually quiet windows cannot manufacture tails.
2. **Moment-match**: after standardising, rescale the whole distribution so its standard
   deviation is **exactly** `iv * sqrt(T)`. This removes the level error by construction
   instead of hoping the per-window rescale lands there. What survives to carry edge is
   then purely the **shape** — skew and kurtosis — which is what Black-Scholes gets wrong
   and the only thing that ever could carry edge.
3. **Martingale dedrift**: shift so `E[S_T] = S*exp(rT)` measured **on the sample**,
   rather than assuming the lognormal identity `mu = rT − sigma^2/2`. On a fat-tailed
   sample that identity leaves residual positive drift, quietly favouring calls, strips
   and every other upside structure.

Each row now ships `sd_ratio` — the width error the moment-match corrected — so the bias
is monitored per row instead of re-measured by hand.

### What changed on the board

| | before | after |
|---|---|---|
| Edge, median | **+9.7pp** | **+0.2pp** |
| Edge, quartiles | +7.1 / +12.4 | −1.8 / +1.6 |
| Rows with positive edge | **100%** | **53%** |
| P&L/Risk, median | +0.300 | **+0.000** |
| Rows with positive P&L/Risk | 99% | 35% |

53% positive is what an unbiased measure should look like. The median row now has no
edge, which is the correct answer for fairly priced options.

Median edge by structure, before → after:

    long_strangle    +10.6 -> -0.2      iron_butterfly    +3.3 -> +7.4
    long_straddle    +10.2 -> +0.0      covered_call      +4.0 -> +6.2
    strip            +10.1 -> +0.3      put_butterfly     +4.1 -> +6.1
    strap             +9.7 -> -0.4      synthetic_long    +4.1 -> +4.7
    short_put        +24.6 -> -1.9      iron_condor       +3.3 -> +1.9

The entire long-vol block collapsed to zero — it was pure artifact. What rose is the
short-premium / pinning family, which is consistent with the variance risk premium this
platform already measured on the Options Scanner (VRP > 8 worth +1.18 vol points).

### How to read Edge now
- **Sign is meaningful.** Positive = the distribution's shape favours you at this price.
- **Size is small.** Median pick is +2.2pp with P&L/Risk +0.010. That is a thin edge, not
  a free lunch, and it is before commission and before the round-trip spread.
- **Always read it with `n eff` and `sd_ratio`.** A +5pp edge on 44 independent windows
  with `sd_ratio` 1.5 is a weaker claim than +3pp on 119 windows at `sd_ratio` 1.1.
- **Still no forward validation.** Entry is today's price, exit is modelled at expiry
  intrinsic. Nothing here has been tested against realised P&L.

---

## 6. Do all the columns earn their place?

Spearman correlations on the 960 corrected rows. Redundancy found, and what to do:

| Finding | ρ | Verdict |
|---|---|---|
| **5th %ile ↔ Max Loss** | **+0.995** | Nearly the same column. Identical in 12% of rows; median ratio 0.93 elsewhere — a "bad day" costs 93% of max loss. **Re-express as % of max loss**, where it becomes the useful sentence "long premium has no soft landing." As raw dollars it is noise beside Max Loss. |
| **Net $ ↔ Max Loss** | −0.949 | For long premium, `max loss = −net cost` by identity. Keep both (credit vs debit matters; they diverge for spreads) but they are near-duplicates on a long-premium board. |
| **n eff ↔ DTE** | −0.884 | `n_eff = history ÷ dte`, and history is ~2,500 bars for nearly every name — so **n eff is mostly a restatement of the expiry rung you already see.** Its only real information is the exception: newly listed names. |
| **Exp P&L ↔ P&L/Risk** | +0.911 | Keep both. Dollars size the trade; the ratio compares a $600 strangle with a $9,000 one. |
| **Θ ↔ ν** | −0.784 | Two views of "how much premium you own". Keep — the signs are what the Carry chip is built from. |
| **\|ν\| ↔ Close** | **+0.837** | **Raw greeks are dominated by the share price, not by the trade.** `|vega| ÷ |net cost|` vs close drops to **+0.028**. A scale-free vega would say far more than the raw number. Same issue on Θ (+0.763) and Γ (−0.692). |
| **Δ ↔ View** | — | View determines delta almost completely: bullish median +55, bearish −43, neutral +1.5. Δ's only extra information is magnitude for sizing. |
| **Flat In ↔ View** | — | **96% of rows show only "(none)" or "Δ"**, and 426 of 429 neutral rows are delta-neutral. The chip is very nearly a restatement of View. Demote. |
| **Carry** | — | 98% of the current board is `rent / long vol`, so it is near-constant *today* — but that is the old biased selection, not a property of the column. Keep; it should spread out after a clean rebuild. |
| **P(model) ↔ Edge** | +0.105 | Good — near-independent, as the reference point should be. Keep. |
| **sd_ratio ↔ Edge** | −0.307 | **New and non-redundant.** Rows that needed the biggest correction lost the most edge. Worth surfacing as a data-quality column. |
| **Max Gain / Short OI** | — | 91% and 94% blank, because the board is nearly all long premium. Keep (they bind when short legs exist) but they are dead weight in the default view — good `hideNarrow` candidates. |

### Changes shipped 2026-08-30

All five, plus two bugs the work exposed. Verified on the 960-row board.

| # | Change | Before | After |
|---|---|---|---|
| 1 | **5th %ile → % of max loss** | ρ +0.995 vs Max Loss | **ρ +0.441** |
| 2a | **Θ/Risk** replaces raw Θ for sorting | ρ −0.743 vs Close | **+0.012** |
| 2b | **ν/Risk** replaces raw ν | ρ +0.815 vs Close | **+0.018** |
| 2c | **Γ 1%** (delta per 1% move) replaces raw Γ | ρ −0.683 vs Close | **+0.008** |
| 3 | **Flat In demoted** to `hideNarrow` | full slot for a 96%-two-state column | off the narrow view |
| 4 | **Vol Fit** (`sd_ratio`) shipped as a column | not visible | visible, ρ −0.37 vs Edge, −0.11 vs Close |
| 5 | **Evidence gate** | far/leaps printed edges off 1–4 windows | empirical columns **blanked**, mechanics kept |

Raw Θ / ν / Γ are kept as `Θ raw`, `ν raw`, `Γ raw` behind `hideNarrow`, so a number can
still be tied out against a broker screen.

**Gamma is the exception to the risk-denominator rule.** Dividing gamma by max loss made
it *worse* (−0.566), because gamma scales as `1/S`. Multiplying by spot is both the fix
(+0.008) and the standard desk convention.

### Two bugs found while doing it

**(a) The Edge column's green was inverted.** `heat: [12, -6]` — a negative span shades
the *smallest* values greenest. The board was rendering a +2.6pp row at full green and a
+7.4pp row paler, i.e. the exact opposite of what the column means; and the centre of 12
came from the pre-fix distribution whose +9.7pp median was the vol-normalisation bug.
Now `heat: [0, 3]`, centred on zero. `Exp P&L` and `P&L/Risk` carried the same inversion
and are now `[0, 200]` and `[0, 0.05]`.

*Other tabs carry negative heat spans too. Most are deliberate (`Spread %`, `Rating`,
`Cheap` — lower genuinely is better there), but `GEX $M` `[0, -50]` and `Edge Up/Dn`
`[10, -10]` are worth a look on the same grounds. Not touched.*

**(b) `P&L/Risk` and the new `5th %ile` were dividing by a scan boundary on unbounded
rows.** `max_loss_profit()` scans a bounded price grid, so it returns a *finite* worst
case even for a naked short leg. TXN's naked short straddle sat at board rank 2 reading
"a bad case costs **6%** of my risk" — where 6% was a share of an arbitrary grid edge and
the true answer is *unbounded*. The `P&L/Risk` tooltip had claimed these were blank since
the column shipped; 6 of the 14 unbounded rows carried a number. `risk` is now gated on
`loss_unbounded`, and all 14 are correctly blank.

### The far and leaps rungs — why they are now gated

`n_eff = history ÷ dte`, and the thin-history bar is `n_eff ≥ 40`. With ~2,500 bars:

    near   21d  -> n_eff ~119   clears 40  OK
    mid    56d  -> n_eff  ~44   clears 40  OK (barely)
    far   126d  -> n_eff  ~19   CANNOT clear it, ever
    leaps 322d  -> n_eff   ~7   CANNOT clear it, ever

Those two rungs were structurally incapable of clearing their own evidence bar at any
name on any day. Observed values were worse still — far shipped n_eff 2–4 and leaps
shipped **n_eff 1**, because those rows landed on recently listed names. A probability
computed off one independent observation is not a measurement, and printing it beside a
mid-rung row computed off 44 invited exactly the comparison it cannot support.

**The rows are kept, not dropped.** Cost, max loss, breakevens, greeks, P(model) and the
liquidity verdict are all real at 322 days and do not depend on price history at all —
and your options sleeve runs to 8–9 months, which *is* the far/leaps range. So a LEAPS
row still shows what the trade is. What it no longer does is claim to know how often it
wins: `P(emp)`, `Edge`, `Exp P&L`, `P&L/Risk`, `5th %ile` and `Vol Fit` come back blank,
with a ⚠ on `n eff` explaining why.

The gate is `n_eff` itself rather than a bucket name, so a recently listed name is caught
in the near and mid rungs too. On the current board it blanks 56 rows: all 15 far, all 13
leaps, and 28 short-history rows in near/mid.

## 7. Standing caveats from the engine itself

- **Today's board is a DEMO surface.** Real 2026-08-28 spot and real IBKR 30-day IV, but
  the **smile shape and bid/ask are modelled**. Structure mechanics, greeks and the
  empirical distributions are real; the prices are not. The banner says so on the tab.
- **The re-score is partial.** The US chain store (`data/chain_history`) was empty, so the
  board could not be rebuilt from source. The empirical half was re-scored in place on
  the 960 shipped rows — but the **selection is still the old biased top-8 per symbol**,
  so structures the biased ranking discarded (verticals, condors, short premium) could
  not be reconsidered. A full rebuild happens on the next in-session US options run.
- **Nothing here is validated.** Entry is today's price, exit is modelled at expiry
  intrinsic, no forward P&L test exists — that needs historical option *chains*, which
  nothing stored before 2026-08-29.
- **No bootstrap.** Every other measured tab on this platform is held to a moving-block
  bootstrap standard. This one is not; `n eff` and `sd_ratio` are the only uncertainty
  signals shipped.
- **European exercise assumed.** Deep ITM American puts, and calls into a dividend, carry
  early-assignment risk this engine does not model.
- **Calendars are understated** — the back leg is valued at intrinsic, so read their
  payoff as a floor.
- **Greeks priced at r = 0**, validated against TradingView's builder on NVDA Sep-11
  217.5C (delta 50.67 vs 50.40, vega 16.31 vs 16.37).

---

## 8. How to use it now

1. Pick the name and the view somewhere else (Swing, Options Scanner VRP, Patterns).
2. Come here filtered to that symbol, read **Liquid → Carry → P&L/Risk → 5th %ile**.
3. Treat Edge as a real but **thin** signal: sign is meaningful, magnitude is small, and
   it is pre-cost. Read it with `n eff` and `sd_ratio`.
4. **Ignore the near/mid vs far/leaps comparison** — the long rungs have no evidence
   behind them.
5. Re-check after the next live options run, when the selection is rebuilt rather than
   inherited from the biased ranking.
