#!/usr/bin/env python3
"""build_mrm_hub.py — the Model Hub's estate summary: web/data/mrm_hub.json.

WHY (2026-09-25, Model Hub v5). The hub's governance numbers used to be derived
in the browser, in several places, with different rules — "Open High obs 22" on
one tile while the engine said 14, "Validated 23/33" counting NOT VALIDATED as
validated, "Overdue 0/0" while four validation conditions were nine days late.
v5's rule is COMPUTE ONCE, RENDER ONLY: every derived number comes from this one
builder, one meaning per name (SPEC_v5 §4), and the browser only paints it.

  input   web/data/mrm_models.json                (the platform feed, ~2.7 MB)
  output  web/data/mrm_hub.json                   (fetched by the hub only; see SIZE_CAP on size)
          data/mrm_hub_history.json               (private KRI history, one row per run_date;
                                                   build_public.sh rsyncs web/ only)

Run by the dashboard shim pipeline/engine_models.py right after build_mrm_boot
(a failure WARNs and never fails the engine step), or alone:

  python3 pipeline/build_mrm_hub.py [--check] [--no-history]

  --check       print verdicts, actions, KRIs, controls and self-checks; write nothing
  --no-history  write mrm_hub.json but do not upsert the history file

Stdlib only. Each §4 definition is one pure function below so it can be unit
tested on synthetic entries. The builder feature-detects the Phase B engine
fields (summary.rating_class, validation.open_counts / status_known /
raised_counts, conditions[].status_class, cadence.last_validation_source) and
applies the same rules to them, so no number moves when the engine catches up.

Honesty rule: anything the feed does not record is null here ("not recorded" /
"not measurable yet" in the UI), never a guessed number. In particular Open High
never falls back to validation.counts (raised, open or closed) nor to
validation.summary.open_high (a false 0 on 30 entries).

Schema v4 (2026-10-07, the metric standard): every entry also carries `fwd_h` beside `fwd` —
the forward record locked to the card's horizon_sessions, read from outputs_history[].forward_h
(engine-measured; null when nothing has matured or the card declares no horizon). A self-check
ties it, and `fwd`, to the engine's perf_std.live.
"""
import argparse
import json
import os
import re
import sys
import tempfile
from collections import deque
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "web" / "data" / "mrm_models.json"
OUT = ROOT / "web" / "data" / "mrm_hub.json"
HIST = ROOT / "data" / "mrm_hub_history.json"

SCHEMA = 1
# SPEC_v5 §9.1/§9.2 budget. Measured 2026-09-25 on the 33-entry feed: 74.4 KB raw, 13 KB gzip.
# The §9.2 per-entry contract alone is ~38 KB (33 entries × ~50 keys; ~12 KB of it is null /
# false / [] defaults the three hub scripts read as present, e.g. views `status_known !== false`),
# so 40 KB needs a schema-2 change coordinated with the JS lanes, not a builder-only trim.
SIZE_CAP = 40 * 1024
HIST_CAP = 730
SPARK_MIN_ROWS, SPARK_LEN = 7, 30
SGT = timezone(timedelta(hours=8))

USABLE = ("FIT", "LIMITED")
RATING_COLS = ["FIT", "LIMITED", "NOT FIT", "NOT RELIABLE", "NOT VALIDATED"]
RATING_SLUG = {"FIT": "fit", "LIMITED": "limited", "NOT FIT": "notfit",
               "NOT RELIABLE": "notreliable", "NOT VALIDATED": "notvalidated"}
PERF = ("psi_breach", "psi_sustained", "outcome_floor")          # performance checks (§4)
LEVEL = {"High": "h", "Medium": "m", "Low": "l"}
SEV_RANK = {"red": 0, "amber": 1, "grey": 2}
KINDS = ["exception", "breach", "overdue", "open_high", "stale", "changed",
         "watch", "decision", "due_soon", "coverage"]
KIND = {k: i for i, k in enumerate(KINDS)}
# Kinds whose Home row is shared (one row for several entries, or estate-level):
# an entry never gets its own row for these; they ride along as clauses instead.
GROUPED = ("stale", "changed", "decision", "coverage")
CLOSED_RX = re.compile(r"^\s*(closed|done|resolved|mitigated)\b", re.I)
ISO_RX = re.compile(r"^\d{4}-\d{2}-\d{2}$")
FREQ_LIMIT = {"daily": 1, "intraday": 1, "weekly": 5, "monthly": 23}
RETRAIN_WORD = {1: "monthly", 3: "quarterly", 6: "semi-annual", 12: "annual"}
WHY_PHRASE = {"complex": "simple arithmetic or a fixed rule",
              "estimates_unknown": "restates known data, estimates nothing unknown",
              "theory_assumptions": "no theory assumptions or fitted parameters",
              "decision_use": "does not change a decision"}
WHY_ORDER = ["complex", "estimates_unknown", "theory_assumptions", "decision_use"]  # T0..T3

WARNINGS = []


def warn(msg):
    if msg not in WARNINGS:
        WARNINGS.append(msg)


# ---------------------------------------------------------------- small helpers
def iso(s):
    """ISO 'YYYY-MM-DD' (optionally with a time part) → date; anything else → None.
    Only an ISO date counts as dated (a 'continuous' due is not a date)."""
    if not isinstance(s, str) or len(s) < 10 or not ISO_RX.match(s[:10]):
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def iso_or_month(s):
    """Like iso() but also reads 'YYYY-MM' (trigger `since` values) as the 1st."""
    d = iso(s)
    if d is None and isinstance(s, str) and re.match(r"^\d{4}-\d{2}$", s):
        d = date(int(s[:4]), int(s[5:7]), 1)
    return d


def md(d):
    """date or ISO string → 'MM-DD' (the compact form the owner reads on rows)."""
    if isinstance(d, str):
        return d[5:10] if iso(d) else d
    return d.isoformat()[5:] if d else ""


def weekdays_between(a, b):
    """Weekdays d with a < d <= b (holidays not excluded — the tooltip says so)."""
    if not a or not b or b <= a:
        return 0
    n, d = 0, a + timedelta(days=1)
    while d <= b:
        if d.weekday() < 5:
            n += 1
        d += timedelta(days=1)
    return n


def join_ids(ids):
    """['A'] → 'A'; ['A','B'] → 'A and B'; ['A','B','C'] → 'A, B and C'."""
    ids = list(ids)
    if len(ids) <= 1:
        return "".join(ids)
    return ", ".join(ids[:-1]) + " and " + ids[-1]


def plural(n, one, many=None):
    return f"{n} {one if n == 1 else (many or one + 's')}"


def cls_of(m):
    c = m.get("classification") or {}
    return c.get("effective_class") or c.get("class") or ("tool" if str(m.get("id", "")).startswith("T-") else "model")


def tier_of(m):
    try:
        return int(m.get("tier"))
    except (TypeError, ValueError):
        return None


def level(m, key):
    v = m.get(key)
    return v.get("rating") if isinstance(v, dict) else v


def is_prod(m):
    return m.get("status_kind") == "production"


def is_retired(m):
    return m.get("status_kind") == "retired"


def trig(m, tid):
    for t in m.get("triggers") or []:
        if t.get("id") == tid:
            return t
    return None


# ---------------------------------------------------------------- §4 definitions (pure)
def rating_class(m):
    """Rating class (§4). Head = text before the first ' — ', ' – ' or '('. Order matters:
    NOT FIT is its own class (validated, then failed) — never folded into NOT VALIDATED."""
    rc = (m.get("summary") or {}).get("rating_class")
    if rc:                                                   # Phase B: the engine ships it
        return rc
    v = m.get("validation") or {}
    status = str(v.get("status") or "").strip().lower()
    rating = str(v.get("rating") or "").strip()
    if status == "n/a" or not rating:
        return "n/a"
    full = rating.upper()
    head = re.split(r" — | – |\(", full, maxsplit=1)[0].strip()
    if head.startswith("NOT FIT"):
        return "NOT FIT"
    if "NOT RELIABLE" in head or "UNRELIABLE" in head:
        return "NOT RELIABLE"
    if "NOT VALIDATED" in head:
        return "NOT VALIDATED"
    if "LIMITED" in full or "WITH CONDITIONS" in full:
        return "LIMITED"
    if head.startswith("FIT") or "RELIABLE" in head:
        return "FIT"
    return "UNRECOGNISED"


def _sev_key(s):
    s = str(s or "").strip().lower()
    return "H" if s.startswith("h") else "M" if s.startswith("m") else "L" if s.startswith("l") else None


def open_counts(m):
    """(open High, open Medium, open Low, status_known). Only where status is recorded:
    structured observations with a status → the card's open_* → None ('not recorded').
    Never validation.counts (raised totals) and never validation.summary.open_high."""
    v = m.get("validation") or {}
    if "open_counts" in v:                                   # Phase B
        oc = v.get("open_counts")
        if isinstance(oc, dict):
            return oc.get("High"), oc.get("Medium"), oc.get("Low"), True
        return None, None, None, False
    obs = [o for o in (v.get("observations") or []) if isinstance(o, dict)]
    if any(str(o.get("status") or "").strip() for o in obs):
        n = {"H": 0, "M": 0, "L": 0}
        for o in obs:
            k = _sev_key(o.get("severity"))
            if k and not CLOSED_RX.match(str(o.get("status") or "")):
                n[k] += 1
        return n["H"], n["M"], n["L"], True
    if v.get("open_high") is not None:
        return v.get("open_high"), v.get("open_medium"), v.get("open_low"), True
    return None, None, None, False


def raised(m):
    """Findings raised (open or closed) by severity. Card counts with case-normalised keys;
    tools without counts: the severity prefix of each validation.findings[] string."""
    v = m.get("validation") or {}
    src = v.get("raised_counts") if isinstance(v.get("raised_counts"), dict) else v.get("counts")
    if isinstance(src, dict) and src:
        out = {"H": 0, "M": 0, "L": 0, "other": 0}
        for k, n in src.items():
            key = _sev_key(k)
            if isinstance(n, (int, float)):
                out[key or "other"] += int(n)
        return out
    finds = [f for f in (v.get("findings") or []) if isinstance(f, str)]
    if finds:
        out = {"H": 0, "M": 0, "L": 0, "other": 0}
        for f in finds:
            mm = re.match(r"^\s*(high|medium|low)\b", f, re.I)
            out[_sev_key(mm.group(1)) if mm else "other"] += 1
        return out
    return None


def cond_class(c):
    """open | closed | standing for one validation condition (§4), by the lower-cased
    status head. Two refinements over a bare head match (recorded in the lane report):
    a closed-class head that still says 'open' later ('done for the check, open for the
    run_all wiring') is partial → open; an unrecognised head that says 'open'
    anywhere is open without a WARN. Only a status with no signal at all WARNs."""
    sc = c.get("status_class")
    if sc:                                                   # Phase B
        sc = str(sc).lower()
        return "closed" if sc in ("done", "closed", "mitigated", "resolved") else \
               "standing" if sc == "standing" else "open"
    s = str(c.get("status") or "").strip().lower()
    head = (re.match(r"[a-z]+", s) or [None])[0]
    if head in ("open", "partial", "partially", "partly"):
        return "open"
    if head in ("done", "closed", "mitigated", "resolved"):
        return "open" if re.search(r"\bopen\b", s) else "closed"
    if head == "standing":
        return "standing"
    if re.search(r"\bopen\b", s):
        return "open"
    return None                                              # caller WARNs, counts as open


def conditions(m, run):
    """Validation conditions of use (§4): class counts, ISO-dated, overdue (open and due
    before run_date), due within 30 days (open, not yet past) and the next open due."""
    v = m.get("validation") or {}
    items = [c for c in (v.get("conditions") or []) if isinstance(c, dict)]
    out = {"n": len(items), "open": 0, "standing": 0, "closed": 0, "dated": 0,
           "overdue": [], "overdue_due": None, "overdue_days": 0,
           "due30": 0, "due30_ids": [], "due30_last": None,
           "next_due": None, "next_ids": [], "all_owned_dated": None}
    open_items = []
    for c in items:
        k = cond_class(c)
        if k is None:
            warn(f"{m.get('id')} condition {c.get('id')}: status {str(c.get('status'))[:40]!r} not recognised — counted open")
            k = "open"
        out[k] += 1
        d = iso(c.get("due"))
        if d:
            out["dated"] += 1
        if k == "open":
            open_items.append((c, d))
    over = sorted([(d, c) for c, d in open_items if d and d < run], key=lambda x: (x[0], str(x[1].get("id"))))
    out["overdue"] = [str(c.get("id")) for _, c in over]
    if over:
        out["overdue_due"] = over[0][0].isoformat()
        out["overdue_days"] = (run - over[0][0]).days
    soon = sorted([(d, c) for c, d in open_items if d and run <= d <= run + timedelta(days=30)],
                  key=lambda x: (x[0], str(x[1].get("id"))))
    out["due30"] = len(soon)
    out["due30_ids"] = [str(c.get("id")) for _, c in soon]
    out["due30_last"] = soon[-1][0].isoformat() if soon else None
    future = sorted([d for _, d in open_items if d and d >= run])
    if future:
        out["next_due"] = future[0].isoformat()
        out["next_ids"] = [str(c.get("id")) for c, d in open_items if d == future[0]]
    if open_items:                                           # Policy C4 proxy
        out["all_owned_dated"] = all(d and str(c.get("owner") or "").strip() for c, d in open_items)
    return out


def last_validation(m):
    """(Last validated, the other recorded date or None). Max of validation.date and the
    card's cadence.last_validation. Phase B: the engine reconciles cadence.last_validation to
    that max (flagged by last_validation_source) and keeps the card's own date in
    cadence.last_validation_card, so the two-date mark survives the reconcile."""
    cad = m.get("cadence") or {}
    a = iso((m.get("validation") or {}).get("date"))
    b = iso(cad.get("last_validation_card") if "last_validation_source" in cad else cad.get("last_validation"))
    if a and b:
        return (max(a, b).isoformat(), min(a, b).isoformat() if a != b else None)
    d = a or b
    return (d.isoformat() if d else None, None)


def changed(m, lv=None):
    """Newest versions[].date later than Last validated → {v, date}; else None."""
    lv = iso(lv) if isinstance(lv, str) else lv
    if lv is None:
        lv = iso(last_validation(m)[0])
    best = None
    for x in m.get("versions") or []:
        d = iso((x or {}).get("date"))
        if d and (best is None or d >= best[0]):
            best = (d, x)
    if best and lv and best[0] > lv:
        return {"v": str(best[1].get("v") or ""), "date": best[0].isoformat()}
    return None


def freshness(m, as_of):
    """Ranked-output entries only: weekdays since outputs.as_of vs the card's scoring frequency."""
    if not m.get("outputs_status") or m.get("outputs_status") == "empty":
        return None
    oa = iso((m.get("outputs") or {}).get("as_of"))
    freq = str((m.get("frequency") or {}).get("scoring") or "").strip().lower()
    behind = weekdays_between(oa, as_of) if oa else None
    lim = FREQ_LIMIT.get(freq)
    return {"as_of": oa.isoformat() if oa else None, "behind": behind, "freq": freq or None,
            "stale": bool(lim is not None and behind is not None and behind > lim)}


def stale(m, as_of):
    """Stale outputs (§4) → {as_of, behind, freq} or None when fresh / not ranked."""
    f = freshness(m, as_of)
    if f and f["stale"]:
        return {"as_of": f["as_of"], "behind": f["behind"], "freq": f["freq"]}
    return None


def _nm_reason(m, t):
    """Why a trigger is not measurable, from its note: waiting for labels / not wired / n/a."""
    note = str((t or {}).get("note") or "").lower()
    if "matures" in note:
        return "waiting_labels"
    if "no monitoring panel" in note:
        return "not_wired"
    if "not applicable" in note:
        return "n/a"
    if "no observations parsed" in note:
        return "not_recorded"
    if "cadence date missing" in note:
        return "no_cycle"
    return "other"


def _state(t):
    s = str((t or {}).get("state") or "not_measurable")
    return s if s in ("breach", "watch", "ok") else "na"


def mon(m, policy):
    """Monitoring facts (§4): drift (PSI), outcome loop, live panel, worst state and
    whether the tier's policy requirement (§4) is met."""
    tool = cls_of(m) == "tool"
    order = {"breach": 0, "watch": 1, "ok": 2, "na": 3}
    pb, ps = trig(m, "psi_breach"), trig(m, "psi_sustained")
    cands = [t for t in (pb, ps) if t]
    chosen = min(cands, key=lambda t: order[_state(t)]) if cands else None   # tie → psi_breach
    psi = _state(chosen) if chosen else "na"
    # Schema keys are always present; the detail keys psi_trig / psi_reason / outcome_until /
    # panel_as_of only when set (absent = null) — 33 entries × four nulls is ~2 KB of budget.
    out = {"psi": psi, "psi_val": None, "psi_since": None}
    if psi != "na":
        out.update(psi_val=chosen.get("value"), psi_since=chosen.get("since"), psi_trig=chosen.get("id"))
    else:
        out["psi_reason"] = "n/a" if tool else _nm_reason(m, chosen)
    of = trig(m, "outcome_floor")
    oc = _state(of) if of else "na"
    out.update(outcome=oc, outcome_reason=None)
    if oc == "na":
        out["outcome_reason"] = "n/a" if tool else _nm_reason(m, of)
        mm = re.search(r"matures\s+(\d{4}-\d{2}-\d{2})", str((of or {}).get("note") or ""))
        if mm:
            out["outcome_until"] = mm.group(1)
    ml = m.get("monitoring_live") if isinstance(m.get("monitoring_live"), dict) else None
    rag = str((ml or {}).get("verdict") or (ml or {}).get("overall_rag") or "").strip().lower()
    rag = rag if rag in ("green", "amber", "red") else None
    out["panel"] = rag
    if rag and (ml or {}).get("as_of"):
        out["panel_as_of"] = ml.get("as_of")
    states = [s for s in (psi, oc) if s != "na"] + ([{"red": "breach", "amber": "watch", "green": "ok"}[rag]] if rag else [])
    out["worst"] = min(states, key=lambda s: order[s]) if states else "none"
    out["perf_measured"] = sum(1 for tid in PERF if _state(trig(m, tid)) != "na")
    out["perf_of"] = len(PERF)
    t = tier_of(m)
    if tool:
        req, met = "n/a (tool)", None
    elif not is_prod(m):
        req, met = "n/a (not in production)", None
    elif t in (1, 2):
        req, met = "PSI + outcome loop", psi != "na" and oc != "na"
    elif t == 3:
        req, met = "quarterly outcome check", oc != "na"
    else:
        req, met = "annual / on trigger", None
    out["policy_req"], out["policy_met"] = req, met
    return out


def fwd(m):
    """Forward record (§4): vintages with forward.days ≥ 5 → mean excess vs SPY (%), beat, n."""
    if not m.get("outputs_status") or m.get("outputs_status") == "empty":
        return None
    xs = []
    for h in m.get("outputs_history") or []:
        f = (h or {}).get("forward") or {}
        if (f.get("days") or 0) >= 5 and isinstance(f.get("mean_ret"), (int, float)) and isinstance(f.get("spy_ret"), (int, float)):
            xs.append(f["mean_ret"] - f["spy_ret"])
    if not xs:
        return None
    return {"n": len(xs), "mean_excess": round(100 * sum(xs) / len(xs), 2), "beat": sum(1 for x in xs if x > 0)}


def fwd_h(m):
    """Horizon-locked forward record (schema v4): outputs_history[].forward_h rows that have matured with
    priced picks -> {n, mean_excess (pp, mean of the per-vintage excess), beat (count > 0), h}. Same gate
    as fwd(); null when no row has matured. The engine's perf_std.live ties to it (self_checks)."""
    if not m.get("outputs_status") or m.get("outputs_status") == "empty":
        return None
    xs, h = [], None
    for r in m.get("outputs_history") or []:
        f = (r or {}).get("forward_h") or {}
        if f.get("matured") and f.get("n") and isinstance(f.get("excess"), (int, float)):
            xs.append(f["excess"])
            h = f.get("h")
    if not xs:
        return None
    return {"n": len(xs), "mean_excess": round(sum(xs) / len(xs), 2) + 0.0, "beat": sum(1 for x in xs if x > 0), "h": h}


def lineage(models):
    """Declared lineage: feeds (downstream), fed_by (reverse), reach = transitive downstream
    MODELS (cycle-safe BFS), blast-radius key = min reached tier × 100 − models reached
    (999 when it reaches no model), and the shortest path to each indirectly reached model."""
    by_id = {m.get("id"): m for m in models if m.get("id")}
    feeds = {i: [f for f in ((m.get("classification") or {}).get("feeds") or []) if isinstance(f, str)]
             for i, m in by_id.items()}
    fed_by = {i: [] for i in by_id}
    for i, fs in feeds.items():
        for f in fs:
            if f in fed_by:
                fed_by[f].append(i)
            else:
                warn(f"{i} feeds unknown id {f}")
    out = {}
    for i in by_id:
        # BFS keeping EVERY shortest-path parent, so an indirect model reached two ways
        # (T-007 → M-004 → M-005 and T-007 → T-006 → M-005) shows both routes.
        dist, parents, q = {i: 0}, {i: []}, deque([i])
        while q:
            cur = q.popleft()
            for nx in feeds.get(cur, []):
                if nx not in by_id:
                    continue
                if nx not in dist:
                    dist[nx], parents[nx] = dist[cur] + 1, [cur]
                    q.append(nx)
                elif dist[nx] == dist[cur] + 1:
                    parents[nx].append(cur)
        reach = sorted(x for x in dist if x != i and cls_of(by_id[x]) == "model")
        tiers = [tier_of(by_id[x]) for x in reach if tier_of(by_id[x])]

        def routes(x):
            if x == i:
                return [[i]]
            return [r + [x] for pa in sorted(parents[x]) for r in routes(pa)]
        paths = [" → ".join(r) for x in reach if dist[x] >= 2 for r in routes(x)][:12]
        mt = min(tiers) if tiers else None
        out[i] = {"feeds": sorted(feeds[i]), "fed_by": sorted(fed_by[i]), "reach": reach,
                  "reach_min_tier": mt, "blast": (mt * 100 - len(reach)) if mt else 999, "paths": paths}
    return out


def why_tool(m, policy):
    """Why a tool (§4): the first classification test (T0..T3, policy order) recorded false."""
    if cls_of(m) != "tool":
        return None
    tests = (m.get("classification") or {}).get("tests") or {}
    order = [t.get("key") for t in ((policy or {}).get("classification_test") or {}).get("tests") or [] if t.get("key")] or WHY_ORDER
    for k in order:
        if tests.get(k) is False:
            return WHY_PHRASE.get(k, k)
    return None


def tool_findings(m):
    """Tools: review findings raised by severity (status never recorded for tools today)."""
    if cls_of(m) != "tool":
        return None
    r = raised(m)
    if r is None:
        return None
    n = len([f for f in ((m.get("validation") or {}).get("findings") or []) if isinstance(f, str)])
    return dict(r, n=n or sum(r.values()))


def due_item(m, cond, run):
    """Earliest not-yet-past of open-condition due, next retrain, next validation (retired → None)."""
    if is_retired(m):
        return None
    cands = []
    if cond.get("next_due"):
        cands.append((iso(cond["next_due"]), 0, "condition", list(cond.get("next_ids") or [])))
    cad = m.get("cadence") or {}
    for pri, kind, key in ((1, "retrain", "next_retrain"), (2, "validation", "next_validation")):
        d = iso(cad.get(key))
        if d and d >= run:
            cands.append((d, pri, kind, []))
    if not cands:
        return None
    d, _, kind, ids = min(cands, key=lambda x: (x[0], x[1]))
    return {"kind": kind, "ids": ids, "date": d.isoformat(), "days": (d - run).days}


def overdue(m, cond, run):
    """Overdue items (§4), counted as items: open conditions past due + a re-validation past
    next_validation + a retrain past next_retrain. Retired entries excluded."""
    if is_retired(m):
        return None
    cad = m.get("cadence") or {}
    nv, nr = iso(cad.get("next_validation")), iso(cad.get("next_retrain"))
    val = (run - nv).days if nv and nv < run else None
    rt = (run - nr).days if nr and nr < run else None
    cids = list(cond.get("overdue") or [])
    n = len(cids) + (1 if val else 0) + (1 if rt else 0)
    if not n:
        return None
    dates = [d for d in (iso(cond.get("overdue_due")), nv if val else None, nr if rt else None) if d]
    since = min(dates)
    return {"n": n, "cond": cids, "cond_due": cond.get("overdue_due"), "val_days": val, "rt_days": rt,
            "since": since.isoformat(), "days": (run - since).days,
            "max_days": max([cond.get("overdue_days") or 0, val or 0, rt or 0])}


# ---------------------------------------------------------------- §5 attention engine
def reasons(e, m, ctx):
    """Every red/amber/grey reason of one entry (§5), in kind order. Each carries the Needs
    text, the Home clause form and — for per-entry kinds — the Home row fields."""
    run, pol = ctx["run"], ctx["policy_triggers"]
    rs = []
    t = e["tier"] or 9
    vid = e["id"]

    def add(kind, sev, text, clause, **row):
        rs.append(dict(kind=kind, sev=sev, text=text, clause=clause, **row))

    # a retired entry asks nothing of anyone: its findings stay on its record, not in Needs (D-007, 2026-10-26)
    if e.get("retired"):
        return rs
    if e["exception"]:
        rc = e["rc"]
        txt = "In production, not validated" if rc == "NOT VALIDATED" else f"In production, rated {rc}"
        add("exception", "red" if t <= 2 else "amber", txt, txt[0].lower() + txt[1:],
            title=f"In production while rated {rc}", detail=e["rating_full"],
            since=(m.get("validation") or {}).get("date"),
            action="Log a time-boxed exception in Decisions, or take it out of production (policy §5)",
            href=f"#mrm/{vid}/validation")
    for tid in PERF:
        tr = trig(m, tid)
        if tr and tr.get("state") == "breach":
            name = (pol.get(tid) or {}).get("name") or tr.get("name") or tid
            add("breach", tr.get("severity") or (pol.get(tid) or {}).get("severity") or "red",
                f"{name}: breach ({tr.get('value')})", f"{tid.replace('_', ' ')} breach",
                title=f"{name}: breach at {tr.get('value')}", since=tr.get("since"),
                action=tr.get("action") or (pol.get(tid) or {}).get("action") or "",
                href=f"#mrm/{vid}/monitoring")
    od = e["od"]
    if od:
        parts, tparts, clauses, acts = [], [], [], []
        if od["cond"]:
            nc = len(od["cond"])
            parts.append(f"{plural(nc, 'condition')} past due since {md(od['cond_due'])}")
            tparts.append(f"{plural(nc, 'validation condition')} past due ({', '.join(od['cond'])})")
            clauses.append(f"{plural(nc, 'condition')} past due")
            acts.append("Close them or re-date them on the card")
        for key, tid, word in (("val_days", "validation_overdue", "re-validation"), ("rt_days", "retrain_overdue", "retrain")):
            if od[key]:
                parts.append(f"{word} {od[key]} d overdue")
                tparts.append(f"{word} {od[key]} days overdue")
                clauses.append(f"{word} overdue")
                acts.append((pol.get(tid) or {}).get("action") or "")
        sev = "red" if (t == 1 or od["max_days"] > 30) else "amber"
        add("overdue", sev, " · ".join(parts), " · ".join(clauses),
            title="; ".join(tparts), since=od["since"], action="; ".join(a for a in acts if a),
            href=f"#mrm/{vid}/validation")
    if isinstance(e["oh"], (int, float)) and e["oh"] > 0:
        since = next((a.get("since") for a in ctx["alerts"] if a.get("model_id") == vid
                      and a.get("trigger_id") == "open_high_observation"), None) \
            or (trig(m, "open_high_observation") or {}).get("since") or (m.get("validation") or {}).get("date")
        n = int(e["oh"])
        add("open_high", (pol.get("open_high_observation") or {}).get("severity") or "amber",
            f"{n} open High {'finding' if n == 1 else 'findings'}", f"{n} open High",
            title=f"{n} High {'finding' if n == 1 else 'findings'} open", since=since,
            action=(pol.get("open_high_observation") or {}).get("action") or "",
            href=f"#mrm/{vid}/validation")
    if e["stale"]:
        b = e["stale"]["behind"]
        add("stale", "amber", f"Outputs {b} sessions stale", f"outputs {b} sessions stale")
    if e["chg"]:
        ch = e["chg"]
        txt = f"{ch['v']} shipped {md(ch['date'])} after validation {md(e['lv'])}"
        add("changed", "red" if (t <= 2 and ch["days"] > 30) else "amber", txt, txt)
    for tid in PERF:
        tr = trig(m, tid)
        if tr and tr.get("state") == "watch":
            p = pol.get(tid) or {}
            if tid.startswith("psi"):
                if tid != (e["mon"].get("psi_trig") or tid):
                    continue                                 # one drift row: the worse PSI trigger
                val = tr.get("value")
                if tid == "psi_sustained":                   # its value is a month count, not a PSI
                    lv_ = p.get("level") or tr.get("level") or 0.1
                    title, clause = f"Drift watch: PSI > {lv_} for {val} months", f"drift watch (PSI > {lv_}, {val} months)"
                else:
                    title, clause = f"Drift watch: PSI {val}", f"drift watch (PSI {val})"
            else:
                title, clause = f"Outcome watch: {tr.get('value')}", "outcome watch"
            thr, unit = p.get("threshold", tr.get("threshold")), trigger_unit(p or dict(tr, id=tid))
            add("watch", "amber", title, clause, title=title, since=tr.get("since"),
                action=f"Breaches at {thr}{f' ({unit})' if unit else ''}. Then: {p.get('action') or tr.get('action') or ''}",
                href=f"#mrm/{vid}/monitoring")
    if e["decision"]:
        dd = e["decision"]
        txt = f"{dd['id']} open {dd['age_days']} d"
        add("decision", "grey", txt, txt)
    cond = e["_cond"]
    soon = []
    if cond["due30"]:
        ids = cond["due30_ids"]
        last = cond["due30_last"]
        same = all(x == last for x in [cond["next_due"]])
        word = "more" if cond["overdue"] else plural(len(ids), "condition").split(" ", 1)[1]
        if same:
            clause = f"{len(ids)} {word} due {md(last)}"
        else:
            clause = f"{len(ids)} {word} due by {md(last)}"
        soon.append((cond["next_due"], clause, f"{', '.join(ids[:3])}{' …' if len(ids) > 3 else ''} due {md(cond['next_due'])}"))
    cad = m.get("cadence") or {}
    if not is_retired(m):
        for key, word in (("next_retrain", "retrain"), ("next_validation", "re-validation")):
            d = iso(cad.get(key))
            if d and run <= d <= run + timedelta(days=30):
                soon.append((d.isoformat(), f"{word} due {md(d)}", f"{word[0].upper()}{word[1:]} due {md(d)}"))
    if soon:
        soon.sort()
        first = soon[0]
        add("due_soon", "grey", first[2], " · ".join(s[1] for s in soon),
            title=f"Due {first[0]} ({(iso(first[0]) - run).days} d): {first[2][0].lower()}{first[2][1:]}",
            since=None, action=f"Due {first[0]}", href=f"#mrm/{vid}/validation")
    return rs


def attn_key(rs, tier):
    """Per-entry sort key (§5): red/amber → sev·100 + kind·10 + tier; grey only → 200 + …;
    nothing → 900 + tier."""
    t = tier or 9
    if not rs:
        return 900 + t
    p = min(rs, key=lambda r: (SEV_RANK[r["sev"]], KIND[r["kind"]]))
    if p["sev"] in ("red", "amber"):
        return SEV_RANK[p["sev"]] * 100 + KIND[p["kind"]] * 10 + t
    return 200 + KIND[p["kind"]] * 10 + t


def _age(since, run):
    d = iso_or_month(since) if since else None
    return (run - d).days if d else None


def actions(entries, ctx):
    """Home 'Do next' rows (§5): one primary row per entry (its worst non-grouped reason; the
    rest become muted clauses), grouped stale rows per shared outputs.as_of, one changed row,
    one decision row and one estate-level coverage row; sorted severity → kind → tier → age → id."""
    run = ctx["run"]
    rows = []
    for e in entries.values():
        rs = e["_reasons"]
        own = [r for r in rs if r["kind"] not in GROUPED and r["sev"] in ("red", "amber")]
        if not own:
            own = [r for r in rs if r["kind"] == "due_soon"]   # grey due row only when nothing higher
        if not own:
            continue
        p = min(own, key=lambda r: (SEV_RANK[r["sev"]], KIND[r["kind"]]))
        others = sorted([r for r in rs if r is not p], key=lambda r: (SEV_RANK[r["sev"]], KIND[r["kind"]]))
        rows.append({"sev": p["sev"], "kind": p["kind"], "ids": [e["id"]], "tier": e["tier"],
                     "title": p.get("title") or p["text"], "detail": p.get("detail"),
                     "clauses": [r["clause"] for r in others], "since": p.get("since"),
                     "age_days": _age(p.get("since"), run), "action": p.get("action") or "",
                     "href": p.get("href") or f"#mrm/{e['id']}"})
    # stale: one row per shared outputs.as_of
    groups = {}
    for e in entries.values():
        if e["stale"]:
            groups.setdefault(e["stale"]["as_of"], []).append(e)
    for as_of, es in groups.items():
        es.sort(key=lambda x: x["id"])
        b = max(x["stale"]["behind"] for x in es)
        freqs = sorted({x["stale"]["freq"] for x in es if x["stale"]["freq"]})
        rows.append({"sev": "amber", "kind": "stale", "ids": [x["id"] for x in es],
                     "tier": min(x["tier"] or 9 for x in es), "title": "Stale outputs",
                     "detail": f"last scored {as_of} ({b} sessions, {'/'.join(freqs)})",
                     "clauses": [f"last scored {as_of} ({b} sessions, {'/'.join(freqs)})"],
                     "since": as_of, "age_days": _age(as_of, run),
                     "action": f"Re-run scoring; the picks on screen are {b} sessions old",
                     "href": "#mrm/models/overview/stale"})
    ch = sorted([e for e in entries.values() if e["chg"]], key=lambda x: x["id"])
    if ch:
        red = any((x["tier"] or 9) <= 2 and x["chg"]["days"] > 30 for x in ch)
        first = min(x["chg"]["date"] for x in ch)
        lst = ", ".join(f"{x['id']} ({x['chg']['v']}, {md(x['chg']['date'])})" for x in ch)
        rows.append({"sev": "red" if red else "amber", "kind": "changed", "ids": [x["id"] for x in ch],
                     "tier": min(x["tier"] or 9 for x in ch), "title": "Changed since validation",
                     "detail": lst, "clauses": [lst], "since": first, "age_days": _age(first, run),
                     "action": "Record whether each change is material: re-validate, or note 'not material' on the card (policy §4)",
                     "href": "#mrm/models/validation/changed"})
    decs = ctx["decisions_ranked"]
    if decs:
        d0 = decs[0]
        oldest = max(d["age_days"] or 0 for d in decs)
        rows.append({"sev": "grey", "kind": "decision", "ids": [],
                     "tier": d0["tier"],
                     "title": f"{plural(len(decs), 'decision')} open, oldest {oldest} days — first {d0['id']} ({d0['model_id']}, Tier {d0['tier']})",
                     "detail": "No response-time rule in policy yet, so decisions are grey.",
                     "clauses": [], "since": min(d["opened"] for d in decs if d["opened"]) if any(d["opened"] for d in decs) else None,
                     "age_days": oldest, "action": f"Decide {d0['id']} first (Tier {d0['tier']})",
                     "href": "#mrm/decisions"})
    cov = ctx["coverage_row"]
    if cov:
        rows.append(cov)
    rows.sort(key=lambda r: (SEV_RANK[r["sev"]], KIND[r["kind"]], r["tier"] or 9,
                             -(r["age_days"] if r["age_days"] is not None else -1), (r["ids"] or ["~"])[0]))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return [{k: r.get(k) for k in ("rank", "sev", "kind", "ids", "tier", "title", "detail", "clauses",
                                   "since", "age_days", "action", "href")} for r in rows]


# ---------------------------------------------------------------- estate-level blocks
def kri(entries, ctx, hist_rows):
    """The six Home 'Estate health' cells (§6.1 C), each with its definition tooltip."""
    ms = [e for e in entries.values() if e["cls"] == "model"]
    prod = [e for e in ms if e["status_kind"] == "production"]
    exc = sorted([e for e in ms if e["exception"]], key=lambda x: x["id"])
    ods = [e for e in entries.values() if e["od"]]
    n_cond = sum(len(e["od"]["cond"]) for e in ods)
    n_val = sum(1 for e in ods if e["od"]["val_days"])
    n_rt = sum(1 for e in ods if e["od"]["rt_days"])
    cond_ids = sorted(e["id"] for e in ods if e["od"]["cond"])
    due30 = sum(e["_cond"]["due30"] for e in entries.values() if not e["retired"])
    oh = sorted([e for e in entries.values() if isinstance(e["oh"], (int, float)) and e["oh"] > 0], key=lambda x: x["id"])
    known = sum(1 for e in entries.values() if e["status_known"])
    req = [e for e in ms if e["mon"]["policy_met"] is not None]
    met = [e for e in req if e["mon"]["policy_met"]]
    psi_on = sorted(e["id"] for e in req if e["mon"]["psi"] != "na")
    oc_on = sorted(e["id"] for e in req if e["mon"]["outcome"] != "na")
    ranked = [e for e in entries.values() if e["fresh"]]
    st = sorted([e for e in ranked if e["stale"]], key=lambda x: x["id"])
    by_date = {}
    for e in st:
        by_date.setdefault(e["stale"]["as_of"], []).append(e["id"])
    decs = ctx["decisions_ranked"]
    oldest = max([d["age_days"] or 0 for d in decs] or [0])
    on_tools = sum(1 for d in decs if str(d["model_id"]).startswith("T-"))
    cells = [
        {"key": "exceptions", "label": "In production without a usable rating", "value": len(exc), "denom": len(prod),
         "sub": " · ".join(f"{e['id']} T{e['tier']}" for e in exc) or "none",
         "sev": ("red" if any((e["tier"] or 9) <= 2 for e in exc) else "amber") if exc else None,
         "tip": f"Models in production (status_kind = production) whose validation rating is not FIT or LIMITED, out of {len(prod)} production models. Policy §5: production needs at least 'reliable with conditions'. A policy exception (PRA SS1/23 5.3 fn 23). Red when a Tier 1–2 model is affected.",
         "href": "#mrm/models/validation/exception"},
        {"key": "overdue", "label": "Overdue", "value": n_cond + n_val + n_rt, "denom": None,
         "sub": f"{plural(n_cond, 'condition')}{' on ' + ', '.join(cond_ids) if cond_ids else ''} · {plural(n_val, 'validation')} · {plural(n_rt, 'retrain')} · {plural(due30, 'condition')} due ≤ 30 days",
         "sev": (("red" if any(e["tier"] == 1 or e["od"]["max_days"] > 30 for e in ods) else "amber") if ods else None),
         "tip": "Items past their date, counted as items: open validation conditions past their due date, re-validations past next_validation and retrains past next_retrain. Retired entries excluded. Red when a Tier 1 item or any item is more than 30 days late.",
         "href": "#mrm/models/validation/overdue"},
        {"key": "open_high", "label": "Open High findings", "value": sum(int(e["oh"]) for e in oh), "denom": None,
         "sub": f"{'on ' + ', '.join(e['id'] for e in oh) + ' · ' if oh else ''}status recorded on {known} of {len(entries)}",
         "sev": "amber" if oh else None,
         "tip": "High-severity validation findings still open, counted only where the finding status is recorded (structured observations with a status, or the card's open_high). Everywhere else it is 'not recorded' — the raised totals (open or closed) are never used. Trigger: open_high_observation (amber).",
         "href": "#mrm/models/validation/openhigh"},
        {"key": "monitored", "label": "Monitored as policy requires", "value": len(met), "denom": len(req),
         "sub": f"production Tier 1–3 · PSI on {len(psi_on)}{' (' + ', '.join(psi_on) + ')' if psi_on else ''} · outcome loop on {len(oc_on)}{' (' + ', '.join(oc_on) + ')' if oc_on else ''}",
         "sev": "amber" if len(met) < len(req) else None,
         "tip": "Production Tier 1–3 models whose tier-required checks are measurable (policy §4): Tier 1–2 need drift (PSI) and the outcome loop, Tier 3 a quarterly outcome check. Tier 4 ('annual / on trigger') is not counted. PSI = how far this month's inputs moved from the training data.",
         "href": "#mrm/models/monitoring/monreq"},
        {"key": "stale", "label": "Stale outputs", "value": len(st), "denom": len(ranked),
         "sub": " · ".join(f"{' · '.join(ids)} since {md(d)}" for d, ids in sorted(by_date.items())) or "all fresh",
         "sev": "amber" if st else None,
         "tip": f"Of the {len(ranked)} models that publish a ranked list, those whose last scoring is older than the card's scoring frequency allows: weekdays since outputs.as_of exceed 1 (daily), 5 (weekly) or 23 (monthly). Holidays are not excluded.",
         "href": "#mrm/models/overview/stale"},
        {"key": "decisions", "label": "Decisions waiting", "value": len(decs), "denom": None,
         "sub": f"oldest {oldest} days · {on_tools} on tools" if decs else "none open",
         "sev": None,
         "tip": "Open decisions (decisions.json) that only the owner can make. No response-time rule in policy yet, so this figure is never coloured.",
         "href": "#mrm/decisions"},
    ]
    field = {"exceptions": "exceptions", "overdue": "overdue", "open_high": "open_high",
             "monitored": "monitored", "stale": "stale", "decisions": "decisions_open"}
    fields = hist_rows.get("fields") or []
    rows = hist_rows.get("rows") or []
    for c in cells:
        c["trend_from"] = rows[0][0] if rows else ctx["run"].isoformat()
        c["runs"] = len(rows)
        c["spark"] = None
        f = field[c["key"]]
        if len(rows) >= SPARK_MIN_ROWS and f in fields:
            ix = fields.index(f)
            c["spark"] = [r[ix] for r in rows[-SPARK_LEN:]]
    return cells


def tier_rating(entries, policy, run):
    """Tier × validation rating grid (§6.1 D right): models by rating class, tools apart;
    'prod' lists the production models in a not-usable cell (the only red text)."""
    cad = policy.get("cadence") or {}
    rows = []
    for t in (1, 2, 3, 4):
        c = cad.get(str(t)) or {}
        rm, vm = c.get("retrain_months"), c.get("revalidate_months")
        ob = " · ".join(x for x in (f"{RETRAIN_WORD.get(rm, f'{rm}-month')} retrain" if rm else "",
                                    f"{vm}-month re-validation" if vm else "", c.get("monitor") or "") if x)
        es = [e for e in entries.values() if e["tier"] == t]
        counts = {k: 0 for k in RATING_COLS}
        prod = {}
        for e in es:
            if e["cls"] != "model" or e["rc"] not in counts:
                continue
            counts[e["rc"]] += 1
            if e["rc"] not in USABLE and e["status_kind"] == "production":
                prod.setdefault(e["rc"], []).append(e["id"])
        tools = sorted(e["id"] for e in es if e["cls"] == "tool")
        nd = [(e["due"]["date"], e["id"], e["due"]["kind"]) for e in es if e["due"]]
        nd = min(nd) if nd else None
        rows.append({"tier": t, "obligation": ob, "counts": counts, "prod": prod, "tools": tools, "total": len(es),
                     "next_due": {"id": nd[1], "kind": nd[2], "date": nd[0]} if nd else None})
    return {"cols": RATING_COLS, "slug": RATING_SLUG, "rows": rows}


def controls(entries, ctx):
    """Policy controls C1–C10 (§6.6 A): a checklist, never a score."""
    es = list(entries.values())
    ms = [e for e in es if e["cls"] == "model"]
    tm = ctx["policy"].get("tier_matrix") or {}
    out = []

    def ctl(cid, name, sec, applies, evidence, pool, ok, short, note=None, unlock=None, measurable=True):
        if not measurable:
            out.append({"id": cid, "name": name, "sec": sec, "applies": applies, "evidence": evidence,
                        "met": None, "of": None, "failing": [], "state": "not_measurable", "note": note,
                        "unlock": unlock, "short": short})
            return
        fail = sorted(e["id"] for e in pool if not ok(e))
        out.append({"id": cid, "name": name, "sec": sec, "applies": f"{applies} ({len(pool)})", "evidence": evidence,
                    "met": len(pool) - len(fail), "of": len(pool), "failing": fail,
                    "state": "met" if not fail else "not_met", "note": note, "unlock": unlock, "short": short})

    ctl("C1", "Classified model vs tool", "§0", "all", "classification.tests", es,
        lambda e: e["_classified"], "classification")
    ctl("C2", "Tiered (materiality × complexity)", "§1–3", "all", "tier, materiality, complexity", es,
        lambda e: e["tier"] is not None and tm.get(f"{e['_mat']}|{e['_cx']}") == e["tier"], "tiering")
    prod = [e for e in ms if e["status_kind"] == "production"]
    ctl("C3", "Production needs a usable rating", "§5", "production models", "status_kind, rating class", prod,
        lambda e: e["usable"], "production without a usable rating")
    withopen = [e for e in es if e["_cond"]["open"] > 0]
    owned = sum(1 for e in withopen if e["_cond"]["all_owned_dated"])
    ctl("C4", "High conditions have an owner and a due date", "§5", "open conditions", "conditions[].owner/due", [],
        None, "High conditions owned and dated", measurable=False,
        note=f"conditions carry no severity; proxy shown: entries dating and owning every open condition, {owned} of {len(withopen)}",
        unlock="record a severity on each condition, or set remediation deadlines by severity in policy")
    live = [e for e in es if not e["retired"]]
    ctl("C5", "Re-validated on the tier clock", "§4", "non-retired", "cadence.next_validation", live,
        lambda e: not (e["od"] and e["od"]["val_days"]), "re-validation on the tier clock")
    rt = [e for e in live if e["nr"]]
    ctl("C6", "Retrained on the tier clock", "§4", "non-retired with a retrain cycle", "cadence.next_retrain", rt,
        lambda e: not (e["od"] and e["od"]["rt_days"]), "retraining on the tier clock")
    req = [e for e in ms if e["mon"]["policy_met"] is not None]
    ctl("C7", "Monitored as the tier requires", "§4", "production Tier 1–3", "triggers[] psi/outcome measurable", req,
        lambda e: e["mon"]["policy_met"], "monitoring as the tier requires")
    ctl("C8", "Finding status recorded", "§7 + trigger", "all", "observations[].status / open_high", es,
        lambda e: e["status_known"], "finding status recorded")
    ctl("C9", "Challenger decided within 60–90 days", "§4", "challengers", "none in the feed", [], None,
        "challenger decisions", measurable=False, note="no challenger field on the cards",
        unlock="record a challenger start date on the card")
    ctl("C10", "Card complete (validator clean)", "card validator", "all", "card_issue_counts", es,
        lambda e: e["_card_clean"], "card completeness")
    return out


def _lvl(x):
    """A policy level as the policy writes it: 0.1 → '0.10' (two decimals, as in 'PSI above 0.10')."""
    return f"{x:.2f}" if isinstance(x, float) else str(x)


def trigger_unit(p):
    """What a trigger's watch / breach level counts, in a few words taken from the policy's
    own metric, level and consecutive fields — so a bare '3' reads as '3 months in a row with
    PSI above 0.10'. Unknown trigger → its metric, trimmed; no metric → None."""
    p = p or {}
    tid, lvl, run = p.get("id"), p.get("level"), p.get("consecutive")
    if tid == "psi_breach":
        return "max PSI in any month"
    if tid == "psi_sustained":
        return f"months in a row with PSI above {_lvl(lvl)}" if lvl is not None else "months in a row of raised PSI"
    if tid == "outcome_floor":
        return (f"matured cohorts in a row below the hit-rate floor (fires at {run})" if run
                else "matured cohorts below the hit-rate floor")
    if tid == "open_high_observation":
        return "open High findings (fires above 0)"
    if tid == "retrain_overdue":
        return "days past the next retrain date"
    if tid == "validation_overdue":
        return "days past the next re-validation date"
    met = re.sub(r"\s+", " ", str(p.get("metric") or "")).strip()
    if not met:
        return None
    return met if len(met) <= 48 else met[:48].rsplit(" ", 1)[0] + "…"


def trigger_rows(entries, models, ctx):
    """What fires an alert (§6.6 B): one row per policy trigger with its measurability split
    and `unit` (what the watch / breach levels count, see trigger_unit)."""
    out = []
    for p in ctx["policy"].get("triggers") or []:
        tid = p.get("id")
        mm = mt = 0
        firing, fstate, nm = [], {}, {}
        for m in models:
            e = entries[m["id"]]
            t = trig(m, tid)
            s = _state(t) if t else "na"
            if s != "na":
                if e["cls"] == "model":
                    mm += 1
                else:
                    mt += 1
                if s in ("watch", "breach"):
                    firing.append(e["id"])
                    fstate[e["id"]] = s
            else:
                r = "n/a" if (e["cls"] == "tool" and tid in PERF) else _nm_reason(m, t)
                nm[r] = nm.get(r, 0) + 1
        out.append({"id": tid, "name": p.get("name"), "family": "performance" if tid in PERF else "governance",
                    "rule": p.get("rule"), "watch_at": p.get("watch_at"), "threshold": p.get("threshold"),
                    "unit": trigger_unit(p),
                    "severity": p.get("severity"), "action": p.get("action"), "meas_models": mm, "meas_tools": mt,
                    "firing": sorted(firing), "firing_state": fstate, "not_measurable": nm})
    return out


def suggested(entries, ctx):
    """Decisions the hub suggests but nobody has logged (§6.7 B): each policy exception and
    each change since validation, with a ready decisions.json stub (next free D-id)."""
    decs = ctx["decisions_all"]
    nums = [int(m.group(1)) for d in decs for m in [re.match(r"^D-(\d+)$", str(d.get("id") or ""))] if m]
    nxt = (max(nums) if nums else 0) + 1
    run = ctx["run"].isoformat()
    out = []

    def logged(eid, words):
        for d in decs:
            if d.get("model_id") != eid:
                continue
            txt = f"{d.get('title') or ''} {d.get('question') or ''}".lower()
            if all(w.lower() in txt for w in words):
                return True
        return False

    es = sorted(entries.values(), key=lambda e: (e["tier"] or 9, e["id"]))
    items = []
    for e in es:
        if e["exception"] and not logged(e["id"], ["exception"]):
            items.append(("exception", e))
    for e in sorted([e for e in es if e["chg"]], key=lambda x: x["id"]):
        if not logged(e["id"], [e["chg"]["v"], "material"]):
            items.append(("changed", e))
    for kind, e in items:
        eid = e["id"]
        if kind == "exception":
            title = f"Approve a time-boxed exception for {eid} or take it out of production"
            q = (f"{eid} (Tier {e['tier']}) runs in production rated {e['rc']}; policy §5 needs at least 'reliable "
                 f"with conditions'. Approve a time-boxed exception, or take it out of production until validated?")
            opts = ["Approve a time-boxed exception (scope, expiry date, compensating control, owner)",
                    "Take it out of production until it is validated",
                    "Re-validate now and decide on the result"]
            basis = "policy §5; PRA SS1/23 5.3"
        else:
            ch = e["chg"]
            title = f"Is {eid}'s {ch['v']} ({md(ch['date'])}) a material change?"
            q = (f"{eid} shipped {ch['v']} on {ch['date']}, after its {e['lv']} validation. A material change "
                 f"triggers re-validation (policy §4). Is {ch['v']} material?")
            opts = ["Material → schedule a re-validation",
                    "Not material → record 'not material' and the reason on the card's version entry"]
            basis = "policy §4 (material change), §6 (version records its validation status)"
        stub = {"id": f"D-{nxt:03d}", "model_id": eid, "title": title, "question": q, "options": opts,
                "recommendation": "", "status": "open", "opened": run}
        nxt += 1
        out.append({"kind": kind, "id": eid, "title": title, "question": q, "basis": basis, "stub": stub})
    return out


def changes(models, entries, ctx, days=30):
    """Dated estate events (§6.7 C): versions, validations, registrations, decisions,
    alerts; one row per entry per day. Returns (last `days` days newest first, older count)."""
    run = ctx["run"]
    lo = run - timedelta(days=days)
    ev = []
    for m in models:
        i = m["id"]
        for x in m.get("versions") or []:
            d = iso((x or {}).get("date"))
            if not d:
                continue
            s = str(x.get("summary") or "").strip()
            if not s or s.lower().startswith("see development.md"):
                s = "summary not written"
            s = re.sub(r"\s+", " ", s)
            ev.append((d, i, "version", f"{x.get('v')} — {s[:70] + '…' if len(s) > 70 else s}"))
        d = iso((m.get("validation") or {}).get("date"))
        if d:
            rc = entries[i]["rc"]
            ev.append((d, i, "validation", "reviewed" if rc == "n/a" else f"validated — {rc}"))
        d = iso(m.get("created"))
        if d:
            ev.append((d, i, "registered", "registered"))
    for dd in ctx["decisions_all"]:
        d = iso(dd.get("opened"))
        if d:
            ev.append((d, dd.get("model_id"), "decision", f"{dd.get('id')} opened"))
        d = iso(dd.get("decided"))
        if d:
            ev.append((d, dd.get("model_id"), "decided", f"{dd.get('id')} decided — {str(dd.get('decision') or '')[:60]}"))
    for a in ctx["alerts"]:
        d = iso(a.get("since"))
        if d:
            name = (ctx["policy_triggers"].get(a.get("trigger_id")) or {}).get("name") or a.get("trigger_id")
            ev.append((d, a.get("model_id"), "alert", f"alert raised — {name}"))
    # Same day + same entry → one row: kind = the most telling event, texts joined in that order.
    rank = {"version": 0, "validation": 1, "decided": 2, "decision": 3, "alert": 4, "registered": 5}
    merged = {}
    for d, i, k, t in ev:
        merged.setdefault((d, i), []).append((rank.get(k, 9), k, t))
    rows = []
    for (d, i), xs in merged.items():
        xs.sort()
        rows.append((d, i, xs[0][1], " · ".join(x[2] for x in xs)))
    recent = [x for x in rows if lo < x[0] <= run]
    recent.sort(key=lambda x: (x[0], x[1] or ""), reverse=True)
    return ([{"date": d.isoformat(), "id": i, "kind": k, "text": t} for d, i, k, t in recent],
            len(rows) - len(recent))


def blind_spots(entries, ctx, lin, trend_from):
    """'Can't see yet' (§6.1 E): the named limits of what the feed records."""
    es = list(entries.values())
    n = len(es)
    oc = sum(1 for e in es if e["mon"]["outcome"] != "na")
    wait = [e for e in es if e["mon"]["outcome_reason"] == "waiting_labels"]
    w = "; ".join(f"{e['id']} waits for labels until {e['mon'].get('outcome_until') or 'its first matured cohort'}" for e in wait)
    known = sorted(e["id"] for e in es if e["status_known"])
    iso_ = sorted(i for i, l in lin.items() if not l["feeds"] and not l["fed_by"])
    iso12 = [i for i in iso_ if entries[i]["cls"] == "model" and (entries[i]["tier"] or 9) <= 2]
    two = sorted(e["id"] for e in es if e["lv_alt"])
    out = [f"Outcome loop wired on {oc} of {n} entries{' (' + w + ')' if w else ''}",
           f"Finding status recorded on {len(known)} of {n} ({', '.join(known)}); elsewhere only raised totals exist",
           f"Trends start {trend_from}: risk metrics before the first stored run cannot be backfilled",
           f"Declared lineage covers {n - len(iso_)} of {n} ({len(iso_)} declare no link"
           + (f", incl. Tier 1–2 models {', '.join(iso12)}" if iso12 else "") + ")",
           f"{len(two)} entries carry two last-validation dates (report vs card)",
           "Finding age is measured from the validation date (no per-finding raise dates)"]
    return out


def chips(entries, ctx):
    """Chip catalogue per segment (§3.2) and per-entry chip lists (same predicates, so a
    chip's n always equals the rows it opens)."""
    pol = ctx["policy"]
    tm = pol.get("tier_matrix") or {}
    mats, cxs = pol.get("materiality_levels") or ["High", "Medium", "Low"], pol.get("complexity_levels") or ["High", "Medium", "Low"]
    for e in entries.values():
        c = []
        if e["cls"] == "model":
            if e["sev"] in ("red", "amber"):
                c.append("attn")
            if e["status_kind"] == "production":
                c.append("prod")
            if not e["usable"]:
                c.append("unusable")
            if e["due"] and e["due"]["days"] <= 90:
                c.append("due90")
            if e["exception"]:
                c.append("exception")
            if e["od"]:
                c.append("overdue")
            if isinstance(e["oh"], (int, float)) and e["oh"] > 0:
                c.append("openhigh")
            if e["stale"]:
                c.append("stale")
            if e["chg"]:
                c.append("changed")
            if e["_watch"]:
                c.append("watch")
            if e["decision"]:
                c.append("decision")
            if e["mon"]["policy_met"] is not None:
                c.append("monreq")
            if e["tier"]:
                c.append(f"t{e['tier']}")
                if e["rc"] in RATING_SLUG:
                    c.append(f"t{e['tier']}-{RATING_SLUG[e['rc']]}")
        else:
            if e["reach_min_tier"] and e["reach_min_tier"] <= 2:
                c.append("reach12")
            if e["decision"]:
                c.append("decision")
            if e["as_model"]:
                c.append("asmodel")
            if any(entries[x]["exception"] for x in e["reach"]):
                c.append("feedsexc")
            if e["tier"]:
                c.append(f"t{e['tier']}")
        if e["_mat"] in LEVEL and e["_cx"] in LEVEL:
            c.append(f"mx-{LEVEL[e['_mat']]}{LEVEL[e['_cx']]}")
        e["chips"] = c

    def n_of(seg, cid):
        return sum(1 for e in entries.values() if e["cls"] == seg and cid in e["chips"])

    def mk(seg, cid, label, visible, tip, lens=None, sort=None, always=True):
        n = n_of(seg, cid)
        if not always and n == 0:
            return None
        return {"id": cid, "label": label, "n": n, "visible": visible, "tip": tip, "lens": lens, "sort": sort}

    M = [
        mk("model", "attn", "Needs action", True, "At least one red or amber reason: a production exception, a performance breach, an overdue item, open High findings, stale outputs, a change since validation or a drift watch. Decisions and due-soon items are grey and do not count."),
        mk("model", "prod", "In production", True, "status_kind = production (the full status text is in the Status column)."),
        mk("model", "unusable", "No usable rating", True, "Validation rating is not FIT or LIMITED. Policy §5: production needs at least 'reliable with conditions'."),
        mk("model", "due90", "Due ≤ 90 days", True, "The earliest not-yet-past open-condition due date, retrain or re-validation falls within 90 days. Retired entries excluded; overdue items are under Needs.", "validation", {"key": "_hDue", "dir": "asc"}),
        mk("model", "exception", "In production without a usable rating", False, "Policy exception (policy §5; PRA SS1/23 5.3 fn 23).", "validation"),
        mk("model", "overdue", "Overdue", False, "Open conditions past due, re-validations or retrains past their date.", "validation", {"key": "_hCondOver", "dir": "desc"}),
        mk("model", "openhigh", "Open High findings", False, "Open High findings where status is recorded.", "validation", {"key": "_hOpenH", "dir": "desc"}),
        mk("model", "stale", "Stale outputs", False, "Ranked outputs older than the card's scoring frequency allows.", "overview"),
        mk("model", "changed", "Changed since validation", False, "A version shipped after the last validation — materiality not recorded (policy §4).", "validation"),
        mk("model", "watch", "Performance check on watch", False, "A drift (PSI) or outcome check is in its watch band.", "monitoring"),
        mk("model", "decision", "Open decision", False, "An open decision in decisions.json names this model."),
        mk("model", "monreq", "Production Tier 1–3 (monitoring required)", False, "The denominator of 'Monitored as policy requires' (policy §4).", "monitoring"),
    ]
    T = [
        mk("tool", "reach12", "Feeds a Tier 1–2 model", True, "Declared lineage (partial): the tool reaches at least one Tier 1–2 model, directly or through other entries."),
        mk("tool", "decision", "Open decision", True, "An open decision in decisions.json names this tool."),
        mk("tool", "asmodel", "Reviewed as a model", True, "classification.review_as_model: a material tool that is tiered, validated and monitored like a model (PRA SS1/23 DQM)."),
        mk("tool", "feedsexc", "Feeds a production model without a usable rating (inherited, not measured)", False, "The tool reaches a model that is in production without a usable rating; its own risk is inherited, not measured."),
    ]
    for t in (1, 2, 3, 4):
        M.append(mk("model", f"t{t}", f"Tier {t}", False, ""))
        T.append(mk("tool", f"t{t}", f"Tier {t}", False, ""))
        for rc, slug in RATING_SLUG.items():
            M.append(mk("model", f"t{t}-{slug}", f"Tier {t} · {rc}", False, "", always=False))
    for a in mats:
        for b in cxs:
            if a in LEVEL and b in LEVEL and f"{a}|{b}" in tm:
                cid = f"mx-{LEVEL[a]}{LEVEL[b]}"
                lab = f"{a} materiality × {b} complexity"
                M.append(mk("model", cid, lab, False, f"Tier {tm[f'{a}|{b}']}", always=False))
                T.append(mk("tool", cid, lab, False, f"Tier {tm[f'{a}|{b}']}", always=False))
    return {"models": [c for c in M if c], "tools": [c for c in T if c]}


def verdicts(entries, acts, ctx, ctl, lin, sugg):
    """One computed sentence per page (§6 templates)."""
    es = list(entries.values())
    ms = sorted([e for e in es if e["cls"] == "model"], key=lambda e: e["id"])
    ts = sorted([e for e in es if e["cls"] == "tool"], key=lambda e: e["id"])
    decs = ctx["decisions_ranked"]
    oldest = max([d["age_days"] or 0 for d in decs] or [0])
    need_m = [e for e in ms if e["sev"] in ("red", "amber")]
    need_t = [e for e in ts if e["sev"] in ("red", "amber")]
    v = {}

    # --- home
    def dsent():
        if not decs:
            return "No decisions wait on you."
        return f"{plural(len(decs), 'decision')} {'waits' if len(decs) == 1 else 'wait'} on you (oldest {oldest} days)."

    kinds = []
    for a in acts:
        if a["sev"] in ("red", "amber") and a["kind"] not in kinds:
            kinds.append(a["kind"])

    def clause(k):
        if k == "exception":
            ids = [e["id"] for e in ms if e["exception"]]
            return f"{join_ids(ids)} {'runs' if len(ids) == 1 else 'run'} in production without a usable rating"
        if k == "overdue":
            od = sorted([e for e in es if e["od"]], key=lambda e: e["id"])
            ids = [e["id"] for e in od]
            n = sum(e["od"]["n"] for e in od)
            dmax = max(e["od"]["max_days"] for e in od)
            if all(not e["od"]["val_days"] and not e["od"]["rt_days"] for e in od):
                if len(od) == 1:
                    return f"{plural(n, 'validation condition')} on {ids[0]} {'is' if n == 1 else 'are'} {dmax} days past due"
                return f"{plural(n, 'validation condition')} on {join_ids(ids)} are up to {dmax} days past due"
            return f"{plural(n, 'item')} {'is' if n == 1 else 'are'} past due on {join_ids(ids)} (up to {dmax} days)"
        if k == "open_high":
            oh = sorted([e for e in es if isinstance(e["oh"], (int, float)) and e["oh"] > 0], key=lambda e: e["id"])
            n = sum(int(e["oh"]) for e in oh)
            return f"{plural(n, 'High finding')} {'is' if n == 1 else 'are'} open on {join_ids([e['id'] for e in oh])}"
        if k == "breach":
            bs = [a for a in acts if a["kind"] == "breach"]
            return "; ".join(f"{a['ids'][0]} breached {a['title'].split(':')[0].lower()}" for a in bs)
        if k == "stale":
            return f"outputs are stale on {join_ids(sorted(e['id'] for e in es if e['stale']))}"
        if k == "changed":
            ids = sorted(e["id"] for e in es if e["chg"])
            return f"{join_ids(ids)} changed since validation"
        if k == "watch":
            ws = [a for a in acts if a["kind"] == "watch"]
            return "; ".join(f"{a['ids'][0]} is on {a['title'].split(':')[0].lower()}"
                             f"{' (' + a['title'].split(': ', 1)[1] + ')' if ': ' in a['title'] else ''}" for a in ws)
        return k

    nouns = {"stale": "stale outputs", "changed": "changes since validation", "exception": "production exceptions",
             "overdue": "overdue items", "open_high": "open High findings",
             "watch": "a drift watch" if sum(1 for a in acts if a["kind"] == "watch") == 1 else "drift watches",
             "breach": "a performance breach" if sum(1 for a in acts if a["kind"] == "breach") == 1 else "performance breaches"}
    if need_m or need_t:
        who = []
        if need_m:
            who.append(plural(len(need_m), "model"))
        if need_t:
            who.append(plural(len(need_t), "tool"))
        verb = "needs" if len(need_m) + len(need_t) == 1 else "need"
        s = f"{' and '.join(who)} {verb} action — " + "; ".join(clause(k) for k in kinds[:3])
        if kinds[3:]:
            s += "; also " + join_ids([nouns.get(k, k) for k in kinds[3:]])
        v["home"] = s + ". " + dsent()
    else:
        nd = sorted([e for e in es if e["due"]], key=lambda e: (e["due"]["date"], e["id"]))
        tail = f" Next due: {nd[0]['due']['kind']} {nd[0]['id']} on {nd[0]['due']['date']}." if nd else ""
        v["home"] = f"Nothing needs action. {dsent()}{tail}"

    # --- models
    prod = [e for e in ms if e["status_kind"] == "production"]
    ok = [e for e in prod if e["usable"]]
    bad = [e["id"] for e in prod if not e["usable"]]
    s = f"{len(ms)} models: {len(prod)} in production, {len(ok)} of them with a usable rating"
    s += f" (not {', '.join(bad)})." if bad else "."
    if need_m:
        first = min(need_m, key=lambda e: (e["attn"], e["id"]))
        s += f" {len(need_m)} need action, first {first['id']} ({first['needs_text'][0].lower()}{first['needs_text'][1:]})."
    else:
        s += " None need action."
    nchg = sum(1 for e in ms if e["chg"])
    nst = sum(1 for e in ms if e["stale"])
    s += f" {nchg} changed since validation; " + (f"outputs stale on {nst}." if nst else "outputs are fresh.")
    v["models"] = s
    perf_m = sum(e["mon"]["perf_measured"] for e in ms)
    oc = sum(1 for e in ms if e["mon"]["outcome"] != "na")
    pan = [e for e in ms if e["mon"]["panel"]]
    v["models_monitoring"] = (f"Performance checks measurable on {perf_m} of {len(ms) * len(PERF)} · outcome loop on {oc} · "
                              f"monitoring panels on {len(pan)} ({sum(1 for e in pan if e['status_kind'] == 'production')} in production).")

    # --- tools
    asm = [e["id"] for e in ts if e["as_model"]]
    s = f"{len(ts)} tools, reviewed for correctness rather than validated"
    if asm:
        s += f" ({join_ids(asm)} {'is' if len(asm) == 1 else 'are'} reviewed as {'a model' if len(asm) == 1 else 'models'})"
    s += "."
    r12 = [e for e in ts if e["reach_min_tier"] and e["reach_min_tier"] <= 2]
    top = max(ts, key=lambda e: (len(e["reach"]), -int(e["id"][2:]))) if ts else None
    if top and top["reach"]:
        hi = [x for x in top["reach"] if (entries[x]["tier"] or 9) <= 2]
        tiers = sorted({entries[x]["tier"] for x in hi})
        tw = f"Tier {tiers[0]}" if len(tiers) == 1 else "Tier 1–2"
        s += f" {len(r12)} feed a Tier 1–2 model; {top['id']} reaches the most ({plural(len(top['reach']), 'model')}"
        s += f", {len(hi)} of them {tw})." if hi else ")."
    tdec = [d for d in decs if str(d["model_id"]).startswith("T-")]
    if tdec:
        ids = sorted({d["model_id"] for d in tdec})
        s += (f" {plural(len(tdec), 'open decision')} {'sits' if len(tdec) == 1 else 'sit'} on tools ({', '.join(ids)}), "
              f"oldest {max(d['age_days'] or 0 for d in tdec)} days.")
    nr = sorted([(e["nv"], e["id"]) for e in ts if e["nv"] and iso(e["nv"]) and iso(e["nv"]) >= ctx["run"]])
    if nr:
        s += f" Next review: {nr[0][1]} on {nr[0][0]}."
    v["tools"] = s

    # --- policy
    p = ctx["policy"]
    met = [c for c in ctl if c["state"] == "met"]
    nm = [c for c in ctl if c["state"] == "not_met"]
    nmx = [c for c in ctl if c["state"] == "not_measurable"]

    def cphrase(c):
        if c["id"] == "C3":
            return f"{c['short']} ({', '.join(c['failing'])})"
        return f"{c['short']} ({c['met']} of {c['of']})"

    s = f"Policy v{p.get('version')} (effective {p.get('effective')}): {len(met)} of {len(ctl)} controls met"
    if nm:
        s += f"; {len(nm)} not met — " + ", ".join(cphrase(c) for c in nm)
    if nmx:
        s += f"; {len(nmx)} not measurable yet"
    v["policy"] = s + "."

    # --- decisions
    if decs:
        opened = sorted({d["opened"] for d in decs if d["opened"]})
        if len(opened) == 1:
            s = f"{plural(len(decs), 'decision')} open, {'opened' if len(decs) == 1 else 'all opened'} {opened[0]} ({oldest} days)."
        else:
            s = f"{plural(len(decs), 'decision')} open, oldest opened {opened[0]} ({oldest} days)."
        d0 = decs[0]
        s += f" Highest stakes: {d0['id']} on {d0['model_id']} (Tier {d0['tier']})."
        nt = sum(1 for d in decs if str(d["model_id"]).startswith("T-"))
        if nt:
            s += f" {nt} concern{'s' if nt == 1 else ''} tools."
    else:
        s = "No decisions open."
    if sugg:
        s += f" The hub suggests {len(sugg)} more to log."
    v["decisions"] = s
    return v


# ---------------------------------------------------------------- history
HIST_FIELDS = ["run_date", "as_of", "models", "tools", "exceptions", "exceptions_denom", "overdue", "open_high",
               "status_known", "monitored", "monitored_denom", "psi_on", "stale", "ranked", "decisions_open",
               "decisions_oldest", "needs_models", "needs_tools", "checks_measurable", "checks_total",
               "rc_fit", "rc_limited", "rc_notfit", "rc_notreliable", "rc_notvalidated"]


def history_row(hub, entries, models):
    k = {c["key"]: c for c in hub["kri"]}
    ms = [e for e in entries.values() if e["cls"] == "model"]
    meas = sum(1 for m in models for t in (m.get("triggers") or []) if _state(t) != "na")
    tot = sum(len(m.get("triggers") or []) for m in models)
    req = [e for e in ms if e["mon"]["policy_met"] is not None]
    rc = {x: sum(1 for e in ms if e["rc"] == x) for x in RATING_COLS}
    return [hub["run_date"], hub["as_of"], hub["counts"]["models"], hub["counts"]["tools"],
            k["exceptions"]["value"], k["exceptions"]["denom"], k["overdue"]["value"], k["open_high"]["value"],
            sum(1 for e in entries.values() if e["status_known"]), k["monitored"]["value"], k["monitored"]["denom"],
            sum(1 for e in req if e["mon"]["psi"] != "na"), k["stale"]["value"], k["stale"]["denom"],
            k["decisions"]["value"], max([d["age_days"] or 0 for d in hub["decisions"]] or [0]),
            hub["counts"]["needs_models"], hub["counts"]["needs_tools"], meas, tot,
            rc["FIT"], rc["LIMITED"], rc["NOT FIT"], rc["NOT RELIABLE"], rc["NOT VALIDATED"]]


def read_history(path=HIST):
    try:
        h = json.loads(Path(path).read_text())
        if isinstance(h, dict) and isinstance(h.get("rows"), list) and isinstance(h.get("fields"), list):
            if h["fields"] != HIST_FIELDS:                   # re-map rows onto the current field list
                ix = {f: i for i, f in enumerate(h["fields"])}
                h = {"fields": HIST_FIELDS,
                     "rows": [[r[ix[f]] if f in ix and ix[f] < len(r) else None for f in HIST_FIELDS] for r in h["rows"]]}
            return h
    except FileNotFoundError:
        pass
    except Exception as e:                                   # noqa: BLE001
        warn(f"history file unreadable ({type(e).__name__}) — starting a new one")
    return {"fields": HIST_FIELDS, "rows": []}


def upsert(hist, row):
    """Upsert by run_date (§9.3): a same-day rerun replaces its row, duplicate dates already in
    the file collapse to the last one, undated rows are dropped; sorted; capped at HIST_CAP."""
    by = {}
    for r in hist.get("rows") or []:
        if isinstance(r, list) and r and r[0]:
            by[str(r[0])] = r
    by[str(row[0])] = row
    return {"fields": HIST_FIELDS, "rows": [by[k] for k in sorted(by)][-HIST_CAP:]}


def atomic_write(path, text):
    """Write via a unique dot-prefixed temp file in the same directory + os.replace, so a
    reader never sees a half-written file and two concurrent runs never share a temp name.
    The temp is removed on failure (web/ is rsynced to the public site as-is)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------- assembly
def build(feed, hist=None):
    """feed dict (+ history dict) → (hub dict, entries with private fields, new history)."""
    WARNINGS.clear()
    run = iso(feed.get("run_date")) or date.today()
    as_of = iso(feed.get("as_of")) or run
    policy = feed.get("policy") or {}
    models = [m for m in (feed.get("models") or []) if isinstance(m, dict) and m.get("id")]
    ptrig = {t.get("id"): t for t in policy.get("triggers") or [] if isinstance(t, dict)}
    by_id = {m["id"]: m for m in models}
    decs_all = [d for d in (feed.get("decisions") or []) if isinstance(d, dict)]
    ctx = {"run": run, "as_of": as_of, "policy": policy, "policy_triggers": ptrig,
           "alerts": [a for a in (feed.get("alerts") or []) if isinstance(a, dict)], "decisions_all": decs_all}

    # ranked open decisions (§6.7 A): tier of model_id, then oldest, then id
    dr = []
    for d in decs_all:
        if str(d.get("status") or "").lower() != "open":
            continue
        mid = d.get("model_id")
        t = tier_of(by_id.get(mid) or {})
        op = iso(d.get("opened"))
        dr.append({"id": d.get("id"), "model_id": mid, "tier": t, "title": d.get("title"),
                   "opened": op.isoformat() if op else None, "age_days": (run - op).days if op else None,
                   "recommendation": d.get("recommendation"), "question": d.get("question"),
                   "options": d.get("options") or [], "recommended_option": d.get("recommended_option")})
        if mid not in by_id:
            warn(f"decision {d.get('id')} names unknown id {mid}")
    dr.sort(key=lambda d: (d["tier"] or 9, d["opened"] or "9999", str(d["id"])))
    ctx["decisions_ranked"] = dr
    # decided calls (2026-10-26, Approve / Reject on the hub): the ones whose action is still
    # under way, plus the last 90 days of closed ones. Newest call first.
    dd = []
    for d in decs_all:
        if str(d.get("status") or "").lower() == "open":
            continue
        dec = iso(d.get("decided"))
        act = d.get("action") if isinstance(d.get("action"), dict) else {}
        live = act.get("state") in ("todo", "doing", "waiting")
        if not live and (not dec or (run - dec).days > 90):
            continue
        mid = d.get("model_id")
        dd.append({"id": d.get("id"), "model_id": mid, "tier": tier_of(by_id.get(mid) or {}), "title": d.get("title"),
                   "decided": dec.isoformat() if dec else None, "verdict": d.get("verdict") or "approved",
                   "chosen_option": d.get("chosen_option"), "recommended_option": d.get("recommended_option"),
                   "options": d.get("options") or [], "decision": d.get("decision"), "note": d.get("note"),
                   "via": d.get("decided_via"), "action": {k: act.get(k) for k in ("state", "summary", "evidence", "until", "updated")}})
    dd.sort(key=lambda d: str(d["id"]))
    dd.sort(key=lambda d: d["decided"] or "", reverse=True)          # stable: newest call first, then id order
    ctx["decisions_decided"] = dd

    lin = lineage(models)
    entries = {}
    for m in models:
        i = m["id"]
        v = m.get("validation") or {}
        cad = m.get("cadence") or {}
        cl = m.get("classification") or {}
        rc = rating_class(m)
        if rc == "UNRECOGNISED":
            warn(f"{i}: rating {str(v.get('rating'))[:50]!r} not recognised")
        oh, om, ol, known = open_counts(m)
        if "status_known" in v and isinstance(v.get("status_known"), bool):
            known = v["status_known"]                        # Phase B
        cond = conditions(m, run)
        lv, lv_alt = last_validation(m)
        chg = changed(m, lv)
        if chg:
            chg["days"] = (run - iso(chg["date"])).days
        fr = freshness(m, as_of)
        st = stale(m, as_of)
        mo = mon(m, policy)
        cls = cls_of(m)
        usable = rc in USABLE
        prod = is_prod(m)
        dec = [d for d in dr if d["model_id"] == i]
        l = lin[i]
        e = {"id": i, "cls": cls, "tier": tier_of(m), "status_kind": m.get("status_kind"),
             "sub": (m.get("summary") or {}).get("class_label"),
             "rc": rc, "rating_full": v.get("rating"), "usable": usable,
             "exception": cls == "model" and prod and not usable,
             "oh": oh, "om": om, "ol": ol, "status_known": known, "raised": raised(m),
             "lv": lv, "lv_alt": lv_alt, "nv": cad.get("next_validation"), "nr": cad.get("next_retrain"),
             "chg": chg,
             "cond": {k: cond[k] for k in ("n", "open", "standing", "closed", "dated", "overdue", "due30", "next_due")},
             "stale": st, "fresh": fr, "mon": mo, "fwd": fwd(m), "fwd_h": fwd_h(m),
             "feeds": l["feeds"], "fed_by": l["fed_by"], "reach": l["reach"], "reach_min_tier": l["reach_min_tier"],
             "blast": l["blast"], "paths": l["paths"],
             "why_tool": why_tool(m, policy), "override": bool(cl.get("override_applied")),
             "as_model": bool(cl.get("review_as_model")) and cls == "tool", "tool_findings": tool_findings(m),
             "decision": {"id": dec[0]["id"], "age_days": dec[0]["age_days"], "n": len(dec)} if dec else None,
             "retired": is_retired(m),
             "_cond": cond, "_mat": level(m, "materiality"), "_cx": level(m, "complexity"),
             "_classified": isinstance(cl.get("tests"), dict) and cls in ("model", "tool"),
             "_card_clean": not any((m.get("card_issue_counts") or {}).get(k) for k in ("error", "warn")),
             "_watch": any(_state(trig(m, t)) == "watch" for t in PERF)}
        e["od"] = overdue(m, cond, run)
        e["due"] = due_item(m, cond, run)
        entries[i] = e

    # coverage row (§5 kind 9): estate-level, never per entry
    ms = [e for e in entries.values() if e["cls"] == "model"]
    req = [e for e in ms if e["mon"]["policy_met"] is not None]
    met = [e for e in req if e["mon"]["policy_met"]]
    ctx["coverage_row"] = None
    if len(met) < len(req):
        first = sorted([e for e in req if not e["mon"]["policy_met"] and (by_id[e["id"]].get("outputs_history") or [])
                        and e["mon"]["outcome"] == "na" and e["mon"]["outcome_reason"] == "not_wired"],
                       key=lambda e: e["id"])
        fid = [e["id"] for e in first]
        ctx["coverage_row"] = {
            "sev": "grey", "kind": "coverage", "ids": [], "tier": None,
            "title": f"Monitoring gap: {len(met)} of {len(req)} production Tier 1–3 models monitored as policy requires",
            "detail": "Policy §4: Tier 1–2 need PSI and the outcome loop; Tier 3 a quarterly outcome check.",
            "clauses": [f"wire first: {', '.join(fid)}"] if fid else [], "since": None, "age_days": None,
            "action": (f"Wire the outcome loop first where forward results already publish: {', '.join(fid)}" if fid
                       else "Wire the tier-required checks (PSI, outcome loop) on the production Tier 1–3 models"),
            "href": "#mrm/models/monitoring/monreq"}

    for e in entries.values():
        rs = reasons(e, by_id[e["id"]], ctx)
        e["_reasons"] = rs
        e["attn"] = attn_key(rs, e["tier"])
        if rs:
            p = min(rs, key=lambda r: (SEV_RANK[r["sev"]], KIND[r["kind"]]))
            e["sev"], e["needs_text"], e["needs_more"] = p["sev"], p["text"], len(rs) - 1
        else:
            e["sev"], e["needs_text"], e["needs_more"] = None, None, 0
        e["reasons"] = [{"kind": r["kind"], "sev": r["sev"], "text": r["text"]} for r in rs]
        e["facts"] = [k for k, ok in (("fed_by", e["fed_by"]), ("feeds", e["feeds"]), ("overdue", e["cond"]["overdue"]),
                                      ("chg", e["chg"]), ("lv_alt", e["lv_alt"]), ("stale", e["stale"])) if ok]
        if e["cond"]["overdue"]:
            e["cond"]["overdue_due"] = e["_cond"]["overdue_due"]
        if e["_cond"]["next_ids"]:
            e["cond"]["next_ids"] = e["_cond"]["next_ids"]

    acts = actions(entries, ctx)
    hist = hist if hist is not None else {"fields": HIST_FIELDS, "rows": []}
    chp = chips(entries, ctx)
    ctl = controls(entries, ctx)
    sugg = suggested(entries, ctx)
    chg_recent, chg_older = changes(models, entries, ctx)
    vd = verdicts(entries, acts, ctx, ctl, lin, sugg)

    tm = policy.get("tier_matrix") or {}
    matrix, mhref = {}, {}
    for e in sorted(entries.values(), key=lambda x: x["id"]):
        key = f"{e['_mat']}|{e['_cx']}"
        if key in tm:
            matrix.setdefault(key, []).append(e["id"])
        else:
            warn(f"{e['id']}: materiality/complexity {key} not in the policy matrix")
    for key, ids in matrix.items():
        a, b = key.split("|")
        slug = f"mx-{LEVEL.get(a, '?')}{LEVEL.get(b, '?')}"
        mhref[key] = f"#mrm/models/overview/{slug}" if any(entries[i]["cls"] == "model" for i in ids) else f"#mrm/tools/{slug}"

    ts = [e for e in entries.values() if e["cls"] == "tool"]
    ranked = [e for e in entries.values() if e["fresh"]]
    counts = {"models": len(ms), "tools": len(ts),
              "prod_models": sum(1 for e in ms if e["status_kind"] == "production"),
              "prod_tools": sum(1 for e in ts if e["status_kind"] == "production"),
              "ranked": len(ranked), "decisions_open": len(dr),
              "needs_models": sum(1 for e in ms if e["sev"] in ("red", "amber")),
              "needs_tools": sum(1 for e in ts if e["sev"] in ("red", "amber"))}
    psi_m = [e for e in ms if e["mon"]["psi"] != "na"]
    oc_m = [e for e in ms if e["mon"]["outcome"] != "na"]
    pan = [e for e in ms if e["mon"]["panel"]]
    ocr = {}
    for e in ms:
        if e["mon"]["outcome"] == "na":
            ocr[e["mon"]["outcome_reason"]] = ocr.get(e["mon"]["outcome_reason"], 0) + 1
    coverage = {
        "psi": f"measurable {len(psi_m)} of {len(ms)} · watch {sum(1 for e in psi_m if e['mon']['psi'] == 'watch')}"
               + (f" · breach {sum(1 for e in psi_m if e['mon']['psi'] == 'breach')}" if any(e['mon']['psi'] == 'breach' for e in psi_m) else ""),
        "outcome": f"measurable {len(oc_m)} of {len(ms)} · {ocr.get('not_wired', 0)} not wired · {ocr.get('waiting_labels', 0)} waiting for labels",
        "panel": f"{len(pan)} of {len(ms)} ({sum(1 for e in pan if e['status_kind'] == 'production')} in production)",
        "fresh": f"{len(ranked)} ranked · {sum(1 for e in ranked if e['stale'])} stale",
        "policy": f"met {sum(1 for e in req if e['mon']['policy_met'])} of {len(req)} production Tier 1–3"}

    summ = feed.get("summary") or {}
    hub = {
        "schema": SCHEMA,
        "built_at": datetime.now(SGT).isoformat(timespec="seconds"),
        "run_date": run.isoformat(), "as_of": as_of.isoformat(),
        "src": {"run_date": feed.get("run_date"), "as_of": feed.get("as_of"), "n": len(models),
                "open_high": summ.get("open_high"), "alerts": len(feed.get("alerts") or []),
                "decisions_open": len(dr)},
        "counts": counts,
        "policy": {"version": policy.get("version"), "effective": policy.get("effective"),
                   "materiality_levels": policy.get("materiality_levels"), "complexity_levels": policy.get("complexity_levels"),
                   "tier_matrix": tm, "cadence": policy.get("cadence"),
                   "triggers": [{"id": t.get("id"), "name": t.get("name"),
                                 "family": "performance" if t.get("id") in PERF else "governance",
                                 "severity": t.get("severity"), "threshold": t.get("threshold"),
                                 "watch_at": t.get("watch_at"), "action": t.get("action")}
                                for t in policy.get("triggers") or []]},
        "verdicts": vd,
        "home_dot": "red" if any(a["sev"] == "red" for a in acts) else
                    "amber" if any(a["sev"] == "amber" for a in acts) else None,
        "actions": acts,
        "kri": None,
        "matrix": matrix, "matrix_href": mhref,
        "tier_rating": tier_rating(entries, policy, run),
        "chips": chp,
        "coverage": coverage,
        "entries": {},
        "controls": [{k: c[k] for k in ("id", "name", "sec", "applies", "evidence", "met", "of", "failing",
                                        "state", "note", "unlock")} for c in ctl],
        "trigger_rows": trigger_rows(entries, models, ctx),
        "decisions": dr,
        "decided": ctx["decisions_decided"],
        "suggested": sugg,
        "changes": chg_recent, "changes_older": chg_older,
        "blind_spots": None,
    }
    for i in sorted(entries):
        hub["entries"][i] = public_entry(entries[i])
    # history: the current run is upserted in memory first so today's row counts toward 'runs'
    newhist = upsert(hist, history_row(dict(hub, kri=kri(entries, ctx, hist)), entries, models))
    hub["kri"] = kri(entries, ctx, newhist)
    hub["blind_spots"] = blind_spots(entries, ctx, lin, newhist["rows"][0][0] if newhist["rows"] else run.isoformat())
    return hub, entries, newhist


# Entry keys written to mrm_hub.json: every §9.2 key, plus the builder additions the hub scripts
# read (ol, fresh.as_of, paths, needs_more, cond.overdue_due / next_ids, mon.psi_reason /
# outcome_until / panel_as_of). Builder-internal detail that no hub script reads and that
# duplicates or derives from other fields stays in memory only (grep of web/mrm_hub*.js,
# 2026-09-25): od (= cond.overdue + cadence), fresh.behind/freq/stale (= stale), mon.psi_trig,
# chg.days (= run_date − chg.date), decision.n (= decisions[]), tool_findings.n (= Σ counts).
PUBLIC = ("cls", "tier", "status_kind", "sub", "rc", "rating_full", "usable", "exception", "oh", "om", "ol",
          "status_known", "raised", "lv", "lv_alt", "nv", "nr", "chg", "cond", "stale", "fresh", "mon", "fwd", "fwd_h",
          "feeds", "fed_by", "reach", "reach_min_tier", "blast", "paths", "why_tool", "override", "as_model",
          "tool_findings", "decision", "due", "reasons", "needs_text", "needs_more", "sev", "attn", "chips", "facts")
OPTIONAL = ("fresh", "paths", "needs_more")                # builder additions: absent = null / [] / 0
PUBLIC_SUB = {"chg": ("v", "date"), "decision": ("id", "age_days"), "fresh": ("as_of",),
              "tool_findings": ("H", "M", "L", "other")}


def public_entry(e):
    """One entry as written to mrm_hub.json (copies; the in-memory entry is not touched)."""
    out = {}
    for k in PUBLIC:
        v = e.get(k)
        if k in OPTIONAL and not v:
            continue
        if k in PUBLIC_SUB and isinstance(v, dict):
            v = {s: v.get(s) for s in PUBLIC_SUB[k] if s in v}
        elif k == "mon":
            v = {s: x for s, x in v.items() if s != "psi_trig"}
        out[k] = v
    return out


def m_ok(m):
    """The outputs gate fwd() / fwd_h() share: an entry that publishes outputs."""
    return bool(m) and bool(m.get("outputs_status")) and m.get("outputs_status") != "empty"


def self_checks(hub, entries, feed):
    """Printed WARN lines, never a failure (§9.1)."""
    known = [e for e in entries.values() if e["status_known"] and isinstance(e["oh"], (int, float))]
    s_known = sum(int(e["oh"]) for e in known)
    eng = (feed.get("summary") or {}).get("open_high")
    if eng is not None and s_known != eng:
        warn(f"open High Σ known {s_known} != engine summary.open_high {eng}")
    c = hub["counts"]
    if c["models"] + c["tools"] != len(entries):
        warn(f"models {c['models']} + tools {c['tools']} != entries {len(entries)}")
    hist = {}
    for e in entries.values():
        hist[e["rc"]] = hist.get(e["rc"], 0) + 1
    if sum(hist.values()) != len(entries):
        warn("rating histogram does not sum to n")
    if "UNRECOGNISED" in hist:
        warn(f"{hist['UNRECOGNISED']} UNRECOGNISED rating(s)")
    ids = set(entries)
    for a in hub["actions"]:
        for i in a["ids"]:
            if i not in ids:
                warn(f"action names unknown id {i}")
    for e in entries.values():
        for i in e["feeds"] + e["fed_by"] + e["reach"]:
            if i not in ids:
                warn(f"lineage of {e['id']} names unknown id {i}")
    # schema v4: fwd_h (and fwd) tie to the engine's perf_std.live, which reads the same rows
    by_id = {m.get("id"): m for m in feed.get("models") or [] if isinstance(m, dict)}
    for i, e in entries.items():
        live = ((by_id.get(i) or {}).get("perf_std") or {}).get("live")
        if not isinstance(live, dict):
            continue
        fh = e.get("fwd_h")
        if fh and (fh["n"] != live.get("vintages_matured") or fh["mean_excess"] != live.get("excess_h_mean")):
            warn(f"{i}: fwd_h n {fh['n']} / {fh['mean_excess']} pp != engine perf_std.live "
                 f"{live.get('vintages_matured')} / {live.get('excess_h_mean')}")
        elif not fh and live.get("vintages_matured") and m_ok(by_id.get(i)):
            warn(f"{i}: engine perf_std.live has {live.get('vintages_matured')} matured vintage(s) but fwd_h is null")
        if e.get("fwd") != live.get("now"):
            warn(f"{i}: fwd {e.get('fwd')} != engine perf_std.live.now {live.get('now')}")
    words = len(hub["verdicts"]["home"].split())
    if words > 60:
        warn(f"home verdict is {words} words (> 60)")
    return s_known, eng, hist


def _clean(x):
    """NaN / ±inf → null, so the browser's JSON.parse never meets a bare NaN token."""
    if isinstance(x, float) and (x != x or x in (float("inf"), float("-inf"))):
        return None
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_clean(v) for v in x]
    return x


def dumps(hub):
    return json.dumps(_clean(hub), ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build web/data/mrm_hub.json from the Model Hub feed.")
    ap.add_argument("--check", action="store_true", help="print the summary and self-checks; write nothing")
    ap.add_argument("--no-history", action="store_true", help="do not upsert data/mrm_hub_history.json")
    ap.add_argument("--src", default=str(SRC), help=argparse.SUPPRESS)
    ap.add_argument("--out", default=str(OUT), help=argparse.SUPPRESS)
    ap.add_argument("--hist", default=str(HIST), help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    try:
        feed = json.loads(Path(a.src).read_text())
    except Exception as e:                                   # noqa: BLE001
        print(f"build_mrm_hub: cannot read {Path(a.src).name} ({type(e).__name__}) — hub file left as it was")
        return 0
    if not isinstance(feed.get("models"), list) or not feed["models"]:
        print(f"build_mrm_hub: {Path(a.src).name} carries no models array — hub file left as it was")
        return 0
    hub, entries, newhist = build(feed, read_history(a.hist))
    s_known, eng, _ = self_checks(hub, entries, feed)
    text = dumps(hub)
    size = len(text.encode("utf-8"))
    if size > SIZE_CAP:
        warn(f"mrm_hub.json is {size / 1024:.1f} KB (> {SIZE_CAP // 1024} KB budget)")
    if a.check:
        print_check(hub)
    else:
        atomic_write(a.out, text)
        if not a.no_history:
            atomic_write(a.hist, json.dumps(_clean(newhist), separators=(",", ":"), allow_nan=False))
    for w in WARNINGS:
        print(f"WARN: build_mrm_hub: {w}")
    c = hub["counts"]
    print(f"hub: {len(entries)} entries · needs {c['needs_models']}+{c['needs_tools']} · "
          f"open High {s_known} = engine {eng} · {size / 1024:.1f} KB"
          + (" · check only, nothing written" if a.check else ""))
    return 0


def print_check(hub):
    p = print
    p(f"== mrm_hub --check · run {hub['run_date']} · as_of {hub['as_of']} · counts {hub['counts']}")
    p("-- verdicts")
    for k, v in hub["verdicts"].items():
        p(f"  [{k}] {v}")
    p(f"-- actions (home_dot {hub['home_dot']})")
    for a in hub["actions"]:
        p(f"  {a['rank']}. {a['sev']:<5} {a['kind']:<9} {','.join(a['ids']) or '-':<22} T{a['tier']} · {a['title']}"
          f" · since {a['since']} ({a['age_days']} d) · {' · '.join(a['clauses'])}")
    p("-- kri")
    for c in hub["kri"]:
        p(f"  {c['key']:<10} {c['value']}{' / ' + str(c['denom']) if c['denom'] is not None else ''} [{c['sev']}] · {c['sub']}"
          f" · trend_from {c['trend_from']} runs {c['runs']}")
    p("-- models default order (attn)")
    es = sorted([(e["attn"], i) for i, e in hub["entries"].items() if e["cls"] == "model"])
    p("  " + ", ".join(f"{i}({a})" for a, i in es))
    ts = sorted([(e["blast"], i) for i, e in hub["entries"].items() if e["cls"] == "tool"])
    p("-- tools blast order: " + ", ".join(f"{i}({b})" for b, i in ts))
    p("-- chips")
    for seg in ("models", "tools"):
        p(f"  {seg}: " + " · ".join(f"{c['id']} {c['n']}{'*' if c['visible'] else ''}" for c in hub["chips"][seg]))
    due = sorted([(e["due"]["date"], i) for i, e in hub["entries"].items() if e["cls"] == "model" and "due90" in e["chips"]])
    p("  due90 order: " + ", ".join(i for _, i in due))
    p("-- matrix: " + " · ".join(f"{k} {len(v)}" for k, v in hub["matrix"].items()))
    p("-- tier × rating")
    for r in hub["tier_rating"]["rows"]:
        p(f"  T{r['tier']} {{{', '.join(f'{k} {v}' for k, v in r['counts'].items() if v)}}} tools {len(r['tools'])} total {r['total']}"
          f" prod {r['prod']} next {r['next_due']} · {r['obligation']}")
    p("-- coverage: " + " | ".join(f"{k}: {v}" for k, v in hub["coverage"].items()))
    p("-- controls")
    for c in hub["controls"]:
        p(f"  {c['id']:<4} {c['state']:<14} {c['met']}/{c['of']} {c['name']} {c['failing'][:6]} {c['note'] or ''}")
    p("-- trigger rows")
    for t in hub["trigger_rows"]:
        p(f"  {t['id']:<22} {t['family']:<11} models {t['meas_models']} tools {t['meas_tools']} firing {t['firing']} nm {t['not_measurable']}")
    p("-- decisions: " + ", ".join(f"{d['id']}({d['model_id']} T{d['tier']}, {d['age_days']} d)" for d in hub["decisions"]))
    p("-- suggested: " + ", ".join(f"{s['stub']['id']} {s['kind']} {s['id']}" for s in hub["suggested"]))
    p(f"-- changes: {len(hub['changes'])} in 30 days, {hub['changes_older']} older")
    p("-- blind spots")
    for b in hub["blind_spots"]:
        p(f"  · {b}")


if __name__ == "__main__":
    sys.exit(main())
