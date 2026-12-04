#!/usr/bin/env python3
"""build_mrm_cards.py — the Model Hub's compact descriptive card feed: web/data/mrm_cards.json.

WHY (2026-09-30, Model Hub v6). Home, the Outputs board, the Models / Tools summary tables and
each entry's Summary tab used to wait for the 2.8 MB platform feed. They now paint from two small
files: mrm_hub.json (governance numbers, build_mrm_hub.py) and this one, the DESCRIPTIVE half —
one trimmed card per Model Hub entry, keyed by id.

  input   web/data/mrm_models.json          (the platform feed; read-only)
  output  web/data/mrm_cards.json           (schema 1; contract below)
          web/data/mrm_hub.json             (read-only, for the vintage tie-out self-check)

Run by the dashboard shim pipeline/engine_models.py right after build_mrm_hub (a failure WARNs and
never fails the engine step), or alone:

  python3 pipeline/build_mrm_cards.py [--check]

  --check   print the self-checks, size and coverage table; write nothing (exit 1 on a failed check)

Stdlib only. COPY and TRIM only: nothing here invents, infers or computes a governance number
(ratings, open findings, staleness and the forward record live in mrm_hub.json). Whatever the feed
does not carry is null / [] / {}. Every CARD key is always present, so the browser reads without
guards. The one arithmetic this file does is the per-vintage return table, which must (and is
self-checked to) tie to the forward record in mrm_hub.json: same gate as build_mrm_hub.fwd().

  card key          source
  id, name          id, name
  cls, kind         classification.effective_class|class|id prefix; classification.subtype
  class_label       summary.class_label
  tier, materiality, complexity, stage, status, version, owner, created, category, asset_class
  region, problem, method_name, method, horizon, universe, inputs, output, used_for  (summary.*)
  purpose           development.purpose            freq       frequency.* (+ scoring bucket + label)
  surface           summary.surface (+ label, href) out        outputs (top rows, count, note)
  rating            summary.rating_note|validation.*         verdict, dev_verdict, may_use, must_not
  perf, evidence, caveats, limits(+_n), findings_top, observations_n, tool_findings
  cadence, triggers, vintages(+_pending), versions, links, sources, tests, class_why, series, build
  std, score        perf_std, scorecard (schema v4 metric standard, 2026-10-07): copied with exactly
                    STD_KEYS / SCORE_KEYS; a feed without them gives the not-measurable shape

"clip N": longer than N characters -> cut at N-1 and append one "…". Strings are stripped.
"""
import argparse
import gzip
import json
import math
import os
import re
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "web" / "data" / "mrm_models.json"
HUB = ROOT / "web" / "data" / "mrm_hub.json"
OUT = ROOT / "web" / "data" / "mrm_cards.json"

SCHEMA = 1
SGT = timezone(timedelta(hours=8))
# Measured 2026-09-30 on the 33-entry feed: 275 KB raw / 69 KB gzip (the brief's first guess of 160 KB
# was below what its own field list adds up to). Over the target is reported, not an error.
# 2026-10-07 (schema v4): `std` + `score` add ~66 KB raw / ~12 KB gzip — measured 352 KB / 81.5 KB on the
# 34-entry feed with every card declaring the metric standard — so the target moves 300 -> 380 KB.
SIZE_TARGET = 380 * 1024
SIZE_CAP = 480 * 1024                    # over this the run fails its size check (a field went unbounded)
SENTENCE_FALLBACK = True                 # a limitations string with no blank lines is split into sentences
VINTAGE_CAP = 24                         # newest vintages kept per entry
MIN_DAYS = 5                             # a vintage is scored only once forward.days reaches this

PINS_DEFAULT = ["M-001", "M-022"]
FREQ_ORDER = ["intraday", "daily", "weekly", "monthly", "quarterly", "on-demand", "n/a"]
FREQ_LABEL = {"intraday": "Intraday", "daily": "Daily", "weekly": "Weekly", "monthly": "Monthly",
              "quarterly": "Quarterly", "on-demand": "On demand", "n/a": "Not scheduled"}
KIND_LABEL = {"ml": "ML/Stat", "structural": "Structural", "rule": "Rule", "calculator": "Calculator",
              "data": "Data", "report": "Report"}
STAGES = ("production", "research", "context-only", "retired")

# Every key of a CARD, in the order the contract lists them. The browser lane reads exactly these.
CARD_KEYS = (
    "id", "name", "cls", "kind", "class_label", "tier", "materiality", "complexity", "stage", "status",
    "version", "owner", "created", "category", "asset_class", "region", "problem", "method_name",
    "method", "horizon", "universe", "inputs", "output", "used_for", "purpose", "freq", "surface",
    "out", "rating", "verdict", "dev_verdict", "may_use", "must_not", "perf", "evidence", "caveats",
    "limits", "limits_n", "findings_top", "observations_n", "tool_findings", "cadence", "triggers",
    "vintages", "vintages_pending", "vintages_unscored", "versions", "links", "sources", "tests", "class_why",
    "series",
    "build",
    "std", "score",                      # schema v4 (2026-10-07): the engine's perf_std and scorecard, copied
)
CADENCE_KEYS = ("retrain_months", "revalidate_months", "monitor", "last_retrain", "next_retrain",
                "last_validation", "next_validation", "overdue_retrain", "overdue_validation")
COUNT_KEYS = ("limits_n", "observations_n", "vintages_pending", "vintages_unscored")   # present when > 0
SUB_KEYS = {"freq": ("scoring", "label", "note", "data_refresh", "retrain", "revalidation", "monitoring"),
            "surface": ("tab", "face", "label", "href"),
            "out": ("as_of", "n", "n_basket", "top", "status", "note"),
            "rating": ("full", "date", "validator"),
            "cadence": CADENCE_KEYS}

# Where each tab's output shows on the dashboard (nav hash). Keys are compared lower-case.
NAV_NAME = {"companies": "Markets"}                                  # the tab id is still Companies; its nav name is Markets
SURFACE_HREF = {
    "companies": "#rotation", "options": "#options", "options picks": "#opicks",
    "option pricer": "#models", "strategy board": "#optstrat", "oi": "#oi",
    "daily picks": "#picks", "highs & lows": "#highlow", "gap": "#gap",
    "swing scanner": "#swing", "moving averages": "#ma", "volume climax": "#volume",
    "ibd": "#ibd_summary", "paper": "#paper", "macro": "#macro", "fx": "#fx",
}


# ---------------------------------------------------------------- small helpers
def text(v):
    """A stripped, non-empty string or None. Plain numbers become their text; anything else is None."""
    if isinstance(v, str):
        v = v.strip()
        return v or None
    if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
        return str(v)
    return None


def clip(v, n):
    """text(v) cut to n characters: longer than n -> first n-1 characters + one '…'."""
    s = text(v)
    if s is not None and len(s) > n:
        return s[:n - 1] + "…"
    return s


def day(v):
    """First 10 characters of a date-like string ('2026-09-29T…' -> '2026-09-29'), or None."""
    s = text(v)
    return s[:10] if s else None


def dig(obj, *path):
    """obj[path[0]][path[1]]… where every step must be a dict; anything else -> None."""
    for p in path:
        if not isinstance(obj, dict):
            return None
        obj = obj.get(p)
    return obj


def dic(v):
    return v if isinstance(v, dict) else {}


def lst(v):
    return v if isinstance(v, list) else []


def texts(v, n=None, width=None):
    """The first n non-empty strings of a list (all when n is None), each clipped to width when given."""
    out = []
    for x in lst(v):
        s = clip(x, width) if width else text(x)
        if s:
            out.append(s)
        if len(out) == n:
            break
    return out


def number(v):
    """int/float (not bool, finite) -> itself, integral floats -> int; else None."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return int(v) if isinstance(v, float) and v.is_integer() else v


def clean(v):
    """JSON-safe copy: non-finite floats -> None, tuples -> lists (the file is written allow_nan=False)."""
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, dict):
        return {str(k): clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [clean(x) for x in v]
    return v


# ---------------------------------------------------------------- identity / classification
def class_of(m):
    """'model' | 'tool': classification.effective_class, else .class, else the id prefix (T- is a tool)."""
    c = dic(m.get("classification"))
    for v in (c.get("effective_class"), c.get("class")):
        s = (text(v) or "").lower()
        if s in ("model", "tool"):
            return s
    return "tool" if (text(m.get("id")) or "").upper().startswith("T-") else "model"


def kind_of(m):
    s = text(dig(m, "classification", "subtype"))
    if not s:
        return None
    return KIND_LABEL.get(s.lower()) or s.replace("_", " ").title()


def stage_of(m):
    s = (text(m.get("status_kind")) or text(dig(m, "summary", "status_kind")) or "").lower()
    return s if s in STAGES else "other"


def tier_of(m):
    t = m.get("tier")
    n = number(int(t.strip()) if isinstance(t, str) and t.strip().isdigit() else t)
    return n if isinstance(n, int) else None


# ---------------------------------------------------------------- frequency
def freq_bucket(v):
    """The scoring cadence as one of FREQ_ORDER (default 'n/a'); tolerates 'On demand', 'daily (note)'."""
    s = re.sub(r"[\s_]+", "-", (text(v) or "").lower())
    if s in FREQ_ORDER:
        return s
    for b in FREQ_ORDER:
        if re.match(re.escape(b) + r"\b", s):
            return b
    return "n/a"


def freq_of(m):
    f = dic(m.get("frequency"))
    b = freq_bucket(f.get("scoring"))
    return {"scoring": b, "label": FREQ_LABEL[b], "note": clip(f.get("scoring_note"), 220),
            "data_refresh": text(f.get("data_refresh")), "retrain": text(f.get("retrain")),
            "revalidation": text(f.get("revalidation")), "monitoring": text(f.get("monitoring"))}


# ---------------------------------------------------------------- where the output shows
def surface_href(tab, face, mid):
    """The nav hash for a (tab, face); None when the tab is not mapped."""
    t = (text(tab) or "").lower()
    fc = (text(face) or "").lower()
    if not t:
        return None
    if t == "model hub":
        if not text(mid):
            return None
        return f"#mrm/{text(mid)}/outputs" if fc == "outputs" else f"#mrm/{text(mid)}"
    if t == "patterns":
        return "#candles" if fc.startswith("candle") else "#chartpat"
    return SURFACE_HREF.get(t)


def surface_of(m):
    s = dic(dig(m, "summary", "surface"))
    tab, face = text(s.get("tab")), text(s.get("face"))
    label = " · ".join(x for x in (NAV_NAME.get((tab or "").lower(), tab), face) if x) or None
    return {"tab": tab, "face": face, "label": label, "href": surface_href(tab, face, m.get("id"))}


# ---------------------------------------------------------------- latest output list
def out_of(m):
    """The latest recommendation table, trimmed: count, basket size, the top 8 names and why,
    and what is new against the list before it (list_change)."""
    o = m.get("outputs")
    if not isinstance(o, dict):
        return None
    recs = o.get("recommendations")
    if not isinstance(recs, list):
        recs = o.get("rows") if isinstance(o.get("rows"), list) else []
    picks = {}
    for p in lst(dig(m, "summary", "top_picks")):
        if isinstance(p, dict) and text(p.get("symbol")) and text(p.get("symbol")) not in picks:
            picks[text(p["symbol"])] = p
    top = []
    for r in recs:
        sym = text(r.get("symbol")) if isinstance(r, dict) else None
        if not sym:
            continue
        top.append({"s": sym, "why": clip(r.get("thesis"), 140) or clip(dic(picks.get(sym)).get("thesis"), 140)})
        if len(top) == 8:
            break
    out = {"as_of": day(o.get("as_of")), "n": len(recs), "n_basket": number(o.get("n_basket")),
           "top": top, "status": text(m.get("outputs_status")), "note": text(m.get("outputs_note"))}
    syms = [text(r.get("symbol")) for r in recs if isinstance(r, dict) and text(r.get("symbol"))]
    out.update(list_change(m, syms, out["as_of"]))
    return out


def list_change(m, syms, as_of):
    """What is new in the list on screen against the list published before it: the newest
    outputs_history vintage dated before `as_of` that carries its names. A set difference of
    two published lists — a fact, not an estimate. No earlier list -> prev None, counts None."""
    none = {"prev": None, "new": [], "new_n": None, "dropped_n": None}
    if not as_of:
        return none
    hist = [h for h in lst(m.get("outputs_history"))
            if isinstance(h, dict) and day(h.get("date")) and isinstance(h.get("picks"), list)]
    prev = max((h for h in hist if day(h["date"]) < as_of), key=lambda h: day(h["date"]), default=None)
    if prev is None:
        return none
    old = {text(x) for x in prev["picks"] if text(x)}
    cur = set(syms)
    new = [x for x in syms if x not in old]
    return {"prev": day(prev["date"]), "new": new[:12], "new_n": len(new),
            "dropped_n": sum(1 for x in old if x not in cur)}


# ---------------------------------------------------------------- validation
def rating_of(m):
    """The full rating wording as the feed records it. No rating CLASS here (mrm_hub.json owns it)."""
    v = dic(m.get("validation"))
    vs = dic(v.get("summary"))
    return {"full": text(dig(m, "summary", "rating_note")) or text(v.get("rating")) or text(vs.get("rating")),
            "date": day(v.get("date")),
            "validator": clip(v.get("validator"), 160) or clip(vs.get("validator"), 160)}


def pairs_of(v, n):
    """summary.perf: [label, value] pairs (a {label, value} dict is accepted too), first n."""
    out = []
    for r in lst(v):
        if isinstance(r, (list, tuple)) and len(r) >= 2:
            pair = [text(r[0]), text(r[1])]
        elif isinstance(r, dict):
            pair = [text(r.get("label")), text(r.get("value"))]
        else:
            continue
        if pair[0] or pair[1]:
            out.append(pair)
        if len(out) == n:
            break
    return out


def evidence_of(m):
    out = []
    for e in lst(dig(m, "development", "summary", "evidence")):
        if not isinstance(e, dict):
            continue
        row = {"label": text(e.get("label")), "value": text(e.get("value")), "vs": text(e.get("vs")),
               "note": clip(e.get("note"), 140)}
        if any(row.values()):
            out.append(row)
        if len(out) == 4:
            break
    return out


_RX_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\[\"'“‘]|[a-z][a-z0-9]*_)")
_ABBREV = {"e.g", "i.e", "vs", "etc", "cf", "approx", "no", "fig", "eq", "inc", "ltd", "co", "corp", "st", "u.s", "u.k"}


def sentences(s):
    """Prose -> sentences. Splits after . ! ? only where the next sentence starts with a capital, a digit,
    an opening bracket or quote, or a snake_case identifier, and the word before the stop is not a common
    abbreviation — so it may leave two sentences joined, but never cuts one in half."""
    out, start = [], 0
    for mo in _RX_SENT.finditer(s):
        words = s[start:mo.start()].rstrip(".!? ").lower().split()
        if words and words[-1].strip("()[]\"'") in _ABBREV:
            continue
        out.append(s[start:mo.start()])
        start = mo.end()
    out.append(s[start:])
    return [x.strip() for x in out if x.strip()]


def limit_items(v):
    """development.limitations as a list of non-empty strings: a list stays a list, a str becomes its
    paragraphs (split on blank lines). The feed's string form is one prose paragraph per entry (no blank
    lines), so a lone paragraph falls back to its sentences; SENTENCE_FALLBACK = False keeps it whole."""
    if isinstance(v, str):
        items = re.split(r"\n[ \t]*\n", v.replace("\r\n", "\n").strip())
        if SENTENCE_FALLBACK and len(items) == 1:
            items = sentences(items[0])
    elif isinstance(v, list):
        items = v
    else:
        items = []
    return [s for s in (text(x) for x in items) if s]


def limits_of(m):
    """(first 4 limitations, each clipped to 220; total count before the cut)."""
    items = limit_items(dig(m, "development", "limitations"))
    return [clip(x, 220) for x in items[:4]], len(items)


_RX_WORD = re.compile(r"^(HIGH|MEDIUM|LOW)\b\s*(\([^)]{1,40}\))?(?:\s+[—–-]+\s+|\s*:\s+)(.+)$", re.S)
_RX_CODE = re.compile(r"^([HML])-(\d{1,2})\b[\s:.—–-]*(.+)$", re.S)
_RX_INLINE = re.compile(r"\(([A-Z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+),\s*(High|Medium|Low)\)")
_SEV = {"high": "High", "medium": "Medium", "low": "Low"}
_SEV_LETTER = {"H": "High", "M": "Medium", "L": "Low"}


def _severity(v):
    s = text(v)
    return _SEV.get(s.lower(), s) if s else None


def finding_row(x):
    """One validation.summary.top_findings row as {id, severity, title (clip 140)}. The feed carries
    dicts on some entries and plain sentences on most; a sentence gives up its id / severity only
    where it states them itself — a leading 'HIGH —' / 'H-1' or an inline '(F-V3-01, High)'. Anything
    else keeps the sentence as the title with id / severity null."""
    if isinstance(x, dict):
        return {"id": text(x.get("id")), "severity": _severity(x.get("severity")),
                "title": clip(x.get("title") or x.get("text") or x.get("summary"), 140)}
    s = text(x)
    if not s:
        return None
    mo = _RX_WORD.match(s)
    if mo:
        qual = mo.group(2)
        return {"id": None, "severity": _SEV[mo.group(1).lower()],
                "title": clip(f"{qual} {mo.group(3)}" if qual else mo.group(3), 140)}
    mo = _RX_CODE.match(s)
    if mo:
        return {"id": f"{mo.group(1)}-{mo.group(2)}", "severity": _SEV_LETTER[mo.group(1)],
                "title": clip(mo.group(3), 140)}
    mo = _RX_INLINE.search(s)
    if mo:
        return {"id": mo.group(1), "severity": mo.group(2), "title": clip(s, 140)}
    return {"id": None, "severity": None, "title": clip(s, 140)}


def findings_of(m):
    out = []
    for x in lst(dig(m, "validation", "summary", "top_findings")):
        row = finding_row(x)
        if row and (row["title"] or row["id"]):
            out.append(row)
        if len(out) == 3:
            break
    return out


# ---------------------------------------------------------------- monitoring, cadence, history
def triggers_of(m):
    out = []
    for t in lst(m.get("triggers")):
        if not isinstance(t, dict):
            continue
        val, thr = t.get("value"), t.get("threshold")
        out.append({"id": text(t.get("id")), "name": text(t.get("name")), "state": text(t.get("state")),
                    "value": val if isinstance(val, (int, float, str)) else None,
                    "threshold": thr if isinstance(thr, (int, float, str)) else None,
                    "since": text(t.get("since")), "note": clip(t.get("note"), 140)})
    return out


def versions_of(m):
    return [{"v": text(x.get("v")), "date": day(x.get("date")), "summary": clip(x.get("summary"), 200)}
            for x in lst(m.get("versions")) if isinstance(x, dict)]


def links_of(m):
    """Only links with a non-empty string value; code_note is a note, not a link."""
    out = {}
    for k, v in dic(m.get("links")).items():
        if k != "code_note" and isinstance(v, str) and v.strip():
            out[k] = v.strip()
    return out


def sources_of(m):
    out = []
    for d in lst(m.get("data_sources")):
        name = clip(d.get("name"), 80) if isinstance(d, dict) else None
        if name:
            out.append({"name": name, "pit": d["pit"] if isinstance(d.get("pit"), bool) else None})
        if len(out) == 7:
            break
    return out


def series_of(m):
    out = []
    for s in lst(dig(m, "monitoring", "series")):
        if isinstance(s, dict):
            out.append({"name": text(s.get("name")), "points": clean(lst(s.get("points"))[-24:])})
        if len(out) == 2:
            break
    return out


def _days(f):
    d = dic(f).get("days")
    return d if isinstance(d, (int, float)) and not isinstance(d, bool) else 0


def _age_days(a, b):
    """Whole calendar days from day a to day b (YYYY-MM-DD strings), or None when either is not a date."""
    try:
        return (date.fromisoformat(str(b)[:10]) - date.fromisoformat(str(a)[:10])).days
    except (TypeError, ValueError):
        return None


def vintages_of(m, as_of=None):
    """(vintages, pending, unscored). One vintage per output_history row that build_mrm_hub.fwd() counts —
    forward days >= 5 with numeric mean_ret and spy_ret — oldest -> newest, the last 24, returns in percent.
    The rows it does not count are split by WHY, because "too young" and "never scored" are different news:
      pending   the list is younger than MIN_DAYS (by forward.days when the engine gives one, else by the
                row's date against the feed's as_of; a row with neither is taken as young);
      unscored  an older list the engine carries no usable forward return for.
    Entries with no outputs get ([], 0, 0)."""
    if not m.get("outputs_status") or m.get("outputs_status") == "empty":
        return [], 0, 0
    rows, pending, unscored = [], 0, 0
    for h in lst(m.get("outputs_history")):
        if not isinstance(h, dict):
            continue
        f = dic(h.get("forward"))
        d = _days(f)
        ret, spy = f.get("mean_ret"), f.get("spy_ret")
        if d >= MIN_DAYS and isinstance(ret, (int, float)) and isinstance(spy, (int, float)):
            rows.append({"date": day(h.get("date")), "days": number(f.get("days")), "n": number(f.get("n")),
                         "ret": round(100 * ret, 2) + 0.0, "spy": round(100 * spy, 2) + 0.0,
                         "excess": round(100 * (ret - spy), 2) + 0.0})
            continue
        age = d if d > 0 else _age_days(day(h.get("date")), as_of)
        if age is None or age < MIN_DAYS:
            pending += 1
        else:
            unscored += 1
    rows.sort(key=lambda r: r["date"] or "")
    return rows[-VINTAGE_CAP:], pending, unscored


# ---------------------------------------------------------------- metric standard (schema v4, 2026-10-07)
STD_KEYS = ("class", "h", "benchmark", "target_return", "declared", "live", "state", "reason")
SCORE_KEYS = ("id", "cls", "class", "method", "features", "inputs", "period", "horizon_sessions", "horizon_text",
              "universe", "tier", "rating", "rating_full", "stage", "freq", "primary", "secondary", "live", "state",
              "headline", "monitoring", "as_of", "publishes_list")
ROW_KEYS = ("key", "value", "unit", "ci", "vs", "window", "measurable", "reason")     # one scorecard metric row
NO_STD = "not in the feed (engine before schema v4)"


def std_of(m):
    """`std` = the engine's perf_std, copied with exactly STD_KEYS. A feed without it (an engine before schema v4)
    gives the not-measurable shape, so the browser reads every key without a guard."""
    ps = dic(m.get("perf_std"))
    if not ps:
        return {"class": None, "h": None, "benchmark": None, "target_return": None, "declared": [], "live": None,
                "state": "not_measurable", "reason": NO_STD}
    out = {k: clean(ps.get(k)) for k in STD_KEYS}
    out["declared"] = [clean(r) for r in lst(ps.get("declared")) if isinstance(r, dict)]
    out["live"] = clean(ps["live"]) if isinstance(ps.get("live"), dict) else None
    return out


def score_of(m):
    """`score` = the engine's scorecard, copied with exactly SCORE_KEYS (rows with exactly ROW_KEYS, at most two
    secondary rows). A feed without one gives the same shape: nulls, and a primary row that says why."""
    sc = dic(m.get("scorecard"))
    out = {k: clean(sc.get(k)) for k in SCORE_KEYS}
    if not sc:
        out.update(id=text(m.get("id")), cls=class_of(m), state="not_measurable", headline="none",
                   publishes_list=bool(lst(m.get("outputs_history"))) or m.get("outputs_status") == "ok")
    for k in ("features", "inputs", "secondary"):
        out[k] = lst(out[k])
    out["period"] = {k: dic(out["period"]).get(k) for k in ("train", "test", "oos")}
    out["monitoring"] = {k: dic(out["monitoring"]).get(k) for k in ("psi_max", "alerts_n", "sev")}
    p = dic(out["primary"])
    if not p:
        p = dict(dict.fromkeys(ROW_KEYS), measurable=False, reason=NO_STD)
    out["primary"] = {k: p.get(k) for k in ROW_KEYS}
    out["secondary"] = [{k: r.get(k) for k in ROW_KEYS} for r in out["secondary"] if isinstance(r, dict)][:2]
    out["live"] = out["live"] if isinstance(out["live"], dict) else None
    return out


# ---------------------------------------------------------------- one card
def card(m, as_of=None):
    v = dic(m.get("validation"))
    vs = dic(v.get("summary"))
    s = dic(m.get("summary"))
    dv = dic(dig(m, "development", "summary"))
    c = dic(m.get("classification"))
    limits, limits_n = limits_of(m)
    vint, pending, unscored = vintages_of(m, as_of)
    build_ = dv.get("build")
    return {
        "id": text(m.get("id")),
        "name": text(m.get("name")),
        "cls": class_of(m),
        "kind": kind_of(m),
        "class_label": text(s.get("class_label")),
        "tier": tier_of(m),
        "materiality": text(dig(m, "materiality", "rating")),
        "complexity": text(dig(m, "complexity", "rating")),
        "stage": stage_of(m),
        "status": text(m.get("status")),
        "version": text(m.get("version")),
        "owner": text(m.get("owner")),
        "created": day(m.get("created")),
        "category": text(m.get("category")),
        "asset_class": text(m.get("asset_class")),
        "region": texts(s.get("region")),
        "problem": text(s.get("problem")),
        "method_name": text(s.get("method_name")),
        "method": text(s.get("method")),
        "horizon": text(s.get("horizon")),
        "universe": text(s.get("universe")),
        "inputs": text(s.get("inputs_short")),
        "output": text(s.get("output_short")),
        "used_for": texts(s.get("used_for"), 3),
        "purpose": clip(dig(m, "development", "purpose"), 320),
        "freq": freq_of(m),
        "surface": surface_of(m),
        "out": out_of(m),
        "rating": rating_of(m),
        "verdict": clip(vs.get("verdict"), 420),
        "dev_verdict": clip(dv.get("verdict"), 420),
        "may_use": texts(vs.get("may_use"), 3, 200),
        "must_not": texts(vs.get("must_not"), 3, 200),
        "perf": pairs_of(s.get("perf"), 4),
        "evidence": evidence_of(m),
        "caveats": texts(dv.get("caveats"), 3, 200),
        "limits": limits,
        "limits_n": limits_n,
        "findings_top": findings_of(m),
        "observations_n": len(lst(v.get("observations"))),
        "tool_findings": texts(v.get("findings"), 4, 200),
        "cadence": {k: clean(dic(m.get("cadence")).get(k)) for k in CADENCE_KEYS},
        "triggers": triggers_of(m),
        "vintages": vint,
        "vintages_pending": pending,
        "vintages_unscored": unscored,
        "versions": versions_of(m),
        "links": links_of(m),
        "sources": sources_of(m),
        "tests": clean(dic(c.get("tests"))),
        "class_why": clip(c.get("rationale"), 320),
        "series": series_of(m),
        "build": clean(build_) if isinstance(build_, dict) and build_ else None,
        "std": std_of(m),
        "score": score_of(m),
    }


def build(feed, now=None):
    """The whole cards file from a parsed feed (entries keep the feed's order)."""
    models = lst(feed.get("models"))
    entries = {}
    for m in models:
        if isinstance(m, dict) and text(m.get("id")):
            entries[text(m["id"])] = card(m, feed.get("as_of"))
    return {
        "schema": SCHEMA,
        "built_at": (now or datetime.now(SGT)).isoformat(timespec="seconds"),
        "run_date": feed.get("run_date"),
        "as_of": feed.get("as_of"),
        "src": {"run_date": feed.get("run_date"), "as_of": feed.get("as_of"), "n": len(models)},
        "pins_default": [i for i in PINS_DEFAULT if i in entries],
        "freq_order": list(FREQ_ORDER),
        "entries": entries,
    }


def dumps(cards):
    return json.dumps(clean(cards), ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def atomic_write(path, txt):
    """Unique dot-prefixed temp file beside the target + os.replace, so a reader never sees a half-written
    file and two concurrent runs never share a temp name. Removed on failure (web/ is published as-is)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(txt)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:                                            # noqa: BLE001 — absent/unreadable = None
        return None


# ---------------------------------------------------------------- self-checks
def _check_vintages(cards, hub):
    if not isinstance(hub, dict) or not isinstance(hub.get("entries"), dict):
        return "skip", "mrm_hub.json missing or unreadable, tie-out skipped"
    bad, tied, no_fwd, missing = [], 0, 0, []
    for i, c in cards["entries"].items():
        h = hub["entries"].get(i)
        if not isinstance(h, dict):
            missing.append(i)
            continue
        v, f = c["vintages"], h.get("fwd")
        if not f:
            no_fwd += 1
            if v:
                bad.append(f"{i}: hub has no forward record but the card has {len(v)} vintage(s)")
            continue
        n = f.get("n")
        if not isinstance(n, int) or n <= VINTAGE_CAP:
            beat = sum(1 for x in v if isinstance(x["excess"], (int, float)) and x["excess"] > 0)
            mean = sum(x["excess"] for x in v) / len(v) if v else None
            if len(v) != n:
                bad.append(f"{i}: {len(v)} vintages vs hub fwd.n {n}")
            elif beat != f.get("beat"):
                bad.append(f"{i}: {beat} beat vs hub fwd.beat {f.get('beat')}")
            elif mean is None or not isinstance(f.get("mean_excess"), (int, float)) \
                    or abs(mean - f["mean_excess"]) > 0.02:
                bad.append(f"{i}: mean excess {mean} vs hub {f.get('mean_excess')}")
            else:
                tied += 1
        elif len(v) == VINTAGE_CAP:
            tied += 1                                            # hub n > 24: the card keeps the newest 24
        else:
            bad.append(f"{i}: {len(v)} vintages, expected the newest {VINTAGE_CAP} (hub fwd.n {n})")
    note = f"{tied} entries tied (n / beat / mean excess), {no_fwd} with no forward record"
    if missing:
        note += f", {len(missing)} not in the hub file ({', '.join(missing[:4])})"
    if hub.get("run_date") != cards.get("run_date"):
        note += f" | hub run {hub.get('run_date')} vs feed run {cards.get('run_date')}"
    return ("fail", "; ".join(bad[:6]) + (f" (+{len(bad) - 6} more)" if len(bad) > 6 else "")) if bad else ("ok", note)


def self_checks(cards, hub=None, size=None):
    """[(number, name, state, detail)]; state is ok | fail | skip (no hub file) | over (size above the target,
    below the cap: reported, not an error)."""
    res = []
    st, msg = _check_vintages(cards, hub)
    res.append((1, "vintages tie to mrm_hub.json fwd", st, msg))
    want, bad = set(CARD_KEYS), []
    for i, c in cards["entries"].items():
        gone, extra = want - set(c), set(c) - want
        if gone or extra:
            bad.append(f"{i}: missing {sorted(gone)} extra {sorted(extra)}")
        elif c["id"] != i:
            bad.append(f"{i}: card id {c['id']}")
    res.append((2, "every entry has every CARD key", "fail" if bad else "ok",
                "; ".join(bad[:4]) if bad else f"{len(cards['entries'])} entries x {len(CARD_KEYS)} keys"))
    kept = cards["pins_default"]
    dropped = [i for i in PINS_DEFAULT if i not in cards["entries"]]
    res.append((3, "pins_default ids exist", "ok" if all(i in cards["entries"] for i in kept) else "fail",
                (", ".join(kept) or "none") + (f" (not in the feed, dropped: {', '.join(dropped)})" if dropped else "")))
    nohref = [(i, c["surface"]["tab"]) for i, c in cards["entries"].items() if not c["surface"]["href"]]
    res.append((4, "every surface.href is non-null", "fail" if nohref else "ok",
                "unmapped: " + ", ".join(f"{i} tab {t!a}" for i, t in nohref) if nohref
                else f"{len({c['surface']['tab'] for c in cards['entries'].values()})} tabs mapped"))
    if size is not None:
        state = "ok" if size[0] < SIZE_TARGET else "over" if size[0] < SIZE_CAP else "fail"
        res.append((5, f"size under the {SIZE_TARGET // 1024} KB raw target (cap {SIZE_CAP // 1024} KB)", state,
                    f"raw {size[0] / 1024:.1f} KB, gzip {size[1] / 1024:.1f} KB"
                    + (f", {(size[0] - SIZE_TARGET) / 1024:.1f} KB over the target" if state == "over" else "")))
    st, msg = _check_score(cards)
    res.append((6, "score.primary ties to std.declared[0]", st, msg))
    st, msg = _check_live(cards, hub)
    res.append((7, "std.live ties to mrm_hub.json fwd_h and fwd", st, msg))
    return res


def _check_score(cards):
    """schema v4: the scorecard's primary / secondary rows are std.declared[0] / [1:3] (or a not-measurable primary
    when nothing is declared), and score.state / score.live are std's."""
    bad, prim = [], 0
    row = lambda r: {k: dic(r).get(k) for k in ROW_KEYS}
    for i, c in cards["entries"].items():
        st, sc = dic(c.get("std")), dic(c.get("score"))
        d, p = lst(st.get("declared")), dic(sc.get("primary"))
        if d:
            prim += 1
            if row(p) != row(d[0]):
                bad.append(f"{i}: score.primary {p.get('key')!r} != std.declared[0] {dic(d[0]).get('key')!r}")
            elif [row(r) for r in lst(sc.get("secondary"))] != [row(r) for r in d[1:3]]:
                bad.append(f"{i}: score.secondary != std.declared[1:3]")
        elif p.get("key") is not None or p.get("measurable") is not False or lst(sc.get("secondary")):
            bad.append(f"{i}: std declares nothing but score.primary is {p.get('key')!r}")
        if sc.get("state") != st.get("state") or sc.get("live") != st.get("live"):
            bad.append(f"{i}: score.state/live differ from std")
    if bad:
        return "fail", "; ".join(bad[:4]) + (f" (+{len(bad) - 4} more)" if len(bad) > 4 else "")
    return "ok", f"{prim} entries lead with a declared metric, {len(cards['entries']) - prim} with a not-measurable primary"


def _check_live(cards, hub):
    """schema v4: std.live (the engine's horizon-locked read) against the hub's own reading of the same feed:
    fwd_h n / mean excess / h, and live.now = fwd. Entries of a hub file that predates fwd_h are skipped."""
    if not isinstance(hub, dict) or not isinstance(hub.get("entries"), dict):
        return "skip", "mrm_hub.json missing or unreadable, tie-out skipped"
    bad, tied, old = [], 0, 0
    for i, c in cards["entries"].items():
        live, h = dic(c.get("std")).get("live"), hub["entries"].get(i)
        if not isinstance(live, dict) or not isinstance(h, dict):
            continue
        if "fwd_h" not in h:
            old += 1
            continue
        fh, gate = h.get("fwd_h"), dic(c.get("out")).get("status") not in (None, "empty")
        if fh and (fh.get("n"), fh.get("mean_excess"), fh.get("h")) != (
                live.get("vintages_matured"), live.get("excess_h_mean"), live.get("h")):
            bad.append(f"{i}: live {live.get('vintages_matured')}/{live.get('excess_h_mean')} vs hub fwd_h "
                       f"{fh.get('n')}/{fh.get('mean_excess')}")
        elif not fh and gate and live.get("vintages_matured"):
            bad.append(f"{i}: live has {live.get('vintages_matured')} matured vintage(s), hub fwd_h is null")
        elif gate and (h.get("fwd") or None) != (live.get("now") or None):
            bad.append(f"{i}: live.now {live.get('now')} vs hub fwd {h.get('fwd')}")
        else:
            tied += 1
    note = f"{tied} live blocks tied" + (f", {old} skipped (hub file predates fwd_h)" if old else "")
    return ("fail", "; ".join(bad[:4]) + (f" (+{len(bad) - 4} more)" if len(bad) > 4 else "")) if bad else ("ok", note)


def sizes(txt):
    raw = txt.encode("utf-8")
    return len(raw), len(gzip.compress(raw, 9, mtime=0))


def non_empty(v, key=None):
    if v is None:
        return False
    if key in COUNT_KEYS:
        return isinstance(v, (int, float)) and v > 0
    if isinstance(v, (str, list, tuple)):
        return len(v) > 0
    if isinstance(v, dict):
        return any(non_empty(x) for x in v.values())
    return True


def coverage(cards):
    """{key: entries with a non-empty value} for every CARD key, plus 'key.sub' for the small dict blocks."""
    ents = list(cards["entries"].values())
    cov = {k: sum(1 for c in ents if non_empty(c.get(k), k)) for k in CARD_KEYS}
    for k, subs in SUB_KEYS.items():
        for sub in subs:
            cov[f"{k}.{sub}"] = sum(1 for c in ents if isinstance(c.get(k), dict) and non_empty(c[k].get(sub)))
    return cov


def print_check(cards, results, size, cov):
    p = print
    n = len(cards["entries"])
    p(f"== mrm_cards --check · run {cards['run_date']} · as_of {cards['as_of']} · {n} entries · schema {cards['schema']}")
    p("-- self-checks")
    for num, name, st, msg in results:
        p(f"  {st.upper():<4} {num} {name} · {msg}")
    p(f"-- size: raw {size[0] / 1024:.1f} KB (target < {SIZE_TARGET // 1024} KB) · gzip {size[1] / 1024:.1f} KB")
    p(f"-- coverage (entries with a non-empty value, of {n})")
    keys = [k for k in cov if "." not in k]
    for i in range(0, len(keys), 4):
        p("  " + " | ".join(f"{k:<17}{cov[k]:>3}" for k in keys[i:i + 4]))
    p("  sub-keys:")
    subs = [k for k in cov if "." in k]
    for i in range(0, len(subs), 4):
        p("  " + " | ".join(f"{k:<22}{cov[k]:>3}" for k in subs[i:i + 4]))
    tabs = {}
    for c in cards["entries"].values():
        tabs.setdefault(c["surface"]["tab"], []).append(c["id"])
    p("-- surfaces (" + str(len(tabs)) + " tabs): " + " · ".join(
        f"{t} {len(ids)}{'' if cards['entries'][ids[0]]['surface']['href'] else ' UNMAPPED'}" for t, ids in tabs.items()))
    vs = [(i, len(c["vintages"]), c["vintages_pending"]) for i, c in cards["entries"].items() if c["vintages"] or c["vintages_pending"]]
    p("-- vintages (scored/pending): " + ", ".join(f"{i} {a}/{b}" for i, a, b in vs))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build web/data/mrm_cards.json from the Model Hub feed.")
    ap.add_argument("--check", action="store_true", help="print the self-checks and coverage table; write nothing")
    ap.add_argument("--src", default=str(SRC), help=argparse.SUPPRESS)
    ap.add_argument("--out", default=str(OUT), help=argparse.SUPPRESS)
    ap.add_argument("--hub", default=str(HUB), help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    feed = read_json(a.src)
    if not isinstance(feed, dict) or not isinstance(feed.get("models"), list) or not feed["models"]:
        print(f"build_mrm_cards: cannot read a models array from {Path(a.src).name} - cards file left as it was")
        return 1 if a.check else 0
    cards = build(feed)
    txt = dumps(cards)
    size = sizes(txt)
    results = self_checks(cards, read_json(a.hub), size)
    if a.check:
        print_check(cards, results, size, coverage(cards))
    else:
        atomic_write(a.out, txt)
    failed = [r for r in results if r[2] == "fail"]
    for num, name, st, msg in failed:
        print(f"WARN: build_mrm_cards: self-check {num} ({name}) failed: {msg}")
    if len(feed["models"]) != len(cards["entries"]):
        print(f"WARN: build_mrm_cards: {len(feed['models']) - len(cards['entries'])} feed model(s) without an id skipped")
    ok = sum(1 for r in results if r[2] == "ok")
    skipped = sum(1 for r in results if r[2] == "skip")
    over = sum(1 for r in results if r[2] == "over")
    print(f"build_mrm_cards: {len(cards['entries'])} entries -> {Path(a.out).name} {size[0] / 1024:.1f}KB raw / "
          f"{size[1] / 1024:.1f}KB gzip | self-checks {ok}/{len(results)} ok"
          + (f", {skipped} skipped" if skipped else "") + (f", {over} over target" if over else "")
          + (f", {len(failed)} FAILED" if failed else "")
          + (" | check only, nothing written" if a.check else ""))
    return 1 if (a.check and failed) else 0


if __name__ == "__main__":
    sys.exit(main())
