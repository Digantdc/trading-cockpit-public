#!/usr/bin/env python3
"""Repair stale, holed and split-broken daily series in data/ohlcv.parquet from
TradingView's split-adjusted chart history (2026-09-25).

WHY THIS EXISTS. fetch_today_tv.py's 25% guard compared each night's bar with
the LAST stored close. One skipped bar froze that reference, so a stock that
held a >25% move (earnings gap, M&A pop) or split was skipped every night after,
and a series that drifted back inside the band resumed with a hole (MRVI
08-19..09-08, ANF 08-26..09-14). The tv_symbol_map cache never re-checks an
entry, so listing moves (AMEX:TRT -> NASDAQ:TRT) and renames (EQR -> VMRK)
went silent, and universe.csv is append-only, so delisted names stay forever.
On 2026-09-25: 82 US names more than 7 days stale -- 47 real moves, 13 splits
(MNST, APH 2:1; BYND 1:30), 22 renamed/delisted/moved -- 86 more abroad, and
IBM, HTZ, BE, QBTS, WPP among 228 US names with interior holes. Nothing said
so: only the first 15 skips were printed, meta.json failed_symbols is a legacy
field no current fetcher writes, and both coverage gates count sessions in
aggregate (2% of names never trips a 90% floor).

WHAT IT DOES. For each candidate it pulls TV's split-adjusted daily history
and compares it with the store over their last common dates:
  consistent  store == TV (median ratio within 2%, flat) -> 'fill': insert the
              sessions the store lacks, never before its first bar and never
              over an existing row
  rescaled    store == k x TV with k constant (split, reverse split, spin-off
              adjustment) -> 'reseed': replace the symbol's rows with TV's full
              history; the factor goes to data/run_state/split_events.json so
              stores of persisted prices (Model Hub entry_close) can follow
  mismatch    ratio not constant, or too few common dates -> nothing, reported
  no_history  TV returns no bars -> probe the other US exchanges ('remap' when
              a candidate's history matches the store), else resolve the old
              ticker: 'invalid symbol' = delisted, another pro_name = renamed
              (a successor already in the store with a short history is
              re-seeded, since TV carries the predecessor's bars under it)

A dry run (the default) writes the plan to data/run_state/bar_repair_plan.json
and touches nothing else. --apply re-reads the store, refuses if it changed
since the plan was built, clones it to data/ohlcv.parquet.bak_<date>_prebarrepair
(APFS clone: instant, no extra space until the store is rewritten), writes
through a temp file and an atomic rename, and records everything in
data/run_state/bar_repair_report.json. Roll back by moving the .bak over the
store. After a successful write it deletes all but the KEEP_SNAPSHOTS (2)
newest date-stamped backups of the store: every nightly close rewrites the
store, so each clone soon holds a full ~0.8 GB copy (2026-12-04: 8 backups
had piled up to 5.3 GB).

  python3 pipeline/bar_repair.py                       # dry run, all regions
  python3 pipeline/bar_repair.py --symbols MNST,APH    # dry run, two names
  python3 pipeline/bar_repair.py --apply               # owner-approved runs only
"""
import argparse
import asyncio
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import session_clock
import tv_map
import tv_source
import tv_ws_history
from qa_stale_series import region_sessions   # one definition of a region session

TOL_LEVEL = 0.02        # |median(store/TV) - 1| within this = same price scale
TOL_PRINT = 0.005       # a date this far off the median ratio is a bad print
MAX_BAD = 3             # bad prints tolerated (and replaced) among OVERLAP dates
TOL_BAR = 0.02          # tonight's scanner close vs TV history's close, same date
MIN_COMMON = 3          # agreeing common dates needed before judging an overlap
OVERLAP = 10            # common dates compared (the latest ones before the gap)
HOLE_WINDOW = 80        # sessions searched for interior holes
SHORT_HISTORY = 250     # a successor with fewer bars than this gets re-seeded
RESEED_BARS = 2600      # ~10y, the depth seed_history.py pulls
MAX_FILL_BARS = 320     # pull depth for fills (covers a HOLE_WINDOW gap + overlap)
STALE_SESSIONS = 1      # a symbol this many region sessions behind is a candidate
FLOOR = 0.99            # an applied store keeps at least this share of its rows
CONCURRENCY = 4         # the anonymous socket drops sessions above 4 (seed_history)

RUN_STATE = config.DATA_DIR / "run_state"
PLAN_PATH = RUN_STATE / "bar_repair_plan.json"
REPORT_PATH = RUN_STATE / "bar_repair_report.json"
SPLITS_PATH = RUN_STATE / "split_events.json"
STATUS_PATH = RUN_STATE / "symbol_status.json"
COLS = ["symbol", "date", "open", "high", "low", "close", "volume"]


# ---------------------------------------------------------------- pure logic
def overlap(store_close, tv_close, upto=None, k=OVERLAP):
    """(median store/TV ratio, n common dates, bad-print dates) over the last
    `k` common dates on or before `upto`. A date whose ratio sits more than
    TOL_PRINT off the median is a bad print: a partial intraday bar the guard
    then stopped the final bar from replacing (PURR 08-19: stored 7.045, TV's
    final 9.39; every earlier date identical). (None, 0, []) when nothing is
    shared."""
    common = store_close.index.intersection(tv_close.index)
    if upto is not None:
        common = common[common <= upto]
    common = common.sort_values()[-k:]
    r = pd.Series(store_close.reindex(common).to_numpy(float)
                  / tv_close.reindex(common).to_numpy(float), index=common)
    r = r[np.isfinite(r) & (r > 0)]
    if not len(r):
        return None, 0, []
    m = float(r.median())
    bad = list(r.index[(r / m - 1).abs() > TOL_PRINT])
    return m, int(len(r)), bad


def classify(store_close, tv_close, upto=None):
    """('consistent' | 'rescaled' | 'mismatch' | 'no_history', ratio, n_common,
    bad-print dates). Up to MAX_BAD of the compared dates may be bad prints;
    the rest must agree on one ratio within TOL_PRINT."""
    if tv_close is None or len(tv_close) == 0:
        return "no_history", None, 0, []
    ratio, n, bad = overlap(store_close, tv_close, upto)
    if n - len(bad) < MIN_COMMON or len(bad) > MAX_BAD:
        return "mismatch", ratio, n, bad
    if abs(ratio - 1) <= TOL_LEVEL:
        return "consistent", ratio, n, bad
    return "rescaled", ratio, n, bad


def missing_rows(store_dates, tv_hist):
    """TV rows (date-indexed frame) on dates the store lacks, never before the
    store's first bar: this fills gaps, it does not extend history backwards."""
    store_dates = pd.DatetimeIndex(store_dates)
    keep = ~tv_hist.index.isin(store_dates)
    if len(store_dates):
        keep &= tv_hist.index >= store_dates.min()
    return tv_hist[keep]


def find_candidates(bars, region_of, sessions, hole_regions=("US",),
                    stale_after=STALE_SESSIONS, hole_window=HOLE_WINDOW):
    """{symbol: {"region", "last", "behind", "holes"}} for every symbol that is
    `stale_after`+ sessions behind its region's latest session, or (in
    `hole_regions`) misses a session inside the trailing `hole_window`."""
    last = bars.groupby("symbol")["date"].max()
    reg = {s: region_of(s) for s in last.index}
    holes = {}
    hb = bars[bars["symbol"].map(reg).isin(hole_regions)]
    for sym, d in hb.groupby("symbol")["date"]:
        win = sessions.get(reg[sym])
        if win is None or not len(win):
            continue
        win = win[-hole_window:]
        have = pd.DatetimeIndex(d.unique())
        span = win[(win >= have.min()) & (win <= have.max())]
        miss = span.difference(have)
        if len(miss):
            holes[sym] = [str(x.date()) for x in miss]
    out = {}
    for sym, lst in last.items():
        cal = sessions.get(reg[sym])
        if cal is None or not len(cal):
            continue
        behind = int(len(cal) - cal.searchsorted(lst, side="right"))
        if behind >= stale_after or sym in holes:
            out[sym] = {"region": reg[sym], "last": str(lst.date()),
                        "behind": behind, "holes": holes.get(sym, [])}
    return out


def verify_trips(trips, store_df, tv_by_sym, pull=None):
    """Nightly check of the bars fetch_today_tv's 25% guard stopped.

    trips: {symbol: bar-dict with "date" and "close"}. Returns {symbol: rec}
    with rec["verdict"] one of
      real_move   TV's split-adjusted history matches the store, has no session
                  between the stored last bar and tonight's, and agrees with
                  tonight's close -> the bar is genuine: write it
      behind      matches, but the store is missing rec["gap"] sessions first
                  (rec["rows"] holds them; bar_repair fills them)
      bad_print   matches, but a recent stored bar is a partial print TV's
                  final bar contradicts (bar_repair replaces it)
      rescaled    store = k x TV: a split since the last bar (bar_repair reseeds)
      mismatch / no_history / bar_mismatch -> keep skipping; reported
    """
    pull = pull or tv_ws_history.pull_daily
    syms = [s for s in trips if s in tv_by_sym]
    if not syms:
        return {}
    sub = store_df[store_df["symbol"].isin(syms)]
    hist = pull([tv_by_sym[s] for s in syms], n_bars=60,
                concurrency=CONCURRENCY, gap=0.15)
    tv_groups = ({k: g.set_index("date").sort_index() for k, g in hist.groupby("symbol")}
                 if hist is not None and not hist.empty else {})
    out = {}
    for s in syms:
        st = sub[sub["symbol"] == s].set_index("date").sort_index()
        h = tv_groups.get(tv_by_sym[s])
        if st.empty:
            continue
        # judge the history the new bar FOLLOWS: when tonight's final bar replaces
        # a same-day partial (a run during the session wrote it -- how PURR's
        # 7.045 stuck on 08-19), that partial is the bar being replaced, not a
        # bad print in the way
        bar_date = pd.Timestamp(trips[s]["date"])
        prior = st.index[st.index < bar_date]
        if not len(prior):
            continue
        last = prior.max()
        kind, ratio, n, bad = classify(st["close"], None if h is None else h["close"], upto=last)
        rec = {"verdict": kind, "ratio": ratio, "n_common": n, "gap": None, "rows": None,
               "bad_prints": [str(d.date()) for d in bad]}
        if kind == "consistent":
            between = h.index[(h.index > last) & (h.index < bar_date)]
            rec["gap"] = int(len(between))
            if bar_date in h.index and abs(h.loc[bar_date, "close"] / trips[s]["close"] - 1) > TOL_BAR:
                rec["verdict"] = "bar_mismatch"
            elif bad:
                rec["verdict"] = "bad_print"
            elif len(between):
                rec["verdict"] = "behind"
                rec["rows"] = h.loc[between]
            else:
                rec["verdict"] = "real_move"
        out[s] = rec
    return out


# ------------------------------------------------------------- TV plumbing
async def _resolve_one(ticker):
    """Chart-websocket resolve of one ticker: {"pro_name", "description"} or
    {"error": ...} ('invalid symbol' = delisted on TV)."""
    import websockets
    async with websockets.connect(tv_ws_history.WS, ssl=tv_ws_history.CTX,
                                  origin="https://www.tradingview.com",
                                  max_size=2**24) as ws:
        cs = tv_ws_history._rid("cs_")
        await ws.send(tv_ws_history._enc("set_auth_token", ["unauthorized_user_token"]))
        await ws.send(tv_ws_history._enc("chart_create_session", [cs, ""]))
        await ws.send(tv_ws_history._enc("resolve_symbol", [cs, "sds_sym_1",
            "={\"adjustment\":\"splits\",\"symbol\":\"" + ticker + "\"}"]))
        buf = ""
        while True:
            msg = await asyncio.wait_for(ws.recv(), timeout=12)
            buf += msg if isinstance(msg, str) else msg.decode()
            for m in re.findall(r"~m~\d+~m~(\{.*?\})(?=~m~|$)", buf):
                try:
                    d = json.loads(m)
                except ValueError:
                    continue
                if d.get("m") == "symbol_resolved":
                    info = d["p"][2]
                    return {"pro_name": info.get("pro_name"),
                            "description": info.get("description")}
                if d.get("m") == "symbol_error":
                    return {"error": " ".join(map(str, d["p"][2:]))}
            buf = buf[-10000:]


def resolve_tickers(tickers, concurrency=CONCURRENCY):
    """{ticker: resolve-dict}; a transport failure is recorded, never raised."""
    async def run():
        sem = asyncio.Semaphore(concurrency)

        async def one(t):
            async with sem:
                try:
                    return t, await _resolve_one(t)
                except Exception as e:  # noqa: BLE001 -- recorded per ticker
                    return t, {"exc": f"{type(e).__name__}: {e}"[:120]}
        return dict(await asyncio.gather(*(one(t) for t in tickers)))
    return asyncio.run(run()) if tickers else {}


def probe_exchanges(symbols):
    """{symbol: tv_ticker} for US symbols whose ticker answers the scanner on
    some exchange today (a listing move leaves the cached one silent)."""
    cands = {s: tv_map.candidates(s) for s in symbols if "." not in s}
    flat = sorted({t for lst in cands.values() for t in lst})
    live = {}
    for i in range(0, len(flat), 400):
        live.update(tv_source.scan(flat[i:i + 400], columns=("name", "close", "time")))
        time.sleep(0.5)
    return {s: next(t for t in lst if t in live)
            for s, lst in cands.items() if any(t in live for t in lst)}


def _pull(tickers, n_bars, pull):
    df = pull(list(tickers), n_bars=n_bars, concurrency=CONCURRENCY, gap=0.15)
    if pull is tv_ws_history.pull_daily:   # never fill from a session still trading
        df, _ = session_clock.drop_live(df, session_clock.live_bars(list(tickers)))
    if df is None or df.empty:
        return {}
    df["date"] = pd.to_datetime(df["date"])
    return {k: g.set_index("date").sort_index() for k, g in df.groupby("symbol")}


# ------------------------------------------------------------------ planner
def load_store(path, symbols=None):
    import pyarrow.parquet as pq
    filters = [("symbol", "in", sorted(symbols))] if symbols else None
    df = pq.read_table(str(path), filters=filters).to_pandas()
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    return df


def universe_regions():
    """symbol -> universe.csv region ('US', 'Japan', ...); the store's few
    non-universe keys fall back to their suffix."""
    uni = pd.read_csv(config.UNIVERSE_CSV, dtype=str, usecols=["symbol", "region"])
    reg = dict(zip(uni["symbol"], uni["region"]))

    def region_of(sym):
        return reg.get(sym) or ("US" if "." not in sym and not sym.startswith("^")
                                else sym.rsplit(".", 1)[-1])
    return region_of


def _judge(rec, st, h):
    """Fill in class/action/rows for a symbol whose TV history `h` is trusted
    to be the same listing (cached ticker answering, or a verified move)."""
    kind, ratio, n, bad = classify(st["close"], None if h is None else h["close"],
                                   upto=st.index.max())
    rec.update({"class": kind, "ratio": ratio, "n_common": n,
                "bad_prints": [str(d.date()) for d in bad]})
    if kind == "consistent":
        rows = pd.concat([missing_rows(st.index, h), h.loc[bad]]).sort_index()
        rec.update(action="fill" if len(rows) else "none", rows=rows, n_fix=len(bad),
                   note=(f"replaces {len(bad)} bad print(s) TV's final bars contradict"
                         if bad else "") if len(rows) else
                   "TV has no bar for the missing sessions (no trades or a suspension)")
    elif kind == "rescaled":
        rec.update(action="reseed", note=f"store = {ratio:.4g} x TV: split or "
                   f"adjustment since {st.index.max().date()}")
    else:
        rec.update(action="none", note=f"store and TV disagree (ratio {ratio}, {n} common "
                   f"dates): wrong mapping or bad prints -- inspect")
    return rec


def build_plan(candidates, store, tv_by_sym, pull=None, resolve=None, probe=None,
               scanner_missing=(), counts=None, sym_by_tv=None):
    """Plan per candidate symbol (see the module docstring for the actions).
    Pure apart from the injected `pull`/`resolve`/`probe` network calls.
    `counts` (symbol -> stored bars) sizes up renamed names' successors;
    `sym_by_tv` (TV ticker -> store symbol, the whole tv_symbol_map reversed)
    names a successor as the store does: NSE:ICICILIFE is ICICILIFE.NS."""
    sym_by_tv = sym_by_tv or {}
    pull = pull or tv_ws_history.pull_daily
    resolve = resolve or resolve_tickers
    probe = probe or probe_exchanges
    counts = counts if counts is not None else store["symbol"].value_counts()
    by_sym = {s: g.set_index("date").sort_index() for s, g in store.groupby("symbol")}
    plan = {}

    def need_bars(info):
        return min(MAX_FILL_BARS, info["behind"] + len(info["holes"]) + HOLE_WINDOW + OVERLAP)

    todo = [s for s in candidates if s in tv_by_sym and s in by_sym]
    for s in candidates:
        if s not in tv_by_sym:
            plan[s] = {**candidates[s], "action": "none", "class": "unmapped",
                       "note": "no TradingView ticker in tv_symbol_map.json"}
    depth = max((need_bars(candidates[s]) for s in todo), default=0)
    hist = _pull([tv_by_sym[s] for s in todo], depth, pull) if todo else {}

    # 1) the cached ticker still answers the scanner: judge its history. A
    #    ticker the scanner no longer knows is NOT judged here even when the
    #    websocket returns bars -- it follows renames (NYSE:EQR serves VMRK),
    #    and filling EQR with them would duplicate the successor.
    silent = []
    for s in todo:
        h = hist.get(tv_by_sym[s])
        if s in scanner_missing or h is None or not len(h):
            silent.append(s)
            continue
        plan[s] = _judge({**candidates[s], "tv": tv_by_sym[s]}, by_sym[s], h)

    # 2) silent: a scanner blip, a listing move, a rename, or a delisting
    live_now = probe([s for s in silent if "." not in s]) if silent else {}
    moved = {}
    for s, t in live_now.items():
        if t == tv_by_sym[s] and hist.get(t) is not None:    # blip: judge as usual
            plan[s] = _judge({**candidates[s], "tv": t}, by_sym[s], hist[t])
            silent.remove(s)
        elif t != tv_by_sym[s]:
            moved[s] = t
    res = resolve([tv_by_sym[s] for s in silent if s not in moved]) if silent else {}
    for s in silent:                          # a same-name pro_name is a move too
        pro = res.get(tv_by_sym[s], {}).get("pro_name")
        if s not in moved and pro and pro != tv_by_sym[s] \
                and pro.split(":")[-1] == tv_by_sym[s].split(":")[-1]:
            moved[s] = pro
    mhist = _pull(moved.values(), depth or MAX_FILL_BARS, pull) if moved else {}
    for s, t in moved.items():
        rec = _judge({**candidates[s], "tv": t, "old_tv": tv_by_sym[s]}, by_sym[s], mhist.get(t))
        if rec["class"] == "consistent":
            rec.update(action="remap", note=f"listing moved {tv_by_sym[s]} -> {t}"
                       + (f"; fill {len(rec['rows'])} sessions" if len(rec["rows"]) else ""))
            plan[s] = rec
            silent.remove(s)
    successors = []
    for s in silent:
        r = res.get(tv_by_sym[s], {})
        rec = {**candidates[s], "tv": tv_by_sym[s], "action": "none"}
        pro = r.get("pro_name")
        if "error" in r:
            rec.update({"class": "delisted", "note": f"TV: {r['error']} -- retire from universe.csv"})
        elif pro and pro.split(":")[-1] != tv_by_sym[s].split(":")[-1]:
            # the store's symbol for the new ticker; the bare TV ticker only
            # matches it in the US (2026-10-30: ICICILIFE.NS and SER.L were
            # never found, so their history was never re-seeded)
            succ = sym_by_tv.get(pro) or pro.split(":")[-1]
            rec.update({"class": "renamed", "successor": succ,
                        "note": f"TV now serves {tv_by_sym[s]} as {pro} "
                                f"({r.get('description')}) -- retire {s}"})
            if 0 < int(counts.get(succ, 0)) < SHORT_HISTORY:
                successors.append((s, succ, pro))
        else:
            rec.update({"class": "no_history", "note": f"TV returned no usable bars ({r})"})
        plan[s] = rec

    # 3) renamed: re-seed a short successor from TV (it carries the old bars)
    shist = _pull([p for _, _, p in successors], RESEED_BARS, pull) if successors else {}
    for old, succ, pro in successors:
        h = shist.get(pro)
        if h is None or not len(h):
            continue
        kind, ratio, n, _ = classify(by_sym[old]["close"], h["close"],
                                     upto=by_sym[old].index.max())
        if kind == "consistent" and len(h) > int(counts.get(succ, 0)):
            plan[succ] = {"region": candidates[old]["region"], "last": None, "behind": 0,
                          "holes": [], "tv": pro, "class": "successor", "ratio": ratio,
                          "n_common": n, "action": "reseed", "history": h,
                          "note": f"successor of {old}: {int(counts.get(succ, 0))} bars -> "
                                  f"{len(h)} from TV (history continues {old})"}

    # 4) splits: full-depth history for every re-seed
    need = [s for s, p in plan.items() if p["action"] == "reseed" and "history" not in p]
    rhist = _pull([plan[s]["tv"] for s in need],
                  max([RESEED_BARS] + [len(by_sym[s]) + 50 for s in need]), pull) if need else {}
    for s in need:
        h = rhist.get(plan[s]["tv"])
        if h is None or not len(h):
            plan[s].update(action="none", note=plan[s]["note"] + " -- full pull failed")
            continue
        st = by_sym[s]
        kind, ratio, _, _ = classify(st["close"], h["close"], upto=st.index.max())
        if kind != "rescaled":        # the deep pull must tell the same story
            plan[s].update(action="none", note=plan[s]["note"] + f" -- deep pull says {kind}")
            continue
        plan[s]["ratio"] = ratio
        older = st[st.index < h.index.min()]
        if len(older):      # TV shallower than the store: keep the tail, rescaled
            k = plan[s]["ratio"]
            older = older.copy()
            for c in ("open", "high", "low", "close"):
                older[c] = older[c] / k
            older["volume"] = older["volume"] * k
            h = pd.concat([older[h.columns], h]).sort_index()
        plan[s]["history"] = h
    return plan


def summarize(plan):
    counts = {}
    for p in plan.values():
        key = f"{p['action']}:{p['class']}"
        counts[key] = counts.get(key, 0) + 1
    rows = sum(len(p["rows"]) for p in plan.values() if p.get("rows") is not None)
    reseed = sum(len(p["history"]) for p in plan.values() if p.get("history") is not None)
    return {"by_action": dict(sorted(counts.items())), "fill_rows": int(rows),
            "reseed_symbols": sum(1 for p in plan.values() if p.get("history") is not None),
            "reseed_rows": int(reseed)}


def plan_to_json(plan):
    out = {}
    for s, p in sorted(plan.items()):
        rec = {k: v for k, v in p.items() if k not in ("rows", "history", "holes")}
        if p.get("holes"):
            rec.update(n_holes=len(p["holes"]), holes_first=p["holes"][:5])
        if p.get("rows") is not None and len(p["rows"]):
            r = p["rows"]
            rec.update(fill_rows=len(r), fill_from=str(r.index.min().date()),
                       fill_to=str(r.index.max().date()))
        if p.get("history") is not None:
            rec.update(reseed_rows=len(p["history"]),
                       reseed_from=str(p["history"].index.min().date()))
        if isinstance(rec.get("ratio"), float):
            rec["ratio"] = round(rec["ratio"], 4)
        out[s] = rec
    return out


# ------------------------------------------------------------------- apply
def _fingerprint(path):
    st = os.stat(path)
    return {"size": st.st_size, "mtime": st.st_mtime}


KEEP_SNAPSHOTS = 2   # date-stamped backups of the store kept after an apply


def snapshot(path, tag):
    """APFS clone (cp -c) of `path`; plain copy where clones are unsupported."""
    dst = path.with_name(f"{path.name}.bak_{dt.date.today().isoformat()}_{tag}")
    if dst.exists():
        return dst
    if subprocess.run(["cp", "-c", str(path), str(dst)], capture_output=True).returncode:
        shutil.copy2(path, dst)
    return dst


def prune_snapshots(path, keep=KEEP_SNAPSHOTS):
    """Delete all but the `keep` newest date-stamped backups of `path`
    (<name>.bak_YYYY-MM-DD_<tag>, any tag), newest by the name's date, then
    mtime. Other files -- <name>.bak_unreadable, backups of other files -- stay.
    Returns the deleted paths; a failed delete is reported, never raised."""
    path = Path(path)
    pat = re.compile(rf"{re.escape(path.name)}\.bak_(\d{{4}}-\d{{2}}-\d{{2}})_")
    snaps = sorted(((m.group(1), p.stat().st_mtime, p) for p in path.parent.iterdir()
                    if (m := pat.match(p.name)) and p.is_file()), reverse=True)
    gone = []
    for _, _, p in snaps[keep:]:
        try:
            p.unlink()
            gone.append(p)
        except OSError as e:
            print(f"  could not delete old snapshot {p.name}: {e}", file=sys.stderr)
    return gone


def apply_plan(plan, store_path, fingerprint, take_snapshot=True):
    """Write the plan into the store; returns the report dict. Refuses when the
    store changed since `fingerprint` was taken (a close run got there first)."""
    store_path = Path(store_path)
    if _fingerprint(store_path) != fingerprint:
        raise RuntimeError(f"{store_path.name} changed since the plan was built -- re-run")
    snap = snapshot(store_path, "prebarrepair") if take_snapshot else None
    df = pd.read_parquet(store_path)
    df["date"] = pd.to_datetime(df["date"])
    n0 = len(df)
    reseed = {s for s, p in plan.items() if p.get("history") is not None}
    new = []
    for s, p in plan.items():
        part = p.get("history") if s in reseed else p.get("rows")
        if part is None or not len(part):
            continue
        f = part.reset_index()[["date", "open", "high", "low", "close", "volume"]]
        f.insert(0, "symbol", s)
        new.append(f)
    if not new:
        return {"written": 0, "snapshot": str(snap)}
    new = pd.concat(new, ignore_index=True)[COLS]
    for c in COLS:
        new[c] = new[c].astype(df[c].dtype)
    df = df[~df["symbol"].isin(reseed)]
    key = pd.MultiIndex.from_frame(df[["symbol", "date"]])
    df = df[~key.isin(pd.MultiIndex.from_frame(new[["symbol", "date"]]))]
    df = pd.concat([df, new], ignore_index=True).sort_values(["symbol", "date"])
    if len(df) < FLOOR * n0:
        raise RuntimeError(f"refusing: {len(df):,} rows < {FLOOR:.0%} of {n0:,}")
    tmp = store_path.with_name(store_path.name + f".tmp-{os.getpid()}")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, store_path)
    pruned = [p.name for p in prune_snapshots(store_path)] if snap else []

    remaps = {s: p["tv"] for s, p in plan.items() if p["action"] == "remap"}
    if remaps:
        m = json.loads(tv_map.MAP_PATH.read_text())
        snapshot(tv_map.MAP_PATH, "prebarrepair")
        m["map"].update(remaps)
        tv_map.MAP_PATH.write_text(json.dumps(m, indent=1))
    # store = k x TV: a raw price persisted before the event divides by k
    splits = {s: {"detected": dt.date.today().isoformat(), "factor": round(p["ratio"], 6),
                  "last_bar_before": p.get("last")}
              for s, p in plan.items() if p["class"] == "rescaled" and s in reseed}
    if splits:
        ev = json.loads(SPLITS_PATH.read_text()) if SPLITS_PATH.exists() else {}
        for s, e in splits.items():
            ev.setdefault(s, []).append(e)
        SPLITS_PATH.write_text(json.dumps(ev, indent=1))
    return {"written": int(len(new)), "rows_before": n0, "rows_after": int(len(df)),
            "reseeded": sorted(reseed), "remapped": remaps, "splits": splits,
            "snapshot": str(snap), "pruned": pruned}


def write_status(plan, suspended_after=5):
    """data/run_state/symbol_status.json: names TV reports delisted or renamed,
    and names TV itself has no newer bar for (halted / suspended -- the cached
    ticker still answers). qa_stale_series reads it to tell a dead or halted
    listing from a broken fetch; 'suspended' only holds while the store's last
    bar is still the one recorded here.
    2026-11-11 (line_status.py): two more verdicts, which qa_stale_series ignores
    (it retires only the three above): 'behind' = TV still trades the line and has
    bars the store lacks (a fill, re-seed or remap is planned -- OUR history
    stopped, the company did not); 'no_bars' = the ticker still resolves but TV
    returns no bars (EA after going private). Both hold only while the store's
    last bar is the one recorded."""
    today = dt.date.today().isoformat()
    status = {}
    for s, p in plan.items():
        if p.get("class") in ("delisted", "renamed"):
            status[s] = {"status": p["class"], "successor": p.get("successor"),
                         "tv": p.get("tv"), "last_bar": p.get("last"), "checked": today}
        elif (p.get("class") == "consistent" and p.get("action") == "none"
              and (p.get("behind") or 0) > suspended_after):
            status[s] = {"status": "suspended", "tv": p.get("tv"),
                         "last_bar": p.get("last"), "checked": today}
        elif (p.get("action") in ("fill", "reseed", "remap") and p.get("class") != "successor"
              and p.get("last") and (p.get("behind") or 0) > suspended_after):
            status[s] = {"status": "behind", "tv": p.get("tv"), "fix": p.get("action"),
                         "last_bar": p.get("last"), "checked": today}
        elif p.get("class") == "no_history" and p.get("last"):
            status[s] = {"status": "no_bars", "tv": p.get("tv"),
                         "last_bar": p.get("last"), "checked": today}
    if not status:
        return 0
    cur = json.loads(STATUS_PATH.read_text()) if STATUS_PATH.exists() else {}
    cur.update(status)
    STATUS_PATH.write_text(json.dumps(cur, indent=1, sort_keys=True))
    return len(status)


# --------------------------------------------------------------------- main
def cap_reseeds(plan, max_reseed):
    """Defer re-seeds beyond `max_reseed` (a nightly guard against a bad run
    rewriting many histories at once); returns the deferred symbols."""
    if max_reseed is None:
        return []
    rs = sorted(s for s, p in plan.items() if p.get("history") is not None)
    for s in rs[max_reseed:]:
        plan[s].update(action="none", history=None,
                       note=plan[s]["note"] + f" -- deferred (max {max_reseed} re-seeds a run)")
    return rs[max_reseed:]


def run(symbols=None, apply=False, hole_regions=("US",), hole_window=HOLE_WINDOW,
        store_path=None, snapshot=True, max_reseed=None, verbose=True, plan_path=None):
    """Plan (and with apply=True, write) repairs; returns the plan. The nightly
    opt-in calls this with hole_window=10 (a no-trade day TV cannot fill is
    retried for two weeks, not forever), snapshot=False and max_reseed=10.
    plan_path: where the plan is written (line_status.py --tv keeps its own, so a
    hand-made plan awaiting --apply is never overwritten)."""
    t0 = time.time()
    plan_path = Path(plan_path or PLAN_PATH)
    store_path = Path(store_path or config.OHLCV_PARQUET)
    fp = _fingerprint(store_path)
    region_of = universe_regions()
    import pyarrow.parquet as pq
    since = pd.Timestamp.today().normalize() - pd.Timedelta(days=400)
    recent = pq.read_table(str(store_path), columns=["symbol", "date"],
                           filters=[("date", ">=", since)]).to_pandas()
    recent["date"] = pd.to_datetime(recent["date"]).dt.normalize()
    sessions = region_sessions(recent, region_of)
    cands = find_candidates(recent, region_of, sessions, hole_regions=hole_regions,
                            hole_window=hole_window)
    if symbols:
        cands = {s: c for s, c in cands.items() if s in symbols}
    tvm = json.loads(tv_map.MAP_PATH.read_text())["map"]
    tv_by_sym = {s: tvm[s] for s in cands if s in tvm}
    live = {}
    ticks = sorted(set(tv_by_sym.values()))
    for i in range(0, len(ticks), 400):
        live.update(tv_source.scan(ticks[i:i + 400], columns=("name", "close", "time")))
        time.sleep(0.5)
    missing = {s for s, t in tv_by_sym.items() if t not in live}
    store = load_store(store_path, set(cands)) if cands else None
    sym_by_tv = {}
    for s, t in tvm.items():
        sym_by_tv.setdefault(t, s)
    plan = build_plan(cands, store, tv_by_sym, scanner_missing=missing,
                      counts=recent["symbol"].value_counts(),
                      sym_by_tv=sym_by_tv) if cands else {}
    cap_reseeds(plan, max_reseed)
    summ = summarize(plan)
    RUN_STATE.mkdir(parents=True, exist_ok=True)
    write_status(plan)          # classification only -- safe in a dry run
    out = {"generated_at": dt.datetime.now().isoformat(timespec="seconds"),
           "mode": "apply" if apply else "dry-run", "store": str(store_path),
           "candidates": len(cands), "summary": summ, "symbols": plan_to_json(plan)}
    plan_path.write_text(json.dumps(out, indent=1, default=str))
    if verbose:
        print(f"bar_repair: {len(cands)} candidates ({sum(1 for c in cands.values() if c['behind'])} "
              f"stale, {sum(1 for c in cands.values() if c['holes'])} with holes) "
              f"-> {summ['by_action']}")
        print(f"  fill {summ['fill_rows']:,} rows | reseed {summ['reseed_symbols']} symbols "
              f"({summ['reseed_rows']:,} rows) | plan -> {plan_path}")
    if apply and plan:
        rep = apply_plan(plan, store_path, fp, take_snapshot=snapshot)
        rep.update(generated_at=out["generated_at"], summary=summ)
        REPORT_PATH.write_text(json.dumps(rep, indent=1, default=str))
        if verbose:
            print(f"  APPLIED: +{rep['written']:,} rows ({rep.get('rows_before', 0):,} -> "
                  f"{rep.get('rows_after', 0):,}); snapshot {rep['snapshot']}; "
                  f"pruned {len(rep.get('pruned', []))} older")
    if verbose:
        print(f"  runtime {time.time() - t0:.0f}s")
    return plan


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--apply", action="store_true", help="write the plan (default: dry run)")
    ap.add_argument("--symbols", help="comma-separated subset")
    ap.add_argument("--hole-regions", default="US",
                    help="regions searched for interior holes (comma-separated, '' = none)")
    a = ap.parse_args(argv)
    syms = set(a.symbols.split(",")) if a.symbols else None
    regs = tuple(r for r in a.hole_regions.split(",") if r)
    run(symbols=syms, apply=a.apply, hole_regions=regs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
