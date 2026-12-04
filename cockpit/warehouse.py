"""cockpit/warehouse.py -- one DuckDB query surface over the platform's data.

WHY. A token audit (2026-09-25) found roughly 4,700 ad-hoc python/jq one-liners
across sessions re-deriving the shape of web/data/*.json and data/*.parquet
just to answer a data question. This module builds data/warehouse.duckdb
(git-ignored, rebuilt on demand) and exposes three thin verbs over it so a
data question is one SQL statement instead of another one-off script:

  python3 -m cockpit.warehouse refresh              # (re)build the warehouse
  python3 -m cockpit.warehouse tables                # views/tables + row counts
  python3 -m cockpit.warehouse q "<SQL>" [--limit 50] [--csv]
  python3 -m cockpit.warehouse sym AAPL [--market US]

  from cockpit.warehouse import run_query, sym_report, refresh, list_tables

WHAT'S IN IT
  - Parquet/CSV stores under data/ are exposed as VIEWs -- see warehouse/views.sql
    for the exact list, grain, columns and writer script of each. Views are
    never copies: ohlcv (736 MB / 34.9M rows) costs nothing to "load" and a
    query always sees whatever the pipeline last wrote.
  - The columnar web/data/*.json boards (rotation, fundamentals, valuation,
    valuation_models, options, oi, gap, highlow, country_macro, attribution,
    run_status, company_bonds) have no shape DuckDB can read directly -- most
    are a dict keyed by symbol, or the cols+rows columnar form, per
    pipeline/common.py write_json/expand_columnar. refresh() flattens each
    into a `board_<name>` TABLE (scalar fields only -- a nested list/dict
    value, e.g. company_bonds' per-issue `bonds` array, is dropped rather than
    carried as an opaque blob) with `as_of` (from the file's own as_of) and
    `loaded_at` (when this refresh ran) columns.

COLUMN-NAME TRAP: rotation.json/attribution.json use `region` with the full
country name ("United States"); fundamentals/valuation/valuation_models.json
use `market` with the short code ("US"). sym_report()/--market handles this;
a raw `q` query has to know which board it's hitting.

Every function below takes an optional `root` (defaults to the real repo,
cockpit.settings.ROOT) purely so tests can point the whole module at a throwaway
temp directory with synthetic data -- production callers never pass it.
"""
from __future__ import annotations

import argparse
import gc
import json
import os
import sys
import time
import datetime as dt
from pathlib import Path

import duckdb
import pandas as pd

from cockpit.settings import ROOT as _REAL_ROOT

# Board JSONs this module knows how to flatten. Names match the web/data/*.json
# stem exactly. A board missing on disk (e.g. not yet built this session) is
# silently skipped by refresh() -- see the DISCOVER note in PLATFORM_BACKEND_STATE.md.
BOARDS = (
    "rotation", "fundamentals", "valuation", "valuation_models",
    "options", "oi", "gap", "highlow", "country_macro", "attribution",
    "run_status", "company_bonds",
)

# market (short code, as used by fundamentals/valuation/valuation_models.json)
# -> region (full name, as used by rotation/attribution.json). Every other
# market string observed on 2026-09-25 is identical between the two boards
# (e.g. "Hong Kong", "UK", "Korea"), so only the US alias is needed.
_MARKET_TO_REGION = {"US": "United States", "USA": "United States"}


def _root(root=None) -> Path:
    return Path(root) if root is not None else _REAL_ROOT


def _warehouse_path(root=None) -> Path:
    return _root(root) / "data" / "warehouse.duckdb"


def _views_sql_path(root=None) -> Path:
    return _root(root) / "warehouse" / "views.sql"


def _web_data_dir(root=None) -> Path:
    return _root(root) / "web" / "data"


# ---------------------------------------------------------------- flattening

def _scalars(d: dict) -> dict:
    """Drop list/dict-valued fields so a record is safe for a flat SQL table."""
    return {k: v for k, v in d.items() if not isinstance(v, (list, dict))}


def board_frame(payload: dict) -> pd.DataFrame:
    """Flatten one write_json-shaped payload into a flat DataFrame.

    Handles the three `rows` shapes pipeline/common.py write_json can produce:
      * list of dict                       (e.g. rotation.json)
      * dict keyed by symbol -> dict        (e.g. fundamentals.json, valuation.json)
      * {"cols": [...], "rows": [[...]]}   columnar (write_json(columnar=True);
        reverses the same way pipeline/common.py expand_columnar() does)
    plus the one required board with no `rows` at all: country_macro.json,
    whose per-market `markets` dict is the row table instead.

    A dict-keyed board gets its outer key copied into a `symbol` column
    (or `market` for country_macro's `markets`) so every board table is
    queryable the same way regardless of its source shape.
    """
    if not isinstance(payload, dict):
        return pd.DataFrame()
    rows = payload.get("rows")
    cols = payload.get("cols")
    if isinstance(cols, list) and isinstance(rows, list):        # columnar
        recs = [_scalars(dict(zip(cols, r))) for r in rows if isinstance(r, list)]
        return pd.DataFrame.from_records(recs)
    if isinstance(rows, list):                                    # plain list
        recs = [_scalars(r) for r in rows if isinstance(r, dict)]
        return pd.DataFrame.from_records(recs)
    if isinstance(rows, dict):                                    # keyed by symbol
        recs = []
        for k, v in rows.items():
            if isinstance(v, dict):
                d = _scalars(v)
                d.setdefault("symbol", k)
                recs.append(d)
        return pd.DataFrame.from_records(recs)
    markets = payload.get("markets")                              # country_macro.json
    if isinstance(markets, dict):
        recs = []
        for k, v in markets.items():
            if isinstance(v, dict):
                d = _scalars(v)
                d.setdefault("market", k)
                recs.append(d)
        return pd.DataFrame.from_records(recs)
    return pd.DataFrame()


def _load_board(con, name: str, path: Path) -> bool:
    with open(path, "r", encoding="utf-8") as f:
        payload = json.load(f)
    as_of = str(payload.get("as_of", ""))[:10] if isinstance(payload, dict) else ""
    loaded_at = dt.datetime.now().isoformat(timespec="seconds")
    ok = False
    if name == "run_status":
        ok = _load_run_status(con, payload, loaded_at)
    else:
        frame = board_frame(payload)
        if not frame.empty:
            frame["as_of"] = as_of
            frame["loaded_at"] = loaded_at
            con.register("_tmp_board", frame)
            con.execute(f"CREATE OR REPLACE TABLE board_{name} AS SELECT * FROM _tmp_board")
            con.unregister("_tmp_board")
            ok = True
    del payload
    gc.collect()
    return ok


def _load_run_status(con, payload: dict, loaded_at: str) -> bool:
    """run_status.json is a single status object, not a per-symbol board:
    board_run_status gets one row of its scalar fields, board_run_status_dates
    gets one row per dataset from its `dates` map (dataset, date) -- small and
    genuinely useful for "is dataset X fresh" without needing to touch JSON."""
    if not isinstance(payload, dict):
        return False
    scalar = _scalars(payload)
    scalar["loaded_at"] = loaded_at
    frame = pd.DataFrame.from_records([scalar])
    con.register("_tmp_rs", frame)
    con.execute("CREATE OR REPLACE TABLE board_run_status AS SELECT * FROM _tmp_rs")
    con.unregister("_tmp_rs")
    dates = payload.get("dates")
    if isinstance(dates, dict) and dates:
        d2 = pd.DataFrame([{"dataset": k, "date": v} for k, v in dates.items()])
        d2["loaded_at"] = loaded_at
        con.register("_tmp_rsd", d2)
        con.execute("CREATE OR REPLACE TABLE board_run_status_dates AS SELECT * FROM _tmp_rsd")
        con.unregister("_tmp_rsd")
    return True


# -------------------------------------------------------------------- refresh

def refresh(root=None) -> dict:
    """(Re)build data/warehouse.duckdb: run views.sql, then flatten every
    board in BOARDS that exists on disk into a board_<name> table. Idempotent
    -- every CREATE is OR REPLACE, safe to call repeatedly or concurrently
    with a read-only `q`/`sym`/`tables` call that triggers it.

    Fast by construction: views.sql defines VIEWs (no parquet is read here at
    all, ohlcv included), and the JSON boards are at most ~21 MB of already-
    on-disk text -- there is no network call and no full OHLCV scan.
    """
    t0 = time.time()
    r = _root(root)
    os.chdir(r)                                    # so views.sql's relative paths resolve
    wpath = _warehouse_path(root)
    wpath.parent.mkdir(parents=True, exist_ok=True)
    views_sql = _views_sql_path(root)
    con = duckdb.connect(str(wpath))
    n_boards = 0
    try:
        con.execute(views_sql.read_text())
        web_data = _web_data_dir(root)
        for name in BOARDS:
            path = web_data / f"{name}.json"
            if not path.exists():
                continue
            if _load_board(con, name, path):
                n_boards += 1
    finally:
        con.close()
    elapsed = time.time() - t0
    size = wpath.stat().st_size if wpath.exists() else 0
    return {"elapsed_s": round(elapsed, 2), "bytes": size, "boards": n_boards, "path": str(wpath)}


def _newest_board_mtime(root=None) -> float:
    newest = 0.0
    web_data = _web_data_dir(root)
    for name in BOARDS:
        p = web_data / f"{name}.json"
        if p.exists():
            newest = max(newest, p.stat().st_mtime)
    return newest


def _needs_refresh(root=None) -> bool:
    wpath = _warehouse_path(root)
    if not wpath.exists():
        return True
    wh_mtime = wpath.stat().st_mtime
    views_sql = _views_sql_path(root)
    if views_sql.exists() and views_sql.stat().st_mtime > wh_mtime:
        return True
    return _newest_board_mtime(root) > wh_mtime


def _connect(root=None, read_only: bool = True):
    os.chdir(_root(root))
    if read_only:
        if _needs_refresh(root):
            refresh(root)
        return duckdb.connect(str(_warehouse_path(root)), read_only=True)
    if _needs_refresh(root):
        refresh(root)
    return duckdb.connect(str(_warehouse_path(root)))


# ------------------------------------------------------------------- queries

_WRAPPABLE_FIRST_WORDS = ("SELECT", "WITH")


def run_query(sql: str, limit: int = 50, root=None):
    """Run read-only SQL against the warehouse (auto-refreshing it first if
    missing or older than the newest board JSON or views.sql). Returns
    (shown_df, total_row_count, elapsed_ms).

    MEMORY SAFETY: for a SELECT/WITH query, the LIMIT is pushed into SQL
    itself (wrapped as a subquery) so a query with no LIMIT of its own -- e.g.
    a forgotten `SELECT * FROM ohlcv` over 34.9M rows -- never materializes
    more than `limit` rows into pandas; the true row count is fetched
    separately via COUNT(*) over the same subquery (cheap: DuckDB answers an
    unfiltered count from parquet metadata, no full scan). A DESCRIBE/SHOW/
    PRAGMA/EXPLAIN meta-query is run as-is (not wrappable as a subquery, and
    never large enough to matter). The connection is opened read_only=True,
    so anything other than a read (INSERT/CREATE/...) is refused by DuckDB
    itself, not by convention here."""
    cap = limit if (limit and limit > 0) else 50
    sql_clean = sql.strip().rstrip(";")
    first_word = sql_clean.split(None, 1)[0].upper() if sql_clean else ""
    t0 = time.time()
    con = _connect(root, read_only=True)
    try:
        if first_word in _WRAPPABLE_FIRST_WORDS:
            shown = con.sql(f"SELECT * FROM ({sql_clean}) AS _cockpit_q LIMIT {cap}").df()
            total = con.sql(f"SELECT COUNT(*) FROM ({sql_clean}) AS _cockpit_q").fetchone()[0]
        else:
            df = con.sql(sql_clean).df()
            total = len(df)
            shown = df.head(cap)
    finally:
        con.close()
    elapsed_ms = (time.time() - t0) * 1000
    return shown, total, elapsed_ms


def list_tables(root=None) -> pd.DataFrame:
    """Every view/table in the warehouse with a row count. Cheap even for
    ohlcv: DuckDB answers an unfiltered COUNT(*) on parquet from the file's
    own row-group metadata, no 34.9M-row scan."""
    con = _connect(root, read_only=True)
    try:
        defs = con.execute(
            "SELECT table_name, table_type FROM information_schema.tables "
            "WHERE table_schema='main' ORDER BY table_type, table_name"
        ).fetchall()
        out = []
        for tname, ttype in defs:
            try:
                cnt = con.execute(f'SELECT COUNT(*) FROM "{tname}"').fetchone()[0]
            except Exception as e:                                # noqa: BLE001
                cnt = f"ERR: {e}"
            kind = "view" if ttype == "VIEW" else "table"
            out.append({"name": tname, "kind": kind, "rows": cnt})
    finally:
        con.close()
    return pd.DataFrame(out)


# ---------------------------------------------------------------------- sym

def _resolve(ticker: str) -> tuple[str, str]:
    """(full upper-cased text, bare ticker) -- bare strips an EXCHANGE: prefix
    and a trailing .SUFFIX, so 'nasdaq:aapl', 'AAPL' and 'reliance' (typed for
    the stored 'RELIANCE.NS') all resolve to the same row."""
    u = ticker.strip().upper()
    bare = u.split(":")[-1].split(".")[0]
    return u, bare


def _sym_match_sql(col: str = "symbol") -> str:
    """WHERE fragment matching upper(col) against 4 bound params, in order
    (u, bare, bare, bare): exact full text, exact bare, EXCHANGE:BARE, or
    BARE.SUFFIX (non-US listings)."""
    return (f"(upper({col}) = ? OR upper({col}) = ? "
            f"OR upper({col}) LIKE '%:' || ? OR upper({col}) LIKE ? || '.%')")


def _region_for(market: str | None) -> str | None:
    if not market:
        return None
    return _MARKET_TO_REGION.get(market.upper(), market)


def _fmt_val(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, float):
        if v != v:                      # NaN
            return None
        return f"{v:,.2f}" if abs(v) >= 1000 else f"{v:.2f}"
    return str(v)


def _row_line(label: str, row: dict | None, fields: list) -> str | None:
    if not row:
        return None
    parts = []
    for f in fields:
        v = _fmt_val(row.get(f))
        if v is not None:
            parts.append(f"{f}={v}")
    if not parts:
        return None
    return f"{label:<11} " + "  ".join(parts)


def _one(con, table: str, where: str, params: list) -> dict | None:
    try:
        df = con.execute(f'SELECT * FROM "{table}" WHERE {where} LIMIT 1', params).df()
    except duckdb.Error:
        return None
    if df.empty:
        return None
    return df.iloc[0].to_dict()


def sym_report(ticker: str, market: str | None = None, root=None) -> list[str]:
    """One symbol across the Markets faces -- price/performance, fundamentals,
    capital, valuation lens, options IV rank, short interest, attribution
    residual and a bonds summary, each on its own line with blank fields
    omitted. Board coverage varies (options.json only carries ~440 optionable
    US names, company_bonds.json only carries bond issuers), so a section
    with no match for this symbol is left out rather than printed empty.

    COLUMN-NAME TRAP handled here: board_rotation filters on `region` (full
    country name, "United States"); board_fundamentals/valuation/
    valuation_models/attribution all filter on `market` (short code, "US") --
    attribution.json calls its per-row field `market` even though it means
    the same thing as rotation's `region`. --market takes the short form and
    _region_for() maps it for the one board that needs the long form."""
    u, bare = _resolve(ticker)
    match_params = [u, bare, bare, bare]
    where_sym = _sym_match_sql("symbol")
    region = _region_for(market)

    con = _connect(root, read_only=True)
    try:
        def fetch(table, filter_col=None):
            w, p = where_sym, list(match_params)
            if filter_col == "region" and region:
                w += " AND region = ?"
                p.append(region)
            elif filter_col == "market" and market:
                w += " AND market = ?"
                p.append(market)
            return _one(con, table, w, p)

        rot = fetch("board_rotation", "region")
        fnd = fetch("board_fundamentals", "market")
        val = fetch("board_valuation", "market")
        vmd = fetch("board_valuation_models", "market")
        opt = fetch("board_options")
        si = fetch("short_interest")
        atr = fetch("board_attribution", "market")
        bond = fetch("board_company_bonds")

        resolved = (rot or fnd or val or {}).get("symbol", bare)
        name = (rot or fnd or {}).get("name", "")
        sector = (rot or fnd or {}).get("sector", "")
        mkt_tag = (fnd or val or {}).get("market") or (rot or {}).get("region", "")
    finally:
        con.close()

    if not any([rot, fnd, val, vmd, opt, si, atr, bond]):
        return [f"{ticker}: no match in the warehouse "
                f"(tried {u}, {bare}; try --market to disambiguate a cross-listing)"]

    lines = [f"{resolved} -- {name}" + (f"  [{mkt_tag} / {sector}]" if mkt_tag or sector else "")]
    for label, row, fields in [
        ("Price/Perf", rot, ["close", "r_1w", "r_1m", "r_3m", "r_6m", "r_1y", "ytd",
                              "mom_bucket", "above50", "above200", "from_52w_high", "avg_val20"]),
        ("Fundamentals", fnd, ["pe", "fwd_pe", "ps", "pb", "roic", "roe", "rev_g", "eps_g",
                                "div_yield", "qv_score", "q_score", "v_score", "g_score"]),
        ("Capital", val, ["wacc", "roic", "roic_spread", "req_g0", "req_cagr", "hurdle",
                           "implied_g", "implied_x", "ev_ebitda_now"]),
        ("Valuation", vmd, ["route", "lens_auto", "vdict"]),
        ("Options", opt, ["iv_rank", "iv_pctile", "iv30", "rv20", "rv60", "pc_ratio",
                           "skew", "term_slope", "vrp", "straddle_edge"]),
        ("Short Int", si, ["si", "si_prev", "shares_out", "settle"]),
        ("Attribution", atr, ["resid_1m", "resid_3m", "beta_mkt", "beta_sec", "r2_mkt", "r2_sec"]),
        ("Bonds", bond, ["official_l", "implied_l", "ytw_w", "dur_w", "dts_w", "n", "out", "gap"]),
    ]:
        line = _row_line(label, row, fields)
        if line:
            lines.append(line)
    return lines


# --------------------------------------------------------------------- CLI

def _print_table(df: pd.DataFrame) -> None:
    if df.empty:
        print("(no rows)")
        return
    with pd.option_context("display.max_rows", None, "display.max_columns", None,
                            "display.width", 200):
        print(df.to_string(index=False))


def q_main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cockpit q",
                                  description="Run read-only SQL against the DuckDB warehouse.")
    ap.add_argument("sql", help="SQL to run, e.g. \"SELECT * FROM board_rotation LIMIT 5\"")
    ap.add_argument("--limit", type=int, default=50)
    ap.add_argument("--csv", action="store_true", help="print CSV instead of an aligned table")
    a = ap.parse_args(argv)
    try:
        shown, total, elapsed_ms = run_query(a.sql, limit=a.limit)
    except duckdb.Error as e:
        print(f"q: {e}", file=sys.stderr)
        return 1
    if a.csv:
        print(shown.to_csv(index=False), end="")
    else:
        _print_table(shown)
    note = f", showing {len(shown)}" if total > len(shown) else ""
    print(f"\n({total} row{'s' if total != 1 else ''}{note}, {elapsed_ms:.0f} ms)")
    return 0


def tables_main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cockpit tables",
                                  description="List warehouse views/tables with row counts.")
    ap.parse_args(argv)
    _print_table(list_tables())
    return 0


def sym_main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cockpit sym",
                                  description="One symbol across the Markets faces.")
    ap.add_argument("ticker")
    ap.add_argument("--market", default=None, help="disambiguate a cross-listing, e.g. US")
    a = ap.parse_args(argv)
    print("\n".join(sym_report(a.ticker, a.market)))
    return 0


def refresh_main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cockpit warehouse refresh",
                                  description="(Re)build data/warehouse.duckdb.")
    ap.parse_args(argv)
    stats = refresh()
    print(f"refreshed {stats['path']}  boards={stats['boards']}  "
          f"bytes={stats['bytes']:,}  elapsed={stats['elapsed_s']}s")
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print("usage: python3 -m cockpit.warehouse {refresh|tables|q|sym} [args]")
        return 0 if argv else 2
    cmd, rest = argv[0], argv[1:]
    dispatch = {"refresh": refresh_main, "tables": tables_main,
                "q": q_main, "sym": sym_main}
    fn = dispatch.get(cmd)
    if fn is None:
        print(f"cockpit.warehouse: unknown command '{cmd}'", file=sys.stderr)
        return 2
    return fn(rest)


if __name__ == "__main__":
    sys.exit(main())
