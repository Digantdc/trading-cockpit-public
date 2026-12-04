# Daily Picks — project state

Resume file. Read this first; do not re-derive the design.

## TWO TRACKS + the gap audit (2026-08-15 — read this before touching the screen)

Full working: `PICKS_GAP_ANALYSIS.md`. Scripts were scratch; every number is in
the comments of `engine_picks.py` so it survives without them.

**What the audit found.** Of the 140 stocks that finished top-20 for the week
across the first nine live pick dates, ZERO reached the ranking stage. 58% died
on the setup tag, 25% on the score gate. The cooldown / sector cap / RS-ranking
work from 08-14 is sound and is NOT the bottleneck — do not re-tune it.

Three defects, all now fixed:
1. **The setup tag and the score gate contradicted each other.** score = 0.5·BBW%ile
   + …, so the top decile (median threshold 75.5) needs EXPANDING volatility, but
   `breakout_ready` caps at BBW%ile 40 (max score 53.3) and `coiled_base` at 15
   (max 55.5). Zero candidates from either across 523 sessions; all 24 picks were
   `pullback_buy`. The tag is no longer required.
2. **`min_rs` was unsatisfiable for `oversold_reversal`** (needs RS1 < 15, floor
   demanded mean(RS1,RS3) ≥ 60, max attainable 57.5). Rejected NBIS (+48%/5d),
   SNDK (+36%), STX/MXL/SIMO/WDC. Now floored AND ranked on mean(RS3, RS6) —
   fixing the gate alone moved almost nothing, the ranking had to move with it.
3. **No volatility floor.** Median candidate ran 4.5% ATR, median top-10 weekly
   winner 6.6%. P(+10% within 10 sessions) is 4% under 2.5% ATR, 62% above 9%.

**Shipped:** `quality_dip` (2/day US, 1 India) = the old screen minus the setup
tag, plus a 4% ATR floor and the setup-aware RS rule. `momentum` (1/day US,
1 India) = within 8% of the 52-week high, above the 50-DMA, ATR ≥5%, ranked on
RS1, no score gate and no H&L veto (both test a directional up-rate that is the
other track's thesis). Cooldown and the earnings gate span both; sector cap is
per-track; a name taken by the first track is excluded from the second.

**Cadence is DAILY and that was measured, not assumed.** Every weekly variant
went alpha-negative (-0.21% to -0.91%/trade) because a weekly list acts on a
signal up to four sessions stale. Shortening the daily list raises precision per
name (6.0% → 9.8% as it shrinks) so 2+1 beat 3+2 on alpha, touch rate and
per-pick precision at 11 names/week instead of 15. **Entry weekday does not
matter** — no cell clears 2se, non-Friday minus Friday is +1.02pp on a 2se of
1.58pp, and Friday's sign flips across the four regime blocks. Next open vs the
screening close differ by 0.04pp. **Hold 10 sessions**: mean alpha peaks there
and decays after.

**rvol5 / gap5d are COLUMNS, NOT GATES** (added to `engine_swing`). A >5% gap on
>2.5× volume inside the last 5 sessions raises the +10% touch rate (46.4→50.4%)
but moves mean alpha +0.16pp on a 2se of 2.42pp, and makes MEDIAN alpha worse
(-0.96→-1.71%). Requiring one as a gate scored below the momentum track on every
measure. rvol5's top quartile is the only suggestive effect (+1.55% vs -0.19%,
diff +1.33pp on 2se 2.08pp) and still short of significance.

**The thing to keep saying out loud:** across four independent 2-year regimes no
design tested — including these two — produced SPY-relative alpha clearing 2se.
Median alpha is negative at every horizon while the mean is positive. This is a
tail-frequency finder, not a direction predictor. Operationally that means take
the whole list rather than cherry-pick, and do not cut winners early.

Expect ~2 of a week's top 10 and ~3 of its top 20. **3-4 of the top 10 is not
attainable** by any pre-open price/volume filter — one week in four at best.

## Pre-open gap board (2026-08-15) — and why it is NOT a gap-up scanner

`pipeline/engine_gap.py` → `web/data/gap.json` → Home card `hcGap()` + a
**Pre-open Gaps** tab (My Lists dropdown). `run_gap.sh`, launchd label
`com.digant.sp500dashboard.gap`, **every 15 min 20:00–22:45 SGT Mon–Fri**, deploy
chained inside. No "resolved for the day" marker — the premarket book keeps
moving, so each rung is new information, not a retry.

**The obvious version of this tool loses money.** Entering at the OPEN on the gap
day, 2.1M liquid US name-days 2018-2026, same-day open→close:

| gap at the open | n | same-day O→C | P(close>open) | 10d |
|---|---|---|---|---|
| ALL liquid | 2,115,346 | +0.01% | 50.1% | +0.49% |
| gap up +2..+5% | 89,236 | −0.12% | 47.9% | +0.50% |
| gap up +5..+8% | 13,200 | −0.15% | 48.1% | +0.03% |
| gap up +8..+15% | 5,263 | −0.42% | 47.0% | −0.24% |
| gap up > +15% | 1,382 | −1.18% | 44.1% | −1.63% |

Monotonic, and **worse the better the stock looked**: above 200-DMA + RS3≥80 +
ATR≥5% gapping up >5% returned −1.06% same day, −2.87% 5d, −3.65% 10d. That is
the Volume Climax phenomenon at open-bell resolution.

**The mirror image is the only setup in this repo's research that clears 2 s.e.**
(alpha vs SPY, entry at the open, 10 sessions):

| setup | n | 10d mean alpha |
|---|---|---|
| gap down −5..−3% + >200DMA + RS6≥60 + ATR%≥4 | 8,642 | **+1.14% ±0.44** |
| gap down −8..−5% + same | 3,236 | **+0.99% ±0.76** |
| gap down < −8% + same | 1,593 | +0.12% ±1.24 |
| baseline | 2,115,346 | −0.11% ±0.01 |

Past −8% the edge vanishes — breaks, not dips, hence the `too_deep` bucket. The
band that works is the quality-dip thesis resolved to the morning. Buckets:
`reversal` (act), `too_deep` / `fade` (do not chase), `in_play` (context).

**ATR$ vs ATR%** — asked directly, so measured. Dollar ATR barely discriminates
(<$3 → 15.0% chance of a +10% move in 10 sessions, >$10 → 23.4%, and it is mostly
proxying share price at a median $45 vs $393); percent ATR discriminates hugely
(<2.5% → 3.8%, >6% → 51.5%). Ranking uses `gap_atr`. `gap_usd`/`atr_usd` are
carried because a dollar move is what an option delta earns — not for prediction.

**Two traps this board is built around, do not remove either:**
1. `session_state()` — the premarket fields NEVER go blank. Outside a premarket
   window the scanner keeps serving the last prints, which on a Saturday reads as
   a live gap against Friday's settled close. The ⚠ banner and `tradeable:false`
   come from here.
2. `hcGap()` deliberately does NOT apply `hcPass` (the home universe selector),
   only `HOME_LIQ`. That selector defaults to `region:India` during 11:00–19:00
   SGT — exactly when a US pre-open board gets built — so honouring it blanked
   the card every morning.

**Known gap in the evidence:** the backtest measures the gap AT THE OPEN; the
board reads the PREMARKET indication, which is not the same number. Every run
snapshots to `data/gap_history/gap_<date>.json` so the drift becomes measurable.
Until that accrues, the board is an early warning — re-check the actual open.

## What exists and works (2026-08-05)

- `pipeline/engine_picks.py` — screens, logs to `data/picks_log.json` (append-only),
  scores every past pick forward via `engine_ibd.score_entry`, writes `web/data/picks.json`.
  Flags: `--dry` (screen only), `--score` (re-score, no new pick).
- `run_picks.sh` + `com.digant.sp500dashboard.picks.plist` — 21:00 SGT Mon–Fri (US).
  Deploy is CHAINED INSIDE the job.
- **Daily Picks tab** (nav → My Lists), `state.picksThesis` toggle = ▦ Thesis button
  (`f-picksview`). Track view = `picksTrackCols()`, Thesis view = `picksThesisCols()`.
- 8 picks logged: 5 backfilled 2026-07-29 (INTC/MRVL/GEV/PGR/WSM, flagged
  `backfilled:true`), 3 from 2026-08-04 (CORT/MANH/TRV).

## Screen rules (encoded, not just documented)

liquidity >= per-market floor · setup present at the day's best `score_up10` in that
market's pool · above 200-DMA · earnings > 14 sessions away · **Highs & Lows `up10`
below its matched `pool_rate` VETOES the pick** · rank on mean(rs_1m, rs_3m) · one
name per sector · **10-session cooldown per name**.

## The 10-session cooldown (2026-08-14 — measured, do not retune by taste)

The screen's inputs move slowly, so a qualifying name re-qualifies the next evening.
MANH was picked 7 times in 8 sessions; LAD 5 times at 375.78 / 375.63 / 379.84 /
378.33 / 378.66 — one trade logged five times, taking a third of every list and
counting itself five times in the scoreboard.

Chosen off a 500-session replay of this exact screen (`--dry`-equivalent, US panel
2024-08..2026-08, 1,456 picks; the earnings gate and the H&L veto could not be
reconstructed point-in-time, so composition differs from live — the COMPARISON
across cooldowns is the finding, not the absolute numbers):

- 73% of picks were repeats; 68% of repeats came the very next session.
- corr(repeat's 20-session outcome, its own previous pick's): **+0.91** at gap 1-4,
  +0.80 at 5-9, **+0.24** at 10-19, +0.02 at 20+. Median entry drift at gap 1-4: 2.9%.
- cooldown 0 / 5 / 10 / 20 → distinct names 392 / 677 / 770 / 814; 20-session hit
  46.2 / 47.6 / **49.4** / 49.1%; top name's share of a 20-day book 16.8 / 6.0 /
  **4.2** / 2.3%. Everything stops improving at 10 while days that fill all three
  slots fall 63% → 55%.
- Holds in 3 of 4 sub-periods; the exception is the 2025-08..2026-02 bull stretch,
  where riding one winner beat rotating by 1.5pp. That is the accepted cost.
- The gain is NOT that repeats are bad picks (barred 46.0% vs kept 46.5%) — it is
  that the freed slot goes to a name the list would never otherwise have shown.
- **Rejected:** an ATR-based early re-entry ("let it back once it has moved >1.5 or
  >2.5 ATR"). Scored WORSE than the plain bar (48.5 / 48.8 vs 49.4) — the fastest
  movers are exactly what the screen re-picks reflexively. The dumb rule won.

Implementation: `MARKETS[m]["cooldown"]`, enforced in `run_screen` against
`recent_picks()` + `sessions_since()` (sessions off the panel, never calendar days;
today is one session past the last settled bar, hence the +1). A barred name does
NOT consume its sector. India carries the same 10 — its distinct-name count
saturates at 10 too, though its list thins to ~1 name/day, which is the honest
answer for a 501-name universe.

**Applied backwards too (owner, 2026-08-14).** `dedupe()` runs the same walk over
the whole log before scoring: first pick wins, the clock restarts from the one KEPT,
and 21 of 45 entries folded into their own first appearance (MANH 7→1, LAD 5→1,
HSCL.NS 5→1, CORT 4→1). The tab now shows 24 rows and the W1 hit rate reads 73.3%
on 15 scored calls instead of 77.3% on 22 double-counted ones — the second number
was one MANH trade voting seven times.

The append-only promise is intact and this does not break it: **nothing is deleted
from `picks_log.json`**, which is still the record of what the screen said on the
night (backup at `data/picks_log.json.bak_2026-08-14_precooldown`). `dedupe()`
filters at SCORE time, so the fold is reproducible, reversible by one constant, and
never rewrites history. What a folded entry loses is its vote in the scoreboard,
not its existence. Ranks are NOT renumbered — a date showing only #2 and #3 means
#1 was a repeat, and the surviving rank is the one it actually held that night.

## Dating, freshness and the retry ladder (2026-08-13 — do not regress)

**The bug this fixed.** US picks stopped on 08-11. `engine_picks` dated each batch
from `swing.json`'s `as_of` — a stamp written by whichever pipeline ran last, holding
the newest bar across ALL markets, so the US pick was inheriting *India's* session
date from the noon run. On 08-12 the India run died on its first fetch (`socket.gaierror`
— the Mac was asleep, launchd started it in a two-second dark-wake with no DNS), so
nothing re-stamped `swing.json`, the 21:00 US run read 08-11 again, and `append_today`'s
`(date, market)` guard treated a fresh screen (AMC/MANH/VAC) as a duplicate and logged
nothing. Exit 0, no warning, two silent days.

**The rules now:**

- `pick_date` = today **in the market's own timezone** (`market_today`, ET/IST). It is
  the day you can act on the list, which is what the forward scoring anchors on. It
  cannot collide with yesterday's and does not depend on any other market's run.
  *India's log has a one-day seam at 08-13: its old entries were dated the prior
  session, new ones the run day. Past entries were left alone — the log is append-only.*
- `data_as_of` = that market's newest bar, read straight off the parquet
  (`last_bar_date`), recorded on every pick.
- `freshness()` gates every attempt: data behind the last settled session → **rc 4,
  retry**; data equal to today's live session (the in-session run overwrote the
  pre-open inputs) → **stop, exit 0**. The US arm uses the exact NYSE calendar; the
  India arm uses "not today, not >7d old" because there is no NSE holiday calendar here.
- `data/run_state/picks_<MKT>_<date>.done` marks a resolved day — including a
  deliberate empty screen, which the picks log cannot express.

**Retry ladder.** All four jobs now carry rungs every 30 min for 3 hours after their
scheduled start, as extra `StartCalendarInterval` entries on the SAME launchd label
(macOS never runs two copies of a label — that is the lock, no supervisor needed).
Every wrapper starts with a done-marker fast path (~0.02s), so spare rungs are free;
without it a rung would relaunch the 3-hour India pipeline the moment it finished.
`pipeline/run_guard.sh` holds the shared helpers: `net_wait` (wait for DNS/TLS instead
of dying on it), `job_done_today`/`mark_job_done`, `notify_once`, `keep_awake_while_running`
(a per-process idle assertion for the SHORT jobs only — deliberately not a standing
"never sleep" setting). `deploy_public.sh` honours `PUBLISH_STRICT=1` to exit 3 on a
failed upload so `run_picks.sh` can retry it; the default stays exit-0 so the nightlies
keep their "a bad publish never fails the run" contract.

**What is deliberately NOT fixed:** the machine still sleeps. That is the owner's
call (2026-08-13). The ladder is the mitigation, not a cure — if the Mac is asleep
with the lid shut for the whole three-hour window, the day is still lost, loudly
(`notify_once` banner) instead of silently.

## Fixed along the way (do not regress)

- `build_history` in BOTH `engine_ibd.py` and `engine_paper.py`: the IBKR store used to
  win on depth alone and is often days stale — now it only wins if it is ALSO at least
  as current as the panel. Was scoring INTC at 90.20 vs the panel's 98.95.
- `engine_picks.scoreboard`: "now" gated to `>= ibd.NOW_MIN_SESSIONS` so brand-new
  picks at 0.0% don't drag the hit rate.

## In flight (this session)

1. **India picks** — per-market screen. US floor $50M/day; India floor $20M/day
   (India median is $9M, p90 $40M, so $50M would leave ~25 names). Schedule
   **10:45 SGT Mon–Fri = 08:15 IST, one hour before the 09:15 IST NSE open**, off the
   06:15 SGT settled-close run which carries India's prior close.
2. **Country selector** — reuse the sector dropdown as a country filter
   (`sectorFieldKey: 'region'`, `sectorLabel: 'All countries'`), same trick the Macro
   tab uses. Rows need a `region` field.
3. **First-run nudges** — pulse the discoverable toggles (`f-picksview`, `f-rotlead`,
   `f-rotfund`, `f-fxboard`) until first click, dismissal in localStorage.

## Conventions

Deploy is standing authorisation — `bash deploy_public.sh` ends every change, verify on
markets.digantdc.com, put the live-URL line at the TOP of the reply. Bump `?v=` in
`web/index.html` for app.js/styles.css edits; data-only changes need no bump.
