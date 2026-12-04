#!/usr/bin/env python3
"""build_earnings_dd.py — Competitor Analysis ▸ EARNINGS sub-tab data (2026-11-11, EARNINGS_DD_STATE.md).

Research lanes (cockpit-researcher agents, briefs state/briefs/edd-E<nn>.md, shared schema state/briefs/edd-schema.md)
write one JSON array per lane to state/edd/out/E<nn>.json (waves) or R<YYYYMMDD>-<n>.json (refreshes after a report).
This script validates every deep dive, merges the lanes (per symbol EVERY quarter is kept, key = q.end; for the same
quarter the newest as_of wins and a later file wins a tie) and joins OUR numbers to each quarter:

  web/data/edd/co/<SYM>.json   {"s", "name", "as_of", "grp", "quarters": [newest first: the lane object + "tv"]}
  web/data/edd/index.json      {"as_of", "season": [one slim row per covered company], "upcoming": [...], "reads": [...],
                                "rxl": {reaction rows (+ quality ranks q) for uncovered names}, "uni": [research universe],
                                "due": {sym: {report, fp}} queued names, "n", ...}

The "tv" block per quarter is never read from the research text:
  fin  web/data/fin/<shard>.json (TradingView statements): the last 12 quarters of rev, gp, ni, eps, fcf, capex, ebitda,
       debt (OLDEST → NEWEST, labels ql/qf), gross/net/FCF margins, revenue YoY, an implied share count (ni ÷ eps when
       both are sane) and its YoY, TTM FCF ÷ TTM NI; Street surprise (est.rev_surp / eps_surp, rev_lq / eps_lq) ONLY when
       the shard's latest quarter end equals the deep dive's q.end.
  hl   per headline figure: TradingView's value for revenue / GAAP EPS when the quarter matches, and whether it agrees.
  rx   market reaction from data/earnings_ledger.parquet (reaction date, session) + data/ohlcv.parquet (read one row
       group at a time with a symbol + date filter — never whole): day-1, gap, 5-day, since report, volume × 20-day
       average, the typical |day-1| over the previous ≤ 12 reported events, SPY's day-1 the same day.
  q    web/data/valuation.json (fetch_valuation.py): accruals = 100 × (NI − OCF) / assets (positive = more accrual,
       the bad direction); dso / dio = receivable / inventory days; capex_int = capex / revenue %; debt_raised_pct =
       100 × (debt now − debt 4 quarters ago) / market cap. Every *_p is a within-sector × market percentile where
       100 = MOST ATTRACTIVE (low DSO = high dso_p). req_cagr = the per-year growth the price requires over seven
       years (◆ Capital "Req g", reverse DCF, descriptive only); req_g0 = where that fade schedule starts; hurdle =
       req_cagr − the company's own trailing revenue CAGR (hurdle_basis 5y / 3y / TTM).
  flags computed red-flag tests shown beside the researched ones: cash_vs_profit (profitable and TTM FCF/NI < 0.5 → a,
       < 0 → r), dilution (implied shares YoY > 5% → a, > 15% → r), receivables / inventory (DSO / DIO in the worst
       10% of its sector, i.e. dso_p / dio_p ≤ 10 → a).

Usage: build_earnings_dd.py            validate + merge + write
       build_earnings_dd.py --check    validate only, one line per object + a summary; exit 1 on any error
       build_earnings_dd.py -v         print every warning (word caps, missing flag ids …)
       build_earnings_dd.py --fixture  also read state/edd/fixture/*.json (UI development only; never in out/)
       build_earnings_dd.py --due [--today YYYY-MM-DD] [--force SYM,SYM]
                                       names in (Product Lab universe ∪ covered) that reported in the last 21 days with
                                       no deep dive for that period end (or one written before the report) →
                                       state/edd/due.json: lanes of ≤ 4 grouped by theme + the agent prompt per lane.
Errors: a FATAL error (no symbol / name / quarter end, banned host, < 4 sources, bad as_of) skips the whole object.
Item errors (a bad enum or number in one list entry, a src id that is not in sources) fail --check; the build drops
that entry (or nulls that field / src) and keeps the rest. Price-target / rating language drops the list entry that
carries it (or blanks a top-level field) with a warning. Never reads web/data/book.json or data/book_lens.json.
No network. Peak RAM ≈ one ohlcv row group.
"""
import argparse, datetime, glob, json, math, os, re, statistics, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "state", "edd", "out")
FIX_DIR = os.path.join(ROOT, "state", "edd", "fixture")
WEB = os.path.join(ROOT, "web", "data", "edd")
FIN_DIR = os.path.join(ROOT, "web", "data", "fin")
VAL = os.path.join(ROOT, "web", "data", "valuation.json")
CV_INDEX = os.path.join(ROOT, "web", "data", "cv", "index.json")
PLAB_INDEX = os.path.join(ROOT, "web", "data", "plab", "index.json")
PLAB_LANES = os.path.join(ROOT, "state", "plab", "lanes.json")
LEDGER = os.path.join(ROOT, "data", "earnings_ledger.parquet")
OHLCV = os.path.join(ROOT, "data", "ohlcv.parquet")
BENCH = os.path.join(ROOT, "data", "benchmarks.parquet")
DUE_JSON = os.path.join(ROOT, "state", "edd", "due.json")
BRIEF_SCHEMA = "state/briefs/edd-schema.md"
BRIEF_REFRESH = "state/briefs/edd-refresh.md"
UNIVERSE_JSON = os.path.join(ROOT, "state", "edd", "universe.json")
DUE_DIR = os.path.join(ROOT, "state", "edd", "due")

N_Q = 12                  # quarters of TradingView history per deep dive
TYP_N = 12                # previous reported events behind the "typical" move
END_SLACK = 10            # days between the ledger's period_end and the deep dive's q.end (52/53-week calendars)
DUE_DAYS = 35             # --due: reported within this many days (a quarter stays the latest for ~3 months)
FRESH_DAYS = 14           # --due: reports this recent go first
UPCOMING_DAYS = 30
LANE_SIZE, MAX_LANES = 4, 3   # 3 Opus lanes per run: 6 at once emptied the 5-hour window in ~30 min (2026-11-11)
# what a refresh lane gets of the previous deep dive (to grade old promises, guidance and KPIs against the new quarter)
PRIOR_KEYS = ["s", "name", "as_of", "q", "verdict", "headline", "kpis", "guidance", "targets", "milestones", "contracts",
              "backlog", "risks", "scenarios", "conf"]
PER_CO_SEARCH, PER_CO_FETCH = 4, 8
TOP_US = 50               # "S&P top-50": the 50 largest US listings by market cap (no index-membership field on file)

# E-lane groups (wave 1, EARNINGS_DD_STATE.md); refresh files inherit the group of the row they replace
LANE_GROUP = {"E01": "AI compute & CPUs", "E02": "Memory, storage & foundry", "E03": "AI data-centre hosts & servers",
              "E04": "Hyperscalers", "E05": "Networking & optics", "E06": "Software, devices & semicap"}
GROUP_ORDER = list(LANE_GROUP.values())
THEME_GROUP = {"ai_compute": "AI compute & CPUs", "hbm_memory": "Memory, storage & foundry", "foundry": "Memory, storage & foundry",
               "neocloud": "AI data-centre hosts & servers", "cooling": "AI data-centre hosts & servers",
               "power_grid": "AI data-centre hosts & servers", "optics_interconnect": "Networking & optics",
               "software_ai": "Software, devices & semicap", "wfe_litho": "Software, devices & semicap",
               "adv_packaging": "Software, devices & semicap"}

TOP_KEYS = ["s", "name", "as_of", "q", "verdict", "headline", "segments", "kpis", "guidance", "bridge", "targets",
            "milestones", "contracts", "backlog", "highlighted", "downplayed", "flags", "speakers", "said", "qa",
            "qa_stats", "topics", "language", "risks", "scenarios", "read_across", "links", "sources", "conf", "notes"]
LIST_KEYS = {"headline", "kpis", "targets", "milestones", "contracts", "highlighted", "downplayed", "flags", "speakers",
             "said", "qa", "topics", "risks", "read_across", "sources"}
FLAG_IDS = ["non_gaap_gap", "one_offs", "receivables", "inventory", "cash_vs_profit", "capex_funding", "dilution",
            "concentration", "kpi_changes", "guidance_change", "filing_changes", "qa_evasion"]
HML = {"h", "m", "l"}
ENUMS = {
    "verdict.grade": {"strong", "solid", "mixed", "weak", "poor"},
    "verdict.thesis": {"strengthened", "intact", "weakened", "broken"},
    "verdict.tone": {"confident", "upbeat", "steady", "cautious", "defensive"},
    "verdict.tone_shift": {"up", "same", "down"},
    "headline[].basis": {"GAAP", "non-GAAP", "KPI"},
    "headline[].vs_guide": {"beat", "inline", "miss", "none"},
    "kpis[].change": {"same", "new", "redefined", "dropped"},
    "guidance.items[].dir": {"raised", "held", "cut", "new", "withdrawn", "narrowed", "widened"},
    "guidance.record[].res": {"beat", "inline", "miss"},
    "targets[].status": {"hit", "ahead", "on_track", "at_risk", "slipped", "missed", "new", "dropped"},
    "milestones[].kind": {"capacity", "product", "contract", "financing", "regulatory", "customer", "other"},
    "milestones[].status": {"done", "next", "slipped"},
    "contracts[].status": {"signed", "expanded", "announced", "LOI", "terminated", "renewed"},
    "downplayed[].tell": {"dropped_metric", "redefined_metric", "non_gaap_gap", "recurring_one_off", "buried_footnote",
                          "evasive_answer", "guidance_style", "concentration", "working_capital", "cash_vs_profit",
                          "capex_funding", "dilution", "related_party", "accounting_change", "risk_factor_change",
                          "officer_change", "timing", "other"},
    "downplayed[].sev": HML,
    "flags[].id": set(FLAG_IDS),
    "flags[].r": {"g", "a", "r", "n"},
    "speakers[].side": {"mgmt", "analyst"},
    "said[].part": {"prepared", "qa", "release", "letter", "interview"},
    "said[].topic": {"demand", "supply", "pricing", "margin", "guidance", "capex", "competition", "customers", "contracts",
                     "financing", "roadmap", "risk", "capital_return", "other"},
    "said[].signal": {"bullish", "neutral", "cautious", "bearish"},
    "qa[].quality": {"direct", "partial", "deflected", "refused", "deferred"},
    "topics[].tone": {"pos", "mixed", "neg"},
    "language.hedging": {"lower", "same", "higher"},
    "risks[].kind": {"demand", "competition", "execution", "financing", "customer", "supply", "regulatory", "geo",
                     "technology", "accounting", "governance"},
    "risks[].sev": HML, "risks[].prob": HML, "risks[].trend": {"up", "same", "down"},
    "scenarios.cases[].case": {"best", "base", "worst"},
    "read_across[].dir": {"pos", "neg", "mixed"},
    "sources[].kind": {"release", "call", "filing", "deck", "letter", "press", "other"},
    "conf": HML,
}
NUMS = ["headline[].v", "headline[].yoy", "headline[].qoq", "headline[].guide_lo", "headline[].guide_hi",
        "segments.rows[].vals[]", "segments.rows[].op_margin", "kpis[].vals[].v", "kpis[].target.v",
        "guidance.items[].new_lo", "guidance.items[].new_hi", "guidance.items[].prior_lo", "guidance.items[].prior_hi",
        "guidance.record[].guide_mid", "guidance.record[].actual", "bridge.gaap", "bridge.adj", "bridge.items[].v",
        "contracts[].usd_m", "backlog.v", "backlog.prior", "backlog.yoy", "backlog.within_12m",
        "qa_stats.asked", "qa_stats.direct", "qa_stats.partial", "qa_stats.deflected", "qa_stats.refused",
        "topics[].prep", "topics[].qa", "scenarios.now.v", "scenarios.cases[].p", "scenarios.cases[].v"]
UNIT01 = ["backlog.within_12m", "topics[].prep", "topics[].qa", "scenarios.cases[].p"]
CAPS = {"verdict.one": 30, "verdict.thesis_why": 25, "verdict.tone_why": 20, "verdict.takeaways[]": 22,
        "verdict.stressed": 18, "verdict.avoided": 18, "verdict.watch[].what": 15, "verdict.watch[].why": 15,
        "headline[].note": 15, "segments.rows[].note": 12, "segments.note": 25, "kpis[].def": 20,
        "kpis[].target.label": 10, "kpis[].change_note": 20, "guidance.items[].note": 15, "guidance.style": 25,
        "guidance.style_change": 20, "guidance.gist": 30, "bridge.read": 30, "targets[].what": 18,
        "targets[].progress": 22, "milestones[].what": 16, "contracts[].what": 16, "contracts[].terms": 20,
        "backlog.concentration": 25, "backlog.read": 25, "highlighted[].what": 18, "highlighted[].why": 20,
        "downplayed[].what": 18, "downplayed[].evidence": 35, "flags[].note": 22, "said[].q": 35, "said[].why": 18,
        "qa[].ask": 25, "qa[].answer": 30, "qa[].dodged": 18, "qa_stats.note": 20, "language.note": 25,
        "risks[].what": 18, "risks[].evidence": 25, "risks[].mitigant": 18, "scenarios.cases[].margin": 12,
        "scenarios.cases[].story": 40, "scenarios.cases[].drivers[]": 14, "scenarios.cases[].signals[]": 14,
        "scenarios.anchor": 22, "read_across[].read": 22}
CAP_SLACK = 1.25          # warn only past cap × slack (a word or two over is not worth a line)

DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
URL = re.compile(r"^https?://[^\s\"'<>]+$")
BANNED_HOSTS = ("finance.yahoo.com", "seekingalpha.com", "fool.com", "marketbeat.com", "zacks.com", "investorplace.com",
                "benzinga.com", "gurufocus.com", "tipranks.com")
# House rule: no price targets, fair values or buy/sell language. Three words need context to avoid deleting ordinary
# operating English: "upgrade" (a network upgrade), "fair value" (ASC 820 fair-value losses) and credit-rating actions.
RATING = re.compile(r"\b(price[- ]targets?|target price|undervalued|overvalued|buy rating|sell rating|hold rating|strong buy|"
                    r"outperform|underperform|overweight|underweight|equal[- ]weight)\b", re.I)
UPDOWN = re.compile(r"\b(upgrade[sd]?|upgrading|downgrade[sd]?|downgrading)\b", re.I)
UPDOWN_CTX = re.compile(r"\b(analysts?|rating|rated|to (buy|sell|hold|neutral)|price target|the stock|its shares|the shares)\b", re.I)
CREDIT_CTX = re.compile(r"\b(credit|moody'?s|fitch|s&p global|bonds?|notes|debt|investment[- ]grade|issuer)\b", re.I)
# "fair value" is everywhere in filings (ASC 820: warrant fair value, fair-value losses, unrecognised fair value) and is
# only a house-rule breach when it values the STOCK: an estimate / target / per-share figure, or the price set against it.
FV_STOCK = re.compile(r"fair[- ]value (estimate|target|range|upside|discount|per share|of (about |roughly |around |~)?\$?[\d.,]+ ?(a|per) share)|"
                      r"(trades?|trading|priced|stock|shares) (is |are )?(well |far |slightly )?(below|above|under) (its |our |the )?fair[- ]value|"
                      r"(upside|discount|premium) to (our |its |the )?fair[- ]value|\b(our|analysts?'?|street|consensus) fair[- ]value", re.I)


def _s(x):
    return x if isinstance(x, str) else ""


def _lst(x):
    return x if isinstance(x, list) else []


def _dct(x):
    return x if isinstance(x, dict) else {}


def isnum(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _date(x):
    try:
        return datetime.date.fromisoformat(_s(x)[:10])
    except ValueError:
        return None


def rating_hit(s):
    """True when a string carries price-target / fair-value / rating language (see RATING above)."""
    if not isinstance(s, str) or not s:
        return False
    if RATING.search(s):
        return True
    if FV_STOCK.search(s):
        return True
    return bool(UPDOWN.search(s) and UPDOWN_CTX.search(s) and not CREDIT_CTX.search(s))


def host_of(u):
    m = re.match(r"^https?://([^/:?#]+)", _s(u), re.I)
    return m.group(1).lower() if m else ""


def banned_url(u):
    h = host_of(u)
    return bool(h) and any(h == b or h.endswith("." + b) for b in BANNED_HOSTS)


def fnv1a(s):
    h = 0x811C9DC5
    for b in s.encode("utf-8"):
        h ^= b
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h


def shard_of(sym):
    """= pipeline/fetch_financials.shard_of = web/company_product.js plabShard (256 shards)."""
    return f"{fnv1a(sym) & 0xFF:02x}"


def clean(x):
    """JSON-safe: NaN / inf → None, numpy scalars → Python, round floats to 4 dp."""
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    if isinstance(x, bool) or x is None or isinstance(x, (int, str)):
        return x
    try:
        f = float(x)
    except (TypeError, ValueError):
        return str(x)
    if not math.isfinite(f):
        return None
    if f == int(f) and abs(f) < 1e15 and not isinstance(x, float):
        return int(f)
    return round(f, 4)


def write_json(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(clean(doc), fh, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    os.replace(tmp, path)


# ═══════════════════════════════ validation ═══════════════════════════════
def walk(obj, pattern):
    """Yield (path tuple, value) for every match of 'a.b[].c' ('[]' iterates a list); missing keys are skipped."""
    parts = pattern.split(".")

    def rec(x, i, path):
        if i == len(parts):
            yield path, x
            return
        p = parts[i]
        it = p.endswith("[]")
        k = p[:-2] if it else p
        if k:
            if not isinstance(x, dict) or k not in x:
                return
            x, path = x[k], path + (k,)
        if it:
            for j, v in enumerate(_lst(x)):
                yield from rec(v, i + 1, path + (j,))
        else:
            yield from rec(x, i + 1, path)

    yield from rec(obj, 0, ())


def pstr(path):
    out = ""
    for p in path:
        out += f"[{p}]" if isinstance(p, int) else ("." if out else "") + p
    return out


def find_src(x, path=()):
    """Every 'src' value below x (outside 'sources'), with its path."""
    if isinstance(x, dict):
        for k, v in x.items():
            if k == "sources" and not path:
                continue
            if k == "src":
                yield path + (k,), v
            else:
                yield from find_src(v, path + (k,))
    elif isinstance(x, list):
        for j, v in enumerate(x):
            yield from find_src(v, path + (j,))


def validate(o):
    """→ (fatal: [str], item: [(path, msg, repair)], warns: [str]). repair ∈ drop | null | src | default | order."""
    fatal, item, warns = [], [], []
    if not isinstance(o, dict):
        return ["not an object"], item, warns
    for k in ("s", "name"):
        if not _s(o.get(k)).strip():
            fatal.append(f"{k} missing")
    if not DATE.match(_s(o.get("as_of"))) or not _date(o.get("as_of")):
        fatal.append("as_of not YYYY-MM-DD")
    q = _dct(o.get("q"))
    if not DATE.match(_s(q.get("end"))) or not _date(q.get("end")):
        fatal.append("q.end not YYYY-MM-DD")
    if not _s(q.get("label")):
        item.append((("q", "label"), "q.label missing", "null"))
    for k in ("report", "call"):
        v = q.get(k)
        if v is not None and not _date(v):
            item.append((("q", k), f"q.{k} not a date", "null"))
    if not isinstance(o.get("verdict"), dict):
        fatal.append("verdict missing")
    for k in TOP_KEYS:
        if k not in o:
            item.append(((k,), f"key '{k}' missing", "default"))
    for k in LIST_KEYS:
        if k in o and o[k] is not None and not isinstance(o[k], list):
            item.append(((k,), f"'{k}' is not a list", "default"))
    v = _dct(o.get("verdict"))
    for k in ("grade", "one", "thesis"):
        if not v.get(k):
            item.append((("verdict", k), f"verdict.{k} missing", "null"))
    # sources: ≥ 4, ids unique ints, http(s) URLs, no banned host
    srcs = _lst(o.get("sources"))
    ids = set()
    for j, s in enumerate(srcs):
        s = _dct(s)
        sid = s.get("id")
        if not isinstance(sid, int) or isinstance(sid, bool):
            item.append((("sources", j), f"sources[{j}].id not an integer", "drop"))
            continue
        if sid in ids:
            item.append((("sources", j), f"sources id {sid} repeated", "drop"))
        ids.add(sid)
        u = _s(s.get("u"))
        if not URL.match(u):
            item.append((("sources", j), f"source {sid} URL is not http(s)", "drop"))
        if banned_url(u):
            fatal.append(f"source {sid} is a banned host ({host_of(u)})")
    if len(srcs) < 4:
        fatal.append(f"only {len(srcs)} sources (need ≥ 4)")
    for k, u in _dct(o.get("links")).items():
        if u is None:
            continue
        if not URL.match(_s(u)):
            item.append((("links", k), f"links.{k} is not an http(s) URL", "null"))
        elif banned_url(u):
            fatal.append(f"links.{k} is a banned host ({host_of(u)})")
    for path, sv in find_src(o):
        if sv is None:
            continue
        vals = sv if isinstance(sv, list) else [sv]
        if not all(isinstance(x, int) and not isinstance(x, bool) and x in ids for x in vals):
            item.append((path, f"{pstr(path)} = {sv!r} is not a source id", "src"))
    # enums, numbers, 0..1 shares
    for pat, allowed in ENUMS.items():
        for path, val in walk(o, pat):
            if val is None and pat in ("conf",):
                item.append((path, f"{pat} missing", "null"))
            elif val is not None and val not in allowed:
                item.append((path, f"{pstr(path)} = {val!r} not one of {'|'.join(sorted(allowed))}", "drop"))
    for pat in NUMS:
        for path, val in walk(o, pat):
            if val is not None and not isnum(val):
                item.append((path, f"{pstr(path)} = {val!r} is not a number", "drop"))
            elif pat in UNIT01 and isnum(val) and not (0 <= val <= 1):
                item.append((path, f"{pstr(path)} = {val} must be 0..1", "drop"))
    # scenarios: exactly best, base, worst
    cases = [c.get("case") for c in _lst(_dct(o.get("scenarios")).get("cases")) if isinstance(c, dict)]
    if cases and cases != ["best", "base", "worst"]:
        if sorted(cases) == ["base", "best", "worst"]:
            item.append((("scenarios", "cases"), "scenario cases out of order (best, base, worst)", "order"))
        else:
            warns.append(f"scenarios.cases = {cases} (want exactly best, base, worst)")
    # flags: every test id once
    got = [f.get("id") for f in _lst(o.get("flags")) if isinstance(f, dict)]
    miss = [i for i in FLAG_IDS if i not in got]
    if miss:
        warns.append(f"flags missing: {', '.join(miss)}")
    # speakers referenced by said / qa
    spk = {_dct(x).get("id") for x in _lst(o.get("speakers"))}
    for pat in ("said[].who", "qa[].by"):
        for path, val in walk(o, pat):
            if val and val not in spk:
                warns.append(f"{pstr(path)} = {val!r} is not a speaker id")
    # word caps (warn only)
    for pat, cap in CAPS.items():
        for path, val in walk(o, pat):
            if isinstance(val, str):
                n = len(val.split())
                if n > cap * CAP_SLACK:
                    warns.append(f"{pstr(path)}: {n} words (cap {cap})")
    return fatal, item, warns


DEFAULT = {k: [] for k in LIST_KEYS}


def repair(o, item):
    """Apply the build-time repairs for item errors (validate()). Drops go deepest-first so indices stay valid."""
    drops = []
    for path, _msg, how in item:
        if how == "default":
            o[path[0]] = DEFAULT.get(path[0])
        elif how == "order":
            sc = _dct(o.get("scenarios"))
            rank = {"best": 0, "base": 1, "worst": 2}
            sc["cases"] = sorted(_lst(sc.get("cases")), key=lambda c: rank.get(_dct(c).get("case"), 9))
        elif how in ("null", "src"):
            node = o
            try:
                for p in path[:-1]:
                    node = node[p]
                node[path[-1]] = None
            except (KeyError, IndexError, TypeError):
                pass
        elif how == "drop":
            ix = max((i for i, p in enumerate(path) if isinstance(p, int)), default=None)
            if ix is None:
                node = o
                try:
                    for p in path[:-1]:
                        node = node[p]
                    node[path[-1]] = None
                except (KeyError, IndexError, TypeError):
                    pass
            else:
                drops.append(path[: ix + 1])
    for path in sorted(set(drops), key=lambda p: (len(p), p), reverse=True):
        node = o
        try:
            for p in path[:-1]:
                node = node[p]
            if isinstance(node, list) and path[-1] < len(node):
                node[path[-1]] = None          # mark; compacted below so sibling indices stay put
        except (KeyError, IndexError, TypeError):
            pass

    def compact(x):
        if isinstance(x, dict):
            return {k: compact(v) for k, v in x.items()}
        if isinstance(x, list):
            return [compact(v) for v in x if v is not None]
        return x
    for k in list(o.keys()):
        if isinstance(o[k], (list, dict)):
            o[k] = compact(o[k])
    return o


def scrub(x, path, elem, notes):
    """Price-target / rating language: a list entry that carries it is dropped, a top-level field is blanked."""
    if isinstance(x, str):
        return x, rating_hit(x)
    if isinstance(x, list):
        out = []
        for j, v in enumerate(x):
            val, hit = scrub(v, path + (j,), True, notes)
            if hit:
                notes.append(f"rating language — dropped {pstr(path + (j,))}")
                continue
            out.append(val)
        return out, False
    if isinstance(x, dict):
        new, hit_any = {}, False
        for k, v in x.items():
            if not path and k in ("sources", "links", "s", "name"):
                new[k] = v
                continue
            val, hit = scrub(v, path + (k,), False, notes)
            if hit:
                if elem:
                    hit_any = True
                    new[k] = val
                else:
                    notes.append(f"rating language — blanked {pstr(path + (k,))}")
                    new[k] = None
            else:
                new[k] = val
        return new, hit_any
    return x, False


def scrub_sources(o, notes):
    for s in _lst(o.get("sources")):
        if isinstance(s, dict) and rating_hit(s.get("t")):
            notes.append(f"rating language in source {s.get('id')} title — replaced")
            s["t"] = f"{(s.get('kind') or 'source').capitalize()} · {host_of(s.get('u'))}"


def load_lanes(fixture=False):
    """→ (rows {sym: {end: obj}}, report [(lane, sym, label, end, fatal, item, warns, notes)], files)."""
    files = sorted(glob.glob(os.path.join(OUT_DIR, "[ER]*.json")))
    if fixture:
        files = sorted(glob.glob(os.path.join(FIX_DIR, "*.json"))) + files
    rows, report, seen_group = {}, [], {}
    for f in files:
        lane = os.path.basename(f)[:-5]
        try:
            arr = json.load(open(f, encoding="utf-8"))
        except Exception as e:
            report.append((lane, "?", "", "", [f"not valid JSON ({str(e)[:80]})"], [], [], []))
            continue
        if not isinstance(arr, list):
            report.append((lane, "?", "", "", ["not a JSON array"], [], [], []))
            continue
        for o in arr:
            fatal, item, warns = validate(o)
            notes = []
            sym = _s(_dct(o).get("s")) or "?"
            q = _dct(_dct(o).get("q"))
            report.append((lane, sym, _s(q.get("label")), _s(q.get("end")), fatal, item, warns, notes))
            if fatal:
                continue
            o = repair(o, item)
            o, _ = scrub(o, (), False, notes)
            scrub_sources(o, notes)
            o["_lane"] = lane
            end = q["end"]
            cur = rows.setdefault(sym, {}).get(end)
            grp = LANE_GROUP.get(lane[:3]) if lane.startswith("E") else None
            o["_grp"] = grp or (cur or {}).get("_grp") or seen_group.get(sym)     # a refresh keeps the wave's group
            if grp:
                seen_group[sym] = grp
            if cur is None or _s(o.get("as_of")) >= _s(cur.get("as_of")):
                rows[sym][end] = o
    return rows, report, files


# ═══════════════════════════════ TradingView joins ═══════════════════════════════
def load_fin_rows(symbols):
    """{sym: shard row} from web/data/fin/<shard>.json (one shard file per needed symbol)."""
    out, by = {}, {}
    for s in symbols:
        by.setdefault(shard_of(s), []).append(s)
    for sh, syms in by.items():
        try:
            d = json.load(open(os.path.join(FIN_DIR, sh + ".json"), encoding="utf-8"))
        except Exception:
            continue
        rows = d.get("rows", d) if isinstance(d, dict) else {}
        for s in syms:
            if isinstance(rows.get(s), dict):
                out[s] = rows[s]
    return out


def _arr(q, k, n):
    a = _lst(_dct(q).get(k))[:n]
    return [x if isnum(x) else None for x in a] + [None] * (n - len(a))


def _pct(a, b):
    return (a / b - 1) * 100 if isnum(a) and isnum(b) and b > 0 and a >= 0 else None


def implied_shares(ni, eps, rev, ref):
    """ni ÷ eps when both are sane: |eps| ≥ 0.02, same sign, |ni| ≥ 0.5% of revenue, within 3× of today's count."""
    if not (isnum(ni) and isnum(eps)) or abs(eps) < 0.02 or ni == 0 or (ni > 0) != (eps > 0):
        return None
    if isnum(rev) and rev > 0 and abs(ni) < 0.005 * rev:
        return None
    sh = ni / eps
    if sh <= 0 or (isnum(ref) and ref > 0 and not (ref / 3 <= sh <= ref * 3)):
        return None
    return sh


def fin_block(F, q_end):
    """The 'fin' part of the tv block (series OLDEST → NEWEST)."""
    if not F or not isinstance(F.get("q"), dict):
        return None
    q, ql, qf = F["q"], _lst(F.get("ql")), _lst(F.get("qf"))
    n = min(N_Q, len(ql)) if ql else min(N_Q, len(_lst(q.get("rev"))))
    if n == 0:
        return None
    ser = {k: list(reversed(_arr(q, k, n))) for k in ("rev", "gp", "ni", "eps", "fcf", "capex", "ebitda", "debt")}
    rev = ser["rev"]
    div = lambda a, b: a / b * 100 if isnum(a) and isnum(b) and b > 0 else None
    gm = [div(g, r) for g, r in zip(ser["gp"], rev)]
    nm = [div(x, r) for x, r in zip(ser["ni"], rev)]
    fm = [div(x, r) for x, r in zip(ser["fcf"], rev)]
    ryoy = [_pct(rev[i], rev[i - 4]) if i >= 4 else None for i in range(n)]
    ref = F.get("sh")
    sh = [implied_shares(ser["ni"][i], ser["eps"][i], rev[i], ref) for i in range(n)]
    shyoy = [_pct(sh[i], sh[i - 4]) if i >= 4 else None for i in range(n)]
    last4 = lambda k: ser[k][-4:] if n >= 4 and all(isnum(x) for x in ser[k][-4:]) else None
    tf, tn = last4("fcf"), last4("ni")
    ttm_fcf, ttm_ni = (sum(tf) if tf else None), (sum(tn) if tn else None)
    est = _dct(F.get("est"))
    qe, de = _date(F.get("qe")), _date(q_end)
    match = bool(qe and de and abs((qe - de).days) <= END_SLACK)      # TradingView files 52/53-week quarters at the calendar end
    return {
        "ql": list(reversed(ql[:n])), "qf": list(reversed(qf[:n])) if qf else None, "cur": F.get("cur"), "usd": F.get("usd"),
        **ser, "gm": gm, "nm": nm, "fcfm": fm, "rev_yoy": ryoy, "sh": sh, "sh_yoy": shyoy,
        "ttm_fcf": ttm_fcf, "ttm_ni": ttm_ni,
        "fcf_ni": ttm_fcf / ttm_ni if isnum(ttm_fcf) and isnum(ttm_ni) and ttm_ni != 0 else None,
        "qe": F.get("qe"), "fpc": F.get("fpc"), "rel": F.get("rel"), "nxt": F.get("nxt"), "nxt_t": F.get("nxt_t"),
        "match": match,
        "est": {k: (est.get(k) if match and isnum(est.get(k)) else None) for k in ("rev_surp", "eps_surp", "rev_lq", "eps_lq")},
    }


UNIT_MULT = {"$": 1, "$K": 1e3, "$M": 1e6, "$MM": 1e6, "$B": 1e9, "$BN": 1e9, "$T": 1e12, "USD": 1, "USD M": 1e6, "USD B": 1e9}
REV_K = re.compile(r"^(total |net |gaap )*(revenue|revenues|net sales|sales)\b", re.I)
EPS_K = re.compile(r"\b(eps|earnings per share)\b", re.I)


def headline_match(hl, fb):
    """Per headline figure: TradingView's revenue / GAAP EPS for the same quarter, and whether the two agree (± 1.5%)."""
    if not fb or not fb.get("match") or _s(fb.get("cur")) not in ("USD", ""):
        return []
    out = []
    for i, h in enumerate(_lst(hl)):
        h = _dct(h)
        k, unit, v, basis = _s(h.get("k")), _s(h.get("unit")).upper().strip(), h.get("v"), _s(h.get("basis"))
        if not isnum(v) or basis == "KPI":
            continue
        if REV_K.search(k) and basis != "non-GAAP":
            tv, mult = fb["rev"][-1], UNIT_MULT.get(unit)
            if not isnum(tv) or not mult:
                continue
            ok = abs(v * mult - tv) <= 0.015 * abs(tv)
            out.append({"i": i, "k": "rev", "tv": tv / mult, "ok": ok, "yoy": fb["rev_yoy"][-1],
                        "qoq": _pct(fb["rev"][-1], fb["rev"][-2]) if len(fb["rev"]) > 1 else None})
        elif EPS_K.search(k) and basis == "GAAP" and unit in ("$", "USD", "$/SHARE", "$ PER SHARE"):
            tv = fb["eps"][-1]
            if not isnum(tv):
                continue
            ok = abs(v - tv) <= max(0.015, 0.03 * abs(tv))
            out.append({"i": i, "k": "eps", "tv": tv, "ok": ok})
    return out


LITE_Q_KEYS = ("accruals", "accruals_p", "dso", "dso_p", "dio", "dio_p", "capex_int", "capex_int_p", "debt_raised_pct")


def load_valuation(symbols):
    keys = ("accruals", "accruals_p", "dso", "dso_p", "dio", "dio_p", "capex_int", "capex_int_p", "debt_raised_pct",
            "req_g0", "req_cagr", "hurdle", "hurdle_basis", "gbar", "g0_thin", "implied_g")
    try:
        d = json.load(open(VAL, encoding="utf-8"))
    except Exception:
        return {}, None
    rows = d.get("rows") if isinstance(d.get("rows"), dict) else d
    out = {}
    for s in symbols:
        r = rows.get(s)
        if isinstance(r, dict):
            out[s] = {k: r.get(k) for k in keys}
    return out, d.get("as_of")


def computed_flags(fb, qv):
    """TradingView-computed red-flag tests, shown beside the researched ones (labelled 'computed')."""
    out = []
    if fb:
        r, ni, fcf = fb.get("fcf_ni"), fb.get("ttm_ni"), fb.get("ttm_fcf")
        if isnum(ni) and isnum(fcf):
            if ni > 0:
                res = "r" if r < 0 else "a" if r < 0.5 else "g"
                out.append({"id": "cash_vs_profit", "r": res, "note": f"TTM free cash flow ÷ net income = {r:.2f} (TradingView)"})
            else:
                out.append({"id": "cash_vs_profit", "r": "n", "note": "loss-making over the last 4 quarters: the cash/profit ratio is not meaningful"})
        sy = next((x for x in reversed(_lst(fb.get("sh_yoy"))) if isnum(x)), None)
        if isnum(sy):
            res = "r" if sy > 15 else "a" if sy > 5 else "g"
            out.append({"id": "dilution", "r": res, "note": f"implied share count {sy:+.1f}% year on year (net income ÷ EPS)"})
    if qv:
        for fid, k, lab in (("receivables", "dso", "receivable days (DSO)"), ("inventory", "dio", "inventory days (DIO)")):
            v, p = qv.get(k), qv.get(k + "_p")
            if isnum(v) and isnum(p):
                res = "a" if p <= 10 else "g"
                out.append({"id": fid, "r": res, "note": f"{lab} {v:.0f} — {'among the highest 10%' if p <= 10 else 'not extreme'} in its sector (percentile {p:.0f}, 100 = best)"})
    return out


def load_ledger(symbols):
    """{sym: [row dicts sorted by report_date]} for the given symbols (pyarrow filter; the file is ~4 MB)."""
    try:
        import pyarrow.parquet as pq
    except ImportError:
        return {}
    if not symbols or not os.path.exists(LEDGER):
        return {}
    cols = ["symbol", "report_date", "session", "reaction_date", "period_end", "fiscal_period", "kind", "primary",
            "status", "estimated"]
    t = pq.read_table(LEDGER, columns=cols, filters=[("symbol", "in", sorted(symbols))])
    d = t.to_pydict()
    out = {}
    for i in range(t.num_rows):
        r = {k: d[k][i] for k in cols}
        for k in ("report_date", "reaction_date", "period_end"):
            r[k] = r[k].date() if r[k] is not None and hasattr(r[k], "date") else None
        out.setdefault(r["symbol"], []).append(r)
    for v in out.values():
        v.sort(key=lambda r: (r["report_date"] or datetime.date.min))
    return out


def _bars_from_table(t, out):
    d = t.to_pydict()
    for i in range(t.num_rows):
        b = out.setdefault(d["symbol"][i], {"d": [], "o": [], "c": [], "v": []})
        dt = d["date"][i]
        b["d"].append(dt.date() if hasattr(dt, "date") else dt)
        b["o"].append(d["open"][i])
        b["c"].append(d["close"][i])
        b["v"].append(d["volume"][i])


def load_bars(path, symbols, since):
    """Daily bars for a few symbols from a big parquet: one row group at a time, skipped by its symbol min/max."""
    out = {}
    if not symbols or not os.path.exists(path):
        return out
    import pyarrow as pa, pyarrow.compute as pc, pyarrow.parquet as pq
    pf = pq.ParquetFile(path)
    want = sorted(set(symbols))
    names = pf.schema_arrow.names
    si = names.index("symbol")
    vs = pa.array(want)
    for g in range(pf.metadata.num_row_groups):
        st = pf.metadata.row_group(g).column(si).statistics
        if st is not None and st.has_min_max:
            lo, hi = st.min, st.max
            lo = lo.decode() if isinstance(lo, bytes) else lo
            hi = hi.decode() if isinstance(hi, bytes) else hi
            if not any(lo <= s <= hi for s in want):
                continue
        t = pf.read_row_group(g, columns=["symbol", "date", "open", "close", "volume"])
        m = pc.is_in(t["symbol"], value_set=vs)
        if since:
            m = pc.and_(m, pc.greater_equal(t["date"], pa.scalar(datetime.datetime.combine(since, datetime.time()), type=t["date"].type)))
        t = t.filter(m)
        if t.num_rows:
            _bars_from_table(t, out)
        del t
    for b in out.values():
        order = sorted(range(len(b["d"])), key=lambda i: b["d"][i])
        for k in b:
            b[k] = [b[k][i] for i in order]
    return out


def _pos_on_or_after(dates, d):
    import bisect
    i = bisect.bisect_left(dates, d)
    return i if i < len(dates) else None


def day1(bars, rdate):
    """(prior close index, reaction-day index) for a reaction date, or None."""
    if not bars or not rdate:
        return None
    i = _pos_on_or_after(bars["d"], rdate)
    if i is None or i == 0:
        return None
    if (bars["d"][i] - rdate).days > 5:          # a gap in the bars, not the reaction session
        return None
    return i - 1, i


def _mv(a, b):
    return (a / b - 1) * 100 if isnum(a) and isnum(b) and b > 0 else None


def reaction(bars, rdate, prior_rdates, bench=None):
    """Market reaction to one report. bars = {d, o, c, v} sorted by date; prior_rdates = reaction dates of earlier events.
    day-1 = prior close → reaction-day close · gap = reaction-day open vs prior close · 5-day = prior close → 5th session
    close (reaction day = session 1) · since = prior close → latest close · vol_x = reaction-day volume ÷ mean of the 20
    sessions before · typical = median |day-1| over the previous ≤ 12 events (n given) · spy = benchmark day-1 same day."""
    out = {"date": rdate.isoformat() if rdate else None}
    ix = day1(bars, rdate)
    if not ix:
        return out
    p, i = ix
    c, o, v, d = bars["c"], bars["o"], bars["v"], bars["d"]
    out["date"] = d[i].isoformat()
    out["prior"] = d[p].isoformat()
    out["d1"] = _mv(c[i], c[p])
    out["gap"] = _mv(o[i], c[p])
    out["d5"] = _mv(c[i + 4], c[p]) if i + 4 < len(c) else None
    out["since"] = _mv(c[-1], c[p])
    out["since_d"] = d[-1].isoformat()
    out["n_since"] = len(c) - 1 - i
    w = [x for x in v[max(0, i - 20):i] if isnum(x) and x > 0]
    out["vol_x"] = v[i] / (sum(w) / len(w)) if w and isnum(v[i]) else None
    hist = []
    for rd in sorted([x for x in prior_rdates if x and x < d[p]], reverse=True)[:TYP_N]:
        jx = day1(bars, rd)
        if jx:
            m = _mv(c[jx[1]], c[jx[0]])
            if isnum(m):
                hist.append({"d": d[jx[1]].isoformat(), "m": m})
    out["typ"] = statistics.median([abs(h["m"]) for h in hist]) if hist else None
    out["typ_n"] = len(hist)
    out["hist"] = list(reversed(hist))
    if bench:
        bx = day1(bench, d[i])
        if bx and bench["d"][bx[1]] == d[i]:
            out["spy"] = _mv(bench["c"][bx[1]], bench["c"][bx[0]])
    return out


def event_for(rows, q_end, q_report):
    """The ledger's primary reported row for a quarter (period_end within END_SLACK days), else one on the report date."""
    qe, rep = _date(q_end), _date(q_report)
    best = None
    for r in rows or []:
        if r["status"] != "reported" or not r["primary"] or not r["period_end"] or not qe:
            continue
        if abs((r["period_end"] - qe).days) <= END_SLACK:
            best = r if best is None or (r["report_date"] or datetime.date.min) < (best["report_date"] or datetime.date.min) else best
    if best:
        return best
    if rep:
        for r in rows or []:
            if r["report_date"] and abs((r["report_date"] - rep).days) <= 2 and r["status"] == "reported":
                return r
    return None


def rdate_of(r):
    """The ledger's reaction date; for a row without one (foreign filers) the session decides, after the close by default."""
    if r.get("reaction_date"):
        return r["reaction_date"]
    if not r.get("report_date"):
        return None
    return r["report_date"] if r.get("session") in ("before_open", "during_market") else r["report_date"] + datetime.timedelta(days=1)


def prior_reaction_dates(rows, before):
    out = []
    for r in rows or []:
        d = rdate_of(r) if r["status"] == "reported" and r["primary"] else None
        if d and before and d < before:
            out.append(d)
    return out


def rx_block(sym, q, led, bars, bench):
    ev = event_for(led.get(sym), q.get("end"), q.get("report"))
    basis = "ledger"
    if ev:
        rdate, ses, rep = rdate_of(ev), ev["session"], ev["report_date"]
        if not ev.get("reaction_date"):
            basis = "ledger date; session not on file, assumed after the close"
            ses = ses or "after_close"
    else:
        rep = _date(q.get("report"))
        if not rep:
            return None
        ses, basis = "after_close", "assumed after the close (no ledger row)"
        rdate = rep + datetime.timedelta(days=1)
    out = reaction(bars.get(sym), rdate, prior_reaction_dates(led.get(sym), rdate), bench)
    out.update({"report": rep.isoformat() if rep else None, "session": ses, "basis": basis})
    return out


# ═══════════════════════════════ universe, names, season ═══════════════════════════════
def load_cv():
    """{sym: (name, region, mcap_k)} from the company-view pack index."""
    try:
        d = json.load(open(CV_INDEX, encoding="utf-8"))
        cv, regs = d["colv"], d["dict"]["region"]
        return {s: (cv["name"][i], regs[cv["region"][i]] if isinstance(cv["region"][i], int) else cv["region"][i], cv["mcap_k"][i])
                for i, s in enumerate(cv["symbol"])}
    except Exception:
        return {}


def top_us(cv, n=TOP_US):
    seen, out = set(), []
    for s, (nm, reg, mk) in sorted(cv.items(), key=lambda kv: -(kv[1][2] or 0)):
        if reg != "United States" or not mk or re.search(r"depositary|depository|pfd|preferred|\bnotes?\b|warrant", _s(nm), re.I):
            continue
        key = re.sub(r"\s*\((class|cl\.?) [a-z]\)|\s+class [a-z]$", "", _s(nm).lower()).strip()
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
        if len(out) >= n:
            break
    return out


def plab_universe():
    try:
        d = json.load(open(PLAB_LANES, encoding="utf-8"))
        return {s for v in d.values() for s in v}
    except Exception:
        return set()


def edd_universe():
    """--due universe: Product Lab lanes minus the excluded ones (biotech, eVTOL…) ∪ "add" − "drop" (state/edd/universe.json)."""
    try:
        cfg = json.load(open(UNIVERSE_JSON, encoding="utf-8"))
    except Exception:
        cfg = {}
    try:
        lanes = json.load(open(PLAB_LANES, encoding="utf-8"))
    except Exception:
        lanes = {}
    skip = set(cfg.get("exclude_plab_lanes") or {})
    out = {s for k, v in lanes.items() if k not in skip for s in v}
    return (out | set(cfg.get("add") or [])) - set(cfg.get("drop") or [])


def due_priority(items, rows, cv, today, forced=()):
    """Forced first, then companies already covered (keeps their quarter series whole), then reports from the last
    FRESH_DAYS, then older ones; largest market cap first inside each step."""
    mcap = lambda s: (cv.get(s) or (None, None, 0))[2] or 0
    stale = lambda lr: 0 if lr and lr["report_date"] and (today - lr["report_date"]).days <= FRESH_DAYS else 1
    return sorted(items, key=lambda x: (0 if x[0] in forced else 1, 0 if x[0] in rows else 1, stale(x[2]), -mcap(x[0]), x[0]))


def prior_of(rows, s):
    """The newest deep dive on file for s, cut to PRIOR_KEYS (None when the company is not covered yet)."""
    have = rows.get(s) or {}
    if not have:
        return None
    o = have[max(have)]
    return {k: o[k] for k in PRIOR_KEYS if k in o}


def plab_theme_of():
    """{sym: (theme id, theme name)} from the Product Lab index."""
    try:
        d = json.load(open(PLAB_INDEX, encoding="utf-8"))
    except Exception:
        return {}
    names = {t.get("id"): t.get("name") for t in _lst(d.get("themes"))}
    out = {}
    for s, r in _dct(d.get("rows")).items():
        tid = r.get("race") or (_lst(r.get("themes")) or [{}])[0].get("id")
        out[s] = (tid, names.get(tid) or tid)
    return out


def group_for(sym, grp, themes):
    if grp:
        return grp
    tid, tname = themes.get(sym, (None, None))
    return THEME_GROUP.get(tid) or tname or "Other"


REV_ROW = re.compile(r"revenue|net sales|total sales", re.I)
GRADE_W = {"strong": 4, "solid": 3, "mixed": 2, "weak": 1, "poor": 0}
THESIS_W = {"strengthened": 2, "intact": 1, "weakened": -1, "broken": -2}
WORSE = {"r": 3, "a": 2, "g": 1, "n": 0}


def flag_counts(o, comp):
    best = {}
    for f in _lst(o.get("flags")) + _lst(comp):
        f = _dct(f)
        i, r = f.get("id"), f.get("r")
        if i in FLAG_IDS and r in WORSE and WORSE[r] > WORSE.get(best.get(i), -1):
            best[i] = r
    return {k: sum(1 for v in best.values() if v == k) for k in ("r", "a", "g", "n")}


def season_row(sym, o):
    v, tv = _dct(o.get("verdict")), _dct(o.get("tv"))
    fb, rx = _dct(tv.get("fin")), _dct(tv.get("rx"))
    gd = {}
    for it in _lst(_dct(o.get("guidance")).get("items")):
        d = _dct(it).get("dir")
        if d:
            gd[d] = gd.get(d, 0) + 1
    hl = [h for h in _lst(o.get("headline")) if isinstance(h, dict) and REV_ROW.search(_s(h.get("k"))) and h.get("basis") != "KPI"]
    hl.sort(key=lambda h: 0 if h.get("basis") == "GAAP" else 1)
    h0 = hl[0] if hl else {}
    qs = _dct(o.get("qa_stats"))
    asked = qs.get("asked")
    dfl = sum(x for x in (qs.get("deflected"), qs.get("refused")) if isnum(x))
    rk = _dct((_lst(o.get("risks")) or [{}])[0])
    dn = {k: sum(1 for x in _lst(o.get("downplayed")) if _dct(x).get("sev") == k) for k in ("h", "m", "l")}
    est = _dct(fb.get("est"))
    q = _dct(o.get("q"))
    return {
        "s": sym, "name": o.get("name"), "grp": o.get("_grp"), "ql": q.get("label"), "end": q.get("end"),
        "rep": rx.get("report") or q.get("report"), "as_of": o.get("as_of"), "nq": o.get("_nq", 1),
        "grade": v.get("grade"), "thesis": v.get("thesis"), "tone": v.get("tone"), "shift": v.get("tone_shift"),
        "one": v.get("one"), "gd": gd,
        "rev": {"k": h0.get("k"), "v": h0.get("v"), "unit": h0.get("unit"), "yoy": h0.get("yoy"), "vs": h0.get("vs_guide")} if h0 else None,
        "surp": {"rev": est.get("rev_surp"), "eps": est.get("eps_surp")},
        "rx": {"d1": rx.get("d1"), "typ": rx.get("typ"), "n": rx.get("typ_n"), "gap": rx.get("gap"), "d5": rx.get("d5"),
               "since": rx.get("since"), "spy": rx.get("spy")} if rx else None,
        "fl": flag_counts(o, tv.get("flags")),
        "defl": dfl / asked if isnum(asked) and asked > 0 else None, "asked": asked,
        "risk": {"what": rk.get("what"), "sev": rk.get("sev"), "prob": rk.get("prob"), "kind": rk.get("kind")} if rk else None,
        "dn": dn, "conf": o.get("conf"),
        "req": _dct(tv.get("q")).get("req_cagr"),
    }


def reads_of(latest):
    by = {}
    for sym, o in latest.items():
        for r in _lst(o.get("read_across")):
            r = _dct(r)
            t = _s(r.get("sym")) or _s(r.get("name"))
            if not t:
                continue
            e = by.setdefault(t, {"sym": _s(r.get("sym")) or None, "name": r.get("name"), "pos": 0, "neg": 0, "mixed": 0, "by": []})
            d = r.get("dir") if r.get("dir") in ("pos", "neg", "mixed") else "mixed"
            e[d] += 1
            e["by"].append({"from": sym, "dir": d, "read": r.get("read")})
    out = list(by.values())
    out.sort(key=lambda e: (-(e["pos"] + e["neg"] + e["mixed"]), -e["neg"], _s(e["sym"]) or _s(e["name"])))
    return out


def upcoming_of(led, syms, why_of, cv, today, days=UPCOMING_DAYS):
    out = []
    for s in sorted(syms):
        rows = led.get(s) or []
        done = [r["period_end"] for r in rows if r["status"] == "reported" and r["primary"] and r["period_end"]]
        for r in rows:
            if r["status"] != "expected" or not r["report_date"] or not r["primary"]:
                continue
            if not (today <= r["report_date"] <= today + datetime.timedelta(days=days)):
                continue
            if r["period_end"] and any(abs((r["period_end"] - p).days) <= END_SLACK for p in done):
                continue                  # an expected row for a quarter already reported (a ledger echo)
            out.append({"s": s, "name": (cv.get(s) or (None,))[0], "date": r["report_date"].isoformat(), "session": r["session"],
                        "end": r["period_end"].isoformat() if r["period_end"] else None, "fp": r["fiscal_period"],
                        "est": bool(r["estimated"]), "why": why_of(s)})
            break
    out.sort(key=lambda x: (x["date"], x["s"]))
    return out


def last_reported(rows, today):
    rs = [r for r in rows or [] if r["status"] == "reported" and r["primary"] and r["report_date"] and r["report_date"] <= today]
    return rs[-1] if rs else None


# ═══════════════════════════════ build ═══════════════════════════════
def build(rows, today):
    syms = sorted(rows)
    cv = load_cv()
    plab = plab_universe()
    top = top_us(cv)
    uni = edd_universe()
    lite = sorted((plab | set(top) | uni) - set(syms))
    fin = load_fin_rows(syms)
    val, val_asof = load_valuation(set(syms) | set(lite))
    led = load_ledger(set(syms) | set(lite))
    # bars: covered symbols back far enough for 12 prior events; lite symbols for their last report only
    since = today - datetime.timedelta(days=4 * 365 + 60)
    bars = load_bars(OHLCV, set(syms) | set(lite), since)
    bench = load_bars(BENCH, ["SPY"], since).get("SPY")
    themes = plab_theme_of()
    os.makedirs(os.path.join(WEB, "co"), exist_ok=True)
    latest, season, nq = {}, [], 0
    for s in syms:
        qs = sorted(rows[s].values(), key=lambda o: o["q"]["end"], reverse=True)
        out_q = []
        for o in qs:
            o = {k: v for k, v in o.items() if not k.startswith("_")} | {"_grp": o.get("_grp")}
            fb = fin_block(fin.get(s), o["q"]["end"])
            qv = val.get(s)
            o["tv"] = {"fin": fb, "hl": headline_match(o.get("headline"), fb), "rx": rx_block(s, o["q"], led, bars, bench),
                       "q": qv, "q_as_of": val_asof, "flags": computed_flags(fb, qv)}
            out_q.append(o)
        grp = group_for(s, next((o["_grp"] for o in out_q if o.get("_grp")), None), themes)
        for o in out_q:
            o.pop("_grp", None)
        nq += len(out_q)
        doc = {"s": s, "name": out_q[0].get("name"), "as_of": max(o["as_of"] for o in out_q), "grp": grp, "quarters": out_q}
        write_json(os.path.join(WEB, "co", s + ".json"), doc)
        top_q = dict(out_q[0], _grp=grp, _nq=len(out_q))
        latest[s] = top_q
        season.append(season_row(s, top_q))
    for f in glob.glob(os.path.join(WEB, "co", "*.json")):
        if os.path.basename(f)[:-5] not in rows:
            os.remove(f)
    gorder = {g: i for i, g in enumerate(GROUP_ORDER)}
    season.sort(key=lambda r: (gorder.get(r["grp"], 99), _s(r["grp"]), r["s"]))
    why = lambda s: "covered" if s in rows else "product lab" if s in plab else "US top 50"
    upcoming = upcoming_of(led, set(syms) | plab | set(top), why, cv, today)
    # reaction rows for uncovered names that reported in the last 120 days (the light card's reaction chips)
    rxl, nxt = {}, {}
    for s in sorted(set(lite) | set(syms)):
        lr = last_reported(led.get(s), today)
        ex = next((r for r in led.get(s) or [] if r["status"] == "expected" and r["primary"] and r["report_date"] and r["report_date"] >= today
                   and not (r["period_end"] and lr and lr["period_end"] and abs((r["period_end"] - lr["period_end"]).days) <= END_SLACK)), None)
        if ex:
            nxt[s] = [ex["report_date"].isoformat(), ex["session"]]
        if s in rows or not lr or (today - lr["report_date"]).days > 120:
            continue
        rd = rdate_of(lr)
        r = reaction(bars.get(s), rd, prior_reaction_dates(led.get(s), rd or today), bench)
        r.pop("hist", None)
        r.update({"report": lr["report_date"].isoformat(), "session": lr["session"], "fp": lr["fiscal_period"],
                  "end": lr["period_end"].isoformat() if lr["period_end"] else None})
        qv = {k: round(v, 2) for k, v in (val.get(s) or {}).items() if k in LITE_Q_KEYS and isnum(v)}
        if qv:
            r["q"] = qv                                     # quality ranks for the light Numbers page
        rxl[s] = r
    # research status for the light card: the universe, and which of its names are queued (reported, no deep dive yet)
    due = {s: {"report": lr["report_date"].isoformat(), "fp": lr["fiscal_period"]}
           for s, _why, lr in due_list(rows, led, uni, today) if lr and lr["report_date"]}
    groups = [g for g in GROUP_ORDER if any(r["grp"] == g for r in season)] + sorted({r["grp"] for r in season} - set(GROUP_ORDER))
    doc = {"v": 1, "as_of": max((r["as_of"] for r in season), default=None),
           "built": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "n": len(season), "nq": nq, "groups": groups, "season": season, "upcoming": upcoming,
           "reads": reads_of(latest), "rxl": rxl, "next": nxt, "uni": sorted(uni), "due": due,
           "val_as_of": val_asof, "bench": "SPY",
           "bars_to": max((b["d"][-1].isoformat() for b in bars.values() if b["d"]), default=None)}
    write_json(os.path.join(WEB, "index.json"), doc)
    kb = sum(os.path.getsize(os.path.join(WEB, "co", s + ".json")) for s in syms) // 1024
    print(f"build_earnings_dd: wrote web/data/edd/index.json ({os.path.getsize(os.path.join(WEB, 'index.json')) // 1024} KB) + "
          f"{len(syms)} company files ({kb} KB, {nq} quarters) · upcoming {len(upcoming)} · reads {len(doc['reads'])} · "
          f"uncovered reactions {len(rxl)} · bars to {doc['bars_to']}")
    return doc


# ═══════════════════════════════ --due ═══════════════════════════════
def chunks(items, size):
    n = len(items)
    if not n:
        return []
    k = -(-n // size)
    base, extra = divmod(n, k)
    out, i = [], 0
    for j in range(k):
        m = base + (1 if j < extra else 0)
        out.append(items[i:i + m])
        i += m
    return out


def due_list(rows, led, universe, today, forced=()):
    """[(sym, why, ledger row)] — reported in the last DUE_DAYS with no deep dive for that period end (or one older)."""
    out = []
    for s in sorted(universe | set(forced)):
        lr = last_reported(led.get(s), today)
        why = None
        if lr and (today - lr["report_date"]).days <= DUE_DAYS:
            have = [o for e, o in (rows.get(s) or {}).items() if lr["period_end"] and abs((_date(e) - lr["period_end"]).days) <= END_SLACK]
            if not have:
                why = f"reported {lr['fiscal_period'] or 'a quarter'} on {lr['report_date']}; no deep dive for that quarter"
            elif max(_s(o.get("as_of")) for o in have) < lr["report_date"].isoformat():
                why = f"reported {lr['fiscal_period'] or 'a quarter'} on {lr['report_date']}; the deep dive is older"
        if s in forced:
            why = (why + "; " if why else "") + "forced by hand"
        if why:
            out.append((s, why, lr))
    return out


def cmd_due(rows, a):
    today = _date(a.today) or datetime.date.today()
    universe = edd_universe() | set(rows)
    forced = {x.strip() for x in (a.force or "").split(",") if x.strip()}
    led = load_ledger(universe | forced)
    cv = load_cv()
    themes = plab_theme_of()
    items = due_priority(due_list(rows, led, universe, today, forced), rows, cv, today, forced)
    gorder = {g: i for i, g in enumerate(GROUP_ORDER)}
    grp_of = {s: group_for(s, next((o.get("_grp") for o in (rows.get(s) or {}).values() if o.get("_grp")), None), themes) for s, _, _ in items}
    cap = a.max_lanes * a.lane_size
    pick = sorted(items[:cap], key=lambda x: (gorder.get(grp_of[x[0]], 99), grp_of[x[0]], x[0]))
    waiting = [x[0] for x in items[cap:]]
    stamp = today.strftime("%Y%m%d")
    used = [int(m.group(1)) for f in glob.glob(os.path.join(OUT_DIR, f"R{stamp}-*.json")) if (m := re.search(r"-(\d+)\.json$", f))]
    n0 = max(used, default=0)
    os.makedirs(DUE_DIR, exist_ok=True)
    for f in glob.glob(os.path.join(DUE_DIR, "*.in.json")):
        os.remove(f)          # regenerated every run
    lanes = []
    for i, g in enumerate(chunks(pick, a.lane_size), 1):
        lid = f"R{stamp}-{n0 + i}"
        syms = [x[0] for x in g]
        out = f"state/edd/out/{lid}.json"
        budget = {"search": PER_CO_SEARCH * len(g), "fetch": PER_CO_FETCH * len(g)}
        prior = {s: p for s in syms if (p := prior_of(rows, s))}
        inp = None
        if prior:
            inp = f"state/edd/due/{lid}.in.json"
            with open(os.path.join(ROOT, inp), "w", encoding="utf-8") as fh:
                json.dump(clean(prior), fh, ensure_ascii=False, indent=1)
        cos = "; ".join(f"`{s}` — {(cv.get(s) or (s,))[0]}, {lr['fiscal_period'] if lr else '?'} (period end {lr['period_end'] if lr else '?'}), "
                        f"reported {lr['report_date'] if lr else '?'}"
                        + (f" [covered: previous deep dive {(prior[s].get('q') or {}).get('label') or '?'} in {inp}]" if s in prior else " [new]")
                        for s, _, lr in g)
        prompt = (f"Read {BRIEF_SCHEMA} fully, then {BRIEF_REFRESH}, and follow both. Earnings deep dive refresh lane {lid}. "
                  f"Companies, in this order: {cos}. "
                  f"Output: {out} (ONE JSON array; re-write it after every company). Today is {today.isoformat()} (set as_of to it). "
                  f"Budget for this lane: ≤ {budget['search']} WebSearch + ≤ {budget['fetch']} WebFetch (hard cap). "
                  "Load WebSearch/WebFetch via ToolSearch if deferred. Never edit any other file. Reply ≤ 10 lines: per company "
                  "done / skipped (why), and the one most material change.")
        lanes.append({"id": lid, "symbols": syms, "group": grp_of[syms[0]], "out": out, "input": inp, "budget": budget, "prompt": prompt})
    doc = {"checked": datetime.datetime.now().isoformat(timespec="seconds"), "today": today.isoformat(),
           "rules": {"due": f"reported (earnings ledger, primary row) in the last {DUE_DAYS} days with no deep dive for that period end "
                            f"(± {END_SLACK} days) or a deep dive dated before the report",
                     "universe": "state/edd/universe.json: Product Lab lanes minus the excluded ones, plus 'add', minus 'drop'; "
                                 "companies already covered always stay in",
                     "order": f"forced, then already covered, then reported in the last {FRESH_DAYS} days, then older; largest market cap first "
                              "inside each step; the first lanes × size go now, the rest wait",
                     "lanes": f"≤ {a.lane_size} companies per lane, grouped by theme; ≤ {a.max_lanes} lanes per run"},
           "n_due": len(items), "due": [{"s": s, "why": w, "group": grp_of[s], "report": lr["report_date"].isoformat() if lr else None,
                                         "end": lr["period_end"].isoformat() if lr and lr["period_end"] else None} for s, w, lr in items],
           "lanes": lanes, "waiting": waiting}
    os.makedirs(os.path.dirname(DUE_JSON), exist_ok=True)
    with open(DUE_JSON, "w", encoding="utf-8") as fh:
        json.dump(clean(doc), fh, ensure_ascii=False, indent=1)
    print(f"build_earnings_dd --due: {len(items)} due" + (f" → {len(lanes)} lane(s): " + "; ".join(f"{l['id']} {' '.join(l['symbols'])}" for l in lanes) if lanes else "")
          + (f" · waiting: {' '.join(waiting)}" if waiting else "") + f" · wrote {os.path.relpath(DUE_JSON, ROOT)}")
    now = {x[0] for x in pick}
    for s, w, _ in items:
        print(f"  {'→' if s in now else ' '} {s:<10} {w}")
    return 0


# ═══════════════════════════════ --summary ═══════════════════════════════
def summary_line(o):
    """(one line, material reasons) for one deep dive — what a refresh run tells the owner."""
    v = o.get("verdict") or {}
    tg = [t for t in o.get("targets") or [] if t.get("status") in ("slipped", "missed", "dropped")]
    reds = [f.get("id") for f in o.get("flags") or [] if f.get("r") == "r"]
    cuts = [g for g in (o.get("guidance") or {}).get("items") or [] if g.get("dir") in ("cut", "withdrawn")]
    kd = [k for k in o.get("kpis") or [] if k.get("change") == "dropped"]
    why = []
    if v.get("grade") in ("weak", "poor"):
        why.append(f"{v['grade']} quarter")
    if v.get("thesis") in ("weakened", "broken"):
        why.append(f"thesis {v['thesis']}")
    if tg:
        why.append(f"{len(tg)} target(s) {'/'.join(sorted({t['status'] for t in tg}))}")
    if cuts:
        why.append(f"guidance {'/'.join(sorted({g['dir'] for g in cuts}))}")
    if kd:
        why.append(f"{len(kd)} KPI(s) dropped")
    if len(reds) >= 2:
        why.append(f"{len(reds)} red flags")
    q = o.get("q") or {}
    line = (f"{o.get('s')} {q.get('label') or '?'}: {v.get('grade') or '?'} · thesis {v.get('thesis') or '?'} · "
            f"red flags {', '.join(reds) or 'none'} · slipped/missed/dropped targets {len(tg)} · guide cut {len(cuts)} · "
            f"KPIs dropped {len(kd)} · conf {o.get('conf') or '?'}")
    return line, why


def cmd_summary(paths):
    mat = []
    for f in paths:
        try:
            arr = json.load(open(f, encoding="utf-8"))
        except Exception as e:
            print(f"{os.path.basename(f)}: not valid JSON ({str(e)[:60]})")
            continue
        for o in arr if isinstance(arr, list) else []:
            line, why = summary_line(o)
            print(line)
            if why:
                mat.append((len(why), f"{o.get('s')} ({', '.join(why)})"))
    mat.sort(key=lambda x: -x[0])          # most reasons to worry first
    print("MATERIAL: " + ("; ".join(m for _, m in mat) if mat else "none"))
    return 0


# ═══════════════════════════════ main ═══════════════════════════════
def print_report(report, verbose):
    ne = nw = nf = 0
    for lane, sym, label, end, fatal, item, warns, notes in report:
        ne += len(fatal) + len(item)
        nf += 1 if fatal else 0
        nw += len(warns) + len(notes)
        state = "SKIPPED" if fatal else ("errors" if item else "ok")
        print(f"{lane:<14} {sym:<8} {label or '?':<12} {end or '?':<10} {state:<7} · {len(fatal) + len(item)} errors · "
              f"{len(warns) + len(notes)} warnings")
        for e in fatal:
            print(f"    FATAL {e}")
        for _p, e, how in item:
            print(f"    ERROR {e}  (build: {how})")
        for n in notes:
            print(f"    warn  {n}")
        if verbose:
            for w in warns:
                print(f"    warn  {w}")
        elif warns:
            caps = sum(1 for w in warns if " words (cap " in w)
            rest = [w for w in warns if " words (cap " not in w]
            for w in rest:
                print(f"    warn  {w}")
            if caps:
                print(f"    warn  {caps} field(s) over their word cap (-v lists them)")
    print(f"build_earnings_dd: {len(report)} object(s) · {nf} skipped · {ne} errors · {nw} warnings")
    return ne


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="validate only; exit 1 on any error")
    ap.add_argument("-v", "--verbose", action="store_true", help="print every warning")
    ap.add_argument("--fixture", action="store_true", help="also read state/edd/fixture/*.json")
    ap.add_argument("--due", action="store_true", help="which names need a deep dive; write state/edd/due.json")
    ap.add_argument("--today", default="", help="YYYY-MM-DD instead of today")
    ap.add_argument("--force", default="", help="--due: comma-separated symbols to treat as due")
    ap.add_argument("--summary", nargs="+", metavar="FILE", help="one line per deep dive in FILE(s) + a MATERIAL line")
    ap.add_argument("--max-lanes", type=int, default=MAX_LANES)
    ap.add_argument("--lane-size", type=int, default=LANE_SIZE)
    a = ap.parse_args(argv)
    if a.summary:
        return cmd_summary(a.summary)
    rows, report, files = load_lanes(fixture=a.fixture)
    if a.due:
        return cmd_due(rows, a)
    if not files:
        print("build_earnings_dd: no lane output in state/edd/out — nothing to do")
        return 0
    ne = print_report(report, a.verbose)
    if a.check:
        return 1 if ne else 0
    if not rows:
        print("build_earnings_dd: no valid deep dive — nothing written")
        return 1
    build(rows, _date(a.today) or datetime.date.today())
    return 0


if __name__ == "__main__":
    sys.exit(main())
