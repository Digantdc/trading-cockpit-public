#!/usr/bin/env python3
"""ETFs + ETNs of the US and five Asian markets from TradingView's scanner -> data/etf/scan.json.

Phase 2 (2026-11-06, brief state/briefs/etf-asia.md): besides the US universe, Japan, South Korea,
Taiwan, Hong Kong and India - one scanner path per market (etf_common.MARKETS), TradingView-primary
lines only (drops NSE/BSE twins and HK currency counters), plus the non-primary local lines of a US
fund (same ISIN as a US fund in the universe: TSE:1557 = SPY, HKEX:3455 = QQQ) which build_etf.py
marks as cross-listings (`xl`). Every row carries `mk` (market id) and `aum_usd` (AUM at the
as-of FX rate, for ordering); the fx block holds TradingView's FX_IDC USD crosses. A market whose
scan comes back short keeps its last good rows (counts.carried names it), so one throttled market
never empties the others.

One row per fund with every field the ETFs tab needs that the scanner serves
(brief state/briefs/etf-dashboard.md §6): identity, AUM + AUM change, flows,
NAV total returns, price performance, cost, income, leverage flags, the
classification codes (category/focus/niche/strategy/weighting/selection) and
hashes (asset_class/holdings_region/leverage) that fetch_etf_profiles.py
decodes into labels, and the trend fields (SMA50/200, RSI, 52-week range).

  python3 pipeline/fetch_etf_scan.py            # writes scan.json + scan_hist/<as_of>.json.gz
  python3 pipeline/fetch_etf_scan.py --dry-run  # fetch + print counts, write nothing

Output: {"as_of": "YYYY-MM-DD" (US: last session in the bars), "generated": iso,
         "n": int, "counts": {...}, "markets": {ID: {n, as_of, counts}},
         "fx": {"as_of", "how", "src", "rates": {ccy: units per USD}},
         "rows": {"AMEX:SPY": {field: value, ..., "mk": "US", "aum_usd": float}}}
Null fields are dropped from rows (absent = null). Runs in ~10-20 s.
"""
import argparse
import collections
import gzip
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import etf_common as ec  # noqa: E402

COLS = [
    "name", "description", "exchange", "type", "subtype", "typespecs", "close", "close[1]",
    "change", "currency", "time", "daily-bar.time", "volume",
    "aum", "aum_perf.1M", "aum_perf.3M", "aum_perf.YTD", "aum_perf.1Y", "aum_perf.3Y", "aum_perf.5Y",
    "expense_ratio", "issuer", "brand", "launch_date", "first_bar_time",
    "leverage", "leverage_ratio", "leveraged_flag", "inverse_flag",
    "asset_class", "category", "focus", "niche", "strategy", "weighting_scheme",
    "selection_criteria", "holdings_region",
    "etf_holdings_count", "nav", "nav_discount_premium", "actively_managed",
    "currency_hedged_flag", "transparent_holding_flag",
    "dividends_yield", "dividends_frequency", "dividend_ex_date_recent", "dividend_amount_recent",
    "fund_flows.1M", "fund_flows.3M", "fund_flows.YTD", "fund_flows.1Y", "fund_flows.3Y",
    "fund_flows.5Y",
    "nav_total_return.1M", "nav_total_return.3M", "nav_total_return.6M", "nav_total_return.YTD",
    "nav_total_return.1Y", "nav_total_return.3Y", "nav_total_return.5Y",
    "Perf.W", "Perf.1M", "Perf.3M", "Perf.6M", "Perf.YTD", "Perf.Y", "Perf.3Y", "Perf.5Y",
    "Perf.10Y", "Perf.All",
    "beta_1_year", "Volatility.D", "Volatility.W", "Volatility.M",
    "average_volume_30d_calc", "Value.Traded",
    "RSI", "SMA50", "SMA200", "price_52_week_high", "price_52_week_low", "High.All",
    "index_provider", "country_code_fund", "is_primary", "logoid",
    "isin", "fundamental_currency_code",
]
CHUNK = 2000
MIN_ROWS_ETF = 3000          # live tape ~5.7k primary ETFs (2026-11-03)
MIN_KEEP_FRAC = 0.8          # refuse to overwrite a good scan with a much smaller one
# phase 2 markets: a scan under MIN_ROWS_MK primary lines (or < MIN_KEEP_FRAC of last run) is a
# throttle -> that market keeps last run's rows (2026-11-06 primaries: JP 465, KR 1465, TW 370,
# HK 252, IN 366)
MIN_ROWS_MK = {"JP": 200, "KR": 600, "TW": 150, "HK": 100, "IN": 150}
FX_URL = "https://scanner.tradingview.com/forex/scan"
FX_CARRY_DAYS = 7            # a failed FX read carries last run's rates for at most a week


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def scan_filter(flt, label, market="america"):
    """Every row matching `flt`, in CHUNK-sized name-sorted pages (stable under ticks).
    `market` = the scanner path (america, japan, korea, taiwan, hongkong, india): the body's
    "markets" key does NOT switch markets, the URL does."""
    rows, total, start = {}, None, 0
    url = f"https://scanner.tradingview.com/{market}/scan"
    while total is None or start < total:
        body = {"filter": flt, "columns": COLS, "range": [start, start + CHUNK],
                "sort": {"sortBy": "name", "sortOrder": "asc"}, "markets": [market],
                "options": {"lang": "en"}}
        # a throttled scan comes back 200 with no rows: demand rows while more are expected
        payload = ec.scanner_post(body, url=url,
                                  min_rows=1 if total is None or start < total else 0, log=log)
        total = payload.get("totalCount") or 0
        data = payload.get("data") or []
        for item in data:
            rows[item["s"]] = dict(zip(COLS, item["d"]))
        log(f"  {label}: rows {start}-{start + len(data)} of {total}")
        if not data:
            break
        start += CHUNK
    return rows, total


ETF = {"left": "typespecs", "operation": "has", "right": ["etf"]}
# OTC lines are foreign (UCITS / Canadian) funds quoted over the counter - phase 2,
# even when TradingView flags the OTC line primary (13 Irish funds on 2026-11-03).
NOT_OTC = {"left": "exchange", "operation": "not_in_range", "right": ["OTC"]}


def scan_universe():
    """Primary exchange-listed US ETFs + the exchange listings TradingView mis-flags as
    non-primary (IJJ, FNGU, AMJB... ~55 real US funds on 2026-11-03; the other ~320
    non-primary lines are OTC copies of UCITS/Canadian funds = phase 2).
    TradingView has no `etn` typespec: ETNs are typespec etf (kind is set in build
    from the legal structure / name)."""
    prim, n_prim = scan_filter([ETF, {"left": "is_primary", "operation": "equal", "right": True},
                                NOT_OTC], "etf primary")
    extra, n_extra = scan_filter([ETF, {"left": "is_primary", "operation": "equal", "right": False},
                                  NOT_OTC], "etf non-primary exchange-listed")
    have = {ec.plain(s) for s in prim}
    added = {s: r for s, r in extra.items() if ec.plain(s) not in have}
    for r in added.values():
        r["np"] = 1                     # flag: listed but not TV-primary
    prim.update(added)
    for r in prim.values():
        r["mk"] = "US"
    return prim, {"primary": n_prim, "nonprimary_listed": n_extra, "nonprimary_added": len(added)}


def pick_market(lines, mk, us_isins):
    """One market's universe from ALL its ETF lines: TradingView-primary lines (decision 2), plus,
    per US ISIN not already primary here, ONE non-primary local line of that US fund (the
    cross-listing; the market's own currency counter first, then the most traded). Keys stay the
    TradingView symbol; build_etf.py derives TICKER.MK."""
    cur = ec.MARKET[mk]["cur"]
    prim = {s: r for s, r in lines.items() if r.get("is_primary") is True}
    have = {r.get("isin") for r in prim.values() if r.get("isin")}
    xl = {}
    for s, r in lines.items():
        isin = r.get("isin")
        if s in prim or not isin or isin in have or isin not in us_isins:
            continue
        key = (r.get("currency") == cur, ec.num(r.get("Value.Traded")) or 0)
        if isin not in xl or key > xl[isin][0]:
            xl[isin] = (key, s)
    out = dict(prim)
    for _, s in xl.values():
        out[s] = dict(lines[s], xlc=1)          # flag: a local line of a US fund (non-primary)
    for r in out.values():
        r["mk"] = mk
    return out, {"lines": len(lines), "primary": len(prim), "us_crosslist_lines": len(xl)}


def scan_market(mk, us_isins):
    m = ec.MARKET[mk]
    lines, total = scan_filter([ETF], f"{mk} etf lines", market=m["scan"])
    if total and len(lines) < 0.95 * total:
        raise RuntimeError(f"{mk}: {len(lines)} of {total} lines - short read")
    return pick_market(lines, mk, us_isins)


def fetch_fx(prev_fx=None, today=None):
    """USD crosses for every market currency (+ CNY for HK's renminbi counters) in ONE scanner
    request -> {"as_of", "how": live|carried|partial, "src", "rates": {ccy: units per USD}}.
    A failed read carries last run's rates for FX_CARRY_DAYS; older than that = no rates (USD
    columns stay null for those markets, never wrong)."""
    ccys = sorted({m["cur"] for m in ec.MARKETS if m["cur"] != "USD"} | {"CNY"})
    tickers = [f"FX_IDC:USD{c}" for c in ccys]
    today = today or time.strftime("%Y-%m-%d")
    rates, err = {}, None
    try:
        payload = ec.scanner_post({"symbols": {"tickers": tickers}, "columns": ["close", "time"]},
                                  url=FX_URL, min_rows=len(tickers) - 1, log=log)
        for it in payload.get("data") or []:
            c = it["s"].split(":", 1)[-1][3:]
            v = ec.num((it.get("d") or [None])[0])
            if c in ccys and v and v > 0:
                rates[c] = v
    except RuntimeError as e:
        err = str(e)
    prev = prev_fx or {}
    prev_rates = prev.get("rates") or {}
    age = None
    try:
        age = (time.mktime(time.strptime(today, "%Y-%m-%d"))
               - time.mktime(time.strptime(str(prev.get("as_of")), "%Y-%m-%d"))) / 86400
    except (TypeError, ValueError):
        pass
    live = set(rates)
    carried = []
    for c in ccys:
        if c not in rates and c in prev_rates and age is not None and 0 <= age <= FX_CARRY_DAYS:
            rates[c] = prev_rates[c]
            carried.append(c)
    if live and not carried and len(live) == len(ccys):
        how = "live"
    elif live:
        how = "partial"                       # some live, the rest carried or missing
    else:
        how = "carried" if carried else "missing"
    out = {"as_of": today if live else (prev.get("as_of") if carried else today), "how": how,
           "src": "TradingView FX_IDC USD crosses (units per US$1)", "rates": dict(sorted(rates.items()))}
    if carried:
        out["carried"] = carried
    if err:
        out["error"] = err[:200]
    log(f"fx {how}: " + ", ".join(f"{c} {v:g}" for c, v in out["rates"].items()))
    return out


def as_of_from(rows, tz=None):
    """Last session date = the most common daily-bar date among funds with AUM >= $1B
    (halted / dormant funds carry older bars). `tz` dates a bar in the exchange's zone (an
    Asian session opens before 00:00 UTC). AUM in US$ when the row has aum_usd."""
    c = collections.Counter()

    def day(t):
        if not tz:
            return ec.epoch_to_date(t)
        import datetime as dt
        from zoneinfo import ZoneInfo
        return dt.datetime.fromtimestamp(float(t), ZoneInfo(tz)).strftime("%Y-%m-%d")
    for r in rows.values():
        t = r.get("daily-bar.time") or r.get("time")
        aum = r["aum_usd"] if "aum_usd" in r else ec.num(r.get("aum"))
        if t and (aum or 0) >= 1e9:
            c[day(t)] += 1
    if not c:
        for r in rows.values():
            t = r.get("daily-bar.time") or r.get("time")
            if t:
                c[day(t)] += 1
    return c.most_common(1)[0][0] if c else time.strftime("%Y-%m-%d")


def _nonnull(r):
    return {k: v for k, v in r.items() if v is not None}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="fetch and report, write nothing")
    ap.add_argument("--markets", default=",".join(ec.MARKET_IDS[1:]),
                    help="non-US markets to scan (comma ids; default all); the rest keep last run's rows")
    args = ap.parse_args(argv)
    want = [m.strip().upper() for m in args.markets.split(",") if m.strip()]

    t0 = time.time()
    prev = ec.read_json(ec.SCAN_JSON, {}) or {}
    prev_rows = prev.get("rows") or {}
    raw, scan_counts = scan_universe()
    rows = {sym: _nonnull(r) for sym, r in raw.items()}
    if len(rows) < MIN_ROWS_ETF:
        raise SystemExit(f"only {len(rows)} US ETF rows (< {MIN_ROWS_ETF}) - TradingView throttled; "
                         "scan.json left untouched")
    n_prev_us = sum(1 for s, r in prev_rows.items() if ec.market_of(s, r) == "US")
    if n_prev_us and len(rows) < MIN_KEEP_FRAC * n_prev_us:
        raise SystemExit(f"{len(rows)} US rows vs {n_prev_us} last run - refusing to shrink the "
                         "universe; scan.json left untouched")
    us_isins = {r["isin"] for r in rows.values() if r.get("isin")}
    mk_counts, carried = {"US": dict(scan_counts)}, []
    for mk in ec.MARKET_IDS[1:]:
        prev_mk = {s: r for s, r in prev_rows.items() if ec.market_of(s, r) == mk}
        if mk not in want:
            rows.update(prev_mk)
            mk_counts[mk] = {"carried": True, "why": "not scanned this run", "rows": len(prev_mk)}
            continue
        try:
            time.sleep(1.0 + random.random())          # polite: one market at a time
            got, cnt = scan_market(mk, us_isins)
            got = {s: _nonnull(r) for s, r in got.items()}
            if cnt["primary"] < MIN_ROWS_MK.get(mk, 50):
                raise RuntimeError(f"only {cnt['primary']} primary lines (< {MIN_ROWS_MK.get(mk, 50)})")
            if prev_mk and len(got) < MIN_KEEP_FRAC * len(prev_mk):
                raise RuntimeError(f"{len(got)} rows vs {len(prev_mk)} last run")
        except RuntimeError as e:
            log(f"  {mk}: {e} - keeping last run's {len(prev_mk)} rows")
            got, cnt = prev_mk, {"carried": True, "why": str(e)[:200]}
            carried.append(mk)
        rows.update(got)
        mk_counts[mk] = dict(cnt, rows=len(got))

    fx = fetch_fx(prev.get("fx"))
    by_mk = collections.defaultdict(dict)
    for sym, r in rows.items():
        mk = ec.market_of(sym, r)
        r["mk"] = mk
        r.pop("aum_usd", None)
        if mk == "US":                                  # v1: US AUM is US$ as served
            v = ec.num(r.get("aum"))
        else:                                           # AUM is in the fund's fundamental currency
            v = ec.to_usd(r.get("aum"), r.get("fundamental_currency_code") or r.get("currency"), fx)
        if v is not None:
            r["aum_usd"] = round(v, 0)
        by_mk[mk][sym] = r
    markets = {}
    for mk in ec.MARKET_IDS:
        mrows = by_mk.get(mk) or {}
        tz = None if mk == "US" else ec.MARKET[mk]["tz"]
        aum = sum(r.get("aum_usd") or 0 for r in mrows.values())
        markets[mk] = {"n": len(mrows), "as_of": as_of_from(mrows, tz) if mrows else None,
                       "with_aum": sum(1 for r in mrows.values() if r.get("aum_usd")),
                       "aum_total_bn_usd": round(aum / 1e9, 1), "counts": mk_counts.get(mk) or {}}
    as_of = markets["US"]["as_of"]
    us = by_mk["US"]
    counts = dict(scan_counts, rows=len(rows), us_rows=len(us),
                  with_aum=sum(1 for r in us.values() if ec.num(r.get("aum"))),
                  aum_total_bn=round(sum(ec.num(r.get("aum")) or 0 for r in us.values()) / 1e9, 1),
                  carried=carried)
    out = {"as_of": as_of, "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "n": len(rows), "counts": counts, "markets": markets, "fx": fx, "cols": COLS,
           "rows": dict(sorted(rows.items()))}
    log(f"scan: {len(rows)} rows in {time.time() - t0:.1f}s; "
        + "; ".join(f"{mk} {v['n']} (as_of {v['as_of']}, ${v['aum_total_bn_usd']}B)"
                    for mk, v in markets.items()) + (f"; CARRIED {carried}" if carried else ""))
    if args.dry_run:
        return out
    ec.write_json_atomic(ec.SCAN_JSON, out)
    ec.SCAN_HIST.mkdir(parents=True, exist_ok=True)
    hist = ec.SCAN_HIST / f"{as_of}.json.gz"
    tmp = hist.with_suffix(".gz.tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"))
    tmp.replace(hist)
    log(f"wrote {ec.SCAN_JSON.relative_to(ec.ROOT)} ({ec.SCAN_JSON.stat().st_size / 1e6:.1f} MB) "
        f"+ {hist.relative_to(ec.ROOT)}")
    return out


if __name__ == "__main__":
    main()
