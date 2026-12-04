"""Seed / top-up / nightly upsert of data/xasset_history.parquet (Macro insight layer).

TradingView anonymous chart websocket only (the tv_ws_history protocol), ONE
socket at a time, 0.5-1.0 s between symbols, <= 80 symbols per process run,
and the run stops after 5 consecutive failures. No IBKR, no Yahoo, nothing billed.

  --import-probes            load the Phase-1 lane probe parquets/CSVs from
                             data/xasset_probe_import/ (no network). Adds only
                             (symbol, session_date) keys not already stored.
  --topup [--max 80]         registry symbols missing from the store: full history.
  --upsert [--bars 20] [--max 80] [--until-done]
                             nightly: trailing bars for every DUE active registry
                             symbol (daily series due after 12 h, weekly/monthly
                             report series after 72 h), upsert by (symbol,
                             session_date). NEVER raises: prints WARN, exits 0.
                             --until-done chains further runs as separate child
                             processes (each <= 80 symbols, 60 s apart, max 6).
                             A run that TradingView turned away (0 ok, errors
                             that look like a throttle or IP ban) doubles the gap
                             instead: 120, 240, 480 s, until --wait-budget (900 s)
                             is spent. The outcome is saved as state['until_done'].
  --late-retry [--wait-budget 600]
                             re-run the upsert loop only if the last --until-done
                             gave up (throttled, or out of child runs). Exit 10 =
                             new rows landed, so the caller rebuilds the readers
                             (engine_macro, model_regime, build_macro_insights);
                             otherwise exit 0. Added 2026-11-08 after the 11-06
                             and 11-07 close runs lost the whole upsert to a
                             TradingView "banned by ip" spell.
  --status                   no network: store size, newest session, stale / due.

Checkpoint: data/xasset_seed_state.json (per-symbol last ok / error / observed
bar hour, last 30 runs, probe-vs-fresh overlap check). The store is flushed
every 20 symbols, so an interrupted run loses at most 20 pulls.
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import glob
import json
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402
import xasset_store as XS  # noqa: E402

PROBE_DIR = config.DATA_DIR / "xasset_probe_import"
MAX_PER_RUN = 80
FLUSH_EVERY = 20
MAX_CONSEC_ERR = 5
REPORT_KINDS = {"cot", "macro_weekly", "macro_monthly", "sentiment"}
# --until-done pacing. A productive child is followed 60 s later by the next; a
# child TradingView turned away doubles the gap (120, 240, 480, capped 600 s)
# until the wait budget is spent. The 11-06 and 11-07 bans outlasted the old
# fixed 6 x 60 s loop (~13 min of retries, all failing).
GAP_S = 60
GAP_MAX_S = 600
MAX_CHILDREN = 6
WAIT_BUDGET_S = 900
LATE_WAIT_BUDGET_S = 600
LATE_ROWS_RC = 10
# Error text that means TradingView refused us (or the network was down) rather
# than the symbol being bad: worth waiting out. Timeouts are left out on purpose:
# a dead symbol times out too.
THROTTLE_MARKS = ("banned", "protocol_error", "critical_error", "ConnectionClosed",
                  "InvalidStatus", "429", "Too Many", "rate limit",
                  "gaierror", "nodename nor servname", "ConnectionReset", "ConnectionRefused")


def is_throttle(err) -> bool:
    return bool(err) and any(m in str(err) for m in THROTTLE_MARKS)


def run_throttled(run) -> bool:
    """0 ok and most of its errors look like a throttle: TradingView turned the
    whole run away. A run whose errors are bad symbols does not count."""
    if not run or run.get("ok", 0) != 0:
        return False
    err, thr = int(run.get("err", 0) or 0), int(run.get("throttle", 0) or 0)
    return thr >= 1 and 2 * thr >= err


def _now_utc() -> pd.Timestamp:
    return pd.Timestamp.now(tz="UTC").tz_localize(None)


# ------------------------------------------------------------------ state
def load_state() -> dict:
    try:
        return json.loads(XS.STATE.read_text())
    except Exception:
        return {"symbols": {}, "runs": [], "probe_check": {}}


def save_state(st: dict) -> None:
    st["runs"] = st.get("runs", [])[-30:]
    tmp = XS.STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1, default=str))
    tmp.replace(XS.STATE)


# ----------------------------------------------------------- websocket pull
async def _raw_pull(symbol: str, n_bars: int, backadj: bool = False, stall: float = 15.0):
    """One anonymous chart session -> ({epoch: [ts,o,h,l,c,v]}, error|None).
    Same protocol as tv_ws_history._ws_pull, plus optional back-adjustment."""
    import websockets
    T = _tv()
    out = {}
    spec = {"adjustment": "splits", "symbol": symbol}
    if backadj:
        spec["backadjustment"] = "default"
    async with websockets.connect(T.WS, ssl=T.CTX, origin="https://www.tradingview.com",
                                  max_size=2 ** 24) as ws:
        cs = T._rid("cs_")
        await ws.send(T._enc("set_auth_token", ["unauthorized_user_token"]))
        await ws.send(T._enc("chart_create_session", [cs, ""]))
        await ws.send(T._enc("resolve_symbol", [cs, "sds_sym_1", "=" + json.dumps(spec, separators=(",", ":"))]))
        await ws.send(T._enc("create_series", [cs, "sds_1", "s1", "sds_sym_1", "1D", n_bars, ""]))
        buf = ""
        try:
            while True:
                msg = await asyncio.wait_for(ws.recv(), timeout=stall)
                buf += msg if isinstance(msg, str) else msg.decode()
                for h in re.findall(r"~m~\d+~m~(~h~\d+)", buf):
                    await ws.send(f"~m~{len(h)}~m~{h}")
                for m in re.findall(r"~m~\d+~m~(\{.*?\})(?=~m~|$)", buf):
                    try:
                        d = json.loads(m)
                    except Exception:
                        continue
                    if d.get("m") in ("timescale_update", "du"):
                        for bar in d["p"][1].get("sds_1", {}).get("s", []):
                            out[bar["v"][0]] = bar["v"]
                    if d.get("m") == "symbol_error":
                        return {}, f"symbol_error {d.get('p')}"
                    if d.get("m") in ("protocol_error", "critical_error"):
                        # e.g. ['banned by ip']: TV sends this and then closes the
                        # socket, which used to surface as a bare ConnectionClosedOK
                        return {}, f"{d.get('m')} {d.get('p')}"[:160]
                    if d.get("m") == "series_completed":
                        return out, None
                buf = buf[-10000:]
        except asyncio.TimeoutError:
            return out, (None if out else "timeout")


_T = None


def _tv():
    global _T
    if _T is None:
        import tv_ws_history as T
        _T = T
    return _T


def bars_to_rows(symbol: str, bars: dict, meta: dict, fetched: pd.Timestamp) -> pd.DataFrame:
    rule = meta.get("session_rule", "exchange_local")
    sh = float(meta.get("session_hours", 7.5))
    rows = []
    for ts, v in bars.items():
        bo = pd.Timestamp(dt.datetime.fromtimestamp(float(ts), tz=dt.timezone.utc).replace(tzinfo=None))
        h = sh
        sd = XS.session_date_from_ts(ts, rule)
        if bo.hour >= 18 and sh > 0:
            # evening-open session: closes on its session_date at about the
            # same clock hour (FX Sun 21:00 -> Mon 21:00; a CME 24/7 weekend
            # bar Fri 21:00 -> Mon 21:00, which a fixed +23 h would call final
            # on Saturday)
            h = max(h, (sd + pd.Timedelta(hours=bo.hour) - bo).total_seconds() / 3600)
        rows.append({"symbol": symbol, "session_date": sd,
                     "open": v[1], "high": v[2], "low": v[3], "close": v[4],
                     "volume": v[5] if len(v) > 5 and v[5] is not None else 0.0,
                     "source": "tv_ws_backadj" if symbol.endswith(XS.ADJ_SUFFIX) else "tv_ws",
                     "fetched_at_utc": fetched, "bar_open_utc": bo,
                     "final": XS.bar_is_final(bo, fetched, h)})
    df = pd.DataFrame(rows)
    if not df.empty:
        df = df.sort_values("bar_open_utc").drop_duplicates("session_date", keep="last")
    return df


def _probe_check(new: pd.DataFrame, st: dict) -> None:
    """Before fresh rows replace imported probe rows, record how well they agree
    on the same session_date (verifies the date normalisation)."""
    try:
        syms = list(new.symbol.unique())
        old = XS.read(syms, start=new.session_date.min())
        old = old[old.source.str.startswith("probe:") & old.final]
        if old.empty:
            return
        j = old.merge(new[["symbol", "session_date", "close"]], on=["symbol", "session_date"], suffixes=("_old", "_new"))
        for s, g in j.groupby("symbol"):
            rel = ((g.close_new / g.close_old) - 1).abs()
            st.setdefault("probe_check", {})[s] = {"overlap": int(len(g)), "max_rel_diff": round(float(rel.max()), 6),
                                                   "n_gt_0.5pct": int((rel > 0.005).sum())}
    except Exception as e:  # diagnostics only
        print(f"WARN probe_check: {e}")


def pull_symbols(symbols: list, n_bars: int, st: dict, label: str) -> dict:
    """Sequential pulls; flush to the store every FLUSH_EVERY symbols."""
    reg = XS.registry()
    symbols = symbols[:MAX_PER_RUN]
    run = {"mode": label, "start_utc": str(_now_utc()), "n_req": len(symbols), "ok": 0, "err": 0,
           "throttle": 0, "rows": 0, "stopped": None}
    pending, consec = [], 0
    XS.backup_once()

    def flush():
        nonlocal pending
        if not pending:
            return
        new = pd.concat(pending, ignore_index=True)
        _probe_check(new, st)
        rep = XS.upsert(new)
        for n in rep["notes"]:
            print("  " + n)
        run["rows"] += len(new)
        pending = []
        save_state(st)

    async def go():
        nonlocal consec
        for i, s in enumerate(symbols):
            meta = reg.get(s, {})
            base = XS.base_symbol(s)
            t0 = time.time()
            try:
                bars, err = await asyncio.wait_for(_raw_pull(base, n_bars, backadj=s.endswith(XS.ADJ_SUFFIX)),
                                                   timeout=60 if n_bars > 1000 else 30)
            except Exception as e:
                bars, err = {}, f"{type(e).__name__}: {e}"[:160]
            fetched = _now_utc()
            rec = st.setdefault("symbols", {}).setdefault(s, {})
            if bars:
                df = bars_to_rows(s, bars, meta, fetched)
                pending.append(df)
                hours = sorted(set(int(h) for h in pd.to_datetime(df.bar_open_utc).dt.hour.tail(5)))
                rec.update(last_ok_utc=str(fetched), n_bars_last=int(len(df)), last_session=str(df.session_date.max().date()),
                           open_utc_hours=hours, err=None)
                run["ok"] += 1
                consec = 0
                print(f"OK   {s:40s} {len(df):5d} bars -> {df.session_date.max().date()} "
                      f"close {df.close.iloc[-1]:.6g} final={bool(df.final.iloc[-1])} ({time.time()-t0:.1f}s)", flush=True)
            else:
                rec.update(last_err_utc=str(fetched), err=err)
                run["err"] += 1
                run["throttle"] += int(is_throttle(err))
                consec += 1
                print(f"WARN {s:40s} no bars ({err})", flush=True)
                if "banned" in str(err):
                    # an IP ban covers every symbol: more pulls only prolong it
                    run["stopped"] = f"TradingView ban at {s}"
                    print(f"WARN stopping: {run['stopped']}", flush=True)
                    break
                if consec >= MAX_CONSEC_ERR:
                    run["stopped"] = f"{MAX_CONSEC_ERR} consecutive errors at {s}"
                    print(f"WARN stopping: {run['stopped']}", flush=True)
                    break
            if (i + 1) % FLUSH_EVERY == 0:
                flush()
            await asyncio.sleep(random.uniform(0.5, 1.0))

    try:
        asyncio.run(go())
    finally:
        flush()
        run["end_utc"] = str(_now_utc())
        st.setdefault("runs", []).append(run)
        save_state(st)
    return run


# ------------------------------------------------------------ probe import
def _probe_files():
    out = []
    for f in sorted(glob.glob(str(PROBE_DIR / "**" / "*.parquet"), recursive=True)):
        rel = os.path.relpath(f, PROBE_DIR)
        if any(x in rel for x in ("crypto_all_wide", "own_panel_breadth")):
            continue  # wide derived frames: their long sources are imported instead
        out.append((rel, f))
    for f in sorted(glob.glob(str(PROBE_DIR / "*.csv"))):
        rel = os.path.relpath(f, PROBE_DIR)
        if "scanner_" in rel:
            continue  # scanner snapshot, not bars
        out.append((rel, f))
    return out


def import_probes() -> dict:
    """Normalise every lane probe to the store convention and dedupe across
    files (per symbol: the longest file wins, then the newest; other files only
    fill dates the winner lacks). Probe 'date' came from tv_ws_history.pull_daily
    (SGT date of the bar ts = ts+6h rule on every observed ts); fut_backadj stored
    the plain UTC date and is re-derived from its ts column (+6 h)."""
    reg = XS.registry()
    frames = []
    for rel, f in _probe_files():
        d = pd.read_parquet(f) if f.endswith(".parquet") else pd.read_csv(f)
        if d.empty or "symbol" not in d.columns:
            continue
        fetched = pd.Timestamp(dt.datetime.fromtimestamp(os.path.getmtime(f), tz=dt.timezone.utc).replace(tzinfo=None))
        if "fut_backadj" in rel:
            d = d.copy()
            d["session_date"] = [XS.session_date_from_ts(t, "ts+6h") for t in d["ts"]]
            d["bar_open_utc"] = pd.to_datetime(d["ts"], unit="s")
            d["symbol"] = d["symbol"] + XS.ADJ_SUFFIX
            d["volume"] = 0.0
        else:
            d = d.copy()
            d["session_date"] = pd.to_datetime(d["date"]).dt.normalize()
            d["bar_open_utc"] = pd.NaT
        d = d[d.symbol.isin(reg.keys())]
        # ts+6h weekend bars (CME 24/7 crypto since 2026-05-29) belong to Monday
        r6 = d.symbol.map(lambda s: reg[s].get("session_rule") == "ts+6h").astype(bool)
        wk = r6 & (d["session_date"].dt.dayofweek >= 5)
        if wk.any():
            d.loc[wk, "session_date"] = [pd.Timestamp(XS.roll_weekend(x.date())) for x in d.loc[wk, "session_date"]]
        d["source"] = "probe:" + rel
        d["fetched_at_utc"] = fetched
        d = d.drop_duplicates(["symbol", "session_date"], keep="last")
        frames.append(d)
    allp = pd.concat(frames, ignore_index=True)
    pri = (allp.groupby(["symbol", "source"]).session_date.agg(["size", "max"]).reset_index()
               .sort_values(["symbol", "size", "max"], ascending=[True, False, False]))
    pri["rank"] = pri.groupby("symbol").cumcount()
    allp = allp.merge(pri[["symbol", "source", "rank"]], on=["symbol", "source"])
    allp = (allp.sort_values(["symbol", "session_date", "rank"])
                .drop_duplicates(["symbol", "session_date"], keep="first"))
    # the last imported bar of each symbol may have been in progress when probed
    allp["final"] = True
    last = allp.groupby("symbol").session_date.transform("max")
    allp.loc[allp.session_date == last, "final"] = False
    allp = allp.drop(columns=["rank"])
    if XS.STORE.exists():  # never overwrite seeded rows with probe rows
        have = XS.read(columns=[])
        k = pd.MultiIndex.from_frame(have[XS.KEY])
        allp = allp[~pd.MultiIndex.from_frame(allp[XS.KEY]).isin(k)]
    rep = XS.upsert(allp)
    rep["symbols"] = int(allp.symbol.nunique())
    print(f"import-probes: {rep}")
    return rep


# ------------------------------------------------------------ selection
def _due(st: dict, min_age_daily_h=12.0, min_age_report_h=72.0) -> list:
    reg = XS.registry()
    now = _now_utc()
    closed = _closed_open_bars(now)
    out = []
    for s, m in reg.items():
        if not m.get("active", True):
            continue
        rec = st.get("symbols", {}).get(s, {})
        last = pd.Timestamp(rec["last_ok_utc"]) if rec.get("last_ok_utc") else None
        age = (now - last).total_seconds() / 3600 if last is not None else 1e9
        lim = min_age_report_h if m.get("kind") in REPORT_KINDS else min_age_daily_h
        if age >= lim or (s in closed and age >= 0.5):
            # Rotation (2026-11-08): a symbol whose last pull failed goes behind
            # the rest, and failed symbols take turns by when they were last
            # tried. A failed symbol never gets a new last_ok, so by age alone it
            # stays at the head and the same five can stop every child run.
            failed = bool(rec.get("err")) and bool(rec.get("last_err_utc")) and (
                last is None or pd.Timestamp(rec["last_err_utc"]) > last)
            since = (now - pd.Timestamp(rec["last_err_utc"])).total_seconds() / 3600 if failed else age
            out.append((failed, -since, s))
    out.sort()
    return [s for _, _, s in out]


def _closed_open_bars(now: pd.Timestamp) -> set:
    """Symbols whose newest stored bar is final=False although its session has
    closed since (bar_open_utc + session_hours + 15 min < now): pulling them
    again finalises the bar (e.g. Asia/India closes after an 13:00 SGT run)."""
    try:
        reg = XS.registry()
        df = XS.read(columns=["bar_open_utc"])
        last = df.sort_values("session_date").groupby("symbol").tail(1)
        last = last[~last["final"] & last["bar_open_utc"].notna()]
        out = set()
        for r in last.itertuples():
            h = float(reg.get(r.symbol, {}).get("session_hours", 24) or 24)
            close = r.bar_open_utc + pd.Timedelta(hours=h)
            if r.bar_open_utc.hour >= 18:
                close = max(close, r.session_date + pd.Timedelta(hours=r.bar_open_utc.hour))
            if now >= close + pd.Timedelta(minutes=15):
                out.add(r.symbol)
        return out
    except Exception as e:
        print(f"WARN closed-bar scan: {e}")
        return set()


def _missing() -> list:
    reg = XS.registry()
    have = set(XS.summary().index) if XS.STORE.exists() else set()
    return [s for s, m in reg.items() if m.get("active", True) and s not in have]


# ----------------------------------------------------------------- status
def freshness_table(today=None) -> pd.DataFrame:
    import insights_lib as L
    reg = XS.registry()
    sm = XS.summary()
    today = pd.Timestamp(today or pd.Timestamp.now(tz="Asia/Singapore").date())
    rows = []
    for s, m in reg.items():
        if not m.get("active", True):
            continue
        lf = sm["last_final"].get(s) if s in sm.index else None
        f = L.freshness(lf, m.get("expected_lag_days", 2), today, input=s,
                        calendar="cal" if m.get("session_rule") == "utc" else "bd")
        f["kind"] = m.get("kind")
        rows.append(f)
    return pd.DataFrame(rows)


def status() -> int:
    st = load_state()
    if not XS.STORE.exists():
        print("store missing:", XS.STORE)
        return 0
    sm = XS.summary()
    size = XS.STORE.stat().st_size / 2 ** 20
    print(f"store {XS.STORE.name}: {int(sm.rows.sum()):,} rows, {len(sm)} symbols, {size:.1f} MiB")
    print(f"newest session {sm['last'].max().date()} | newest FINAL session {sm['last_final'].max().date()}")
    reg = XS.registry()
    kinds = pd.Series({s: reg.get(s, {}).get("kind", "?") for s in sm.index})
    print("latest final session by kind:")
    print(sm.assign(kind=kinds).groupby("kind")["last_final"].max().dt.date.to_string())
    ft = freshness_table()
    bad = ft[~ft.ok]
    print(f"freshness: {int(ft.ok.sum())}/{len(ft)} ok; stale: " +
          (", ".join(f"{r.input}({r.as_of},{r.age})" for r in bad.itertuples()) or "none"))
    print(f"missing from store: {_missing() or 'none'}")
    print(f"due for upsert now: {len(_due(st))}")
    if st.get("runs"):
        r = st["runs"][-1]
        print(f"last run: {r.get('mode')} {r.get('start_utc')} -> {r.get('end_utc')} ok={r.get('ok')} err={r.get('err')} "
              f"rows={r.get('rows')} stopped={r.get('stopped')}")
    errs = {s: r["err"] for s, r in st.get("symbols", {}).items() if r.get("err")}
    if errs:
        print(f"symbols whose last pull failed ({len(errs)}): " + "; ".join(f"{k}: {v}" for k, v in list(errs.items())[:15]))
    return 0


# ------------------------------------------------------------ until-done
def _run_child(bars: int, lim: int) -> None:
    subprocess.run([sys.executable, __file__, "--upsert", "--bars", str(bars), "--max", str(lim)], check=False)


def _last_run_since(t0: pd.Timestamp):
    """The newest run record a child started at or after t0 (None if it wrote none)."""
    for r in reversed(load_state().get("runs", [])):
        try:
            if pd.Timestamp(r.get("start_utc")) >= t0:
                return r
        except Exception:
            continue
        break
    return None


def until_done(bars: int, lim: int, last_run, wait_budget: float = WAIT_BUDGET_S,
               max_children: int = MAX_CHILDREN, sleep=time.sleep, run_child=None) -> dict:
    """Chain child runs until nothing is due. After a run TradingView turned away
    the gap doubles (120, 240, 480 s ...) until wait_budget is spent; after a
    productive run it is back to GAP_S. Two runs in a row with 0 ok for any
    other reason (bad symbols; the rotation in _due gives the second one a fresh
    head) end the loop: repeating them gains nothing.
    Outcome: done | throttled | stuck | children. Saved as state['until_done']."""
    run_child = run_child or _run_child
    gap, waited, children, outcome, dry = GAP_S, 0.0, 0, "done", 0
    left = []
    while True:
        left = _due(load_state())
        if not left:
            outcome = "done"
            break
        zero = last_run is not None and last_run.get("ok", 0) == 0 and not run_throttled(last_run)
        dry = dry + 1 if zero else 0
        if dry >= 2:
            outcome = "stuck"
            break
        if children >= max_children:
            outcome = "children"
            break
        if run_throttled(last_run):
            gap = min(gap * 2, GAP_MAX_S)
            if waited + gap > wait_budget:
                outcome = "throttled"
                break
            waited += gap
            why = f"last run turned away ({last_run.get('stopped') or 'no ok'}); backing off"
        else:
            gap = GAP_S
            why = "next"
        print(f"until-done: {len(left)} still due; {why} child run in {gap} s", flush=True)
        sleep(gap)
        t0 = _now_utc()
        run_child(bars, lim)
        children += 1
        last_run = _last_run_since(t0)
    rec = {"at_utc": str(_now_utc()), "outcome": outcome, "left": len(left), "children": children,
           "waited_s": int(waited)}
    st = load_state()
    st["until_done"] = rec
    save_state(st)
    print(f"until-done: {outcome} — {len(left)} still due after {children} child run(s), "
          f"{int(waited)} s of back-off", flush=True)
    return rec


def late_retry(bars: int, lim: int, wait_budget: float = LATE_WAIT_BUDGET_S, sleep=time.sleep,
               run_child=None, pull=None) -> int:
    """Second chance, run late in the close job (after its own ETF fetches, the
    other heavy TradingView user, have finished). Does nothing unless the last
    --until-done gave up. Returns LATE_ROWS_RC when new rows landed."""
    pull = pull or pull_symbols
    st = load_state()
    ud = st.get("until_done") or {}
    if ud.get("outcome") not in ("throttled", "children"):
        print(f"late-retry: nothing to do (last until-done: {ud.get('outcome') or 'none'} "
              f"at {ud.get('at_utc') or '-'})")
        return 0
    due = _due(st)
    if not due:
        print("late-retry: nothing due any more")
        st["until_done"] = dict(ud, outcome="done", left=0)
        save_state(st)
        return 0
    t0 = _now_utc()
    print(f"late-retry: last until-done was '{ud['outcome']}' at {ud.get('at_utc')}; "
          f"{len(due)} due -> pulling {min(len(due), lim)} x {bars} bars")
    run = pull(due[:lim], bars, st, "upsert-late")
    print(f"late-retry run: ok={run['ok']} err={run['err']} rows={run['rows']} stopped={run['stopped']}")
    rec = until_done(bars, lim, run, wait_budget=wait_budget, sleep=sleep, run_child=run_child)
    rows = 0
    for r in load_state().get("runs", []):
        try:
            if pd.Timestamp(r.get("start_utc")) >= t0:
                rows += int(r.get("rows", 0) or 0)
        except Exception:
            continue
    print(f"late-retry: {rows} rows landed; until-done {rec['outcome']}")
    return LATE_ROWS_RC if rows > 0 else 0


# ------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--import-probes", action="store_true")
    ap.add_argument("--topup", action="store_true")
    ap.add_argument("--upsert", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--bars", type=int, default=20)
    ap.add_argument("--full-bars", type=int, default=12000)
    ap.add_argument("--max", type=int, default=MAX_PER_RUN)
    ap.add_argument("--until-done", action="store_true")
    ap.add_argument("--late-retry", action="store_true")
    ap.add_argument("--wait-budget", type=float, default=None,
                    help=f"seconds of throttle back-off (default {WAIT_BUDGET_S} for --until-done, "
                         f"{LATE_WAIT_BUDGET_S} for --late-retry)")
    ap.add_argument("--symbols", default="", help="comma list: restrict --upsert/--topup to these")
    a = ap.parse_args(argv)
    lim = max(1, min(a.max, MAX_PER_RUN))
    only = [s for s in a.symbols.split(",") if s]

    if a.status:
        return status()
    if a.late_retry:
        try:
            return late_retry(a.bars, lim, a.wait_budget if a.wait_budget is not None else LATE_WAIT_BUDGET_S)
        except Exception as e:
            print(f"WARN seed_xasset_history --late-retry: {type(e).__name__}: {e}")
            return 0
    if a.import_probes:
        import_probes()
    if a.topup:
        st = load_state()
        miss = [s for s in (only or _missing()) if s in XS.registry()]
        if not miss:
            print("topup: nothing missing")
        else:
            print(f"topup: {len(miss)} missing -> pulling {min(len(miss), lim)} with {a.full_bars} bars")
            pull_symbols(miss[:lim], a.full_bars, st, "topup")
    if a.upsert:
        try:
            st = load_state()
            due = [s for s in (only or _due(st)) if s in XS.registry()]
            print(f"upsert: {len(due)} due -> pulling {min(len(due), lim)} x {a.bars} bars")
            run = None
            if due:
                run = pull_symbols(due[:lim], a.bars, st, "upsert")
                print(f"upsert run: ok={run['ok']} err={run['err']} rows={run['rows']} stopped={run['stopped']}")
            if a.until_done and not only:
                until_done(a.bars, lim, run, wait_budget=a.wait_budget if a.wait_budget is not None else WAIT_BUDGET_S)
        except Exception as e:
            print(f"WARN seed_xasset_history --upsert: {type(e).__name__}: {e}")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
