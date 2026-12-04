"""IPO monitor — Taiwan source: TWSE OpenAPI (listings + pipeline) joined with the TPEx 興櫃
Emerging Stock Board quote table (regulated pre-listing price).

Spec: state/briefs/ipo-monitor.md §3 (Taiwan row), §5 ROW, §7 source-module contract.
Lane report: state/research/ipo/asia_europe_official.md §4. Stdlib + ipo_common only.

FEEDS (all JSON, no key, browser UA; TWSE swagger https://openapi.twse.com.tw/v1/swagger.json
read once on 2026-10-13 — field names and the swagger's Chinese descriptions recorded here):

  https://openapi.twse.com.tw/v1/company/newlisting          最近上市公司 (recent listings, ~790 rows,
      newest first by trading date)
      Code 公司代號 · Company 公司簡稱 · ApplicationDate 申請日期 · Chairman 董事長 ·
      "AmountofCapital " (trailing space in the key!) 申請時股本(仟元) · CommitteeDate 上市審議委員會審議日期 ·
      ApprovedDate 交易所董事會通過上市日期 · AgreementDate 上市契約報請主管機關備查日期 ·
      ListingDate 證期局核准上市契約日期 (FSC approval of the listing agreement — NOT the listing day,
      populated on ~5% of rows) · ApprovedListingDate 股票上市買賣日期 (FIRST TRADING DAY — this is the
      listing date; verified: 7689 大鵬科 ApprovedListingDate 1150728 == TWT88U 1stTradingDate 1150728) ·
      Underwriter 承銷商 · UnderwritingPrice 承銷價 (= issue price, TWD) · Note 備註 (創新板 = Innovation
      Board, 科技事業 = technology-enterprise route, 櫃轉市 = transfer from TPEx, 轉投控上市 = holding-company
      conversion — the last two are not IPOs and are skipped).
  https://openapi.twse.com.tw/v1/company/applylistingLocal   申請上市之本國公司 (pipeline, ~700 rows, newest
      first). Same 13 keys as newlisting BUT every row is shifted one slot to the left for the first ten
      keys: the real table has a leading running index ("No", as applylistingForeign documents) and the
      FSC-approval column is dropped. Observed layout -> meaning:
        Code=running index · Company=code · ApplicationDate=name · Chairman=application date ·
        AmountofCapital=chairman · CommitteeDate=capital · ApprovedDate=committee date ·
        AgreementDate=exchange-board approval date · ListingDate=agreement-filing date ·
        ApprovedListingDate=first trading day · Underwriter/UnderwritingPrice/Note aligned.
      Verified against newlisting on 627 overlapping codes (shifted last slot == newlisting trading
      day on every populated pair, never the FSC date). realign_apply_row() detects the shift per row
      (Code < 1000 and Company looks like a security code) so a fixed feed still parses.
  https://openapi.twse.com.tw/v1/exchangeReport/TWT88U       上市個股首五日無漲跌幅 (stocks inside the first
      five-day no-price-limit window; one row per stabilising broker trade). SecurCode 證券代號 ·
      SecurName · 1stTradingDate · 5thTradingDate · PriceUnderwritten 承銷價 · OverAllotmentShares
      過額配售數量 (thousand shares) · Code/Name = broker · BuySell · TradingPrice · TradingVolume ·
      AccTradingVolume. Used only to confirm the listing day and the underwriting price; the broker
      TradingPrice is a stabilisation print and is NEVER stored (post-listing prices come from
      TradingView in build_ipo).
  https://www.tpex.org.tw/openapi/v1/tpex_esb_latest_statistics   興櫃股票當日行情表 (~360 rows, refreshed
      after 16:30 TWT). Date (ROC) · Time (HHMMSS) · SecuritiesCompanyCode · CompanyName ·
      PreviousAveragePrice · BuyingPrice/BuyingQuantity · SellingPrice/SellingQuantity · Highest · Lowest ·
      Average · LatestPrice · Buy/Sell · SuspendTime · TransactionVolume · ApplyingDate (yyyymmdd) ·
      ApplyingStatus. ApplyingStatus codes are undocumented; inferred on 2026-10-12 from the 13 ESB
      names that are also in the TWSE pipeline (all lowercase, dates matching the TWSE milestone) vs the
      32 that are not (all uppercase or 'k'):
        a / A = applied (ApplyingDate = application date)     -> status filed
        b / B = listing committee reviewed (date = committee)  -> status filed
        e / E = exchange board approved, agreement filed       -> status approved
        lowercase = TWSE (上市) bound, uppercase = TPEx (上櫃) bound; 'k' and blanks = unknown -> skipped.

COMPANY PROFILES (v1.1 — sector, industry label and English short name; one JSON file per board, no
key; swaggers read 2026-10-13: openapi.twse.com.tw/v1/swagger.json, www.tpex.org.tw/openapi/swagger.json)
  https://openapi.twse.com.tw/v1/opendata/t187ap03_L          上市公司基本資料 (~1,100 listed companies,
      1.3 MB): 公司代號 · 公司簡稱 · 英文簡稱 · 產業別 (two-digit industry code) · 出表日期 …
  https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_R       興櫃公司基本資料 (~360 Emerging Stock Board
      companies, 0.4 MB): SecuritiesCompanyCode · CompanyAbbreviation · Symbol (= the English short
      name, padded with full-width spaces) · SecuritiesIndustryCode · Date …
  https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O       上櫃股票基本資料 (~890 TPEx-listed companies,
      1.1 MB), same keys as _R.
  The files are big and change slowly, so they are NOT read every night and no raw copy is archived:
  the three fields are kept in data/ipo/tw_profiles.json ({"files": {key: {"day","fetched_at","n"}},
  "codes": {code: {"en","ind","name","file"}}, "misses": {code: day}}). A file is read when a row of
  tonight's fetch has a code the table lacks, or when its part of the table is older than
  PROFILE_TTL_DAYS (7) and tonight's rows use it — at most once per day per file, 興櫃 first (it holds
  every pipeline name), then listed, then TPEx-listed, stopping as soon as every row is resolved. A
  typical night costs no request; a cold table costs 2 (41 of the 47 rows of 2026-10-13 sit in _R,
  the 6 listed ones in _L, none in _O). A code no file knows is not looked for again for 7 days. A
  failed read keeps the table.
  產業別 codes -> TW_INDUSTRY (the exchanges' own English label, the Cockpit's GICS-11 name).

ROW MAPPING  market Taiwan · cc TW · exchange TWSE (TPEX for ESB-only TPEx-bound applicants) · board
main | growth (創新板 Innovation Board) | emerging (ESB-only rows) · sector from the 產業別 code of the
company profile (Other when the code is unknown or is 20 其他; TradingView's sector replaces it after
listing) · industry = the exchange's label for that code · name_en = 英文簡稱 · currency TWD · issue_price = UnderwritingPrice (price_lo = price_hi = issue_price: a
fixed-price deal) · lot_size 1000 · lot_cost_lc = 1000 × issue_price · dates.filed = application,
dates.approved = exchange-board approval (agreement-filing date when the board date is blank),
dates.list = first trading day · status: trading day <= today -> listed; trading day in the future or
board approval -> approved; application/committee only -> filed · pre_price = TPEx ESB
PreviousAveragePrice (falls back to the day's Average) with prem_pct = ESB price / underwriting
price − 1 when the price is known. PreviousAveragePrice is the average of the session BEFORE the
feed's Date (verified: 7909 Average 688.99 in the 10-12 16:30 file == PreviousAveragePrice 688.99
in the 10-13 14:00 file): read intraday it is the last complete session; read after the 16:30
refresh (the nightly 06:15 run) it is one session behind the feed's own Average. pre_price.asof is
the feed's Date+Time stamp, i.e. when the table was published, not the session of the average.
WINDOWS  listed rows: first trading day within the last 120 days (or scheduled in the future);
pipeline rows: latest milestone within the last 180 days. Transfers / conversions and rows with an
unknown ESB code are skipped and counted in STATS. Shares offered, deal size and market cap are not
published by these feeds (left None); tv_symbol / USD fields are left to build_ipo.

Run:  python3 pipeline/ipo_src_tw.py [--offline] [--data-dir DIR]   (4 requests live, plus 0-3 for the
company profiles; --offline serves the newest raw copies under <data>/ipo/raw/twse/ and the saved
profile table).
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys

import ipo_common as ic

SOURCE = {
    "id": "twse",
    "name": "TWSE OpenAPI (listings, pipeline) + TPEx 興櫃 ESB quotes",
    "url": "https://openapi.twse.com.tw/",
    "kind": "official",
    "markets": ["Taiwan"],
}

URL_NEWLISTING = "https://openapi.twse.com.tw/v1/company/newlisting"
URL_APPLY = "https://openapi.twse.com.tw/v1/company/applylistingLocal"
URL_TWT88U = "https://openapi.twse.com.tw/v1/exchangeReport/TWT88U"
URL_ESB = "https://www.tpex.org.tw/openapi/v1/tpex_esb_latest_statistics"
URL_ESB_PAGE = "https://www.tpex.org.tw/en-us/esb/trading/info/stock-pricing.html"

URL_PROFILE_TWSE = "https://openapi.twse.com.tw/v1/opendata/t187ap03_L"
URL_PROFILE_ESB = "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_R"
URL_PROFILE_TPEX = "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"
# (key, url, code field, short-name field, English-short-name field, industry-code field); read in
# this order — the Emerging Stock Board file first: it holds every pipeline name
PROFILE_FEEDS = (
    ("R", URL_PROFILE_ESB, "SecuritiesCompanyCode", "CompanyAbbreviation", "Symbol", "SecuritiesIndustryCode"),
    ("L", URL_PROFILE_TWSE, "公司代號", "公司簡稱", "英文簡稱", "產業別"),
    ("O", URL_PROFILE_TPEX, "SecuritiesCompanyCode", "CompanyAbbreviation", "Symbol", "SecuritiesIndustryCode"),
)
PROFILE_FILE = "tw_profiles.json"
PROFILE_TTL_DAYS = 7           # a file's table is re-read after this many days even when nothing is missing

# TWSE / TPEx 產業別 (industry) code -> (the exchanges' English label, 中文, GICS-11 name of the Cockpit).
# Source: the exchanges' industry classification as used by MOPS 公司基本資料 t187ap03 (codes 07 and 13
# were split into 21-22 and 24-31 in 2007; 32-34 are TPEx's; 35-38 were added in July 2023; 80 and 91
# are not industries). Checked on 2026-10-13 against the live files: 1101 台泥 01 · 2330 台積電 24 ·
# 2317 鴻海 31 · 2882 國泰金 17 · 2603 長榮 15 · 2412 中華電 27 · 1301 台塑 03 · 2002 中鋼 10 ·
# 2207 和泰車 12 · 2542 興富發 14 · 2912 統一超 18 · 8454 富邦媒 36 · 6505 台塑化 23.
# The GICS column is a by-code approximation (one code, one sector) and is only filled where the code
# is one sector's worth of companies. A code that holds two or more sectors reads "Other" — a wrong
# sector is worse than none — and the row still shows the exchange's own label as its industry
# (verification pass, 2026-10-13):
#   07 chemical + biotech (legacy)      08 glass (Materials) / tiles, sanitary ware (Industrials)
#   11 tyres (Discretionary) / synthetic rubber (Materials)
#   14 developers (Real Estate, about 3 in 4) / contractors (Industrials) / ready-mix (Materials)
#   18 department stores (Discretionary) / convenience stores (Staples) / traders (Industrials)
#   19 conglomerates                    35 solar cells (IT) / power developers (Utilities) / waste (Industrials)
#   36 e-commerce (Discretionary: 富邦媒, 網家) / cloud services (IT) / platforms (Communication Services)
# Kept although not pure: 23 is 11 gas utilities / co-generators out of 13 -> Utilities; 27 is network
# equipment -> Information Technology unless the company's own name says it runs a network (see
# sector_for: 大大寬頻, a cable operator, read "Information Technology" on the first night); 32 is
# games, music and film -> Communication Services. An unknown code -> Other.
TW_INDUSTRY = {
    "01": ("Cement", "水泥工業", "Materials"),
    "02": ("Food", "食品工業", "Consumer Staples"),
    "03": ("Plastics", "塑膠工業", "Materials"),
    "04": ("Textiles", "紡織纖維", "Consumer Discretionary"),
    "05": ("Electric Machinery", "電機機械", "Industrials"),
    "06": ("Electrical and Cable", "電器電纜", "Industrials"),
    "07": ("Chemical, Biotechnology and Medical Care", "化學生技醫療", "Other"),
    "08": ("Glass and Ceramics", "玻璃陶瓷", "Other"),
    "09": ("Paper and Pulp", "造紙工業", "Materials"),
    "10": ("Iron and Steel", "鋼鐵工業", "Materials"),
    "11": ("Rubber", "橡膠工業", "Other"),
    "12": ("Automobile", "汽車工業", "Consumer Discretionary"),
    "13": ("Electronics", "電子工業", "Information Technology"),
    "14": ("Building Material and Construction", "建材營造", "Other"),
    "15": ("Shipping and Transportation", "航運業", "Industrials"),
    "16": ("Tourism and Hospitality", "觀光餐旅", "Consumer Discretionary"),
    "17": ("Finance and Insurance", "金融保險", "Financials"),
    "18": ("Trading and Consumers' Goods", "貿易百貨", "Other"),
    "19": ("General", "綜合", "Other"),
    "20": ("Other", "其他", "Other"),
    "21": ("Chemical", "化學工業", "Materials"),
    "22": ("Biotechnology and Medical Care", "生技醫療業", "Health Care"),
    "23": ("Oil, Gas and Electricity", "油電燃氣業", "Utilities"),
    "24": ("Semiconductor", "半導體業", "Information Technology"),
    "25": ("Computer and Peripheral Equipment", "電腦及週邊設備業", "Information Technology"),
    "26": ("Optoelectronic", "光電業", "Information Technology"),
    "27": ("Communications and Internet", "通信網路業", "Information Technology"),
    "28": ("Electronic Parts and Components", "電子零組件業", "Information Technology"),
    "29": ("Electronic Products Distribution", "電子通路業", "Information Technology"),
    "30": ("Information Service", "資訊服務業", "Information Technology"),
    "31": ("Other Electronic", "其他電子業", "Information Technology"),
    "32": ("Cultural and Creative", "文化創意業", "Communication Services"),
    "33": ("Agricultural Technology", "農業科技業", "Consumer Staples"),
    "34": ("E-Commerce", "電子商務", "Consumer Discretionary"),
    "35": ("Green Energy and Environmental Services", "綠能環保", "Other"),
    "36": ("Digital and Cloud Services", "數位雲端", "Other"),
    "37": ("Sports and Leisure", "運動休閒", "Consumer Discretionary"),
    "38": ("Household", "居家生活", "Consumer Discretionary"),
}

LISTED_WINDOW_DAYS = 120
PIPELINE_WINDOW_DAYS = 180
LOT_SIZE = 1000
PRE_PRICE_SOURCE = "TPEx ESB"

# ESB ApplyingStatus -> (exchange, canonical status, native wording). See module doc for the inference.
ESB_STATUS = {
    "a": ("TWSE", "filed", "興櫃 · 申請上市"),
    "b": ("TWSE", "filed", "興櫃 · 上市審議中"),
    "e": ("TWSE", "approved", "興櫃 · 核准上市"),
    "A": ("TPEX", "filed", "興櫃 · 申請上櫃"),
    "B": ("TPEX", "filed", "興櫃 · 上櫃審議中"),
    "E": ("TPEX", "approved", "興櫃 · 核准上櫃"),
}

_TRANSFER_RE = re.compile(r"櫃轉市|轉投控|轉金控|下市|換股")
_INNOVATION_RE = re.compile(r"創新板")
_CODE_RE = re.compile(r"^\d{4}[0-9A-Z]{0,2}$")

# counts of the last fetch()/parse (per feed rows, skips by reason, ESB join hits) for the report/CLI
STATS: dict = {}


# --------------------------------------------------------------------------- small private helpers
def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _get(rec: dict, key: str):
    """rec[key] tolerant of the feed's stray whitespace in keys ("AmountofCapital ")."""
    if key in rec:
        return rec[key]
    for k in rec:
        if str(k).strip() == key:
            return rec[k]
    return None


def roc_date(s) -> str | None:
    """ROC date -> ISO. '1150525' / '115/05/25' / '115.5.25' -> '2026-05-25'; '0890615' -> '2000-06-15'
    (ipo_common.date() only takes ROC years 100-129; this also accepts the older zero-padded years).
    Anything else (ISO, yyyymmdd) falls back to ipo_common.date(); blanks -> None."""
    t = _s(s)
    if not t or t.lower() in ("-", "—", "n/a", "tba"):
        return None
    m = re.fullmatch(r"(\d{2,3})[/.\-](\d{1,2})[/.\-](\d{1,2})", t)
    if not m:
        m = re.fullmatch(r"(\d{3})(\d{2})(\d{2})", t)
    if m:
        y, mo, d = (int(x) for x in m.groups())
        if y < 1000:
            try:
                return dt.date(y + 1911, mo, d).isoformat()
            except ValueError:
                return None
    return ic.date(t)


def _esb_asof(date_roc, time_hms) -> str | None:
    """ESB Date '1151012' + Time '163005' -> '2026-10-12T16:30:05+08:00'."""
    day = roc_date(date_roc)
    if not day:
        return None
    t = re.sub(r"\D", "", _s(time_hms)).rjust(6, "0")[:6]
    try:
        hh, mm, ss = int(t[:2]), int(t[2:4]), int(t[4:6])
        if not (0 <= hh < 24 and 0 <= mm < 60 and 0 <= ss < 60):
            raise ValueError
    except ValueError:
        hh, mm, ss = 0, 0, 0
    return f"{day}T{hh:02d}:{mm:02d}:{ss:02d}+08:00"


def _days_ago(day: str | None, today: str) -> int | None:
    if not day:
        return None
    try:
        return (dt.date.fromisoformat(today) - dt.date.fromisoformat(day)).days
    except ValueError:
        return None


def _board(name: str, note: str) -> str:
    if _INNOVATION_RE.search(note or "") or (name or "").endswith("-創"):
        return "growth"
    return "main"


def _is_transfer(note: str) -> bool:
    return bool(_TRANSFER_RE.search(note or ""))


def _bump(key: str, n: int = 1):
    STATS[key] = STATS.get(key, 0) + n


# --------------------------------------------------------------------------- parse: TWSE tables
def realign_apply_row(rec: dict) -> dict:
    """Undo the one-slot shift of /company/applylistingLocal (see module doc). Returns a dict with the
    SAME semantic keys as newlisting (Code, Company, ApplicationDate, Chairman, AmountofCapital,
    CommitteeDate, ApprovedDate, AgreementDate, ListingDate, ApprovedListingDate, Underwriter,
    UnderwritingPrice, Note). A row that is not shifted is returned normalised but unchanged."""
    r = {str(k).strip(): v for k, v in rec.items()}
    code, company = _s(r.get("Code")), _s(r.get("Company"))
    shifted = code.isdigit() and int(code) < 1000 and bool(_CODE_RE.match(company))
    if not shifted:
        return r
    return {
        "Code": company,
        "Company": _s(r.get("ApplicationDate")),
        "ApplicationDate": _s(r.get("Chairman")),
        "Chairman": _s(r.get("AmountofCapital")),
        "AmountofCapital": _s(r.get("CommitteeDate")),
        "CommitteeDate": _s(r.get("ApprovedDate")),
        "ApprovedDate": _s(r.get("AgreementDate")),
        "AgreementDate": _s(r.get("ListingDate")),
        "ListingDate": "",                                   # FSC approval column is dropped by the feed
        "ApprovedListingDate": _s(r.get("ApprovedListingDate")),
        "Underwriter": _s(r.get("Underwriter")),
        "UnderwritingPrice": _s(r.get("UnderwritingPrice")),
        "Note": _s(r.get("Note")),
    }


def _row_from_twse(rec: dict, today: str, feed: str) -> dict | None:
    """One normalised TWSE record (newlisting or realigned applylisting) -> §5 ROW, or None to skip."""
    code = _s(_get(rec, "Code"))
    name = _s(_get(rec, "Company"))
    if not _CODE_RE.match(code) or not name:
        _bump("skipped_malformed")
        return None
    note = _s(_get(rec, "Note"))
    if _is_transfer(note):
        _bump("skipped_transfer")                           # 櫃轉市 / holding-company conversion: not an IPO
        return None
    applied = roc_date(_get(rec, "ApplicationDate"))
    committee = roc_date(_get(rec, "CommitteeDate"))
    board_ok = roc_date(_get(rec, "ApprovedDate"))
    agreement = roc_date(_get(rec, "AgreementDate"))
    fsc = roc_date(_get(rec, "ListingDate"))
    trade = roc_date(_get(rec, "ApprovedListingDate"))
    approved = board_ok or agreement or fsc

    if trade:
        age = _days_ago(trade, today)
        if age is not None and age > LISTED_WINDOW_DAYS:
            _bump("skipped_old_listing")
            return None
        if age is not None and age >= 0:
            status, native = "listed", f"已上市 {trade}"
        else:
            status, native = "approved", f"預定上市 {trade}"
    else:
        last = max((d for d in (applied, committee, approved) if d), default=None)
        age = _days_ago(last, today)
        if last is None or age is None or age > PIPELINE_WINDOW_DAYS:
            _bump("skipped_old_pipeline")
            return None
        if approved:
            status = "approved"
            native = "證期局核准上市契約" if fsc else ("上市契約報請備查" if agreement else "董事會通過上市")
        elif committee:
            status, native = "filed", "上市審議委員會已審議"
        else:
            status, native = "filed", "申請上市"

    price = ic.money(_get(rec, "UnderwritingPrice"))
    if price is not None and price <= 0:
        price = None
    underwriter = _s(_get(rec, "Underwriter"))
    dates = {"filed": applied, "approved": approved, "list": trade}
    row = ic.new_row(
        id=f"tw:{code}", name=name, ticker=code,
        market="Taiwan", cc="TW", exchange="TWSE", board=_board(name, note), sector="Other",
        status=status, status_native=native,
        date_precision="day" if any(dates.values()) else "tbd",
        dates=dates,
        currency="TWD", price_lo=price, price_hi=price, issue_price=price,
        lot_size=LOT_SIZE, lot_cost_lc=(round(price * LOT_SIZE, 2) if price is not None else None),
        lead_managers=[underwriter] if underwriter else [],
        urls={"official": URL_NEWLISTING if feed == "newlisting" else URL_APPLY},
        sources=[SOURCE["id"]],
    )
    row["next_event"] = ic.next_event(row, today)
    return row


def parse_newlisting(data, today: str) -> list[dict]:
    """/company/newlisting JSON (text or parsed list) -> listed/approved rows inside the 120-day window."""
    rows = []
    for rec in _records(data, "newlisting"):
        try:
            row = _row_from_twse(rec, today, "newlisting")
        except Exception as e:                              # noqa: BLE001 — never raise on one row
            _bump("skipped_error")
            _note_error("newlisting", rec, e)
            continue
        if row:
            rows.append(row)
    STATS["newlisting_rows"] = len(rows)
    return rows


def parse_applylisting(data, today: str) -> list[dict]:
    """/company/applylistingLocal JSON -> pipeline rows (filed/approved, latest milestone <= 180 d) plus
    any listing inside the 120-day window the realigned table carries."""
    rows = []
    for rec in _records(data, "applylisting"):
        try:
            row = _row_from_twse(realign_apply_row(rec), today, "applylisting")
        except Exception as e:                              # noqa: BLE001
            _bump("skipped_error")
            _note_error("applylisting", rec, e)
            continue
        if row:
            rows.append(row)
    STATS["applylisting_rows"] = len(rows)
    return rows


def parse_twt88u(data) -> dict[str, dict]:
    """/exchangeReport/TWT88U JSON -> {code: {"name","list","issue_price","over_allot_k"}}, one entry per
    security (the feed repeats the header on every broker trade row). No trade prices are kept."""
    out: dict[str, dict] = {}
    for rec in _records(data, "twt88u"):
        try:
            r = {str(k).strip(): v for k, v in rec.items()}
            code = _s(r.get("SecurCode"))
            if not _CODE_RE.match(code):
                _bump("skipped_malformed")
                continue
            if code not in out:
                out[code] = {
                    "name": _s(r.get("SecurName")),
                    "list": roc_date(r.get("1stTradingDate")),
                    "fifth": roc_date(r.get("5thTradingDate")),
                    "issue_price": ic.money(r.get("PriceUnderwritten")),
                    "over_allot_k": ic.num(r.get("OverAllotmentShares")),
                }
        except Exception as e:                              # noqa: BLE001
            _bump("skipped_error")
            _note_error("twt88u", rec, e)
    STATS["twt88u_codes"] = len(out)
    return out


def parse_esb(data) -> dict[str, dict]:
    """TPEx tpex_esb_latest_statistics JSON -> {code: {"name","prev_avg","avg","last","bid","ask",
    "asof","applying_date","applying_status"}}. Pure; no rows are built here."""
    out: dict[str, dict] = {}
    for rec in _records(data, "esb"):
        try:
            r = {str(k).strip(): v for k, v in rec.items()}
            code = _s(r.get("SecuritiesCompanyCode"))
            if not _CODE_RE.match(code):
                _bump("skipped_malformed")
                continue
            out[code] = {
                "name": _s(r.get("CompanyName")),
                "prev_avg": ic.num(r.get("PreviousAveragePrice")),
                "avg": ic.num(r.get("Average")),
                "last": ic.num(r.get("LatestPrice")),
                "bid": ic.num(r.get("BuyingPrice")),
                "ask": ic.num(r.get("SellingPrice")),
                "asof": _esb_asof(r.get("Date"), r.get("Time")),
                "applying_date": ic.date(_s(r.get("ApplyingDate"))) if _s(r.get("ApplyingDate")) else None,
                "applying_status": _s(r.get("ApplyingStatus")),
            }
        except Exception as e:                              # noqa: BLE001
            _bump("skipped_error")
            _note_error("esb", rec, e)
    STATS["esb_codes"] = len(out)
    return out


# --------------------------------------------------------------------------- join / derive
def pre_price_from_esb(q: dict, issue_price) -> dict | None:
    """ESB quote -> §5 pre_price {value, prem_pct, asof, source, url}. value = PreviousAveragePrice (the
    session before the feed's Date — see module doc), falling back to the day's Average; prem_pct =
    value / issue − 1 when the underwriting price is known (TWD 110 on a TWD 100 price -> +10.0)."""
    if not q:
        return None
    value = q.get("prev_avg")
    if value is None or value <= 0:
        value = q.get("avg")
    if value is None or value <= 0:
        return None
    return {
        "value": value,
        "prem_pct": ic.chg_pct(value, issue_price) if issue_price else None,
        "asof": q.get("asof"),
        "source": PRE_PRICE_SOURCE,
        "url": URL_ESB_PAGE,
    }


def row_from_esb_only(code: str, q: dict, today: str) -> dict | None:
    """An ESB name with an application flag that is NOT in the TWSE tables -> pipeline ROW (board
    'emerging'); None when the status code is unknown or the application is older than 180 days."""
    status_code = _s(q.get("applying_status"))
    mapped = ESB_STATUS.get(status_code)
    if not mapped:
        _bump("skipped_esb_unknown_status")
        return None
    exchange, status, native = mapped
    when = q.get("applying_date")
    age = _days_ago(when, today)
    if when is None or age is None or age > PIPELINE_WINDOW_DAYS:
        _bump("skipped_old_pipeline")
        return None
    dates = {}
    if status_code in ("a", "A"):
        dates["filed"] = when                               # ApplyingDate = application date
    elif status_code in ("e", "E"):
        dates["approved"] = when                            # agreement filed after the board approval
    row = ic.new_row(
        id=f"tw:{code}", name=q.get("name") or code, ticker=code,
        market="Taiwan", cc="TW", exchange=exchange, board="emerging", sector="Other",
        status=status, status_native=f"{native} ({status_code}) {when}",
        date_precision="day" if dates else "tbd", dates=dates,
        currency="TWD", lot_size=LOT_SIZE,
        pre_price=pre_price_from_esb(q, None),
        urls={"official": URL_ESB_PAGE},
        sources=[SOURCE["id"]],
    )
    row["next_event"] = ic.next_event(row, today)
    return row


def _merge_into(base: dict, extra: dict) -> dict:
    """Union of non-null fields: base wins, extra fills gaps (dates key by key)."""
    for k, v in extra.items():
        if k == "dates":
            for dk, dv in (v or {}).items():
                if base["dates"].get(dk) is None and dv is not None:
                    base["dates"][dk] = dv
        elif k == "urls":
            for uk, uv in (v or {}).items():
                if base["urls"].get(uk) is None and uv is not None:
                    base["urls"][uk] = uv
        elif k in ("sources", "lead_managers"):
            for item in v or []:
                if item not in base[k]:
                    base[k].append(item)
        elif k in ("shares_incl_shoe", "is_spac", "is_reit", "updated"):
            continue
        elif base.get(k) in (None, [], {}, "Other") and v not in (None, [], {}):
            base[k] = v
    return base


def assemble(listed: list[dict], pipeline: list[dict], twt88u: dict | None, esb: dict | None,
             today: str) -> list[dict]:
    """Dedupe by code (newlisting > applylisting), confirm with TWT88U, join ESB pre-listing prices and
    add ESB-only applicants. Pure — tests feed the parsed fixtures."""
    by_code: dict[str, dict] = {}
    for row in listed + pipeline:
        code = row["ticker"]
        if code in by_code:
            _merge_into(by_code[code], row)
            _bump("merged_duplicates")
        else:
            by_code[code] = row

    for code, t in (twt88u or {}).items():
        row = by_code.get(code)
        if row is None:
            if t.get("list") and (_days_ago(t["list"], today) or 0) <= LISTED_WINDOW_DAYS:
                price = t.get("issue_price")
                row = ic.new_row(
                    id=f"tw:{code}", name=t.get("name") or code, ticker=code, market="Taiwan", cc="TW",
                    exchange="TWSE", board="main", sector="Other",
                    status="listed" if t["list"] <= today else "approved",
                    status_native="首五日無漲跌幅", date_precision="day", dates={"list": t["list"]},
                    currency="TWD", price_lo=price, price_hi=price, issue_price=price, lot_size=LOT_SIZE,
                    lot_cost_lc=(round(price * LOT_SIZE, 2) if price else None),
                    urls={"official": URL_TWT88U}, sources=[SOURCE["id"]],
                )
                by_code[code] = row
                _bump("twt88u_added")
            continue
        if row["issue_price"] is None and t.get("issue_price"):
            row["issue_price"] = row["price_lo"] = row["price_hi"] = t["issue_price"]
            row["lot_cost_lc"] = round(t["issue_price"] * LOT_SIZE, 2)
        if row["dates"].get("list") is None and t.get("list"):
            row["dates"]["list"] = t["list"]
            row["date_precision"] = "day"
        _bump("twt88u_confirmed")

    hits = 0
    for code, row in by_code.items():
        q = (esb or {}).get(code)
        if q:
            row["pre_price"] = pre_price_from_esb(q, row.get("issue_price"))
            if row["pre_price"]:
                hits += 1
    STATS["esb_join_hits"] = hits

    added = 0
    for code, q in (esb or {}).items():
        if code in by_code or not (q.get("applying_status") or q.get("applying_date")):
            continue
        try:
            row = row_from_esb_only(code, q, today)
        except Exception as e:                              # noqa: BLE001
            _bump("skipped_error")
            _note_error("esb_only", q, e)
            continue
        if row:
            by_code[code] = row
            added += 1
    STATS["esb_only_rows"] = added

    rows = []
    for row in by_code.values():
        ic.derive_status(row, today)
        row["next_event"] = ic.next_event(row, today)
        rows.append(row)
    STATS["rows"] = len(rows)
    return rows


ESB_KEEP_DAYS = 3              # spec §3: a failed feed keeps its last rows this long


def keep_esb_layer(rows: list[dict], prev, now=None) -> list[dict]:
    """TPEx's ESB table could not be read tonight (its own host; TWSE answered): keep, from this
    source's previous snapshot, what only that table gives — the 興櫃-only applicants (board
    'emerging', about half of Taiwan's rows) and the pre-listing quote of every joined deal — for
    up to ESB_KEEP_DAYS from the fetch that last saw them (spec §3, one level below the source).
    A kept quote keeps its own `asof`, so its age shows, and gains `kept_from` = the fetch that
    really read it (the 3 days count from there on later nights too); prem_pct is restated on
    tonight's price."""
    kept = ic.stale_rows(prev, {r["id"] for r in rows}, lambda r: r.get("board") == "emerging",
                         max_age_days=ESB_KEEP_DAYS, now=now)
    old = {r.get("id"): r for r in (prev.get("rows") if isinstance(prev, dict) else None) or []
           if isinstance(r, dict)}
    quotes = 0
    for r in rows:
        p = old.get(r["id"])
        q = p.get("pre_price") if p else None
        if r.get("pre_price") is not None or not isinstance(q, dict) or q.get("value") is None:
            continue
        read_at = q.get("kept_from") or p.get(ic.SEEN_KEY) or prev.get("fetched_at")
        age = ic.stamp_age_days(read_at, now)
        if age is None or age > ESB_KEEP_DAYS:
            continue
        r["pre_price"] = dict(q, kept_from=read_at,
                              prem_pct=ic.chg_pct(q["value"], r["issue_price"]) if r.get("issue_price") else None)
        quotes += 1
    STATS["esb_kept_rows"], STATS["esb_kept_quotes"] = len(kept), quotes
    return rows + kept


# --------------------------------------------------------------------------- I/O
def _records(data, label: str) -> list:
    """Accept raw JSON text, bytes or an already-parsed list; anything else -> [] (counted)."""
    if isinstance(data, (bytes, bytearray)):
        data = data.decode("utf-8-sig", "replace")
    if isinstance(data, str):
        try:
            data = json.loads(data.lstrip("﻿").strip() or "[]")
        except ValueError:
            STATS[f"{label}_bad_json"] = 1
            return []
    if isinstance(data, dict):                              # some TWSE endpoints wrap in {"data": [...]}
        data = data.get("data") or data.get("rows") or []
    if not isinstance(data, list):
        STATS[f"{label}_bad_json"] = 1
        return []
    return [r for r in data if isinstance(r, dict)]


def _note_error(label: str, rec, e: Exception):
    errs = STATS.setdefault("errors", [])
    if len(errs) < 10:
        errs.append(f"{label}: {type(e).__name__}: {e} :: {json.dumps(rec, ensure_ascii=False)[:160]}")


def _fetch_json(http, url: str, key: str, required: bool):
    """GET one feed through ipo_common.Http. required=True raises IpoFetchError on a non-2xx / non-JSON
    reply (the source then fails as a whole and the previous snapshot is kept); otherwise returns None."""
    try:
        resp = http.get(url, headers={"Accept": "application/json"}, cache=(SOURCE["id"], key, "json"))
    except ic.IpoFetchError:
        if required:
            raise
        STATS[f"{key}_error"] = "transport"
        return None
    if not resp.ok:
        STATS[f"{key}_error"] = f"http {resp.status}"
        if required:
            raise ic.IpoFetchError(f"{url}: HTTP {resp.status}")
        return None
    data = resp.json(default=None)
    if not isinstance(data, list):
        STATS[f"{key}_error"] = "not a JSON list"
        if required:
            raise ic.IpoFetchError(f"{url}: reply is not a JSON list")
        return None
    return data


# --------------------------------------------------------------------------- company profiles (v1.1)
_LATIN_RE = re.compile(r"[A-Za-z]")


_NO_LABEL_CODES = ("20",)      # 其他: "Other" as an industry label says nothing
# 27 通信網路 holds the network operators beside the equipment makers; an operator says so in its name
_TW_OPERATOR_RE = re.compile(r"寬頻|電信|有線|固網|大哥大")
_TW_OPERATOR_EN_RE = re.compile(r"\b(?:telecom|broadband|cable)\b", re.I)


def industry_of(code) -> tuple[str | None, str]:
    """產業別 code -> (the exchange's English label | None, GICS-11 name | "Other"). "24" ->
    ("Semiconductor", "Information Technology"); a code of several sectors keeps its label and reads
    "Other" ("14" -> ("Building Material and Construction", "Other")); an unknown code or 20 其他 ->
    (None, "Other")."""
    code = _s(code)
    if code.isdigit():
        code = code.zfill(2)
    hit = TW_INDUSTRY.get(code)
    if not hit or code in _NO_LABEL_CODES:
        return None, "Other"
    return hit[0], hit[2]


def sector_for(code, name=None, name_en=None) -> str:
    """GICS-11 name for a 產業別 code, refined by the company's own name where one code is two
    sectors and the name settles it: 27 通信網路 is network equipment (Information Technology) unless
    the name says the company runs a network (大大寬頻 / "DADA Broadband", … 電信) -> Communication
    Services. Everything else is industry_of's answer."""
    sector = industry_of(code)[1]
    c = _s(code)
    if (c.zfill(2) if c.isdigit() else c) == "27" and (
            _TW_OPERATOR_RE.search(_s(name)) or _TW_OPERATOR_EN_RE.search(_s(name_en))):
        return "Communication Services"
    return sector


def parse_profiles(data, key: str) -> dict[str, dict]:
    """One company-profile file -> {code: {"en": English short name | None, "ind": industry code | None,
    "name": Chinese short name, "file": key}}. Pure. Names are stripped of the feed's full-width
    padding; an English short name with no Latin letter in it is read as missing."""
    feed = next((f for f in PROFILE_FEEDS if f[0] == key), None)
    if feed is None:
        raise ValueError(f"unknown profile file {key!r}")
    _, _, f_code, f_name, f_en, f_ind = feed
    out: dict[str, dict] = {}
    for rec in _records(data, f"profile_{key}"):
        try:
            r = {str(k).strip(): v for k, v in rec.items()}
            code = _s(r.get(f_code))
            if not _CODE_RE.match(code):
                _bump("skipped_malformed")
                continue
            en = re.sub(r"\s+", " ", _s(r.get(f_en)).replace("\u3000", " ")).strip()
            ind = _s(r.get(f_ind)).replace("\u3000", "")
            out[code] = {"en": en if _LATIN_RE.search(en) else None,
                         "ind": (ind.zfill(2) if ind.isdigit() else ind) or None,
                         "name": _s(r.get(f_name)).replace("\u3000", "").strip() or None,
                         "file": key}
        except Exception as e:                              # noqa: BLE001
            _bump("skipped_error")
            _note_error(f"profile_{key}", rec, e)
    return out


def _profile_path():
    return ic.IPO_DIR / PROFILE_FILE


def load_profile_table() -> dict:
    """data/ipo/tw_profiles.json, or an empty table when it is missing or unreadable."""
    t = ic._read_json(_profile_path()) if _profile_path().exists() else None
    if not (isinstance(t, dict) and isinstance(t.get("codes"), dict) and isinstance(t.get("files"), dict)):
        return {"files": {}, "codes": {}}
    return t


def refresh_profiles(http, codes, today: str, table: dict | None = None) -> dict:
    """Bring the saved profile table up to date for tonight's `codes` -> the table (saved when a file
    was read). A file is read when a code is missing from the table, or when its own part of the
    table is older than PROFILE_TTL_DAYS and tonight's rows use it — never twice on one day, never
    offline. A code that all three files lack is remembered in table["misses"] and not looked for
    again for PROFILE_TTL_DAYS. Nothing here raises; a file that cannot be read leaves the table as
    it was."""
    table = table if table is not None else load_profile_table()
    files, known = table["files"], table["codes"]
    misses = table["misses"] if isinstance(table.get("misses"), dict) else {}
    table["misses"] = misses
    codes = [c for c in dict.fromkeys(codes) if c]
    read, tried = [], 0
    if getattr(http, "offline", False):
        STATS["profile_files_read"] = read
        return table

    def wanted():                                           # codes worth a request tonight
        out = []
        for c in codes:
            if c in known:
                continue
            age = _days_ago(misses.get(c), today)
            if age is None or age < 0 or age > PROFILE_TTL_DAYS:
                out.append(c)
        return out

    for key, url, *_ in PROFILE_FEEDS:
        meta = files.get(key) if isinstance(files.get(key), dict) else {}
        if meta.get("day") == today:
            tried += 1                                      # already read today: counts as looked at
            continue
        age = _days_ago(meta.get("day"), today)
        stale = age is None or age < 0 or age > PROFILE_TTL_DAYS
        used = any((known.get(c) or {}).get("file") == key for c in codes)
        if not (wanted() or (stale and used)):
            continue
        try:
            resp = http.get(url, headers={"Accept": "application/json"}, timeout=40)
        except ic.IpoFetchError as e:
            STATS[f"profile_{key}_error"] = str(e)[:80]
            continue
        data = resp.json(default=None) if resp.ok else None
        if not isinstance(data, list) or not data:
            STATS[f"profile_{key}_error"] = f"http {resp.status}" if not resp.ok else "not a JSON list"
            continue
        got = parse_profiles(data, key)
        if not got:
            STATS[f"profile_{key}_error"] = "no usable rows"
            continue
        for c in [c for c, v in known.items() if isinstance(v, dict) and v.get("file") == key and c not in got]:
            del known[c]                                    # left this board (listed elsewhere, delisted)
        known.update(got)
        files[key] = {"day": today, "fetched_at": ic._now_iso(), "n": len(got)}
        read.append(key)
        tried += 1
    for c in list(misses):
        if c in known:
            del misses[c]
    if tried == len(PROFILE_FEEDS):                         # every file seen today: what is left is a miss
        for c in codes:
            if c not in known:
                misses[c] = today
    STATS["profile_files_read"] = read
    if read:
        try:
            ic.atomic_write_json(_profile_path(), table)
        except OSError as e:                                # the table is a convenience, never a failure
            STATS["profile_save_error"] = str(e)[:80]
    return table


def apply_profiles(rows: list[dict], table: dict | None) -> int:
    """Sector (GICS-11), industry label and English short name from the profile table, for every row
    whose code it knows -> rows touched. A row the table does not know keeps what it has (a row kept
    from the last snapshot keeps the values of the night that read it)."""
    known = (table or {}).get("codes") or {}
    hits = 0
    for r in rows:
        p = known.get(r.get("ticker"))
        if not isinstance(p, dict):
            continue
        hits += 1
        label = industry_of(p.get("ind"))[0]
        sector = sector_for(p.get("ind"), p.get("name") or r.get("name"), p.get("en"))
        if sector != "Other":
            r["sector"] = sector
        if label:
            r["industry"] = label
        # 英文簡稱 / "Symbol" is the display name only when it reads as a name ("TAHO Pharma",
        # "ASRockInd"); a 2-4 letter symbol ("GS" for 登豐, "AMC", "SBI", "ASM") is left for build_ipo,
        # which takes the company's English name from TradingView (verification pass 2026-10-13)
        if p.get("en") and ic.reads_as_name(p["en"]):
            r["name_en"] = p["en"]
        elif r.get("name_en") and r["name_en"] == p.get("en"):
            r["name_en"] = None                             # a symbol kept from an older snapshot
    STATS["profile_hits"] = hits
    STATS["profile_misses"] = len(rows) - hits
    return hits


def fetch(http, today) -> list[dict]:
    """Spec §7 contract. 4 requests: TWSE newlisting + applylistingLocal (both required), TWSE TWT88U and
    TPEx ESB (optional — a failure only drops the confirmation / pre_price layer), plus 0-3 for the
    company-profile files (sector / industry / English name; see the module doc)."""
    STATS.clear()
    today = ic.today_str(today)
    newlisting = _fetch_json(http, URL_NEWLISTING, "newlisting", required=True)
    applying = _fetch_json(http, URL_APPLY, "applylistingLocal", required=True)
    twt88u = _fetch_json(http, URL_TWT88U, "TWT88U", required=False)
    esb = _fetch_json(http, URL_ESB, "tpex_esb_latest_statistics", required=False)
    listed = parse_newlisting(newlisting, today)
    pipeline = parse_applylisting(applying, today)
    rows = assemble(listed, pipeline,
                    parse_twt88u(twt88u) if twt88u is not None else None,
                    parse_esb(esb) if esb is not None else None, today)
    if esb is None and not getattr(http, "offline", False):
        rows = keep_esb_layer(rows, ic._read_json(ic.snapshot_path(SOURCE["id"])))
    try:                                                    # an optional layer: never costs the rows
        apply_profiles(rows, refresh_profiles(http, [r["ticker"] for r in rows if r.get("ticker")], today))
    except Exception as e:                                  # noqa: BLE001
        STATS["profile_error"] = f"{type(e).__name__}: {e}"[:120]
    bad = [(r["id"], ic.validate_row(r)) for r in rows if ic.validate_row(r)]
    if bad:                                                 # drop contract-breaking rows, never raise
        STATS["skipped_invalid"] = len(bad)
        STATS.setdefault("errors", []).extend(f"invalid {i}: {p}" for i, p in bad[:5])
        rows = [r for r in rows if not ic.validate_row(r)]
    STATS["rows"] = len(rows)
    return rows


if __name__ == "__main__":
    offline = "--offline" in sys.argv
    if "--data-dir" in sys.argv:
        ic.set_data_dir(sys.argv[sys.argv.index("--data-dir") + 1])
    http = ic.Http(offline=offline, verbose="-v" in sys.argv)
    out = fetch(http, ic.today_str())
    print(f"{SOURCE['id']}: {len(out)} rows, {http.n_requests} requests; stats={json.dumps(STATS, ensure_ascii=False)}")
    if out:
        sample = next((r for r in out if r.get("pre_price")), out[0])
        print(json.dumps(sample, ensure_ascii=False, indent=1))
