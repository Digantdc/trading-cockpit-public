#!/usr/bin/env python3
"""Compact per-lane digests for the visual-story scene lanes (2026-11-28).

Writes state/plab/visual/in/<LANE>.in.json — for each symbol only the profile fields a scene needs (products, roadmap,
R&D programs, moat, bottleneck, customers, race), trimmed, so a scene agent reads a few KB per company instead of the
whole profile. Usage: python3 pipeline/plab_vis_digest.py V04 SYM SYM … (one lane per call).
"""
import json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CO = os.path.join(ROOT, "web", "data", "plab", "co")
PROD = os.path.join(ROOT, "web", "data", "plab", "prod")
OUT = os.path.join(ROOT, "state", "plab", "visual", "in")
cut = lambda s, n: (str(s or "")[:n]).strip()


def digest(sym):
    p = json.load(open(os.path.join(CO, f"{sym}.json")))
    v, ch, rd, m, rc = p.get("verdict") or {}, p.get("chain") or {}, p.get("rd") or {}, p.get("moat") or {}, p.get("race") or {}
    d = {"s": sym, "name": p.get("name"), "themes": [t.get("id") for t in p.get("themes") or []],
         "one": v.get("one"), "gap": v.get("gap"),
         "products": [{"name": x.get("name"), "cat": x.get("cat"), "stage": x.get("stage"), "share": x.get("share"),
                       "what": cut(x.get("what"), 240), "how": cut(x.get("how"), 240), "made": cut(x.get("made"), 160),
                       "spec": x.get("spec") or []} for x in p.get("products") or []],
         "roadmap": [{"when": r.get("when"), "what": cut(r.get("what"), 140), "status": r.get("status"), "kind": r.get("kind")} for r in p.get("roadmap") or []],
         "rd": {"focus": rd.get("focus"), "programs": rd.get("programs")},
         "moat": {"w": m.get("w"), "score": m.get("score")},
         "bottleneck": cut((ch.get("bottleneck") or {}).get("what"), 200),
         "customers": [{"name": c.get("name"), "share": c.get("share")} for c in ch.get("customers") or []][:6],
         "race": [{"name": x.get("name"), "stage": x.get("stage"), "note": cut(x.get("note"), 90)} for x in rc.get("players") or []][:6]}
    pp = os.path.join(PROD, f"{sym}.json")
    d["has_production_data"] = os.path.exists(pp)
    return d


def main():
    lane, syms = sys.argv[1], sys.argv[2:]
    os.makedirs(OUT, exist_ok=True)
    arr = [digest(s) for s in syms]
    path = os.path.join(OUT, f"{lane}.in.json")
    json.dump(arr, open(path, "w"), ensure_ascii=False, indent=0)
    print(f"{lane}: {len(arr)} companies → {os.path.relpath(path, ROOT)} ({os.path.getsize(path) // 1024} KB)")


if __name__ == "__main__":
    main()
