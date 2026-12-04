#!/usr/bin/env python3
"""seo_macro.py — the Macro tab's faces as crawlable pages (2026-10-20).

The Macro tab is one JavaScript view, so to a search engine every face is the same URL and answer-engine crawlers
(which run no scripts) see nothing. This writes one plain-HTML page per Macro face and sub-page, each built only from
the numbers the tab itself paints, as plain HTML with no JavaScript:

  /macro/                          the five faces on one page (risk gauges, FX, commodities, crypto, bonds)
  /macro/gauges/                   Risk gauges: Summary · board/ (Instruments) · evidence/
  /macro/fx/                       FX: Summary · board/ (Currency board) · pairs/ (Pairs table) · evidence/
  /macro/commodities/              Commodities: Summary · board/ (Futures board) · stocks/ (Stock exposure) · evidence/
  /macro/crypto/                   Crypto: Summary · board/ (Coins) · stocks/ (Linked stocks) · evidence/
  /macro/bonds/                    Corporate bond markets compared, one row per market (no sub-pages)

Each page stands for one app view: <meta name="app-route"> is the Macro route (#macro/fx/board …) and the primary button
links to it, so the edge function can open the live app on exactly that view. Sources (all already public on the site):
  web/data/macro_insights.json  the measured feed (Summary · board · stocks · Evidence), reduced to its PUBLIC form here
                                exactly as build_public.sh does it: every object marked private:true and every
                                applies_to field is dropped before anything is read
  web/data/fx.json · macro.json · commodities.json · crypto.json   each face's own board
  web/data/bonds_by_symbol.json (+ rotation.json regions, country_macro.json)   the bond-market board

seo_pages.build() calls pages(company_pages); company_pages is the set of cockpit symbols that have a /stock/ page (a
dict {symbol: slug or URL} works too) and only those are linked. Every page is built inside its own try/except.

Rules: factual and comparative only — no buy/sell wording, no price targets, fair values or consensus; the feed's
"For your equities" lines, recommendations and implications are NOT used (they are written for one portfolio); every
number is read from the data files ("n/a" when missing); jargon is defined where it is used.
Python 3.9-compatible (the nightly may run /usr/bin/python3): no match, no X | Y at runtime, no backslashes in f-string braces.

CLI preview (no network):
  python3 pipeline/seo_macro.py <out_dir> [--link-companies]
    writes <out_dir>/<path>/index.html for every page, then checks each one (parses, JSON-LD is valid JSON, the FAQ
    text equals its FAQPage JSON-LD, title/description length, unique titles, app-route == primary button, no advice words,
    internal links resolve) and prints a summary.
"""
from __future__ import annotations

import datetime as dt
import html as _html
import html.parser
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import seo_kit as K  # noqa: E402
from seo_kit import esc, fin  # noqa: E402

try:                      # seo_pages owns the URL scheme (company and market slugs); identical fallbacks if it cannot load
    from seo_pages import WEB, jload, mkt_url, sym_slug  # noqa: E402
except Exception:         # pragma: no cover — keeps the preview CLI working on its own
    WEB = ROOT / "web" / "data"

    def jload(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def mkt_url(region, sector=None):
        name = {"UK": "United Kingdom", "Korea": "South Korea"}.get(region, region or "United States")
        return "/markets/%s/" % K.slugify(name)

    def sym_slug(sym):
        return K.slugify(sym.replace(".", "-"))

TITLE_MAX = 65
DESC_MAX = 160


class Skip(Exception):
    """A page whose source data is missing: it is left out (and reported) rather than written half empty."""


def _warn(msg):
    print("seo_macro: WARN %s" % msg)


# ═══════════════════════════════ small helpers ═══════════════════════════════
def _cut(s, n):
    """s shortened to at most n characters at a word boundary."""
    s = str(s or "")
    if len(s) <= n:
        return s
    head = s[:n + 1]
    if " " not in head:
        return s[:n]
    return head.rsplit(" ", 1)[0].rstrip(" ,;:—–-") or s[:n]


def fit_title(core):
    """'<core> | Trading Cockpit' when it fits in 65 characters, else the core alone (cut at a word if needed)."""
    full = "%s | %s" % (core, K.BRAND)
    if len(full) <= TITLE_MAX:
        return full
    return core if len(core) <= TITLE_MAX else _cut(core, TITLE_MAX - 1) + "…"


def fit_desc(*parts):
    """Sentences joined in order while they fit in 160 characters; the first one is always kept (cut if needed).
    A part may be a tuple of alternatives, longest first: the first one that still fits is used."""
    out = ""
    for p in parts:
        alts = p if isinstance(p, (tuple, list)) else (p,)
        for a in alts:
            a = (a or "").strip()
            if not a:
                continue
            cand = (out + " " + a).strip()
            if len(cand) <= DESC_MAX:
                out = cand
                break
            if not out:
                out = _cut(a, DESC_MAX - 1) + "…"
                break
    return out


def plural(n, word, many=None):
    return "%s %s" % (format(n, ","), word if n == 1 else (many or word + "s"))


def facts_html(items):
    return '<ul class="facts">' + "".join("<li>%s</li>" % x for x in items if x) + "</ul>"


def ul(items):
    items = [x for x in items if x]
    return ("<ul>" + "".join("<li>%s</li>" % x for x in items) + "</ul>") if items else ""


def faq_html(faq):
    """Visible FAQ; the FAQPage JSON-LD (faq_ld) carries the identical question and answer text."""
    return ('<h2 id="faq">Questions</h2><dl class="faq">'
            + "".join("<dt>%s</dt><dd>%s</dd>" % (esc(q), esc(a)) for q, a in faq) + "</dl>")


def faq_ld(faq):
    return {"@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]}


_BARE_AMP = re.compile(r"&(?!(?:amp|lt|gt|quot|#\d+|#x[0-9a-fA-F]+);)")


def amp(s):
    """Escape any bare ampersand in HTML we wrote ourselves ('S&P 500' → 'S&amp;P 500'); valid entities are left alone."""
    return _BARE_AMP.sub("&amp;", s)


def note(text):
    return '<p class="note">%s</p>' % text


def h2(ident, title):
    return '<h2 id="%s">%s</h2>' % (ident, esc(title))


def th_cells(labels):
    return [esc(x) for x in labels]


def _date(s):
    try:
        return dt.date.fromisoformat(str(s)[:10])
    except Exception:
        return None


def dshort(iso):
    d = _date(iso)
    return ("%d %s" % (d.day, d.strftime("%b"))) if d else "n/a"


def dlong(iso):
    return K.fmt_date(iso) if _date(iso) else "n/a"


def newest(*dates):
    ds = [str(x)[:10] for x in dates if _date(x)]
    return max(ds) if ds else None


# ── numbers ───────────────────────────────────────────────────────────────────
def P(v, dp=1, sign=True):
    """A value already in percent units (2.4 → '+2.4%')."""
    return K.fmt_pct(v, dp, sign)


def Fr(v, dp=1, sign=True):
    """A fraction (0.117 → '+11.7%')."""
    return K.fmt_pct(v * 100.0, dp, sign) if fin(v) else "n/a"


def PPf(v, dp=1):
    """A fraction as percentage points (0.088 → '+8.8 pp')."""
    return K.fmt_pp(v * 100.0, dp) if fin(v) else "n/a"


def snum(x, dp=2):
    """Signed number: '+1.20', '-0.50', '0.00' (no sign on a value that rounds to zero)."""
    if not fin(x):
        return "n/a"
    if round(abs(x), dp) == 0:
        return format(0.0, ".%df" % dp)
    return ("+" if x > 0 else "-") + format(abs(x), ",.%df" % dp)


def lvl(v, dp=None):
    """A level with sensible decimals: 7,690.73 · 7.8474 · 0.9408."""
    if not fin(v):
        return "n/a"
    if dp is None:
        dp = 2 if abs(v) >= 10 else 4
    return format(v, ",.%df" % dp)


def pxf(v):
    """A futures price: 4,160.10 · 57.273 · 6.5755."""
    if not fin(v):
        return "n/a"
    a = abs(v)
    return format(v, ",.%df" % (2 if a >= 100 else 3 if a >= 10 else 4))


def fx_rate(v):
    if not fin(v):
        return "n/a"
    a = abs(v)
    dp = 0 if a >= 1000 else 2 if a >= 100 else 3 if a >= 10 else 4 if a >= 1 else 5
    return format(v, ",.%df" % dp)


def coin_price(v):
    if not fin(v):
        return "n/a"
    a = abs(v)
    if a < 0.01 and a > 0:
        dp = min(12, int(-math.floor(math.log10(a))) + 3)
    else:
        dp = 0 if a >= 1000 else 2 if a >= 1 else 4 if a >= 0.1 else 5
    return "$" + format(v, ",.%df" % dp)


def ordn(p):
    """93.4 → '93rd' (rounded as the feed's own prose rounds it); the tails read '<1st' / '>99th' rather than '0th' / '100th'."""
    if not fin(p):
        return "n/a"
    if p >= 99.5:
        return ">99th"
    if p < 0.5:
        return "<1st"
    return K.ordinal(int(round(p)))


def chg_cell(v, dp=1, unit="%"):
    """A change as a table cell: signed, green/red ink; unit '%' for percent, 'pt' for points (no suffix)."""
    if not fin(v):
        return "n/a"
    txt = P(v, dp) if unit == "%" else snum(v, 2 if dp is None else dp)
    cls = K.signed_cls(round(v, dp if dp is not None else 2))
    return ('<span class="%s">%s</span>' % (cls, esc(txt))) if cls else esc(txt)


def fr_cell(v, dp=1):
    return chg_cell(v * 100.0, dp) if fin(v) else "n/a"


def money(v, ccy="USD"):
    return K.fmt_scaled(v, ccy)


# ── text sanitiser: the feed is written for one portfolio; the public page keeps the descriptive sentences ──
_REPL = [
    (re.compile(r"\bS\$ buys\b"), "S$ converts to"),
    (re.compile(r"\bYour return in S\$"), "The return in S$"),
    (re.compile(r"\byour markets\b"), "market returns"),
    (re.compile(r"\ba fair price implies\b"), "a normal curve implies"),
    (re.compile(r"\bvs 68\.3% fair\b"), "vs 68.3% for a normal curve"),
    (re.compile(r"a fairly priced normal band would hold"), "a normal curve would hold"),
    (re.compile(r"\bselling US\$ forward\b"), "hedging US$ forward"),
    (re.compile(r"\bcosts you that much\b"), "costs that much"),
    (re.compile(r"\s*Found after looking at the Phase-1 output\."), ""),
    (re.compile(r"\s*\(M6\)"), ""),
    (re.compile(r"\s*\(see Tested, no edge\)"), ""),
    (re.compile(r"\s+->\s+"), " → "),
    (re.compile(r">="), "≥"),
    (re.compile(r"<="), "≤"),
]
_DROP = re.compile(r"\b(your|yours|you)\b|\bbook\b|\bsleeve\b|\bstops?\b|\b(buy|buys|buying|sell|sells|selling|bullish|bearish)\b"
                   r"|fair value|\bupside\b|\bconsensus\b|price target|recommend|scratch pull", re.I)
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"(₹$])")


def clean_text(s):
    s = str(s or "")
    for rx, rep in _REPL:
        s = rx.sub(rep, s)
    return re.sub(r"\s+", " ", s).strip()


def keep_sentences(s, limit=None):
    """clean_text, then the sentences that carry no owner-specific or advice wording (optionally the first `limit`)."""
    s = clean_text(s)
    if not s:
        return ""
    out = [x for x in _SENT.split(s) if x and not _DROP.search(x)]
    if limit:
        out = out[:limit]
    return " ".join(out)



# ═══════════════════════════════ data ═══════════════════════════════
def _public(doc):
    """The public form of the feed, exactly as build_public.sh makes it: no object marked private:true, no applies_to."""
    def clean(o):
        if isinstance(o, list):
            return [clean(x) for x in o if not (isinstance(x, dict) and x.get("private") is True)]
        if isinstance(o, dict):
            return {k: clean(v) for k, v in o.items()
                    if k != "applies_to" and not (isinstance(v, dict) and v.get("private") is True)}
        return o
    return clean(doc) if isinstance(doc, dict) else None


def _load(name, public=False):
    try:
        d = jload(WEB / name)
    except Exception as ex:
        _warn("cannot read %s (%s: %s)" % (name, type(ex).__name__, ex))
        return None
    return _public(d) if public else d


class Feeds(object):
    def __init__(self):
        self.mi = _load("macro_insights.json", public=True)
        self.fx = _load("fx.json")
        self.macro = _load("macro.json")
        self.cm = _load("commodities.json")
        self.cr = _load("crypto.json")
        self.bonds = _load("bonds_by_symbol.json")
        self.rot = None
        self.cmac = None
        if self.bonds:
            self.rot = _load("rotation.json")
            self.cmac = _load("country_macro.json")

    def block(self, face):
        b = ((self.mi or {}).get("faces") or {}).get(face)
        if not isinstance(b, dict) or not b:
            raise Skip("macro_insights.json has no %s block" % face)
        return b

    def backdrop(self, face):
        for x in (self.mi or {}).get("backdrop") or []:
            if isinstance(x, dict) and x.get("face") == face:
                return x
        return {}


def _table(b, tid):
    for t in b.get("tables") or []:
        if isinstance(t, dict) and t.get("id") == tid and t.get("rows"):
            return t
    return None


def _rows_by_id(b, tid):
    t = _table(b, tid)
    return {r.get("id"): r for r in (t or {}).get("rows") or [] if isinstance(r, dict)}


# ═══════════════════════════════ the face map and page shell ═══════════════════════════════
FACES = {
    "gauges": {"name": "Risk gauges", "pages": [("", "Summary"), ("board", "Instruments"), ("evidence", "Evidence")]},
    "fx": {"name": "FX", "pages": [("", "Summary"), ("board", "Currency board"), ("pairs", "Pairs table"), ("evidence", "Evidence")]},
    "commodities": {"name": "Commodities", "pages": [("", "Summary"), ("board", "Futures board"), ("stocks", "Stock exposure"),
                                                      ("evidence", "Evidence")]},
    "crypto": {"name": "Crypto", "pages": [("", "Summary"), ("board", "Coins"), ("stocks", "Linked stocks"), ("evidence", "Evidence")]},
    "bonds": {"name": "Bonds", "pages": [("", "Corporate bond markets")]},
}
FACE_ORDER = ["gauges", "fx", "commodities", "crypto", "bonds"]


def fpath(face, pg=""):
    return "/macro/%s/%s" % (face, (pg + "/") if pg else "")


def froute(face, pg=""):
    return "#macro/%s%s" % (face, ("/" + pg) if pg else "")


def page_label(face, pg):
    for p, lab in FACES[face]["pages"]:
        if p == pg:
            return lab
    return FACES[face]["name"]


def subnav(face, active):
    items = []
    for pg, lab in FACES[face]["pages"]:
        cls = ' class="on"' if pg == active else ""
        items.append('<a%s href="%s">%s</a>' % (cls, fpath(face, pg), esc(lab)))
    return '<nav class="cv-subnav" aria-label="%s pages">%s</nav>' % (esc(FACES[face]["name"]), "".join(items))


def family_nav(active_face):
    links = []
    for f in FACE_ORDER:
        if f != active_face:
            links.append('<a href="%s">%s</a>' % (fpath(f), esc(FACES[f]["name"])))
    return note('More from the Macro tab: <a href="/macro/">all five faces</a> · ' + " · ".join(links) + ".")


def assemble(face, pg, *, core, h1, lede, desc, facts, sections, faq, updated, cta_label, secondary=None, extra_ld=None):
    """One page: answer-first facts, the face's sub-page links, the sections, the FAQ, and the button into the app."""
    if face:
        path, route = fpath(face, pg), froute(face, pg)
        crumbs = [("Macro", "/macro/"), (FACES[face]["name"], fpath(face))]
        if pg:
            crumbs.append((page_label(face, pg), path))
    else:
        path, route = "/macro/", "#macro/gauges"
        crumbs = [("Macro", "/macro/")]
    title = fit_title(core)
    body = [facts_html(facts)]
    if face and len(FACES[face]["pages"]) > 1:
        body.append(subnav(face, pg))
    body.extend(sections)
    body.append(faq_html(faq))
    body.append(family_nav(face))
    ld = [{"@type": "WebPage", "url": K.SITE + path, "name": title, "description": desc, "dateModified": updated,
           "isPartOf": {"@type": "WebSite", "name": K.BRAND, "url": K.SITE}}]
    ld.extend(extra_ld or [])
    ld.append(faq_ld(faq))
    sec = "".join('<a class="btn" href="/%s">%s</a>' % (esc(r), esc(lab)) for lab, r in (secondary or []))
    ctas = '<div class="ctas"><a class="btn pri" href="/%s">Open %s in the cockpit</a>%s</div>' % (esc(route), esc(cta_label), sec)
    return K.page(path=path, title=title, desc=desc, h1=h1, body=amp("\n".join(body)), crumbs=crumbs, ld=ld, updated=updated,
                  lede=amp(lede), ctas=ctas, route=route, nav_active="macro")


def _pages_map(company_pages):
    """{cockpit symbol: /stock/<slug>/} from a set of symbols, or a dict {symbol: slug or URL}."""
    if not company_pages:
        return {}
    if isinstance(company_pages, dict):
        out = {}
        for s, v in company_pages.items():
            v = str(v or "").strip()
            out[str(s)] = v if v.startswith("/") else "/stock/" + (v.strip("/") or sym_slug(str(s))) + "/"
        return out
    return {str(s): "/stock/" + sym_slug(str(s)) + "/" for s in company_pages}


def stock_link(sym, label, pmap):
    url = (pmap or {}).get(sym)
    return ('<a href="%s">%s</a>' % (esc(url), esc(label))) if url else esc(label)


# ═══════════════════════════════ evidence formatting (port of macro_insights.js) ═══════════════════════════════
LAB_WORD = {"VALIDATED": "Validated", "PROVISIONAL": "Provisional", "DESCRIPTIVE": "Descriptive", "NULL": "No edge", "FACT": "Fact"}
LAB_CLS = {"VALIDATED": "chip-green", "PROVISIONAL": "chip-amber", "DESCRIPTIVE": "", "NULL": "", "FACT": "chip-blue"}
LAB_MEAN = [
    ("Validated", "the 95% range excludes zero, both halves of the history agree in sign, there are at least 20 separate windows and "
                  "10 episodes, and it survives the false-discovery check (q at or below 0.10) across every macro test."),
    ("Provisional", "the 95% range (or the 90% range) excludes zero but one of the other validation checks fails: a tilt, not a rule."),
    ("Descriptive", "context only: the range includes zero or there were too few cases to test."),
    ("No edge", "a test stated in advance that found no edge on this history."),
    ("Fact", "arithmetic (currency translation, hedge cost), not a statistical claim."),
]


def lab_base(label):
    return str(label or "DESCRIPTIVE").split(" ")[0]


def lab_chip(label):
    base = lab_base(label)
    word = LAB_WORD.get(base, str(label or "Descriptive"))
    rest = str(label or "")[len(base):]
    cls = LAB_CLS.get(base, "")
    return '<span class="chip%s">%s</span>' % ((" " + cls) if cls else "", esc(word + rest))


def ev_kind(ev):
    m = ev.get("metric")
    t = str(ev.get("target") or "")
    if m == "beta":
        return "num"
    if re.search(r"\bshare\b", t) or m in ("rate_diff", "sign_odds"):
        return "pp"
    if m == "mean_diff":
        return "pct"
    if re.search(r"spearman|rank", t, re.I):
        return "num"
    if re.search(r"share|same sign|dip|>=", t, re.I):
        return "pp"
    return "pct"


def ev_val(ev, v, signed=True):
    if not fin(v):
        return "n/a"
    k = ev_kind(ev)
    if k == "num":
        dp = 3 if abs(v) < 0.1 else 2
        return snum(v, dp) if signed else format(v, ",.%df" % dp)
    x = v * 100.0
    dp = 1 if k == "pp" else 2
    t = snum(x, dp) if signed else format(x, ",.%df" % dp)
    return t + (" pp" if k == "pp" else "%")


def ev_level(ev, v):
    if not fin(v):
        return "n/a"
    k = ev_kind(ev)
    if k == "num":
        return format(v, ",.2f")
    return format(v * 100.0, ",.%df" % (1 if k == "pp" else 2)) + "%"


def ev_range(ev):
    ci = ev.get("ci")
    if isinstance(ci, (list, tuple)) and len(ci) == 2 and fin(ci[0]) and fin(ci[1]):
        return "%s to %s" % (ev_val(ev, min(ci)), ev_val(ev, max(ci)))
    return "n/a"


def ev_halves(ev):
    """'agree' / 'disagree' / None, as the app's halvesOk."""
    h, d = ev.get("split_half"), ev.get("diff")
    if not (isinstance(h, (list, tuple)) and len(h) == 2 and fin(h[0]) and fin(h[1]) and fin(d)) or d == 0:
        return None
    s = (d > 0) - (d < 0)
    return "agree" if ((h[0] > 0) - (h[0] < 0)) == s and ((h[1] > 0) - (h[1] < 0)) == s else "disagree"


def effect_line(ev):
    """One sentence on a piece of evidence: the effect, its 95% range, the sample, and whether the halves agree."""
    if not isinstance(ev, dict) or ev.get("label") == "FACT" or not fin(ev.get("diff")):
        return ""
    k = ev_kind(ev)
    if k == "num":
        bits = ["estimate %s" % ev_val(ev, ev["diff"])]
    else:
        if fin(ev.get("base_raw")) and ev.get("base_raw") != ev.get("base"):
            vs = "a volatility-matched day (%s; %s on all days)" % (ev_level(ev, ev.get("base")), ev_level(ev, ev.get("base_raw")))
        elif fin(ev.get("base")):
            vs = "a baseline of %s" % ev_level(ev, ev.get("base"))
        else:
            vs = "its baseline"
        bits = ["%s versus %s" % (ev_val(ev, ev["diff"]), vs)]
    r = ev_range(ev)
    if r != "n/a":
        bits.append("95%% range %s" % r)
    n = []
    if fin(ev.get("n_eff")):
        n.append("%s separate windows" % format(int(ev["n_eff"]), ","))
    if fin(ev.get("n_episodes")) and ev.get("n_episodes") != ev.get("n_eff"):
        n.append("%s episodes" % format(int(ev["n_episodes"]), ","))
    h = ev_halves(ev)
    if h:
        n.append("both halves of history agree" if h == "agree" else "the two halves of history disagree")
    out = "; ".join(bits)
    if n:
        out += " (" + ", ".join(n) + ")"
    return out + "."


def short_rule(ev, n=230):
    s = clean_text(ev.get("rule"))
    s = re.sub(r"\s*\((?:\+/-1 sigma and the 63-session band are reported alongside)\.?\)", "", s)
    return _cut(s, n) + ("…" if len(s) > n else "")


def rule_head(ev, n=130):
    """The name of a rule: the words before its first ': ', else its first sentence, else its condition (before the arrow)."""
    s = clean_text(ev.get("rule"))
    m = re.match(r"^(.{3,80}?):\s", s)
    if m:
        return m.group(1)
    first = _SENT.split(s)[0].rstrip(". ")
    if 12 <= len(first) <= n:
        return first
    if " → " in first:
        first = first.split(" → ")[0]
    if len(first) > n:
        cut = first[:n]
        k = max(cut.rfind(";"), cut.rfind(","))
        first = cut[:k] if k >= 40 else _cut(first, n)
    return first


def heads(items, limit=5):
    """Distinct rule names, in order, as 'A; B; and N more'."""
    seen, out = set(), []
    for e in items:
        h = rule_head(e)
        if h not in seen:
            seen.add(h)
            out.append(h)
    more = len(out) - limit
    return "; ".join(out[:limit]) + (("; and %d more" % more) if more > 0 else "")


# ── chips ─────────────────────────────────────────────────────────────────────
def chip_name(label):
    """'VIX (S&P 500 30-day implied vol)' → (name, definition, basis, unit), as the app's chipName."""
    s, d, basis, unit = str(label or ""), "", "", ""
    a = s.find("(")
    if a >= 0:
        depth, b = 0, -1
        for i in range(a, len(s)):
            if s[i] == "(":
                depth += 1
            elif s[i] == ")":
                depth -= 1
                if depth == 0:
                    b = i
                    break
        if b > a:
            d = s[a + 1:b]
            s = (s[:a].strip() + s[b + 1:]).strip()
    m = re.search(r",\s*pct of (\d+y)$", s, re.I)
    if m:
        basis = m.group(1)
        s = s[:m.start()]
    u = re.search(r",\s*(%|pt)$", s)
    if u:
        unit = u.group(1)
        s = s[:u.start()]
    return s.strip(), d, basis, unit


def chip_is_move(c):
    return bool(re.search(r"\b(move|change)\b|vs its", str((c or {}).get("label") or "")))


def chip_val(c, v=None):
    v = c.get("value") if v is None else v
    if not fin(v):
        return "n/a"
    if chip_is_move(c):
        return snum(v * 100.0, 1) + "%"
    return format(v, ",.%df" % (1 if abs(v) >= 10 else 2))


def chip_rows(chips, name_fn=None):
    """Rows for a 'levels against their own history' table."""
    rows = []
    for c in chips or []:
        if not isinstance(c, dict):
            continue
        nm, d, _basis, unit = chip_name(c.get("label"))
        name = name_fn(c, nm, d) if name_fn else (esc(nm) + (' <span class="note">%s</span>' % esc(d) if d else ""))
        val = chip_val(c)
        if val != "n/a" and unit:
            val += "%" if unit == "%" else " " + unit
        since = str(c.get("hist_from") or "")[:4]
        rng = "n/a"
        if fin(c.get("lo1y")) and fin(c.get("hi1y")):
            rng = "%s to %s" % (chip_val(c, c["lo1y"]), chip_val(c, c["hi1y"]))
        val_html = esc(val)
        if chip_is_move(c) and fin(c.get("value")):
            cls = K.signed_cls(round(c["value"] * 100.0, 1))
            if cls:
                val_html = '<span class="%s">%s</span>' % (cls, esc(val))
        rows.append([name, val_html, esc(ordn(c.get("pctl")) if fin(c.get("pctl")) else "n/a"),
                     esc(("%s on" % since) if since else "n/a"), esc(rng), esc(dshort(c.get("as_of")))])
    return rows


CHIP_HEAD = ["Gauge", "Level", "Percentile of own history", "History", "1-year range", "As of"]


def evidence_table(b, ids=None, include_fact=False, include_null=True):
    """One row per piece of evidence: the rule in plain words, its label, the effect and the sample behind it."""
    ev = b.get("evidence") or {}
    order = {"VALIDATED": 0, "PROVISIONAL": 1, "DESCRIPTIVE": 2, "NULL": 3, "FACT": 4}
    items = [(k, e) for k, e in ev.items() if isinstance(e, dict) and (ids is None or k in ids)
             and (include_fact or e.get("label") != "FACT") and (include_null or e.get("label") != "NULL")]
    items.sort(key=lambda kv: (order.get(lab_base(kv[1].get("label")), 9), kv[0]))
    rows = []
    for k, e in items:
        win = "%s" % format(int(e["n_eff"]), ",") if fin(e.get("n_eff")) else "n/a"
        epi = format(int(e["n_episodes"]), ",") if fin(e.get("n_episodes")) else "n/a"
        h = ev_halves(e)
        rows.append([esc(short_rule(e)) + (' <span class="note">Target: %s.</span>' % esc(clean_text(e.get("target"))) if e.get("target") else ""),
                     lab_chip(e.get("label")), esc(ev_val(e, e.get("diff"))), esc(ev_range(e)), esc(win), esc(epi),
                     esc(h or "n/a")])
    if not rows:
        return ""
    return K.table(["Rule tested"] + th_cells(["Result", "Effect", "95% range", "Windows", "Episodes", "Halves"]), rows,
                   caption=esc("Effect = the gap against a volatility-matched or ordinary day (percentage points of odds, or % of return; "
                               "a plain coefficient for betas and rank correlations). Windows = separate, non-overlapping periods "
                               "the rule could be judged on."))


def findings_html(b, limit=5, with_effect=True):
    ev = b.get("evidence") or {}
    out = []
    for f in (b.get("findings") or [])[:limit]:
        if not isinstance(f, dict):
            continue
        e = ev.get(f.get("evidence_id"))
        label = f.get("label") or (e or {}).get("label")
        title = keep_sentences(f.get("title")) or clean_text(f.get("title"))
        plain = keep_sentences(f.get("plain"))
        if not title or not plain:
            continue
        today = keep_sentences(f.get("today"))
        out.append("<h3>%s %s</h3><p>%s</p>" % (esc(title), lab_chip(label) if label else "", esc(plain)))
        bits = []
        eff = effect_line(e) if with_effect else ""
        if eff:
            bits.append("Evidence: " + eff)
        if today:
            bits.append("Today: " + (today if today.endswith(".") else today + "."))
        if f.get("live") is True:
            bits.append("The condition holds today.")
        elif f.get("live") is False:
            bits.append("The condition does not hold today.")
        if bits:
            out.append(note(esc(" ".join(bits))))
    return "".join(out)


_FRESH_MAP = [
    (re.compile(r"^(basetable|base rates)", re.I), "Rule tests (re-measured weekly)"),
    (re.compile(r"ohlcv\.parquet$"), "Daily stock and ETF price history"),
    (re.compile(r"commodities\.json"), "Commodity futures board snapshot"),
    (re.compile(r"crypto\.json"), "Crypto board snapshot"),
    (re.compile(r"^fx_series:(\w+)$"), None),
]


def fresh_name(inp):
    """A public name for a freshness input: TradingView symbols as they are, internal files and stores in plain words."""
    s_ = str(inp or "")
    for rx, label in _FRESH_MAP:
        m = rx.search(s_)
        if m:
            return label if label else "%s daily closes" % m.group(1)
    if re.search(r"\.(json|parquet|csv)\b|/", s_):
        return None
    return clean_text(s_)


def freshness_table(b, calendar=False):
    """calendar=True for the 24/7 crypto face, whose ages are counted in calendar days rather than business days."""
    unit = "day" if calendar else "business day"
    rows, seen = [], set()
    for r in b.get("freshness") or []:
        if not isinstance(r, dict):
            continue
        nm = fresh_name(r.get("input"))
        if not nm or (nm, r.get("as_of")) in seen:
            continue
        seen.add((nm, r.get("as_of")))
        rows.append([esc(nm), esc(dlong(r.get("as_of"))) if r.get("as_of") else "n/a",
                     esc(("%s %s%s" % (r["age"], unit, "" if r["age"] == 1 else "s")) if fin(r.get("age")) else "n/a"), esc("yes" if r.get("ok") else "late")])
    if not rows:
        return ""
    return K.table(th_cells(["Input", "Latest data", "Age", "On time"]), rows, caption=esc("Every input the face reads, and how old it is."))


# ═══════════════════════════════ shared builders ═══════════════════════════════
def evidence_page(feeds, face, *, core, h1, lede, cta_label, what, extra_faq=None):
    """The face's Evidence page: what was tested, what held up, what found nothing, and how old each input is."""
    b = feeds.block(face)
    mi = feeds.mi
    as_of = b.get("as_of") or mi.get("as_of")
    ev = b.get("evidence") or {}
    cnt = Counter(lab_base(e.get("label")) for e in ev.values() if isinstance(e, dict))
    n_tests = sum(v for k, v in cnt.items() if k != "FACT")
    bt = mi.get("basetable") or {}
    nulls = [k for k in (b.get("tested_null") or []) if k in ev] or [k for k, e in ev.items() if e.get("label") == "NULL"]
    val = sorted([(k, e) for k, e in ev.items() if e.get("label") == "VALIDATED"], key=lambda kv: -(kv[1].get("n_eff") or 0))
    sn = clean_text(mi.get("sample_note"))
    facts = ["As of %s, %s on the %s face: <b>%d</b> validated, <b>%d</b> provisional, <b>%d</b> descriptive and <b>%d</b> found no edge%s."
             % (esc(dlong(as_of)), esc(plural(n_tests, "rule was tested", "rules were tested")), esc(what),
                cnt["VALIDATED"], cnt["PROVISIONAL"], cnt["DESCRIPTIVE"], cnt["NULL"],
                (" (plus %d arithmetic facts)" % cnt["FACT"]) if cnt["FACT"] else "")]
    if bt.get("n_tests_bh"):
        lb = bt.get("labels") or {}
        facts.append("Across all four faces the false-discovery check covers <b>%d</b> tests: %d validated, %d provisional, %d descriptive "
                     "and %d with no edge."
                     % (bt["n_tests_bh"], lb.get("VALIDATED", 0), lb.get("PROVISIONAL", 0), lb.get("DESCRIPTIVE", 0), lb.get("NULL", 0)))
    if val:
        facts.append("%s on this face: %s." % (esc("Validated (%d)" % len(val)), esc(heads([e for k, e in val], 4))))
    prov = [e for k, e in ev.items() if e.get("label") == "PROVISIONAL"]
    if prov:
        facts.append("%s: %s." % (esc("Provisional (%d)" % len(prov)), esc(heads(prov, 4))))
    if nulls:
        facts.append("%s: %s." % (esc("No edge found (%d)" % len(nulls)), esc(heads([ev[k] for k in nulls]))))
    if sn:
        facts.append(esc(sn))
    held = evidence_table(b, include_null=False)
    secs = ([h2("tested", "Rules that held up or came close"), held] if held else [])
    fact_rows = [(k, e) for k, e in ev.items() if e.get("label") == "FACT"]
    if fact_rows:
        secs.append(h2("facts", "Arithmetic facts (no statistics)"))
        secs.append(ul([esc(short_rule(e, 320)) for k, e in fact_rows]))
    if nulls:
        rows = []
        for k in nulls:
            e = ev[k]
            rows.append([esc(short_rule(e, 200)), esc(ev_val(e, e.get("diff"))), esc(ev_range(e)),
                         esc(format(int(e["n_eff"]), ",") if fin(e.get("n_eff")) else "n/a")])
        secs.append(h2("null", "Tested, no edge"))
        secs.append(note("These rules were stated in advance and found nothing on this history; they stay on the record."))
        secs.append(K.table(["Rule tested"] + th_cells(["Effect", "95% range", "Windows"]), rows))
    fr = freshness_table(b, calendar=(face == "crypto"))
    if fr:
        secs.append(h2("freshness", "How old is each input?"))
        secs.append(fr)
    secs.append(h2("labels", "How to read the labels"))
    secs.append(ul(["<b>%s</b>: %s" % (esc(a), esc(t)) for a, t in LAB_MEAN]))
    secs.append(note("Method: each effect is the gap against a volatility-matched or ordinary day, with a 95% range from a circular "
                     "moving-block bootstrap (2,000 resamples, fixed seed). Prices and indicators are TradingView closes; "
                     "<a href=\"/about/\">how the numbers are made</a>; the cockpit's forecasting models are validated separately on the "
                     "<a href=\"/research/\">model research</a> page."))
    faq = [("How many %s rules were tested, and how many held up?" % what,
            "%d rules were tested on the %s face as of %s: %d validated, %d provisional, %d descriptive and %d found no edge." %
            (n_tests, what, dlong(as_of), cnt["VALIDATED"], cnt["PROVISIONAL"], cnt["DESCRIPTIVE"], cnt["NULL"])),
           ("What does validated mean here?",
            ("A rule is validated only when its 95%% range excludes zero, both halves of the history agree, it has at least 20 separate "
             "windows and 10 episodes, and it survives a false-discovery check (q at or below 0.10) across all %s tests. %s"
             % (bt.get("n_tests_bh") or "the macro", sn)).strip())]
    if extra_faq:
        faq.extend(extra_faq)
    desc = fit_desc("%d %s rules tested as of %s: %d validated, %d provisional, %d found no edge." %
                    (n_tests, what, dlong(as_of), cnt["VALIDATED"], cnt["PROVISIONAL"], cnt["NULL"]),
                    ("Each rule, its effect, 95% range and sample.", "Effects, ranges and samples."))
    return assemble(face, "evidence", core=core, h1=h1, lede=esc(lede), desc=desc, facts=facts, sections=secs, faq=faq, updated=as_of,
                    cta_label=cta_label)


# ═══════════════════════════════ FX ═══════════════════════════════
CCY_NAME = {
    "USD": "US dollar", "CAD": "Canadian dollar", "MXN": "Mexican peso", "BRL": "Brazilian real", "SGD": "Singapore dollar",
    "INR": "Indian rupee", "JPY": "Japanese yen", "CNY": "Chinese yuan (onshore)", "CNH": "Chinese yuan (offshore)",
    "HKD": "Hong Kong dollar", "KRW": "South Korean won", "TWD": "Taiwan dollar", "THB": "Thai baht", "MYR": "Malaysian ringgit",
    "IDR": "Indonesian rupiah", "PHP": "Philippine peso", "VND": "Vietnamese dong", "PKR": "Pakistani rupee",
    "AUD": "Australian dollar", "NZD": "New Zealand dollar", "EUR": "euro", "GBP": "British pound", "CHF": "Swiss franc",
    "SEK": "Swedish krona", "DKK": "Danish krone", "NOK": "Norwegian krone", "PLN": "Polish zloty"}
REGION_NAME = {"AMER": "Americas", "APAC": "Asia-Pacific", "EMEA": "Europe, Middle East and Africa"}
PEG = ("HKD", "DKK", "CNH")           # the board leaves the two pegs and the offshore twin of the yuan out of every average


def ccy(code):
    return CCY_NAME.get(code, code)


def _inv(pct):
    """The other side of a % change: USD/CAD +2.83% is CAD -2.75% against the dollar."""
    return (1.0 / (1.0 + pct / 100.0) - 1.0) * 100.0 if fin(pct) and pct > -99.99 else None


def _vs_usd(m, code, h):
    return (((m.get(code) or {}).get("USD") or {}).get("chg") or {}).get(h)


def _vs_board(m, codes, h):
    """{code: avg % change against the other currencies, n up, n} — fxVsBoard in macro_pages.js."""
    out = {}
    for base in codes:
        ch = []
        for q in codes:
            if q == base or q in PEG:
                continue
            c = (((m.get(base) or {}).get(q) or {}).get("chg") or {}).get(h)
            if fin(c):
                ch.append(c)
        if ch:
            out[base] = {"avg": math.fsum(ch) / len(ch), "up": sum(1 for c in ch if c > 0), "n": len(ch)}
    return out


def _rank(items, key, n=3, reverse=True):
    xs = [x for x in items if fin(key(x))]
    return sorted(xs, key=key, reverse=reverse)[:n]


def fx_summary(feeds):
    b = feeds.block("fx")
    mi = feeds.mi
    as_of = b.get("as_of") or mi.get("as_of")
    fxj = feeds.fx or {}
    pr = {r.get("pair"): r for r in fxj.get("rows") or [] if isinstance(r, dict)}
    v = b.get("verdict") or {}
    st = v.get("state") or {}
    cu = _rows_by_id(b, "fx_cushion")
    tr = _table(b, "fx_translation")
    hc = _rows_by_id(b, "fx_hedge_cost")
    cone = _rows_by_id(b, "fx_cone")
    sgd, inr = cu.get("fx_cushion_sgd"), cu.get("fx_cushion_inr")
    facts = []
    cushion = None
    if sgd and inr:
        cushion = ("%sIn the S&P 500's worst 10%% of months since 2004 (measured on SPY), the US dollar rose a median %s against the "
                   "Singapore dollar and %s against the Indian rupee, so a %s month for a US-dollar holding was %s in Singapore dollars (S$) and "
                   "%s in rupees (₹) (%s)."
                     % (("Read as of %s: <b>%s</b>. " % (esc(dlong(as_of)), esc(v["label"]))) if v.get("label") else "",
                        esc(Fr(sgd.get("fx_move"))), esc(Fr(inr.get("fx_move"))), esc(Fr(sgd.get("spy_month"))),
                        esc(Fr(sgd.get("spy_home"))), esc(Fr(inr.get("spy_home"))),
                        "validated: both halves of the history agree" if lab_base(sgd.get("label")) == "VALIDATED"
                        else esc(str(sgd.get("label") or "").lower())))
    dxy_level = None
    for r in (feeds.macro or {}).get("rows") or []:
        if r.get("symbol") == "DXY":
            dxy_level = r.get("last")
    if fin(st.get("dxy_1m")) or fin(st.get("dxy_3m")):
        facts.append("As of %s the dollar index (DXY, the US dollar against six major currencies)%s is %s over 1 month and %s over 3 months, at the "
                     "%s percentile of 3-month moves since 2003."
                     % (esc(dlong(as_of)), (" stands at %s and" % lvl(dxy_level)) if fin(dxy_level) else "", esc(Fr(st.get("dxy_1m"))),
                        esc(Fr(st.get("dxy_3m"))), esc(ordn(st.get("dxy_3m_pctl")))))
    p_sgd, p_inr, p_si = pr.get("USD/SGD"), pr.get("USD/INR"), pr.get("SGD/INR")
    if p_sgd and p_inr:
        facts.append("USD/SGD is %s Singapore dollars per US dollar (US dollar %s over 1 month, %s year to date) and USD/INR is %s rupees per US "
                     "dollar (%s over 1 month, %s year to date)%s."
                     % (fx_rate(p_sgd.get("last")), esc(P(p_sgd.get("chg1m"), 2)), esc(P(p_sgd.get("ytd"), 2)), fx_rate(p_inr.get("last")),
                        esc(P(p_inr.get("chg1m"), 2)), esc(P(p_inr.get("ytd"), 2)),
                        ("; SGD/INR is %s rupees per Singapore dollar (%s year to date)" % (fx_rate(p_si.get("last")), esc(P(p_si.get("ytd"), 2))))
                        if p_si else ""))
    if cushion:
        facts.append(cushion)
    fm = []
    for c in b.get("chips") or []:
        mm = re.match(r"^([A-Z]{3}) vs USD, 3-month move$", chip_name(c.get("label"))[0])
        if mm and fin(c.get("value")) and fin(c.get("pctl")):
            fm.append((abs(c["pctl"] - 50.0), mm.group(1), c))
    if fm:
        _, code, c = max(fm, key=lambda x: x[0])
        facts.append("The most unusual 3-month move against the US dollar is the %s's %s, at the %s percentile of 3-month moves since %s."
                     % (esc(ccy(code)), esc(chip_val(c)), esc(ordn(c.get("pctl"))), esc(str(c.get("hist_from") or "")[:4] or "2003")))
    if tr:
        rows = [r for r in tr["rows"] if fin(r.get("loc_ytd")) and fin(r.get("sgd_ytd")) and r.get("ccy") != "SGD"]
        top = rows[:2]
        if top:
            facts.append("Year to date, in S$ terms: %s. A market's S$ return is (1 + local return) × (1 + currency move) − 1, so the two legs "
                         "compound rather than add."
                         % esc("; ".join("%s %s (%s in local currency; currency leg %s)"
                                         % (str(r.get("market") or "").replace(" · ", " "), Fr(r["sgd_ytd"]), Fr(r["loc_ytd"]), Fr(r["fxeff_ytd"])) for r in top)))
        inr_row = next((r for r in tr["rows"] if r.get("ccy") == "INR"), None)
        if inr_row and fin(inr_row.get("be_ytd")):
            facts.append("India's Nifty 50 needs about %s more in rupees just to be flat in S$ this year (year to date it is %s in rupees and %s in S$)."
                         % (esc(Fr(inr_row["be_ytd"])), esc(Fr(inr_row["loc_ytd"])), esc(Fr(inr_row["sgd_ytd"]))))
    h_s, h_i = hc.get("sgd"), hc.get("inr")
    if h_s and fin(h_s.get("carry")):
        facts.append("Hedging US-dollar assets back to Singapore dollars with 3-month forwards %s about %s a year (US 3-month bill %s against %s in "
                     "Singapore, as of %s; roughly S$%s per S$100,000)%s."
                     % ("costs" if h_s["carry"] < 0 else "earns", esc(Fr(abs(h_s["carry"]), 1, sign=False)), esc(Fr(h_s.get("us3m"), 2, sign=False)),
                        esc(Fr(h_s.get("home3m"), 2, sign=False)), esc(dshort(h_s.get("as_of") or as_of)), format(abs(int(round(h_s.get("per_100k") or 0))), ","),
                        ("; hedging back to rupees %s about %s a year" % ("earns" if h_i["carry"] > 0 else "costs", esc(Fr(abs(h_i["carry"]), 1, sign=False))))
                        if h_i and fin(h_i.get("carry")) else ""))
    c_inr = cone.get("inr")
    if c_inr:
        facts.append("USD/INR's one-month ±2σ range (two standard deviations of 20-session realised volatility) is %s; since 2004 the next "
                     "month's move stayed inside it %s of the time, against 95.4%% for a normal curve."
                     % (esc(str(c_inr.get("r1m_2s"))), esc(Fr(c_inr.get("hold2s_1m"), 0, sign=False))))
    secs = []
    if tr:
        rows, cls = [], []
        for r in tr["rows"]:
            rows.append([esc(r.get("market")), esc(r.get("ccy")), fr_cell(r.get("loc_ytd")), fr_cell(r.get("sgd_ytd")), fr_cell(r.get("inr_ytd")),
                         fr_cell(r.get("fxeff_ytd")), esc(Fr(r.get("be_ytd"))), fr_cell(r.get("loc_12m")), fr_cell(r.get("sgd_12m")),
                         esc(dshort(r.get("as_of")))])
            cls.append("")
        secs += [h2("translation", "What currencies did to market returns"),
                 K.table(th_cells(["Market", "Currency", "Local YTD", "In S$ YTD", "In ₹ YTD", "Currency effect in S$", "Local YTD to be flat in S$",
                                   "Local 12M", "In S$ 12M", "As of"]), rows, cls_rows=cls, left_cols=2,
                         caption=esc("Arithmetic, not a forecast. Ranked by the size of the currency effect on a holder who counts in Singapore dollars. "
                                     "Each market is read at its own last final session."))]
    secs += [h2("moves", "Currency moves against the US dollar and where they rank in history"),
             K.table(CHIP_HEAD, chip_rows(b.get("chips"), fx_chip_name), left_cols=1,
                     caption=esc("3-month change against the US dollar (positive = the currency strengthened) and its percentile among all "
                                 "3-month moves in its own history."))]
    if cu:
        rows = [[esc(r.get("pair")), esc(r.get("span")), fr_cell(r.get("spy_month")), fr_cell(r.get("spy_home")), fr_cell(r.get("fx_move"), 2),
                 esc(r.get("hit_range") or "n/a"), fr_cell(r.get("diff"), 2), esc(r.get("ci") or "n/a"),
                 esc(str(r.get("n_eff")) if fin(r.get("n_eff")) else "n/a"), lab_chip(r.get("label"))] for r in cu.values()]
        secs += [h2("cushion", "The US-dollar cushion in the S&P 500's worst months"),
                 K.table(th_cells(["Pair", "Sample", "SPY worst-decile month", "Same, in home currency", "USD move (median)", "USD rose in",
                                   "Gap vs all months", "95% range of gap (pp)", "Windows", "Result"]), rows, left_cols=2,
                         caption=esc("Worst decile = the worst 10% of 21-session windows. The USD move is the median over the 21 possible start days "
                                     "of a monthly grid. A same-window fact, not a forecast."))]
    if hc:
        rows = [[esc(r.get("hedge")), esc(Fr(r.get("us3m"), 2, sign=False)), esc(Fr(r.get("home3m"), 2, sign=False)), fr_cell(r.get("carry"), 2),
                 esc(snum(r.get("per_100k"), 0)), esc(dshort(r.get("as_of")))] for r in hc.values()]
        secs += [h2("hedge", "What hedging US-dollar assets back home would cost"),
                 K.table(th_cells(["Hedge", "US 3M bill", "Home 3M bill", "Hedge carry per year", "Per 100,000 per year", "As of"]), rows, left_cols=1,
                         caption=esc("Covered-interest-parity approximation from 3-month government bill yields; bank forward spreads come on top. "
                                     "Per 100,000 is in the home currency (S$ or ₹)."))]
    if cone:
        rows = [[esc(r.get("pair")), esc(fx_rate(r.get("spot"))), esc(Fr(r.get("rv20"), 1, sign=False)), esc(r.get("r1m_1s")), esc(r.get("r1m_2s")),
                 esc(r.get("r3m_2s")), esc(Fr(r.get("hold2s_1m"), 1, sign=False)), lab_chip(r.get("label"))] for r in cone.values()]
        secs += [h2("ranges", "One- and three-month ranges from realised volatility"),
                 K.table(th_cells(["Pair", "Last", "Volatility, 20 days", "±1σ, 1 month", "±2σ, 1 month", "±2σ, 3 months",
                                   "Share of months that stayed inside ±2σ", "Result"]), rows, left_cols=1,
                         caption=esc("σ = 20-session realised volatility scaled to the horizon. A normal curve would hold 95.4% of moves inside ±2σ. "
                                     "A range, not a forecast of direction."))]
    fnd = findings_html(b)
    if fnd:
        secs += [h2("findings", "Findings and the evidence behind them"), fnd]
    secs.append(note("Sources: TradingView FX_IDC interbank composite daily closes, index closes and 3-month government bill yields. "
                     "Evidence and the rules that found no edge are on the <a href=\"%s\">Evidence page</a>." % fpath("fx", "evidence")))
    faq = []
    if sgd and inr:
        faq.append(("Does a stronger US dollar cushion falls in US stocks for investors in Singapore dollars or rupees?",
                    "Historically yes. In the S&P 500's worst 10%% of months since 2004 the US dollar rose a median %s against the Singapore "
                    "dollar (it rose in %s of those months, depending on the start day) and %s against the rupee, so a %s month in US dollars was "
                    "%s in S$ and %s in rupees. The same holds from 2016 on (%s vs S$ and %s vs rupees). It is a same-window fact, not a forecast."
                    % (Fr(sgd.get("fx_move")), sgd.get("hit_range"), Fr(inr.get("fx_move")), Fr(sgd.get("spy_month")), Fr(sgd.get("spy_home")),
                       Fr(inr.get("spy_home")), Fr((cu.get("fx_cushion_sgd_2016") or {}).get("fx_move")),
                       Fr((cu.get("fx_cushion_inr_2016") or {}).get("fx_move")))))
    if tr:
        rr = [r for r in tr["rows"] if fin(r.get("loc_ytd")) and fin(r.get("sgd_ytd")) and r.get("ccy") != "SGD"]
        if rr:
            faq.append(("How much do currency moves change returns on Asian stock markets?",
                        "Year to date as of %s: %s. A market's S$ return is (1 + local return) × (1 + currency move) − 1, so the local return and the "
                        "currency move compound." % (dlong(as_of), "; ".join("%s is %s in local currency and %s in S$ (currency effect %s)"
                                                                           % (str(r.get("market") or "").replace(" · ", " "), Fr(r["loc_ytd"]), Fr(r["sgd_ytd"]),
                                                                              Fr(r["fxeff_ytd"])) for r in rr[:4]))))
    if h_s and fin(h_s.get("carry")):
        faq.append(("What does it cost to hedge US-dollar assets back to Singapore dollars?",
                    "About %s a year as of %s: the US 3-month bill yields %s and Singapore's %s, so hedging %s that gap (roughly S$%s per S$100,000 "
                    "a year). Bank forward spreads come on top; this is an arithmetic approximation, not a quote."
                    % (Fr(abs(h_s["carry"]), 1, sign=False), dlong(h_s.get("as_of") or as_of), Fr(h_s.get("us3m"), 2, sign=False),
                       Fr(h_s.get("home3m"), 2, sign=False), "costs" if h_s["carry"] < 0 else "earns",
                       format(abs(int(round(h_s.get("per_100k") or 0))), ","))))
    if not faq:
        raise Skip("fx summary has no data for its FAQ")
    desc = fit_desc(("US dollar and currency moves as of %s: the dollar index %s over 1 month; USD/SGD %s, USD/INR %s." %
                     (dlong(as_of), Fr(st.get("dxy_1m")), fx_rate((p_sgd or {}).get("last")), fx_rate((p_inr or {}).get("last"))),
                     "US dollar and currency moves as of %s." % dlong(as_of)),
                    ("What currencies did to S$ and ₹ returns, the dollar cushion and hedge cost.", "Currency effect on returns and hedge cost."))
    return assemble("fx", "", core="Dollar Strength and Currency Effects on Returns",
                    h1="Dollar and currency moves: what they did to returns in S$ and ₹",
                    lede=esc("The US dollar index, the Singapore dollar and the rupee, what currency moves added to or took from Asian "
                             "stock-market returns this year, the dollar's behaviour when US stocks fall, and the cost of hedging."),
                    desc=desc, facts=facts, sections=secs, faq=faq, updated=as_of, cta_label="the FX summary",
                    secondary=[("Currency board", froute("fx", "board")), ("Pairs table", froute("fx", "pairs")), ("Evidence", froute("fx", "evidence"))])


def fx_chip_name(c, nm, d):
    m = re.match(r"^([A-Z]{3}) vs USD, 3-month move$", nm)
    if m:
        return "<b>%s</b> <span class=\"note\">%s</span>" % (esc(m.group(1)), esc(clean_text(d)))
    return esc(nm) + ((' <span class="note">%s</span>' % esc(clean_text(d))) if d else "")


def fx_board(feeds):
    fxj = feeds.fx or {}
    bd = fxj.get("board") or {}
    m, codes = bd.get("matrix"), bd.get("codes")
    if not m or not codes:
        raise Skip("fx.json has no board matrix")
    as_of = fxj.get("as_of")
    ytd_row = {r.get("subject"): r for r in fxj.get("rows") or [] if isinstance(r, dict) and r.get("num") == "USD"}
    others = [c for c in codes if c != "USD"]
    perf = {c: {h: _vs_usd(m, c, h) for h in ("1D", "1W", "1M", "3M", "6M", "12M")} for c in others}
    for c in others:
        perf[c]["YTD"] = _inv((ytd_row.get(c) or {}).get("ytd"))
    vsb = {h: _vs_board(m, codes, h) for h in ("1D", "1W", "1M", "3M", "12M")}
    nm = len(others)

    def top(h, n=3, reverse=True):
        return _rank(others, lambda c: perf[c][h], n, reverse)

    def lst(cs, h):
        return ", ".join("%s (%s)" % (c, P(perf[c][h])) for c in cs)

    facts = ["As of %s the board prices <b>%d</b> currencies against each other, every cross triangulated through the US dollar from TradingView "
             "interbank daily closes. The US dollar is higher against %d of the other %d currencies over 1 month, %d over 3 months and %d year to date."
             % (esc(dlong(as_of)), len(codes),
                sum(1 for c in others if fin(perf[c]["1M"]) and perf[c]["1M"] < 0), nm,
                sum(1 for c in others if fin(perf[c]["3M"]) and perf[c]["3M"] < 0),
                sum(1 for c in others if fin(perf[c]["YTD"]) and perf[c]["YTD"] < 0))]
    for h, lab in (("1M", "over 1 month"), ("3M", "over 3 months"), ("YTD", "year to date")):
        t, w = top(h), top(h, 3, False)
        if t and w:
            facts.append("Against the US dollar %s the strongest are %s and the weakest %s (positive = the currency strengthened)."
                         % (lab, esc(lst(t, h)), esc(lst(w, h))))
    sg, ir = perf.get("SGD"), perf.get("INR")
    if sg and ir:
        facts.append("The Singapore dollar is %s against the US dollar over 1 month, %s over 3 months and %s year to date; the Indian rupee is %s, "
                     "%s and %s." % (esc(P(sg["1M"], 2)), esc(P(sg["3M"], 2)), esc(P(sg["YTD"], 2)), esc(P(ir["1M"], 2)), esc(P(ir["3M"], 2)),
                                     esc(P(ir["YTD"], 2))))
    b1, b3 = vsb.get("1M") or {}, vsb.get("3M") or {}
    if b1:
        ranked = sorted(b1.items(), key=lambda kv: kv[1]["avg"], reverse=True)
        s3 = sorted(b3.items(), key=lambda kv: kv[1]["avg"], reverse=True) if b3 else []
        facts.append("Against the whole board (the average over the other currencies, with the HKD and DKK pegs and offshore CNH left out), the "
                     "strongest over 1 month is %s (%s, stronger than %d of %d) and the weakest %s (%s)%s."
                     % (esc(ranked[0][0]), esc(P(ranked[0][1]["avg"])), ranked[0][1]["up"], ranked[0][1]["n"], esc(ranked[-1][0]),
                        esc(P(ranked[-1][1]["avg"])),
                        ("; over 3 months %s (%s) and %s (%s)" % (esc(s3[0][0]), esc(P(s3[0][1]["avg"])), esc(s3[-1][0]), esc(P(s3[-1][1]["avg"]))))
                        if s3 else ""))
    maj = []
    for c in ("EUR", "GBP", "AUD", "NZD"):
        r = ((m.get(c) or {}).get("USD") or {}).get("rate")
        if fin(r):
            maj.append("%s/USD %s" % (c, fx_rate(r)))
    for c in ("JPY", "CAD", "CHF", "CNY", "INR", "SGD"):
        r = ((m.get("USD") or {}).get(c) or {}).get("rate")
        if fin(r):
            maj.append("USD/%s %s" % (c, fx_rate(r)))
    if maj:
        facts.append("Major rates: " + esc("; ".join(maj)) + ". EUR/USD, GBP/USD, AUD/USD and NZD/USD are US dollars per unit; USD/xxx is units of "
                                                              "the other currency per US dollar.")
    order = sorted(others, key=lambda c: perf[c]["1M"] if fin(perf[c]["1M"]) else -1e9, reverse=True)
    rows, cls = [], []
    for c in order:
        pf = perf[c]
        rows.append(["<b>%s</b> <span class=\"note\">%s</span>" % (esc(c), esc(ccy(c))),
                     esc(fx_rate(((m.get("USD") or {}).get(c) or {}).get("rate")))] + [chg_cell(pf[h], 2) for h in ("1D", "1W", "1M", "3M", "6M", "12M", "YTD")]
                    + [chg_cell((vsb["1M"].get(c) or {}).get("avg"), 2)])
        cls.append("subj" if c in ("SGD", "INR") else "")
    secs = [h2("board", "Every currency against the US dollar"),
            K.table(th_cells(["Currency", "Per US$1", "1D", "1W", "1M", "3M", "6M", "12M", "Year to date", "vs whole board, 1M"]), rows, cls_rows=cls,
                    caption=esc("Change in the currency's value against the US dollar; positive = the currency strengthened. Sorted by the 1-month "
                                "change. Singapore dollar and rupee highlighted."))]
    brows = []
    for c, d in sorted(vsb["1M"].items(), key=lambda kv: kv[1]["avg"], reverse=True):
        brows.append(["<b>%s</b> <span class=\"note\">%s</span>" % (esc(c), esc(ccy(c)))]
                     + [chg_cell((vsb[h].get(c) or {}).get("avg"), 2) for h in ("1D", "1W", "1M", "3M", "12M")]
                     + [esc("%d of %d" % (d["up"], d["n"]))])
    secs += [h2("vsboard", "Each currency against the whole board"),
             K.table(th_cells(["Currency", "1D", "1W", "1M", "3M", "12M", "Stronger than, 1M"]), brows,
                     cls_rows=["subj" if r[0].find(">SGD<") > 0 or r[0].find(">INR<") > 0 else "" for r in brows],
                     caption=esc("Equal-weighted average change against the other currencies on the board; the HKD and DKK pegs and offshore CNH "
                                 "are left out of every average. 'Stronger than' counts the currencies it gained against over 1 month."))]
    secs.append(note("Method: levels are TradingView FX_IDC daily closes (interbank composite, an indicative mid, not tradeable) for 27 currencies, filed under the FX session "
                     "each bar belongs to. Every cross is triangulated through the US dollar (A/B = B-per-USD divided by A-per-USD), so a cross may differ by a pip or two from a "
                     "directly quoted rate. The full board of 27 × 27 crosses, with 24-, 36-, 48- and 60-month changes, is in the cockpit."))
    t1 = top("1M")
    s_ = [("Which currencies are strongest against the US dollar over the past month?",
           "As of %s the strongest over 1 month are %s; the weakest are %s (positive = the currency strengthened)."
           % (dlong(as_of), lst(t1, "1M"), lst(top("1M", 3, False), "1M"))),
          ("How is the Singapore dollar doing against the US dollar?",
           "As of %s the Singapore dollar is %s against the US dollar over 1 month, %s over 3 months, %s over 12 months and %s year to date; "
           "USD/SGD is %s." % (dlong(as_of), P(sg["1M"], 2), P(sg["3M"], 2), P(sg["12M"], 2), P(sg["YTD"], 2),
                               fx_rate(((m.get("USD") or {}).get("SGD") or {}).get("rate")))) if sg else None,
          ("How are these currency changes measured?",
           "Rates are TradingView FX_IDC interbank composite daily closes (an indicative mid, not a tradeable price). Changes are counted in "
           "FX sessions, Monday to Friday: 1 week = 5, 1 month = 21, 3 months = 63 and 12 months = 252. Every cross is triangulated through the "
           "US dollar, so a cross may differ by a pip or two from a directly quoted rate.")]
    faq = [x for x in s_ if x]
    desc = fit_desc("%d currencies against the US dollar as of %s: %s %s over 3 months, the strongest." %
                    (nm, dlong(as_of), top("3M")[0] if top("3M") else "n/a", P(perf[top("3M")[0]]["3M"]) if top("3M") else "n/a"),
                    ("The Singapore dollar is %s over 1 month." % P(sg["1M"], 2) if sg else "", ""),
                    ("Daily to 12-month changes in one table.", "Daily to 12-month changes."))
    return assemble("fx", "board", core="Currency Performance Against the US Dollar", h1="Currency performance against the US dollar",
                    lede=esc("How 26 currencies moved against the US dollar over 1 day to 12 months and year to date, and which are strongest "
                             "and weakest against the whole board, from TradingView interbank closes."),
                    desc=desc, facts=facts, sections=secs, faq=faq, updated=as_of, cta_label="the currency board",
                    secondary=[("FX summary", froute("fx")), ("Pairs table", froute("fx", "pairs"))])


def fx_pairs(feeds):
    fxj = feeds.fx or {}
    rows = [r for r in fxj.get("rows") or [] if isinstance(r, dict) and r.get("num") == "USD"]
    if not rows:
        raise Skip("fx.json has no USD-first pair rows")
    as_of = fxj.get("as_of")
    n = len(rows)
    tr = Counter(r.get("trend") for r in rows)
    by1m = _rank(rows, lambda r: abs(r["chg1m"]) if fin(r.get("chg1m")) else None, 4)
    vol = _rank(rows, lambda r: r.get("rv20"), 3)
    calm = _rank(rows, lambda r: r.get("rv20"), 2, False)
    car = [r for r in rows if fin(r.get("carry"))]
    car_hi, car_lo = _rank(car, lambda r: r["carry"], 3), _rank(car, lambda r: r["carry"], 2, False)
    z2 = [r for r in rows if fin(r.get("z90")) and abs(r["z90"]) >= 2]
    facts = ["As of %s the table quotes <b>%d</b> pairs US-dollar-first (USD/CAD is Canadian dollars per US dollar), so a positive change means the "
             "US dollar strengthened. %d pairs show the dollar in an uptrend (rate above its 50-day average, which is above its 200-day), %d in a "
             "downtrend and %d mixed." % (esc(dlong(as_of)), n, tr.get("up", 0), tr.get("down", 0), tr.get("flat", 0))]
    if by1m:
        facts.append("Largest 1-month moves: " + esc(", ".join("%s %s" % (r["pair"], P(r["chg1m"], 2)) for r in by1m)) + ".")
    if vol:
        facts.append("Most volatile over the last 20 sessions (annualised): " + esc(", ".join("%s %s" % (r["pair"], P(r["rv20"], 1, False)) for r in vol))
                     + (". Calmest: " + esc(", ".join("%s %s" % (r["pair"], P(r["rv20"], 2, False)) for r in calm)) + " (pegged or tightly managed)." if calm else "."))
    if car_hi and car_lo:
        facts.append("The 2-year government-yield gap (US minus the other currency, %% a year) is widest in the dollar's favour against %s and widest "
                     "against it for %s."
                     % (esc(", ".join("%s %s" % (r["pair"].split("/")[1], snum(r["carry"], 2)) for r in car_hi)),
                        esc(", ".join("%s %s" % (r["pair"].split("/")[1], snum(r["carry"], 2)) for r in car_lo))))
    if z2:
        facts.append("%s more than 2 standard deviations from %s 90-session mean: %s." %
                     (esc(plural(len(z2), "pair sits", "pairs sit")), "its" if len(z2) == 1 else "their",
                      esc(", ".join("%s (%s)" % (r["pair"], snum(r["z90"], 2)) for r in z2[:6]))))
    secs = []
    head = th_cells(["Pair", "Last", "1D", "1M", "3M", "Year to date", "52-week position", "Volatility, 20d", "ATR %", "2-year yield gap", "Trend"])
    for reg in ("AMER", "APAC", "EMEA"):
        rr = [r for r in rows if r.get("region") == reg]
        if not rr:
            continue
        trs = []
        for r in rr:
            trs.append(["<b>%s</b> <span class=\"note\">%s</span>" % (esc(r["pair"]), esc(ccy(r.get("quote")))), esc(fx_rate(r.get("last"))), chg_cell(r.get("chg1d"), 2), chg_cell(r.get("chg1m"), 2),
                        chg_cell(r.get("chg3m"), 2), chg_cell(r.get("ytd"), 2),
                        esc(format(r["rng52w"], ".0f") if fin(r.get("rng52w")) else "n/a"),
                        esc(P(r.get("rv20"), 1, False)), esc(format(r["atr_pct"], ".2f") if fin(r.get("atr_pct")) else "n/a"),
                        esc(snum(r.get("carry"), 2) if fin(r.get("carry")) else "n/a"), esc(r.get("trend") or "n/a")])
        secs += [h2("r-" + reg.lower(), "US dollar against %s currencies" % REGION_NAME[reg]), K.table(head, trs, left_cols=1)]
    secs.append(h2("defs", "How to read the columns"))
    secs.append(ul([
        "<b>Pair</b>: USD/CAD is the number of Canadian dollars per 1 US dollar. A positive change means the dollar gained. For the euro, "
        "pound, Australian dollar and New Zealand dollar the market usually quotes the inverse (EUR/USD = 1 ÷ USD/EUR).",
        "<b>52-week position</b>: where the rate sits in its 52-week range (0 = at the low, 100 = at the high).",
        "<b>Volatility, 20d</b>: annualised realised volatility of the last 20 sessions, a measure of how jumpy the pair is.",
        "<b>ATR %</b>: the average true range (14 days) as a percentage of the price, the pair's typical daily movement.",
        "<b>2-year yield gap</b>: the US 2-year government yield minus the other currency's, in percentage points a year; it is the interest "
        "income or cost of holding the pair (blank where the other currency has no 2-year curve on TradingView).",
        "<b>Trend</b>: up when the rate is above its 50-day average and that is above its 200-day average, down when the mirror holds, flat "
        "otherwise. A description of where the rate sits, not a forecast."]))
    secs.append(note("The live table also quotes every currency against the Singapore dollar and the rupee, and adds the 1-month move in ATRs. "
                     "Data: TradingView FX_IDC daily closes; yields TVC 2-year government yields. Pairs flagged for stale yields: %s."
                     % (esc(", ".join(r["pair"] for r in rows if r.get("flag"))) or "none")))
    faq = [("Which currency pairs are the most volatile right now?",
            "Over the last 20 sessions, as of %s: %s (annualised realised volatility)." % (dlong(as_of), ", ".join("%s %s" % (r["pair"], P(r["rv20"], 1, False)) for r in vol))),
           ("What is the interest-rate gap between the US dollar and other currencies?",
            "Measured by 2-year government yields, the US yield exceeds the other currency's by the most for %s and falls short by the most for %s "
            "(percentage points a year, as of %s)." % (", ".join("%s %s" % (r["pair"].split("/")[1], snum(r["carry"], 2)) for r in car_hi),
                                                       ", ".join("%s %s" % (r["pair"].split("/")[1], snum(r["carry"], 2)) for r in car_lo), dlong(as_of)))
           if car_hi and car_lo else None,
           ("How do I read a pair such as USD/INR?",
            "USD/INR is the number of rupees per US dollar (%s on %s). A rise means the dollar strengthened and the rupee weakened; every pair in this "
            "table is quoted dollar-first." % (fx_rate(next((r["last"] for r in rows if r["pair"] == "USD/INR"), None)), dlong(as_of)))]
    faq = [x for x in faq if x]
    desc = fit_desc("%d currency pairs against the US dollar as of %s: rate, 1-month and year-to-date change, volatility, 2-year yield gap and trend." %
                    (n, dlong(as_of)), ("%d pairs show the dollar in an uptrend." % tr.get("up", 0), ""))
    return assemble("fx", "pairs", core="Currency Pairs: Momentum, Carry and Volatility",
                    h1="Currency pairs against the US dollar: momentum, interest-rate gap and volatility",
                    lede=esc("One row per currency pair, quoted US-dollar-first and grouped by region: the latest rate, changes, volatility, "
                             "the 2-year yield gap and the trend."),
                    desc=desc, facts=facts, sections=secs, faq=faq, updated=as_of, cta_label="the pairs table",
                    secondary=[("FX summary", froute("fx")), ("Currency board", froute("fx", "board"))])


def fx_evidence(feeds):
    return evidence_page(feeds, "fx", core="FX Signals Tested: Results and Null Findings",
                         h1="Which currency signals were tested, and which held up", cta_label="the FX evidence", what="FX",
                         lede="Every rule the FX face reads, written down before it was tested: the dollar cushion, currency translation, "
                              "range cones, positioning and strong-dollar rules, with the sample behind each.")


# ═══════════════════════════════ RISK GAUGES ═══════════════════════════════
def _chip(b, cid):
    for c in b.get("chips") or []:
        if isinstance(c, dict) and c.get("id") == cid:
            return c
    return None


def _cp(c, unit="", ref=None):
    """'18.4 (56th percentile since 1991)' for a chip; the date is added when it differs from ref (the page's date)."""
    if not c or not fin(c.get("value")):
        return None
    since = str(c.get("hist_from") or "")[:4]
    parts = []
    if fin(c.get("pctl")):
        parts.append("%s percentile%s" % (ordn(c["pctl"]), (" since " + since) if since else ""))
    if ref and c.get("as_of") and str(c["as_of"])[:10] != str(ref)[:10]:
        parts.append("as of " + dshort(c["as_of"]))
    return "%s%s%s" % (chip_val(c), unit, (" (" + "; ".join(parts) + ")") if parts else "")


def _flag_name(row):
    return str(row.get("flag") or "").split(":")[0].strip()


def _dip_sentence(ev, what, days):
    """'On days with 2 flags on, the S&P 500 fell 5% or more within 21 sessions 18.8% of the time, against …'"""
    if not isinstance(ev, dict) or ev.get("metric") != "rate_diff" or not fin(ev.get("hit")) or not fin(ev.get("diff")):
        return ""
    vm = fin(ev.get("base_raw")) and ev.get("base_raw") != ev.get("base")
    base = "%s on a volatility-matched day%s" % (ev_level(ev, ev.get("base")), (" and %s on all days" % ev_level(ev, ev.get("base_raw"))) if vm else "")
    return ("%s the S&P 500 fell 5%% or more within 21 sessions %s of the time, against %s (%s; 95%% range %s; %s%s)."
            % (days, ev_level(ev, ev["hit"]), base, ev_val(ev, ev["diff"]), ev_range(ev), LAB_WORD.get(lab_base(ev.get("label")), "").lower() or "descriptive",
               ", %d separate episodes" % ev["n_episodes"] if fin(ev.get("n_episodes")) else ""))


def gauges_summary(feeds, pm):
    b = feeds.block("gauges")
    mi = feeds.mi
    as_of = b.get("as_of") or mi.get("as_of")
    v = b.get("verdict") or {}
    ev = b.get("evidence") or {}
    ladder = _table(b, "flag_ladder")
    rows = ladder["rows"] if ladder else []
    byk = {r.get("key"): r for r in rows}
    count = v.get("count")
    on_names = [_flag_name(byk[k]).lower() for k in (v.get("flags_on") or []) if k in byk]
    facts = []
    if fin(count):
        txt = re.search(r"Count (up|down) from (\d+) yesterday( \([^)]*\))?", str(v.get("text") or ""))
        facts.append("As of the US close on %s, <b>%d of %d</b> US risk flags are on%s.%s%s"
                     % (esc(dlong(as_of)), count, len(rows) or 6, (" (%s)" % esc(", ".join(on_names))) if on_names else "",
                        (" The cockpit's read is <b>%s</b>." % esc(v["label"])) if v.get("label") else "",
                        (" The count is %s from %s yesterday%s." % (txt.group(1), txt.group(2), esc(txt.group(3) or ""))) if txt else ""))
    nt = v.get("nearest_trigger") or {}
    if nt.get("flag") in byk:
        r = byk[nt["flag"]]
        facts.append("Nearest to switching on: %s, %s." % (esc(_flag_name(r).lower()), esc(clean_text(r.get("distance") or nt.get("distance")))))
    terms = v.get("terms") or []
    cur = ev.get(terms[0]["id"]) if terms and terms[0].get("id") in ev else None
    s2 = _dip_sentence(cur, "", "After days with %s flags on," % count) if cur and fin(count) else ""
    if s2:
        facts.append(esc(s2))
    s3 = _dip_sentence(ev.get("g_risk3p_spx_dd21_vm"), "", "On days with 3 or more flags on,")
    if s3:
        facts.append(esc(s3))
    n63 = sum(1 for e in ev.values() if isinstance(e, dict) and e.get("horizon") == 63 and "63-session return" in str(e.get("target") or "")
              and e.get("label") == "NULL")
    if n63:
        facts.append("The flags speak to dip risk, not direction: %s on the S&P 500's 3-month return found no edge." % esc(plural(n63, "pre-stated rule")))
    cr = byk.get("credit")
    hy, ig = _chip(b, "hy_oas"), _chip(b, "ig_oas")
    if hy and cr:
        facts.append("Credit: the high-yield spread (option-adjusted spread, OAS: the extra yield junk bonds pay over Treasuries) is %s as of %s; its "
                     "21-session change of %s pt is %s the flag's %s pt trigger.%s"
                     % (esc(_cp(hy, " pt")), esc(dshort(hy.get("as_of"))), esc(snum(cr.get("value"), 2)), "above" if cr.get("on") else "below",
                        esc(snum(cr.get("trigger"), 2)), (" Investment-grade OAS is %s." % esc(_cp(ig, " pt"))) if ig else ""))
    vol = [x for x in (("VIX", _cp(_chip(b, "vix"), "", as_of)), ("VVIX", _cp(_chip(b, "vvix"), "", as_of)), ("MOVE", _cp(_chip(b, "move"), "", as_of))) if x[1]]
    if vol:
        facts.append("Volatility: " + esc("; ".join("%s %s" % (a, c) for a, c in vol))
                     + (". The VIX/VIX3M ratio (30-day over 3-month implied volatility; above 1 means inverted) is %s" % esc(_cp(_chip(b, "vix_vix3m"), "", as_of))
                        if _cp(_chip(b, "vix_vix3m")) else "") + ".")
    rt = [x for x in (("10y minus 2y Treasury", _cp(_chip(b, "t10y2y"), " pt", as_of)), ("10y minus 3m", _cp(_chip(b, "t10y3m"), " pt", as_of))) if x[1]]
    if rt:
        facts.append("Curve: " + esc("; ".join("%s %s" % (a, c) for a, c in rt)) + ".")
    br = [x for x in (("S5TH (share of S&P 500 stocks above their 200-day average)", _cp(_chip(b, "s5th"), "%", as_of)),
                      ("S5FI (above their 50-day)", _cp(_chip(b, "s5fi"), "%", as_of))) if x[1]]
    if br:
        facts.append("Breadth: " + esc("; ".join("%s %s" % (a, c) for a, c in br)) + ".")
    secs = []
    if rows:
        lr = []
        for r in rows:
            lr.append([esc(clean_text(r.get("flag"))), esc(lvl(r.get("value"))), esc(lvl(r.get("trigger"))),
                       ("<b>ON</b>" if r.get("on") else "off"), esc(clean_text(r.get("distance"))),
                       esc(format(r["typical_moves"], ".2f") if fin(r.get("typical_moves")) else "n/a")])
        names_ = {"CBOE:VIX3M": "VIX3M", "CBOE:VIX": "the VIX", "FRED:BAMLH0A0HYM2": "the high-yield spread", "TVC:US10Y": "the US 10-year yield",
                  "TVC:MOVE": "MOVE", "INDEX:S5TH": "S5TH", "TVC:SPX": "the S&P 500"}
        lag = ["%s (%s)" % (names_.get(r.get("input"), r.get("input")), dshort(r.get("as_of"))) for r in b.get("freshness") or []
               if isinstance(r, dict) and r.get("as_of") and str(r["as_of"])[:10] < str(as_of)[:10] and r.get("input") in names_]
        secs += [h2("flags", "The six US risk flags: where each stands"),
                 K.table(th_cells(["Flag", "Now", "Trigger", "On?", "Distance to trigger", "× a typical monthly move"]), lr, left_cols=1,
                         caption=esc((clean_text((ladder or {}).get("note")) or "Thresholds are round numbers fixed before measurement.")
                                     + ((" Inputs dated before the US close: %s." % "; ".join(lag)) if lag else "")))]
    vm = _table(b, "vol_matrix")
    if vm:
        vr, vcls = [], []
        for r in vm["rows"]:
            vr.append([esc(r.get("market")), esc(r.get("vol")), "yes" if r.get("today") else "", esc(Fr(r.get("all"), 1, False)), esc(Fr(r.get("b01"), 1, False)),
                       esc(Fr(r.get("b2"), 1, False)), esc(Fr(r.get("b3p"), 1, False)),
                       esc(format(int(r["n01"]), ",") if fin(r.get("n01")) else "n/a"), esc(format(int(r["n3p"]), ",") if fin(r.get("n3p")) else "n/a"),
                       esc(format(int(r["neff3p"]), ",") if fin(r.get("neff3p")) else "n/a")])
            vcls.append("subj" if r.get("today") else "")
        secs += [h2("odds", "Odds of a 5% dip within 21 sessions, by volatility third and flag count"),
                 K.table(th_cells(["Index", "Recent volatility", "Today", "All days", "0-1 flags", "2 flags", "3+ flags", "Days, 0-1 flags", "Days, 3+ flags",
                                   "Separate months, 3+"]), vr, cls_rows=vcls, left_cols=2,
                         caption=esc(clean_text(vm.get("note")) + " Odds shown are the share of days followed by a fall of 5% or more within 21 sessions."))]
    secs += [h2("levels", "Gauge levels against their own history"),
             K.table(CHIP_HEAD, chip_rows(b.get("chips")), left_cols=1,
                     caption=esc("Percentile = the share of the gauge's own history at or below today's level."))]
    fnd = findings_html(b)
    if fnd:
        secs += [h2("findings", "Findings and the evidence behind them"), fnd]
    secs.append(h2("terms", "Terms used on this page"))
    secs.append(ul([
        "<b>VIX</b>: the market's expected 30-day volatility of the S&P 500, implied by option prices. <b>VIX3M</b> is the 3-month version; "
        "a VIX/VIX3M ratio above 1 means short-term fear exceeds longer-term fear.",
        "<b>MOVE</b>: the same measure for US Treasury bonds. <b>VVIX</b>: the volatility of the VIX itself.",
        "<b>HY OAS / IG OAS</b>: the extra yield (option-adjusted spread) high-yield or investment-grade corporate bonds pay over Treasuries.",
        "<b>S5TH / S5FI</b>: the share of S&P 500 stocks trading above their 200-day or 50-day average.",
        "<b>Volatility-matched day</b>: a day whose past-month volatility sat in the same third of history, so a flag is not credited for "
        "what high volatility alone would do."]))
    secs.append(note("Sources: CBOE and TradingView closes, FRED credit spreads (published a day late and used one day late in the tests). "
                     "The rules that found no edge are on the <a href=\"%s\">Evidence page</a>; the instruments are on the <a href=\"%s\">Instruments page</a>."
                     % (fpath("gauges", "evidence"), fpath("gauges", "board"))))
    flist = "; ".join(clean_text(r.get("flag")) for r in rows)
    faq = []
    if fin(count) and rows:
        off = [_flag_name(r).lower() for r in rows if not r.get("on")]
        faq.append(("How many of the six US market risk flags are on right now?",
                    "As of the US close on %s, %d of %d flags are on (%s); off: %s. %s" % (
                        dlong(as_of), count, len(rows), ", ".join(on_names) or "none", ", ".join(off) or "none",
                        ("Nearest to switching on: %s, %s." % (_flag_name(byk[nt["flag"]]).lower(), clean_text(byk[nt["flag"]].get("distance"))))
                        if nt.get("flag") in byk else "")))
    if s3:
        faq.append(("Do market risk flags predict stock market falls?",
                    "They raise the odds of a dip but do not predict direction. " + s3.replace("On days with", "With") + " "
                    + (s2 + " " if s2 else "") + ("%s on 3-month returns found no edge." % plural(n63, "pre-stated rule") if n63 else "")))
    if flist:
        faq.append(("What are the six US risk flags?", "The flags are fixed round-number thresholds set before testing: %s." % flist))
    if not faq:
        raise Skip("gauges summary has no data for its FAQ")
    vix = _chip(b, "vix")
    desc = fit_desc(("Market risk gauges as of %s: %s of %s US risk flags on; VIX %s; high-yield spread %s pt." %
                     (dlong(as_of), count if fin(count) else "n/a", len(rows) or 6, chip_val(vix) if vix else "n/a", chip_val(hy) if hy else "n/a"),
                     "Market risk gauges as of %s: %s of 6 flags on." % (dlong(as_of), count if fin(count) else "n/a")),
                    ("Flag ladder, dip odds and gauge levels against history.", "Flags, dip odds and levels."))
    return assemble("gauges", "", core="Market Risk Gauges: Credit, Rates, Volatility", h1="Market risk gauges: credit, rates and volatility",
                    lede=esc("Six fixed-threshold US risk flags, what they have meant for the odds of a 5% dip in the S&P 500 and the Nifty, and "
                             "where volatility, credit spreads, yields and breadth stand against their own history."),
                    desc=desc, facts=facts, sections=secs, faq=faq, updated=as_of, cta_label="the risk gauges",
                    secondary=[("Instruments", froute("gauges", "board")), ("Evidence", froute("gauges", "evidence"))])


MACRO_GROUPS = [
    ("us", "US equity indices, ETFs and futures", ("Futures", "Index/ETF")),
    ("vol", "Volatility", ("Volatility",)),
    ("credit", "Credit and Treasury yields", ("Credit", "Rates")),
    ("ratio", "Regime ratios and breadth", ("Ratio", "Breadth")),
    ("xa", "Dollar, oil, gold and bitcoin", ("Commodity", "Crypto")),
    ("asia", "Asian markets: currencies and equity indices", ("Korea", "Taiwan", "Japan", "Hong Kong", "India")),
    ("india", "India: indices, sectors and ratios", ("India Index", "India Sector", "India Ratio")),
]


def _mrow(r):
    """One instrument row: name, last, changes (points for yields/volatility/breadth, % otherwise), 52-week position, trend, date."""
    pts = r.get("unit") == "pts"
    cls = r.get("cls")
    last = r.get("last")
    if cls == "Rates":
        lst = (format(last, ".3f") + "%") if fin(last) else "n/a"
    elif cls == "Ratio":
        lst = format(last, ".4f") if fin(last) else "n/a"
    else:
        lst = lvl(last)

    def ch(x):
        return chg_cell(x, 2, "pt") if pts else chg_cell(x, 2)
    return ["<b>%s</b> <span class=\"note\">%s</span>" % (esc(r.get("symbol")), esc(clean_text(r.get("label")))), esc(lst), ch(r.get("chg1d")), ch(r.get("chg5d")),
            ch(r.get("chg1m")), ch(r.get("chg3m")), ch(r.get("ytd")), esc(format(r["rng52w"], ".0f") if fin(r.get("rng52w")) else "n/a"),
            esc(r.get("trend") or "n/a"), esc(dshort(r.get("asof")))]


def gauges_board(feeds, pm):
    mj = feeds.macro or {}
    rows = [r for r in mj.get("rows") or [] if isinstance(r, dict)]
    if not rows:
        raise Skip("macro.json has no rows")
    as_of = mj.get("as_of")
    by = {r["symbol"]: r for r in rows}

    def nm(sym, label=None, lv=None):
        r = by.get(sym)
        if not r or not fin(r.get("last")):
            return None
        return "%s %s" % (label or r.get("label"), lv(r) if lv else lvl(r["last"]))

    def px(sym, label, dp_ch=2, ytd=False, unit="%"):
        r = by.get(sym)
        if not r or not fin(r.get("last")):
            return None
        s_ = "%s %s (%s on the day" % (label, lvl(r["last"]), P(r.get("chg1d"), dp_ch) if unit == "%" else snum(r.get("chg1d"), 2) + " points")
        if ytd:
            s_ += ", %s year to date" % P(r.get("ytd"), dp_ch)
        return s_ + ")"
    facts = []
    us = [x for x in (px("SPX", "the S&P 500", ytd=True), px("NDX", "the Nasdaq 100", ytd=True), px("RUT", "the Russell 2000", ytd=True),
                      px("DJI", "the Dow Jones", ytd=True)) if x]
    if us:
        es = by.get("ES")
        facts.append("As of %s: %s%s." % (esc(dlong(as_of)), esc("; ".join(us)),
                                          (". S&P 500 futures are at %s (%s, as of %s)" % (lvl(es["last"]), P(es.get("chg1d"), 2), dshort(es.get("asof"))))
                                          if es and fin(es.get("last")) else ""))
    vo = [x for x in (px("VIX", "the VIX", unit="pts"), px("VIX3M", "VIX3M", unit="pts"), px("VVIX", "VVIX", unit="pts"),
                      px("MOVE", "MOVE", unit="pts")) if x]
    if vo:
        facts.append("Volatility: " + esc("; ".join(vo)) + ".")
    ys = []
    for sym, lab in (("US13W", "13-week"), ("US02Y", "2-year"), ("US05Y", "5-year"), ("US10Y", "10-year"), ("US30Y", "30-year")):
        r = by.get(sym)
        if r and fin(r.get("last")):
            ys.append("%s %s%%" % (lab, format(r["last"], ".3f")))
    t10 = by.get("US10Y")
    if ys:
        facts.append("US Treasury yields: %s%s." % (esc(", ".join(ys)), (esc("; the 10-year is %s pt on the day and %s pt over 1 month" %
                                                                             (snum(t10.get("chg1d"), 2), snum(t10.get("chg1m"), 2))) if t10 else "")))
    cr = [x for x in (px("HYG", "the high-yield bond ETF (HYG)", ytd=True), px("LQD", "the investment-grade bond ETF (LQD)", ytd=True)) if x]
    if cr:
        facts.append("Credit: " + esc("; ".join(cr)) + ".")
    xa = []
    def when(r):
        return (", as of %s" % dshort(r.get("asof"))) if r.get("asof") and str(r["asof"])[:10] != str(as_of)[:10] else ""
    for sym, lab, pre in (("DXY", "the dollar index", ""), ("CL", "WTI crude", "$"), ("GOLD", "gold", "$"), ("BTC", "bitcoin", "$")):
        r = by.get(sym)
        if r and fin(r.get("last")):
            xa.append("%s %s%s (%s over 1 month, %s year to date%s)" % (lab, pre, lvl(r["last"]), P(r.get("chg1m"), 2), P(r.get("ytd"), 2), when(r)))
    if xa:
        facts.append("Dollar, oil, gold and bitcoin: " + esc("; ".join(xa)) + ".")
    asia = []
    for sym, lab in (("KS11", "KOSPI"), ("N225", "Nikkei 225"), ("TWII", "TAIEX"), ("HSI", "Hang Seng"), ("NIFTY", "Nifty 50")):
        r = by.get(sym)
        if r and fin(r.get("last")):
            asia.append("%s %s (%s year to date%s)" % (lab, lvl(r["last"]), P(r.get("ytd"), 1), when(r)))
    if asia:
        facts.append("Asian indices: " + esc("; ".join(asia)) + ".")
    rg = mj.get("regime") or {}
    if rg.get("label"):
        facts.append("The cockpit's regime strip reads <b>%s</b>: the S&P 500 ETF is %s its 200-day average, VIX %s, VIX/VIX3M %s, HYG/LQD z-score %s (distance from "
                     "its 90-day mean), semiconductors-to-Nasdaq ratio %s over 1 month." %
                     (esc(rg["label"]), "above" if rg.get("spy_above200") else "below", esc(lvl(rg.get("vix"))), esc(format(rg["vix_3m_ratio"], ".4f")
                                                                                                                      if fin(rg.get("vix_3m_ratio")) else "n/a"),
                      esc(snum(rg.get("hyg_lqd_z90"), 2)), esc(P(rg.get("sox_ndx_chg1m"), 2))))
    head = th_cells(["Instrument", "Last", "1D", "5D", "1M", "3M", "Year to date", "52-week position", "Trend", "As of"])
    secs = []
    for gid, title, cls_ in MACRO_GROUPS:
        gr = [r for r in rows if r.get("cls") in cls_]
        if not gr:
            continue
        secs += [h2("g-" + gid, title), K.table(head, [_mrow(r) for r in gr], left_cols=1)]
    secs.append(h2("defs", "How to read the board"))
    secs.append(ul([
        "<b>Changes</b>: percent for prices and indices; points for yields, volatility indexes and breadth. Continuous futures (ES, NQ, RTY, ZN, "
        "CL, gold) are measured roll-free, so a contract roll never prints as a move.",
        "<b>52-week position</b>: where the level sits in its 52-week range (0 = at the low, 100 = at the high). <b>Trend</b>: up when the price "
        "is above its 50-day average and that is above its 200-day, down for the mirror, flat otherwise: a description, not a forecast.",
        "<b>HYG/LQD</b> is duration-heavy (LQD carries about 8 years of rate sensitivity against HYG's 3), so the ratio rises when yields jump even "
        "if credit spreads do not move: read it as rates plus credit mixed.",
        "<b>S5FI</b> is the share of S&P 500 members above their 50-day average: under 30 is oversold, over 95 with the S&P 500's RSI above 70 is "
        "euphoria, and a reading of 50-60 is neither."]))
    n_stale = sum(1 for r in rows if r.get("stale"))
    secs.append(note("Source: TradingView. Latest session from the delayed scanner (yields and TVC indices real-time); each row's last 30 sessions are "
                     "re-read from settled daily bars every night and dated on the exchange's own trade date. A row whose newest close is behind its "
                     "exchange is flagged stale; %s." % ("none is flagged today" if not n_stale else "%d row(s) are flagged today" % n_stale)))
    spx, vix, t10r = by.get("SPX"), by.get("VIX"), by.get("US10Y")
    faq = []
    if vix:
        faq.append(("What is the VIX today?", "The VIX closed at %s on %s (%s points on the day, %s points over 1 month, at %s of its 52-week range). The VIX is the market's "
                    "expected 30-day volatility of the S&P 500, implied by option prices." % (lvl(vix["last"]), dlong(vix.get("asof") or as_of),
                                                                                              snum(vix.get("chg1d"), 2), snum(vix.get("chg1m"), 2),
                                                                                              format(vix["rng52w"], ".0f") + "%" if fin(vix.get("rng52w")) else "n/a")))
    if ys:
        faq.append(("What are US Treasury yields today?", "As of %s: %s. The 10-year moved %s pt on the day and %s pt over 1 month." %
                    (dlong(as_of), ", ".join(ys), snum((t10r or {}).get("chg1d"), 2), snum((t10r or {}).get("chg1m"), 2))))
    if spx:
        faq.append(("How are US and Asian stock indices doing this year?", "Year to date as of %s: the S&P 500 is %s, the Nasdaq 100 %s; %s." %
                    (dlong(as_of), P(spx.get("ytd"), 1), P((by.get("NDX") or {}).get("ytd"), 1),
                     "; ".join("%s %s" % (lab, P((by.get(sym) or {}).get("ytd"), 1)) for sym, lab in
                               (("KS11", "KOSPI"), ("N225", "Nikkei 225"), ("TWII", "TAIEX"), ("HSI", "Hang Seng"), ("NIFTY", "Nifty 50")) if by.get(sym)))))
    if not faq:
        raise Skip("gauges board has no data for its FAQ")
    desc = fit_desc("%d market instruments as of %s: S&P 500 %s, VIX %s, US 10-year yield %s%%." %
                    (len(rows), dlong(as_of), lvl((spx or {}).get("last")), lvl((vix or {}).get("last")), format((t10r or {}).get("last"), ".2f")
                     if t10r and fin(t10r.get("last")) else "n/a"), ("Indices, volatility, credit, yields, futures and Asian markets.", "Indices, volatility, yields, futures."))
    return assemble("gauges", "board", core="Market Instruments Board: Indices, VIX, Yields",
                    h1="Markets at a glance: indices, volatility, credit, Treasury yields and futures",
                    lede=esc("One board for the whole tape: US index futures and ETFs, the volatility complex, credit ETFs, Treasury yields, the "
                             "dollar, oil, gold and bitcoin, and the Asian markets, each with its changes and trend."),
                    desc=desc, facts=facts, sections=secs, faq=faq, updated=as_of, cta_label="the instruments board",
                    secondary=[("Risk gauges summary", froute("gauges")), ("Evidence", froute("gauges", "evidence"))])


def gauges_evidence(feeds, pm):
    return evidence_page(feeds, "gauges", core="Risk Flags Tested: Results and Null Findings",
                         h1="Which market risk signals were tested, and which held up", cta_label="the risk-gauge evidence", what="risk-gauge",
                         lede="Every rule the risk-gauge face reads: the six flags, credit and rate spikes, volatility curves and breadth, with the sample "
                              "behind each result and the rules that found nothing.")


# ═══════════════════════════════ COMMODITIES ═══════════════════════════════
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
CM_CHIPS = [("cl_1m", "WTI crude"), ("brn_1m", "Brent crude"), ("ng_1m", "natural gas"), ("hg_1m", "copper"), ("gc_1m", "gold")]


def _cmonth(t):
    """'Dec 2026' for a term-structure leg."""
    try:
        return "%s %d" % (MONTHS[int(t["month"]) - 1], int(t["year"]))
    except Exception:
        return str((t or {}).get("contract") or "n/a")


def _tick_link(text, pm):
    """Link the ticker in 'Freeport-McMoRan (FCX)' to its company page when the build made one."""
    m = re.match(r"^(.*)\(([A-Z][A-Z0-9.\-]{0,6})\)\s*$", text or "")
    if m and (pm or {}).get(m.group(2)):
        return '<a href="%s">%s</a> (%s)' % (esc(pm[m.group(2)]), esc(m.group(1).strip()), esc(m.group(2)))
    return esc(text)


def _tx_rows(b):
    t = _table(b, "cm_transmission")
    return list((t or {}).get("rows") or []), t


def commodities_summary(feeds, pm):
    b = feeds.block("commodities")
    mi = feeds.mi
    as_of = b.get("as_of") or mi.get("as_of")
    td = b.get("today") or {}
    ev = b.get("evidence") or {}
    rows, tx = _tx_rows(b)
    facts = []
    mv = []
    m1 = td.get("moves_1m") or {}
    for cid, nm_ in CM_CHIPS:
        c = _chip(b, cid)
        key = {"cl_1m": "CL", "brn_1m": "BRN", "ng_1m": "NG", "hg_1m": "HG", "gc_1m": "GC"}.get(cid)
        mvv = (m1.get(key) or {}).get("move")
        pc_ = (m1.get(key) or {}).get("pctl5y")
        if not fin(mvv) and c:
            mvv, pc_ = c.get("value"), c.get("pctl")
        if fin(mvv):
            mv.append("%s %s%s" % (nm_, Fr(mvv), (" (%s percentile of 5 years)" % ordn(pc_)) if fin(pc_) else ""))
    if mv:
        facts.append("One-month moves as of %s (roll-free for futures): %s. No validated equity signal comes from these moves by themselves; the betas below "
                     "describe co-movement, not a forecast." % (esc(dlong(as_of)), esc("; ".join(mv))))
    if fin(td.get("ovx")):
        band = (td["ovx_band_1m"] * td["wti"]) if fin(td.get("ovx_band_1m")) and fin(td.get("wti")) else None
        gvz = _chip(b, "gvz")
        facts.append("Oil implied volatility (OVX, CBOE's index of the volatility oil options price for the next month) is %s, at the %s percentile of 3 years; "
                     "it implies a one-month, one-standard-deviation range of ±%s%s.%s"
                     % (esc(format(td["ovx"], ".1f")), esc(ordn(td.get("ovx_pctl3y"))), esc(format(td["ovx_band_1m"] * 100, ".1f") + "%") if fin(td.get("ovx_band_1m")) else "n/a",
                        (", about ±$%s on WTI at $%s" % (format(band, ".1f"), format(td["wti"], ".2f"))) if band else "",
                        (" Gold's implied volatility (GVZ) is %s (%s percentile of 3 years)." % (esc(format(gvz["value"], ".1f")), esc(ordn(gvz.get("pctl")))))
                        if gvz and fin(gvz.get("value")) else ""))
    mat = [r for r in rows if r.get("material") and fin(r.get("implied")) and fin(r.get("actual"))][:4] or [r for r in rows if fin(r.get("implied"))][:3]
    if mat:
        facts.append("At measured same-week weights, this month's moves map to: %s. This is co-movement, not a forecast."
                     % esc("; ".join("%s %s implied against %s, %s actual (%s %s over the month)" % (
                         clean_text(r.get("exposure")), PPf(r["implied"]), clean_text(r.get("vs")), PPf(r["actual"]), r.get("driver"), Fr(r.get("driver_1m")))
                         for r in mat)))
    gdx = next((r for r in rows if "GDX" in str(r.get("exposure"))), None)
    if gdx:
        facts.append("Gold miners are a leveraged gold exposure: GDX has moved %s for every 1%% move in gold beyond what the S&P 500 explains (95%% range %s; "
                     "first and second halves of the history %s)." % (esc(format(gdx["beta"], ".2f")), esc(gdx.get("ci")), esc(gdx.get("halves"))))
    ru = ev.get("cm_tx_brn_usdinr")
    if ru and fin(ru.get("diff")):
        facts.append("Oil does not measurably move the rupee: the weekly beta of USD/INR to Brent since 2010 is %s (95%% range %s), which is indistinguishable from zero."
                     % (esc(ev_val(ru, ru["diff"])), esc(ev_range(ru))))
    bd = ev.get("cm_ovx_band")
    if bd and fin(bd.get("hit")) and fin(bd.get("base")):
        facts.append("Oil options have tended to price a bigger move than oil delivers (%s): WTI's next-month move stayed inside the one-standard-deviation range implied by "
                     "OVX %s of the time, against %s for a normal curve (%s separate months)."
                     % (esc(LAB_WORD.get(lab_base(bd.get("label")), "").lower()), esc(ev_level(bd, bd["hit"])), esc(ev_level(bd, bd["base"])),
                        esc(format(int(bd["n_eff"]), ",") if fin(bd.get("n_eff")) else "n/a")))
    secs = []
    if rows:
        tr = []
        for r in rows:
            tr.append([_tick_link(clean_text(r.get("exposure")), pm), esc(r.get("driver")), esc(Fr(r.get("driver_1m"))), esc(PPf(r.get("implied"))), esc(PPf(r.get("actual"))),
                       esc(PPf(r.get("gap"))), lab_chip(r.get("label"))])
        secs += [h2("map", "What this month's commodity moves map to"),
                 K.table(th_cells(["Exposure", "Driver", "Driver, 1 month", "Implied vs market", "Actual vs market", "Gap", "Result"]), tr, left_cols=2,
                         caption=esc(clean_text(tx.get("note")) or "Same-week co-movement, not a forecast."))]
    od = _table(b, "cm_ovx_dip_odds")
    if od:
        orows = []
        for r in od["rows"]:
            orows.append([esc(clean_text(r.get("target"))), esc(Fr(r.get("odds_high"), 1, False)), esc(Fr(r.get("odds_all"), 1, False)), esc(PPf(r.get("diff"))),
                          esc(r.get("ci") or "n/a"), esc(PPf(r.get("vm_diff")) if fin(r.get("vm_diff")) else "n/a"), esc(r.get("vm_ci") or "n/a"),
                          esc(str(r.get("episodes")) if fin(r.get("episodes")) else "n/a"), lab_chip(r.get("label"))])
        secs += [h2("ovx", "When oil volatility is high: odds of a 7% dip within a month"),
                 K.table(th_cells(["Target", "OVX high", "All days", "Gap", "95% range", "Gap vs volatility-matched day", "95% range (matched)", "Episodes", "Result"]),
                         orows, left_cols=1,
                         caption=esc("OVX high = at or above its 3-year 80th percentile; a dip = a close at least 7% below that day's close within 21 sessions. "
                                     "A volatility-matched day is one with the same recent realised volatility. " + keep_sentences(od.get("note"), 1)))]
    secs += [h2("levels", "Commodity moves and implied volatility against their own history"),
             K.table(CHIP_HEAD, chip_rows(b.get("chips")), left_cols=1, caption=esc("Percentile among the same measure over the past 3 or 5 years."))]
    fnd = findings_html(b)
    if fnd:
        secs += [h2("findings", "Findings and the evidence behind them"), fnd]
    secs.append(note("Sources: TradingView futures settles and CBOE volatility indexes. Betas are weekly (Friday to Friday) log returns regressed on the "
                     "commodity and the market. The futures are on the <a href=\"%s\">Futures board</a>, the betas on the <a href=\"%s\">Stock exposure page</a>, "
                     "the rules that found no edge on the <a href=\"%s\">Evidence page</a>."
                     % (fpath("commodities", "board"), fpath("commodities", "stocks"), fpath("commodities", "evidence"))))
    faq = []
    if rows:
        faq.append(("How do oil, gold and copper prices affect stocks?",
                    "Measured as same-week co-movement after the market (beta): %s. This month's commodity moves map to %s. These are descriptive betas, not forecasts."
                    % ("; ".join("%s %s per 1%% %s move (95%% range %s)" % (clean_text(r.get("exposure")), format(r["beta"], "+.2f"), r.get("driver"), r.get("ci")) for r in rows[:5]),
                       "; ".join("%s %s" % (clean_text(r.get("exposure")), PPf(r["implied"])) for r in mat[:3]))))
    if ru and fin(ru.get("diff")):
        om = ev.get("cm_oilm_usdinr") or {}
        faq.append(("Does a rise in oil prices weaken the Indian rupee?",
                    "Not measurably. The weekly beta of USD/INR to Brent since 2010 is %s (95%% range %s). After oil's biggest months USD/INR rose %s over the "
                    "next 63 sessions against %s on all days (gap %s, 95%% range %s)." % (
                        ev_val(ru, ru["diff"]), ev_range(ru), Fr(om.get("mean") if fin(om.get("mean")) else None, 1), Fr(om.get("base"), 1), Fr(om.get("diff"), 1),
                        ("%s to %s" % (Fr(om["ci"][0], 1), Fr(om["ci"][1], 1))) if isinstance(om.get("ci"), list) and len(om["ci"]) == 2 else "n/a")
                    if om else "Not measurably. The weekly beta of USD/INR to Brent since 2010 is %s (95%% range %s)." % (ev_val(ru, ru["diff"]), ev_range(ru))))
    if fin(td.get("ovx")):
        faq.append(("What is OVX and where is it now?",
                    "OVX is CBOE's index of the volatility oil options price for the next month. It is %s as of %s, at the %s percentile of the past 3 years, and "
                    "implies a one-month range of about ±%s%%." % (format(td["ovx"], ".1f"), dlong(as_of), ordn(td.get("ovx_pctl3y")),
                                                                   format(td["ovx_band_1m"] * 100, ".1f") if fin(td.get("ovx_band_1m")) else "n/a")))
    if not faq:
        raise Skip("commodities summary has no data for its FAQ")
    desc = fit_desc(("Commodity moves as of %s: WTI %s over a month, gold %s, copper %s; OVX %s." % (
        dlong(as_of), Fr(((td.get("moves_1m") or {}).get("CL") or {}).get("move")), Fr(((td.get("moves_1m") or {}).get("GC") or {}).get("move")),
        Fr(((td.get("moves_1m") or {}).get("HG") or {}).get("move")), format(td["ovx"], ".1f") if fin(td.get("ovx")) else "n/a"),
        "Commodity moves as of %s." % dlong(as_of)),
        ("Betas of gold miners, energy and metals stocks, oil volatility and dip odds.", "Stock betas, oil volatility and dip odds."))
    return assemble("commodities", "", core="Commodity Moves and Stocks That Follow Them", h1="Commodity prices and the stocks that move with them",
                    lede=esc("Where oil, gold, copper and natural gas stand against their own history, what this month's commodity moves map to in "
                             "stock-market terms, and how oil volatility has related to dips."),
                    desc=desc, facts=facts, sections=secs, faq=faq, updated=as_of, cta_label="the commodities summary",
                    secondary=[("Futures board", froute("commodities", "board")), ("Stock exposure", froute("commodities", "stocks")),
                               ("Evidence", froute("commodities", "evidence"))])


def commodities_board(feeds, pm):
    cj = feeds.cm or {}
    rows = [r for r in cj.get("rows") or [] if isinstance(r, dict)]
    if not rows:
        raise Skip("commodities.json has no rows")
    sess = cj.get("session_date") or cj.get("as_of")
    GRP = {"metals": "Metals", "energy": "Energy", "agriculture": "Agriculture"}
    px = lambda r: ("%s %s" % (pxf(r.get("price")), r.get("unit") or ""))      # noqa: E731
    facts = ["The board covers <b>%d</b> benchmark futures (metals, energy, agriculture) for the %s session; each price is the settle of the contract with the "
             "highest open interest, and every change is roll-free (a contract roll never prints as a move)." % (len(rows), esc(dlong(sess)))]
    star = [r for r in rows if r.get("root") in ("CL", "GC", "HG", "NG", "SI")]
    if star:
        facts.append(esc("; ".join("%s %s (%s on the day, %s over 1 month, %s year to date; %s contract)" % (
            r["label"], px(r), P(r.get("chg_1d"), 2), P(r.get("chg_1m"), 2), P(r.get("chg_ytd"), 2), _cmonth((r.get("term") or {}).get("front"))) for r in star)) + ".")
    up = _rank(rows, lambda r: r.get("chg_1m"), 3)
    dn = _rank(rows, lambda r: r.get("chg_1m"), 3, False)
    if up and dn:
        facts.append("Over 1 month the biggest gains are %s and the biggest falls %s." % (
            esc(", ".join("%s %s" % (r["label"], P(r["chg_1m"], 2)) for r in up)), esc(", ".join("%s %s" % (r["label"], P(r["chg_1m"], 2)) for r in dn))))
    yt = _rank(rows, lambda r: r.get("chg_ytd"), 2) + _rank(rows, lambda r: r.get("chg_ytd"), 2, False)
    if yt:
        facts.append("Year to date: " + esc(", ".join("%s %s" % (r["label"], P(r["chg_ytd"], 2)) for r in yt)) + ".")
    bk = [r for r in rows if (r.get("term") or {}).get("state") == "backwardation"]
    ct = [r for r in rows if (r.get("term") or {}).get("state") == "contango"]

    def leg(r):
        t = r["term"]
        return "%s %s%s" % (r["label"], P(t.get("basis_pct"), 2), " over 12 months" if t.get("spread_kind") == "12-month" else " to the next month")
    if bk or ct:
        facts.append("Term structure: <b>%d</b> of %d are in backwardation (the nearer contract costs more than the later one): %s; <b>%d</b> are in contango "
                     "(the later contract costs more): %s."
                     % (len(bk), len(rows), esc("; ".join(leg(r) for r in bk) or "none"), len(ct), esc("; ".join(leg(r) for r in ct) or "none")))
    cc = [c for c in cj.get("cross_check") or [] if isinstance(c, dict) and fin(c.get("divergence_pct"))]
    if cc:
        names = {r.get("root"): r.get("label") for r in rows}
        facts.append("Cross-check against TradingView reference prices (spot or CFD) on the same session: %s." % esc("; ".join(
            "%s %s, %s the %s gate" % (names.get(c.get("root"), c.get("root")), P(c["divergence_pct"], 2), "inside" if c.get("within_gate") else "outside",
                                       format(c.get("gate_pct"), ".1f") + "%") for c in cc)))
    secs = []
    prow = []
    for g in ("metals", "energy", "agriculture"):
        for r in [x for x in rows if x.get("group") == g]:
            prow.append([esc(GRP.get(g, g)), "<b>%s</b>" % esc(r["label"]), esc(_cmonth((r.get("term") or {}).get("front")) + " (" + str(r.get("contract") or "") + ")"),
                         esc(pxf(r.get("price"))), esc(r.get("unit") or ""), chg_cell(r.get("chg_1d"), 2), chg_cell(r.get("chg_1w"), 2), chg_cell(r.get("chg_1m"), 2),
                         chg_cell(r.get("chg_3m"), 2), chg_cell(r.get("chg_6m"), 2), chg_cell(r.get("chg_ytd"), 2),
                         esc(format(int(r["open_interest"]), ",") if fin(r.get("open_interest")) else "n/a")])
    secs += [h2("prices", "Benchmark futures: prices and changes"),
             K.table(th_cells(["Group", "Commodity", "Contract", "Settle", "Unit", "1D", "1W", "1M", "3M", "6M", "Year to date", "Open interest"]), prow, left_cols=3,
                     caption=esc("Settled daily close of the most-traded contract for the %s session. Metals and energy in US dollars; grains and softs in US cents." %
                                 dlong(sess)))]
    trow = []
    for g in ("metals", "energy", "agriculture"):
        for r in [x for x in rows if x.get("group") == g]:
            t = r.get("term") or {}
            fr_, cm_ = t.get("front") or {}, t.get("cmp") or {}
            trow.append(["<b>%s</b>" % esc(r["label"]), esc(_cmonth(fr_)), esc(pxf(fr_.get("close"))), esc(_cmonth(cm_)),
                         esc(pxf(cm_.get("close"))), chg_cell(t.get("basis_pct"), 2),
                         esc("12-month" if t.get("spread_kind") == "12-month" else "front to next"), esc(t.get("state") or "n/a"),
                         chg_cell(t.get("roll_yield_annualized_pct"), 1) + (" *" if t.get("roll_flag") else ""), esc(str(t.get("days_apart")) if fin(t.get("days_apart")) else "n/a")])
    secs += [h2("term", "Term structure: backwardation and contango"),
             K.table(th_cells(["Commodity", "Front month", "Front settle", "Compared with", "Settle", "Spread", "Spread kind", "Structure", "Roll yield, annualised", "Days apart"]),
                     trow, left_cols=1,
                     caption=esc("Spread = compared contract ÷ front contract − 1 (positive = contango). Seasonal markets (natural gas and the grains) are compared with the same "
                                 "month a year later. * Roll yield is annualised from a gap under 45 days or capped at ±50%, so read it as a rough size.")),
             h2("defs", "Terms used on this page"),
             ul(["<b>Backwardation</b>: the nearer futures contract costs more than the later one; <b>contango</b>: the later contract costs more.",
                 "<b>Roll yield</b>: the annualised gain or loss from holding the front contract and rolling it forward when the curve has this shape; "
                 "positive in backwardation.",
                 "<b>Open interest</b>: the number of contracts still open on the most-traded month.",
                 "<b>Roll-free change</b>: on the day a continuous series switches contract, the base is the new contract's own prior close, so a roll "
                 "never shows up as a price move."]),
             note("Source: TradingView futures (settlement used as the close). The board's price for each commodity is a single dated contract, so it can differ from "
                  "a spot or front-month quote; the cross-check lines above compare it with TradingView's spot references.")]
    wti = next((r for r in rows if r.get("root") == "CL"), None)
    gold = next((r for r in rows if r.get("root") == "GC"), None)
    faq = []
    if wti:
        faq.append(("What is the price of oil?", "WTI crude settled at $%s per barrel on %s (the %s contract), %s on the day, %s over 1 month and %s year to date. "
                    "The curve is in %s: the next month settled at $%s." % (
                        format(wti["price"], ",.2f"), dlong(sess), _cmonth(wti["term"]["front"]), P(wti.get("chg_1d"), 2), P(wti.get("chg_1m"), 2), P(wti.get("chg_ytd"), 2),
                        wti["term"].get("state"), format(wti["term"]["cmp"]["close"], ",.2f") if fin(((wti["term"].get("cmp") or {}).get("close"))) else "n/a")))
    if gold:
        faq.append(("What is the price of gold?", "Gold futures settled at $%s per troy ounce on %s (the %s contract), %s on the day, %s over 1 month and %s year to date; "
                    "the curve is in %s." % (format(gold["price"], ",.2f"), dlong(sess), _cmonth(gold["term"]["front"]), P(gold.get("chg_1d"), 2), P(gold.get("chg_1m"), 2),
                                             P(gold.get("chg_ytd"), 2), gold["term"].get("state"))))
    if bk or ct:
        faq.append(("Which commodities are in backwardation and which in contango?",
                    "As of %s: in backwardation, %s; in contango, %s." % (dlong(sess), "; ".join(leg(r) for r in bk) or "none", "; ".join(leg(r) for r in ct) or "none")))
    if not faq:
        raise Skip("commodities board has no data for its FAQ")
    desc = fit_desc("%d benchmark futures for %s: WTI crude $%s, gold $%s, %d in backwardation." % (
        len(rows), dlong(sess), format(wti["price"], ",.2f") if wti else "n/a", format(gold["price"], ",.2f") if gold else "n/a", len(bk)),
        ("Prices, changes, term structure and roll yield.", "Prices, term structure and roll yield."))
    return assemble("commodities", "board", core="Commodity Futures Prices and Term Structure", h1="Commodity futures: prices, term structure and roll yield",
                    lede=esc("Eleven benchmark futures across metals, energy and agriculture: the latest settle, changes from one day to year to date, and "
                             "whether each curve is in backwardation or contango."),
                    desc=desc, facts=facts, sections=secs, faq=faq, updated=sess, cta_label="the futures board",
                    secondary=[("Commodities summary", froute("commodities")), ("Stock exposure", froute("commodities", "stocks"))])


def commodities_stocks(feeds, pm):
    b = feeds.block("commodities")
    as_of = b.get("as_of") or feeds.mi.get("as_of")
    ev = b.get("evidence") or {}
    rows, tx = _tx_rows(b)
    if not rows:
        raise Skip("commodities block has no cm_transmission rows")
    facts = ["Beta after the market is the extra percentage a stock or basket moves for each 1%% move in a commodity in the same week, beyond what its own market "
             "explains. It is measured on weekly (Friday to Friday) returns, from 2010 or 2016 to %s, and a row is shown only when the 3-year and the full-history betas "
             "share a sign." % esc(dlong(as_of))]
    for r in sorted(rows, key=lambda x: -abs(x.get("beta") or 0))[:5]:
        facts.append("%s: %s per 1%% %s move after %s (95%% range %s; first and second halves %s; %s)." % (
            esc(clean_text(r.get("exposure"))), esc(format(r["beta"], "+.2f")), esc(r.get("driver")), esc(clean_text(r.get("vs"))), esc(r.get("ci")), esc(r.get("halves")),
            esc(LAB_WORD.get(lab_base(r.get("label")), "").lower() + (str(r.get("label") or "")[len(lab_base(r.get("label"))):]))))
    ru = ev.get("cm_tx_brn_usdinr")
    if ru and fin(ru.get("diff")):
        facts.append("Oil and the rupee: the weekly beta of USD/INR to Brent is %s (95%% range %s), indistinguishable from zero: oil spikes have not measurably "
                     "weakened the rupee on this history." % (esc(ev_val(ru, ru["diff"])), esc(ev_range(ru))))
    mj = []
    for r in rows:
        mj.append([_tick_link(clean_text(r.get("exposure")), pm), esc(r.get("driver")), esc(clean_text(r.get("vs"))), esc(format(r["beta"], "+.2f") if fin(r.get("beta")) else "n/a"),
                   esc(r.get("ci") or "n/a"), esc(r.get("halves") or "n/a"), esc(Fr(r.get("driver_1m"))), esc(PPf(r.get("implied"))), esc(PPf(r.get("actual"))),
                   lab_chip(r.get("label")), "yes" if r.get("material") else "no"])
    secs = [h2("betas", "Measured commodity betas by stock and basket"),
            K.table(th_cells(["Exposure", "Driver", "After", "Beta after market", "95% range", "Halves (first / second)", "Driver, 1M", "Implied", "Actual", "Result", "Material"]),
                    mj, left_cols=3,
                    caption=esc(clean_text(tx.get("note")) + " Material = the implied move is at least a quarter of the target's own typical swing.")),
            h2("defs", "How to read the columns"),
            ul(["<b>Beta after market</b>: percent a stock moves per 1% commodity move in the same week, beyond what its market explains. A beta of 1.71 for GDX against gold "
                "means a 1% gold move goes with about a 1.71% move in GDX over and above the S&P 500's.",
                "<b>Implied</b>: the beta multiplied by the commodity's move over the past month, in percentage points against the market. <b>Actual</b>: what the stock "
                "or basket did against its market over the same month. <b>Gap</b>: actual minus implied; whether a gap closes later has not been measured.",
                "<b>Halves</b>: the beta in the first and second half of the history; a real link keeps its sign in both."]),
            note("Baskets are today's members, so they carry survivorship. Source: TradingView daily bars; the oil-to-rupee test and every other rule are on the "
                 "<a href=\"%s\">Evidence page</a>." % fpath("commodities", "evidence"))]
    gdx = next((r for r in rows if "GDX" in str(r.get("exposure"))), None)
    ind = [r for r in rows if re.search(r"ONGC|OMC|Paints|Metal", str(r.get("exposure")))]
    faq = [("Which stocks move most with the gold price?",
            ("%s moves %s per 1%% gold move beyond the S&P 500 (95%% range %s). This month gold is %s, which maps to %s against the market; the miners actually did %s." % (
                clean_text(gdx.get("exposure")), format(gdx["beta"], "+.2f"), gdx.get("ci"), Fr(gdx.get("driver_1m")), PPf(gdx.get("implied")), PPf(gdx.get("actual"))))
            if gdx else "See the table for the stocks and baskets with a measured gold beta.")]
    if ind:
        faq.append(("Which Indian stocks move with oil prices?",
                    "After the Nifty, %s. These are same-week co-movements, not forecasts." % "; ".join(
                        "%s %s per 1%% %s move (95%% range %s)" % (clean_text(r.get("exposure")), format(r["beta"], "+.2f"), r.get("driver"), r.get("ci")) for r in ind)))
    faq.append(("What does beta after market mean?", "It is the extra percentage a stock moves for each 1% move in the commodity in the same week, after removing what its "
                "own market explains. It describes past co-movement; it does not forecast either the commodity or the stock."))
    top = sorted(rows, key=lambda x: -abs(x.get("beta") or 0))[0]
    desc = fit_desc("Stocks tied to commodities as of %s: %s %s per 1%% %s move, with 95%% ranges, halves and this month's implied vs actual moves." % (
        dlong(as_of), clean_text(top.get("exposure")).split(" (")[0], format(top["beta"], "+.2f"), top.get("driver").lower()),
        ("%d exposures measured." % len(rows), ""))
    return assemble("commodities", "stocks", core="Stocks Tied to Oil, Gold and Copper: Betas", h1="Which stocks move with oil, gold and copper",
                    lede=esc("Measured same-week commodity betas for gold miners, energy producers, copper miners and Indian oil-linked baskets, and what this month's "
                             "commodity moves imply for each."),
                    desc=desc, facts=facts, sections=secs, faq=faq, updated=as_of, cta_label="the stock exposure page",
                    secondary=[("Commodities summary", froute("commodities")), ("Futures board", froute("commodities", "board"))])


def commodities_evidence(feeds, pm):
    return evidence_page(feeds, "commodities", core="Commodity Tests: Results and Null Findings",
                         h1="Which commodity signals were tested, and which held up", cta_label="the commodities evidence", what="commodity",
                         lede="Every rule the commodity face reads: stock betas to oil, gold and copper, oil implied volatility and dips, curve, momentum and "
                              "positioning rules, with the sample behind each result.")


# ═══════════════════════════════ CRYPTO ═══════════════════════════════
def _coin(cj, sym):
    return next((r for r in (cj or {}).get("rows") or [] if isinstance(r, dict) and r.get("symbol") == sym), None)


def _utc(iso):
    s = str(iso or "")
    return ("%s %s UTC" % (dlong(s[:10]), s[11:16])) if len(s) >= 16 else dlong(s)


def _odds_text(g):
    """'87% of 31 vs 70% (VALIDATED)' → '87% of 31 vs 70% (validated)'."""
    m = re.match(r"^(.*)\((VALIDATED|PROVISIONAL|NULL|DESCRIPTIVE)\)\s*$", str(g or ""))
    if not m:
        return str(g or "")
    return m.group(1) + "(" + LAB_WORD[m.group(2)].lower() + ")"


def crypto_summary(feeds, pm):
    b = feeds.block("crypto")
    mi = feeds.mi
    as_of = b.get("as_of") or mi.get("as_of")
    cj = feeds.cr or {}
    ev = b.get("evidence") or {}
    btc = _coin(cj, "BTC")
    wk = b.get("weekend_gap") or {}
    facts = []
    c200 = _chip(b, "btc_vs_200d")
    bm = next((r for r in (feeds.macro or {}).get("rows") or [] if r.get("symbol") == "BTC"), None)
    if btc and fin(btc.get("price")):
        facts.append("Bitcoin trades at <b>%s</b> (%s over the UTC day, %s over 1 week, %s over 1 month, %s over 3 months, %s year to date) with a market value of "
                     "%s, as of %s."
                     % (esc("$" + format(btc["price"], ",.0f")), esc(P(btc.get("chg_1d"), 2)), esc(P(btc.get("chg_1w"), 2)), esc(P(btc.get("chg_1m"), 2)),
                        esc(P(btc.get("chg_3m"), 2)), esc(P(btc.get("chg_ytd"), 2)), esc(money(btc.get("cap_usd"))), esc(_utc(cj.get("fetched_at_utc")))))
    if bm and fin(bm.get("last")) and c200 and fin(c200.get("value")):
        facts.append("At the %s UTC close bitcoin was %s, %s its 200-day average (%s percentile since %s)."
                     % (esc(bm.get("asof")), esc("$" + format(bm["last"], ",.0f")), esc(chip_val(c200).lstrip("+") + (" above" if c200["value"] >= 0 else " below")).replace("-", ""),
                        esc(ordn(c200.get("pctl"))), esc(str(c200.get("hist_from") or "")[:4])))
    dm = cj.get("dominance") or {}
    if fin(cj.get("btc_dominance_pct")):
        facts.append("Bitcoin dominance (its share of the value of TradingView's top-125 coins) is %s%s%s."
                     % (esc(format(cj["btc_dominance_pct"], ".2f") + "%"),
                        (", %s pt over 1 month" % esc(snum(dm.get("btc_d_chg_1m_pts"), 2))) if fin(dm.get("btc_d_chg_1m_pts")) else "",
                        (" and %s on this board's top 150" % esc(format(cj["btc_dominance_board_pct"], ".2f") + "%")) if fin(cj.get("btc_dominance_board_pct")) else ""))
    comp = cj.get("composite") or {}
    if comp.get("n"):
        facts.append("The cap-weighted composite of the top %d coins (stablecoins, gold tokens and wrapped or staked copies left out) is worth %s: %s over 1 day, %s over 1 week, "
                     "%s over 1 month, %s over 3 months and %s year to date." % (
                         comp["n"], esc(money(comp.get("total_cap_usd"))), esc(P(comp.get("chg_1d"), 1)), esc(P(comp.get("chg_1w"), 1)), esc(P(comp.get("chg_1m"), 1)),
                         esc(P(comp.get("chg_3m"), 1)), esc(P(comp.get("chg_ytd"), 1))))
    t3, dv = _chip(b, "total3_1m"), _chip(b, "dvol")
    bits = []
    if t3 and fin(t3.get("value")):
        bits.append("TOTAL3 (the crypto market excluding bitcoin and ether) %s over 30 days (%s percentile since %s)" % (chip_val(t3), ordn(t3.get("pctl")), str(t3.get("hist_from"))[:4]))
    if dv and fin(dv.get("value")):
        bits.append("DVOL (Deribit's 30-day bitcoin implied volatility, the 'crypto VIX') is %s, the %s percentile since %s" % (format(dv["value"], ".1f"), ordn(dv.get("pctl")), str(dv.get("hist_from"))[:4]))
    if bits:
        facts.append(esc("; ".join(bits)) + ".")
    br = cj.get("breadth") or {}
    if fin(br.get("median_chg_1w")):
        facts.append("Breadth: the median coin is %s over 1 week; %s of coins are up over the week and %s over the month; %s beat bitcoin over the month."
                     % (esc(P(br["median_chg_1w"], 1)), esc(format(br.get("up_pct_1w"), ".0f") + "%"), esc(format(br.get("up_pct_1m"), ".0f") + "%"),
                        esc(format(br.get("beat_btc_pct_1m"), ".0f") + "%")))
    null_ids = [k for k, e in ev.items() if e.get("label") == "NULL" and "wknd" not in k and re.search(r"QQQ|IWM", str(e.get("target")))]
    nulls = [ev[k] for k in null_ids]
    fam = [(key, txt) for key, txt in (("below200", "bitcoin below its 200-day average"), ("crash", "a sharp bitcoin crash"), ("domup", "rising dominance while the market falls"),
                                       ("usdt", "stablecoin supply growth"),
                                       ("mvrv", "MVRV extremes, bitcoin's market value divided by the price paid when its coins last moved")) if any(key in k for k in null_ids)]
    if nulls:
        facts.append("No validated equity-timing signal: <b>%d</b> pre-registered crypto rules on QQQ and IWM%s found no edge." % (
            len(nulls), (" (" + esc(", ".join(t for _, t in fam)) + ")") if fam else ""))
    rows_ = _table(b, "cr_exposure")
    ex = (rows_ or {}).get("rows") or []
    rk = ev.get("cr_beta_rank_xs")
    if ex:
        facts.append("Stocks that move most with bitcoin (52-week weekly beta, bitcoin read through IBIT): %s%s." % (
            esc(", ".join("%s %s" % (r["ticker"], format(r["beta_btc"], ".2f")) for r in ex[:3])),
            (esc("; the order holds up month to month (rank correlation %s on average, 95%% range %s) but the exact beta is loose" %
                 (ev_val(rk, rk["diff"], False), ev_range(rk))) if rk and fin(rk.get("diff")) else "")))
    if wk:
        sg = ", ".join(wk.get("validated_sign") or [])
        facts.append("Weekend-gap monitor: <b>%s</b>. Bitcoin moved %s between the Friday %s and Sunday %s UTC closes (it arms at a 5%% move, which happened in %d of the last %d weekends).%s"
                     % ("armed" if wk.get("armed") else "not armed", esc(Fr(wk.get("btc_move"))), esc(dlong(wk.get("friday"))), esc(dlong(wk.get("sunday"))),
                        wk.get("armed_weekends_12m") or 0, wk.get("weekends_12m") or 0,
                        (" After armed weekends %s opened Monday on bitcoin's side more often than after quiet weekends (validated)." % esc(sg)) if sg else ""))
    secs = [h2("levels", "Bitcoin and the crypto market against their own history"),
            K.table(CHIP_HEAD, chip_rows(b.get("chips")), left_cols=1, caption=esc("Percentile among the same measure over its own history (bitcoin series from 2014, DVOL from 2021)."))]
    oc = wk.get("outcomes") or []
    if oc:
        secs += [h2("weekend", "Last weekend and Monday's open"),
                 K.table(th_cells(["Stock", "Monday open gap", "On bitcoin's side"]),
                         [[stock_link(o.get("ticker"), o.get("ticker"), pm), fr_cell(o.get("gap"), 1), "yes" if o.get("same_side") else "no"] for o in oc], left_cols=1,
                         caption=esc("Open gap = Monday's opening price against Friday's close. Bitcoin moved %s from Friday to Sunday (UTC closes at 20:00 New York time); "
                                     "the monitor arms at 5%%." % Fr(wk.get("btc_move"))))]
    fnd = findings_html(b)
    if fnd:
        secs += [h2("findings", "Findings and the evidence behind them"), fnd]
    secs.append(note("Sources: TradingView crypto scanner (a same-day snapshot, one row per coin), CRYPTOCAP dominance series, Deribit DVOL and US-listed ETF and stock closes. "
                     "The coins are on the <a href=\"%s\">Coins page</a>, the linked stocks on the <a href=\"%s\">Linked stocks page</a>, the rules that found no edge on the "
                     "<a href=\"%s\">Evidence page</a>." % (fpath("crypto", "board"), fpath("crypto", "stocks"), fpath("crypto", "evidence"))))
    faq = []
    if btc and fin(btc.get("price")):
        faq.append(("What is the bitcoin price and how dominant is bitcoin?",
                    "Bitcoin traded at $%s on %s (%s over 1 month, %s year to date) with a market value of %s. Its dominance, the share of the value of TradingView's top-125 coins, is "
                    "%s." % (format(btc["price"], ",.0f"), dlong(cj.get("as_of")), P(btc.get("chg_1m"), 1), P(btc.get("chg_ytd"), 1), money(btc.get("cap_usd")),
                             (format(cj["btc_dominance_pct"], ".2f") + "%") if fin(cj.get("btc_dominance_pct")) else "n/a")))
    if ex:
        faq.append(("Which stocks move most with bitcoin?",
                    "By 52-week weekly beta to bitcoin (read through IBIT): %s. A beta of %s means the stock has moved about %s%% for each 1%% move in bitcoin in the same week. "
                    "The order is stable from month to month but the exact beta is loose, and the figures are history, not a forecast." % (
                        ", ".join("%s %s" % (r["ticker"], format(r["beta_btc"], ".2f")) for r in ex[:5]), format(ex[0]["beta_btc"], ".2f"), format(ex[0]["beta_btc"], ".2f"))))
    if nulls:
        n0 = ev.get("cr_below200_qqq")
        ex_txt = ""
        if n0 and fin(n0.get("mean")) and fin(n0.get("base")):
            ex_txt = (": with bitcoin below its 200-day average, QQQ returned %s over the next 3 months against %s on all days (95%% range of the gap %s, %d separate windows)"
                      % (Fr(n0.get("mean")), Fr(n0.get("base")), ev_range(n0), n0.get("n_eff") or 0))
        faq.append(("Does bitcoin predict the stock market?",
                    "Not on this history. %d pre-registered crypto rules on QQQ and IWM found no edge%s." % (len(nulls), ex_txt)))
    if not faq:
        raise Skip("crypto summary has no data for its FAQ")
    desc = fit_desc(("Crypto market as of %s: bitcoin %s, dominance %s, composite %s over 1 month; DVOL %s." % (
        dlong(as_of), ("$" + format(btc["price"], ",.0f")) if btc else "n/a", (format(cj["btc_dominance_pct"], ".1f") + "%") if fin(cj.get("btc_dominance_pct")) else "n/a",
        P(comp.get("chg_1m"), 1), format(dv["value"], ".0f") if dv and fin(dv.get("value")) else "n/a"),
        "Crypto market as of %s." % dlong(as_of)),
        ("Stocks linked to bitcoin and the weekend-gap monitor.", "Linked stocks and weekend gaps."))
    return assemble("crypto", "", core="Bitcoin and Crypto Market: Key Levels Today", h1="Bitcoin and the crypto market today, and the stocks linked to it",
                    lede=esc("Bitcoin, its dominance, volatility and breadth of the coin market, the stocks that move with bitcoin, the Monday weekend-gap monitor, "
                             "and the evidence on whether crypto times equities."),
                    desc=desc, facts=facts, sections=secs, faq=faq, updated=as_of, cta_label="the crypto summary",
                    secondary=[("Coins", froute("crypto", "board")), ("Linked stocks", froute("crypto", "stocks")), ("Evidence", froute("crypto", "evidence"))])


def crypto_board(feeds, pm):
    cj = feeds.cr or {}
    rows = [r for r in cj.get("rows") or [] if isinstance(r, dict)]
    if not rows:
        raise Skip("crypto.json has no rows")
    as_of = cj.get("as_of")
    coins = sorted([r for r in rows if r.get("kind") == "coin"], key=lambda r: r.get("rank") or 9e9)
    top = coins[:30]
    comp, dm, br = cj.get("composite") or {}, cj.get("dominance") or {}, cj.get("breadth") or {}
    facts = ["As of the %s UTC snapshot the board lists the top %d coins by market value, one row per coin (a coin traded on many exchanges is one row); the "
             "TradingView universe has %s coins, %s of which clear a $1,000 minimum-activity floor that screens out dead feeds, with a total value of %s."
             % (esc(dlong(as_of)), len(rows), esc(format(int(cj.get("universe_coins") or 0), ",")), esc(format(int(cj.get("coins_cleared_floor") or 0), ",")),
                esc(money(cj.get("universe_cap_usd"))))]
    big = coins[:5]
    if big:
        facts.append("The largest by market value: %s." % esc("; ".join("%s (%s) %s, %s, %s over 1 month, %s year to date" % (
            r["coin"], r["symbol"], coin_price(r.get("price")), money(r.get("cap_usd")), P(r.get("chg_1m"), 1), P(r.get("chg_ytd"), 1)) for r in big)))
    pool = coins[:50]
    for key, lab in (("chg_1w", "1 week"), ("chg_1m", "1 month"), ("chg_ytd", "year to date")):
        up, dn = _rank(pool, lambda r, k=key: r.get(k), 3), _rank(pool, lambda r, k=key: r.get(k), 3, False)
        if up and dn:
            facts.append("Among the 50 largest coins over %s the best are %s and the weakest %s." % (
                esc(lab), esc(", ".join("%s %s" % (r["symbol"], P(r[key], 1)) for r in up)), esc(", ".join("%s %s" % (r["symbol"], P(r[key], 1)) for r in dn))))
    if comp.get("n"):
        facts.append("The cap-weighted composite of %d coins is worth %s (%s over 1 week, %s over 1 month, %s year to date); Bitcoin's dominance is %s (TradingView top 125). "
                     "The median coin is %s over 1 week and %s of coins are up over 1 week." % (
                         comp["n"], esc(money(comp.get("total_cap_usd"))), esc(P(comp.get("chg_1w"), 1)), esc(P(comp.get("chg_1m"), 1)), esc(P(comp.get("chg_ytd"), 1)),
                         esc(format(cj["btc_dominance_pct"], ".2f") + "%") if fin(cj.get("btc_dominance_pct")) else "n/a", esc(P(br.get("median_chg_1w"), 1)),
                         esc(format(br["up_pct_1w"], ".0f") + "%") if fin(br.get("up_pct_1w")) else "n/a"))
    trs = []
    for r in top:
        trs.append([esc(str(r.get("rank"))), "<b>%s</b>%s" % (esc(r["coin"]), "" if r["coin"] == r["symbol"] else " <span class=\"note\">%s</span>" % esc(r["symbol"])), esc(coin_price(r.get("price"))),
                    esc(money(r.get("cap_usd"))), chg_cell(r.get("chg_1d"), 1), chg_cell(r.get("chg_1w"), 1), chg_cell(r.get("chg_1m"), 1), chg_cell(r.get("chg_3m"), 1),
                    chg_cell(r.get("chg_ytd"), 1)])
    secs = [h2("coins", "The 30 largest coins by market value"),
            K.table(th_cells(["Rank", "Coin", "Price", "Market value", "1D", "1W", "1M", "3M", "Year to date"]), trs, left_cols=2,
                    caption=esc("Prices in US dollars from each coin's reference exchange; rank is among all %d rows including stablecoins. The 1D change covers %s hours of the UTC "
                                "day. Stablecoins, gold tokens and wrapped copies are listed below." % (len(rows), format(cj.get("chg_1d_window_hours") or 0, ".1f"))))]
    exc = (comp.get("excluded") or [])[:10]
    if exc:
        secs += [h2("excluded", "Left out of the composite"),
                 K.table(th_cells(["Coin", "Symbol", "Kind", "Market value"]), [[esc(x.get("coin")), esc(x.get("symbol")), esc(x.get("kind")), esc(money(x.get("cap_usd")))] for x in exc],
                         left_cols=3, caption=esc("%d coins worth %s are left out of the composite and the breadth figures: stablecoins, gold-backed tokens, wrapped or staked copies and "
                                                  "tokenized stocks (the 10 largest shown)." % (comp.get("excluded_n") or len(exc), money(comp.get("excluded_cap_usd")))))]
    secs.append(h2("defs", "Terms used on this page"))
    secs.append(ul(["<b>Market value</b>: price × coins in circulation, the scanner's own field, identical across the exchanges that list the coin.",
                    "<b>Dominance</b>: bitcoin's share of the value of TradingView's top-125 coins.",
                    "<b>Composite</b>: coins weighted by market value, so it is mostly bitcoin; the median coin and the share of coins up show what the typical coin did.",
                    "<b>Reference exchange</b>: each coin keeps one USD-quoted spot listing, the one with the highest turnover; perpetual futures and DEX pools are excluded."]))
    secs.append(note("Source: TradingView crypto scanner, a same-day snapshot taken %s; crypto trades 24/7, so the figures are not a market close." % esc(_utc(cj.get("fetched_at_utc")))))
    eth = _coin(cj, "ETH")
    btc = _coin(cj, "BTC")
    faq = [("What are the biggest cryptocurrencies by market value?",
            "As of %s: %s." % (dlong(as_of), "; ".join("%s (%s) %s" % (r["coin"], r["symbol"], money(r.get("cap_usd"))) for r in big))),
           ("What is bitcoin dominance?",
            "Bitcoin dominance is bitcoin's share of the combined value of the top coins. On TradingView's top-125 measure it is %s%s." % (
                (format(cj["btc_dominance_pct"], ".2f") + "%") if fin(cj.get("btc_dominance_pct")) else "n/a",
                (", %s pt over 1 month" % snum(dm.get("btc_d_chg_1m_pts"), 2)) if fin(dm.get("btc_d_chg_1m_pts")) else "")),
           ("How is the crypto composite calculated?",
            "It weights the top %d coins by market value after leaving out %d stablecoins, gold-backed tokens, wrapped or staked copies and tokenized stocks (%s). "
            "As of %s it is %s over 1 week and %s year to date." % (comp.get("n") or 0, comp.get("excluded_n") or 0, money(comp.get("excluded_cap_usd")), dlong(as_of),
                                                                   P(comp.get("chg_1w"), 1), P(comp.get("chg_ytd"), 1)))]
    desc = fit_desc("Top crypto coins as of %s: bitcoin %s (%s), ether %s; composite %s over 1 week, dominance %s." % (
        dlong(as_of), coin_price((btc or {}).get("price")), money((btc or {}).get("cap_usd")), coin_price((eth or {}).get("price")), P(comp.get("chg_1w"), 1),
        (format(cj["btc_dominance_pct"], ".1f") + "%") if fin(cj.get("btc_dominance_pct")) else "n/a"), ("Price, market value and 1D to YTD changes for 30 coins.", "30 coins, 1D to YTD."))
    return assemble("crypto", "board", core="Top Crypto Coins by Market Value: Prices, Moves", h1="Top crypto coins by market value: price, performance and dominance",
                    lede=esc("The 30 largest coins by market value with price and changes from one day to year to date, the cap-weighted composite, breadth, and bitcoin dominance."),
                    desc=desc, facts=facts, sections=secs, faq=faq, updated=as_of, cta_label="the coins page",
                    secondary=[("Crypto summary", froute("crypto")), ("Linked stocks", froute("crypto", "stocks"))])


def crypto_stocks(feeds, pm):
    b = feeds.block("crypto")
    as_of = b.get("as_of") or feeds.mi.get("as_of")
    ev = b.get("evidence") or {}
    t = _table(b, "cr_exposure")
    ex = (t or {}).get("rows") or []
    if not ex:
        raise Skip("crypto block has no cr_exposure rows")
    wk = b.get("weekend_gap") or {}
    rk = ev.get("cr_beta_rank_xs")
    lm = None
    for f_ in b.get("findings") or []:
        lm = lm or re.search(r"typically ([0-9.]+) away", str((f_ or {}).get("plain") or ""))
    loose = (" The exact beta is loose: next month's beta was typically about %s away." % lm.group(1)) if lm else " The exact beta is loose."
    btcled = [r["ticker"] for r in ex if r.get("regime") == "BTC-led"]
    qqqled = [r["ticker"] for r in ex if r.get("regime") == "QQQ-led"]
    facts = ["Ranked by weekly beta to bitcoin over the 52 weeks to %s (bitcoin is read through IBIT, the iShares bitcoin ETF, so both are priced at the US close): %s move "
             "most per 1%% move in bitcoin." % (esc(dlong(as_of)), esc(", ".join("%s %s" % (r["ticker"], format(r["beta_btc"], ".2f")) for r in ex[:5])))]
    if ex and fin(ex[0].get("if_btc_m10")):
        facts.append("Example: a 10%% bitcoin drop implies about %s for %s (beta × −10%%; illustrative, not a forecast)." % (esc(Fr(ex[0]["if_btc_m10"], 0)), esc(ex[0]["ticker"])))
    if btcled:
        facts.append("Regime: <b>BTC-led</b> names move more with bitcoin than with the Nasdaq-100 ETF QQQ (weekly correlation at least 0.10 higher): %s. <b>QQQ-led</b> names carry "
                     "more tech-market than bitcoin movement: %s." % (esc(", ".join(btcled)), esc(", ".join(qqqled) or "none")))
    if rk and fin(rk.get("diff")):
        facts.append("The order holds up: at %s month-ends since 2022 the trailing ranking matched the next month's with a rank correlation (Spearman; 1 = identical order, 0 = unrelated) "
                     "of %s on average (95%% range %s), positive at %s of them.%s"
                     % (esc(str(int(rk["n_eff"])) if fin(rk.get("n_eff")) else "n/a"), esc(ev_val(rk, rk["diff"], False)), esc(ev_range(rk)),
                        esc(Fr(rk.get("hit"), 0, False)) if fin(rk.get("hit")) else "n/a", esc(loose)))
    odds = [r for r in ex if r.get("gap_odds")]
    if odds:
        facts.append("Weekend-gap odds: after weekends when bitcoin moved 5%% or more between its Friday and Sunday UTC closes, the share of Mondays on which the stock opened on bitcoin's "
                     "side, against quiet weekends: %s." % esc("; ".join("%s %s" % (r["ticker"], _odds_text(r["gap_odds"])) for r in odds)))
    gz = ev.get("cr_wknd_gapsize_mara")
    secs = []
    trs = []
    for r in ex:
        trs.append([esc(str(r.get("rank"))), "<b>%s</b>" % stock_link(r["ticker"], r["ticker"], pm), esc(r.get("group") or "n/a"), esc(r.get("regime") or "n/a"),
                    esc(format(r["beta_btc"], ".2f")), esc(format(r["beta_qqq"], ".2f") if fin(r.get("beta_qqq")) else "n/a"),
                    esc(format(r["corr_btc"], ".2f") if fin(r.get("corr_btc")) else "n/a"), esc(format(r["corr_qqq"], ".2f") if fin(r.get("corr_qqq")) else "n/a"),
                    fr_cell(r.get("r21"), 1), fr_cell(r.get("if_btc_m10"), 1), esc(_odds_text(r.get("gap_odds")) or "")])
    secs += [h2("betas", "Crypto-linked stocks ranked by bitcoin beta"),
             K.table(th_cells(["Rank", "Stock", "Type", "Regime", "Beta to bitcoin", "Beta to QQQ", "Correlation, bitcoin", "Correlation, QQQ", "1M", "If bitcoin −10%",
                               "Weekend-gap odds"]), trs, left_cols=4,
                     caption=esc("Weekly returns over the 52 weeks to %s; the bitcoin leg is IBIT, priced at the US close, so there is no time-zone offset. Crypto-era history only "
                                 "(earlier years excluded). 'If bitcoin −10%%' is beta × −10%%, illustrative, not a forecast." % dlong(as_of)))]
    secs += [h2("weekend", "The Monday weekend-gap monitor"),
             ul([esc("Armed when bitcoin moves 5% or more between its Friday and Sunday UTC closes (20:00 New York time each day), that is before the US reopens. The open gap is Monday's "
                     "opening price against Friday's close."),
                 esc("Now: %s. Bitcoin moved %s (Friday %s to Sunday %s)." % ("armed" if wk.get("armed") else "not armed", Fr(wk.get("btc_move")), dlong(wk.get("friday")),
                                                                         dlong(wk.get("sunday")))),
                 esc("Validated on the sign of the gap: %s. Validated on the size of the gap: %s." % (", ".join(wk.get("validated_sign") or []) or "none",
                                                                                                  ", ".join(wk.get("validated_size") or []) or "none")),
                 esc(("Size: after armed weekends MARA's average absolute open gap was %s against %s after a quiet weekend (95%% range of the difference %s, %d armed weekends)."
                      % (ev_level(gz, gz["mean"]), ev_level(gz, gz["base"]), ev_range(gz), gz.get("n_eff") or 0)) if gz and fin(gz.get("mean")) and fin(gz.get("base")) else "")]),
             h2("defs", "How to read the columns"),
             ul(["<b>Beta to bitcoin</b>: the stock's average weekly move per 1% weekly move in bitcoin over the last 52 weeks. <b>Correlation</b>: how closely the weekly moves line up (1 = perfectly).",
                 "<b>Regime</b>: BTC-led when the stock moves more with bitcoin than with QQQ (weekly correlation at least 0.10 higher), QQQ-led for the reverse, mixed otherwise.",
                 "<b>Type</b>: treasury (holds bitcoin on its balance sheet), exchange, miner, broker, stablecoin issuer or payments."]),
             note("Crypto-era history only (earlier years excluded). Source: TradingView daily bars for the stocks and IBIT. Descriptive history, not a forecast; the "
                  "<a href=\"%s\">Evidence page</a> lists the test behind each label." % fpath("crypto", "evidence"))]
    faq = [("Which stocks move most with bitcoin?", "By weekly beta to bitcoin over 52 weeks to %s: %s." % (
        dlong(as_of), ", ".join("%s %s (%s)" % (r["ticker"], format(r["beta_btc"], ".2f"), r.get("group")) for r in ex[:6]))),
           ("What does a bitcoin beta of %s mean?" % format(ex[0]["beta_btc"], ".2f"),
            "It means the stock has moved about %s%% in the same week for each 1%% move in bitcoin, on average over the last 52 weeks (%s's beta today). It is a description of past "
            "co-movement%s, so it is not a forecast." % (format(ex[0]["beta_btc"], ".2f"), ex[0]["ticker"],
                                                         (", and a loose one: next month's beta was typically about %s away from the last one" % lm.group(1)) if lm else ""))]
    if odds:
        faq.append(("Do crypto stocks open in line with bitcoin's weekend move?", "After weekends when bitcoin moved 5%% or more, %s. The validated names for the sign of the gap are %s." % (
            "; ".join("%s opened on bitcoin's side %s" % (r["ticker"], _odds_text(r["gap_odds"])) for r in odds[:5]), ", ".join(wk.get("validated_sign") or []) or "none")))
    desc = fit_desc("Stocks linked to bitcoin as of %s: %s %s, %s %s, %s %s per 1%% bitcoin move." % (
        dlong(as_of), ex[0]["ticker"], format(ex[0]["beta_btc"], ".2f"), ex[1]["ticker"] if len(ex) > 1 else "", format(ex[1]["beta_btc"], ".2f") if len(ex) > 1 else "",
        ex[2]["ticker"] if len(ex) > 2 else "", format(ex[2]["beta_btc"], ".2f") if len(ex) > 2 else ""),
        ("%d crypto-linked stocks ranked by beta, with weekend-gap odds." % len(ex), "%d stocks ranked by beta." % len(ex)))
    return assemble("crypto", "stocks", core="Stocks That Move With Bitcoin: Beta Ranking", h1="Which stocks move with bitcoin, ranked by beta",
                    lede=esc("Miners, exchanges, treasury companies and brokers ranked by how much they have moved per 1% move in bitcoin, whether each trades more like bitcoin or like the "
                             "Nasdaq, and what happens at Monday's open after big bitcoin weekends."),
                    desc=desc, facts=facts, sections=secs, faq=faq, updated=as_of, cta_label="the linked stocks page",
                    secondary=[("Crypto summary", froute("crypto")), ("Coins", froute("crypto", "board"))])


def crypto_evidence(feeds, pm):
    return evidence_page(feeds, "crypto", core="Crypto Signals Tested: Results, Null Findings",
                         h1="Which crypto signals were tested, and which held up", cta_label="the crypto evidence", what="crypto",
                         lede="Every rule the crypto face reads: bitcoin below its 200-day average, crashes, dominance, stablecoin supply and MVRV against QQQ and IWM, the "
                              "bitcoin-beta ranking, DVOL and the weekend-gap monitor, with the sample behind each.")


# ═══════════════════════════════ BONDS ═══════════════════════════════
MB_THIN = "Japan, China, Korea, India, Taiwan, Singapore, Australia and Canada"
MIN_FAM = 10          # a market with fewer bond families is shown but never ranked: its spread is a handful of issuers


def mname(region):
    return {"UK": "United Kingdom", "Korea": "South Korea"}.get(region, region)


def gap_text(g):
    if not fin(g):
        return "n/a"
    if g == 0:
        return "0"
    return "%s %s" % (format(abs(g), "g"), "harsher" if g > 0 else "kinder")


def bonds_page(feeds, pm):
    bj = feeds.bonds or {}
    secs_ = [x for x in bj.get("sectors") or [] if isinstance(x, dict) and x.get("total")]
    rows = [x for x in secs_ if x.get("market") != "All"]
    tot = next((x for x in secs_ if x.get("market") == "All"), None)
    if not rows:
        raise Skip("bonds_by_symbol.json has no market totals")
    as_of = (bj.get("meta") or {}).get("as_of")
    regs = (feeds.rot or {}).get("regions") or {}
    mk = (feeds.cmac or {}).get("markets") or {}

    def gov10(m):
        x = mk.get("US" if m == "United States" else m) or {}
        return x.get("c_10Y") if not x.get("c_10Y_suspect") and fin(x.get("c_10Y")) else None

    def cov(x):
        n = (regs.get(x["market"]) or {}).get("n")
        return 100.0 * x["n"] / n if fin(n) and n and fin(x.get("n")) else None

    def dcap(x):
        c = (regs.get(x["market"]) or {}).get("cap")
        return 100.0 * x["out"] / c if fin(c) and c and fin(x.get("out")) else None
    rows.sort(key=lambda x: -(x.get("out") or 0))
    big = [x for x in rows if (x.get("n") or 0) >= MIN_FAM]
    facts = []
    if tot:
        facts.append("As of %s the bond board compares <b>%d</b> markets: %s bond families (issuers with at least one priced bond) carry %s of face value outstanding. The "
                     "outstanding-weighted spread over government benchmark curves is <b>%s bp</b> (median family %s bp), %s of rated families are investment grade, and %s of face "
                     "value is distressed (a yield to worst of 10%% or more, or a spread of 1,000 bp or more)."
                     % (esc(dlong(as_of)), len(rows), esc(format(int(tot["n"]), ",")), esc(money(tot.get("out"))), esc(format(tot["wt_gs"], ".0f")) if fin(tot.get("wt_gs")) else "n/a",
                        esc(format(tot["med_gs"], ".0f")) if fin(tot.get("med_gs")) else "n/a", esc(format(tot["pct_ig"], ".1f") + "%") if fin(tot.get("pct_ig")) else "n/a",
                        esc(format(tot["dist_share"], ".1f") + "%") if fin(tot.get("dist_share")) else "n/a"))
        us = next((x for x in rows if x["market"] == "United States"), None)
        if us and fin(tot.get("out")) and tot["out"]:
            others = [x for x in rows if x["market"] != "United States"][:4]
            facts.append("The United States is %s of covered corporate debt (%s across %s families); next are %s." % (
                esc(format(100.0 * us["out"] / tot["out"], ".0f") + "%"), esc(money(us["out"])), esc(format(int(us["n"]), ",")),
                esc(", ".join("%s %s" % (mname(x["market"]), money(x["out"])) for x in others))))
    wide = sorted([x for x in big if fin(x.get("wt_gs"))], key=lambda x: -x["wt_gs"])
    if len(wide) >= 6:
        facts.append("Among the %d markets with at least %d bond families, the widest weighted spreads are %s and the tightest %s (basis points over the government benchmark; "
                     "a wide spread means investors demand more yield for the same debt)." % (
                         len(wide), MIN_FAM, esc(", ".join("%s %s bp (government 10-year %s)" % (mname(x["market"]), format(x["wt_gs"], ".0f"),
                                                                                                (format(gov10(x["market"]), ".2f") + "%") if gov10(x["market"]) else "n/a") for x in wide[:3])),
                         esc(", ".join("%s %s bp" % (mname(x["market"]), format(x["wt_gs"], ".0f")) for x in wide[-3:][::-1]))))
    hsh = sorted([x for x in big if fin(x.get("pct_harsher"))], key=lambda x: -x["pct_harsher"])
    if hsh and tot and fin(tot.get("pct_harsher")):
        facts.append("The market prices more families two or more notches below their official rating in %s than elsewhere (all markets: %s); this is a read on the disagreement between "
                     "bond prices and the agencies, and a hint of downgrades to come." % (
                         esc(", ".join("%s %s" % (mname(x["market"]), format(x["pct_harsher"], ".1f") + "%") for x in hsh[:3])), esc(format(tot["pct_harsher"], ".1f") + "%")))
    dis = sorted([x for x in rows if fin(x.get("dist_share")) and x["dist_share"] > 0], key=lambda x: -x["dist_share"])
    if dis:
        facts.append("Distressed share of face value is highest in %s." % esc(", ".join("%s %s" % (mname(x["market"]), format(x["dist_share"], ".1f") + "%") for x in dis[:4])))
    if tot:
        facts.append("In the last 90 days agencies made <b>%d</b> downgrades and <b>%d</b> upgrades across the covered families%s." % (
            tot.get("down_90") or 0, tot.get("up_90") or 0,
            (" (United States: %d and %d)" % (next(x for x in rows if x["market"] == "United States").get("down_90") or 0,
                                              next(x for x in rows if x["market"] == "United States").get("up_90") or 0)) if any(x["market"] == "United States" for x in rows) else ""))
    facts.append("Coverage caveat: TradingView's bond screener covers US (FINRA/TRACE) prints and the European venues, so %s show only their US-dollar or euro paper: thin coverage, "
                 "not thin credit. Markets with fewer than %d families are shown but not ranked." % (esc(MB_THIN), MIN_FAM))
    trs, tcls = [], []
    for x in rows:
        m = x["market"]
        trs.append([stock_link_market(m), esc(format(int(x["n"]), ",") if fin(x.get("n")) else "n/a"), esc(format(cov(x), ".0f") + "%") if cov(x) is not None else "n/a",
                    esc(money(x.get("out"))), esc(format(dcap(x), ".1f") + "%") if dcap(x) is not None else "n/a", esc(format(x["wt_px"], ".2f")) if fin(x.get("wt_px")) else "n/a",
                    esc(format(gov10(m), ".2f") + "%") if gov10(m) else "n/a", esc(format(x["med_gs"], ".0f")) if fin(x.get("med_gs")) else "n/a",
                    esc(format(x["wt_gs"], ".0f")) if fin(x.get("wt_gs")) else "n/a", esc(gap_text(x.get("med_gap"))),
                    esc(format(x["pct_harsher"], ".1f") + "%") if fin(x.get("pct_harsher")) else "n/a", esc(format(x["pct_ig"], ".1f") + "%") if fin(x.get("pct_ig")) else "n/a",
                    esc(format(x["dist_share"], ".1f") + "%") if fin(x.get("dist_share")) else "n/a", esc(str(x.get("down_90"))), esc(str(x.get("up_90"))),
                    esc(format(x["wt_dur"], ".1f") + "y") if fin(x.get("wt_dur")) else "n/a", esc(format(x["wt_dts"], ".0f")) if fin(x.get("wt_dts")) else "n/a"])
        tcls.append("")
    if tot:
        trs.append(["<b>All markets</b>", esc(format(int(tot["n"]), ",")), "", esc(money(tot.get("out"))), "", esc(format(tot["wt_px"], ".2f")) if fin(tot.get("wt_px")) else "n/a", "",
                    esc(format(tot["med_gs"], ".0f")) if fin(tot.get("med_gs")) else "n/a", esc(format(tot["wt_gs"], ".0f")) if fin(tot.get("wt_gs")) else "n/a",
                    esc(gap_text(tot.get("med_gap"))), esc(format(tot["pct_harsher"], ".1f") + "%") if fin(tot.get("pct_harsher")) else "n/a",
                    esc(format(tot["pct_ig"], ".1f") + "%") if fin(tot.get("pct_ig")) else "n/a", esc(format(tot["dist_share"], ".1f") + "%") if fin(tot.get("dist_share")) else "n/a",
                    esc(str(tot.get("down_90"))), esc(str(tot.get("up_90"))), esc(format(tot["wt_dur"], ".1f") + "y") if fin(tot.get("wt_dur")) else "n/a",
                    esc(format(tot["wt_dts"], ".0f")) if fin(tot.get("wt_dts")) else "n/a"])
        tcls.append("subj")
    secs = [h2("markets", "Corporate bond markets compared"),
            K.table(th_cells(["Market", "Families", "Coverage", "Debt outstanding", "Debt / equity cap", "Weighted price", "Government 10-year", "Median spread (bp)",
                              "Weighted spread (bp)", "Median rating gap (notches)", "Priced 2+ notches harsher", "Investment grade", "Distressed", "Downgrades, 90d",
                              "Upgrades, 90d", "Duration", "DTS"]), trs, cls_rows=tcls, left_cols=1,
                    caption=esc("One row per market, sorted by debt outstanding; spreads and prices are weighted by face outstanding (the market as one bond stack), medians are the typical "
                                "family. Coverage = families as a share of the market's covered equities; debt / equity cap = face outstanding as a share of those companies' market value."))]

    def fam(a):
        if not isinstance(a, list) or not a:
            return "n/a"
        sym, gs, rt = (a + [None, None, None])[:3]
        return "%s %s bp, %s" % (stock_link(sym, sym, pm), esc(format(gs, ",.0f")) if fin(gs) else "n/a", esc(rt or "NR"))

    def top3(a):
        return "; ".join("%s %s, %s bp, %s" % (stock_link(t[0], t[0], pm), esc(money(t[1])), esc(format(t[2], ",.0f")) if fin(t[2]) else "n/a", esc(t[3] or "NR"))
                         for t in (a or [])[:3])
    frow = [[stock_link_market(x["market"]), fam(x.get("widest")), fam(x.get("tightest")), top3(x.get("top"))] for x in rows]
    secs += [h2("families", "Widest, tightest and largest bond families in each market"),
             K.table(th_cells(["Market", "Widest family", "Tightest family", "Three largest debt stacks"]), frow, left_cols=4,
                     caption=esc("Widest and tightest are drawn from families with at least $1B of debt (spread in bp over the government curve, with the harshest official rating). "
                                 "Symbols are the issuers' stock tickers.")),
             h2("defs", "Terms used on this page"),
             ul(["<b>Bond family</b>: an issuer with at least one priced bond, one family per stock symbol. <b>Spread</b>: the extra yield over the government benchmark curve (g-spread), "
                 "in basis points (1 bp = 0.01 percentage point).",
                 "<b>Rating gap</b>: the official rating (the harshest of S&P, Moody's and Fitch) minus the rating notch whose median spread sits nearest the family's own spread. "
                 "'Harsher' means the market prices the issuer lower than the agencies do; 'kinder' means higher.",
                 "<b>Distressed</b>: face value with a yield to worst of 10% or more, or a spread of 1,000 bp or more, as a share of the market's debt.",
                 "<b>Duration</b>: outstanding-weighted modified duration in years. <b>DTS</b>: duration times spread in bp·years, a single scale for spread risk: a 1% relative "
                 "widening of spreads moves the bond stack by DTS ÷ 10,000 of its value."]),
             note("Source: TradingView bond screener (FINRA/TRACE prints, 4-hour delayed) and the European venues, rebuilt daily by the cockpit, with government 10-year yields "
                  "from the cockpit's Countries data. Bonds only; loans, commercial paper and private notes are not included. Market pages: see <a href=\"/markets/\">all markets</a>.")]
    uns = next((x for x in rows if x["market"] == "United States"), None)
    faq = []
    if wide and len(wide) >= 6:
        faq.append(("Which country has the widest corporate bond spreads?",
                    "Among markets with at least %d bond families, the widest outstanding-weighted spreads over government benchmark yields as of %s are %s; the tightest are %s. "
                    "Markets with fewer families, such as Poland, are shown on the board but not ranked." % (
                        MIN_FAM, dlong(as_of), ", ".join("%s %s bp" % (mname(x["market"]), format(x["wt_gs"], ".0f")) for x in wide[:3]),
                        ", ".join("%s %s bp" % (mname(x["market"]), format(x["wt_gs"], ".0f")) for x in wide[-3:][::-1]))))
    if tot and uns:
        faq.append(("How big is the US corporate bond market compared with other countries?",
                    "On this board the United States has %s of face value outstanding across %s bond families, %s of the %s covered in all %d markets. The next largest are %s." % (
                        money(uns["out"]), format(int(uns["n"]), ","), format(100.0 * uns["out"] / tot["out"], ".0f") + "%", money(tot["out"]), len(rows),
                        ", ".join("%s %s" % (mname(x["market"]), money(x["out"])) for x in [r for r in rows if r["market"] != "United States"][:3]))))
    ig = sorted([x for x in big if fin(x.get("pct_ig"))], key=lambda x: -x["pct_ig"])
    if tot and fin(tot.get("pct_ig")) and ig:
        faq.append(("What share of corporate bond issuers are investment grade?",
                    "Across all %d markets %s of rated bond families are investment grade (BBB- or better) as of %s. Among markets with at least %d families it ranges from %s in %s to %s in %s." % (
                        len(rows), format(tot["pct_ig"], ".1f") + "%", dlong(as_of), MIN_FAM, format(ig[0]["pct_ig"], ".1f") + "%", mname(ig[0]["market"]),
                        format(ig[-1]["pct_ig"], ".1f") + "%", mname(ig[-1]["market"]))))
    if not faq:
        raise Skip("bonds has no data for its FAQ")
    desc = fit_desc("%d corporate bond markets as of %s: %s of debt, weighted spread %s bp, %s investment grade. Spreads, rating gaps and distress by country." % (
        len(rows), dlong(as_of), money(tot.get("out")) if tot else "n/a", format(tot["wt_gs"], ".0f") if tot and fin(tot.get("wt_gs")) else "n/a",
        (format(tot["pct_ig"], ".1f") + "%") if tot and fin(tot.get("pct_ig")) else "n/a"), "%d corporate bond markets as of %s." % (len(rows), dlong(as_of)))
    return assemble("bonds", "", core="Corporate Bond Markets by Country: Spreads", h1="Corporate bond markets by country: spreads and ratings",
                    lede=esc("One row per market: how much corporate debt is outstanding, how wide its spread is over the government curve, how the market's view compares with the "
                             "agencies' ratings, and where the distress and the downgrades are."),
                    desc=desc, facts=facts, sections=secs, faq=faq, updated=as_of, cta_label="the bond-market board")


def stock_link_market(region):
    return '<a href="%s">%s</a>' % (esc(mkt_url(region)), esc(mname(region)))


# ═══════════════════════════════ INDEX ═══════════════════════════════
FACE_Q = {
    "gauges": "Is market stress building? Six US risk flags, credit spreads, volatility, yields and breadth against their own history.",
    "fx": "What did the dollar and other currencies do to returns in S$ and ₹, and what does hedging cost?",
    "commodities": "What do oil, gold and copper moves mean for stocks, and which stocks carry a measured commodity beta?",
    "crypto": "Where do bitcoin and the coin market stand, and which stocks move with bitcoin?",
    "bonds": "Where is corporate credit wide or stressed, by country, and how do bond prices compare with the agencies' ratings?",
}


def index_page(feeds, pm):
    mi = feeds.mi
    if not mi:
        raise Skip("macro_insights.json is missing")
    as_of = mi.get("as_of") or newest(*[b.get("as_of") for b in (mi.get("faces") or {}).values()])
    bt = mi.get("basetable") or {}
    lb = bt.get("labels") or {}
    bj = feeds.bonds or {}
    tot = next((x for x in bj.get("sectors") or [] if isinstance(x, dict) and x.get("total") and x.get("market") == "All"), None)
    nmk = len([x for x in bj.get("sectors") or [] if isinstance(x, dict) and x.get("total") and x.get("market") != "All"])
    bond_line = None
    if tot:
        bond_line = "%d markets, %s of corporate debt, outstanding-weighted spread %s bp over government curves, %s of rated families investment grade." % (
            nmk, money(tot.get("out")), format(tot["wt_gs"], ".0f") if fin(tot.get("wt_gs")) else "n/a", (format(tot["pct_ig"], ".1f") + "%") if fin(tot.get("pct_ig")) else "n/a")
    lines = {}
    for f in ("gauges", "fx", "commodities", "crypto"):
        bd = feeds.backdrop(f)
        ln = keep_sentences(bd.get("line"))
        lines[f] = ((bd.get("label") + " — ") if bd.get("label") else "") + ln if ln else ""
    lines["bonds"] = bond_line or ""
    facts = ["The Macro tab reads the market backdrop in <b>five faces</b> as of %s: risk gauges, FX, commodities, crypto and corporate bond markets. Each is a set of pages with "
             "its own question, board and evidence." % esc(dlong(as_of))]
    for f in FACE_ORDER:
        if lines.get(f):
            facts.append("<b>%s</b>: %s" % (esc(FACES[f]["name"]), esc(lines[f])))
    if lb:
        facts.append("The signals are measured, not asserted: of the <b>%d</b> rules tested across the four cross-asset faces, %d are validated, %d provisional, %d descriptive and "
                     "%d found no edge. %s" % (bt.get("n_tests_bh") or sum(lb.values()), lb.get("VALIDATED", 0), lb.get("PROVISIONAL", 0), lb.get("DESCRIPTIVE", 0), lb.get("NULL", 0),
                                               esc(clean_text(mi.get("sample_note")))))
    trs = []
    for f in FACE_ORDER:
        if f not in FACES:
            continue
        pgs = " · ".join('<a href="%s">%s</a>' % (fpath(f, pg), esc(lab)) for pg, lab in FACES[f]["pages"])
        trs.append(['<a href="%s"><b>%s</b></a>' % (fpath(f), esc(FACES[f]["name"])), esc(FACE_Q[f]), esc(lines.get(f) or "n/a"), pgs])
    secs = [h2("faces", "The five faces"), K.table(th_cells(["Face", "The question it answers", "Where it stands", "Pages"]), trs, left_cols=4,
                                                    caption=esc("As of %s." % dlong(as_of))),
            h2("labels", "How the evidence labels read"), ul(["<b>%s</b>: %s" % (esc(a), esc(t)) for a, t in LAB_MEAN]),
            note("Prices and indicators are TradingView closes; credit spreads come from FRED and bond prints from TRACE and European venues. Nothing here is investment advice. "
                 "<a href=\"/about/\">How the numbers are made</a>.")]
    faq = [("What does the Macro tab show?",
            "It compares the market backdrop in five faces: risk gauges (six US risk flags, credit, volatility, rates, breadth), FX (the dollar, currency effects on S$ and ₹ returns, "
            "hedge cost), commodities (oil, gold, copper and the stocks tied to them), crypto (bitcoin, dominance and linked stocks) and corporate bond markets by country. Every "
            "page shows the date of its data."),
           ("Are the macro signals forecasts?",
            ("No. Each rule is tested on history and labelled: of %d rules, %d are validated, %d provisional, %d descriptive and %d found no edge. %s" % (
                bt.get("n_tests_bh") or sum(lb.values()), lb.get("VALIDATED", 0), lb.get("PROVISIONAL", 0), lb.get("DESCRIPTIVE", 0), lb.get("NULL", 0), clean_text(mi.get("sample_note"))))
            if lb else "No. Each rule is tested on history and labelled validated, provisional, descriptive or no edge."),
           ("How often is the Macro data updated?",
            "Every face is rebuilt daily from TradingView and the other feeds named on each page. Every page shows the date of its data, and futures, crypto and index rows "
            "carry their own time stamps. This index is dated %s." % dlong(as_of))]
    gv = (mi.get("faces") or {}).get("gauges", {}).get("verdict") or {}
    fxs = ((mi.get("faces") or {}).get("fx", {}).get("verdict") or {}).get("state") or {}
    wti = ((((mi.get("faces") or {}).get("commodities", {}).get("today") or {}).get("moves_1m") or {}).get("CL") or {}).get("move")
    bd_ = (feeds.cr or {}).get("btc_dominance_pct")
    desc = fit_desc(("Macro dashboard as of %s: %s of 6 US risk flags on, dollar index %s in a month, WTI %s, bitcoin dominance %s, %d bond markets." % (
        dlong(as_of), gv.get("count") if fin(gv.get("count")) else "n/a", Fr(fxs.get("dxy_1m")), Fr(wti), (format(bd_, ".1f") + "%") if fin(bd_) else "n/a", nmk),
        "Macro dashboard as of %s: %s of 6 US risk flags on." % (dlong(as_of), gv.get("count") if fin(gv.get("count")) else "n/a")),
        ("Risk, FX, commodities, crypto and bonds, each with its evidence.", "Each face has its evidence."))
    return assemble(None, "", core="Macro Dashboard: Risk, FX, Oil, Gold, Crypto", h1="Macro dashboard: what risk, the dollar, commodities, crypto and bonds say today",
                    lede=esc("Five faces of the market backdrop, each a set of pages with a summary, the board, and the evidence behind every claim."),
                    desc=desc, facts=facts, sections=secs, faq=faq, updated=as_of, cta_label="the Macro tab",
                    secondary=[("Risk gauges", froute("gauges")), ("FX", froute("fx")), ("Commodities", froute("commodities")), ("Crypto", froute("crypto")),
                               ("Bonds", froute("bonds"))])


# ═══════════════ __BUILDERS__ ═══════════════

# ═══════════════════════════════ entry points ═══════════════════════════════
def _registry():
    """(path, builder(feeds, pmap)) for every page, in the order they are written."""
    return [
        ("/macro/", lambda F, pm: index_page(F, pm)),
        ("/macro/gauges/", lambda F, pm: gauges_summary(F, pm)),
        ("/macro/gauges/board/", lambda F, pm: gauges_board(F, pm)),
        ("/macro/gauges/evidence/", lambda F, pm: gauges_evidence(F, pm)),
        ("/macro/fx/", lambda F, pm: fx_summary(F)),
        ("/macro/fx/board/", lambda F, pm: fx_board(F)),
        ("/macro/fx/pairs/", lambda F, pm: fx_pairs(F)),
        ("/macro/fx/evidence/", lambda F, pm: fx_evidence(F)),
        ("/macro/commodities/", lambda F, pm: commodities_summary(F, pm)),
        ("/macro/commodities/board/", lambda F, pm: commodities_board(F, pm)),
        ("/macro/commodities/stocks/", lambda F, pm: commodities_stocks(F, pm)),
        ("/macro/commodities/evidence/", lambda F, pm: commodities_evidence(F, pm)),
        ("/macro/crypto/", lambda F, pm: crypto_summary(F, pm)),
        ("/macro/crypto/board/", lambda F, pm: crypto_board(F, pm)),
        ("/macro/crypto/stocks/", lambda F, pm: crypto_stocks(F, pm)),
        ("/macro/crypto/evidence/", lambda F, pm: crypto_evidence(F, pm)),
        ("/macro/bonds/", lambda F, pm: bonds_page(F, pm)),
    ]


_A_MACRO = re.compile(r'<a(?: class="[^"]*")? href="(/macro/[^"]*)">(.*?)</a>', re.S)


def _prune_links(out):
    """A page that was skipped must not leave dead links behind: links to a /macro/ path that was not built become plain text."""
    have = set(out)

    def fix(mm):
        return mm.group(0) if mm.group(1) in have else mm.group(2)
    return {p: _A_MACRO.sub(fix, doc) for p, doc in out.items()}


_BAD_TEXT = re.compile(r"\b(None|NaN|nan|undefined)\b")


def _visible_main(doc):
    m = re.search(r"<main[^>]*>(.*?)</main>", doc, re.S)
    t = re.sub(r"<script.*?</script>", " ", m.group(1) if m else doc, flags=re.S)
    return _html.unescape(re.sub(r"<[^>]+>", " ", t))


def pages(company_pages=None) -> dict:
    """{site path: html} for the Macro pages. company_pages: cockpit symbols that have a /stock/ page (set, or dict {symbol: slug})."""
    pmap = _pages_map(company_pages)
    feeds = Feeds()
    out = {}
    for path, fn in _registry():
        try:
            doc = fn(feeds, pmap)
            bad = _BAD_TEXT.search(_visible_main(doc))
            if bad:                                    # a source value was missing: leave the page out rather than publish "None"
                raise Skip("page text contains %r (a source value is missing)" % bad.group(0))
            out[path] = doc
        except Skip as ex:
            _warn("%s skipped: %s" % (path, ex))
        except Exception as ex:
            _warn("%s failed: %s: %s" % (path, type(ex).__name__, ex))
    return _prune_links(out)


# ═══════════════════════════════ checks and CLI ═══════════════════════════════
class _Parse(html.parser.HTMLParser):
    VOID = {"meta", "link", "br", "img", "input", "hr", "col", "area", "base", "source", "wbr", "path", "line", "rect", "circle"}

    def __init__(self):
        super().__init__()
        self.stack, self.errors, self.ld, self._in_ld = [], [], [], False
        self.title, self._in_t, self.desc, self.route = "", False, "", None
        self.text, self._skip, self.h1, self.links, self.btn = [], 0, 0, [], []
        self.dts, self.dds, self._cur = [], [], None
        self.canonical = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script":
            self._skip += 1
            if a.get("type") == "application/ld+json":
                self._in_ld = True
                self.ld.append("")
        if tag in ("style", "head", "footer"):
            self._skip += 1
        if tag == "title":
            self._in_t = True
        if tag == "h1":
            self.h1 += 1
        if tag == "meta" and a.get("name") == "description":
            self.desc = a.get("content") or ""
        if tag == "meta" and a.get("name") == "app-route":
            self.route = a.get("content")
        if tag == "link" and a.get("rel") == "canonical":
            self.canonical = a.get("href")
        if tag == "a":
            self.links.append(a.get("href") or "")
            if "btn" in (a.get("class") or "").split() and "pri" in (a.get("class") or "").split():
                self.btn.append(a.get("href") or "")
        if tag in ("dt", "dd"):
            self._cur = tag
            (self.dts if tag == "dt" else self.dds).append("")
        if tag not in self.VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in self.VOID:
            return
        if not self.stack or self.stack[-1] != tag:
            self.errors.append("unbalanced </%s> (open: %s)" % (tag, self.stack[-3:]))
            if tag in self.stack:
                while self.stack and self.stack.pop() != tag:
                    pass
            return
        self.stack.pop()
        if tag == "script":
            self._skip -= 1
            self._in_ld = False
        if tag in ("style", "head", "footer"):
            self._skip -= 1
        if tag == "title":
            self._in_t = False
        if tag in ("dt", "dd"):
            self._cur = None

    def handle_data(self, data):
        if self._in_ld:
            self.ld[-1] += data
        if self._in_t:
            self.title += data
        if self._cur == "dt":
            self.dts[-1] += data
        elif self._cur == "dd":
            self.dds[-1] += data
        if not self._skip:
            self.text.append(data)


BANNED = re.compile(r"\b(buy|buys|buying|sell|sells|selling|bullish|bearish|price targets?|fair value|fair price|upside|consensus|"
                    r"recommend\w*|undervalued|overvalued|your|yours|you)\b", re.I)


def check(pages_):
    """Problems per page: HTML balance, JSON-LD validity, FAQ == FAQPage, app-route == button, title/description, advice words, links."""
    probs, titles = [], defaultdict(list)
    for path, doc in pages_.items():
        p = _Parse()
        try:
            p.feed(doc)
            p.close()
        except Exception as ex:
            probs.append("%s: parse error %s" % (path, ex))
            continue
        for e in p.errors[:3]:
            probs.append("%s: %s" % (path, e))
        if p.stack:
            probs.append("%s: unclosed tags %s" % (path, p.stack[-4:]))
        lds = []
        for blk in p.ld:
            try:
                lds.append(json.loads(blk))
            except Exception as ex:
                probs.append("%s: JSON-LD invalid (%s)" % (path, ex))
        faq_ld_ = []
        for d in lds:
            for g in (d.get("@graph") or [d]):
                if g.get("@type") == "FAQPage":
                    faq_ld_ = [(q.get("name"), (q.get("acceptedAnswer") or {}).get("text")) for q in g.get("mainEntity") or []]
        if not faq_ld_:
            probs.append("%s: no FAQPage JSON-LD" % path)
        elif faq_ld_ != list(zip([x for x in p.dts], [x for x in p.dds])):
            probs.append("%s: FAQ text differs from FAQPage JSON-LD" % path)
        if not 2 <= len(p.dts) <= 3:
            probs.append("%s: %d FAQ questions" % (path, len(p.dts)))
        size = len(doc.encode("utf-8"))
        if size > 300 * 1024:
            probs.append("%s: %d KB > 300 KB" % (path, size // 1024))
        t = p.title
        if len(t) > TITLE_MAX:
            probs.append("%s: title %d chars" % (path, len(t)))
        if len(p.desc) > DESC_MAX:
            probs.append("%s: description %d chars" % (path, len(p.desc)))
        if not re.search(r"\d", p.desc):
            probs.append("%s: description has no number" % path)
        titles[t].append(path)
        if 'class="facts"' not in doc:
            probs.append("%s: no facts block" % path)
        if p.h1 != 1:
            probs.append("%s: %d h1 elements" % (path, p.h1))
        if p.canonical != K.SITE + path:
            probs.append("%s: canonical %s" % (path, p.canonical))
        if len(p.btn) != 1:
            probs.append("%s: %d primary buttons" % (path, len(p.btn)))
        elif not p.route or p.btn[0] != "/" + p.route:
            probs.append("%s: app-route %r does not match the primary button %r" % (path, p.route, p.btn[0]))
        elif not re.match(r"^#macro/", p.route):
            probs.append("%s: route %s is not a Macro route" % (path, p.route))
        txt = " ".join(p.text)
        for m in BANNED.finditer(txt):
            probs.append("%s: advice/owner wording %r in: …%s…" % (path, m.group(0), txt[max(0, m.start() - 50):m.end() + 40].replace("\n", " ")))
            break
        for href in p.links:
            if href.startswith("/macro/") and href not in pages_:
                probs.append("%s: dead internal link %s" % (path, href))
        if re.search(r"\b(nan|undefined|None|inf)\b", txt) or "NaN" in txt:
            probs.append("%s: bad value in text (nan/None/undefined)" % path)
    for t, ps in titles.items():
        if len(ps) > 1:
            probs.append("duplicate title %r: %s" % (t, ps))
    return probs


def _preview_company_set():
    """Every primary cockpit listing (rotation.json minus dup_lines.json): a stand-in for the build's page set."""
    rot = jload(WEB / "rotation.json")
    try:
        dup = set((jload(WEB / "dup_lines.json").get("symbols") or {}).keys())
    except Exception:
        dup = set()
    return {r["symbol"] for r in rot.get("rows") or [] if r.get("symbol") and r["symbol"] not in dup}


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    if not args:
        print(__doc__)
        return 2
    out_dir = Path(args[0])
    comp = _preview_company_set() if "--link-companies" in argv else None
    pg = pages(comp)
    total = 0
    for path, doc in pg.items():
        fp = out_dir / path.strip("/") / "index.html" if path.endswith("/") else out_dir / path.lstrip("/")
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(doc, encoding="utf-8")
        total += len(doc.encode("utf-8"))
    css = out_dir / "assets" / K.css_name()
    css.parent.mkdir(parents=True, exist_ok=True)
    css.write_bytes(K.css_bytes())
    biggest = max(pg.items(), key=lambda kv: len(kv[1].encode("utf-8")), default=("-", ""))
    print("seo_macro: %d pages → %s · %.0f KB total · largest %s %.0f KB%s"
          % (len(pg), out_dir, total / 1024, biggest[0], len(biggest[1].encode("utf-8")) / 1024,
             (" · company links from %s listings" % format(len(comp), ",")) if comp else ""))
    missing = [p for p, _ in _registry() if p not in pg]
    for p in missing:
        print("seo_macro: MISSING %s" % p)
    probs = check(pg)
    for q in probs:
        print("seo_macro: CHECK %s" % q)
    print("seo_macro: check %s" % ("OK" if not probs and not missing else "%d problem(s), %d page(s) missing" % (len(probs), len(missing))))
    return 0 if not probs and not missing else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
