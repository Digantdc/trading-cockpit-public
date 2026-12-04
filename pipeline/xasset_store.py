"""Cross-asset deep history store for the Macro insight layer (2026-09-25).

One long parquet, data/xasset_history.parquet, holding daily (and weekly /
monthly report-dated) bars for every symbol in pipeline/xasset_symbols.json.
It lives in data/ and is NEVER published (no 25 MiB deploy limit applies).

Columns
  symbol         str     TV ticker exactly as requested ("NSE:NIFTY", bare "BCOM").
                         Back-adjusted continuous futures are DISTINCT symbols with
                         the suffix "@adj" ("NYMEX:CL1!@adj" = resolve_symbol with
                         {"backadjustment":"default"}); the unadjusted series keeps
                         the plain name ("NYMEX:CL1!"). Never pct_change an @adj
                         level (it goes negative: BRN1!@adj min -55); use
                         insights_lib.roll_free_returns(adj, unadj).
  session_date   datetime64[ns] (midnight, naive) -- see SESSION-DATE CONVENTION
  open/high/low/close/volume  float64
  source         str     'tv_ws' (seeded here), 'tv_ws_backadj' (@adj),
                         'probe:<file>' (imported from a Phase-1 lane probe)
  fetched_at_utc datetime64[ns] naive UTC -- when the bar was pulled
  bar_open_utc   datetime64[ns] naive UTC -- TV bar timestamp (NaT for imports)
  final          bool    False while the bar may still be in progress (the
                         session had not closed when it was fetched). Readers
                         default to final-only; the nightly upsert overwrites it.

SESSION-DATE CONVENTION (one rule)
  session_date = the trading date TV assigns to the bar:
    'utc'            crypto / 24-7 series: the UTC calendar date of the bar ts
                     (TV stamps crypto bars 00:00 UTC).
    'ts+6h'          CME/CBOT/COMEX/NYMEX/ICE futures, FX, TVC yields/DXY/GOLD:
                     UTC date of (bar ts + 6 h). These bars open the evening
                     before (21:00-23:00 UTC), so the plain UTC date is a day early.
    'exchange_local' cash equities/indices/ETFs, CBOE vol, breadth, FRED/COT/
                     ECONOMICS report dates: the exchange-local date of the bar.
  Probe 2026-09-25 (54 symbols, one per prefix): every TV daily ts falls at
  00:00-14:00 UTC (exchange-local sessions and report dates) or 21:00-23:00 UTC
  (evening-open sessions). On that set all three rules reduce to
  UTC-date(ts + 6 h), which is also what the Phase-1 probes stored
  (tv_ws_history.pull_daily = local SGT date = ts + 8 h; identical unless a ts
  falls in 16:00-18:00 UTC, which never occurs -- session_date_from_ts() WARNs
  if one ever does). fut_backadj.parquet stored the plain UTC date and is
  re-derived from its ts column on import.
"""
from __future__ import annotations

import datetime as dt
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402
import common  # noqa: E402

STORE = config.DATA_DIR / "xasset_history.parquet"
REGISTRY = Path(__file__).resolve().parent / "xasset_symbols.json"
STATE = config.DATA_DIR / "xasset_seed_state.json"
BAK_SUFFIX = ".bak_2026-09-25_mi"

COLUMNS = ["symbol", "session_date", "open", "high", "low", "close", "volume",
           "source", "fetched_at_utc", "bar_open_utc", "final"]
KEY = ["symbol", "session_date"]
ADJ_SUFFIX = "@adj"
SHRINK_FLOOR = 0.99   # never shrink the store by >1% rows in one rewrite


# ----------------------------------------------------------------- registry
_REG_CACHE: dict | None = None


def registry(reload: bool = False) -> dict:
    """{symbol: meta} from pipeline/xasset_symbols.json ('symbols' block)."""
    global _REG_CACHE
    if _REG_CACHE is None or reload:
        _REG_CACHE = json.loads(REGISTRY.read_text())
    return _REG_CACHE["symbols"]


def registry_meta(symbol: str) -> dict:
    return registry().get(symbol, {})


def base_symbol(symbol: str) -> str:
    return symbol[:-len(ADJ_SUFFIX)] if symbol.endswith(ADJ_SUFFIX) else symbol


# ------------------------------------------------------- session-date rule
def session_date_from_ts(ts: float, rule: str) -> pd.Timestamp:
    """TV bar epoch (seconds, UTC) -> session_date under `rule`."""
    t = dt.datetime.fromtimestamp(float(ts), tz=dt.timezone.utc).replace(tzinfo=None)
    if rule == "utc":
        d = t.date()
    else:  # 'ts+6h' and 'exchange_local' (equivalent on every observed TV ts)
        if 16 <= t.hour < 18:
            print(f"WARN session_date: ambiguous bar hour {t:%H:%M} UTC (rule {rule})")
        d = (t + dt.timedelta(hours=6)).date()
        if rule == "ts+6h":
            d = roll_weekend(d)
    return pd.Timestamp(d)


def roll_weekend(d):
    """ts+6h sessions that open on a Friday evening close on the next Monday.
    Since 2026-05-29 CME crypto futures (BTC1!/BTC2!/ETH1!) trade 24/7 and TV
    prints ONE weekend bar opening Fri 21:00 UTC with no separate Monday bar;
    ts+6h would label it Saturday. Sat/Sun -> the following Monday."""
    wd = d.weekday()
    return d + dt.timedelta(days=(7 - wd)) if wd >= 5 else d


def bar_is_final(bar_open_utc: pd.Timestamp, fetched_at_utc: pd.Timestamp,
                 session_hours: float) -> bool:
    """A bar is final once its session has closed before the fetch time."""
    if pd.isna(bar_open_utc):
        return True
    return fetched_at_utc >= bar_open_utc + pd.Timedelta(hours=float(session_hours))


# -------------------------------------------------------------------- read
def read(symbols=None, start=None, end=None, columns=None, final_only=False) -> pd.DataFrame:
    """Long frame for `symbols` (None = all) using pyarrow filters, so the whole
    store is never materialised when a face needs a handful of series."""
    if not STORE.exists():
        return pd.DataFrame(columns=COLUMNS)
    filters = []
    if symbols is not None:
        symbols = [symbols] if isinstance(symbols, str) else list(symbols)
        filters.append(("symbol", "in", symbols))
    if start is not None:
        filters.append(("session_date", ">=", pd.Timestamp(start)))
    if end is not None:
        filters.append(("session_date", "<=", pd.Timestamp(end)))
    cols = None if columns is None else list(dict.fromkeys(["symbol", "session_date", "final"] + list(columns)))
    df = pd.read_parquet(STORE, columns=cols, filters=filters or None)
    if final_only and "final" in df.columns:
        df = df[df["final"].astype(bool)]
    return df.reset_index(drop=True)


def summary() -> pd.DataFrame:
    """Per-symbol first/last session, rows, last fetch (reads 4 columns only)."""
    df = read(columns=["fetched_at_utc"])
    if df.empty:
        return pd.DataFrame()
    g = df.groupby("symbol").agg(first=("session_date", "min"), last=("session_date", "max"),
                                 rows=("session_date", "size"), fetched=("fetched_at_utc", "max"))
    lastfinal = df[df["final"]].groupby("symbol")["session_date"].max().rename("last_final")
    return g.join(lastfinal)


# ------------------------------------------------------------------- write
def _normalise(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for c in COLUMNS:
        if c not in df.columns:
            df[c] = {"final": True, "volume": 0.0}.get(c, pd.NaT if c.endswith("_utc") else np.nan)
    df["symbol"] = df["symbol"].astype(str)
    df["source"] = df["source"].astype(str)
    df["session_date"] = pd.to_datetime(df["session_date"]).dt.normalize()
    for c in ("open", "high", "low", "close", "volume"):
        df[c] = pd.to_numeric(df[c], errors="coerce").astype("float64")
    for c in ("fetched_at_utc", "bar_open_utc"):
        df[c] = pd.to_datetime(df[c])
        if getattr(df[c].dt, "tz", None) is not None:
            df[c] = df[c].dt.tz_convert("UTC").dt.tz_localize(None)
        df[c] = df[c].astype("datetime64[ns]")
    df["final"] = df["final"].fillna(True).astype(bool)
    df = df[df["close"].notna()]
    return df[COLUMNS]


def backup_once(path: Path = STORE) -> Path | None:
    """Copy the store to <name>.bak_2026-09-25_mi once (never overwritten)."""
    b = path.with_name(path.name + BAK_SUFFIX)
    if path.exists() and not b.exists():
        shutil.copy2(path, b)
        return b
    return None


def _rebase_adj(old: pd.DataFrame, new: pd.DataFrame) -> tuple[pd.DataFrame, list]:
    """Back-adjusted (additive) series shift by the roll gap at every roll, so a
    fresh trailing pull no longer lines up with stored history. For each @adj
    symbol in `new`, measure the constant offset on overlapping sessions and
    add it to the stored older bars. Returns (old_rebased, notes)."""
    notes = []
    adj_syms = [s for s in new["symbol"].unique() if s.endswith(ADJ_SUFFIX)]
    for s in adj_syms:
        n = new[new.symbol == s].set_index("session_date")["close"]
        m = old.symbol == s
        o = old.loc[m].set_index("session_date")["close"]
        ov = n.index.intersection(o.index)
        if len(ov) < 3:
            continue
        d = (n.loc[ov] - o.loc[ov])
        off = float(d.median())
        if abs(off) < 1e-9:
            continue
        spread = float((d - off).abs().max())
        if spread > max(1e-6, 1e-4 * float(n.abs().median())):
            notes.append(f"WARN {s}: overlap offset not constant (median {off:+.4f}, max dev {spread:.4f}); not rebased")
            continue
        for c in ("open", "high", "low", "close"):
            old.loc[m, c] = old.loc[m, c] + off
        notes.append(f"rebased {s} history by {off:+.4f} (roll since last pull)")
    return old, notes


def upsert(new: pd.DataFrame, floor: float = SHRINK_FLOOR) -> dict:
    """Upsert rows by (symbol, session_date): new rows replace stored ones.
    Rewrites through common.guarded_to_parquet with a 99% row floor, so a bad
    read can never shrink the store by more than 1%. Returns a small report."""
    new = _normalise(new)
    if new.empty:
        return {"added": 0, "replaced": 0, "rows": None, "notes": []}
    if STORE.exists():
        old = pd.read_parquet(STORE)
        old = _normalise(old)
        old, notes = _rebase_adj(old, new)
        k_old = pd.MultiIndex.from_frame(old[KEY])
        k_new = pd.MultiIndex.from_frame(new[KEY])
        hit = k_old.isin(k_new)
        replaced = int(hit.sum())
        out = pd.concat([old[~hit], new], ignore_index=True)
    else:
        notes, replaced = [], 0
        out = new
    out = (out.drop_duplicates(KEY, keep="last")
              .sort_values(KEY).reset_index(drop=True))
    write_store(out, floor=floor)
    return {"added": int(len(new) - replaced), "replaced": replaced, "rows": int(len(out)), "notes": notes}


def write_store(out: pd.DataFrame, floor: float = SHRINK_FLOOR) -> None:
    """Floor-guarded ATOMIC rewrite: a frame with < floor x the on-disk rows is
    handed to common.guarded_to_parquet (which quarantines it and raises);
    otherwise it is written to <store>.tmp and os.replace()d, so a killed
    process can never leave a half-written store."""
    import os
    import pyarrow.parquet as pq
    if STORE.exists():
        existing = pq.ParquetFile(STORE).metadata.num_rows
        if existing > 0 and len(out) < floor * existing:
            common.guarded_to_parquet(out, STORE, floor=floor, index=False, row_group_size=65536)
            return
    tmp = STORE.with_name(STORE.name + ".tmp")
    out.to_parquet(tmp, index=False, row_group_size=65536)
    os.replace(tmp, STORE)
