"""IPO monitor — Korea (KRX): 38.co.kr IPO tracker (EUC-KR) + KRX KIND official cross-check.

Spec: state/briefs/ipo-monitor.md §3 "Korea v1 (best effort)", §5 ROW, §7 source-module contract.
Lane report: state/research/ipo/asia_europe_official.md §3.

Pages (one fetch each per nightly run; 38.co.kr is an editorial product -> numbers + dates +
names only, link back, "Source: 38.co.kr"):
  k      https://www.38.co.kr/html/fund/index.htm?o=k        공모청약일정   7 cells: 종목명 · 공모주일정
         (청약일 range "2026.10.14~10.15") · 확정공모가 · 희망공모가 (band "17,000~18,500") ·
         청약경쟁률 (public competition "408:1") · 주간사 · 분석
  r1     https://www.38.co.kr/html/fund/index.htm?o=r1       수요예측결과   8 cells: 기업명 · 예측일 ·
         공모희망가 · 공모가 · 공모금액(백만원) · 기관경쟁률 ("983.98:1") · 의무보유확약 ("13.31%") · 주간사
  nw     https://www.38.co.kr/html/fund/index.htm?o=nw       신규상장      10 cells: 기업명 · 신규상장일 ·
         (current/opening/first-close prices — NEVER stored: post-listing prices come from TradingView
         only) · 공모가(원) · … · 첫날종가 ("예정" = not listed yet) · 차트 (a link to 38's price chart,
         /chart/chart_page_new.php3?code=487400 — the KRX short code, six characters, letters allowed
         since 2024: "0015M0"; shown for deals about to list as well). Slow page: re-read only when
         the newest saved raw copy is older than 60 h.
  otc    https://www.38.co.kr/html/trade/price/price.php    장외시세 ranking tables (순위 · 종목명 · 기준가 ·
         전일대비 · 등락률 · IPO flag 청구/승인/…) + "YYYY-MM-DD HH:MM 기준" -> pre_price vs the offer price
  kind   POST https://kind.krx.co.kr/listinvstg/pubofrprogcom.do (official; HTML <tr> fragment, 9 cells:
         회사명 [img alt = 코스닥/유가증권/코넥스] · 신고서제출일 · 수요예측기간 · 청약기간 · 납입일 ·
         확정공모가 · 공모금액(백만원) · 상장(예정)일 · 상장주선인)
Page budget: never more than 3 network pages on 38.co.kr per run (MAX_38_PAGES). k and r1 are read
every run; the third slot goes to nw when its saved copy is older than 60 h (or missing), otherwise to
otc. On an nw night the OTC board comes from the previous run's raw copy (<= 80 h; pre_price.asof is
the board's own "… 기준" stamp, so the age shows) or is skipped for that run (LAST_RUN.pages.otc =
"deferred"). KIND is 1 POST on its own host.

The k and r1 pages also carry the 38 sidebars "최근 IPO 청구종목" / "최근 IPO 승인종목" (MM/DD + name) ->
pipeline rows with dates.filed / dates.approved.

Company detail pages (v1.1 — 업종 industry, KRX code, English name; no list page has them):
  fund   https://www.38.co.kr/html/fund/?o=v&no=<fund id>      the deal page of every row of k / r1 / nw.
         Its 기업개요 table: 종목명 · 진행상황 · 시장구분 (코스닥 …) · 종목코드 (KRX short code, there
         before the listing: 케이엠에프 0103V0) · 업종 (KSIC class, "기타 식품 제조업") · … 70-290 KB.
  ipo    https://www.38.co.kr/html/ipo/ipo.htm?o=v&key=<1|2>&no=<id>   the 심사청구 / 승인 page a sidebar
         entry links to. 기업개요: 기업명 · 기업코드 (38's own; not used as a ticker) · 영문표기
         ("MOTHER'S PHARMACEUTICA Co., Ltd." -> name_en) · 업종 · 시장구분 · 청구일 / 승인일. ~60 KB.
  A company's page is read ONCE EVER: what it says is kept in data/ipo/kr_registry.json (keyed by the
  normalised name: name, industry, code, name_en, board, url, the day it was read) and no raw copy
  is archived. At most MAX_DETAIL_PAGES (8) pages per run, deals nearest to today first (next event
  or latest date), SPACs never (a blank-check shell is Financials by rule in build_ipo and its code
  comes from the nw page). A page that cannot be read is tried again on a later day, three times in
  all. A backlog of ~45 companies therefore fills in over about six runs; after that only new
  names cost a request. Offline runs read the registry only.
  업종 -> GICS-11 by keyword (kr_sector): 반도체 / 소프트웨어 / 통신장비 -> Information Technology,
  의약 / 바이오 / 의료 -> Health Care, 게임 / 방송 / 영화 -> Communication Services, 금융 -> Financials,
  화학 / 철강 -> Materials, 기계 / 축전지(2차전지) / 운송 -> Industrials, 식품 / 화장품 -> Consumer
  Staples, 자동차 / 소매 -> Consumer Discretionary …; no keyword -> Other.

Join: the three 38 fund tables share the fund id in their links (?o=v&no=2326) -> primary key; KIND,
the OTC board and the sidebars join by a normalised name (parentheticals such as "(구.동양티에스)" and
corporate suffixes dropped; SPAC names "KB제34호스팩" ≡ "KB스팩34호"). Official KIND values win over the
tracker for dates, the final price and the deal size; the tracker fills what KIND lacks (band, demand).

Mapping: market Korea · cc KR · exchange KRX · board kospi|kosdaq|None (KONEX -> None) · currency KRW ·
deal_size_lc = 공모금액 × 1e6 · demand {inst_competition_x, public_competition_x, lockup_commit_pct,
source "38.co.kr"} · pre_price {value = 38 기준가, prem_pct vs 확정공모가 (band top until priced)} ·
status by dates (open during 청약일, closed after, allotted after 납입일, listed on 상장일; 청구 = filed,
승인 = approved) · sector from 업종 (Other until the company's page has been read) · industry = 업종 as
38.co.kr prints it · ticker = the KRX short code from the nw chart link or the deal page (build_ipo
turns it into tv_symbol KRX:<code>) · name_en = 영문표기 where a page gives one · lead_managers from
주간사 · lot_size unknown here (null).

TLS: 38.co.kr serves a 1024-bit DH key that Python's default context (SECLEVEL 2) refuses with
"sslv3 alert handshake failure"; fetch() talks to it through a sibling Http whose urlopen uses
SECLEVEL 1 — certificate verification stays on — and books those requests back into the shared Http.

Malformed rows are skipped and counted (LAST_RUN["skipped"]); nothing here raises on a bad row.
A run raises IpoFetchError only when neither 38 fund table nor KIND could be fetched, so fetch_ipo
keeps the previous snapshot.
"""
from __future__ import annotations

import datetime as dt
import html as _html
import json
import re
import ssl
import sys
import time
import urllib.request

import ipo_common as ic

SOURCE = {
    "id": "kr38",
    "name": "38.co.kr IPO tracker (+ KRX KIND cross-check)",
    "url": "https://www.38.co.kr/html/fund/index.htm?o=k",
    "kind": "tracker",
    "markets": ["Korea"],
}
# The official cross-check; rows it contributed to carry "kind" in `sources` after "kr38".
KIND_SOURCE = {
    "id": "kind",
    "name": "KRX KIND 공모기업현황",
    "url": "https://kind.krx.co.kr/listinvstg/pubofrprogcom.do?method=searchPubofrProgComMain",
    "kind": "official",
    "markets": ["Korea"],
}

URL_K = "https://www.38.co.kr/html/fund/index.htm?o=k"
URL_R1 = "https://www.38.co.kr/html/fund/index.htm?o=r1"
URL_NW = "https://www.38.co.kr/html/fund/index.htm?o=nw"
URL_OTC = "https://www.38.co.kr/html/trade/price/price.php"
URL_KIND = "https://kind.krx.co.kr/listinvstg/pubofrprogcom.do"
URL_KIND_PAGE = KIND_SOURCE["url"]
KIND_BODY = ("method=searchPubofrProgComSub&currentPageSize=15&pageIndex=1&orderMode=1&orderStat=D"
             "&marketType=&searchCorpName=&forward=pubofrprogcom_sub")
MAX_38_PAGES = 3         # LIST pages on 38.co.kr per run (lane brief: <=3 pages/run)
MAX_DETAIL_PAGES = 8     # company detail pages per run on top of that (v1.1); each company once ever
DETAIL_MAX_TRIES = 3     # a page that will not load is given up after this many runs
REGISTRY_FILE = "kr_registry.json"
NW_TTL_H = 60            # the new-listings page changes slowly: refetch every ~2.5 days
OTC_REUSE_H = 80         # on an nw night the previous run's OTC board is reused (80 h spans a weekend)
URLS_38 = {"k": URL_K, "r1": URL_R1, "nw": URL_NW, "otc": URL_OTC}
# Rows that KIND contributed to cite "kind" after "kr38" in `sources`; build_ipo can list it from here.
EXTRA_SOURCES = (KIND_SOURCE,)

_HDR_38 = {"Referer": "https://www.38.co.kr/", "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8"}
_HDR_KIND = {"Referer": URL_KIND_PAGE, "X-Requested-With": "XMLHttpRequest",
             "Accept": "text/html, */*; q=0.01", "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8"}

SRC_38 = "38.co.kr"
LAST_RUN: dict = {}      # filled by fetch(): pages fetched, requests, skipped rows per table


# --------------------------------------------------------------------------- HTML helpers
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"[\s\xa0　]+")
_TR_RE = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S | re.I)
_CELL_RE = re.compile(r"<t([dh])\b[^>]*>(.*?)</t\1>", re.S | re.I)
_NO_RE = re.compile(r"[?&;]no=(\d+)", re.I)
_CODE_RE = re.compile(r"[?&;]code=([0-9A-Za-z]+)")
_ALT_RE = re.compile(r"""alt\s*=\s*['"]([^'"]*)['"]""", re.I)
_DETAIL_RE = re.compile(r"fnDetailView\('([0-9A-Za-z]+)'\)")
_ASOF_RE = re.compile(r"(\d{4}-\d{2}-\d{2})\s+(\d{1,2}):(\d{2})\s*기준")
_MD_RE = re.compile(r"^\s*(\d{1,2})\s*/\s*(\d{1,2})\s*(.*?)\s*$")
_RANGE_SPLIT_RE = re.compile(r"\s*[~∼～〜]\s*")
_SHORT_MD_RE = re.compile(r"^(\d{1,2})[./](\d{1,2})$")
_SHORT_D_RE = re.compile(r"^(\d{1,2})$")
_CHART_CODE_RE = re.compile(r"chart[^'\"<>]*[?&;]code=([0-9A-Za-z]+)", re.I)
_KRX_CODE_RE = re.compile(r"^\d[0-9A-Z]{4}\d$")          # 487400, 0015M0 (letters since 2024)
_IPO_LINK_RE = re.compile(r"""href\s*=\s*['"]([^'"]*?/ipo/ipo\.htm\?[^'"]*?no=\d+[^'"]*)['"]""", re.I)
_FUND_URL_RE = re.compile(r"^https://www\.38\.co\.kr/html/fund/\?o=v&no=\d+$")
_IPO_URL_RE = re.compile(r"^https://www\.38\.co\.kr/html/ipo/ipo\.htm\?o=v&key=\d+&no=\d+$")
_LATIN_RE = re.compile(r"[A-Za-z]")
_SUMMARY_RE = re.compile(r"""summary\s*=\s*['"]기업개요['"]""", re.I)


def _strip(fragment: str) -> str:
    """Visible text of an HTML fragment: tags out, entities decoded, whitespace collapsed."""
    if not fragment:
        return ""
    t = _TAG_RE.sub(" ", fragment.replace("<br", " <br"))
    t = _html.unescape(t)
    return _WS_RE.sub(" ", t).strip()


def _rows(segment: str) -> list[str]:
    """Inner HTML of every <tr>…</tr> in segment (nested structural rows simply fail the cell checks)."""
    return _TR_RE.findall(segment or "")


def _cells(row_html: str) -> list[str]:
    """Inner HTML of the <td>/<th> cells of one row, in order."""
    return [m.group(2) for m in _CELL_RE.finditer(row_html or "")]


def _is_header(row_html: str) -> bool:
    return bool(re.search(r"<th\b", row_html or "", re.I))


def _section(text: str, *tokens: str) -> str | None:
    """HTML after the header row whose text contains every token, up to the next </table>."""
    if not text:
        return None
    for m in _TR_RE.finditer(text):
        row_text = _strip(m.group(1)).replace(" ", "")
        if all(tok.replace(" ", "") in row_text for tok in tokens):
            end = text.find("</table>", m.end())
            return text[m.end(): end if end > 0 else None]
    return None


# --------------------------------------------------------------------------- field helpers
def _date_range(s: str):
    """'2026.10.14~10.15' -> ('2026-10-14', '2026-10-15'); '2026-10-01 ~ 2026-10-08' -> both;
    '2026.12.30~01.02' -> rolls the year; a single date -> (d, None); junk -> (None, None)."""
    if not s:
        return None, None
    parts = _RANGE_SPLIT_RE.split(str(s).strip())
    a = ic.date(parts[0])
    if a is None:
        return None, None
    if len(parts) < 2 or not parts[1].strip():
        return a, None
    tail = parts[1].strip()
    b = ic.date(tail)
    if b is None:
        y, mo, d = int(a[:4]), int(a[5:7]), int(a[8:10])
        m = _SHORT_MD_RE.match(tail)
        if m:
            mm, dd = int(m.group(1)), int(m.group(2))
            if (mm, dd) < (mo, d):
                y += 1
            b = _safe_day(y, mm, dd)
        else:
            m = _SHORT_D_RE.match(tail)
            if m:
                dd = int(m.group(1))
                if dd < d:
                    mo += 1
                    if mo > 12:
                        mo, y = 1, y + 1
                b = _safe_day(y, mo, dd)
    return a, b


def _safe_day(y, m, d) -> str | None:
    try:
        return dt.date(y, m, d).isoformat()
    except ValueError:
        return None


def _md_date(mm, dd, today: str) -> str | None:
    """Sidebar 'MM/DD' (a recent past event): this year, or last year when that lands >45 d ahead."""
    try:
        t = dt.date.fromisoformat(today[:10])
        cand = dt.date(t.year, int(mm), int(dd))
    except (ValueError, TypeError):
        return None
    if (cand - t).days > 45:
        try:
            cand = dt.date(t.year - 1, int(mm), int(dd))
        except ValueError:
            return None
    return cand.isoformat()


def _ratio(s) -> float | None:
    """'983.98:1' -> 983.98; '-' / '' -> None; the value must be a positive multiple."""
    v = ic.num(s)
    return v if v is not None and v > 0 else None


def _pct(s) -> float | None:
    """'13.31%' -> 13.31 (lock-up commitment share of institutional demand)."""
    v = ic.num(s)
    return v if v is not None and 0 <= v <= 100 else None


def _price(s) -> float | None:
    """KRW amount; '-' / '%' / blanks -> None; negatives and zero are not prices."""
    v = ic.num(s)
    return v if v is not None and v > 0 else None


def _leads(s: str) -> list[str]:
    """'대신증권,유진증권' / '미래에셋증권 주식회사,삼성증권(주)' -> cleaned list (dedup, order kept)."""
    out = []
    for part in re.split(r"[,，/·]|\s{2,}", s or ""):
        p = re.sub(r"\(주\)|주식회사|㈜", "", part).strip(" ·,")
        if p and p not in out and p not in ("-", "—"):
            out.append(p)
    return out


_PAREN_RE = re.compile(r"\([^)]*\)?|（[^）]*）?")
_CORP_RE = re.compile(r"\(주\)|주식회사|㈜|\s+")
_SPONSOR_ALIASES = (("엔에이치", "nh"), ("케이비", "kb"), ("에스케이", "sk"), ("아이비케이", "ibk"),
                    ("디비", "db"), ("엘에스", "ls"), ("비엔케이", "bnk"), ("아이엠", "im"),
                    ("기업인수목적", "스팩"))
_SPAC_A_RE = re.compile(r"^(.*?)(?:제)?(\d+)호스팩$")
_SPAC_B_RE = re.compile(r"^(.*?)스팩(\d+)호?$")


def norm_name(s: str) -> str:
    """Join key for a Korean issuer name across 38.co.kr, KIND and the OTC board."""
    t = _PAREN_RE.sub("", s or "")
    t = _CORP_RE.sub("", t).lower()
    for a, b in _SPONSOR_ALIASES:
        t = t.replace(a, b)
    m = _SPAC_A_RE.match(t) or _SPAC_B_RE.match(t)
    if m:
        t = f"{m.group(1)}스팩{int(m.group(2))}"
    return t


def is_spac(name: str) -> bool:
    n = (name or "").replace(" ", "")
    return "스팩" in n or "기업인수목적" in n or ic.is_spac_name(name)


def _board(alt_text: str) -> str | None:
    a = alt_text or ""
    if "코스닥" in a:
        return "kosdaq"
    if "유가" in a or "KOSPI" in a.upper():
        return "kospi"
    return None             # 코넥스 (KONEX) and unknown markers: not in the board vocabulary


def _bump(stats, key, n=1):
    if stats is not None:
        stats[key] = stats.get(key, 0) + n


# --------------------------------------------------------------------------- parsers (pure)
def parse_schedule(text: str, stats: dict | None = None) -> list[dict]:
    """?o=k 공모청약일정 -> [{no, name, open, close, issue_price, price_lo, price_hi,
    public_competition_x, lead_managers, url}]. Rows without a name or any date/band are skipped."""
    seg = _section(text, "종목명", "공모주일정", "희망공모가")
    out = []
    if seg is None:
        _bump(stats, "k_table_missing")
        return out
    for row in _rows(seg):
        if _is_header(row):
            continue
        cells = _cells(row)
        if len(cells) < 6:
            continue
        try:
            name = _strip(cells[0])
            open_, close = _date_range(_strip(cells[1]))
            lo, hi = ic.rng(_strip(cells[3]))
            if not name or (open_ is None and lo is None):
                raise ValueError("no name/date/band")
            no = _NO_RE.search(cells[0])
            out.append({
                "no": no.group(1) if no else None, "name": name,
                "open": open_, "close": close,
                "issue_price": _price(_strip(cells[2])),
                "price_lo": _price(lo), "price_hi": _price(hi),
                "public_competition_x": _ratio(_strip(cells[4])),
                "lead_managers": _leads(_strip(cells[5])),
                "url": f"https://www.38.co.kr/html/fund/?o=v&no={no.group(1)}" if no else URL_K,
            })
        except Exception:        # noqa: BLE001 — a malformed row is skipped and counted
            _bump(stats, "k_skipped")
    return out


def parse_demand(text: str, stats: dict | None = None) -> list[dict]:
    """?o=r1 수요예측결과 -> [{no, name, forecast_date, price_lo, price_hi, issue_price, deal_size_lc,
    inst_competition_x, lockup_commit_pct, lead_managers, url}]."""
    seg = _section(text, "기업명", "예측일", "경쟁률")
    out = []
    if seg is None:
        _bump(stats, "r1_table_missing")
        return out
    for row in _rows(seg):
        if _is_header(row):
            continue
        cells = _cells(row)
        if len(cells) < 8:
            continue
        try:
            name = _strip(cells[0])
            lo, hi = ic.rng(_strip(cells[2]))
            issue = _price(_strip(cells[3]))
            if not name or (issue is None and lo is None):
                raise ValueError("no name/price")
            size_mn = ic.num(_strip(cells[4]))
            no = _NO_RE.search(cells[0])
            out.append({
                "no": no.group(1) if no else None, "name": name,
                "forecast_date": ic.date(_strip(cells[1])),
                "price_lo": _price(lo), "price_hi": _price(hi), "issue_price": issue,
                "deal_size_lc": round(size_mn * 1e6) if size_mn and size_mn > 0 else None,
                "inst_competition_x": _ratio(_strip(cells[5])),
                "lockup_commit_pct": _pct(_strip(cells[6])),
                "lead_managers": _leads(_strip(cells[7])),
                "url": f"https://www.38.co.kr/html/fund/?o=v&no={no.group(1)}" if no else URL_R1,
            })
        except Exception:        # noqa: BLE001
            _bump(stats, "r1_skipped")
    return out


def krx_code(s) -> str | None:
    """A KRX short code as the source prints it -> "487400" / "0015M0", or None when it is not one
    (six characters, digit first and last; 38.co.kr's board ids such as 380060 never reach here)."""
    c = str(s or "").strip().upper()
    return c if _KRX_CODE_RE.match(c) else None


def parse_new_listings(text: str, stats: dict | None = None) -> list[dict]:
    """?o=nw 신규상장 -> [{no, name, list, code, issue_price, pending}]. Only the listing date, the offer
    price and the KRX code of the chart link are read: every market price on this page is ignored
    (TradingView is the only price source)."""
    seg = _section(text, "기업명", "신규상장일", "공모가")
    out = []
    if seg is None:
        _bump(stats, "nw_table_missing")
        return out
    for row in _rows(seg):
        if _is_header(row):
            continue
        cells = _cells(row)
        if len(cells) < 9:
            continue
        try:
            name = _strip(cells[0])
            list_d = ic.date(_strip(cells[1]))
            if not name or list_d is None:
                raise ValueError("no name/date")
            no = _NO_RE.search(cells[0])
            out.append({
                "no": no.group(1) if no else None, "name": name, "list": list_d,
                "code": krx_code(next((m.group(1) for m in _CHART_CODE_RE.finditer(row)), None)),
                "issue_price": _price(_strip(cells[4])),
                "pending": "예정" in _strip(" ".join(cells[5:])),
                "url": f"https://www.38.co.kr/html/fund/?o=v&no={no.group(1)}" if no else URL_NW,
            })
        except Exception:        # noqa: BLE001
            _bump(stats, "nw_skipped")
    return out


_OTC_FLAGS = {"청구": "filed", "승인": "approved", "공모": "approved", "상장예정": "approved",
              "예정": "approved", "심사": "filed", "철회": "withdrawn"}


def parse_otc(text: str, stats: dict | None = None) -> dict:
    """price.php 장외시세 -> {"asof": ISO|None, "quotes": [{code, name, price, flag, status}]}.
    Every ranking table on the page has 순위 · 종목명 · 기준가 … · IPO; quotes are de-duplicated by code."""
    out = {"asof": None, "quotes": []}
    if not text:
        _bump(stats, "otc_page_missing")
        return out
    m = _ASOF_RE.search(text)
    if m:
        out["asof"] = f"{m.group(1)}T{int(m.group(2)):02d}:{m.group(3)}:00+09:00"
    seen = {}
    for row in _rows(text):
        if _is_header(row):
            continue
        cells = _cells(row)
        if len(cells) < 5 or "forum/board" not in cells[1]:
            continue
        try:
            rank = ic.num(_strip(cells[0]))
            name = _strip(cells[1])
            price = _price(_strip(cells[2]))
            if rank is None or not name or price is None:
                raise ValueError("not a quote row")
            code_m = _CODE_RE.search(cells[1])
            code = code_m.group(1) if code_m else norm_name(name)
            flag = _strip(cells[-1])
            flag = flag if flag in _OTC_FLAGS else None
            rec = {"code": code, "name": name, "price": price, "flag": flag,
                   "status": _OTC_FLAGS.get(flag) if flag else None}
            prev = seen.get(code)
            if prev is None:
                seen[code] = rec
                out["quotes"].append(rec)
            elif prev["flag"] is None and flag:
                prev.update(flag=flag, status=rec["status"])
        except Exception:        # noqa: BLE001
            _bump(stats, "otc_skipped")
    return out


def parse_kind(text: str, stats: dict | None = None) -> list[dict]:
    """KIND pubofrprogcom fragment -> [{kind_id, name, board, filed, open, close, pay, issue_price,
    deal_size_lc, list, lead_managers}] (9 cells; the market sits in the <img alt> of the name cell)."""
    out = []
    if not text:
        _bump(stats, "kind_page_missing")
        return out
    for tr in _TR_RE.finditer(text):
        row = tr.group(1)
        if _is_header(row):
            continue
        cells = _cells(row)
        if len(cells) < 9:
            continue
        try:
            name = _strip(cells[0])
            if not name:
                raise ValueError("no name")
            open_, close = _date_range(_strip(cells[3]))
            size_mn = ic.num(_strip(cells[6]))
            alt = _ALT_RE.search(cells[0])
            kid = _DETAIL_RE.search(tr.group(0))     # the id sits in the <tr onclick=…> tag itself
            out.append({
                "kind_id": kid.group(1) if kid else None, "name": name,
                "board": _board(alt.group(1) if alt else ""),
                "filed": ic.date(_strip(cells[1])),
                "open": open_, "close": close,
                "pay": ic.date(_strip(cells[4])),
                "issue_price": _price(_strip(cells[5])),
                "deal_size_lc": round(size_mn * 1e6) if size_mn and size_mn > 0 else None,
                "list": ic.date(_strip(cells[7])),
                "lead_managers": _leads(_strip(cells[8])),
            })
        except Exception:        # noqa: BLE001
            _bump(stats, "kind_skipped")
    return out


def parse_sidebar(text: str, today: str, stats: dict | None = None) -> dict:
    """The 38 sidebars '최근 IPO 청구종목' / '최근 IPO 승인종목' -> {"filed": [(date, name)], "approved": […],
    "links": {name: url of the entry's 심사청구/승인 page}}.
    Names there are truncated ("디티에스(구.동양"); norm_name() copes."""
    out = {"filed": [], "approved": [], "links": {}}
    if not text:
        return out
    for key, title in (("filed", "청구종목"), ("approved", "승인종목")):
        pos = text.find("최근 IPO " + title)
        if pos < 0:
            pos = text.find(title)
        if pos < 0:
            continue
        end = text.find("</table>", pos)
        seg = text[pos: end if end > 0 else None]
        for row in _rows(seg):
            t = _strip(row)
            m = _MD_RE.match(t)
            if not m or not m.group(3):
                continue
            d = _md_date(m.group(1), m.group(2), today)
            if d:
                out[key].append((d, m.group(3)))
                link = _ipo_url(row)
                if link:
                    out["links"].setdefault(m.group(3), link)
            else:
                _bump(stats, "sidebar_skipped")
    return out


def _ipo_url(row_html: str) -> str | None:
    """The canonical 심사청구/승인 page of a sidebar row: …/html/ipo/ipo.htm?o=v&key=1&no=3558."""
    m = _IPO_LINK_RE.search(row_html or "")
    if not m:
        return None
    href = _html.unescape(m.group(1))
    key, no = re.search(r"[?&]key=(\d+)", href), re.search(r"[?&]no=(\d+)", href)
    if not (key and no):
        return None
    return f"https://www.38.co.kr/html/ipo/ipo.htm?o=v&key={key.group(1)}&no={no.group(1)}"


# --------------------------------------------------------------------------- assembly
def _native_status(status: str, base_native: str | None) -> str | None:
    if base_native:
        return base_native
    return {"approved": "청약예정", "open": "청약중", "closed": "청약마감", "allotted": "납입완료",
            "listed": "신규상장", "filed": "청구", "withdrawn": "철회", "postponed": "연기"}.get(status)


def build_rows(sched, demand, newl, otc, kind_rows, sidebar, today) -> list[dict]:
    """Join the parsed tables into §5 rows. Pure: no I/O."""
    recs: dict[str, dict] = {}        # key -> working record
    by_name: dict[str, str] = {}      # norm_name -> key

    def get(key, name):
        r = recs.get(key)
        if r is None:
            r = recs[key] = {"key": key, "name": name, "sources": ["kr38"], "leads": [],
                             "dates": {}, "no": None, "kind_id": None, "otc_code": None}
            by_name.setdefault(norm_name(name), key)
        return r

    def find(name):
        return recs.get(by_name.get(norm_name(name), ""))

    def keyed(rec):
        no = rec.get("no")
        if no:
            return f"n{no}"
        existing = find(rec["name"])
        return existing["key"] if existing else "name-" + norm_name(rec["name"])

    # 1. 38 fund tables, joined on the fund id (fallback: normalised name)
    for s in sched:
        r = get(keyed(s), s["name"])
        r["no"] = r["no"] or s.get("no")
        r["dates"].setdefault("open", s["open"])
        r["dates"].setdefault("close", s["close"])
        for k in ("issue_price", "price_lo", "price_hi"):
            if s.get(k) is not None:
                r[k] = s[k]
        if s.get("public_competition_x") is not None:
            r["public_competition_x"] = s["public_competition_x"]
        r["leads"] = r["leads"] or s["lead_managers"]
        r["tracker_url"] = s["url"]
        r["stage"] = "공모청약일정"
    for d in demand:
        r = get(keyed(d), d["name"])
        r["no"] = r["no"] or d.get("no")
        for k in ("issue_price", "price_lo", "price_hi", "deal_size_lc", "inst_competition_x",
                  "lockup_commit_pct"):
            if d.get(k) is not None and r.get(k) is None:
                r[k] = d[k]
        r["leads"] = r["leads"] or d["lead_managers"]
        r.setdefault("tracker_url", d["url"])
        r.setdefault("stage", "수요예측결과")
        # a finished demand forecast means the deal is approved and priced, even before 청약 dates show
        r.setdefault("base_status", "approved")
        if not r["dates"].get("open"):
            r.setdefault("base_native", "수요예측완료")
    for n in newl:
        r = get(keyed(n), n["name"])
        r["no"] = r["no"] or n.get("no")
        r["dates"]["list"] = n["list"]
        if n.get("code"):
            r["code"] = n["code"]
        if n.get("issue_price") is not None and r.get("issue_price") is None:
            r["issue_price"] = n["issue_price"]
        r.setdefault("tracker_url", n["url"])
        r["stage"] = "상장예정" if n.get("pending") else "신규상장"

    # 2. KIND (official) overrides dates / final price / size; unmatched rows are added
    for k in kind_rows:
        r = find(k["name"])
        if r is None:
            r = get("kind-" + (k.get("kind_id") or norm_name(k["name"])), k["name"])
            r["sources"] = []               # a deal only KIND lists: 38.co.kr contributed nothing to it
        if "kind" not in r["sources"]:
            r["sources"].append("kind")
        r["kind_id"] = k.get("kind_id")
        for dk, kk in (("filed", "filed"), ("open", "open"), ("close", "close"),
                       ("allot", "pay"), ("list", "list")):
            if k.get(kk):
                r["dates"][dk] = k[kk]
        if k.get("issue_price") is not None:
            r["issue_price"] = k["issue_price"]
        if k.get("deal_size_lc") is not None:
            r["deal_size_lc"] = k["deal_size_lc"]
        if k.get("board"):
            r["board"] = k["board"]
        r["leads"] = r["leads"] or k["lead_managers"]
        r["official_url"] = URL_KIND_PAGE
        r.setdefault("stage", "공모기업현황")

    # 3. sidebars: filing / approval dates; unmatched names become pipeline rows
    for key, native, status in (("filed", "청구", "filed"), ("approved", "승인", "approved")):
        for d, name in sidebar.get(key, []):
            r = find(name)
            if r is None:
                r = get("name-" + norm_name(name), name)
                r["base_status"] = status
                r["base_native"] = native
                r["tracker_url"] = (sidebar.get("links") or {}).get(name) or URL_K
            elif "kr38" not in r["sources"]:
                r["sources"].insert(0, "kr38")          # a KIND-only deal the 38 sidebar also names
            r["dates"].setdefault(key, d)

    # 4. OTC board: pre-listing price for matched names; flagged unmatched names become pipeline rows
    for q in otc.get("quotes", []):
        r = find(q["name"])
        if r is None:
            if not q.get("status") or q["status"] not in ("filed", "approved"):
                continue
            r = get("otc-" + q["code"], q["name"])
            r["base_status"] = q["status"]
            r["base_native"] = q["flag"]
            r["tracker_url"] = URL_OTC
        elif "kr38" not in r["sources"]:
            r["sources"].insert(0, "kr38")              # the pre-listing quote is 38.co.kr's
        r["otc_code"] = q["code"]
        r["otc_price"] = q["price"]
        r["otc_asof"] = otc.get("asof")
        if q.get("flag") and not r.get("base_native"):
            r["base_native_hint"] = q["flag"]

    rows = []
    for r in recs.values():
        rows.append(_to_row(r, today))
    return rows


def _to_row(r: dict, today: str) -> dict:
    dates = {k: r["dates"].get(k) for k in ic.DATE_KEYS}
    demand = None
    if any(r.get(k) is not None for k in ("inst_competition_x", "public_competition_x", "lockup_commit_pct")):
        demand = {"oversub_x": None, "one_lot_success_pct": None,
                  "inst_competition_x": r.get("inst_competition_x"),
                  "public_competition_x": r.get("public_competition_x"),
                  "lockup_commit_pct": r.get("lockup_commit_pct"),
                  "lottery_rate_pct": None, "source": SRC_38}
    pre_price = None
    if r.get("otc_price") is not None:
        ref = r.get("issue_price") or r.get("price_hi")
        pre_price = {"value": r["otc_price"], "prem_pct": ic.chg_pct(r["otc_price"], ref) if ref else None,
                     "asof": r.get("otc_asof"), "source": SRC_38, "url": URL_OTC}
    precision = "day" if any(dates[k] for k in ("filed", "approved", "open", "close", "allot", "list")) else "tbd"
    row = ic.new_row(
        id="kr:" + r["key"], name=r["name"], ticker=r.get("code"), market="Korea", cc="KR", exchange="KRX",
        board=r.get("board"), sector="Other",
        status=r.get("base_status"), date_precision=precision, dates=dates,
        currency="KRW", price_lo=r.get("price_lo"), price_hi=r.get("price_hi"),
        issue_price=r.get("issue_price"), deal_size_lc=r.get("deal_size_lc"),
        demand=demand, pre_price=pre_price, is_spac=is_spac(r["name"]),
        lead_managers=list(r.get("leads") or []),
        urls={"official": r.get("official_url"), "tracker": r.get("tracker_url")},
        sources=list(r["sources"]),
    )
    ic.derive_status(row, today)
    native = r.get("base_native") or r.get("base_native_hint")
    if native in ("수요예측완료", "상장예정", "청구", "승인") and row["status"] not in ("approved", "filed"):
        native = None            # the dates moved the deal past that stage word
    if row["status"] == "approved" and not native and dates.get("list") and not dates.get("open"):
        native = "상장예정"
    if row["status"] == "approved" and not native and not dates.get("open") and r.get("inst_competition_x") is not None:
        native = "수요예측완료"
    row["status_native"] = _native_status(row["status"], native)
    row["next_event"] = ic.next_event(row, today)
    return row


# --------------------------------------------------------------------------- company details (v1.1)
# 업종 (38.co.kr prints the company's KSIC class) -> GICS-11, first matching rule wins. Order matters:
# 의료용 기기 is Health Care before it is machinery, 게임 소프트웨어 is Communication Services before it is
# software, 통신 및 방송 장비 is equipment (Information Technology) before it is broadcasting, 화물자동차
# 운송업 is transport before it is a car, 음료점업 is a restaurant before it is a drink, 자동차 부품 is
# Consumer Discretionary before it is a part, 석유화학 is a chemical (Materials) before it is oil.
# Written 2026-10-13 against KSIC class names and checked on the eleven company pages read that day
# (기타 무선 통신장비 제조업, 기타 식품 제조업, 완제 의약품 제조업, 응용 소프트웨어 개발 및 공급업, 그 외 기타
# 의료용 기기 제조업, 증류기,열교환기 및 가스발생기 제조업, 전동기, 발전기 및 전기 변환장치 제조업, 그외 기타
# 분류안된 비금속 광물제품 제조업, 반도체 제조용 기계 제조업, 기타 화학제품 제조업, 의학 및 약학 연구개발업).
# The registry keeps the 업종 text, so a better table re-reads every company with no new request.
# No keyword -> Other, never a guess.
#
# _KR_AMBIGUOUS_RE (verification pass, same day): KSIC classes that hold companies of more than one
# GICS sector are answered "Other" BEFORE any keyword is tried — a wrong sector is worse than none.
#   기타 화학제품 제조업         the class Korea files its cosmetics makers under (아모레퍼시픽, 코스맥스;
#                               진코스텍 — a mask-pack maker — read "Materials" on the first night),
#                               next to detergents, adhesives and explosives
#   … 연구개발업 (not 의학/약학)  물리, 화학 및 생물학 / 자연과학 및 공학 / 전기·전자공학 / 기타 공학: mostly
#                               biotech, but also battery, materials and chip designers
#   회사 본부 · 지주 · 경영 컨설팅  a holding company belongs to whatever it holds
#   자료처리 … 포털 … 정보매개    KSIC 631 as one group = hosting (IT) and portals (Communication Services)
#   기타 정보 서비스 · 데이터베이스 및 온라인 정보 제공   platforms of any trade file here
#   종합 소매업                  hypermarkets (Staples) and department stores (Discretionary)
#   화학섬유 · 고무제품           fibres / rubber parts sit in Materials, Discretionary or Industrials
#   전문, 과학 및 기술 서비스업   the whole KSIC section M;  의료, 정밀, 광학 기기 및 시계  a whole division
#   … 분류 안된 사업 지원 서비스업   the catch-all platform start-ups file under
# Three keywords were too wide and are narrowed: 섬유 alone (탄소섬유 is a material, not clothing) is now
# 섬유제품 / 방적 / 편조 / 직물; 연료 (연료전지 is electrical equipment, not oil); 고무 (see above).
# A bare wholesale class (기타 전문 도매업, 생활용품 도매업, 상품 중개업) names no product and is not
# matched either; a wholesale class that names its product follows the product (의약품 도매업 -> Health
# Care, 기계장비 도매업 -> Industrials), and 상품 종합 도매업 (the general trading houses) is Industrials.
_KR_AMBIGUOUS_RE = re.compile(
    r"기타 ?화학 ?제품|분류 ?안 ?된 화학"
    r"|회사 ?본부|지주 ?회사|경영 ?컨설팅"
    r"|자료 ?처리.*(?:포털|정보 ?매개)|(?:포털|정보 ?매개).*자료 ?처리"
    r"|기타 ?정보 ?서비스|데이터베이스|온라인 ?정보"
    r"|종합 ?소매|화학 ?섬유|고무 ?제품"
    r"|전문, ?과학|분류 ?안 ?된 사업|의료, ?정밀")
_KR_RND_RE = re.compile(r"연구 ?개발")
_KR_MEDICAL_RND_RE = re.compile(r"의학|약학")
_KR_SECTOR_RULES = (
    ("Health Care", r"의약|제약|바이오|생물학|의학|약학|의료|치과|외과|정형|신체 ?보정|안경|진단|헬스케어|병원|보건업"),
    ("Communication Services", r"게임"),
    ("Information Technology", r"반도체|소프트웨어|컴퓨터|전자 ?부품|통신.{0,6}장비|방송.{0,6}장비|전화기|디스플레이|"
                               r"표시장치|액정|발광 ?다이오드|다이오드|인쇄회로|전자집적|전자관|전자 ?축전기|전자 ?저항기|"
                               r"전자 ?코일|전자 ?카드|감지장치|센서|기억 ?장치|광학|측정|계측|정밀기기|시스템 ?통합|"
                               r"프로그래밍|자료 ?처리|호스팅"),
    ("Communication Services", r"방송|영화|비디오물|음악|오디오|기록물|엔터테인먼트|연예|매니저|공연|창작|예술|광고|통신업|"
                               r"포털|정보 ?매개|뉴스|신문|잡지|서적|출판"),
    ("Real Estate", r"부동산|리츠"),
    ("Financials", r"금융|보험|은행|증권|신탁|여신|투자|자산 ?운용|캐피탈|신용|스팩|기업인수목적"),
    ("Utilities", r"전기업|발전업|가스 ?제조 및 배관|수도업|증기, ?냉|공기 ?조절 공급|전기, ?가스"),
    ("Materials", r"석유 ?화학"),                 # 석유화학계 기초 화학물질: a chemical, not an oil company
    ("Industrials", r"연료 ?전지"),               # a fuel cell is electrical equipment, not a fuel
    ("Energy", r"석유|원유|천연가스|석탄|정유|연료"),
    ("Industrials", r"운송업|운수업|화물|물류|택배|창고|공사업"),
    ("Consumer Discretionary", r"음식점|주점|음료점|숙박|호텔|여행"),
    ("Consumer Staples", r"식품|식료품|음료|담배|농업|축산|어업|수산|작물|도축|낙농|사료|화장품|비누|세제"),
    ("Consumer Discretionary", r"자동차|의복|의류|봉제|신발|가방|가구|섬유 ?제품|방적|편조|직물|교육|학원|소매|"
                               r"전자상거래|통신 ?판매|"
                               r"스포츠|오락|레저|유원지|영상 및 음향|가정용|악기|완구|귀금속|시계|타이어"),
    ("Materials", r"화학|플라스틱|합성수지|도료|잉크|비료|염료|착색제|계면활성제|살충제|농약|산업용 ?가스|철강|제철|"
                  r"탄소 ?섬유|유리 ?섬유|"
                  r"비철|알루미늄|압연|압출|연신|제련|합금|금속 ?주조|1차 ?금속|시멘트|유리|세라믹|요업|종이|펄프|목재|"
                  r"비금속 ?광물|광업|접착제|기초 ?무기|기초 ?유기"),
    ("Industrials", r"기계|로봇|항공|우주|조선|선박|철도|운송|건설|건축|토목|엔지니어링|전기 ?장비|전동기|발전기|변압기|"
                    r"전기 ?변환|배전|전기 ?회로 ?개폐|절연선|케이블|축전지|전지|조명|산업용|무기|방위|증류기|열교환기|가스발생기|"
                    r"증기발생기|보일러|탱크|밸브|펌프|베어링|볼트|너트|스프링|공구|금형|주형|단조|압형|도금|열처리|"
                    r"금속 ?가공|구조용 ?금속|상품 ?종합 ?도매|사업 ?지원|사업시설|조경|전문 ?서비스|"
                    r"과학기술 ?서비스|디자인|인력|경비|청소|환경|폐기물|하수|폐수|"
                    r"재활용|인쇄|포장"),
)
_KR_SECTOR_RES = tuple((sec, re.compile(pat)) for sec, pat in _KR_SECTOR_RULES)


def kr_sector(industry) -> str:
    """업종 text -> one of the GICS-11 names, or "Other" when no keyword fits (never a guess)."""
    t = _WS_RE.sub(" ", str(industry or "")).strip()
    if not t:
        return "Other"
    if _KR_AMBIGUOUS_RE.search(t) or (_KR_RND_RE.search(t) and not _KR_MEDICAL_RND_RE.search(t)):
        return "Other"                              # a class of several sectors: declined, see above
    for sec, rx in _KR_SECTOR_RES:
        if rx.search(t):
            return sec
    return "Other"


def detail_kind(url) -> str | None:
    """'fund' for a deal page, 'ipo' for a 심사청구/승인 page, None for anything else (the list pages)."""
    u = str(url or "")
    return "fund" if _FUND_URL_RE.match(u) else "ipo" if _IPO_URL_RE.match(u) else None


def parse_detail(text: str) -> dict:
    """The 기업개요 table of a 38.co.kr company page (either layout) -> {"name", "code", "industry",
    "name_en", "board"}; every value None when the page does not carry it. `code` is only the
    labelled 종목코드 (the deal page) — the 심사청구 page's 기업코드 is 38's own id and is not read."""
    out = {"name": None, "code": None, "industry": None, "name_en": None, "board": None}
    if not text:
        return out
    m = _SUMMARY_RE.search(text)                    # <table … summary="기업개요"> (the heading image
    if not m:                                       # above it carries alt="기업개요" — not that one)
        return out
    pos = m.end()
    end = text.find("</table>", pos)
    kv: dict[str, str] = {}
    for row in _rows(text[pos: end if end > 0 else None]):
        cells = [_strip(c) for c in _cells(row)]
        for i in range(0, len(cells) - 1, 2):
            label = cells[i].replace(" ", "")
            if label and label not in kv:
                kv[label] = cells[i + 1]
    name = kv.get("종목명") or kv.get("기업명")
    industry = kv.get("업종")
    en = kv.get("영문표기")
    out["name"] = name or None
    out["code"] = krx_code(kv.get("종목코드"))
    out["industry"] = industry if industry and industry not in ("-", "—") else None
    out["name_en"] = en if en and _LATIN_RE.search(en) else None
    out["board"] = _board(kv.get("시장구분") or "")
    return out


def _registry_path():
    return ic.IPO_DIR / REGISTRY_FILE


def load_registry() -> dict:
    """data/ipo/kr_registry.json = {normalised name: {name, industry, code, name_en, board, url, page,
    fetched (day the page was read) | tries + last_try (it could not be read)}}; {} when missing."""
    obj = ic._read_json(_registry_path()) if _registry_path().exists() else None
    return {k: v for k, v in obj.items() if isinstance(v, dict)} if isinstance(obj, dict) else {}


def save_registry(reg: dict, stats: dict | None = None) -> None:
    try:
        ic.atomic_write_json(_registry_path(), reg)
    except OSError as e:                        # the registry is a memory, never a failure
        if stats is not None:
            stats["registry_error"] = str(e)[:80]


def apply_registry(row: dict, ent: dict | None) -> bool:
    """Write what a company's page said onto its row: sector (from 업종), industry, ticker (the KRX
    code — a code the nw page already gave stays), English name, board when the row has none."""
    if not isinstance(ent, dict) or not ent.get("fetched"):
        return False
    if ent.get("industry"):
        row["industry"] = ent["industry"]
        sec = kr_sector(ent["industry"])
        if sec != "Other":
            row["sector"] = sec
    if not row.get("ticker") and krx_code(ent.get("code")):
        row["ticker"] = krx_code(ent["code"])
    if not row.get("name_en") and ent.get("name_en"):
        row["name_en"] = ent["name_en"]
    if not row.get("board") and ent.get("board") in ic.BOARDS:
        row["board"] = ent["board"]
    return True


def _nearness(row: dict, today: str) -> int:
    """Days between today and the row's nearest date (0 = something happens or happened today);
    a row with no date sorts last."""
    best = None
    try:
        t0 = dt.date.fromisoformat(today)
    except ValueError:
        return 10 ** 6
    for d in (row.get("dates") or {}).values():
        if not d:
            continue
        try:
            n = abs((dt.date.fromisoformat(d) - t0).days)
        except ValueError:
            continue
        best = n if best is None or n < best else best
    return best if best is not None else 10 ** 6


def detail_queue(rows: list[dict], reg: dict, today: str) -> list[dict]:
    """Rows whose company page has not been read yet, nearest deal first (see module doc). SPACs,
    rows without a company page, pages that already failed today and pages given up on are left out."""
    out, seen = [], set()
    for r in rows:
        key = norm_name(r.get("name") or "")
        ent = reg.get(key) or {}
        if (not key or key in seen or r.get("is_spac") or ent.get("fetched")
                or int(ent.get("tries") or 0) >= DETAIL_MAX_TRIES or ent.get("last_try") == today
                or not detail_kind((r.get("urls") or {}).get("tracker"))):
            continue
        seen.add(key)
        out.append(r)
    out.sort(key=lambda r: (_nearness(r, today), r.get("status") == "filed", r["id"]))
    return out


def enrich(rows: list[dict], http, today: str, stats: dict | None = None, reg: dict | None = None,
           max_pages: int = MAX_DETAIL_PAGES) -> dict:
    """Read up to `max_pages` company pages that the registry does not hold yet, then write the
    registry's knowledge onto every row -> the registry (saved when it changed). `http` is the
    38.co.kr fetcher (None or offline = registry only). Nothing here raises."""
    stats = stats if stats is not None else {}
    reg = load_registry() if reg is None else reg
    offline = http is None or bool(getattr(http, "offline", False))
    queue = detail_queue(rows, reg, today)
    stats["detail_backlog"] = len(queue)
    read = failed = 0
    changed = False
    for r in ([] if offline else queue):
        if read + failed >= max_pages:
            break
        cap, used = getattr(http, "max_requests", None), getattr(http, "n_requests", 0)
        if cap is not None and used >= cap:
            stats["detail_stopped"] = "request allowance used up"
            break
        url = r["urls"]["tracker"]
        key = norm_name(r["name"])
        ent = reg.get(key) if isinstance(reg.get(key), dict) else {}
        got, why = None, None
        try:
            resp = http.get(url, headers=_HDR_38, encoding="euc-kr", timeout=30)      # no raw copy kept
            if resp.ok and resp.text:
                got = parse_detail(resp.text)
                if not (got["industry"] or got["code"] or got["name_en"]):
                    got, why = None, "page without a 기업개요 table"
            else:
                why = f"http {resp.status}"
        except ic.IpoFetchError as e:
            why = str(e)[:80]
            if "request budget" in why or "left alone" in why:      # nothing was sent: not a try
                stats["detail_stopped"] = why
                break
        changed = True
        if got is None:
            failed += 1
            reg[key] = {**ent, "name": r["name"], "url": url, "tries": int(ent.get("tries") or 0) + 1,
                        "last_try": today, "error": why}
            continue
        read += 1
        reg[key] = {"name": r["name"], "industry": got["industry"], "code": got["code"],
                    "name_en": got["name_en"], "board": got["board"], "url": url,
                    "page": detail_kind(url), "fetched": today}
    hits = sum(1 for r in rows if apply_registry(r, reg.get(norm_name(r.get("name") or ""))))
    stats.update(detail_read=read, detail_failed=failed, detail_hits=hits,
                 detail_backlog=max(0, len(queue) - read) if not offline else len(queue))
    if changed:
        save_registry(reg, stats)
    return reg


# --------------------------------------------------------------------------- I/O
_LEGACY_CTX = None


def _legacy_ctx() -> ssl.SSLContext:
    """Verified TLS context that accepts 38.co.kr's 1024-bit DH key (OpenSSL SECLEVEL 1)."""
    global _LEGACY_CTX
    if _LEGACY_CTX is None:
        try:
            import certifi
            ctx = ssl.create_default_context(cafile=certifi.where())
        except ImportError:                      # pragma: no cover
            ctx = ssl.create_default_context()
        ctx.set_ciphers("DEFAULT:@SECLEVEL=1")
        _LEGACY_CTX = ctx
    return _LEGACY_CTX


def _legacy_urlopen(req, timeout=25, context=None):
    return urllib.request.urlopen(req, timeout=timeout, context=_legacy_ctx())


def _tracker_http(http):
    """A sibling Http for 38.co.kr with the same politeness settings and the SECLEVEL-1 context.
    Test doubles and an Http that already has a custom urlopen are used as they are."""
    if not isinstance(http, ic.Http) or getattr(http, "_urlopen", None) is not urllib.request.urlopen:
        return http
    budget = None
    if http.max_requests is not None:
        budget = max(0, int(http.max_requests) - http.n_requests)
    return ic.Http(min_gap_s=http.min_gap_s, retries=http.retries, max_requests=budget,
                   offline=http.offline, retry_backoff_s=http.retry_backoff_s, sleep=http._sleep,
                   urlopen=_legacy_urlopen, verbose=http.verbose)


def _book_back(http, sub):
    if sub is not http:
        http.n_requests += sub.n_requests
        http.log.extend(sub.log)
        # fetch_ipo's BudgetHttp counts the calls its allowance turned away (`refused`) to flag a
        # module as budget-capped; the sibling is a plain Http, so say it for it
        turned_away = int(getattr(sub, "budget_refusals", 0) or 0)
        if turned_away and hasattr(http, "refused"):
            http.refused += turned_away


def _raw_copy(key: str, max_age_h: float):
    """Newest saved raw copy of a 38.co.kr page from ANY day directory of the raw cache, when it is
    younger than max_age_h -> (text, fetched_at) else None. Http's own ttl cache only looks in
    today's directory, so a multi-day TTL would never survive midnight."""
    src_dir = ic.RAW_DIR / "kr38"
    try:
        days = sorted((d for d in src_dir.iterdir() if d.is_dir()), reverse=True)
    except OSError:
        return None
    for d in days:
        p = d / f"{key}.html"
        if not p.exists():
            continue
        try:
            meta_p = p.with_name(p.name + ".meta.json")
            meta = json.loads(meta_p.read_text("utf-8")) if meta_p.exists() else {}
            stamp = meta.get("fetched_at") if isinstance(meta, dict) else None
            ts = dt.datetime.fromisoformat(stamp).timestamp() if stamp else p.stat().st_mtime
            if time.time() - ts > float(max_age_h) * 3600:
                return None                      # the newest copy is already too old
            data = p.read_bytes()
        except (OSError, ValueError, TypeError):
            return None
        if not data:
            return None
        return ic.Resp(200, data, URLS_38[key], encoding="euc-kr", from_cache=True).text, stamp
    return None


def _load_38(sub, stats: dict) -> dict:
    """Texts of the four 38.co.kr pages under the 3-network-pages-per-run cap (see module doc).
    A page that could not be had is None; nothing here raises."""
    texts: dict = {}
    pages = stats["pages"]
    used = 0

    def pull(key):
        nonlocal used
        try:
            resp = sub.get(URLS_38[key], headers=_HDR_38, encoding="euc-kr", cache=("kr38", key, "html"))
            used += 0 if resp.from_cache else 1
            texts[key] = resp.text if resp.ok and resp.text else None
            pages[key] = f"{resp.status}{' cache' if resp.from_cache else ''}"
        except ic.IpoFetchError as e:
            used += 0 if getattr(sub, "offline", False) else 1
            texts[key] = None
            pages[key] = f"error: {e}"

    def reuse(key, max_age_h):
        hit = _raw_copy(key, max_age_h)
        if hit:
            texts[key] = hit[0]
            pages[key] = f"raw copy {hit[1] or 'undated'}"
        return bool(hit)

    pull("k")
    pull("r1")
    if getattr(sub, "offline", False):           # offline: every page from the raw cache, no network
        pull("nw")
        pull("otc")
    else:
        if not reuse("nw", NW_TTL_H):
            pull("nw")
        if used < MAX_38_PAGES:
            pull("otc")
        elif not reuse("otc", OTC_REUSE_H):
            texts["otc"] = None
            pages["otc"] = f"deferred ({MAX_38_PAGES}-page cap; next run)"
    stats["pages_38_network"] = used
    return texts


def fetch(http, today) -> list[dict]:
    """Fetch the 38.co.kr list pages (never more than 3 network pages per run) and the KIND fragment
    (1 POST), parse and join, then read up to 8 company pages the registry does not know yet, and
    return §5 rows. Raises IpoFetchError only when neither 38 fund table nor KIND came back, so the
    caller keeps its previous snapshot."""
    today = ic.today_str(today)
    stats: dict = {"pages": {}, "skipped": {}}
    LAST_RUN.clear()
    sub = _tracker_http(http)
    try:
        texts = _load_38(sub, stats)
    finally:
        _book_back(http, sub)
    try:
        resp = http.post_form(URL_KIND, KIND_BODY, headers=_HDR_KIND, cache=("kr38", "kind", "html"))
        texts["kind"] = resp.text if resp.ok and resp.text else None
        stats["pages"]["kind"] = f"{resp.status}{' cache' if resp.from_cache else ''}"
    except ic.IpoFetchError as e:
        texts["kind"] = None
        stats["pages"]["kind"] = f"error: {e}"

    if texts.get("k") is None and texts.get("r1") is None and texts.get("kind") is None:
        LAST_RUN.update(stats)
        raise ic.IpoFetchError(f"kr38: no usable page ({stats['pages']})")

    sk = stats["skipped"]
    sched = parse_schedule(texts.get("k") or "", sk) if texts.get("k") else []
    demand = parse_demand(texts.get("r1") or "", sk) if texts.get("r1") else []
    newl = parse_new_listings(texts.get("nw") or "", sk) if texts.get("nw") else []
    otc = parse_otc(texts.get("otc") or "", sk) if texts.get("otc") else {"asof": None, "quotes": []}
    kind_rows = parse_kind(texts.get("kind") or "", sk) if texts.get("kind") else []
    sidebar = parse_sidebar(texts.get("k") or texts.get("r1") or texts.get("otc") or "", today, sk)
    rows = build_rows(sched, demand, newl, otc, kind_rows, sidebar, today)
    # v1.1: 업종 / KRX code / English name from each company's own page, once ever (kr_registry.json)
    sub2 = _tracker_http(http)
    if sub2 is not http and sub is not http:
        sub2._last_hit.update(sub._last_hit)                # keep the 1.5 s gap to the list pages
    try:
        enrich(rows, sub2, today, stats, max_pages=MAX_DETAIL_PAGES)
    except Exception as e:                                  # noqa: BLE001 — an optional layer
        stats["detail_error"] = f"{type(e).__name__}: {e}"[:120]
    finally:
        _book_back(http, sub2)
    stats.update(n_schedule=len(sched), n_demand=len(demand), n_new_listings=len(newl),
                 n_otc_quotes=len(otc["quotes"]), n_kind=len(kind_rows),
                 n_sidebar=len(sidebar["filed"]) + len(sidebar["approved"]), n_rows=len(rows))
    # per-feed health for fetch_ipo (Sources footer, and its 3-day keep of a failed feed's rows): the
    # tracker is up when either fund table parsed, KIND when its fragment did
    pages = stats["pages"]
    stats["kr38"] = {"status": "ok" if (sched or demand) else "failed",
                     "rows": sum(1 for r in rows if "kr38" in r["sources"]),
                     "note": "; ".join(f"{k} {pages.get(k)}" for k in ("k", "r1", "nw", "otc") if pages.get(k))
                             + (f"; company pages {stats.get('detail_read', 0)} read, "
                                f"{stats.get('detail_backlog', 0)} to go" if "detail_read" in stats else "")}
    stats["kind"] = {"status": "ok" if kind_rows else "failed",
                     "rows": sum(1 for r in rows if "kind" in r["sources"]),
                     "note": f"kind {pages.get('kind')}"}
    LAST_RUN.update(stats)
    return rows


if __name__ == "__main__":
    offline = "--offline" in sys.argv
    today = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--today=")), None)
    http = ic.Http(offline=offline, verbose=True)
    try:
        rows = fetch(http, today)
    except ic.IpoFetchError as e:
        print(f"kr38: FAILED — {e}", file=sys.stderr)
        sys.exit(1)
    print(f"kr38: {len(rows)} rows; requests={http.n_requests}; run={json.dumps(LAST_RUN, ensure_ascii=False)}")
    sample = next((r for r in rows if r["status"] in ("open", "closed", "allotted")), rows[0] if rows else None)
    if sample:
        print(json.dumps(sample, ensure_ascii=False, indent=1))
