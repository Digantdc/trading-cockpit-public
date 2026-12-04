#!/usr/bin/env python3
"""indexnow_ping.py — tell Bing, Yandex, Seznam, Naver and Yep that the public pages changed.

IndexNow is a free, keyless-account protocol: the site proves ownership by serving
<key>.txt at its root (seo_public.py writes it), then one POST lists the changed URLs.
Run it after a deploy with search visibility ON; it refuses to ping while the live site
still serves no-index. Google does not use IndexNow — submit the sitemap in Search Console.

Usage:  python3 pipeline/indexnow_ping.py [--dry-run] [--changed state/seo/changed_urls.txt]
"""
import json
import os
import re
import ssl
import sys
import urllib.request

try:  # python.org builds ship no root CAs; use certifi's bundle (same fix as the TradingView fetchers)
    import certifi
    CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    CTX = ssl.create_default_context()

SITE = "https://markets.digantdc.com"
HOST = "markets.digantdc.com"
KEYFILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "public_assets", "indexnow.key")


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "indexnow-ping/1"})
    with urllib.request.urlopen(req, timeout=20, context=CTX) as r:
        return r.status, dict(r.headers), r.read().decode("utf-8", "replace")


def main(argv):
    key = open(KEYFILE).read().strip()
    st, hdr, body = get(f"{SITE}/{key}.txt")
    if st != 200 or body.strip() != key:
        print(f"indexnow: key file not live at {SITE}/{key}.txt — deploy with .seo-index first")
        return 1
    st, hdr, home = get(SITE + "/")
    if "noindex" in (hdr.get("X-Robots-Tag", "") + hdr.get("x-robots-tag", "")).lower() or re.search(
            r'name="robots" content="[^"]*noindex', home, re.I):
        print("indexnow: live site still says noindex — not pinging")
        return 1
    changed = argv[argv.index("--changed") + 1] if "--changed" in argv else None
    if changed:                      # the URLs seo_pages.py rewrote since the last ping (deploy_public.sh passes the file)
        if not os.path.exists(changed):
            print("indexnow: no changed-URL file — nothing to ping")
            return 0
        urls = list(dict.fromkeys(u.strip() for u in open(changed, encoding="utf-8") if u.strip().startswith(SITE)))
    else:
        st, hdr, sm = get(SITE + "/sitemap.xml")
        locs = re.findall(r"<loc>([^<]+)</loc>", sm)
        urls = []
        for loc in locs:             # a sitemap index: expand its child sitemaps
            if loc.endswith(".xml"):
                urls += re.findall(r"<loc>([^<]+)</loc>", get(loc)[2])
            else:
                urls.append(loc)
    if not urls:
        print("indexnow: nothing to ping")
        return 0
    if "--dry-run" in argv:
        print(json.dumps({"host": HOST, "n": len(urls), "first": urls[:5]}, indent=1))
        return 0
    sent = 0
    for i in range(0, len(urls), 10000):         # the protocol takes up to 10,000 URLs per request
        payload = {"host": HOST, "key": key, "keyLocation": f"{SITE}/{key}.txt", "urlList": urls[i:i + 10000]}
        req = urllib.request.Request("https://api.indexnow.org/indexnow", data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json; charset=utf-8"}, method="POST")
        with urllib.request.urlopen(req, timeout=60, context=CTX) as r:
            print(f"indexnow: HTTP {r.status} for {len(payload['urlList'])} URLs (200/202 = accepted)")
            if r.status in (200, 202):
                sent += len(payload["urlList"])
    if changed and sent == len(urls):
        open(changed, "w").close()               # delivered: start the next batch empty
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
