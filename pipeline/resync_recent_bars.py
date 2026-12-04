#!/usr/bin/env python3
"""Re-sync the recent daily panel with TradingView's final bars (2026-09-30).

WHY. session_clock.py has the incident: daily bars written while a session was
still trading, ASX bars dated a day early, and sessions a late or skipped run
never captured. Comparing the store with TV's chart history on 2026-09-30 found
the same defect class across the whole TV-nightly era (since 2026-07-06):
  * part-days: Asia-wide 07-29; Europe-wide 09-07 (US Labor Day -- the 06:15
    close run skipped and 22:30 SGT mid-session bars stayed); Japan, Korea and
    Australia 09-30; US bars in July that are 22:30 SGT (10:30 ET) snapshots
    written before the 06:15 close run existed (2026-08-02);
  * whole sessions missing: 07-16, 09-10, 09-21, 09-23, 09-29 across Asia;
  * zero volume on 07-06/07-07 (the first TV nights); shifted and
    Sunday-dated ASX rows since the market joined (2026-09-07).
bar_repair.py and the coverage gates could not see most of it: their session
calendar is derived from the store itself (qa_stale_series.region_sessions),
so a session missing for a whole market is simply not a session there.

WHAT. --pull (long -- run it detached) fetches TV's split-adjusted daily
history for every symbol of both stores in resumable chunks under
data/run_state/resync/, dated in each exchange's own timezone and without a
session still trading. The default run then PLANS, over [--since, last pulled
session], per symbol:
  insert   sessions TV has and the store lacks (never before its first bar)
  replace  bars TV's final bar contradicts: close off > TOL_CLOSE, high/low
           off > TOL_HL, or volume off > TOL_VOL
  delete   weekend-dated store rows, and (SHIFTED markets: Australia) store
           dates TV has no bar for -- inside TV's own span; other store-only
           rows are thin names' odd-lot/no-trade prints and are kept, counted
only where the store's window agrees with TV in price scale (median close
ratio within TOL_SCALE of 1 over >= MIN_COMMON common dates). A split since
the store's rows, or a disagreement, is listed and left to bar_repair.py.
The plan lands in data/run_state/resync_plan.json (+ resync_rows.parquet);
nothing else is touched.

--apply (OWNER-APPROVED RUNS ONLY -- it rewrites history rows) re-plans against
the store as it is at that moment from the cached pull, clones each store
(APFS, instant) to <store>.bak_<date>_preresync, and replaces it through a temp
file + atomic rename with a row-count floor. Roll back by moving the .bak over
the store.

  nohup python3 pipeline/resync_recent_bars.py --pull > data/run_state/resync/pull.log 2>&1 &
  python3 pipeline/resync_recent_bars.py                        # plan (dry run)
  python3 pipeline/resync_recent_bars.py --apply --regions Australia,Japan
"""
import argparse
import asyncio
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bar_repair
import config
import session_clock
import tv_map
import tv_source
import tv_ws_history

SINCE = "2026-07-06"      # first TradingView nightly; earlier rows are yfinance-adjusted
CHUNK = 200
CONCURRENCY = bar_repair.CONCURRENCY
TIMEOUT, RETRIES, GAP = 25, 2, 0.15
TOL_CLOSE = 0.0005        # correct bars match TV exactly; a part-day's last trade rarely does
TOL_HL = 0.002
TOL_VOL = 0.10            # scanner vs chart volume differs by up to ~6% (KRX) on good bars
TOL_SCALE = 0.02
MIN_COMMON = 5
SHIFTED = {"Australia"}   # regions whose nightly rows were written a day early (UTC dating)
FLOOR = 0.99
COLS = bar_repair.COLS
DIR = config.DATA_DIR / "run_state" / "resync"
PLAN_PATH = config.DATA_DIR / "run_state" / "resync_plan.json"
ROWS_PATH = config.DATA_DIR / "run_state" / "resync_rows.parquet"
REPORT_PATH = config.DATA_DIR / "run_state" / "resync_report.json"
STORES = {"ohlcv": config.DATA_DIR / "ohlcv.parquet",
          "benchmarks": config.DATA_DIR / "benchmarks.parquet"}


# ---------------------------------------------------------------------- pull
def _store_symbols(path):
    import pyarrow.parquet as pq
    return set(pq.read_table(str(path), columns=["symbol"]).column(0).unique().to_pylist())


def _sessions(tickers):
    """{tv_ticker: (timezone, live session date or None)}; raises on a failed scan
    so the chunk is retried rather than pulled without its live filter."""
    out = {}
    res = tv_source.scan(tickers, columns=("time", "timezone", "current_session", "update_mode"))
    for tkr, d in res.items():
        tz = session_clock.zone_name(d.get("timezone"), tkr)
        t, live = d.get("time"), None
        if isinstance(t, (int, float)) and t > 0:
            day = session_clock.session_date(t, tz)
            if not session_clock.bar_is_final(day, tz, d.get("current_session"),
                                              d.get("update_mode")):
                live = day
        out[tkr] = (tz, live)
    return out


def pull(n_bars=None, chunk=CHUNK):
    DIR.mkdir(parents=True, exist_ok=True)
    man_path = DIR / "manifest.json"
    if man_path.exists():
        man = json.loads(man_path.read_text())
    else:
        syms = sorted(set().union(*(_store_symbols(p) for p in STORES.values())))
        tv = tv_map.resolve(syms)
        need = int(np.busday_count(SINCE, dt.date.today().isoformat())) + 25
        man = {"created": dt.datetime.now().isoformat(timespec="seconds"),
               "n_bars": int(n_bars or need), "chunk": chunk,
               "symbols": [[s, tv[s]] for s in syms if s in tv],
               "unresolved": [s for s in syms if s not in tv]}
        man_path.write_text(json.dumps(man))
    pairs, chunk = man["symbols"], man["chunk"]
    n_chunks = (len(pairs) + chunk - 1) // chunk
    t0, done = time.time(), 0
    for k in range(n_chunks):
        out = DIR / f"chunk_{k:04d}.parquet"
        if out.exists():
            continue
        part = pairs[k * chunk:(k + 1) * chunk]
        inv = {t: s for s, t in part}
        try:
            sess = _sessions(list(inv))
        except Exception as e:  # noqa: BLE001 -- retried on the next --pull
            print(f"[chunk {k + 1}/{n_chunks}] session scan failed ({type(e).__name__}: {e}) "
                  f"-- skipped, re-run --pull to retry", flush=True)
            continue
        raw = asyncio.run(tv_ws_history._pull_all(list(inv), man["n_bars"], CONCURRENCY,
                                                  TIMEOUT, RETRIES, GAP))
        rows, n_live = [], 0
        for tkr, bars in raw.items():
            tz, live = sess.get(tkr, (session_clock.zone_name(None, inv[tkr]), None))
            if tkr not in sess:            # no scanner row: nothing today is trusted
                live = dt.datetime.now(session_clock.zone(tz)).date()
            for ts, v in bars.items():
                day = session_clock.session_date(ts, tz)
                if live is not None and day >= live:
                    n_live += 1
                    continue
                rows.append((inv[tkr], pd.Timestamp(day), float(v[1]), float(v[2]),
                             float(v[3]), float(v[4]), float(v[5]) if len(v) > 5 else 0.0))
        df = (pd.DataFrame(rows, columns=COLS)
              .drop_duplicates(["symbol", "date"], keep="last"))
        df["pulled_at"] = dt.datetime.now().isoformat(timespec="seconds")
        tmp = out.with_name(out.name + ".tmp")
        df.to_parquet(tmp, index=False)
        os.replace(tmp, out)
        done += 1
        el = time.time() - t0
        left = sum(not (DIR / f"chunk_{j:04d}.parquet").exists() for j in range(n_chunks))
        print(f"[chunk {k + 1}/{n_chunks}] {df['symbol'].nunique()}/{len(part)} symbols "
              f"with bars, {len(df):,} bars, {n_live} live bars dropped | "
              f"{el / 60:.1f}m elapsed, ~{el / done * left / 60:.0f}m to go", flush=True)
    left = sum(not (DIR / f"chunk_{j:04d}.parquet").exists() for j in range(n_chunks))
    print(f"pull {'COMPLETE' if not left else f'INCOMPLETE ({left} chunks left)'}: "
          f"{n_chunks - left}/{n_chunks} chunks in {DIR}", flush=True)
    return left == 0


def load_pull():
    files = sorted(DIR.glob("chunk_*.parquet"))
    if not files:
        raise SystemExit(f"no pulled history in {DIR} -- run --pull first")
    man = json.loads((DIR / "manifest.json").read_text())
    n_chunks = (len(man["symbols"]) + man["chunk"] - 1) // man["chunk"]
    tv = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    tv["date"] = pd.to_datetime(tv["date"])
    tried = {s for f in files
             for s, _ in man["symbols"][int(f.stem.split("_")[1]) * man["chunk"]:
                                        (int(f.stem.split("_")[1]) + 1) * man["chunk"]]}
    return tv, tried, {"chunks": len(files), "chunks_total": n_chunks,
                       "pulled": [str(tv["pulled_at"].min()), str(tv["pulled_at"].max())]}


# ---------------------------------------------------------------------- plan
def diff_store(st, tv, since, first_bar, shifted=()):
    """Pure core. st/tv: long frames (COLS) for the same symbols; first_bar:
    symbol -> the store's first date. Returns (rows, skipped, kept) -- rows is
    a frame of COLS + action (+ close_old/volume_old), skipped {symbol: reason},
    kept {symbol: n} store-only weekday rows left alone.

    A store-only row is deleted only when it is weekend-dated, or belongs to a
    symbol in `shifted` (a market whose rows were written a day early). Elsewhere
    a store bar on a day TV's chart has none is a thin name's odd-lot or no-trade
    print (CTC.TO, 0051.HK volume 20), not a misdated bar: it is kept."""
    since = pd.Timestamp(since)
    st = st[st["date"] >= since]
    span = tv.groupby("symbol")["date"].agg(["min", "max"])
    tv = tv[tv["date"] >= since]
    m = st.merge(tv, on=["symbol", "date"], how="outer", suffixes=("_s", "_t"), indicator=True)
    both = m[m["_merge"] == "both"]
    ratio = (both["close_s"] / both["close_t"]).groupby(both["symbol"]).median()
    n_common = both.groupby("symbol").size()
    skipped = {}
    for s in st["symbol"].unique():
        if s not in span.index:
            skipped[s] = "no_tv_history"
        elif n_common.get(s, 0) < MIN_COMMON:
            skipped[s] = "too_few_common_dates"
        elif abs(ratio[s] - 1) > TOL_SCALE:
            skipped[s] = f"scale_off x{ratio[s]:.4g}"
    m = m[m["symbol"].isin(set(st["symbol"]) - set(skipped))]   # the store defines the universe

    def rel(a, b):
        return (a / b.where(b != 0) - 1).abs()

    b = m[m["_merge"] == "both"]
    bad = ((rel(b["close_s"], b["close_t"]) > TOL_CLOSE)
           | (rel(b["high_s"], b["high_t"]) > TOL_HL) | (rel(b["low_s"], b["low_t"]) > TOL_HL)
           | (rel(b["volume_s"], b["volume_t"]) > TOL_VOL)
           | ((b["volume_t"] == 0) & (b["volume_s"] != 0)))
    rep = b[bad]
    ins = m[m["_merge"] == "right_only"]
    ins = ins[ins["date"] >= ins["symbol"].map(first_bar)]
    dele = m[m["_merge"] == "left_only"]
    lo, hi = dele["symbol"].map(span["min"]), dele["symbol"].map(span["max"])
    dele = dele[(dele["date"] >= lo) & (dele["date"] <= hi)]
    ok_del = (dele["date"].dt.dayofweek >= 5) | dele["symbol"].isin(set(shifted))
    kept = dele[~ok_del].groupby("symbol").size().to_dict()
    dele = dele[ok_del]

    def frame(x, side, action):
        f = x[["symbol", "date"]].copy()
        for c in ("open", "high", "low", "close", "volume"):
            f[c] = x[f"{c}_{side}"].to_numpy()
        f["action"] = action
        f["close_old"] = x["close_s"].to_numpy()
        f["volume_old"] = x["volume_s"].to_numpy()
        return f

    rows = pd.concat([frame(ins, "t", "insert"), frame(rep, "t", "replace"),
                      frame(dele, "s", "delete")], ignore_index=True)
    return rows.sort_values(["symbol", "date"]).reset_index(drop=True), skipped, kept


def plan(since=SINCE, regions=None, write=True):
    import pyarrow.parquet as pq
    tv, tried, pull_info = load_pull()
    region_of = bar_repair.universe_regions()
    all_rows, summary = [], {}
    for name, path in STORES.items():
        fb = (pq.read_table(str(path), columns=["symbol", "date"])
              .group_by("symbol").aggregate([("date", "min")]).to_pandas())
        first_bar = pd.Series(pd.to_datetime(fb["date_min"]).dt.normalize().to_numpy(),
                              index=fb["symbol"])
        st = pq.read_table(str(path), filters=[("date", ">=", pd.Timestamp(since))]).to_pandas()
        st["date"] = pd.to_datetime(st["date"]).dt.normalize()
        syms = set(st["symbol"])
        if regions:
            syms = {s for s in syms if region_of(s) in regions}
        st = st[st["symbol"].isin(syms)]
        rows, skipped, kept = diff_store(st, tv[tv["symbol"].isin(syms)], since, first_bar,
                                         shifted={s for s in syms if region_of(s) in SHIFTED})
        for s in syms - tried:             # chunk not pulled yet (an incomplete --pull)
            skipped[s] = "not_pulled"
        rows.insert(0, "store", name)
        rows["region"] = rows["symbol"].map(region_of)
        all_rows.append(rows)
        regs = {}
        for s in syms:
            r = regs.setdefault(region_of(s), {"symbols": 0, "changed": 0, "insert": 0,
                                                "replace": 0, "delete": 0, "kept": 0,
                                                "skipped": {}})
            r["symbols"] += 1
            r["kept"] += kept.get(s, 0)
        for s, why in skipped.items():
            k = why.split(" ")[0]
            sk = regs[region_of(s)]["skipped"]
            sk[k] = sk.get(k, 0) + 1
        for reg, g in rows.groupby("region"):
            r = regs[reg]
            r["changed"] = int(g["symbol"].nunique())
            for a, n in g["action"].value_counts().items():
                r[a] = int(n)
            top = g.groupby("date").size().sort_values(ascending=False).head(8)
            r["top_dates"] = {str(d.date()): int(n) for d, n in top.items()}
        summary[name] = {"regions": dict(sorted(regs.items())),
                         "skipped_examples": dict(list(sorted(skipped.items()))[:40])}
    rows = pd.concat(all_rows, ignore_index=True)
    out = {"generated_at": dt.datetime.now().isoformat(timespec="seconds"), "since": since,
           "regions_filter": sorted(regions) if regions else None, "pull": pull_info,
           "tolerances": {"close": TOL_CLOSE, "high_low": TOL_HL, "volume": TOL_VOL,
                          "scale": TOL_SCALE, "min_common": MIN_COMMON},
           "totals": {a: int(n) for a, n in rows["action"].value_counts().items()},
           "symbols_changed": int(rows[["store", "symbol"]].drop_duplicates().shape[0]),
           "stores": summary}
    if write:
        PLAN_PATH.write_text(json.dumps(out, indent=1))
        rows.to_parquet(ROWS_PATH, index=False)
    return rows, out


def print_plan(rows, out):
    print(f"RESYNC PLAN since {out['since']} | pull {out['pull']['chunks']}/"
          f"{out['pull']['chunks_total']} chunks ({out['pull']['pulled'][0]} .. "
          f"{out['pull']['pulled'][1]}) | totals {out['totals']} | "
          f"symbols changed {out['symbols_changed']}")
    for name, s in out["stores"].items():
        print(f"[{name}]  region: changed/symbols  insert replace delete (kept store-only) "
              f"| skipped | top dates")
        for reg, r in s["regions"].items():
            print(f"  {reg:12s} {r['changed']:5d}/{r['symbols']:<5d} {r['insert']:6d} "
                  f"{r['replace']:7d} {r['delete']:6d} ({r['kept']}) | {r['skipped'] or '-'} | "
                  f"{', '.join(f'{d[5:]}:{n}' for d, n in r.get('top_dates', {}).items())}")


def apply(since=SINCE, regions=None):
    rows, out = plan(since, regions, write=True)
    print_plan(rows, out)
    report = {"applied_at": dt.datetime.now().isoformat(timespec="seconds"), "plan": out,
              "stores": {}}
    for name, path in STORES.items():
        r = rows[rows["store"] == name]
        if r.empty:
            continue
        fp = bar_repair._fingerprint(path)
        snap = bar_repair.snapshot(path, "preresync")
        df = pd.read_parquet(path)
        df["date"] = pd.to_datetime(df["date"])
        n0 = len(df)
        key = pd.MultiIndex.from_frame(df[["symbol", "date"]])
        df = df[~key.isin(pd.MultiIndex.from_frame(r[["symbol", "date"]]))]
        up = r[r["action"] != "delete"][COLS].copy()
        for c in COLS:
            up[c] = up[c].astype(df[c].dtype)
        df = pd.concat([df, up], ignore_index=True).sort_values(["symbol", "date"])
        if len(df) < FLOOR * n0:
            raise RuntimeError(f"{path.name}: refusing, {len(df):,} rows < {FLOOR:.0%} of {n0:,}")
        if bar_repair._fingerprint(path) != fp:
            raise RuntimeError(f"{path.name} changed while the resync ran -- nothing written, re-run")
        tmp = path.with_name(path.name + f".tmp-{os.getpid()}")
        df.to_parquet(tmp, index=False)
        os.replace(tmp, path)
        report["stores"][name] = {"rows_before": n0, "rows_after": int(len(df)),
                                  "actions": {a: int(n) for a, n in r["action"].value_counts().items()},
                                  "snapshot": str(snap)}
        print(f"APPLIED {name}: {n0:,} -> {len(df):,} rows; snapshot {snap.name}")
    REPORT_PATH.write_text(json.dumps(report, indent=1, default=str))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--pull", action="store_true", help="fetch TV history (resumable; long)")
    ap.add_argument("--since", default=SINCE)
    ap.add_argument("--regions", help="comma list of universe.csv regions (default: all)")
    ap.add_argument("--apply", action="store_true", help="OWNER-APPROVED ONLY: rewrite the stores")
    a = ap.parse_args()
    regions = set(a.regions.split(",")) if a.regions else None
    if a.pull:
        if not pull():
            return 3
    if a.apply:
        apply(a.since, regions)
    else:
        rows, out = plan(a.since, regions)
        print_plan(rows, out)
        print(f"dry run -- plan {PLAN_PATH.name}, rows {ROWS_PATH.name}; nothing written to the stores")
    return 0


if __name__ == "__main__":
    sys.exit(main())
