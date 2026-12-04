"""IPO aftermarket + valuation analytics -> web/data/ipo_perf.json (joined to web/data/ipo_history.json on id).

    python3 pipeline/build_ipo_perf.py            # build from whatever bars are stored (partial is fine)
    python3 pipeline/build_ipo_perf.py --check    # validate the written file (exit 1 on a problem)
    python3 pipeline/build_ipo_perf.py --dry-run  # build and print, write nothing

Inputs (all local; no network): web/data/ipo_history.json (the listings), data/ipo_history/px/ (ipo_px_fetch.py:
TradingView daily closes since listing, split-adjusted AND unadjusted, plus the local indices),
data/ipo_history/us_overview.json (ipo_us_overview.py: Nasdaq deal terms), web/data/fin/<2 hex>.json (statement
history of the cockpit universe; TradingView -> cockpit symbol by fetch_fundamentals.joins()), FX history
(ipo_hist_common.FxHistory: data/fx_series.parquet month averages) and state/research/ipo/lockup_rules.json.

Definitions (fractions, 0.12 = +12%; medians, n always carried):
  split factor f   adjusted ÷ unadjusted close on the first bar: every return against the offer uses offer × f, so
                   a split, consolidation, bonus issue or 送转 since listing does not distort it
  d1               first close ÷ offer − 1 (unadjusted close vs the offer as printed)
  r1w … r3y        adjusted close 5 / 21 / 63 / 126 / 252 / 378 / 504 / 756 sessions after the first ÷ (offer × f) − 1
  since            latest adjusted close ÷ (offer × f) − 1 · a_since = latest ÷ first close − 1
  b_since          the local index over the same dates: its last close before the listing day -> the IPO's last bar
  x_since, x1y     wealth relative: (1 + IPO return) ÷ (1 + index return over the same dates) − 1
  peak_ret         highest close since listing vs the offer · peak_date · dd_peak = latest ÷ highest close − 1
  days_above       share of sessions closing above the offer (offer × f)
  val_ipo_usd      US: offer × Nasdaq "Shares Outstanding" (val_src exact); else offer × f × today's share count
                   (TradingView market cap ÷ last close) — approx; USD at the listing month's FX
  val_now_usd      TradingView market cap today · val_chg = val_now_usd − val_ipo_usd (USD)
  ps_ipo / ps_now  value at IPO ÷ revenue of the last fiscal year ended before listing · market cap ÷ TTM revenue
  rev_x            TTM revenue now ÷ that fiscal year's revenue · rev_fy (USD) · fy_ipo = its fiscal-year label
  lockup           US: Nasdaq's lock-up expiry (exact); elsewhere the market's standard rule (rule) — the next unlock
                   still ahead, else the main one; lockup_ev names it, lockup_conf carries the rule's confidence
                   (high / medium / low) · quiet = Nasdaq's QuietPeriodExpirationDate as printed (pricing + 40 days)
  sec_pct          holders' shares ÷ shares offered (US, Nasdaq) · left_usd = deal size × d1 (money left on the table)
  inst             not a SPAC / FPO / direct listing, not an SME / GEM / KONEX / Beijing board, and a deal of
                   US$25M+ (no deal size published: value at IPO US$100M+); second listings (A+H) stay in
  px_status        ok · no_tv (TradingView has no symbol / bars) · delisted (the symbol no longer trades) · pending
Never a fair value, target, rating or consensus figure.
"""
from __future__ import annotations

import argparse
import bisect
import datetime as dt
import json
import math
import statistics
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402
import ipo_common as ic  # noqa: E402
import ipo_hist_common as hc  # noqa: E402
import ipo_kind  # noqa: E402
import ipo_px_fetch as px  # noqa: E402

OUT_PATH = config.WEB_DATA_DIR / "ipo_perf.json"
SECTOR_PATH = config.WEB_DATA_DIR / "ipo_perf_sector.json"      # sector-level cohorts (History matrices), own file
HIST_PATH = config.WEB_DATA_DIR / "ipo_history.json"
LIVE_PATH = config.WEB_DATA_DIR / "ipo.json"
FIN_DIR = config.WEB_DATA_DIR / "fin"
OVERVIEW_PATH = hc.HIST_DIR / "us_overview.json"
RULES_PATH = config.ROOT / "state" / "research" / "ipo" / "lockup_rules.json"
SGT = ZoneInfo("Asia/Singapore")

SIZE_CAP = 2_000_000             # raised from 1.5 MB on 2026-10-20 (audit D8): ~23 KB a month of new rows
SIG = 4
# Densest first: a row's trailing unknowns are TRIMMED (a row may be shorter than cols; a missing cell = null).
# Four §8 fields are exact functions of other cells and ship as formulas (envelope "derived", DERIVED below) to keep
# the file under 1.5 MB: val_chg, left_usd, x_since, peak_ret.
COLS = ["id", "kind", "inst", "px_status", "d1", "since", "dd_peak", "b_since", "val_ipo_usd", "val_src", "val_now_usd",
        "lockup", "lockup_src", "split_f", "a_since", "days_above", "r1w", "r1m", "r3m", "r6m", "r1y", "x1y", "r18m",
        "r2y", "r3y", "peak_date", "ps_ipo", "ps_now", "rev_x", "rev_fy", "fy_ipo", "quiet", "sec_pct", "lockup_ev",
        "lockup_conf", "px_last", "val_note"]
DERIVED = {"val_chg": "val_now_usd - val_ipo_usd",
           "left_usd": "deal_size_usd (ipo_history.json) * d1",
           "x_since": "(1 + since) / (1 + b_since) - 1",
           "peak_ret": "(1 + since) / (1 + dd_peak) - 1"}
# bench key per row is not a column: BENCH_RULE in the envelope ("bench_rule") maps cc / cc:board to it.
SIG_ROW = 3                      # returns and ratios in rows: 3 significant figures (USD values and split_f: 4)
SECTOR_COLS = ["n", "raised_usd", "med_val_ipo", "med_d1", "n_d1", "med_since", "n_since", "med_x", "pct_above",
               "left_usd", "med_ps_ipo", "n_ps"]          # what the History matrices print, n alongside each median
SIG_ROW_2 = ("r1w", "r1m", "r3m", "r18m", "r2y", "r3y", "x1y", "a_since", "days_above")   # 2 significant figures
QUIET_KEEP_DAYS = 30             # Nasdaq's quiet-period end is shown while it is ahead or under 30 days old
# over SIZE_CAP the builder drops these columns, in this order, until the file fits (stats.dropped_cols says which)
DROP_ORDER = ("r18m", "peak_date", "r1w", "days_above", "x1y", "a_since")
SECTOR_MIN_N = 5                 # a sector cohort of under 5 listings is not written (the rows carry them)
EXACT_LOCKUP_KEEP_DAYS = 365     # a Nasdaq lock-up date older than a year is not shown
RULE_LOCKUP_KEEP_DAYS = 180      # a rule-estimated lock-up older than this is not shown (exact ones always are)
STALE_DAYS = 10                  # px_last is written only when a series ends this far before its market's latest bar
HORIZONS = (("0", 0), ("1w", 5), ("1m", 21), ("3m", 63), ("6m", 126), ("1y", 252), ("18m", 378), ("2y", 504),
            ("3y", 756))
ROW_H = (("r1w", "1w"), ("r1m", "1m"), ("r3m", "3m"), ("r6m", "6m"), ("r1y", "1y"), ("r18m", "18m"), ("r2y", "2y"),
         ("r3y", "3y"))
MARKETS = hc.MARKETS
YEARS = tuple(str(y) for y in range(2021, dt.date.today().year + 1))
SCOPES = ("inst", "all")
NON_INST_BOARDS = ("sme", "gem", "konex")
NON_INST_KINDS = ("spac", "fpo", "direct")           # coordinator 2026-10-20: second listings (A+H) stay IN
INST_MIN_DEAL = 25e6
INST_MIN_VALUE = 100e6
LATE_WEEKDAYS = 3                # a first bar more than 3 trading days after the listing date is not day 1
REUSED_DAYS = 30                 # … and more than 30 calendar days late it is another security on a recycled ticker
                                 # (Cue Health HLTH: first bar 1,761 days late, "+71%" on someone else's stock) → no prices
OPEN_BAND = (0.25, 25.0)         # first unadjusted open ÷ offer outside this = a unit / symbol mismatch
DAY1_BOUNDS = (-0.95, 20.0)
SPLIT_EPS = 0.003
VAL_DEAL_BAND = (0.9, 200.0)     # value at IPO ÷ deal size outside this is impossible (a 0.5% float, or less than the
                                 # deal itself): today's shares × f after reverse splits on a diluted count gave us:EJH
                                 # $1.8 quadrillion — such a value is dropped (stats.val_rejected), P/S with it
VAL_MAX_USD = 5e12               # no deal size published: a value at IPO above US$5T is dropped
MULTICLASS_X = 1.5               # Nasdaq value vs the implied value (today's shares at the offer): outside 1.5× either
                                 # way the Nasdaq count is one class only (SpaceX $996B vs $1.83T) -> the implied value
MULTICLASS_MAX = 6.0             # … but above 6× the gap is dilution / compounded reverse splits (Vor Bio 33×), not
                                 # share classes: the implied value is meaningless there and Nasdaq's count stands
MULTICLASS_AGE_DAYS = 730        # the fallback fires only for IPOs ≤ 24 months old: that young, dilution is small, so a
                                 # 1.5–6× gap is a missing share class (SpaceX). Older names keep Nasdaq's count and get
                                 # val_note 'shares_up' (Rivian: $67.1B at IPO, not the $113B today's dilution implies)
EXACT_MIN_X = 1.5                # Nasdaq "Shares Outstanding" ≤ 1.5× the shares offered is the offering (91 of 651
                                 # deals print the offered count there) or one share class — not the post-IPO count
BASKET_MONTHS = 24
WINDOW_YEARS = 3
SUPPLY_DAYS = 60
MIN_N_MED = 3
BENCH_OF = {"US": "US", "IN": "IN", "HK": "HK", "JP": "JP", "TW": "TW", "KR": "KR", "CN": "CN"}
BENCH_RULE = dict(BENCH_OF, **{"KR:kosdaq": "KOSDAQ", "KR:konex": "KOSDAQ", "CN:star": "STAR",
                               "CN:chinext": "CHINEXT"})
BASKET_BENCH = {"US": "US", "IN": "IN", "HK": "HK", "JP": "JP", "TW": "TW", "KR": "KOSDAQ", "CN": "CN"}

# lock-up events per market from state/research/ipo/lockup_rules.json: [(holder_class, label)] per market; whether a
# rule applies to a board, its period, anchor, share, confidence and effective dates are read from the file
# (rule_applies). "offline_tiered" = the SZSE offline lock-up tier for the deal's CNY size (10 / 40 / 70 %).
# Events of one listing that fall on the same day merge into one label. MAIN = shown when no unlock is ahead.
RULE_EVENTS = {
    "US": [("underwriter_lockup_180d", "Lock-up 180d (typical)")],
    "IN": [("anchor_50pct_first", "Anchor 50% 30d"), ("anchor_50pct_second", "Anchor 50% 90d"),
           ("non_promoter_pre_ipo_6m", "Pre-IPO 6m"), ("promoter_excess_6m", "Promoter excess 6m"),
           ("promoter_min_contribution_18m", "Promoter 18m"), ("sme_non_promoter_pre_ipo_1y", "Pre-IPO 1y"),
           ("sme_promoter_excess_50pct_1y", "Promoter 50% 1y"), ("sme_promoter_excess_50pct_2y", "Promoter 50% 2y")],
    "HK": [("cornerstone_6m", "Cornerstone 6m"), ("controlling_shareholders_first_6m", "Controlling 6m"),
           ("controlling_shareholders_second_6m_conditional", "Controlling 12m")],
    "JP": [("voluntary_lockup_90d", "Lock-up 90d (typical)"), ("voluntary_lockup_180d", "Lock-up 180d (typical)")],
    "KR": [("inst_commitment_1m", "Institutions 1m"), ("inst_commitment_3m", "Institutions 3m"),
           ("largest_shareholder_6m", "Largest holder 6m"), ("inst_commitment_6m", "Institutions 6m")],
    "TW": [("insiders_custody_50pct_at_6m", "Insiders 50% 6m"), ("insiders_custody_rest_at_12m", "Insiders rest 12m"),
           ("tib_insiders_25pct_per_6m", "Insiders 25% 6m")],
    "CN": [("offline_tiered", "Offline 6m"), ("strategic_investors_12m", "Strategic 12m"),
           ("pre_ipo_other_shareholders_12m", "Pre-IPO 12m"), ("star_core_technical_staff_12m", "Core staff 12m"),
           ("sponsor_affiliate_coinvest_24m", "Sponsor co-invest 24m"),
           ("controlling_shareholder_36m", "Controlling 36m")],
}
OFFLINE_TIERS = ((1e9, "offline_lockup_issue_lt_cny1bn"), (1e10, "offline_lockup_issue_cny1bn_to_10bn"),
                 (float("inf"), "offline_lockup_issue_ge_cny10bn"))
MAIN_EVENT = {"US": "underwriter_lockup_180d", "IN": "non_promoter_pre_ipo_6m", "IN:sme": "sme_non_promoter_pre_ipo_1y",
              "HK": "cornerstone_6m", "JP": "voluntary_lockup_180d", "KR": "largest_shareholder_6m",
              "TW": "insiders_custody_50pct_at_6m", "CN": "strategic_investors_12m"}
CONF_RANK = {"high": 3, "medium": 2, "low": 1}
# until the research lane's file exists: India anchors only (SEBI ICDR: 50% for 30 days, 50% for 90 days)
FALLBACK_RULES = [
    {"market": "India", "board": "Main Board and SME", "holder_class": "anchor_50pct_first", "period_days": 30,
     "from": "allotment", "effective_from": "2022-04-01", "share_pct": 50, "confidence": "high"},
    {"market": "India", "board": "Main Board and SME", "holder_class": "anchor_50pct_second", "period_days": 90,
     "from": "allotment", "effective_from": "2022-04-01", "share_pct": 50, "confidence": "high"},
]


# --------------------------------------------------------------------------- numbers
def sig(v, n=SIG):
    """≤ n significant figures; None for None / NaN / ±inf / non-numbers. Whole numbers ≥ 10^n become ints."""
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    if f == 0:
        return 0
    r = float(f"{f:.{n}g}")
    if abs(r) >= 10 ** n:
        return int(r)
    return r


def med(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def quant(xs, q):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    if len(xs) == 1:
        return xs[0]
    pos = (len(xs) - 1) * q
    lo = math.floor(pos)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def _pos(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) and f > 0 else None


def wealth_rel(r, b):
    if r is None or b is None or (1 + b) <= 0:
        return None
    return (1 + r) / (1 + b) - 1


def _d(s) -> dt.date:
    return dt.date.fromisoformat(s)


def add_months(day: str, months: int) -> str:
    d = _d(day)
    m = d.month - 1 + int(months)
    y, m = d.year + m // 12, m % 12 + 1
    last = [31, 29 if (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30,
            31][m - 1]
    return dt.date(y, m, min(d.day, last)).isoformat()


def minus_weekdays(day: str, n: int) -> str:
    d = _d(day)
    while n > 0:
        d -= dt.timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d.isoformat()


# --------------------------------------------------------------------------- series
class Series:
    """One symbol's stored bars: dates, unadjusted closes, adjusted closes, first unadjusted open."""

    def __init__(self, dates, raw, adj, o1=None):
        self.dates, self.raw, self.adj, self.o1 = list(dates), list(raw), list(adj), o1

    @classmethod
    def from_rec(cls, rec):
        d, c, a, o1 = px.decode_series(rec)
        return cls(d, c, a, o1) if d else None

    def __len__(self):
        return len(self.dates)

    def idx_on_or_before(self, day) -> int | None:
        i = bisect.bisect_right(self.dates, day) - 1
        return i if i >= 0 else None

    def idx_before(self, day) -> int | None:
        i = bisect.bisect_left(self.dates, day) - 1
        return i if i >= 0 else None

    def close_on_or_before(self, day, adj=True):
        i = self.idx_on_or_before(day)
        if i is None:
            return None
        return (self.adj if adj else self.raw)[i]


def first_index(ser: Series, list_date) -> tuple[int | None, bool]:
    """(index of the listing session, late?) — the first bar ON or AFTER list_date. TradingView often starts a
    series earlier (a placeholder bar at the offer price — NSE:RUNWALENTR 2026-10-01 at 305 for a 2026-10-05
    listing — Taiwan's emerging board, KONEX before a KOSDAQ move, an uplisting): every earlier bar is ignored.
    Late when that bar is more than LATE_WEEKDAYS trading days after the listing date (no day 1, no horizons)."""
    if ser is None or not len(ser) or not list_date:
        return None, False
    i = bisect.bisect_left(ser.dates, list_date)
    if i >= len(ser):
        return None, False
    gap = hc.weekdays_apart(list_date, ser.dates[i]) or 0
    return i, gap > LATE_WEEKDAYS


def split_factor(raw0, adj0):
    raw0, adj0 = _pos(raw0), _pos(adj0)
    if not raw0 or not adj0:
        return None
    f = adj0 / raw0
    return 1.0 if abs(f - 1.0) < SPLIT_EPS else f


def bench_key(row) -> str | None:
    cc, board = row.get("cc"), (row.get("board") or "").lower()
    if cc == "KR" and board in ("kosdaq", "konex"):
        return "KOSDAQ"
    if cc == "CN" and board == "star":
        return "STAR"
    if cc == "CN" and board == "chinext":
        return "CHINEXT"
    return BENCH_OF.get(cc)


def bench_ret(bser: Series, start_day, end_day):
    """Index return from its last close BEFORE start_day (the offer is struck before the first session) to its
    close on or before end_day."""
    if bser is None or not start_day or not end_day:
        return None
    i0 = bser.idx_before(start_day)
    i1 = bser.idx_on_or_before(end_day)
    if i0 is None or i1 is None or i1 < i0:
        return None
    a, b = _pos(bser.raw[i0]), _pos(bser.raw[i1])
    return b / a - 1 if a and b else None


SCANNER_BAND = (0.45, 2.2)      # = ipo_px_fetch.SUSPECT_BAND


def latest_close(row, ser: Series):
    """(latest adjusted close, its date): the scanner's nightly close (ipo_history last / last_asof) when it is
    newer than the stored bars and not a split-sized jump from them, else the last stored bar."""
    last_adj, day = _pos(ser.adj[-1]), ser.dates[-1]
    sl, sd = _pos(row.get("last")), row.get("last_asof")
    if sl and sd and sd > day and last_adj and SCANNER_BAND[0] <= sl / last_adj <= SCANNER_BAND[1]:
        return sl, sd
    return last_adj, day


def price_metrics(row, ser: Series | None, bser: Series | None) -> dict:
    """Every offer-based return for one listing (see the module doc); keys absent when unknown. `_r` / `_b` carry
    the horizon returns and the index's over the same dates for the cohort paths."""
    out: dict = {"_r": {}, "_b": {}}
    offer = _pos(row.get("issue_price"))
    i0, late = first_index(ser, row.get("list_date"))
    if ser is None or i0 is None:
        return out
    if late and (hc._days_apart(row.get("list_date"), ser.dates[i0]) or 0) > REUSED_DAYS:
        out["_why"] = f"first TradingView bar {ser.dates[i0]} is over {REUSED_DAYS} days after a {row.get('list_date')} listing"
        out["_reused"] = True                       # recycled ticker: none of these bars belong to this IPO
        return out
    f = split_factor(ser.raw[i0], ser.adj[i0])
    out["split_f"] = f
    last_adj, last_day = latest_close(row, ser)
    out["px_last"] = last_day
    first_adj = _pos(ser.adj[i0])
    if last_adj and first_adj:
        out["a_since"] = last_adj / first_adj - 1
    closes = [c for c in ser.adj[i0:] if _pos(c)]
    if closes:
        hi = max(closes)
        j = i0 + ser.adj[i0:].index(hi)
        if last_adj and last_adj > hi:
            hi, out["peak_date"] = last_adj, last_day
        else:
            out["peak_date"] = ser.dates[j]
        out["dd_peak"] = last_adj / hi - 1 if last_adj else None
        out["_peak"] = hi
    if not offer or not f:
        return out
    o_adj = offer * f
    raw_open = _pos(ser.o1) if i0 == 0 else None
    raw_first = _pos(ser.raw[i0])
    band_ref = raw_open or raw_first
    if band_ref and not (OPEN_BAND[0] <= band_ref / offer <= OPEN_BAND[1]):
        out["_why"] = f"first price {band_ref:g} is {band_ref / offer:.2f}x the offer"
        return out
    if "_peak" in out:
        out["peak_ret"] = out["_peak"] / o_adj - 1
    if last_adj:
        out["since"] = last_adj / o_adj - 1
        out["b_since"] = bench_ret(bser, ser.dates[i0], last_day)      # from the close before the first session
        out["x_since"] = wealth_rel(out.get("since"), out.get("b_since"))
    n_above = sum(1 for c in ser.adj[i0:] if _pos(c) and c > o_adj)
    n_all = sum(1 for c in ser.adj[i0:] if _pos(c))
    if n_all:
        out["days_above"] = n_above / n_all
    if late:
        out["_why"] = f"first TradingView bar {ser.dates[i0]} is late for a {row.get('list_date')} listing"
        return out
    d1 = raw_first / offer - 1 if raw_first else None
    if d1 is not None and not (DAY1_BOUNDS[0] <= d1 <= DAY1_BOUNDS[1]):
        out["_why"] = f"day-1 move {d1:+.2f} out of bounds"
        return out
    out["d1"] = d1
    for k, n in HORIZONS:
        j = i0 + n
        if j < len(ser) and _pos(ser.adj[j]):
            r = ser.adj[j] / o_adj - 1
            out["_r"][k] = r
            out["_b"][k] = bench_ret(bser, ser.dates[i0], ser.dates[j])
    for col, k in ROW_H:
        if k in out["_r"]:
            out[col] = out["_r"][k]
    if "1y" in out["_r"]:
        out["x1y"] = wealth_rel(out["_r"]["1y"], out["_b"].get("1y"))
    return out


# --------------------------------------------------------------------------- valuation
def fy_end(rec, label) -> str | None:
    """End date of fiscal year `label` from the record's latest FY end (fye) and its label (fy)."""
    fye, fy = rec.get("fye"), rec.get("fy")
    if not fye or fy is None:
        return None
    try:
        d = _d(fye)
        y = d.year - (int(fy) - int(label))
        return dt.date(y, d.month, min(d.day, 28 if d.month == 2 else d.day)).isoformat()
    except (ValueError, TypeError):
        return None


def fy_before(rec, list_date) -> tuple[float | None, int | None]:
    """(revenue, label) of the last fiscal year that ended before the listing date (positive revenue only)."""
    if not rec or not list_date:
        return None, None
    yl = rec.get("yl") or []
    rev = ((rec.get("y") or {}).get("rev")) or []
    for i, lab in enumerate(yl):
        if i >= len(rev):
            break
        end = fy_end(rec, lab)
        if end and end < list_date:
            v = _pos(rev[i])
            return (v, int(lab)) if v else (None, None)
    return None, None


def ttm_rev(rec):
    t = ((rec.get("t") or {}).get("rev")) or []
    if t and _pos(t[0]):
        return _pos(t[0])
    y = ((rec.get("y") or {}).get("rev")) or []
    return _pos(y[0]) if y else None


def valuation(row, f, ov, fx_list, fx_now, fin_rec, fx_cur_list=None, today=None) -> dict:
    """Value at IPO / now, P/S at IPO / now, revenue multiple. fx_list = units of the listing currency per USD at
    the listing month; fx_now = today's; fx_cur_list = units of the REPORTING currency per USD at the listing month
    (fin_rec['usd'] is today's)."""
    out = {}
    offer = _pos(row.get("issue_price"))
    mcap = _pos(row.get("mcap_usd"))
    ov = dict(ov) if ov else None
    last = _pos(row.get("last"))
    out["val_now_usd"] = mcap
    if ov and _pos(ov.get("shares_out")) and _pos(ov.get("shares_offered")) and \
            ov["shares_out"] <= EXACT_MIN_X * ov["shares_offered"]:
        out["_exact_rejected"] = True
        ov = None
    v_nasdaq = offer * ov["shares_out"] if (offer and ov and _pos(ov.get("shares_out")) and row.get("cc") == "US") \
        else None
    v_implied = offer * f * (mcap * fx_now / last) / fx_list if (offer and f and mcap and last and fx_list and fx_now) \
        else None                                         # today's share count at the offer (= val_now ÷ (1 + since))
    deal = _pos(row.get("deal_size_usd"))

    def in_band(v):
        return bool(v) and v <= VAL_MAX_USD and (not deal or VAL_DEAL_BAND[0] * deal <= v <= VAL_DEAL_BAND[1] * deal)

    ratio = v_implied / v_nasdaq if (v_nasdaq and v_implied) else None
    try:
        age = (dt.date.fromisoformat(today) - dt.date.fromisoformat(row.get("list_date"))).days if today else 0
    except (TypeError, ValueError):
        age = 0
    gap = ratio is not None and not (1 / MULTICLASS_X <= ratio <= MULTICLASS_X) and ratio <= MULTICLASS_MAX
    if row.get("kind") == "second_listing" and in_band(v_implied):
        # already listed elsewhere: Nasdaq's count is in ADS / one line's units (SK hynix 7.29bn vs 4.86bn implied),
        # so value at IPO = today's share count at the offer, and Δ value follows the price (audit D1)
        out["val_ipo_usd"], out["val_src"], out["val_note"] = v_implied, "approx", "second_listing"
    elif gap and age <= MULTICLASS_AGE_DAYS and in_band(v_implied):
        out["val_ipo_usd"], out["val_src"] = v_implied, "approx"     # Nasdaq counted one share class (or the offering)
        out["_multiclass"] = round(v_implied / v_nasdaq, 2)
        out["val_note"] = "multiclass"
    elif v_nasdaq:
        out["val_ipo_usd"], out["val_src"] = v_nasdaq, "exact"
        if gap and ratio > MULTICLASS_X:
            out["val_note"] = "shares_up"                           # older name: dilution or a second class, unknown which
    elif v_implied:
        out["val_ipo_usd"], out["val_src"] = v_implied, "approx"
    v = out.get("val_ipo_usd")
    if v and not in_band(v):
        out["_val_rejected"] = f"{out['val_src']} {v:.3g} vs deal {deal:.3g}" if deal else f"{out['val_src']} {v:.3g}"
        out.pop("val_ipo_usd", None)
        out.pop("val_src", None)
    if out.get("val_ipo_usd") and mcap:
        out["val_chg"] = mcap - out["val_ipo_usd"]
    if out.get("val_src") == "exact" and out.get("val_note") != "shares_up" and ov and f and mcap and last:
        out["_share_x"] = (mcap / last) * f / ov["shares_out"]          # today's shares ÷ shares at IPO (same basis)
    if fin_rec:
        rev_fy, lab = fy_before(fin_rec, row.get("list_date"))
        usd_now = _pos(fin_rec.get("usd"))
        rate_list = fx_cur_list or usd_now
        if rev_fy and rate_list:
            out["rev_fy"] = rev_fy / rate_list
            out["fy_ipo"] = lab
            if out.get("val_ipo_usd"):
                out["ps_ipo"] = out["val_ipo_usd"] / out["rev_fy"]
        ttm = ttm_rev(fin_rec)
        if ttm and usd_now and mcap:
            out["ps_now"] = mcap / (ttm / usd_now)
        if ttm and rev_fy:
            out["rev_x"] = ttm / rev_fy
    return out


def is_inst(row, kind, val_ipo_usd) -> bool:
    if kind in NON_INST_KINDS:
        return False
    board = (row.get("board") or "").lower()
    if board in NON_INST_BOARDS or row.get("exchange") == "BJSE":
        return False
    deal = _pos(row.get("deal_size_usd"))
    if deal:
        return deal >= INST_MIN_DEAL
    return bool(val_ipo_usd and val_ipo_usd >= INST_MIN_VALUE)


# --------------------------------------------------------------------------- lock-ups
def load_rules(path=None) -> tuple[list, str]:
    p = Path(path or RULES_PATH)
    d = ic._read_json(p) if p.exists() else None
    if isinstance(d, list) and d:
        return [r for r in d if isinstance(r, dict)], "lockup_rules.json"
    if isinstance(d, dict) and isinstance(d.get("rules"), list):
        return [r for r in d["rules"] if isinstance(r, dict)], "lockup_rules.json"
    return list(FALLBACK_RULES), "fallback (India anchors only)"


def _rule_index(rules) -> dict:
    idx = {}
    for r in rules:
        idx.setdefault((r.get("market"), r.get("holder_class")), []).append(r)
    return idx


def _anchor(row, frm) -> str | None:
    day = row.get("list_date")
    if not day:
        return None
    frm = (frm or "listing").lower()
    if frm == "allotment":
        return minus_weekdays(day, 2)            # India T+3: allotment two sessions before the listing
    if frm in ("prospectus_date", "offering_date"):
        return (_d(day) - dt.timedelta(days=1)).isoformat()
    if frm in ("listing", "listing_or_allotment_later"):
        return day
    return None


def rule_applies(rule, row) -> bool:
    """Does a lockup_rules.json row cover this listing's board? Reads the rule's free-text `board`."""
    cc, ex = row.get("cc"), (row.get("exchange") or "").upper()
    bd = (row.get("board") or "").lower()
    b = str(rule.get("board") or "").lower()
    if cc == "CN" and ex == "BJSE":
        return False
    if not b or b == "none":
        return True
    if cc == "IN":
        if "main board and sme" in b:
            return True
        return bd == "sme" if b.strip() == "sme" else (bd != "sme" if "main board" in b else False)
    if cc == "HK":
        return bd == "main" and "18c" not in b and "main board" in b
    if cc == "JP":
        return True
    if cc == "KR":
        if "kospi and kosdaq" in b:
            return bd in ("kospi", "kosdaq")
        return bd == b.strip()
    if cc == "TW":
        if "innovation" in b:
            return ex == "TWSE" and bd == "growth"
        if "special" in b:
            return False
        if "tpex" in b:
            return ex == "TPEX"
        return ex == "TWSE" and bd == "main" if "twse main" in b else False
    if cc == "CN":
        if b.startswith("all boards") or b.startswith("sse main, star"):
            return True
        if b.startswith("szse"):
            return ex == "SZSE" and bd in ("main", "chinext")
        if b.startswith("star and chinext"):
            return bd in ("star", "chinext")
        if b.strip() == "star":
            return bd == "star"
        return False
    return True


def rule_events(row, ridx) -> list[dict]:
    """[{date, event, holder_class, src: "rule", conf, pct}] for one listing from the market's standard rules;
    events on the same day merge (labels joined, the best confidence kept)."""
    cc = row.get("cc")
    market = ic.CC_MARKET.get(cc)
    day = row.get("list_date") or ""
    raw = []
    for hclass, label in RULE_EVENTS.get(cc) or []:
        if hclass == "offline_tiered":
            size = _pos(row.get("deal_size_lc")) or 0.0
            hclass = next(h for cap, h in OFFLINE_TIERS if size < cap)
        for r in ridx.get((market, hclass), []):
            if not rule_applies(r, row):
                continue
            ef, et = r.get("effective_from"), r.get("effective_to")
            if (ef and day < ef) or (et and day > et):
                continue
            a = _anchor(row, r.get("from"))
            if not a:
                continue
            if r.get("period_days"):
                when = (_d(a) + dt.timedelta(days=int(r["period_days"]))).isoformat()
            elif r.get("period_months"):
                when = add_months(a, int(r["period_months"]))
            else:
                continue
            pct = r.get("share_pct")
            lab = f"{label} ({pct:g}%)" if (hclass.startswith("offline_lockup") and pct) else label
            raw.append({"date": when, "event": lab, "holder_class": hclass, "src": "rule",
                        "conf": r.get("confidence"), "pct": pct})
            break
    merged: dict[str, dict] = {}
    for e in sorted(raw, key=lambda e: e["date"]):
        m = merged.get(e["date"])
        if m is None:
            merged[e["date"]] = dict(e)
            continue
        m["event"] = f"{m['event']} + {e['event']}"
        if CONF_RANK.get(e.get("conf"), 0) > CONF_RANK.get(m.get("conf"), 0):
            m["conf"] = e.get("conf")
        m.setdefault("also", []).append(e["holder_class"])
    return [merged[k] for k in sorted(merged)]


def lockup_fields(row, ov, ridx, today) -> tuple[dict, list[dict]]:
    """Row fields (lockup, lockup_src, lockup_ev, quiet, sec_pct) and every dated event of the listing."""
    out, events = {}, []
    if ov and row.get("cc") == "US":
        if ov.get("lockup_end"):
            ev = f"Lock-up {ov['lockup_days']}d" if ov.get("lockup_days") else "Lock-up"
            events.append({"date": ov["lockup_end"], "event": ev, "src": "exact", "holder_class": "nasdaq_lockup"})
        if ov.get("quiet_end"):
            events.append({"date": ov["quiet_end"], "event": "Quiet period ends", "src": "exact",
                           "holder_class": "nasdaq_quiet"})
            out["quiet"] = ov["quiet_end"]
        so, hs = _pos(ov.get("shares_offered")), _pos(ov.get("holder_shares"))
        if so:
            out["sec_pct"] = min(1.0, (hs or 0.0) / so)
    if not any(e["src"] == "exact" and e["holder_class"] == "nasdaq_lockup" for e in events):
        events.extend(rule_events(row, ridx))
    locks = [e for e in events if e["holder_class"] != "nasdaq_quiet"]
    if locks:
        ahead = [e for e in locks if e["date"] >= today]
        if ahead:
            pick = ahead[0]
        else:
            main = MAIN_EVENT.get(f"{row.get('cc')}:sme") if (row.get("board") or "") == "sme" else None
            main = main or MAIN_EVENT.get(row.get("cc"))
            pick = next((e for e in locks if e["holder_class"] in (main, "nasdaq_lockup")
                         or main in (e.get("also") or [])), locks[-1])
        out.update(lockup=pick["date"], lockup_src=pick["src"], lockup_ev=pick["event"],
                   lockup_conf=pick.get("conf") if pick["src"] == "rule" else None)
    return out, events


# --------------------------------------------------------------------------- aggregates
def _year(r) -> str:
    return str(r.get("list_date") or "")[:4]


def cohort_members(rows, mkt, year, scope, today, sector=None):
    l12 = (_d(today) - dt.timedelta(days=365)).isoformat()
    for r in rows:
        if mkt != "ALL" and r["cc"] != mkt:
            continue
        if scope == "inst" and not r["inst"]:
            continue
        if year == "L12M":
            if not (r["list_date"] > l12):
                continue
        elif year != "ALL" and _year(r) != year:
            continue
        if sector is not None and (r.get("sector") or "Other") != sector:
            continue
        yield r


def _share(xs, pred):
    xs = [x for x in xs if x is not None]
    return (sum(1 for x in xs if pred(x)) / len(xs)) if xs else None


def cohort_stats(members, with_path=True) -> dict | None:
    if not members:
        return None
    n = len(members)
    paired = [m for m in members if m.get("val_ipo_usd") and m.get("val_now_usd")]
    sinces = [m.get("since") for m in members]
    out = {
        "n": n,
        "raised_usd": sum(m.get("deal_size_usd") or 0 for m in members),
        "val_ipo_usd": sum(m["val_ipo_usd"] for m in paired),
        "val_now_usd": sum(m["val_now_usd"] for m in paired),
        "n_val": len(paired),
        "med_val_ipo": med([m.get("val_ipo_usd") for m in members]),
        "med_d1": med([m.get("d1") for m in members]),
        "n_d1": sum(1 for m in members if m.get("d1") is not None),
        "med_since": med(sinces),
        "n_since": sum(1 for s in sinces if s is not None),
        "med_x": med([m.get("x_since") for m in members]),
        "pct_above": _share(sinces, lambda s: s > 0),
        "pct_broken": _share(sinces, lambda s: s < 0),
        "pct_double": _share(sinces, lambda s: s >= 1.0),
        "med_dd_peak": med([m.get("dd_peak") for m in members]),
        "left_usd": sum(m.get("left_usd") or 0 for m in members),
        "med_ps_ipo": med([m.get("ps_ipo") for m in members]),
        "n_ps": sum(1 for m in members if m.get("ps_ipo") is not None),
    }
    if with_path:
        path = {}
        for k, _n in HORIZONS:
            rs = [m["_r"].get(k) for m in members if k in m["_r"]]
            bs = [m["_b"].get(k) for m in members if k in m["_r"]]
            if rs:
                path[k] = [quant(rs, 0.25), quant(rs, 0.5), quant(rs, 0.75), med(bs), len(rs)]
        out["path"] = path
        g = [m for m in members if m.get("rev_x") is not None]
        sx = [m.get("_share_x") for m in g if m.get("_share_x")]
        mult = [m["ps_now"] / m["ps_ipo"] for m in g if m.get("ps_now") and m.get("ps_ipo")]
        out["grow"] = {"med_rev_x": med([m["rev_x"] for m in g]), "med_ps_ipo": med([m.get("ps_ipo") for m in g]),
                       "med_ps_now": med([m.get("ps_now") for m in g]), "med_mult_x": med(mult),
                       "med_share_x": med(sx), "n": len(g), "n_shares": len(sx)}
    return out


def cohorts(rows, today) -> tuple[dict, dict]:
    """({"MKT|YEAR|scope": stats with path + grow}, {"MKT|YEAR|scope|SECTOR": [SECTOR_COLS values]})."""
    out, sec_out = {}, {}
    sectors = sorted({r.get("sector") or "Other" for r in rows})
    for mkt in ("ALL",) + MARKETS:
        for year in ("ALL", "L12M") + YEARS:
            for scope in SCOPES:
                mem = list(cohort_members(rows, mkt, year, scope, today))
                st = cohort_stats(mem, with_path=True)
                if st:
                    out[f"{mkt}|{year}|{scope}"] = st
                if year == "L12M":
                    continue
                for sec in sectors:
                    sm = [m for m in mem if (m.get("sector") or "Other") == sec]
                    st = cohort_stats(sm, with_path=False) if len(sm) >= SECTOR_MIN_N else None
                    if st:
                        sec_out[f"{mkt}|{year}|{scope}|{sec}"] = [_clean(st.get(c)) for c in SECTOR_COLS]
    return out, sec_out


def week_ends(start, end) -> list[str]:
    d = _d(start)
    d += dt.timedelta(days=(4 - d.weekday()) % 7)        # first Friday on/after start
    out = []
    e = _d(end)
    while d <= e:
        out.append(d.isoformat())
        d += dt.timedelta(days=7)
    if not out or out[-1] < end:
        out.append(end)
    return out


def basket_series(members, sers, bser, start, end, months=BASKET_MONTHS) -> dict | None:
    """Weekly equal-weight basket of the trailing `months` months' listings (enter at the first close, leave
    `months` after listing) vs the index, both rebased to 100 at the first week with a member."""
    weeks = week_ends(start, end)
    if bser is None or not weeks:
        return None
    mem = []
    for m in members:
        s = sers.get(m["id"])
        i0 = m.get("_i0")
        if s is None or i0 is None:
            continue
        mem.append((m["list_date"], s.dates[i0], add_months(m["list_date"], months), s, i0))
    if not mem:
        return None
    dates, ipo, idx = [], [], []
    level, base_i = 100.0, None
    prev_w = None
    for w in weeks:
        if prev_w is not None:
            rets = []
            for ld, d0, d_out, s, i0 in mem:
                if d0 > w or d_out <= prev_w:
                    continue
                j1 = s.idx_on_or_before(min(w, d_out))
                if j1 is None or j1 < i0:
                    continue
                c1 = _pos(s.adj[j1])
                if d0 > prev_w:
                    c0 = _pos(s.adj[i0])                  # entered this week at its first close
                else:
                    j0 = s.idx_on_or_before(prev_w)
                    c0 = _pos(s.adj[j0]) if j0 is not None and j0 >= i0 else None
                if c0 and c1:
                    rets.append(c1 / c0 - 1)
            if rets:
                level *= 1 + sum(rets) / len(rets)
        has_member = any(d0 <= w < d_out for _ld, d0, d_out, _s, _i in mem)
        if base_i is None and has_member:
            base_i = bser.close_on_or_before(w, adj=False)
            level = 100.0
        if base_i is not None:
            bi = bser.close_on_or_before(w, adj=False)
            dates.append(w)
            ipo.append(sig(level))
            idx.append(sig(100.0 * bi / base_i) if bi and base_i else None)
        prev_w = w
    if not dates:
        return None
    return {"dates": dates, "ipo": ipo, "index": idx, "bench": None}


def _pct_rank(hist, v):
    hist = [h for h in hist if h is not None]
    if v is None or len(hist) < 6:
        return None
    return sum(1 for h in hist if h <= v) / len(hist)


def window_state(score, n90, pace_pct=None) -> str | None:
    """Hot / Open / Selective / Shut from the mean percentile score; issuance pace gates the extremes: a market
    whose deals still price at a 25th-percentile pace or better is not Shut (Selective), and Hot needs at least
    a median pace."""
    if score is None:
        return None
    if n90 == 0:
        return "Shut"
    if score >= 0.70:
        st = "Hot"
    elif score >= 0.45:
        st = "Open"
    elif score >= 0.20:
        st = "Selective"
    else:
        st = "Shut"
    if pace_pct is not None:
        if st == "Shut" and pace_pct >= 0.25:
            st = "Selective"
        elif st == "Hot" and pace_pct < 0.5:
            st = "Open"
    return st


def _ord(p) -> str:
    n = int(round(p * 100))
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf} pct"


def window_metrics(members, sers, t: str) -> dict:
    """pace (listings in the 90 days to t), median day-1 of those, share of the 182 days' listings above the offer
    at t (adjusted close on or before t vs offer × f)."""
    lo90 = (_d(t) - dt.timedelta(days=90)).isoformat()
    lo182 = (_d(t) - dt.timedelta(days=182)).isoformat()
    w90 = [m for m in members if lo90 < m["list_date"] <= t]
    d1s = [m.get("d1") for m in w90 if m.get("d1") is not None]
    above = []
    for m in members:
        if not (lo182 < m["list_date"] <= t):
            continue
        s, oa = sers.get(m["id"]), m.get("_o_adj")
        if s is None or not oa:
            continue
        c = s.close_on_or_before(t)
        if c:
            above.append(c > oa)
    return {"pace": len(w90), "d1": med(d1s) if len(d1s) >= MIN_N_MED else None,
            "above": (sum(above) / len(above)) if len(above) >= MIN_N_MED else None}


def basket_rel(b, t, weeks=26):
    if not b:
        return None
    ds = b["dates"]
    i1 = bisect.bisect_right(ds, t) - 1
    i0 = i1 - weeks
    if i1 < 0 or i0 < 0:
        return None
    a0, a1, x0, x1 = b["ipo"][i0], b["ipo"][i1], b["index"][i0], b["index"][i1]
    if not (a0 and a1 and x0 and x1):
        return None
    return (a1 / a0) / (x1 / x0) - 1


def windows(rows, sers, baskets, today) -> dict:
    out = {}
    start = (_d(today) - dt.timedelta(days=365 * WINDOW_YEARS)).isoformat()
    grid = []
    d = _d(start)
    while d.isoformat() < today:
        nxt = (d.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
        grid.append((nxt - dt.timedelta(days=1)).isoformat())
        d = nxt
    grid = [g for g in grid if g < today]
    for mkt in MARKETS:
        mem = [r for r in rows if r["cc"] == mkt and r["inst"]]
        b = baskets.get(mkt)
        hist = {"pace": [], "d1": [], "above": [], "brel": []}
        for g in grid:
            m = window_metrics(mem, sers, g)
            for k in ("pace", "d1", "above"):
                hist[k].append(m[k])
            hist["brel"].append(basket_rel(b, g))
        now = window_metrics(mem, sers, today)
        now["brel"] = basket_rel(b, today)
        pct = {k: _pct_rank(hist[k], now[k]) for k in ("pace", "d1", "above", "brel")}
        avail = [v for v in pct.values() if v is not None]
        score = sum(avail) / len(avail) if len(avail) >= 2 else None
        mean_pace = (sum(hist["pace"]) / len(hist["pace"])) if hist["pace"] else None
        pace_x = (now["pace"] / mean_pace) if mean_pace else None
        reasons = []
        bits = []
        if pct["pace"] is not None and pace_x is not None:
            bits.append((pct["pace"], f"pace {pace_x:.1f}× its 3-year average ({now['pace']} deals in 90 days, "
                                      f"{_ord(pct['pace'])})"))
        if pct["d1"] is not None:
            bits.append((pct["d1"], f"median day-1 {now['d1'] * 100:+.0f}% in 90 days ({_ord(pct['d1'])})"))
        if pct["above"] is not None:
            bits.append((pct["above"], f"{now['above'] * 100:.0f}% of 6-month IPOs above offer ({_ord(pct['above'])})"))
        if pct["brel"] is not None:
            bits.append((pct["brel"], f"IPO basket {now['brel'] * 100:+.0f}% vs the index in 6 months "
                                      f"({_ord(pct['brel'])})"))
        bits.sort(key=lambda x: -abs(x[0] - 0.5))
        reasons = [t for _p, t in bits]
        state = window_state(score, now["pace"], pct["pace"])
        if state != window_state(score, now["pace"]):
            reasons.append(f"{now['pace']} deals still priced in 90 days — {state}, not "
                           f"{window_state(score, now['pace'])}" if state == "Selective" else
                           f"issuance pace below its median — {state}, not Hot")
        out[mkt] = {"state": state, "score": sig(score), "pace_x": sig(pace_x),
                    "n_90d": now["pace"], "med_d1_90d": sig(now["d1"]), "pct_above_6m": sig(now["above"]),
                    "basket_rel_6m": sig(now["brel"]), "pct": {k: sig(v) for k, v in pct.items()},
                    "reasons": reasons, "months": len(grid)}
    return out


# --------------------------------------------------------------------------- loading
def load_hist(path=None) -> list[dict]:
    return hc.rows_from_columnar(ic._read_json(path or HIST_PATH) or {})


def load_series(rows, idx=None) -> tuple[dict, dict]:
    """({row id: Series}, {row id: px state}) from the bar store."""
    idx = idx if idx is not None else px.load_index()
    syms = idx.get("symbols") or {}
    sers, state = {}, {}
    cache = {}
    for r in rows:
        s = r.get("tv_symbol")
        if not s:
            state[r["id"]] = "no_tv"
            continue
        if r.get("trading") is False:
            state[r["id"]] = "delisted"
            continue
        e = syms.get(s) or {}
        st = e.get("st")
        if st == "ok":
            if s not in cache:
                cache[s] = Series.from_rec(px.read_series(s))
            if cache[s] is not None:
                sers[r["id"]] = cache[s]
                state[r["id"]] = "ok"
            else:
                state[r["id"]] = "pending"
        elif st in ("no_tv", "empty"):
            state[r["id"]] = "no_tv"
        else:
            state[r["id"]] = "pending"
    return sers, state


def load_bench(idx=None) -> tuple[dict, dict]:
    idx = idx if idx is not None else px.load_index()
    out, meta = {}, {}
    for key, b in (idx.get("bench") or {}).items():
        if b.get("st") != "ok":
            continue
        s = Series.from_rec(px.read_bench(key))
        if s is not None:
            out[key] = s
            meta[key] = {"symbol": b.get("symbol"), "label": b.get("label"), "last": sig(b.get("last_close")),
                         "asof": b.get("last"), "first": b.get("first")}
    return out, meta


def load_fin(rows, sym_by_tv=None, fin_dir=None) -> dict:
    """{row id: fin record} for rows whose TradingView symbol maps into the cockpit universe."""
    fin_dir = Path(fin_dir or FIN_DIR)
    if sym_by_tv is None:
        try:
            import fetch_fundamentals as ff
            sym_by_tv = ff.joins()[0]
        except (Exception, SystemExit) as e:                            # noqa: BLE001
            print(f"  WARN symbol joins unavailable ({type(e).__name__}: {e}) — no P/S", flush=True)
            return {}
    try:
        from fetch_financials import shard_of
    except Exception:                                     # noqa: BLE001
        def shard_of(sym):
            h = 0x811C9DC5
            for b in sym.encode("utf-8"):
                h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
            return f"{h & 0xff:02x}"
    shards, out = {}, {}
    extra = ((ic._read_json(px.fin_path()) or {}).get("symbols")) or {}
    for r in rows:
        cs = sym_by_tv.get(r.get("tv_symbol")) if r.get("tv_symbol") else None
        if not cs:
            rec = extra.get(r.get("tv_symbol")) if r.get("tv_symbol") else None
            if isinstance(rec, dict):
                out[r["id"]] = dict(rec, _src="fin_extra")
            continue
        sh = shard_of(cs)
        if sh not in shards:
            shards[sh] = ic._read_json(fin_dir / f"{sh}.json") or {}
        rec = shards[sh].get(cs)
        if isinstance(rec, dict):
            out[r["id"]] = rec
    return out


def load_overviews(path=None) -> dict:
    d = ic._read_json(path or OVERVIEW_PATH)
    return (d or {}).get("by_id") or {} if isinstance(d, dict) else {}


# --------------------------------------------------------------------------- build
METHOD = ("Aftermarket and valuation analytics for every listing in ipo_history.json (joined on id). Prices are "
          "TradingView daily closes since listing pulled twice — split-adjusted and unadjusted — so the split factor "
          "(adjusted ÷ unadjusted first close) puts the offer on today's share basis and every return against the "
          "offer survives splits, consolidations, bonus issues and 送转. Day 1 = first close ÷ offer − 1; horizons "
          "count 5/21/63/126/252/378/504/756 sessions from the first; vs index = (1 + return) ÷ (1 + local index "
          "return over the same dates) − 1 (S&P 500, Nifty 500, Hang Seng, TOPIX, TAIEX, KOSPI / KOSDAQ, CSI 300 / "
          "STAR 50 / ChiNext). Value at IPO: US offer × Nasdaq's shares outstanding (exact); elsewhere offer × split "
          "factor × today's share count (approx.), USD at the listing month's FX — a value outside 0.9×–200× the "
          "deal is dropped as impossible; value now = TradingView market cap. P/S at IPO = value at IPO ÷ revenue "
          "of the last fiscal year ended before listing; P/S now = market cap ÷ TTM revenue (TradingView "
          "statements). Lock-ups: Nasdaq's dates for US deals, the market's standard "
          "rule elsewhere (rule est.). Institutional = not a SPAC, FPO or direct listing, not an SME/GEM/KONEX/"
          "Beijing board, deal US$25M+ (or value at IPO US$100M+ where no deal size is published). Window states "
          "rank the last 90 days' pace and day-1, the 6-month above-offer share and the IPO basket vs the index "
          "against the market's own last three years — descriptive, not a forecast. Medians, fractions (0.12 = "
          "+12%), ≤ 4 significant figures. No fair values, targets, ratings or consensus.")


def build(hist_rows, sers, px_state, bench, bench_meta, ov_by_id, fin_by_id, fx, fx_now_of, rules, rules_src,
          kind_ctx=None, today=None, now=None) -> tuple[dict, dict]:
    now = now or dt.datetime.now(SGT)
    today = today or now.date().isoformat()
    ridx = _rule_index(rules)
    full, events, info = [], [], {"px": {}, "why": {}}
    for r in hist_rows:
        rid = r["id"]
        kind = r.get("kind") or ipo_kind.kind_of(r, kind_ctx)[0]
        ser = sers.get(rid)
        bk = bench_key(r)
        pm = price_metrics(r, ser, bench.get(bk))
        if pm.get("_why"):
            k = pm["_why"].split(" ")[0] + " " + " ".join(pm["_why"].split(" ")[1:3])
            info["why"][k] = info["why"].get(k, 0) + 1
        f = pm.get("split_f")
        ccy = r.get("currency") or ic.CC_CCY.get(r.get("cc"))
        fx_list = fx.per_usd(ccy, r.get("list_date"))[0] if ccy else None
        fx_now = fx_now_of(ccy)
        fin = fin_by_id.get(rid)
        if fin and not fin.get("usd") and fin.get("cur"):
            fin = dict(fin, usd=fx_now_of(fin["cur"]))
        fx_cur_list = fx.per_usd(fin.get("cur"), r.get("list_date"))[0] if fin and fin.get("cur") else None
        val = valuation(r, f, ov_by_id.get(rid), fx_list, fx_now, fin, fx_cur_list, today)
        if pm.get("_reused"):
            val = {}                                  # recycled ticker: today's cap and revenue are another company's
        lk, evs = lockup_fields(r, ov_by_id.get(rid), ridx, today)
        st = "reused" if pm.get("_reused") else px_state.get(rid, "no_tv")
        row = {"id": rid, "kind": kind, "cc": r.get("cc"), "sector": r.get("sector"), "list_date": r.get("list_date"),
               "deal_size_usd": _pos(r.get("deal_size_usd")), "px_status": st, "bk": bk}
        row.update({k: v for k, v in pm.items() if not k.startswith("_")})
        row["_r"], row["_b"] = pm["_r"], pm["_b"]
        row.update({k: v for k, v in val.items()})
        row.update(lk)
        if row.get("d1") is None and st != "ok" and r.get("day1_ret") is not None:
            row["d1"] = r["day1_ret"]                     # the exchange's / history's own day-1 when TradingView has none
        if st == "pending" and row.get("since") is None and r.get("since_ret") is not None:
            row["since"] = r["since_ret"]
        if row.get("d1") is not None and row.get("deal_size_usd"):
            row["left_usd"] = row["deal_size_usd"] * row["d1"]
        row["inst"] = is_inst(r, kind, row.get("val_ipo_usd"))
        if ser is not None and pm.get("split_f") and _pos(r.get("issue_price")):
            row["_o_adj"] = r["issue_price"] * pm["split_f"]
            row["_i0"] = first_index(ser, r.get("list_date"))[0]
        full.append(row)
        info["px"][st] = info["px"].get(st, 0) + 1
        if kind != "spac" and st != "delisted":
            for e in evs:
                if today <= e["date"] <= (_d(today) + dt.timedelta(days=SUPPLY_DAYS)).isoformat():
                    events.append({"id": rid, "event": e["event"], "date": e["date"], "src": e["src"], "shares": None,
                                   "conf": e.get("conf") if e["src"] == "rule" else None, "pct": e.get("pct")})
    # baskets (institutional listings, per market)
    baskets = {}
    for mkt in MARKETS:
        mem = [m for m in full if m["cc"] == mkt and m["inst"] and m.get("_i0") is not None]
        b = basket_series(mem, sers, bench.get(BASKET_BENCH[mkt]), hc.SINCE, today)
        if b:
            b["bench"] = BASKET_BENCH[mkt]
            b["n_members"] = len(mem)
            baskets[mkt] = b
    win = windows(full, sers, baskets, today)
    coh, coh_sec = cohorts(full, today)
    events.sort(key=lambda e: (e["date"], e["id"]))
    latest = {}
    for m in full:
        if m.get("px_last"):
            latest[m["cc"]] = max(latest.get(m["cc"], ""), m["px_last"])
    keep_lock = (_d(today) - dt.timedelta(days=RULE_LOCKUP_KEEP_DAYS)).isoformat()
    for m in full:
        if m.get("px_last") and latest.get(m["cc"]) and hc._days_apart(m["px_last"], latest[m["cc"]]) <= STALE_DAYS:
            m["px_last"] = None
        if m.get("lockup") and m.get("lockup_src") == "rule" and (m["lockup"] < keep_lock or m["kind"] == "spac"):
            m["lockup"] = m["lockup_src"] = m["lockup_ev"] = m["lockup_conf"] = None
        if m.get("lockup") and m.get("lockup_src") == "exact" and \
                m["lockup"] < (_d(today) - dt.timedelta(days=EXACT_LOCKUP_KEEP_DAYS)).isoformat():
            m["lockup"] = m["lockup_src"] = m["lockup_ev"] = m["lockup_conf"] = None
        if m.get("lockup") and m["lockup"] < today:
            m["lockup_ev"] = m["lockup_conf"] = None
        if m.get("quiet") and m["quiet"] < (_d(today) - dt.timedelta(days=QUIET_KEEP_DAYS)).isoformat():
            m["quiet"] = None
    rows_out = [_trim([_cell(c, m.get(c)) for c in COLS]) for m in full]
    stats = coverage(full, events, info, rules_src)
    env = {"as_of": today, "built_at": now.isoformat(timespec="seconds"), "method": METHOD, "cols": COLS,
           "rows": rows_out, "derived": DERIVED, "bench": bench_meta, "bench_rule": BENCH_RULE, "cohorts": _clean(coh),
           "cohorts_sector": {"file": SECTOR_PATH.name, "cols": SECTOR_COLS, "n": len(coh_sec)},
           "basket": baskets, "window": win,
           "supply": _clean(events), "stats": stats}
    return env, {"rows": full, "info": info, "sector": {"as_of": today, "cols": SECTOR_COLS, "data": coh_sec}}


DATE_COLS = ("peak_date", "lockup", "quiet", "px_last")
STR_COLS = ("id", "kind", "val_src", "lockup_src", "px_status", "bk", "lockup_ev", "lockup_conf", "val_note")


def _cell(col, v):
    if v is None:
        return None
    if col in DATE_COLS or col in STR_COLS:
        return str(v)
    if col == "inst":
        return 1 if v else 0
    if col == "fy_ipo":
        return int(v)
    if col in ("val_ipo_usd", "val_now_usd", "val_chg", "rev_fy", "left_usd"):
        s = sig(v, SIG_ROW)
        return int(s) if s is not None else None
    if col == "split_f":
        return sig(v)
    if col in SIG_ROW_2:
        return sig(v, 2)
    return sig(v, SIG_ROW)


def drop_col(env, col) -> None:
    """Remove one column from cols + rows (rows re-trimmed)."""
    cols = env["cols"]
    if col not in cols:
        return
    i = cols.index(col)
    env["cols"] = cols[:i] + cols[i + 1:]
    env["rows"] = [_trim(r[:i] + r[i + 1:]) for r in env["rows"]]


def _trim(cells):
    while cells and cells[-1] is None:
        cells.pop()
    return cells


def _clean(o):
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items() if v is not None}
    if isinstance(o, list):
        return [_clean(v) for v in o]
    if isinstance(o, bool) or isinstance(o, int) and not isinstance(o, bool):
        return o
    if isinstance(o, float):
        s = sig(o)
        return int(s) if isinstance(s, float) and abs(s) >= 1e4 and s == int(s) else s
    return o


def coverage(full, events, info, rules_src) -> dict:
    by = {}
    for m in full:
        s = by.setdefault(m["cc"], {"n": 0, "px_ok": 0, "split": 0, "d1": 0, "since": 0, "val_exact": 0,
                                    "val_approx": 0, "ps_ipo": 0, "ps_now": 0, "lockup_exact": 0, "lockup_rule": 0,
                                    "inst": 0})
        s["n"] += 1
        s["px_ok"] += m["px_status"] == "ok"
        s["split"] += bool(m.get("split_f") and m["split_f"] != 1.0)
        s["d1"] += m.get("d1") is not None
        s["since"] += m.get("since") is not None
        s["val_exact"] += m.get("val_src") == "exact"
        s["val_approx"] += m.get("val_src") == "approx"
        s["ps_ipo"] += m.get("ps_ipo") is not None
        s["ps_now"] += m.get("ps_now") is not None
        s["lockup_exact"] += m.get("lockup_src") == "exact"
        s["lockup_rule"] += m.get("lockup_src") == "rule"
        s["inst"] += bool(m.get("inst"))
        s["exact_rejected"] = s.get("exact_rejected", 0) + bool(m.get("_exact_rejected"))
        s["val_rejected"] = s.get("val_rejected", 0) + bool(m.get("_val_rejected"))
    tot = {}
    for s in by.values():
        for k, v in s.items():
            tot[k] = tot.get(k, 0) + v
    mc = sorted((m for m in full if m.get("_multiclass")), key=lambda m: -(m.get("val_ipo_usd") or 0))
    return {"rows": len(full), "total": tot, "by_cc": by, "px": info["px"], "guard": info["why"],
            "multiclass_fallback": {"n": len(mc), "rule": f"implied ÷ Nasdaq value outside 1/{MULTICLASS_X:g}–"
                                                         f"{MULTICLASS_X:g}x (and under {MULTICLASS_MAX:g}x) -> "
                                                         f"implied (approx); over {MULTICLASS_MAX:g}x = dilution, "
                                                         f"Nasdaq kept",
                                    "examples": [f"{m['id']} {m['_multiclass']}x" for m in mc[:10]]},
            "supply": len(events), "lockup_rules": rules_src,
            "kinds": {k: sum(1 for m in full if m["kind"] == k) for k in ipo_kind.KINDS}}


# --------------------------------------------------------------------------- write
import re as _re  # noqa: E402

_BIGINT_RE = _re.compile(r"(?<=[,\[:])(-?\d{6,})(?=[,\]}])")


def _short_num(m) -> str:
    s = m.group(1)
    e = f"{int(s):.4g}".replace("e+0", "e").replace("e+", "e").replace("e-0", "e-")
    return e if len(e) < len(s) and float(e) == float(s) else s


def dumps_compact(env) -> str:
    """Compact JSON; whole numbers of 6+ digits as exponents when shorter (1444000000 -> 1.444e9) — plain JSON,
    read unchanged by JSON.parse. Never NaN / Infinity (allow_nan=False)."""
    body = json.dumps(env, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return _BIGINT_RE.sub(_short_num, body)


def write_env(path, env) -> int:
    body = dumps_compact(env) + "\n"
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{__import__('os').getpid()}.tmp")
    tmp.write_text(body, encoding="utf-8")
    __import__("os").replace(tmp, path)
    return len(body.encode("utf-8"))


# --------------------------------------------------------------------------- check
def _sig_ok(v, n=SIG) -> bool:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return True
    if not math.isfinite(v):
        return False
    if v == 0:
        return True
    return float(f"{v:.{n}g}") == v


def check_file(path=None, hist_path=None, log=print) -> int:
    path = Path(path or OUT_PATH)
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        log(f"FAIL {path}: missing")
        return 1
    probs = []
    if "NaN" in raw or "Infinity" in raw:
        probs.append("NaN/Infinity in the file")
    try:
        d = json.loads(raw)
    except ValueError as e:
        log(f"FAIL {path}: not JSON ({e})")
        return 1
    for k in ("as_of", "built_at", "method", "cols", "rows", "derived", "bench", "bench_rule", "cohorts", "cohorts_sector",
              "basket", "window", "supply", "stats"):
        if k not in d:
            probs.append(f"missing key {k}")
    dropped = (d.get("stats") or {}).get("dropped_cols") or []
    if d.get("cols") != [c for c in COLS if c not in dropped] or any(c not in DROP_ORDER for c in dropped):
        probs.append("cols differ from the contract")
    size = path.stat().st_size
    if size > SIZE_CAP:
        probs.append(f"{size:,} bytes is over the {SIZE_CAP:,} cap")
    ids = [r[0] for r in d.get("rows") or []]
    if len(ids) != len(set(ids)):
        probs.append(f"{len(ids) - len(set(ids))} duplicate ids")
    hist_ids = {r.get("id") for r in load_hist(hist_path)}
    if hist_ids and set(ids) - hist_ids:
        probs.append(f"{len(set(ids) - hist_ids)} ids not in ipo_history.json")
    enums = {"kind": set(ipo_kind.KINDS), "val_src": {"exact", "approx"}, "lockup_src": {"exact", "rule"},
             "lockup_conf": {"high", "medium", "low"}, "val_note": {"multiclass", "shares_up", "second_listing"},
             "px_status": {"ok", "no_tv", "delisted", "pending", "reused"}}
    ci = {c: i for i, c in enumerate(d.get("cols") or [])}
    bad_sig = 0
    for r in d.get("rows") or []:
        if not (1 <= len(r) <= len(d.get("cols") or [])):
            probs.append(f"row {r[:1]} has {len(r)} cells")
            break
        for c, allowed in enums.items():
            v = r[ci[c]] if c in ci and ci[c] < len(r) else None
            if v is not None and v not in allowed:
                probs.append(f"row {r[0]}: bad {c} {v!r}")
        for v in r:
            if not _sig_ok(v):
                bad_sig += 1
    if bad_sig:
        probs.append(f"{bad_sig} numbers with more than {SIG} significant figures")
    for k, w in (d.get("window") or {}).items():
        if w.get("state") not in (None, "Hot", "Open", "Selective", "Shut"):
            probs.append(f"window {k}: bad state {w.get('state')!r}")
    for e in d.get("supply") or []:
        if not (isinstance(e, dict) and e.get("id") and e.get("date") and e.get("src") in ("exact", "rule")):
            probs.append(f"bad supply entry {str(e)[:80]}")
            break
    if ic.forbidden_keys(d):
        probs.append(f"forbidden keys {ic.forbidden_keys(d)[:3]}")
    log(f"{path.name}: {len(ids)} rows, {size:,} bytes, as_of {d.get('as_of')}, {len(d.get('cohorts') or {})} "
        f"cohorts, {len(d.get('supply') or [])} supply events")
    for p in probs:
        log(f"  FAIL {p}")
    return 1 if probs else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if a.check:
        return check_file()
    t0 = time.monotonic()
    hist = load_hist()
    if not hist:
        print(f"build_ipo_perf: no rows in {HIST_PATH}")
        return 1
    idx = px.load_index()
    sers, px_state = load_series(hist, idx)
    bench, bench_meta = load_bench(idx)
    ov = load_overviews()
    fin = load_fin(hist)
    fx = hc.FxHistory()
    live = ic._read_json(LIVE_PATH) or {}
    cur = {str(k).upper(): float(v) for k, v in (live.get("fx_per_usd") or {}).items()
           if isinstance(v, (int, float)) and v > 0}
    today = dt.datetime.now(SGT).date().isoformat()

    def fx_now_of(ccy):
        c = (ccy or "USD").upper()
        return cur.get(c) or fx.per_usd(c, today)[0]

    rules, rules_src = load_rules()
    try:
        kctx = ipo_kind.KindContext.load(hist)
    except Exception as e:                                # noqa: BLE001
        print(f"  WARN kind context unavailable ({type(e).__name__}: {e})", flush=True)
        kctx = None
    print(f"build_ipo_perf: {len(hist)} listings, {len(sers)} with bars, {len(bench)} indices, {len(ov)} US "
          f"overviews, {len(fin)} with statements, lock-up rules: {rules_src}", flush=True)
    env, extra = build(hist, sers, px_state, bench, bench_meta, ov, fin, fx, fx_now_of, rules, rules_src,
                       kind_ctx=kctx, today=today)
    st = env["stats"]
    print(f"  px {json.dumps(st['px'])} · guard {json.dumps(st['guard'])[:300]}")
    print(f"  total {json.dumps(st['total'])}")
    print(f"  kinds {json.dumps(st['kinds'])} · supply {st['supply']} · windows "
          f"{ {k: v.get('state') for k, v in env['window'].items()} }")
    body = dumps_compact(env)
    dropped = []
    for col in DROP_ORDER:
        if len(body.encode("utf-8")) <= SIZE_CAP:
            break
        drop_col(env, col)
        dropped.append(col)
        body = dumps_compact(env)
    if dropped:
        env["stats"]["dropped_cols"] = dropped
        body = dumps_compact(env)
        print(f"  WARN over {SIZE_CAP:,} bytes: dropped {dropped}")
    print(f"  {len(body.encode('utf-8')):,} bytes (cap {SIZE_CAP:,}) in {time.monotonic() - t0:.1f}s")
    if a.dry_run:
        return 0
    if len(body.encode("utf-8")) > SIZE_CAP:
        print(f"  WARN over the {SIZE_CAP:,} byte cap — written anyway; --check fails until trimmed")
    n = write_env(OUT_PATH, env)
    ns = write_env(SECTOR_PATH, extra["sector"])
    print(f"wrote {OUT_PATH} ({n:,} bytes) + {SECTOR_PATH.name} ({ns:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
