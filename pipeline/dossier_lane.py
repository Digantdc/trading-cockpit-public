#!/usr/bin/env python3
"""dossier_lane.py — the checks a 360° research lane passes before it ships (build_dossier.py --check covers structure only).

    audit FILE…          content audit of staged or joined lane files: bridges tie, parts sum to 100%, cases in order and
                         complete, dates and gates make sense, $M not $B, weak hosts, broker names, wording
    join LANE A,B,C      state/dossier/stage/<LANE>_<SYM>.json → state/dossier/out/<LANE>.json
    sizes FILE           save every company's research-list lengths (run BEFORE the build that adds the lane)
    complete [FILE]      AFTER the build: every lane row is in the page data (exit 1 if not), each company's status and
                         commitment totals, and, against FILE, every list that got shorter and every status change

Why `complete` exists: on 2026-11-30 the merge dropped 19 lane rows worth $1.2T as look-alikes, while --check, the
14-letter status and the page render test all passed.
"""
from __future__ import annotations

import collections
import datetime as dt
import glob
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_dossier as B  # noqa: E402

ROOT, LANE_OUT = B.ROOT, B.LANE_OUT
STAGE = ROOT / "state/dossier/stage"
TODAY = dt.date.today().isoformat()
WEAK_HOST = re.compile(r"yahoo\.|marketbeat|seekingalpha|tipranks|zacks|fool\.com|benzinga|stocktwits|investorplace|"
                       r"gurufocus|simplywall", re.I)
BROKER = re.compile(B.BROKER_ATTR.pattern.replace(r"'s\b", r"\b"))
PRON = re.compile(r"\b(he|she|his|her|him|hers|himself|herself)\b", re.I)
ANALYST = re.compile(r"\b(consensus|analysts? (expect|estimate|forecast|say|rate)|outperform|overweight|underweight|"
                     r"(buy|sell) rating)\b", re.I)
SUBTOT = re.compile(r"cash flow|operating cash|\bocf\b|\bfcf\b|free cash|net income|net profit|net loss|gross (margin|"
                    r"profit)|ebitda|\bebit\b|operating (income|profit|loss)|op\. income|pre-?tax|contribution|left|"
                    r"remainder|total|after |result|margin$", re.I)            # = DOS_SUBTOT in company_dossier.js
MIN = {"L02.kpis": 6, "L07.ledger": 6, "L07.mismatch": 2, "L08.gates": 4, "L08.paths_up": 2, "L08.paths_down": 2,
       "L10.swing": 4, "L12.risks": 6, "L14.watch": 4, "L14.dates": 3}


def isnum(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def strs(o, p=""):
    if isinstance(o, str):
        yield p, o
    elif isinstance(o, dict):
        for k, v in o.items():
            yield from strs(v, f"{p}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from strs(v, f"{p}[{i}]")


def bridge(rows, name):
    """replay the page's dosStepsFrom: each sub-total has to match the running sum"""
    rows, out, lvl = [r for r in rows or [] if isnum(r.get("v"))], [], 0
    mx = max((abs(r["v"]) for r in rows), default=0) or 1
    for i, r in enumerate(rows):
        lab = str(r.get("step") or "")
        total = r.get("kind") in ("total", "subtotal") or abs(r["v"] - lvl) <= mx * .03 or (
            SUBTOT.search(lab) and not re.match(r"(less|minus|interest|tax|capex|capital)", lab, re.I))
        if i and total and abs(r["v"] - lvl) > max(mx * .015, .06):
            out.append(f"{name}: '{lab}' is {r['v']:g}, but the steps reach {lvl:g}")
        lvl = r["v"] if not i or total else lvl + r["v"]
    return out


def audit_company(r):
    out, lz = [], r["lenses"]
    G = lambda lens, k: lz.get(lens, {}).get(k) or []                                                       # noqa: E731
    miss = [k for k in B.LIDS if k not in lz]
    if miss:
        out.append("missing lenses " + ",".join(miss))
    used = set()

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k == "src" or k.endswith("_src"):
                    used.update(str(x) for x in (v if isinstance(v, list) else [v]))
                else:
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk([lz, r.get("verify")])
    for s in r.get("sources", []):
        if not s.get("url"):
            out.append(f"source {s.get('id')} has no url")
        if WEAK_HOST.search(s.get("url") or ""):
            out.append(f"weak host in source {s.get('id')}: {s['url'][:90]}")
        if str(s.get("date") or "") > TODAY:
            out.append(f"source {s.get('id')} is dated in the future ({s['date']})")
    unused = {str(s.get("id")) for s in r.get("sources", [])} - used
    if unused:
        out.append("unused sources " + ",".join(sorted(unused)))
    for p, t in strs(lz):
        for what, rx in (("broker name? (lenders are fine)", BROKER), ("pronoun", PRON), ("analyst wording", ANALYST)):
            m = rx.search(t)
            if m:
                out.append(f"{what} {p}: …{t[max(0, m.start() - 40):m.end() + 40]}…")
    pc = [x["rev_pct"] for x in G("L01", "segments") if isnum(x.get("rev_pct"))]
    geo = [x["pct"] for x in G("L01", "geo") if isnum(x.get("pct"))]
    for nm, v in (("L01.segments rev_pct", pc), ("L01.geo pct", geo)):
        if v and not 97 <= sum(v) <= 103:
            out.append(f"{nm} sums to {sum(v):.1f}")
    out += bridge(G("L02", "waterfall"), "L02.waterfall") + bridge(G("L05", "flow"), "L05.flow")
    for s in G("L03", "share"):
        tot = (s.get("pct") or 0) + sum(x.get("pct") or 0 for x in s.get("rivals") or [])
        if tot > 101:
            out.append(f"L03.share {str(s.get('product'))[:40]}: {tot:.1f}% in total")
    L10 = lz.get("L10", {})
    cs = L10.get("cases") or {}
    if set(cs) != {"bear", "base", "bull"}:
        out.append("L10 needs bear, base and bull (has " + ",".join(cs) + ")")
    else:
        for m in ("rev_2027", "ebit_margin_2027", "fcf_2027"):
            v = [cs[k].get(m) for k in ("bear", "base", "bull")]
            if not all(isnum(x) for x in v):
                out.append(f"L10 {m} missing: {v}")
            elif not v[0] <= v[1] <= v[2] and not (m == "fcf_2027" and L10.get("place_by") == "rev_2027"):
                out.append(f"L10 {m} does not rise bear → bull: {v} (place_by {L10.get('place_by')})")
        for k, c in cs.items():
            if len(c.get("must_be_true") or []) < 3 or len(c.get("drivers") or []) < 3 or not c.get("note"):
                out.append(f"L10.{k} needs 3 must_be_true, 3 drivers and a note")
    for k, n in MIN.items():
        have = len(G(*k.split(".")))
        if have < n:
            out.append(f"{k}: {have} (want ≥ {n})")
    for x in G("L07", "ledger"):
        if isnum(x.get("amount_usd")) and 0 < x["amount_usd"] < 5:
            out.append(f"L07 amount looks like $B, not $M: {x.get('what') or x.get('counterparty')} {x['amount_usd']}")
    for x in L10.get("swing") or []:
        if not isnum(x.get("fcf_impact")):
            out.append(f"L10.swing has no fcf_impact: {x.get('driver')}")
        elif 0 < abs(x["fcf_impact"]) < 10:
            out.append(f"L10.swing looks like $B, not $M: {x.get('driver')} {x['fcf_impact']}")
    day = re.compile(r"^\d{4}-\d{2}-\d{2}$")
    for g in G("L08", "gates"):
        d, st = str(g.get("date") or ""), g.get("status")
        if (d > TODAY and st in ("pass", "fail")) or (day.match(d) and d < TODAY and st == "pending"):
            out.append(f"L08 gate {d} is '{st}': {str(g.get('what'))[:50]}")
    out += [f"L14 date has passed: {x['date']} {str(x.get('what'))[:50]}" for x in G("L14", "dates")
            if day.match(str(x.get("date") or "")) and x["date"] < TODAY]
    return out


def lane_totals(led, lane_only=True):
    t = collections.Counter()
    for x in led or []:
        if isnum(x.get("amount_usd")) and (not lane_only or str(x.get("_m") or "").startswith("lane")):
            t[x.get("dir")] += x["amount_usd"] / 1e3
    return f"owed by ${t['by']:,.0f}B, owed to ${t['to']:,.0f}B"


def audit(files):
    n = 0
    for f in files:
        for sym, r in json.loads(Path(f).read_text())["companies"].items():
            cs = r["lenses"].get("L10", {}).get("cases") or {}
            rng = lambda m: "/".join(f"{cs.get(k, {}).get(m, 0) / 1e3:,.1f}" if isnum(cs.get(k, {}).get(m)) else "?"  # noqa: E731
                                     for k in ("bear", "base", "bull"))
            print(f"== {sym} ({Path(f).name}) {lane_totals(r['lenses'].get('L07', {}).get('ledger'), False)} · 2027 "
                  f"revenue {rng('rev_2027')}B · FCF {rng('fcf_2027')}B")
            for o in audit_company(r):
                n += 1
                print("   -", o)
    print(f"audit: {n} point(s) to fix or explain")
    return 0


def join(lane, syms):
    out = {"lane": lane, "as_of": "", "case_date": B.CASE_END.isoformat(), "companies": {}}
    for s in syms:
        d = json.loads((STAGE / f"{lane}_{s}.json").read_text())
        if list(d["companies"]) != [s]:
            sys.exit(f"{lane}_{s}.json holds {list(d['companies'])}, not {s}")
        out["companies"][s] = d["companies"][s]
        out["as_of"] = max(out["as_of"], d["companies"][s].get("as_of") or d.get("as_of") or "")
    p = LANE_OUT / f"{lane}.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, p)
    print(f"joined {', '.join(syms)} → {p.relative_to(ROOT)} ({p.stat().st_size // 1000} KB)")
    return 0


def pages():
    for f in sorted(glob.glob(str(B.OUT / "b??.json"))):
        b = json.loads(Path(f).read_text())
        for s, r in (b.get("co") or b).items():
            if isinstance(r, dict) and "lenses" in r:
                yield s, r


def list_sizes(r):
    return {f"{lid}.{k}": len(v) for lid, L in r["lenses"].items() for k, v in (L.get("res") or {}).items()
            if isinstance(v, list)}


def key(x):
    """an item's content, ignoring provenance and the empty fields the builder drops"""
    if not isinstance(x, dict):
        return json.dumps(x, ensure_ascii=False)
    return json.dumps({k: v for k, v in x.items() if k not in ("_m", "src") and v not in (None, [], {}, "")},
                      sort_keys=True, ensure_ascii=False)


def missing_rows(rec, page):
    """lane list items that did not reach the company's page data"""
    for lid, L in rec["lenses"].items():
        res = (page["lenses"].get(lid) or {}).get("res") or {}
        for k, v in L.items():
            if isinstance(v, list) and k != "src" and not k.endswith("_src"):
                have = {key(x) for x in (res.get(k) if isinstance(res.get(k), list) else [])}
                yield from ((lid, k, x) for x in v if key(x) not in have)


def complete(before=None):
    old = json.loads(Path(before).read_text()) if before else {}
    lanes, newest = {}, {}
    for f in sorted(glob.glob(str(LANE_OUT / "*.json"))):
        d = json.loads(Path(f).read_text())
        for s, c in d["companies"].items():
            a = c.get("as_of") or d.get("as_of") or ""
            if s not in lanes or a >= newest[s]:                 # the builder puts the newest lane first
                lanes[s], newest[s] = c, a
    n, shorter, changed, seen = 0, {}, [], set()
    for s, r in pages():
        if s in lanes:
            seen.add(s)
            gone = list(missing_rows(lanes[s], r))
            n += len(gone)
            print(f"{s:10s}{r['status']} {lane_totals((r['lenses']['L07'].get('res') or {}).get('ledger'))}"
                  + (f" · merge errors {r['merge_errors']}" if r.get("merge_errors") else ""))
            for lid, k, x in gone:
                print(f"   MISSING {lid}.{k}: {str(x)[:150]}")
        if s in old:
            now = list_sizes(r)
            cut = [f"{k} {v} → {now.get(k, 0)}" for k, v in old[s]["n"].items() if now.get(k, 0) < v]
            if cut:
                shorter[s] = cut
            if old[s]["st"] != r["status"]:
                changed.append(f"{s} {old[s]['st']} → {r['status']}")
    for s in sorted(set(lanes) - seen):
        n += 1
        print(f"   MISSING {s}: no page record")
    if before:
        print(f"lists that got shorter: {len(shorter)} companies", *[f"\n   {s}: {', '.join(v)}" for s, v in shorter.items()])
        print(f"status changes: {len(changed)}", *[f"\n   {x}" for x in changed])
    print(f"complete: {n} lane item(s) missing from the page data across {len(lanes)} companies")
    return 1 if n else 0


def main(a):
    if len(a) >= 2 and a[0] == "audit":
        return audit(a[1:])
    if len(a) == 3 and a[0] == "join":
        return join(a[1], [s for s in a[2].split(",") if s])
    if len(a) == 2 and a[0] == "sizes":
        d = {s: {"st": r["status"], "n": list_sizes(r)} for s, r in pages()}
        Path(a[1]).write_text(json.dumps(d))
        print(f"sizes: {len(d):,} companies → {a[1]}")
        return 0
    if a and a[0] == "complete" and len(a) <= 2:
        return complete(a[1] if len(a) == 2 else None)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
