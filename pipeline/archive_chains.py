"""archive_chains.py — consolidate banked per-strike chains into one parquet per day.

WHAT THIS IS. engine_options_ibkr.save_chain_snapshot banks every fetched
contract as data/chain_history/<date>/<SYM>.parquet (one small file per
symbol-day, so a run that dies halfway leaves a readable partial day). That
per-symbol layout is the right WRITE format and the wrong READ format: a year
of it is ~150k tiny files. This step folds each day directory into a single
normalized, append-only ledger file:

    data/chain_history/YYYY-MM-DD.parquet     (one row per contract)

with columns: date, symbol, expiry, dte, strike, right, bid, ask, mid, last,
iv, oi, volume, delta, spot, iv_src.
  - iv     : decimal implied vol as banked (streamed greeks where the feed sent
             them, engine-inverted from prices otherwise — see fill_iv_from_prices)
  - iv_src : SYMBOL-level provenance of the near-expiry ATM vol ('chain' =
             streamed greeks, 'close' = inverted from prices), copied from the
             engine checkpoint when its as_of matches this day; NA otherwise.
             It is NOT per-row — the engine does not mark individual fills.
  - delta  : always NA today (the engine keeps no per-contract greeks); the
             column exists so the schema never shifts under a future capture.
  - mid    : (bid+ask)/2 where both sides exist and ask >= bid, else NA.

RE-RUN SAFETY. A ladder session can fetch in several attempts (checkpoint
resume), so a day directory can grow between calls. Each call re-merges the
directory into the day file, deduping on (symbol, expiry, strike, right) with
the NEWEST write winning — running it twice is a no-op. Writes are
tmp-then-rename so a killed run can never leave a corrupt ledger file.

WHY THE DAY DIRECTORIES ARE NOT DELETED ON CONSOLIDATION.
engine_options_strategies.py reads its chains from the LATEST day DIRECTORY
(and OPT_CHAIN_STORE consumers may too), so the directory layout is a live
interface, not scratch. --prune-days N removes only directories that are (a)
strictly older than the newest day directory, (b) more than N days old by
name, and (c) verified: every symbol file's rows are present in the
consolidated ledger. Anything unverifiable is left alone with a warning.

Soft-fail contract (same as every derived engine in run_options.sh): a bad
symbol file is skipped with a warning, a bad day is skipped with a warning,
and the exit code is non-zero only when a day that had data failed — so the
caller's `|| echo WARN` fires, and a disk hiccup can never sink the options run.

Usage:
    archive_chains.py [--date YYYY-MM-DD] [--prune-days N]
    (no --date: every day directory under the store is consolidated)
    OPT_CHAIN_STORE=<dir> overrides the store root, same knob the strategy
    engine honours — used by tests to run against a scratch copy.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config

CHAIN_STORE = Path(os.environ.get("OPT_CHAIN_STORE", config.DATA_DIR / "chain_history"))
CHECKPOINT = config.DATA_DIR / "options_ibkr_checkpoint.json"
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

COLUMNS = ["date", "symbol", "expiry", "dte", "strike", "right", "bid", "ask",
           "mid", "last", "iv", "oi", "volume", "delta", "spot", "iv_src"]

# save_chain_snapshot's column names -> ledger names
RENAME = {"impliedVolatility": "iv", "lastPrice": "last", "openInterest": "oi",
          "as_of": "date"}


def iv_src_map(day: str) -> dict[str, str]:
    """Symbol -> 'chain'/'close' from the engine checkpoint, if it is this day's."""
    try:
        ck = json.loads(CHECKPOINT.read_text())
        if ck.get("as_of") != day:
            return {}
        return {s: v["near_iv_src"] for s, v in ck.get("chains", {}).items()
                if isinstance(v, dict) and v.get("near_iv_src")}
    except Exception:                                    # noqa: BLE001 - enrichment only
        return {}


def normalize(df: pd.DataFrame, day: str, src: dict[str, str]) -> pd.DataFrame:
    """One per-symbol snapshot frame -> ledger schema."""
    df = df.rename(columns=RENAME)
    for c in COLUMNS:
        if c not in df.columns:
            df[c] = pd.NA
    df["date"] = day
    # expiry arrives as IBKR's YYYYMMDD; the ledger speaks ISO like everything else
    e = df["expiry"].astype(str)
    df["expiry"] = e.where(~e.str.fullmatch(r"\d{8}"),
                           e.str[:4] + "-" + e.str[4:6] + "-" + e.str[6:])
    for c in ("strike", "bid", "ask", "last", "iv", "oi", "volume", "delta", "spot"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
        # IBKR's "no quote" sentinel is -1; nothing here is legitimately negative
        df.loc[df[c] < 0, c] = pd.NA
    df["dte"] = pd.to_numeric(df["dte"], errors="coerce").astype("Int32")
    ok = df["bid"].notna() & df["ask"].notna() & (df["ask"] >= df["bid"])
    df["mid"] = ((df["bid"] + df["ask"]) / 2).where(ok)
    df["iv_src"] = df["symbol"].map(src) if src else pd.NA
    return df[COLUMNS]


def consolidate(day: str) -> tuple[int, int] | None:
    """Merge <store>/<day>/*.parquet into <store>/<day>.parquet. -> (rows, bytes)."""
    ddir = CHAIN_STORE / day
    files = sorted(ddir.glob("*.parquet"), key=lambda p: p.stat().st_mtime)
    if not files:
        return None
    src = iv_src_map(day)
    frames, skipped = [], 0
    out_path = CHAIN_STORE / f"{day}.parquet"
    if out_path.exists():                       # earlier consolidation: merge into it
        try:
            frames.append(pd.read_parquet(out_path)[COLUMNS])
        except Exception as e:                               # noqa: BLE001
            print(f"WARN: existing {out_path.name} unreadable ({type(e).__name__}) "
                  f"— rebuilding it from the day directory", flush=True)
    for f in files:                             # mtime order: newest fetch wins dedupe
        try:
            frames.append(normalize(pd.read_parquet(f), day, src))
        except Exception as e:                               # noqa: BLE001
            skipped += 1
            print(f"WARN: {day}/{f.name} skipped ({type(e).__name__}: {e})", flush=True)
    if not frames:
        raise RuntimeError(f"{day}: all {len(files)} symbol files unreadable")
    out = (pd.concat(frames, ignore_index=True)
             .drop_duplicates(["symbol", "expiry", "strike", "right"], keep="last")
             .sort_values(["symbol", "expiry", "strike", "right"],
                          ignore_index=True))
    tmp = CHAIN_STORE / f".{day}.parquet.tmp"
    out.to_parquet(tmp, index=False)
    os.replace(tmp, out_path)                   # atomic: never a half-written ledger
    if skipped:
        print(f"WARN: {day}: {skipped} symbol file(s) skipped", flush=True)
    return len(out), out_path.stat().st_size


def prune(days: list[str], keep_days: int) -> None:
    """Delete day DIRECTORIES already folded into their ledger file — never the
    newest one (the strategy engine reads it), never anything unverified."""
    if not days:
        return
    newest = max(days)
    floor = (dt.date.today() - dt.timedelta(days=keep_days)).isoformat()
    for day in days:
        if day >= newest or day > floor:
            continue
        ddir, fpath = CHAIN_STORE / day, CHAIN_STORE / f"{day}.parquet"
        try:
            led = pd.read_parquet(fpath, columns=["symbol"])
            have = led["symbol"].value_counts()
            for f in ddir.glob("*.parquet"):
                sym_rows = len(pd.read_parquet(f, columns=["strike"]))
                if have.get(f.stem, 0) < sym_rows:
                    raise RuntimeError(f"{f.stem}: dir has {sym_rows} rows, "
                                       f"ledger holds {have.get(f.stem, 0)}")
            shutil.rmtree(ddir)
            print(f"pruned {day}/ (all rows verified in {fpath.name})", flush=True)
        except Exception as e:                               # noqa: BLE001
            print(f"WARN: not pruning {day}/ — {e}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="one day (YYYY-MM-DD); default: every day dir")
    ap.add_argument("--prune-days", type=int, default=0, metavar="N",
                    help="after consolidating, delete verified day dirs older "
                         "than N days (0 = never)")
    a = ap.parse_args()

    if not CHAIN_STORE.exists():
        print(f"chain archive: nothing to do ({CHAIN_STORE} does not exist)")
        return 0
    days = sorted(p.name for p in CHAIN_STORE.iterdir()
                  if p.is_dir() and DAY_RE.match(p.name))
    if a.date:
        days = [d for d in days if d == a.date]
    if not days:
        print(f"chain archive: no day directories to consolidate"
              + (f" for {a.date}" if a.date else ""))
        return 0

    failed = 0
    for day in days:
        try:
            res = consolidate(day)
            if res:
                n, size = res
                print(f"chain archive: {day}.parquet — {n} contracts, "
                      f"{size/1024:.0f} KB", flush=True)
        except Exception as e:                               # noqa: BLE001
            failed += 1
            print(f"WARN: chain archive failed for {day}: {e}", flush=True)
    if a.prune_days > 0:
        prune(days, a.prune_days)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
