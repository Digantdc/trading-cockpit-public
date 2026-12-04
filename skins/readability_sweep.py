#!/usr/bin/env python3
"""Is every piece of text readable in every skin and mode? Runs skins/readability.js over a site's views.

    python3 skins/readability_sweep.py cockpit            # audit, save, summarise
    python3 skins/readability_sweep.py bonds | nation
    python3 skins/readability_sweep.py --summary FILE.jsonl [FILE2.jsonl ...]   # summarise saved runs

Each view is audited in every look (Classic + each skin in build_skins.SKINS) x light/dark; see readability.js for what
is measured. Results go to a JSONL file (default: $TMPDIR/readability_<site>.jsonl) and a summary is
printed: per look, how many text elements are hard to read (under 3:1) or below the AA floor (4.5:1),
and how many are newly cut off by an ellipsis; then the worst groups, merged across views.
Needs the local servers (8799 / 8802 / 8800), Google Chrome and the python `websockets` package.
"""
import asyncio
import json
import os
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build_skins as bs  # noqa: E402

LOOKS = [f"{s}/{m}" for m in ("L", "D") for s in ["classic"] + [x["id"] for x in bs.SKINS]]

# hash, then the extra states to open on that view (handled by DRIVER below)
COCKPIT = [
    ("#home", []), ("#msectors", ["macfaces"]), ("#macro", []), ("#macro/fx", []), ("#macro/gauges", []),
    ("#rotation", ["faces", "briefing", "detail", "guide"]),
    ("#highlow", ["briefing"]), ("#gap", []), ("#ma", []), ("#swing", ["faces", "briefing"]), ("#candles", []),
    ("#chartpat", ["briefing"]), ("#volume", []),
    ("#options", ["briefing"]), ("#optstrat", []), ("#oi", []), ("#models", []),
    ("#mrm", []), ("#mrm/outputs", []), ("#mrm/models", []), ("#mrm/tools", []), ("#mrm/compare", []),
    ("#mrm/policy", []), ("#mrm/decisions", []), ("#mrm/M-001", ["mrmtabs"]), ("#mrm/M-022", []),
    ("#paper", []), ("#picks", []), ("#opicks", []), ("#ibd_summary", []), ("#ibd_bases", []), ("#ibd_breaks", []),
    ("#company=NVDA", ["cvtabs"]),
]
SITES = {
    "cockpit": dict(base="http://127.0.0.1:8799/", views=COCKPIT),
    "bonds": dict(base="http://127.0.0.1:8802/", views=[("", ["navall"]), ("#issuer=JPM", [])]),
    "nation": dict(base="http://127.0.0.1:8800/", views=[("", ["navall"])]),
}

DRIVER = r"""
window.__rdView = async function (actions) {
  const out = [], S = ms => new Promise(r => setTimeout(r, ms)), has = a => actions.indexOf(a) >= 0;
  const shown = b => b && b.offsetWidth > 0 && !b.classList.contains('hidden');
  out.push(await __readability());
  if (has('faces')) for (const id of ['f-face-perf', 'f-face-fund', 'f-face-bonds', 'f-face-cap', 'f-face-val', 'f-face-scan']) {
    const b = document.getElementById(id); if (!shown(b) || b.classList.contains('active-btn')) continue;
    b.click(); await S(1600); out.push(await __readability({ tag: b.textContent.trim() })); b.click(); await S(700);
  }
  if (has('briefing')) { const b = document.getElementById('view-chart');
    if (shown(b)) { b.click(); await S(2300); out.push(await __readability({ tag: 'Briefing' }));
      for (const s of [...document.querySelectorAll('#bf-switch button')].slice(1, 4)) { s.click(); await S(1300); out.push(await __readability({ tag: 'Briefing / ' + s.textContent.trim() })); }
      document.getElementById('view-table').click(); await S(900); } }
  if (has('detail')) { const tr = document.querySelector('table.scanner tbody tr[data-sym]');
    if (tr) { tr.click(); await S(1600); out.push(await __readability({ tag: 'row detail' })); } }
  if (has('guide')) { const g = document.getElementById('f-guide');
    if (shown(g)) { g.click(); await S(1000); out.push(await __readability({ tag: 'Guide' })); g.click(); await S(300); } }
  if (has('macfaces')) for (const b of [...document.querySelectorAll('button.mac-face')]) {
    if (b.classList.contains('active') || !shown(b)) continue;
    b.click(); await S(2600); out.push(await __readability({ tag: b.textContent.trim() })); }
  if (has('cvtabs')) for (const b of [...document.querySelectorAll('.cv-subnav button')]) {
    if (b.classList.contains('on') || !shown(b)) continue;
    b.click(); await S(2600); out.push(await __readability({ tag: b.textContent.trim() })); }
  if (has('mrmtabs')) for (const b of [...document.querySelectorAll('.h6 .h6-tabs button, .h6 [role="tab"]')].slice(1, 8)) {
    if (!shown(b)) continue; b.click(); await S(1500); out.push(await __readability({ tag: b.textContent.trim().slice(0, 18) })); }
  if (has('navall')) { const n = document.querySelectorAll('#nav a, #nav button').length;
    for (let i = 1; i < n; i++) { const b = document.querySelectorAll('#nav a, #nav button')[i]; if (!shown(b)) continue;
      b.click(); await S(2600); out.push(await __readability({ tag: b.textContent.trim().slice(0, 18) })); } }
  return out;
};
'driver loaded'
"""


def steps(site, save):
    c = SITES[site]
    out = [{"mode": "light"}, {"size": [1440, 900]}]
    first = True
    for view, actions in c["views"]:
        out.append({"goto": view, "load": 8 if first else 3.2})
        if first:
            out += [{"js": "window.__SKINS = " + json.dumps(["classic"] + [x["id"] for x in bs.SKINS]) + "; 1"},
                    {"jsfile": str(HERE / "readability.js")}, {"js": DRIVER}]
            first = False
        out.append({"js": f"__rdView({json.dumps(actions)})", "save": save})
    return out


def load(paths):
    runs = []
    for p in paths:
        for line in open(p, encoding="utf8"):
            if line.strip():
                runs += json.loads(line)
    return runs


def summarise(runs, top=60):
    tot = {k: defaultdict(int) for k in LOOKS}
    groups = {}
    for r in runs:
        for look, v in r["looks"].items():
            for k, n in v.items():
                tot[look][k] += n
        for g in r["groups"]:
            m = groups.setdefault(g["sig"], dict(n=0, px=g["px"], num=g.get("num"), svg=g.get("svg"), txt=g["txt"], looks={}, views=set()))
            m["n"] += g["n"]
            m["views"].add(r["view"])
            for look, v in g["looks"].items():
                m["looks"][look] = min(v, m["looks"].get(look, 99))
    print(f"{len(runs)} audited views, up to {max(r['elements'] for r in runs)} text elements each\n")
    print(f"{'look':14s} {'hard <3:1':>10s} {'below AA':>9s} {'cut off':>8s} {'newly cut':>10s}")
    for look in LOOKS:
        t = tot[look]
        print(f"{look:14s} {t['sev']:10d} {t['aa']:9d} {t['clip']:8d} {t['clipNew']:10d}")
    rows = sorted(groups.items(), key=lambda kv: min(kv[1]["looks"].values()) if kv[1]["looks"] else 9)

    def span(m, mode, skins):
        v = [m["looks"][f"{s}/{mode}"] for s in skins if f"{s}/{mode}" in m["looks"]]
        return f"{min(v):.2f}" if v else "  ok"
    skins = ["synthwave", "matrix", "aurora", "acid", "prism", "cyberpunk"]
    print(f"\n{'worst ratio per group':>22s}   classic L/D   skins L/D (worst)   n  px  views  what")
    for sig, m in rows[:top]:
        clip = sig.startswith("CLIP ")
        if clip:
            where = ",".join(sorted({k.split('/')[0] for k in m["looks"]}))
            print(f"{'cut off in ' + where:>22s}   {'':11s}   {'':17s} {m['n']:4d} {m['px']:4.0f} {len(m['views']):4d}  {sig[5:][:88]}  “{m['txt']}”")
            continue
        print(f"{'':22s}   {span(m, 'L', ['classic']):>5s} {span(m, 'D', ['classic']):>5s}   {span(m, 'L', skins):>7s} {span(m, 'D', skins):>7s}   {m['n']:4d} {m['px']:4.1f} {len(m['views']):4d}  "
              f"{'#' if m['num'] else ' '}{'svg ' if m['svg'] else ''}{sig[:86]}  “{m['txt']}”")


def main(argv):
    if len(argv) >= 3 and argv[1] == "--summary":
        summarise(load(argv[2:]), top=int(os.environ.get("TOP", "60")))
        return 0
    site = argv[1] if len(argv) > 1 else ""
    if site not in SITES:
        print(__doc__)
        return 2
    save = argv[argv.index("--out") + 1] if "--out" in argv else os.path.join(tempfile.gettempdir(), f"readability_{site}.jsonl")
    if os.path.exists(save):
        os.remove(save)
    import shots
    shots.BASE = SITES[site]["base"]
    shots.OUT = tempfile.gettempdir()
    asyncio.run(shots.run(steps(site, save)))
    print(f"saved {save}")
    summarise(load([save]), top=int(os.environ.get("TOP", "60")))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
