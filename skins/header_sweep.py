#!/usr/bin/env python3
"""Does the skin button ever cost a header row? Steps for skins/shots.py that answer it by measurement.

    python3 skins/header_sweep.py cockpit > /tmp/sweep.json && python3 skins/shots.py /tmp/sweep.json
    python3 skins/header_sweep.py nation  > /tmp/sweep.json && python3 skins/shots.py /tmp/sweep.json --base http://127.0.0.1:8800/
    python3 skins/header_sweep.py bonds   > /tmp/sweep.json && python3 skins/shots.py /tmp/sweep.json --base http://127.0.0.1:8802/

At every viewport width from 320 to 2000px (6px steps) it measures the header's height with the skin
button on Classic and on each skin, and then the ORIGINAL header (button hidden, skins.css disabled).
It prints, per skin, the widths where a row was added (must be none), where the header is a few
pixels taller, and where a row was saved; and the widths where the skin button is not beside the
theme button (must be none).

Why this exists: on 2026-09-30 the button missed fitting the Nation Tracker's header by under a pixel
at 1440px and added a 27px row on the live site, and the labelled button added a row on large phones
on the Cockpit. Both were invisible to the contrast audit. Order matters in the probe: the original
is measured LAST — a stylesheet that has just been re-enabled is not applied to the same task's
layout reads, which made an earlier version of this sweep report rows that were not there.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_skins as bs  # noqa: E402

SITES = {
    "cockpit": dict(header=".page-header", theme="theme-btn", goto="#highlow"),
    "bonds": dict(header="header", theme="themeBtn", goto=""),
    "nation": dict(header="header", theme="themeBtn", goto=""),
}
SKINS = [s["id"] for s in bs.SKINS]


def steps(site):
    c = SITES[site]
    probe = (
        "(()=>{const h=document.querySelector(%(header)r), b=document.getElementById('skin-btn'), t=document.getElementById(%(theme)r);"
        "const link=[...document.querySelectorAll('link')].find(l=>(l.getAttribute('href')||'').includes('skins.css'));"
        "const root=document.documentElement, row=[innerWidth, 0]; root.removeAttribute('data-skin'); row.push(h.offsetHeight);"
        "const br=b.getBoundingClientRect(), tr=t.getBoundingClientRect(); const apart=(Math.abs(br.top-tr.top)>4||br.left<0)?1:0;"
        "for(const id of %(skins)s){ root.setAttribute('data-skin',id); row.push(h.offsetHeight); } root.removeAttribute('data-skin');"
        "b.style.display='none'; link.disabled=true; row[1]=h.offsetHeight; link.disabled=false; b.style.display='';"
        "row.push(apart); window.__w.push(row); return 1;})()"
    ) % dict(header=c["header"], theme=c["theme"], skins=json.dumps(SKINS))
    summary = (
        "(()=>{const a=window.__w, names=['classic+button'].concat(%s), last=a[0].length-1;"
        "const out={widths:a.length, buttonNotBesideTheme:a.filter(r=>r[last]).map(r=>r[0])};"
        "names.forEach((n,i)=>{const added=a.filter(r=>r[i+2]-r[1]>8), few=a.filter(r=>r[i+2]>r[1]&&r[i+2]-r[1]<=8);"
        "out[n]={rowAdded:added.length, rowAddedAt:added.map(r=>r[0]+':+'+(r[i+2]-r[1])).slice(0,20),"
        "fewPxTaller:few.length, rowSaved:a.filter(r=>r[i+2]<r[1]-8).length};}); return out;})()"
    ) % json.dumps(SKINS)
    out = [{"mode": "light"}, {"size": [1200, 900]}, {"goto": c["goto"], "load": 7}, {"js": "window.__w=[]; 1"}]
    for w in range(320, 2001, 6):
        out += [{"size": [w, 900]}, {"wait": 0.15}, {"js": probe}]
    out.append({"js": summary, "print": True})
    return out


if __name__ == "__main__":
    site = sys.argv[1] if len(sys.argv) > 1 else ""
    if site not in SITES:
        sys.exit(__doc__)
    print(json.dumps(steps(site)))
