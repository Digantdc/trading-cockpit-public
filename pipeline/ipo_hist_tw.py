"""IPO history — Taiwan (TWSE 上市 + TPEx 上櫃): every initial listing since a given date.

Lane H-B of the IPO monitor v2 (state/briefs/ipo-v2-filters-history.md, history data contract).
Stdlib + ipo_common + the live module ipo_src_tw (ROC dates, transfer notes, 產業別 -> GICS map and
company-profile parser are reused, never edited).

SOURCES (official, no key; read 2026-10-16)
  1. TWSE 公開申購公告-抽籤日程表 — the public-subscription (lottery) tranche of EVERY underwritten offering
     in Taiwan, TWSE and TPEx alike, one JSON per year (data-api of www.twse.com.tw/zh/announcement/public.html):
       https://www.twse.com.tw/rwd/zh/announcement/publicForm?date=2021&response=json
       fields: 證券名稱 · 證券代號 · 發行市場 (初上市 / 初上櫃 / 上市增資 / 第一上市公司初上市 / 創新板初上市 /
       創新板轉列上市 / 中央登錄公債 …) · 承銷價(元) · 實際承銷價(元) · 撥券日期(上市、上櫃日期) [ROC] ·
       主辦券商 · 實際承銷股數 · 總承銷金額(元) · 取消公開抽籤 ("取消申購" = pulled).
  2. TWSE 競價拍賣公告-投標日程表 — the auction tranche (Taiwan IPOs sell most of the deal by a Dutch-style
     auction before the lottery), one JSON per year:
       https://www.twse.com.tw/rwd/zh/announcement/auction?date=2021&response=json
       fields: 證券名稱 · 證券代號 · 發行市場 (集中交易市場 = TWSE / 櫃檯買賣 = TPEx) · 發行性質 (as above) ·
       撥券日期 · 主辦券商 · 得標總金額(元) · 得標加權平均價格(元) · (實際)承銷價格(元) · 取消競價拍賣 ("Y").
     A failed auction (流標) shows "Y" and is re-run weeks later: only the live row counts.
     Both tables are read from (since.year − 1): a December auction lists in January.
  3. TWSE OpenAPI /company/newlisting and TPEx OpenAPI /tpex_esb_applicant_companies — the exchanges' own
     lists of new listings (first trading day, underwriting price, Note): used to confirm the listing
     day and the Innovation-Board flag, and to drop transfers (see below).
  4. Company profiles (TWSE t187ap03_L, TPEx mopsfin_t187ap03_O) for the English short name and the
     產業別 code: the live module's saved table data/ipo/tw_profiles.json is READ (never written); codes
     it lacks cost at most two file reads (L, O), parsed in memory.
WHAT COUNTS AS AN IPO  a row whose 發行市場 / 發行性質 is an initial listing: 初上市, 初上櫃, 創新板初上市,
  第一上市(公司)初上市, 第一上櫃(公司)初上櫃, 創新板第一上市初上市. 第一上市 = a foreign issuer's PRIMARY listing
  (the "-KY" names): a real IPO, kept. Not IPOs, dropped: cash calls (上市增資 / 上櫃增資 / 現增), government
  bonds, convertibles, and board moves (創新板轉列上市 / 創新板轉列上櫃). A TPEx -> TWSE move (櫃轉市) or a
  holding-company swap (轉投控上市) has NO underwritten offering, so it never appears in tables 1-2; as a
  second guard a code whose newlisting row on the same listing day carries a transfer note
  (ipo_src_tw._is_transfer: 櫃轉市 / 轉投控 / 轉金控 / 下市 / 換股) is dropped. A company that floated on TPEx
  and later moved to TWSE (5236 凌陽創新: 初上櫃 2021-07, 櫃轉市 later) keeps its TPEx IPO row.
ROW  id "tw:<code>" · ticker code · tv_symbol TWSE:<code> | TPEX:<code> · exchange TWSE | TPEX · board main
  | growth (創新板) · currency TWD · issue_price = 實際承銷價 (else 承銷價) — the fixed lottery price;
  the auction's weighted average is higher · deal_size_lc = 得標總金額 + 總承銷金額 (auction + lottery
  tranches; the over-allotment is not included) · lead_managers = 主辦券商 · sector / industry from the
  產業別 code (ipo_src_tw.sector_for), else the Cockpit universe (data/universe.csv) · name_en = 英文簡稱.
  No first-day price in any official table here: day1_ret stays None (the builder reads TradingView).
  mcap_usd None (capital at application is not the post-deal share count).

fetch(since, until, budget): ~14 announcement requests + 2 listing feeds + ≤2 profile files.
Run:  python3 pipeline/ipo_hist_tw.py [--since 2021-01-01] [--until today] [--budget 40] [--out f.json]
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
import ipo_src_tw as tw  # noqa: E402

SOURCE = {
    "id": "twse_hist",
    "label": "TWSE public-subscription + auction announcements (TWSE and TPEx initial listings)",
    "url": "https://www.twse.com.tw/zh/announcement/public.html",
    "market": "Taiwan",
}

URL_PUBLIC = "https://www.twse.com.tw/rwd/zh/announcement/publicForm?date={year}&response=json"
URL_AUCTION = "https://www.twse.com.tw/rwd/zh/announcement/auction?date={year}&response=json"
URL_NEWLISTING = tw.URL_NEWLISTING
URL_TPEX_APPLICANTS = "https://www.tpex.org.tw/openapi/v1/tpex_esb_applicant_companies"
PROFILE_KEYS = ("L", "O")
MIN_GAP_S = 2.5
MARKET, CC, CCY = "Taiwan", "TW", "TWD"

IPO_KINDS = {"初上市": ("TWSE", "main"), "初上櫃": ("TPEX", "main"),
             "創新板初上市": ("TWSE", "growth"), "創新板第一上市初上市": ("TWSE", "growth"),
             "第一上市公司初上市": ("TWSE", "main"), "第一上市初上市": ("TWSE", "main"),
             "第一上櫃公司初上櫃": ("TPEX", "main"), "第一上櫃初上櫃": ("TPEX", "main")}
_MARKET_EXCH = {"集中交易市場": "TWSE", "櫃檯買賣": "TPEX"}
_CODE_RE = re.compile(r"^\d{4}[0-9A-Z]{0,2}$")

COLS = ("id", "ticker", "tv_symbol", "name", "name_en", "market", "cc", "exchange", "board", "sector",
        "industry", "list_date", "currency", "issue_price", "deal_size_lc", "deal_size_usd", "mcap_usd",
        "is_spac", "is_reit", "lead_managers", "day1_ret", "day1_src", "last", "last_asof", "since_ret",
        "trading")

LAST_RUN: dict = {}
ROOT = Path(__file__).resolve().parent.parent
UNIVERSE_CSV = ROOT / "data" / "universe.csv"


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


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _pick(rec: dict, *prefixes):
    """Value of the first field whose (stripped) name starts with one of the prefixes."""
    for p in prefixes:
        for k, v in rec.items():
            if k.startswith(p):
                return v
    return None


def _amount(v) -> float | None:
    f = ic.num(_s(v)) if _s(v) not in ("", "---", "--", "-") else None
    return float(f) if f is not None and f > 0 else None


def _day(v) -> str | None:
    t = _s(v)
    if not t or t.startswith("-"):
        return None
    return tw.roc_date(t)


_UNIVERSE: dict | None = None


def universe(path=None) -> dict:
    """{'2330': {'name','sector','industry'}} for the Taiwan rows of data/universe.csv (read once)."""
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


# --------------------------------------------------------------------------- parse (pure)
def table_records(data) -> list[dict]:
    """A TWSE announcement reply ({"stat","fields","data"}) -> [{field: value}] (field names stripped)."""
    if isinstance(data, (bytes, bytearray)):
        data = data.decode("utf-8-sig", "replace")
    if isinstance(data, str):
        try:
            data = json.loads(data.strip() or "null")
        except ValueError:
            return []
    if not isinstance(data, dict) or not isinstance(data.get("data"), list):
        return []
    fields = [_s(f) for f in data.get("fields") or []]
    out = []
    for row in data["data"]:
        if isinstance(row, list) and len(row) >= len(fields) - 1:
            out.append({f: (row[i] if i < len(row) else None) for i, f in enumerate(fields)})
    return out


def parse_public(data) -> list[dict]:
    """publicForm -> [{code, name, exchange, board, list_date, price, amount, lead, cancelled}] (IPO kinds only)."""
    out = []
    for rec in table_records(data):
        kind = _s(_pick(rec, "發行市場"))
        if kind not in IPO_KINDS:
            continue
        code = _s(_pick(rec, "證券代號"))
        if not _CODE_RE.match(code):
            continue
        exch, board = IPO_KINDS[kind]
        price = _amount(_pick(rec, "實際承銷價")) or _amount(_pick(rec, "承銷價"))
        amount = _amount(_pick(rec, "總承銷金額"))
        shares = _amount(_pick(rec, "實際承銷股數"))
        if amount is None and price and shares:
            amount = round(price * shares, 2)
        out.append({"code": code, "name": _s(_pick(rec, "證券名稱")), "kind": kind, "exchange": exch,
                    "board": board, "list_date": _day(_pick(rec, "撥券日期")), "price": price,
                    "amount": amount, "lead": _s(_pick(rec, "主辦券商")) or None,
                    "cancelled": bool(_s(_pick(rec, "取消公開抽籤")))})
    return out


def parse_auction(data) -> list[dict]:
    """auction -> [{code, name, exchange, board, list_date, price, amount, lead, cancelled}] (IPO kinds only)."""
    out = []
    for rec in table_records(data):
        kind = _s(_pick(rec, "發行性質"))
        if kind not in IPO_KINDS:
            continue
        code = _s(_pick(rec, "證券代號"))
        if not _CODE_RE.match(code):
            continue
        exch, board = IPO_KINDS[kind]
        exch = _MARKET_EXCH.get(_s(_pick(rec, "發行市場")), exch)
        amount = _amount(_pick(rec, "得標總金額"))
        out.append({"code": code, "name": _s(_pick(rec, "證券名稱")), "kind": kind, "exchange": exch,
                    "board": board, "list_date": _day(_pick(rec, "撥券日期")),
                    "price": _amount(_pick(rec, "實際承銷價格", "承銷價格")), "amount": amount,
                    "lead": _s(_pick(rec, "主辦券商")) or None,
                    "cancelled": _s(_pick(rec, "取消競價拍賣")).upper().startswith("Y") or amount is None})
    return out


def parse_listing_feeds(newlisting, tpex_applicants) -> dict:
    """{code: [{list_date, note, price, exchange}]} from the two exchanges' new-listing feeds."""
    out: dict = {}
    for rec in tw._records(newlisting, "newlisting"):
        r = {str(k).strip(): v for k, v in rec.items()}
        code = _s(r.get("Code"))
        d = tw.roc_date(r.get("ApprovedListingDate"))
        if _CODE_RE.match(code) and d:
            out.setdefault(code, []).append({"list_date": d, "note": _s(r.get("Note")), "exchange": "TWSE",
                                             "price": _amount(r.get("UnderwritingPrice"))})
    for rec in tw._records(tpex_applicants, "tpex_applicants"):
        r = {str(k).strip(): v for k, v in rec.items()}
        code = _s(r.get("SecuritiesCompanyCode"))
        d = ic.date(_s(r.get("ListingDate"))) if _s(r.get("ListingDate")) else None
        if _CODE_RE.match(code) and d:
            out.setdefault(code, []).append({"list_date": d, "note": _s(r.get("Note")), "exchange": "TPEX",
                                             "price": _amount(r.get("OfferingPrice"))})
    return out


def _near(a: str | None, b: str | None, days: int = 7) -> bool:
    try:
        return abs((dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days) <= days
    except (TypeError, ValueError):
        return False


def assemble(public: list[dict], auction: list[dict], listings: dict | None, profiles: dict | None,
             since: str, until: str, uni: dict | None = None, stats: dict | None = None) -> list[dict]:
    """Join the tranches per code into history rows listed in [since, until]. Pure."""
    stats = stats if stats is not None else {}
    listings = listings or {}
    profiles = profiles or {}
    uni = universe() if uni is None else uni
    deals: dict[str, dict] = {}
    for src, recs in (("public", public), ("auction", auction)):
        for r in recs:
            if r["cancelled"]:
                stats["cancelled_tranches"] = stats.get("cancelled_tranches", 0) + 1
                continue
            d = deals.setdefault(r["code"], {"code": r["code"], "name": r["name"], "exchange": r["exchange"],
                                             "board": r["board"], "list_date": None, "price": None,
                                             "public": None, "auction": None, "lead": None})
            if d.get(src) is not None:
                stats["second_tranche_ignored"] = stats.get("second_tranche_ignored", 0) + 1
                continue
            d[src] = r["amount"]
            if src == "public" or d["price"] is None:
                d["price"] = r["price"] or d["price"]
            if src == "auction" or d["exchange"] is None:
                d["exchange"] = r["exchange"] or d["exchange"]
            if r["board"] == "growth":
                d["board"] = "growth"
            d["list_date"] = d["list_date"] or r["list_date"]
            d["lead"] = d["lead"] or r["lead"]
            d["name"] = d["name"] or r["name"]
    rows = []
    for code, d in deals.items():
        # the exchange's own listing feed has the first trading day; take it when it is the same deal
        official = [x for x in listings.get(code, []) if _near(x["list_date"], d["list_date"], 10)]
        if official:
            o = official[0]
            if tw._is_transfer(o["note"]):
                stats["transfer_dropped"] = stats.get("transfer_dropped", 0) + 1
                continue
            d["list_date"] = o["list_date"]
            if "創新板" in o["note"]:
                d["board"] = "growth"
        if not d["list_date"]:
            stats["no_list_date"] = stats.get("no_list_date", 0) + 1
            continue
        if not (since <= d["list_date"] <= until):
            stats["out_of_range"] = stats.get("out_of_range", 0) + 1
            continue
        tranches = [v for v in (d["auction"], d["public"]) if v]
        prof = profiles.get(code) or {}
        u = uni.get(code) or {}
        label, _ = tw.industry_of(prof.get("ind"))
        sector = tw.sector_for(prof.get("ind"), d["name"], prof.get("en")) if prof.get("ind") else "Other"
        if sector == "Other" and u.get("sector"):
            sector = u["sector"]
        exch = d["exchange"] or "TWSE"
        rows.append(new_hist_row(
            id=f"tw:{code}", ticker=code, tv_symbol=ic.tv_symbol(exch, code), name=d["name"] or code,
            name_en=prof.get("en") or u.get("name"), market=MARKET, cc=CC, exchange=exch, board=d["board"],
            sector=sector, industry=label or u.get("industry"), list_date=d["list_date"], currency=CCY,
            issue_price=d["price"], deal_size_lc=round(sum(tranches), 2) if tranches else None,
            lead_managers=[d["lead"]] if d["lead"] else [],
        ))
    rows.sort(key=lambda r: (r["list_date"], r["ticker"]))
    return rows


# --------------------------------------------------------------------------- fetch
def _http(http, budget):
    if http is None:
        return ic.Http(min_gap_s=MIN_GAP_S, max_requests=budget)
    if budget is not None:
        http.max_requests = http.n_requests + int(budget)
    return http


def _get_json(http, url, label):
    try:
        r = http.get(url, headers={"Accept": "application/json, text/plain, */*"}, timeout=60)
    except ic.IpoFetchError as e:
        LAST_RUN["notes"].append(f"{label}: {e}")
        return None
    if not r.ok:
        LAST_RUN["notes"].append(f"{label}: HTTP {r.status}")
        return None
    data = r.json(default=None)
    if data is None:
        LAST_RUN["notes"].append(f"{label}: not JSON")
    return data


def load_profiles(http, codes) -> dict:
    """{code: {"en","ind","name"}}: the live module's saved table first (read-only), then the L / O
    files for the codes it lacks (each read at most once here; nothing is written)."""
    table = tw.load_profile_table().get("codes") or {}
    have = {c: table[c] for c in codes if c in table}
    want = [c for c in codes if c not in have]
    feeds = {f[0]: f for f in tw.PROFILE_FEEDS}
    for key in PROFILE_KEYS:
        if not want:
            break
        data = _get_json(http, feeds[key][1], f"profiles_{key}")
        if not isinstance(data, list):
            continue
        LAST_RUN["profile_files_read"].append(key)
        parsed = tw.parse_profiles(data, key)
        for c in list(want):
            if c in parsed:
                have[c] = parsed[c]
                want.remove(c)
    LAST_RUN["profiles_missing"] = len(want)
    return have


def fetch(since: str, until: str, budget: int = 40, http=None) -> list[dict]:
    """Every TWSE / TPEx initial listing with its first trading day in [since, until]. ≤ budget requests."""
    since, until = ic.today_str(since), ic.today_str(until)
    http = _http(http, budget)
    LAST_RUN.clear()
    LAST_RUN.update({"source": SOURCE["id"], "years": [], "notes": [], "complete": True, "stats": {},
                     "profile_files_read": []})
    public, auction = [], []
    for year in range(int(since[:4]) - 1, int(until[:4]) + 1):
        pf = _get_json(http, URL_PUBLIC.format(year=year), f"public {year}")
        au = _get_json(http, URL_AUCTION.format(year=year), f"auction {year}")
        if pf is None or au is None:
            LAST_RUN["complete"] = False
        if pf is None and au is None:
            continue
        LAST_RUN["years"].append(year)
        public += parse_public(pf) if pf is not None else []
        auction += parse_auction(au) if au is not None else []
    if not LAST_RUN["years"]:
        raise ic.IpoFetchError(f"{SOURCE['id']}: no announcement table read ({'; '.join(LAST_RUN['notes'])})")
    newl = _get_json(http, URL_NEWLISTING, "newlisting")
    tpex = _get_json(http, URL_TPEX_APPLICANTS, "tpex_applicants")
    listings = parse_listing_feeds(newl or [], tpex or [])
    codes = sorted({r["code"] for r in public + auction})
    profiles = load_profiles(http, codes)
    rows = assemble(public, auction, listings, profiles, since, until, stats=LAST_RUN["stats"])
    LAST_RUN["rows"] = len(rows)
    LAST_RUN["requests"] = http.n_requests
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
    print(f"tw: {len(rows)} rows {dict(sorted(by.items()))} · {json.dumps({k: v for k, v in LAST_RUN.items() if k != 'notes'})}")


if __name__ == "__main__":
    _main()
