#!/usr/bin/env python3
"""plab_links_check.py — are the Product sub-tab's link lists alive? (2026-10-28)

Checks every URL in state/plab/links/<batch>.json (the link-research lanes' output that build_product_lab.py merges
into the profiles) and, with --profiles, the links block of state/plab/out/L<nn>.json too. A YouTube video is checked
through the public oEmbed endpoint (a bad video id answers 404 while the watch page answers 200); everything else gets
a GET with a browser user agent, falling back to HEAD. Dead = 404 / 410 / DNS failure / oEmbed 4xx. Blocked (403 / 429
/ timeouts, anti-bot walls) is reported but NOT treated as dead.

Usage: plab_links_check.py              report
       plab_links_check.py --prune      also remove the DEAD entries from the batch files (never the blocked ones)
       plab_links_check.py --profiles   include the profiles' own links
Pure stdlib, ~1 min for 400 URLs (16 threads).
"""
import argparse, glob, json, os, re, sys, ssl, urllib.request, urllib.error, urllib.parse, socket
from concurrent.futures import ThreadPoolExecutor

try:                                   # python.org builds ship without system CAs (the certifi fix from the TV puller)
    import certifi
    CTX = ssl.create_default_context(cafile=certifi.where())
except Exception:
    CTX = ssl.create_default_context()

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINKS_DIR = os.path.join(ROOT, "state", "plab", "links")
OUT_DIR = os.path.join(ROOT, "state", "plab", "out")
GROUPS = ("interviews", "showcase", "transcripts", "filings")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15"
YT = re.compile(r"(?:youtu\.be/|youtube\.com/(?:watch\?(?:.*&)?v=|live/|shorts/|embed/))([A-Za-z0-9_-]{6,})")
DEAD = {404, 410}


def fetch(url, method="GET", timeout=15):
    req = urllib.request.Request(url, method=method, headers={"User-Agent": UA, "Accept": "*/*", "Accept-Language": "en"})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except (urllib.error.URLError, socket.timeout, ConnectionError, OSError, ValueError) as e:
        return "dns" if "nodename" in str(e) or "Name or service" in str(e) or "getaddrinfo" in str(e) else "err"


def check(url):
    m = YT.search(url)
    if m:
        st = fetch("https://www.youtube.com/oembed?url=" + urllib.parse.quote("https://www.youtube.com/watch?v=" + m.group(1), safe="") + "&format=json")
        return ("ok" if st == 200 else "dead" if st in (400, 401, 403, 404) else "blocked"), st
    st = fetch(url)
    if st in (405, 501):
        st = fetch(url, "HEAD")
    if st == 200 or (isinstance(st, int) and 200 <= st < 400):
        return "ok", st
    if st in DEAD or st == "dns":
        return "dead", st
    return "blocked", st


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--prune", action="store_true")
    ap.add_argument("--profiles", action="store_true")
    ap.add_argument("--threads", type=int, default=16)
    a = ap.parse_args(argv)
    files = sorted(f for f in glob.glob(os.path.join(LINKS_DIR, "*.json")) if not os.path.basename(f).startswith("_"))
    if a.profiles:
        files += sorted(glob.glob(os.path.join(OUT_DIR, "L*.json")))
    items = []   # (file, index, group, entry index, url)
    docs = {}
    for f in files:
        try:
            docs[f] = json.load(open(f, encoding="utf-8"))
        except Exception as e:
            print(f"  skip {os.path.relpath(f, ROOT)}: {e}")
            continue
        for i, row in enumerate(docs[f] if isinstance(docs[f], list) else []):
            lk = row if f.startswith(LINKS_DIR) else (row.get("links") or {})
            for g in GROUPS:
                for j, x in enumerate(lk.get(g) or []):
                    if isinstance(x, dict) and isinstance(x.get("u"), str):
                        items.append((f, i, g, j, x["u"].strip()))
    urls = sorted({it[4] for it in items})
    print(f"plab_links_check: {len(urls)} distinct URLs in {len(files)} file(s)")
    with ThreadPoolExecutor(max_workers=a.threads) as ex:
        res = dict(zip(urls, ex.map(check, urls)))
    dead = {u for u, (v, _) in res.items() if v == "dead"}
    blocked = {u for u, (v, _) in res.items() if v == "blocked"}
    for u in sorted(dead):
        who = sorted({(docs[f][i].get("s") or "?") + "/" + g for f, i, g, j, uu in items if uu == u})
        print(f"  DEAD    {res[u][1]!s:>5} {u}   [{', '.join(who)}]")
    for u in sorted(blocked):
        who = sorted({(docs[f][i].get("s") or "?") + "/" + g for f, i, g, j, uu in items if uu == u})
        print(f"  blocked {res[u][1]!s:>5} {u}   [{', '.join(who)}]")
    print(f"plab_links_check: ok {len(urls) - len(dead) - len(blocked)} · dead {len(dead)} · blocked {len(blocked)}")
    if a.prune and dead:
        n = 0
        for f, doc in docs.items():
            if not f.startswith(LINKS_DIR):
                continue
            changed = False
            for row in doc:
                for g in GROUPS:
                    keep = [x for x in (row.get(g) or []) if not (isinstance(x, dict) and isinstance(x.get("u"), str) and x["u"].strip() in dead)]
                    if len(keep) != len(row.get(g) or []):
                        n += len(row.get(g) or []) - len(keep)
                        row[g] = keep
                        changed = True
            if changed:
                with open(f, "w", encoding="utf-8") as fh:
                    json.dump(doc, fh, ensure_ascii=False, indent=1)
        print(f"plab_links_check: pruned {n} dead entr{'y' if n == 1 else 'ies'} from the batch files")
    return 1 if dead else 0


if __name__ == "__main__":
    sys.exit(main())
