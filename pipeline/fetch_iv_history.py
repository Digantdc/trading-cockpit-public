"""Daily implied-vol HISTORY from IBKR -> data/iv_history.parquet.

WHY THIS EXISTS
---------------
IV rank is the most-used number on any vol desk and the options tab did not have
one. It shipped `rv_pctile` (REALIZED-vol percentile) as an honest stand-in, with
a stated plan to accrue real IV history one daily snapshot at a time in
data/options_history/. That plan could not get there: after six weeks it held 12
irregular snapshots whose IV coverage swung between 3 and 602 names, because each
snapshot is a by-product of the 14-hour chain walk and inherits every one of its
failures. IV rank conventionally wants a year of daily observations on a
CONSISTENT set of names, which that process will never produce.

IBKR will simply hand over the series. `reqHistoricalData` with
whatToShow="OPTION_IMPLIED_VOLATILITY" returns IBKR's daily 30-day model IV on
the UNDERLYING, years of it, one request per symbol. It is historical data, so it
consumes none of the ~100 streaming market-data lines the chain walk fights over
and needs no per-contract OPRA entitlement.

MEASURED 2026-08-14 against the live Gateway: 12/12 symbols, 0.84 s/symbol, no
pacing violations, 251 daily bars each for "1 Y" and 501 for "2 Y". A full
620-symbol backfill is ~9 minutes. Compare: the chain walk that was supposed to
accrue this took 14.5 hours and produced 139 usable IVs.

WHAT IT UNLOCKS
---------------
  * iv_rank    — where today's IV sits in its own 1y hi-lo range (the desk default)
  * iv_pctile  — fraction of the last year spent BELOW today's IV. Different
                 statistic, and the gap between them is informative: a name can be
                 at rank 10 and percentile 0.8 (TSLA, 2026-08-14), meaning it is
                 near the bottom of the range AND has almost never been lower.
  * iv_chg_5d  — IV moves are the P&L driver for long premium; a level alone says
                 nothing about direction of travel.
  * a genuine IV time series, which is what finally makes the strategy-tag audit
    possible — the thing every other tab in this dashboard has and this one does not.

Also fetches HISTORICAL_VOLATILITY (IBKR's own realized-vol series) so IV-vs-RV
can be read on a consistent basis rather than against the locally-computed rv20.

Run:  python3 pipeline/fetch_iv_history.py            # options universe
      python3 pipeline/fetch_iv_history.py --duration "2 Y"
      IBKR_IV_LIMIT=20 python3 pipeline/fetch_iv_history.py    # smoke test
"""
import argparse
import datetime as dt
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
import config
from engine_options_ibkr import (
    Session, gateway_health_gate, ib_route, options_universe,
)

from ib_async import Stock

IV_HIST_PARQUET = config.DATA_DIR / "iv_history.parquet"
DURATION = "2 Y"           # 2y so a 1y rank window has a full year of run-up
BAR = "1 day"
REQ_TIMEOUT = 20           # a healthy Gateway answers in <1s; 20 is generous
PAUSE = 0.12               # gentle spacing; no pacing violations observed at this rate
# Incremental top-up: a symbol that already has history only needs the days since
# its last bar. Measured 2026-08-14, the full "2 Y" pull runs 5.60 s/symbol (617
# symbols = ~58 min) — fine as a one-off, far too slow to repeat daily. A short
# duration moves far less data per request, so the daily refresh costs a fraction
# of the seed. Anything staler than TOPUP_MAX_GAP_D refetches in full rather than
# splicing across a gap.
TOPUP_DURATION = "10 D"
TOPUP_MAX_GAP_D = 7        # last bar older than this -> full refetch, no splice
CKPT_EVERY = 50
WHAT = {"iv": "OPTION_IMPLIED_VOLATILITY", "hv": "HISTORICAL_VOLATILITY"}
SANE_LO, SANE_HI = 0.01, 5.0   # decimal vol; outside this is an IBKR artifact


def fetch_one(ib, contract, duration: str) -> pd.DataFrame | None:
    """Daily iv/hv series for one underlying, or None."""
    out = {}
    for key, what in WHAT.items():
        try:
            bars = ib.reqHistoricalData(contract, "", duration, BAR, what,
                                        useRTH=True, formatDate=1)
        except Exception:
            bars = None
        if not bars:
            continue
        s = pd.Series({pd.Timestamp(b.date): b.close for b in bars}, dtype=float)
        out[key] = s[(s > SANE_LO) & (s < SANE_HI)] * 100.0   # -> percent
    if "iv" not in out:
        return None
    df = pd.DataFrame(out)
    df.index.name = "date"
    return df.reset_index()


def iv_stats(iv: pd.Series, window: int = 252) -> dict:
    """IV rank / percentile / 5d change from a daily IV series (percent)."""
    s = iv.dropna()
    if len(s) < 60:
        return {}
    w = s.tail(window)
    cur = float(w.iloc[-1])
    lo, hi = float(w.min()), float(w.max())
    return {
        "iv30_hist": common.rnd(cur),
        "iv_rank": common.rnd(100 * (cur - lo) / (hi - lo), 1) if hi > lo else None,
        "iv_pctile": common.rnd(100 * float((w < cur).mean()), 1),
        "iv_chg_5d": common.rnd(cur - float(s.iloc[-6]), 2) if len(s) > 6 else None,
        "iv_hi_1y": common.rnd(hi), "iv_lo_1y": common.rnd(lo),
        "iv_n_obs": int(len(w)),
    }


def load_iv_history() -> pd.DataFrame:
    """Long frame symbol/date/iv/hv, or empty if the backfill has not run."""
    if not IV_HIST_PARQUET.exists():
        return pd.DataFrame(columns=["symbol", "date", "iv", "hv"])
    return pd.read_parquet(IV_HIST_PARQUET)


def iv_stats_by_symbol(window: int = 252) -> dict:
    """{symbol: iv_stats}. The options engine's entry point into this module."""
    hist = load_iv_history()
    if hist.empty:
        return {}
    hist["date"] = pd.to_datetime(hist["date"])
    out = {}
    for sym, g in hist.sort_values("date").groupby("symbol"):
        st = iv_stats(g.set_index("date")["iv"], window)
        if st:
            out[sym] = st
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--duration", default=DURATION)
    ap.add_argument("--symbols", default="", help="comma list; default = options universe")
    args = ap.parse_args()

    if args.symbols:
        syms = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    else:
        syms = sorted(s for s in options_universe(common.load_universe())
                      if "." not in s)          # US only; HK serves no computed IV
    limit = int(os.environ.get("IBKR_IV_LIMIT", "0"))
    if limit:
        syms = syms[:limit]
        print(f"SMOKE TEST: {len(syms)} symbols", flush=True)
    print(f"IV history backfill: {len(syms)} symbols, duration={args.duration}", flush=True)

    # resume: keep anything already stored whose last bar is today
    prior = load_iv_history()
    today = dt.date.today().isoformat()
    done, last_bar = set(), {}
    if not prior.empty:
        prior["date"] = pd.to_datetime(prior["date"])
        last = prior.groupby("symbol")["date"].max()
        done = set(last[last >= pd.Timestamp(today)].index)
        last_bar = last.to_dict()
        if done:
            print(f"  {len(done)} symbols already current — skipping", flush=True)
    todo = [s for s in syms if s not in done]

    # each symbol gets the SHORTEST duration that still lands contiguously on the
    # history already stored: a seed pulls the full window, a daily top-up a few days
    def duration_for(sym: str) -> str:
        lb = last_bar.get(sym)
        if lb is None:
            return args.duration
        gap = (pd.Timestamp(today) - lb).days
        return TOPUP_DURATION if 0 < gap <= TOPUP_MAX_GAP_D else args.duration

    n_topup = sum(1 for s in todo if duration_for(s) == TOPUP_DURATION)
    print(f"  {n_topup} top-ups ({TOPUP_DURATION}), "
          f"{len(todo) - n_topup} full pulls ({args.duration})", flush=True)

    sess = Session()
    sess.connect()
    gateway_health_gate(sess)
    ib = sess.ib
    ib.RequestTimeout = REQ_TIMEOUT

    frames = [prior] if not prior.empty else []
    ok = fail = streak = 0
    # Circuit breaker (2026-10-17). On 10-16 23:35 the US historical farm (ushmds) was
    # broken: every request ran to its timeout, 426/426 failed at 40 s each, and the
    # step ate 283 minutes of the session before the chain walk even started. A run of
    # consecutive failures this long is a dead farm, not unlucky symbols — stop and let
    # the chain walk have the window. IV_ABORT_STREAK=0 disables it.
    abort_streak = int(os.environ.get("IV_ABORT_STREAK", "25"))
    t0 = time.time()
    for i, sym in enumerate(todo, 1):
        if abort_streak and streak >= abort_streak:
            print(f"  ABORT: {streak} consecutive failures at {i - 1}/{len(todo)} "
                  f"(ok {ok}) — historical farm looks dead; keeping the stored history",
                  flush=True)
            break
        ib_sym, stk_exch, _opt_exch, ccy = ib_route(sym)
        c = Stock(ib_sym, stk_exch, ccy)
        try:
            ib.qualifyContracts(c)
        except Exception:
            pass
        if not c.conId:
            fail += 1
            continue
        df = fetch_one(ib, c, duration_for(sym))
        if df is None or df.empty:
            fail += 1
            streak += 1
        else:
            df.insert(0, "symbol", sym)
            frames.append(df)
            ok += 1
            streak = 0
        ib.sleep(PAUSE)
        if i % CKPT_EVERY == 0:
            rate = (time.time() - t0) / i
            print(f"  {i}/{len(todo)}  ok {ok} fail {fail}  {rate:.2f}s/sym  "
                  f"ETA {(len(todo) - i) * rate / 60:.0f}m", flush=True)
            _write(frames)
    ib.disconnect()

    if not frames:
        print("nothing fetched", flush=True)
        return 1
    hist = _write(frames)
    el = time.time() - t0
    print(f"\nwrote {IV_HIST_PARQUET}", flush=True)
    print(f"  {hist['symbol'].nunique()} symbols, {len(hist):,} rows, "
          f"{hist['date'].min().date()} -> {hist['date'].max().date()}", flush=True)
    print(f"  ok {ok}  fail {fail}  in {el/60:.1f}m ({el/max(len(todo),1):.2f}s/sym)",
          flush=True)

    stats = iv_stats_by_symbol()
    if stats:
        d = pd.DataFrame(stats).T
        print(f"\nIV rank computed for {len(d)} symbols. "
              f"median rank {d['iv_rank'].median():.0f}, "
              f"median pctile {d['iv_pctile'].median():.0f}")
        cheap = d[d["iv_pctile"] <= 10].sort_values("iv_pctile")
        print(f"\ncheapest vol vs its own year ({len(cheap)} names at pctile <=10):")
        for s, r in cheap.head(12).iterrows():
            print(f"  {s:6s} IV {r['iv30_hist']:6.1f}%  rank {r['iv_rank']:5.1f}  "
                  f"pctile {r['iv_pctile']:5.1f}  1y range {r['iv_lo_1y']:.0f}-{r['iv_hi_1y']:.0f}")
    return 0


def _write(frames) -> pd.DataFrame:
    hist = pd.concat(frames, ignore_index=True)
    hist["date"] = pd.to_datetime(hist["date"])
    hist = (hist.sort_values(["symbol", "date"])
                .drop_duplicates(["symbol", "date"], keep="last"))
    # Row-count floor (2026-09-01): frames starts from the prior store, so an
    # empty/failed prior read would rewrite the file with today's pull only.
    common.guarded_to_parquet(hist, IV_HIST_PARQUET, index=False)
    return hist


if __name__ == "__main__":
    sys.exit(main())
