"""IPO history — Korea (KOSPI, KOSDAQ, KONEX): every new listing (신규상장) since a given date.

Lane H-B of the IPO monitor v2 (state/briefs/ipo-v2-filters-history.md, history data contract).
Stdlib + ipo_common + the live module ipo_src_kr (HTML helpers, name normaliser, SPAC test, 업종 ->
GICS rules and the SECLEVEL-1 TLS opener for 38.co.kr are reused, never edited).

SOURCES (read 2026-10-16)
  1. KRX KIND 신규상장기업현황 (official) — one POST per calendar year, every row on one page:
       POST https://kind.krx.co.kr/listinvstg/listingcompany.do
       method=searchListingTypeSub · forward=listingtype_sub · currentPageSize=3000 · pageIndex=1 ·
       listTypeArrStr=01|02| (신규상장 + 이전상장) · choicTypeArrStr=02|03|04|05| · secuGrpArrStr=ST|FS|MF|SC|RT|IF|DR| ·
       fromDate / toDate (YYYY-MM-DD) · marketType= (all three markets)
     11 cells per row: 회사명 [<img alt> = 유가증권 | 코스닥 | 코넥스, then status icons such as 상장폐지] ·
     상장일 · 상장유형 · 증권구분 · 업종 (KSIC class) · 국적 · 상장주선인/지정자문인 · 공모가(원) ·
     공모금액(천원 = 1,000 KRW) · 주요제품 · 최초상장주식수(주). The list keeps companies delisted since
     (status icon 상장폐지), so a year is complete. 2021: 116 신규상장 + 12 이전상장 rows.
     WHAT COUNTS AS AN IPO  every 신규상장 (new listing, KONEX included), plus an 이전상장 (market move)
     ONLY when it carries an offering (공모가 and 공모금액): a KONEX company that floats on KOSDAQ with a
     public offering (2021: 툴젠, 엠로, 씨이랩 … 10 of the 12) is that company's first public offering —
     the same step Taiwan counts as 初上櫃 from the Emerging board. A KOSDAQ -> KOSPI move (2021: PI첨단소재,
     엠씨넥스) has no offering and is dropped. Not requested: 재상장 (spin-off / relisting) and 합병상장 (a
     SPAC merger — the SPAC's own listing is the IPO and is counted).
  2. 38.co.kr 신규상장 (tracker; the live module's page, paged ?o=nw&page=N, 20 rows a page, newest
     first, EUC-KR) — the 38 deal number (the live feed's id "kr:n<no>"), the KRX short code from the
     chart link (-> ticker, tv_symbol KRX:<code>) and the first-day prices: 시초가 (open) and 첫날종가
     (first close) -> day1_ret = first close ÷ offer − 1, day1_src "exchange" (the source printed it).
     The walk stops at the first page whose oldest listing is before `since` (~33 pages for 2021 on).
     KIND is the spine: a 38.co.kr row with no KIND row is not added; a KIND row with no 38 row keeps id
     "kr:name-<normalised name>" (the live convention) and no ticker — KONEX listings, which 38.co.kr
     does not list.
JOIN  same listing day and same offer price (the 38 name and KIND's short name often differ:
  "엘리스그룹" vs "엘리스", "(유가)" suffixes); ties and misses fall back to the normalised name within
  ±3 days.
ROW  market Korea · cc KR · exchange KRX · board kospi | kosdaq | konex (the live feed writes None for
  KONEX; the history contract names "konex") · currency KRW · issue_price 공모가 · deal_size_lc 공모금액 ×
  1,000 · mcap_usd = 공모가 × 최초상장주식수 at the listing day's KRW rate (data/fx_series.parquet) ·
  is_spac (스팩 / 기업인수목적) -> sector Financials · is_reit (부동산투자회사 / 리츠 / 인프라투융자) ->
  Real Estate / Financials by name · sector from 업종 (ipo_src_kr.kr_sector; "Other" when the class is
  ambiguous), then the Cockpit universe (data/universe.csv) by code · industry = 업종 as KIND prints it ·
  lead_managers = 상장주선인 · name_en from the universe or the live module's registry
  (data/ipo/kr_registry.json, read only).

fetch(since, until, budget): one KIND POST per year + ~6 38.co.kr pages per year of history.
Run:  python3 pipeline/ipo_hist_kr.py [--since 2021-01-01] [--until today] [--budget 60] [--out f.json]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ipo_common as ic  # noqa: E402
import ipo_src_kr as kr  # noqa: E402

SOURCE = {
    "id": "kind_hist",
    "label": "KRX KIND new listings (신규상장기업현황) + 38.co.kr first-day prices",
    "url": "https://kind.krx.co.kr/listinvstg/listingcompany.do?method=searchListingTypeMain",
    "market": "Korea",
}

URL_KIND_LIST = "https://kind.krx.co.kr/listinvstg/listingcompany.do"
URL_KIND_PAGE = SOURCE["url"]
URL_38_NW = "https://www.38.co.kr/html/fund/index.htm?o=nw&page={page}"
HDR_KIND = {"Referer": URL_KIND_PAGE, "X-Requested-With": "XMLHttpRequest",
            "Accept": "text/html, */*; q=0.01", "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8"}
HDR_38 = kr._HDR_38
MAX_38_PAGES = 60
MIN_GAP_S = 3.0
MARKET, CC, CCY = "Korea", "KR", "KRW"
_BOARD = {"유가증권": "kospi", "코스닥": "kosdaq", "코넥스": "konex"}
_REIT_RE = re.compile(r"부동산투자회사|리츠|REIT|인프라투융자|위탁관리", re.I)
_DISPLAY_PAREN_RE = re.compile(r"\s*\((?:유가|코스닥|구[.,·]?[^)]*)\)")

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


def kind_form(year_from: str, year_to: str) -> dict:
    return {"method": "searchListingTypeSub", "forward": "listingtype_sub", "currentPageSize": "3000",
            "pageIndex": "1", "orderMode": "1", "orderStat": "D", "marketType": "", "listTypeArrStr": "01|02|",
            "choicTypeArrStr": "02|03|04|05|", "secuGrpArrStr": "ST|FS|MF|SC|RT|IF|DR|",
            "fromDate": year_from, "toDate": year_to, "country": "", "industry": "", "repMajAgntComp": "",
            "designAdvserComp": "", "searchCorpName": "", "searchCodeType": "", "repIsuSrtCd": "",
            "isurCd": ""}


_UNIVERSE: dict | None = None


def universe(path=None) -> dict:
    """{'005930': {'name','sector','industry'}} for the Korea rows of data/universe.csv (read once)."""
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
                out[code] = {"name": (r.get("name") or "").strip() or None,
                             "sector": sec if sec in ic.SECTORS else None,
                             "industry": (r.get("industry") or "").strip() or None}
    except OSError:
        out = {}
    if path is None:
        _UNIVERSE = out
    return out


def registry() -> dict:
    """The live module's company registry (normalised name -> {name_en, industry, code}); read only."""
    try:
        reg = kr.load_registry()
        return reg if isinstance(reg, dict) else {}
    except Exception:                             # noqa: BLE001
        return {}


_FX: dict = {}


def fx_on(ccy: str, day: str | None) -> float | None:
    """Units of `ccy` per USD on `day` from data/fx_series.parquet; ipo_common's fallback otherwise."""
    if ccy not in _FX:
        try:
            import pandas as pd
            d = pd.read_parquet(FX_PARQUET)
            s = d[d["symbol"] == ccy].sort_values("date")
            _FX[ccy] = (list(s["date"].dt.strftime("%Y-%m-%d")), list(s["value"].astype(float)))
        except Exception:                         # noqa: BLE001
            _FX[ccy] = ([], [])
    days, vals = _FX[ccy]
    if days and day:
        import bisect
        v = vals[max(bisect.bisect_right(days, day) - 1, 0)]
        if v and v > 0:
            return float(v)
    v = ic.FX_FALLBACK.get(ccy)
    return float(v) if v else None


def display_name(name: str) -> str:
    """'LGCNS (유가)' -> 'LGCNS'; '디티에스(구.동양티에스)' -> '디티에스'."""
    return _DISPLAY_PAREN_RE.sub("", name or "").strip()


# --------------------------------------------------------------------------- parse (pure)
def parse_kind_listings(text: str, stats: dict | None = None) -> list[dict]:
    """KIND 신규상장기업현황 fragment -> [{name, list_date, list_type, board, sec_type, industry, country,
    lead_managers, issue_price, deal_size_lc, product, shares, delisted, isur_cd}]."""
    out = []
    for tr in kr._TR_RE.finditer(text or ""):
        row = tr.group(1)
        if kr._is_header(row):
            continue
        cells = kr._cells(row)
        if len(cells) < 11:
            continue
        try:
            name = kr._strip(cells[0])
            day = ic.date(kr._strip(cells[1]))
            if not name or not day:
                raise ValueError("no name/date")
            alts = kr._ALT_RE.findall(cells[0])
            board = next((_BOARD[a] for a in alts if a in _BOARD), None)
            deal_k = ic.num(kr._strip(cells[8]))
            isur = re.search(r"fnDetailView\('(\d+)'", tr.group(0))
            out.append({
                "name": name, "list_date": day, "list_type": kr._strip(cells[2]), "board": board,
                "sec_type": kr._strip(cells[3]), "industry": kr._strip(cells[4]) or None,
                "country": kr._strip(cells[5]) or None, "lead_managers": kr._leads(kr._strip(cells[6])),
                "issue_price": kr._price(kr._strip(cells[7])),
                "deal_size_lc": round(deal_k * 1000) if deal_k and deal_k > 0 else None,
                "product": kr._strip(cells[9]) or None, "shares": kr._price(kr._strip(cells[10])),
                "delisted": "상장폐지" in alts, "isur_cd": isur.group(1) if isur else None,
            })
        except Exception:                          # noqa: BLE001 — one odd row never sinks the page
            if stats is not None:
                stats["kind_skipped"] = stats.get("kind_skipped", 0) + 1
    return out


def parse_38_nw(text: str, stats: dict | None = None) -> list[dict]:
    """38.co.kr ?o=nw page -> [{no, name, list_date, code, issue_price, open, close1, pending}].
    Cells: 기업명 · 신규상장일 · 현재가 · 전일비 · 공모가 · 공모가대비등락률 · 시초가 · 시초/공모 · 첫날종가 · 차트."""
    seg = kr._section(text, "기업명", "신규상장일", "공모가")
    out = []
    if seg is None:
        if stats is not None:
            stats["nw_table_missing"] = stats.get("nw_table_missing", 0) + 1
        return out
    for row in kr._rows(seg):
        if kr._is_header(row):
            continue
        cells = kr._cells(row)
        if len(cells) < 9:
            continue
        try:
            name = kr._strip(cells[0])
            day = ic.date(kr._strip(cells[1]))
            if not name or day is None:
                raise ValueError("no name/date")
            no = kr._NO_RE.search(cells[0])
            close1_txt = kr._strip(cells[8])
            out.append({
                "no": no.group(1) if no else None, "name": name, "list_date": day,
                "code": kr.krx_code(next((m.group(1) for m in kr._CHART_CODE_RE.finditer(row)), None)),
                "issue_price": kr._price(kr._strip(cells[4])), "open": kr._price(kr._strip(cells[6])),
                "close1": kr._price(close1_txt), "pending": "예정" in close1_txt,
            })
        except Exception:                          # noqa: BLE001
            if stats is not None:
                stats["nw_skipped"] = stats.get("nw_skipped", 0) + 1
    return out


def _days_apart(a: str, b: str) -> int:
    return abs((dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days)


_DIGITS_RE = re.compile(r"\d+")


def _names_match(a: str, b: str) -> bool:
    """Same company by normalised name (one contains the other); two SPACs match on their series number
    and the sponsor's first two letters ('에이치엠씨제7호스팩' == '에이치엠씨아이비스팩7호')."""
    x, y = kr.norm_name(display_name(a)), kr.norm_name(display_name(b))
    if not (x and y):
        return False
    if x == y or x in y or y in x:
        return True
    if kr.is_spac(a) and kr.is_spac(b):
        return _DIGITS_RE.findall(x)[-1:] == _DIGITS_RE.findall(y)[-1:] != [] and x[:2] == y[:2]
    return False


def is_ipo(k: dict) -> bool:
    """A 신규상장, or an 이전상장 that came with an offering (price and amount)."""
    t = k.get("list_type") or ""
    if t in ("신규상장", ""):
        return True
    return t == "이전상장" and bool(k.get("issue_price")) and bool(k.get("deal_size_lc"))


def join(kind_rows: list[dict], nw_rows: list[dict], stats: dict | None = None) -> list[tuple[dict, dict | None]]:
    """[(kind row, matching 38 row or None)]: same day + same price, else name within ±3 days."""
    stats = stats if stats is not None else {}
    by_day: dict[str, list[dict]] = {}
    for r in nw_rows:
        by_day.setdefault(r["list_date"], []).append(r)
    used: set[int] = set()
    pairs = []
    for k in kind_rows:
        cands = [r for r in by_day.get(k["list_date"], []) if id(r) not in used]
        pick = None
        same_price = [r for r in cands if k["issue_price"] and r["issue_price"] == k["issue_price"]]
        if len(same_price) == 1:
            pick = same_price[0]
        elif same_price:
            pick = next((r for r in same_price if _names_match(r["name"], k["name"])), None)
        if pick is None:
            near = [r for r in nw_rows if id(r) not in used and _days_apart(r["list_date"], k["list_date"]) <= 3
                    and _names_match(r["name"], k["name"])]
            pick = near[0] if len(near) == 1 else None
        if pick is not None:
            used.add(id(pick))
        stats["joined" if pick else "kind_only"] = stats.get("joined" if pick else "kind_only", 0) + 1
        pairs.append((k, pick))
    stats["nw_only"] = sum(1 for r in nw_rows if id(r) not in used)
    return pairs


def to_row(k: dict, n: dict | None, fx=fx_on, uni: dict | None = None, reg: dict | None = None) -> dict:
    """One joined (KIND, 38) pair -> history row."""
    uni = universe() if uni is None else uni
    reg = registry() if reg is None else reg
    code = (n or {}).get("code")
    name = k["name"]
    spac = kr.is_spac(name) or kr.is_spac((n or {}).get("name") or "")
    reit = bool(_REIT_RE.search(name)) or "부동산" in (k.get("industry") or "") and "투자" in name
    ent = reg.get(kr.norm_name(display_name((n or {}).get("name") or name))) or reg.get(kr.norm_name(name)) or {}
    u = uni.get(code or "") or {}
    if spac:
        sector = "Financials"
    elif reit:
        sector = "Financials" if "인프라" in name else "Real Estate"
    else:
        sector = kr.kr_sector(k.get("industry"))
        if sector == "Other" and ent.get("industry"):
            sector = kr.kr_sector(ent["industry"])
        if sector == "Other" and u.get("sector"):
            sector = u["sector"]
    price = k.get("issue_price") or (n or {}).get("issue_price")
    day1 = None
    if n and n.get("close1") and price:
        day1 = round(n["close1"] / price - 1.0, 4)
    mcap = None
    if price and k.get("shares") and fx is not None:
        rate = fx(CCY, k["list_date"])
        if rate:
            mcap = round(price * k["shares"] / rate, 0)
    if n and n.get("no"):
        rid = f"kr:n{n['no']}"
    else:
        rid = "kr:name-" + kr.norm_name(name)
    return new_hist_row(
        id=rid, ticker=code, tv_symbol=ic.tv_symbol("KRX", code) if code else None, name=name,
        name_en=u.get("name") or ent.get("name_en"), market=MARKET, cc=CC, exchange="KRX", board=k.get("board"),
        sector=sector, industry=k.get("industry"), list_date=k["list_date"], currency=CCY, issue_price=price,
        deal_size_lc=k.get("deal_size_lc"), mcap_usd=mcap, is_spac=spac, is_reit=reit,
        lead_managers=list(k.get("lead_managers") or []),
        day1_ret=day1, day1_src="exchange" if day1 is not None else None,
    )


def assemble(kind_rows, nw_rows, since: str, until: str, fx=fx_on, uni=None, reg=None,
             stats: dict | None = None) -> list[dict]:
    """KIND 신규상장 rows in [since, until] joined with 38.co.kr -> history rows (one per listing)."""
    stats = stats if stats is not None else {}
    kind_rows = [k for k in kind_rows if since <= k["list_date"] <= until]
    stats["moves_dropped"] = sum(1 for k in kind_rows if not is_ipo(k))
    kind_rows = [k for k in kind_rows if is_ipo(k)]
    nw_rows = [r for r in nw_rows if not r.get("pending")]
    rows, seen = [], set()
    for k, n in join(kind_rows, nw_rows, stats):
        row = to_row(k, n, fx=fx, uni=uni, reg=reg)
        if row["id"] in seen:
            stats["duplicates"] = stats.get("duplicates", 0) + 1
            continue
        seen.add(row["id"])
        rows.append(row)
    rows.sort(key=lambda r: (r["list_date"], r["id"]))
    return rows


# --------------------------------------------------------------------------- fetch
def _http(http, budget):
    if http is None:
        return ic.Http(min_gap_s=MIN_GAP_S, max_requests=budget)
    if budget is not None:
        http.max_requests = http.n_requests + int(budget)
    return http


def _sibling_38(http):
    """38.co.kr needs the SECLEVEL-1 TLS context; a real Http gets a sibling that shares its budget."""
    if isinstance(http, ic.Http) and http._urlopen is kr.urllib.request.urlopen:
        left = None if http.max_requests is None else max(0, int(http.max_requests) - http.n_requests)
        return ic.Http(min_gap_s=http.min_gap_s, retries=http.retries, max_requests=left,
                       urlopen=kr._legacy_urlopen, sleep=http._sleep)
    return http


def fetch(since: str, until: str, budget: int = 60, http=None) -> list[dict]:
    """Every KOSPI / KOSDAQ / KONEX new listing in [since, until]. ≤ budget requests."""
    since, until = ic.today_str(since), ic.today_str(until)
    http = _http(http, budget)
    LAST_RUN.clear()
    LAST_RUN.update({"source": SOURCE["id"], "kind_years": [], "nw_pages": 0, "complete": True,
                     "notes": [], "stats": {}})
    kind_rows = []
    for year in range(int(since[:4]), int(until[:4]) + 1):
        lo, hi = max(since, f"{year}-01-01"), min(until, f"{year}-12-31")
        try:
            r = http.post_form(URL_KIND_LIST, kind_form(lo, hi), headers=HDR_KIND, timeout=60)
        except ic.IpoFetchError as e:
            LAST_RUN["notes"].append(f"kind {year}: {e}")
            LAST_RUN["complete"] = False
            continue
        if not r.ok:
            LAST_RUN["notes"].append(f"kind {year}: HTTP {r.status}")
            LAST_RUN["complete"] = False
            continue
        kind_rows += parse_kind_listings(r.text, LAST_RUN["stats"])
        LAST_RUN["kind_years"].append(year)
    if not LAST_RUN["kind_years"]:
        raise ic.IpoFetchError(f"{SOURCE['id']}: no KIND year read ({'; '.join(LAST_RUN['notes'])})")
    sub = _sibling_38(http)
    nw_rows = []
    for page in range(1, MAX_38_PAGES + 1):
        try:
            r = sub.get(URL_38_NW.format(page=page), headers=HDR_38, encoding="euc-kr", timeout=40)
        except ic.IpoFetchError as e:
            LAST_RUN["notes"].append(f"38 nw page {page}: {e}")
            LAST_RUN["complete"] = False
            break
        got = parse_38_nw(r.text, LAST_RUN["stats"]) if r.ok else []
        if not got:
            LAST_RUN["notes"].append(f"38 nw page {page}: HTTP {r.status}, no rows")
            if not r.ok or page == 1:                 # a refused page, not the end of the list: day-1 prices are missing
                LAST_RUN["complete"] = False
            break
        LAST_RUN["nw_pages"] += 1
        nw_rows += got
        if min(x["list_date"] for x in got) < since:
            break
    if sub is not http:
        http.n_requests += sub.n_requests
        http.log.extend(sub.log)
    rows = assemble(kind_rows, nw_rows, since, until, stats=LAST_RUN["stats"])
    LAST_RUN["rows"] = len(rows)
    LAST_RUN["requests"] = http.n_requests
    return rows


def _main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--since", default="2021-01-01")
    ap.add_argument("--until", default=dt.date.today().isoformat())
    ap.add_argument("--budget", type=int, default=60)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    rows = fetch(a.since, a.until, a.budget)
    if a.out:
        ic.atomic_write_json(a.out, rows)
    by = {}
    for r in rows:
        by[r["list_date"][:4]] = by.get(r["list_date"][:4], 0) + 1
    print(f"kr: {len(rows)} rows {dict(sorted(by.items()))} · {json.dumps({k: v for k, v in LAST_RUN.items() if k != 'notes'})}")


if __name__ == "__main__":
    _main()
