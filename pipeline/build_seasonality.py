#!/usr/bin/env python3
"""build_seasonality.py -- Macro > Seasonality data (lane season-data, 2026-10-23).

  --seed     pull 20000 daily bars for every index + FX symbol, upsert, then build.
  --append   nightly: pull the trailing ~40 bars (more after a long gap), upsert, then
             build. Never raises: prints WARN lines and exits 0 (run_close_refresh.sh).
  --build    build the web outputs from the store only (no network).
  --check    sanity report to stdout (no network): coverage, daily / USD start, biggest
             daily moves, gaps > 7 days, spike-and-revert prints, FX staleness, a
             cross-check against data/xasset_history.parquet, output sizes and contract.

Data: TradingView anonymous chart websocket only -- seed_xasset_history._raw_pull, at most
4 sockets with connection starts 0.5 s apart (tv_ws_history._StartThrottle). Bar dates
are exchange session dates (seed_xasset_history.bars_to_rows); an index bar is stored
only once session_clock.bar_is_final() says its session closed (close + 20 min feed delay
+ 15 min settle), an FX bar 24 h after it opened -- a still-open session is never stored.

Store    data/seasonality_history.parquet   [symbol, date, close]  final sessions only
Outputs  web/data/seasonality/index.json    every index: monthly returns / vol / drawdowns /
                                            from-today forward returns / finer-timing years,
                                            local and USD, plus the `ref` JS-parity block
         web/data/seasonality/d/<id>.json   daily closes (delta-encoded ints), lazy per index
Definitions live in pipeline/seasonality_stats.py; the universe in
pipeline/seasonality_universe.json. Run log: data/seasonality_runs.json (last 30 runs).
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402
import seasonality_stats as SS  # noqa: E402

UNIVERSE = Path(__file__).resolve().parent / "seasonality_universe.json"
STORE = config.DATA_DIR / "seasonality_history.parquet"
RUNS = config.DATA_DIR / "seasonality_runs.json"
XASSET = config.DATA_DIR / "xasset_history.parquet"
OUT_DIR = config.WEB_DATA_DIR / "seasonality"
OUT_INDEX = OUT_DIR / "index.json"
PACK_DIR = OUT_DIR / "d"

SEED_BARS = 20000
APPEND_BARS = 40
CONCURRENCY = 4
START_GAP_S = 0.5
RETRIES = 2                 # --seed; --append retries once
ATTEMPT_TIMEOUT_S = 150     # TV sometimes holds a series ~50 s before sending even 40 bars
WINDOW_YEARS = 30
INDEX_TARGET_KB = 400
PACK_TARGET_KB = 300
EURO_SWITCH = "1999-01-01"
COLUMNS = ["symbol", "date", "close"]

# India general-election years (Lok Sabha; 1951 = the 1951-52 election).
IN_ELECTION_YEARS = [1951, 1957, 1962, 1967, 1971, 1977, 1980, 1984, 1989, 1991, 1996, 1998,
                     1999, 2004, 2009, 2014, 2019, 2024]

INDEX_KEYS = ["id", "name", "short", "country", "cc", "flag", "region", "market", "sym", "ccy",
              "ret", "note"]


# ---------------------------------------------------------------- universe
def load_universe() -> list:
    return json.loads(UNIVERSE.read_text())


def fx_symbols(u: dict) -> list:
    out = []
    if u.get("fx"):
        out.append(u["fx"])
    if u.get("fx_legacy"):
        out.append(u["fx_legacy"]["sym"])
    return out


def all_symbols(uni: list) -> tuple[list, list]:
    """(index symbols, FX symbols), each de-duplicated in universe order."""
    idx = list(dict.fromkeys(u["sym"] for u in uni))
    fx = list(dict.fromkeys(s for u in uni for s in fx_symbols(u)))
    return idx, fx


# ------------------------------------------------------------------- store
def read_store(path: Path = STORE) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame({"symbol": pd.Series(dtype=str), "date": pd.Series(dtype="datetime64[ns]"),
                             "close": pd.Series(dtype=float)})
    df = pd.read_parquet(path, columns=COLUMNS)
    df["date"] = pd.to_datetime(df["date"])
    return df


def write_store(df: pd.DataFrame, path: Path = STORE) -> None:
    df = df[COLUMNS].sort_values(["symbol", "date"]).reset_index(drop=True)
    tmp = path.with_name(path.name + ".tmp")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, path)


def upsert(store: pd.DataFrame, fresh: pd.DataFrame) -> tuple[pd.DataFrame, list]:
    """Per symbol, the fresh pull replaces the stored window [first, last fresh date];
    stored sessions outside it are kept. Returns (merged store, notes)."""
    notes = []
    if fresh is None or fresh.empty:
        return store, notes
    parts = [store[~store.symbol.isin(fresh.symbol.unique())]]
    for sym, g in fresh.groupby("symbol", sort=False):
        g = g.sort_values("date").drop_duplicates("date", keep="last")[COLUMNS]
        old = store[store.symbol == sym]
        lo, hi = g.date.min(), g.date.max()
        win = old[(old.date >= lo) & (old.date <= hi)]
        gone = win[~win.date.isin(g.date)]
        if len(gone):
            ex = ", ".join(str(d.date()) for d in gone.date.head(3))
            notes.append(f"{sym}: {len(gone)} stored session(s) no longer served ({ex}) - removed")
        j = win.merge(g, on="date", suffixes=("_o", "_n"))
        rel = (j.close_n / j.close_o - 1.0).abs()
        if (rel > 0.005).any():
            k = rel.idxmax()
            notes.append(f"{sym}: {int((rel > 0.005).sum())} close(s) revised > 0.5% "
                         f"(largest {rel[k] * 100:.2f}% on {j.date[k].date()})")
        parts += [old[(old.date < lo) | (old.date > hi)], g]
    out = pd.concat(parts, ignore_index=True).sort_values(["symbol", "date"]).reset_index(drop=True)
    return out, notes


# -------------------------------------------------------------------- pull
def _now_utc() -> pd.Timestamp:
    return pd.Timestamp.now(tz="UTC").tz_localize(None)


def rows_from_bars(sym: str, bars: dict, kind: str, tz: str | None, fetched: pd.Timestamp,
                   now: dt.datetime | None = None) -> pd.DataFrame:
    """TV bars -> final [symbol, date, close] rows. Session dates and FX finality come from
    seed_xasset_history.bars_to_rows; an index bar is final per session_clock.bar_is_final."""
    import seed_xasset_history as SX
    import session_clock as SC
    meta = ({"session_rule": "ts+6h", "session_hours": 24} if kind == "fx"
            else {"session_rule": "exchange_local", "session_hours": 0})
    df = SX.bars_to_rows(sym, bars, meta, fetched)
    if df.empty:
        return pd.DataFrame(columns=COLUMNS)
    if kind != "fx":
        now = now or dt.datetime.now(dt.UTC)
        # a bar dated 3+ days before the UTC date is before "today" in every exchange zone,
        # hence final; only the last few bars need the exchange-clock test
        recent = (df.session_date >= pd.Timestamp(now.date()) - pd.Timedelta(days=3)).to_numpy()
        fin = np.ones(len(df), dtype=bool)
        for i in np.nonzero(recent)[0]:
            fin[i] = SC.bar_is_final(df.session_date.iloc[i].date(), tz, None, None, now)
        df["final"] = fin
    df = df[df.final.astype(bool) & df.close.notna() & (df.close > 0)]
    df = df.rename(columns={"session_date": "date"})[COLUMNS].copy()
    df["date"] = pd.to_datetime(df["date"])
    df["close"] = df["close"].astype(float)
    return df


async def _pull_all(jobs: list, concurrency: int, gap: float, retries: int) -> dict:
    import seed_xasset_history as SX
    T = SX._tv()
    sem = asyncio.Semaphore(concurrency)
    throttle = T._StartThrottle(gap)
    out = {}

    async def worker(sym, n):
        async with sem:
            bars, err, t0 = {}, None, time.time()
            for _ in range(retries + 1):
                await throttle.wait()
                try:
                    bars, err = await asyncio.wait_for(SX._raw_pull(sym, n), timeout=ATTEMPT_TIMEOUT_S)
                except Exception as e:  # noqa: BLE001 -- reported per symbol
                    bars, err = {}, f"{type(e).__name__}: {e}"[:160]
                if bars or (err or "").startswith("symbol_error"):
                    break
            out[sym] = (bars, err, _now_utc(), time.time() - t0)

    await asyncio.gather(*(worker(s, n) for s, n in jobs))
    return out


def pull(jobs: list, uni: list, concurrency: int = CONCURRENCY, retries: int = RETRIES) -> tuple[pd.DataFrame, dict]:
    """jobs = [(symbol, n_bars)]. Returns (final rows, {symbol: status})."""
    concurrency = max(1, min(int(concurrency), 4))
    tz = {u["sym"]: u.get("tz") for u in uni}
    res = asyncio.run(_pull_all(jobs, concurrency, START_GAP_S, retries))
    frames, status = [], {}
    for sym, n in jobs:
        bars, err, fetched, secs = res.get(sym, ({}, "not run", _now_utc(), 0.0))
        kind = "index" if sym in tz else "fx"
        df = rows_from_bars(sym, bars, kind, tz.get(sym), fetched) if bars else pd.DataFrame(columns=COLUMNS)
        status[sym] = {"bars": len(bars), "final": int(len(df)), "err": err, "secs": round(secs, 1),
                       "last": str(df.date.max().date()) if len(df) else None}
        if len(df):
            frames.append(df)
        flag = "OK  " if len(df) else "WARN"
        print(f"{flag} {sym:22s} {len(bars):6d} bars -> {len(df):6d} final"
              f"{'  last ' + status[sym]['last'] if status[sym]['last'] else ''}"
              f"{'  ' + str(err) if err else ''} ({secs:.1f}s)", flush=True)
    fresh = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLUMNS)
    return fresh, status


def append_jobs(store: pd.DataFrame, symbols: list, today: pd.Timestamp | None = None) -> list:
    """Trailing bars per symbol: 40, more after a long gap, full history when unseen."""
    today = today or pd.Timestamp.now().normalize()
    last = store.groupby("symbol").date.max().to_dict() if len(store) else {}
    jobs = []
    for s in symbols:
        if s not in last:
            jobs.append((s, SEED_BARS))
        else:
            gap = max(0, (today - last[s]).days)
            jobs.append((s, int(min(SEED_BARS, max(APPEND_BARS, gap * 0.75 + 20)))))
    return jobs


# ------------------------------------------------------------------- build
def _r(x, nd):
    if x is None:
        return None
    x = float(x)
    if not math.isfinite(x):
        return None
    v = round(x, nd)
    return 0.0 if v == 0 else v


def _rows(rows, nd):
    return [[_r(v, nd) for v in row] for row in rows]


def _vals(vals, nd):
    return [_r(v, nd) for v in vals]


def _ref_round(d):
    """describe() output for the ref block: mean/median/t 4 dp, hit 2 dp, p 6 dp."""
    out = [_r(d[0], 4), _r(d[1], 4), _r(d[2], 2), int(d[3]), _r(d[4], 4)]
    if len(d) >= 6:
        out.append(_r(d[5], 6))
    return out


def _compact(o):
    """Integral floats -> ints (smaller JSON, same JS number)."""
    if isinstance(o, float):
        return int(o) if o.is_integer() and abs(o) < 1e15 else o
    if isinstance(o, dict):
        return {k: _compact(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_compact(v) for v in o]
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.floating):
        return _compact(float(o))
    return o


def dumps(obj) -> str:
    return json.dumps(_compact(obj), separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _series(by_sym: dict, sym: str):
    g = by_sym.get(sym)
    if g is None or g.empty:
        return np.array([], dtype="datetime64[D]"), np.array([], dtype=float)
    g = g.sort_values("date").drop_duplicates("date", keep="last")
    return g.date.values.astype("datetime64[D]"), g.close.values.astype(float)


def fx_series(u: dict, by_sym: dict):
    """(dates, USD-per-unit or LOCAL-per-USD closes as quoted by u['fx'], splice note)."""
    fd, fc = _series(by_sym, u["fx"])
    leg = u.get("fx_legacy")
    if not leg:
        return fd, fc, None
    ld, lc = _series(by_sym, leg["sym"])
    if len(ld) == 0:
        return fd, fc, f"legacy {leg['sym']} missing: USD view before 1999 uses TV's synthetic EURUSD"
    d, c = SS.splice_legacy(fd, fc, ld, lc, float(leg["per_eur"]), EURO_SWITCH)
    return d, c, f"{leg['sym']} at {leg['per_eur']} before {EURO_SWITCH}"


def build(store: pd.DataFrame | None = None, write: bool = True, verbose: bool = True) -> dict:
    """Build index.json + packs from the store. Returns {"index": obj, "packs": {...}, "diag": {...}}."""
    t0 = time.time()
    uni = load_universe()
    store = read_store() if store is None else store
    by_sym = {s: g for s, g in store.groupby("symbol")}
    lasts = [by_sym[u["sym"]].date.max() for u in uni if u["sym"] in by_sym]
    if not lasts:
        raise SystemExit("ERROR: store has no index history -- run --seed first")
    as_of = max(lasts)
    cur_year, cur_month = as_of.year, as_of.month
    lfy = cur_year - 1
    window = [cur_year - WINDOW_YEARS, lfy]
    entries, packs, ref, dropped, diag = [], {}, {}, [], {}

    for u in uni:
        d_raw, c_raw = _series(by_sym, u["sym"])
        d_all, c_all, _ = SS.drop_flat_fillers(d_raw, c_raw)
        bad = np.isin(d_all, SS.as_dates(u.get("drop_dates", [])))   # documented misprints
        bad_d = d_all[bad]
        d_all, c_all = d_all[~bad], c_all[~bad]
        y0 = SS.start_year(d_all, lfy, int(u.get("min_sessions", SS.MIN_SESSIONS))) if len(d_all) else None
        if y0 is not None:
            y0 = max(y0, int(u.get("min_year", 0)))
        full_years = (lfy - y0 + 1) if y0 is not None else 0
        if y0 is None or full_years < SS.MIN_FULL_YEARS:
            first = str(d_all[0]) if len(d_all) else None
            why = (f"TradingView serves {full_years} full daily years (from {first}); needs {SS.MIN_FULL_YEARS}"
                   if len(d_all) else "no history in the store")
            dropped.append({"id": u["id"], "name": u["name"], "sym": u["sym"], "why": why})
            continue
        keep = d_all >= np.datetime64(f"{y0:04d}-01-01")
        dates, raw = d_all[keep], c_all[keep]
        s = SS.pack_scale(raw)
        q = SS.quantize(raw, s)
        cq = q / s
        last_month_complete = (int(dates[-1].astype("datetime64[M]").astype(int))
                               < SS.mkey(cur_year, cur_month))
        anchor = SS.anchor_of(dates)
        m = SS.monthly_returns(dates, cq, y0, cur_year, cur_month)
        f5, f5r = SS.first_five_by_year(dates, cq, y0, lfy)
        e = {k: u.get(k) for k in INDEX_KEYS}
        e.update({
            "daily_start": str(dates[0]), "last": str(dates[-1]), "usd_start": None, "y0": y0,
            "m": _rows(m, 2), "mu": None, "cur_partial_month": cur_month,
            "v": _rows(SS.monthly_vol(dates, cq, y0, cur_year, cur_month), 1),
            "ydd": _vals(SS.year_drawdowns(dates, cq, y0, cur_year), 2), "yddu": None,
            "anchor": f"{anchor[0]:02d}-{anchor[1]:02d}",
            "fwd": _rows(SS.forward_returns(dates, cq, anchor, y0, lfy), 2), "fwdu": None,
            "tom": _vals(SS.tom_by_year(dates, cq, y0, lfy, last_month_complete), 3),
            "santa": _vals(SS.santa_by_year(dates, cq, y0, lfy), 2),
            "f5": _vals(f5, 2), "f5r": _vals(f5r, 2),
            "mon": _vals(SS.monday_by_year(dates, cq, y0, lfy), 3),
            "ph": _vals(SS.preholiday_by_year(dates, cq, y0, lfy), 3),
            "ytd": _r(SS.ytd_return(dates, cq, cur_year), 2), "ytdu": None,
            "pack": f"d/{u['id']}.json"})
        pack = {"id": u["id"], "t0": str(dates[0]), "dt": SS.day_gaps(dates), "s": s,
                "c": SS.delta_encode(q), "iu": None, "su": None, "cu": None}
        y0d = np.datetime64(f"{y0:04d}-01-01")
        dg = {"sym": u["sym"], "n": int(len(dates)), "first_raw": str(d_raw[0]), "y0": y0,
              "misprints": int((bad_d >= y0d).sum()),
              "fillers": int((d_raw >= y0d).sum() - len(dates) - (bad_d >= y0d).sum()),
              "scale": s,
              "fx_note": None, "fx_start": None, "stale_max": None}
        if u.get("fx"):
            fd, fc, note = fx_series(u, by_sym)
            dg["fx_note"] = note
            fy = SS.first_daily_year(fd, lfy) if len(fd) else None
            iu = None
            if fy is not None:
                fx_start = fd[np.searchsorted(fd, np.datetime64(f"{fy:04d}-01-01"))]
                dg["fx_start"] = str(fx_start)
                iu, usd, stale = SS.usd_closes(dates, raw, fd, fc, bool(u["fx_inv"]), fx_start)
            if iu is None:
                print(f"WARN {u['id']}: no usable FX history for {u['fx']} -- USD view omitted")
            else:
                su = SS.pack_scale(usd)
                qu = SS.quantize(usd, su)
                cu, du = qu / su, dates[iu:]
                dg["stale_max"] = int(stale.max()) if len(stale) else None
                dg["stale_dates"] = [str(du[i]) for i in np.argsort(-stale)[:3]] if len(stale) else []
                e.update({"usd_start": str(du[0]),
                          "mu": _rows(SS.monthly_returns(du, cu, y0, cur_year, cur_month), 2),
                          "yddu": _vals(SS.year_drawdowns(du, cu, y0, cur_year), 2),
                          "fwdu": _rows(SS.forward_returns(du, cu, anchor, y0, lfy), 2),
                          "ytdu": _r(SS.ytd_return(du, cu, cur_year), 2)})
                pack.update({"iu": iu, "su": su, "cu": SS.delta_encode(qu)})
        entries.append(e)
        packs[u["id"]] = pack
        ref[u["id"]] = {k: ([_ref_round(x) for x in v] if k in ("month", "mex") else _ref_round(v))
                        for k, v in SS.ref_block(e["m"], y0, window).items()}
        diag[u["id"]] = dg

    index = {"schema": 1, "as_of": str(as_of.date()),
             "built_utc": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "cur_year": cur_year, "last_full_year": lfy, "full_cap_year": SS.FULL_CAP_YEAR,
             "horizons": SS.HORIZONS, "in_election_years": IN_ELECTION_YEARS,
             "indexes": entries, "dropped": dropped,
             "ref": {"window": window, "ccy": "local", "by": ref}}
    out = {"index": index, "packs": packs, "diag": diag, "sizes": {}}
    if write:   # packs first, index.json last: the index is the commit point
        for pid, p in packs.items():
            ptxt = dumps(p)
            write_text_atomic(PACK_DIR / f"{pid}.json", ptxt)
            out["sizes"][f"d/{pid}.json"] = len(ptxt.encode())
        text = dumps(index)
        write_text_atomic(OUT_INDEX, text)
        out["sizes"]["index.json"] = len(text.encode())
    if verbose:
        kb = out["sizes"].get("index.json", 0) / 1024
        pk = max((v for k, v in out["sizes"].items() if k.startswith("d/")), default=0) / 1024
        print(f"build: as_of {index['as_of']} cur_year {cur_year} | {len(entries)} indexes kept, "
              f"{len(dropped)} dropped {[d['id'] for d in dropped]} | index.json {kb:.0f} KB, "
              f"largest pack {pk:.0f} KB | {time.time() - t0:.1f}s")
    return out


# ----------------------------------------------------------------- run log
def log_run(entry: dict) -> None:
    try:
        runs = json.loads(RUNS.read_text()) if RUNS.exists() else []
    except Exception:  # noqa: BLE001
        runs = []
    runs = (runs + [entry])[-30:]
    write_text_atomic(RUNS, json.dumps(runs, indent=1, default=str))


# ----------------------------------------------------------------- commands
def cmd_pull(mode: str) -> int:
    t0 = time.time()
    uni = load_universe()
    idx_syms, fx_syms = all_symbols(uni)
    symbols = idx_syms + fx_syms
    store = read_store()
    jobs = [(s, SEED_BARS) for s in symbols] if mode == "seed" else append_jobs(store, symbols)
    print(f"{mode}: {len(jobs)} symbols, <= {CONCURRENCY} sockets, max bars {max(n for _, n in jobs)}", flush=True)
    fresh, status = pull(jobs, uni, retries=RETRIES if mode == "seed" else 1)
    merged, notes = upsert(store, fresh)
    for n in notes:
        print("NOTE " + n)
    if len(fresh):
        write_store(merged)
    failed = [s for s, st in status.items() if not st["final"]]
    if failed:
        print(f"WARN {len(failed)} symbol(s) returned no final bars: {failed}")
    res = build(merged)
    sizes = res["sizes"]
    log_run({"mode": mode, "start_utc": str(_now_utc()), "secs": round(time.time() - t0, 1),
             "symbols": len(jobs), "ok": len(jobs) - len(failed), "failed": failed,
             "rows_in": int(len(fresh)), "store_rows": int(len(merged)), "notes": notes[:20],
             "as_of": res["index"]["as_of"], "kept": len(res["index"]["indexes"]),
             "dropped": [d["id"] for d in res["index"]["dropped"]],
             "index_kb": round(sizes.get("index.json", 0) / 1024, 1)})
    print(f"{mode} done in {time.time() - t0:.1f}s: store {len(merged)} rows, {len(failed)} failed")
    return 0


def _top_moves(dates, closes, k=3):
    r = SS.session_returns(closes)
    o = np.argsort(-np.nan_to_num(np.abs(r), nan=-1))[:k]
    return [f"{r[i] * 100:+.1f}% {dates[i]}" for i in o if not np.isnan(r[i])]


def _spikes(dates, closes, thr=0.08, back=0.02):
    """Spike-and-revert prints: |r_t| > thr, |r_t+1| > thr, opposite signs, and c_t+1 within
    `back` of c_t-1 -- the signature of a single bad close."""
    c = np.asarray(closes, dtype=float)
    out = []
    for i in range(1, len(c) - 1):
        a, b = c[i] / c[i - 1] - 1, c[i + 1] / c[i] - 1
        if abs(a) > thr and abs(b) > thr and a * b < 0 and abs(c[i + 1] / c[i - 1] - 1) < back:
            out.append(f"{dates[i]} ({a * 100:+.1f}%/{b * 100:+.1f}%)")
    return out


def _gaps(dates, days=7):
    d = SS.as_dates(dates).astype(np.int64)
    g = np.diff(d)
    o = np.nonzero(g > days)[0]
    return [f"{SS.as_dates(dates)[i]}+{int(g[i])}d" for i in o]


def validate_index(obj: dict) -> list:
    """Contract problems in an index.json object (empty list = OK)."""
    errs = []
    for k in ("schema", "as_of", "built_utc", "cur_year", "last_full_year", "full_cap_year", "horizons",
              "in_election_years", "indexes", "ref"):
        if k not in obj:
            errs.append(f"top-level key missing: {k}")
    cy, lfy = obj.get("cur_year"), obj.get("last_full_year")
    for e in obj.get("indexes", []):
        i = e.get("id")
        for k in INDEX_KEYS + ["daily_start", "last", "usd_start", "y0", "m", "mu", "cur_partial_month", "v",
                               "ydd", "yddu", "anchor", "fwd", "fwdu", "tom", "santa", "f5", "f5r", "mon",
                               "ph", "ytd", "ytdu", "pack"]:
            if k not in e:
                errs.append(f"{i}: key missing {k}")
        y0 = e.get("y0")
        if y0 is None:
            continue
        ny, nf = cy - y0 + 1, lfy - y0 + 1
        for k, nrow, w in (("m", ny, 12), ("mu", ny, 12), ("v", ny, 12), ("fwd", nf, 6), ("fwdu", nf, 6)):
            rows = e.get(k)
            if rows is None and k in ("mu", "fwdu"):
                continue
            if rows is None or len(rows) != nrow or any(len(r) != w for r in rows):
                errs.append(f"{i}: {k} shape != {nrow}x{w}")
        for k, nrow in (("ydd", ny), ("yddu", ny), ("tom", nf), ("santa", nf), ("f5", nf), ("f5r", nf),
                        ("mon", nf), ("ph", nf)):
            v = e.get(k)
            if v is None and k == "yddu":
                continue
            if v is None or len(v) != nrow:
                errs.append(f"{i}: {k} length != {nrow}")
        if (e.get("mu") is None) != (e.get("usd_start") is None):
            errs.append(f"{i}: mu / usd_start disagree")
        if i not in obj.get("ref", {}).get("by", {}):
            errs.append(f"{i}: missing from ref.by")
    return errs


def cmd_check() -> int:
    uni = load_universe()
    store = read_store()
    if store.empty:
        print("ERROR: store missing or empty -- run --seed")
        return 1
    res = build(store, write=False, verbose=False)
    index = res["index"]
    by_sym = {s: g for s, g in store.groupby("symbol")}
    print(f"SEASONALITY CHECK  as_of {index['as_of']}  cur_year {index['cur_year']}  "
          f"store {len(store)} rows / {store.symbol.nunique()} symbols "
          f"({STORE.stat().st_size / 1e6:.1f} MB)")
    print(f"{'id':10s} {'sym':15s} {'sess':>5s} {'raw from':10s} {'daily':10s} {'last':10s} "
          f"{'usd from':10s} stale fill  biggest daily moves | gaps>7d | spike-revert")
    asof = pd.Timestamp(index["as_of"])
    for e in index["indexes"]:
        dg = res["diag"][e["id"]]
        d, c = _series(by_sym, e["sym"])
        d, c, _ = SS.drop_flat_fillers(d, c)
        u = next(x for x in uni if x["id"] == e["id"])
        ok = ~np.isin(d, SS.as_dates(u.get("drop_dates", [])))
        keep = ok & (d >= np.datetime64(e["daily_start"]))
        d, c = d[keep], c[keep]
        lag = (asof - pd.Timestamp(e["last"])).days
        gaps = _gaps(d)
        spikes = _spikes(d, c)
        print(f"{e['id']:10s} {e['sym']:15s} {len(d):5d} {dg['first_raw']:10s} {e['daily_start']:10s} "
              f"{e['last']:10s}{'!' if lag > 4 else ' '}{str(e['usd_start'] or '-'):10s} "
              f"{str(dg['stale_max'] if dg['stale_max'] is not None else '-'):>4s}d {dg['fillers']:4d}"
              f"{'+' + str(dg['misprints']) if dg['misprints'] else '  '}  "
              f"{', '.join(_top_moves(d, c))} | {len(gaps)}{' ' + ' '.join(gaps[:3]) if gaps else ''} | "
              f"{len(spikes)}{' ' + ' '.join(spikes[:2]) if spikes else ''}")
    for dpd in index["dropped"]:
        print(f"DROPPED {dpd['id']:8s} {dpd['sym']:12s} {dpd['why']}")
    print("FX series (raw store):")
    _, fx_syms = all_symbols(uni)
    lfy = index["last_full_year"]
    for s in fx_syms:
        d, c = _series(by_sym, s)
        if len(d) == 0:
            print(f"  {s:18s} MISSING")
            continue
        fy = SS.first_daily_year(d, lfy)
        print(f"  {s:18s} {len(d):6d} {d[0]}..{d[-1]} daily from {fy}  biggest {', '.join(_top_moves(d, c, 2))}")
    for e in index["indexes"]:
        if res["diag"][e["id"]]["fx_note"]:
            print(f"  splice {e['id']:8s} {res['diag'][e['id']]['fx_note']}")
    print("Cross-check vs data/xasset_history.parquet (final rows, same dates):")
    if XASSET.exists():
        syms = list(by_sym)
        x = pd.read_parquet(XASSET, columns=["symbol", "session_date", "close", "final"],
                            filters=[("symbol", "in", syms)])
        x = x[x.final.astype(bool)].rename(columns={"session_date": "date"})
        j = store.merge(x[["symbol", "date", "close"]], on=["symbol", "date"], suffixes=("", "_x"))
        bad = 0
        for s, g in j.groupby("symbol"):
            rel = (g.close / g.close_x - 1).abs()
            flag = "OK " if rel.max() <= 1e-4 else "BAD"
            bad += flag == "BAD"
            print(f"  {flag} {s:18s} overlap {len(g):5d}  max diff {rel.max() * 100:.5f}%"
                  f"{'' if flag == 'OK ' else ' on ' + str(g.date[rel.idxmax()].date())}")
        print(f"  {j.symbol.nunique()} symbols compared, {bad} over 0.01%")
    else:
        print("  xasset_history.parquet not found")
    print("Outputs:")
    if OUT_INDEX.exists():
        obj = json.loads(OUT_INDEX.read_text())
        errs = validate_index(obj)
        kb = OUT_INDEX.stat().st_size / 1024
        print(f"  index.json {kb:.0f} KB (target {INDEX_TARGET_KB}) built {obj.get('built_utc')} "
              f"as_of {obj.get('as_of')} -- contract {'OK' if not errs else 'PROBLEMS: ' + '; '.join(errs[:5])}")
        sizes = sorted(((p.stat().st_size / 1024, p.name) for p in PACK_DIR.glob("*.json")), reverse=True)
        over = [f"{n} {s:.0f} KB" for s, n in sizes if s > PACK_TARGET_KB]
        print(f"  packs: {len(sizes)} files, largest {sizes[0][1]} {sizes[0][0]:.0f} KB (target {PACK_TARGET_KB})"
              f"{' OVER: ' + ', '.join(over) if over else ''}")
        stale = sorted({p.stem for p in PACK_DIR.glob('*.json')} - {e['id'] for e in obj['indexes']})
        if stale:
            print(f"  stale packs (no longer in index.json): {stale}")
    else:
        print("  index.json not built yet")
    if RUNS.exists():
        last = json.loads(RUNS.read_text())[-1]
        print(f"Last run: {last.get('mode')} {last.get('start_utc')} {last.get('secs')}s "
              f"ok {last.get('ok')}/{last.get('symbols')} failed {last.get('failed')}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--seed", action="store_true")
    g.add_argument("--append", action="store_true")
    g.add_argument("--build", action="store_true")
    g.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    if a.seed:
        return cmd_pull("seed")
    if a.append:
        try:
            return cmd_pull("append")
        except Exception as e:  # noqa: BLE001 -- nightly-safe
            print(f"WARN build_seasonality --append failed: {type(e).__name__}: {e}")
            return 0
    if a.build:
        build()
        return 0
    return cmd_check()


if __name__ == "__main__":
    sys.exit(main())
