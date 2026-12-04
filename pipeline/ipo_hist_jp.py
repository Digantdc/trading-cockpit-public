"""IPO history — Japan: JPX "New Listings" pages, the current year plus the yearly back numbers.

Pages (official, Japan Exchange Group; one per year and language, ≈14 requests for 2021→today):
    https://www.jpx.co.jp/english/listing/stocks/new/index.html          this year (English)
    https://www.jpx.co.jp/english/listing/stocks/new/00-archives-0N.html  back numbers, N=1 newest
    https://www.jpx.co.jp/listing/stocks/new/…                            the same in Japanese
    The pages' own "back number" <select> lists the years JPX still serves (2022+ on 2026-10-16); the
    numbering shifts every January, so years are read from the option labels, never from N.
    2021 has left JPX's site: its pages are read from the Internet Archive's verbatim copy of JPX's own
    page (ARCHIVE_COPIES; the Japanese copy is looked up through the archive's availability API).

Layouts:
    two-row (EN 2023+, every JA page): the live module's 8 + 6 cell pair -> ipo_src_jp.parse_table /
        record_to_row (offering price, indicated range, public offering + secondary shares, unit,
        segment); deal_size_lc = shares (excl. over-allotment) × offering price (the live rule).
    one-row (EN 2022 and the 2021 copy): Date of Listing | Approval | Issue Name | Code | Market | Outline
        -> names, codes, dates and the old segments only (no prices) — the Japanese page of the same year
        supplies the prices, joined by code.
Row: id jp:<code>, ticker = code, tv_symbol TSE:<code>, name = the Japanese name (（株）… as JPX prints it,
link labels such as 代表者インタビュー dropped), name_en = the English page's name, exchange TSE, board =
prime | standard | growth | pro market, and for listings before the April 2022 market restructuring
first section | second section | mothers | jasdaq standard | jasdaq growth; currency JPY. Skipped:
technical listings (EN "**", JA "*": holding-company reorganisations with no offering), counted in
LAST_INFO, and listings for which a page with prices prints no offering price (transfers from another
Japanese exchange), counted as no_offering. Direct listings are kept (their "offering price" is JPX's trade reference price, no deal
size). JPX prints no initial (day-1) price on these pages, so day1 comes from TradingView in the builder.

fetch(since, until, budget) -> list[row]   ·   SOURCE
"""
from __future__ import annotations

import json
import re
import sys
import urllib.parse
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ipo_common as ic  # noqa: E402
import ipo_hist_common as hc  # noqa: E402
import ipo_src_jp as live  # noqa: E402

CC = "JP"
BASE = "https://www.jpx.co.jp"
EN_INDEX = BASE + "/english/listing/stocks/new/index.html"
JA_INDEX = BASE + "/listing/stocks/new/index.html"
SOURCE = {"id": "jpx_hist", "label": "JPX new listings (yearly pages, English and Japanese)",
          "url": EN_INDEX, "market": "Japan"}
ARCHIVE = "https://web.archive.org/web/{ts}id_/{url}"
ARCHIVE_AVAIL = "https://archive.org/wayback/available"
# years JPX no longer serves: (language, original JPX URL of that year's back number, capture timestamp
# or None = ask the availability API for the capture nearest `near`)
ARCHIVE_COPIES = {
    2021: [("en", BASE + "/english/listing/stocks/new/00-archives-01.html", "20220705144035", None),
           # in mid-2024 the Japanese back number 03 was 2021 (index 2024 · 01 2023 · 02 2022 · 03 2021)
           ("ja", BASE + "/listing/stocks/new/00-archives-03.html", "20240614122807", None)],
}
CURRENT_MAX_AGE_H = 12
LAST_INFO: dict = {}

_EN_BOARD = (("tokyo pro", "pro market"), ("pro market", "pro market"), ("prime", "prime"),
             ("jasdaq standard", "jasdaq standard"), ("jasdaq(standard)", "jasdaq standard"),
             ("jasdaq growth", "jasdaq growth"), ("jasdaq(growth)", "jasdaq growth"), ("jasdaq", "jasdaq standard"),
             ("standard", "standard"), ("growth", "growth"), ("mothers", "mothers"),
             ("1st section", "first section"), ("first section", "first section"),
             ("2nd section", "second section"), ("second section", "second section"))
_JA_BOARD = (("TOKYO PRO", "pro market"), ("プライム", "prime"), ("JQスタンダード", "jasdaq standard"),
             ("JASDAQ（スタンダード）", "jasdaq standard"), ("JQグロース", "jasdaq growth"),
             ("JASDAQ（グロース）", "jasdaq growth"), ("スタンダード", "standard"), ("グロース", "growth"),
             ("マザーズ", "mothers"), ("第一部", "first section"), ("第二部", "second section"))
_LINK_LABELS = re.compile(r"\s*(?:代表者インタビュー|動画|IRクリップ|インタビュー)\s*")
_FOOTNOTE = re.compile(r"[（(]\s*※\s*\d*\s*[)）]|※")
_CODE_RE = re.compile(r"^[0-9][0-9A-Z]{3}$")


def board_of(segment) -> str | None:
    s = re.sub(r"\s+", " ", str(segment or "")).strip()
    if not s:
        return None
    low = s.lower()
    for k, v in _EN_BOARD:
        if k in low:
            return v
    for k, v in _JA_BOARD:
        if k in s:
            return v
    return None


def clean_ja_name(name) -> tuple[str, bool]:
    """('（株）スマサポ', technical?) from '（株）スマサポ 代表者インタビュー' / '… *'."""
    s = _LINK_LABELS.sub(" ", str(name or ""))
    tech = bool(re.search(r"[*＊]\s*$", s.strip()))
    s = re.sub(r"[*＊]+", " ", s)
    s = _FOOTNOTE.sub(" ", s)
    return " ".join(s.split()), tech


# --------------------------------------------------------------------------- page structure
class _Rows(HTMLParser):
    """Every <tr> of every table as [(text, [hrefs])] (thead rows too; <sup> footnotes dropped)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows: list[list[tuple[str, list[str]]]] = []
        self._tr = None
        self._td = None
        self._links: list[str] = []
        self._sup = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "tr":
            self._tr = []
        elif tag in ("td", "th") and self._tr is not None:
            self._td, self._links = [], []
        elif self._td is not None:
            if tag == "a" and a.get("href"):
                self._links.append(a["href"])
            elif tag == "br":
                self._td.append(" ")
            elif tag == "sup":
                self._sup += 1

    def handle_endtag(self, tag):
        if tag == "sup" and self._sup:
            self._sup -= 1
        elif tag in ("td", "th") and self._td is not None and self._tr is not None:
            self._tr.append((" ".join("".join(self._td).split()), list(self._links)))
            self._td = None
        elif tag == "tr" and self._tr is not None:
            self.rows.append(self._tr)
            self._tr = None

    def handle_data(self, data):
        if self._td is not None and not self._sup:
            self._td.append(data)


def all_rows(html) -> list:
    p = _Rows()
    p.feed(html or "")
    p.close()
    return p.rows


def year_options(html, base=BASE) -> dict[int, str]:
    """{year: absolute URL} from the page's back-number <select> ('2025' / '2025年')."""
    out = {}
    for m in re.finditer(r'<option[^>]*value="([^"]+)"[^>]*>\s*(\d{4})\s*年?\s*</option>', html or ""):
        out[int(m.group(2))] = urllib.parse.urljoin(base + "/", m.group(1))
    return out


def parse_two_row(html) -> list[dict]:
    """Two-row layout records (the live parser's dict shape), tolerant of a table without class."""
    recs = live.parse_table(html)
    if recs:
        return recs
    rows = [r for r in all_rows(html) if r]
    out, i = [], 0
    while i < len(rows) - 1:
        a, b = rows[i], rows[i + 1]
        if len(a) == 8 and len(b) == 6 and _CODE_RE.match(re.sub(r"\s", "", a[2][0]).upper() or "-"):
            name_txt = a[1][0]
            out.append({"list_text": a[0][0], "name": re.sub(r"\*\*", "", name_txt).strip(),
                        "technical": "**" in name_txt, "code": re.sub(r"\s", "", a[2][0]),
                        "site_url": None, "outline_url": live._pdf(a[3][1]), "confirmation_url": None,
                        "range_text": a[5][0], "po_text": a[6][0], "unit_text": a[7][0], "segment": b[0][0],
                        "report_url": None, "cg_url": None, "price_text": b[3][0], "secondary_text": b[4][0],
                        "earnings_url": None})
            i += 2
        else:
            i += 1
    return out


def parse_one_row(html) -> list[dict]:
    """One-row layout (EN 2022, 2021): {code, name, technical, list_date, approved, segment, outline_url}."""
    out = []
    for r in all_rows(html):
        if len(r) != 6:
            continue
        code = re.sub(r"\s", "", r[3][0]).upper()
        day = ic.date(r[0][0])
        if not _CODE_RE.match(code) or not day:
            continue
        name_txt = r[2][0]
        out.append({"code": code, "name": " ".join(name_txt.replace("**", " ").split()),
                    "technical": "**" in name_txt, "list_date": day, "approved": ic.date(r[1][0]),
                    "segment": r[4][0], "outline_url": live._abs(live._pdf(r[5][1])) if r[5][1] else None})
    return out


def is_two_row(html) -> bool:
    return bool(parse_two_row(html))


# --------------------------------------------------------------------------- records -> rows
def _row_from_record(rec, today) -> tuple[dict | None, bool]:
    """(history row | None, technical?) from a two-row record (either language)."""
    name, tech_ja = clean_ja_name(rec.get("name"))
    rec = dict(rec, name=name)
    tech = bool(rec.get("technical")) or tech_ja
    r = live.record_to_row(rec, today)
    if r is None or not r["dates"]["list"]:
        return None, tech
    price = r["issue_price"]
    row = hc.new_row(
        id=r["id"], ticker=r["ticker"], tv_symbol=r["tv_symbol"], name=name, name_en=None, market="Japan",
        cc=CC, exchange="TSE", board=board_of(rec.get("segment")), sector="Other", industry=None,
        list_date=r["dates"]["list"], currency="JPY", issue_price=price, deal_size_lc=r["deal_size_lc"],
        is_spac=False, is_reit=hc.is_reit(name), lead_managers=[],
        _direct="trade reference price" in (r["status_native"] or "").lower()
        or "direct listing" in (r["status_native"] or "").lower(),
        _week=r["date_precision"] == "week")
    return row, tech


def merge_year(en_html, ja_html, today, info) -> list[dict]:
    """One year's rows from its English and Japanese pages (either may be None)."""
    en_two = parse_two_row(en_html) if en_html else []
    en_one = parse_one_row(en_html) if (en_html and not en_two) else []
    ja_two = parse_two_row(ja_html) if ja_html else []
    by: dict[str, dict] = {}
    tech: set[str] = set()
    en_names: dict[str, str] = {}
    en_board: dict[str, str] = {}
    for rec in en_two:
        row, t = _row_from_record(rec, today)
        code = re.sub(r"\s", "", rec.get("code") or "").upper()
        if t:
            tech.add(code)
        if row:
            en_names[code] = row["name"]
            by[code] = row
    for rec in en_one:
        if rec["technical"]:
            tech.add(rec["code"])
        en_names[rec["code"]] = rec["name"]
        if rec.get("segment"):
            en_board[rec["code"]] = board_of(rec["segment"])
        by.setdefault(rec["code"], hc.new_row(
            id=f"jp:{rec['code']}", ticker=rec["code"], tv_symbol=ic.tv_symbol("TSE", rec["code"]),
            name=rec["name"], market="Japan", cc=CC, exchange="TSE", board=board_of(rec["segment"]),
            list_date=rec["list_date"], currency="JPY", is_reit=hc.is_reit(rec["name"])))
    for rec in ja_two:
        row, t = _row_from_record(rec, today)
        code = re.sub(r"\s", "", rec.get("code") or "").upper()
        if t:
            tech.add(code)
        if not row:
            continue
        prev = by.get(code)
        row["name_en"] = en_names.get(code) or (prev or {}).get("name_en")
        if en_board.get(code):
            row["board"] = en_board[code]
        if prev and prev.get("list_date") and prev["list_date"] != row["list_date"]:
            info.setdefault("date_conflicts", []).append(f"{code}: en {prev['list_date']} ja {row['list_date']}")
        by[code] = row
    # an English-only row keeps its English name as `name`; a joined row has name = Japanese, name_en = English
    for code, row in by.items():
        if row.get("name_en") is None and code in en_names and row["name"] != en_names[code]:
            row["name_en"] = en_names[code]
        if row.get("name_en") == row.get("name"):
            row["name_en"] = None
    priced_pages = bool(en_two or ja_two)
    out = []
    for code, row in by.items():
        if code in tech:
            info["technical"] = info.get("technical", 0) + 1
            continue
        if priced_pages and row.get("issue_price") is None and row.get("deal_size_lc") is None:
            # a page with prices printed none for it: a listing without an offering (a transfer from
            # another Japanese exchange, e.g. Chubu Steel Plate from Nagoya, 2022-12-28) — not an IPO
            info["no_offering"] = info.get("no_offering", 0) + 1
            continue
        out.append(row)
    return out


# --------------------------------------------------------------------------- fetch
def _get(http, url, key, max_age_h, info):
    resp = hc.cached_get(http, url, "jpx_hist", key, "html", max_age_h=max_age_h)
    if not resp.from_cache:
        info["requests"] = info.get("requests", 0) + 1
    if not resp.ok:
        raise ic.IpoFetchError(f"HTTP {resp.status} for {url}")
    return resp.text


def _archive_copy(http, lang, url, ts, near, info) -> str | None:
    if not ts:
        try:
            resp = hc.cached_get(http, ARCHIVE_AVAIL, "jpx_hist", f"avail_{lang}_{near}", "json", max_age_h=24 * 7,
                                 params={"url": url.replace("https://", ""), "timestamp": near})
            info["requests"] = info.get("requests", 0) + (0 if resp.from_cache else 1)
            snap = ((resp.json(default={}) or {}).get("archived_snapshots") or {}).get("closest") or {} \
                if resp.ok else {}
            ts = snap.get("timestamp") if str(snap.get("status", "200")) == "200" else None
            if not ts:                              # a miss is never archived: the next run asks again
                for f in hc.raw_paths("jpx_hist", f"avail_{lang}_{near}", "json"):
                    f.unlink(missing_ok=True)
        except (ic.IpoFetchError, ValueError, AttributeError) as e:
            info.setdefault("errors", []).append(f"archive lookup {lang}: {e}"[:120])
            ts = None
        if not ts:
            info.setdefault("errors", []).append(f"no archive copy of the {lang} page {url}")
            return None
    try:
        return _get(http, ARCHIVE.format(ts=ts, url=url), f"{lang}_archive_{ts}", None, info)
    except ic.IpoFetchError as e:
        info.setdefault("errors", []).append(f"archive copy {lang} {ts}: {e}"[:120])
        return None


def fetch(since=hc.SINCE, until=None, budget=40, http=None) -> list[dict]:
    until = until or hc.today()
    today = hc.today()
    http = http or hc.new_http(budget=budget, min_gap_s=2.0)
    info: dict = {"requests": 0, "years": {}, "errors": []}
    y0, y1 = int(since[:4]), int(until[:4])
    pages: dict[int, dict[str, str]] = {}
    for lang, idx in (("en", EN_INDEX), ("ja", JA_INDEX)):
        try:
            html = _get(http, idx, f"{lang}_index", CURRENT_MAX_AGE_H, info)
        except ic.IpoFetchError as e:
            info["errors"].append(f"{lang} index: {e}"[:120])
            continue
        opts = year_options(html)
        cur = max(opts) if opts else int(today[:4])
        for y, u in opts.items():
            pages.setdefault(y, {})[lang] = u
        pages.setdefault(cur, {})[lang + "_html"] = html
    rows: list[dict] = []
    for y in range(y0, y1 + 1):
        got = pages.get(y, {})
        html = {}
        for lang in ("en", "ja"):
            if got.get(lang + "_html"):
                html[lang] = got[lang + "_html"]
            elif got.get(lang):
                u = got[lang]
                key = f"{lang}_{y}_{u.rsplit('/', 1)[-1].replace('.html', '')}"
                try:
                    html[lang] = _get(http, u, key, CURRENT_MAX_AGE_H if y >= int(today[:4]) else None, info)
                except ic.IpoFetchError as e:
                    info["errors"].append(f"{lang} {y}: {e}"[:120])
        if not html and y in ARCHIVE_COPIES:
            for lang, url, ts, near in ARCHIVE_COPIES[y]:
                t = _archive_copy(http, lang, url, ts, near, info)
                if t:
                    html[lang] = t
        if not html:
            info["years"][y] = "no page"
            continue
        yr = merge_year(html.get("en"), html.get("ja"), today, info)
        yr = [r for r in yr if hc.in_window(r["list_date"], since, until)]
        info["years"][y] = {"rows": len(yr), "langs": sorted(html), "priced": sum(1 for r in yr if r["issue_price"])}
        rows.extend(yr)
    rows = hc.dedupe_listings(rows)          # one row per listing; recycled codes stay apart
    info["rows"] = len(rows)
    LAST_INFO.clear()
    LAST_INFO.update(info)
    if not rows:
        raise ic.IpoFetchError(f"jpx history: nothing parsed ({info['errors'][:2]})")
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
