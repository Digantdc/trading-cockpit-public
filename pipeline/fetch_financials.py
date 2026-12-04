#!/usr/bin/env python3
"""fetch_financials.py — statement history for Competitor Analysis ▸ Financials (2026-10-01).

What it does
  Takes the universe's TradingView tickers (the same joins fetch_fundamentals uses), asks the anonymous
  scanner for TradingView's HISTORY arrays — `_fq_h` (32 quarters), `_fy_h` (20 fiscal years) and
  `_ttm_h` (8 trailing-12-month points) — plus the latest-statement scalars (`_fq` / `_fy` / `_ttm`) and
  the Street estimates, 400 tickers per call, and writes

    web/data/fin/<2 hex>.json   256 shards keyed by FNV-1a(cockpit symbol) & 0xff — {sym: record}
    web/data/fin/_index.json    as_of, counts, the shard scheme
    web/data/fin/_none.json     {sym: stub} for universe names with no statements anywhere, and why (2026-11-11)

  The Company view fetches ONE shard (~150 KB) when the Financials tab opens; nothing else reads these.

Why TradingView
  It is the only source that serves the same statement lines for all 22 markets without auth or billing
  (SEC XBRL covers the US only; the other regulators publish HTML/PDF). History exists for nine lines —
  revenue, gross profit, EBITDA, net income, diluted EPS, free cash flow, capex, total assets, total debt
  (annual DPS and basic EPS as well); every other statement line is served for the latest period only.
  Companies that report half-yearly carry no quarterly arrays (fiscal_period_end_fq is null) — the page
  shows annual + TTM for them and says so.

Record (all amounts in the reporting currency `cur`; `usd` = units of `cur` per USD so the page can toggle)
  cur, lc (listing currency), usd, sector, fy (TradingView's label of the last fiscal year), fye (its end,
  ISO), fym (fiscal year-end month), qe (last reported quarter end, ISO), fpc (fiscal_period_current),
  nxt / nxt_t (next earnings date, 10 = projected, 11 = confirmed), rel (last release date),
  ql / qf (quarter labels, "Jun-26" / "Q3 FY26", newest first), yl (fiscal-year labels, newest first),
  q {rev, gp, ebitda, ni, eps, fcf, capex, ta, debt}  16 quarters, newest first (12 shown + 4 for YoY)
  y {… + dps, epsb}                                   6 fiscal years, newest first
  t {rev, gp, ebitda, ni, eps, fcf, capex}            8 TTM points, newest first
  s {fq {...}, fy {...}, ttm {...}}                   latest-statement scalars (see SCAL_* below)
  est {...}                                           Street estimates (see EST below)
  kept / src / last / succ                            only on records TradingView no longer serves (see fill_gaps):
                                                      date of the last refresh / "sec" / last price bar / new line

Usage
  fetch_financials.py                  # the whole universe (≈45 calls, 2–4 min)
  fetch_financials.py --only AAPL,7203.T --out /tmp/fin   # a dry run into another directory
  fetch_financials.py --markets us,india      # other markets keep their records
  fetch_financials.py --seed-from DIR         # recover records lost before 2026-11-11 from an older shard copy
"""
import argparse
import datetime as dt
import json
import os
import sys
import time
import urllib.request
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config                      # noqa: E402
import common                      # noqa: E402
import markets                     # noqa: E402
import fetch_fundamentals as ff    # noqa: E402  (UA, CTX, joins, norm_us)

OUT_DIR = config.WEB_DATA_DIR / "fin"
N_SHARDS = 256
NQ, NY, NT = 16, 6, 8
CHUNK = 400

HIST_Q = {"rev": "total_revenue_fq_h", "gp": "gross_profit_fq_h", "ebitda": "ebitda_fq_h",
          "ni": "net_income_fq_h", "eps": "earnings_per_share_diluted_fq_h",
          "fcf": "free_cash_flow_fq_h", "capex": "capital_expenditures_unchanged_fq_h",
          "ta": "total_assets_fq_h", "debt": "total_debt_fq_h"}
HIST_Y = {"rev": "total_revenue_fy_h", "gp": "gross_profit_fy_h", "ebitda": "ebitda_fy_h",
          "ni": "net_income_fy_h", "eps": "earnings_per_share_diluted_fy_h",
          "fcf": "free_cash_flow_fy_h", "capex": "capital_expenditures_unchanged_fy_h",
          "ta": "total_assets_fy_h", "debt": "total_debt_fy_h",
          "dps": "dps_common_stock_prim_issue_fy_h", "epsb": "earnings_per_share_basic_fy_h"}
HIST_T = {"rev": "total_revenue_ttm_h", "gp": "gross_profit_ttm_h", "ebitda": "ebitda_ttm_h",
          "ni": "net_income_ttm_h", "eps": "earnings_per_share_diluted_ttm_h",
          "fcf": "free_cash_flow_ttm_h", "capex": "capital_expenditures_unchanged_ttm_h"}
SCAL_Q = {"rev": "total_revenue_fq", "gp": "gross_profit_fq", "oi": "oper_income_fq", "ebitda": "ebitda_fq",
          "ni": "net_income_fq", "eps": "earnings_per_share_diluted_fq", "epsb": "earnings_per_share_basic_fq",
          "rd": "research_and_dev_fq", "shd": "diluted_shares_outstanding_fq",
          "cash": "cash_n_short_term_invest_fq", "cashe": "cash_n_equivalents_fq",
          "ca": "total_current_assets_fq", "ta": "total_assets_fq", "gw": "goodwill_fq",
          "cl": "total_current_liabilities_fq", "std": "short_term_debt_fq", "ltd": "long_term_debt_fq",
          "debt": "total_debt_fq", "nd": "net_debt_fq", "tl": "total_liabilities_fq", "eq": "total_equity_fq",
          "ocf": "cash_f_operating_activities_fq", "icf": "cash_f_investing_activities_fq",
          "fincf": "cash_f_financing_activities_fq", "capex": "capital_expenditures_fq",
          "fcf": "free_cash_flow_fq", "div": "total_cash_dividends_paid_fq", "dps": "dividends_per_share_fq",
          "roe": "return_on_equity_fq", "roa": "return_on_assets_fq", "cr": "current_ratio_fq",
          "de": "debt_to_equity_fq", "nde": "net_debt_to_ebitda_fq"}
SCAL_Y = {"rev": "total_revenue_fy", "gp": "gross_profit_fy", "oi": "oper_income_fy", "ebitda": "ebitda_fy",
          "ni": "net_income_fy", "eps": "earnings_per_share_diluted_fy", "epsb": "earnings_per_share_basic_fy",
          "rd": "research_and_dev_fy", "cash": "cash_n_short_term_invest_fy",
          "ca": "total_current_assets_fy", "ta": "total_assets_fy", "cl": "total_current_liabilities_fy",
          "std": "short_term_debt_fy", "ltd": "long_term_debt_fy", "debt": "total_debt_fy", "nd": "net_debt_fy",
          "tl": "total_liabilities_fy", "eq": "total_equity_fy",
          "ocf": "cash_f_operating_activities_fy", "icf": "cash_f_investing_activities_fy",
          "fincf": "cash_f_financing_activities_fy", "capex": "capital_expenditures_fy",
          "fcf": "free_cash_flow_fy", "div": "total_cash_dividends_paid_fy", "dps": "dps_common_stock_prim_issue_fy",
          "emp": "number_of_employees_fy", "gm": "gross_margin_fy", "roe": "return_on_equity_fy",
          "cr": "current_ratio_fy", "de": "debt_to_equity_fy", "nde": "net_debt_to_ebitda_fy"}
SCAL_T = {"rev": "total_revenue_ttm", "gp": "gross_profit_ttm", "oi": "oper_income_ttm", "ebit": "ebit_ttm",
          "ebitda": "ebitda_ttm", "ni": "net_income_ttm", "eps": "earnings_per_share_diluted_ttm",
          "ocf": "cash_f_operating_activities_ttm", "capex": "capital_expenditures_ttm",
          "fcf": "free_cash_flow_ttm", "bb": "issuance_of_stock_net_ttm", "dps": "dps_common_stock_prim_issue_ttm",
          "gm": "gross_margin_ttm",
          # 2026-10-20: the revenue-to-cash waterfall's 12-month view (TradingView serves these latest-period only)
          "icf": "cash_f_investing_activities_ttm", "fincf": "cash_f_financing_activities_ttm",
          "div": "total_cash_dividends_paid_ttm", "ptm": "pre_tax_margin_ttm",
          # 2026-10-26: R&D splits out of the operating-cost step in the 12-month waterfall too
          "rd": "research_and_dev_ttm"}
EST = {"rev_nq": "revenue_forecast_next_fq", "eps_nq": "earnings_per_share_forecast_next_fq",
       "rev_ny": "revenue_forecast_next_fy", "eps_ny": "earnings_per_share_forecast_next_fy",
       "rev_lq": "revenue_forecast_fq", "eps_lq": "earnings_per_share_forecast_fq",
       "eps_surp": "eps_surprise_percent_fq", "rev_surp": "revenue_surprise_percent_fq",
       "ebitda_fy": "ebitda_estimate_fy", "ni_fy": "net_income_estimate_fy", "fcf_fy": "free_cash_flow_estimate_fy",
       "capex_fy": "capital_expenditures_estimate_fy", "rev_ntm": "revenue_estimate_ntm", "eps_ntm": "eps_estimate_ntm"}
META = ["fiscal_period_current", "fiscal_period_end_fq", "fiscal_period_end_fy", "fiscal_period_fy",
        "fiscal_period_fy_h", "fundamental_currency_code", "currency", "earnings_release_next_date",
        "earnings_release_date", "earnings_publication_type_next_fq", "total_shares_outstanding_fundamental",
        "sector"]
COLS = ["name"] + META + list(HIST_Q.values()) + list(HIST_Y.values()) + list(HIST_T.values()) \
    + list(SCAL_Q.values()) + list(SCAL_Y.values()) + list(SCAL_T.values()) + list(EST.values())
COLS = list(dict.fromkeys(COLS))          # unique, order kept
MON = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def fnv1a(s):
    h = 0x811C9DC5
    for b in s.encode("utf-8"):
        h ^= b
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h


def shard_of(sym):
    return f"{fnv1a(sym) & (N_SHARDS - 1):02x}"


def iso(ts):
    if not ts:
        return None
    try:
        return dt.datetime.fromtimestamp(int(ts), dt.timezone.utc).strftime("%Y-%m-%d")
    except Exception:
        return None


def num(v, dp=None):
    """Numbers only (the scanner mixes None, floats and NaN); amounts rounded to integers."""
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f or f in (float("inf"), float("-inf")):
        return None
    if dp is None:
        return int(round(f)) if abs(f) >= 1000 else round(f, 4)
    return round(f, dp)


PER_SHARE = {"eps", "epsb", "dps"}
RATIOS = {"roe", "roa", "cr", "de", "nde", "gm", "ptm", "eps_surp", "rev_surp"}


def arr(v, n, key):
    if not isinstance(v, list) or not v:
        return None
    out = [num(x, 4 if key in PER_SHARE else None) for x in v[:n]]
    if all(x is None for x in out):
        return None
    while out and out[-1] is None:     # trailing blanks carry no information
        out.pop()
    return out


def scal(v, key):
    return num(v, 4 if (key in PER_SHARE or key in RATIOS) else None)


def q_labels(qe, fye, fy_label, n=NQ):
    """("Jun-26", "Q3 FY26") for each quarter back from the last reported one, TradingView's FY convention."""
    if not qe:
        return [], []
    end = dt.datetime.fromtimestamp(int(qe), dt.timezone.utc).date()
    fy_end = dt.datetime.fromtimestamp(int(fye), dt.timezone.utc).date() if fye else None
    fym = fy_end.month if fy_end else 12
    y, m, labs, fqs = end.year, end.month, [], []
    for _ in range(n):
        labs.append(f"{MON[m]}-{str(y)[2:]}")
        if fy_end and fy_label is not None:
            q = ((m - fym) % 12) // 3 or 4
            fy_end_year = y if m <= fym else y + 1
            lab = int(fy_label) + (fy_end_year - fy_end.year)
            fqs.append(f"Q{q} FY{str(lab)[2:]}")
        else:
            fqs.append("")
        m -= 3
        if m <= 0:
            m += 12
            y -= 1
    return labs, fqs


def usd_rate(sym, fcc, lcc):
    """Units of the reporting currency per USD (None when it cannot be known)."""
    if not fcc or fcc == "USD":
        return 1.0
    try:
        if fcc == lcc or (fcc, lcc) in (("GBP", "GBX"), ("ZAR", "ZAC"), ("ILS", "ILA")):
            d = float(common.usd_divisor(sym))   # major unit per USD (GBP, not pence) for .L too
            return round(d, 6) if d > 0 else None
        d = float(common._live_fx(fcc))
        return round(d, 6) if d > 0 else None
    except Exception:
        return None


def record(sym, d):
    """One compact record from one scanner row (dict column -> value); None when it has no statements."""
    qe, fye, fy = d.get("fiscal_period_end_fq"), d.get("fiscal_period_end_fy"), d.get("fiscal_period_fy")
    fcc, lcc = d.get("fundamental_currency_code") or d.get("currency"), d.get("currency")
    q = {k: arr(d.get(c), NQ, k) for k, c in HIST_Q.items()} if qe else {}
    y = {k: arr(d.get(c), NY, k) for k, c in HIST_Y.items()}
    t = {k: arr(d.get(c), NT, k) for k, c in HIST_T.items()}
    q = {k: v for k, v in q.items() if v}
    y = {k: v for k, v in y.items() if v}
    t = {k: v for k, v in t.items() if v}
    if not (q or y):
        return None
    ql, qf = q_labels(qe, fye, fy) if q else ([], [])
    yl = [int(x) for x in (d.get("fiscal_period_fy_h") or [])[:NY] if x is not None]
    s = {
        "fq": {k: scal(d.get(c), k) for k, c in SCAL_Q.items()},
        "fy": {k: scal(d.get(c), k) for k, c in SCAL_Y.items()},
        "ttm": {k: scal(d.get(c), k) for k, c in SCAL_T.items()},
    }
    s = {blk: {k: v for k, v in kv.items() if v is not None} for blk, kv in s.items()}
    for blk, hist in (("fq", q), ("fy", y), ("ttm", t)):     # the arrays' first element already carries these
        for k in list(s[blk]):
            if k in hist and hist[k] and hist[k][0] is not None:
                del s[blk][k]
    est = {k: scal(d.get(c), k) for k, c in EST.items()}
    est = {k: v for k, v in est.items() if v is not None}
    fy_end_date = iso(fye)
    rec = {
        "cur": fcc, "lc": lcc, "usd": usd_rate(sym, fcc, lcc), "sector": d.get("sector"),
        "fy": int(fy) if fy is not None else None, "fye": fy_end_date,
        "fym": int(fy_end_date[5:7]) if fy_end_date else None, "qe": iso(qe),
        "fpc": d.get("fiscal_period_current"), "nxt": iso(d.get("earnings_release_next_date")),
        "nxt_t": d.get("earnings_publication_type_next_fq"), "rel": iso(d.get("earnings_release_date")),
        "sh": num(d.get("total_shares_outstanding_fundamental")),
        "ql": ql, "qf": qf, "yl": yl, "q": q, "y": y, "t": t, "s": s, "est": est,
    }
    return {k: v for k, v in rec.items() if v not in (None, {}, [])}


def scan_chunk(slug, tickers, attempts=4):
    body = json.dumps({"symbols": {"tickers": tickers}, "columns": COLS}).encode()
    req = urllib.request.Request(f"https://scanner.tradingview.com/{slug}/scan", data=body,
                                 headers={"Content-Type": "application/json", "User-Agent": ff.UA})
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=120, context=ff.CTX) as r:
                payload = json.load(r)
            data = payload.get("data", [])
            if len(data) < max(1, len(tickers) // 2):
                raise RuntimeError(f"only {len(data)} of {len(tickers)} rows — throttled?")
            return data
        except Exception as e:                       # noqa: BLE001
            if attempt == attempts - 1:
                raise
            wait = 15 * (attempt + 1)
            print(f"    {slug}: {type(e).__name__} ({e}) — retry {attempt + 2}/{attempts} in {wait}s", flush=True)
            time.sleep(wait)
    return []


def universe_tickers(only=None, mkeys=None):
    """{market key: [(tv ticker, cockpit symbol)]} from the same joins fetch_fundamentals uses."""
    sym_by_tv, _sec, reg_by_sym = ff.joins()
    suf_to_mkey = {}
    for mk, m in markets.MARKETS.items():
        for suf in m["suffixes"]:
            suf_to_mkey[suf] = mk
    by_market = defaultdict(list)
    for tv, sym in sym_by_tv.items():
        if only and sym not in only:
            continue
        suf = ""
        for s in sorted(suf_to_mkey, key=len, reverse=True):
            if s and sym.endswith(s):
                suf = s
                break
        mk = suf_to_mkey.get(suf, "us")
        if mkeys and mk not in mkeys:
            continue
        by_market[mk].append((tv, sym))
    return by_market


# --- gaps (2026-11-11) ----------------------------------------------------------------------------------
# TradingView stops serving a company the day it delists (takeovers, mergers, holding-company swaps such as
# Kyushu Electric 9508.T → KYUDEN Holdings 642A.T) and now and then skips a name for one night. Rewriting the
# shards from that night's rows alone emptied 159 company pages, so every universe name now ends with, in order:
#   a fresh TradingView record
#   > the last good TradingView record from an earlier run   ("kept": date of its last refresh)
#   > the company's SEC filings (data/fin_sec.json, pipeline/fin_sec_backfill.py, US only)  ("src": "sec")
#   > a stub in fin/_none.json saying why there is nothing ("gone" / "new" / "none")
# "last" = the last price bar when the name has stopped trading; "succ" = the line that replaced it
# (pipeline/fin_successors.json). Stubs live in their own small file so the shards only ever hold real records.
SEC_FILE = config.DATA_DIR / "fin_sec.json"
SUCC_FILE = Path(__file__).resolve().parent / "fin_successors.json"
NONE_FILE = "_none.json"
GONE_DAYS = 7                                       # no price bar for a week = no longer trading


def read_shards(d):
    """({sym: record}, as_of) from a shard directory; empty when it does not exist."""
    out, as_of = {}, None
    d = Path(d) if d else None
    if not d or not d.is_dir():
        return out, as_of
    for i in range(N_SHARDS):
        try:
            out.update(json.loads((d / f"{i:02x}.json").read_text()))
        except Exception:                            # noqa: BLE001 a missing / torn shard is just empty
            pass
    try:
        as_of = json.loads((d / "_index.json").read_text()).get("as_of")
    except Exception:                                # noqa: BLE001
        pass
    return out, as_of


def bar_span(symbols):
    """{sym: (first bar ISO, last bar ISO)} from data/ohlcv.parquet, for the few hundred names without a record."""
    if not symbols:
        return {}
    try:
        import pyarrow.parquet as pq
        t = pq.read_table(config.OHLCV_PARQUET, columns=["symbol", "date"], filters=[("symbol", "in", sorted(symbols))])
        if not t.num_rows:
            return {}
        g = t.group_by("symbol").aggregate([("date", "min"), ("date", "max")])
        return {s: (str(lo)[:10], str(hi)[:10])
                for s, lo, hi in zip(g["symbol"].to_pylist(), g["date_min"].to_pylist(), g["date_max"].to_pylist())}
    except Exception as e:                           # noqa: BLE001 dates are a nicety; the records still get written
        print(f"  bar_span: {type(e).__name__}: {e}", flush=True)
        return {}


def _json_rows(path, key):
    try:
        return json.loads(Path(path).read_text()).get(key) or {}
    except Exception:                                # noqa: BLE001
        return {}


def fill_gaps(recs, asked, failed, out_dir, partial=False, seed_dir=None):
    """Complete `recs` in place (see the block comment above); returns (counts, stubs)."""
    prev, prev_as_of = read_shards(out_dir)
    seed, seed_as_of = read_shards(seed_dir) if seed_dir else ({}, None)
    prev_none = _json_rows(Path(out_dir) / NONE_FILE, "rows")
    sec = _json_rows(SEC_FILE, "rows")
    succ = _json_rows(SUCC_FILE, "map")
    n, stubs = {"kept": 0, "sec": 0, "stub": 0, "passed": 0, "via": 0}, {}
    if partial:                                      # a --only / --markets run leaves every other name as it was
        for sym, rec in prev.items():
            if sym not in asked and sym not in recs:
                recs[sym] = rec
                n["passed"] += 1
        stubs.update({s: v for s, v in prev_none.items() if s not in asked})
    for sym in failed:                               # a failed call says nothing about the company
        if sym not in recs and sym in prev:
            recs[sym] = prev[sym]
            n["passed"] += 1
    missing = sorted(s for s in asked if s not in recs and s not in failed)   # a failed call is retried next run
    span, today = bar_span(missing), dt.date.today()

    def tv_rec(r):
        return bool(r) and "none" not in r and r.get("src") != "sec"

    for sym in missing:
        first, last = span.get(sym, (None, None))
        gone = bool(last) and (today - dt.date.fromisoformat(last)).days > GONE_DAYS
        sc = succ.get(sym) or {}
        extra = {k: v for k, v in (("last", last if gone else None), ("succ", sc.get("to")),
                                   ("succ_why", sc.get("why") if sc.get("to") else None)) if v}
        new_line = recs.get(sc.get("to")) if sc.get("same") else None
        if tv_rec(new_line) and "via" not in new_line and "kept" not in new_line:
            recs[sym] = {**{k: v for k, v in new_line.items()}, "via": sc["to"], **extra}   # same company, new code
            n["via"] += 1
            continue
        old, old_from = (prev.get(sym), prev_as_of) if tv_rec(prev.get(sym)) else (seed.get(sym), seed_as_of)
        if tv_rec(old) and "via" in old:             # yesterday's borrowed copy is not this line's own record
            old = None
        if tv_rec(old):
            rec = {k: v for k, v in old.items() if k not in ("last", "succ", "succ_why")}
            rec["kept"] = old.get("kept") or old_from or today.isoformat()
            recs[sym] = {**rec, **extra}
            n["kept"] += 1
        elif sym in sec or (prev.get(sym) or {}).get("src") == "sec":   # a short SEC night keeps yesterday's row
            src_row = sec.get(sym) or prev[sym]
            recs[sym] = {**{k: v for k, v in src_row.items() if k not in ("last", "succ", "succ_why")}, "src": "sec", **extra}
            n["sec"] += 1
        else:
            new = bool(first) and (today - dt.date.fromisoformat(first)).days < 400
            stubs[sym] = {"none": "gone" if gone else ("new" if new else "none"), **extra,
                          **({"first": first} if new and not gone else {})}
            n["stub"] += 1
    return n, stubs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="comma-separated cockpit symbols")
    ap.add_argument("--markets", help="comma-separated market keys (us,india,…)")
    ap.add_argument("--out", help="output directory (default web/data/fin)")
    ap.add_argument("--chunk", type=int, default=CHUNK)
    ap.add_argument("--seed-from", help="older shard directory to recover records this run cannot get "
                                        "(e.g. a public-build snapshot); used only where no record exists")
    a = ap.parse_args()
    only = set(a.only.split(",")) if a.only else None
    mkeys = set(a.markets.split(",")) if a.markets else None
    out_dir = Path(a.out) if a.out else OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    by_market = universe_tickers(only, mkeys)
    total = sum(len(v) for v in by_market.values())
    print(f"fetch_financials: {total} tickers in {len(by_market)} markets, {len(COLS)} columns, chunks of {a.chunk}", flush=True)
    recs, n_q, n_y, by_mk = {}, 0, 0, defaultdict(lambda: [0, 0])
    asked = {sym for pairs in by_market.values() for _, sym in pairs}
    failed = set()                                   # symbols whose chunk failed: yesterday's record stays as it was
    for mk, pairs in sorted(by_market.items()):
        slug = markets.MARKETS[mk]["scan"]
        sym_by_tv = dict(pairs)
        for i in range(0, len(pairs), a.chunk):
            chunk = [tv for tv, _ in pairs[i:i + a.chunk]]
            try:
                rows = scan_chunk(slug, chunk)
            except Exception as e:                   # noqa: BLE001
                print(f"  {mk} chunk {i // a.chunk + 1}: FAILED {type(e).__name__}: {e}", flush=True)
                failed.update(sym_by_tv[tv] for tv in chunk)
                continue
            got = 0
            for row in rows:
                tv = row.get("s")
                sym = sym_by_tv.get(tv)
                if sym is None and mk == "us":
                    sym = ff.norm_us(row["d"][0])
                if not sym:
                    continue
                rec = record(sym, dict(zip(COLS, row["d"])))
                if rec is None:
                    continue
                recs[sym] = rec
                got += 1
                n_q += bool(rec.get("q"))
                n_y += bool(rec.get("y"))
            by_mk[mk][0] += len(chunk)
            by_mk[mk][1] += got
            print(f"  {mk:12} {i + len(chunk):5}/{len(pairs)}  rows {len(rows):4}  with statements {got:4}  "
                  f"{time.time() - t0:5.0f}s", flush=True)
            time.sleep(0.6)

    n_fresh = len(recs)
    fill, stubs = fill_gaps(recs, asked, failed, out_dir, partial=bool(only or mkeys), seed_dir=a.seed_from)
    print(f"  fresh {n_fresh} · same company under a new code {fill['via']} · kept from an earlier run {fill['kept']} · "
          f"SEC filings {fill['sec']} · passed through {fill['passed']} · no statements (stub) {fill['stub']}", flush=True)

    # shards: every one of the 256 files exists, so the client never 404s
    shards = defaultdict(dict)
    for sym, rec in recs.items():
        shards[shard_of(sym)][sym] = rec
    sizes = []
    for i in range(N_SHARDS):
        key = f"{i:02x}"
        p = out_dir / f"{key}.json"
        body = json.dumps(dict(sorted(shards.get(key, {}).items())), separators=(",", ":"), ensure_ascii=False, sort_keys=True)
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(body)
        os.replace(tmp, p)
        sizes.append(len(body))
    index = {
        "as_of": dt.date.today().isoformat(), "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "n": len(recs), "n_quarterly": n_q, "n_annual": n_y, "shards": N_SHARDS, "scheme": "fnv1a32(sym) & 0xff → 2 hex",
        "n_fresh": n_fresh, "n_via": fill["via"], "n_kept": fill["kept"], "n_sec": fill["sec"], "n_none": len(stubs),
        "nq": NQ, "ny": NY, "nt": NT, "source": "TradingView scanner (anonymous), statement history arrays",
        "by_market": {mk: {"tickers": v[0], "with_statements": v[1]} for mk, v in sorted(by_mk.items())},
        "shard_bytes": {"max": max(sizes), "mean": int(sum(sizes) / len(sizes))},
    }
    none_body = json.dumps({"as_of": index["as_of"], "rows": dict(sorted(stubs.items()))}, separators=(",", ":"))
    (out_dir / (NONE_FILE + ".tmp")).write_text(none_body)
    os.replace(out_dir / (NONE_FILE + ".tmp"), out_dir / NONE_FILE)
    (out_dir / "_index.json").write_text(json.dumps(index, indent=1))
    print(f"done: {len(recs)} records ({n_q} quarterly, {n_y} annual) → {out_dir}  "
          f"shard max {max(sizes) // 1024} KB, mean {int(sum(sizes) / len(sizes)) // 1024} KB, {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
