"""seasonality_stats.py -- reference definitions for Macro > Seasonality (lane season-data, 2026-10-23).

Pure functions on ONE series' own sessions: no files, no network. web/seasonality.js
reimplements them in the browser (every window / currency / year filter recomputes), so
the definitions below are the contract -- tests/test_seasonality.py locks them down and
pipeline/build_seasonality.py uses them to write web/data/seasonality/index.json, whose
`ref` block is the JS parity fixture.

Conventions
  dates    numpy datetime64[D], strictly ascending -- exchange session dates
  closes   numpy float64, > 0, same length
  Results are PERCENT and unrounded; None where undefined. Rounding is the build's job.

Definitions (state/briefs/season-data.md)
  sessions   the TradingView daily closes from the series' daily start (first year Y with
             >= 200 sessions in every year Y..last full year; never before 1950), minus
             exact-repeat filler bars at level >= 400 (drop_flat_fillers). The packs carry
             exactly these sessions, so the browser sees the same series.
  r_t        c_t / c_{t-1} - 1 over the series' own consecutive sessions (r_0 undefined).
  m(y,k)     close of the last session of month k / close of the last session of the
             previous calendar month - 1; null when either month has no session.
  v(y,k)     sample st.dev (n-1) of the r_t dated in month k * sqrt(252) * 100; needs >= 10.
  ydd(y)     min over sessions t in y of c_t / peak_t - 1, peak_t = max(last close before
             year y, closes of y up to t). The first year of a series has no prior close.
  fwd        anchor (month, day); s = last session dated <= (y, anchor) (Feb 29 -> Feb 28);
             end = s + td sessions, or the last session of year y for "ye"; null past the data.
  tom(y)     mean r on turn-of-month sessions (last session of a month, first 3 of a month)
             - mean r on the other sessions dated in y.
  santa(y)   close of the 2nd session of Jan(y+1) / close of the session just before the
             last 5 sessions of Dec(y) - 1.
  f5(y)      close of the 5th session of Jan(y) / last close of Dec(y-1) - 1;
  f5r(y)     last close of Dec(y) / close of the 5th session of Jan(y) - 1.
  mon(y)     mean r on Mondays - mean r on Tue-Fri sessions (weekend sessions in neither).
  ph(y)      mean r on sessions whose next weekday has no session - mean r on the others
             (the series' final session is in neither: its next weekday is unknown).
  describe   [mean, median, hit % > 0, n, t = mean / (sd / sqrt n), p two-sided Student-t, df n-1]
"""
from __future__ import annotations

import math
import statistics

import numpy as np

FULL_CAP_YEAR = 1950        # full-history cap: nothing before 1950-01-01
MIN_SESSIONS = 200          # a "daily" year has at least this many sessions
MIN_FULL_YEARS = 15         # an index needs this many full daily years to be kept
VOL_MIN_N = 10              # monthly vol needs this many session returns
ANN = 252
TOM_FIRST = 3               # first N sessions of a month are turn-of-month
PACK_MIN_INT = 10_000       # min(close) * scale >= this -> rounding <= 0.005 %
FILLER_MIN_LEVEL = 400.0    # exact repeat closes at/above this level are filler bars

HORIZONS = [
    {"k": "1w", "label": "1 week", "td": 5},
    {"k": "1m", "label": "1 month", "td": 21},
    {"k": "3m", "label": "3 months", "td": 63},
    {"k": "ye", "label": "To year-end", "td": None},
    {"k": "6m", "label": "6 months", "td": 126},
    {"k": "12m", "label": "12 months", "td": 252},
]


# ------------------------------------------------------------------ calendar
def as_dates(dates) -> np.ndarray:
    return np.asarray(dates, dtype="datetime64[D]")


class Cal:
    """Calendar fields of a session-date array, computed once per series."""

    def __init__(self, dates):
        d = as_dates(dates)
        self.dates = d
        self.n = len(d)
        self.dint = d.astype(np.int64)                          # days since 1970-01-01
        self.year = d.astype("datetime64[Y]").astype(np.int64) + 1970
        self.mkey = d.astype("datetime64[M]").astype(np.int64)  # months since 1970-01
        self.month = self.mkey % 12 + 1
        self.day = (d - d.astype("datetime64[M]")).astype(np.int64) + 1
        self.wday = (self.dint + 3) % 7                          # Monday = 0 (1970-01-01 = Thu)

    def year_idx(self, y):
        lo = np.searchsorted(self.year, y, side="left")
        hi = np.searchsorted(self.year, y, side="right")
        return np.arange(lo, hi)

    def month_idx(self, y, k):
        mk = (y - 1970) * 12 + (k - 1)
        lo = np.searchsorted(self.mkey, mk, side="left")
        hi = np.searchsorted(self.mkey, mk, side="right")
        return np.arange(lo, hi)

    def month_last(self) -> dict:
        """{month key: index of the month's last session}."""
        if self.n == 0:
            return {}
        ends = np.r_[np.nonzero(np.diff(self.mkey))[0], self.n - 1]
        return {int(self.mkey[i]): int(i) for i in ends}


def mkey(y, k) -> int:
    return (y - 1970) * 12 + (k - 1)


def days_in_month(y, k) -> int:
    if k == 12:
        return 31
    return int((np.datetime64(f"{y:04d}-{k + 1:02d}-01") - np.datetime64(f"{y:04d}-{k:02d}-01")).astype(int))


# ----------------------------------------------------------- filler bars
def drop_flat_fillers(dates, closes, min_level=FILLER_MIN_LEVEL):
    """Drop sessions whose close repeats the previous close EXACTLY while the level is
    >= min_level: TradingView's history carries holiday filler bars (e.g. Nikkei on every
    Japanese holiday in the 1980s, KOSPI 2000-01, TSX, STI, Euro Stoxx 50 on 1 Jan / 25 Dec)
    and stale prints (S&P 500 Fridays in 2005-06). At level >= 400 a genuine unchanged
    close at 0.01 precision is about 1 session in 1,000 or rarer, while below it (S&P 500 in
    the 1950s at 20-60) genuine ties are common and are kept. Monthly returns and drawdowns
    are unchanged by construction (the repeated close is the same number); the fix matters
    for session counts, volatility, turn-of-month, Monday, pre-holiday, Santa and first-five
    logic. Returns (dates, closes, n dropped)."""
    d, c = as_dates(dates), np.asarray(closes, dtype=float)
    if len(c) < 2:
        return d, c, 0
    tie = np.r_[False, c[1:] == c[:-1]] & (c >= min_level)
    return d[~tie], c[~tie], int(tie.sum())


# ------------------------------------------------------------- daily start
def first_daily_year(dates, last_full_year, min_sessions=MIN_SESSIONS):
    """First calendar year Y such that EVERY year Y..last_full_year has >= min_sessions
    sessions; None when last_full_year itself falls short (or has no data)."""
    cal = Cal(dates)
    if cal.n == 0:
        return None
    ys, cnt = np.unique(cal.year, return_counts=True)
    counts = dict(zip(ys.tolist(), cnt.tolist()))
    y, first = last_full_year, None
    while counts.get(y, 0) >= min_sessions:
        first, y = y, y - 1
    return first


def start_year(dates, last_full_year, min_sessions=MIN_SESSIONS, cap_year=FULL_CAP_YEAR):
    """y0 = max(first full daily year, cap_year); None when the series never turns daily."""
    y = first_daily_year(dates, last_full_year, min_sessions)
    return None if y is None else max(y, cap_year)


# ----------------------------------------------------------------- returns
def session_returns(closes) -> np.ndarray:
    c = np.asarray(closes, dtype=float)
    r = np.full(len(c), np.nan)
    if len(c) > 1:
        r[1:] = c[1:] / c[:-1] - 1.0
    return r


def monthly_returns(dates, closes, y0, cur_year, cur_month=12):
    """Rows y0..cur_year of 12 monthly returns (%). In cur_year, months after cur_month are
    None; cur_month itself is month-to-date (same formula, the month simply is not over)."""
    cal = Cal(dates)
    c = np.asarray(closes, dtype=float)
    last = cal.month_last()
    rows = []
    for y in range(y0, cur_year + 1):
        row = []
        for k in range(1, 13):
            if y == cur_year and k > cur_month:
                row.append(None)
                continue
            a, b = last.get(mkey(y, k) - 1), last.get(mkey(y, k))
            row.append(None if a is None or b is None else (c[b] / c[a] - 1.0) * 100.0)
        rows.append(row)
    return rows


def monthly_vol(dates, closes, y0, cur_year, cur_month=12, min_n=VOL_MIN_N):
    """Rows y0..cur_year of annualised monthly volatility (%), None under min_n returns."""
    cal = Cal(dates)
    r = session_returns(closes)
    rows = []
    for y in range(y0, cur_year + 1):
        row = []
        for k in range(1, 13):
            if y == cur_year and k > cur_month:
                row.append(None)
                continue
            rs = r[cal.month_idx(y, k)]
            rs = rs[~np.isnan(rs)]
            row.append(float(np.std(rs, ddof=1) * math.sqrt(ANN) * 100.0) if len(rs) >= min_n else None)
        rows.append(row)
    return rows


def year_drawdowns(dates, closes, y0, cur_year):
    """ydd(y) for y0..cur_year (%, <= 0); None for a year without sessions."""
    cal = Cal(dates)
    c = np.asarray(closes, dtype=float)
    out = []
    for y in range(y0, cur_year + 1):
        idx = cal.year_idx(y)
        if len(idx) == 0:
            out.append(None)
            continue
        prior = c[idx[0] - 1] if idx[0] >= 1 else -np.inf
        peak = np.maximum.accumulate(np.r_[prior, c[idx]])[1:]
        out.append(float(min(0.0, np.min(c[idx] / peak - 1.0)) * 100.0))
    return out


def ytd_return(dates, closes, cur_year):
    """Last close / last close before cur_year - 1 (%); None without a cur_year session."""
    cal = Cal(dates)
    c = np.asarray(closes, dtype=float)
    idx = cal.year_idx(cur_year)
    if len(idx) == 0 or idx[0] < 1 or cal.year[idx[0] - 1] != cur_year - 1:
        return None
    return float((c[idx[-1]] / c[idx[0] - 1] - 1.0) * 100.0)


def anchor_of(dates):
    """(month, day) of the series' last session."""
    cal = Cal(dates)
    return int(cal.month[-1]), int(cal.day[-1])


def forward_returns(dates, closes, anchor, y0, last_full_year, horizons=HORIZONS):
    """Rows y0..last_full_year, one value per horizon (%), in `horizons` order."""
    cal = Cal(dates)
    c = np.asarray(closes, dtype=float)
    am, ad = anchor
    rows = []
    for y in range(y0, last_full_year + 1):
        target = np.datetime64(f"{y:04d}-{am:02d}-{min(ad, days_in_month(y, am)):02d}")
        s = int(np.searchsorted(cal.dates, target, side="right")) - 1
        yi = cal.year_idx(y)
        row = []
        for h in horizons:
            if s < 0:
                row.append(None)
                continue
            if h["td"] is None:
                e = int(yi[-1]) if len(yi) else -1
            else:
                e = s + int(h["td"])
            row.append((c[e] / c[s] - 1.0) * 100.0 if s <= e < cal.n else None)
        rows.append(row)
    return rows


# ----------------------------------------------------------- finer timing
def _mean_diff(r, a_mask, b_mask):
    a, b = r[a_mask], r[b_mask]
    if len(a) == 0 or len(b) == 0:
        return None
    return float((a.mean() - b.mean()) * 100.0)


def tom_flags(dates, last_month_complete=True) -> np.ndarray:
    """True on turn-of-month sessions: the last session of a month, or one of the first
    TOM_FIRST sessions of a month. The series' final session counts as a month's last only
    when its month is complete."""
    cal = Cal(dates)
    n = cal.n
    if n == 0:
        return np.zeros(0, bool)
    is_last = np.zeros(n, bool)
    is_last[:-1] = cal.mkey[1:] != cal.mkey[:-1]
    is_last[-1] = bool(last_month_complete)
    starts = np.r_[0, np.nonzero(np.diff(cal.mkey))[0] + 1]
    gid = np.cumsum(np.r_[0, (np.diff(cal.mkey) != 0).astype(int)])
    rank = np.arange(n) - starts[gid]
    return is_last | (rank < TOM_FIRST)


def tom_by_year(dates, closes, y0, last_full_year, last_month_complete=True):
    cal = Cal(dates)
    r = session_returns(closes)
    ok = ~np.isnan(r)
    tom = tom_flags(dates, last_month_complete)
    out = []
    for y in range(y0, last_full_year + 1):
        iy = (cal.year == y) & ok
        out.append(_mean_diff(r, iy & tom, iy & ~tom))
    return out


def santa_by_year(dates, closes, y0, last_full_year):
    cal = Cal(dates)
    c = np.asarray(closes, dtype=float)
    out = []
    for y in range(y0, last_full_year + 1):
        dec, jan = cal.month_idx(y, 12), cal.month_idx(y + 1, 1)
        if len(dec) >= 5 and len(jan) >= 2 and dec[-5] - 1 >= 0:
            out.append(float((c[jan[1]] / c[dec[-5] - 1] - 1.0) * 100.0))
        else:
            out.append(None)
    return out


def first_five_by_year(dates, closes, y0, last_full_year):
    """(f5 list, f5r list) for y0..last_full_year."""
    cal = Cal(dates)
    c = np.asarray(closes, dtype=float)
    f5, f5r = [], []
    for y in range(y0, last_full_year + 1):
        jan, decp, dec = cal.month_idx(y, 1), cal.month_idx(y - 1, 12), cal.month_idx(y, 12)
        ok = len(jan) >= 5
        f5.append(float((c[jan[4]] / c[decp[-1]] - 1.0) * 100.0) if ok and len(decp) else None)
        f5r.append(float((c[dec[-1]] / c[jan[4]] - 1.0) * 100.0) if ok and len(dec) else None)
    return f5, f5r


def monday_by_year(dates, closes, y0, last_full_year):
    cal = Cal(dates)
    r = session_returns(closes)
    ok = ~np.isnan(r)
    mon = cal.wday == 0
    tue_fri = (cal.wday >= 1) & (cal.wday <= 4)
    return [_mean_diff(r, (cal.year == y) & ok & mon, (cal.year == y) & ok & tue_fri)
            for y in range(y0, last_full_year + 1)]


def preholiday_flags(dates):
    """(pre-holiday flag, defined flag) per session: the next weekday after the session's
    date has no session. Undefined for the final session."""
    cal = Cal(dates)
    nxt = cal.dint + 1
    w = (nxt + 3) % 7
    nxt = nxt + np.where(w == 5, 2, np.where(w == 6, 1, 0))
    ph = ~np.isin(nxt, cal.dint)
    defined = np.ones(cal.n, bool)
    if cal.n:
        defined[-1] = False
        ph[-1] = False
    return ph, defined


def preholiday_by_year(dates, closes, y0, last_full_year):
    cal = Cal(dates)
    r = session_returns(closes)
    ok = ~np.isnan(r)
    ph, defined = preholiday_flags(dates)
    return [_mean_diff(r, (cal.year == y) & ok & defined & ph, (cal.year == y) & ok & defined & ~ph)
            for y in range(y0, last_full_year + 1)]


# ------------------------------------------------------------- statistics
def _betacf(a, b, x, maxit=500, eps=3e-16, fpmin=1e-300):
    """Continued fraction for the incomplete beta (modified Lentz)."""
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = fpmin if abs(d) < fpmin else d
    d = 1.0 / d
    h = d
    for m in range(1, maxit + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = fpmin if abs(d) < fpmin else d
        c = 1.0 + aa / c
        c = fpmin if abs(c) < fpmin else c
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = fpmin if abs(d) < fpmin else d
        c = 1.0 + aa / c
        c = fpmin if abs(c) < fpmin else c
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < eps:
            break
    return h


def betai(a, b, x):
    """Regularised incomplete beta I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    lbt = (math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
           + a * math.log(x) + b * math.log(1.0 - x))
    bt = math.exp(lbt)
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def t_two_sided_p(t, df):
    """Two-sided Student-t p-value: P(|T| >= |t|) with df degrees of freedom."""
    if t is None or df is None or df <= 0 or not math.isfinite(t):
        return None
    return betai(df / 2.0, 0.5, df / (df + t * t))


def describe(values):
    """[mean, median, hit, n, t, p] of the non-null values (hit = % > 0; t uses the n-1
    st.dev; p = two-sided Student-t, df = n-1). Undefined parts are None."""
    x = [float(v) for v in values if v is not None and math.isfinite(v)]
    n = len(x)
    if n == 0:
        return [None, None, None, 0, None, None]
    mean = sum(x) / n
    med = statistics.median(x)
    hit = 100.0 * sum(1 for v in x if v > 0) / n
    t = p = None
    if n >= 2:
        sd = math.sqrt(sum((v - mean) ** 2 for v in x) / (n - 1))
        if sd > 0:
            t = mean / (sd / math.sqrt(n))
            p = t_two_sided_p(t, n - 1)
    return [mean, med, hit, n, t, p]


def compound(pcts):
    """Compound a list of % returns into one % return; None if any is missing."""
    if any(v is None for v in pcts):
        return None
    g = 1.0
    for v in pcts:
        g *= 1.0 + v / 100.0
    return (g - 1.0) * 100.0


def month_table_series(mrows, y0):
    """Accessor m(y, k) over rows that start at y0 (None outside the table)."""
    def get(y, k):
        i = y - y0
        if i < 0 or i >= len(mrows):
            return None
        return mrows[i][k - 1]
    return get


def month_excess(mrows, y0, years):
    """{k: [m(y,k) - mean of the year's other 11 months for y in years]} using only years
    whose 12 months are all present."""
    get = month_table_series(mrows, y0)
    out = {k: [] for k in range(1, 13)}
    for y in years:
        row = [get(y, k) for k in range(1, 13)]
        if any(v is None for v in row):
            continue
        tot = sum(row)
        for k in range(1, 13):
            out[k].append(row[k - 1] - (tot - row[k - 1]) / 11.0)
    return out


def halves_diff(mrows, y0, years):
    """H1(y) - H2(y), each half compounded from its months, for years with 12 months."""
    get = month_table_series(mrows, y0)
    out = []
    for y in years:
        h1 = compound([get(y, k) for k in range(1, 7)])
        h2 = compound([get(y, k) for k in range(7, 13)])
        if h1 is not None and h2 is not None:
            out.append(h1 - h2)
    return out


def winter_summer_diff(mrows, y0, years):
    """Winter(y) = Nov(y-1)..Apr(y) minus Summer(y) = May..Oct(y), compounded."""
    get = month_table_series(mrows, y0)
    out = []
    for y in years:
        w = compound([get(y - 1, 11), get(y - 1, 12)] + [get(y, k) for k in range(1, 5)])
        s = compound([get(y, k) for k in range(5, 11)])
        if w is not None and s is not None:
            out.append(w - s)
    return out


def ref_block(mrows, y0, window):
    """The `ref` entry for one index: stats over years window[0]..window[1] of the
    (already rounded) monthly-return table."""
    years = list(range(window[0], window[1] + 1))
    get = month_table_series(mrows, y0)
    month = [describe([get(y, k) for y in years])[:5] for k in range(1, 13)]
    mex = month_excess(mrows, y0, years)
    return {"month": month,
            "mex": [describe(mex[k]) for k in range(1, 13)],
            "h1h2": describe(halves_diff(mrows, y0, years)),
            "sim": describe(winter_summer_diff(mrows, y0, years))}


# ------------------------------------------------------------------- packs
def pack_scale(closes, min_int=PACK_MIN_INT) -> int:
    """Smallest power of ten s with min(close) * s >= min_int."""
    mn = float(np.min(np.asarray(closes, dtype=float)))
    if not (mn > 0):
        raise ValueError("closes must be positive")
    s = 1
    while mn * s < min_int:
        s *= 10
    return s


def quantize(closes, s) -> np.ndarray:
    return np.round(np.asarray(closes, dtype=float) * s).astype(np.int64)


def delta_encode(q) -> list:
    q = np.asarray(q, dtype=np.int64)
    if len(q) == 0:
        return []
    return [int(q[0])] + np.diff(q).astype(np.int64).tolist()


def delta_decode(c, s) -> np.ndarray:
    return np.cumsum(np.asarray(c, dtype=np.int64)) / s


def day_gaps(dates) -> list:
    d = as_dates(dates).astype(np.int64)
    if len(d) == 0:
        return []
    return [0] + np.diff(d).astype(np.int64).tolist()


def gaps_to_dates(t0, dt) -> np.ndarray:
    return np.datetime64(t0, "D") + np.cumsum(np.asarray(dt, dtype=np.int64)).astype("timedelta64[D]")


# --------------------------------------------------------------------- USD
def splice_legacy(fx_dates, fx_closes, leg_dates, leg_closes, per_eur, switch="1999-01-01"):
    """USD per EUR series: per_eur / legacy (legacy quoted LOCAL per USD, e.g. USDDEM)
    before `switch`, the EURUSD quote on/after it."""
    sw = np.datetime64(switch, "D")
    fd, fc = as_dates(fx_dates), np.asarray(fx_closes, dtype=float)
    ld, lc = as_dates(leg_dates), np.asarray(leg_closes, dtype=float)
    pre, post = ld < sw, fd >= sw
    return np.r_[ld[pre], fd[post]], np.r_[per_eur / lc[pre], fc[post]]


def usd_closes(idx_dates, idx_closes, fx_dates, fx_closes, inv, fx_start=None):
    """As-of translation: each index session takes the last FX close dated on or before it
    (FX before `fx_start` is ignored). Returns (iu, usd closes for sessions iu..end, FX
    staleness in days per session) -- iu is None when no session has FX."""
    d, c = as_dates(idx_dates), np.asarray(idx_closes, dtype=float)
    fd, fc = as_dates(fx_dates), np.asarray(fx_closes, dtype=float)
    if fx_start is not None:
        keep = fd >= np.datetime64(fx_start, "D")
        fd, fc = fd[keep], fc[keep]
    if len(fd) == 0 or len(d) == 0:
        return None, np.array([]), np.array([])
    pos = np.searchsorted(fd, d, side="right") - 1
    ok = np.nonzero(pos >= 0)[0]
    if len(ok) == 0:
        return None, np.array([]), np.array([])
    iu = int(ok[0])
    p = pos[iu:]
    fx = fc[p]
    usd = c[iu:] / fx if inv else c[iu:] * fx
    stale = (d[iu:] - fd[p]).astype(np.int64)
    return iu, usd, stale
