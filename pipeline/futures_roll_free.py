#!/usr/bin/env python3
"""Roll-free % changes for the continuous-futures rows on the Gauges board (2026-10-17).

WHY. The board measured every change on TradingView's UNADJUSTED continuous series
(NYMEX:CL1!, COMEX:GC1!, CME_MINI:ES1! ...). On the day `1!` switches contract the
unadjusted series splices two contracts, so the switch prints as a move. 2026-10-16:
CL1! went from CLX2026 (10-15 settle 97.97) to CLZ2026 (10-16 settle 99.02), so Gauges
showed CL 1D +1.07% while CLZ itself rose +2.61% (96.50 -> 99.02) and CLX +3.51%. The
Commodities face, which is roll-free (fetch_commodities.roll_free_changes), showed +2.61,
and QA C21 went RED on the same symbol and session.

HOW. Pull the symbol twice from the TradingView chart websocket (settlement-as-close):
unadjusted and back-adjusted (backadjustment=default, additive). off_t = adj_t - unadj_t
is constant between rolls; a day where it changes is a ROLL DAY. On a roll day the
same-contract return is
        r_t = (adj_t - adj_{t-1}) / (adj_{t-1} - off_t)
(the base is the NEW contract's prior close; identical to fetch_commodities' rule), while
the board's unadjusted return is u_t = unadj_t / unadj_{t-1} - 1. Each board change whose
window contains roll days is multiplied by prod (1 + r_t) / (1 + u_t) over those days.
Off roll days nothing changes, so a pull failure only costs the correction (logged).
Level statistics (vs50d/vs200d/z90/52w range/RSI/spark) are left on the unadjusted level.

No IBKR. TradingView only, one socket at a time, 2 sockets per symbol.
"""
from __future__ import annotations

import asyncio
import time

import pandas as pd

# board change key -> sessions back (stats_row: chg(s, n) = s[-1] / s[-1-n] - 1)
WINDOWS = {"chg1d": 1, "chg5d": 5, "chg1m": 21, "chg3m": 63}
N_BARS = 320          # covers YTD (~205 sessions by December) and 3M with margin
GAP_S = 0.5           # pause between sockets (house rule for the anonymous endpoint)
EPS = 1e-6


def is_continuous(tv_symbol) -> bool:
    return isinstance(tv_symbol, str) and tv_symbol.endswith(("1!", "2!"))


def _frame(bars: dict) -> pd.Series:
    """{ts: [ts,o,h,l,c,v]} -> close by trade date (bar ts UTC + 6h, normalised; CME bars
    open 22:00/23:00 UTC the evening before, so +6h lands on the trade date)."""
    if not bars:
        return pd.Series(dtype=float)
    idx = [(pd.Timestamp(int(ts), unit="s") + pd.Timedelta(hours=6)).normalize() for ts in bars]
    s = pd.Series([float(v[4]) for v in bars.values()], index=idx)
    return s[~s.index.duplicated(keep="last")].sort_index()


def pull_pair(tv_symbol: str, n_bars: int = N_BARS):
    """-> (unadj, adj) close Series by trade date, or (None, None). Never raises."""
    try:
        import fetch_commodities as FC          # its _ws_pull carries backadjustment
    except Exception:                           # noqa: BLE001
        return None, None
    out = []
    for backadj in (False, True):
        bars = {}
        for _attempt in range(2):
            try:
                bars, _info = asyncio.run(asyncio.wait_for(
                    FC._ws_pull(tv_symbol, n_bars, backadj), timeout=40))
            except Exception:                   # noqa: BLE001 - socket drop / symbol_error
                bars = {}
            if bars:
                break
            time.sleep(GAP_S)
        time.sleep(GAP_S)
        if not bars:
            return None, None
        out.append(_frame(bars))
    return out[0], out[1]


def roll_factors(unadj: pd.Series, adj: pd.Series) -> pd.Series:
    """date -> (1 + r_t) / (1 + u_t) on ROLL days only (empty Series when none)."""
    j = pd.concat([adj, unadj], axis=1, keys=["adj", "un"]).dropna()
    j = j[(j["un"] > 0)]
    if len(j) < 2:
        return pd.Series(dtype=float)
    off = j["adj"] - j["un"]
    tol = EPS * j["un"].abs().clip(lower=1.0)
    roll = (off.diff().abs() > tol) & off.shift().notna()
    out = {}
    for d in j.index[roll.to_numpy()]:
        i = j.index.get_loc(d)
        base = j["adj"].iloc[i - 1] - off.iloc[i]
        if not base > 0:
            continue
        r = (j["adj"].iloc[i] - j["adj"].iloc[i - 1]) / base
        u = j["un"].iloc[i] / j["un"].iloc[i - 1] - 1.0
        if 1.0 + u > 0:
            out[d] = (1.0 + r) / (1.0 + u)
    return pd.Series(out, dtype=float)


def _rnd(x, nd=2):
    return None if x is None else round(float(x), nd)


def correct_row(row: dict, s: pd.Series, factors: pd.Series) -> list:
    """Apply roll factors to a stats_row() dict in place. s = the board's own close series
    (same one stats_row read). Returns the roll dates that moved any change."""
    if row is None or row.get("unit") == "pts" or factors is None or factors.empty:
        return []
    s = s.dropna()
    if len(s) < 2:
        return []
    last = s.index[-1]
    used = set()

    def fix(key, base_date):
        v = row.get(key)
        if v is None or base_date is None:
            return
        f = factors[(factors.index > base_date) & (factors.index <= last)]
        if f.empty:
            return
        row[key] = _rnd((1.0 + v / 100.0) * float(f.prod()) * 100.0 - 100.0)
        used.update(f.index)

    for key, n in WINDOWS.items():
        if len(s) > n:
            fix(key, s.index[-1 - n])
    prior = s[s.index.year < last.year]
    if not prior.empty:
        fix("ytd", prior.index[-1])
    return sorted(used)


def adjust_row(row: dict, s: pd.Series, pull=pull_pair, log=print) -> list:
    """Engine hook: roll-free Δ for one board row whose `tv` is a continuous future.
    Returns the roll dates applied ([] when none / not a future / pull failed)."""
    tv = (row or {}).get("tv")
    if not is_continuous(tv) or row.get("unit") == "pts":
        return []
    unadj, adj = pull(tv)
    if unadj is None or adj is None or unadj.empty or adj.empty:
        log(f"WARN: roll-free {tv}: TradingView pull failed - Δ left on the unadjusted series")
        return []
    before = {k: row.get(k) for k in (*WINDOWS, "ytd")}
    used = correct_row(row, s, roll_factors(unadj, adj))
    if used:
        moved = ", ".join(f"{k} {before[k]}->{row.get(k)}" for k in before
                          if before[k] != row.get(k))
        log(f"roll-free {row.get('symbol')} ({tv}): roll day(s) "
            f"{[str(d.date()) for d in used]} - {moved}")
    return used
