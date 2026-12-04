#!/usr/bin/env python3
"""Assemble the Macro insight feed: data/insights/<face>.json -> web/data/macro_insights.json.

  python3 pipeline/build_macro_insights.py            run the four face engines, then assemble
  python3 pipeline/build_macro_insights.py --no-run   assemble the staged blocks as they are

Steps (contract: macro_insights/FEED_SCHEMA.md; checks: insights_lib.validate_feed)
 1. Run engine_{gauges,fx,commodities,crypto}_insights.main() (each writes its
    staged block and never raises).
 2. Overwrite every evidence row's label / q_bh / reasons from the combined
    basetable (data/insights_basetable.json, BH across all faces) when the
    rule hash matches; then re-check the block: a verdict word needs a
    VALIDATED term, tested_null holds NULL rows only.
 3. A face whose engine failed (status 'failed', missing or contract errors)
    keeps its LAST GOOD block from the previous feed with status 'stale'; one
    failure never blanks the others.
 4. backdrop[]: one line per face, Risk / Dollar / Oil-metals / Crypto, each
    linking to its face (#macro/<face>). A face without a VALIDATED verdict
    term gets a neutral state line (label null).
 5. changed[]: per face vs the previous feed (verdict word, evidence labels,
    findings switching live, risk flags on, chips crossing p10/p90, status).
    A same-session rebuild keeps the session's earlier changes.
 6. <= 150 KB: slims evidence in steps (rounding, internal keys, drawer-only
    keys on rows nothing points at, finally unreferenced non-NULL rows). The
    full rows stay in data/insights_basetable.json.
 7. Appends one line per face to data/insights_ledger.jsonl (as_of, verdict
    word, terms with values and labels, live findings, flags) for forward scoring.

No network, no IBKR. Never raises out of main(); exit 0 (the close run must not fail).
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import importlib
import io
import json
import os
import re
import sys
import time
import traceback
from pathlib import Path

PIPE = Path(__file__).resolve().parent
ROOT = PIPE.parent
if str(PIPE) not in sys.path:
    sys.path.insert(0, str(PIPE))

import insights_lib as L  # noqa: E402

FACES = ("gauges", "fx", "commodities", "crypto")          # backdrop order
NAMES = {"gauges": "Risk", "fx": "Dollar", "commodities": "Oil/metals", "crypto": "Crypto"}
STAGE = ROOT / "data" / "insights"
BASETABLE = ROOT / "data" / "insights_basetable.json"
OUT = ROOT / "web" / "data" / "macro_insights.json"
LEDGER = ROOT / "data" / "insights_ledger.jsonl"
MAX_BYTES = 150 * 1024

# evidence keys the feed never needs (internal / duplicated by the id or the block)
_EV_DROP0 = ("rule_id", "face", "ledger", "q_scope", "_draws")
# drawer-only keys, dropped first on rows nothing in the block points at
_EV_DRAWER = ("ci90", "ci_nonoverlap", "base_raw", "wilson", "wilson_ref", "hold", "phases", "events_by_market",
              "p_boot", "post_hoc", "reasons", "stale", "basetable")
# on rows that are not PROVISIONAL these only restate the label (level 6)
_EV_NOT_PROV = ("ci90", "ci_nonoverlap", "p_boot", "post_hoc")
_EV_HEAVY = ("hold", "phases", "events_by_market")


def _now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return default


def _size(obj) -> int:
    return len(json.dumps(obj, separators=(",", ":"), ensure_ascii=False, default=str).encode())


def _atomic(path: Path, obj) -> None:
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False, default=str))
    os.replace(tmp, path)


# ------------------------------------------------------------------ engines
def run_engine(face: str) -> tuple[str, float]:
    """Import engine_<face>_insights and call main(). Returns (log tail, seconds)."""
    t0 = time.time()
    buf = io.StringIO()
    try:
        mod = importlib.import_module(f"engine_{face}_insights")
        with contextlib.redirect_stdout(buf):
            mod.main([])
    except Exception as e:
        buf.write(f"ENGINE RAISED {type(e).__name__}: {e}\n{traceback.format_exc(limit=3)}")
    return buf.getvalue().strip()[-600:], round(time.time() - t0, 2)


def block_ok(b) -> tuple[bool, list]:
    if not isinstance(b, dict):
        return False, ["no staged block"]
    if b.get("status") == "failed":
        return False, [f"engine failed: {b.get('error', '')[:300]}"]
    errs = L.validate_face_block(b, b.get("face"))
    return (not errs), errs


# -------------------------------------------------------------- basetable
def overlay_basetable(b: dict, bt: dict) -> list:
    """Overwrite label/q_bh/reasons of each evidence row from the combined
    basetable when the rule hash matches. Returns [(id, from, to)] changes."""
    rows = (bt or {}).get("evidence") or {}
    changes = []
    for k, e in (b.get("evidence") or {}).items():
        r = rows.get(k)
        if not r or e.get("label") == "FACT":
            continue
        if r.get("rule_hash") != e.get("rule_hash"):
            e["basetable"] = "rule hash differs from the weekly basetable (engine value kept)"
            continue
        if e.get("label") != r.get("label"):
            changes.append((k, e.get("label"), r.get("label")))
        e["label"] = r.get("label")
        e["q_bh"] = r.get("q_bh")
        if r.get("reasons") is not None:
            e["reasons"] = r.get("reasons")
    return changes


def enforce_consistency(b: dict) -> list:
    """Contract rules that a relabel can break. Returns notes."""
    notes = []
    ev = b.get("evidence") or {}
    v = b.get("verdict") or {}
    if v.get("label") and not any(ev.get(t.get("id"), {}).get("label") == "VALIDATED" for t in v.get("terms", [])):
        notes.append(f"verdict word {v['label']!r} dropped: no VALIDATED term after the basetable relabel")
        v["label"] = None
        v["tone"] = "amber"
    tn = [t for t in b.get("tested_null", []) if ev.get(t, {}).get("label") == "NULL"]
    if len(tn) != len(b.get("tested_null", [])):
        notes.append(f"tested_null trimmed to NULL rows: {sorted(set(b['tested_null']) - set(tn))}")
        b["tested_null"] = tn
    return notes


# ------------------------------------------------------------------ slimming
def _strings(o, acc: set) -> set:
    if isinstance(o, str):
        acc.add(o)
    elif isinstance(o, dict):
        for x in o.values():
            _strings(x, acc)
    elif isinstance(o, list):
        for x in o:
            _strings(x, acc)
    return acc


def referenced_ids(b: dict, skip=("evidence",)) -> set:
    """Evidence ids something outside `evidence` points at (terms, findings,
    tested_null, table cells, extra keys). skip: top-level keys not scanned."""
    ev = b.get("evidence") or {}
    acc = set()
    for k, x in b.items():
        if k not in skip:
            _strings(x, acc)
    return {k for k in ev if k in acc}


_BOILER = re.compile(r",? ?%d draws, seed %d" % (L.N_BOOT, L.SEED))
METHOD_NOTE = (f"Every bootstrap: {L.N_BOOT} resamples, fixed seed {L.SEED}; where a method text omits this it was "
               "shortened to fit the 150 KB feed.")
# Verifier S2 (fx, cross-face): the rules were written down after a first look at the
# same history (Phase-1 probes), so the labels are in-sample; say so to the reader.
LEDGER_START = "2026-09-25"
SAMPLE_NOTE = ("In-sample: these rules were written down after a first look at the same history, so every label here "
               "is in-sample. Only results logged from " + LEDGER_START + " onward (the forward ledger) are truly "
               "out-of-sample.")


def _round(o, nd: int = 4):
    if isinstance(o, float):
        return round(o, nd)
    if isinstance(o, list):
        return [_round(x, nd) for x in o]
    if isinstance(o, dict):
        return {k: _round(v, nd) for k, v in o.items()}
    return o


def slim_block(b: dict, level: int) -> dict:
    """level 0: rounding + internal keys; 1: drawer-only keys on unreferenced
    rows; 2: heavy optional keys everywhere; 3: drop unreferenced rows that
    are not NULL/FACT; 4: drawer-only keys on NULL rows listed only under
    'Tested, no edge' (they show n and CI), with their method text and row
    timestamp blanked (the list shows neither); 5: bootstrap boilerplate out of
    `method` (stated once in feed.method_note); 6: 90%/non-overlap CIs and
    p/post-hoc flags kept only on PROVISIONAL rows (where they explain the
    label), empty reasons dropped; 7/8: rule text cut to 140 chars on
    tested-only NULL rows / 200 chars everywhere (rule_truncated: true).
    Levels apply only as far as needed. The full rows always stay in
    data/insights_basetable.json."""
    b = dict(b)
    ref = referenced_ids(b)
    strong = referenced_ids(b, skip=("evidence", "tested_null"))
    out = {}
    for k, e in (b.get("evidence") or {}).items():
        e = {kk: vv for kk, vv in e.items() if kk not in _EV_DROP0 and not kk.startswith("_")}
        e = _round(e, 4)
        if level >= 1 and k not in ref:
            e = {kk: vv for kk, vv in e.items() if kk not in _EV_DRAWER}
        if level >= 2:
            e = {kk: vv for kk, vv in e.items() if kk not in _EV_HEAVY}
        if level >= 3 and k not in ref and e.get("label") not in ("NULL", "FACT"):
            continue
        if level >= 4 and k not in strong and e.get("label") == "NULL":
            e = {kk: vv for kk, vv in e.items() if kk not in _EV_DRAWER}
            # these rows render only as a 'Tested, no edge' line (rule + chip + q), never a
            # drawer: blank the long method text and the per-row timestamp (keys stay for the
            # schema; block.basetable.measured_at and the basetable file keep the values)
            for kk in ("method", "measured_at"):
                if kk in e:
                    e[kk] = None
        if level >= 5 and isinstance(e.get("method"), str):
            e["method"] = _BOILER.sub("", e["method"])
        if level >= 6:
            if e.get("label") != "PROVISIONAL":
                e = {kk: vv for kk, vv in e.items() if kk not in _EV_NOT_PROV}
            if not e.get("reasons"):
                e.pop("reasons", None)
        cap = 140 if (level >= 7 and k not in strong and e.get("label") == "NULL") else (200 if level >= 8 else None)
        if cap and isinstance(e.get("rule"), str) and len(e["rule"]) > cap:
            e["rule"] = e["rule"][: cap - 1].rstrip() + "\u2026"
            e["rule_truncated"] = True  # full text: data/insights_basetable.json
        out[k] = e
    b["evidence"] = out
    if isinstance(b.get("basetable"), dict):
        bt = b["basetable"]
        b["basetable"] = {k: bt.get(k) for k in ("scope", "measured_at", "n_tests_bh") if k in bt}
    return b


def fit_budget(feed: dict, max_bytes: int = MAX_BYTES) -> tuple[dict, int]:
    raw = feed["faces"]
    for level in range(9):
        feed["faces"] = {f: slim_block(b, level) for f, b in raw.items()}
        if _size(feed) <= max_bytes:
            return feed, level
    return feed, 8


# ------------------------------------------------------------------ changed
def _bucket(p):
    if p is None:
        return None
    return "p<10" if p < 10 else ("p>90" if p > 90 else "p10-90")


def diff_blocks(prev: dict | None, cur: dict) -> list:
    since = cur.get("as_of")
    if not prev:
        return []
    out = []

    def add(what, a, b):
        if a != b:
            out.append({"what": what, "from": a, "to": b, "since": since})

    add("status", prev.get("status"), cur.get("status"))
    pv, cv = prev.get("verdict") or {}, cur.get("verdict") or {}
    add("verdict", pv.get("label"), cv.get("label"))
    if "count" in cv or "count" in pv:
        add("risk flags on", pv.get("count"), cv.get("count"))
    if "flags_on" in cv or "flags_on" in pv:
        a, b = sorted(pv.get("flags_on") or []), sorted(cv.get("flags_on") or [])
        if a != b:
            add("which flags on", ", ".join(a) or "none", ", ".join(b) or "none")
    pe, ce = prev.get("evidence") or {}, cur.get("evidence") or {}
    for k in sorted(set(pe) & set(ce)):
        add(f"label {k}", pe[k].get("label"), ce[k].get("label"))
    pf = {f["id"]: f for f in prev.get("findings", [])}
    for f in cur.get("findings", []):
        if f["id"] in pf:
            a, b = bool(pf[f["id"]].get("live")), bool(f.get("live"))
            if a != b:
                add(f"finding live: {f.get('title', f['id'])}", a, b)
    pc = {c["id"]: c for c in prev.get("chips", [])}
    for c in cur.get("chips", []):
        if c["id"] in pc:
            a, b = _bucket(pc[c["id"]].get("pctl")), _bucket(c.get("pctl"))
            if a and b and a != b:
                out.append({"what": f"chip {c.get('label', c['id'])}",
                            "from": f"{pc[c['id']].get('pctl'):.0f}th pct", "to": f"{c.get('pctl'):.0f}th pct",
                            "since": since})
    return out


def compute_changed(prev_feed: dict, faces: dict) -> dict:
    """{face: [change]}. A same-session rebuild (prev as_of == cur as_of)
    keeps the session's earlier entries, merging a newer change of the same
    item into it (from = the earliest value) and dropping reverts."""
    res = {}
    pfaces = (prev_feed or {}).get("faces") or {}
    pchanged = (prev_feed or {}).get("changed") or {}
    for f, cur in faces.items():
        prev = pfaces.get(f)
        new = diff_blocks(prev, cur)
        if prev and prev.get("as_of") == cur.get("as_of"):
            carried = {c["what"]: dict(c) for c in pchanged.get(f, []) if c.get("since") == cur.get("as_of")}
            for c in new:
                if c["what"] in carried:
                    c["from"] = carried.pop(c["what"])["from"]
            new = list(carried.values()) + [c for c in new if c["from"] != c["to"]]
        res[f] = new[:20]
    return res


# ------------------------------------------------------------------ backdrop
def _pct(x, nd=1):
    return f"{x * 100:+.{nd}f}%"


def _ord(p):
    p = int(round(p))
    suf = "th" if 10 <= p % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(p % 10, "th")
    return f"{p}{suf}"


def _first_clause(text: str, n: int = 150) -> str:
    s = (text or "").split(". ")[0].strip()
    if len(s) <= n:
        return s.rstrip(".") + "."
    cut = s[:n]
    for sep in ("; ", ", "):
        if sep in cut:
            return cut[: cut.rfind(sep)].rstrip() + "."
    return cut.rstrip() + "..."


def _chip(b, cid):
    return next((c for c in b.get("chips", []) if c.get("id") == cid), None)


def _line(face: str, b: dict) -> str:
    v = b.get("verdict") or {}
    try:
        if face == "gauges":
            fl = ", ".join(v.get("flags_on") or []) or "none"
            s = f"{v['count']} of 6 US risk flags on ({fl})"
            nt = v.get("nearest_trigger") or {}
            if nt.get("flag") and nt.get("value") is not None:
                s += f"; nearest trigger {nt['flag'].upper()} {nt['value']:.1f} vs {nt['trigger']:.1f}"
            return s + "."
        if face == "fx":
            st = v.get("state") or {}
            s = f"Dollar index {_pct(st['dxy_1m'])} in 1 month (3-month move at the {_ord(st['dxy_3m_pctl'])} pct)"
            rare = _chip(b, f"fx_{str(st.get('rare_ccy', '')).lower()}_3m")
            if rare and rare.get("pctl") is not None and (rare["pctl"] >= 90 or rare["pctl"] <= 10):
                s += f"; {st['rare_ccy']} 3-month move {_pct(rare['value'])} ({_ord(rare['pctl'])} pct)"
            return s + "."
        if face == "commodities":
            t = b.get("today") or {}
            gc = (t.get("moves_1m") or {}).get("GC") or {}
            s = (f"WTI {_pct(t['oil_1m'])} in 1 month ({_ord(t['oil_pctl5y'])} pct of 5y), "
                 f"OVX {t['ovx']:.0f} ({_ord(t['ovx_pctl3y'])} pct)")
            if gc.get("move") is not None:
                s += f"; gold {_pct(gc['move'])} ({_ord(gc['pctl5y'])} pct)"
            return s + "."
        if face == "crypto":
            a, d = _chip(b, "btc_vs_200d"), _chip(b, "dvol")
            s = f"BTC {_pct(a['value'])} vs its 200-day average ({_ord(a['pctl'])} pct)"
            if d and d.get("value") is not None:
                s += f"; DVOL {d['value']:.0f} ({_ord(d['pctl'])} pct)"
            return s + "; no validated equity-timing signal."
    except Exception:
        pass
    return _first_clause(v.get("text", ""))


def backdrop(faces: dict) -> list:
    rows = []
    for f in FACES:
        b = faces.get(f)
        if not b:
            continue
        v = b.get("verdict") or {}
        ev = b.get("evidence") or {}
        validated = any(ev.get(t.get("id"), {}).get("label") == "VALIDATED" for t in v.get("terms", []))
        label = v.get("label") if validated else None
        tone = v.get("tone") if v.get("tone") in ("neutral", "amber") else "neutral"
        line = _line(f, b)
        if b.get("status") == "stale":
            tone = "amber"
            line = f"Stale: last good block {b.get('as_of')}. " + line
        elif b.get("status") == "failed":
            tone, label, line = "amber", None, "Engine failed; no reading today."
        rows.append({"face": f, "name": NAMES[f], "href": f"#macro/{f}", "label": label, "tone": tone,
                     "line": line, "as_of": b.get("as_of"), "status": b.get("status")})
    return rows


# ------------------------------------------------------------------ ledger
def ledger_lines(faces: dict, run_at: str) -> list:
    out = []
    for f in FACES:
        b = faces.get(f)
        if not b:
            continue
        v, ev = b.get("verdict") or {}, b.get("evidence") or {}
        row = {"run_at": run_at, "date": b.get("as_of"), "face": f, "status": b.get("status"),
               "label": v.get("label"), "tone": v.get("tone"),
               "terms": [{"id": t.get("id"), "value": t.get("value"), "state": t.get("state"),
                          "ev_label": ev.get(t.get("id"), {}).get("label"),
                          "rule_hash": ev.get(t.get("id"), {}).get("rule_hash")} for t in v.get("terms", [])],
               "live": [x["id"] for x in b.get("findings", []) if x.get("live")]}
        if "flags_on" in v:
            row["flags_on"], row["count"] = v.get("flags_on"), v.get("count")
        out.append(row)
    return out


# ------------------------------------------------------------------ build
def build(run_engines: bool = True, prev_path: Path = OUT, stage: Path = STAGE, bt_path: Path = BASETABLE,
          max_bytes: int = MAX_BYTES) -> tuple[dict, dict]:
    """Returns (feed, report). Pure apart from running the engines."""
    run_at = _now_iso()
    prev_feed = _read(prev_path, {}) or {}
    bt = _read(bt_path, {}) or {}
    faces, report = {}, {"engines": {}, "relabels": {}, "notes": {}, "kept_last_good": []}
    for f in FACES:
        if run_engines:
            log, secs = run_engine(f)
            report["engines"][f] = {"seconds": secs, "log": log}
        b = _read(Path(stage) / f"{f}.json")
        ok, errs = block_ok(b)
        if ok:
            b = dict(b)
            report["relabels"][f] = overlay_basetable(b, bt)
            report["notes"][f] = enforce_consistency(b)
            ok, errs = block_ok(b)
        if ok:
            faces[f] = b
            continue
        last = ((prev_feed.get("faces") or {}).get(f))
        if last and last.get("status") in ("ok", "stale"):
            last = dict(last, status="stale")
            last["stale"] = sorted(set(last.get("stale") or []) | {"engine"})
            last["stale_reason"] = ("engine failed or its block broke the contract; last good block kept: "
                                    + "; ".join(errs)[:300])
            faces[f] = last
            report["kept_last_good"].append(f)
        elif isinstance(b, dict):
            faces[f] = b  # failed block, nothing better to show
        report["notes"].setdefault(f, []).append("; ".join(errs)[:400])
    # as_of = the OLDEST face (run_status ages the feed by it; REF_EXEMPT there,
    # so it never sets the platform's reference session)
    as_ofs = sorted(b.get("as_of") for b in faces.values() if isinstance(b.get("as_of"), str))
    feed = {"schema": 1, "as_of": as_ofs[0] if as_ofs else None, "built_at_utc": run_at,
            "backdrop": [], "faces": faces, "changed": {},
            "basetable": {"measured_at": bt.get("measured_at"), "n_tests_bh": bt.get("n_tests_bh"),
                          "labels": bt.get("labels")}}
    feed["backdrop"] = backdrop(faces)
    feed["changed"] = compute_changed(prev_feed, faces)
    feed["method_note"] = METHOD_NOTE
    feed["sample_note"] = SAMPLE_NOTE
    feed, level = fit_budget(feed, max_bytes)
    report["slim_level"] = level
    report["bytes"] = _size(feed)
    report["errors"] = L.validate_feed(feed, max_bytes)
    report["run_at"] = run_at
    return feed, report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-run", action="store_true", help="assemble the staged blocks without running the engines")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--ledger", default=str(LEDGER))
    ap.add_argument("--no-ledger", action="store_true")
    a = ap.parse_args(argv)
    t0 = time.time()
    try:
        feed, rep = build(run_engines=not a.no_run, prev_path=Path(a.out))
        for f, e in rep["engines"].items():
            print(f"  engine {f:12s} {e['seconds']:5.2f}s  {e['log'].splitlines()[-1] if e['log'] else ''}"[:260])
        if not feed["faces"]:
            print("WARN build_macro_insights: no face block at all; previous feed left in place")
            return 0
        _atomic(Path(a.out), feed)
        if not a.no_ledger:
            with open(a.ledger, "a") as fh:
                for row in ledger_lines(feed["faces"], rep["run_at"]):
                    fh.write(json.dumps(row, separators=(",", ":"), default=str) + "\n")
        for r in feed["backdrop"]:
            print(f"  {r['name']:11s} [{r['status']}] {r['label'] or '-'} | {r['line']}")
        for f, ch in rep["relabels"].items():
            if ch:
                print(f"  relabel {f}: {ch}")
        for f, n in rep["notes"].items():
            if n:
                print(f"  note {f}: {n}")
        if rep["kept_last_good"]:
            print(f"WARN kept last good block for: {rep['kept_last_good']}")
        print(f"build_macro_insights: {a.out} {rep['bytes'] / 1024:.1f} KB (slim level {rep['slim_level']}), "
              f"changed {sum(len(v) for v in feed['changed'].values())}, "
              f"contract errors {len(rep['errors'])}, {time.time() - t0:.1f}s")
        for e in rep["errors"][:10]:
            print(f"WARN contract: {e}")
    except Exception as e:  # never fail the close run
        print(f"WARN build_macro_insights: {type(e).__name__}: {e}")
        traceback.print_exc(limit=5)
    return 0


if __name__ == "__main__":
    sys.exit(main())
