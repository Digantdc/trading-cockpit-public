"""IPO monitor — China A-share source: Eastmoney data centre 新股申购 (IPO subscription) report.

Spec: state/briefs/ipo-monitor.md §3 (China A row), §5 ROW, §7 source-module contract.
Lane report: state/research/ipo/asia_europe_official.md §5. Stdlib + ipo_common only.
Kind = tracker: the official SSE / SZSE / BSE pages are JS- or geo-blocked from here, so the calendar
comes from Eastmoney's editorial data centre (numbers only, "Source: Eastmoney", link back).

FEED (JSON, no key; browser UA + Referer https://data.eastmoney.com/xg/xg/default.html; never send
`filter=` — it 400s). Two pages of 50, newest subscription day first:
  https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPTA_APP_IPOAPPLY&columns=ALL
      &pageSize=50&pageNumber=N&sortColumns=APPLY_DATE&sortTypes=-1&source=WEB&client=WEB
  envelope {"version","result":{"pages","count","data":[…]},"success":true,"message":"ok","code":0};
  past the last page: {"result":null,"success":false,"message":"返回数据为空","code":9201}.
  Read live on 2026-10-13: 5,641 rows / 113 pages, 151 columns per row. 100 rows reach back to
  2026-03-27, so two pages cover the 120-day window with room to spare.

COLUMN MAP (checked by arithmetic on the 100 live rows; units in brackets)
  SECURITY_CODE / SECUCODE ("301660" / "301660.SZ", suffix .SH .SZ .BJ) -> ticker, id "cn:301660"
  SECURITY_NAME_ABBR -> name (SECURITY_NAME carries the listing-day "N…" prefix: "N粤芯-U");
      SECURITY_NAME_FULL = legal name (not stored). Names are Chinese only — the feed has no English.
  TRADE_MARKET 上海/深圳/北京证券交易所 · MARKET 上交所主板|上交所科创板|深交所主板|深交所创业板 ·
      MARKET_TYPE_NEW 科创板|创业板注册制|北交所|… -> exchange / board. The code prefix decides
      (60x SSE main · 688/689 SSE star · 000-004 SZSE main · 300-302 SZSE chinext · 8xx/4xx/92x BJSE sme);
      the suffix and the board text are the fallback for a prefix this table does not know.
      Beijing codes are 920xxx since the 2024-25 renumbering (older 8xxxxx / 43xxxx still map).
  APPLY_DATE 申购日 (online subscription day T; one day only) -> dates.open = dates.close
  BALLOT_NUM_DATE 中签号公布日 (lottery numbers published, T+2; Beijing = allocation-result notice,
      same day as RESULT_NOTICE_DATE)                         -> dates.allot
  LISTING_DATE 上市日 (null until announced)                  -> dates.list
  ISSUE_PRICE 发行价 [CNY/share] (null until set; Beijing 直接定价 deals carry it before T)
      -> issue_price, and price_lo = price_hi = issue_price: A-share deals publish no price band,
      so the Cockpit shows them as fixed-price deals (same idiom as the Taiwan lane)
  ISSUE_NUM 发行总数 [万股 = 10,000 shares] (base deal; Beijing excludes the over-allotment)
      -> shares_offered = ISSUE_NUM × 10,000 (TOTAL_ISSUE_NUM is the same figure rounded to 2 dp)
  TOTAL_RAISE_FUNDS 募集资金总额 [亿元 = 100M CNY] (Shanghai/Shenzhen, after pricing; equals
      ISSUE_PRICE × ISSUE_NUM within CNY 50 on all 49 priced rows) -> deal_size_lc = × 1e8.
      Null (all Beijing rows) -> deal_size_lc = issue_price × shares_offered.
      PREDICT_RAISE_FUNDS 拟募集资金 [亿元] = the prospectus' planned raise; used ONLY while a deal
      has no issue price (status_native then says "size = planned raise"); on the 49 priced rows the
      actual raise landed at 0.37×–1.96× of it (median 1.00×), so read it as an estimate.
  TOTAL_SHARES 发行后总股本 [shares] (Shanghai/Shenzhen) × ISSUE_PRICE -> market cap at IPO, CNY ->
      mcap_usd at the nightly CNY rate (ROW has no local-currency cap field, so it is converted here)
  EACHBALLOT_SHARES 每中一签股数 (500 on every Shanghai/Shenzhen row) | ONLINE_APPLY_LOWER 申购下限
      (100, Beijing) -> lot_size; lot_cost_lc = lot_size × issue_price
  ONLINE_ISSUE_LWR 中签率 [%] (0.0163 = 0.0163 %; Beijing = 网上获配比例, same meaning)
      -> demand.lottery_rate_pct (lower = hotter)
  ONLINE_ES_MULTIPLE 网上有效申购倍数 [×] (= 100 / 中签率) -> demand.public_competition_x
  INITIAL_MULTIPLE 询价累计报价倍数 [×] (inquiry bids ÷ initial offline tranche: TOTAL_APPLY_NUM
      13,157,140万 ÷ OFFLINE_PLACING_UPPER 2,423.95万 = 5,427.97 on 301718) ->
      demand.inst_competition_x; fallbacks OFFLINE_VAS_MULTIPLE
      网下有效申购倍数 (= 100 / OFFLINE_VAP_RATIO), then Beijing's OFFFLINE_INITIAL_MULTIPLE(_BJ)
      (sic, three F's; only on the rare 询价 Beijing deal)
  INDUSTRY_CODE / INDUSTRY_NAME 证监会行业 (CSRC 2012 two-digit class; Shanghai/Shenzhen only)
      -> sector via the CSRC_INDUSTRY table below, industry = its English label.
      MAIN_BUSINESS 主营业务 (every row) -> sector by Chinese keyword rules ONLY when the CSRC class
      is absent (all Beijing rows, and unpriced deals). Heuristic — see sector_from_text().
  UNDERWRITER_ORG 主承销商 (comma list; null on Beijing rows) -> lead_managers
  SECURITY_NAME suffix -U (unprofitable) / -W (weighted voting rights) is kept as the source prints it.
NOT STORED, on purpose
  OPEN_PRICE, CLOSE_PRICE, LATELY_PRICE, TNEW_PRICE, AVERAGE_PRICE, LD_CLOSE_CHANGE (first-day %),
  LD_OPEN_PREMIUM, LD_HIGH_CHANG, TOTAL_CHANGE, CHANGE_RATE, IPO_YIELD / PER_SHARES_INCOME (profit per
  winning lot), CONTINUOUS_*WORD_NUM (limit-up boards): post-listing prices and returns from a tracker —
  the Cockpit takes those from TradingView only, so `listing` stays None here.
  AFTER_ISSUE_PE 发行市盈率, INDUSTRY_PE_NEW 行业市盈率: valuation multiples, no ROW field.
  REVIEW_DATE (~3 months before 申购 on every Shanghai/Shenzhen row; looks like the listing-committee
  meeting day) is unverified, so dates.approved stays None. DEC_SUMFINA / NETSUMFINA mix units
  (亿元 on Shanghai/Shenzhen rows, 元 on Beijing rows) and are ignored.

ROW MAPPING  market China · cc CN · currency CNY · exchange SSE | SZSE | BJSE (the Beijing Stock
Exchange: written "BJSE" because "BSE" is Bombay in the same file and on TradingView) · board main |
star | chinext | sme (Beijing = the exchange for small and mid-sized companies; §5 has no board of its
own for it, and "sme" puts these rows under the tab's Hide SME/GEM toggle) · date_precision day.
status from the dates ladder (the feed has no status column): listing day <= today -> listed; lottery
result day <= today -> allotted; subscription day < today -> closed; == today -> open; > today ->
approved. status_native spells the stage in the market's words (待申购 / 申购中 / 待公布中签 / 待上市 /
已上市). tv_symbol = SSE:/SZSE:<code>; None for Beijing (TradingView carries no Beijing listings —
probed 2026-10-13; "BSE:<code>" would be a Bombay symbol). urls.tracker = the Eastmoney
detail page (pattern verified for a Shenzhen and a Beijing code); urls.official None.
deal_size_usd / size_bucket are left to build_ipo.
WINDOW  rows whose subscription day or listing day falls within today −120 … +60 days. Page 2 is
fetched only while page 1 still reaches into the window (plus a 30-day listing lag). Malformed
records are skipped and counted in STATS, never raised.

Run:  python3 pipeline/ipo_src_cn.py [--offline] [--data-dir DIR] [-v]   (2 requests live, 0 when a
raw copy younger than 6 h exists; --offline serves the newest copies under <data>/ipo/raw/eastmoney/).
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
import sys

import ipo_common as ic

SOURCE = {
    "id": "eastmoney",
    "name": "Eastmoney data centre — A-share IPO subscriptions (新股申购)",
    "url": "https://data.eastmoney.com/xg/xg/default.html",
    "kind": "tracker",
    "markets": ["China"],
}

API_URL = ("https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPTA_APP_IPOAPPLY&columns=ALL"
           "&pageSize=50&pageNumber={page}&sortColumns=APPLY_DATE&sortTypes=-1&source=WEB&client=WEB")
REFERER = "https://data.eastmoney.com/xg/xg/default.html"
DETAIL_URL = "https://data.eastmoney.com/xg/xg/detail/{code}.html"
HEADERS = {"Referer": REFERER, "Accept": "application/json, text/plain, */*"}

MAX_PAGES = 2
TTL_H = 6                      # a raw copy younger than this is reused (one pull per night, spec §9)
WINDOW_BACK_DAYS = 120
WINDOW_FWD_DAYS = 60
LIST_LAG_DAYS = 30             # listing follows the subscription day by 8-19 days on the live rows
MARKET, CC, CCY = "China", "CN", "CNY"
DEMAND_SOURCE = "Eastmoney"
WAN, YI = 1e4, 1e8             # 万 (ISSUE_NUM is in 万股) · 亿 (raise is in 亿元)

STATS: dict = {}               # counters of the last parse / fetch (printed by __main__)

STATUS_NATIVE = {
    "approved": "待申购 — online subscription scheduled",
    "open": "申购中 — online subscription day",
    "closed": "待公布中签 — subscription closed, lottery result pending",
    "allotted": "待上市 — lottery result published, awaiting listing",
    "listed": "已上市 — listed",
}

# CSRC 2012 industry classes (上市公司行业分类指引, two-digit 大类) -> (Chinese name, English label, sector)
_CS, _CD, _EN, _FI, _HC, _IN, _IT, _MA, _RE, _UT, _CO = (
    "Consumer Staples", "Consumer Discretionary", "Energy", "Financials", "Health Care", "Industrials",
    "Information Technology", "Materials", "Real Estate", "Utilities", "Communication Services")
CSRC_INDUSTRY = {
    "01": ("农业", "Agriculture", _CS), "02": ("林业", "Forestry", _CS),
    "03": ("畜牧业", "Animal husbandry", _CS), "04": ("渔业", "Fishery", _CS),
    "05": ("农、林、牧、渔服务业", "Agricultural services", _CS),
    "06": ("煤炭开采和洗选业", "Coal mining", _EN), "07": ("石油和天然气开采业", "Oil & gas extraction", _EN),
    "08": ("黑色金属矿采选业", "Ferrous metal mining", _MA),
    "09": ("有色金属矿采选业", "Non-ferrous metal mining", _MA),
    "10": ("非金属矿采选业", "Non-metal mining", _MA), "11": ("开采辅助活动", "Mining support services", _EN),
    "12": ("其他采矿业", "Other mining", _MA),
    "13": ("农副食品加工业", "Agricultural food processing", _CS), "14": ("食品制造业", "Food manufacturing", _CS),
    "15": ("酒、饮料和精制茶制造业", "Beverages, liquor & tea", _CS), "16": ("烟草制品业", "Tobacco", _CS),
    "17": ("纺织业", "Textiles", _CD), "18": ("纺织服装、服饰业", "Apparel", _CD),
    "19": ("皮革、毛皮、羽毛及其制品和制鞋业", "Leather & footwear", _CD),
    "20": ("木材加工和木、竹、藤、棕、草制品业", "Wood products", _MA), "21": ("家具制造业", "Furniture", _CD),
    "22": ("造纸和纸制品业", "Paper & paper products", _MA),
    "23": ("印刷和记录媒介复制业", "Printing", _IN),
    "24": ("文教、工美、体育和娱乐用品制造业", "Stationery, sports & leisure goods", _CD),
    "25": ("石油加工、炼焦和核燃料加工业", "Petroleum refining & coking", _EN),
    "26": ("化学原料和化学制品制造业", "Chemicals", _MA), "27": ("医药制造业", "Pharmaceuticals", _HC),
    "28": ("化学纤维制造业", "Chemical fibres", _MA), "29": ("橡胶和塑料制品业", "Rubber & plastic products", _MA),
    "30": ("非金属矿物制品业", "Non-metallic mineral products", _MA),
    "31": ("黑色金属冶炼和压延加工业", "Steel smelting & rolling", _MA),
    "32": ("有色金属冶炼和压延加工业", "Non-ferrous metal smelting & rolling", _MA),
    "33": ("金属制品业", "Metal products", _IN), "34": ("通用设备制造业", "General-purpose machinery", _IN),
    "35": ("专用设备制造业", "Special-purpose machinery", _IN), "36": ("汽车制造业", "Automobiles & parts", _CD),
    "37": ("铁路、船舶、航空航天和其他运输设备制造业", "Rail, ship & aerospace equipment", _IN),
    "38": ("电气机械和器材制造业", "Electrical machinery & equipment", _IN),
    "39": ("计算机、通信和其他电子设备制造业", "Computers, communications & electronic equipment", _IT),
    "40": ("仪器仪表制造业", "Instruments & meters", _IT), "41": ("其他制造业", "Other manufacturing", _IN),
    "42": ("废弃资源综合利用业", "Waste recycling", _IN),
    "43": ("金属制品、机械和设备修理业", "Machinery repair", _IN),
    "44": ("电力、热力生产和供应业", "Electricity & heat supply", _UT),
    "45": ("燃气生产和供应业", "Gas supply", _UT), "46": ("水的生产和供应业", "Water supply", _UT),
    "47": ("房屋建筑业", "Building construction", _IN), "48": ("土木工程建筑业", "Civil engineering", _IN),
    "49": ("建筑安装业", "Construction installation", _IN),
    "50": ("建筑装饰和其他建筑业", "Building decoration", _IN),
    "51": ("批发业", "Wholesale", _CD), "52": ("零售业", "Retail", _CD),
    "53": ("铁路运输业", "Rail transport", _IN), "54": ("道路运输业", "Road transport", _IN),
    "55": ("水上运输业", "Water transport", _IN), "56": ("航空运输业", "Air transport", _IN),
    "57": ("管道运输业", "Pipeline transport", _IN),
    "58": ("装卸搬运和运输代理业", "Cargo handling & freight forwarding", _IN),
    "59": ("仓储业", "Warehousing", _IN), "60": ("邮政业", "Postal & courier", _IN),
    "61": ("住宿业", "Hotels", _CD), "62": ("餐饮业", "Restaurants", _CD),
    "63": ("电信、广播电视和卫星传输服务", "Telecom, broadcast & satellite services", _CO),
    "64": ("互联网和相关服务", "Internet services", _CO),
    "65": ("软件和信息技术服务业", "Software & IT services", _IT),
    "66": ("货币金融服务", "Banking", _FI), "67": ("资本市场服务", "Capital markets", _FI),
    "68": ("保险业", "Insurance", _FI), "69": ("其他金融业", "Other financials", _FI),
    "70": ("房地产业", "Real estate", _RE),
    "71": ("租赁业", "Leasing", _IN), "72": ("商务服务业", "Business services", _IN),
    "73": ("研究和试验发展", "Research & development services", _IN),
    "74": ("专业技术服务业", "Professional technical services", _IN),
    "75": ("科技推广和应用服务业", "Technology application services", _IN),
    "76": ("水利管理业", "Water conservancy", _IN), "77": ("生态保护和环境治理业", "Environmental services", _IN),
    "78": ("公共设施管理业", "Public facilities management", _IN),
    "79": ("居民服务业", "Household services", _CD),
    "80": ("机动车、电子产品和日用产品修理业", "Consumer repair services", _CD),
    "81": ("其他服务业", "Other services", _CD), "82": ("教育", "Education", _CD),
    "83": ("卫生", "Health services", _HC), "84": ("社会工作", "Social work", _HC),
    "85": ("新闻和出版业", "News & publishing", _CO),
    "86": ("广播、电视、电影和影视录音制作业", "Broadcasting, film & TV production", _CO),
    "87": ("文化艺术业", "Culture & arts", _CO), "88": ("体育", "Sports", _CD), "89": ("娱乐业", "Entertainment", _CD),
    "90": ("综合", "Conglomerates", "Other"),
}
_CSRC_BY_NAME = {zh: (code, en, sec) for code, (zh, en, sec) in CSRC_INDUSTRY.items()}

# Ordered keyword rules for 主营业务 / an unknown industry name: FIRST match wins. Order matters —
# specific end-markets (health, chips, cars) before generic nouns (设备 equipment, 材料 materials).
# Only the FIRST clause of the text is read (sector_from_text): later clauses list the customers'
# industries ("…广泛用于新能源、医药…") and would mis-file the company.
_TEXT_RULES = tuple((sec, re.compile(pat)) for sec, pat in (
    (_HC, r"医药|制药|药品|药物|原料药|疫苗|医疗|医用|手术|诊断试剂|体外诊断|放射治疗|放疗|康复|基因|临床|医院"),
    (_IT, r"集成电路|芯片|半导体|软件|光连接|光通信|光模块|光纤|通信|宽带|服务器|云计算|大数据|人工智能|信息技术|"
          r"物联网|晶圆|DRAM|SSD|存储|闪存|激光"),
    (_CD, r"汽车|新能源车|摩托车|电动车|自行车|电驱动"),
    (_FI, r"银行|证券|保险|期货|信托"),
    (_RE, r"房地产|物业管理"),
    (_UT, r"发电(?!机|设备)|电力供应|供热|燃气|水务|自来水|光伏电站"),
    (_EN, r"石油|天然气|煤炭|油气"),
    (_CS, r"乳制品|食品(?!包装|容器|添加剂|级|机械|设备)|饮料|白酒|啤酒|调味|粮油|肉制品|饲料|种子|养殖|化妆品|日化"),
    (_CD, r"电商|自有品牌|家电|家用|净水|家具|服装|服饰|面料|纺织|鞋|玩具|零售|餐饮|酒店|旅游|教育"),
    (_IN, r"设备|装备|机械|机器人|生产线|机床|刺绣机|砂磨机|真空泵|压力容器|模具|热流道|轧辊|锻件|轴承|阀门|"
          r"刀具|电机|电气|电连接|线缆|电缆|线束|自动化|储能|电池|航空|船舶|轨道交通|物流|运输"),
    (_MA, r"材料|合金|涂料|颜料|中间体|香料|香精|钛|镍|锂|钴|稀土|耐火|选矿|己内酯|热熔胶|塑料|树脂|薄膜|电工膜|"
          r"化工|化学品|钢|铝|铜|矿|造纸|纸制|包装"),
    (_IT, r"电子|电容|传感器|光电|显示|电路板|数码|仪器|仪表"),
    (_CO, r"传媒|游戏|广告|影视|出版|互联网"),
))
_CLAUSE_SPLIT = re.compile(r"[,，。;；]")

_CODE_RE = re.compile(r"^\d{6}$")
_DAY_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
BEIJING_EXCH = "BJSE"         # never "BSE": that is Bombay in ipo_common.EXCH_CC and on TradingView
BEIJING_BOARD = "sme"         # §5 board enum; shown as an SME venue and hidden by the Hide SME/GEM toggle
_SUFFIX_EXCH = {"SH": "SSE", "SS": "SSE", "SZ": "SZSE", "BJ": BEIJING_EXCH}
_TEXT_EXCH = (("上海", "SSE"), ("上交所", "SSE"), ("科创板", "SSE"), ("沪市", "SSE"),
              ("深圳", "SZSE"), ("深交所", "SZSE"), ("创业板", "SZSE"), ("深市", "SZSE"),
              ("北京", BEIJING_EXCH), ("北交所", BEIJING_EXCH))
_TEXT_BOARD = (("科创板", "star"), ("创业板", "chinext"), ("北交所", BEIJING_BOARD), ("北京", BEIJING_BOARD),
               ("主板", "main"))


# --------------------------------------------------------------------------- small cleaners
def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _bump(key: str, n: int = 1):
    STATS[key] = STATS.get(key, 0) + n


def _note_error(label: str, rec, e):
    errs = STATS.setdefault("errors", [])
    if len(errs) < 10:
        code = rec.get("SECUCODE") or rec.get("SECURITY_CODE") if isinstance(rec, dict) else None
        errs.append(f"{label}: {e} :: {code!r}")


def clean_num(v) -> float | None:
    """A finite float from the feed's number or numeric string ('1,234.5', '12.01', ' 500 '), else None.
    Blanks, '-', booleans, NaN and infinities are None — never an exception."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        f = float(v)
    else:
        f = ic.num(_s(v))
        if f is None:
            return None
    return f if math.isfinite(f) else None


def pos_num(v) -> float | None:
    """clean_num, but zero and negatives are 'unknown' (the feed writes 0 for a price not set yet)."""
    f = clean_num(v)
    return f if f is not None and f > 0 else None


def day(v) -> str | None:
    """'2026-10-19 00:00:00' -> '2026-10-19'; anything unparseable -> None."""
    s = _s(v)
    if not s:
        return None
    m = _DAY_RE.match(s)
    if m:
        try:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            return None
    return ic.date(s)


def _shift(day_iso: str, days: int) -> str:
    return (dt.date.fromisoformat(day_iso) + dt.timedelta(days=days)).isoformat()


def window(today: str) -> tuple[str, str]:
    """(first day, last day) of the keep-window around today, both inclusive."""
    return _shift(today, -WINDOW_BACK_DAYS), _shift(today, WINDOW_FWD_DAYS)


def in_window(days, today: str) -> bool:
    lo, hi = window(today)
    return any(d is not None and lo <= d <= hi for d in days)


# --------------------------------------------------------------------------- classification
def security_code(rec: dict) -> str | None:
    """Six-digit code from SECURITY_CODE (zero-padded if the feed ever sends a number) or SECUCODE."""
    raw = rec.get("SECURITY_CODE")
    if isinstance(raw, bool):
        raw = None
    if isinstance(raw, (int, float)) and float(raw).is_integer():
        raw = str(int(raw)).zfill(6)
    code = _s(raw)
    if not _CODE_RE.match(code):
        code = _s(rec.get("SECUCODE")).split(".")[0]
    return code if _CODE_RE.match(code) else None


def exchange_board(code, secucode=None, market_text=None) -> tuple[str | None, str | None]:
    """(exchange, board) for an A-share code. Prefix first; the SECUCODE suffix / board text only for
    a prefix this table does not know. (None, None) when nothing identifies the exchange."""
    c = _s(code)
    if _CODE_RE.match(c):
        p3, p2, p1 = c[:3], c[:2], c[:1]
        if p3 in ("688", "689"):
            return "SSE", "star"
        if p2 == "60":
            return "SSE", "main"
        if p3 in ("300", "301", "302"):
            return "SZSE", "chinext"
        if p3 in ("000", "001", "002", "003", "004"):
            return "SZSE", "main"
        if p1 in ("8", "4") or p2 == "92":
            return BEIJING_EXCH, BEIJING_BOARD
    text = _s(market_text)
    suffix = _s(secucode).rsplit(".", 1)[-1].upper() if "." in _s(secucode) else ""
    exch = _SUFFIX_EXCH.get(suffix) or next((e for k, e in _TEXT_EXCH if k in text), None)
    if exch is None:
        return None, None
    board = next((b for k, b in _TEXT_BOARD if k in text), None)
    if board is None:
        board = BEIJING_BOARD if exch == BEIJING_EXCH else "main"
    return exch, board


def sector_from_text(text) -> str:
    """GICS-11 sector guessed from Chinese business text: the ordered _TEXT_RULES on the FIRST clause
    only; 'Other' when no rule fires. A keyword heuristic for rows without a CSRC class — plausible,
    not authoritative (agreement with the CSRC-derived sector is measured in the tests)."""
    t = _s(text)
    if not t:
        return "Other"
    head = next((c for c in _CLAUSE_SPLIT.split(t) if c.strip()), "")
    for sector, rx in _TEXT_RULES:
        if rx.search(head):
            return sector
    return "Other"


def sector_industry(rec: dict) -> tuple[str, str | None]:
    """(sector, industry label). CSRC code -> table; else the CSRC name -> table; else keyword rules on
    the industry name, then on 主营业务. industry is the English CSRC label, or the raw name when the
    class is not in the table, or None when the feed has no industry for the row."""
    code = _s(rec.get("INDUSTRY_CODE"))
    if code.isdigit():
        code = code.zfill(2)[-2:]
    name = _s(rec.get("INDUSTRY_NAME"))
    business = _s(rec.get("MAIN_BUSINESS"))
    hit = CSRC_INDUSTRY.get(code)
    if hit is None and name in _CSRC_BY_NAME:
        _, en, sec = _CSRC_BY_NAME[name]
        hit = (name, en, sec)
    if hit is not None:
        _, en, sec = hit
        if code == "73" or hit[0] == "研究和试验发展":          # R&D services: CROs are Health Care
            if sector_from_text(business) == _HC:
                sec = _HC
        return sec, en
    if name:
        sec = sector_from_text(name)
        if sec == "Other":
            sec = ic.gics(name)                                   # an English label, should one appear
        if sec == "Other":
            sec = sector_from_text(business)
        return sec, name
    return sector_from_text(business), None


def demand_of(rec: dict) -> dict | None:
    """ROW.demand from the lottery rate and the two subscription multiples; None before any is known."""
    lottery = pos_num(rec.get("ONLINE_ISSUE_LWR"))
    public_x = pos_num(rec.get("ONLINE_ES_MULTIPLE"))
    inst_x = (pos_num(rec.get("INITIAL_MULTIPLE")) or pos_num(rec.get("OFFLINE_VAS_MULTIPLE"))
              or pos_num(rec.get("OFFFLINE_INITIAL_MULTIPLE_BJ")) or pos_num(rec.get("OFFFLINE_INITIAL_MULTIPLE")))
    if lottery is None and public_x is None and inst_x is None:
        return None
    return {"oversub_x": None, "one_lot_success_pct": None,
            "inst_competition_x": round(inst_x, 2) if inst_x is not None else None,
            "public_competition_x": round(public_x, 2) if public_x is not None else None,
            "lockup_commit_pct": None,
            "lottery_rate_pct": round(lottery, 6) if lottery is not None else None,
            "source": DEMAND_SOURCE}


def status_of(dates: dict, today: str) -> str:
    """Canonical status from the dates ladder (ipo_common.status_from_dates): listed / allotted /
    closed / open / approved. A row with dates always gets one; 'approved' is the floor."""
    return ic.status_from_dates(dates, today) or "approved"


def _lead_managers(v) -> list[str]:
    out = []
    for part in re.split(r"[,，;；、]", _s(v)):
        part = part.strip()
        if part and part not in out:
            out.append(part)
    return out


def _name(rec: dict) -> str:
    name = _s(rec.get("SECURITY_NAME_ABBR"))
    if name:
        return name
    name = _s(rec.get("SECURITY_NAME"))
    # listing-day "N…" / first-five-days "C…" prefix on a CJK name (only reached without an ABBR)
    if len(name) > 2 and name[0] in "NC" and "一" <= name[1] <= "鿿":
        name = name[1:]
    return name


# --------------------------------------------------------------------------- record -> ROW
def record_to_row(rec: dict, today: str, cny_per_usd=None) -> dict | None:
    """One feed record -> §5 ROW, or None when it cannot be used (reason counted in STATS). Applies no
    window — parse_records() does. Raises nothing for bad values; they become None."""
    if not isinstance(rec, dict):
        _bump("skipped_not_a_record")
        return None
    code = security_code(rec)
    if code is None:
        _bump("skipped_bad_code")
        _note_error("bad code", rec, "no six-digit SECURITY_CODE")
        return None
    name = _name(rec)
    if not name:
        _bump("skipped_no_name")
        return None
    market_text = " ".join(_s(rec.get(k)) for k in ("MARKET", "MARKET_TYPE_NEW", "TRADE_MARKET"))
    exchange, board = exchange_board(code, rec.get("SECUCODE"), market_text)
    if exchange is None:
        _bump("skipped_unknown_exchange")
        _note_error("unknown exchange", rec, f"prefix {code[:3]}")
        return None
    apply_day, list_day = day(rec.get("APPLY_DATE")), day(rec.get("LISTING_DATE"))
    if apply_day is None and list_day is None:
        _bump("skipped_no_dates")
        return None
    allot_day = day(rec.get("BALLOT_NUM_DATE")) or day(rec.get("RESULT_NOTICE_DATE"))
    if allot_day and apply_day and allot_day < apply_day:      # a lottery cannot precede the subscription
        allot_day = None
    dates = {"open": apply_day, "close": apply_day, "allot": allot_day, "list": list_day}
    status = status_of(dates, today)

    price = pos_num(rec.get("ISSUE_PRICE"))
    shares_wan = pos_num(rec.get("ISSUE_NUM")) or pos_num(rec.get("TOTAL_ISSUE_NUM"))
    shares = int(round(shares_wan * WAN)) if shares_wan is not None else None
    raise_yi = pos_num(rec.get("TOTAL_RAISE_FUNDS"))
    native = STATUS_NATIVE[status]
    if raise_yi is not None and price is not None:
        deal = round(raise_yi * YI, 2)
    elif price is not None and shares is not None:
        deal = round(price * shares, 2)
    else:
        planned = pos_num(rec.get("PREDICT_RAISE_FUNDS")) if price is None else None
        deal = round(planned * YI, 2) if planned is not None else None
        if price is None:
            native += " · price not set" + (" · size = planned raise" if deal is not None else "")

    lot = pos_num(rec.get("EACHBALLOT_SHARES")) or pos_num(rec.get("ONLINE_APPLY_LOWER"))
    lot = int(round(lot)) if lot is not None else None
    total_shares = pos_num(rec.get("TOTAL_SHARES"))
    mcap_usd = None
    if price is not None and total_shares is not None and cny_per_usd and (shares is None or total_shares >= shares):
        mcap_usd = round(price * total_shares / float(cny_per_usd), 0)

    sector, industry = sector_industry(rec)
    row = ic.new_row(
        id=f"cn:{code}", name=name, ticker=code,
        tv_symbol=ic.tv_symbol(exchange, code) if exchange in ("SSE", "SZSE") else None,
        market=MARKET, cc=CC, exchange=exchange, board=board, sector=sector, industry=industry,
        status=status, status_native=native, date_precision="day", dates=dates,
        currency=CCY, price_lo=price, price_hi=price, issue_price=price,
        shares_offered=shares, shares_incl_shoe=False, deal_size_lc=deal, mcap_usd=mcap_usd,
        lot_size=lot, lot_cost_lc=round(lot * price, 2) if lot is not None and price is not None else None,
        demand=demand_of(rec), is_spac=False, is_reit=False,
        lead_managers=_lead_managers(rec.get("UNDERWRITER_ORG")),
        urls={"official": None, "tracker": DETAIL_URL.format(code=code)}, sources=[SOURCE["id"]],
    )
    row["next_event"] = ic.next_event(row, today)
    return row


# --------------------------------------------------------------------------- pure parsers
def parse_page(data) -> tuple[list[dict], dict]:
    """One API reply (JSON text, bytes or the parsed object) -> (records, meta). meta = {"ok", "pages",
    "count", "code", "message"}; ok is False for bad JSON, success=false or a missing data list."""
    meta = {"ok": False, "pages": None, "count": None, "code": None, "message": None}
    if isinstance(data, (bytes, bytearray)):
        data = data.decode("utf-8-sig", "replace")
    if isinstance(data, str):
        try:
            data = json.loads(data.lstrip("﻿").strip() or "null")
        except ValueError:
            meta["message"] = "not JSON"
            return [], meta
    if not isinstance(data, dict):
        meta["message"] = "not a JSON object"
        return [], meta
    meta["code"], meta["message"] = data.get("code"), data.get("message")
    result = data.get("result")
    if not isinstance(result, dict) or not isinstance(result.get("data"), list):
        return [], meta
    meta["pages"], meta["count"] = result.get("pages"), result.get("count")
    meta["ok"] = data.get("success") is not False
    return [r for r in result["data"] if isinstance(r, dict)], meta


def parse_records(records, today, cny_per_usd=None) -> list[dict]:
    """Feed records -> window-filtered, de-duplicated §5 ROWs. Never raises on a malformed record:
    it is skipped and counted (STATS skipped_* / malformed / out_of_window / duplicates)."""
    today = ic.today_str(today)
    rows, seen = [], set()
    for rec in records or []:
        _bump("records")
        try:
            row = record_to_row(rec, today, cny_per_usd)
        except Exception as e:                                  # noqa: BLE001 — one bad record never sinks the page
            _bump("malformed")
            _note_error("malformed", rec, f"{type(e).__name__}: {e}")
            continue
        if row is None:
            continue
        if not in_window((row["dates"]["open"], row["dates"]["list"]), today):
            _bump("out_of_window")
            continue
        if row["id"] in seen:
            _bump("duplicates")
            continue
        problems = ic.validate_row(row)
        if problems:
            _bump("skipped_invalid")
            _note_error("invalid", rec, "; ".join(problems[:3]))
            continue
        seen.add(row["id"])
        rows.append(row)
    STATS["rows"] = len(rows)
    by = {}
    for r in rows:
        by[r["status"]] = by.get(r["status"], 0) + 1
    STATS["by_status"] = by
    return rows


def parse_ipoapply(data, today, cny_per_usd=None) -> list[dict]:
    """Convenience: one API reply (text / bytes / object) -> ROWs (parse_page + parse_records)."""
    records, _ = parse_page(data)
    return parse_records(records, today, cny_per_usd)


def oldest_apply_day(records) -> str | None:
    days = [d for d in (day(r.get("APPLY_DATE")) for r in records or [] if isinstance(r, dict)) if d]
    return min(days) if days else None


def needs_next_page(records, today: str) -> bool:
    """True while the page's oldest subscription day is still inside the window (+ listing lag)."""
    oldest = oldest_apply_day(records)
    return oldest is None or oldest >= _shift(window(today)[0], -LIST_LAG_DAYS)


# --------------------------------------------------------------------------- I/O
def _get_page(http, page: int) -> tuple[list[dict], dict]:
    resp = http.get(API_URL.format(page=page), headers=HEADERS,
                    cache=(SOURCE["id"], f"ipoapply_p{page}", "json"), ttl_h=TTL_H)
    if not resp.ok:
        return [], {"ok": False, "message": f"HTTP {resp.status}", "pages": None, "count": None, "code": None}
    return parse_page(resp.text)


def fetch(http, today) -> list[dict]:
    """Spec §7 contract. Page 1 is required (IpoFetchError -> the source fails, the previous snapshot is
    kept); page 2 is best-effort. A reply whose every record is unusable also fails the source rather
    than replacing a good snapshot with nothing."""
    STATS.clear()
    today = ic.today_str(today)
    records, meta = _get_page(http, 1)
    if not meta["ok"] or not records:
        raise ic.IpoFetchError(f"eastmoney RPTA_APP_IPOAPPLY page 1 unusable: {meta.get('message')!r} "
                               f"(code {meta.get('code')})")
    STATS["pages_fetched"] = 1
    STATS["feed_count"] = meta.get("count")
    pages_total = clean_num(meta.get("pages")) or 1
    page = 1
    while page < MAX_PAGES and page < pages_total and needs_next_page(records, today):
        page += 1
        try:
            more, m2 = _get_page(http, page)
        except ic.IpoFetchError as e:
            STATS[f"page{page}_error"] = f"transport: {e}"[:160]
            break
        if not m2["ok"]:
            STATS[f"page{page}_error"] = str(m2.get("message"))[:160]
            break
        records += more
        STATS["pages_fetched"] = page
    if page >= MAX_PAGES and page < pages_total and needs_next_page(records, today):
        STATS["window_truncated"] = True         # >100 deals inside the window: older ones are missing
    try:
        fx = ic.fx_per_usd(CCY)
    except Exception:                                           # noqa: BLE001 — FX is optional here
        fx = None
    rows = parse_records(records, today, fx)
    if not rows and STATS.get("records") and not STATS.get("out_of_window"):
        raise ic.IpoFetchError(f"eastmoney: 0 of {STATS['records']} records usable — column names changed? "
                               f"{STATS.get('errors', [])[:2]}")
    return rows


if __name__ == "__main__":
    offline = "--offline" in sys.argv
    if "--data-dir" in sys.argv:
        ic.set_data_dir(sys.argv[sys.argv.index("--data-dir") + 1])
    client = ic.Http(offline=offline, verbose="-v" in sys.argv)
    out = fetch(client, ic.today_str())
    print(f"{SOURCE['id']}: {len(out)} rows, {client.n_requests} requests; "
          f"stats={json.dumps(STATS, ensure_ascii=False)}")
    if out:
        sample = next((r for r in out if r["status"] == "listed" and r.get("demand") and r.get("mcap_usd")), out[0])
        print(json.dumps(sample, ensure_ascii=False, indent=1))
