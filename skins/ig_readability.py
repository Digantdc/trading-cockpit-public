#!/usr/bin/env python3
"""Scoped readability audit for the infographics layer (web/infographics.js + web/ig_*.js), 2026-11-20.

    SHOTS_PORT=9391 python3 skins/ig_readability.py OUT.jsonl '#macro' '#rotation+guide' '#company=NVDA&sec=financials'

For each view: load it, open every fold that holds (or will hold) an infographic, optionally open the ⓘ Guide
(suffix "+guide"), then run skins/readability.js over every look (Classic + each skin) x light/dark and print ONLY
the groups whose element signature carries an ig- class — the infographic text — with the worst contrast seen.
Exit code 1 when any infographic text group is under the 4.5:1 floor in any look, 0 when clean.
--base http://127.0.0.1:8802/ (Bonds) or http://127.0.0.1:8800/ (Nation) audits a sibling site.
Needs the local server, Google Chrome and the python `websockets` package (same as readability_sweep.py).
Use a distinct SHOTS_PORT per concurrent run: shots.py starts its own headless Chrome on that port.
"""
import asyncio
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_skins as bs  # noqa: E402
import shots  # noqa: E402

OPEN = """(async()=>{const S=ms=>new Promise(r=>setTimeout(r,ms));
document.querySelectorAll('details').forEach(d=>{ if (d.classList.contains('ig-fold') || d.querySelector('.ig-fig')) d.open = true; });
document.querySelectorAll('details').forEach(d=>{ const s=d.querySelector('summary'); if (s && /how to read|how the|how this|how it/i.test(s.textContent)) d.open = true; });
if (%s) { const g=document.getElementById('f-guide'); if (g) { g.click(); await S(1500); } }
await S(1200); return document.querySelectorAll('.ig-fig').length })()"""


def main(argv):
    args = [a for a in argv[1:]]
    base = 'http://127.0.0.1:8799/'
    if '--base' in args:
        i = args.index('--base'); base = args[i + 1]; del args[i:i + 2]
    if len(args) < 2:
        print(__doc__); return 2
    save, views = args[0], args[1:]
    steps = [{"mode": "light"}, {"size": [1440, 900]}]
    for i, v in enumerate(views):
        guide = v.endswith('+guide')
        steps.append({"goto": v[:-6] if guide else v, "load": 9 if i == 0 else 6})
        if i == 0:
            steps += [{"js": "window.__SKINS = " + json.dumps(["classic"] + [x["id"] for x in bs.SKINS]) + "; 1"},
                      {"jsfile": str(HERE / "readability.js")}]
        steps.append({"js": OPEN % ('true' if guide else 'false'), "print": True})
        steps.append({"js": "__readability({tag:'ig', top:400})", "save": save})
    if os.path.exists(save):
        os.remove(save)
    shots.BASE = base
    shots.OUT = os.path.dirname(os.path.abspath(save))
    asyncio.run(shots.run(steps))
    runs = [json.loads(line) for line in open(save, encoding='utf8') if line.strip()]
    bad = []
    for r in runs:
        for g in r['groups']:
            if 'ig-' in g['sig']:
                w = min(g['looks'].values()) if g['looks'] else 99
                bad.append((w, r['view'], g['sig'], g['txt'], sorted(g['looks'].items(), key=lambda kv: kv[1])[:3]))
    print(f"views={len(runs)} infographic text groups under the floor in some look: {len(bad)}")
    for b in sorted(bad)[:60]:
        print(f"{b[0]:.2f}  {b[1][:34]:34s}  {b[2][-80:]}  “{b[3][:30]}”  {b[4]}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
