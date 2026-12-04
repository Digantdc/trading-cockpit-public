#!/usr/bin/env python3
"""US equity-session calendar — the guard that keeps closed-market runs from
forging trading days.

Background (2026-07-19): the launchd agent fires 22:30 *every* day, weekends
included. engine_fx / engine_macro stamped the live TradingView quote with
`Timestamp.now()` unconditionally, so each weekend run appended a full panel of
rows dated Sat/Sun — ^VIX and ^GSPC "closing" on a Saturday. Three forged
sessions (07-11, 07-12, 07-18) reached the parquets before this was caught.

Rule-based rather than data-derived because the question is asked about *today*,
before today's bar exists anywhere. NYSE = US federal holidays, minus Columbus
Day and Veterans Day (NYSE trades both), plus Good Friday.

Kept dependency-free beyond pandas so it imports under the same python3 as the
engines.
"""
from pandas.tseries.holiday import (
    AbstractHolidayCalendar, Holiday, GoodFriday, USMemorialDay, USLaborDay,
    USThanksgivingDay, USPresidentsDay, USMartinLutherKingJr, nearest_workday,
)
import pandas as pd

# 24/7 instruments: crypto genuinely prints on weekends, so a Saturday row for
# these is real data, not a forgery. Everything else needs an open exchange.
ALWAYS_ON = {"BTC-USD", "ETH-USD"}


class NYSECalendar(AbstractHolidayCalendar):
    rules = [
        Holiday("New Year's Day", month=1, day=1, observance=nearest_workday),
        USMartinLutherKingJr,
        USPresidentsDay,
        GoodFriday,
        USMemorialDay,
        Holiday("Juneteenth", month=6, day=19, start_date="2021-06-18",
                observance=nearest_workday),
        Holiday("Independence Day", month=7, day=4, observance=nearest_workday),
        USLaborDay,
        USThanksgivingDay,
        Holiday("Christmas", month=12, day=25, observance=nearest_workday),
    ]


_CAL = NYSECalendar()
_HOLIDAYS = None


def _holidays():
    """Lazy: building the rule set spans 20y and is not free."""
    global _HOLIDAYS
    if _HOLIDAYS is None:
        _HOLIDAYS = set(_CAL.holidays(start="2015-01-01", end="2035-12-31").normalize())
    return _HOLIDAYS


def is_us_session(ts=None) -> bool:
    """True if `ts` (default: today UTC) is a regular NYSE trading day."""
    ts = pd.Timestamp(ts).normalize() if ts is not None else today_utc()
    if ts.dayofweek >= 5:                 # Saturday / Sunday
        return False
    return ts not in _holidays()


# Regular NYSE hours, New York wall clock. Half-days (day after Thanksgiving,
# Christmas Eve) close at 13:00 and are NOT modelled: the cost of missing them is
# that the post-close grace starts three hours late on two days a year, which the
# grace window absorbs anyway.
US_OPEN_HHMM, US_CLOSE_HHMM = (9, 30), (16, 0)

# How long after the close a run is still worth making. The chain the options job
# wants is OI books and 30-day IV — both SETTLED quantities that do not decay the
# moment the bell rings, so a late run is a good run, not a forged one. This
# window exists purely as the last-resort rung: if the Gateway was down for the
# whole session, one post-close attempt still refreshes the tab with real numbers
# instead of leaving it another day stale.
US_POST_CLOSE_GRACE_MIN = 120


def us_session_phase(now=None) -> str:
    """Where the NEW YORK clock is inside today's US session.

    Returns one of:
      "pre"    trading day, before 09:30 ET
      "open"   trading day, 09:30-16:00 ET
      "post"   trading day, within US_POST_CLOSE_GRACE_MIN of the close
      "closed" weekend, holiday, or past the grace window

    WHY THIS EXISTS (2026-08-24). `is_us_session` answers "is today a trading
    day" and nothing more, so a job gated on it fires identically at 04:00 ET and
    at noon. The options ladder needs the finer question — its rungs are pinned to
    a Singapore wall clock, and the SGT->ET offset SHIFTS BY AN HOUR at the US DST
    boundary while Singapore never changes. A fixed SGT ladder that lines up with
    the session in August is an hour off it in December. Asking this in
    America/New_York makes the ladder self-aligning: rungs that land outside the
    session cost a few milliseconds and exit, and the same plist is correct in
    both regimes without a seasonal edit.
    """
    now = pd.Timestamp.now(tz="America/New_York") if now is None else pd.Timestamp(now)
    if now.tzinfo is None:
        now = now.tz_localize("America/New_York")
    else:
        now = now.tz_convert("America/New_York")
    if not is_us_session(now.tz_localize(None).normalize()):
        return "closed"
    minutes = now.hour * 60 + now.minute
    open_m = US_OPEN_HHMM[0] * 60 + US_OPEN_HHMM[1]
    close_m = US_CLOSE_HHMM[0] * 60 + US_CLOSE_HHMM[1]
    if minutes < open_m:
        return "pre"
    if minutes < close_m:
        return "open"
    if minutes < close_m + US_POST_CLOSE_GRACE_MIN:
        return "post"
    return "closed"


def any_market_open(ts=None) -> bool:
    """True if *some* market Digant tracks trades on `ts`.

    Weekends shut everything, so the nightly run has nothing to collect. US
    holidays are different: Asia (KOSPI/Nikkei/TWII/HSI/NSEI) and CME futures
    trade normally, and roughly half his universe is Asian — so the run should
    still go ahead and let the per-engine session gate suppress the US stamps.
    """
    ts = pd.Timestamp(ts).normalize() if ts is not None else today_utc()
    return ts.dayofweek < 5


def today_utc() -> pd.Timestamp:
    return pd.Timestamp.now(tz="UTC").tz_localize(None).normalize()


def last_us_session(ts=None) -> pd.Timestamp:
    """Most recent NYSE session at or before `ts`."""
    ts = pd.Timestamp(ts).normalize() if ts is not None else today_utc()
    for _ in range(10):                   # 10 back-steps clears any holiday run
        if is_us_session(ts):
            return ts
        ts -= pd.Timedelta(days=1)
    return ts


# How long after the 16:00 ET bell a close is treated as SETTLED. The TradingView
# scanner serves equities on a 15-minute delay, so its last daily bar is only the
# true close a little while after the bell; an hour is the same cushion the
# 06:15 job's own header reasons about.
US_SETTLE_GRACE_MIN = 60


def last_settled_us_session(now=None) -> pd.Timestamp:
    """The most recent US session whose CLOSE has settled, asked in New York.

    WHY THIS EXISTS (2026-08-29). The settled-close refresh used `--check-us`,
    i.e. "is TODAY (UTC) a US session". That only ever worked by accident of the
    host's timezone: 06:15 SGT is 22:15 UTC on the PREVIOUS day, so on a Saturday
    morning in Singapore the UTC date was still Friday and the guard passed. The
    machine now runs on IST (UTC+5:30), where 06:15 IST is 00:45 UTC the SAME
    day — so every Saturday rung asked "is Saturday a US session", answered no,
    and skipped. Saturday is the one rung the job exists for: it is what captures
    FRIDAY's US close. Without it Friday's US bar stayed the 22:30 mid-session
    snapshot for the whole weekend, which is precisely the failure
    run_close_refresh.sh's header says it was written to fix.

    Asking the question on the New York clock removes the dependence on the
    host's timezone altogether: the answer is the same run from Singapore, from
    Mumbai, or from a laptop somebody carried to London.
    """
    ny = (pd.Timestamp.now(tz="America/New_York") if now is None
          else pd.Timestamp(now))
    if ny.tzinfo is None:
        ny = ny.tz_localize("America/New_York")
    else:
        ny = ny.tz_convert("America/New_York")
    ref = ny.tz_localize(None).normalize()
    settled_m = US_CLOSE_HHMM[0] * 60 + US_CLOSE_HHMM[1] + US_SETTLE_GRACE_MIN
    if ny.hour * 60 + ny.minute < settled_m:
        ref -= pd.Timedelta(days=1)       # today's bell has not rung (or not settled)
    return last_us_session(ref)


def why_closed(ts=None) -> str:
    """Human-readable reason, for log lines."""
    ts = pd.Timestamp(ts).normalize() if ts is not None else today_utc()
    if ts.dayofweek >= 5:
        return f"{ts.date()} is a {ts.day_name()}"
    if ts in _holidays():
        return f"{ts.date()} is an exchange holiday"
    return f"{ts.date()} is a regular session"


if __name__ == "__main__":
    import sys
    t = today_utc()
    # --check: exit 0 if any tracked market trades today, 1 if all are shut.
    # Deliberately NOT is_us_session — see any_market_open (Asia trades US holidays).
    if "--check" in sys.argv:
        sys.exit(0 if any_market_open(t) else 1)
    # --check-us: exit 0 if TODAY (UTC) is a US session. Used by the 06:15 SGT
    # settled-close refresh, which fires at 22:15 UTC — after the US close on the
    # same UTC day. So "was there a US session on this UTC date" is exactly the
    # question "did anything new settle since the last run". It correctly skips
    # Sunday/Monday SGT (Sat/Sun UTC) and US holidays, on which nothing new
    # settles that the 22:30 run has not already captured for Asia.
    # SUPERSEDED 2026-08-29 by --last-settled-us for the close refresh: the
    # reasoning above holds only while the host clock is SGT. Kept for any other
    # caller that genuinely means "is this UTC date a US session".
    if "--check-us" in sys.argv:
        sys.exit(0 if is_us_session(t) else 1)
    # --us-phase: print pre|open|post|closed for the NY clock right now. The
    # options ladder branches on this; exit code stays 0 so the caller reads the
    # word rather than juggling three exit codes.
    if "--us-phase" in sys.argv:
        print(us_session_phase())
        sys.exit(0)
    # --check-us-open: exit 0 only while the US session is actually tradeable
    # (open, or inside the post-close grace). This is the gate for work that needs
    # a live market, as opposed to --check-us which only asks about the date.
    if "--check-us-open" in sys.argv:
        sys.exit(0 if us_session_phase() in ("open", "post") else 1)
    # --last-settled-us: print the date of the most recent US session whose close
    # has settled, on the NY clock. Exit 0 always — the caller compares the date
    # against what it last captured, which makes the retry rungs idempotent PER
    # SESSION instead of per local calendar day (the local-date marker rolls over
    # at midnight IST, mid-US-session, and would re-run work already done).
    if "--last-settled-us" in sys.argv:
        print(last_settled_us_session().date())
        sys.exit(0)
    if "--why" in sys.argv:
        print(why_closed(t))
        sys.exit(0)
    print(f"today (UTC)   : {t.date()} {t.day_name()}")
    print(f"is_us_session : {is_us_session(t)}  ({why_closed(t)})")
    print(f"last session  : {last_us_session(t).date()}")
    print(f"us phase now  : {us_session_phase()}  ({pd.Timestamp.now(tz='America/New_York').strftime('%Y-%m-%d %H:%M %Z')})")
