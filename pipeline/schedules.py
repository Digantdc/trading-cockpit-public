#!/usr/bin/env python3
"""schedules.py — read a filing's payment schedule (debt maturities, leases, purchase obligations, rent receivable).

A 10-K table has five full-year rows and "thereafter". A 10-Q table usually opens with a PART-YEAR row ("remainder of
fiscal 2027": the us-gaap …RemainderOfFiscalYear tag) and only then full fiscal years, so its first row is NOT the next
12 months. Found 2026-11-30: 302 of 358 cached 10-Qs carry that row, and the debt pack dropped it, so the nearest
maturities were missing and every later year was labelled one year early (DELL: $5.4B for the rest of FY27 gone).

One place for the rules, used by build_debt.py, build_commitments.py and build_dossier.py:
  parts(asof, rem, ys, later, fye_m)  -> [{"m0", "m1", "v", "lab", "kind"}]  months from `asof` each row covers
  due(parts, start, n)                -> amount falling in (start, start + n] months, spread evenly inside a row
  window(parts, start, n)             -> (least, even spread, most) that can fall in that window: a row the window ends
                                         inside is one lump or many, so its amount may sit wholly inside or outside
  buckets(parts, start)               -> the same schedule re-cut into ≤12 m, 1–2 y, … 4–5 y, 5 y+ from a later date
Pure functions, stdlib only. `None` means "not tagged"; an explicit 0 stays 0.
"""
from __future__ import annotations

import calendar
import datetime as dt

LEASE_CUR = 0.19        # share of lease liabilities due within a year, when the filing does not tag it: the median of
                        # 1,641 filers that tag both (until 2026-11-30 this was guessed at a quarter)
FYE_TOL = 12            # days: 52/53-week years end a few days either side of the month end (DELL 29 Jan, CSCO 25 Jul)
BUCKET_LABELS = ("≤12 m", "1–2 y", "2–3 y", "3–4 y", "4–5 y", "5 y+")


def to_date(x):
    if isinstance(x, dt.date):
        return x
    try:
        return dt.date.fromisoformat(str(x)[:10])
    except ValueError:
        return None


def add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    return dt.date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def months_between(a, b):
    """whole months from a to b, to the nearest month (30.44-day months): 31 Jul -> 31 Jan = 6"""
    a, b = to_date(a), to_date(b)
    return None if a is None or b is None else round((b - a).days / 30.4375)


def next_fye(asof, fye_m):
    """First fiscal year end AFTER `asof` (month end of fye_m). A date within FYE_TOL days of a year end IS that year
    end, so the next one is a year later."""
    asof = to_date(asof)
    if asof is None or not fye_m:
        return None
    for y in (asof.year, asof.year + 1, asof.year + 2):
        e = dt.date(y, fye_m, calendar.monthrange(y, fye_m)[1])
        if (e - asof).days > FYE_TOL:
            return e
    return None


def is_year_end(asof, fye_m):
    asof = to_date(asof)
    if asof is None or not fye_m:
        return None
    return any(abs((dt.date(y, fye_m, calendar.monthrange(y, fye_m)[1]) - asof).days) <= FYE_TOL
               for y in (asof.year - 1, asof.year, asof.year + 1))


def fy_label(end, fye_m):
    """a December year reads 2027; any other year reads FY27 (named for the year it ends in, as US filers do)"""
    return str(end.year) if fye_m == 12 else f"FY{end.year % 100:02d}"


def parts(asof, rem, ys, later=None, fye_m=None):
    """The schedule's rows with the months (from `asof`) each one covers.

    rem    the …RemainderOfFiscalYear row (None when not tagged)
    ys     the year rows in tag order (NextTwelveMonths / YearOne, YearTwo … YearFive)
    later  "thereafter" (m1 = None: open-ended)

    * rem tagged (> 0 months left in the year): it runs to the next fiscal year end, then full fiscal years. When the
      YearOne tag is absent but YearTwo is there, the filer used the remainder AS year one (OPTU, CCI), so YearTwo is
      the first full year.
    * no rem: every row is 12 months from `asof` (a 10-K, or a rolling table).
    """
    asof = to_date(asof)
    ys = list(ys or [])
    out = []
    if asof is None:
        return out
    m = 0
    fye = next_fye(asof, fye_m)
    if rem is not None:
        left = months_between(asof, fye) if fye else None
        left = min(max(left, 1), 12) if left else None
        if left is None:
            return out                         # a part-year row of unknown length cannot be placed
        out.append({"m0": 0, "m1": left, "v": rem, "lab": f"rest of {fy_label(fye, fye_m)}", "kind": "rem"})
        m = left
        if ys and ys[0] is None and any(v is not None for v in ys[1:]):
            ys = ys[1:]
    last = max((i for i, v in enumerate(ys) if v is not None), default=-1)
    for i, v in enumerate(ys[:last + 1]):
        end = add_months(fye if (rem is not None and fye) else asof, 12 * (i + 1))
        if fye_m and (rem is not None or is_year_end(asof, fye_m)):
            lab = fy_label(end, fye_m)
        else:
            lab = f"to {end:%b-%y}"
        out.append({"m0": m, "m1": m + 12, "v": v if v is not None else 0.0, "lab": lab, "kind": "year"})
        m += 12
    if later is not None:
        out.append({"m0": m, "m1": None, "v": later, "lab": "later", "kind": "later"})
    return out


def due(ps, start, n):
    """Amount due in (start, start + n] months after the schedule's date, spread evenly inside each row. Returns None
    when the rows do not reach that far (the open-ended "later" row has no dates)."""
    if not ps:
        return None
    dated = [p for p in ps if p["m1"] is not None]
    reach = max((p["m1"] for p in dated), default=0)
    if reach < start + n and not any(p["kind"] == "later" for p in ps):
        if not dated or reach <= start:
            return None
    if not dated:
        return None
    if any(p["kind"] == "later" for p in ps) and reach < start + n:
        return None                            # part of the window sits in the undated "thereafter" row
    tot = 0.0
    for p in dated:
        a, b = max(p["m0"], start), min(p["m1"], start + n)
        if b > a:
            tot += (p["v"] or 0.0) * (b - a) / (p["m1"] - p["m0"])
    return tot


def window(ps, start, n):
    """(lo, even, hi) due in (start, start + n]: `even` spreads each row; the row the window ends inside is all-or-nothing
    in lo/hi, because a year's maturity is often one note (Domino's $1.3B of 2027 notes all fell inside twelve months).
    None when `due` cannot say."""
    even = due(ps, start, n)
    if even is None:
        return None
    end = start + n
    for p in ps:
        if p["m1"] is not None and p["m0"] < end < p["m1"] and p["m1"] > start:
            a = max(p["m0"], start)
            part = (p["v"] or 0.0) * (end - a) / (p["m1"] - p["m0"])
            whole = (p["v"] or 0.0) * (p["m1"] - a) / (p["m1"] - p["m0"])
            return even - part, even, even - part + whole
    return even, even, even


def total(ps):
    return sum((p["v"] or 0.0) for p in ps) if ps else None


def remaining(ps, start):
    """what is still to be paid `start` months after the schedule's date"""
    if not ps:
        return None
    t = 0.0
    for p in ps:
        if p["m1"] is None:
            t += p["v"] or 0.0
        elif p["m1"] > start:
            t += (p["v"] or 0.0) * (p["m1"] - max(p["m0"], start)) / (p["m1"] - p["m0"])
    return t


def buckets(ps, start=0):
    """[[label, amount]] re-cut from `start` months after the schedule's date: ≤12 m, 1–2 y … 4–5 y, 5 y+ (the rest).
    A window the dated rows do not fully reach goes into the last bucket with "later"."""
    if not ps:
        return []
    left = remaining(ps, start) or 0.0
    out = []
    for i in range(5):
        v = due(ps, start + 12 * i, 12)
        if v is None:
            break
        out.append([BUCKET_LABELS[i], v])
        left -= v
    out.append([BUCKET_LABELS[5] if len(out) == 5 else "later", max(left, 0.0)])
    return out
