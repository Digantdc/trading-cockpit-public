"""macro_history.py — the history store behind the Macro tab's Δ columns.

WHY THIS FILE EXISTS. fetch_country_macro writes one LEVEL per market per
series: India's 10-year is 6.9%, its CPI is 4.5%. A level answers "where is
it"; the question the Macro tab is built around is "which way is it moving and
how fast" — is this country's borrowing cost rising, is inflation cooling, is
debt building. That needs history, and the scanner API serves exactly one bar.
So this module owns a small long store — data/macro_history.parquet
(date, symbol, close) — seeded once over the TradingView chart websocket and
kept current by a nightly append, plus the change math both the fetcher and
any later consumer computes from it.

TWO CADENCES, TWO KINDS OF CHANGE. The sovereign tenors (TVC:xx01Y…30Y) are
genuinely daily series: ~2600 bars back to 2016, so a horizon is a BAR COUNT (1D=1,
1M=21, 12M=252, 60M=1260 — the same ladder engine_fx's board uses) and the
change is a level difference, quoted in basis points. Every ECONOMICS series is
periodic: CPI prints monthly, GDP growth quarterly, government debt/GDP
annually. Differencing those by bar count would compare July's CPI with the
print from three years ago and call it "1 month". So a periodic change is
either "latest print minus the newest print at least N years older" (the 12M…
60M chips, a genuine calendar comparison) or "latest print minus the previous
print" (the 1D…6M chips — labelled 'vs prior print', because a monthly series
has nothing to say about a week).

APPEND IS DELIBERATELY NOT "REFRESH EVERYTHING". 540 symbols a night over a
polite anonymous socket is ~15 minutes for a store whose ECONOMICS half moves
once a month. So the nightly pass always refreshes the daily tenors and only
touches a periodic symbol once its newest print is `--stale-days` old — which
self-spreads the load, since a monthly series goes quiet for three weeks after
each print. `--max-symbols` caps the worst night. It never raises: a bad night
prints WARN and leaves the store alone, exactly like patch_india_macro.

CLI:
  --seed [--bars N] [--detach] [--from-parquet F]   full history pull, resumable
                       from data/macro_history_seed.json (done + failed symbols)
  --append [--bars 10] [--stale-days 25] [--max-symbols 260]   nightly, never raises
  --status             cheap progress read (no network)
"""
import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
import config
import tv_ws_history

STORE = config.DATA_DIR / "macro_history.parquet"
CHECKPOINT = config.DATA_DIR / "macro_history_seed.json"
SEED_LOG = config.ROOT / "logs" / "macro_history_seed.log"

# Board change horizons: label -> trading-session lookback. Mirrors
# engine_fx.BOARD_HORIZONS deliberately (that file is not imported: importing an
# engine to read one constant drags its module-level work into every caller).
BOARD_HORIZONS = {"1D": 1, "1W": 5, "1M": 21, "3M": 63, "6M": 126,
                  "12M": 252, "24M": 504, "36M": 756, "48M": 1008, "60M": 1260}
# Calendar horizons for periodic series: label -> months back. The short chips
# have no calendar meaning on a monthly/quarterly print, so they carry the
# "previous print" comparison instead (chg_kind 'prior_print').
CALENDAR_MONTHS = {"12M": 12, "24M": 24, "36M": 36, "48M": 48, "60M": 60}
PRIOR_PRINT_HORIZONS = ["1D", "1W", "1M", "3M", "6M"]
# How much older than the target date a print may be and still count as the
# comparison. Generous enough for an annual series (its print sits up to a year
# before the target) and tight enough that a store which simply does not reach
# back far enough returns null rather than a silently mislabelled change.
BASIS_TOLERANCE_DAYS = 400


# ---------------------------------------------------------------- symbol list
def symbols():
    """Every symbol the store carries: the five sovereign tenors and every
    ECONOMICS series fetch_country_macro ships, for all 20 markets."""
    import fetch_country_macro as fcm
    isos = [v[0] for v in fcm.ISO.values()]
    out = [f"TVC:{i}{t}" for i in isos for t in fcm.TENORS]
    out += [f"ECONOMICS:{i}{s}" for i in isos for s in fcm.ECON]
    out += lens_symbols()
    return list(dict.fromkeys(out))


def lens_symbols():
    """The Home country lens's daily market series (benchmark index, implied-vol
    index, DXY — build_country_lens.LENS). Daily bars like the TVC tenors, so
    the nightly append refreshes them every night rather than on staleness."""
    try:
        import build_country_lens as bcl
        return bcl.lens_symbols()
    except Exception as e:                      # never let the lens break the store
        print(f"WARN: lens symbols unavailable: {type(e).__name__}: {e}")
        return []


# ---------------------------------------------------------------- store I/O
def load_store(path=None):
    """symbol -> pd.Series(close) indexed by date, ascending. {} if unseeded.
    `path` resolves at CALL time, not import time — a default of STORE binds the
    module global once and silently ignores every later override (which is how
    the first unit test wrote its fixture into the live store)."""
    path = Path(path or STORE)
    if not path.exists():
        return {}
    df = pd.read_parquet(path)
    df["date"] = pd.to_datetime(df["date"])
    df = df.dropna(subset=["close"]).sort_values(["symbol", "date"])
    return {sym: g.set_index("date")["close"] for sym, g in df.groupby("symbol")}


def upsert(long_df, path=None):
    """Replace (symbol,date) rows and keep the rest — same upsert shape as
    tv_ws_history._patch_macro_parquet, creating the store on first seed.
    `path` resolves at call time (see load_store)."""
    path = Path(path or STORE)
    new = long_df[["symbol", "date", "close"]].copy()
    new["date"] = pd.to_datetime(new["date"])
    new["symbol"] = new["symbol"].astype(str)
    new["close"] = pd.to_numeric(new["close"], errors="coerce")
    new = new.dropna(subset=["close"]).drop_duplicates(["symbol", "date"], keep="last")
    if new.empty:
        return 0
    if path.exists():
        df = pd.read_parquet(path)
        df["date"] = pd.to_datetime(df["date"])
        key = pd.MultiIndex.from_frame(df[["symbol", "date"]])
        df = df[~key.isin(pd.MultiIndex.from_frame(new[["symbol", "date"]]))]
        df = pd.concat([df, new], ignore_index=True)
    else:
        df = new
    df = (df[["date", "symbol", "close"]]
          .sort_values(["symbol", "date"]).reset_index(drop=True))
    common.guarded_to_parquet(df, path, index=False)
    return len(new)


# ---------------------------------------------------------------- checkpoint
def _ck_load():
    if CHECKPOINT.exists():
        try:
            return json.loads(CHECKPOINT.read_text())
        except Exception:
            pass
    return {"started": None, "updated": None, "bars": None, "total": None,
            "done": [], "failed": {}, "rows": 0, "finished": False}


def _ck_save(ck):
    ck["updated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    CHECKPOINT.write_text(json.dumps(ck, indent=1))


# ---------------------------------------------------------------- seed
def seed(bars=2600, chunk=12, concurrency=3, gap=0.3, timeout=25,
         from_parquet=None, only=None, max_fail=2):
    """Pull deep history for every store symbol, writing after each chunk.

    Resumable: symbols already in the checkpoint's `done` list are skipped, and
    a symbol that has failed `max_fail` seed passes is treated as not served by
    the vendor (TW household debt, HK capacity utilisation and friends) rather
    than retried forever. Run it detached — see --detach."""
    want = list(only) if only else symbols()
    ck = _ck_load()
    ck["started"] = ck.get("started") or datetime.now(timezone.utc).isoformat(timespec="seconds")
    ck["bars"], ck["total"], ck["finished"] = bars, len(want), False
    done, failed = set(ck.get("done") or []), dict(ck.get("failed") or {})

    # Reuse a parquet another job already pulled (the series probe's scratch
    # history) instead of asking the socket for the same 2600 bars twice.
    if from_parquet and Path(from_parquet).exists():
        src = pd.read_parquet(from_parquet)
        src = src[src["symbol"].isin(want)]
        if not src.empty:
            n = upsert(src)
            got = sorted(src["symbol"].unique())
            done |= set(got)
            ck["done"] = sorted(done)
            ck["rows"] = ck.get("rows", 0) + n
            _ck_save(ck)
            print(f"reused {len(got)} symbols / {n} rows from {Path(from_parquet).name}",
                  flush=True)

    todo = [s for s in want if s not in done and failed.get(s, 0) < max_fail]
    print(f"seed: {len(todo)} symbols to pull ({len(done)} done, "
          f"{len(want) - len(todo) - len(done)} written off), {bars} bars, "
          f"concurrency {concurrency}", flush=True)
    t0 = time.time()
    for k in range(0, len(todo), chunk):
        batch = todo[k:k + chunk]
        try:
            df = tv_ws_history.pull_daily(batch, n_bars=bars, concurrency=concurrency,
                                          timeout=timeout, retries=1, gap=gap)
        except Exception as e:
            print(f"  WARN chunk {k // chunk + 1} pull failed: {type(e).__name__}: {e}",
                  flush=True)
            for s in batch:
                failed[s] = failed.get(s, 0) + 1
            ck["failed"] = failed
            _ck_save(ck)
            continue
        got = sorted(df["symbol"].unique()) if not df.empty else []
        n = upsert(df) if got else 0
        done |= set(got)
        for s in batch:
            if s not in got:
                failed[s] = failed.get(s, 0) + 1
        ck["done"], ck["failed"] = sorted(done), failed
        ck["rows"] = ck.get("rows", 0) + n
        _ck_save(ck)
        print(f"  chunk {k // chunk + 1}/{(len(todo) + chunk - 1) // chunk}: "
              f"{len(got)}/{len(batch)} symbols, {n} rows, "
              f"{len(done)}/{len(want)} total, {time.time() - t0:.0f}s", flush=True)

    ck["finished"] = True
    _ck_save(ck)
    dead = sorted(s for s, n in failed.items() if n >= max_fail and s not in done)
    print(f"seed finished: {len(done)}/{len(want)} symbols in store, "
          f"{len(dead)} unavailable, {time.time() - t0:.0f}s", flush=True)
    if dead:
        print("  unavailable: " + ", ".join(dead), flush=True)
    return ck


def detach(argv):
    """Re-launch this script's --seed in its own session under nohup so a long
    pull outlives the shell that started it (owner directive: long jobs are
    detached OS processes with file checkpoints, not supervised turn by turn)."""
    SEED_LOG.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(Path(__file__).resolve())] + \
          [a for a in argv if a != "--detach"]
    with open(SEED_LOG, "a") as log:
        log.write(f"\n=== seed started {datetime.now(timezone.utc).isoformat()} ===\n")
        log.flush()
        p = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT,
                             start_new_session=True)
    print(f"detached seed pid {p.pid} -> {SEED_LOG}")
    return p.pid


# ---------------------------------------------------------------- append
def append(bars=10, stale_days=25, max_symbols=260, concurrency=4, gap=0.25):
    """Nightly refresh. NEVER RAISES — prints a WARN line and returns so a bad
    night cannot break run_all.sh. Refreshes every daily tenor plus only those
    periodic ECONOMICS series whose newest print is `stale_days` old, which is
    what keeps a 540-symbol store to a couple of hundred pulls a night."""
    t0 = time.time()
    try:
        store = load_store()
        if not store:
            print("WARN: macro_history append — store is unseeded, nothing to do "
                  "(run --seed --detach first)")
            return
        today = pd.Timestamp.utcnow().tz_localize(None).normalize()
        daily, stale = [], []
        lens = set(lens_symbols())
        new = sorted(lens - set(store))              # a lens symbol added since the seed
        if new:
            dn = tv_ws_history.pull_daily(new, n_bars=800, concurrency=concurrency,
                                          timeout=20, retries=1, gap=gap)
            if not dn.empty:
                print(f"macro_history append: seeded {dn['symbol'].nunique()}/{len(new)} "
                      f"new lens symbols, {upsert(dn)} rows")
        for sym, s in store.items():
            age = (today - s.index[-1]).days
            if sym.startswith("TVC:") or sym in lens:
                daily.append(sym)
            elif age >= stale_days:
                stale.append((age, sym))
        stale.sort(reverse=True)                      # oldest print first
        want = daily + [s for _, s in stale]
        want = want[:max_symbols]
        if not want:
            print("macro_history append: nothing due")
            return
        df = tv_ws_history.pull_daily(want, n_bars=bars, concurrency=concurrency,
                                      timeout=20, retries=1, gap=gap)
        got = sorted(df["symbol"].unique()) if not df.empty else []
        if not got:
            print(f"WARN: macro_history append got 0 rows for {len(want)} symbols")
            return
        n = upsert(df)
        missing = [s for s in want if s not in got]
        msg = (f"macro_history append: {len(got)}/{len(want)} symbols "
               f"({len(daily)} daily + {len(want) - len(daily)} stale periodic), "
               f"{n} rows upserted, {time.time() - t0:.0f}s")
        if missing:
            msg += f" | WARN {len(missing)} missing: {missing[:8]}"
        print(msg)
    except Exception as e:
        print(f"WARN: macro_history append failed: {type(e).__name__}: {e}")


# ---------------------------------------------------------------- change math
def daily_change(s, horizon, scale=1.0, nd=1):
    """(change, basis date) for a daily series over a BAR-COUNT horizon.
    scale=100 turns a yield level difference in % into basis points."""
    n = BOARD_HORIZONS.get(horizon)
    if s is None or n is None or len(s) <= n:
        return None, None
    prev = s.iloc[-1 - n]
    return (common.rnd((float(s.iloc[-1]) - float(prev)) * scale, nd),
            s.index[-1 - n].date().isoformat())


def periodic_change(s, horizon, nd=2):
    """(change, basis date) for a monthly/quarterly/annual print series.

    12M…60M compare the latest print with the newest print at least N years
    older (a real calendar change, in the series' own units). 1D…6M have no
    calendar meaning on a series that prints monthly, so they carry the change
    against the PREVIOUS PRINT — the fetcher labels those 'vs prior print'."""
    if s is None or len(s) < 2:
        return None, None
    last_d, last_v = s.index[-1], float(s.iloc[-1])
    if horizon in PRIOR_PRINT_HORIZONS:
        return common.rnd(last_v - float(s.iloc[-2]), nd), s.index[-2].date().isoformat()
    months = CALENDAR_MONTHS.get(horizon)
    if months is None:
        return None, None
    target = last_d - pd.DateOffset(months=months)
    prior = s[s.index <= target]
    if prior.empty:
        return None, None
    basis_d = prior.index[-1]
    if (target - basis_d).days > BASIS_TOLERANCE_DAYS:
        return None, None                      # history does not reach back
    return common.rnd(last_v - float(prior.iloc[-1]), nd), basis_d.date().isoformat()


def align_monthly_to_daily(daily_idx, monthly):
    """Carry a monthly print forward onto a daily index — what a real yield
    needs, since CPI prints once a month and the 10-year moves every day."""
    if monthly is None or monthly.empty:
        return None
    return monthly.reindex(monthly.index.union(daily_idx)).ffill().reindex(daily_idx)


def status():
    ck = _ck_load()
    print(f"checkpoint: {len(ck.get('done') or [])}/{ck.get('total')} symbols, "
          f"finished={ck.get('finished')}, updated={ck.get('updated')}")
    if not STORE.exists():
        print("store: MISSING")
        return
    df = pd.read_parquet(STORE)
    df["date"] = pd.to_datetime(df["date"])
    tvc = df[df["symbol"].str.startswith("TVC:")]
    eco = df[df["symbol"].str.startswith("ECONOMICS:")]
    print(f"store: {len(df):,} rows, {df['symbol'].nunique()} symbols, "
          f"{df['date'].min().date()} -> {df['date'].max().date()}, "
          f"{STORE.stat().st_size / 1e6:.1f} MB")
    print(f"  tenors {tvc['symbol'].nunique()} symbols / {len(tvc):,} rows | "
          f"economics {eco['symbol'].nunique()} symbols / {len(eco):,} rows")
    fail = {s: n for s, n in (ck.get("failed") or {}).items()
            if s not in set(ck.get("done") or [])}
    if fail:
        print(f"  unavailable ({len(fail)}): {sorted(fail)[:12]}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seed", action="store_true")
    ap.add_argument("--append", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--detach", action="store_true", help="run --seed under nohup")
    ap.add_argument("--bars", type=int, default=None)
    ap.add_argument("--chunk", type=int, default=12)
    ap.add_argument("--concurrency", type=int, default=3)
    ap.add_argument("--gap", type=float, default=0.3)
    ap.add_argument("--stale-days", type=int, default=25)
    ap.add_argument("--max-symbols", type=int, default=260)
    ap.add_argument("--from-parquet", type=str, default=None)
    ap.add_argument("--only", type=str, default=None, help="comma-separated symbols")
    args = ap.parse_args()

    only = [s.strip() for s in args.only.split(",")] if args.only else None
    if args.status:
        status()
    elif args.detach:
        detach(sys.argv[1:])
    elif args.seed:
        seed(bars=args.bars or 2600, chunk=args.chunk, concurrency=args.concurrency,
             gap=args.gap, from_parquet=args.from_parquet, only=only)
    elif args.append:
        append(bars=args.bars or 10, stale_days=args.stale_days,
               max_symbols=args.max_symbols)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
