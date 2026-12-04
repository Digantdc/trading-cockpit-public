"""yield_guard.py — the ONE rule for vendor bad prints in the sovereign yield
history (data/macro_history.parquet, TVC:{ISO}{tenor}).

Two failure shapes, both seen on TradingView's own chart-socket bars:

  * SPIKE — one bar that jumps and reverts: TVC:NL02Y printed 9.35% on
    2026-09-11 between 3.22% and 3.24%. despike() drops it.
  * STEP — a level that jumps and stays: TVC:TW10Y 1.92% through 2026-09-23,
    then 3.34% / 2.78%; TVC:TW02Y 1.66% -> 4.50% (Taiwan's policy rate is
    ~2%). That is the vendor re-pointing the symbol, not a market move, and no
    filter can recover the true level. recent_step() finds it so callers can
    withhold the changes rather than ship a +150bp month.

A sovereign yield does not move 100bp in a session outside a crisis (Italy
2018-05-29, gilts 2022-09-28 are the real ones in the store, both years old),
so the step flag only looks at the last WINDOW sessions.

Leaf module (pandas/numpy only): build_country_lens, fetch_country_macro and
qa_checks (C17) all import it, so the Home lens, the Macro tab and the QA gate
cannot disagree about what counts as a bad print.
"""
import numpy as np
import pandas as pd

STEP = 1.0          # percentage points: 100bp in one session
WINDOW = 60         # sessions a step stays flagged

TENORS = ("01Y", "02Y", "03Y", "05Y", "10Y", "20Y", "30Y")


def is_tenor(sym):
    """TVC:{ISO}{tenor} with a real-yield tenor (03M is a discount price)."""
    return sym.startswith("TVC:") and sym[-3:] in TENORS


def spikes(s, thr=STEP):
    """Boolean mask of isolated one-session spikes: a bar that jumps >= thr from
    BOTH neighbours in the same direction. A genuine level move does not revert,
    so it is never masked."""
    s = s.dropna()
    a, b = s.diff(), s.diff(-1)
    return (a.abs() >= thr) & (b.abs() >= thr) & (np.sign(a) == np.sign(b))


def despike(s, thr=STEP):
    """The series with its isolated one-session spikes dropped."""
    s = s.dropna()
    return s[~spikes(s, thr)]


def recent_step(s, window=WINDOW, thr=STEP, live=None, live_date=None):
    """The largest one-session step >= thr inside the last `window` sessions of
    an already-despiked series, as {"date", "bp", "before", "after"} — or None.

    `live` is a level not yet in the store (the scanner's print). The last bar
    of a series has only one neighbour, so despike() cannot tell a live spike
    from a step; a live print >= thr away from the newest stored close is
    therefore reported as a step on `live_date`."""
    if s is None:
        return None
    s = s.dropna()
    best = None
    if len(s) >= 2:
        w = s.iloc[-window:]
        d = w.diff().abs()
        if len(d.dropna()) and float(d.max()) >= thr:
            j = d.idxmax()
            i = w.index.get_loc(j)
            best = {"date": j.date().isoformat(), "bp": round(float(w.iloc[i] - w.iloc[i - 1]) * 100.0),
                    "before": round(float(w.iloc[i - 1]), 3), "after": round(float(w.iloc[i]), 3)}
    if live is not None and len(s):
        jump = float(live) - float(s.iloc[-1])
        if abs(jump) >= thr and (best is None or abs(jump) * 100.0 > abs(best["bp"])):
            best = {"date": live_date or "live", "bp": round(jump * 100.0),
                    "before": round(float(s.iloc[-1]), 3), "after": round(float(live), 3), "live": True}
    return best


def note(step, tail="the changes and spark are unreliable"):
    """The one sentence every surface shows for a flagged series."""
    return (f"one-session jump of {step['bp']:+.0f}bp on {step['date']} — "
            f"almost certainly a vendor re-point, not a market move; {tail}")
