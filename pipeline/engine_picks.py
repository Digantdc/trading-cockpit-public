"""Daily Picks — the screen's own top-3, logged and then scored forward.

Two jobs in one script, because a 21:00 SGT cron wants both:

  PICK   run the screen against the latest scanner output and append today's
         top 3 to data/picks_log.json, together with a FROZEN SNAPSHOT of every
         metric that justified the pick.
  SCORE  re-score every pick ever logged off real prices -> web/data/picks.json,
         reusing engine_ibd.score_entry exactly like engine_paper does, so the
         W1-W4 / alpha / MFE-MAE columns line up with the IBD and Paper tabs.

WHY THE SNAPSHOT IS FROZEN: RS, pullback depth and the regime all move daily. If
the Thesis view re-read them live it would show today's reasons against a pick
made three weeks ago — the same defect the IBD tab's old "State" column had,
where IBD's word from the email date was rendered as if it were current. The
rationale you see is the rationale that existed at 21:00 on the pick date, and
the tracking columns beside it are live. The two are meant to disagree over time;
that gap is the entire point of keeping a record.

TWO TRACKS since 2026-08-15, long only, one entry per sector within each track.
See the TRACKS block below for the audit that produced them and the measured
before/after. Both share: the market's liquidity floor, earnings more than 14
sessions away, one name per sector, and a 10-session cooldown spanning both.

  quality_dip (3/day US, 2 India) — the original screen, three defects fixed:
  * measured    at the best `score_up10` bucket in that market's pool
  * volatility  ATR >= 4% (below that a +10% ten-session move is out of reach)
  * trend       above the 200-DMA
  * measured    Highs & Lows up10 must not be BELOW its matched pool_rate
  * rank        mean(RS 1m, 3m) — or mean(RS 3m, 6m) for `oversold_reversal`,
                whose defining low 1m RS made the old floor unsatisfiable
  * NO LONGER requires a setup tag: the tag and the score gate contradicted each
    other and between them made three of the four setups unreachable

  momentum (2/day US, 1 India) — new, catches the weekly leaders:
  * position    within 8% of the 52-week high, above the 50-DMA
  * volatility  ATR >= 5%
  * rank        1-month RS percentile
  * no score gate and no H&L veto — both test a directional up-rate, which is
    the other track's thesis, not this one's

Run:  python3 pipeline/engine_picks.py            # pick (once/day) + score
      python3 pipeline/engine_picks.py --score    # re-score only, no new pick
      python3 pipeline/engine_picks.py --dry      # show the screen, log nothing
"""
import json
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

import inference
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
import config
import engine_ibd as ibd
import engine_paper as paper
import market_calendar as mcal
import picks_rr as prr

OUT = config.WEB_DATA_DIR / "picks.json"
LOG = config.DATA_DIR / "picks_log.json"
WEB = config.WEB_DATA_DIR
STATE = config.DATA_DIR / "run_state"        # per-day "this market is resolved" markers

# Outcome codes. Only RC_STALE reaches the shell as a non-zero exit — it is the
# one state worth retrying. RC_LATE is a decision, not a failure, so it exits 0
# however loud its log line is (see the translation at the end of main).
RC_OK = 0        # day resolved: picks logged, already logged, or a deliberate no-pick
RC_STALE = 4     # the screen's inputs are behind the last settled session -> RETRY
RC_LATE = 5      # inputs have gone intraday: too late for a pre-open list, stop

N_PICKS = 3
MIN_DTE = 14              # sessions clear of earnings

# One screen, run per market. The liquidity floor CANNOT be shared: the US median
# name trades far more than the Indian one, and a $50M floor on the NSE leaves ~25
# names (India: median $9M/day, p75 $21.5M, p90 $40M). Each market is screened
# against its OWN pool for the best score_up10 too, so a quiet day on one tape does
# not simply hand every slot to the other.
# up10_tol: how far below that market's BEST measured up10 a setup may sit and
# still qualify. The US pool (3,222 names) is deep enough to demand the exact top
# bucket; India's 501 names are not — at tolerance 0 it returned three candidates,
# two of them RS 13 and RS 25, i.e. names that only qualified because almost
# nothing else did. 2.0pp of measured odds is the price of a usable shortlist.
# min_rs: a hard floor on mean(rs_1m, rs_3m). A slot is LEFT EMPTY rather than
# filled with a weak name — fewer picks is a legitimate answer and is itself
# information about the tape.
# n: how many names that market contributes. India is capped at 2 by choice (owner,
# 2026-08-05: "if you can find 1-2 also daily for India, it will do") — with a 501-name
# universe against the US 3,222, reaching for a third means reaching down the RS list.
# tz: the pick is DATED IN ITS OWN MARKET'S TIMEZONE. See market_today() for why
# that is not the same as "whatever date the data files happen to carry".
# cooldown: sessions a name is barred from being picked again. See COOLDOWN below.
MARKETS = {
    "US": {"label": "United States", "min_val": 50e6, "up10_tol": 0.0, "min_rs": 60,
           "n": 2, "n_mom": 1,
           "test": lambda s: "." not in s, "tz": "America/New_York", "cooldown": 10},
    "IN": {"label": "India", "min_val": 20e6, "up10_tol": 2.0, "min_rs": 60,
           "n": 1, "n_mom": 1,
           "test": lambda s: s.endswith(".NS"), "tz": "Asia/Kolkata", "cooldown": 10},
}

# ------------------------------------------------- cadence, and why it is DAILY
#
# Measured 2026-08-15 over 2018-08..2026-08 on the two-track screen below, entry
# at the next open, 10-session hold, cooldown and sector cap applied. The
# question was whether to keep a daily list, cut it to one name a day, or run a
# weekly list off the weekend.
#
#   cadence                  picks/wk  P(a pick is top-10)  top10/wk  P(+10% touch)  alpha
#   daily 3 dip + 2 momentum   15.5           6.0%            0.91        45.7%     +0.50%
#   daily 2 + 1  <- SHIPPED    11.4           6.9%            0.76        47.2%     +0.56%
#   daily 1 + 1                 8.2           7.9%            0.63        49.1%     +0.37%
#   daily 1 + 0                 4.5           8.3%            0.37        49.1%     -0.06%
#   weekly (Fri screen) 3 + 2   4.4           8.2%            0.33        50.3%     -0.21%
#   weekly 2 + 1                2.8           8.7%            0.23        51.4%     -0.91%
#   weekly 5 + 0                4.0           6.8%            0.25        47.6%     -0.68%
#   twice weekly (Mon+Wed)      5.3           8.1%            0.42        51.9%     +0.36%
#
# Two things fall out. Shortening the list RAISES precision per name (6.0% to
# 9.8% as it shrinks) — the top-ranked names really are the better ones — but
# every WEEKLY cadence goes alpha-negative. A weekly list acts on a signal that
# is up to four sessions stale and cannot pick up a name on the day it qualifies,
# and the loss to staleness is larger than the gain from concentration. Twice
# weekly already recovers most of it. So: daily, but SHORTER — 2 + 1 is the knee,
# the best alpha per trade of any configuration and a better +10% touch rate than
# the wider list, at 11 names a week instead of 15.
#
# ENTRY TIMING (same study). Which weekday the screen runs, and whether you buy
# the next open or the screening session's own close, does NOT matter:
#
#   screened off   n     mean alpha  +-2se   sig?
#   Mon close     936      +1.17%    1.48     no
#   Tue close     971      +0.62%    1.66     no
#   Wed close     922      -0.06%    1.24     no
#   Thu close     926      +1.25%    2.06     no
#   Fri close     853      -0.27%    1.35     no
#
# Friday screening into a Monday open is the weakest cell and it is tempting to
# write a rule against it — do not. Nothing clears two standard errors, the
# non-Friday-minus-Friday gap is +1.02pp against a 2se of 1.58pp, and Friday's
# sign flips across the four regime blocks (+1.01 / -1.24 / -0.22 / -0.05).
# Buying at the next open versus the screening close differs by 0.04pp of alpha
# on a mean gap of +0.18%. Pick whichever is convenient.
#
# HOLDING HORIZON is the one timing choice that does matter, and 10 sessions is
# where mean alpha peaks and then decays:
#   hold      3      5      7     10     15     20
#   touch  27.3%  34.8%  41.3%  47.2%  54.0%  59.0%
#   alpha  +0.14  +0.47  +0.45  +0.56  +0.32    --
#
# READ THE MEDIAN, NOT JUST THE MEAN: median alpha is NEGATIVE at every horizon
# (-1.06% at 10 sessions) while the mean is positive. The distribution is carried
# by its right tail. That is the same tail-frequency result as everywhere else in
# this file, and it has a hard operational consequence — you must take the whole
# list rather than cherry-pick from it, and you must not cut the winners early,
# because a handful of them are the entire return.

# ------------------------------------------------------------------- tracks
#
# WHY THERE ARE NOW TWO (2026-08-15). An audit of the first three live weeks
# against the actual weekly top performers found that ZERO of the 140 top-20
# weekly winners over those dates reached the ranking stage — every one of them
# died at a gate. The ranking, the sector cap and the cooldown were never the
# bottleneck. Three things were, and each is fixed below. Full working:
# PICKS_GAP_ANALYSIS.md in the project root.
#
# 1. THE SETUP TAG WAS A ONE-WAY DOOR. `score` = 0.5*BBW%ile + 0.3*pullback_depth
#    + 0.2*RS6, so clearing its top decile (median threshold 75.5) requires a HIGH
#    Bollinger-width percentile — volatility that is already expanding. But
#    `breakout_ready` requires BBW%ile < 40 (max attainable score 53.3) and
#    `coiled_base` requires BBW%ile < 15 (max 55.5). Neither can ever clear the
#    decile gate. Over 523 sessions they produced 0 candidates between them, and
#    all 24 live picks were `pullback_buy`. The score gate and the setup gate were
#    designed independently and contradict each other.
#    FIX: the setup tag is no longer required. The measured decile gate stays —
#    it is the number with an edge behind it; the tag was a label on top of it.
#    Measured: top-10 weekly hits 0.24 -> 0.89/wk, alpha -0.11% -> +0.39% on the
#    2024-26 block, positive in 3 of 4 two-year regimes instead of 1 of 4.
#
# 2. `min_rs` WAS ARITHMETICALLY UNSATISFIABLE FOR MEAN-REVERSION SETUPS.
#    `oversold_reversal` is tagged only when RS1 < 15. The floor then demanded
#    mean(RS1, RS3) >= 60, whose maximum attainable value is 0.5*14.99 + 0.5*100
#    = 57.5. Not one such name could ever pass. That gate rejected NBIS on both
#    2026-08-10 and 08-11 (+48% over the next five sessions), SNDK (+36%), and
#    STX / MXL / SIMO / WDC / OUST / WYFI on other dates.
#    FIX: `rs_gate()` below. A low 1-month RS IS the setup for a mean-reversion
#    name, so the laggard test moves to the horizons that are not part of the
#    signal — mean(RS3, RS6). The RANKING moves with it, because a fix to the gate
#    alone changes almost nothing: an oversold name still loses every slot to a
#    momentum name when both are ranked on mean(RS1, RS3). Measured, gate-only:
#    0.24 -> 0.28/wk. Gate plus matching rank, with fix 1: 0.89/wk.
#
# 3. THE SCREEN BOUGHT STOCKS THAT CANNOT TRAVEL 10% IN A WEEK. The median
#    candidate ran a 4.5% ATR; the median top-10 weekly winner ran 6.6%. P(a
#    +10% move within 10 sessions) is 4% for a sub-2.5%-ATR name and 62% for a
#    >9%-ATR one — it is a volatility property far more than a setup property.
#    FIX: an ATR floor on the core track, and a second track that selects for
#    the trait directly.
#
# THE TWO TRACKS. `quality_dip` is the original screen with the three fixes —
# still a pullback buyer, still gated on the measured decile, now with a 4% ATR
# floor. `momentum` is a different question: names within 8% of their 52-week
# high with a >=5% ATR, holding above the 50-DMA. It was the best of six designs
# tested over four independent two-year regimes and it is the one that actually
# catches the weekly leaders. Their candidate sets overlap on only 8.5% of
# name-days, which is the point of running both.
#
# Measured, 3/day core + 2/day momentum, sector cap and cooldown applied, entry
# at the next open, +10% target / -1.5xATR stop / 10-session exit:
#
#   track            top10/wk  top20/wk  P(+10% hit)   alpha by 2y regime
#   current screen     0.24      0.37        28%     -0.22 -0.44 +0.02 -0.11
#   quality_dip        0.95      1.32        41%     +0.56 -0.66 +0.16 +0.45
#   momentum           1.46      2.06        45%     +1.20 +0.26 -0.91 +0.52
#   COMBINED           1.95      2.88         --     (21.3 distinct names/wk)
#
# READ THE ALPHA COLUMN HONESTLY: none of these clears two standard errors, and
# no design tested does. Directional edge at this horizon is not in the data. The
# property that IS stable across every regime, including the 2022 bear, is
# right-tail frequency — 38-47% of momentum-track names touch +10% within ten
# sessions against 13-18% for a random liquid name. These tracks are a
# tail-frequency finder, not a direction predictor. Size accordingly.
#
# The momentum track deliberately does NOT carry the Highs & Lows up10 veto. That
# veto tests a measured DIRECTIONAL up-rate, which is the core track's thesis and
# not this one's; bolting an unmeasured gate onto a measured design is the exact
# failure mode documented above. The earnings gate does apply to both — that is a
# risk policy, not an edge claim.
TRACKS = {
    "quality_dip": {
        "label": "Quality dip",
        "min_atr": 4.0,          # a 4%-ATR name can reach +10% in 10 sessions; a 2% one cannot
        "require_setup": False,  # see note 1
        "use_hl_veto": True,     # rests on a CONFIRMED metric (see the Levels tab) — kept
        "use_si_veto": False,    # D-010: OFF on the live track; ON only in the si_veto shadow arm
        "use_score_gate": False, # refuted metric, gate removed 2026-09-03 (see gate site)
        "n_key": "n",
    },
    "momentum": {
        "label": "Momentum",
        "min_atr": 5.0,
        "max_from_52w_high": -8.0,   # within 8% of the 52-week high
        "require_above50": True,     # 35% of top-10 winners sit BELOW their 200-DMA
        "require_setup": False,
        "use_hl_veto": False,        # see note above
        "use_si_veto": False,        # D-010: OFF live, as above (VARIANTS below)
        "use_score_gate": False,     # the decile gate selects dips, not leaders
        "n_key": "n_mom",
    },
}


# ------------------------------------------------------- variants (shadow arms)
#
# D-010 (owner, 2026-10-26): "add the veto as a new track variant and score it
# forward beside the current track for 60 sessions before switching". The LIVE
# tracks above are untouched — use_si_veto is False on both — and nothing here
# reads or writes picks_log.json, so the live list, its cooldown and its
# scoreboard cannot move.
#
# THE VETO. A name in FINRA days-to-cover decile 10 (si_decile on the Markets tape,
# si_join.py: short shares / ADV20, cut points on the >= $50M/day US tape) is
# dropped. Evidence: facts registry si_dtc_decile_underperformance — D10 lagged D1
# by 1.19pp of 21-session alpha vs SPY, t -11.2, monotonic, 5 of 6 years — measured
# on the WHOLE tape, not on this screen's candidates, which is why it is a variant.
# A missing decile (no FINRA row; every non-US name) never vetoes.
#
# WHY TWO SHADOW ARMS AND NOT "LIVE vs VETO". Both arms below replay the live rules
# on the same night's files with their OWN log and cooldown; `si_veto` adds the one
# gate. Arm `base` is the comparator, not the live log, because (a) the comparison
# is then paired — same nights, same inputs, one difference — and (b) the live US
# list has logged on only 2 nights since the 2026-09-05 move into the 06:15 close
# job (freshness() reads that post-close run as "inputs went intraday"; see
# state/LANE_dec-picks.md). When the live gate is repaired, `base` must match the
# live US list name for name — that is the shadow's implementation check.
#
# PICK DATE. A shadow night is keyed by the settled bar it screens (data_as_of =
# the last SETTLED US session, market_calendar.last_settled_us_session) and is
# dated for the NEXT US session, i.e. exactly what a pre-open live run on that
# session would log; entry is that session's close (the live scoring rule). One
# batch per (market, data_as_of): the 06:15 and 08:15 rungs and any hand re-run
# are idempotent, and a weekend run re-screens nothing.
#
# THE COMPARISON RULE is pre-registered in VARIANTS["si_veto"]["rule"] and in the
# M-011 card (condition C4) BEFORE the first forward night was logged.
VARIANT_LOG = config.DATA_DIR / "picks_variant_log.json"
VARIANT_OUT = config.WEB_DATA_DIR / "picks_variants.json"
SI_VETO_DECILE = 10
VARIANTS = {
    "si_veto": {
        "label": "SI decile-10 veto",
        "decision": "D-010",
        "since": "2026-10-26",          # first shadow PICK date (entry session); data = 10-23 bar
        "target_sessions": 60,
        "min_nonshared": 15, "harm_w2_pp": -1.6, "touch_tol_pp": 5.0,   # rule (2)/(3)/(4)
        "markets": ("US",),             # si_decile exists on US rows only
        "arms": {"base": {}, "si_veto": {"use_si_veto": True}},
        "rule": (
            "Pre-registered 2026-10-26, before any forward outcome existed. PRIOR: whole-tape "
            "D10 lagged D1 by 1.19pp over 21 sessions (t -11.2); inside this screen's own "
            "candidate pools, 2021-09..2026-10 point in time (state/si_veto_measure.json), D10 "
            "quality_dip names ran -0.62pp W2 alpha vs the rest of the night's pool (t -3.4) "
            "and touched +10% 3.5pp less often (t -5.2); momentum D10 names touched 8.5pp less "
            "often (t -4.3), alpha n.s. THE FORWARD READ IS A HARM TEST, NOT A DISCOVERY TEST: "
            "at 60 sessions the replayed night-level W2 difference has a 0.82pp standard error "
            "and ~30 non-shared picks per arm (4.7pp s.e.), far wider than the effect. Read at "
            "60 shadow sessions with SI data, once every W2 window has closed. SWITCH the live "
            "tracks to the veto only if all hold: (1) >= 60 sessions; (2) >= 15 non-shared "
            "picks per arm, else NOT MEASURABLE - extend to 120 sessions, never switch on it; "
            "(3) the paired by-night W2 alpha difference (veto - base) is above -1.6pp (no harm "
            "at 2 s.e.); (4) the veto arm's +10%-in-10-sessions touch rate is no more than 5pp "
            "below base; (5) on every night the live US list also ran, `base` matched it name "
            "for name. A failure on (3) or (4) = keep the live track and retire the variant. "
            "A switch is a model change (M-011 version bump + card)."),
    },
}

# ---------------------------------------------------------------- the cooldown
#
# WHY (2026-08-14). The screen's inputs — RS percentiles, pullback depth, the
# score decile — move slowly, so a name that qualifies today usually still
# qualifies tomorrow. MANH was picked 7 times in 8 sessions, LAD 5 times in 7 at
# entries of 375.78 / 375.63 / 379.84 / 378.33 / 378.66: one trade, logged five
# times, eating a third of every evening's list.
#
# Measured on a 500-session replay of this exact screen (2024-08 .. 2026-08, US
# panel, 1,456 picks): 73% of all picks were repeats and 68% of those repeats came
# the very NEXT session. The correlation between a repeat's 20-session outcome and
# its own previous pick's outcome was +0.91 at a gap of 1-4 sessions, +0.80 at
# 5-9, +0.24 at 10-19 and +0.02 beyond 20 — i.e. a repeat inside ten sessions is
# not a second opinion, it is the same opinion re-logged. Median entry drift over
# a gap of 1-4 sessions was 2.9%; you are buying the same bar.
#
# What ten sessions buys, replayed with the slot handed to the next candidate:
#   cooldown   distinct names   20-sess hit   median   top name's share of a 20d book
#     0            392            46.2%       -1.13%          16.8%
#     5            677            47.6%       -0.55%           6.0%
#    10            770            49.4%       -0.15%           4.2%
#    20            814            49.1%       -0.16%           2.3%
# Every metric improves to 10 and then flatly stops: 15/20/30 add under half a
# point of hit rate while dropping the share of days that fill all three slots
# from 63% to 55%. Ten is the knee, and it is also the horizon the screen's own
# edge is measured over (score_up10 = 10-session up-odds), so a name is barred
# for exactly as long as the reason it was picked is still being tested.
# The improvement does NOT come from repeats being bad picks — barred picks hit
# 46.0% vs 46.5% for kept ones, statistically the same. It comes from the freed
# slot going to a name the list would otherwise never have shown. Holds in all
# four sub-periods except the strongest bull stretch (2025-08..2026-02), where
# riding the same winner won by 1.5pp — the price of not concentrating.
#
# REJECTED VARIANT: letting a name back early once it had moved >1.5 or >2.5 ATR
# from its last pick close. It scored WORSE than the plain calendar bar (48.5% and
# 48.8% vs 49.4%) because the names that move fastest are exactly the ones the
# screen re-picks reflexively. A simple bar beat every clever version of itself.
#
# A barred name does NOT consume its sector: the one-name-per-sector rule is
# applied to the names that actually get picked, so the slot falls to the next
# candidate rather than being lost.
DROP_FIELDS = ("buy_point", "buy_zone_hi", "alt_entry", "triggered", "sell_rule_hit",
               "in_buy_zone_now", "trigger_date", "days_to_trigger", "max_gain_from_bp",
               "vs_bp_pct", "state", "state_now", "stage", "pattern", "comp", "rs",
               "eps_rating", "ad_rating", "atr21_pct_ibd", "recovered_50dma",
               "reclaimed_entry", "triggered_pre_entry", "subject")


# -------------------------------------------------------- dates and freshness
#
# WHY THIS SECTION EXISTS (2026-08-13). The pick used to be dated from
# swing.json's `as_of`. That file is written by whichever pipeline ran last and
# its `as_of` is the newest bar across ALL markets, so on a normal day the US
# pick inherited *India's* session date from the noon run. It worked by accident
# until 2026-08-12, when the India run died on its first fetch (no DNS, machine
# asleep). Nothing re-stamped swing.json, the 21:00 US run read the previous
# day's label, and append_today's (date, market) guard saw it as a duplicate:
# the screen ran, found AMC/MANH/VAC, and logged NOTHING. Exit 0, no warning.
#
# Two rules replace it:
#   pick_date  = today in the MARKET'S OWN timezone. It is the day you can act
#                on the list, which is what the forward scoring anchors on (entry
#                = first session on or after pick_date). It cannot collide with
#                yesterday's, and it does not depend on any other market's run.
#   data_as_of = the newest bar this market actually has. Recorded on every pick
#                and gated below, so a half-refreshed panel can never be dressed
#                up as today's screen.

def market_today(market: str, now=None) -> pd.Timestamp:
    """The session this run's list is FOR, dated where the market trades.

    US, AFTER THE BELL (fixed 2026-10-26, owner OK). The US list used to come from a
    21:00 SGT = 09:00 ET pre-open ladder, where "today in New York" was the session
    being picked for. That ladder was folded into the 06:15 / 08:15 SGT close job on
    2026-09-05, which runs at 18:15 / 20:15 ET — AFTER the bell. "Today in New York"
    was then the session that had just SETTLED, freshness() wanted the session before
    it, saw the settled bar as a live one and stopped with RC_LATE (exit 0, no alert):
    4 US lists logged in the 34 sessions 09-08..10-23, all hand runs. So once the
    close has settled (16:00 ET + US_SETTLE_GRACE_MIN) the list is dated for the NEXT
    session, and a Saturday/Sunday/holiday date rolls forward to the next session —
    the same date the D-010 shadow arms use. Before the bell nothing changes.

    `now` (any tz-aware time) is for tests; default is the clock."""
    tz = ZoneInfo(MARKETS[market]["tz"])
    t = pd.Timestamp.now(tz=tz) if now is None else pd.Timestamp(now).tz_convert(tz)
    d = t.normalize().tz_localize(None)
    if market == "US":
        settled = mcal.US_CLOSE_HHMM[0] * 60 + mcal.US_CLOSE_HHMM[1] + mcal.US_SETTLE_GRACE_MIN
        if t.hour * 60 + t.minute >= settled:
            d += pd.Timedelta(days=1)
        if not mcal.is_us_session(d):
            d = next_us_session(d)
    return d


_BAR_DATE: dict[str, pd.Timestamp] = {}


def last_bar_date(market: str) -> pd.Timestamp | None:
    """Newest bar in the panel belonging to THIS market's symbols.

    Reads two columns off the parquet (~0.5s), then applies the symbol test to
    the last 10 days only — the full-column string test costs 4s, this costs
    ~30ms and the answer is identical.
    """
    if market in _BAR_DATE:
        return _BAR_DATE[market]
    df = pd.read_parquet(config.OHLCV_PARQUET, columns=["symbol", "date"])
    df["date"] = pd.to_datetime(df["date"])
    recent = df[df["date"] >= df["date"].max() - pd.Timedelta(days=10)]
    test = MARKETS[market]["test"]
    hit = recent[[bool(test(s)) for s in recent["symbol"]]]
    _BAR_DATE[market] = None if hit.empty else hit["date"].max().normalize()
    return _BAR_DATE[market]


_SESSIONS: dict[str, pd.DatetimeIndex] = {}


def market_sessions(market: str, days: int = 200) -> pd.DatetimeIndex:
    """This market's recent session dates, straight off the panel.

    The cooldown is counted in SESSIONS, not calendar days — ten calendar days
    spans a long weekend differently from ten trading ones, and the horizon being
    matched (score_up10) is a session count. Only the tail of the parquet is
    scanned, same trick as last_bar_date.
    """
    if market in _SESSIONS:
        return _SESSIONS[market]
    df = pd.read_parquet(config.OHLCV_PARQUET, columns=["symbol", "date"])
    df["date"] = pd.to_datetime(df["date"])
    recent = df[df["date"] >= df["date"].max() - pd.Timedelta(days=days)]
    test = MARKETS[market]["test"]
    hit = recent[[bool(test(s)) for s in recent["symbol"]]]
    _SESSIONS[market] = pd.DatetimeIndex(sorted(hit["date"].dt.normalize().unique()))
    return _SESSIONS[market]


def sessions_since(market: str, prior: pd.Timestamp, pick_date: pd.Timestamp) -> int:
    """Trading sessions from `prior` up to and including `pick_date`.

    pick_date is today in the market's timezone and the panel holds the last
    SETTLED close, so today is normally one session PAST the end of the index and
    has to be added by hand. A pick made on the previous session returns 1; one
    made earlier today (a second run of the same day) returns 0.
    """
    idx = market_sessions(market)
    if not len(idx):                                  # no panel: weekday fallback
        return max(len(pd.bdate_range(prior, pick_date)) - 1, 0)
    n = int(((idx > prior) & (idx <= pick_date)).sum())
    if pick_date > prior and pick_date > idx[-1]:     # today, not yet a settled bar
        n += 1
    return n


def recent_picks(market: str) -> dict:
    """symbol -> its most recent pick_date in this market's log."""
    last = {}
    for e in load_log().get("entries", []):
        if e.get("market", "US") != market:
            continue
        d = pd.Timestamp(e["pick_date"])
        if d > last.get(e["symbol"], pd.Timestamp.min):
            last[e["symbol"]] = d
    return last


def freshness(market: str, pick_date: pd.Timestamp) -> tuple[int, str]:
    """-> (return code, message). The gate that decides whether this attempt may
    pick at all. RC_STALE means "come back later" and drives the retry ladder;
    RC_LATE means "the moment has passed", which is a stop, not a failure."""
    bar = last_bar_date(market)
    if bar is None:
        return RC_STALE, f"{market}: no bars in the panel for this market"

    if market == "US":
        # An exact NYSE calendar exists, so demand the exact session: the last
        # settled US close before today. Anything older means the 06:15 settled-
        # close refresh has not landed; anything newer means the 22:30 in-session
        # run has already overwritten the inputs with live intraday bars.
        want = mcal.last_us_session(pick_date - pd.Timedelta(days=1))
        if bar == want:
            return RC_OK, f"US data {bar.date()} = last settled session"
        if bar > want:
            return RC_LATE, (f"US data {bar.date()} is the LIVE session — the in-session "
                             f"run has overwritten the pre-open inputs, not picking")
        return RC_STALE, (f"US data {bar.date()} is behind the last settled session "
                          f"{want.date()} — the close refresh has not landed")

    # India has no holiday calendar in this repo (NSE closes ~15 days a year that
    # a weekday rule would not know about), so the exact test would cry wolf every
    # Diwali. Gate on the two things that are unambiguous instead: bars dated today
    # mean the session is live, and a gap of more than a week means the pipeline is
    # broken rather than on holiday.
    if bar >= pick_date:
        return RC_LATE, (f"{market} data {bar.date()} is today's live session — "
                         f"pre-open inputs already overwritten, not picking")
    if (pick_date - bar).days > 7:
        return RC_STALE, f"{market} data {bar.date()} is >7d behind {pick_date.date()}"
    return RC_OK, f"{market} data {bar.date()} (pre-open)"


def _marker(market: str, pick_date: pd.Timestamp) -> Path:
    return STATE / f"picks_{market}_{pick_date.date()}.done"


def day_resolved(market: str, pick_date: pd.Timestamp) -> bool:
    """True once this market has a settled answer for this date — picks logged OR
    a deliberate empty screen. The picks log alone cannot express "screened, found
    nothing worth buying", and that day must not be retried six more times."""
    return _marker(market, pick_date).exists()


def mark_resolved(market: str, pick_date: pd.Timestamp, note: str) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    _marker(market, pick_date).write_text(
        f"{pd.Timestamp.now():%Y-%m-%d %H:%M:%S} {note}\n")


# ------------------------------------------------------------------ screen

def _load(name):
    p = WEB / name
    return json.loads(p.read_text()) if p.exists() else {"rows": []}


def rs_gate(r) -> float | None:
    """The laggard test, and the ranking, on the horizons that are NOT the signal.

    For every setup except `oversold_reversal` that is mean(RS 1m, RS 3m), exactly
    as before. For a mean-reversion name a depressed 1-month RS is the reason it
    was tagged at all, so scoring it on RS1 both makes the floor unsatisfiable
    (max 57.5 against a floor of 60 — see note 2 above) and guarantees the name
    loses every slot on rank. It is measured on mean(RS 3m, RS 6m) instead: still
    a real laggard test, on horizons the setup does not define.
    """
    if r.get("setup") == "oversold_reversal":
        a, b = r.get("rs_3m"), r.get("rs_6m")
    else:
        a, b = r.get("rs_1m"), r.get("rs_3m")
    if a is None or b is None:
        return None
    return 0.5 * a + 0.5 * b


def run_screen(market="US", n=None, pick_date=None, track="quality_dip",
               exclude=(), spec=None, recent=None) -> tuple[list, dict]:
    """-> (picks, context). Each pick carries its own frozen thesis snapshot.

    pick_date anchors the cooldown; pass None (or use --dry) to screen without it.
    `track` selects the gate set from TRACKS; `exclude` holds symbols already
    taken by an earlier track tonight, so the two lists never repeat a name.
    `spec` replaces TRACKS[track] (a shadow arm's gate set) and `recent` the
    live log's {symbol: last pick_date} for the cooldown; both default to the
    live behaviour, so the live call is unchanged.
    """
    swing = {r["symbol"]: r for r in _load("swing.json").get("rows", [])}
    rot = {r["symbol"]: r for r in _load("rotation.json").get("rows", [])}
    hl = {}
    for r in _load("highlow.json").get("rows", []):
        hl.setdefault(r["symbol"], r)
    macro = _load("macro.json")
    regime = macro.get("regime") or {}

    mk = MARKETS[market]
    tk = spec if spec is not None else TRACKS[track]
    n = n or mk.get(tk["n_key"], N_PICKS)
    pool = [r for r in swing.values()
            if mk["test"](r["symbol"]) and r.get("score_up10") is not None]
    if not pool:
        return [], {"regime": regime, "reason": f"no swing rows for {market}"}
    best = max(r["score_up10"] for r in pool)

    cand, si_d10, n_si = [], [], 0
    for r in pool:
        s = r["symbol"]
        q = rot.get(s, {})
        if s in exclude:                            # already taken by an earlier track
            continue
        if (r.get("avg_val20") or 0) < mk["min_val"]:
            continue
        if tk["require_setup"] and r.get("setup") in (None, "none"):
            continue
        # SWING-SCORE GATE REMOVED 2026-09-03 (default flipped to off). It required
        # score_up10 to equal the best decile bucket in the pool, which deleted 112 of
        # 125 otherwise-qualified candidates (90%) on the 2026-09-01 tape; 73 of the 83
        # picks ever logged came through it. The number it keyed on is refuted:
        # edge-lab's out-of-sample re-test (2000-2026) returned NO MEASURED EDGE for
        # swing_score, sign-unstable across train (-1.14pp) and test (+2.51pp), v2 test
        # p=0.480 (fails Benjamini-Hochberg). The in-sample bucket spread it gated on is
        # 4.6pp against an OOS truth of ~0. Removing a gate that rests on a refuted
        # metric is repair, not a new model - ranking still happens on mean(RS) below,
        # unchanged, and deliberately NOT replaced with another composite. The
        # structural gates (ATR, >200-DMA, liquidity, earnings, RS floor) and the H&L
        # veto (which rests on a CONFIRMED metric) all stay. Set use_score_gate=True on
        # a track to restore the old behaviour.
        if tk.get("use_score_gate", False) and r["score_up10"] < best - mk.get("up10_tol", 0.0):
            continue                                # top measured bucket for this market
        # the trait that decides whether +10% in ten sessions is even reachable
        if (r.get("atr_pct") or 0) < tk["min_atr"]:
            continue
        if tk.get("require_above50"):
            if not q.get("above50"):
                continue
        elif not q.get("above200"):
            continue
        if tk.get("max_from_52w_high") is not None:
            fh = q.get("from_52w_high")
            if fh is None or fh < tk["max_from_52w_high"]:
                continue
        dte = r.get("days_to_earnings")
        if dte is not None and 0 <= dte <= MIN_DTE:
            continue
        # a MEASURED edge that points the other way vetoes the pick, however
        # strong the momentum — momentum is descriptive, this number is not
        x = hl.get(s, {})
        edge = None
        if x.get("up10") is not None and x.get("pool_rate") is not None:
            edge = round(x["up10"] - x["pool_rate"], 1)
            if tk["use_hl_veto"] and edge < 0:
                continue
        rank = rs_gate(r) if track == "quality_dip" else r.get("rs_1m")
        if rank is None:
            continue
        if rank < mk.get("min_rs", 0):             # never pad a slot with a laggard
            continue
        # D-010 short-interest veto (shadow arm only — use_si_veto is False live).
        # Tested LAST, after every other gate, so `si_d10` is exactly the set of
        # would-be candidates in decile 10 (the veto's bite) on either arm.
        n_si += q.get("si_decile") is not None
        if q.get("si_decile") == SI_VETO_DECILE:
            si_d10.append(s)
            if tk.get("use_si_veto"):
                continue
        cand.append((rank, r, q, edge, x))

    cand.sort(key=lambda t: -t[0])
    cool = mk.get("cooldown", 0)
    last = (((recent if recent is not None else recent_picks(market)))
            if (cool and pick_date is not None) else {})
    picks, seen_sec, barred = [], set(), []
    for rank, r, q, edge, x in cand:
        s = r["symbol"]
        if s in last:
            age = sessions_since(market, last[s], pick_date)
            if age < cool:
                # Not a duplicate to be hidden — a slot handed to the next name.
                # The sector is deliberately left OPEN (see the COOLDOWN note).
                barred.append(f"{s}({age}s ago)")
                continue
        sec = q.get("sector") or r.get("sector")
        if sec in seen_sec:                        # one name per sector, within this track
            continue
        seen_sec.add(sec)
        picks.append(_snapshot(r, q, edge, x, rank, regime, best, market, track))
        if len(picks) >= n:
            break
    return picks, {"regime": regime, "n_pool": len(pool), "n_cand": len(cand),
                   "best_up10": best, "market": market, "track": track,
                   "cooldown": cool, "barred": barred,
                   "si_d10": si_d10, "n_si": n_si, "si_veto": bool(tk.get("use_si_veto"))}


# ------------------------------------------------------------ reward / risk
# M-011 v1.3 (lane picks-rr, 2026-10-26). DISPLAY ONLY: nothing here gates, ranks or
# orders a pick. The stop/target rule per track and the measured odds per ATR bucket
# come from models/M-011/rr_calibration.json, written by pipeline/measure_picks_rr.py
# (point-in-time replay 2021-09 -> 2026-10, rule chosen in sample, checked out of
# sample); the trade arithmetic is pipeline/picks_rr.py, shared with that replay.
# Finding: with a +10% target R/R = 10 / (1.5 x ATR%) is inverse volatility and does
# not predict expected R; P(target first) is the number with information (rr_meta).
RR_DEFAULT_RULE = {"stop": "atr", "k": 1.5, "target": "pct", "pct": 10.0}
RR_FROZEN = ("stop_rule", "risk_pct", "target_pct", "rr", "p_target_first",
             "p_stop_first", "exp_r", "rr_bucket", "rr_cal")


def _rr_rule(track: str, cal=None) -> dict:
    t = (((cal if cal is not None else prr.load_calibration()) or {}).get("tracks") or {}).get(track) or {}
    return t.get("rule") or RR_DEFAULT_RULE


def _rr_at_pick(track, market, atr, px, swing_lo=None, cal=None) -> dict:
    """The pick-time R/R block: % distances from the signal night's ATR, levels off the
    pick close, and the measured odds of this track x ATR bucket (US only — the
    replay that measures them is US). Never raises: a failure costs the fields, not
    the pick."""
    try:
        cal = cal if cal is not None else prr.load_calibration()
        rule = _rr_rule(track, cal)
        if atr is None:
            return {}
        risk, tgt = prr.risk_target_pct(rule, float(atr), entry=px, swing_lo=swing_lo)
        if risk is None:
            return {"stop_rule": prr.stop_label(rule)}
        b = prr.bucket_for(cal, track, atr, market)
        return {
            "stop_rule": prr.stop_label(rule),
            "risk_pct": common.rnd(risk, 2),
            "target_pct": common.rnd(tgt, 2),
            "rr": common.rnd(tgt / risk, 2),
            "stop_px": common.rnd(px * (1 - risk / 100), 2) if px else None,
            "target_px": common.rnd(px * (1 + tgt / 100), 2) if px else None,
            "p_target_first": b.get("p_target_first") if b else None,
            "p_stop_first": b.get("p_stop_first") if b else None,
            "exp_r": b.get("exp_r") if b else None,
            "rr_bucket": b.get("bucket") if b else None,
            "rr_cal": (cal or {}).get("generated"),
        }
    except Exception as exc:                      # noqa: BLE001
        print(f"WARN: R/R fields failed ({track}): {exc!r}")
        return {}


def _rr_swing_low(df, as_of):
    """Lowest low of the 10 sessions through `as_of` (only needed for a swing-low rule)."""
    if df is None or not len(df) or not as_of:
        return None
    d = df[pd.to_datetime(df["date"]) <= pd.Timestamp(as_of)].tail(10)
    return float(d["low"].min()) if len(d) >= 8 else None


def _rr_annotate(row: dict, e: dict, df, cal=None) -> None:
    """R/R fields on one scored row (picks.json contract, lane picks-rr):
    stop_rule, risk_pct, stop_px, target_pct, target_px, rr, p_target_first,
    p_stop_first, exp_r, first_hit, r_realized (+ rr_bucket, rr_basis, rr_levels_from,
    rr_hit_day). The pick-time block is the FROZEN one when the log entry carries it
    (rr_basis 'frozen'), else derived now from the pick-time ATR and close with the
    current table ('backfilled'). Levels are anchored on the scored entry close once it
    has printed (the measured trade), on the pick close before that. Realized = first
    touch over the 10 sessions after the entry bar; 'open' until one level is touched
    or all 10 have printed."""
    row.update({"first_hit": None, "r_realized": None, "rr_hit_day": None})
    try:
        cal = cal if cal is not None else prr.load_calibration()
        track, market = row.get("track") or "quality_dip", row.get("market") or "US"
        if e.get("risk_pct") is not None:
            blk = {k: e.get(k) for k in RR_FROZEN}
            row["rr_basis"] = "frozen"
        else:
            rule = _rr_rule(track, cal)
            sl = (_rr_swing_low(df, e.get("data_as_of")) if rule.get("stop") == "swing10" else None)
            blk = _rr_at_pick(track, market, e.get("atr_pct_at_pick"), e.get("close_at_pick"), sl, cal)
            row["rr_basis"] = "backfilled" if blk.get("risk_pct") is not None else None
        blk.pop("stop_px", None)
        blk.pop("target_px", None)
        row.update(blk)
        risk, tgt = row.get("risk_pct"), row.get("target_pct")
        if not risk or tgt is None:
            return
        provisional = bool(row.get("provisional_entry")) or row.get("entry_close") is None
        ent = None
        if not provisional and df is not None and len(df):
            dates = pd.to_datetime(df["date"])
            on = np.flatnonzero((dates >= pd.Timestamp(row["entry_date"])).to_numpy())
            if len(on):
                i = int(on[0])
                ent = float(df["close"].iloc[i])
        anchor = ent if ent is not None else row.get("close_at_pick")
        row["rr_levels_from"] = "entry_close" if ent is not None else "pick_close"
        if anchor:
            row["stop_px"] = common.rnd(anchor * (1 - risk / 100), 2)
            row["target_px"] = common.rnd(anchor * (1 + tgt / 100), 2)
        row["first_hit"] = "open"
        if ent is None:
            return
        win = df.iloc[i + 1:i + 1 + prr.H]
        pad = lambda c: np.concatenate([win[c].to_numpy(dtype=float) if c in win else
                                        np.full(len(win), np.nan),
                                        np.full(prr.H - len(win), np.nan)])[None, :]
        res = prr.first_touch(np.array([ent]), np.array([risk]), np.array([tgt]),
                              pad("open"), pad("high"), pad("low"), pad("close"))
        if bool(res["resolved"][0]):
            code = int(res["code"][0])
            row["first_hit"] = prr.CODE_NAME[code]
            row["r_realized"] = common.rnd(float(res["r"][0]), 3)
            row["rr_hit_day"] = int(res["day"][0]) + 1 if code != prr.NEITHER else prr.H
    except Exception as exc:                      # noqa: BLE001
        print(f"WARN: R/R annotate failed for {row.get('symbol')}: {exc!r}")


def _rr_meta(rows: list) -> dict:
    """picks.json extra.rr_meta: the measured basis (from the calibration file) plus
    the live record of the same trade on the rows shown."""
    cal = prr.load_calibration() or {}
    meta = dict(cal.get("meta") or {})
    meta.update({
        "calibration_file": "models/M-011/rr_calibration.json",
        "calibration_generated": cal.get("generated"),
        "measured_markets": cal.get("markets") or [],
        "horizon_sessions": prr.H,
        "fields": {
            "stop_rule": "the stop distance rule, e.g. 1.5×ATR (ATR14% on the signal night)",
            "risk_pct": "entry -> stop, % (what one position loses at the stop)",
            "target_pct": "entry -> target, %", "rr": "target_pct / risk_pct",
            "stop_px / target_px": "levels off the entry close once printed (rr_levels_from), else the pick close",
            "p_target_first / p_stop_first": "% of replayed picks in this track x ATR bucket that touched the "
                                             "target (stop) first within 10 sessions; US only",
            "exp_r": "mean R of that bucket (R = gain / risk); about 0 means no measured edge",
            "first_hit / r_realized": "this pick's own outcome: target | stop | neither | open, and its R",
            "rr_basis": "frozen at pick time, or backfilled from pick-time fields after v1.3 shipped",
        },
    })
    live = {}
    for r in rows:
        k = f"{r.get('market', 'US')}/{r.get('track', 'quality_dip')}"
        b = live.setdefault(k, {"n": 0, "target": 0, "stop": 0, "neither": 0, "open": 0,
                                "_r": [], "_p": []})
        b["n"] += 1
        fh = r.get("first_hit")
        if fh in ("target", "stop", "neither", "open"):
            b[fh] += 1
        if fh in ("target", "stop", "neither") and r.get("r_realized") is not None:
            b["_r"].append(r["r_realized"])
            if r.get("p_target_first") is not None:
                b["_p"].append(r["p_target_first"])
    for b in live.values():
        res = b["target"] + b["stop"] + b["neither"]
        b["resolved"] = res
        b["p_target_obs"] = common.rnd(100.0 * b["target"] / res, 1) if res else None
        b["p_target_pred"] = common.rnd(float(np.mean(b["_p"])), 1) if b["_p"] else None
        b["mean_r"] = common.rnd(float(np.mean(b["_r"])), 3) if b["_r"] else None
        del b["_r"], b["_p"]
    meta["live"] = live
    return meta


def _snapshot(r, q, edge, x, rank, regime, best, market="US", track="quality_dip") -> dict:
    """Freeze every number that justified this pick, plus a written rationale."""
    px, atr = r.get("close"), r.get("atr_pct")
    return {
        "symbol": r["symbol"],
        "name": q.get("name") or r.get("name"),
        "sector": q.get("sector") or r.get("sector"),
        "market": market,
        "track": track,
        "track_label": TRACKS[track]["label"],
        "region": q.get("region") or MARKETS[market]["label"],
        # --- what the screen saw, at pick time ---
        "setup": r.get("setup"),
        "up10": r.get("score_up10"),
        "hold10": r.get("score_hold10"),
        "best_up10_in_pool": best,
        "rs_1m": r.get("rs_1m"), "rs_3m": r.get("rs_3m"), "rs_6m": r.get("rs_6m"),
        "rs_sector": r.get("rs_sector"), "rs_rank": round(rank, 1),
        "pullback_atr": r.get("pullback_atr"), "bbw_pctile": r.get("bbw_pctile"),
        "vol_accum": r.get("vol_accum"), "obv_slope": r.get("obv_slope"),
        # descriptive "in play" context, NOT gates — see engine_swing for the numbers
        "rvol5": r.get("rvol5"), "gap5d": r.get("gap5d"),
        "atr_pct_at_pick": atr,
        "stop_1_5_atr_pct": common.rnd(atr * 1.5, 1) if atr else None,
        "stop_1_5_atr_px": common.rnd(px * atr * 1.5 / 100, 2) if (px and atr) else None,
        # Reward/Risk block (M-011 v1.3, display only — never a gate or a rank),
        # frozen with the thesis so a later recalibration cannot rewrite a past pick
        **_rr_at_pick(track, market, atr, px),
        "close_at_pick": px,
        "r_1m": q.get("r_1m"), "r_3m": q.get("r_3m"), "r_6m": q.get("r_6m"),
        "rng52w_pos": q.get("rng52w_pos"), "from_52w_high": q.get("from_52w_high"),
        "avg_val20": r.get("avg_val20"), "days_to_earnings": r.get("days_to_earnings"),
        "hl_level": x.get("level_type"), "hl_up10": x.get("up10"),
        "hl_pool": x.get("pool_rate"), "hl_edge": edge,
        # FINRA days-to-cover context (D-010) — descriptive on the live track
        "si_decile": q.get("si_decile"), "si_dtc": q.get("si_dtc"),
        "si_date": q.get("si_date"),
        "regime_at_pick": regime.get("label"),
        # Dated regime-definition stamp (2026-09-25): the macro regime block's inputs
        # became session-true that day (VIX/VIX3M read 0.887, frozen since 09-01 on a
        # dead IBKR feed, then 0.850 from Cboe via TradingView). Picks logged before
        # carry no stamp; the track record splits on this field.
        "regime_def": regime.get("def_version") or "pre-2026-09-25",
        "vix_at_pick": regime.get("vix"),
        "rationale": _rationale(r, q, edge, regime, track),
    }


def _rationale(r, q, edge, regime, track="quality_dip") -> str:
    """One paragraph, generated from the same numbers shown beside it."""
    bits = []
    setup = str(r.get("setup") or "none").replace("_", " ")
    atr = r.get("atr_pct")
    if track == "momentum":
        bits.append(f"Momentum track: {q.get('from_52w_high')}% off its 52-week high and "
                    f"holding above the 50-DMA, in a {regime.get('label', 'n/a')} regime, "
                    f"VIX {regime.get('vix')}.")
        if atr:
            bits.append(f"Carries a {atr}% ATR — wide enough that a 10% move inside ten "
                        f"sessions is an ordinary outcome for it rather than a two-sigma one. "
                        f"This track selects for that reach, not for a directional forecast.")
    else:
        lead = (f"{setup.capitalize()} at " if setup != "none" else "Ranked at ")
        bits.append(f"{lead}{r.get('score_up10')}% measured 10-day up-odds "
                    f"(the best bucket in the {r.get('market', 'US')} pool today) in a "
                    f"{regime.get('label', 'n/a')} regime, VIX {regime.get('vix')}.")
        if atr:
            bits.append(f"ATR {atr}% clears the 4% floor the track now applies.")
    bits.append(f"Relative strength {r.get('rs_1m')}/{r.get('rs_3m')}/{r.get('rs_6m')} on "
                f"1m/3m/6m and {r.get('rs_sector'):+.1f}pp against its own sector median."
                if r.get("rs_sector") is not None else
                f"Relative strength {r.get('rs_1m')}/{r.get('rs_3m')}/{r.get('rs_6m')} "
                f"on 1m/3m/6m.")
    if setup == "oversold_reversal":
        bits.append("Mean-reversion tag, so the laggard floor and the ranking are measured "
                    "on 3m/6m RS — a depressed 1-month RS is the setup, not a disqualifier.")
    if track == "quality_dip" and r.get("pullback_atr") is not None:
        bits.append(f"Pulled back {r['pullback_atr']} ATR with Bollinger width at the "
                    f"{r.get('bbw_pctile')}th percentile.")
    if q.get("r_3m") is not None:
        bits.append(f"Up {q['r_3m']}% over 3 months, "
                    + ("above the 50-DMA." if track == "momentum" else
                       f"{q.get('from_52w_high')}% off its 52-week high, above the 200-DMA."))
    if r.get("vol_accum") is not None:
        bits.append(f"Accumulation {r['vol_accum']} with OBV slope {r.get('obv_slope')}.")
    bits.append(f"Earnings {r.get('days_to_earnings')} sessions away, "
                f"${(r.get('avg_val20') or 0)/1e6:.0f}M/day traded.")
    if edge is not None:
        bits.append(f"Highs & Lows measured edge {edge:+.1f}pp vs its matched pool"
                    + ("." if track == "quality_dip" else
                       " (shown for context; this track does not veto on it)."))
    return " ".join(bits)


# ------------------------------------------------------------------ log

def load_log() -> dict:
    if LOG.exists():
        return json.loads(LOG.read_text())
    return {"_doc": "Append-only log of the Daily Picks screen. Never edit or delete "
                    "a past entry — the track record is only worth something if the "
                    "losers stay in.", "entries": []}


def append_today(picks: list, ctx: dict, as_of: str, market="US",
                 data_as_of: str = None) -> int:
    """One batch per (as_of, market). The US and India runs fire at different
    hours, so the guard has to be per-market or whichever ran first would block
    the other for the rest of the day.

    Since the retry ladder can call this several times in an evening, hitting the
    guard is the NORMAL idempotent path, not an error — but see main(): a day
    that ends with nothing logged and no marker is treated as a failure."""
    log = load_log()
    have = {(e["pick_date"], e.get("market", "US")) for e in log["entries"]}
    if (as_of, market) in have:
        print(f"{market} picks for {as_of} already logged — not re-picking")
        return 0
    # Ranks are numbered WITHIN a track: the two tracks are separate opinions and
    # a momentum #1 is not competing with a quality-dip #1 for the same slot.
    seq = {}
    for p in picks:
        t = p.get("track", "quality_dip")
        seq[t] = seq.get(t, 0) + 1
        log["entries"].append({**p, "pick_date": as_of, "rank": seq[t],
                               "entry_date": as_of, "market": market,
                               "data_as_of": data_as_of})
    log["curated_at"] = as_of
    LOG.write_text(json.dumps(log, indent=1, ensure_ascii=False))
    print(f"logged {len(picks)} {market} pick(s) for {as_of}: "
          f"{', '.join(p['symbol'] for p in picks)}")
    return len(picks)


# ------------------------------------------------------------------ score

def dedupe(entries: list) -> tuple[list, list]:
    """-> (shown, superseded). The cooldown, applied BACKWARDS over the log.

    The rule went live on 2026-08-14, but the log already held the mess it exists
    to prevent: MANH 7 times in 8 sessions, LAD 5 times at prices spanning 1%.
    Leaving those on the tab would mean the tab kept showing one trade as five
    and the scoreboard kept counting it five times, which is the actual defect —
    not the row itself.

    Nothing is deleted. The entries stay in picks_log.json exactly as the screen
    emitted them (it remains the honest record of what was said on the night) and
    are handed back as `superseded` so the count can be reported. What is REMOVED
    is their claim to be separate calls.

    First pick wins, and the clock restarts from the one that was KEPT, not from
    the one that was dropped — so a name picked on ten consecutive sessions
    yields one entry, not five. This is the same walk the live screen performs.
    """
    shown, gone, last = [], [], {}
    for e in sorted(entries, key=lambda x: (x["pick_date"], x.get("rank") or 0)):
        m = e.get("market", "US")
        cool = MARKETS.get(m, {}).get("cooldown", 0)
        key = (m, e.get("arm"), e["symbol"])
        d = pd.Timestamp(e["pick_date"])
        if cool and key in last:
            age = sessions_since(m, last[key], d)
            if age < cool:
                gone.append({**e, "superseded_by": str(last[key].date()),
                             "sessions_after": age})
                continue
        last[key] = d
        shown.append(e)
    return shown, gone


def score(log: dict, hist: dict = None) -> list:
    """Every logged pick, scored forward off real prices (engine_ibd machinery)."""
    entries, _ = dedupe(log.get("entries", []))
    if not entries:
        return []
    syms = {e["symbol"] for e in entries}
    hist = hist if hist is not None else paper.build_history(syms)
    spy = ibd.bench_series()
    cal = ibd.reference_calendar(hist)
    sectors, industries = paper.paper_sectors(syms)
    sec_close = ibd.sector_benches()

    rows = []
    for e in entries:
        entry = {**e, "section": "bases", "email_date": e["entry_date"]}
        email = {"action_date": e["entry_date"], "subject": e.get("rationale")}
        row = ibd.score_entry(entry, email, hist.get(e["symbol"]), spy, cal,
                              sectors, sec_close)
        for k in DROP_FIELDS:
            row.pop(k, None)
        # the frozen snapshot rides alongside the live scoring columns
        row.update({k: v for k, v in e.items() if k not in ("symbol", "name")})
        row["verdict"] = paper.paper_verdict(row)
        row["sector"] = e.get("sector") or sectors.get(row["symbol"])
        row["industry"] = industries.get(row["symbol"])
        # Entries logged before 2026-08-15 predate the two-track split. They were
        # all produced by the single screen that became `quality_dip`, so that is
        # what they are labelled — not a guess, just the name the track now has.
        row.setdefault("track", e.get("track") or "quality_dip")
        row["track_label"] = TRACKS.get(row["track"], {}).get("label", "Quality dip")
        _rr_annotate(row, e, hist.get(e["symbol"]))
        rows.append(row)
    rows.sort(key=lambda r: (r.get("pick_date") or "", r.get("rank") or 0), reverse=True)
    return rows


METHOD = (
    "MY OWN SCREEN, LOGGED AND SCORED FORWARD — the names the scanner ranked highest at "
    "21:00 SGT each day, kept whether they work or not. Two views share one tab: TRACK is "
    "the live scorecard, THESIS is the frozen reasoning. "
    "TWO TRACKS SINCE 2026-08-15. An audit of the first three live weeks against the actual "
    "weekly top performers found that ZERO of the 140 top-20 weekly winners over those dates "
    "reached the ranking stage — every one died at a gate, and three of the four Swing setups "
    "turned out to be arithmetically unreachable (the score gate rewards expanding Bollinger "
    "width; breakout_ready and coiled_base both require contracting width, and "
    "oversold_reversal needs RS1 below 15 while the RS floor demanded a 1m/3m mean of 60, "
    "whose maximum is 57.5). All 24 picks to that date were pullback_buy. "
    "QUALITY DIP (3/day US, 2 India) is that screen with the defects fixed: the market's "
    "liquidity floor, at the best measured score_up10 bucket in its own pool, ATR at least "
    "4%, above the 200-DMA, more than 14 sessions clear of earnings, one name per sector. "
    "The setup tag is no longer required — the measured decile is the number with an edge "
    "behind it, the tag was a label on top. Mean-reversion names are ranked and floored on "
    "mean(RS 3m, 6m) rather than mean(RS 1m, 3m), because a depressed 1-month RS is their "
    "setup, not a disqualifier. A name whose Highs & Lows up10 sits BELOW its matched "
    "pool_rate is still dropped however strong its momentum. "
    "MOMENTUM (2/day US, 1 India) asks a different question: within 8% of the 52-week high, "
    "above the 50-DMA, ATR at least 5%, same earnings and liquidity rules, ranked on 1-month "
    "RS. It carries no score gate and no Highs & Lows veto — both test a directional up-rate, "
    "which is the other track's thesis. Their candidate sets overlap on 8.5% of name-days. "
    "WHAT THE TRACKS ARE FOR. Measured over four independent two-year regimes, no design "
    "tested — including these — produced SPY-relative alpha clearing two standard errors. "
    "Directional edge at a 5-10 session horizon is not in this data. What IS stable in every "
    "regime including the 2022 bear is right-tail frequency: 38-47% of momentum-track names "
    "touch +10% within ten sessions against 13-18% for a random liquid name, and the old "
    "screen's median candidate ran a 4.5% ATR against 6.6% for the median top-10 weekly "
    "winner. Treat this tab as a tail-frequency finder, not a direction predictor, and size "
    "accordingly. Expect roughly 2 of any week's top 10 and 3 of its top 20, not 3-4 of the "
    "top 10 — with 3 picks a day the list shows ~21 distinct names a week out of ~1,500. "
    "COOLDOWN: once picked, a name is barred for 10 trading sessions and the slot goes to "
    "the next candidate. The screen's inputs move slowly, so without this the same name "
    "returns night after night at nearly the same price — MANH was picked 7 times in 8 "
    "sessions, LAD 5 times at entries spanning 1%. On a 500-session replay of this screen, "
    "the 20-session outcome of a repeat correlated +0.91 with its own previous pick at a "
    "gap of 1-4 sessions but only +0.24 at 10-19: inside ten sessions a repeat is the same "
    "opinion re-logged, not a second one. Ten sessions is where every measured statistic "
    "stops improving, and it is the horizon score_up10 itself is measured over. The rule "
    "was applied BACKWARDS over the existing log on 2026-08-14 (45 rows to 24): a repeat "
    "inside the window is folded into its own first appearance rather than shown as a "
    "second call. Nothing is deleted — the folded entries remain in picks_log.json as the "
    "record of what the screen said that night; what they lose is their vote in the "
    "scoreboard, which was counting one MANH trade seven times. "
    "Scoring is identical to the IBD and Paper tabs: entry is the CLOSE of the first "
    "session on or after the pick date, W1-W4 are 5/10/15/20 trading sessions after that "
    "(blank until elapsed, never zero), alpha subtracts SPY and Alpha Sec the stock's own "
    "GICS-sector SPDR over the same window. EVERY THESIS NUMBER IS FROZEN AT PICK TIME and "
    "never recomputed — RS, pullback depth and the regime all move daily, so re-reading "
    "them live would show today's reasons for a decision made weeks ago. The tracking "
    "columns beside them are live; where the two disagree, the call has moved on. Nothing "
    "is ever deleted from the log, because a track record that drops its losers is worthless. "
    "REWARD / RISK (display only, since 2026-10-26): each pick shows a stop 1.5 ATR below the "
    "entry, a +10% target, their ratio, and the MEASURED odds of reaching the target before the "
    "stop within ten sessions for that track and volatility bucket. On a five-year point-in-time "
    "replay the ratio alone carried no information about the payoff: a higher ratio hit its "
    "target less often by about as much as it paid more, and the average result per unit risked "
    "was within noise of zero under every one of 18 stop/target rules. Read the odds beside the "
    "risk, not the ratio on its own."
)


# Cluster count below which a cluster-robust interval is not trusted on its own.
# 30-50 is the usual guidance; this scoreboard currently has 4-19 pick dates, so
# the rule is live rather than theoretical.
MIN_CLUSTERS = 30


def scoreboard(rows: list) -> dict:
    blk = {"n_picks": len(rows)}
    for key in list(ibd.HORIZONS) + ["now"]:
        # "now" is open-ended — 0 sessions for a pick made tonight, 20 for one
        # from three weeks ago — so scoring them together lets a crowd of
        # brand-new picks sitting at exactly 0.0% drag the hit rate toward 50%.
        # Same gate engine_ibd uses. W1-W4 need none, being fixed-length.
        pool = ([r for r in rows if (r.get("sessions_since") or 0) >= ibd.NOW_MIN_SESSIONS]
                if key == "now" else rows)
        vals = [r[f"call_{key}"] for r in pool if r.get(f"call_{key}") is not None]
        alphas = [r[f"alpha_{key}"] for r in pool if r.get(f"alpha_{key}") is not None]
        if not vals:
            blk[key] = {"n": 0}
            continue
        blk[key] = {
            "n": len(vals),
            **({"min_sessions": ibd.NOW_MIN_SESSIONS} if key == "now" else {}),
            "hit_rate": common.rnd(100.0 * sum(v > 0 for v in vals) / len(vals), 1),
            "median": common.rnd(float(np.median(vals)), 2),
            "mean": common.rnd(float(np.mean(vals)), 2),
            "best": common.rnd(max(vals), 2), "worst": common.rnd(min(vals), 2),
            "median_alpha": common.rnd(float(np.median(alphas)), 2) if alphas else None,
            "alpha_hit_rate": (common.rnd(100.0 * sum(a > 0 for a in alphas) / len(alphas), 1)
                               if alphas else None),
        }
        # DATE-CLUSTERED interval on the alpha hit rate (2026-09-04). Picks made
        # on the same evening share that evening's tape, so their forward windows
        # are not independent draws and a textbook interval is too narrow — the
        # candle audit measured that inflation at about 1.7x on this platform's
        # own data. The tab reads `alpha_ci` and draws the rate as
        # indistinguishable from a coin flip whenever the interval spans 50%,
        # rather than recomputing a naive band in the browser.
        pool_a = [(r.get(f"alpha_{key}"), r.get("pick_date"))
                  for r in pool if r.get(f"alpha_{key}") is not None]
        if pool_a:
            try:
                ci = inference.prop_ci([1.0 if a > 0 else 0.0 for a, _ in pool_a],
                                       [d for _, d in pool_a])
                lo_c, hi_c = 100.0 * ci["lo"], 100.0 * ci["hi"]
                lo_n, hi_n = 100.0 * ci["lo_naive"], 100.0 * ci["hi_naive"]
                # CONSERVATIVE BAND. A cluster-robust interval needs a decent
                # NUMBER OF CLUSTERS to be trustworthy — the usual guidance is
                # 30-50, and this scoreboard has 4 to 19 distinct pick dates.
                # At that size the estimator can come out NARROWER than the
                # textbook one (W4 here: 4 dates, clustered band half the naive
                # width), which is an artefact of too few clusters, not a
                # finding, and publishing it would advertise a precision the
                # sample cannot support. So the band shown is the WIDER of the
                # two whenever the clusters are thin, and it says which it used.
                thin = ci["n_dates"] < MIN_CLUSTERS
                use_naive = thin and (hi_n - lo_n) > (hi_c - lo_c)
                blk[key]["alpha_ci"] = {
                    "lo": common.rnd(lo_n if use_naive else lo_c, 1),
                    "hi": common.rnd(hi_n if use_naive else hi_c, 1),
                    "lo_clustered": common.rnd(lo_c, 1),
                    "hi_clustered": common.rnd(hi_c, 1),
                    "lo_naive": common.rnd(lo_n, 1),
                    "hi_naive": common.rnd(hi_n, 1),
                    "basis": "naive_wider_few_clusters" if use_naive else "clustered",
                    "inflation": ci["inflation"],
                    "n_dates": ci["n_dates"],
                    "n_eff": ci["n_eff"],
                    "wide": ci["wide"],
                    "min_clusters": MIN_CLUSTERS,
                }
            except Exception as exc:          # a scoreboard must never fail a run
                blk[key]["alpha_ci"] = None
                print(f"WARN: clustered CI failed for {key}: {exc}")
    blk["verdicts"] = {v: sum(1 for r in rows if r.get("verdict") == v)
                       for v in ("working", "failed", "too_early", "no_data")}
    return blk



# ------------------------------------------------------------ shadow variants

def load_variant_log() -> dict:
    if VARIANT_LOG.exists():
        return json.loads(VARIANT_LOG.read_text())
    return {"_doc": "Append-only log of M-011's SHADOW variant arms (D-010). Never edit "
                    "or delete an entry. The live list is picks_log.json; nothing here "
                    "feeds it.", "entries": [], "nights": []}


def next_us_session(d: pd.Timestamp) -> pd.Timestamp:
    d = pd.Timestamp(d).normalize() + pd.Timedelta(days=1)
    for _ in range(10):
        if mcal.is_us_session(d):
            return d
        d += pd.Timedelta(days=1)
    return d


def shadow_night(market: str):
    """-> (data_as_of, pick_date) when this market's panel holds the last SETTLED
    session, else (None, reason). See the VARIANTS note on PICK DATE."""
    bar = last_bar_date(market)
    if bar is None:
        return None, "no bars"
    if market != "US":
        return None, "shadow arms are US-only"
    want = mcal.last_settled_us_session()
    if bar != want:
        return None, (f"bar {bar.date()} is not the last settled session {want.date()}"
                      + (" (live intraday)" if bar > want else " (refresh not landed)"))
    return bar, next_us_session(bar)


def _arm_recent(log: dict, market: str, arm: str) -> dict:
    last = {}
    for e in log.get("entries", []):
        if e.get("market") != market or e.get("arm") != arm:
            continue
        d = pd.Timestamp(e["pick_date"])
        if d > last.get(e["symbol"], pd.Timestamp.min):
            last[e["symbol"]] = d
    return last


def run_variants(market: str, dry: bool = False) -> int:
    """Screen every shadow arm of every variant that covers `market`; log one batch
    per (market, data_as_of). Returns the number of entries logged."""
    todo = {k: v for k, v in VARIANTS.items() if market in v["markets"]}
    if not todo:
        return 0
    bar, pick_date = shadow_night(market)
    if bar is None:
        print(f"{market}: shadow variants skipped — {pick_date}")
        return 0
    data_as_of, pdate = str(bar.date()), str(pick_date.date())
    log = load_variant_log()
    logged, nights_new = 0, 0
    for vid, v in todo.items():
        if pdate < v["since"]:
            continue
        if any(n.get("market") == market and n.get("variant") == vid
               and n.get("data_as_of") == data_as_of for n in log.get("nights", [])):
            print(f"{market}/{vid}: shadow night {data_as_of} already logged")
            continue
        night = {"variant": vid, "market": market, "data_as_of": data_as_of,
                 "pick_date": pdate, "logged_at": f"{pd.Timestamp.now():%Y-%m-%d %H:%M}",
                 "si_settle": (_load("rotation.json").get("si_deciles") or {}).get("settle"),
                 "arms": {}}
        new = []
        for arm, over in v["arms"].items():
            recent = _arm_recent(log, market, arm)
            taken, seq, rec = set(), {}, {}
            for track in TRACKS:
                spec = {**TRACKS[track], **over}
                tp, ctx = run_screen(market, pick_date=pick_date, track=track,
                                     exclude=taken, spec=spec, recent=recent)
                rec[track] = {"n_cand": ctx.get("n_cand", 0), "n_si": ctx.get("n_si", 0),
                              "si_d10": ctx.get("si_d10", []),
                              "picks": [p["symbol"] for p in tp]}
                for p in tp:
                    seq[track] = seq.get(track, 0) + 1
                    e = {**p, "variant": vid, "arm": arm, "pick_date": pdate,
                         "entry_date": pdate, "rank": seq[track], "market": market,
                         "data_as_of": data_as_of}
                    if over.get("use_si_veto"):
                        e["rationale"] = (p["rationale"] + f" Shadow arm {arm} ({v['decision']}): "
                                          f"days-to-cover decile {p.get('si_decile', 'n/a')}, "
                                          f"not decile {SI_VETO_DECILE}.")
                    new.append(e)
                taken |= {p["symbol"] for p in tp}
            night["arms"][arm] = rec
            print(f"{market}/{vid}/{arm} (night {data_as_of} -> {pdate}): "
                  + "; ".join(f"{t} {r['n_cand']} cand, D10 {len(r['si_d10'])}, "
                              f"picks {','.join(r['picks']) or '-'}" for t, r in rec.items()))
        if dry:
            continue
        log.setdefault("entries", []).extend(new)
        log.setdefault("nights", []).append(night)    # an empty night is still a night
        logged += len(new)
        nights_new += 1
    if nights_new and not dry:
        log["curated_at"] = pdate
        tmp = VARIANT_LOG.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(log, indent=1, ensure_ascii=False))
        tmp.replace(VARIANT_LOG)
        print(f"{market}: logged {logged} shadow entr(ies) for night {data_as_of}")
    return logged


VARIANT_KEEP = ("symbol", "name", "sector", "market", "variant", "arm", "track",
                "track_label", "rank", "pick_date", "entry_date", "data_as_of",
                "entry_close", "close", "last_date", "sessions_since", "verdict",
                "si_decile", "si_dtc", "si_date", "atr_pct_at_pick", "rs_rank",
                "mfe_pct", "mae_pct", "touch10", "rationale",
                *(f"{p}_{k}" for p in ("call", "alpha") for k in (*ibd.HORIZONS, "now")))


def _light_history(syms: set) -> dict:
    """{symbol: positional-date frame} for the shadow picks only, read straight off
    the parquet with a symbol filter. The shadow scorer must not pay a second full
    common.load_panel() inside the close job; same frame shape as
    paper.build_history (date, open, high, low, close, volume)."""
    if not syms:
        return {}
    df = pd.read_parquet(config.OHLCV_PARQUET, filters=[("symbol", "in", sorted(syms))])
    df["date"] = pd.to_datetime(df["date"])
    return {s: g.drop(columns="symbol").sort_values("date").reset_index(drop=True)
            for s, g in df.groupby("symbol")}


def _touch10(rows: list, hist: dict) -> None:
    """+10% within the 10 sessions after the entry bar — the screen's reach KPI.
    None until ten sessions have printed. Entry = the scored entry_close at the
    first bar on or after entry_date (the live scoring rule)."""
    for r in rows:
        r["touch10"] = None
        df, px = hist.get(r["symbol"]), r.get("entry_close")
        if df is None or not px or not r.get("entry_date") or not len(df):
            continue
        on = df[df["date"] >= pd.Timestamp(r["entry_date"])]
        if on.empty:
            continue
        nxt = df[df["date"] > on["date"].iloc[0]]
        if len(nxt) < 10:
            continue
        r["touch10"] = bool(float(nxt["high"].iloc[:10].max()) / float(px) - 1.0 >= 0.10 - 1e-12)


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return common.rnd(float(np.mean(xs)), 2) if xs else None


def _rate(xs):
    xs = [x for x in xs if x is not None]
    return common.rnd(100.0 * sum(bool(x) for x in xs) / len(xs), 1) if xs else None


def variant_board(rows: list, nights: list, v: dict) -> dict:
    """Scoreboards per arm and per arm x track, the paired by-night comparison and
    the non-shared picks — the numbers the pre-registered rule reads."""
    arms = list(v["arms"])
    by_arm = {a: [r for r in rows if r.get("arm") == a] for a in arms}
    out = {"arms": {}, "by_track": {}}
    for a, rs in by_arm.items():
        out["arms"][a] = {**scoreboard(rs), "touch10_rate": _rate(r.get("touch10") for r in rs)}
        out["by_track"][a] = {t: {**scoreboard([r for r in rs if r.get("track") == t]),
                                  "touch10_rate": _rate(r.get("touch10") for r in rs
                                                        if r.get("track") == t)}
                              for t in TRACKS}
    if len(arms) == 2:
        a0, a1 = arms
        k0 = {(r["pick_date"], r["symbol"]) for r in by_arm[a0]}
        k1 = {(r["pick_date"], r["symbol"]) for r in by_arm[a1]}
        only0 = [r for r in by_arm[a0] if (r["pick_date"], r["symbol"]) not in k1]
        only1 = [r for r in by_arm[a1] if (r["pick_date"], r["symbol"]) not in k0]
        diffs = []
        for d in sorted({r["pick_date"] for r in rows}):
            m0 = _mean(r.get("alpha_w2") for r in by_arm[a0] if r["pick_date"] == d)
            m1 = _mean(r.get("alpha_w2") for r in by_arm[a1] if r["pick_date"] == d)
            if m0 is not None and m1 is not None:
                diffs.append(m1 - m0)
        sd = float(np.std(diffs, ddof=1)) if len(diffs) > 2 else None
        out["paired"] = {
            "arm_minus": f"{a1} - {a0}", "nights_settled_w2": len(diffs),
            "nights_differ": sum(1 for x in diffs if abs(x) > 1e-9),
            "mean_w2_alpha_diff": _mean(diffs),
            "t": (common.rnd(float(np.mean(diffs)) / (sd / np.sqrt(len(diffs))), 2)
                  if sd else None),
            f"{a0}_only": {"n": len(only0),
                           "mean_w2_alpha": _mean(r.get("alpha_w2") for r in only0),
                           "touch10_rate": _rate(r.get("touch10") for r in only0),
                           "symbols": [f"{r['symbol']} {r['pick_date']}" for r in only0]},
            f"{a1}_only": {"n": len(only1),
                           "mean_w2_alpha": _mean(r.get("alpha_w2") for r in only1),
                           "touch10_rate": _rate(r.get("touch10") for r in only1),
                           "symbols": [f"{r['symbol']} {r['pick_date']}" for r in only1]},
        }
    vet = [n for n in nights]
    d10 = sum(len(n["arms"].get(arms[0], {}).get(t, {}).get("si_d10", []))
              for n in vet for t in TRACKS)
    cand = sum(n["arms"].get(arms[0], {}).get(t, {}).get("n_cand", 0)
               for n in vet for t in TRACKS)
    out["bite"] = {"nights": len(vet), "candidates": cand, "decile10": d10,
                   "decile10_pct": common.rnd(100.0 * d10 / cand, 1) if cand else None}
    return out


def rule_check(rows: list, sess: list, board: dict, v: dict) -> dict:
    """The pre-registered rule, applied mechanically — no discretion at session 60."""
    k = v["target_sessions"]
    out = {"sessions": len(sess), "target": k}
    if len(sess) < k:
        out["verdict"] = f"running — {len(sess)} of {k} shadow sessions"
        return out
    cut = sess[k - 1]
    window = [r for r in rows if (r.get("data_as_of") or "") <= cut]
    if any(r.get("alpha_w2") is None for r in window):
        out["verdict"] = f"due — waiting for every W2 window up to the {cut} night to close"
        return out
    p, arms = board.get("paired", {}), board.get("arms", {})
    ns = min((p.get(f"{a}_only") or {}).get("n", 0) for a in v["arms"])
    diff = p.get("mean_w2_alpha_diff")
    t_b = (arms.get("base") or {}).get("touch10_rate")
    t_v = (arms.get("si_veto") or {}).get("touch10_rate")
    par = board.get("parity_vs_live", {})
    out.update({"nonshared_min": ns, "w2_diff": diff, "touch_base": t_b, "touch_veto": t_v,
                "parity_mismatches": len(par.get("mismatches", []))})
    if ns < v["min_nonshared"]:
        out["verdict"] = "NOT MEASURABLE — under the non-shared floor; extend to 120 sessions"
        return out
    ok3 = diff is not None and diff > v["harm_w2_pp"]
    ok4 = t_b is None or t_v is None or t_v >= t_b - v["touch_tol_pp"]
    ok5 = out["parity_mismatches"] == 0
    out.update({"harm_ok": ok3, "reach_ok": ok4, "parity_ok": ok5})
    out["verdict"] = ("rule met — switch needs owner approval and an M-011 version bump"
                      if ok3 and ok4 and ok5 else
                      "rule failed — keep the live track and retire the variant"
                      if not (ok3 and ok4) else
                      "parity broken — fix the base arm before reading the rule")
    return out


VARIANT_METHOD = (
    "SHADOW VARIANTS OF THE DAILY PICKS SCREEN (M-011) — never the live list. Decision "
    "D-010 (2026-10-26): a FINRA days-to-cover decile-10 veto, scored forward for 60 "
    "sessions before any switch. Two arms run every night on the same files: `base` "
    "replays the live rules exactly, `si_veto` adds the one gate. Each arm keeps its own "
    "log and cooldown. A night is keyed by the settled US session it screens and dated "
    "for the next session; entry is that session's close, scored exactly as picks.json "
    "(W1-W4 = 5/10/15/20 sessions, alpha vs SPY). touch10 = a high at least 10% above "
    "the entry within ten sessions. The comparison rule was written before the first "
    "night: see `rule`.")


def score_variants() -> None:
    log = load_variant_log()
    for vid, v in VARIANTS.items():
        ents = [e for e in log.get("entries", []) if e.get("variant") == vid]
        nights = [n for n in log.get("nights", []) if n.get("variant") == vid]
        hist = _light_history({e["symbol"] for e in ents})
        rows = score({"entries": ents}, hist=hist) if ents else []
        _touch10(rows, hist)
        slim = [{k: r.get(k) for k in VARIANT_KEEP if r.get(k) is not None} for r in rows]
        # n_si absent = the first night (2026-10-23 bar), logged before the coverage
        # field existed; that tape carried si_decile on 3,322 of 3,688 US rows
        sess = sorted({n["data_as_of"] for n in nights
                       if any(t.get("n_si", 1) for a in n.get("arms", {}).values()
                              for t in a.values())})
        board = variant_board(slim, nights, v)
        # rule (5): the base arm must reproduce the live list on any night both ran
        live = {}
        for e in load_log().get("entries", []):
            if e.get("market", "US") in v["markets"]:
                live.setdefault((e.get("market", "US"), e["pick_date"]), set()).add(e["symbol"])
        par = []
        for nt in nights:
            got = live.get((nt["market"], nt["pick_date"]))
            if got is None:
                continue
            base = {p for t in nt["arms"].get("base", {}).values() for p in t.get("picks", [])}
            par.append({"pick_date": nt["pick_date"], "match": base == got,
                        **({} if base == got else {"base": sorted(base), "live": sorted(got)})})
        board["parity_vs_live"] = {"nights_with_live": len(par),
                                   "nights_matching": sum(p["match"] for p in par),
                                   "mismatches": [p for p in par if not p["match"]][-20:]}
        check = rule_check(slim, sess, board, v)
        status = check["verdict"]
        as_of = max((r.get("last_date") or "" for r in slim), default="") or (sess[-1] if sess else "")
        common.write_json(VARIANT_OUT, slim, VARIANT_METHOD, as_of, extra={
            "variant": vid, "label": v["label"], "decision": v["decision"],
            "since": v["since"], "target_sessions": v["target_sessions"],
            "sessions_logged": len(sess), "first_night": sess[0] if sess else None,
            "last_night": sess[-1] if sess else None, "status": status,
            "rule": v["rule"], "markets": list(v["markets"]),
            "board": board, "rule_check": check,
            "nights": nights[-90:]})
        print(f"shadow {vid}: {len(sess)} session(s), {len(slim)} scored row(s) -> {VARIANT_OUT.name}")


def _score_variants_safe(markets, force=False) -> None:
    if not (force or any(m in v["markets"] for v in VARIANTS.values() for m in markets)):
        return
    try:
        score_variants()
    except Exception as exc:                          # noqa: BLE001 — never fail the run
        print(f"WARN: shadow variant scoring failed: {exc!r}")


def main():
    args = sys.argv[1:]
    dry, score_only = "--dry" in args, "--score" in args
    variants_only = "--variants-only" in args   # shadow arms only; live untouched
    mkt = "US"
    for a in args:
        if a.startswith("--market="):
            mkt = a.split("=", 1)[1].upper()
    markets = list(MARKETS) if mkt == "ALL" else [mkt]
    if any(m not in MARKETS for m in markets):
        print(f"unknown market {mkt}; known: {', '.join(MARKETS)} or ALL")
        return

    src_as_of = (_load("swing.json").get("as_of")
                 or str(pd.Timestamp.today().date()))
    outcomes = []
    if not score_only:
        for m in markets:
            # D-010 shadow arms first: own log, own cooldown, never the live
            # list. Wrapped so a shadow failure can never cost the live pick.
            try:
                run_variants(m, dry=dry)
            except Exception as exc:                 # noqa: BLE001
                print(f"WARN: shadow variants {m} failed: {exc!r}")
            if variants_only:
                continue
            pick_date = market_today(m)
            if day_resolved(m, pick_date) and not dry:
                print(f"{m}: {pick_date.date()} already resolved "
                      f"({_marker(m, pick_date).read_text().strip()}) — nothing to do")
                continue

            gate, why = freshness(m, pick_date)
            if gate != RC_OK:
                print(f"{'STALE' if gate == RC_STALE else 'TOO LATE'}: {why}")
                outcomes.append(gate)
                if gate == RC_LATE and not dry:
                    mark_resolved(m, pick_date, "no pick — inputs went intraday")
                continue
            data_as_of = str(last_bar_date(m).date())

            # Both tracks run against the same night's data. The momentum track
            # sees the quality-dip picks in `exclude` so one name can never
            # occupy a slot on both lists; the cooldown is shared through the
            # log, which is per-market and therefore already spans both.
            picks, taken = [], set()
            for track in TRACKS:
                tp, ctx = run_screen(m, pick_date=pick_date, track=track,
                                     exclude=taken)
                print(f"{m}/{track} (pick {pick_date.date()}, data {data_as_of}, regime "
                      f"{ctx['regime'].get('label')}): {ctx.get('n_cand', 0)} candidates "
                      f"from {ctx.get('n_pool', 0)} rows, best up10 {ctx.get('best_up10')}, "
                      f"floor ${MARKETS[m]['min_val']/1e6:.0f}M/day, "
                      f"ATR >= {TRACKS[track]['min_atr']}%")
                if ctx.get("barred"):
                    print(f"  cooldown ({ctx['cooldown']} sessions) held back: "
                          f"{', '.join(ctx['barred'])}")
                for p in tp:
                    print(f"  {p['symbol']:14s} {str(p['sector'])[:22]:24s} "
                          f"{str(p['setup']):18s} ATR {p['atr_pct_at_pick']:>5}%  "
                          f"RS {p['rs_1m']}/{p['rs_3m']}/{p['rs_6m']}  {p['close_at_pick']}")
                taken |= {p["symbol"] for p in tp}
                picks += tp
            if dry:
                continue
            if not picks:
                # A legitimate answer: the min_rs floor leaves a slot empty rather
                # than padding it with a laggard. Mark it resolved so the ladder
                # does not re-screen the same empty tape six more times — but say
                # so loudly, because an empty US day is also what a broken input
                # file looks like.
                print(f"{m}: NO PICK for {pick_date.date()} — neither track cleared "
                      f"(pool {ctx.get('n_pool', 0)} rows)")
                mark_resolved(m, pick_date, "no pick — empty screen")
                continue
            append_today(picks, ctx, str(pick_date.date()), m, data_as_of)
            mark_resolved(m, pick_date, f"{len(picks)} picks logged")
        if dry:
            print("--dry: nothing logged")
            return
        if variants_only:
            _score_variants_safe(markets, force=True)
            return RC_OK

    log = load_log()
    _, folded = dedupe(log.get("entries", []))
    if folded:
        print(f"cooldown folded away {len(folded)} repeat entr(ies) logged before the "
              f"rule existed: " + ", ".join(
                  f"{e['symbol']} {e['pick_date']} (+{e['sessions_after']}s after "
                  f"{e['superseded_by']})" for e in folded))
    rows = score(log)
    as_of = max((r.get("last_date") or "" for r in rows), default="") or src_as_of
    missing = sorted({r["symbol"] for r in rows if r.get("verdict") == "no_data"})
    if missing:
        print(f"WARN: no price history for {len(missing)}: {', '.join(missing)}")
    common.write_json(OUT, rows, METHOD, as_of,
                      extra={"scoreboard": scoreboard(rows),
                             "rr_meta": _rr_meta(rows),
                             "n_picks": len(rows),
                             "n_pick_days": len({r.get("pick_date") for r in rows}),
                             "n_superseded": len(folded),
                             "missing_history": missing,
                             "curated_at": log.get("curated_at")})
    _score_variants_safe(markets, force=score_only)
    # picks.json is rewritten either way — a stale-input day still re-scores every
    # past pick, so the tab stays live. The code only reports whether TODAY got a
    # list, which is what the retry ladder acts on: RC_STALE (retry) wins over
    # everything, RC_LATE is a deliberate stop and exits clean.
    return RC_STALE if RC_STALE in outcomes else RC_OK


if __name__ == "__main__":
    sys.exit(main() or 0)
