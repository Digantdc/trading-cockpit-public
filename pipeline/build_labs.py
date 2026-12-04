#!/usr/bin/env python3
"""build_labs.py — Competitor Analysis ▸ AI models sub-tab data (2026-11-30, brief state/briefs/ai-models-tab.md).

Reads the research export state/labs/labs.json (schema labs-v1: token prices past and now for Anthropic, OpenAI, Google,
Meta, SpaceXAI and the China open-weight labs; plans and their limits; Artificial Analysis capability rows; the outlook
bands; lab economics) and today's TradingView rows in web/data/rotation.json, and writes ONE file for the UI
(web/company_ai.js): web/data/labs.json, at most 350 KB.

What it checks, adds or drops:
  validate     schema, unique lab ids, the covered ticker -> lab map, tiers, every price's blend = (3 x input + output) / 4
               (USD per 1M tokens, the Artificial Analysis convention; recomputed when missing or more than 0.5% off), and
               the decline fits re-derived from the series: a log-linear fit only where a lab x tier has >= 4 price points
               over >= 1.5 years (an entry that fails that is dropped, a drifted one is replaced)
  slim         drops model notes, API ids, lane names and first-price notes; a later price (a cut or a raise) keeps its
               note, cut to 160 characters; sources keep title, url and date (+ v:false for a lead seen only in search
               results), and only the ones something still cites
  src          integer citations become lane keys (plans and plan events -> L4, lab economics -> L5, capability and
               outlook -> L6, a model's hosts and long-context prices -> the model's own lane); a key with no source
               record is dropped and counted (the export carries no L6 sources yet)
  mkt          live market cap (USD B), close, currency and 1-day move for every listed ticker of a covered lab
  lineup_now   + aa / aa_n (best Artificial Analysis score of that model at any effort, and how many runs) and prev /
               prev_pct (the model it replaced in its tier, launch price vs launch price)
  kpis{lab}    the header tiles: flagship now, change vs the previous flagship, cheapest live model, frontier trend %/yr,
               capability per $ rank (best AA points per $1 of cost per task), best plan value (API value / price)
  fin.rows     + value_b / value_rr: market cap (listed) or the last private valuation, and that / the run-rate (E: cash
               and debt are not netted)

No fair values, price targets or upside: every number is a list price, a lab's own statement, a press figure or our
arithmetic on them (tagged). Stdlib only, < 1 s. On an unreadable or invalid research file the last good
web/data/labs.json is kept and the run exits 1 (run_close_refresh.sh logs a WARN and carries on); an unreadable
rotation.json keeps the last good file's market caps.

Usage:
  python3 pipeline/build_labs.py            # build web/data/labs.json
  python3 pipeline/build_labs.py --check    # build in memory, print the summary, write nothing
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "state" / "labs" / "labs.json"
ROTATION = ROOT / "web" / "data" / "rotation.json"
OUT = ROOT / "web" / "data" / "labs.json"
MAX_BYTES = 350_000
SCHEMA = "labs-v1"
TIERS = ("premium", "frontier", "workhorse", "small")
REQUIRED = ("labs", "covered", "models", "lineup_now", "series", "gen_changes", "vs_ago", "decline", "capability",
            "outlook", "plans", "fin", "verdicts", "sources")
DECLINE_MIN_N, DECLINE_MIN_SPAN = 4, 1.5          # = model_labs.py: a fit needs >= 4 points over >= 1.5 years
BLEND_TOL = 0.005                                 # 0.5% (or half a cent)
NOTE_MAX = 160
FORBIDDEN_KEYS = re.compile(r"fair|target|upside|consensus", re.I)


# ---------------------------------------------------------------- small helpers
def _num(x):
    if isinstance(x, bool):
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def blend(i, o):
    """Artificial Analysis convention: 3 parts input, 1 part output, USD per 1M tokens."""
    i, o = _num(i), _num(o)
    if i is None or o is None:
        return None
    return round((3 * i + o) / 4.0, 4)


def d2y(s):
    """'2024-03-04' | '2024-03' | '2024' -> fractional year (= model_labs.d2y: a missing month is July, a missing day the 15th)"""
    if not s:
        return None
    m = re.match(r"(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?", str(s))
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2) or 7), int(m.group(3) or 15)
    try:
        return y + (dt.date(y, mo, min(d, 28)).timetuple().tm_yday - 1) / 365.25
    except ValueError:
        return y + (mo - 1) / 12.0


def loglin(points):
    """annual % change of a log-linear fit through (year, price) points (= model_labs.loglin)"""
    pts = [(x, math.log(y)) for x, y in points if _num(x) is not None and _num(y) and y > 0]
    if len(pts) < 3:
        return None
    n = len(pts)
    mx = sum(p[0] for p in pts) / n
    my = sum(p[1] for p in pts) / n
    sxx = sum((p[0] - mx) ** 2 for p in pts)
    if sxx <= 0:
        return None
    slope = sum((p[0] - mx) * (p[1] - my) for p in pts) / sxx
    return round((math.exp(slope) - 1) * 100, 1)


def aa_key(s):
    """the join key between an Artificial Analysis row and a list-price model (= model_labs: parentheses dropped)"""
    return re.sub(r"[^a-z0-9.]+", "", re.sub(r"\(.*?\)", "", (s or "").lower()))


def aa_match(a, b):
    """same model: equal keys, or one key extends the other by a word (not a version: 'gpt5' never matches 'gpt5.2')"""
    if not a or not b:
        return False
    if a == b:
        return True
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    return long_.startswith(short) and not re.match(r"[0-9.]", long_[len(short)])


def _round(o):
    """floats to 6 significant figures (4 decimals at 1,000 and above): the export is already rounded, this caps drift"""
    if isinstance(o, float):
        if not math.isfinite(o):
            return None
        return round(o, 4) if abs(o) >= 1000 else float(f"{o:.6g}")
    if isinstance(o, list):
        return [_round(x) for x in o]
    if isinstance(o, dict):
        return {k: _round(v) for k, v in o.items()}
    return o


def _arr(x):
    return x if isinstance(x, list) else []


def _obj(x):
    return x if isinstance(x, dict) else {}


def _cut(s, n=NOTE_MAX):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


# ---------------------------------------------------------------- validate
def validate(doc):
    """(fatal errors, warnings) — a fatal error keeps the last good file"""
    err, warn = [], []
    if not isinstance(doc, dict):
        return ["the research file is not a JSON object"], warn
    if doc.get("schema") != SCHEMA:
        err.append(f"schema {doc.get('schema')!r} is not {SCHEMA!r}")
    for k in REQUIRED:
        if k not in doc:
            err.append(f"missing block {k!r}")
    if err:
        return err, warn
    labs = _arr(doc["labs"])
    ids = [x.get("id") for x in labs if isinstance(x, dict)]
    if not ids or len(ids) != len(set(ids)):
        err.append("lab ids missing or not unique")
    lab_ids = set(ids)
    cov = _obj(doc["covered"])
    if not cov:
        err.append("the covered ticker -> lab map is empty")
    for sym, lab in cov.items():
        if lab not in lab_ids:
            err.append(f"covered {sym} -> unknown lab {lab!r}")
    models = _arr(doc["models"])
    if not models:
        err.append("no models")
    for m in models:
        if m.get("lab") not in lab_ids:
            warn.append(f"model {m.get('id')} has an unknown lab {m.get('lab')!r}")
        if m.get("tier") not in TIERS:
            warn.append(f"model {m.get('id')} has an unknown tier {m.get('tier')!r}")
        if not _arr(m.get("prices")):
            warn.append(f"model {m.get('id')} has no price")
    if not isinstance(doc["series"], dict) or not isinstance(doc["plans"], list) or not isinstance(doc["fin"], dict):
        err.append("series / plans / fin have the wrong type")
    return err, warn


def fix_blends(doc, warn):
    """every price (models, lineup_now, capability rows, series points) carries blend = (3 in + out) / 4"""
    n = 0

    def fix(p, where):
        nonlocal n
        b = blend(p.get("in"), p.get("out"))
        if b is None:
            return
        have = _num(p.get("blend"))
        if have is None or abs(have - b) > max(BLEND_TOL, BLEND_TOL * abs(b)):
            if have is not None:
                warn.append(f"{where}: blend {have} != (3 x {p.get('in')} + {p.get('out')}) / 4 = {b}; recomputed")
            p["blend"] = b
            n += 1

    for m in _arr(doc.get("models")):
        for p in _arr(m.get("prices")):
            fix(p, m.get("id"))
    for x in _arr(doc.get("lineup_now")):
        fix(x, "lineup " + str(x.get("id")))
    for r in _arr(_obj(doc.get("capability")).get("rows")):
        if r.get("in") is not None and r.get("out") is not None:
            fix(r, "capability " + str(r.get("model")))
    for lab, tiers in _obj(doc.get("series")).items():
        for tier, pts in _obj(tiers).items():
            for p in _arr(pts):
                if isinstance(p, list) and len(p) >= 5:
                    b = blend(p[3], p[4])
                    if b is not None and (_num(p[1]) is None or abs(p[1] - b) > max(BLEND_TOL, BLEND_TOL * abs(b))):
                        warn.append(f"series {lab}/{tier} {p[2]}: blend {p[1]} recomputed to {b}")
                        p[1] = b
                        n += 1
    return n


def check_declines(doc, warn):
    """decline = log-linear fits re-derived from the series, only where >= 4 points span >= 1.5 years"""
    want = {}
    for lab, tiers in _obj(doc.get("series")).items():
        for tier, pts in _obj(tiers).items():
            pts = [p for p in _arr(pts) if isinstance(p, list) and len(p) >= 2 and _num(p[0]) is not None]
            if len(pts) >= DECLINE_MIN_N and pts[-1][0] - pts[0][0] >= DECLINE_MIN_SPAN:
                v = loglin([(p[0], p[1]) for p in pts])
                if v is not None:
                    want[(lab, tier)] = {"lab": lab, "tier": tier, "pct_per_year": v, "n": len(pts),
                                         "span": [round(pts[0][0], 3), round(pts[-1][0], 3)]}
    have = {(d.get("lab"), d.get("tier")): d for d in _arr(doc.get("decline")) if isinstance(d, dict)}
    for k, d in have.items():
        if k not in want:
            warn.append(f"decline {k[0]}/{k[1]}: fewer than {DECLINE_MIN_N} points over {DECLINE_MIN_SPAN} years; dropped")
        elif abs((_num(d.get("pct_per_year")) or 0) - want[k]["pct_per_year"]) > 0.5:
            warn.append(f"decline {k[0]}/{k[1]}: {d.get('pct_per_year')}%/yr re-fit to {want[k]['pct_per_year']}%/yr")
    for k in want:
        if k not in have:
            warn.append(f"decline {k[0]}/{k[1]}: missing from the export; fitted here")
    order = [k for k in have if k in want] + [k for k in want if k not in have]
    return [want[k] for k in order]


# ---------------------------------------------------------------- citations
def _keys(src, lane, sources, lost):
    out = []
    for x in _arr(src):
        if isinstance(x, bool):
            continue
        k = x if isinstance(x, str) else f"{lane}:{x}" if isinstance(x, (int, float)) and lane else None
        if isinstance(x, float) and x.is_integer():
            k = f"{lane}:{int(x)}"
        if k and k in sources:
            if k not in out:
                out.append(k)
        elif k:
            lost[k.split(":")[0]] = lost.get(k.split(":")[0], 0) + 1
    return out


def resolve_citations(doc, out, lost):
    """integer citations -> lane keys; unknown keys dropped (counted per lane)"""
    S = _obj(doc.get("sources"))
    for m in out["models"]:
        lane = m.pop("_lane", None)
        m["src"] = _keys(m.get("src"), lane, S, lost)
        for p in m["prices"]:
            p["src"] = _keys(p.get("src"), lane, S, lost)
        for h in m.get("hosted") or []:
            h["src"] = _keys(h.get("src"), lane, S, lost)
        for h in m.get("long_ctx") or []:
            h["src"] = _keys(h.get("src"), lane, S, lost)
    for p in out["plans"]:
        p["src"] = _keys(p.get("src"), "L4", S, lost)
        for x in p.get("limits") or []:
            x["src"] = _keys(x.get("src"), "L4", S, lost)
        for x in p.get("history") or []:
            x["src"] = _keys(x.get("src"), "L4", S, lost)
    for x in out["plan_events"]:
        x["src"] = _keys(x.get("src"), "L4", S, lost)
    for blk in ("usage_share", "token_statements"):
        for x in out["fin"].get(blk) or []:
            x["src"] = _keys(x.get("src"), "L5", S, lost)
    for blk in ("gap_series", "rows"):                       # 2026-11-30: AA rows now carry their L6 citations too
        for x in out["capability"].get(blk) or []:
            x["src"] = _keys(x.get("src"), "L6", S, lost)
    for blk in ("studies", "hardware", "demand"):
        for x in out["outlook"].get(blk) or []:
            x["src"] = _keys(x.get("src"), "L6", S, lost)


def _cited(o, acc):
    if isinstance(o, dict):
        for k, v in o.items():
            if k == "src" and isinstance(v, list):
                acc.update(x for x in v if isinstance(x, str))
            else:
                _cited(v, acc)
    elif isinstance(o, list):
        for x in o:
            _cited(x, acc)
    return acc


def slim_sources(doc, out):
    S = _obj(doc.get("sources"))
    keep = _cited({k: v for k, v in out.items() if k != "sources"}, set())
    res = {}
    for k in sorted(keep, key=lambda s: (s.split(":")[0], int(s.split(":")[1]) if s.split(":")[-1].isdigit() else 0)):
        s = _obj(S.get(k))
        r = {"t": _cut(s.get("t"), 140), "u": s.get("u") if re.match(r"^https?://", str(s.get("u") or "")) else "", "d": s.get("d") or ""}
        if s.get("verified") is False:
            r["v"] = False
        res[k] = r
    return res


# ---------------------------------------------------------------- slim
def slim_models(doc):
    out = []
    for m in _arr(doc.get("models")):
        prices = []
        for i, p in enumerate(_arr(m.get("prices"))):
            q = {k: p.get(k) for k in ("from", "in", "out", "cr", "cw", "batch", "blend", "tag", "src")}
            if p.get("native") not in (None, "", {}):
                q["native"] = p["native"] if isinstance(p["native"], dict) else _cut(p["native"], 120)
            if i > 0 and p.get("note"):
                q["note"] = _cut(p["note"])
            prices.append({k: v for k, v in q.items() if v is not None or k in ("in", "out", "blend")})
        r = {k: m.get(k) for k in ("id", "lab", "model", "tier", "kind", "open", "released", "retired", "ctx_k", "series_ok")}
        r["prices"] = prices
        r["src"] = m.get("src") or []
        if _arr(m.get("hosted")):
            r["hosted"] = [{k: h.get(k) for k in ("host", "date", "in", "out", "cache_read", "src") if h.get(k) is not None}
                           for h in m["hosted"] if isinstance(h, dict)]
        if _arr(m.get("long_ctx")):
            r["long_ctx"] = [{k: h.get(k) for k in ("above_k", "in", "out", "src") if h.get(k) is not None}
                             for h in m["long_ctx"] if isinstance(h, dict)]
        r["_lane"] = m.get("lane")
        out.append(r)
    return out


def slim_plans(doc):
    out = []
    for p in _arr(doc.get("plans")):
        r = {k: p.get(k) for k in ("lab", "plan", "usd_mo", "usd_mo_annual", "mult", "base_plan", "api_lo", "api_hi",
                                   "value_lo", "value_hi", "launched", "retired", "models", "tag", "src")}
        r["note"] = _cut(p.get("note"), 400)
        r["api_note"] = _cut(p.get("api_note"), 400)
        r["limits"] = [{k: x.get(k) for k in ("scope", "window", "value", "unit", "model", "as_of", "tag", "src")}
                       for x in _arr(p.get("limits")) if isinstance(x, dict)]
        r["history"] = [{k: x.get(k) for k in ("date", "change", "effect", "tag", "src", "verified") if x.get(k) is not None}
                        for x in _arr(p.get("history")) if isinstance(x, dict)]
        out.append(r)
    return out


# ---------------------------------------------------------------- live market caps
def _rows_by_symbol(doc):
    rows = doc.get("rows") if isinstance(doc, dict) else None
    if isinstance(rows, dict):
        return rows
    if isinstance(rows, list):
        return {r["symbol"]: r for r in rows if isinstance(r, dict) and r.get("symbol")}
    return {}


def listed_tickers(doc):
    syms = list(_obj(doc.get("covered")))
    for L in _arr(doc.get("labs")):
        for s in _arr(L.get("tickers")):
            if s not in syms:
                syms.append(s)
    return syms


def market_caps(doc, rot, ccy_of):
    out = {}
    for s in listed_tickers(doc):
        r = _obj(rot.get(s))
        mc = _num(r.get("mcap"))
        if not mc or mc <= 0:
            continue
        reg = r.get("region") or ""
        out[s] = {"mcap_b": round(mc / 1e9, 1), "close": _num(r.get("close")), "ccy": ccy_of.get(reg) or ("USD" if reg == "United States" else ""),
                  "r_1d": _num(r.get("r_1d")), "name": r.get("name") or s}
    return out


# ---------------------------------------------------------------- derived: lineup joins, kpis, lab economics
def join_lineup(out):
    rows = [r for r in out["capability"].get("rows") or [] if _num(r.get("score")) is not None]
    by_prev = {}
    for g in out["gen_changes"]:
        by_prev[(g.get("lab"), g.get("tier"), g.get("to"))] = g
    for x in out["lineup_now"]:
        k = aa_key(x.get("model"))
        hits = [r for r in rows if r.get("lab") == x.get("lab") and aa_match(aa_key(r.get("model")), k)]
        if hits:
            best = max(hits, key=lambda r: r["score"])
            x["aa"] = best["score"]
            x["aa_n"] = len(hits)
        g = by_prev.get((x.get("lab"), x.get("tier"), x.get("model")))
        if g:
            x["prev"] = g.get("from")
            x["prev_pct"] = g.get("pct_vs_launch")


def _ydate(y):
    """fractional year -> 'YYYY-MM'"""
    y = _num(y)
    if y is None:
        return None
    yr = int(y)
    mo = min(12, int((y - yr) * 12) + 1)
    return f"{yr}-{mo:02d}"


def kpis(out):
    labs = [L["id"] for L in out["labs"]]
    series = out["series"]
    res = {}
    # capability per $: each lab's best AA points per $1 of cost per task, ranked across every lab on the board
    eff = {}
    for r in out["capability"].get("rows") or []:
        sc, c = _num(r.get("score")), _num(r.get("cost_per_task"))
        if sc is None or not c or c <= 0:
            continue
        ppd = sc / c
        if r.get("lab") not in eff or ppd > eff[r["lab"]]["ppd"]:
            eff[r["lab"]] = {"model": r.get("model"), "score": sc, "cpt": c, "ppd": round(ppd, 2)}
    ranked = sorted(eff, key=lambda k: -eff[k]["ppd"])
    for lab in labs:
        k = {}
        fr = _arr(_obj(series.get(lab)).get("frontier"))
        if fr:
            p = fr[-1]
            k["flag"] = {"model": p[2], "blend": p[1], "in": p[3], "out": p[4], "since": _ydate(p[0])}
            prev = next((q for q in reversed(fr[:-1]) if q[2] != p[2]), None)
            if prev and _num(prev[1]):
                k["flag_prev"] = {"model": prev[2], "blend": prev[1], "in": prev[3], "out": prev[4], "since": _ydate(prev[0]),
                                  "pct": round((p[1] / prev[1] - 1) * 100, 1)}
        va = next((v for v in out["vs_ago"] if v.get("lab") == lab and v.get("tier") == "frontier"), None)
        if va and va.get("y1"):
            k["vs_y1"] = {"model": va["y1"].get("model"), "pct": va["y1"].get("pct")}
        live = [x for x in out["lineup_now"] if x.get("lab") == lab and _num(x.get("blend")) and x["blend"] > 0]
        if live:
            c = min(live, key=lambda x: x["blend"])
            k["cheap"] = {"model": c["model"], "blend": c["blend"], "in": c["in"], "out": c["out"], "tier": c.get("tier")}
        k["n_live"] = len([x for x in out["lineup_now"] if x.get("lab") == lab])
        d = next((d for d in out["decline"] if d["lab"] == lab and d["tier"] == "frontier"), None)
        if d:
            k["trend"] = {"pct_per_year": d["pct_per_year"], "n": d["n"], "span": d["span"]}
        if lab in eff:
            k["cap"] = dict(eff[lab], rank=ranked.index(lab) + 1, of=len(ranked))
        caps = [r for r in out["capability"].get("rows") or [] if r.get("lab") == lab and _num(r.get("score")) is not None]
        if caps:
            b = max(caps, key=lambda r: r["score"])
            k["aa_best"] = {"model": b.get("model"), "score": b["score"], "cpt": _num(b.get("cost_per_task"))}
        pl = [p for p in out["plans"] if p.get("lab") == lab and not p.get("retired") and (_num(p.get("usd_mo")) or 0) > 0
              and _num(p.get("value_hi"))]                                   # plans on sale today
        if pl:
            b = max(pl, key=lambda p: p["value_hi"])
            k["plan"] = {"plan": b.get("plan"), "usd_mo": b["usd_mo"], "value_lo": b.get("value_lo"), "value_hi": b["value_hi"]}
        k["n_plans"] = len([p for p in out["plans"] if p.get("lab") == lab])
        res[lab] = k
    return res


def fin_values(out):
    """fin.rows: value_b = the listed lab's live market cap or the last private valuation; value_rr = that / the run-rate"""
    tick = {L["id"]: _arr(L.get("tickers")) for L in out["labs"]}
    status = {L["id"]: L.get("status") for L in out["labs"]}
    for r in _arr(out["fin"].get("rows")):
        v = _arr(r.get("value"))
        val, tag = None, None
        if v and _num(v[0]) is not None:
            val, tag = _num(v[0]), (v[2] if len(v) > 2 else "")
        elif status.get(r.get("lab")) == "public":
            m = next((out["mkt"][s] for s in tick.get(r.get("lab"), []) if s in out["mkt"]), None)
            if m:
                val, tag = m["mcap_b"], "R"
        if val is not None:
            r["value_b"] = [val, tag or ""]
        rr = _arr(r.get("run_rate"))
        if val is not None and rr and _num(rr[0]):
            r["value_rr"] = round(val / rr[0], 1)


# ---------------------------------------------------------------- build
def build(doc, rot, ccy_of, rot_as_of=None, last_mkt=None):
    """the web file from the research export; raises ValueError on a fatal schema problem"""
    err, warn = validate(doc)
    if err:
        raise ValueError("; ".join(err))
    doc = json.loads(json.dumps(doc))                     # never mutate the caller's copy
    fixed = fix_blends(doc, warn)
    decline = check_declines(doc, warn)
    out = {
        "schema": SCHEMA, "as_of": doc.get("as_of"),
        "labs": [{k: L.get(k) for k in ("id", "name", "tickers", "status", "parent", "note") if L.get(k) is not None}
                 for L in doc["labs"]],
        "covered": dict(doc["covered"]), "cover_note": _obj(doc.get("cover_note")),
        "models": slim_models(doc),
        "lineup_now": [dict(x) for x in _arr(doc.get("lineup_now"))],
        "series": doc["series"], "gen_changes": _arr(doc.get("gen_changes")), "vs_ago": _arr(doc.get("vs_ago")),
        "decline": decline,
        "capability": {k: v for k, v in _obj(doc.get("capability")).items()},
        "outlook": {k: v for k, v in _obj(doc.get("outlook")).items()},
        "plans": slim_plans(doc), "plan_events": [dict(x) for x in _arr(doc.get("plan_events"))],
        "plan_method": doc.get("plan_method") or "", "plan_assumptions": _obj(doc.get("plan_assumptions")),
        "fin": {"rows": [dict(r) for r in _arr(_obj(doc.get("fin")).get("rows"))],
                "usage_share": [dict(x) for x in _arr(_obj(doc.get("fin")).get("usage_share"))],
                "token_statements": [dict(x) for x in _arr(_obj(doc.get("fin")).get("token_statements"))]},
        "verdicts": _obj(doc.get("verdicts")), "gaps": _arr(doc.get("gaps")),
    }
    for r in out["capability"].get("rows") or []:
        if r.get("note"):
            r["note"] = _cut(r["note"], 200)
    lost = {}
    resolve_citations(doc, out, lost)
    out["sources"] = slim_sources(doc, out)
    mkt = market_caps(doc, rot, ccy_of) if rot else {}
    stale = False
    if not mkt and last_mkt:
        mkt, stale = dict(_obj(last_mkt.get("mkt"))), True
        rot_as_of = last_mkt.get("mkt_as_of")
    out["mkt"] = mkt
    out["mkt_as_of"] = rot_as_of
    # as_of is the research export's date; the market fields follow every close. Freshness ages a file by
    # prices_as_of when present (run_status, as compute.json) — without it labs read "stranded" (2026-12-03).
    if rot_as_of:
        out["prices_as_of"] = rot_as_of
    join_lineup(out)
    fin_values(out)
    out["kpis"] = kpis(out)
    out["built"] = {"at": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "blends_fixed": fixed, "warnings": len(warn),
                    "src_lost": lost, "mkt_stale": stale}
    out = _round(out)
    squeeze(out)
    bad = [k for k in _all_keys(out) if FORBIDDEN_KEYS.search(k)]
    if bad:
        raise ValueError(f"fair-value style keys in the output: {sorted(set(bad))}")
    return out, warn


def _all_keys(o, acc=None):
    acc = [] if acc is None else acc
    if isinstance(o, dict):
        for k, v in o.items():
            acc.append(k)
            _all_keys(v, acc)
    elif isinstance(o, list):
        for x in o:
            _all_keys(x, acc)
    return acc


def dumps(o):
    return json.dumps(o, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def squeeze(out):
    """over the size cap: drop the least-used detail first (hosts, long-context tiers, later-price notes)"""
    steps = (lambda: [m.pop("hosted", None) for m in out["models"]],
             lambda: [m.pop("long_ctx", None) for m in out["models"]],
             lambda: [p.pop("note", None) for m in out["models"] for p in m["prices"]],
             lambda: [r.pop("note", None) for r in out["capability"].get("rows") or []])
    for s in steps:
        if len(dumps(out).encode("utf-8")) <= MAX_BYTES:
            return
        s()
        out["built"]["squeezed"] = out["built"].get("squeezed", 0) + 1
    n = len(dumps(out).encode("utf-8"))
    if n > MAX_BYTES:
        raise ValueError(f"labs.json would be {n:,} bytes, over the {MAX_BYTES:,} cap")


def atomic_write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(dumps(obj))
        os.chmod(tmp, 0o644)                       # mkstemp makes 0600; the local server and the deploy read it
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _load_json(p: Path):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="build in memory and print the summary; write nothing")
    ap.add_argument("--src", default=str(SRC))
    ap.add_argument("--rotation", default=str(ROTATION))
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args(argv)
    try:
        doc = _load_json(Path(a.src))
    except (OSError, ValueError) as e:
        print(f"ERROR: build_labs: research file unreadable ({e}); keeping the last good labs.json", file=sys.stderr)
        return 1
    last = None
    try:
        if Path(a.out).exists():
            last = _load_json(Path(a.out))
    except (OSError, ValueError):
        last = None
    rot, ccy_of, rot_as_of = {}, {}, None
    try:
        rdoc = _load_json(Path(a.rotation))
        rot = _rows_by_symbol(rdoc)
        ccy_of = {k: _obj(v).get("ccy") for k, v in _obj(rdoc.get("fx")).items()}
        rot_as_of = rdoc.get("as_of")
    except (OSError, ValueError) as e:
        print(f"WARN: build_labs: rotation.json unreadable ({e}); keeping the last good market caps", file=sys.stderr)
    try:
        out, warn = build(doc, rot, ccy_of, rot_as_of, last)
    except (ValueError, KeyError, TypeError, IndexError) as e:
        print(f"ERROR: build_labs: {e}; keeping the last good labs.json", file=sys.stderr)
        return 1
    for w in warn[:12]:
        print("WARN:", w)
    if len(warn) > 12:
        print(f"WARN: … {len(warn) - 12} more")
    n = len(dumps(out).encode("utf-8"))
    b = out["built"]
    print(f"labs: {len(out['labs'])} labs, {len(out['models'])} models ({len(out['lineup_now'])} live), {len(out['plans'])} plans, "
          f"{len(out['capability'].get('rows') or [])} AA rows, {len(out['fin']['rows'])} economics rows, {len(out['sources'])} sources; "
          f"{n:,} bytes; blends fixed {b['blends_fixed']}; citations without a source {b['src_lost'] or 'none'}")
    print("mkt: " + (" · ".join(f"{s} ${v['mcap_b']:,}B" for s, v in out["mkt"].items()) or "none")
          + (f" (as of {out['mkt_as_of']}{', carried from the last good file' if b['mkt_stale'] else ''})" if out["mkt"] else ""))
    for lab, k in out["kpis"].items():
        f, c = k.get("flag") or {}, k.get("cap") or {}
        print(f"  {lab:9} flagship {f.get('model', '—')} ${f.get('in', '—')}/${f.get('out', '—')}"
              f"  vs prev {(k.get('flag_prev') or {}).get('pct', '—')}%  trend {(k.get('trend') or {}).get('pct_per_year', '—')}%/yr"
              f"  cap/$ #{c.get('rank', '—')}  best plan {(k.get('plan') or {}).get('value_hi', '—')}x")
    if a.check:
        return 0
    atomic_write_json(Path(a.out), out)
    print(f"wrote {a.out} ({Path(a.out).stat().st_size:,} bytes; research {out['as_of']}, prices {out['mkt_as_of']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
