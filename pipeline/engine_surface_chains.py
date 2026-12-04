#!/usr/bin/env python3
"""engine_surface_chains.py — surface-grade US option chains off TradingView -> data/surface_chains/.

WHY (lane p2-strikes, owner 2026-10-23: "yes bank more strikes")
data/chain_history/<date>.parquet (the IBKR walk) banks 1-3 strikes for most expiries; after
cleaning the median US name keeps 3 usable expiries and 21 OTM quotes (NVDA: 1 expiry). A
volatility surface needs strikes across 0.70-1.30x spot on 6-8 expiries. TradingView's scan2
endpoint returns EVERY listed strike of a (root, expiry) in one POST (OPRA, 15-minute delayed,
bid/ask + IV, no open interest) and puts no load on the IB Gateway, so the deep chain comes
from there; IBKR stays the reference (the run summary records the IV gap on overlapping
contracts every night).

WHAT IT WRITES (a dataset of its own — no existing reader of chain_history sees it)
  data/surface_chains/<session>.parquet   one row per contract, chain_history's columns
      date, symbol, expiry, dte, strike, right, bid, ask, mid, last, iv, oi, volume, delta,
      spot, iv_src  + src ('tv'), oi_date (session of the IBKR OI joined in, else null)
      iv      decimal; solved from the bid/ask mid against the expiry's put-call-parity
              forward (engine_options_tv_us.contract_ivs: a live two-sided market in price AND
              vol is required, a solve > 10 vol pts from TradingView's own IV is discarded);
              iv_src 'tv_parity', or 'tv' where no forward could be read (TV's IV as served)
      oi      IBKR open interest from data/chain_history/<session>.parquet on the SAME contract
              where the walk banked it (TradingView serves none); null elsewhere
      last, volume  null (not served)
  data/surface_chains/raw/<session>.parquet     the scan2 rows as pulled (re-assemble source;
                                                 the newest RAW_KEEP days are kept)
  data/surface_chains/run_summary.json          coverage, timings, IBKR agreement
  data/surface_chains/checkpoint.json           live progress of the current pull

WHICH CONTRACTS
  expiries  nearest expiry >= 7 days, every standard monthly <= 100 days, and the expiries
            nearest 180 / 270 / 365 days (within 75 days); topped up with the nearest
            remaining <= 100-day expiries to 6; at most 8. Expiry lists come from the shared
            TradingView metadata cache (data/options_tv_us/meta.json, refreshed weekly).
  strikes   every listed strike within KEEP_BAND x spot, both rights.
  spot      the panel's settled close for the session (same clock as the closing quotes).

WHEN. Only settled quotes of the session the price panel is dated (quote session == panel
as_of): the surface then shares its date with chain_history and the options board. Otherwise
exit 2 ("not now") and a later run banks it. --force overrides (hand runs).

Exit codes: 0 banked (or OI re-joined), 2 skipped (not settled / session mismatch), 1 failed.

Usage:
  python3 pipeline/engine_surface_chains.py                 # full pull + assemble
  python3 pipeline/engine_surface_chains.py --symbols AAPL,NVDA --out-dir /tmp/x
  python3 pipeline/engine_surface_chains.py --assemble-only [SESSION]   # no network
  python3 pipeline/engine_surface_chains.py --oi-only       # re-join IBKR OI into the newest file
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402

OUT_DIR = config.DATA_DIR / "surface_chains"
IBKR_DIR = config.DATA_DIR / "chain_history"

WEEKLY_MIN_DTE = 7
MONTHLY_MAX_DTE = 100
LONG_TARGETS = (180, 270, 365)
LONG_TOL = 75
MIN_EXP, MAX_EXP = 6, 8
RAW_BAND = (0.50, 1.60)          # strikes kept in the raw pull, x spot
KEEP_BAND = (0.60, 1.45)         # strikes kept in the banked dataset, x spot
SCAN_CHUNK = 4                   # underlyings per scan2 POST (8 expiries each, full strike lists)
SCAN_PAUSE = 0.35
RAW_KEEP = 5                     # newest raw pulls kept on disk
SPOT_MAX_DEV = 0.15              # TV spot vs panel close beyond this: name skipped (wrong instrument)

COLS = ["date", "symbol", "expiry", "dte", "strike", "right", "bid", "ask", "mid", "last",
        "iv", "oi", "volume", "delta", "spot", "iv_src", "src", "oi_date"]


# ---------------------------------------------------------------- plan

def _d(e) -> dt.date:
    s = str(int(e))
    return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def is_monthly(e, listed: set) -> bool:
    """Standard monthly: the third Friday, or the Thursday before it when that Friday is a
    holiday (no Friday listed that week)."""
    d = _d(e)
    if d.weekday() == 4 and 15 <= d.day <= 21:
        return True
    if d.weekday() == 3 and 14 <= d.day <= 20:
        fri = int((d + dt.timedelta(days=1)).strftime("%Y%m%d"))
        return fri not in listed
    return False


def plan_surface(exps, as_of: dt.date) -> list[int]:
    """Expiries (YYYYMMDD ints) for one name's surface, sorted by date."""
    listed = {int(e) for e in exps}
    live = sorted(((_d(e) - as_of).days, e) for e in listed)
    live = [p for p in live if p[0] >= WEEKLY_MIN_DTE]
    if not live:
        return []
    pick = [live[0]]
    pick += [p for p in live if p[0] <= MONTHLY_MAX_DTE and is_monthly(p[1], listed)]
    longs = [p for p in live if p[0] > MONTHLY_MAX_DTE]
    for t in LONG_TARGETS:
        if longs:
            b = min(longs, key=lambda p: (abs(p[0] - t), p[0]))
            if abs(b[0] - t) <= LONG_TOL:
                pick.append(b)
    pick = sorted(set(pick))
    if len(pick) < MIN_EXP:
        for p in live:
            if len(pick) >= MIN_EXP or p[0] > MONTHLY_MAX_DTE:
                break
            if p not in pick:
                pick.append(p)
        pick = sorted(set(pick))
    if len(pick) > MAX_EXP:          # keep the nearest, the longest, and spread the rest
        keep = [pick[0], pick[-1]]
        rest = pick[1:-1]
        step = len(rest) / (MAX_EXP - 2)
        keep += [rest[int(i * step)] for i in range(MAX_EXP - 2)]
        pick = sorted(set(keep))
    return [p[1] for p in pick]


# ---------------------------------------------------------------- pull

def pull(plan: dict, scan, ckpt_path: Path | None = None, chunk: int = SCAN_CHUNK,
         pause: float = SCAN_PAUSE, sleep=time.sleep) -> pd.DataFrame:
    """plan {sym: {"tv", "root", "pull": [exps]}} -> scan2 rows + `symbol`. One POST at a time;
    an empty chunk is retried twice; names missing from a chunk are re-asked one by one."""
    items = sorted(plan.items())
    root_to_sym = {d["root"]: s for s, d in items}

    def ask(batch, tries):
        und = dict.fromkeys(d["tv"] for _s, d in batch)
        pairs = [(d["root"], e) for _s, d in batch for e in d["pull"]]
        for attempt in range(tries):
            df = scan(und, pairs)
            if len(df):
                return df
            if attempt + 1 < tries:
                sleep(4.0 * (attempt + 1))
        return pd.DataFrame()

    frames, short, t0 = [], [], time.time()
    n_chunks = (len(items) + chunk - 1) // chunk
    for ci, i in enumerate(range(0, len(items), chunk)):
        batch = items[i:i + chunk]
        df = ask(batch, tries=3)
        got = set(df["root"]) if len(df) else set()
        if len(df):
            frames.append(df)
        short += [(s, d) for s, d in batch if d["root"] not in got]
        if ckpt_path is not None and (ci % 10 == 0 or ci == n_chunks - 1):
            _write_json(ckpt_path, {"stage": "pull", "chunk": ci + 1, "of": n_chunks,
                                    "rows": int(sum(len(f) for f in frames)),
                                    "short": len(short), "seconds": round(time.time() - t0, 1),
                                    "pid": os.getpid(), "at": _now()})
        sleep(pause)
    recovered = 0
    for s, d in short:
        df = ask([(s, d)], tries=2)
        if len(df):
            frames.append(df)
            recovered += 1
        sleep(pause)
    if not frames:
        return pd.DataFrame()
    out = pd.concat(frames, ignore_index=True)
    out["symbol"] = out["root"].map(root_to_sym)
    out = out.dropna(subset=["symbol"])
    for col in ("strike", "expiration", "bid", "ask", "iv", "bid_iv", "ask_iv", "delta",
                "gamma", "theta", "vega", "rho", "theoPrice"):
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")
    out = out.dropna(subset=["strike", "expiration"])
    out["expiration"] = out["expiration"].astype(int)
    print(f"  scan2: {len(out):,} contracts for {out['symbol'].nunique()} of {len(items)} "
          f"names ({time.time() - t0:.0f}s; {len(short)} short, {recovered} recovered)",
          flush=True)
    return out


# ---------------------------------------------------------------- assemble

def assemble(raw: pd.DataFrame, spots: dict, session: str) -> pd.DataFrame:
    """Raw scan2 rows -> chain_history-shaped rows (parity-forward IVs per expiry)."""
    import engine_options_tv_us as TV          # heavy import; only needed here
    qd = dt.date.fromisoformat(session)
    parts = []
    for (sym, exp), g in raw.groupby(["symbol", "expiration"], sort=True):
        S = spots.get(sym)
        if not S or S <= 0:
            continue
        g = g[(g["strike"] >= KEEP_BAND[0] * S) & (g["strike"] <= KEEP_BAND[1] * S)]
        if g.empty:
            continue
        dte = (_d(exp) - qd).days
        calls, puts, info = TV.yf_frames(g, S, TV._years(exp, qd))
        basis = "tv_parity" if info.get("basis") == "parity" else "tv"
        for fr, right in ((calls, "C"), (puts, "P")):
            if not len(fr):
                continue
            f = pd.DataFrame({
                "strike": fr["strike"].astype(float), "bid": fr["bid"], "ask": fr["ask"],
                "iv": pd.to_numeric(fr["impliedVolatility"], errors="coerce"),
                "delta": pd.to_numeric(fr["delta"], errors="coerce")})
            f["right"], f["expiry"], f["dte"] = right, _d(exp).isoformat(), dte
            f["symbol"], f["spot"], f["iv_src"] = sym, float(S), basis
            parts.append(f)
    if not parts:
        return pd.DataFrame(columns=COLS)
    out = pd.concat(parts, ignore_index=True)
    out["date"], out["src"] = session, "tv"
    for c in ("bid", "ask"):
        out[c] = pd.to_numeric(out[c], errors="coerce")
        out.loc[out[c] < 0, c] = np.nan
    ok = out["bid"].notna() & out["ask"].notna() & (out["ask"] >= out["bid"]) & (out["ask"] > 0)
    out["mid"] = np.where(ok, (out["bid"] + out["ask"]) / 2, np.nan)
    out["last"], out["volume"], out["oi"], out["oi_date"] = np.nan, np.nan, np.nan, None
    out["dte"] = out["dte"].astype("Int32")
    return out[COLS].sort_values(["symbol", "expiry", "strike", "right"]).reset_index(drop=True)


def ibkr_file(session: str, max_back_days: int = 4) -> Path | None:
    """data/chain_history/<session>.parquet, else the newest earlier day within max_back_days."""
    d0 = dt.date.fromisoformat(session)
    for k in range(max_back_days + 1):
        p = IBKR_DIR / f"{(d0 - dt.timedelta(days=k)).isoformat()}.parquet"
        if p.exists():
            return p
    return None


def join_oi(df: pd.DataFrame, session: str) -> tuple[pd.DataFrame, str | None, int]:
    """Fill `oi` from the IBKR chain on the same (symbol, expiry, strike, right)."""
    p = ibkr_file(session)
    if p is None or df.empty:
        return df, None, 0
    ib = pd.read_parquet(p, columns=["symbol", "expiry", "strike", "right", "oi"]).dropna(subset=["oi"])
    ib = ib.drop_duplicates(["symbol", "expiry", "strike", "right"], keep="last")
    key = ["symbol", "expiry", "strike", "right"]
    m = df.drop(columns=["oi", "oi_date"]).merge(ib, on=key, how="left")
    oi_day = p.stem
    m["oi_date"] = np.where(m["oi"].notna(), oi_day, None)
    return m[COLS], oi_day, int(m["oi"].notna().sum())


def ibkr_agreement(df: pd.DataFrame, session: str) -> dict:
    """IV gap (vol points, TV - IBKR) on contracts both sources banked for the SAME session,
    OTM side only (puts below spot, calls above), 3 <= dte, 2% < iv < 300%."""
    p = IBKR_DIR / f"{session}.parquet"
    if not p.exists() or df.empty:
        return {"session": session, "n": 0, "note": "no IBKR chain for this session"}
    ib = pd.read_parquet(p, columns=["symbol", "expiry", "strike", "right", "iv", "spot", "bid", "ask", "iv_src"])
    key = ["symbol", "expiry", "strike", "right"]
    m = df[key + ["iv", "spot"]].merge(ib.drop_duplicates(key, keep="last"), on=key,
                                       suffixes=("_tv", "_ib"))
    otm = ((m["right"] == "P") & (m["strike"] < m["spot_tv"])) | ((m["right"] == "C") & (m["strike"] > m["spot_tv"]))
    v = m[otm & m["iv_tv"].between(0.02, 3.0) & m["iv_ib"].between(0.02, 3.0)]
    if v.empty:
        return {"session": session, "n": 0}
    d = (v["iv_tv"] - v["iv_ib"]) * 100
    quoted = v["bid"].notna() & v["ask"].notna()
    out = {"session": session, "n": int(len(d)), "names": int(v["symbol"].nunique()),
           "median_abs_pts": round(float(d.abs().median()), 2),
           "median_pts": round(float(d.median()), 2),
           "p90_abs_pts": round(float(d.abs().quantile(0.9)), 2)}
    if quoted.any():
        out["median_abs_pts_ibkr_quoted"] = round(float(d[quoted].abs().median()), 2)
        out["n_ibkr_quoted"] = int(quoted.sum())
    if (~quoted).any():
        out["median_abs_pts_ibkr_last_price"] = round(float(d[~quoted].abs().median()), 2)
    return out


def coverage(df: pd.DataFrame) -> dict:
    """Raw banked coverage per name: expiries and OTM quotes with an IV inside 0.70-1.30x."""
    if df.empty:
        return {"names": 0}
    v = df[df["iv"].between(0.02, 3.0) & (df["dte"] >= 3)]
    m = v["strike"] / v["spot"]
    otm = ((v["right"] == "P") & (v["strike"] < v["spot"])) | ((v["right"] == "C") & (v["strike"] >= v["spot"]))
    v = v[otm & m.between(0.70, 1.30)]
    g = v.groupby("symbol")
    per_exp = v.groupby(["symbol", "expiry"]).size()
    good_exp = per_exp[per_exp >= 10].groupby("symbol").size()
    return {"names": int(df["symbol"].nunique()), "names_with_iv": int(g.ngroups),
            "median_expiries": float(g["expiry"].nunique().median()) if g.ngroups else 0,
            "median_otm_quotes": float(g.size().median()) if g.ngroups else 0,
            "names_ge6_expiries_10q": int((good_exp >= 6).sum()),
            "contracts": int(len(df)), "with_iv": int(df["iv"].notna().sum())}


# ---------------------------------------------------------------- io

def _now() -> str:
    return dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z")


def _write_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, default=str))
    os.replace(tmp, path)


def _write_parquet(df: pd.DataFrame, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.parquet")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, path)


def _prune_raw(raw_dir: Path, keep: int = RAW_KEEP):
    files = sorted(raw_dir.glob("20??-??-??.parquet"))
    for f in files[:-keep] if len(files) > keep else []:
        f.unlink(missing_ok=True)


def pre_open(now=None) -> bool:
    """True from 04:00 NY until the open on a US session day. TradingView then shows the
    pre-open OPRA book (measured 2026-10-23 09:00 NY: NVDA Dec 221C 7.75 x 11.40 against a
    0.15-0.30 settled spread; JPM no gated IV at all), not the previous close."""
    import market_calendar
    ny = pd.Timestamp.now(tz="America/New_York") if now is None else pd.Timestamp(now)
    ny = ny.tz_localize("America/New_York") if ny.tzinfo is None else ny.tz_convert("America/New_York")
    hhmm = ny.hour * 60 + ny.minute
    op = market_calendar.US_OPEN_HHMM[0] * 60 + market_calendar.US_OPEN_HHMM[1]
    return bool(market_calendar.is_us_session(ny.tz_localize(None).normalize()) and 4 * 60 <= hhmm < op)


def refresh_ibkr(f: Path, out_dir: Path):
    """Re-join IBKR OI into a banked file and refresh the IBKR agreement in run_summary.json
    (the IBKR walk usually lands after the TradingView pull)."""
    df = pd.read_parquet(f)
    df, oi_day, n = join_oi(df, f.stem)
    _write_parquet(df, f)
    agree = ibkr_agreement(df, f.stem)
    sp = out_dir / "run_summary.json"
    try:
        summ = json.loads(sp.read_text())
    except Exception:                                    # noqa: BLE001
        summ = {}
    if summ.get("session") == f.stem:
        summ.update(oi_from_ibkr=n, oi_date=oi_day, ibkr_agreement=agree, ibkr_refreshed=_now())
        _write_json(sp, summ)
    print(f"surface chains: {f.name} — IBKR OI ({oi_day}) on {n:,} of {len(df):,} contracts; "
          f"IBKR gap median |d| {agree.get('median_abs_pts')} pts on {agree.get('n')} contracts", flush=True)


def take_lock(out_dir: Path) -> Path | None:
    """mkdir lock with a PID inside; a dead holder's lock is cleared. None = a live pull holds it."""
    lock = out_dir / ".pull.lock"
    out_dir.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            lock.mkdir()
            (lock / "pid").write_text(str(os.getpid()))
            return lock
        except FileExistsError:
            try:
                pid = int((lock / "pid").read_text().strip())
                os.kill(pid, 0)
                return None
            except (OSError, ValueError):
                for f in lock.glob("*"):
                    f.unlink(missing_ok=True)
                lock.rmdir()
    return None


def newest(out_dir: Path) -> Path | None:
    files = sorted(out_dir.glob("20??-??-??.parquet"))
    return files[-1] if files else None


# ---------------------------------------------------------------- main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--symbols", default="", help="comma list instead of the universe")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out-dir", default=str(OUT_DIR))
    ap.add_argument("--assemble-only", nargs="?", const="latest", default=None, metavar="SESSION")
    ap.add_argument("--oi-only", action="store_true", help="re-join IBKR OI into the newest file")
    ap.add_argument("--force", action="store_true", help="ignore the settled / session gate")
    ap.add_argument("--refresh-meta", action="store_true")
    ap.add_argument("--refetch", action="store_true", help="pull again although this session is banked")
    args = ap.parse_args(argv)
    out_dir = Path(args.out_dir)
    raw_dir = out_dir / "raw"
    ckpt = out_dir / "checkpoint.json"
    t_start = time.time()

    if args.oi_only:
        f = newest(out_dir)
        if f is None:
            print("oi-only: no surface chain banked yet", flush=True)
            return 0
        refresh_ibkr(f, out_dir)
        return 0

    import engine_options_tv_us as TV
    import common
    as_of_str = common.load_meta()["as_of"]
    as_of = dt.date.fromisoformat(as_of_str)
    clock = TV.quote_clock()
    session = clock["quote_session"]
    print(f"surface chains: panel as_of {as_of_str}; quotes session {session} {clock['quote_state']}",
          flush=True)

    dest = out_dir / f"{session}.parquet"
    if not args.assemble_only and dest.exists() and not args.refetch:
        print(f"surface chains: {dest.name} already banked — re-joining IBKR OI only", flush=True)
        refresh_ibkr(dest, out_dir)
        return 0

    lock = take_lock(out_dir)
    if lock is None:
        print("surface chains: SKIP — another pull holds data/surface_chains/.pull.lock", flush=True)
        return 2
    try:
        return _run(args, out_dir, raw_dir, ckpt, t_start, as_of, as_of_str, clock, session, TV, common)
    finally:
        for f in lock.glob("*"):
            f.unlink(missing_ok=True)
        lock.rmdir()


def _run(args, out_dir, raw_dir, ckpt, t_start, as_of, as_of_str, clock, session, TV, common) -> int:
    if args.assemble_only:
        src = (sorted(raw_dir.glob("20??-??-??.parquet"))[-1:] if args.assemble_only == "latest"
               else [raw_dir / f"{args.assemble_only}.parquet"])
        if not src or not src[0].exists():
            print(f"FATAL: no raw pull to assemble ({src})", flush=True)
            return 1
        raw = pd.read_parquet(src[0])
        session = str(raw["quote_session"].iloc[0])
        spots = raw.groupby("symbol")["spot"].first().to_dict()
        stats = {"mode": "assemble-only", "raw": src[0].name}
    else:
        if not args.force and (clock["quote_state"] != "settled" or session != as_of_str or pre_open()):
            why = ("quotes are intraday" if clock["quote_state"] != "settled"
                   else "pre-open quotes on TradingView" if pre_open()
                   else f"quote session {session} != panel {as_of_str} (close job not in yet)")
            print(f"surface chains: SKIP — {why}; a later run banks it", flush=True)
            return 2
        universe = common.load_universe()
        panel = TV.load_us_panel(universe)
        syms = TV.us_universe(universe, panel)
        n_universe = len(syms)
        if args.symbols:
            want = {s.strip().upper() for s in args.symbols.split(",") if s.strip()}
            syms = [s for s in syms if s in want] + sorted(want - set(syms) & set(panel))
        if args.limit:
            syms = syms[:args.limit]
        qd = dt.date.fromisoformat(session)
        closes, same_day = {}, {}
        for s in syms:
            df = panel[s] if s in panel else None
            if df is None or not len(df):
                continue
            same_day[s] = pd.Timestamp(df.index[-1]).date().isoformat() == session
            if same_day[s] or args.force:
                closes[s] = float(df["close"].iloc[-1])
        tv_map = TV.load_tv_map()
        meta = TV.load_meta()
        stats = {"mode": "pull", "universe": n_universe, "attempted": len(syms)}
        stats["meta"] = TV.refresh_meta(syms, tv_map, as_of, meta, force=args.refresh_meta)
        book = meta.get("symbols", {})
        plan = {}
        for s in syms:
            e = book.get(s) or {}
            if not e.get("opt") or s not in closes:
                continue
            exps = plan_surface(e.get("exps", []), qd)
            if exps:
                plan[s] = {"tv": e["tv"], "root": e["root"], "pull": exps}
        n_pairs = sum(len(d["pull"]) for d in plan.values())
        print(f"plan: {len(plan)} names, {n_pairs} (root, expiry) pairs "
              f"(median {np.median([len(d['pull']) for d in plan.values()]) if plan else 0:.0f}/name)",
              flush=True)
        tv_spots = TV.fetch_spots({s: d["tv"] for s, d in plan.items()})
        bad = sorted(s for s in plan if s in tv_spots and abs(tv_spots[s] / closes[s] - 1) > SPOT_MAX_DEV)
        for s in bad:
            plan.pop(s)
        stats["spot_mismatch"] = bad
        # The panel's settled close is the spot (same clock as closing quotes). A forced run on a
        # session the panel does not carry yet (hand runs only) takes TradingView's last instead.
        spots = {s: (closes[s] if same_day.get(s) or s not in tv_spots else tv_spots[s]) for s in plan}
        stats["spot_from_tv"] = int(sum(1 for s in plan if not same_day.get(s) and s in tv_spots))
        t0 = time.time()
        import engine_options_india as IN
        raw = pull(plan, IN.scan_chunk, ckpt_path=ckpt)
        stats["scan_seconds"] = round(time.time() - t0, 1)
        if raw.empty:
            print("FATAL: scan2 returned no rows", flush=True)
            _write_json(ckpt, {"stage": "failed", "at": _now(), "why": "no rows"})
            return 1
        S = raw["symbol"].map(spots)
        raw = raw[(raw["strike"] >= RAW_BAND[0] * S) & (raw["strike"] <= RAW_BAND[1] * S)].copy()
        raw["spot"] = raw["symbol"].map(spots)
        raw["tv_spot"] = raw["symbol"].map(tv_spots)
        for k in ("quote_session", "quote_state", "quote_time_utc"):
            raw[k] = clock[k]
        _write_parquet(raw, raw_dir / f"{session}.parquet")
        _prune_raw(raw_dir)
        print(f"wrote raw/{session}.parquet ({len(raw):,} contracts)", flush=True)

    _write_json(ckpt, {"stage": "assemble", "at": _now(), "pid": os.getpid()})
    t1 = time.time()
    df = assemble(raw, spots, session)
    df, oi_day, n_oi = join_oi(df, session)
    dest = out_dir / f"{session}.parquet"
    _write_parquet(df, dest)
    stats["assemble_seconds"] = round(time.time() - t1, 1)
    cov = coverage(df)
    agree = ibkr_agreement(df, session)
    summary = {"session": session, "as_of": as_of_str, **{k: clock[k] for k in ("quote_state", "quote_time_utc")},
               "file": str(dest.relative_to(config.ROOT)) if str(dest).startswith(str(config.ROOT)) else str(dest),
               "rows": int(len(df)), "bytes": dest.stat().st_size, "oi_from_ibkr": n_oi, "oi_date": oi_day,
               "coverage": cov, "ibkr_agreement": agree, **stats,
               "runtime_s": round(time.time() - t_start, 1), "finished": _now()}
    _write_json(out_dir / "run_summary.json", summary)
    _write_json(ckpt, {"stage": "done", "at": _now(), "rows": int(len(df)), "session": session})
    print(f"wrote {dest.name}: {len(df):,} contracts, {cov.get('names_with_iv')} names with IV, "
          f"median {cov.get('median_expiries')} expiries / {cov.get('median_otm_quotes')} OTM quotes; "
          f"IBKR gap median |d| {agree.get('median_abs_pts')} pts on {agree.get('n')} contracts; "
          f"{summary['runtime_s']:.0f}s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
