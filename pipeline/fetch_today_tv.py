"""Nightly TradingView patcher: upsert the latest FINAL daily bars for every
universe symbol into data/ohlcv.parquet (and benchmarks.parquet) via the scanner API.

Replaces the yfinance nightly fetch (never-Yahoo policy, 2026-07-06). The deep
history already sits in the parquet store; this only maintains its leading edge.
Idempotent — a later run replaces the same (symbol, date) row.

SESSION-TRUE BARS (2026-09-30, see session_clock.py). Until then the bar date
was the UTC date of the scanner's bar-open epoch, which put every ASX bar a day
early (it opens 23:00 UTC the evening before), and the current bar was written
whatever the hour, so the close run's ~09:00 SGT fetch stored Tokyo, Seoul and
Sydney part-days (10-15% volume) and never saw the day before's final bar.
Now each bar is dated in its exchange's own timezone; the current bar is held
back while its session is still trading (session_clock.bar_is_final); and the
two sessions before it ([1], [2] -- same scanner call) are re-read every run,
so a session a late or skipped run missed, or a part-day an earlier run
stored, is replaced by the final bar automatically.

Known limitation: history is dividend/split-adjusted, TV bars are raw. The
GUARD skips >25% jumps (splits / wrong mappings) and reports them; dividend
drift accrues slowly — periodic IBKR ADJUSTED_LAST backfill is the long-term
fix (paced, ~3-4h for the full universe; not built yet).
"""
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import common
import session_clock
import tv_map
import tv_source

GUARD_PCT = 25.0
GUARD_PCT_KR = 32.0     # Korea's daily price limit is exactly ±30% — real
                        # limit-up/down closes must not be guard-skipped
BATCH = 400
PREV = (2, 1)            # earlier sessions re-read every run, oldest first (see docstring)
BAR_COLS = ("open", "high", "low", "close", "volume", "time")
TAIL_BARS = 6            # stored bars per symbol searched for each bar's guard reference
THIN_FETCH_FLOOR = 0.90  # a region with bars for under 90% of its store names is a WARN + exit 3
OHLCV = config.DATA_DIR / "ohlcv.parquet"
BENCH = config.DATA_DIR / "benchmarks.parquet"
REPORT = config.DATA_DIR / "run_state" / "fetch_today_report.json"


EARN_COL = "earnings_release_next_date"

# Earnings-date plausibility guard (2026-09-17). TV's next date can skip whole
# quarters: FDX showed 2027-03-25 (190 days out) with its last report on
# 2026-06-23, though FedEx reports fiscal Q1 in mid/late September. For a
# QUARTERLY reporter (fiscal_period_current "2026-Q2", not "2026-H1") a next date
# more than EARN_GAP_MAX days after the last report, or none at all, is replaced
# by last + 13 weeks and flagged earn_est (the UI appends "~"). Three carve-outs,
# each measured on the 2026-09-17 scan, where last + 91 would be the wrong date:
#   * the estimate must still be current — TV's LAST date is months or years
#     stale for some names (KR, CAVA, JOE), and there it is `last` that is wrong;
#   * after fiscal Q3 the next report is the annual, which legitimately lands
#     120-150 days on (10-K deadline 60-90 days vs 40-45 for a 10-Q: WGO, BIRK);
#   * China A-shares file to a statutory calendar, not a 13-week rhythm (Q1 with
#     the annual by Apr 30, H1 by Aug 31, Q3 by Oct 31).
EARN_LAST_COL = "earnings_release_date"
EARN_PERIOD_COL = "fiscal_period_current"
EARN_CADENCE_D = 91
EARN_GAP_MAX = 120
EARN_GAP_MAX_ANNUAL = 200
EARN_STALE_GRACE_D = 7
EARN_NO_CADENCE = (".SS", ".SZ")


def _utc_day(ts):
    return (dt.datetime.fromtimestamp(ts, dt.UTC).date()
            if isinstance(ts, (int, float)) and ts > 0 else None)


def guard_earnings(sym, nxt, last, period, today):
    """(next report date or None, estimated?) — see the guard note above."""
    period = str(period or "")
    if last is None or period[-2:-1] != "Q" or sym.endswith(EARN_NO_CADENCE):
        return nxt, False
    est = last + dt.timedelta(days=EARN_CADENCE_D)
    if est < today - dt.timedelta(days=EARN_STALE_GRACE_D):
        return nxt, False
    limit = EARN_GAP_MAX_ANNUAL if period.endswith("Q3") else EARN_GAP_MAX
    if nxt is None or (nxt - last).days > limit:
        return est, True
    return nxt, False


def _bar(d, k, tz):
    """Bar-dict for the session `k` back (0 = current) of a scanner row, dated
    in the exchange's own timezone; None when the scanner has no such bar."""
    sfx = f"[{k}]" if k else ""
    c, t = d.get("close" + sfx), d.get("time" + sfx)
    if not isinstance(c, (int, float)) or not isinstance(t, (int, float)) or t <= 0:
        return None
    v = d.get("volume" + sfx)
    return {"date": pd.Timestamp(session_clock.session_date(t, tz)),
            "open": float(d.get("open" + sfx) or c), "high": float(d.get("high" + sfx) or c),
            "low": float(d.get("low" + sfx) or c), "close": float(c),
            "volume": float(v) if isinstance(v, (int, float)) else 0.0}


def fetch_bars(tv_by_sym, now=None):
    """({yf_symbol: [final bars, oldest first]}, {yf_symbol: (next-earnings-iso,
    estimated?)}, {yf_symbol: iso date of a current session held back because
    it is still trading}) in batched calls."""
    inv = {v: k for k, v in tv_by_sym.items()}
    tickers, bars, earn, live = list(inv), {}, {}, {}
    cols = (tv_source.COLUMNS + (EARN_COL, EARN_LAST_COL, EARN_PERIOD_COL)
            + ("timezone", "current_session")
            + tuple(f"{c}[{k}]" for k in PREV for c in BAR_COLS))
    today = dt.date.today()
    for i in range(0, len(tickers), BATCH):
        res = tv_source.scan(tickers[i:i + BATCH], columns=cols)
        for tkr, d in res.items():
            sym = inv[tkr]
            nxt, est = guard_earnings(sym, _utc_day(d.get(EARN_COL)),
                                      _utc_day(d.get(EARN_LAST_COL)),
                                      d.get(EARN_PERIOD_COL), today)
            if nxt is not None:
                earn[sym] = (nxt.isoformat(), est)
            tz = session_clock.zone_name(d.get("timezone"), sym)
            got = {}
            for k in PREV + (0,):
                b = _bar(d, k, tz)
                if b is None:
                    continue
                if session_clock.bar_is_final(b["date"].date(), tz, d.get("current_session"),
                                              d.get("update_mode"), now):
                    got[b["date"]] = b
                elif k == 0:
                    live[sym] = str(b["date"].date())
            if got:
                bars[sym] = [got[day] for day in sorted(got)]
        time.sleep(0.5)
    return bars, earn, live


def update_universe_earnings(earn):
    """Refresh earnings_date in universe.csv from TradingView — IBKR has no bulk
    earnings calendar, and TV is the approved fallback when IBKR lacks data.
    earn_est = "1" marks a date the plausibility guard estimated."""
    if not earn or not config.UNIVERSE_CSV.exists():
        return 0
    uni = pd.read_csv(config.UNIVERSE_CSV, dtype=str).fillna("")
    if "earn_est" not in uni.columns:
        uni["earn_est"] = ""
    mask = uni["symbol"].isin(earn)
    uni.loc[mask, "earnings_date"] = uni.loc[mask, "symbol"].map(lambda s: earn[s][0])
    uni.loc[mask, "earn_est"] = uni.loc[mask, "symbol"].map(lambda s: "1" if earn[s][1] else "")
    uni.to_csv(config.UNIVERSE_CSV, index=False)
    return int(mask.sum())


def patch_parquet(path, bars, verify=None):
    """Upsert bars into the long-format store; returns (n_patched, skipped,
    drifts, verified). `bars` maps symbol -> bar-dict, or a list of bar-dicts
    oldest first. `skipped` holds (symbol, move %, verdict) for bars the
    guard held back, `verified` (symbol, move %) for trips let through.

    SEVERAL BARS PER SYMBOL (2026-09-30). A symbol's first bar is guarded
    against the stored close BEFORE its own date, each later bar against the
    one before it: a re-read earlier session is never compared with a later
    stored bar. A trip holds that bar and the rest of the symbol's chain; a
    verified trip lets the rest of the chain on through the guard.

    GUARD LOCK-OUT (fixed 2026-09-25). The guard compares tonight's bar with the
    LAST stored close, so until now one trip was final: the reference never
    moved again and a stock that held a >25% move or split was skipped every
    night after -- 82 US names more than a week stale by 2026-09-25 (TEAM +35%
    on 08-07, MNST and APH 2:1 splits), and series that drifted back inside the
    band resumed with holes (MRVI, ANF). `verify` (bar_repair.verify_trips)
    now checks each trip against TradingView's split-adjusted history: a
    genuine move on a store with no missing session is written; a split, a gap
    or a disagreement stays skipped and is named in the run report for
    bar_repair.py. A failed check leaves every trip skipped, as before."""
    df = pd.read_parquet(path)
    df["date"] = pd.to_datetime(df["date"])
    tail = df.sort_values("date").groupby("symbol").tail(TAIL_BARS)
    hist = {s: pd.Series(g["close"].to_numpy(), index=pd.DatetimeIndex(g["date"]))
            for s, g in tail.groupby("symbol", sort=False)}

    def run_chain(sym, chain, ref, stored):
        """Accept bars in order until one trips: ([(bar, move)], (index, move) | None).
        A bar repeating its date's stored close (a re-read session the guard
        already passed, e.g. a verified +30% day) is not judged again."""
        guard = GUARD_PCT_KR if sym.endswith((".KS", ".KQ")) else GUARD_PCT
        ok = []
        for i, b in enumerate(chain):
            move = (b["close"] / ref - 1) * 100 if ref else 0.0
            same = stored.get(b["date"])
            if abs(move) > guard and not (same is not None and np.isclose(b["close"], same,
                                                                         rtol=1e-6, atol=0)):
                return ok, (i, move)
            ok.append((b, move))
            ref = b["close"]
        return ok, None

    rows, skipped, drifts, trips = [], [], [], {}
    for sym, chain in bars.items():
        if sym not in hist:
            continue                       # store defines the universe
        chain = chain if isinstance(chain, list) else [chain]
        stored = hist[sym]
        before = stored[stored.index < chain[0]["date"]]
        ok, trip = run_chain(sym, chain, before.iloc[-1] if len(before) else None, stored)
        for b, move in ok:
            if b["date"] > stored.index[-1]:     # drift only vs a distinct prior bar
                drifts.append(abs(move))
            rows.append({"symbol": sym, **b})
        if trip:
            i, move = trip
            trips[sym] = (chain[i], move, chain[i + 1:])

    verdicts = {}
    if trips and verify is not None:
        try:
            verdicts = verify({s: b for s, (b, _, _) in trips.items()}, df)
        except Exception as e:  # noqa: BLE001 -- best effort; trips stay skipped
            print(f"WARN: guard-trip verification failed ({type(e).__name__}: {e}) "
                  f"-- all {len(trips)} trips stay skipped")
    verified = []
    for sym, (b, move, rest) in sorted(trips.items()):
        verdict = verdicts.get(sym, {}).get("verdict", "unverified")
        if verdict != "real_move":
            skipped.append((sym, round(move, 1), verdict))
            continue
        rows.append({"symbol": sym, **b})
        verified.append((sym, round(move, 1)))
        ok, trip = run_chain(sym, rest, b["close"], hist[sym])
        rows.extend({"symbol": sym, **x} for x, _ in ok)
        if trip:                           # a second trip in one run waits for the next
            skipped.append((sym, round(trip[1], 1), "unverified"))

    if rows:
        new = pd.DataFrame(rows)[["symbol", "date", "open", "high", "low", "close", "volume"]]
        for col in new.columns:            # preserve store dtypes exactly
            new[col] = new[col].astype(df[col].dtype)
        key = pd.MultiIndex.from_frame(df[["symbol", "date"]])
        df = df[~key.isin(pd.MultiIndex.from_frame(new[["symbol", "date"]]))]
        df = pd.concat([df, new], ignore_index=True).sort_values(["symbol", "date"])
        # Row-count floor (2026-09-01): the upsert rewrites the whole store, so
        # a truncated read here would propagate straight back to disk.
        common.guarded_to_parquet(df, path, index=False)
    return len(rows), skipped, drifts, verified


def region(sym):
    for suf, name in ((".KS", "Korea"), (".KQ", "Korea"), (".T", "Japan"),
                      (".TW", "Taiwan"), (".TWO", "Taiwan"), (".HK", "HK"),
                      (".NS", "India"), (".BO", "India"),
                      # Australia gets its own bucket (2026-09-07) so the
                      # thin-fetch guard below can see an ASX failure. Europe is
                      # still pooled into US/other — a pre-existing gap, but a
                      # brand-new market is exactly where a silent empty fetch
                      # would go unnoticed longest.
                      (".AX", "Australia"), (".SS", "China"), (".SZ", "China")):
        if sym.endswith(suf):
            return name
    return "US/other"


def main():
    t0 = time.time()
    uni = pd.read_parquet(OHLCV, columns=["symbol"])["symbol"].unique().tolist()
    ben = pd.read_parquet(BENCH, columns=["symbol"])["symbol"].unique().tolist()

    allsyms = sorted(set(uni) | set(ben))
    tv_all = tv_map.resolve(allsyms)
    unresolved = [s for s in allsyms if s not in tv_all]
    bars, earn, live = fetch_bars(tv_all)

    def verify(trips, store_df):           # guard trips vs TV's own history
        import bar_repair                  # lazy: a broken repair module must never
        return bar_repair.verify_trips(trips, store_df, tv_all)   # stop the fetch

    uni_set, ben_set = set(uni), set(ben)
    n_uni, skip_u, drifts, ver_u = patch_parquet(
        OHLCV, {s: b for s, b in bars.items() if s in uni_set}, verify=verify)
    n_ben, skip_b, _, ver_b = patch_parquet(
        BENCH, {s: b for s, b in bars.items() if s in ben_set}, verify=verify)
    n_earn = update_universe_earnings(earn)

    held = {s for s, *_ in skip_u}
    by_region = {}
    for s in uni:
        r = region(s)
        slot = by_region.setdefault(r, [0, 0, 0, 0])   # fetched, store, written, in session
        slot[1] += 1
        slot[3] += s in live
        if s in bars:
            slot[0] += 1
            slot[2] += s not in held
    no_row = sorted(s for s in allsyms if s in tv_all and s not in bars and s not in live)

    print(f"universe {len(uni)} + benchmarks {len(ben)} | resolved {len(tv_all)} "
          f"| symbols fetched {len(bars)} | bars patched {n_uni}+{n_ben} | "
          f"skipped {len(skip_u) + len(skip_b)} | earnings dates {n_earn}")
    for r, (got, tot, wrote, nlive) in sorted(by_region.items()):
        print(f"  {r:9s} {got}/{tot}" + (f"  written {wrote}" if wrote != got else "")
              + (f"  | {nlive} still in session: that bar held back, earlier sessions re-read"
                 if nlive else ""))
    est = sorted(s for s, (_, e) in earn.items() if e)
    if est:
        print(f"  earnings dates estimated as last + {EARN_CADENCE_D}d "
              f"(TV next date missing or implausible): {len(est)}", est[:15])
    if ver_u or ver_b:
        print(f"  guard trips verified as real moves and written ({len(ver_u) + len(ver_b)}):",
              (ver_u + ver_b)[:20])
    if skip_u or skip_b:
        by_verdict = {}
        for s, mv, v in skip_u + skip_b:
            by_verdict.setdefault(v, []).append((s, mv))
        for v, lst in sorted(by_verdict.items()):
            print(f"  guard-skipped [{v}] ({len(lst)}):", lst[:20])
    if no_row:
        print(f"  no scanner row for the cached ticker ({len(no_row)} -- listing moved, "
              f"renamed or delisted; bar_repair.py sorts them):", no_row[:20])
    if unresolved:
        print(f"  unresolved ({len(unresolved)}):", unresolved[:15], "...")
    if drifts:
        d = pd.Series(drifts)
        print(f"  new-bar move vs prev close: median {d.median():.2f}%  max {d.max():.2f}%")

    # Opt-in nightly repair (TV_BAR_REPAIR=1 in pipeline/env.sh): fill recent
    # holes, re-seed splits and remap moved listings from TV history in the
    # same run. Off by default -- it rewrites history rows, so it waits for the
    # owner's go after the one-off backfill.
    if os.environ.get("TV_BAR_REPAIR") == "1":
        try:
            import bar_repair
            bar_repair.run(apply=True, hole_window=10, snapshot=False, max_reseed=10,
                           store_path=OHLCV)
        except Exception as e:  # noqa: BLE001 -- the patched store is already safe
            print(f"WARN: bar_repair failed ({type(e).__name__}: {e}) -- store as patched")

    panel = common.load_panel()            # loader round-trip QC (dict sym -> df)
    mx = max(df.index.max() for df in panel.values())

    # Every name that got no bar tonight, by reason. Until 2026-09-25 only the
    # first 15 skips were ever printed and meta.json kept the legacy yfinance
    # fetcher's failed_symbols (empty) -- 82 US names went stale unseen.
    failed = sorted({s for s, *_ in skip_u + skip_b} | set(no_row) | set(unresolved))
    report = {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "as_of": str(mx.date()),
        "regions": {r: {"store": tot, "fetched": got, "written": wrote, "in_session": nlive}
                    for r, (got, tot, wrote, nlive) in sorted(by_region.items())},
        "guard_verified": [{"symbol": s, "move_pct": mv} for s, mv in ver_u + ver_b],
        "guard_skipped": [{"symbol": s, "move_pct": mv, "verdict": v}
                          for s, mv, v in skip_u + skip_b],
        "no_scanner_row": no_row,
        "unresolved": unresolved,
        "failed_symbols": failed,
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=1))

    # meta.json ownership moved here from the gated yfinance fetch_data.py —
    # engines (options DTE math, checkpoints) key off meta["as_of"].
    meta = json.loads(config.META_JSON.read_text()) if config.META_JSON.exists() else {}
    meta.update({"as_of": str(mx.date()), "date_max": str(mx.date()),
                 "n_symbols": len(panel),
                 "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
                 "source": "tradingview_scanner",
                 "failed_symbols": failed})
    config.META_JSON.write_text(json.dumps(meta, indent=1))

    print(f"QC: load_panel ok, {len(panel)} symbols, max date {mx.date()} "
          f"(meta as_of -> {meta['as_of']}) | no bar tonight: {len(failed)} "
          f"-> {REPORT.parent.name}/{REPORT.name}")
    print(f"runtime {time.time() - t0:.1f}s")

    # Thin-fetch WARN (2026-09-06): the 2026-07-16 hole was invisible here because
    # this summary only ever printed counts. Any region where under
    # THIN_FETCH_FLOOR of the store's names got a bar WRITTEN (not merely
    # fetched -- guard skips count against it since 2026-09-25) is shouted and
    # the exit code says so (everything above has already been written).
    # coverage_check.py, run next in run_close_refresh.sh, then measures what
    # actually landed.
    thin = [(r, wrote, tot) for r, (got, tot, wrote, _) in sorted(by_region.items())
            if tot >= 50 and wrote < THIN_FETCH_FLOOR * tot]
    for r, wrote, tot in thin:
        print(f"WARN: THIN FETCH {r}: bars written for {wrote}/{tot} store symbols "
              f"({wrote / tot:.0%} < {THIN_FETCH_FLOOR:.0%})")
    return 3 if thin else 0


if __name__ == "__main__":
    sys.exit(main())
