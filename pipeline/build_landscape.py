#!/usr/bin/env python3
"""build_landscape.py — sector landscapes for Competitor Analysis (2026-11-30, brief state/briefs/sector-landscape.md).

A landscape is one sector drawn whole: its layers (who makes what, how each is paid), every company in them, who pays whom,
who competes with whom, the risks, and the sector report behind it. The research is a curated ledger per sector,
state/landscapes/<id>.json (schema landscape-v1, written by that research project's export script; the contract is in the
brief). This script checks each ledger, joins today's TradingView rows already in web/data and writes three files:

  web/data/landscapes.json            the index: sectors, and by {SYM: [[sector, company id], ..]} (aliases included).
                                      Top-level, so the freshness monitor ages it by prices_as_of.
  web/data/landscape/<id>.json        the core: layers, companies (live prices, map size, layer cells, read), money links, risk map
  web/data/landscape/<id>.report.json the rest of the report, read by the All companies board only

Recomputed every run ($B unless noted):
  live.ev     a company with read.join "compute" uses the AI compute tab's own enterprise value, so the two pages agree;
              any other listed company = market cap + bridge (EV minus market cap at its last balance sheet)
  size        the map's bar: live.ev (market cap when there is no bridge, the last closed round when unlisted), less `carve`
  cells       every column of the company's layer: a ledger fact, a live field, the read, or num ÷ den × mul
  read        needs ÷ has − 1. Joined names take needs, has and the word from compute.json and add what the price needed at
              the highest close of the past year (today's share count and balance sheet, so an estimate). Other names:
              needs = alpha + beta × value
  story.paths closes indexed to 100 on the first session on or after story.start (data/ohlcv.parquet, then benchmarks),
              leaving out the sessions in story.skip (days whose stored closes are known to be wrong)

No fair values, targets, upside or consensus. The read is a reverse read: what the price needs, beside what is delivered.
A bad ledger keeps that sector's last good files; a missing price file keeps everything. Both exit 1 (the nightly run logs
a WARN and carries on).

Usage:
  python3 pipeline/build_landscape.py            # build every sector
  python3 pipeline/build_landscape.py --check    # validate the ledgers, build in memory, print a summary, write nothing
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import build_compute_econ as CE  # noqa: E402  (stdlib-only: the implied-price maths, file helpers, atomic writes)

LEDGERS = ROOT / "state" / "landscapes"
WEB = ROOT / "web" / "data"
DL_DIR = ROOT / "web" / "downloads"
OHLCV = ROOT / "data" / "ohlcv.parquet"
BENCH = ROOT / "data" / "benchmarks.parquet"
SCHEMA = "landscape-v1"
TAGS = ("R", "G", "P", "E")
FMTS = ("usd_b", "usd_m", "x", "pct", "mw", "int", "txt", "date")
FROMS = ("fact", "live", "read", "calc")
KINDS = ("rent", "lease", "backstop", "investment", "supply")
LIVE_KEYS = ("close", "mcap", "ev", "off_high", "r_1m", "r_3m", "ytd", "pe", "fwd_pe", "ev_s", "rev_g")
READ_KEYS = ("needs", "has", "gap", "word", "plan", "peak")
CORE = ("schema", "id", "label", "title", "as_of", "verdict", "reads", "layers", "links", "riskmap", "conc")
REPORT = ("chain", "grids", "market", "story", "debates", "dates", "kills", "helps", "deals", "method", "sources")
ID_RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
URL_RX = re.compile(r"^https?://[^\s<>\"']+$")
DAY_RX = re.compile(r"^\d{4}-\d{2}(-\d{2})?$")
BANNED = re.compile(r"price target|fair value|\bupside\b|undervalued|overvalued|consensus estimate|\b(buy|sell) rating", re.I)
LIVE_TOKEN = re.compile(r"\{live:(off_high_avg|mcap_sum|ev_sum):([A-Za-z0-9.,_-]+)\}")


def fin(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def rnd(x, d=2):
    return round(float(x), d) if fin(x) else None


def fval(f):
    """A fact's number, or None."""
    return f.get("v") if isinstance(f, dict) and fin(f.get("v")) else None


# ───────────────────────────── the contract ─────────────────────────────
def check_fact(where: str, f, err: list, need_src: bool = True) -> None:
    if not isinstance(f, dict):
        err.append(f"{where}: a fact must be an object, got {type(f).__name__}")
        return
    v = f.get("v")
    if v is not None and not fin(v):
        err.append(f"{where}: v must be a number or null, got {v!r}")
    has = v is not None or bool(f.get("t"))
    if has and f.get("tag") not in TAGS:
        err.append(f"{where}: tag {f.get('tag')!r} is not one of {', '.join(TAGS)}")
    src = f.get("src")
    if src and not URL_RX.match(str(src)):
        err.append(f"{where}: src is not an http(s) link: {src!r}")
    if has and need_src and not src and not (f.get("tag") == "E" and f.get("note")):
        err.append(f"{where}: a stated figure needs a source (an estimate may give its working in note instead)")


def _words(s) -> int:
    return len(str(s or "").split())


def validate(L: dict) -> tuple[list, list]:
    """(errors, warnings) for one ledger. An error keeps the sector's last good files; a warning is a style limit."""
    err, warn = [], []
    if L.get("schema") != SCHEMA:
        return [f"schema is {L.get('schema')!r}, expected {SCHEMA}"], warn
    for k in ("id", "label", "title", "as_of", "layers", "companies", "links"):
        if not L.get(k) and not (k == "links" and L.get(k) == []):
            err.append(f"missing {k}")
    if err:
        return err, warn
    if not ID_RX.match(str(L["id"])):
        err.append(f"id {L['id']!r} is not a plain id")
    try:
        dt.date.fromisoformat(str(L["as_of"]))
    except ValueError:
        err.append(f"as_of {L['as_of']!r} is not a date")

    layers = {}
    for lay in L["layers"]:
        lid = lay.get("id")
        if not lid or lid in layers:
            err.append(f"layer id {lid!r} is missing or repeated")
            continue
        layers[lid] = lay
        for k, n in (("role", 16), ("pay", 8), ("risk", 10)):
            if _words(lay.get(k)) > n:
                warn.append(f"layer {lid}: {k} has {_words(lay.get(k))} words (limit {n})")
        ks = set()
        for c in lay.get("cols") or []:
            w = f"layer {lid} column {c.get('k')!r}"
            if not c.get("k") or c["k"] in ks:
                err.append(f"{w}: missing or repeated")
            ks.add(c.get("k"))
            if not c.get("lab"):
                err.append(f"{w}: no label")
            if c.get("f") not in FMTS:
                err.append(f"{w}: format {c.get('f')!r}")
            if c.get("from") not in FROMS:
                err.append(f"{w}: from {c.get('from')!r}")
            if c.get("from") == "live" and c.get("k") not in LIVE_KEYS:
                err.append(f"{w}: no such live field")
            if c.get("from") == "read" and c.get("k") not in READ_KEYS:
                err.append(f"{w}: no such read field")
            calc = c.get("calc") or {}
            if c.get("from") == "calc" and not (calc.get("num") and calc.get("den")):
                err.append(f"{w}: calc needs num and den")
        sk = (lay.get("sort") or {}).get("k")
        if sk and sk not in ks and sk not in LIVE_KEYS:
            err.append(f"layer {lid}: sorts by {sk!r}, which is not one of its columns")

    ids, syms = {}, {}
    for c in L["companies"]:
        cid = c.get("id")
        if not cid or not ID_RX.match(str(cid)) or cid in ids:
            err.append(f"company id {cid!r} is missing, unsafe or repeated")
            continue
        ids[cid] = c
        if c.get("layer") not in layers:
            err.append(f"{cid}: unknown layer {c.get('layer')!r}")
        if not c.get("name"):
            err.append(f"{cid}: no name")
        for s in [c.get("sym"), *(c.get("alias") or [])]:
            if s and s in syms:
                err.append(f"{cid}: symbol {s} is already used by {syms[s]}")
            elif s:
                syms[s] = cid
        if _words(c.get("role")) > 18:
            warn.append(f"{cid}: role has {_words(c.get('role'))} words (limit 18)")
        for k, f in (c.get("facts") or {}).items():
            check_fact(f"{cid}.{k}", f, err)
        for k in ("bridge", "value", "carve"):
            if c.get(k) is not None:
                check_fact(f"{cid}.{k}", c[k], err)
        if c.get("value") and c.get("sym"):
            err.append(f"{cid}: a listed company takes its size from the market, not a private round")
        rd = c.get("read")
        if rd:
            if rd.get("join"):
                if rd["join"] != "compute":
                    err.append(f"{cid}: read.join {rd['join']!r}")
            else:
                if not (fin(rd.get("alpha")) and fin(rd.get("beta")) and rd.get("on") in ("ev", "mcap")):
                    err.append(f"{cid}: read needs on (ev or mcap), alpha and beta")
                check_fact(f"{cid}.read.has", rd.get("has"), err)
        if len(c.get("risks") or []) > 3 or len(c.get("watch") or []) > 3:
            err.append(f"{cid}: at most 3 risks and 3 dates")
        for i, x in enumerate(c.get("risks") or []):
            if not x.get("t") or x.get("tag") not in TAGS or not URL_RX.match(str(x.get("src") or "")):
                err.append(f"{cid}.risks[{i}]: needs t, a tag and a source link")
            if _words(x.get("t")) > 14:
                warn.append(f"{cid}.risks[{i}]: {_words(x.get('t'))} words (limit 14)")
        for i, x in enumerate(c.get("watch") or []):
            if not x.get("d") or not x.get("t"):
                err.append(f"{cid}.watch[{i}]: needs d and t")
            if x.get("src") and not URL_RX.match(str(x["src"])):
                err.append(f"{cid}.watch[{i}]: src is not an http(s) link")
    for cid, c in ids.items():
        bad = [r for r in c.get("rivals") or [] if r not in ids or r == cid]
        if bad:
            err.append(f"{cid}: rivals not in this landscape: {', '.join(map(str, bad))}")
    for i, k in enumerate(L["links"]):
        a, b = k.get("from") or k.get("from_name"), k.get("to") or k.get("to_name")
        w = f"links[{i}] {a}→{b}"
        if not a or not b or (k.get("from") and k.get("from_name")) or (k.get("to") and k.get("to_name")):
            err.append(f"{w}: each end is a company id or a name for a party outside the landscape, never both")
        if any(x and x not in ids for x in (k.get("from"), k.get("to"))) or not (k.get("from") or k.get("to")) or a == b:
            err.append(f"{w}: needs two different ends, at least one of them a company of this landscape")
        if k.get("kind") not in KINDS:
            err.append(f"{w}: kind {k.get('kind')!r}")
        if k.get("bn") is not None and not (fin(k["bn"]) and k["bn"] > 0):
            err.append(f"{w}: bn must be a positive number or null")
        if not k.get("label") or k.get("tag") not in TAGS or not URL_RX.match(str(k.get("src") or "")):
            err.append(f"{w}: needs a label, a tag and a source link")
    rm = L.get("riskmap")
    if rm:
        if len(rm.get("quads") or []) != 4:
            err.append("riskmap: needs four corner labels")
        for p in rm.get("pts") or []:
            if p.get("id") and p["id"] not in ids:
                err.append(f"riskmap: unknown company {p['id']!r}")
            if not p.get("id") and not p.get("label"):
                err.append("riskmap: a point needs an id or a label")
            if not all(fin(p.get(a)) and 0 <= p[a] <= 10 for a in ("x", "y")):
                err.append(f"riskmap: {p.get('id') or p.get('label')} is outside 0–10")
    for x in L.get("conc") or []:
        if x.get("id") not in ids or not fin(x.get("share")) or not 0 < x["share"] <= 100:
            err.append(f"conc: bad row {x.get('id')!r}")
        check_fact(f"conc.{x.get('id')}", {"v": x.get("share"), "tag": x.get("tag"), "src": x.get("src"), "note": x.get("note")}, err)
    for x in L.get("debates") or []:
        if not (fin(x.get("lean")) and 0 <= x["lean"] <= 1 and x.get("bull") and x.get("bear") and x.get("read")):
            err.append(f"debate {x.get('k')!r}: needs lean 0–1, bull, bear and read")
        for s in x.get("src") or []:
            if not URL_RX.match(str(s)):
                err.append(f"debate {x.get('k')!r}: bad source link")
    for x in L.get("dates") or []:
        if not DAY_RX.match(str(x.get("d") or "")) or not x.get("t"):
            err.append(f"dates: {x.get('d')!r} needs a YYYY-MM or YYYY-MM-DD date and a title")
        if any(i not in ids for i in x.get("ids") or []):
            err.append(f"dates: {x.get('t')!r} names a company that is not here")
    for x in L.get("chain") or []:
        if x.get("layer") and x["layer"] not in layers:
            err.append(f"chain {x.get('k')!r}: unknown layer {x['layer']!r}")
    for g in L.get("grids") or []:
        if len(g.get("cells") or []) != len(g.get("rows") or []) or any(len(r) != len(g.get("cols") or []) for r in g.get("cells") or []):
            err.append(f"grid {g.get('id')!r}: cells do not match its rows and columns")
        if g.get("f") not in FMTS:
            err.append(f"grid {g.get('id')!r}: format {g.get('f')!r}")
    for x in L.get("sources") or []:
        if not x.get("t") or not URL_RX.match(str(x.get("u") or "")):
            err.append(f"sources: {x.get('t')!r} needs a title and an http(s) link")
    story = L.get("story")
    if story and not all(DAY_RX.match(str(d)) for d in story.get("skip") or []):
        err.append("story: skip must list dates")
    if story and not (story.get("start") and story.get("lines") and all(e.get("d") and e.get("t") for e in story.get("events") or [])):
        err.append("story: needs start, lines, and a date and title on every event")
    m = BANNED.search(json.dumps(L, ensure_ascii=False))
    if m:
        err.append(f"wording the site does not use: {m.group(0)!r}")
    return err, warn


# ───────────────────────────── live joins ─────────────────────────────
def live_of(sym, rot: dict, fund: dict) -> dict:
    """Today's Markets figures for one symbol ($B and %); a field Markets lacks is null."""
    r, f = rot.get(sym) or {}, fund.get(sym) or {}
    mcap = r.get("mcap") if fin(r.get("mcap")) else f.get("mcap")
    return {"close": rnd(r.get("close")), "mcap": rnd(mcap / 1e9, 3) if fin(mcap) and mcap > 0 else None, "ev": None,
            "off_high": rnd(r.get("from_52w_high")), "r_1m": rnd(r.get("r_1m")), "r_3m": rnd(r.get("r_3m")),
            "ytd": rnd(r.get("ytd")), "pe": rnd(f.get("pe")), "fwd_pe": rnd(f.get("fwd_pe")),
            "ev_s": rnd(f.get("ev_s")), "rev_g": rnd(f.get("rev_g"))}


def joined_read(sym: str, comp: dict, live: dict, peak) -> dict | None:
    """The AI compute tab's own read for one neocloud, plus the rent its price needed at the year's highest close."""
    co = (comp.get("companies") or {}).get(sym)
    if not co:
        return None
    calc, model = co.get("calc") or {}, comp.get("model") or {}
    inp = (model.get("implied_inputs") or {}).get(sym)
    out = {"needs": calc.get("implied_fleet"), "has": co.get("delivered_per_mw"), "gap": calc.get("gap"),
           "word": calc.get("read"), "plan": calc.get("implied_plan"), "basis": co.get("delivered_basis"),
           "est": "(E" in str(co.get("delivered_basis") or ""), "peak": None, "peak_close": None, "peak_d": None}
    mc, ev, close = calc.get("mcap"), calc.get("ev"), live.get("close")
    if peak and inp and all(fin(x) for x in (mc, ev, close)) and close > 0:
        ev_pk = ev - mc + mc * peak[1] / close
        out["peak"] = rnd(CE.implied_price(ev_pk, inp, model["A"], model["dep"], fleet=True))
        out["peak_d"], out["peak_close"] = peak[0], rnd(peak[1])
    return out


def linear_read(rd: dict, live: dict, peak) -> dict:
    """needs = alpha + beta × value ($B); has is a ledger fact. The gap is needs ÷ has − 1."""
    val, has = live.get(rd["on"]), fval(rd.get("has"))
    needs = rd["alpha"] + rd["beta"] * val if fin(val) else None
    gap = rnd(needs / has - 1, 4) if fin(needs) and fin(has) and has > 0 else None       # the word follows the gap as published
    out = {"needs": rnd(needs), "has": has, "gap": gap, "word": CE.read_of(gap) if fin(gap) else None, "plan": None,
           "basis": (rd.get("has") or {}).get("basis"), "est": (rd.get("has") or {}).get("tag") == "E",
           "peak": None, "peak_close": None, "peak_d": None}
    mc, close = live.get("mcap"), live.get("close")
    if peak and all(fin(x) for x in (val, mc, close)) and close > 0:
        out["peak"] = rnd(rd["alpha"] + rd["beta"] * (val - mc + mc * peak[1] / close))
        out["peak_d"], out["peak_close"] = peak[0], rnd(peak[1])
    return out


def size_of(c: dict, live: dict) -> dict:
    if fin(live.get("ev")):
        v, kind = live["ev"], "ev"
    elif fin(live.get("mcap")):
        v, kind = live["mcap"], "mcap"
    elif fval(c.get("value")) is not None:
        v, kind = fval(c["value"]), "value"
    else:
        return {"v": None, "kind": None, "note": ""}
    cut = fval(c.get("carve"))
    note = ""
    if cut is not None and kind != "value":
        v, note = v - cut, str(c["carve"].get("note") or "")
    return {"v": rnd(v, 3) if v > 0 else None, "kind": kind, "note": note}


def cells_of(c: dict, lay: dict, live: dict, read: dict | None) -> dict:
    facts = c.get("facts") or {}

    def num(k):
        return live[k] if k in live else fval(facts.get(k))

    out = {}
    for col in lay.get("cols") or []:
        k, how = col["k"], col["from"]
        if how == "fact":
            f = facts.get(k) or {}
            out[k] = f.get("v") if fin(f.get("v")) else (f.get("t") or None)
        elif how == "live":
            out[k] = live.get(k)
        elif how == "read":
            out[k] = (read or {}).get(k)
        else:
            a, b = num(col["calc"]["num"]), num(col["calc"]["den"])
            out[k] = rnd(a / b * (col["calc"].get("mul") or 1), 3) if fin(a) and fin(b) and b > 0 else None
    return out


def closes(symbols, since: dt.date, paths=(OHLCV, BENCH)) -> dict:
    """{symbol: [(iso date, close), ..]} from `since` on. Symbol-sorted parquet: only row groups that can hold a wanted
    symbol are read, filtered in Arrow. The first file that has a symbol wins. Any failure leaves that file out."""
    want, out = set(symbols), {}
    try:
        import pyarrow as pa
        import pyarrow.compute as pc
        import pyarrow.parquet as pq
    except ImportError:
        return out
    for path in paths:
        todo = sorted(want - set(out))
        if not todo or not Path(path).exists():
            continue
        try:
            pf = pq.ParquetFile(path)
            si, vs, got = pf.schema_arrow.get_field_index("symbol"), pa.array(todo, type=pa.string()), {}
            for i in range(pf.metadata.num_row_groups):
                st = pf.metadata.row_group(i).column(si).statistics
                if st is not None and st.has_min_max and not any(str(st.min) <= w <= str(st.max) for w in todo):
                    continue
                t = pf.read_row_group(i, columns=["symbol", "date", "close"])
                t = t.filter(pc.is_in(t["symbol"].cast(pa.string()), value_set=vs))
                for s, d, v in zip(t["symbol"].to_pylist(), t["date"].to_pylist(), t["close"].to_pylist()):
                    day = d.date() if hasattr(d, "date") else dt.date.fromisoformat(str(d)[:10])
                    if day >= since and fin(v) and v > 0:
                        got.setdefault(str(s), []).append((day.isoformat(), float(v)))
            out.update({s: sorted(v) for s, v in got.items()})
        except Exception as e:  # noqa: BLE001 — a price file we cannot read costs the chart, never the run
            print(f"WARN: build_landscape: {Path(path).name} unreadable ({e.__class__.__name__})", file=sys.stderr)
    return out


def peak_of(bars, asof: dt.date):
    """(date, close) of the highest close in the year to `asof`, or None."""
    lo, hi = (asof - dt.timedelta(days=365)).isoformat(), asof.isoformat()
    win = [b for b in bars or [] if lo <= b[0] <= hi]
    return max(win, key=lambda b: b[1]) if win else None


def index_path(bars, start: str, skip=()):
    win = [b for b in bars or [] if b[0] >= start and b[0] not in skip]
    return [[d, round(v / win[0][1] * 100, 1)] for d, v in win] if win else []


# ───────────────────────────── one sector ─────────────────────────────
def report_block(rep: dict, dl_dir: Path) -> dict:
    """The report's links: the newest file matching each pattern. A missing file has no entry, so its button does not show."""
    items = []
    for kind, label, fmt in (("pdf", "Report", "PDF"), ("xlsx", "Workbook", "Excel")):
        pat = rep.get(kind)
        files = sorted(p for p in dl_dir.glob(pat) if p.is_file() and p.stat().st_size > 0) if pat else []
        if not files:
            continue
        p = files[-1]
        it = {"kind": kind, "href": "downloads/" + p.name, "file": p.name, "label": label, "fmt": fmt,
              "bytes": p.stat().st_size, "size": CE.human_size(p.stat().st_size)}
        n = CE.pdf_pages(p) if kind == "pdf" else None
        items.append({**it, "pages": n} if n else it)
    return {"title": rep.get("title"), "date": rep.get("date"), "page": rep.get("page"), "items": items}


def fill_tokens(obj, by_id: dict):
    """Replace {live:…} tokens in any string. A value that cannot be worked out reads "not available", never a blank."""
    if isinstance(obj, dict):
        return {k: fill_tokens(v, by_id) for k, v in obj.items()}
    if isinstance(obj, list):
        return [fill_tokens(v, by_id) for v in obj]
    if not isinstance(obj, str) or "{live:" not in obj:
        return obj

    def sub(m):
        key = {"off_high_avg": "off_high", "mcap_sum": "mcap", "ev_sum": "ev"}[m.group(1)]
        vals = [by_id[i]["live"].get(key) for i in m.group(2).split(",") if i in by_id]
        if not vals or len(vals) != len(m.group(2).split(",")) or not all(fin(v) for v in vals):
            return "not available"
        if key == "off_high":
            return f"{sum(vals) / len(vals):.0f}%".replace("-", "−")
        tot = sum(vals)
        return f"${tot / 1000:.2f}T" if tot >= 1000 else f"${tot:.1f}B"

    return LIVE_TOKEN.sub(sub, obj)


def build_one(L: dict, rot: dict, fund: dict, comp: dict, prices_as_of: str, bars: dict, dl_dir: Path = DL_DIR) -> tuple[dict, dict]:
    asof = dt.date.fromisoformat(prices_as_of)
    layers = {x["id"]: x for x in L["layers"]}
    cos = []
    for c in L["companies"]:
        live = live_of(c.get("sym"), rot, fund) if c.get("sym") else dict.fromkeys(LIVE_KEYS)
        rd, pk = c.get("read") or {}, peak_of(bars.get(c.get("sym")), asof)
        joined = rd.get("join") == "compute" and (comp.get("companies") or {}).get(c.get("sym"))
        bridge = fval(c.get("bridge"))
        if joined:
            live["ev"] = rnd((joined.get("calc") or {}).get("ev"))
        elif bridge is not None and fin(live["mcap"]):
            live["ev"] = rnd(live["mcap"] + bridge)
        read = joined_read(c["sym"], comp, live, pk) if joined else (linear_read(rd, live, pk) if "alpha" in rd else None)
        o = {k: v for k, v in c.items() if k not in ("read", "bridge")}
        o.update(live=live, size=size_of(c, live), cells=cells_of(c, layers[c["layer"]], live, read), read=read)
        cos.append(o)
    by_id = {c["id"]: c for c in cos}
    core = {k: L[k] for k in CORE if k in L}
    core.update(prices_as_of=prices_as_of, built=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                companies=cos, report=report_block(L.get("report") or {}, dl_dir))
    rep = {k: L[k] for k in REPORT if k in L}
    rep.update(schema=SCHEMA, id=L["id"], as_of=L["as_of"], prices_as_of=prices_as_of)
    if rep.get("chain"):
        marks = {r.get("label"): r for r in comp.get("chain") or []}
        chain = []
        for r in rep["chain"]:
            m = marks.get(r.get("join")) if r.get("join") else None
            chain.append({**r, "lo": m["lo"], "hi": m["hi"]} if m else dict(r))
        rep["chain"] = chain
    if rep.get("story"):
        st = dict(rep["story"])
        st["paths"] = {s: p for s in st["lines"] for p in [index_path(bars.get(s), st["start"], set(st.get("skip") or []))]
                       if len(p) > 1}
        rep["story"] = st
    return fill_tokens(core, by_id), fill_tokens(rep, by_id)


def index_of(cores: list) -> dict:
    by = {}
    for core in cores:
        for c in core["companies"]:
            for s in [c.get("sym"), *(c.get("alias") or [])]:
                if s:
                    by.setdefault(s, []).append([core["id"], c["id"]])
    return {"schema": SCHEMA, "as_of": max(c["as_of"] for c in cores), "prices_as_of": min(c["prices_as_of"] for c in cores),
            "built": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "sectors": [{"id": c["id"], "label": c["label"], "title": c["title"], "n": len(c["companies"]),
                         "page": c["report"].get("page")} for c in cores],
            "by": dict(sorted(by.items()))}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="validate and build in memory; write nothing")
    ap.add_argument("--ledgers", default=str(LEDGERS))
    ap.add_argument("--web", default=str(WEB))
    ap.add_argument("--downloads", default=str(DL_DIR))
    a = ap.parse_args(argv)
    web = Path(a.web)
    paths = sorted(p for p in Path(a.ledgers).glob("*.json") if not p.name.startswith("."))
    if not paths:
        print("build_landscape: no ledgers; nothing to do")
        return 0
    try:
        rdoc = CE._load_json(web / "rotation.json")
        rot, as_of = CE._rows_by_symbol(rdoc), str(rdoc.get("as_of") or "")[:10]
        dt.date.fromisoformat(as_of)
        fund = CE._rows_by_symbol(CE._load_json(web / "fundamentals.json"))
        comp = CE._load_json(web / "compute.json")
    except (OSError, ValueError) as e:
        print(f"ERROR: build_landscape: price input unreadable ({e}); keeping the last good files", file=sys.stderr)
        return 1
    if not rot:
        print("ERROR: build_landscape: rotation.json has no rows; keeping the last good files", file=sys.stderr)
        return 1

    rc, good = 0, []
    for p in paths:
        try:
            L = CE._load_json(p)
            err, warn = validate(L)
            if not err and L["id"] != p.stem:
                err = [f"id {L['id']!r} does not match the file name"]
        except (OSError, ValueError, AttributeError, TypeError, KeyError) as e:
            err, warn = [f"unreadable: {e.__class__.__name__}: {e}"], []
        for w in warn:
            print(f"note: {p.name}: {w}")
        if err:
            rc = 1
            for x in err[:12]:
                print(f"ERROR: build_landscape: {p.name}: {x}", file=sys.stderr)
            if len(err) > 12:
                print(f"ERROR: build_landscape: {p.name}: and {len(err) - 12} more", file=sys.stderr)
            continue
        good.append(L)

    starts = [dt.date.fromisoformat(L["story"]["start"]) for L in good if L.get("story")]
    since = min([dt.date.fromisoformat(as_of) - dt.timedelta(days=366), *starts])
    want = {c["sym"] for L in good for c in L["companies"] if c.get("sym") and c.get("read")}
    want |= {s for L in good if L.get("story") for s in L["story"]["lines"]}
    bars = closes(want, since)

    cores, reports = [], {}
    for L in good:
        core, rep = build_one(L, rot, fund, comp, as_of, bars, Path(a.downloads))
        missing = [c["sym"] for c in core["companies"] if c.get("sym") and not fin(c["live"]["close"])]
        if missing:
            print(f"note: {L['id']}: no Markets row for {', '.join(missing)}")
        cores.append(core)
        reports[L["id"]] = rep
    # a sector whose ledger is bad today keeps its last good core, so its companies stay in the index
    built = {c["id"] for c in cores}
    for p in paths:
        old = web / "landscape" / f"{p.stem}.json"
        if p.stem not in built and old.exists():
            try:
                cores.append(CE._load_json(old))
            except (OSError, ValueError):
                pass
    cores.sort(key=lambda c: [p.stem for p in paths].index(c["id"]))
    for c in cores:
        reads = [f"{x['id']} {x['read']['gap'] * 100:+.0f}% {x['read']['word']}" for x in c["companies"]
                 if x.get("read") and fin(x["read"].get("gap"))]
        print(f"{c['id']}: {len(c['companies'])} companies, {len(c['layers'])} layers, {len(c['links'])} links, prices {c['prices_as_of']}"
              + (" | " + " · ".join(reads) if reads else "") + ("" if c["id"] in built else " | kept from the last good build"))
    if a.check or not built:
        return rc
    for c in cores:
        if c["id"] in built:
            CE.atomic_write_json(web / "landscape" / f"{c['id']}.json", c)
            CE.atomic_write_json(web / "landscape" / f"{c['id']}.report.json", reports[c["id"]])
    CE.atomic_write_json(web / "landscapes.json", index_of(cores))
    return rc


if __name__ == "__main__":
    sys.exit(main())
