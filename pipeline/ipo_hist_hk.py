"""IPO history — Hong Kong: HKEX's official yearly New Listing Reports (Main Board + GEM).

Files (Excel 2007+ workbooks, read with openpyxl; linked from the HKEXnews New Listing Information page):
    Main Board  …/New-Listing-Report/Main/NLR<YYYY>_Eng.xlsx
        Stock Code | Company Name at time of listing (markers " - B" biotech 18A, " - P" pre-commercial
        18C, " - S" secondary listing, " - W" weighted voting rights, " - H Shares") | Date of Prospectus |
        Date of Listing | Sponsor(s) | Reporting Accountants | Valuer(s) | Funds Raised (HK$) | IPO
        Subscription Price (HK$) | (a)/(b). Each deal is two lines: (a) the Hong Kong public offer and
        (b) the international offer, the second line's text cells a ditto mark ("). Funds raised = (a) + (b);
        when both lines print the same amount the report is repeating one total, which is kept once.
    GEM         …/New-Listing-Report/GEM/e_newlistings<YYYY>.xlsx (2024+), e_newlistings<YY>.xls (to 2021),
                e_newlistings.xls (an undated file — its "Year : 2022" header places it; the .xls ones are
                OOXML too). Listing date | Stock code | Company | Offer price | Subscription ratio | Funds
                raised | Shares at listing | MC at listing | Industry (Hang Seng classification).
Row: id hk:<5-digit code> (the live feed's id), ticker = code without leading zeros, tv_symbol HKEX:<ticker>,
exchange HKEX, board main | gem, currency HKD, issue_price, deal_size_lc = funds raised, lead_managers =
the sponsors (split on "/"), industry (GEM) -> sector via ipo_common.gics, biotech (B) -> Health Care
until TradingView says otherwise, SPAC / REIT by name. Not IPOs, skipped and counted in LAST_INFO:
listings by introduction and transfers (no subscription price and no funds raised). The reports print
no day-1 price, so day 1 comes from TradingView in the builder.

Politeness: 1 index page + 1 workbook per board per year (≈14 requests for 2021→today, 2.0 s gap);
a past year's workbook is archived forever under data/ipo_history/raw/hkex_hist/, this year's (and the
undated GEM file) re-read after 12 h.

fetch(since, until, budget) -> list[row]   ·   parse_main(xlsx_bytes) · parse_gem(xlsx_bytes)   ·   SOURCE
"""
from __future__ import annotations

import datetime as dt
import io
import json
import re
import sys
import urllib.parse
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ipo_common as ic  # noqa: E402
import ipo_hist_common as hc  # noqa: E402

CC = "HK"
INDEX_URL = "https://www2.hkexnews.hk/New-Listings/New-Listing-Information/Main-Board?sc_lang=en"
BASE = "https://www2.hkexnews.hk"
REPORT_BASE = BASE + "/-/media/HKEXnews/Homepage/New-Listings/New-Listing-Information/New-Listing-Report"
SOURCE = {"id": "hkex_hist", "label": "HKEX New Listing Reports (Main Board and GEM, yearly)",
          "url": INDEX_URL, "market": "Hong Kong"}
CURRENT_MAX_AGE_H = 12
LAST_INFO: dict = {}

_SPONSOR_SPLIT = re.compile(r"(?:(?<=Limited)|(?<=L\.L\.C\.)|(?<=Ltd\.))\s*\n\s*(?=\S)")


def _cell(v) -> str:
    return " ".join(str(v).split()) if v is not None else ""


def _day(v) -> str | None:
    if isinstance(v, (dt.datetime, dt.date)):
        return (v.date() if isinstance(v, dt.datetime) else v).isoformat()
    return ic.date(str(v), dayfirst=True) if v not in (None, "") else None


def _amount(v) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if v > 0 else None
    n = ic.money(str(v)) if v not in (None, "") else None
    return n if n and n > 0 else None


def split_name(raw) -> tuple[str, set[str]]:
    """('Shanghai Biren Technology Co., Ltd.', {'H'}) from '… Co., Ltd.- H shares'."""
    s = _cell(raw)
    flags: set[str] = set()
    while True:
        m = re.search(r"\s*-\s*(B|P|S|W|DRS|H\s*Shares?|SPAC)\s*$", s, re.I)
        if not m:
            break
        tag = m.group(1).upper()
        flags.add("H" if tag.startswith("H") else tag)
        s = s[:m.start()].rstrip(" -")
    return s.strip(), flags


def split_sponsors(raw) -> list[str]:
    if raw is None:
        return []
    out = []
    for piece in str(raw).split("/"):
        for part in _SPONSOR_SPLIT.split(piece):
            name = _cell(part).strip(" ,;")
            if name and name.lower() not in ("n/a", "na", '"', "-"):
                out.append(name)
    return list(dict.fromkeys(out))


def _workbook_rows(data: bytes) -> list[tuple]:
    import openpyxl
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    rows = [tuple(r) for r in ws.iter_rows(values_only=True)]
    wb.close()
    return rows


def _year_of(rows) -> int | None:
    for r in rows[:12]:
        for c in r:
            m = re.search(r"Year\s*:?\s*(20\d{2})", str(c or ""))
            if m:
                return int(m.group(1))
    return None


# --------------------------------------------------------------------------- Main Board
def parse_main(data: bytes, info=None) -> list[dict]:
    info = info if info is not None else {}
    rows = _workbook_rows(data)
    hdr_i = next((i for i, r in enumerate(rows) if any(_cell(c).lower() == "stock code" for c in r)), None)
    if hdr_i is None:
        raise ValueError("no 'Stock Code' header in the Main Board report")
    hdr = [_cell(c).lower() for c in rows[hdr_i]]

    def col(*needles):
        for i, h in enumerate(hdr):
            if all(n in h for n in needles):
                return i
        return None
    c_code, c_name = col("stock code"), col("company name")
    c_pros, c_list = col("prospectus"), col("date of listing")
    c_spon, c_funds, c_price = col("sponsor"), col("funds raised"), col("subscription price")
    if None in (c_code, c_name, c_list, c_funds, c_price):
        raise ValueError(f"Main Board report columns not found in {hdr}")
    deals: list[dict] = []
    cur = None
    for r in rows[hdr_i + 1:]:
        r = list(r) + [None] * (len(hdr) - len(r))
        seq = r[0]
        code_v = r[c_code]
        if isinstance(seq, (int, float)) and not isinstance(seq, bool):
            cur = {"code": hc.hk_code5(code_v), "name": r[c_name], "pros": _day(r[c_pros]) if c_pros is not None else None,
                   "list": _day(r[c_list]), "sponsors": r[c_spon] if c_spon is not None else None,
                   "funds": [_amount(r[c_funds])], "price": _amount(r[c_price])}
            deals.append(cur)
        elif cur is not None and _cell(code_v) in ('"', "”", "〃") and r[c_funds] is not None:
            cur["funds"].append(_amount(r[c_funds]))
            if cur["price"] is None:
                cur["price"] = _amount(r[c_price])
        elif _cell(code_v) == "" and _cell(r[c_name]) == "":
            continue
        else:
            cur = None
    out = []
    for d in deals:
        if not d["code"] or not d["list"]:
            info["skipped"] = info.get("skipped", 0) + 1
            continue
        funds = [f for f in d["funds"] if f]
        if len(funds) == 2 and abs(funds[0] - funds[1]) <= 1e-6 * max(funds):
            total = funds[0]                 # the report repeats one total on both lines
        else:
            total = sum(funds) if funds else None
        if not d["price"] and not total:
            info["introductions"] = info.get("introductions", 0) + 1
            continue
        name, flags = split_name(d["name"])
        out.append(_row(d["code"], name, d["list"], "main", d["price"], total, split_sponsors(d["sponsors"]),
                        None, flags))
    return out


# --------------------------------------------------------------------------- GEM
def parse_gem(data: bytes, info=None) -> list[dict]:
    info = info if info is not None else {}
    rows = _workbook_rows(data)
    # the header is spread over 3-4 lines: join each column's words
    hdr_rows = [i for i, r in enumerate(rows[:20]) if any(_cell(c).lower() in ("listing", "date", "stock", "code")
                                                          for c in r)]
    if not hdr_rows:
        raise ValueError("no GEM header")
    width = max(len(r) for r in rows) if rows else 0
    words = [""] * width
    for i in range(max(0, hdr_rows[0] - 2), hdr_rows[-1] + 1):
        for j, c in enumerate(rows[i]):
            if c is not None:
                words[j] = (words[j] + " " + _cell(c)).strip().lower()

    def col(*needles):
        for j, w in enumerate(words):
            if all(n in w for n in needles):
                return j
        return None
    c_price = col("price")
    c_funds = col("raised")
    c_ind = col("industry")
    c_name = col("company")
    if c_name is None:
        c_name = 2
    out = []
    for r in rows[hdr_rows[-1] + 1:]:
        r = list(r) + [None] * (width - len(r))
        day = _day(r[0]) if isinstance(r[0], (dt.datetime, dt.date)) else None
        code = hc.hk_code5(r[1]) if day else None
        if not day or not code:
            continue
        price = _amount(r[c_price]) if c_price is not None else None
        funds = _amount(r[c_funds]) if c_funds is not None else None
        if not price and not funds:
            info["introductions"] = info.get("introductions", 0) + 1
            continue
        name, flags = split_name(r[c_name])
        industry = _cell(r[c_ind]) if c_ind is not None and r[c_ind] else None
        out.append(_row(code, name, day, "gem", price, funds, [], industry, flags))
    return out


def _row(code5, name, day, board, price, funds, sponsors, industry, flags) -> dict:
    ticker = str(int(code5))
    spac = hc.is_spac(name, cc=CC) or "SPAC" in flags
    if spac:
        sector = "Financials"
    elif industry:
        sector = ic.gics(text=[industry, name])
    elif "B" in flags:
        sector = "Health Care"
    else:
        sector = ic.gics(text=name)
    return hc.new_row(
        id=hc.make_id(CC, code5), ticker=ticker, tv_symbol=ic.tv_symbol("HKEX", ticker), name=name, name_en=None,
        market="Hong Kong", cc=CC, exchange="HKEX", board=board, sector=sector, industry=industry, list_date=day,
        currency="HKD", issue_price=price, deal_size_lc=round(funds, 2) if funds else None, is_spac=bool(spac),
        is_reit=hc.is_reit(name), lead_managers=sponsors, _hk_flags=sorted(flags))


# --------------------------------------------------------------------------- discovery + fetch
def report_links(html) -> dict:
    """{"main": {year: url}, "gem": {year | "undated": url}} from the New Listing Information page."""
    out = {"main": {}, "gem": {}}
    for href in re.findall(r'href="([^"]*New-Listing-Report/[^"]+)"', html or ""):
        url = urllib.parse.urljoin(BASE + "/", href)
        tail = href.rsplit("/", 1)[-1]
        if "/Main/" in href:
            m = re.search(r"(?:NLR)?(\d{4})", tail)
            if m:
                out["main"][int(m.group(1))] = url
        elif "/GEM/" in href:
            m4 = re.search(r"e_newlistings(\d{4})\.", tail, re.I)
            m2 = re.search(r"e_newlistings(\d{2})\.", tail, re.I)
            if m4:
                out["gem"][int(m4.group(1))] = url
            elif m2:
                yy = int(m2.group(1))
                out["gem"][(1900 if yy >= 90 else 2000) + yy] = url
            elif re.search(r"e_newlistings\.", tail, re.I):
                out["gem"]["undated"] = url
    return out


def _fallback_links(years) -> dict:
    return {"main": {y: f"{REPORT_BASE}/Main/NLR{y}_Eng.xlsx" for y in years},
            "gem": {y: (f"{REPORT_BASE}/GEM/e_newlistings{y}.xlsx" if y >= 2024
                        else f"{REPORT_BASE}/GEM/e_newlistings{y % 100:02d}.xls") for y in years}}


def _get_bytes(http, url, key, max_age_h, info) -> bytes:
    resp = hc.cached_get(http, url, "hkex_hist", key, "xlsx", max_age_h=max_age_h)
    if not resp.from_cache:
        info["requests"] = info.get("requests", 0) + 1
    if not resp.ok or not resp.data.startswith(b"PK"):
        raise ic.IpoFetchError(f"HTTP {resp.status} / not a workbook for {url}")
    return resp.data


def fetch(since=hc.SINCE, until=None, budget=40, http=None) -> list[dict]:
    until = until or hc.today()
    this_year = int(hc.today()[:4])
    http = http or hc.new_http(budget=budget, min_gap_s=2.0)
    info: dict = {"requests": 0, "files": {}, "errors": []}
    years = list(range(int(since[:4]), int(until[:4]) + 1))
    try:
        resp = hc.cached_get(http, INDEX_URL, "hkex_hist", "index", "html", max_age_h=CURRENT_MAX_AGE_H)
        info["requests"] += 0 if resp.from_cache else 1
        links = report_links(resp.text) if resp.ok else {"main": {}, "gem": {}}
    except ic.IpoFetchError as e:
        info["errors"].append(f"index: {e}"[:120])
        links = {"main": {}, "gem": {}}
    fb = _fallback_links(years)
    rows: list[dict] = []
    jobs = []
    for y in years:
        jobs.append(("main", y, links["main"].get(y) or fb["main"][y]))
        if links["gem"].get(y) or not links["gem"]:
            jobs.append(("gem", y, links["gem"].get(y) or fb["gem"][y]))
    if links["gem"].get("undated"):
        jobs.append(("gem", "undated", links["gem"]["undated"]))
    for board, y, url in jobs:
        key = f"{board}_{y}_{url.rsplit('/', 1)[-1].rsplit('.', 1)[0]}"
        age = CURRENT_MAX_AGE_H if (y == "undated" or y >= this_year) else None
        try:
            data = _get_bytes(http, url, key, age, info)
            got = parse_main(data, info) if board == "main" else parse_gem(data, info)
            if board == "gem" and y == "undated":
                info["files"]["gem_undated_year"] = _year_of(_workbook_rows(data))
        except (ic.IpoFetchError, ValueError, KeyError, OSError) as e:
            info["errors"].append(f"{board} {y}: {type(e).__name__}: {e}"[:140])
            continue
        except Exception as e:                       # noqa: BLE001 — a corrupt workbook (zipfile/openpyxl)
            info["errors"].append(f"{board} {y}: {type(e).__name__}: {e}"[:140])
            continue
        got = [r for r in got if hc.in_window(r["list_date"], since, until)]
        info["files"][f"{board}_{y}"] = len(got)
        rows.extend(got)
    rows = hc.dedupe_listings(rows)          # one row per listing; recycled codes stay apart
    info["rows"] = len(rows)
    LAST_INFO.clear()
    LAST_INFO.update(info)
    if not rows:
        raise ic.IpoFetchError(f"hkex history: nothing parsed ({info['errors'][:2]})")
    return rows


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--since", default=hc.SINCE)
    ap.add_argument("--until", default=None)
    ap.add_argument("--budget", type=int, default=40)
    a = ap.parse_args()
    got = fetch(a.since, a.until, a.budget)
    print(f"{len(got)} rows; {json.dumps(LAST_INFO, default=str)[:900]}")
    hc.print_year_table(got)
