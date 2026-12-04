"""IPO history — China A-shares (Shanghai, Shenzhen, Beijing): every IPO listed since a given date.

Lane H-B of the IPO monitor v2 (state/briefs/ipo-v2-filters-history.md, history data contract).
Stdlib + ipo_common + the live module ipo_src_cn (its board / sector / name helpers are reused, never
edited). pandas is used lazily, only for the listing-day FX of the market cap.

SOURCE  Eastmoney data centre, report RPTA_APP_IPOAPPLY (the same JSON feed the live module reads),
filtered on the listing day and paged 500 rows at a time, oldest first:
  https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPTA_APP_IPOAPPLY&columns=ALL
      &filter=(LISTING_DATE>='2021-01-01')(LISTING_DATE<='2026-10-16')&pageSize=500&pageNumber=N
      &sortColumns=LISTING_DATE,SECURITY_CODE&sortTypes=1,1&source=WEB&client=WEB
  Read live 2026-10-16: 1,602 rows since 2021-01-01, 4 pages. The filter works (the live module's
  "never send filter=" note predates source=WEB&client=WEB). The SECOND sort key matters: sorted on
  LISTING_DATE alone the pages overlap on a busy listing day (688032 came back on pages 1 and 2 while
  301096 was on neither), so the code breaks the tie and rows are de-duplicated by code anyway.
  Year counts that day (SSE + SZSE + BJSE): 2021 521 · 2022 424 · 2023 313 · 2024 100 · 2025 116 ·
  2026 YTD 128 — in line with the published A-share totals (~520 / ~430 / ~310 / ~100).

COLUMNS (units as in ipo_src_cn's map, re-checked on the 1,602 rows)
  SECURITY_CODE -> ticker, id "cn:<code>" (the live feed's id) · SECURITY_NAME_ABBR -> name (Chinese)
  code prefix -> exchange SSE | SZSE | BJSE and board main | star | chinext | sme (ipo_src_cn.exchange_board)
  LISTING_DATE -> list_date · ISSUE_PRICE [CNY] -> issue_price
  TOTAL_RAISE_FUNDS [亿元 = 1e8 CNY] -> deal_size_lc; null on every Beijing row (315 of 1,602) ->
      ISSUE_PRICE × ISSUE_NUM [万股 = 1e4 shares]
  TOTAL_SHARES [shares, after the issue] × ISSUE_PRICE -> market cap at the offer, CNY -> mcap_usd at
      the listing day's CNY rate (data/fx_series.parquet, TradingView FX; ipo_common's fallback table
      when the file has no rate). Beijing rows carry no TOTAL_SHARES -> None.
  LD_CLOSE_CHANGE [% close of the first day vs the offer] -> day1_ret as a FRACTION (44.0079 -> 0.4401),
      day1_src "exchange" (the source printed it). Present on every listed row but today's listings.
  INDUSTRY_CODE / INDUSTRY_NAME (CSRC class) -> sector (GICS-11) + industry (English CSRC label)
      via ipo_src_cn.sector_industry; MAIN_BUSINESS keyword rules when the class is missing (Beijing).
  UNDERWRITER_ORG -> lead_managers (null on Beijing rows)
  name_en: the Cockpit universe (data/universe.csv, TradingView names) when the code is in it.
  tv_symbol: SSE:<code> / SZSE:<code>; None for Beijing — TradingView does not carry BJSE, and
      "BSE:<code>" would be a Bombay symbol.
BEIJING BEFORE 2021-11-15  The Beijing Stock Exchange opened on 2021-11-15. The 30 Beijing rows listed
  earlier in 2021 are public offerings onto the NEEQ select tier (精选层) that moved to the new exchange
  on its first day; Eastmoney lists them as IPOs and so do we (exchange BJSE, board sme, list_date =
  the select-tier listing day). Count them out with NEEQ_SELECT_CUTOFF if a cleaner series is needed.

fetch(since, until, budget) -> rows in the history contract's keys; pricing keys stay None. A page
that fails ends the walk (the rows read so far are returned, LAST_RUN["complete"] False); no page at
all raises IpoFetchError so the orchestrator keeps its checkpoint.

Run:  python3 pipeline/ipo_hist_cn.py [--since 2021-01-01] [--until today] [--budget 20] [--out f.json]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ipo_common as ic  # noqa: E402
import ipo_src_cn as cn  # noqa: E402

SOURCE = {
    "id": "eastmoney_hist",
    "label": "Eastmoney data centre — A-share IPOs by listing day (新股申购 history)",
    "url": "https://data.eastmoney.com/xg/xg/default.html",
    "market": "China",
}

API = "https://datacenter-web.eastmoney.com/api/data/v1/get"
HEADERS = cn.HEADERS
PAGE_SIZE = 500
MAX_PAGES = 20                 # 1,602 rows since 2021 = 4 pages; the cap only stops a runaway walk
MIN_GAP_S = 2.0
NEEQ_SELECT_CUTOFF = "2021-11-15"
MARKET, CC, CCY = "China", "CN", "CNY"

COLS = ("id", "ticker", "tv_symbol", "name", "name_en", "market", "cc", "exchange", "board", "sector",
        "industry", "list_date", "currency", "issue_price", "deal_size_lc", "deal_size_usd", "mcap_usd",
        "is_spac", "is_reit", "lead_managers", "day1_ret", "day1_src", "last", "last_asof", "since_ret",
        "trading")

LAST_RUN: dict = {}
ROOT = Path(__file__).resolve().parent.parent
UNIVERSE_CSV = ROOT / "data" / "universe.csv"
FX_PARQUET = ROOT / "data" / "fx_series.parquet"


# --------------------------------------------------------------------------- small helpers
def new_hist_row(**kw) -> dict:
    """A row with every contract key (None / False / [] defaults). Unknown keys raise TypeError."""
    row = {k: None for k in COLS}
    row.update(is_spac=False, is_reit=False, lead_managers=[])
    for k, v in kw.items():
        if k not in row:
            raise TypeError(f"not a history column: {k}")
        row[k] = v
    return row


def page_url(since: str, until: str, page: int, page_size: int = PAGE_SIZE) -> str:
    flt = f"(LISTING_DATE>='{since}')(LISTING_DATE<='{until}')"
    q = {"reportName": "RPTA_APP_IPOAPPLY", "columns": "ALL", "filter": flt, "pageSize": page_size,
         "pageNumber": page, "sortColumns": "LISTING_DATE,SECURITY_CODE", "sortTypes": "1,1",
         "source": "WEB", "client": "WEB"}
    return API + "?" + urllib.parse.urlencode(q, safe="(),'")


_UNIVERSE: dict | None = None


def universe(path=None) -> dict:
    """{'600202': {'name','sector','industry'}} for the China rows of data/universe.csv (read once)."""
    global _UNIVERSE
    if _UNIVERSE is not None and path is None:
        return _UNIVERSE
    out = {}
    try:
        with open(path or UNIVERSE_CSV, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r.get("region") != MARKET:
                    continue
                code = (r.get("symbol") or "").split(".")[0]
                sec = (r.get("sector") or "").strip()
                out[code] = {"name": (r.get("name") or "").replace(" Class A", "").strip() or None,
                             "sector": sec if sec in ic.SECTORS else None,
                             "industry": (r.get("industry") or "").strip() or None}
    except OSError:
        out = {}
    if path is None:
        _UNIVERSE = out
    return out


_FX: dict = {}


def fx_on(ccy: str, day: str | None) -> float | None:
    """Units of `ccy` per USD on `day` (last print on or before it; the first print when the day is older
    than the file) from data/fx_series.parquet; ipo_common's fallback table when the file lacks it."""
    if ccy not in _FX:
        try:
            import pandas as pd
            d = pd.read_parquet(FX_PARQUET)
            s = d[d["symbol"] == ccy].sort_values("date")
            _FX[ccy] = (list(s["date"].dt.strftime("%Y-%m-%d")), list(s["value"].astype(float)))
        except Exception:                         # noqa: BLE001 — no pandas / no file / bad file
            _FX[ccy] = ([], [])
    days, vals = _FX[ccy]
    if days and day:
        import bisect
        i = bisect.bisect_right(days, day) - 1
        v = vals[max(i, 0)]
        if v and v > 0:
            return float(v)
    v = ic.FX_FALLBACK.get(ccy)
    return float(v) if v else None


# --------------------------------------------------------------------------- parse (pure)
parse_page = cn.parse_page          # (records, meta) from one API reply


def record_to_row(rec: dict, fx=fx_on, uni: dict | None = None) -> dict | None:
    """One Eastmoney record -> history row, or None when it has no code, exchange or listing day."""
    if not isinstance(rec, dict):
        return None
    code = cn.security_code(rec)
    if code is None:
        return None
    list_day = cn.day(rec.get("LISTING_DATE"))
    if list_day is None:
        return None
    market_text = " ".join(cn._s(rec.get(k)) for k in ("MARKET", "MARKET_TYPE_NEW", "TRADE_MARKET"))
    exchange, board = cn.exchange_board(code, rec.get("SECUCODE"), market_text)
    if exchange is None:
        return None
    name = cn._name(rec) or code
    price = cn.pos_num(rec.get("ISSUE_PRICE"))
    shares_wan = cn.pos_num(rec.get("ISSUE_NUM")) or cn.pos_num(rec.get("TOTAL_ISSUE_NUM"))
    raise_yi = cn.pos_num(rec.get("TOTAL_RAISE_FUNDS"))
    if raise_yi is not None:
        deal = round(raise_yi * cn.YI, 2)
    elif price is not None and shares_wan is not None:
        deal = round(price * shares_wan * cn.WAN, 2)
    else:
        deal = None
    mcap_usd = None
    total_shares = cn.pos_num(rec.get("TOTAL_SHARES"))
    if price is not None and total_shares is not None and fx is not None:
        rate = fx(CCY, list_day)
        if rate:
            mcap_usd = round(price * total_shares / rate, 0)
    d1 = cn.clean_num(rec.get("LD_CLOSE_CHANGE"))
    day1 = round(d1 / 100.0, 4) if d1 is not None and d1 > -100 else None
    sector, industry = cn.sector_industry(rec)
    u = (universe() if uni is None else uni).get(code) or {}
    if sector == "Other" and u.get("sector"):
        sector = u["sector"]
    return new_hist_row(
        id=f"cn:{code}", ticker=code,
        tv_symbol=ic.tv_symbol(exchange, code) if exchange in ("SSE", "SZSE") else None,
        name=name, name_en=u.get("name"), market=MARKET, cc=CC, exchange=exchange, board=board,
        sector=sector, industry=industry, list_date=list_day, currency=CCY, issue_price=price,
        deal_size_lc=deal, mcap_usd=mcap_usd, is_spac=False, is_reit=False,
        lead_managers=cn._lead_managers(rec.get("UNDERWRITER_ORG")),
        day1_ret=day1, day1_src="exchange" if day1 is not None else None,
    )


def parse_records(records, since: str, until: str, fx=fx_on, uni: dict | None = None,
                  stats: dict | None = None) -> list[dict]:
    """Records -> rows listed within [since, until], one per code (first seen wins). Never raises."""
    stats = stats if stats is not None else {}
    rows, seen = [], set()
    for rec in records or []:
        try:
            row = record_to_row(rec, fx=fx, uni=uni)
        except Exception:                          # noqa: BLE001 — one odd record never sinks the walk
            stats["malformed"] = stats.get("malformed", 0) + 1
            continue
        if row is None:
            stats["skipped"] = stats.get("skipped", 0) + 1
            continue
        if not (since <= row["list_date"] <= until):
            stats["out_of_range"] = stats.get("out_of_range", 0) + 1
            continue
        if row["id"] in seen:
            stats["duplicates"] = stats.get("duplicates", 0) + 1
            continue
        seen.add(row["id"])
        rows.append(row)
    return rows


# --------------------------------------------------------------------------- fetch
def _http(http, budget):
    if http is None:
        return ic.Http(min_gap_s=MIN_GAP_S, max_requests=budget)
    if budget is not None:
        http.max_requests = http.n_requests + int(budget)
    return http


def fetch(since: str, until: str, budget: int = 40, http=None) -> list[dict]:
    """Every A-share IPO listed in [since, until] (ISO days, inclusive). ≤ budget requests."""
    since, until = ic.today_str(since), ic.today_str(until)
    http = _http(http, budget)
    LAST_RUN.clear()
    LAST_RUN.update({"source": SOURCE["id"], "pages": 0, "records": 0, "complete": False, "notes": [],
                     "stats": {}})
    records, page, pages_total = [], 1, None
    while page <= MAX_PAGES:
        try:
            r = http.get(page_url(since, until, page), headers=HEADERS, timeout=60)
        except ic.IpoFetchError as e:
            LAST_RUN["notes"].append(f"page {page}: {e}")
            break
        recs, meta = parse_page(r.data if r.ok else b"")
        if not r.ok or not meta["ok"]:
            if meta.get("code") == 9201 and page > 1:          # "返回数据为空": walked past the end
                LAST_RUN["complete"] = True
            else:
                LAST_RUN["notes"].append(f"page {page}: HTTP {r.status} {meta.get('message')}")
            break
        LAST_RUN["pages"] += 1
        records.extend(recs)
        pages_total = meta.get("pages") or pages_total
        if not recs or (pages_total and page >= int(pages_total)):
            LAST_RUN["complete"] = True
            break
        page += 1
    LAST_RUN["records"] = len(records)
    LAST_RUN["requests"] = http.n_requests
    if LAST_RUN["pages"] == 0:
        raise ic.IpoFetchError(f"{SOURCE['id']}: no page read ({'; '.join(LAST_RUN['notes'])})")
    rows = parse_records(records, since, until, stats=LAST_RUN["stats"])
    LAST_RUN["rows"] = len(rows)
    return rows


def _main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--since", default="2021-01-01")
    ap.add_argument("--until", default=dt.date.today().isoformat())
    ap.add_argument("--budget", type=int, default=40)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    rows = fetch(a.since, a.until, a.budget)
    if a.out:
        ic.atomic_write_json(a.out, rows)
    by = {}
    for r in rows:
        by[r["list_date"][:4]] = by.get(r["list_date"][:4], 0) + 1
    print(f"cn: {len(rows)} rows {dict(sorted(by.items()))} · {json.dumps({k: v for k, v in LAST_RUN.items() if k != 'notes'})}")


if __name__ == "__main__":
    _main()
