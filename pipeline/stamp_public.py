#!/usr/bin/env python3
"""stamp_public.py — content-address the public build (2026-10-19, load-time work).

    python3 pipeline/stamp_public.py <OUT> [--code]

OUT is a built public copy (web_public/, or stage_public_data.sh's staging copy). For each site in it — the
Cockpit at OUT/, Bonds & Credit at OUT/bonds/, the Nation Tracker at OUT/nation/ (the last two when present):

  1. hash every data/**/*.json (md5, first 12 hex) and write data/_hashes.json
         {"v": 1, "built": "<UTC>", "n": <count>, "files": {"home.json": "<hash>", "fin/_index.json": "<hash>", …}}
  2. inline the same map into index.html as   <script id="data-hashes">window.__DATA_HASHES={…};</script>
     right before the dfetch.js tag. A site without dfetch.js (Bonds, Nation) gets the Cockpit's copy and a tag
     for it before its first stylesheet, so its plain fetch('data/x.json') calls are rewritten too.
  3. --code only: stamp every RELATIVE src="x.js?v=N" / href="x.css?v=N" in index.html with the file's own
     content hash  →  ?v=N.<hash>.  The hand-bumped N survives (bin/cockpit deploy verify compares it); the
     suffix makes the public URL change whenever the bytes do, so a forgotten bump can never pin a stale file
     for the year that _headers now lets browsers and the edge keep it.

web/dfetch.js reads the inline map: a request for data/<file>.json becomes data/<file>.json?h=<hash> with the
browser's HTTP cache allowed (the app's cache:'no-store' is dropped for hashed URLs only). Together with
pipeline/public_assets/_headers (immutable for /data/*.json, /*.js, /*.css; no-cache for index.html and
_hashes.json) that makes a refresh or a new tab re-read every data file from the browser cache.

Idempotent: re-running replaces the block, the file and the stamps; the inline block is a pure function of the
data bytes, so an unchanged site re-stamps to identical bytes. Only the public copy is touched; web/ never is.
Without --code the code refs are left exactly as found — a data-only publish under .deploy-hold ships live code.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

HASH_LEN = 12
BLOCK_RE = re.compile(r'[ \t]*<script id="data-hashes">.*?</script>[ \t]*\r?\n?', re.S)
DFETCH_TAG_RE = re.compile(r'<script src="dfetch\.js\?v=[^"]*"></script>')
FIRST_CSS_RE = re.compile(r'<link rel="stylesheet"')
# a relative src/href with a ?v=N buster, possibly already stamped (?v=N.<hash>); never an absolute (://) or data: URL
REF_RE = re.compile(r'(?P<pre>\b(?:src|href)=")(?P<path>[^"?#:]+)\?v=(?P<v>[0-9]+)(?:\.[0-9a-f]+)?(?P<post>")')


def file_hash(p: Path) -> str:
    h = hashlib.md5()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:HASH_LEN]


def data_map(site: Path) -> dict:
    """{relative path under data/: hash} for every JSON file the site can serve."""
    d = site / "data"
    files: dict = {}
    if not d.is_dir():
        return files
    for p in sorted(d.rglob("*.json")):
        # run_status*.json is the live run badge (web/run_pop.js, app.js DATA_DATES): a page polls it long
        # after load, so it stays un-hashed (dfetch passthrough) and no-cache in _headers — hashed, an open tab
        # kept re-reading yesterday's run (found 2026-10-21: "52 of 61 feeds stranded" a day after the fix).
        if not p.is_file() or p.name == "_hashes.json" or p.name.startswith("run_status") or ".bak" in p.name:
            continue
        files[p.relative_to(d).as_posix()] = file_hash(p)
    return files


def inject_map(html: str, files: dict) -> tuple[str, bool]:
    """Return (html, dfetch_tag_added). The block sits right before the dfetch.js tag, which is added when missing."""
    html = BLOCK_RE.sub("", html, count=1)
    payload = json.dumps({"v": 1, "n": len(files), "files": files}, separators=(",", ":"), ensure_ascii=False)
    block = '<script id="data-hashes">window.__DATA_HASHES=' + payload.replace("</", "<\\/") + ";</script>\n"
    m = DFETCH_TAG_RE.search(html)
    if m:
        return html[: m.start()] + block + html[m.start():], False
    m = FIRST_CSS_RE.search(html)
    if not m:
        raise SystemExit("stamp_public: index.html has neither a dfetch.js tag nor a stylesheet link to anchor on")
    return html[: m.start()] + block + '<script src="dfetch.js?v=1"></script>\n' + html[m.start():], True


def stamp_code(html: str, site: Path) -> tuple[str, int]:
    n = 0

    def sub(m: re.Match) -> str:
        nonlocal n
        p = site / m.group("path")
        if not p.is_file():
            return m.group(0)
        n += 1
        return f'{m.group("pre")}{m.group("path")}?v={m.group("v")}.{file_hash(p)}{m.group("post")}'

    return REF_RE.sub(sub, html), n


def stamp_site(site: Path, out: Path, code: bool, built: str) -> str:
    index = site / "index.html"
    if not index.is_file():
        raise SystemExit(f"stamp_public: {index} missing")
    files = data_map(site)
    d = site / "data"
    if d.is_dir():
        tmp = d / "_hashes.json.tmp"
        tmp.write_text(json.dumps({"v": 1, "built": built, "n": len(files), "files": files},
                                  separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, d / "_hashes.json")
    if not (site / "dfetch.js").is_file():
        src = out / "dfetch.js"
        if not src.is_file():
            raise SystemExit(f"stamp_public: {src} missing — the Cockpit copy is the source for every site")
        shutil.copy2(src, site / "dfetch.js")
    html = index.read_text(encoding="utf-8")
    html, added = inject_map(html, files)
    n_code = 0
    if code:
        html, n_code = stamp_code(html, site)
    tmp = index.with_name("index.html.tmp")
    tmp.write_text(html, encoding="utf-8")
    os.replace(tmp, index)
    size = sum((d / k).stat().st_size for k in files) if files else 0
    rel = site.relative_to(out).as_posix() if site != out else "."
    return (f"stamp_public: {rel:<7} data {len(files):>4} files {size / 1048576:6.1f} MB hashed"
            + (f" · {n_code} code refs stamped" if code else " · code refs untouched")
            + (" · dfetch.js tag added" if added else ""))


def main(argv: list) -> int:
    args = [a for a in argv if not a.startswith("--")]
    code = "--code" in argv
    if len(args) != 1:
        print(__doc__)
        return 2
    out = Path(args[0]).resolve()
    if not (out / "index.html").is_file():
        print(f"stamp_public: {out} is not a built site (no index.html)")
        return 2
    built = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    sites = [out] + [out / s for s in ("bonds", "nation") if (out / s / "index.html").is_file()]
    for site in sites:
        print(stamp_site(site, out, code, built))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
