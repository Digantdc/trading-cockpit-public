#!/usr/bin/env python3
"""compute_components.py — "Inside a gigawatt": merge the research lanes' component files into compute.json
(2026-11-27, brief state/briefs/compute-components.md; data format state/compute/components/SCHEMA.md).

Each research lane (memory · silicon · network · power) writes state/compute/components/<lane>.json:
{lane, as_of, components: {<id>: {label, per_gw, parts, sliders, prices, trend, players, notes}}, electricity?, gaps?}.
merge() turns them into ONE block keyed by component id for web/compute_lab.js and pipeline/seo_compute.py:

  - the same id from two lanes (e.g. `cpu`: the memory lane gives the LPDDR part, the silicon lane the chip) merges
    parts / sliders / prices / players / notes / trends; the component's value = the sum of its parts, and a lane whose
    stated per_gw differs from the sum of its own parts by more than 2% gets a warning;
  - capex ids without a lane file yet get a stub at the base split (state/compute/components/SCHEMA.md), so the total
    build and every % stay whole while the lanes land;
  - `electricity` (top-level in a lane file, or a component) is kept as an operating cost (capex False, per_year);
  - every player ticker (TradingView form: MU, 000660.KS, KRX:000660, 6501.T, TSE:6501, ENR.DE, XETR:ENR, 2317.TW,
    SU.PA, EURONEXT:SU, 300308.SZ …) maps to the cockpit symbol in web/data/rotation.json and carries today's
    close, market cap, 1M / 3M return, from 52-week high (rotation.json) and forward P/E (fundamentals.json), with
    in_universe = the symbol has a cockpit row (so a click can open its company page);
  - price rows without a date or an R/G/P/A/E tag are dropped; only http(s) source links are kept; text carrying
    valuation wording is dropped, buy/sell verbs become supply/purchase, sell-side firm names become "analyst".

Sliders: value_bn = price × qty_per_gw / 1e9 for a price slider (unit with "$"); the UI moves the part by
(price − default) × qty_per_gw / 1e9, so the defaults reproduce the lane's parts exactly. mode "total" (formula starting
"component total", or "sets": "total"): the slider sets the whole component and its part is the residual (the GPU price
sets the GPU block; a dearer CoWoS wafer then squeezes Nvidia's margin, not the buyer). A slider whose unit has no "$"
(e.g. "per GPU") is a quantity multiplier (mode "qty"): it scales its part, the parts named in an optional `scales`
list, and the parts whose price slider's qty_unit names the same unit ("… 3 per GPU …"), by value ÷ default.
Stdlib only, Python 3.9-safe. Imported by build_compute_econ.py; `python3 pipeline/compute_components.py` prints a
summary of the folder without writing anything.
"""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMP_DIR = ROOT / "state" / "compute" / "components"

# the base split ($B per GW of critical IT, GB300 NVL72; SCHEMA.md) — order, label, kind (hw = depreciates with the GPUs)
BASE = (
    ("gpu", "GPU silicon", 15.0, "hw"), ("hbm", "HBM memory", 2.5, "hw"), ("cpu", "Grace CPUs", 1.5, "hw"),
    ("nvlink", "NVLink switches", 2.0, "hw"), ("servers", "Servers, boards, OEM", 5.0, "hw"),
    ("network", "Networking", 4.5, "hw"), ("storage", "Storage, software", 1.5, "hw"),
    ("power", "Power gear", 7.0, "inf"), ("cooling", "Cooling", 2.0, "inf"), ("building", "Building", 3.0, "inf"),
    ("land_grid", "Land, grid, other", 2.0, "inf"),
)
BASE_IDS = tuple(b[0] for b in BASE)
SHORT = {"gpu": "GPU", "hbm": "HBM", "cpu": "CPU", "nvlink": "NVLink", "servers": "Servers", "network": "Network",
         "storage": "Storage", "power": "Power", "cooling": "Cooling", "building": "Building", "land_grid": "Land, grid",
         "electricity": "Electricity"}
OWNER = {"gpu": "silicon", "cpu": "silicon", "nvlink": "silicon", "servers": "silicon", "hbm": "memory",
         "storage": "memory", "network": "network", "power": "power", "cooling": "power", "building": "power",
         "land_grid": "power", "electricity": "power"}
LANES = ("silicon", "memory", "network", "power")
TAGS = ("R", "G", "P", "A", "E")
TOL = 0.02                                       # a lane's stated per_gw vs the sum of its parts
STD_FORMULA = "value_bn = price × qty_per_gw / 1e9"
LIVE_ROT = ("close", "mcap", "r_1m", "r_3m", "from_52w_high")
LIVE_FUND = ("fwd_pe",)

# TradingView exchange prefixes → the cockpit's Yahoo-style suffixes (rotation.json spells foreign symbols 000660.KS)
EXCH = {"KRX": (".KS", ".KQ"), "KOSDAQ": (".KQ", ".KS"), "TSE": (".T",), "TYO": (".T",), "XETR": (".DE",), "FWB": (".DE",),
        "TWSE": (".TW", ".TWO"), "TPEX": (".TWO", ".TW"), "EURONEXT": (".PA", ".AS", ".BR", ".LS"), "EPA": (".PA",),
        "SZSE": (".SZ",), "SSE": (".SS",), "HKEX": (".HK",), "NSE": (".NS",), "BSE": (".BO",), "LSE": (".L",),
        "SIX": (".SW",), "MIL": (".MI",), "TSX": (".TO",), "TSXV": (".V",), "ASX": (".AX",), "SGX": (".SI",),
        "OMXSTO": (".ST",), "OMXHEX": (".HE",), "OMXCOP": (".CO",), "OSL": (".OL",), "BME": (".MC",), "GPW": (".WA",),
        "NASDAQ": ("",), "NYSE": ("",), "AMEX": ("",), "NYSEARCA": ("",), "NYSEAMERICAN": ("",), "CBOE": ("",), "OTC": ("",)}
SWAP = {".KS": ".KQ", ".KQ": ".KS", ".TW": ".TWO", ".TWO": ".TW"}

_VALUATION = re.compile(r"fair[- ]?value|price target|target price|\bupside\b|\bconsensus\b|\bovervalued\b|\bundervalued\b|\byahoo\b", re.I)
_BUYSELL = re.compile(r"\b(sells|sell|selling|buys|buy|buying)\b", re.I)
_BS_TO = {"sells": "supplies", "sell": "supply", "selling": "supplying", "buys": "purchases", "buy": "purchase",
          "buying": "purchasing"}
_SELLSIDE = re.compile(r"\b(?:Morgan Stanley|Goldman Sachs|Goldman|J\.?\s?P\.?\s?Morgan|JPMorgan|UBS|Bernstein|Jefferies|Citigroup|"
                       r"Citi|Bank of America|BofA(?: Securities)?|Barclays|Mizuho|KeyBanc|Needham|Wells Fargo|Deutsche Bank|"
                       r"Evercore(?: ISI)?|TD Cowen|Cowen|Raymond James|Piper Sandler|Nomura|Macquarie|HSBC|BNP Paribas|"
                       r"Credit Suisse|Daiwa|SemiAnalysis|New Street(?: Research)?|MoffettNathanson|Melius|Rosenblatt|"
                       r"Wolfe Research|Truist|Oppenheimer|Stifel|Baird|Loop Capital|Cantor Fitzgerald|Bernstein Research|"
                       r"CLSA|Citrini|Arete|Redburn)\b")
_LOCAL = re.compile(r"/Users/|/private/|/tmp/|file://|[A-Z]:\\\\|neocloud-economics/", re.I)


def _fin(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _num(x):
    if _fin(x):
        return float(x)
    if isinstance(x, str):
        try:
            v = float(x.replace(",", "").strip())
            return v if math.isfinite(v) else None
        except ValueError:
            return None
    return None


def _r(x, d=3):
    return round(float(x), d) if _fin(x) else None


class Log:
    """Collects warnings (printed to stderr by the caller) so tests can read them."""

    def __init__(self, echo=True):
        self.items = []
        self.echo = echo

    def __call__(self, msg):
        self.items.append(msg)
        if self.echo:
            print(f"WARN: compute_components: {msg}", file=sys.stderr)


def clean_text(s, log=None, where=""):
    """Visible text: str, no local paths, buy/sell verbs reworded, sell-side firm names → "analyst".
    Returns None when the text carries valuation wording (the caller drops it)."""
    if s is None:
        return ""
    if not isinstance(s, str):
        s = str(s) if _fin(s) else ""
    s = " ".join(s.split())
    if not s:
        return ""
    if _LOCAL.search(s):
        if log:
            log(f"{where}: local path dropped from text")
        return None
    if _VALUATION.search(s):
        if log:
            log(f"{where}: valuation wording dropped: {s[:70]!r}")
        return None
    if _SELLSIDE.search(s):
        if log:
            log(f"{where}: sell-side firm name replaced with 'analyst'")
        s = _SELLSIDE.sub("analyst", s)

    def _bs(m):
        w = m.group(1)
        to = _BS_TO[w.lower()]
        return to.capitalize() if w[0].isupper() else to
    return _BUYSELL.sub(_bs, s)


def _txt(s, log, where):
    t = clean_text(s, log, where)
    return t or ""


_BLOCKED_HOSTS = re.compile(r"^https?://([^/]*\.)?(yahoo\.com|yimg\.com)(/|$)", re.I)   # owner rule: never Yahoo


def safe_url(u, log=None, where="") -> str:
    u = str(u or "").strip()
    if _BLOCKED_HOSTS.match(u):
        if log:
            log(f"{where}: Yahoo source link dropped (owner rule) — replace it with the company release")
        return ""
    return u if re.match(r"^https?://[^\s\"'<>]+$", u, re.I) and not _LOCAL.search(u) else ""


def _norm_tag(t):
    t = str(t or "").strip().upper()
    return t[:1] if t[:1] in TAGS else ""


def _date_ok(d) -> bool:
    return bool(re.search(r"(?<!\d)(19|20)\d\d(?!\d)", str(d or "")))


# ═══════════════════════════════ tickers ═══════════════════════════════
def candidates(ticker: str) -> list:
    """TradingView forms of one ticker → cockpit spellings to try, most likely first."""
    t = str(ticker or "").strip().upper().replace(" ", "")
    if not t:
        return []
    out = []
    if ":" in t:
        ex, code = t.split(":", 1)
        sufs = EXCH.get(ex, ("",))
        if ex == "HKEX" and code.isdigit():
            code = code.zfill(4)
        if ex in ("KRX", "KOSDAQ") and code.isdigit():
            code = code.zfill(6)
        if ex in ("NASDAQ", "NYSE", "AMEX", "NYSEARCA", "NYSEAMERICAN", "CBOE", "OTC"):
            code = code.replace("/", ".")
        out += [code + s for s in sufs]
        t = code + sufs[0]
    out.append(t)
    m = re.match(r"^(.+?)(\.[A-Z]+)$", t)
    if m:
        base, suf = m.groups()
        if suf == ".HK" and base.isdigit():
            out.append(base.zfill(4) + suf)
        if suf in SWAP:
            out.append(base + SWAP[suf])
    if "/" in t:
        out.append(t.replace("/", "."))
    seen, res = set(), []
    for c in out:
        if c and c not in seen:
            seen.add(c)
            res.append(c)
    return res


def cockpit_symbol(ticker: str, rot: dict):
    """(symbol, in_universe): the first candidate with a rotation.json row, else the normalised spelling."""
    cs = candidates(ticker)
    for c in cs:
        if c in rot:
            return c, True
    return (cs[0] if cs else ""), False


def live_row(sym: str, rot: dict, fund: dict) -> dict:
    r, f = rot.get(sym) or {}, fund.get(sym) or {}
    out = {}
    for k in LIVE_ROT:
        v = r.get(k)
        if k == "mcap" and not _fin(v):
            v = f.get("mcap")
        if _fin(v):
            if k == "mcap":
                out["mcap_b"] = round(v / 1e9, 2)
            else:
                out[k] = round(float(v), 2)
    for k in LIVE_FUND:
        if _fin(f.get(k)):
            out[k] = round(float(f[k]), 2)
    return out


# ═══════════════════════════════ lanes ═══════════════════════════════
def load_lanes(folder=None, log=None) -> list:
    """[(file name, doc)] for every readable <lane>.json in the folder (SCHEMA.md and junk ignored); a missing folder = []."""
    log = log or Log()
    d = Path(folder) if folder else COMP_DIR
    out = []
    if not d.is_dir():
        return out
    for p in sorted(d.glob("*.json")):
        if p.name.startswith((".", "_")):
            continue
        try:
            with open(p, encoding="utf-8") as f:
                doc = json.load(f)
        except (OSError, ValueError) as e:
            log(f"{p.name} unreadable ({type(e).__name__}); skipped — the other lanes still build")
            continue
        if not isinstance(doc, dict) or not (isinstance(doc.get("components"), dict) or isinstance(doc.get("electricity"), dict)):
            log(f"{p.name}: no components block; skipped")
            continue
        out.append((p.name, doc))

    def order(item):
        lane = str(item[1].get("lane") or item[0][:-5]).lower()
        return (LANES.index(lane) if lane in LANES else len(LANES), item[0])
    return sorted(out, key=order)


def _part(p, cid, lane, log):
    if not isinstance(p, dict):
        return None
    v = _num(p.get("value_bn"))
    pid = str(p.get("id") or "").strip()
    if v is None or not pid:
        log(f"{cid}: part {pid or '?'} from {lane} has no id or value_bn; dropped")
        return None
    out = {"id": pid, "label": _txt(p.get("label") or pid, log, f"{cid}.{pid}") or pid, "value_bn": round(v, 4),
           "math": _txt(p.get("math"), log, f"{cid}.{pid}.math"), "tag": _norm_tag(p.get("tag")) or "E", "lane": lane}
    for k in ("low_bn", "high_bn"):
        if _num(p.get(k)) is not None:
            out[k] = round(_num(p.get(k)), 4)
    return out


def _slider(s, cid, lane, log):
    if not isinstance(s, dict):
        return None
    sid = str(s.get("id") or "").strip()
    nums = {k: _num(s.get(k)) for k in ("min", "max", "step", "default", "qty_per_gw")}
    if not sid or any(nums[k] is None for k in ("min", "max", "default")):
        log(f"{cid}: slider {sid or '?'} from {lane} lacks min/max/default; dropped")
        return None
    lo, hi, dv = nums["min"], nums["max"], nums["default"]
    if lo > hi:
        lo, hi = hi, lo
    lo, hi = min(lo, dv), max(hi, dv)
    unit = str(s.get("unit") or "").strip()
    mode = "price" if "$" in unit or not unit else "qty"
    q = nums["qty_per_gw"]
    if mode == "price" and (q is None or q <= 0):
        log(f"{cid}: price slider {sid} from {lane} has no qty_per_gw; dropped")
        return None
    step = nums["step"] if nums["step"] and nums["step"] > 0 else (hi - lo) / 100 or 1
    out = {"id": sid, "part": str(s.get("part") or "").strip(), "label": _txt(s.get("label") or sid, log, f"{cid}.{sid}") or sid,
           "unit": unit, "min": lo, "max": hi, "step": step, "default": dv, "mode": mode, "lane": lane,
           "qty_unit": _txt(s.get("qty_unit"), log, f"{cid}.{sid}.qty_unit")}
    if q is not None and q > 0:
        out["qty_per_gw"] = q
    f = _txt(s.get("formula"), log, f"{cid}.{sid}.formula")
    if f and f != STD_FORMULA:
        out["formula"] = f
    if isinstance(s.get("scales"), list):
        out["scales"] = [str(x) for x in s["scales"] if isinstance(x, str)]
    if mode == "price" and (str(s.get("sets") or "").lower() == "total" or re.match(r"\s*component total\b", f or "", re.I)):
        out["mode"] = "total"                    # sets the component total; its part is the residual (e.g. Nvidia's margin)
    return out


def _price(p, cid, lane, log):
    if not isinstance(p, dict):
        return None
    tag, date = _norm_tag(p.get("tag")), str(p.get("date") or "").strip()
    if not date or not tag or not _date_ok(date):
        log(f"{cid}: price row {str(p.get('item'))[:40]!r} from {lane} has no date or tag; dropped")
        return None
    item, val = clean_text(p.get("item"), log, f"{cid}.price"), clean_text(p.get("value"), log, f"{cid}.price")
    if not item or val is None:
        return None
    note = clean_text(p.get("note"), log, f"{cid}.price.note")
    return {"item": item, "value": val or "", "date": date, "tag": tag, "src": safe_url(p.get("src"), log, f"{cid}.price"), "note": note or "",
            "lane": lane}


def _trend(t, cid, lane, log):
    if not isinstance(t, dict):
        return None
    pts = []
    for x in t.get("points") or []:
        if isinstance(x, (list, tuple)) and len(x) >= 2 and _num(x[1]) is not None and str(x[0] or "").strip():
            pts.append([str(x[0]).strip(), _num(x[1])])
    pts.sort(key=lambda x: x[0])
    if len(pts) < 2:
        log(f"{cid}: trend from {lane} has fewer than 2 points; dropped")
        return None
    return {"label": _txt(t.get("label"), log, f"{cid}.trend") or "Price", "unit": str(t.get("unit") or "").strip(),
            "points": pts, "src": safe_url(t.get("src"), log, f"{cid}.trend"), "tag": _norm_tag(t.get("tag")) or "P",
            "note": _txt(t.get("note"), log, f"{cid}.trend.note"), "lane": lane}


def _player(p, cid, lane, rot, fund, log):
    if not isinstance(p, dict) or not (p.get("ticker") or p.get("name")):
        return None
    tv = str(p.get("ticker") or "").strip()
    sym, inu = cockpit_symbol(tv, rot) if tv else ("", False)
    row = rot.get(sym) or {}
    out = {"name": _txt(p.get("name"), log, f"{cid}.player") or row.get("name") or sym, "ticker": tv, "sym": sym,
           "in_universe": bool(inu), "role": _txt(p.get("role"), log, f"{cid}.player.role"),
           "share": _txt(p.get("share"), log, f"{cid}.player.share"), "src": safe_url(p.get("src"), log, f"{cid}.player"), "lane": lane}
    if out["share"].strip().lower() in ("n/a", "na", "-", "—", "none", "unknown", "?"):
        out["share"] = ""
    if inu:
        out["live"] = live_row(sym, rot, fund)
    elif tv:
        log(f"{cid}: player {tv} ({out['name']}) has no cockpit row; shown without market numbers")
    return out


def _per(block, log, where):
    if not isinstance(block, dict):
        return {}
    out = {}
    for k in ("value_bn", "low_bn", "high_bn"):
        if _num(block.get(k)) is not None:
            out[k] = _num(block.get(k))
    out["math"] = _txt(block.get("math"), log, where + ".math")
    out["tag"] = _norm_tag(block.get("tag")) or "E"
    return out


def _qty_targets(c):
    """Parts each quantity slider scales: its part + `scales` + parts whose price slider's qty_unit names its unit."""
    for s in c["sliders"]:
        if s["mode"] != "qty":
            continue
        tg = [s["part"]] if s["part"] else []
        tg += s.get("scales") or []
        u = s["unit"].lower()
        if u:
            for o in c["sliders"]:
                if o["mode"] == "price" and u in (o.get("qty_unit") or "").lower():
                    tg.append(o["part"])
        pids = {p["id"] for p in c["parts"]}
        s["scales"] = [x for i, x in enumerate(tg) if x in pids and x not in tg[:i]]


def merge(lanes: list, rot: dict, fund: dict, log=None):
    """(components keyed by id, meta). lanes = load_lanes() output."""
    log = log or Log()
    base = {b[0]: b for b in BASE}
    M = {}
    lane_meta, gaps = [], []
    for fname, doc in lanes:
        lane = str(doc.get("lane") or fname[:-5]).lower()
        comps = dict(doc.get("components") or {})
        if isinstance(doc.get("electricity"), dict):
            comps.setdefault("electricity", doc["electricity"])
        lane_meta.append({"lane": lane, "file": fname, "as_of": str(doc.get("as_of") or ""), "ids": sorted(comps)})
        for g in doc.get("gaps") or []:
            t = clean_text(g, None, "")
            if t:
                gaps.append({"lane": lane, "text": t})
        for raw_id, c in comps.items():
            cid = str(raw_id or "").strip().lower()
            if not cid or not isinstance(c, dict):
                continue
            m = M.get(cid)
            if m is None:
                b = base.get(cid)
                m = M[cid] = {"id": cid, "label": "", "short": SHORT.get(cid, ""), "capex": cid != "electricity",
                              "kind": "opex" if cid == "electricity" else (b[3] if b else "hw"),
                              "lanes": [], "parts": [], "sliders": [], "prices": [], "trends": [], "players": [],
                              "notes": [], "extra": {}, "_per": []}
            m["lanes"].append(lane)
            lab = _txt(c.get("label"), log, f"{cid}.label")
            if lab and (not m["label"] or OWNER.get(cid) == lane):
                m["label"] = lab
            per = _per(c.get("per_gw") if cid != "electricity" else (c.get("per_year") or c.get("per_gw")), log, cid)
            parts = [x for x in (_part(p, cid, lane, log) for p in c.get("parts") or []) if x]
            have = {p["id"] for p in m["parts"]}
            for p in parts:
                if p["id"] in have:
                    log(f"{cid}: part {p['id']} given by two lanes; kept the first ({m['parts'][0]['lane']})")
                    continue
                m["parts"].append(p)
                have.add(p["id"])
            psum = sum(p["value_bn"] for p in parts)
            stated = per.get("value_bn")
            if not parts and stated is not None and cid != "electricity":
                m["parts"].append({"id": f"{cid}_{lane}", "label": lab or SHORT.get(cid, cid), "value_bn": round(stated, 4),
                                   "math": per.get("math", ""), "tag": per.get("tag", "E"), "lane": lane})
                psum = stated
            elif parts and stated is not None and abs(stated - psum) > TOL * max(abs(psum), 1e-9):
                log(f"{cid}: {lane} states per_gw ${stated:g}B but its parts sum to ${psum:.3f}B (>2%); the parts win")
            m["_per"].append({"lane": lane, "stated": stated, "sum": psum, "low": per.get("low_bn"), "high": per.get("high_bn"),
                              "math": per.get("math", ""), "tag": per.get("tag", "E")})
            for s in c.get("sliders") or []:
                x = _slider(s, cid, lane, log)
                if x and x["id"] not in {y["id"] for y in m["sliders"]}:
                    m["sliders"].append(x)
            seen = {(p["item"], p["date"], p["value"]) for p in m["prices"]}
            for p in c.get("prices") or []:
                x = _price(p, cid, lane, log)
                if x and (x["item"], x["date"], x["value"]) not in seen:
                    m["prices"].append(x)
                    seen.add((x["item"], x["date"], x["value"]))
            for t in ([c.get("trend")] if isinstance(c.get("trend"), dict) else []) + [t for t in c.get("trends") or [] if isinstance(t, dict)]:
                x = _trend(t, cid, lane, log)
                if x:
                    m["trends"].append(x)
            by = {p["sym"] or p["name"]: p for p in m["players"]}
            for p in c.get("players") or []:
                x = _player(p, cid, lane, rot, fund, log)
                if not x:
                    continue
                k = x["sym"] or x["name"]
                if k in by:
                    if x["role"] and x["role"] not in by[k]["role"]:
                        by[k]["role"] = (by[k]["role"] + " · " + x["role"]).strip(" ·")
                    continue
                m["players"].append(x)
                by[k] = x
            for n in c.get("notes") or []:
                t = clean_text(n, log, f"{cid}.note")
                if t and t not in m["notes"]:
                    m["notes"].append(t)
            for k, v in c.items():                 # lane extras (e.g. network's cpo_alternative): small dicts passed through
                if k in ("label", "per_gw", "per_year", "parts", "sliders", "prices", "trend", "trends", "players", "notes"):
                    continue
                if isinstance(v, dict) and k not in m["extra"]:
                    ex = {}
                    for kk, vv in v.items():
                        if _fin(vv):
                            ex[kk] = vv
                        elif isinstance(vv, str):
                            t = clean_text(vv, log, f"{cid}.{k}")
                            if t:
                                ex[kk] = t
                    if ex:
                        ex["title"] = k.replace("_", " ")
                        m["extra"][k] = ex

    for cid, m in M.items():
        pids = {p["id"] for p in m["parts"]}
        keep = []
        for s in m["sliders"]:
            if cid == "electricity":
                s["part"] = ""
            elif s["part"] not in pids:
                if len(m["parts"]) == 1:
                    s["part"] = m["parts"][0]["id"]
                else:
                    log(f"{cid}: slider {s['id']} points at unknown part {s['part']!r}; dropped")
                    continue
            if s["mode"] in ("price", "total") and cid != "electricity":
                p = next(p for p in m["parts"] if p["id"] == s["part"])
                b = s["default"] * s["qty_per_gw"] / 1e9
                ref = sum(x["value_bn"] for x in m["parts"]) if s["mode"] == "total" else p["value_bn"]
                if abs(b - ref) > TOL * max(abs(ref), 1e-9) + 0.005:
                    log(f"{cid}: slider {s['id']} default × qty = ${b:.3f}B vs {'the component' if s['mode'] == 'total' else 'part ' + p['id']} ${ref:g}B")
            keep.append(s)
        m["sliders"] = keep
        _qty_targets(m)
        if cid == "electricity":
            per = m["_per"][0] if m["_per"] else {}
            m["per_year"] = {"value_bn": _r(per.get("stated")), "math": per.get("math", ""), "tag": per.get("tag", "E")}
        else:
            val = sum(p["value_bn"] for p in m["parts"])
            lo = hi = 0.0
            for q in m["_per"]:
                k = (q["sum"] / q["stated"]) if (q["stated"] and abs(q["stated"] - q["sum"]) > TOL * max(abs(q["sum"]), 1e-9)) else 1.0
                lo += (q["low"] * k) if q["low"] is not None else q["sum"]
                hi += (q["high"] * k) if q["high"] is not None else q["sum"]
            maths = [q["math"] for q in m["_per"] if q["math"]]
            own = next((q for q in m["_per"] if q["lane"] == OWNER.get(cid)), m["_per"][0] if m["_per"] else {})
            m["per_gw"] = {"value_bn": _r(val), "low_bn": _r(min(lo, val)), "high_bn": _r(max(hi, val)),
                           "math": " + ".join(maths) if len(maths) > 1 else (maths[0] if maths else ""),
                           "tag": own.get("tag", "E")}
        m["label"] = m["label"] or (base[cid][1] if cid in base else cid.replace("_", " ").capitalize())
        m["short"] = m["short"] or m["label"].split(" ")[0]
        m["players"].sort(key=lambda p: -((p.get("live") or {}).get("mcap_b") or 0))
        m["prices"].sort(key=lambda p: p["date"], reverse=True)
        del m["_per"]
        if not m["extra"]:
            del m["extra"]
        for k in ("parts", "prices", "trends", "players"):     # the lane is kept once per component, not per row
            for x in m[k]:
                x.pop("lane", None)
        for x in m["sliders"]:
            x.pop("lane", None)

    for cid, lab, v, kind in BASE:                 # capex ids no lane covers yet: the base split, so totals stay whole
        if cid not in M:
            M[cid] = {"id": cid, "label": lab, "short": SHORT.get(cid, lab), "capex": True, "kind": kind, "stub": True,
                      "lanes": [], "per_gw": {"value_bn": v, "low_bn": v, "high_bn": v,
                                              "math": "base split; the research lane has not landed yet", "tag": "E"},
                      "parts": [], "sliders": [], "prices": [], "trends": [], "players": [], "notes": []}
    order = [c for c in BASE_IDS if c in M] + sorted(c for c in M if c not in BASE_IDS and M[c]["capex"])
    if "electricity" in M:
        order.append("electricity")
    cap = [M[c] for c in order if M[c]["capex"]]
    tot = sum(c["per_gw"]["value_bn"] for c in cap)
    meta = {"order": order, "lanes": lane_meta, "missing": [c for c in BASE_IDS if M[c].get("stub")],
            "total_bn": _r(tot), "hw_bn": _r(sum(c["per_gw"]["value_bn"] for c in cap if c["kind"] == "hw")),
            "inf_bn": _r(sum(c["per_gw"]["value_bn"] for c in cap if c["kind"] != "hw")),
            "base_bn": sum(b[2] for b in BASE), "gaps": gaps, "warnings": len(log.items),
            "gw_basis": "1 GW of critical IT, GB300 NVL72 (~476k GPUs at ~2.1 kW all-in; grid power 1.25 GW)"}
    for c in cap:
        c["share"] = _r(c["per_gw"]["value_bn"] / tot, 4) if tot else None
    return {c: M[c] for c in order}, meta


def build_block(folder=None, rot=None, fund=None, log=None):
    log = log or Log()
    return merge(load_lanes(folder, log), rot or {}, fund or {}, log)


def main(argv=None) -> int:                      # pragma: no cover - manual summary
    import argparse
    ap = argparse.ArgumentParser(description="summarise the component lane files (writes nothing)")
    ap.add_argument("--dir", default=str(COMP_DIR))
    a = ap.parse_args(argv)
    web = ROOT / "web" / "data"

    def rows(p):
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f).get("rows")
        except (OSError, ValueError):
            return {}
        return d if isinstance(d, dict) else {r["symbol"]: r for r in d or [] if isinstance(r, dict) and r.get("symbol")}
    comps, meta = build_block(a.dir, rows(web / "rotation.json"), rows(web / "fundamentals.json"))
    print("lanes: " + (", ".join(f"{x['lane']} ({x['file']})" for x in meta["lanes"]) or "none"))
    for cid in meta["order"]:
        c = comps[cid]
        v = (c.get("per_gw") or c.get("per_year") or {}).get("value_bn")
        print(f"  {cid:10} {'stub ' if c.get('stub') else ''}${v}B  parts {len(c['parts'])} sliders {len(c['sliders'])} "
              f"prices {len(c['prices'])} trends {len(c['trends'])} players {len(c['players'])} "
              f"({sum(1 for p in c['players'] if p['in_universe'])} in universe)")
    print(f"total ${meta['total_bn']}B per GW (base {meta['base_bn']:g}); missing: {', '.join(meta['missing']) or 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
