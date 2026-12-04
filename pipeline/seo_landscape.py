#!/usr/bin/env python3
"""seo_landscape.py — the crawlable pages of the sector landscapes (2026-11-30, brief state/briefs/sector-landscape.md).

A sector landscape is data. pipeline/build_landscape.py turns a curated ledger and today's prices into three files:
  web/data/landscapes.json             the index: the sectors, and by {SYM: [[sector id, company id], ..]} (aliases too)
  web/data/landscape/<id>.json         the core: layers, companies, money links, risk map, reads, the report's downloads
  web/data/landscape/<id>.report.json  the rest of the report: market, story, debates, dates, deals, method, sources
This module reads only those files, so it knows no sector: ids, layers, columns, units and words all come from the data,
and a block the data does not have is left out. It writes plain HTML (no JavaScript) in the seo_kit shell:

  report.page (/research/<slug>/)  ONE page per sector: verdict, the landscape with log-scale sizes, every layer with its
                                   matrix, who pays whom, who depends on one buyer, what prices need against what
                                   companies deliver, the market, why the shares moved, debates, risks, dates, deals,
                                   every company, FAQ, method, sources and downloads. app-route = the Sector landscapes
                                   board (#company=SYM&sec=market&board=sectors&lsid=<id>).
  /stock/<slug>/                   a compact "Where it fits" block on company pages that ALREADY exist (layer, role,
                                   competitors, biggest risk, links). No new per-company page: the site is near
                                   Cloudflare's 20,000-file cap, so a sector adds one page plus its downloads.

Rules on top of seo_kit's (factual and comparative; no advice, fair values, targets or rankings by preference):
  - Every figure keeps its tag (R reported, G guidance, P press, E our estimate) and source link. Press and estimates are
    set apart by a letter, italics and hollow bars, never by colour alone; a ratio takes its inputs' weakest tag, and a
    figure with no tag is never drawn as a reported one.
  - Unknown prints "not disclosed" (a fact) or "n/a" (a price or ratio), never 0.
  - Numbers round as the app's do (JavaScript's toFixed). A gap is the data's own `gap`, rounded once.
  - All text is escaped; links are http(s), never Yahoo, or internal. A download shows only while its file exists.
  - Charts are inline SVG with real text. Widths are percentages and text is in pixels, so they read the same on a phone.
    Every id starts with "lsr-", so nothing can clash with the app the edge composer wraps around this text.

Hooks (each never fatal): seo_pages.build() → pages(D, company_pages) as a page family; the stale-page sweep only touches
/stock/, so a failed run keeps the last good report page. seo_pages.company_page() → company_bits(S, D, pages);
seo_pages.publish() → sitemap_files(out) (the PDF and workbook with their real lastmod; new or changed files go to the
IndexNow list once) and llms.txt → llms_entry(); seo_extra.reports_html() → reports_html(block).

CLI (no network):
  python3 pipeline/seo_landscape.py preview <out_dir>   the report pages, the covered /stock/ pages and /research/ in a
                                                        scratch folder, then every check (seo_site/ is not touched)
  python3 pipeline/seo_landscape.py build [--out DIR]   the same pages in seo_site/ (manifest and IndexNow list updated),
                                                        refreshing only /stock/ pages that already exist, so they ship
                                                        with the next deploy without waiting for the weekly rebuild
Python 3.9-compatible (the nightly may run /usr/bin/python3).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
import re
import sys
import textwrap
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import seo_kit as K  # noqa: E402
from seo_kit import esc, fin  # noqa: E402

WEB = ROOT / "web" / "data"
DL_DIR = ROOT / "web" / "downloads"
DL_STATE = ROOT / "state" / "seo" / "landscape_files.json"   # md5 of each download as last published (IndexNow)
TITLE_MAX = 60
DESC_MAX = 160
FAIR_HI = 0.35                                               # the site-wide bands: gap ≤ 0 · up to +35% · above
MIME = {"pdf": "application/pdf", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
TAGS = {"R": ("Reported", "by the company, a filing, or the research firm behind the figure"),
        "G": ("Guidance", "the company's own forecast or plan"),
        "P": ("Press", "a press report or another secondary source"),
        "E": ("Estimate", "our own calculation or estimate")}
RANK = {"R": 0, "G": 1, "P": 2, "E": 3}                      # firmest first
IN_WORDS = {"G": "company guidance", "P": "press", "E": "our estimate"}
CONTRACTS = {"rent": "Rent", "lease": "Lease", "supply": "Supply"}
SUPPORT = {"backstop": "Guarantee", "investment": "Stake"}
KIND_HELP = ("Rent pays to use capacity or a service, a lease is for a site or equipment, and supply is equipment, parts or "
             "services.")
READ_OURS = ("needs", "gap", "plan", "peak", "word")         # read columns our own calculation fills (has may be reported)

ID_RX = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")
PAGE_RX = re.compile(r"/research/[a-z0-9]+(?:-[a-z0-9]+)*/\Z")
URL_RX = re.compile(r"https?://[A-Za-z0-9\[][^\s<>\"'`\\]*\Z", re.I)
YAHOO_RX = re.compile(r"^https?://[^/?#]*\byahoo\b", re.I)   # the site never uses Yahoo, not even as a link
FILE_RX = re.compile(r"downloads/([A-Za-z0-9][A-Za-z0-9._-]*\.(pdf|xlsx))\Z")
BLANKS = {"none", "null", "nan", "undefined", "inf", "-inf", "infinity"}
# Advice, valuation and preference wording. The plain verbs "buy" and "sell" stay legal in data text (a company buys
# chips or sells shares); this module's own wording never uses them.
BANNED = re.compile(
    r"fair[- ]?value|price[- ]targets?|target[- ]prices?|\bupside\b|\bdownside target|\bconsensus\b|\byahoo\b"
    r"|\b(?:under|over)valued\b|\bmispriced\b|\b(?:strong|top|our|a|best) (?:buy|sell)\b"
    r"|\b(?:buy|sell|hold) (?:rating|recommendation|call|signal|opportunity|now)\b"
    r"|\b(?:should|must|would|time to|reasons? to) (?:buy|sell)\b[^.]{0,24}\b(?:shares?|stocks?|securit)"
    r"|\b(?:out|under)perform(?:er)? rating|\b(?:over|under)weight\b|\btop picks?\b|\bbest (?:ideas?|stocks?|pick)\b"
    r"|\bmost attractive\b|\bconviction\b|\brisk[-/ ]reward\b|/Users/", re.I)
JUNK = re.compile(r"\b(?:None|NaN|nan|undefined|null|Infinity)\b")


# ═══════════════════════════════ reading the data ═══════════════════════════════
def T(x) -> str:
    """Plain one-line text from a data field; '' for null, true/false, NaN, lists, objects and the words a broken
    export leaves behind (None, nan, undefined)."""
    if x is None or isinstance(x, (bool, list, dict, tuple, set)):
        return ""
    if isinstance(x, (int, float)):
        return f"{x:g}" if fin(x) else ""
    s = re.sub(r"[\s\x00-\x1f\x7f]+", " ", str(x)).strip()
    return "" if s.lower() in BLANKS else s


def obj(x) -> dict:
    return x if isinstance(x, dict) else {}


def arr(x) -> list:
    return x if isinstance(x, list) else []


def dicts(x) -> list:
    return [r for r in arr(x) if isinstance(r, dict)]


def pos(v):
    return v if fin(v) and v > 0 else None


def iso(s) -> str:
    """A full ISO date, or ''."""
    try:
        return dt.date.fromisoformat(str(s)[:10]).isoformat()
    except ValueError:
        return ""


def url(u) -> str:
    """An http(s) link that is safe in an attribute and not Yahoo's, or ''."""
    u = u.strip() if isinstance(u, str) else ""
    return u if URL_RX.match(u) and not YAHOO_RX.match(u) else ""


_CACHE: dict = {}


def _read(p: Path):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def load(web=None) -> dict:
    """{"by": {SYM: [[sector id, company id], ..]}, "sectors": [(core, report), ..]} in the index's order, read once per
    process. A sector without a readable core is left out; one without its report file keeps its core."""
    web = Path(web) if web else WEB
    if str(web) in _CACHE:
        return _CACHE[str(web)]
    idx = obj(_read(web / "landscapes.json"))
    out = {"by": obj(idx.get("by")), "sectors": []}
    for s in dicts(idx.get("sectors")):
        sid = T(s.get("id"))
        core = _read(web / "landscape" / f"{sid}.json") if ID_RX.match(sid) else None
        if not isinstance(core, dict) or not dicts(core.get("companies")):
            print(f"seo_landscape: WARN sector {sid or '?'}: no readable core file — left out")
            continue
        if not obj(core.get("report")).get("page"):
            core = dict(core, report=dict(obj(core.get("report")), page=s.get("page")))
        out["sectors"].append((core, obj(_read(web / "landscape" / f"{sid}.report.json"))))
    _CACHE[str(web)] = out
    return out


def items_of(core, dl_dir=None) -> list:
    """The report's files that exist now (safe name, not empty), size, pages and date read from the file itself."""
    d, out = Path(dl_dir) if dl_dir else DL_DIR, []
    for it in dicts(obj(obj(core).get("report")).get("items")):
        m = FILE_RX.match(T(it.get("href")))
        p = d / m.group(1) if m else None
        try:
            st = p.stat() if p is not None and p.is_file() else None
        except OSError:                                        # pragma: no cover
            st = None
        if not st or not st.st_size or any(x["file"] == m.group(1) for x in out):
            continue
        kind = m.group(2)
        size, n = T(it.get("size")), it.get("pages") if fin(it.get("pages")) else None
        try:
            import build_compute_econ as bce
            size, n = bce.human_size(st.st_size), (bce.pdf_pages(p) or n) if kind == "pdf" else None
        except Exception:                                      # pragma: no cover — the core's own figures stay
            pass
        out.append({"kind": kind, "href": "/downloads/" + m.group(1), "file": m.group(1), "size": size, "pages": n,
                    "label": T(it.get("label")) or ("Report" if kind == "pdf" else "Workbook"),
                    "fmt": T(it.get("fmt")) or ("PDF" if kind == "pdf" else "Excel"),
                    "modified": dt.datetime.fromtimestamp(st.st_mtime, dt.timezone.utc).date().isoformat()})
    return out


# ═══════════════════════════════ formatting (the app's rounding) ═══════════════════════════════
def jsfix(v, d=0) -> str:
    """|v| as JavaScript's toFixed prints it (exact binary value, halves away from zero), with thousands separators."""
    a = abs(float(v))
    if a >= 1e15:
        return f"{a:,.0f}"
    return f"{Decimal(a).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP):,f}"


def trim(t: str) -> str:
    return t.rstrip("0").rstrip(".") if "." in t else t


def sgn(v, plus=False) -> str:
    return "−" if v < 0 else "+" if plus and v > 0 else ""


def usd_b(v) -> str:
    """$ billions in: $1.26T · $132.5B · $5.84B · $870M."""
    if not fin(v):
        return ""
    a, s = abs(v), sgn(v)
    if a == 0:
        return "$0"
    if a >= 999.95:
        return f"{s}${trim(jsfix(a / 1000, 2))}T"
    if float(a).is_integer():
        return f"{s}${int(a)}B"
    if a >= 10:
        return f"{s}${jsfix(a, 1)}B"
    if a >= 0.9995:
        t = jsfix(a, 2)
        return f"{s}${t[:-1] if t.endswith('0') else t}B"
    return f"{s}${jsfix(a * 1000) if a >= 0.001 else trim(jsfix(a * 1000, 2))}M"


def cap(v) -> str:
    """A market value in $ billions, as Markets prints it: $3.66T · $8.7B · $855.6M."""
    if not fin(v):
        return ""
    a, s = abs(v), sgn(v)
    return f"{s}${jsfix(a / 1000, 2)}T" if a >= 1000 else f"{s}${jsfix(a, 1)}B" if a >= 1 else f"{s}${jsfix(a * 1000, 1)}M"


def usd_m(v) -> str:
    """$ millions in; whole numbers print bare: $14.3M · $40M."""
    if not fin(v):
        return ""
    if v == 0:
        return "$0"
    return f"{sgn(v)}${jsfix(v, 0 if float(v).is_integer() else 1)}M"


def pct(v, d=None, plus=False) -> str:
    """Percent in. d None: as many decimals as it has, up to one."""
    if not fin(v):
        return ""
    t = trim(jsfix(v, 1)) if d is None else jsfix(v, d)
    return (sgn(v, plus) if t.strip("0.,") else "") + t + "%"


def pct_live(v) -> str:
    """A live move or growth rate, as on Markets: one decimal, and off-scale growth capped."""
    return "" if not fin(v) else pct(v, 1, True) if abs(v) < 1000 else ">999%" if v > 0 else "<−999%"


def gap_txt(g) -> str:
    """The data's gap (a fraction) as the app prints it: 1.61496 → +161%. Rounded once, never from rounded inputs."""
    return pct(100 * g, 0, True) if fin(g) else ""


def times(v) -> str:
    return f"{sgn(v)}{jsfix(v, 2 if abs(v) < 1 else 1)}×" if fin(v) else ""


def plain(v) -> str:
    return sgn(v) + trim(jsfix(v, 2)) if fin(v) else ""


def unit_fmt(unit):
    """How a number in a unit such as "$M a year" or "$ per tonne" prints: the sign and the scale go on the number."""
    u = T(unit)
    m = re.match(r"\$(?:([TBMK])(?![A-Za-z]))?", u)
    if m and m.group(1):
        return {"T": lambda v: usd_b(v * 1000), "B": usd_b, "M": usd_m, "K": lambda v: f"${plain(v)}K"}[m.group(1)]
    if m:
        return lambda v: f"{sgn(v)}${jsfix(v, 0 if not v % 1 else 2 if abs(v) < 10 else 1 if abs(v) < 100 else 0)}" if fin(v) else ""
    if u.startswith("%"):
        return pct
    return (lambda v: plain(v) + "×") if u in ("x", "×") else plain


def in_unit(v, unit) -> str:
    """A number with its unit: $20.5B · 84% · 1,120 MW."""
    u = T(unit)
    return unit_fmt(u)(v) + ("" if not u or u[0] in "$%x×" else f" {u}") if fin(v) else ""


def show(f, v, live="") -> str:
    """A value in its column's format; words pass through; '' when there is nothing to print. live: the key of a live
    column, whose market value, multiples and moves print as they do on Markets."""
    if isinstance(v, str):
        return day(v) if f == "date" else T(v)
    if not fin(v):
        return ""
    if live and f in ("pct", "x") or live == "mcap":
        return {"pct": pct_live, "x": lambda x: f"{sgn(x)}{jsfix(x, 1)}×"}.get(f, cap)(v)
    if f == "mw":
        return plain(v) + " MW"
    if f == "int":
        return sgn(v) + jsfix(v)
    return {"usd_b": usd_b, "usd_m": usd_m, "x": times, "pct": pct}.get(f, plain)(v)


def _ymd(s):
    m = re.match(r"(\d{4})(?:-(\d\d))?(?:-(\d\d))?\Z", T(s))
    if not m or (m.group(2) and not 1 <= int(m.group(2)) <= 12):
        return None
    if m.group(3) and not iso(T(s)):
        return None
    return m.group(1), m.group(2), m.group(3)


def day(s, to="") -> str:
    """'2026-12-08' → '8 Dec 2026', '2027-01' → 'Jan 2027', '2027' → '2027'; with `to`, one range:
    '14–18 Mar 2027', '26 Jan – 4 Feb 2027'."""
    def one(p, year=True, month=True):
        mon = dt.date(2000, int(p[1]), 1).strftime("%b") if p[1] else ""
        return " ".join(x for x in (str(int(p[2])) if p[2] else "", mon if month else "", p[0] if year else "") if x)
    a, b = _ymd(s), _ymd(to)
    if not a:
        return T(s)
    if not b or a == b:
        return one(a)
    if a[2] and b[2] and a[:2] == b[:2]:
        return f"{one(a, False, False)}–{one(b)}"
    return f"{one(a, a[0] != b[0] or not (a[2] and b[2]))} – {one(b)}"


def join(names) -> str:
    n = [x for x in names if x]
    return n[0] if len(n) == 1 else ", ".join(n[:-1]) + " and " + n[-1] if n else ""


def count(n, word, many=None) -> str:
    return f"{n:,} {word if n == 1 else many or word + 's'}"


def end(s) -> str:
    s = T(s)
    return s if not s or s[-1] in ".!?…" else s + "."


def cut(s, n) -> str:
    """s in at most n characters, cut at a word."""
    s = T(s)
    if len(s) <= n:
        return s
    c = s[:n].rsplit(" ", 1)[0].rstrip(" ,;:·—–-")
    return (c or s[:n - 1]) + "…"


def fit_title(*cands) -> str:
    cands = [T(c) for c in cands if T(c)] or [K.BRAND]
    return next((c for c in cands if len(c) <= TITLE_MAX), cut(cands[-1], TITLE_MAX - 1))


# ═══════════════════════════════ tags, sources, links ═══════════════════════════════
def soft(tag) -> bool:
    """True for anything not firm: press, an estimate, or no tag at all. Drawn hollow, set in italics."""
    return tag not in ("R", "G")


def weakest(tags) -> str:
    t = [x for x in tags if x in TAGS]
    return max(t, key=RANK.get) if t else ""


def tip_of(F) -> str:
    return " · ".join(x for x in (T(F.get("basis")), T(F.get("period")), T(F.get("note"))) if x)


def chip(tag, src="", tip="") -> str:
    """The one-letter tag, linked to its source; just the source link when a figure has no tag of its own."""
    u = url(src)
    if tag not in TAGS:
        return f' <a class="lsr-src" href="{esc(u)}" rel="noopener">source</a>' if u else ""
    cls = f'class="lsr-{tag.lower()}"' + (f' title="{esc(TAGS[tag][0] + ": " + tip)}"' if tip else "")
    return f'<a {cls} href="{esc(u)}" rel="noopener">{tag}</a>' if u else f"<span {cls}>{tag}</span>"


def val(text, tag) -> str:
    """Escaped value text; press and estimates in italics, so they never look like a reported figure."""
    return f'<i class="lsr-q">{esc(text)}</i>' if tag in ("P", "E") else esc(text)


def said(tag) -> str:
    """The tag in words, for sentences: ' (our estimate)'; nothing for a reported figure."""
    return f" ({IN_WORDS[tag]})" if tag in IN_WORDS else ""


def source(src, text="source") -> str:
    u = url(src)
    return f'<a class="lsr-src" href="{esc(u)}" rel="noopener">{esc(text)}</a>' if u else ""


def host(u) -> str:
    m = re.match(r"https?://(?:www\.)?([^/:?#]+)", url(u), re.I)
    return m.group(1) if m else ""


def slug_of(sym, D=None) -> str:
    by = getattr(D, "by", None) or {}
    if sym in by:
        return by[sym]["slug"]
    try:
        from seo_pages import sym_slug
        return sym_slug(sym)
    except Exception:                                          # pragma: no cover
        return K.slugify(sym.replace(".", "-"))


def app_link(sym) -> str:
    return "/#company=" + quote(sym, safe="") + "&sec=landscape"


class Sector:
    """One sector's core and report, with the lookups every section needs."""

    def __init__(self, core, report=None, D=None, pages=None, dl_dir=None):
        self.C, self.R, self.D, self.pages = obj(core), obj(report), D, pages
        C, rep = self.C, obj(self.C.get("report"))
        self.id = T(C.get("id"))
        self.label = T(C.get("label")) or T(C.get("title")) or self.id
        self.title = T(C.get("title")) or self.label
        self.name = T(rep.get("title")) or self.title
        self.path = T(rep.get("page")) if PAGE_RX.match(T(rep.get("page"))) else ""
        self.published = iso(rep.get("date"))
        self.research, self.prices = iso(C.get("as_of")), iso(C.get("prices_as_of"))
        self.updated = max([d for d in (self.research, self.prices, self.published) if d], default="")
        self.items = items_of(C, dl_dir)
        rows = [c for c in dicts(C.get("companies")) if T(c.get("id")) and T(c.get("name"))]
        self.layers, seen = [], set()                          # [(layer, its companies)] in map order
        for lay in dicts(C.get("layers")):
            lid = T(lay.get("id"))
            if lid and lid not in seen:
                seen.add(lid)
                self.layers.append((lay, [c for c in rows if T(c.get("layer")) == lid]))
        rest = [c for c in rows if T(c.get("layer")) not in seen]
        if rest:
            self.layers.append(({"id": "other-companies", "label": "Other companies"}, rest))
        self.cos, self.layer_of = {}, {}
        for lay, cs in self.layers:
            for c in cs:
                self.cos.setdefault(T(c["id"]), c)
                self.layer_of.setdefault(T(c["id"]), lay)
        self.anchor = self._anchors("lsr-co-", self.cos)
        self.lay_anchor = self._anchors("lsr-l-", [T(lay.get("id")) for lay, _ in self.layers])
        self.links = self._links()

    @staticmethod
    def _anchors(prefix, ids) -> dict:
        out, used = {}, set()
        for i in ids:
            base = prefix + (K.slugify(i) or "x")
            a, n = base, 2
            while a in used:
                a, n = f"{base}-{n}", n + 1
            used.add(a)
            out[i] = a
        return out

    # ── companies ──
    def nm(self, cid) -> str:
        return T(obj(self.cos.get(cid)).get("name")) or T(cid)

    def lay(self, cid) -> str:
        lay = self.layer_of.get(cid) or {}
        return T(lay.get("label")) or T(lay.get("id"))

    def stock(self, cid) -> str:
        """The symbol whose /stock/ page stands for this company (its own, an alias, or the line a duplicate line was
        merged into), or '' when it has none."""
        c = obj(self.cos.get(cid))
        cands = [s for s in map(T, [c.get("sym"), *arr(c.get("alias"))]) if s]
        kept = getattr(self.D, "kept_of", None) or {}
        cands += [kept[s] for s in cands if s in kept]
        return next((s for s in cands if self.pages is None or s in self.pages), "")

    def href(self, cid, here=True) -> str:
        """Its /stock/ page when there is one, else its entry on the report page."""
        s = self.stock(cid)
        return f"/stock/{slug_of(s, self.D)}/" if s else ("" if here else self.path) + "#" + self.anchor[cid]

    def co(self, cid, here=True) -> str:
        return f'<a href="{esc(self.href(cid, here))}">{esc(self.nm(cid))}</a>' if cid in self.cos else esc(self.nm(cid))

    def peers(self, cid) -> list:
        out = []
        for r in map(T, arr(obj(self.cos.get(cid)).get("rivals"))):
            if r in self.cos and r != cid and r not in out:
                out.append(r)
        return out

    def route(self) -> str:
        """The app's view of this page: the Sector landscapes board, opened from the sector's first company on the site."""
        listed = [cid for cid, c in self.cos.items() if T(c.get("sym"))]
        cid = next((x for x in listed if self.stock(x)), listed[0] if listed else "")
        if not cid:
            return "#home"
        return (f"#company={quote(T(self.cos[cid]['sym']), safe='')}&sec=market&board=sectors"
                + (f"&lsid={quote(self.id, safe='')}" if self.id else ""))

    # ── money ──
    def _end(self, link, side, i):
        """(key, name, html) of one end. A party outside the landscape is a plain label and never merged with another
        of the same wording: two "unnamed" parties need not be the same one."""
        cid = T(link.get(side))
        if cid in self.cos:
            return ("id", cid), self.nm(cid), self.co(cid)
        name = T(link.get(side + "_name")) or cid
        return (("name", f"{side}{i}"), name, esc(name)) if name else None

    def _links(self) -> list:
        out = []
        for i, k in enumerate(dicts(self.C.get("links"))):
            a, b = self._end(k, "from", i), self._end(k, "to", i)
            if a and b and a[0] != b[0]:
                out.append({"a": a, "b": b, "kind": T(k.get("kind")), "bn": pos(k.get("bn")), "tag": T(k.get("tag")),
                            "src": k.get("src"), "label": T(k.get("label")), "term": T(k.get("term")),
                            "mw": pos(k.get("mw")), "date": T(k.get("date"))})
        return sorted(out, key=lambda r: -(r["bn"] or 0))

    def contracts(self) -> list:
        return [r for r in self.links if r["kind"] in CONTRACTS]

    def payers(self) -> dict:
        """Who pays under the contracts that state an amount: rows largest first, each with its share, the total, how much
        of it is firm, and `lead`, the fewest payers (at most three) that sign half of it."""
        rows, valued = {}, [r for r in self.contracts() if r["bn"]]
        for r in valued:
            p = rows.setdefault(r["a"][0], {"key": r["a"][0], "name": r["a"][1], "html": r["a"][2], "to": r["b"][1],
                                            "bn": 0.0, "firm": 0.0, "n": 0, "tags": []})
            p["bn"] += r["bn"]
            p["firm"] += 0 if soft(r["tag"]) else r["bn"]
            p["n"] += 1
            p["tags"].append(r["tag"])
        tot = sum(p["bn"] for p in rows.values())
        out = sorted(rows.values(), key=lambda p: -p["bn"])
        for p in out:
            p["share"] = p["bn"] / tot
        lead, acc = [], 0.0
        for p in out[:3]:
            lead.append(p)
            acc += p["share"]
            if acc >= 0.5:
                break
        by = {t: sum(r["bn"] for r in valued if (r["tag"] if r["tag"] in TAGS else "") == t) for t in (*TAGS, "")}
        return {"rows": out, "total": tot, "n": len(valued), "blank": len(self.contracts()) - len(valued), "lead": lead,
                "lead_share": acc, "by": by}

    # ── the read, and who depends on one buyer ──
    def reads(self) -> list:
        """Companies with a read, smallest gap first (a sort by number, not a view)."""
        out = []
        for cid, c in self.cos.items():
            r = obj(c.get("read"))
            v = {k: r.get(k) if fin(r.get(k)) else None for k in ("needs", "has", "gap", "plan", "peak")}
            if v["needs"] is not None or v["has"] is not None:
                out.append(dict(v, id=cid, word=T(r.get("word")), est=r.get("est") is True, basis=T(r.get("basis")),
                                peak_d=T(r.get("peak_d"))))
        return sorted(out, key=lambda r: (r["gap"] is None, r["gap"] or 0))

    def read_fmt(self):
        return unit_fmt(obj(self.C.get("reads")).get("unit"))

    def conc(self) -> list:
        rows = [r for r in dicts(self.C.get("conc")) if T(r.get("id")) in self.cos and fin(r.get("share"))]
        return sorted(rows, key=lambda r: -r["share"])

    def moved(self) -> str:
        """'fell' when the companies drawn in the story are on average at least 20% below their 52-week highs, 'rose' when
        every one of them ends the chart above its start, else ''. Decided by the data, so it fits any sector's story."""
        st = obj(self.R.get("story"))
        off, ends = [], []
        for s in map(T, arr(st.get("lines"))):
            c = next((c for c in self.cos.values() if s and s in map(T, [c.get("sym"), *arr(c.get("alias"))])), None)
            if c is None:
                continue
            v, p = obj(c.get("live")).get("off_high"), arr(obj(st.get("paths")).get(s))
            off += [v] if fin(v) else []
            ends += [p[-1][1]] if p and isinstance(p[-1], list) and len(p[-1]) == 2 and fin(p[-1][1]) else []
        if off and sum(off) / len(off) <= -20:
            return "fell"
        return "rose" if ends and min(ends) > 100 else ""

    def past(self, row) -> bool:
        e = T(row.get("to")) or T(row.get("d"))
        return bool(self.updated and _ymd(e)) and e < self.updated[:len(e)]


# ═══════════════════════════════ charts ═══════════════════════════════
# No viewBox on the outer <svg>: x positions and widths are percentages, heights and text are pixels, so nothing shrinks
# on a phone. Curves sit in a nested <svg preserveAspectRatio="none"> whose strokes do not scale. No <title> inside:
# seo_extra's checker reads every <title> as the page's.
CSS = """
.lsr{--s2:#0f9aa8;--s3:#b23bc9}
@media (prefers-color-scheme:dark){.lsr{--s3:#b04fd0}}
.lsr h2,.lsr h3,.lsr details{scroll-margin-top:8px}
.lsr p{margin:6px 0}
.lsr figure{min-width:0}
.lsr figcaption{font-size:12px;color:var(--muted);line-height:1.5;margin-top:6px}
.lsr-nav{margin-top:10px}
.lsr-nav a{padding:4px 11px}
.lsr-svg{display:block;width:100%;overflow:visible}
.lsr-svg text{font-size:12px;fill:var(--text)}
.lsr-svg text.m{font-size:11px;fill:var(--muted)}
.lsr-svg text.v{font-weight:600;font-variant-numeric:tabular-nums}
.lsr-svg .q{font-style:italic}
.lsr-svg a text{fill:var(--accent)}
.lsr-svg .g{stroke:var(--border);stroke-width:1;fill:none}
.lsr-svg .b{stroke:var(--muted);stroke-width:1;fill:none}
.lsr-svg .f{fill:var(--accent)}
.lsr-svg .o{fill:var(--accent);fill-opacity:.08;stroke:var(--accent);stroke-width:1.2;stroke-dasharray:3 2}
.lsr-svg .r{stroke:var(--cvc-orange);stroke-width:1.6;stroke-dasharray:4 3;fill:none}
.lsr-svg text.rt{fill:var(--cvc-orange);font-size:11px}
.lsr-svg .p1{--c:var(--accent)} .lsr-svg .p2{--c:var(--s2)} .lsr-svg .p3{--c:var(--s3)} .lsr-svg .p0{--c:var(--grey-chip)}
.lsr-svg .fw{fill:var(--c);fill-opacity:.42}
.lsr-svg .fw.so{fill-opacity:.1;stroke:var(--c);stroke-width:1.2;stroke-dasharray:4 3;vector-effect:non-scaling-stroke}
.lsr-svg .nd{fill:var(--c)}
.lsr-svg .sp{stroke:var(--accent);stroke-width:4;stroke-opacity:.3}
.lsr-svg .dh{fill:var(--accent);stroke:var(--panel);stroke-width:2}
.lsr-svg .dn{fill:var(--panel);stroke:var(--accent);stroke-width:2.4}
.lsr-svg .dp{fill:var(--panel);stroke:var(--muted);stroke-width:1.6;stroke-dasharray:2.5 2}
.lsr-svg .bg{fill:var(--panel);stroke:var(--border);stroke-width:1}
.lsr-svg .bd{fill:var(--text)} .lsr-svg text.bn{fill:var(--panel);font-size:10.5px;font-weight:700}
.lsr-svg .ln{fill:none;stroke:var(--c);stroke-width:2;stroke-linejoin:round;vector-effect:non-scaling-stroke}
.lsr-svg .c1,.lsr-k .c1{--c:var(--accent)} .lsr-svg .c2,.lsr-k .c2{--c:var(--s2)} .lsr-svg .c3,.lsr-k .c3{--c:var(--s3)}
.lsr-svg .c4,.lsr-k .c4{--c:var(--text)} .lsr-svg .c0,.lsr-k .c0{--c:var(--cvc-orange)}
.lsr-svg .d1{stroke-dasharray:7 3} .lsr-svg .d2{stroke-dasharray:2 3}
.lsr-k{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12px;margin:6px 0}
.lsr-k i.ln{display:inline-block;width:20px;margin-right:5px;border-top:2px solid var(--c);vertical-align:3px}
.lsr-k i.ln.d1{border-top-style:dashed} .lsr-k i.ln.d2{border-top-style:dotted}
.lsr-k i.bx{display:inline-block;width:18px;height:9px;margin-right:5px;border-radius:2px;background:var(--accent)}
.lsr-k i.bx.o{background:none;border:1.2px dashed var(--accent)}
.lsr-k i.dt{display:inline-block;width:11px;height:11px;margin-right:5px;border-radius:50%;background:var(--accent);vertical-align:-1px}
.lsr-k i.dt.n{background:none;border:2.4px solid var(--accent)} .lsr-k i.dt.p{background:none;border:1.6px dashed var(--muted)}
.lsr-k i.rf{display:inline-block;width:20px;margin-right:5px;border-top:2px dashed var(--cvc-orange);vertical-align:3px}
.lsr-r,.lsr-g,.lsr-p,.lsr-e{display:inline-block;min-width:16px;margin-left:4px;padding:0 3px;border:1px solid transparent;border-radius:4px;background:var(--grey-chip-bg);color:var(--grey-chip);font:700 10px/14px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;text-align:center;vertical-align:1px}
.lsr-g{background:var(--blue-chip-bg);color:var(--blue-chip)}
.lsr-p{background:var(--amber-bg);color:var(--amber)}
.lsr-e{background:none;border:1px dashed var(--amber);color:var(--amber)}
.lsr-q{font-style:italic}
.lsr-src{font-size:11.5px}
.lsr-tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,160px),1fr));gap:8px;margin-top:10px}
.lsr-tile{border:1px solid var(--border);border-radius:8px;background:var(--panel);padding:8px 10px;min-width:0}
.lsr-tile b{display:block;font-size:19px;line-height:1.3;overflow-wrap:anywhere}
.lsr-tile b [class^=lsr-]{vertical-align:3px} .lsr-tile b .lsr-q{vertical-align:baseline}
.lsr-tile span.l{display:block;font-size:12px;color:var(--muted);line-height:1.4}
.lsr-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr));gap:10px;margin-top:8px}
.lsr-two{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));gap:10px;margin-top:8px;align-items:start}
.lsr-pan{min-width:0;border:1px solid var(--border);border-radius:8px;background:var(--panel);padding:9px 12px 10px}
.lsr-pan>h3{margin:0 0 2px;font-size:13px}
.lsr-pan>h3+.note{margin:0 0 6px}
.lsr-wide{max-width:900px}
.lsr-d{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,230px),1fr));gap:4px 18px;margin:4px 0 8px}
.lsr-d div{min-width:0} .lsr-d dt{font-size:11px;color:var(--muted)} .lsr-d dd{margin:0}
.lsr-m td:first-child,.lsr-m th:first-child{position:sticky;left:0;z-index:1;min-width:112px;max-width:170px;background:var(--panel);box-shadow:inset -1px 0 0 var(--row-border)}
.lsr-m th:first-child{background:var(--thead)}
.lsr-m .lsr-w,.lsr-m .lsr-x{display:inline-block;min-width:190px;max-width:300px;white-space:normal;text-align:left}
.lsr-m .lsr-x{min-width:118px;max-width:170px;text-align:right}
.lsr-m .chip{white-space:nowrap}
.lsr-pan ul{margin:8px 0 0;padding-left:16px}
.lsr-b{display:block;margin:-2px -4px;padding:2px 4px;border-radius:3px;background:linear-gradient(90deg,var(--accent-soft) var(--w),transparent var(--w))}
.lsr details{border:1px solid var(--border);border-radius:8px;background:var(--panel);margin-top:8px;padding:0 12px}
.lsr summary{cursor:pointer;padding:8px 0;line-height:1.45}
.lsr details[open]{padding-bottom:10px}
.lsr-co ul,.lsr-deb ul{margin:4px 0;padding-left:18px} .lsr-co li,.lsr-ev li,.lsr-rk li{margin:3px 0}
.lsr-ev,.lsr-rk{margin:8px 0;padding-left:26px;line-height:1.5} .lsr-rk{columns:2 300px;column-gap:28px}
.lsr-rk li{break-inside:avoid}
@media (max-width:560px){.lsr-m td:first-child,.lsr-m th:first-child{max-width:124px}.lsr-mx td:nth-child(2),.lsr-mx th:nth-child(2){display:none}}
"""


def _p(v) -> str:
    return trim(f"{v:.2f}") + "%"


def _svg(h, body, label, links=False) -> str:
    """links: the picture holds links, so it must not be announced as one flat image."""
    return (f'<svg class="lsr-svg" width="100%" height="{h:.0f}" role="{"group" if links else "img"}" '
            f'aria-label="{esc(label)}">{body}</svg>')


def _text(x, y, s, cls="", anchor="", dx=0) -> str:
    """x is a percentage, y and dx are pixels; s is already escaped."""
    return (f'<text x="{_p(x)}" y="{y:.1f}"' + (f' dx="{dx}"' if dx else "") + (f' class="{cls}"' if cls else "")
            + (f' text-anchor="{anchor}"' if anchor else "") + f">{s}</text>")


def _linked(href, inner) -> str:
    return f'<a href="{esc(href)}">{inner}</a>' if href else inner


def decades(lo, hi):
    """Powers of ten around the data; the lowest one sits below it, so every bar has some length."""
    a, b = math.floor(math.log10(lo) - 1e-9), math.ceil(math.log10(hi) - 1e-9)
    return [10.0 ** k for k in range(a, max(b, a + 1) + 1)]


def log_ticks(lo, hi, most=6):
    """1-2-5 steps inside [lo, hi], thinned to whole decades when there are too many."""
    ks = range(math.floor(math.log10(lo)), math.ceil(math.log10(hi)) + 1)
    for steps in ((1, 2, 5), (1, 3), (1,)):
        t = [m * 10.0 ** k for k in ks for m in steps if lo <= m * 10.0 ** k <= hi]
        if len(t) <= most:
            break
    return t


class Scale:
    """A value's position in percent between x0 and x1."""

    def __init__(self, lo, hi, log=False, x0=0.0, x1=100.0):
        self.lo, self.hi, self.log, self.x0, self.x1 = lo, hi if hi > lo else lo + 1, log, x0, x1

    def __call__(self, v):
        if self.log:
            f = (math.log10(max(v, 1e-12)) - math.log10(self.lo)) / (math.log10(self.hi) - math.log10(self.lo))
        else:
            f = (v - self.lo) / (self.hi - self.lo)
        return self.x0 + min(max(f, 0.0), 1.0) * (self.x1 - self.x0)


def meters_svg(rows, scale, *, ticks=(), tfmt=plain, ref=None, label="") -> str:
    """Bars under their own text line, so names and values have the full width on any screen.
    rows: {name, href, right, soft, a, s, b}: the bar runs from a (default: the axis start) to b, solid up to s and
    hollow after it; b None = no bar. ref: (value, text), a dashed orange mark beside every bar."""
    if not rows:
        return ""
    rh, top = 34, 18 if ref else 0
    hgt = top + rh * len(rows) + (18 if len(ticks) else 0)
    o = []
    for i, t in enumerate(ticks):
        x = scale(t)
        o.append(f'<line x1="{_p(x)}" x2="{_p(x)}" y1="{top}" y2="{hgt - 16}" class="g"/>'
                 + _text(x, hgt - 3, esc(tfmt(t)), "m", "start" if x < 4 else "end" if x > 96 else "middle"))
    if ref:
        x = scale(ref[0])
        o.append(_text(x, 11, esc(ref[1]), "rt", "start" if x < 55 else "end"))
    for i, r in enumerate(rows):
        y = top + i * rh
        o.append(_linked(r.get("href"), _text(0, y + 13, esc(cut(r["name"], 40))))
                 + _text(100, y + 13, esc(r.get("right") or ""), "v q" if r.get("soft") else "v", "end"))
        if fin(r.get("b")):
            x0 = scale(r["a"]) if fin(r.get("a")) else scale.x0
            x1 = max(scale(r["b"]), x0 + 0.8)
            xs = min(max(scale(r["s"]), x0), x1) if fin(r.get("s")) else x0
            xs = x1 if fin(r.get("s")) and r["s"] >= r["b"] else xs
            if xs > x0:
                o.append(f'<rect x="{_p(x0)}" y="{y + 19}" width="{_p(xs - x0)}" height="8" rx="2" class="f"/>')
            if x1 > xs:
                o.append(f'<rect x="{_p(xs)}" y="{y + 19}" width="{_p(x1 - xs)}" height="8" rx="2" class="o"/>')
        if ref:
            x = scale(ref[0])
            o.append(f'<line x1="{_p(x)}" x2="{_p(x)}" y1="{y + 16}" y2="{y + 30}" class="r"/>')
    return _svg(hgt, "".join(o), label, any(r.get("href") for r in rows))


def flows_svg(rows, left_text, lead, href, label="") -> str:
    """The money map: payers left, who they pay right, each ribbon as thick as its amount. rows: contracts with an
    amount, largest first; left_text {payer key: line}; lead: the payer keys drawn in their own colour."""
    if len(rows) < 2:
        return ""
    k = 430.0 / sum(r["bn"] for r in rows)
    thick = {id(r): max(1.5, r["bn"] * k) for r in rows}
    lefts = sorted(dict.fromkeys(r["a"][0] for r in rows), key=lambda x: -sum(r["bn"] for r in rows if r["a"][0] == x))
    rank = {x: i for i, x in enumerate(lefts)}

    def pull(x):                                               # the average place of a receiver's payers: fewer crossings
        rs = [r for r in rows if r["b"][0] == x]
        return sum(rank[r["a"][0]] * r["bn"] for r in rs) / sum(r["bn"] for r in rs), -sum(r["bn"] for r in rs)
    rights = sorted(dict.fromkeys(r["b"][0] for r in rows), key=pull)      # dict, not set: the same order on every run
    place = {x: i for i, x in enumerate(rights)}
    names = {r["a"][0]: r["a"][1] for r in rows}
    names.update({r["b"][0]: r["b"][1] for r in rows})

    def wrap2(s):
        w = textwrap.wrap(s, 17) or [s]
        return w if len(w) <= 2 else [w[0], cut(" ".join(w[1:]), 16)]

    def amounts(x):
        rs = sorted((r for r in rows if r["b"][0] == x), key=lambda r: rank[r["a"][0]])
        out = [""]
        for i, r in enumerate(rs):
            bit = usd_b(r["bn"]) + (f" {r['tag']}" if r["tag"] in ("P", "E") else "") + (" +" if i < len(rs) - 1 else "")
            if out[-1] and len(out[-1]) + len(bit) >= 16:
                out.append(bit)
            else:
                out[-1] = (out[-1] + " " + bit).strip()
        weak = weakest(r["tag"] for r in rs)
        return out if len(out) <= 2 else [f"{len(rs)} contracts", usd_b(sum(r["bn"] for r in rs)) + (f" {weak}" if weak in ("P", "E") else "")]

    sub = {("b", x): amounts(x) for x in rights}
    sub.update({("a", x): [left_text.get(x, "")] for x in lefts})

    def slots(keys, side):
        out, y = {}, 0.0
        for x in keys:
            flow = sum(thick[id(r)] for r in rows if r[side][0] == x)
            h = max(flow, 14.0 * (len(wrap2(names[x])) + len(sub[side, x])) + 4)
            out[x] = [y, h, flow]
            y += h + 8
        return out, y - 8
    ls, lh = slots(lefts, "a")
    rt, rh = slots(rights, "b")
    hgt = max(lh, rh)
    for sl, tot in ((ls, lh), (rt, rh)):                       # spread the shorter side over the same height
        pad = (hgt - tot) / (len(sl) + 1) if tot < hgt else 0.0
        for i, v in enumerate(sl.values()):
            v[0] += pad * (i + 1)
    X0, X1 = 30.0, 66.0

    def cls(x):
        return f"p{lead.index(x) + 1}" if x in lead[:3] else "p0"
    o, rib = [], []
    cur_a = {x: v[0] + (v[1] - v[2]) / 2 for x, v in ls.items()}
    cur_b = {x: v[0] + (v[1] - v[2]) / 2 for x, v in rt.items()}
    start, stop = {}, {}
    for r in sorted(rows, key=lambda r: (rank[r["a"][0]], place[r["b"][0]], -r["bn"])):
        start[id(r)] = cur_a[r["a"][0]]
        cur_a[r["a"][0]] += thick[id(r)]
    for r in sorted(rows, key=lambda r: (place[r["b"][0]], rank[r["a"][0]], -r["bn"])):
        stop[id(r)] = cur_b[r["b"][0]]
        cur_b[r["b"][0]] += thick[id(r)]
    for r in rows:
        t, y0, y1 = thick[id(r)], start[id(r)], stop[id(r)]
        rib.append(f'<path class="fw {cls(r["a"][0])}{" so" if soft(r["tag"]) else ""}" d="M0,{y0:.1f} C50,{y0:.1f} 50,{y1:.1f} '
                   f'100,{y1:.1f} L100,{y1 + t:.1f} C50,{y1 + t:.1f} 50,{y0 + t:.1f} 0,{y0 + t:.1f} Z"/>')
    o.append(f'<svg x="{_p(X0)}" y="0" width="{_p(X1 - X0)}" height="{hgt:.0f}" viewBox="0 0 100 {hgt:.0f}" '
             f'preserveAspectRatio="none">{"".join(rib)}</svg>')

    def node(x, v, right):
        mid, nl, sl = v[0] + v[1] / 2, wrap2(names[x]), sub["b" if right else "a", x]
        y = mid - 7 * (len(nl) + len(sl)) + 11
        anchor, dx, px = ("start", 8, X1) if right else ("end", -8, X0)
        bar = (f'<rect x="{_p(px)}" y="{v[0] + (v[1] - v[2]) / 2:.1f}" width="4" height="{max(v[2], 2):.1f}" '
               f'class="nd {"p0" if right else cls(x)}"' + ("" if right else ' transform="translate(-4 0)"') + "/>")
        t = "".join(_text(px, y + 14 * i, esc(x_), "", anchor, dx) for i, x_ in enumerate(nl))
        return bar + _linked(href(x), t) + "".join(_text(px, y + 14 * (len(nl) + i), esc(x_), "m v", anchor, dx) for i, x_ in enumerate(sl))
    o += [node(x, v, False) for x, v in ls.items()] + [node(x, v, True) for x, v in rt.items()]
    return _svg(hgt, "".join(o), label, True)


def needs_svg(rows, f, floor=None, label="") -> str:
    """Each company's line from what it delivers (filled dot) to what its price needs (ring), with the need at the year's
    high (dashed ring). On the log scale used for positive numbers, equal distances are equal percentage gaps.
    floor: (value, text), drawn beside each line. Returns (svg, is_log)."""
    vals = [r[k] for r in rows for k in ("needs", "has", "peak") if r[k] is not None] + ([floor[0]] if floor else [])
    if not rows or not vals:
        return "", False
    log = min(vals) > 0
    if log:
        lo, hi = min(vals) / 1.15, max(vals) * 1.15
        ticks = log_ticks(lo, hi, 5)
    else:
        lo, hi = min(0, min(vals)), max(0, max(vals)) * 1.05 or 1.0
        ticks = K.nice_ticks(lo, hi, 5)
    X = Scale(lo, hi, log, 2, 98)
    top, rh = 20 if floor else 4, 58
    hgt = top + rh * len(rows) + 18
    o = [f'<line x1="{_p(X(t))}" x2="{_p(X(t))}" y1="{top}" y2="{hgt - 16}" class="g"/>'
         + _text(X(t), hgt - 3, esc(f(t)), "m", "middle") for t in ticks]
    if floor:
        x = X(floor[0])
        o.append(_text(x, 12, esc(floor[1]), "rt", "start" if x < 55 else "end"))
    for i, r in enumerate(rows):
        y = top + i * rh
        ym = y + 44
        bits = [(word, r[k], est) for word, k, est in (("needs", "needs", True), ("delivers", "has", r["est"]), ("peak", "peak", True))
                if r[k] is not None]
        bits = [f'<tspan class="q">{w} {esc(f(v))} E</tspan>' if est else f"{w} {esc(f(v))}" for w, v, est in bits]
        o.append(_linked(r["href"], _text(0, y + 14, esc(cut(r["name"], 26))))
                 + _text(100, y + 14, esc(" ".join(x for x in (gap_txt(r["gap"]), r["word"]) if x) or "n/a"), "v q", "end")
                 + _text(0, y + 30, " · ".join(bits), "m"))
        known = [r[k] for k in ("needs", "has", "peak") if r[k] is not None]
        o.append(f'<line x1="{_p(X(min(known)))}" x2="{_p(X(max(known)))}" y1="{ym}" y2="{ym}" class="b"/>')
        if r["needs"] is not None and r["has"] is not None:
            o.append(f'<line x1="{_p(X(r["has"]))}" x2="{_p(X(r["needs"]))}" y1="{ym}" y2="{ym}" class="sp"/>')
        if floor:
            o.append(f'<line x1="{_p(X(floor[0]))}" x2="{_p(X(floor[0]))}" y1="{ym - 9}" y2="{ym + 9}" class="r"/>')
        for key, c, rad in (("peak", "dp", 5), ("has", "dh", 5.5), ("needs", "dn", 5)):
            if r[key] is not None:
                o.append(f'<circle cx="{_p(X(r[key]))}" cy="{ym}" r="{rad}" class="{c}"/>')
    return _svg(hgt, "".join(o), label, True), log


def risk_svg(pts, quads, xl, yl, label="") -> str:
    """Numbered dots on a 0–10 by 0–10 map; the names and reasons are the numbered list beside it."""
    q = [(textwrap.wrap(x, 22) or [""])[:2] for x in ([T(x) for x in arr(quads)[:4]] + [""] * 4)[:4]]
    up, dn = 14 * max(len(q[0]), len(q[1])), 14 * max(len(q[2]), len(q[3]))
    L, R, top, ph = 1.0, 99.0, 20 + up, 290
    X, hgt = Scale(0, 10, False, L + 4, R - 4), top + ph + dn + 22

    def corner(lines, x, y, anchor=""):
        return "".join(_text(x, y + 14 * i, esc(t), "v", anchor) for i, t in enumerate(lines))
    o = [f'<rect x="{_p(L)}" y="{top}" width="{_p(R - L)}" height="{ph}" class="bg"/>',
         f'<line x1="50%" x2="50%" y1="{top}" y2="{top + ph}" class="g"/>',
         f'<line x1="{_p(L)}" x2="{_p(R)}" y1="{top + ph / 2}" y2="{top + ph / 2}" class="g"/>',
         _text(L, 11, "↑ " + esc(yl) if yl else "", "m"),
         corner(q[0], L, top - 6 - 14 * (len(q[0]) - 1)), corner(q[1], R, top - 6 - 14 * (len(q[1]) - 1), "end"),
         corner(q[2], L, top + ph + 15), corner(q[3], R, top + ph + 15, "end"),
         _text(R, hgt - 4, (esc(xl) + " →") if xl else "", "m", "end")]
    for i, p in enumerate(pts, 1):
        y = top + 12 + (10 - min(max(p["y"], 0), 10)) / 10 * (ph - 24)
        o.append(f'<circle cx="{_p(X(p["x"]))}" cy="{y:.1f}" r="9" class="dh"/>'
                 f'<text x="{_p(X(p["x"]))}" y="{y + 3.6:.1f}" text-anchor="middle" class="bn">{i}</text>')
    return _svg(hgt, "".join(o), label)


def lean_svg(rows, label="") -> str:
    """One dot per debate between the two cases. rows: (question, 0–1, words)."""
    if not rows:
        return ""
    top, rh = 20, 40
    X, hgt = Scale(0, 1, False, 2, 98), top + rh * len(rows)
    o = [_text(0, 12, "← bull case", "m"), _text(50, 12, "even", "m", "middle"), _text(100, 12, "bear case →", "m", "end")]
    for i, (q, lean, words) in enumerate(rows):
        y = top + i * rh
        o.append(_text(0, y + 14, esc(cut(q, 38))) + _text(100, y + 14, esc(words), "m", "end")
                 + f'<line x1="2%" x2="98%" y1="{y + 27}" y2="{y + 27}" class="b"/>'
                   f'<line x1="50%" x2="50%" y1="{y + 22}" y2="{y + 32}" class="b"/>'
                   f'<circle cx="{_p(X(lean))}" cy="{y + 27}" r="5.5" class="dh"/>')
    return _svg(hgt, "".join(o), label)


def story_svg(lines, events, label="") -> str:
    """Index lines (100 = the first day) with numbered events. lines: (symbol, [(date, index)], css classes);
    events: (number, date). Badges are spread out along the top and joined to their own dates."""
    days = [d for _, p, _ in lines for d, _ in p]
    vals = [v for _, p, _ in lines for _, v in p]
    if not days:
        return ""
    d0, d1 = min(days), max(days)
    span = max(1, (dt.date.fromisoformat(d1) - dt.date.fromisoformat(d0)).days)
    lo, hi = min(vals + [100.0]), max(vals + [100.0])
    pad = (hi - lo) * 0.06 or 1.0
    lo, hi = max(0.0, lo - pad), hi + pad
    right = min(30.0, max(12.0, (max(len(s) for s, _, _ in lines) * 8 + 16) / 3.3))     # label px, as % of a 330 px phone chart
    L, R, top, ph = 9.0, 100.0 - right, 46 if events else 8, 250
    hgt = top + ph + 20

    def fx(d):
        return (dt.date.fromisoformat(d) - dt.date.fromisoformat(d0)).days / span

    def Y(v):
        return top + (hi - v) / (hi - lo) * ph
    o = []
    for t in K.nice_ticks(lo, hi, 5):
        o.append(f'<line x1="{_p(L)}" x2="{_p(R)}" y1="{Y(t):.1f}" y2="{Y(t):.1f}" class="{"b" if t == 100 else "g"}"/>'
                 + _text(L, Y(t) + 4, f"{t:g}", "m", "end", -5))
    if not any(t == 100 for t in K.nice_ticks(lo, hi, 5)):
        o.append(f'<line x1="{_p(L)}" x2="{_p(R)}" y1="{Y(100):.1f}" y2="{Y(100):.1f}" class="b"/>')
    o.append(_text(L, hgt - 4, esc(day(d0)), "m") + _text(R, hgt - 4, esc(day(d1)), "m", "end"))
    ev = sorted((L + fx(d) * (R - L), n) for n, d in events if d0 <= d <= d1)
    step, at = 5.6, [x for x, _ in ev]                          # 5.6% of a 355 px phone chart = 20 px, a badge is 18
    for i in range(1, len(at)):
        at[i] = max(at[i], at[i - 1] + step)
    if at and at[-1] > R:
        at[-1] = R
        for i in range(len(at) - 2, -1, -1):
            at[i] = min(at[i], at[i + 1] - step)
    for (x, n), b in zip(ev, at):
        o.append(f'<line x1="{_p(b)}" x2="{_p(x)}" y1="20" y2="{top - 6}" class="b"/>'
                 f'<line x1="{_p(x)}" x2="{_p(x)}" y1="{top - 6}" y2="{top + ph}" class="g"/>'
                 f'<circle cx="{_p(b)}" cy="11" r="9" class="bd"/>'
                 f'<text x="{_p(b)}" y="14.8" text-anchor="middle" class="bn">{n}</text>')
    paths, ends = [], []
    for s, p, c in lines:
        xy = [(round(1000 * fx(d)), round(10 * (Y(v) - top))) for d, v in p]
        steps = " ".join(f"{b[0] - a[0]},{(b[1] - a[1]) / 10:g}" for a, b in zip(xy, xy[1:]))    # relative steps, whole grid units: no drift
        paths.append(f'<path class="ln {c}" d="M{xy[0][0]},{xy[0][1] / 10:g}l{steps}"/>')
        ends.append([Y(p[-1][1]), s, L + fx(p[-1][0]) * (R - L), c])
    o.append(f'<svg x="{_p(L)}" y="{top}" width="{_p(R - L)}" height="{ph}" viewBox="0 0 1000 {ph}" '
             f'preserveAspectRatio="none" overflow="visible">{"".join(paths)}</svg>')
    ends.sort()
    ys = [e[0] for e in ends]
    for i in range(1, len(ys)):
        ys[i] = max(ys[i], ys[i - 1] + 14)
    if ys and ys[-1] > top + ph:
        ys[-1] = top + ph
        for i in range(len(ys) - 2, -1, -1):
            ys[i] = min(ys[i], ys[i + 1] - 14)
    for (y, s, x, c), yl in zip(ends, ys):
        o.append(f'<line x1="{_p(x)}" x2="{_p(R + 1.6)}" y1="{y:.1f}" y2="{yl:.1f}" class="ln {c}" style="stroke-width:1;stroke-dasharray:none"/>'
                 + _text(R + 1.6, yl + 4, esc(s), "v", "", 3))
    return _svg(hgt, "".join(o), label)


# ═══════════════════════════════ blocks ═══════════════════════════════
def h2(sid, head) -> str:
    return f'<h2 id="lsr-{sid}">{esc(head)}</h2>'


def note(s) -> str:
    return f'<p class="note">{esc(s)}</p>' if s else ""


def panel(head, inner, sub="") -> str:
    return f'<div class="lsr-pan"><h3>{esc(head)}</h3>{note(sub)}{inner}</div>' if inner else ""


def attr(name, v) -> str:
    return f' {name}="{v}"' if v else ""


def fold(summary, inner, cls="", sid="") -> str:
    """Text behind a tap that stays in the page. summary is escaped HTML."""
    return f"<details{attr('class', cls)}{attr('id', sid)}><summary>{summary}</summary>{inner}</details>" if inner else ""


def ul(items, cls="") -> str:
    items = [x for x in items if x]
    return f"<ul{attr('class', cls)}>" + "".join(f"<li>{x}</li>" for x in items) + "</ul>" if items else ""


def tbl(head, rows, left=1, cap="", cls="") -> str:
    """A site table whose first column stays put while the rest scrolls. Its caption is text above it, so it wraps on a
    phone. head and rows are HTML, cap is plain text."""
    return note(cap) + f'<div class="lsr-m{" " + cls if cls else ""}">{K.table(head, rows, left_cols=left)}</div>' if rows else ""


def tiles_html(tiles) -> str:
    out = []
    for t in dicts(tiles):
        v, tag = T(t.get("v")), T(t.get("tag"))
        if v:
            out.append(f'<div class="lsr-tile"><b>{val(v, tag)}{chip(tag, t.get("src"))}</b>'
                       f'<span class="l">{esc(T(t.get("l")))}</span></div>')
    return f'<div class="lsr-tiles">{"".join(out)}</div>' if out else ""


def legend_html() -> str:
    tags = "".join(f"<span>{chip(t)} {esc(w.lower())}: {esc(more)}</span>" for t, (w, more) in TAGS.items())
    return (f'<div class="lsr-k" id="lsr-tags">{tags}</div><div class="lsr-k"><span><i class="bx"></i>solid: reported, guided, or '
            'today\'s price</span><span><i class="bx o"></i>hollow: press, our estimate, a forecast, or no tag of its own</span>'
            '<span><i class="rf"></i>reference line</span></div>')


def fact_text(F, f) -> str:
    """A fact's own words when it has them (they qualify the number), else its number; '' when not disclosed."""
    return show(f, T(F.get("t"))) or show(f, F.get("v"))


def fact_html(F, f, full=True) -> str:
    """full: link the tag to the source and put the basis in its tooltip (the company list prints both as text)."""
    t = fact_text(F, f)
    tag = T(F.get("tag"))
    if not t or t.lower() == "not disclosed":
        return '<span class="note">not disclosed</span>'
    return val(t, tag) + (chip(tag, F.get("src"), tip_of(F)) if full else chip(tag))


def figures(c, lay) -> list:
    """Every fact a company carries, with its basis in words, grouped by source so each source is linked once."""
    labs, facts = {}, dict(obj(c.get("facts")))
    for col in dicts(lay.get("cols")):
        if col.get("from") == "fact":
            labs[T(col.get("k"))] = (T(col.get("lab")), T(col.get("f")))
    for col in dicts(lay.get("cols")):                         # a ratio's input that has no column of its own
        for k in map(T, (obj(col.get("calc")).get("num"), obj(col.get("calc")).get("den"))):
            if k in facts and k not in labs:
                labs[k] = (f"Used in {T(col.get('lab'))}", "")
    if "last_value" not in facts and obj(c.get("value")):
        facts["last_value"], labs["last_value"] = c["value"], ("Latest funding round", "usd_b")
    by = {}
    for k, F in facts.items():
        F = obj(F)
        lab, f = labs.get(k) or (k.replace("_", " ").capitalize(), "")
        if not f and fin(F.get("v")) and not T(F.get("t")):
            F = dict(F, t=in_unit(F["v"], F.get("unit")))
        if fact_text(F, f) or tip_of(F):
            by.setdefault(url(F.get("src")), []).append(
                f"{esc(lab)}: {fact_html(F, f, False)}" + (f' <span class="note">({esc(tip_of(F))})</span>' if tip_of(F) else ""))
    return ["; ".join(x) + (f". {source(u, host(u))}" if u else "") for u, x in by.items()]


# ── verdict and facts ──
def lead_text(S) -> str:
    """'A $710.4B (41%) and B $665.1B (38%)': the payers that sign the most, with their shares."""
    P = S.payers()
    return join(f"{p['name']} {usd_b(p['bn'])} ({pct(100 * p['share'], 0)})" for p in P["lead"])


def total_text(S) -> str:
    P = S.payers()
    by = P["by"]
    firm, parts = by["R"] + by["G"], []
    if firm:
        parts.append(f"{usd_b(firm)} is reported" + (" or guided" if by["G"] else ""))
    for t, w in (("P", "press"), ("E", "our estimate"), ("", "untagged")):
        if by[t]:
            parts.append(f"{usd_b(by[t])} is {w}" if not parts else f"{usd_b(by[t])} {w}")
    return (f"{usd_b(P['total'])} in {count(P['n'], 'contract')} with a stated amount (our sum)"
            + (f": {join(parts)}" if parts else ""))


def reads_text(S) -> list:
    """Each company's read in words, smallest gap first: every figure also appears in the table on the page."""
    f, out = S.read_fmt(), []
    for r in S.reads():
        bits = [f"needs {f(r['needs'])}" if r["needs"] is not None else "",
                f"delivers {f(r['has'])}{said('E') if r['est'] else ''}" if r["has"] is not None else ""]
        g = " ".join(x for x in (f"gap {gap_txt(r['gap'])}" if r["gap"] is not None else "", f"({r['word']})" if r["word"] else "") if x)
        out.append(f"{S.nm(r['id'])} " + ", ".join(x for x in (*bits, g) if x))
    return out


def conc_text(S, n=3) -> str:
    return join(f"{S.nm(T(r['id']))} {pct(r['share'])}{said(T(r.get('tag')))}" for r in S.conc()[:n])


def next_dates(S, n) -> list:
    return [r for r in dicts(S.R.get("dates")) if T(r.get("t")) and not S.past(r)][:n]


def status(r) -> str:
    return "confirmed" if r.get("ok") is True else "not confirmed"


def verdict_html(S) -> str:
    v = obj(S.C.get("verdict"))
    P = S.payers()
    facts = []
    if T(v.get("head")) or T(v.get("text")):
        facts.append((f"<b>{esc(end(v.get('head')))}</b> " if T(v.get("head")) else "") + esc(T(v.get("text"))))
    facts.append(f"<b>{count(len(S.cos), 'company', 'companies')} in {count(len(S.layers), 'layer')}:</b> "
                 + " · ".join(f'<a href="#{S.lay_anchor[T(lay.get("id"))]}">{esc(T(lay.get("label")) or T(lay.get("id")))}</a> {len(cs)}'
                              for lay, cs in S.layers) + ".")
    if P["lead"] and P["total"]:
        facts.append(f"<b>{esc(join(p['name'] for p in P['lead']))} {'signs' if len(P['lead']) == 1 else 'sign'} "
                     f"{pct(100 * P['lead_share'], 0)} of the contract value named here:</b> {esc(lead_text(S))}, out of "
                     f"{esc(total_text(S))}. <a href=\"#lsr-money\">Who pays whom →</a>")
    if S.reads():
        rd = obj(S.C.get("reads"))
        facts.append(f"<b>{esc(T(rd.get('title')) or 'What prices need against what companies deliver')}"
                     + (f" ({esc(T(rd.get('unit')))})" if T(rd.get("unit")) else "") + f":</b> {esc('; '.join(reads_text(S)))}. "
                     "The needs are our calculation. <a href=\"#lsr-needs\">See the chart →</a>")
    if S.conc():
        facts.append(f"<b>Most dependent on one buyer:</b> {esc(conc_text(S))}. "
                     '<a href="#lsr-depend">What each share measures →</a>')
    nd = next_dates(S, 1)
    if nd:
        facts.append(f"<b>Next date:</b> {esc(day(nd[0].get('d'), nd[0].get('to')))}, {esc(T(nd[0].get('t')))} ({status(nd[0])}).")
    dates = [f"Research checked {day(S.research)}" if S.research else "",
             f"share prices, market values and everything worked out from them use the {day(S.prices)} close" if S.prices else ""]
    dates = "; ".join(x for x in dates if x)
    return ('<ul class="facts" id="lsr-verdict">' + "".join(f"<li>{x}</li>" for x in facts) + "</ul>" + tiles_html(v.get("tiles"))
            + note(end(dates[:1].upper() + dates[1:]) + " A figure that covers another period says so." if dates else ""))


# ── the map and the layers ──
KIND = {"ev": "EV", "mcap": "cap", "value": "round"}


def size_row(S, cid) -> dict:
    c = S.cos[cid]
    z = obj(c.get("size"))
    v, kind = pos(z.get("v")), T(z.get("kind"))
    row = {"name": S.nm(cid), "href": S.href(cid), "b": v, "v": v or 0}
    if v is None:
        return dict(row, right="size not known", soft=True)
    part = obj(c.get("value")) if kind == "value" else obj(c.get("carve"))
    tag = (T(part.get("tag")) or "E") if kind == "value" or fin(part.get("v")) or T(z.get("note")) else "R"
    return dict(row, soft=soft(tag), s=None if soft(tag) else v,
                right=" ".join(x for x in ((cap if kind == "mcap" else usd_b)(v), KIND.get(kind, ""), tag if soft(tag) else "") if x))


def map_html(S) -> str:
    if not S.cos:
        return ""
    sizes = [pos(obj(c.get("size")).get("v")) for c in S.cos.values()]
    sizes = [v for v in sizes if v]
    ticks = decades(min(sizes), max(sizes)) if sizes else [1.0, 10.0]
    X = Scale(ticks[0], ticks[-1], True)
    pans, notes = [], []
    for lay, cs in S.layers:
        rows = sorted((size_row(S, T(c["id"])) for c in cs), key=lambda r: -r["v"])
        lab = T(lay.get("label")) or T(lay.get("id"))
        pans.append(panel(f"{lab} ({len(cs)})", meters_svg(rows, X, ticks=ticks if sizes else (), tfmt=usd_b,
                                                           label=f"{lab}: size of each company, log scale"),
                          T(lay.get("pay")) and "Paid: " + T(lay.get("pay"))))
        notes += [f"{T(c['name'])}: {end(obj(c.get('size')).get('note'))}" for c in cs if T(obj(c.get("size")).get("note"))]
    asof = f" at the {day(S.prices)} close" if S.prices else ""
    return (h2("map", "The whole landscape") + f'<figure id="lsr-fig-map"><div class="lsr-grid">{"".join(pans)}</div>'
            f"<figcaption>Bars use one log scale on every panel: each gridline is 10 times the one before it, so small companies stay "
            f"visible beside very large ones. EV is enterprise value (market value plus net debt and similar claims){esc(asof)}; cap is "
            "market value; round is the latest private funding round shown in the data. A hollow bar is a press figure or an estimate. "
            + esc(" ".join(notes)) + "</figcaption></figure>")


def calc_tag(c, col) -> str:
    """A ratio is only as firm as its weakest ledger input. Built from reported figures and prices only, it needs no tag."""
    facts, live, calc = obj(c.get("facts")), obj(c.get("live")), obj(col.get("calc"))
    keys = [k for k in (T(calc.get("num")), T(calc.get("den"))) if k and k not in live]
    t = weakest(T(obj(facts.get(k)).get("tag")) for k in keys)
    return "" if t == "R" else t


def cell(c, col):
    """(html, number) of one matrix cell. The number sorts the rows and sizes the bar; words have none."""
    k, how, f = T(col.get("k")), T(col.get("from")), T(col.get("f"))
    cells = obj(c.get("cells"))
    if how == "fact":
        F = obj(obj(c.get("facts")).get(k))
        h = fact_html(F, f)
        return (f'<span class="lsr-x">{h}</span>' if len(fact_text(F, f)) > 16 else h), F.get("v") if fin(F.get("v")) else None
    if how == "read":
        r = obj(c.get("read"))
        v = r.get(k, cells.get(k))
        text = gap_txt(v) if k == "gap" else show(f, v)
        tag = "E" if k in READ_OURS or r.get("est") is True else ""
        return (val(text, tag) + (chip(tag, tip=T(r.get("basis"))) if k == "has" else "") if text else "n/a"), v if fin(v) else None
    v = cells.get(k) if how == "calc" else obj(c.get("live")).get(k, cells.get(k))
    text = show(f, v, k if how == "live" else "")
    tag = calc_tag(c, col) if how == "calc" else ""
    return (val(text, tag) + chip(tag, tip="worked out from a figure with this tag") if text else "n/a"), v if fin(v) else None


def matrix(S, lay, cs) -> str:
    cols = [c for c in dicts(lay.get("cols")) if T(c.get("k"))]
    grid = {T(c["id"]): [cell(c, col) for col in cols] for c in cs}
    sk = T(obj(lay.get("sort")).get("k"))
    up = T(obj(lay.get("sort")).get("dir")) == "asc"

    def by(c):
        v = next((grid[T(c["id"])][i][1] for i, col in enumerate(cols) if T(col["k"]) == sk), obj(c.get("live")).get(sk))
        return (not fin(v), (v if up else -v) if fin(v) else 0)
    order = sorted(cs, key=by) if sk else list(cs)
    top = [max([abs(grid[i][j][1]) for i in grid if grid[i][j][1] is not None], default=0) for j in range(len(cols))]
    rows = []
    for c in order:
        cid = T(c["id"])
        sym = T(c.get("sym"))
        out = [S.co(cid) + ("" if sym == T(c.get("name")) else f' <span class="note">{esc(sym or "private")}</span>'),
               f'<span class="lsr-w">{esc(T(c.get("role")))}</span>']
        for j, col in enumerate(cols):
            h, v = grid[cid][j]
            if col.get("bar") is True and v is not None and v > 0 and top[j]:
                h = f'<span class="lsr-b" style="--w:{100 * v / top[j]:.0f}%">{h}</span>'
            out.append(h)
        rows.append(out)
    lab = {T(c["k"]): T(c.get("lab")) or T(c["k"]) for c in cols}
    head = ["Company", "What it does"]
    for c in cols:
        ours = c.get("from") == "read" and T(c["k"]) in READ_OURS
        head.append(esc(lab[T(c["k"])]) + (chip("E", tip="our calculation from the share price") if ours else ""))
    cap = [f"Sorted by {lab[sk]}, {'smallest' if up else 'largest'} first." if sk in lab and len(cs) > 1 else ""]
    live = [lab[T(c["k"])] for c in cols if c.get("from") == "live"]
    calc = [lab[T(c["k"])] for c in cols if c.get("from") == "calc"]
    if live and S.prices:
        cap.append(f"{join(live)}: {day(S.prices)} close.")
    if calc:
        cap.append(f"Worked out here: {join(calc)}.")
    return tbl(head, rows, 2, " ".join(x for x in cap if x), "lsr-mx")


def layers_html(S) -> str:
    out = []
    for lay, cs in S.layers:
        lid = T(lay.get("id"))
        d = "".join(f"<div><dt>{a}</dt><dd>{esc(T(lay.get(k)))}</dd></div>" for a, k in
                    (("How it makes money", "role"), ("What it is paid", "pay"), ("Main risk", "risk")) if T(lay.get(k)))
        notes = [f"<b>{esc(T(c['name']))}:</b> {esc(end(c.get('note')))}" for c in cs if T(c.get("note"))]
        tips = [f"<b>{esc(T(c.get('lab')) or T(c.get('k')))}:</b> {esc(end(c.get('tip')))}" for c in dicts(lay.get("cols")) if T(c.get("tip"))]
        out.append(f'<h3 id="{S.lay_anchor[lid]}">{esc(T(lay.get("label")) or lid)}</h3>' + (f'<dl class="lsr-d">{d}</dl>' if d else "")
                   + (matrix(S, lay, cs) if cs else note("No company listed yet."))
                   + (f'<p class="note">{" ".join(notes)}</p>' if notes else "") + fold("What the columns mean", ul(tips)))
    return h2("layers", "Layer by layer") + "".join(out) if out else ""


# ── money ──
def link_rows(rows) -> list:
    mw, when = any(r["mw"] for r in rows), any(r["date"] for r in rows)
    out = []
    for r in rows:
        v = val(usd_b(r["bn"]), r["tag"]) if r["bn"] else '<span class="note">not disclosed</span>'
        out.append([r["a"][2], r["b"][2], esc({**CONTRACTS, **SUPPORT}.get(r["kind"], r["kind"] or "Other")),
                    f'<span class="lsr-w">{esc(r["label"])}</span>', v + chip(r["tag"], r["src"]), esc(r["term"] or "—")]
                   + ([plain(r["mw"]) if r["mw"] else "—"] if mw else []) + ([esc(day(r["date"])) or "—"] if when else []))
    return out


def link_table(rows, caption, a="Who pays", b="Who is paid") -> str:
    if not rows:
        return ""
    head = [a, b, "Type", "What it is", "Amount", "Term"]
    head += (["MW"] if any(r["mw"] for r in rows) else []) + (["Date"] if any(r["date"] for r in rows) else [])
    return tbl(head, link_rows(rows), 4, caption)


def money_html(S) -> str:
    if not S.links:
        return ""
    P, cons = S.payers(), S.contracts()
    valued = [r for r in cons if r["bn"]]
    out = [h2("money", "Who pays whom")]
    if P["lead"] and P["total"]:
        out.append(f"<p><b>{esc(lead_text(S))}</b> {'is the largest payer' if len(P['lead']) == 1 else 'are the largest payers'}: "
                   f"{pct(100 * P['lead_share'], 0)} of {esc(total_text(S))}. "
                   + (f"Another {count(P['blank'], 'contract')} {'does' if P['blank'] == 1 else 'do'} not disclose an amount. " if P["blank"] else "")
                   + "Amounts are whole contract terms, some are maximums, and some overlap: one company's cost can be another's "
                     "revenue further down the chain, so this is not the size of the market.</p>")
    shown, acc = [], 0.0
    for r in valued:                                            # enough ribbons for nine-tenths of the value, at most 14
        if len(shown) >= 14 or (len(shown) >= 8 and acc >= 0.9 * P["total"]):
            break
        shown.append(r)
        acc += r["bn"]
    left = {p["key"]: f"{usd_b(p['bn'])} · {pct(100 * p['share'], 0 if p['share'] >= 0.1 else 1)}" for p in P["rows"]}
    fig = flows_svg(shown, left, [p["key"] for p in P["lead"]], lambda k: S.href(k[1]) if k[0] == "id" else "",
                    f"Money map: the {len(shown)} largest contracts, from payer to the company paid")
    bars = []
    for p in P["rows"][:8]:
        who = p["name"] if p["key"][0] == "id" else f"{p['name']} → {p['to']}"
        w = weakest(p["tags"])
        bars.append({"name": who, "href": S.href(p["key"][1]) if p["key"][0] == "id" else "", "b": p["bn"], "s": p["firm"] or None,
                     "soft": soft(w), "right": f"{usd_b(p['bn'])} · {pct(100 * p['share'], 0 if p['share'] >= 0.1 else 1)}"
                     + (f" {w}" if w in ("P", "E") else "")})
    top = max([b["b"] for b in bars], default=1)
    if fig:
        out.append(f'<div class="lsr-two"><figure class="lsr-pan" id="lsr-fig-money"><h3>The money map</h3>'
                   f'<p class="note">Who pays (left) → who is paid (right)</p>{fig}'
                   f"<figcaption>The {len(shown)} largest contracts, {pct(100 * acc / P['total'], 0)} of the value above. Ribbon thickness is "
                   "the amount; a hollow, dashed ribbon (P or E) is press or our estimate. On the left, each payer's whole total and "
                   "its share; on the right, the amounts drawn. A party outside the landscape is a plain label.</figcaption></figure>"
                   + (f'<figure class="lsr-pan"><h3>Who signs the contracts</h3>'
                      + meters_svg(bars, Scale(0, top), label="Contract value signed by each payer")
                      + f"<figcaption>Each payer's contracts with a stated amount, and its share of the {esc(usd_b(P['total']))} total"
                      + (f" ({len(P['rows']) - 8} smaller payers not drawn)" if len(P["rows"]) > 8 else "")
                      + ". Solid is reported or guided, hollow is press or our estimate, and the letter is the weakest tag in the sum."
                      "</figcaption></figure>" if len(bars) > 1 else "") + "</div>")
    more = cons[len(shown):]
    out.append(link_table(shown, f"The {count(len(shown), 'largest contract')}, largest first. {KIND_HELP}") if shown else "")
    out.append(fold(f"The other {count(len(more), 'contract')}" if shown else f"All {count(len(more), 'contract')}",
                    link_table(more, "Largest first; contracts whose amount is not disclosed come last.")))
    sup = [r for r in S.links if r["kind"] not in CONTRACTS]
    if sup:
        out.append("<h3>Guarantees and stakes</h3>" + link_table(
            sup, "Kept apart from the contracts and never added to them. A guarantee costs money only if it is called on; a stake is "
                 "shares, notes, warrants or building money put in.", "Who supports", "Who is supported"))
    return "".join(out)


def depend_html(S) -> str:
    rows = S.conc()
    if not rows:
        return ""
    bars = []
    for r in rows:
        tag = T(r.get("tag"))
        bars.append({"name": S.nm(T(r["id"])), "href": S.href(T(r["id"])), "b": r["share"], "s": None if soft(tag) else r["share"],
                     "soft": soft(tag), "right": pct(r["share"]) + (f" {tag}" if tag in ("P", "E") else "")})
    tab = tbl(["Company", "What the share measures", "How it is worked out", "Share"],
              [[S.co(T(r["id"])), f'<span class="lsr-w">{esc(T(r.get("basis"))) or "not stated"}</span>',
                f'<span class="lsr-w">{esc(T(r.get("note"))) or "—"}</span>',
                val(pct(r["share"]), T(r.get("tag"))) + chip(T(r.get("tag")), r.get("src"))] for r in rows], 3,
              "Largest share first. Companies measure this differently, so read the basis before comparing two of them.")
    return (h2("depend", "Who depends most on one buyer") + '<div class="lsr-two"><figure class="lsr-pan">'
            + meters_svg(bars, Scale(0, 100), ticks=(0, 50, 100), tfmt=lambda t: f"{t:g}%", label="Share taken by the biggest buyer or buyers")
            + f'<figcaption>The share that comes from a company\'s biggest buyer, or its biggest two where the basis says so.</figcaption>'
            f"</figure><div>{tab}</div></div>")


# ── the chain, grids, the read ──
def chain_html(S) -> str:
    rows = []
    for r in dicts(S.R.get("chain")):
        lo, hi = (r.get(k) if fin(r.get(k)) else None for k in ("lo", "hi"))
        if T(r.get("k")) and (lo is not None or hi is not None):
            rows.append(dict(r, lo=hi if lo is None else lo, hi=lo if hi is None else hi))
    out, fl = [], floor_of(S)
    for unit in dict.fromkeys(T(r.get("unit")) for r in rows):
        rs, money = [r for r in rows if T(r.get("unit")) == unit], unit_fmt(unit)
        ref = (fl[0], f"{fl[1]} {money(fl[0])} E") if fl and unit and unit == T(obj(S.C.get("reads")).get("unit")) else None
        top = max([r["hi"] for r in rs] + ([fl[0]] if ref else []))
        if top <= 0:
            continue

        def rng(r):
            x, y = money(r["lo"]), money(r["hi"])
            return x if x == y else (x[:-1] if x[-1:].isalpha() and x[-1:] == y[-1:] else x) + "–" + y.lstrip("$")
        bars = [{"name": T(r["k"]), "href": f"#{S.lay_anchor[T(r.get('layer'))]}" if T(r.get("layer")) in S.lay_anchor else "",
                 "a": min(0, r["lo"]) if r["lo"] == r["hi"] else r["lo"], "b": r["hi"], "s": None, "soft": True, "right": rng(r)} for r in rs]
        out.append(f'<figure class="lsr-pan lsr-wide"><h3>What each step earns{f" ({esc(unit)})" if unit else ""}</h3>'
                   + meters_svg(bars, Scale(0, top), ticks=K.nice_ticks(0, top, 5), tfmt=money, ref=ref, label="What each step of the chain earns")
                   + "<figcaption>Single values start at zero; ranges run from low to high. These are the research's own working figures and "
                     "quoted deals, not company totals, so they are drawn hollow.</figcaption></figure>")
    if out:
        out.append(fold("What each step covers", ul([f"<b>{esc(T(r['k']))}:</b> {esc(end(r.get('note')))}" for r in rows if T(r.get("note"))])))
    for g in dicts(S.R.get("grids")):
        cols, rws, cl, f = arr(g.get("cols")), arr(g.get("rows")), arr(g.get("cells")), T(g.get("f"))
        if not cols or not rws:
            continue
        body = []
        for i, r in enumerate(rws):
            line = arr(cl[i]) if i < len(cl) else []
            vs = [line[j] if j < len(line) else None for j in range(len(cols))]
            body.append([esc(T(r))] + [f'<span class="{K.signed_cls(v)}">{esc(show(f, v))}</span>' if show(f, v) else "n/a" for v in vs])
        out.append(f"<h3>{esc(T(g.get('title')))}</h3>"
                   + tbl([""] + [esc(T(c)) for c in cols], body) + note(T(g.get("note"))))
    return h2("chain", "How the money is made") + "".join(out) if out else ""


NOT_ADVICE = ('<p class="note"><b>Not investment advice.</b> A read compares what a share price needs with what the business '
              "delivers today. It is not a forecast, a value for the company or a view on any security.</p>")


def floor_of(S):
    fl = obj(obj(S.C.get("reads")).get("floor"))
    v = pos(fl.get("v"))
    return (v, T(fl.get("lab")) or "floor") if v else None


def needs_html(S) -> str:
    rows = [dict(r, name=S.nm(r["id"]), href=S.href(r["id"])) for r in S.reads()]
    if not rows:
        return ""
    rd, f, fl = obj(S.C.get("reads")), S.read_fmt(), floor_of(S)
    unit, need, has = T(rd.get("unit")), T(rd.get("needs")) or "Price needs", T(rd.get("has")) or "Delivers"
    svg, log = needs_svg(rows, f, (fl[0], f"{fl[1]} {f(fl[0])} E") if fl else None,
                         f"{need} against {has.lower()}" + (f", {unit}" if unit else ""))
    peak, plan = any(r["peak"] is not None for r in rows), any(r["plan"] is not None for r in rows)

    def ours(v):
        return val(f(v), "E") if v is not None else "n/a"
    body = []
    for r in rows:
        cls = {"Undemanding": "chip-green", "Fair": "chip-amber", "Demanding": "chip-red"}.get(r["word"], "chip-grey")
        line = [f'<a href="{esc(r["href"])}">{esc(r["name"])}</a>', ours(r["needs"])]
        if plan:
            line.append(ours(r["plan"]))
        if peak:
            line.append(ours(r["peak"]) + (f' <span class="note">{esc(day(r["peak_d"]))}</span>' if r["peak"] is not None and r["peak_d"] else ""))
        line += [(val(f(r["has"]), "E" if r["est"] else "") + (chip("E", tip=r["basis"]) if r["est"] else "")) if r["has"] is not None else "n/a",
                 f"<b>{val(gap_txt(r['gap']), 'E')}</b>" if r["gap"] is not None else "n/a",
                 f'<span class="chip {cls}">{esc(r["word"] or "No read")}</span>',
                 f'<span class="lsr-w">{esc(r["basis"]) or "not stated"}</span>']
        body.append(line)
    head = [esc("Company"), esc(need) + chip("E")] + (["With its plans built" + chip("E")] if plan else []) \
        + (["Needed at its 12-month high" + chip("E")] if peak else []) + [esc(has), "Gap" + chip("E"), "Read", "How delivered is counted"]
    key = ('<div class="lsr-k"><span><i class="dt"></i>' + esc(has.lower()) + '</span><span><i class="dt n"></i>' + esc(need.lower()) + " (E)</span>"
           + ('<span><i class="dt p"></i>needed at its highest close of the past year (E)</span>' if peak else "")
           + (f'<span><i class="rf"></i>{esc(fl[1])} {esc(f(fl[0]))} (our estimate)</span>' if fl else "") + "</div>")
    return (h2("needs", T(rd.get("title")) or "What prices need against what companies deliver")
            + f'<figure class="lsr-pan lsr-wide" id="lsr-fig-needs"><h3>{esc(need)} against {esc(has.lower())}'
            + (f" ({esc(unit)})" if unit else "") + f"</h3>{key}{svg}<figcaption>"
            + ("The scale is logarithmic, so equal distances are equal percentage gaps. " if log else "")
            + (f"Needs use the {esc(day(S.prices))} close. " if S.prices else "")
            + f"Gap = needs ÷ delivers − 1: at or below 0% is Undemanding, up to {pct(100 * FAIR_HI, 0, True)} Fair, above that Demanding. "
            + f"Sorted by gap, smallest first. {esc(T(rd.get('note')))}</figcaption></figure>"
            + tbl(head, body, 1, "Needs and gaps are our calculation (E)." + (f" Figures are in {unit}." if unit else "")) + NOT_ADVICE)


# ── the market ──
def market_html(S) -> str:
    M = obj(S.R.get("market"))
    out = [tiles_html(M.get("tiles"))]
    pans = []
    est = [r for r in dicts(M.get("estimates")) if pos(r.get("v"))]
    ref = obj(M.get("ref"))
    rv = pos(ref.get("v"))
    if est:
        bars = [{"name": " · ".join(x for x in (T(r.get("firm")) or "Forecast", T(r.get("yr"))) if x), "b": r["v"], "s": None, "soft": True,
                 "right": " ".join(x for x in (usd_b(r["v"]), T(r.get("tag")) if T(r.get("tag")) in TAGS else "") if x)} for r in est]
        hi = max([r["v"] for r in est] + ([rv] if rv else []))
        ds = [f"<b>{esc(b['name'])}:</b> {val(usd_b(r['v']), 'E')}{chip(T(r.get('tag')), r.get('src'))} {esc(T(r.get('scope')))}"
              for r, b in zip(est, bars)]
        pans.append(panel("Forecasts of the market's size", meters_svg(bars, Scale(0, hi), ref=(rv, T(ref.get("lab"))) if rv else None,
                                                                       label="Market forecasts by research firm and year") + ul(ds, "note"),
                          "Forecasts, so every bar is hollow. They count different things."))
    for key, f in (("shares", "pct"), ("capex", "usd_b")):
        B = obj(M.get(key))
        rs = [r for r in dicts(B.get("rows")) if T(r.get("k")) and pos(r.get("v"))]
        if not rs:
            continue
        bars, srcs, bare = [], [], 0
        for r in rs:
            cid = T(r.get("id"))
            F = obj(obj(obj(S.cos.get(cid)).get("facts")).get(key))     # the same figure, where the company carries it
            same = fin(F.get("v")) and F["v"] == r["v"]
            tag = T(r.get("tag")) or (T(F.get("tag")) if same else "")
            src = url(r.get("src")) or (url(F.get("src")) if same else "")
            txt = show(f, r["v"])
            if tag in TAGS:
                srcs.append(f"<b>{esc(T(r['k']))}:</b> {val(txt, tag)}{chip(tag, src)}" + (f" {esc(tip_of(F))}" if same else ""))
            else:
                bare += 1
            bars.append({"name": T(r["k"]), "href": S.href(cid) if cid in S.cos else "", "b": r["v"], "s": None if soft(tag) else r["v"],
                         "soft": soft(tag), "right": txt + (f" {tag}" if tag in TAGS else "")})
        pans.append(panel(T(B.get("title")) or key.title(), meters_svg(bars, Scale(0, max(r["v"] for r in rs)), label=T(B.get("title")) or key)
                          + (note("A bar without a letter has no tag of its own in the data, so it is not shown as reported"
                                  + (": see the note below." if T(M.get("note")) else ".")) if bare else "") + ul(srcs, "note")))
    out.append(f'<div class="lsr-grid">{"".join(pans)}</div>' if pans else "")
    g = [[esc(T(r.get("k"))), esc(T(r.get("lo")) or "n/a"), esc(T(r.get("hi")) or "n/a")] for r in dicts(M.get("gaps")) if T(r.get("k"))]
    if g:
        out.append("<h3>Where forecasts disagree</h3>" + tbl(["Measure", "Low", "High"], g, 3))
    out.append(ul([f"<b>{esc(T(r.get('k')))}:</b> {esc(end(r.get('t')))}" for r in dicts(M.get("segments")) if T(r.get("t"))]))
    out.append(note(T(M.get("note"))))
    body = "".join(out)
    return h2("market", "The market") + body if body else ""


# ── the story ──
def story_html(S) -> str:
    st = obj(S.R.get("story"))
    if not st:
        return ""
    paths, lines, keys = obj(st.get("paths")), [], []
    who = {s: cid for cid, c in S.cos.items() for s in map(T, [c.get("sym"), *arr(c.get("alias"))]) if s}
    n_co = n_ref = 0
    for s in map(T, arr(st.get("lines"))):
        p = [(iso(x[0]), x[1]) for x in arr(paths.get(s)) if isinstance(x, list) and len(x) == 2 and iso(x[0]) and fin(x[1])]
        if len(p) < 2 or any(s == x[0] for x in lines):
            continue
        if s in who:
            c = f"c{n_co % 4 + 1}" + (f" d{n_co // 4}" if 0 < n_co // 4 < 3 else "")
            n_co += 1
        else:                                                  # an index, not a company of the landscape: a reference line
            c, n_ref = "c0 d" + str(min(n_ref + 1, 2)), n_ref + 1
        lines.append((s, p, c))
        keys.append(f'<span><i class="ln {c}"></i>{esc(S.nm(who[s]) if s in who else s)} {jsfix(p[-1][1])}</span>')
    ev = [e for e in dicts(st.get("events")) if T(e.get("t"))]
    num = [(i, iso(e.get("d"))) for i, e in enumerate(ev, 1) if iso(e.get("d"))]
    svg = story_svg(lines, num, "Share prices indexed to 100, with numbered events") if lines else ""
    skip = len({iso(d) for d in arr(st.get("skip")) if iso(d)})
    how = S.moved()
    out = [h2("story", f"Why the shares {how}" if how else "What moved the shares"), f"<p><b>{esc(end(st.get('title')))}</b></p>" if T(st.get("title")) else ""]
    if svg:
        first, last = min(p[0][0] for _, p, _ in lines), max(p[-1][0] for _, p, _ in lines)
        out.append(f'<figure class="lsr-pan" id="lsr-fig-story"><div class="lsr-k">{"".join(keys)}</div>{svg}<figcaption>Closing prices, '
                   f"100 = {esc(day(first))}; the number beside each name is the {esc(day(last))} close. The numbers along the top are the events "
                   "below. An orange line is an index or fund, not a company in this landscape."
                   + (f" {count(skip, 'session')} with stored closes known to be wrong {'is' if skip == 1 else 'are'} left out." if skip else "")
                   + "</figcaption></figure>")
    if ev:
        out.append('<ol class="lsr-ev">' + "".join(f"<li><b>{esc(day(e.get('d')))}:</b> {esc(T(e.get('t')))} {source(e.get('src'), host(e.get('src')) or 'source')}</li>"
                                                   for e in ev) + "</ol>")
    causes = []
    for c in dicts(st.get("causes")):
        if T(c.get("head")):
            causes.append(f'<div class="lsr-pan"><h3>{esc(T(c["head"]))}</h3><div class="lsr-tile" style="border:0;padding:0"><b>{esc(T(c.get("num")))}</b>'
                          f'<span class="l">{esc(T(c.get("l")))} {source(c.get("src"), host(c.get("src")) or "source")}</span></div>'
                          + (f'<p>{esc(T(c.get("t")))}</p>' if T(c.get("t")) else "") + "</div>")
    if causes:
        out.append(f'<h3>{ {"fell": "What pushed them down", "rose": "What lifted them"}.get(how, "What moved them") }</h3>'
                   f'<div class="lsr-grid">{"".join(causes)}</div>')
    held = obj(st.get("held"))
    if T(held.get("head")) or T(held.get("t")):
        out.append(f"<h3>What held up{': ' + esc(T(held.get('head'))) if T(held.get('head')) else ''}</h3><p>{esc(T(held.get('t')))}</p>")
    return "".join(out)


def lean_words(v) -> str:
    return f"{jsfix(v, 2)} · " + ("leans bull" if v < 0.47 else "leans bear" if v > 0.53 else "even")


def debates_html(S) -> str:
    rows = [r for r in dicts(S.R.get("debates")) if T(r.get("k"))]
    if not rows:
        return ""
    scored = [(T(r["k"]), min(max(r["lean"], 0), 1), lean_words(min(max(r["lean"], 0), 1))) for r in rows if fin(r.get("lean"))]
    folds = []
    for r in rows:
        srcs = [source(u, host(u)) for u in arr(r.get("src")) if url(u)]
        folds.append(fold(f"<b>{esc(T(r['k']))}</b>",
                          "".join(f"<p><b>{a}:</b> {esc(T(r.get(k)))}</p>" for a, k in
                                  (("Bull case", "bull"), ("Bear case", "bear"), ("Our read", "read")) if T(r.get(k)))
                          + (f'<p class="note">Sources: {" · ".join(srcs)}</p>' if srcs else ""), "lsr-deb"))
    fig = (f'<figure class="lsr-pan">{lean_svg(scored, "Where the evidence leans on each debate, from bull to bear")}<figcaption>'
           "Our judgement of where the evidence leans today, from 0 (the bull case) to 1 (the bear case). It is not a "
           "probability.</figcaption></figure>" if scored else "")
    return (h2("debates", f"The debates: {count(len(rows), 'open question')}")
            + f'<div class="lsr-two">{fig}<div>{"".join(folds)}</div></div>')


def risk_html(S) -> str:
    m = obj(S.C.get("riskmap"))
    pts = [p for p in dicts(m.get("pts")) if fin(p.get("x")) and fin(p.get("y")) and (T(p.get("id")) in S.cos or T(p.get("label")))]
    if not pts:
        return ""
    xl, yl = T(m.get("x")), T(m.get("y"))
    li = [f"<li>{S.co(T(p.get('id'))) if T(p.get('id')) in S.cos else esc(T(p.get('label')))}{': ' + esc(T(p.get('why'))) if T(p.get('why')) else ''}</li>"
          for p in pts]
    return (h2("risk", "The risk map") + '<div class="lsr-two"><figure class="lsr-pan" id="lsr-fig-risk">'
            + risk_svg(pts, m.get("quads"), xl, yl, f"Risk map: {xl} against {yl}")
            + f"<figcaption>{'' if 'judgement' in T(m.get('note')).lower() else 'A judgement, not a measurement. '}{esc(T(m.get('note')))}"
            + "</figcaption></figure>"
            + f'<ol class="lsr-rk">{"".join(li)}</ol></div>')


# ── dates, kill-switches, deals ──
def dates_html(S) -> str:
    out = []
    rows = [r for r in dicts(S.R.get("dates")) if T(r.get("t"))]
    if rows:
        body = []
        for r in rows:
            ok = r.get("ok") is True
            ids = [i for i in map(T, arr(r.get("ids"))) if i in S.cos]
            st = "Passed" if S.past(r) else "Confirmed" if ok else "Not confirmed"
            body.append([esc(day(r.get("d"), r.get("to"))), f'<span class="lsr-w"><b>{esc(T(r["t"]))}</b></span>',
                         f'<span class="chip {"chip-green" if st == "Confirmed" else "chip-grey" if st == "Passed" else "chip-amber"}">{st}</span>',
                         f'<span class="lsr-w">{esc(T(r.get("why"))) or "—"}</span>', f'<span class="lsr-w">{", ".join(map(S.co, ids)) or "—"}</span>',
                         source(r.get("src"), host(r.get("src"))) or "—"])
        out.append(h2("dates", "Dates to watch") + tbl(["Date", "Event", "Status", "Why it matters", "Companies", "Source"], body, 6,
                                                       "A date that is not confirmed is a projection or a press report and can move."))
    kills = [[f'<span class="lsr-w">{esc(T(r["t"]))}</span>', esc(T(r.get("num")) or "n/a")] for r in dicts(S.R.get("kills")) if T(r.get("t"))]
    helps = [esc(T(r["t"])) for r in dicts(S.R.get("helps")) if T(r.get("t"))]
    if kills:
        out.append(h2("kills", "Kill-switches: what would break the picture") + tbl(["If this happens", "Where it stands, or when to check"], kills, 2))
    if helps:
        out.append(("" if kills else h2("kills", "What would change the picture")) + "<h3>What would help</h3>" + ul(helps))
    return "".join(out)


def deals_html(S) -> str:
    rows = [r for r in dicts(S.R.get("deals")) if T(r.get("t"))]
    if not rows:
        return ""
    body = []
    for r in rows:
        tag = T(r.get("tag"))
        v = T(r.get("v")) if not fin(r.get("v")) else usd_b(r["v"])
        body.append([esc(day(r.get("d"))) or "n/a", f'<span class="lsr-w">{esc(T(r["t"]))}</span>',
                     (val(v, tag) if v else '<span class="note">not disclosed</span>') + chip(tag, r.get("src")),
                     f'<span class="lsr-w">{esc(T(r.get("unit"))) or "—"}</span>', f'<span class="lsr-w">{esc(T(r.get("status"))) or "—"}</span>'])
    return h2("deals", "Deals") + tbl(["Date", "Deal", "Value", "Per unit", "Status"], body, 5)


# ── every company ──
def company_html(S, cid) -> str:
    c = S.cos[cid]
    sym, lay = T(c.get("sym")), S.layer_of[cid]
    risks = [r for r in dicts(c.get("risks")) if T(r.get("t"))]
    out = [f"<p>{esc(end(c.get('role')))} {esc(end(c.get('note')))}</p>"]
    if S.peers(cid):
        out.append(f"<p><b>Competes with:</b> {', '.join(S.co(r) for r in S.peers(cid))}</p>")
    if risks:
        out.append("<p><b>Risks</b></p>" + ul([f"{esc(T(r['t']))}: <b>{val(T(r.get('num')), T(r.get('tag')))}</b>{chip(T(r.get('tag')), r.get('src'))}"
                                               if T(r.get("num")) else esc(T(r["t"])) + chip(T(r.get("tag")), r.get("src")) for r in risks]))
    for head, side, other in (("Is paid by", "b", "a"), ("Pays", "a", "b")):
        rows = [r for r in S.contracts() if r[side][0] == ("id", cid)]
        if rows:
            out.append(f"<p><b>{head}:</b> " + "; ".join(
                f"{r[other][2]} ({val(usd_b(r['bn']), r['tag']) + chip(r['tag']) if r['bn'] else 'amount not disclosed'})" for r in rows) + "</p>")
    watch = [f"<b>{esc(day(w.get('d')))}:</b> {esc(T(w['t']))} {source(w.get('src'), host(w.get('src')))}" for w in dicts(c.get("watch")) if T(w.get("t"))]
    if watch:
        out.append("<p><b>Dates</b></p>" + ul(watch))
    if T(c.get("kill")):
        out.append(f"<p><b>Kill-switch:</b> {esc(T(c['kill']))}</p>")
    figs = figures(c, lay)
    if figs:
        out.append("<p><b>Figures and their basis</b></p>" + ul(figs))
    s, btn = S.stock(cid), []
    if s:
        btn.append(f'<a class="btn" href="{esc(S.href(cid))}">{esc(S.nm(cid))}: company page</a>')
    if sym:
        btn.append(f'<a class="btn" href="{esc(app_link(sym))}">Landscape in the cockpit</a>')
    out.append(f'<div class="cv-links">{"".join(btn)}</div>' if btn else "")
    top = T(risks[0].get("num")) if risks else ""
    head = (f'<b>{esc(S.nm(cid))}</b> <span class="note">{esc(sym or "private")} · {esc(S.lay(cid))}'
            + (f" · {esc(T(risks[0]['t']))}: {val(top, T(risks[0].get('tag')))}" if top else "") + "</span>")
    return fold(head, "".join(out), "lsr-co", S.anchor[cid])


def companies_html(S) -> str:
    return (h2("companies", f"Every company: {len(S.cos)} in map order")
            + note("Open one for its competitors, risks, contracts, dates and the basis of each figure.")
            + "".join(company_html(S, cid) for cid in S.cos)) if S.cos else ""


# ── method, sources, downloads, FAQ ──
def dl_label(it) -> str:
    return f"{it['label']} ({', '.join(x for x in (it['fmt'], count(int(it['pages']), 'page') if it['pages'] else '', it['size']) if x)})"


def dl_buttons(items, first=False) -> str:
    return "".join(f'<a class="btn{" pri" if first and i == 0 else ""}" href="{esc(it["href"])}" type="{MIME[it["kind"]]}" download>'
                   f"⬇ {esc(dl_label(it))}</a>" for i, it in enumerate(items))


def downloads_html(S) -> str:
    if not S.items:
        return ""
    what = [{"pdf": "the whole report with its charts and sources", "xlsx": "its numbers as a workbook"}[it["kind"]] for it in S.items]
    return (h2("downloads", "Download the report") + f'<div class="ctas">{dl_buttons(S.items, True)}</div>'
            + note("Free to download: " + join(what) + "."))


def others(S, data) -> list:
    """(path, title) of the other research reports on the site."""
    out = [(o.path, o.title) for o in (Sector(C) for C, _ in obj(data).get("ready") or []) if o.path != S.path]
    try:
        import seo_compute as SC
        if obj(SC.compute()).get("companies"):
            out.append((SC.REPORT, SC.DOC_TITLE))
    except Exception:                                          # pragma: no cover
        pass
    return out


def method_html(S, data=None) -> str:
    lines = [esc(T(x)) for x in arr(S.R.get("method")) if T(x)]
    srcs = [f'<a href="{esc(url(x.get("u")))}" rel="noopener">{esc(T(x.get("t")) or host(x.get("u")))}</a>'
            for x in dicts(S.R.get("sources")) if url(x.get("u"))]
    rel = [f'<a href="{esc(p)}">{esc(t)}</a>' for p, t in others(S, data)]
    out = ul(lines) + note("Share prices and market values: exchange data via TradingView.")
    out += "<h3>Main sources</h3>" + ul(srcs, "cols") if srcs else ""
    out += f'<p class="note">Other research: {" · ".join(rel)} · <a href="/research/">all research</a></p>' if rel else ""
    return h2("method", "Method and sources") + out


def faq_of(S) -> list:
    """(question, answer) pairs. Every answer is built from the same data, by the same functions, as the page's own text."""
    L, out = S.label, []
    if S.cos:
        out.append((f"Which companies are in the {L} landscape?",
                    f"{count(len(S.cos), 'company', 'companies')} in {count(len(S.layers), 'layer')}. "
                    + " ".join(f"{T(lay.get('label')) or T(lay.get('id'))}: {join(T(c['name']) for c in cs)}." for lay, cs in S.layers if cs)))
    how = [f"{T(lay.get('label')) or T(lay.get('id'))}: {end(lay.get('role'))}" + (f" Paid: {end(lay.get('pay'))}" if T(lay.get("pay")) else "")
           for lay, _ in S.layers if T(lay.get("role"))]
    if how:
        out.append((f"How does each layer of {L} make money?", " ".join(how)))
    P = S.payers()
    if P["lead"] and P["total"]:
        out.append((f"Who signs most of the contract value in {L}?",
                    f"{lead_text(S)}: {pct(100 * P['lead_share'], 0)} of {total_text(S)}. Some contracts overlap along the chain, "
                    "so this is not the size of the market."))
    cr = S.conc()[:5]
    if cr:
        out.append((f"Which {L} companies depend most on one buyer?",
                    " ".join(f"{S.nm(T(r['id']))}: {pct(r['share'])}{said(T(r.get('tag')))}" + (f", {T(r.get('basis'))}." if T(r.get("basis")) else ".")
                             for r in cr) + " Each company measures this differently."))
    if S.reads():
        rd, fl, f = obj(S.C.get("reads")), floor_of(S), S.read_fmt()
        out.append((f"What do {L} share prices need, against what the companies deliver?",
                    (f"In {T(rd.get('unit'))}" if T(rd.get("unit")) else "Today") + (f", at the {day(S.prices)} close" if S.prices else "") + ": "
                    + "; ".join(reads_text(S)) + ". The needs and gaps are our calculation, not forecasts or targets."
                    + (f" The {fl[1]} is {f(fl[0])} (our estimate)." if fl else "")))
    st = obj(S.R.get("story"))
    why = [T(c.get("head")) + (f" ({T(c.get('num'))}" + (f", {T(c.get('l'))}" if T(c.get("l")) else "") + ")" if T(c.get("num")) else "")
           for c in dicts(st.get("causes")) if T(c.get("head"))]
    if why:
        held = end(obj(st.get("held")).get("head"))
        out.append(({"fell": f"Why have {L} shares fallen?", "rose": f"Why have {L} shares risen?"}.get(S.moved(), f"What has moved {L} shares?"),
                    (end(st.get("title")) + " " if T(st.get("title")) else "") + "; ".join(why) + "." + (f" What held up: {held}" if held else "")))
    kills = [T(r["t"]) + (f" ({T(r.get('num'))})" if T(r.get("num")) else "") for r in dicts(S.R.get("kills")) if T(r.get("t"))]
    if kills:
        out.append((f"What would change the picture for {L}?", "; ".join(kills) + "."))
    nd = next_dates(S, 5)
    if nd:
        out.append((f"Which {L} dates come next?",
                    "; ".join(f"{day(r.get('d'), r.get('to'))}: {T(r['t'])} ({status(r)})" for r in nd) + "."))
    return out


def faq_html(faq) -> str:
    return (h2("faq", "Questions") + '<dl class="faq">' + "".join(f"<dt>{esc(q)}</dt><dd>{esc(a)}</dd>" for q, a in faq) + "</dl>") if faq else ""


def ld_of(S, title, desc, faq) -> list:
    u = K.SITE + S.path
    org = {"@type": "Organization", "name": K.BRAND, "url": K.SITE + "/"}
    about = []
    for c in S.cos.values():
        sym = T(c.get("sym"))
        about.append({"@type": "Corporation", "name": T(c["name"]), "tickerSymbol": sym} if sym else {"@type": "Organization", "name": T(c["name"])})
    words = [S.label, S.name] + [T(lay.get("label")) for lay, _ in S.layers if T(lay.get("label"))] + [S.nm(i) for i in list(S.cos)[:8]]
    words = list(dict.fromkeys(w for w in words if w))
    when = {"dateModified": S.updated} if S.updated else {}
    art = {"@type": "Article", "@id": u + "#report", "headline": cut(title, 110), "name": S.name, "description": desc, "url": u,
           "mainEntityOfPage": u, **({"datePublished": S.published} if S.published else {}), **when, "inLanguage": "en",
           "image": K.SITE + "/og-card.png", "author": org, "publisher": org, "isAccessibleForFree": True, "about": about,
           "keywords": ", ".join(words)}
    pdf = next((it for it in S.items if it["kind"] == "pdf"), None)
    xlsx = [it for it in S.items if it["kind"] == "xlsx"]
    out = [art]
    if pdf:
        p = K.SITE + pdf["href"]
        art["associatedMedia"] = {"@type": "MediaObject", "contentUrl": p, "encodingFormat": MIME["pdf"], "contentSize": pdf["size"], "name": S.name}
        out.append({"@type": "DigitalDocument", "@id": p, "name": S.name, "url": p, "encodingFormat": MIME["pdf"], "inLanguage": "en",
                    "dateModified": pdf["modified"], "author": org, "publisher": org, "isPartOf": {"@id": u + "#report"},
                    "description": f"{S.name} as a PDF: {dl_label(pdf)}."})
    cols = list(dict.fromkeys(T(c.get("lab")) for lay, _ in S.layers for c in dicts(lay.get("cols")) if T(c.get("lab"))))
    out.append({"@type": "Dataset", "@id": u + "#data", "name": f"{S.label} landscape: {count(len(S.cos), 'company', 'companies')} and who pays whom",
                "description": (f"{S.title}: {count(len(S.cos), 'company', 'companies')} in {count(len(S.layers), 'layer')}, with size, role, "
                                f"competitors, risks and key figures for each, and {count(len(S.links), 'money link')} between them. Every "
                                "figure is tagged as reported, guidance, press or estimate, and linked to its source where there is one."),
                "url": u, "creator": org, "publisher": org, **when, "isAccessibleForFree": True, "inLanguage": "en", "keywords": words,
                **({"variableMeasured": cols} if cols else {}),
                **({"distribution": [{"@type": "DataDownload", "encodingFormat": MIME["xlsx"], "contentUrl": K.SITE + it["href"],
                                      "contentSize": it["size"], "name": dl_label(it)} for it in xlsx]} if xlsx else {})})
    if faq:
        out.append({"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}}
                                                       for q, a in faq]})
    return out


NAV = (("map", "Map"), ("layers", "Layers"), ("money", "Who pays whom"), ("depend", "One buyer"), ("chain", "How the money is made"),
       ("needs", "Prices"), ("market", "Market"), ("story", "Shares"), ("debates", "Debates"), ("risk", "Risk map"), ("dates", "Dates"),
       ("kills", "Kill-switches"), ("deals", "Deals"), ("companies", "Companies"), ("faq", "Questions"), ("method", "Method"),
       ("downloads", "Downloads"))


def report_page(S, data=None) -> str:
    faq = faq_of(S)
    body = "".join([verdict_html(S), legend_html(), map_html(S), layers_html(S), money_html(S), depend_html(S), chain_html(S),
                    needs_html(S), market_html(S), story_html(S), debates_html(S), risk_html(S), dates_html(S), deals_html(S),
                    companies_html(S), faq_html(faq), method_html(S, data), downloads_html(S)])
    nav = "".join(f'<a href="#lsr-{i}">{esc(lab)}</a>' for i, lab in NAV if f'<h2 id="lsr-{i}"' in body)
    n, m = count(len(S.cos), "company", "companies"), count(len(S.layers), "layer")
    title = fit_title(f"{S.name}: {n}, who pays whom", f"{S.name}: {n}", S.name, f"{S.label}: {n}, who pays whom")
    first = [S.nm(i) for i in list(S.cos)[:3]]
    who = join(first + ([f"{len(S.cos) - 3} more"] if len(S.cos) > 3 else []))
    desc = cut(f"{who} in {m}: how each is paid, who pays whom, " + ("what prices need against what is delivered, " if S.reads() else "")
               + "key risks and dates.", DESC_MAX - 1)
    lede = (f"{n} in {m}: how each layer makes money, who pays whom, "
            + ("what share prices need against what companies deliver, " if S.reads() else "") + "and where the risk sits.")
    route = S.route()
    ctas = (f'<div class="ctas"><a class="btn pri" href="/{esc(route)}">Open the live landscape</a>{dl_buttons(S.items)}</div>'
            f'<nav class="cv-subnav lsr-nav" aria-label="On this page">{nav}</nav>')
    doc = K.page(path=S.path, title=title, desc=desc, h1=f"{S.title}: who pays whom, and where the risk sits",
                 body=f'<div class="lsr">{body}</div>', crumbs=[("Research", "/research/"), (S.name, S.path)],
                 ld=ld_of(S, title, desc, faq), updated=S.updated or None, lede=esc(lede), ctas=ctas, route=route, nav_active="research")
    # "<" never appears raw inside the JSON-LD: "<!--<script>" in a name would otherwise swallow the rest of the page
    doc = re.sub(r'(<script type="application/ld\+json">)(.*?)(</script>)',
                 lambda x: x.group(1) + x.group(2).replace("<", "\\u003c") + x.group(3), doc, count=1, flags=re.S)
    css = re.sub(r"\s*\n\s*", "", CSS)
    return doc.replace("</head><body>", f"<style>{css}</style>\n</head><body>", 1)


# ═══════════════════════════════ family + hooks ═══════════════════════════════
def _taken() -> set:
    """Report addresses another family owns."""
    try:
        import seo_compute as SC
        return {SC.REPORT}
    except Exception:                                          # pragma: no cover
        return set()


def ready(data) -> list:
    """The (core, report) pairs that get a page: an address of their own under /research/, and a page that builds. Worked
    out once per data set, and used by every block, list and entry, so nothing links to a page that will not exist."""
    if "ready" not in data:
        ok, seen = [], _taken()
        for C, R in data.get("sectors") or []:
            sid = T(obj(C).get("id")) or "?"
            try:                                               # one bad sector must not cost the others their page
                S = Sector(C, R)
                if not S.path or S.path in seen:
                    print(f"seo_landscape: WARN {sid}: report.page {T(obj(obj(C).get('report')).get('page'))!r} is not a free "
                          "/research/<slug>/ address — no page")
                    continue
                report_page(S)
                seen.add(S.path)
                ok.append((C, R))
            except Exception as e:
                print(f"seo_landscape: WARN {sid}: no page ({type(e).__name__}: {e})")
        data["ready"] = ok
    return data["ready"]


def pages(D=None, company_pages=None, data=None, dl_dir=None) -> dict:
    """{site path: html}: one report page per sector, and nothing else."""
    data = load() if data is None else data
    out = {}
    for C, R in ready(data):
        try:
            S = Sector(C, R, D, company_pages, dl_dir)
            out[S.path] = report_page(S, data)
        except Exception as e:                                 # pragma: no cover — the same page built a moment ago
            print(f"seo_landscape: WARN {T(C.get('id'))}: {type(e).__name__}: {e}")
    if not out:
        print("seo_landscape: no sector landscape pages")
    return out


def entries_for(sym, D=None, data=None) -> list:
    """[(sector id, company id)] a symbol stands for: listed itself, as an alias, or as the line a covered duplicate
    line was merged into."""
    by = obj((data or {}).get("by"))
    kept = getattr(D, "kept_of", None) or {}
    out = []
    for s in [sym, *(x for x in by if x != sym and kept.get(x) == sym)]:
        for e in arr(by.get(s)):
            if isinstance(e, list) and len(e) == 2 and (T(e[0]), T(e[1])) not in out:
                out.append((T(e[0]), T(e[1])))
    return out


def company_bits(S_, D=None, pages=None, data=None):
    """(button, "Where it fits" section) for an existing /stock/<slug>/ page; ('', '') for a company no landscape covers.
    It uses only classes the stock pages already have, and spells tags out because those pages have no tag key."""
    data = load() if data is None else data
    sym = T(obj(S_).get("sym"))
    ent = entries_for(sym, D, data) if sym else []
    if not ent:
        return "", ""
    secs = {T(C.get("id")): (C, R) for C, R in ready(data)}
    btn, out = "", []
    for sid, cid in ent:
        S = Sector(*secs[sid], D, pages) if sid in secs else None
        if not S or cid not in S.cos:
            continue
        c, lay = S.cos[cid], S.layer_of[cid]
        bits = [f'<p><span class="chip chip-blue">{esc(S.lay(cid))}</span> {esc(end(c.get("role")))}</p>']
        how = [f"{end(lay.get('role'))}" if T(lay.get("role")) else "", f"Paid: {end(lay.get('pay'))}" if T(lay.get("pay")) else ""]
        if any(how):
            bits.append(f'<p class="note"><b>How this layer makes money:</b> {esc(" ".join(x for x in how if x))}</p>')
        rivals = [f"<li>{S.co(r, False)}</li>" for r in S.peers(cid)]
        if rivals:
            bits.append(f'<h3>Competes with</h3><ul class="chips">{"".join(rivals)}</ul>')
        risk = next((r for r in dicts(c.get("risks")) if T(r.get("t"))), None)
        if risk:
            tag = T(risk.get("tag"))
            lab = {"R": "reported", **IN_WORDS}.get(tag, "")
            more = " · ".join(x for x in (esc(lab), source(risk.get("src"), host(risk.get("src")))) if x)
            bits.append("<p><b>Biggest risk:</b> " + esc(T(risk["t"])) + (f": <b>{esc(T(risk.get('num')))}</b>" if T(risk.get("num")) else "")
                        + (f' <span class="note">({more})</span>' if more else "") + "</p>")
        elif T(lay.get("risk")):
            bits.append(f"<p><b>Main risk for this layer:</b> {esc(end(lay.get('risk')))}</p>")
        app = sym if sym in obj(data.get("by")) else T(c.get("sym")) or sym
        bits.append(f'<div class="cv-links"><a class="btn pri" href="{esc(S.path)}">{esc(S.name)}: all {count(len(S.cos), "company", "companies")}</a>'
                    f'<a class="btn" href="{esc(app_link(app))}">Landscape in the cockpit</a></div>')
        out.append((S.label, "".join(bits)))
        btn = btn or f'<a class="btn" href="{esc(app_link(app))}">Landscape</a>'
    if not out:
        return "", ""
    head = f"Where {T(obj(S_).get('short')) or T(obj(S_).get('name')) or sym} fits"
    if len(out) == 1:
        head, body = f"{head}: {out[0][0]}", out[0][1]
    else:
        body = "".join(f"<h3>{esc(lab)}</h3>{x}" for lab, x in out)
    return btn, f'<section class="cv-card cv-prose" id="lsr-fit"><h2>{esc(head)}</h2>{body}</section>'


def reports_html(block="", data=None) -> str:
    """`block` (the "Reports" block on /research/, from seo_compute) with one entry per sector report added to its list;
    a block of its own when that one is empty."""
    data = load() if data is None else data
    li = []
    for C, R in ready(data):
        S = Sector(C, R)
        when = f"{day(S.published)}, " if S.published else ""
        files = " · ".join(f'<a href="{esc(it["href"])}" type="{MIME[it["kind"]]}" download>{esc(dl_label(it))}</a>' for it in S.items)
        li.append(f'<li><a href="{esc(S.path)}"><b>{esc(S.name)}: {esc(S.title)}</b></a> <span class="note">({esc(when)}prices refresh nightly in '
                  f"the cockpit)</span> — {count(len(S.cos), 'company', 'companies')} in {count(len(S.layers), 'layer')}: how each layer makes "
                  "money, who pays whom, " + ("what share prices need against what companies deliver, " if S.reads() else "")
                  + f"the risks and the dates.{' ' + files if files else ''}</li>")
    if not li:
        return block
    if block.endswith("</ul>"):
        return block[:-5] + "".join(li) + "</ul>"
    return block + ("" if 'id="reports"' in block else '<h2 id="reports">Reports</h2>') + f'<ul class="facts">{"".join(li)}</ul>'


def _built(path) -> bool:
    """Whether the page is in seo_site/, where every published page comes from."""
    try:
        from seo_pages import SEO_DIR
    except Exception:                                          # pragma: no cover
        SEO_DIR = ROOT / "seo_site"
    return (SEO_DIR / path.strip("/") / "index.html").exists()


def llms_entry(data=None, built=_built) -> str:
    """One llms.txt entry per sector report that is built (never a link to a page that is not live yet), with its files."""
    data = load() if data is None else data
    out = []
    for C, R in ready(data):
        S = Sector(C, R)
        if not built(S.path):
            continue
        label = re.sub(r"[\[\]]", "", S.name)
        text = (f"{S.title}: {count(len(S.cos), 'company', 'companies')} in {count(len(S.layers), 'layer')} "
                f"({', '.join(T(lay.get('label')) for lay, _ in S.layers if T(lay.get('label')))}): how each is paid, who pays whom, who "
                "depends on one buyer, " + ("what share prices need against what companies deliver, " if S.reads() else "")
                + "risks, dates, deals and sources. Figures are tagged R reported, G guidance, P press or E our estimate.")
        out.append(textwrap.fill(f"- [{label}]({K.SITE}{S.path}): {text}", 118, subsequent_indent="  ", break_long_words=False,
                                 break_on_hyphens=False) + "\n"
                   + ("  " + " · ".join(f"{it['fmt']}: {K.SITE}{it['href']}" for it in S.items) + "\n" if S.items else ""))
    return "".join(out)


def _md5(p: Path) -> str:
    h = hashlib.md5()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sitemap_files(out, note_changes=None, data=None) -> list:
    """[(path, lastmod)] of the sector reports' files shipped in <out>/downloads/ (lastmod = the file's date, UTC). When
    <out> is the real public build (web_public/), a new or changed file is added once to the IndexNow list."""
    out = Path(out)
    data = load() if data is None else data
    files = {}
    for C, _ in data.get("sectors") or []:
        for it in items_of(C, out / "downloads"):
            files[it["href"]] = (out / "downloads" / it["file"], it["modified"])
    if note_changes is None:
        note_changes = out.resolve() == (ROOT / "web_public").resolve()
    if note_changes and files:
        try:
            st = json.loads(DL_STATE.read_text(encoding="utf-8")) if DL_STATE.exists() else {}
        except (OSError, ValueError):
            st = {}
        st = obj(st)
        new = {u: _md5(p) for u, (p, _) in files.items()}
        changed = sorted(u for u, h in new.items() if st.get(u) != h)
        if changed:
            DL_STATE.parent.mkdir(parents=True, exist_ok=True)
            try:
                from seo_pages import CHANGED
            except Exception:                                  # pragma: no cover
                CHANGED = ROOT / "state" / "seo" / "changed_urls.txt"
            with open(CHANGED, "a", encoding="utf-8") as f:
                f.write("".join(K.SITE + u + "\n" for u in changed))
            tmp = DL_STATE.with_suffix(".tmp")
            tmp.write_text(json.dumps(dict(st, **new), indent=1), encoding="utf-8")
            os.replace(tmp, DL_STATE)
            print(f"seo_landscape: {len(changed)} download URL(s) queued for IndexNow")
    return sorted((u, lm) for u, (_, lm) in files.items())


# ═══════════════════════════════ checks ═══════════════════════════════
def visible(doc) -> str:
    """The page's visible text: no scripts, styles, tags or attributes, and not the shared not-advice footer."""
    import html as _h
    s = re.sub(r"<(script|style)\b.*?</\1>", " ", doc, flags=re.S)
    s = re.sub(r'<footer class="site">.*?</footer>', " ", s, flags=re.S)
    return re.sub(r"\s+", " ", _h.unescape(re.sub(r"<[^>]+>", " ", s)))


def check(pages_: dict, known=None, dl_dir=None) -> list:
    """seo_extra's page checks (HTML balance, JSON-LD, size, title and description length, facts block) plus this
    family's: title ≤ 60, no script but JSON-LD, safe links that resolve, unique prefixed ids, FAQ text on the page, no
    advice wording and no leftover None / NaN / undefined."""
    import html as _h
    try:
        import seo_extra
        probs = list(seo_extra.check(pages_))
    except Exception as e:                                     # pragma: no cover
        probs = [f"seo_extra.check unavailable ({e})"]
    home = {"/", "/bonds/", "/nation/", "/about/", "/markets/", "/markets/compare/", "/sectors/", "/screens/", "/scanners/", "/macro/",
            "/ipos/", "/research/"}
    fixed = home | set(pages_) | _taken()
    for path, doc in pages_.items():
        t = _h.unescape((re.search(r"<title>(.*?)</title>", doc, re.S) or [None, ""])[1])
        if len(t) > TITLE_MAX:
            probs.append(f"{path}: title {len(t)} > {TITLE_MAX} chars")
        if re.search(r"<script(?![^>]*application/ld\+json)", doc) or re.search(r"\son[a-z]+\s*=\s*[\"']", re.sub(r">[^<]*<", "><", doc)):
            probs.append(f"{path}: a script or an event handler")
        main = (re.search(r"<main\b.*</main>", doc, re.S) or [doc])[0]
        ids = re.findall(r'\sid="([^"]*)"', main)
        dup = sorted({i for i in ids if ids.count(i) > 1})
        odd = sorted({i for i in ids if not i.startswith("lsr-")})
        if dup or odd:
            probs.append(f"{path}: duplicate ids {dup[:3]} or unprefixed ids {odd[:3]}")
        for href in dict.fromkeys(_h.unescape(x) for x in re.findall(r'\shref="([^"]*)"', doc)):
            page, _, frag = href.partition("#")
            if href.startswith("#"):
                ok = frag in ids
            elif href.startswith("/downloads/"):
                ok = ((Path(dl_dir) if dl_dir else DL_DIR) / href[11:]).is_file()
            elif href.startswith("/") and not href.startswith("//"):
                stock = re.fullmatch(r"/stock/[\w-]+/", page)
                ok = page in fixed or page.startswith("/assets/") or bool(stock and (known is None or page in known))
            else:
                ok = bool(url(href))
            if not ok:
                probs.append(f"{path}: bad or broken link {href!r}")
        txt = visible(doc)
        for m in BANNED.finditer(txt):                          # "not forecasts or targets" and the like are fine
            if not re.search(r"\b(?:no|not|without|never)\b[^.]{0,24}$", txt[max(0, m.start() - 40):m.start()], re.I):
                probs.append(f"{path}: banned wording {m.group(0)!r}")
                break
        m = JUNK.search(txt)
        if m:
            probs.append(f"{path}: {m.group(0)!r} in the text: …{txt[max(0, m.start() - 30):m.end() + 20]}…")
        for blk in re.findall(r'<script type="application/ld\+json">(.*?)</script>', doc, re.S):
            try:
                graph = json.loads(blk).get("@graph") or []
            except ValueError:
                continue                                       # seo_extra's check has already said so
            for q in [x for g in graph if g.get("@type") == "FAQPage" for x in g["mainEntity"]]:
                for s in (q["name"], q["acceptedAnswer"]["text"]):
                    if f">{esc(s)}<" not in doc:
                        probs.append(f"{path}: FAQ text is not on the page: {s[:60]!r}")
        if "Nothing on this page is investment advice" not in doc:
            probs.append(f"{path}: no not-advice line")
        if 'name="app-route" content="#company=' not in doc:
            probs.append(f"{path}: app-route is not a company view")
    return probs


# ═══════════════════════════════ CLI ═══════════════════════════════
def _family(D, have, data, dl_dir=None, only=None) -> dict:
    """The report pages, the covered /stock/ pages (only: a test each must pass) and /research/."""
    import seo_pages as SP
    docs = pages(D, have, data, dl_dir)
    by, kept = obj(data.get("by")), getattr(D, "kept_of", None) or {}
    for sym in dict.fromkeys([s for s in by] + [kept[s] for s in by if s in kept]):
        co = D.by.get(sym)
        if not co or co["dup"] or sym not in have or (only and not only(SP.url_co(co))):
            continue
        docs[SP.url_co(co)] = SP.company_page(D, co, SP.pick_peers(D, co), have, None)
    try:
        import seo_extra
        r = seo_extra.research_pages(have)
        if "/research/" in r:
            docs["/research/"] = r["/research/"]
    except Exception as e:
        print(f"seo_landscape: WARN /research/ not rebuilt ({type(e).__name__}: {e})")
    return docs


def _write(out_dir: Path, path: str, text: str):
    fp = out_dir / path.strip("/") / "index.html"
    fp.parent.mkdir(parents=True, exist_ok=True)
    tmp = fp.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, fp)


def _write_css(out_dir: Path):
    css = out_dir / "assets" / K.css_name()
    if not css.exists():
        css.parent.mkdir(parents=True, exist_ok=True)
        css.write_bytes(K.css_bytes())


def build_family(out_dir=None) -> dict:
    """Write this family into seo_site/ through seo_pages' manifest, so the next deploy ships it without the weekly full
    rebuild. In seo_site/ only /stock/ pages that already exist are refreshed, so the only new file is a report page."""
    import seo_pages as SP
    out_dir = Path(out_dir) if out_dir else SP.SEO_DIR
    real = out_dir.resolve() == SP.SEO_DIR.resolve()
    D = SP.Data()
    chosen, _ = SP.page_set(D, extra_budget=SP.EXTRA_RESERVE)
    have = {c["sym"] for c in chosen}
    man = SP.jload(SP.MANIFEST) if real and SP.MANIFEST.exists() else {"pages": {}}
    manifest = dict(man.get("pages") or {})
    docs = _family(D, have, load(), None, (lambda p: (out_dir / p.strip("/") / "index.html").exists()) if real else None)
    today, changed = dt.date.today().isoformat(), []
    before = SP.count_files(out_dir) if out_dir.is_dir() else 0
    for path, text in docs.items():
        SP.write_if_changed(out_dir, path, text, manifest, today, changed)
    _write_css(out_dir)
    if real:
        fresh = SP.jload(SP.MANIFEST) if SP.MANIFEST.exists() else {"pages": {}}    # re-read: never clobber a concurrent build
        fp = fresh.setdefault("pages", {})
        fp.update({p: manifest[p] for p in docs if p in manifest})
        tmp = SP.MANIFEST.with_suffix(".tmp")
        tmp.write_text(json.dumps(fresh, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, SP.MANIFEST)
        if changed:
            with open(SP.CHANGED, "a", encoding="utf-8") as f:
                f.write("".join(K.SITE + p + "\n" for p in changed))
    n = sum(1 for p in docs if p.startswith("/research/") and p != "/research/")
    print(f"seo_landscape: {n} report page(s) + {len(docs) - n} refreshed (/stock/ blocks, /research/) · {len(changed)} changed · "
          f"files {before:,} → {SP.count_files(out_dir):,} in {out_dir}")
    return docs


def main(argv) -> int:
    args = [a for a in argv[1:] if not a.startswith("--")]
    cmd = args[0] if args else ""
    if cmd == "preview" and len(args) == 2:
        out, data, known = Path(args[1]), load(), None
        if out.resolve() in ((ROOT / "seo_site").resolve(), (ROOT / "web_public").resolve(), (ROOT / "web").resolve()):
            print("seo_landscape: preview writes to a scratch folder only")
            return 2
        try:
            import seo_pages as SP
            D = SP.Data()
            have = {c["sym"] for c in SP.page_set(D, extra_budget=SP.EXTRA_RESERVE)[0]}
            docs, known = _family(D, have, data), {f"/stock/{slug_of(s, D)}/" for s in have}
        except (ImportError, OSError, ValueError, KeyError) as e:     # pragma: no cover
            print(f"seo_landscape: seo_pages unavailable ({e}); previewing the report pages alone")
            docs = pages(None, None, data)
        for p, doc in docs.items():
            _write(out, p, doc)
        _write_css(out)
        own = {p: d for p, d in docs.items() if p.startswith("/research/") and p != "/research/"}
        probs = check(own, known) if own else ["no report page"]
        for p, doc in own.items():
            print(f"seo_landscape: {p} {len(doc.encode('utf-8')) / 1024:.0f} KB")
        print(f"seo_landscape: {len(own)} report page(s) + {len(docs) - len(own)} refreshed page(s) → {out}")
    elif cmd == "build":
        o = next((argv[i + 1] for i, a in enumerate(argv) if a == "--out" and i + 1 < len(argv)), None)
        docs = build_family(o)
        own = {p: d for p, d in docs.items() if p.startswith("/research/") and p != "/research/"}
        import seo_pages as SP
        built = SP.jload(SP.MANIFEST).get("pages") if not o and SP.MANIFEST.exists() else None
        probs = check(own, {p for p in built if p.startswith("/stock/")} if built else None) if own else ["no report page"]
    else:
        print(__doc__)
        return 2
    for p in probs:
        print(f"seo_landscape: CHECK {p}")
    print(f"seo_landscape: check {'OK' if not probs else str(len(probs)) + ' problem(s)'}")
    return 0 if not probs else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
