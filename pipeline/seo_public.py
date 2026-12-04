#!/usr/bin/env python3
"""seo_public.py — the search-visibility switch for the public build (web_public/).

OFF by default. build_public.sh step 3 makes the site no-index three ways (robots.txt, the
_headers X-Robots-Tag, a <meta name="robots"> in each index.html); while OFF this script
changes nothing and the site stays a link-only showcase.

ON when  sp500-dashboard/.seo-index  exists, or SEO_INDEX=1 is in the environment. Then it:
  1. lifts the no-index on the three pages (/, /bonds/, /nation/) and gives each a search
     title, description, canonical URL, Open Graph / X card and JSON-LD;
  2. rewrites _headers so the site itself is indexable while the *.pages.dev mirror and the
     data/ JSON stay out of search results (Google may still fetch the JSON to render the app);
  3. writes robots.txt (allow + Sitemap), sitemap.xml, /about/ (a crawlable plain-HTML page:
     what the site is, how the numbers are made, not-advice), og-card.png (the 1200x630 link
     preview) and the IndexNow key file (pipeline/indexnow_ping.py submits the sitemap).

Everything is computed first and written last, so a failure part-way leaves the no-index build.
Usage:  python3 pipeline/seo_public.py web_public [--force]
"""
import datetime as dt
import html
import json
import os
import re
import secrets
import sys

SITE = "https://markets.digantdc.com"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ASSETS = os.path.join(HERE, "public_assets")
KEYFILE = os.path.join(ASSETS, "indexnow.key")
NOINDEX_META = re.compile(r'<meta name="robots" content="[^"]*">', re.I)


def switch_on(argv):
    return "--force" in argv or os.environ.get("SEO_INDEX") == "1" or os.path.exists(os.path.join(ROOT, ".seo-index"))


def facts(out):
    """Market and company counts for the copy, from the published home feed."""
    try:
        with open(os.path.join(out, "data", "home.json"), encoding="utf-8") as f:
            home = json.load(f)
        mk = home.get("markets") or []
        n = sum(int(m.get("n") or 0) for m in mk)
        return {"markets": len(mk) or 22, "companies": n, "as_of": home.get("as_of") or "",
                "names": [m.get("name") for m in mk if m.get("name")]}
    except Exception:
        return {"markets": 22, "companies": 0, "as_of": "", "names": []}


def round_down(n):
    return f"{(n // 1000) * 1000:,}+" if n >= 2000 else (f"{n:,}" if n else "thousands of")


PAGES = {  # path -> (title, description); {m} markets, {c} companies
    "/": ("Trading Cockpit — Free Stock Research Across {m} Markets",
          "Free, evidence-first research on {c} listed companies in {m} markets: a daily market "
          "brief, sector rotation, IPO tracker, company bonds, options and backtested signals."),
    "/bonds/": ("Bonds & Credit — Corporate Bond Yields, Spreads & Ratings | Trading Cockpit",
                "Every issuer's bonds next to its stock: corporate bond prices, yields, spreads over "
                "the sovereign curve, agency ratings and a market-implied rating. Free."),
    "/nation/": ("Nation Tracker — Singapore & China Official Statistics | Trading Cockpit",
                 "Singapore and China read like companies: budget, people, languages, provinces and "
                 "maps, from official public statistics only. Free."),
}


def head_tags(path, title, desc, f):
    url = SITE + path
    img = SITE + "/og-card.png"
    e = html.escape
    tags = [
        f'<meta name="robots" content="index, follow, max-image-preview:large">',
        f'<link rel="canonical" href="{url}">',
        f'<meta property="og:url" content="{url}">',
        f'<meta property="og:site_name" content="Trading Cockpit">',
        f'<meta property="og:image" content="{img}">',
        f'<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">',
        f'<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:title" content="{e(title)}">',
        f'<meta name="twitter:description" content="{e(desc)}">',
        f'<meta name="twitter:image" content="{img}">',
    ]
    if path == "/":
        ld = {"@context": "https://schema.org", "@graph": [
            {"@type": "WebSite", "name": "Trading Cockpit", "url": SITE + "/"},
            {"@type": "WebApplication", "name": "Trading Cockpit", "url": SITE + "/",
             "applicationCategory": "FinanceApplication", "operatingSystem": "Any (web browser)",
             "isAccessibleForFree": True, "description": desc,
             "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"}}]}
        tags.append('<script type="application/ld+json">' + json.dumps(ld, ensure_ascii=False) + "</script>")
    return "\n".join(tags)


def set_tag(doc, pattern, repl):
    """Replace the first match, or insert after <meta charset…> when absent."""
    if re.search(pattern, doc, re.I):
        return re.sub(pattern, lambda _m: repl, doc, count=1, flags=re.I)
    return re.sub(r'(<meta charset="[^"]*">)', lambda m: m.group(1) + "\n" + repl, doc, count=1, flags=re.I)


def page_html(doc, path, f):
    title, desc = (s.format(m=f["markets"], c=round_down(f["companies"])) for s in PAGES[path])
    doc = re.sub(r"<meta name=\"robots\"[^>]*>\n?", "", doc, flags=re.I)
    for old in ("og:url", "og:site_name", "og:image", "og:image:width", "og:image:height"):
        doc = re.sub(rf'<meta property="{re.escape(old)}"[^>]*>\n?', "", doc, flags=re.I)
    doc = re.sub(r'<meta name="twitter:[^"]*"[^>]*>\n?', "", doc, flags=re.I)
    doc = re.sub(r'<link rel="canonical"[^>]*>\n?', "", doc, flags=re.I)
    doc = re.sub(r'<script type="application/ld\+json">.*?</script>\n?', "", doc, flags=re.I | re.S)
    doc = set_tag(doc, r"<title>.*?</title>", f"<title>{html.escape(title)}</title>")
    doc = set_tag(doc, r'<meta name="description"[^>]*>', f'<meta name="description" content="{html.escape(desc)}">')
    doc = set_tag(doc, r'<meta property="og:title"[^>]*>', f'<meta property="og:title" content="{html.escape(title)}">')
    doc = set_tag(doc, r'<meta property="og:description"[^>]*>', f'<meta property="og:description" content="{html.escape(desc)}">')
    doc = re.sub(r'(<meta charset="[^"]*">)', lambda m: m.group(1) + "\n" + head_tags(path, title, desc, f), doc, count=1, flags=re.I)
    if path == "/" and 'class="seo-foot"' not in doc:
        foot = (
            '<footer class="seo-foot" style="max-width:1100px;margin:28px auto 18px;padding:0 16px;'
            'font-size:12px;line-height:1.5;color:var(--muted,#777)">'
            f"Trading Cockpit is free stock research across {f['markets']} markets — every probability on it is a "
            "measured historical base rate, and every model's validation, failures included, is published. "
            + "".join(f'<a href="{h}">{lab}</a> · ' for lab, h in f.get("hubs", []))
            + '<a href="about/">About &amp; method</a> · <a href="bonds/">Bonds &amp; Credit</a> · '
            '<a href="nation/">Nation Tracker</a>. Research and education only, not investment advice.</footer>\n')
        doc = doc.replace("</body>", foot + "</body>", 1)
    return doc


ROBOTS = """User-agent: *
Allow: /

# Search and answer engines are welcome: every page is written to be quoted with a link to it.
User-agent: Googlebot
User-agent: Bingbot
User-agent: Google-Extended
User-agent: GPTBot
User-agent: OAI-SearchBot
User-agent: ChatGPT-User
User-agent: ClaudeBot
User-agent: Claude-SearchBot
User-agent: Claude-User
User-agent: PerplexityBot
User-agent: Perplexity-User
User-agent: Applebot
User-agent: Applebot-Extended
User-agent: DuckAssistBot
User-agent: CCBot
Allow: /

Sitemap: {site}/sitemap.xml
"""

HEADERS_SEO = """# SEARCH VISIBILITY ON (pipeline/seo_public.py). The site is indexable; the pages.dev mirror and
# the data JSON are not (crawlers may still fetch the JSON to render the app — robots.txt allows it).
https://:project.pages.dev/*
  X-Robots-Tag: noindex
https://:version.:project.pages.dev/*
  X-Robots-Tag: noindex
/data/*
  X-Robots-Tag: noindex
/bonds/data/*
  X-Robots-Tag: noindex
/nation/data/*
  X-Robots-Tag: noindex
/assets/*
  Cache-Control: public, max-age=31536000, immutable

"""


def headers_text(src):
    lines = [ln for ln in src.splitlines() if "X-Robots-Tag: noindex, nofollow" not in ln]
    return HEADERS_SEO + "\n".join(lines) + "\n"


def browse_html(f):
    hubs = f.get("hubs") or []
    if not hubs:
        return ""
    return ("<h2>Browse without the app</h2><p>Plain pages with the same numbers, one per question: "
            + " · ".join(f'<a href="../{h}">{lab}</a>' for lab, h in hubs)
            + ". Every company has its own page with competitor analysis, charts, financials and, where filed, backlog.</p>")


def about_html(f):
    m, c = f["markets"], round_down(f["companies"])
    names = ", ".join(f["names"][:-1]) + (" and " + f["names"][-1] if len(f["names"]) > 1 else "")
    upd = f" Last market session in this build: {html.escape(f['as_of'])}." if f["as_of"] else ""
    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="index, follow">
<title>About Trading Cockpit — What It Is and How the Numbers Are Made</title>
<meta name="description" content="What Trading Cockpit covers ({m} markets, {c} companies), how its signals are measured and validated, how fresh the data is, and why nothing on it is investment advice.">
<link rel="canonical" href="{SITE}/about/">
<meta property="og:title" content="About Trading Cockpit"><meta property="og:url" content="{SITE}/about/">
<meta property="og:image" content="{SITE}/og-card.png"><meta name="twitter:card" content="summary_large_image">
<style>
:root{{--bg:#f6f8fa;--ink:#1f2933;--muted:#6b7684;--line:#e3e8ef;--accent:#2962ff}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0d1117;--ink:#e6edf3;--muted:#8b949e;--line:#30363d;--accent:#3b82f6}}}}
body{{margin:0;background:var(--bg);color:var(--ink);font:14px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}}
main{{max-width:720px;margin:0 auto;padding:32px 16px 48px}}
h1{{font-size:28px;line-height:1.2;margin:0 0 8px}} h2{{font-size:19px;margin:32px 0 8px}}
p,li{{color:var(--ink)}} .lede{{color:var(--muted);font-size:17px}} a{{color:var(--accent)}}
ul{{padding-left:20px}} li{{margin:6px 0}} .note{{border-top:1px solid var(--line);margin-top:36px;padding-top:16px;color:var(--muted);font-size:14px}}
.cta{{display:inline-block;margin-top:12px;padding:10px 16px;border:1px solid var(--accent);border-radius:8px;text-decoration:none}}
</style></head>
<body><main>
<h1>Trading Cockpit</h1>
<p class="lede">Free, evidence-first stock research across {m} markets and {c} listed companies — one place to see what moved, where money is rotating and which setups have actually worked before.</p>
<a class="cta" href="../#home">Open today's brief →</a>

<h2>What you can do here</h2>
<ul>
<li><a href="../#home">Daily brief</a> — the market regime and the day's moves across every market on one screen.</li>
<li><a href="../#msectors">Macro</a> — markets against sectors, countries, currencies, risk gauges and bond markets.</li>
<li><a href="../#rotation">Markets</a> — every company, sortable on valuation, growth, momentum and size, with a full company view on click: peers, financials, backlog and bonds.</li>
<li><a href="../#ipo">IPOs</a> — upcoming and recent listings in seven markets, with grey-market premiums where they trade, and five years of IPO history.</li>
<li><a href="../#gap">Scanners</a> — pre-open gaps, price levels, moving averages, swing set-ups, chart patterns and volume climaxes.</li>
<li><a href="../#options">Options</a> — implied volatility, the earnings volatility crush and open interest for US names.</li>
<li><a href="../bonds/">Bonds &amp; Credit</a> — each issuer's bonds read next to its stock.</li>
<li><a href="../nation/">Nation Tracker</a> — Singapore and China read like companies, from official statistics.</li>
</ul>

{browse_html(f)}
<h2>How the numbers are made</h2>
<p>Every probability on the site is a measured historical base rate — how often a set-up like this one went on to work in past data — never a textbook figure. Each model is tested out of sample and its validation record is published in the <a href="../#mrm">Model Hub</a>, including the models that failed and are marked not fit for use. If something has no measured edge, the page says so.</p>

<h2>Coverage and freshness</h2>
<p>Markets covered: {html.escape(names) if names else f"{m} markets"}. Prices are end-of-day or end-of-session, not real-time, and the site rebuilds every night.{upd}</p>

<h2>Not investment advice</h2>
<p>Trading Cockpit is for research and education. Nothing on it is a recommendation to buy or sell any security, and nothing on it takes your circumstances into account. Data can be delayed, incomplete or wrong. Check prices with your broker before acting, and consider professional advice for your own situation.</p>

<p class="note">An independent, one-person project. Free to use, no sign-up, no tracking cookies.</p>
</main></body></html>
"""


def not_found_html(f):
    links = "".join(f'<li><a href="/{h}">{lab}</a></li>' for lab, h in f.get("hubs") or [])
    tip = ('<p>Company pages live at <code>/stock/&lt;ticker&gt;/</code>, ticker in lower case with dots as dashes — '
           'for example <a href="/stock/nvda/">/stock/nvda/</a> or <a href="/stock/d05-si/">/stock/d05-si/</a>.</p>') if f.get("hubs") else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex"><title>Page not found — Trading Cockpit</title>
<style>:root{{--bg:#f6f8fa;--ink:#1f2933;--muted:#6b7684;--accent:#2962ff}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0d1117;--ink:#e6edf3;--muted:#8b949e;--accent:#3b82f6}}}}
body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif}}
main{{max-width:640px;margin:0 auto;padding:48px 16px}} a{{color:var(--accent)}} p{{color:var(--muted)}}</style></head>
<body><main><h1>Page not found</h1><p>That address does not exist on Trading Cockpit.</p>{tip}
<ul><li><a href="/#home">Open the cockpit</a></li>{links}<li><a href="/about/">About</a></li></ul></main></body></html>
"""


def og_card(f, path):
    from PIL import Image, ImageDraw, ImageFont
    W, H = 1200, 630
    im = Image.new("RGB", (W, H), (18, 20, 23))
    d = ImageDraw.Draw(im)

    def font(size, bold=False):
        for p in (["/System/Library/Fonts/Supplemental/Arial Bold.ttf"] if bold else []) + [
                "/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf",
                "/System/Library/Fonts/Helvetica.ttc", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]:
            if os.path.exists(p):
                return ImageFont.truetype(p, size)
        return ImageFont.load_default(size=size)

    d.rectangle([0, 0, 14, H], fill=(127, 176, 255))
    d.text((72, 92), "Trading Cockpit", font=font(84, True), fill=(240, 238, 233))
    d.text((72, 206), f"Free stock research across {f['markets']} markets", font=font(46), fill=(200, 198, 192))
    rows = [f"{round_down(f['companies'])} companies", "Daily brief  ·  sector rotation  ·  IPOs",
            "Company bonds  ·  options  ·  backtested signals"]
    for i, r in enumerate(rows):
        d.text((72, 318 + i * 58), r, font=font(36), fill=(163, 161, 154))
    d.text((72, 528), "markets.digantdc.com", font=font(34, True), fill=(127, 176, 255))
    im.save(path, "PNG", optimize=True)


def main(argv):
    if len(argv) < 2 or not os.path.isdir(argv[1]):
        print("usage: seo_public.py <web_public dir> [--force]", file=sys.stderr)
        return 2
    out = argv[1]
    if not switch_on(argv):
        print("seo_public: OFF — site stays no-index (create .seo-index or set SEO_INDEX=1 to turn on)")
        return 0
    f = facts(out)
    f["hubs"] = [(lab, h) for lab, h in (("Markets", "markets/"), ("Sectors", "sectors/"), ("Research", "research/"), ("IPOs", "ipos/"))
                 if os.path.isdir(os.path.join(out, h.rstrip("/")))]
    writes = {}
    for path, rel in (("/", "index.html"), ("/bonds/", "bonds/index.html"), ("/nation/", "nation/index.html")):
        p = os.path.join(out, rel)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                writes[p] = page_html(fh.read(), path, f)
    hp = os.path.join(out, "_headers")
    with open(hp, encoding="utf-8") as fh:
        writes[hp] = headers_text(fh.read())
    writes[os.path.join(out, "robots.txt")] = ROBOTS.format(site=SITE)
    writes[os.path.join(out, "about", "index.html")] = about_html(f)
    # A real 404 (2026-10-20): without 404.html, Pages answers EVERY unknown path with the cockpit's index.html and
    # status 200 — "soft 404s" that search engines index as duplicates of the home page. The app routes on #hashes
    # only, so nothing in it relies on that fallback.
    if not os.path.exists(os.path.join(out, "404.html")):
        writes[os.path.join(out, "404.html")] = not_found_html(f)
    today = dt.date.today().isoformat()
    urls = ["/", "/about/", "/bonds/", "/nation/"]
    core = ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "".join(f"  <url><loc>{SITE}{u}</loc><lastmod>{today}</lastmod></url>\n" for u in urls) + "</urlset>\n")
    smdir = os.path.join(out, "sitemaps")
    if os.path.isdir(smdir) and any(n.endswith(".xml") for n in os.listdir(smdir)):
        writes[os.path.join(smdir, "core.xml")] = core
        names = sorted(set(n for n in os.listdir(smdir) if n.endswith(".xml")) | {"core.xml"})
        writes[os.path.join(out, "sitemap.xml")] = (
            '<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "".join(f"  <sitemap><loc>{SITE}/sitemaps/{n}</loc><lastmod>{today}</lastmod></sitemap>\n" for n in names)
            + "</sitemapindex>\n")
    else:
        writes[os.path.join(out, "sitemap.xml")] = core
    if not os.path.exists(KEYFILE):
        with open(KEYFILE, "w") as fh:
            fh.write(secrets.token_hex(16) + "\n")
    key = open(KEYFILE).read().strip()
    writes[os.path.join(out, f"{key}.txt")] = key

    for p, text in writes.items():
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(text)
    og_card(f, os.path.join(out, "og-card.png"))
    print(f"seo_public: ON — indexable: {', '.join(urls)} · sitemap + robots + og-card + IndexNow key "
          f"({f['markets']} markets, {f['companies']:,} companies)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
