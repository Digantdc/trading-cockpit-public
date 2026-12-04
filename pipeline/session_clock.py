"""Exchange-local session dates, and "is this daily bar final yet?" (2026-09-30).

WHY. Two defects in the daily panel (data/ohlcv.parquet), both found on
2026-09-30 while adding a 1D window to the Home heat map:

  * MIS-DATED BARS. The TradingView scanner stamps a daily bar with its session
    OPEN as a UTC epoch, and fetch_today_tv took the UTC date of that. That is
    the exchange's own date everywhere except Sydney: the ASX bar opens at
    23:00 UTC the evening before, so every Australian bar written since the
    market joined (2026-09-07) sat one day early -- 346 bars dated Sunday
    2026-09-27, and Wednesday's session written over Tuesday's.
  * PART-DAY BARS. The 06:15 SGT close run reaches its fetch step at ~09:00
    SGT (the universe steps ahead of it take ~2.5h), an hour into the Tokyo,
    Seoul and Sydney sessions, and wrote those part-days (10-15% of a normal
    day's volume) as daily bars. The same run then never saw the previous
    day's final bar, so whole sessions went missing (Japan and Korea 09-29).

WHAT. session_date() reads the epoch in the exchange's own timezone (the
scanner returns it per symbol in `timezone`). bar_is_final() says whether a
bar can go into the daily panel: one dated before today at its exchange is
final; one dated today is final only once the exchange is out of its regular
session AND the regular close, plus the feed's delay and SETTLE_MIN, has
passed. The close table is what covers lunch breaks (Tokyo 11:30-12:30, Hong
Kong 12:00-13:00, Shanghai 11:30-13:00) and the minutes after the bell, when
`current_session` already reads "out_of_session" but the delayed feed has not
printed the close yet. An early close (half-day) only delays a bar to the
next run, which rewrites the previous session anyway (fetch_today_tv [1]/[2]).
"""
import datetime as dt
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# Regular close per exchange timezone, local wall clock, closing auction and
# any close-price session included. Every timezone in the universe as of
# 2026-09-30 (22 markets + CBOE:VIX); a zone missing here uses DEFAULT_CLOSE.
SESSION_CLOSE = {
    "America/New_York": (16, 0),    # NYSE, Nasdaq, AMEX, CBOE, OTC
    "America/Toronto": (16, 0),     # TSX, TSXV
    "America/Chicago": (15, 15),    # CBOE:VIX (16:15 ET)
    "Europe/London": (16, 35),      # LSE closing auction 16:30-16:35
    "Europe/Paris": (17, 35),       # Euronext closing call
    "Europe/Amsterdam": (17, 35),
    "Europe/Berlin": (17, 35),      # Xetra closing auction
    "Europe/Madrid": (17, 35),
    "Europe/Rome": (17, 45),        # Euronext Milan auction, random end
    "Europe/Zurich": (17, 35),      # SIX closing auction 17:20-17:30+
    "Europe/Stockholm": (17, 30),
    "Europe/Copenhagen": (17, 0),
    "Europe/Helsinki": (18, 30),
    "Europe/Oslo": (16, 30),
    "Europe/Warsaw": (17, 5),       # GPW post-close trading to 17:05
    "Asia/Tokyo": (15, 30),         # TSE closing auction 15:25-15:30 (since 2024-11)
    "Asia/Seoul": (15, 30),         # KRX closing auction 15:20-15:30
    "Asia/Taipei": (14, 30),        # 13:30 close; fixed-price after-hours to 14:30
    "Asia/Hong_Kong": (16, 10),     # closing auction session 16:00-16:10
    "Asia/Shanghai": (15, 30),      # 15:00 close; STAR fixed-price trading to 15:30
    "Asia/Kolkata": (16, 0),        # 15:30 close; closing session to 16:00
    "Asia/Singapore": (17, 6),      # closing routine 17:00-17:06
    "Australia/Sydney": (16, 12),   # closing single-price auction ~16:10-16:12
}
DEFAULT_CLOSE = (18, 30)
SETTLE_MIN = 15             # cushion after close + feed delay
DEFAULT_DELAY_S = 1200      # an update_mode we cannot parse: assume the longest seen

# A symbol whose scanner row carries no timezone falls back by suffix. Only
# Sydney actually differs from UTC dating, but the settle test needs a zone.
_SUFFIX_TZ = ((".AX", "Australia/Sydney"), (".T", "Asia/Tokyo"), (".KS", "Asia/Seoul"),
              (".KQ", "Asia/Seoul"), (".TWO", "Asia/Taipei"), (".TW", "Asia/Taipei"),
              (".HK", "Asia/Hong_Kong"), (".SS", "Asia/Shanghai"), (".SZ", "Asia/Shanghai"),
              (".NS", "Asia/Kolkata"), (".BO", "Asia/Kolkata"), (".SI", "Asia/Singapore"),
              (".L", "Europe/London"), (".TO", "America/Toronto"), (".V", "America/Toronto"))
_ZONES = {}


def zone(name):
    """ZoneInfo for `name`; None when the name is missing or unknown."""
    if not name:
        return None
    if name not in _ZONES:
        try:
            _ZONES[name] = ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            _ZONES[name] = None
    return _ZONES[name]


def zone_name(tz, symbol=""):
    """The scanner's timezone when usable, else a suffix guess, else New York."""
    if zone(tz) is not None:
        return tz
    for suf, name in _SUFFIX_TZ:
        if symbol.endswith(suf):
            return name
    return "America/New_York"


def session_date(ts, tz):
    """Exchange-local calendar date of a bar's session-open epoch."""
    return dt.datetime.fromtimestamp(ts, zone(tz) or dt.UTC).date()


def feed_delay_s(update_mode):
    """Seconds the scanner's feed lags: 'streaming' 0, 'delayed_streaming_900' 900."""
    if update_mode == "streaming":
        return 0
    m = re.search(r"(\d+)$", str(update_mode or ""))
    return int(m.group(1)) if m else DEFAULT_DELAY_S


def bar_is_final(bar_date, tz, current_session, update_mode, now=None):
    """True when the daily bar dated `bar_date` (exchange-local) can no longer
    change: its date is before today at the exchange, or it is today's and the
    exchange is out of session with the close (+ feed delay + SETTLE_MIN) passed."""
    z = zone(tz) or dt.UTC
    now = (now or dt.datetime.now(dt.UTC)).astimezone(z)
    today = now.date()
    if bar_date < today:
        return True
    if bar_date > today or current_session == "market":
        return False
    hh, mm = SESSION_CLOSE.get(tz, DEFAULT_CLOSE)
    final_at = (now.replace(hour=hh, minute=mm, second=0, microsecond=0)
                + dt.timedelta(seconds=feed_delay_s(update_mode) + 60 * SETTLE_MIN))
    return now >= final_at


def live_bars(tv_tickers, now=None, batch=400):
    """{tv_ticker: exchange-local date} for every ticker whose CURRENT daily bar
    is not final -- the bar a history pull made right now would end on. One
    scanner call per `batch` tickers; a failed call marks nothing live."""
    import tv_source
    tickers, out = list(dict.fromkeys(tv_tickers)), {}
    cols = ("time", "timezone", "current_session", "update_mode")
    for i in range(0, len(tickers), batch):
        try:
            res = tv_source.scan(tickers[i:i + batch], columns=cols)
        except Exception as e:  # noqa: BLE001 -- callers treat this as advisory
            print(f"WARN: session_clock.live_bars scan failed ({type(e).__name__}: {e})")
            continue
        for tkr, d in res.items():
            t = d.get("time")
            if not isinstance(t, (int, float)) or t <= 0:
                continue
            tz = zone_name(d.get("timezone"), tkr)
            day = session_date(t, tz)
            if not bar_is_final(day, tz, d.get("current_session"), d.get("update_mode"), now):
                out[tkr] = day
    return out


def drop_live(hist, live, sym_col="symbol"):
    """Drop rows of a long history frame [symbol, date, ...] dated on or after
    the symbol's live (unfinished) session. Returns (frame, n_dropped)."""
    import pandas as pd
    if hist is None or hist.empty or not live:
        return hist, 0
    cut = hist[sym_col].map(lambda s: pd.Timestamp(live[s]) if s in live else pd.NaT)
    bad = cut.notna() & (pd.to_datetime(hist["date"]) >= cut)
    return hist[~bad].reset_index(drop=True), int(bad.sum())
