#!/usr/bin/env python3
"""seo_compute.py — crawlable pages for the AI compute economics research (2026-11-24, brief
state/briefs/compute-downloads-seo.md; owner: "Ensure this analysis and pdf is searchable on Google & AI search").

Two page families beside seo_pages.py's, plain HTML with no JavaScript (answer-engine crawlers do not run scripts),
in the seo_kit shell and rules (factual and comparative only; no buy/sell wording, fair values, price targets, upside
or consensus aggregates; a not-advice line on every page):

  /research/ai-compute-economics/   the neocloud economics report as a page: the money chain for 1 MW, GPUs per MW and
                                    cost per GW, the price ladder, who earns what per GW-year, the four listed
                                    neoclouds with tonight's numbers, what the share prices imply, the hyperscalers,
                                    what the usual framing leaves out, FAQ, method and sources, three of the report's
                                    charts (inline SVG) and the downloads (PDF report, Excel model).
                                    app-route #company=IREN&sec=compute.
  /stock/<slug>/ai-compute/         one per `covered` symbol in compute.json that has a /stock/ page: the company's
                                    numbers (tiles, the read with implied vs delivered, money chain, case, watch
                                    dates), the group matrix, links to the report and downloads.
                                    app-route #company=SYM&sec=compute.

Sources: web/data/compute.json (pipeline/build_compute_econ.py: the curated ledger + tonight's TradingView rows),
the files in web/downloads/ (build_compute_econ.downloads_block: a missing file is left out), and three of the
report's charts, copied once into state/compute/report_charts/ by `extract-charts` (matplotlib SVG with real text).
Static wording below is the public report edition of 24 Nov 2026 (its text is public-safe); live numbers come
from compute.json.

Hooks (each never fatal): seo_pages.build() → pages(D, company_pages) as a page family; seo_pages.company_page() →
company_bits(S) (the AI compute card + button on /stock/<slug>/); seo_pages.publish() → sitemap_files(out) (the
PDF/XLSX URLs with their real lastmod; new or changed files go to the IndexNow list) and llms.txt → llms_entry();
seo_extra.research_index() → reports_html() (the "Reports" block on /research/).

CLI (no network):
  python3 pipeline/seo_compute.py preview <out_dir>   write the family into a scratch folder and check every page
  python3 pipeline/seo_compute.py build [--out DIR]   write the family + the covered /stock/ pages + /research/ into
                                                      seo_site/ (manifest and IndexNow list updated) — ships with the
                                                      next deploy without waiting for the weekly full rebuild
  python3 pipeline/seo_compute.py extract-charts <report.html>   (one-off per report edition)
Python 3.9-compatible (the nightly may run /usr/bin/python3).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import seo_kit as K  # noqa: E402
from seo_kit import esc, fin  # noqa: E402

WEB = ROOT / "web" / "data"
COMPUTE = WEB / "compute.json"
CHARTS = ROOT / "state" / "compute" / "report_charts"
DL_STATE = ROOT / "state" / "seo" / "compute_files.json"     # md5 of each download as last published (IndexNow)
REPORT = "/research/ai-compute-economics/"
REPORT_ROUTE = "#company=IREN&sec=compute"
TITLE_MAX = 60
DESC_MAX = 160
PUBLISHED = "2026-11-24"                                     # the report edition this page carries
DOC_TITLE = "Who gets paid for a gigawatt? Neocloud and AI compute economics (Nov 2026)"
NEOS = ("CRWV", "NBIS", "IREN", "SPCX")
HYPERS = ("MSFT", "AMZN", "GOOGL", "ORCL", "META")
NAMES = {"CRWV": "CoreWeave", "NBIS": "Nebius", "IREN": "IREN", "SPCX": "SpaceX", "MSFT": "Microsoft", "AMZN": "Amazon",
         "GOOGL": "Alphabet", "ORCL": "Oracle", "META": "Meta", "NVDA": "Nvidia"}
MIME = {"pdf": "application/pdf", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
PUE = 1.25                  # grid power ÷ critical-IT power for liquid-cooled AI halls (report method)
KW_PER_GPU = 2.1            # GB300 all-in (GPU, CPU, network, storage) per critical-IT kW (report method)
POWER_MWH = 70              # $ per MWh in the unit model's power cost
BREAKEVEN = (11.1, 10.5)    # pre-tax break-even $M per MW-yr at 7.9% debt / with investment-grade debt at 6% (report)
CAPEX_RANGE = (38, 60)      # $M per MW: Colossus 2 estimate … top-down from rack list prices (report)
MW_BASIS = [("GPU chip only (TDP)", 1.40, 714, 3.52), ("Rack level (NVL72)", 1.94, 515, 4.88),
            ("All-in critical IT", 2.10, 476, 5.28), ("Grid (gross) power", 2.60, 385, 6.52)]
CHART_PICK = [   # (file, heading in the report the chart sits under, caption)
    ("price_ladder.svg", "The whole debate is one number",
     "Revenue per MW of critical IT per year, by contract type. 2025 contracts sit below the $14.4M cost floor; this "
     "year's five-year deals sit at $20–25M and spot capacity at $40–55M. Report edition, 24 Nov 2026."),
    ("cost_per_mw.svg", "What it costs to bring 1 MW",
     "Capex to bring 1 MW of critical IT online: GB300 NVL72 about $46M, Vera Rubin about $50M (hardware, building "
     "and power gear, land and grid). Our estimate (E)."),
    ("gw_year.svg", "Follow 1 GW of critical IT",
     "Revenue per GW of critical IT per year at each layer of the chain, from utility power to the model labs. "
     "Report edition, 24 Nov 2026."),
]
_BANNED = re.compile(r"fair[- ]?value|price target|target price|\bupside\b|consensus|\byahoo\b|\b(?:buy|sell|buys|sells)\b"
                     r"|\$\s?\d[\d,.]*\s?k\b|/Users/|neocloud-economics/", re.I)


# ═══════════════════════════════ data ═══════════════════════════════
_CACHE: dict = {}


def compute(path: Path | None = None) -> dict:
    """compute.json (cached per process); {} when missing or unreadable."""
    p = Path(path) if path else COMPUTE
    key = str(p)
    if key not in _CACHE:
        try:
            with open(p, encoding="utf-8") as f:
                _CACHE[key] = json.load(f)
        except (OSError, ValueError):
            _CACHE[key] = {}
    return _CACHE[key]


def downloads(dl_dir: Path | None = None) -> list:
    """The files present now (sizes read from disk), via build_compute_econ.downloads_block; [] on any failure."""
    try:
        import build_compute_econ as bce
        return list((bce.downloads_block(dl_dir) or {}).get("items") or [])
    except Exception as e:                                    # pragma: no cover — never sink the SEO build
        print(f"seo_compute: WARN downloads unreadable ({type(e).__name__}: {e})")
        return []


def pdf_title(p: Path) -> str:
    """The PDF's /Title (literal string, octal escapes decoded); DOC_TITLE when absent or not plain text."""
    try:
        b = p.read_bytes()
    except OSError:
        return DOC_TITLE
    m = re.search(rb"/Title\s*\(((?:\\.|[^\\)])*)\)", b)
    if not m:
        return DOC_TITLE
    raw, out, i = m.group(1), bytearray(), 0
    while i < len(raw):
        c = raw[i]
        if c == 0x5C and i + 1 < len(raw):
            n = raw[i + 1:i + 4]
            mo = re.match(rb"[0-7]{1,3}", n)
            if mo:
                out.append(int(mo.group(0), 8) & 0xFF)
                i += 1 + len(mo.group(0))
                continue
            out.append({ord("n"): 10, ord("t"): 9, ord("r"): 13}.get(raw[i + 1], raw[i + 1]))
            i += 2
            continue
        out.append(c)
        i += 1
    try:
        t = out.decode("utf-8").strip()
    except UnicodeDecodeError:
        t = out.decode("latin-1").strip()
    return t if t and t.isprintable() and not t.startswith("﻿") else DOC_TITLE


# ═══════════════════════════════ formatting ═══════════════════════════════
def _f(v):
    return fin(v)


def mw(v, d=1):
    """$M per MW-yr: $13.0M; whole curated numbers print bare ($40M)."""
    if not _f(v):
        return "n/a"
    if float(v).is_integer() and d == 0:
        return f"${int(v)}M"
    return f"{'−' if v < 0 else ''}${abs(v):,.{d}f}M"


def rng(lo, hi, unit="M"):
    if not _f(lo):
        return "n/a"
    t = lambda x: (f"{x:g}" if abs(x) < 100 else f"{x:,.0f}")   # noqa: E731
    if not _f(hi) or abs(hi - lo) < 1e-9:
        return f"${t(lo)}{unit}"
    return f"${t(lo)}–{t(hi)}{unit}"


def bn(v, d=1):
    """$B in, compact out: $1.81T · $26.9B · $228M (d = decimals for $1–100B)."""
    if not _f(v):
        return "n/a"
    a, s = abs(v), "−" if v < 0 else ""
    if a >= 1000:
        return f"{s}${a / 1000:,.2f}T"
    if a >= 10 and float(a).is_integer():
        return f"{s}${a:,.0f}B"
    if a >= 1:
        return f"{s}${a:,.{d if a < 100 else 1}f}B"
    return f"{s}${a * 1000:,.0f}M"


def pct(v, d=0):
    return K.fmt_pct(v, d).replace("-", "−") if _f(v) else "n/a"


def times(v, d=1):
    return K.fmt_x(v, d) if _f(v) else "n/a"


def gap_txt(g):
    return pct(100 * g, 0) if _f(g) else "n/a"


def read_chip(read):
    cls = {"Undemanding": "chip-green", "Fair": "chip-amber", "Demanding": "chip-red"}.get(read or "", "chip-grey")
    return f'<span class="chip {cls}">{esc(read or "n/a")}</span>'


def wrap(s):
    """A long text cell that may wrap inside the site's nowrap tables."""
    return f'<span style="white-space:normal;display:inline-block;min-width:220px;max-width:420px">{s}</span>'


def fit_desc(*parts):
    s = " ".join(p.strip() for p in parts if p and p.strip())
    if len(s) <= DESC_MAX:
        return s
    cut = s[:DESC_MAX - 1].rsplit(" ", 1)[0].rstrip(",;:·—-")
    return cut + "…"


def fit_title(*cands):
    for c in cands:
        if c and len(c) <= TITLE_MAX:
            return c
    return cands[-1][:TITLE_MAX - 1].rstrip() + "…"


def name_of(C, sym):
    if sym in NAMES:
        return NAMES[sym]
    co = (C.get("companies") or {}).get(sym) or (C.get("hyper") or {}).get(sym) or {}
    return co.get("name") or sym


def date_of(C):
    return C.get("prices_as_of") or C.get("as_of") or dt.date.today().isoformat()


def updated_of(C):
    ds = [d for d in (C.get("as_of"), C.get("prices_as_of")) if d]
    ds += [(co.get("contracts") or {}).get("checked") for co in (C.get("companies") or {}).values() if (co.get("contracts") or {}).get("checked")]
    return max(ds) if ds else dt.date.today().isoformat()


# ── SpaceX's tenant contracts (2026-11-30): every figure comes from the ledger's dated steps, the latest filing first ──
def _tenants(C, sym="SPCX"):
    co = (C.get("companies") or {}).get(sym) or {}
    return co.get("contracts") or {}, (co.get("calc") or {}).get("contracts") or {}


def _fee(v):
    return f"${v:.2f}".rstrip("0").rstrip(".") + "B" if _f(v) else "n/a"


def _steps(row):
    return sorted(row.get("steps") or [], key=lambda x: x.get("d") or "")


def _month(s):
    return dt.date.fromisoformat((s + "-01")[:10]).strftime("%B %Y") if s else ""


def _day(s):
    d = dt.date.fromisoformat(s)
    return f"{d.day} {d.strftime('%B %Y')}"


def tenant_fees(C, sym="SPCX"):
    """'Anthropic about $3.1B a month from December 2026, up from $1.25B in May; Google $0.92B a month'."""
    ct, t = _tenants(C, sym)
    out = []
    for r in t.get("rows") or []:
        st = _steps(next((x for x in ct.get("rows") or [] if x.get("cust") == r.get("cust")), {}))
        grew = len(st) > 1 and st[0]["fee"] != st[-1]["fee"]
        out.append(f"{r['cust']} " + (f"about {_fee(st[-1]['fee'])} a month from {_month((ct.get('full_from') or '')[:7])}, up from "
                                      f"{_fee(st[0]['fee'])} in {st[0].get('signed') or _month(st[0]['d'][:7])}" if grew else f"{_fee(r['fee'])} a month"))
    return "; ".join(out)


def tenant_exit_text(C, sym="SPCX"):
    ct, t = _tenants(C, sym)
    row = max(ct.get("rows") or [{}], key=lambda r: (_steps(r) or [{"fee": 0}])[-1]["fee"])
    ex = [e for e in t.get("exits") or [] if e.get("cust") == row.get("cust")]
    if not ex:
        return ""
    locks = " and ".join(_month(e["lock"]) if len(e["lock"]) == 7 else _day(e["lock"]) for e in ex)
    return (f"{row['cust']}'s contracts run into {row.get('to')}" + (f" (up to {bn(row['ceiling'])} in all)" if _f(row.get("ceiling")) else "")
            + f", but after lock-ins to {locks} either side can cancel on {ct.get('notice_days', 90)} days' notice.")


BASE_LAB = {"target": "The company target (the read above)", "signed": "Signed rent plus its own AI products",
            "extra": "The target plus the latest step, if that step is extra"}


def tenants_section(C, sym):
    """Who rents it and when they can leave: the fee's dated filings, the exit windows and the read on each count."""
    ct, t = _tenants(C, sym)
    if not t.get("rows") or not t.get("exits"):
        return ""
    nm = name_of(C, sym)
    fee_rows = [[esc(r["cust"]), f'<a href="{esc(s["url"])}" rel="noopener">{esc(s["src"])}</a>', _day(s["d"]), _fee(s["fee"]),
                 bn(s["ceiling"]) if _f(s.get("ceiling")) else "n/a", wrap(esc(s.get("note") or ""))]
                for r in ct.get("rows") or [] for s in _steps(r)]
    exit_rows = [[esc(e["cust"]), _month(e["lock"]) if len(e["lock"]) == 7 else _day(e["lock"]),
                  _day(e["exit_from"]) if e["exit_from"] == e["exit_to"] else f"{_day(e['exit_from'])} to {_day(e['exit_to'])}",
                  esc(e.get("to") or "")] for e in t["exits"]]
    reads = [[esc(BASE_LAB.get(b["k"], b["k"])), bn(b["run_rate"]), mw(b["per_mw"]), gap_txt(b.get("gap")), read_chip(b.get("read"))]
             for b in t.get("bases") or [] if b.get("read")]
    k = t.get("locked") or {}
    lead = (f"Named tenants' rent covers {100 * t['now_share']:.0f}% of the {bn(t['run_rate'])} a year AI run-rate behind the read, against "
            f"{100 * t['first_share']:.0f}% on the first filings: {tenant_fees(C, sym)}. " + tenant_exit_text(C, sym))
    if _f(k.get("lo")) and _f(k.get("ceiling")):
        lead += (f" From {_month(k['from'][:7])} that locks in about ${k['lo']:.0f}–{k['hi']:.0f}B of the {bn(k['ceiling'])} (E: the filing does not "
                 "say how the fee splits between the two lock-ins).")
    out = [f'<h2 id="tenants">Who rents {esc(nm)}\'s compute, and when they can leave</h2><p>{esc(lead)}</p>',
           K.table(["Tenant", "Filing", "Date", "Fee a month", "Up to, whole term", "What it says"], fee_rows,
                   caption="Every figure stays with its date and filing; the latest one sets forward revenue."),
           K.table(["Tenant", "Locked in to", "First possible exit", "Otherwise runs to"], exit_rows,
                   caption=f"First possible exit = the end of the lock-in plus {ct.get('notice_days', 90)} days' notice. Where the filing gives only a "
                           "month, the exit is a range.")]
    if reads:
        same = {b.get("read") for b in t["bases"]}
        head = (f"<p>The bigger contract does not change the read: it is {esc(next(iter(same)))} on every count below. Most of this rent was "
                "signed before the company set its target, so the contract is not added on top of it; the last count adds only the latest step."
                if len(same) == 1 else "<p>The read depends on how delivered revenue is counted.")
        if _f(t.get("fair_run_rate")):
            head += f" A Fair read would need about {bn(t['fair_run_rate'])} a year of AI revenue on today's MW."
        out.append("<h3>Does the bigger contract change the read?</h3>" + head + "</p>"
                   + K.table(["How delivered is counted", "AI revenue a year", "Per MW-year", "Gap", "Read"], reads))
    if ct.get("checks"):
        out.append("<h3>How it was checked</h3>" + ul([esc(x) for x in ct["checks"]]))
    return "".join(out)


def tenants_faq(C, sym):
    ct, t = _tenants(C, sym)
    if not t.get("rows"):
        return []
    r = max(t["rows"], key=lambda x: x["annual"])
    st = _steps(next(x for x in ct["rows"] if x["cust"] == r["cust"]))
    nm, path = name_of(C, sym), "; ".join(f"{_fee(s['fee'])} a month in {s['src']} ({_day(s['d'])})" for s in st)
    faq = [(f"How much does {r['cust']} pay {nm} for AI compute?",
            f"About {_fee(st[-1]['fee'])} a month (about {bn(r['annual'])} a year) {st[-1]['note']}, per {st[-1]['src']}. Filing by filing: {path}."
            + (f" That is {100 * r['share']:.0f}% of the {bn(t['run_rate'])} a year AI run-rate behind the read." if _f(r.get("share")) else ""))]
    if tenant_exit_text(C, sym):
        ex = [e for e in t["exits"] if e["cust"] == r["cust"]]
        faq.append((f"Can {r['cust']} cancel its {nm} compute contract?",
                    tenant_exit_text(C, sym) + " The first possible exits are "
                    + " and ".join(f"{_day(e['exit_from'])} to {_day(e['exit_to'])}" if e["exit_from"] != e["exit_to"] else _day(e["exit_from"]) for e in ex)
                    + "."))
    return faq


def ai_path(slug):
    return f"/stock/{slug}/ai-compute/"


def app_link(sym):
    return "/#company=" + quote(sym, safe="") + "&sec=compute"


def _slug(sym, D=None):
    if D is not None and getattr(D, "by", None) and sym in D.by:
        return D.by[sym]["slug"]
    try:
        from seo_pages import sym_slug
        return sym_slug(sym)
    except Exception:                                          # pragma: no cover
        return K.slugify(sym.replace(".", "-"))


def ordered_neos(C):
    comps = C.get("companies") or {}
    rank = [s for s in (C.get("rank") or []) if s in comps]
    return rank + [s for s in NEOS if s in comps and s not in rank]


# ═══════════════════════════════ blocks ═══════════════════════════════
def facts_html(items):
    return '<ul class="facts">' + "".join(f"<li>{x}</li>" for x in items if x) + "</ul>"


def ul(items):
    items = [x for x in items if x]
    return ("<ul>" + "".join(f"<li>{x}</li>" for x in items) + "</ul>") if items else ""


def faq_html(faq):
    return ('<h2 id="faq">Questions</h2><dl class="faq">'
            + "".join(f"<dt>{esc(q)}</dt><dd>{esc(a)}</dd>" for q, a in faq) + "</dl>")


def faq_ld(faq):
    return {"@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]}


def dl_label(it):
    bits = [it.get("fmt"), f"{it['pages']} pages" if _f(it.get("pages")) else "", it.get("note"), it.get("size")]
    return f"{it.get('label') or 'File'} ({', '.join(b for b in bits if b)})"


def downloads_html(items, *, report_link=True, h2=True, note=True):
    """The download buttons (stable /downloads/<file> URLs) + the report page link."""
    if not items and not report_link:
        return ""
    btns = "".join(f'<a class="btn{" pri" if i == 0 else ""}" href="/{esc(it["href"])}" type="{MIME.get(it.get("kind"), "")}" download>'
                   f'⬇ {esc(dl_label(it))}</a>' for i, it in enumerate(items))
    more = f'<a class="btn" href="{REPORT}">Read the full analysis →</a>' if report_link else ""
    head = '<h2 id="downloads">Download the report and the model</h2>' if h2 else ""
    note = "" if not note else ('<p class="note">The PDF is the full 12-page report; the Excel model carries every assumption as a live '
            'formula, so the cost floor, payback and implied prices recompute when an input changes.</p>'
            if any(it.get("kind") == "xlsx" for it in items) else
            '<p class="note">The PDF is the full report, with every chart and source.</p>' if items else "")
    return f'{head}<div class="ctas">{btns}{more}</div>{note}'


def chart_html(fname, caption):
    """One of the report's charts (state/compute/report_charts/), framed white so its fixed ink reads in dark mode."""
    p = CHARTS / fname
    try:
        svg = p.read_text(encoding="utf-8")
    except OSError:
        return ""
    if not svg.lstrip().startswith("<svg"):
        return ""
    return ('<figure style="margin:10px 0 4px;max-width:820px"><div style="background:#fff;border:1px solid var(--border);'
            f'border-radius:6px;padding:6px">{svg}</div><figcaption class="note">{esc(caption)}</figcaption></figure>')


def tiles_html(tiles):
    T = [t for t in tiles or [] if isinstance(t, (list, tuple)) and len(t) >= 2]
    if not T:
        return ""
    return '<div class="cv-tiles">' + "".join(
        f'<div class="cv-tile"><div class="k">{esc(t[0])}</div><div class="v">{esc(t[1])}</div>'
        + (f'<div class="s">{esc(t[2])}</div>' if len(t) > 2 and t[2] else "") + "</div>" for t in T) + "</div>"


def numline_svg(rows, floor=None, title=""):
    """Horizontal bars in $M per MW-yr: rows [(label, lo, hi, kind)], kind 'subj' (this company) or 'ref'; a dashed
    line at the cost floor. Ranges draw a solid bar to lo and a lighter one to hi. Theme-aware (seo_kit tokens)."""
    rows = [r for r in rows if _f(r[1])]
    if not rows:
        return ""
    hi = max(max(r[1], r[2] if _f(r[2]) else r[1]) for r in rows + ([("f", floor, floor, "")] if _f(floor) else []))
    top = K.nice_ticks(0, hi * 1.08, 6)
    xmax = top[-1] if top and top[-1] >= hi else hi * 1.1
    W, L, R, T, rh = 640, 210, 70, 16, 24
    H = T + rh * len(rows) + 26
    pw = W - L - R
    X = lambda v: L + v / xmax * pw   # noqa: E731
    o = [f'<svg viewBox="0 0 {W} {H}" class="chart" role="img" aria-label="{esc(title)}">']
    for t in top:
        o.append(f'<line x1="{X(t):.1f}" y1="{T - 4}" x2="{X(t):.1f}" y2="{H - 22}" class="grid"/>'
                 f'<text x="{X(t):.1f}" y="{H - 8}" class="tick" text-anchor="middle">${t:g}M</text>')
    for i, (lab, lo, hi_, kind) in enumerate(rows):
        y = T + i * rh
        fill = "var(--accent)" if kind == "subj" else "var(--grey-chip)"
        o.append(f'<text x="{L - 8}" y="{y + 15}" class="axis" text-anchor="end">{esc(lab)}</text>')
        o.append(f'<rect x="{L}" y="{y + 4}" width="{max(1.0, X(lo) - L):.1f}" height="14" rx="2" style="fill:{fill};opacity:.85"/>')
        end = lo
        if _f(hi_) and hi_ > lo:
            o.append(f'<rect x="{X(lo):.1f}" y="{y + 4}" width="{X(hi_) - X(lo):.1f}" height="14" rx="2" style="fill:{fill};opacity:.35"/>')
            end = hi_
        o.append(f'<text x="{X(end) + 5:.1f}" y="{y + 15}" class="lab">{esc(rng(lo, hi_) if _f(hi_) and hi_ > lo else mw(lo))}</text>')
    if _f(floor):
        o.append(f'<line x1="{X(floor):.1f}" y1="{T - 6}" x2="{X(floor):.1f}" y2="{H - 22}" class="ln-ref"/>'
                 f'<text x="{X(floor) + 4:.1f}" y="{T - 6 if T > 10 else 10}" class="lab">cost floor {esc(mw(floor))}</text>')
    o.append("</svg>")
    return "".join(o)


def neo_matrix(C, D=None, me=None, pages=None):
    """The four listed neoclouds side by side (tonight's prices), research order; links to their AI compute pages."""
    comps = C.get("companies") or {}
    rows, cls = [], []
    for s in ordered_neos(C):
        co = comps[s]
        c, lv = co.get("calc") or {}, co.get("live") or {}
        nm = esc(name_of(C, s))
        link = (f'<a href="{ai_path(_slug(s, D))}">{nm}</a>' if (pages is None or s in pages) and s != me else nm)
        tk = f' <span class="note">{esc(s)}</span>' if name_of(C, s) != s else ""
        rows.append([link + tk, read_chip(c.get("read")), gap_txt(c.get("gap")),
                     mw(c.get("implied_fleet")), mw(c.get("implied_plan")), mw(co.get("delivered_per_mw")),
                     bn(c.get("mcap")), bn(c.get("ev")), times(c.get("ev_rr_ebitda")), times(c.get("backlog_ev"), 2),
                     pct(lv.get("r_3m"))])
        cls.append("subj" if s == me else "")
    if not rows:
        return ""
    return K.table(["Company", "Read", "Gap", "Price asks: today's MW", "With growth plan", "Delivered", "Market cap", "EV",
                    "EV ÷ run-rate EBITDA", "Backlog ÷ EV", "3M price"], rows, cls_rows=cls,
                   caption=f"$M of revenue per MW of critical IT per year. Ranked by what the price asks, least first. "
                           f"Prices {esc(K.fmt_date(date_of(C)))} close.")


def hyper_matrix(C, D=None, me=None, pages=None):
    H = C.get("hyper") or {}
    rows, cls = [], []
    for s in HYPERS:
        h = H.get(s)
        if not h:
            continue
        lv = h.get("live") or {}
        nm = esc(h.get("name") or name_of(C, s))
        link = f'<a href="{ai_path(_slug(s, D))}">{nm}</a>' if (pages is None or s in pages) and s != me else nm
        rows.append([link, bn(h.get("cloud_rev_q")) if _f(h.get("cloud_rev_q")) else "—", pct(h.get("growth")) if _f(h.get("growth")) else "—",
                     esc(h.get("op_margin") or "—"), bn(h.get("backlog")) if _f(h.get("backlog")) else "—",
                     bn(h.get("capex_q")), bn(h.get("capex_26")),
                     f"{h['inc_rev_per_capex']:.2f}" if _f(h.get("inc_rev_per_capex")) else "—",
                     times(lv.get("fwd_pe")), pct(lv.get("r_3m"))])
        cls.append("subj" if s == me else "")
    if not rows:
        return ""
    return K.table(["Company", "Cloud revenue (Q3-26)", "YoY", "Margin", "Backlog", "Capex (qtr)", "2026 capex",
                    "Revenue added per $ capex", "Fwd P/E", "3M price"], rows, cls_rows=cls,
                   caption="Q3-26 figures from company releases; Fwd P/E and 3-month price change from TradingView "
                           f"({esc(K.fmt_date(date_of(C)))}). \"Revenue added per $ capex\" = annualised cloud revenue "
                           "added in a year ÷ capex over the same period (crude: revenue lags capex).")


def ladder_table(C):
    rows = [[esc(r.get("label")), rng(r.get("lo"), r.get("hi")), esc(r.get("tag") or ""), wrap(esc(r.get("note") or ""))]
            for r in C.get("ladder") or [] if _f(r.get("lo"))]
    return K.table(["Contract", "$M per MW-yr", "Tag", "Basis"], rows,
                   caption="Revenue per MW of critical IT per year. Tags: R reported · G guided · P press · E our estimate.") if rows else ""


def unit_table(C):
    rows = [[mw(u.get("price"), 1), f"${u['gpu_hr']:.2f}" if _f(u.get("gpu_hr")) else "n/a", f"{u['ebitda']:.1f}",
             f"{u['pretax']:+.1f}".replace("-", "−"), f"{u['payback']:.1f} yrs", times(u.get("cover5")),
             pct(u.get("margin"))]
            for u in C.get("unit") or [] if all(_f(u.get(k)) for k in ("price", "ebitda", "pretax", "payback"))]
    return K.table(["Price per MW-yr", "Per GB300-hour", "EBITDA ($M)", "Pre-tax ($M)", "Payback", "5-yr EBITDA ÷ capex",
                    "Pre-tax margin"], rows,
                   caption="One MW of GB300 capacity owned outright: $46M of capex, 70% borrowed; only the rent changes.") if rows else ""


def chain_table(C):
    rows = [[esc(r.get("label")), rng(r.get("lo"), r.get("hi"), "B"), wrap(esc(r.get("note") or ""))]
            for r in C.get("chain") or [] if _f(r.get("lo"))]
    return K.table(["Who", "Revenue per GW-year", "Basis"], rows,
                   caption="Per GW of critical IT (about 476,000 GB300 GPUs) per year; $B per GW-year = $M per MW-year.") if rows else ""


def resale_table(C):
    rows = [[f"{esc(r.get('lease_label'))} ({mw(r.get('lease'))})", f"{esc(r.get('resale_label'))} ({mw(r.get('resale'), 0)})",
             pct(r.get("margin"))] for r in C.get("resale") or [] if _f(r.get("lease")) and _f(r.get("margin"))]
    return K.table(["Lease the hyperscaler pays", "Resale", "Gross margin"], rows,
                   caption="What a hyperscaler makes on capacity it rents from a neocloud (it adds ~$1.5M per MW of network, "
                           "software and support). Our estimates (E).") if rows else ""


def musk_table(C):
    rows = [[esc(r.get("label")), bn(r.get("arr"))] for r in C.get("musk") or [] if _f(r.get("arr"))]
    return K.table(["13 GW of SpaceX compute", "Annual revenue"], rows,
                   caption="Testing $500B–1T of AI revenue by end-2027: what 13 GW earns at each price per watt-year.") if rows else ""



def _usd_k(s):
    """'$14k' -> '$14,000' (the page check bans the $NNk form)."""
    return re.sub(r"\$(\d+(?:\.\d+)?)k\b", lambda m: "${:,.0f}".format(float(m.group(1)) * 1000), s)


def gpu_table(C):
    """What a GPU costs (2026-11-26): per-GPU purchase ranges = system/rack price ÷ GPUs; compute.json gpu_prices."""
    G = C.get("gpu_prices") or {}
    rows = [[esc(r.get("name")), esc(r.get("year")), (esc(r.get("tdp")) + " W") if r.get("tdp") else "n/a", esc(r.get("mem")),
             "${:,}–{:,}".format(int(r.get("lo") * 1000), int(r.get("hi") * 1000)), wrap(esc(_usd_k(r.get("basis") or ""))), esc(r.get("rent") or ""), esc(r.get("tag") or "")]
            for r in G.get("rows") or [] if _f(r.get("lo"))]
    if not rows:
        return ""
    return ('<h2 id="gpu-prices">What a GPU costs: Nvidia and AMD prices per GPU</h2><p>' + esc(G.get("note") or "") + ' About 476,000 '
            'GB300s fit in 1 GW of critical IT, so at $56,000–90,000 each the GPU systems for 1 GW cost about $27–43B.</p>'
            + K.table(["GPU", "Year", "Power", "Memory", "Price per GPU", "How it is measured", "Rent / GPU-hour", "Tag"], rows,
                      caption="Purchase price per GPU, 2026, as of " + esc(G.get("as_of") or "") + ". Tags: P press · A analyst · E estimate. Rent = Nov-2026 on-demand quotes."))


def capex_table(C):
    """Hyperscaler capex per year and backlog vs 2026 capex (2026-11-26); compute.json hyper_capex."""
    H = C.get("hyper_capex") or {}
    yrs = H.get("years") or ["2024", "2025", "2026"]
    cap = [[esc(x.get("co"))] + ["$%sB" % v for v in x.get("v") or []] + [wrap(esc(x.get("note") or ""))] for x in H.get("capex") or []]
    co = {"Microsoft": "Microsoft", "Oracle": "Oracle", "AWS": "Amazon", "Google Cloud": "Alphabet"}
    last = {x.get("co"): (x.get("v") or [None])[-1] for x in H.get("capex") or []}
    bl = [[esc(x.get("co")), esc(x.get("what")), "$%sB" % x.get("v"), esc(x.get("asof")), esc(x.get("prev") or ""),
           ("%.1f×" % (x.get("v") / last[co[x.get("co")]])) if _f(last.get(co.get(x.get("co")))) else "n/a"] for x in H.get("backlog") or []]
    if not cap:
        return ""
    return ("<h3>Capex per year</h3>" + K.table(["Company"] + list(yrs) + ["Note"], cap, caption="$B. Company filings and calls.")
            + "<h3>Backlog vs 2026 capex</h3>" + K.table(["Business", "What", "Backlog", "As of", "Earlier", "× 2026 capex"], bl,
                                                         caption=esc(H.get("note") or "")))


# ═══════════════════════════════ inside a gigawatt (2026-11-27) ═══════════════════════════════
_TAG_RANK = {"R": 0, "G": 1, "P": 2, "A": 3, "E": 4}
_TAG_WORD = {"R": "reported", "G": "guided", "P": "press", "A": "analyst estimate", "E": "our estimate"}


def _no_k(s):
    """'$14k' / '$1,300k' / '$ 600 k' -> '$14,000' … (the page check bans the $NNk form)."""
    def f(m):
        v = float(m.group(1).replace(",", "")) * 1000
        return "${:,.0f}".format(v)
    return re.sub(r"\$\s?(\d[\d,]*(?:\.\d+)?)\s?k\b", f, str(s or ""))


def _ctext(s):
    """Visible text from the component files: no $NNk, buy/sell verbs reworded (the build already does; kept as a guard)."""
    t = _no_k(s)
    to = {"sells": "supplies", "sell": "supply", "selling": "supplying", "buys": "purchases", "buy": "purchase", "buying": "purchasing"}
    return re.sub(r"\b(sells|sell|selling|buys|buy|buying)\b",
                  lambda m: to[m.group(1).lower()].capitalize() if m.group(1)[0].isupper() else to[m.group(1).lower()], t, flags=re.I)


def _cbn(v):
    if not _f(v):
        return "n/a"
    return "${:,.0f}M".format(v * 1000) if abs(v) < 0.095 and v else "${:.1f}B".format(v)


def component_rows(C):
    """[(component, value $B)] for the capex blocks in build order; [] when compute.json has no lane data yet."""
    comps = C.get("components") or {}
    meta = C.get("components_meta") or {}
    order = [c for c in (meta.get("order") or list(comps)) if c in comps]
    cap = [comps[c] for c in order if comps[c].get("capex", True) and _f((comps[c].get("per_gw") or {}).get("value_bn"))]
    if not cap or all(c.get("stub") for c in cap):
        return []
    return [(c, c["per_gw"]["value_bn"]) for c in cap]


def key_prices(c, n=3):
    """The block's 2–3 headline unit prices: reported/guided first, then press, analyst, estimate; newest first."""
    R = [p for p in c.get("prices") or [] if p.get("item") and p.get("date") and p.get("tag")]
    R.sort(key=lambda p: (_TAG_RANK.get(p["tag"], 9), [-ord(ch) for ch in str(p["date"])]))
    return R[:n]


def components_section(C, D=None, pages=None):
    """Inside a gigawatt: what each part costs — component table ($/GW, %, range), key unit prices, listed players."""
    rows = component_rows(C)
    if not rows:
        return ""
    tot = sum(v for _, v in rows)
    meta = C.get("components_meta") or {}
    t1 = []
    for c, v in rows:
        pg = c.get("per_gw") or {}
        lo, hi = pg.get("low_bn"), pg.get("high_bn")
        rng = (f"{_cbn(lo)}–{_cbn(hi)}" if _f(lo) and _f(hi) and hi > lo else "n/a")
        sh = v / tot * 100 if tot else 0
        t1.append([esc(c.get("label") or c.get("id")), _cbn(v), ("{:.1f}%" if sh < 10 else "{:.0f}%").format(sh),
                   rng, esc(pg.get("tag") or "") + (" (base split)" if c.get("stub") else "")])
    t1.append(["<b>Total build per GW of critical IT</b>", f"<b>{_cbn(tot)}</b>", "100%", "", ""])
    el = (C.get("components") or {}).get("electricity") or {}
    py = (el.get("per_year") or {})
    els = next((s for s in el.get("sliders") or [] if _f(s.get("default")) and _f(s.get("qty_per_gw"))), None)
    elec = ""
    if _f(py.get("value_bn")) and els:
        elec = (f'<p class="note">Electricity is an operating cost, not capex: about {_cbn(py["value_bn"])} a year per GW at '
                f'${els["default"]:,.0f} per MWh ({els["qty_per_gw"] / 1e6:.1f} TWh a year).</p>')
    t2 = []
    for c, _ in rows + ([(el, None)] if el.get("prices") else []):
        for p in key_prices(c):
            src = p.get("src") or ""
            link = (f'<a href="{esc(src)}" rel="noopener">{esc(re.sub(r"^www[.]", "", src.split("/")[2]))}</a>'
                    if re.match(r"^https?://[^/\s]+", src) else "")
            t2.append([esc(c.get("label") or c.get("id")), esc(_ctext(p["item"])), esc(_ctext(p.get("value") or "")),
                       esc(p["date"]), f'{esc(p["tag"])} <span class="muted">{esc(_TAG_WORD.get(p["tag"], ""))}</span>', link])
    t3, seen = [], set()
    for c, _ in rows:
        for p in (c.get("players") or [])[:8]:
            sym = p.get("sym") or p.get("ticker") or ""
            if (c.get("id"), sym) in seen:
                continue
            seen.add((c.get("id"), sym))
            tk = esc(sym)
            if sym and p.get("in_universe") and (pages is None or sym in pages):
                tk = f'<a href="/stock/{esc(_slug(sym, D))}/">{esc(sym)}</a>'
            t3.append([esc(c.get("label") or c.get("id")), esc(_ctext(p.get("name") or sym)), tk,
                       wrap(esc(_ctext(" · ".join(x for x in (p.get("role"), p.get("share")) if x))))])
    lanes = ", ".join(sorted({x.get("as_of") or "" for x in meta.get("lanes") or [] if x.get("as_of")}))
    out = ('<h2 id="inside-gw">Inside a gigawatt: what each part costs</h2>'
           f'<p>Building 1 GW of critical IT (about 476,000 GB300 GPUs) costs about {_cbn(tot)}. The table splits that bill into '
           'its blocks; each block is the sum of its parts, and every unit price below is dated and tagged.</p>'
           + K.table(["Block", "$ per GW", "Share of the build", "Range", "Tag"], t1,
                     caption="Capex per GW of critical IT, GB300 NVL72" + (f", research as of {esc(lanes)}" if lanes else "")
                     + ". Tags: R reported · G guided · P press · A analyst estimate · E our estimate.")
           + elec)
    if t2:
        out += ("<h3>Key unit prices</h3>"
                + K.table(["Block", "Item", "Price", "Date", "Tag", "Source"], t2,
                          caption="Two or three headline prices per block: company filings and releases first, then press."))
    if t3:
        out += ("<h3>Listed companies in each block</h3>"
                + K.table(["Block", "Company", "Ticker", "Role"], t3, caption="Listed suppliers named in filings and press; not a ranking."))
    out += ('<p class="note">The live version has sliders for each unit price (memory, GPUs, optics, turbines, transformers…) and '
            'carries the whole calculation through to profit and payback: <a href="/' + esc(REPORT_ROUTE) + '">open it in the app</a>.</p>')
    return out


def gpu_faq(C):
    G = C.get("gpu_prices") or {}
    R = {r.get("name", "").split(" ")[0]: r for r in G.get("rows") or []}
    out = []
    g, h = R.get("GB300"), R.get("H100")
    if g and h:
        out.append(("How much does one Nvidia GPU cost?",
                    "Nvidia ships servers and 72-GPU racks rather than loose chips, so the price per GPU is the system price divided by "
                    "the GPUs in it. In 2026: H100 about $%s–%sk new, GB300 about $%s–%sk (NVL72 rack ÷ 72), Vera Rubin about $108–122k. "
                    "Big buyers pay roughly 20–40%% below street." % (h["lo"], h["hi"], g["lo"], g["hi"])))
        out.append(("How many GPUs does 1 GW need, and what do they cost?",
                    "About 476,000 GB300s per GW of critical IT (about 2.1 kW each, all-in); SpaceX's filing gives the same ratio "
                    "(110,000 GB300s for 220 MW). At $%s,000–%s,000 each, the GPU systems cost about $27–43B per GW." % (g["lo"], g["hi"])))
    return out


def sources_html(C, syms):
    items = []
    for s in syms:
        co = (C.get("companies") or {}).get(s)
        for lab, url in (co or {}).get("sources") or []:
            if re.match(r"^https?://", str(url or "")):
                items.append(f'<li><a href="{esc(url)}" rel="noopener">{esc(name_of(C, s))}: {esc(lab)}</a></li>')
    if any(s in HYPERS or s == "NVDA" for s in syms):
        for lab, url in C.get("hyper_sources") or []:
            if re.match(r"^https?://", str(url or "")):
                items.append(f'<li><a href="{esc(url)}" rel="noopener">{esc(lab)}</a></li>')
    return ("<ul>" + "".join(items) + "</ul>") if items else ""


def method_html(C):
    A = (C.get("model") or {}).get("A") or {}
    return (f'<p class="note">{esc(C.get("method") or "")}</p>'
            f'<p class="note">Unit model: GB300 at {KW_PER_GPU} kW per GPU all-in (476 per MW of critical IT); Vera Rubin '
            f'306 per MW; PUE {PUE}. Capex $46M per MW (range ${CAPEX_RANGE[0]}–{CAPEX_RANGE[1]}M); opex '
            f'${A.get("opex", 2.5)}M per MW-year; hardware over {A.get("life_hw", 6)} years, buildings over '
            f'{A.get("life_shell", 20)}; {round(100 * A.get("ltv", 0.7))}% debt; tax {round(100 * A.get("tax", 0.21))}%; '
            f'cost of capital {round(100 * A.get("wacc", 0.1))}%. Market data: TradingView '
            f'({esc(K.fmt_date(date_of(C)))} close). Company filings first (10-Q, 8-K, 6-K, letters, call transcripts), '
            'press second; figures are tagged R reported · G guided · P press · E our estimate.</p>')


NOT_ADVICE_LINE = ('<p class="note"><b>Not investment advice.</b> The reads describe what each share price implies '
                   'about the business, set beside what it delivers; they are not recommendations. Research and '
                   'education only.</p>')


# ═══════════════════════════════ the report page ═══════════════════════════════
def _unit(C, price):
    return next((u for u in C.get("unit") or [] if _f(u.get("price")) and abs(u["price"] - price) < 1e-9), {})


def _mark(C, key):
    return (C.get("marks") or {}).get(key) or {}


def _capex(C, gen="GB300"):
    c = ((C.get("model") or {}).get("capex") or {}).get(gen) or {}
    return c.get("hw"), (c.get("shell") or 0) + (c.get("other") or 0), sum(v for v in c.values() if _f(v)) if c else None


def _implied_sentence(C, s):
    co = (C.get("companies") or {}).get(s) or {}
    c = co.get("calc") or {}
    if not _f(c.get("implied_fleet")):
        return ""
    nm = name_of(C, s)
    inp = ((C.get("model") or {}).get("implied_inputs") or {}).get(s) or {}
    plan = ""
    if _f(c.get("implied_plan")) and _f(inp.get("mw_now")):
        tot = inp["mw_now"] + (inp.get("mw_pipe") or 0)
        plan = f"; {mw(c['implied_plan'])} if the plan to {tot / 1000:g} GW is built"
    return (f"<b>{esc(nm)}</b> asks {mw(c['implied_fleet'])} per MW-year on today's "
            f"{inp['mw_now'] / 1000:g} GW against {mw(co.get('delivered_per_mw'))} delivered "
            f"({gap_txt(c.get('gap'))}, {esc(c.get('read') or 'n/a')}){plan}." if _f(inp.get("mw_now")) else
            f"<b>{esc(nm)}</b> asks {mw(c['implied_fleet'])} per MW-year against {mw(co.get('delivered_per_mw'))} delivered "
            f"({gap_txt(c.get('gap'))}, {esc(c.get('read') or 'n/a')}).")


def report_faq(C):
    M = C.get("model") or {}
    g = M.get("gpus_per_mw") or {}
    hw, bld, tot = _capex(C)
    vr = _capex(C, "VR")[2]
    floor = M.get("floor")
    new, short, spot = _mark(C, "new"), _mark(C, "short"), _mark(C, "spot")
    u22 = _unit(C, 22)
    faq = []
    if _f(g.get("GB300")):
        faq.append(("How many GPUs fit in 1 MW of AI compute?",
                    f"About {g['GB300']} Nvidia GB300 GPUs fit in 1 MW of critical IT at {KW_PER_GPU} kW each all-in (GPU, CPU, "
                    f"network and storage)" + (f"; about {g['H100']} H100s or {g['VR']} Vera Rubin GPUs" if _f(g.get("H100")) and _f(g.get("VR")) else "")
                    + f". Per MW of grid power (PUE {PUE}) that is about {round(g['GB300'] / PUE)} GB300s, so 1 GW from the grid holds "
                    f"about {round(g['GB300'] * 1000 / PUE / 1000) * 1000:,}."))
    if _f(tot):
        faq.append(("What does 1 MW and 1 GW of AI data-centre capacity cost?",
                    f"About ${tot:g}M per MW of critical IT for a GB300 build: ${hw:g}M of hardware and ${bld:g}M of building, "
                    f"power gear, cooling and land (range ${CAPEX_RANGE[0]}–{CAPEX_RANGE[1]}M). That is about ${tot:g}B per GW "
                    f"of IT, or about ${tot / PUE:.0f}B per GW drawn from the grid."
                    + (f" Vera Rubin is about ${vr:g}M per MW: fewer GPUs per MW, each costing more." if _f(vr) else "")))
    may = next((r for r in C.get("ladder") or [] if str(r.get("label", "")).startswith("SpaceX–Anthropic") and _f(r.get("lo"))), None)
    if new:
        faq.append(("How much do neoclouds charge per MW per year, and on which MW?",
                    f"New four-to-five-year take-or-pay contracts signed in Q3-2026 run at {rng(new.get('lo'), new.get('hi'))} "
                    f"per MW of critical IT per year (IREN about $22M; Nebius above $25M of annual contract value)."
                    + (f" Short-term contracts run at {rng(short.get('lo'), short.get('hi'))}" if short else "")
                    + (f" and SpaceX's newest rentals at about {rng(spot.get('lo'), spot.get('hi'))}"
                       + (f" (its May 2026 deal with Anthropic works out at about {mw(may.get('lo'), 0)})." if may else ".") if spot else ".")
                    + " 2025 leases sit at $9.7–12.9M. \"MW\" here is critical-IT megawatts, the power the servers, network "
                    "and storage draw before cooling; quoted per grid MW the same price is about 20% lower, per GPU-chip MW higher. "
                    + (f"$22M per IT-MW is about ${u22['gpu_hr']:.2f} per GB300-hour." if _f(u22.get("gpu_hr")) else "")))
    cw = (C.get("companies") or {}).get("CRWV") or {}
    cc = cw.get("calc") or {}
    blended = next((r for r in C.get("ladder") or [] if "coreweave" in str(r.get("label", "")).lower()), None)
    if cw:
        faq.append(("How much revenue does CoreWeave earn per MW?",
                    (f"CoreWeave's blended book earns about {rng(blended.get('lo'), blended.get('hi'))} per MW-year "
                     f"({blended.get('note')}), " if blended else f"CoreWeave delivers about {mw(cw.get('delivered_per_mw'))} per MW-year, ")
                    + (f"well below the {rng(new.get('lo'), new.get('hi'))} it signs new contracts at, because most of the book "
                       "is still 2024–25 pricing. " if new else "")
                    + (f"At the {K.fmt_date(date_of(C))} close its share price asks {mw(cc.get('implied_fleet'))} per MW of "
                       f"today's capacity ({gap_txt(cc.get('gap'))} against delivered)." if _f(cc.get("implied_fleet")) else "")))
    pts = (C.get("hyper_text") or {}).get("points") or []
    if pts:
        faq.append(("Why do hyperscalers rent GPU capacity from neoclouds?",
                    "Speed: power, turbines and permits are the bottleneck, so renting brings capacity online sooner. "
                    + " ".join(re.sub(r"\s+", " ", p) for p in pts[:3])))
    musk = {round(r["arr"]): r for r in C.get("musk") or [] if _f(r.get("arr"))}
    if musk:
        faq.append(("Can SpaceX reach $500B–1T of annual AI revenue by end-2027?",
                    "Only with essentially all of its 13 GW goal built and rented at today's spot-like prices. 13 GW × $38.5 per "
                    "watt-year = $500B, and × $77 = $1T. At long-term contract pricing ($22 per watt) the same 13 GW earns "
                    + (f"{bn(musk[286]['arr'])}" if 286 in musk else "about $286B")
                    + "; half rented at spot ($50) earns " + (f"{bn(musk[325]['arr'])}" if 325 in musk else "about $325B")
                    + "; at the cost floor, " + (f"{bn(musk[187]['arr'])}" if 187 in musk else "about $187B")
                    + ". $1T needs about 20 GW or a ~50% Vera Rubin price premium on top."))
    sents = [re.sub(r"<[^>]+>", "", _implied_sentence(C, s)) for s in ordered_neos(C)]
    sents = [s for s in sents if s]
    if sents:
        faq.append(("What do CoreWeave, Nebius, IREN and SpaceX share prices imply?",
                    f"Inverting each price at the {K.fmt_date(date_of(C))} close (the revenue per MW-year the fleet needs to earn "
                    "a 10% return): " + " ".join(sents)
                    + (f" The cost floor, where a new build earns 10%, is {mw(floor)}." if _f(floor) else "")))
    if _f(u22.get("payback")) and _f(floor):
        faq.append(("How fast does 1 MW of GPUs pay back?",
                    f"At a $22M five-year price, EBITDA is about {mw(u22.get('ebitda'))} a year, so the $46M build pays back in "
                    f"{u22['payback']:.1f} years and EBITDA covers capex {times(u22.get('cover5'))} over the contract. At the 2025 "
                    f"Microsoft–IREN price ($9.7M) payback takes {_unit(C, 9.7).get('payback', 6.4):.1f} years, longer than the "
                    f"contract. Pre-tax break-even is ${BREAKEVEN[0]}M; the cost floor (a 10% return) is {mw(floor)}."))
    return faq[:8]


LEFT_OUT = [
    ("\"MW\" is three numbers", "Grid vs critical IT vs GPU chip. $22M per IT-MW = $5.28 per GPU-hour; per chip-MW it is $3.52. Always ask which."),
    ("Blended is not the new price", "CoreWeave's book earns about $11M per MW while it signs at $20–25M. The gap closes only as old "
     "contracts roll off: about 130,000 GPUs in 2027 and 170,000 in 2028."),
    ("Depreciation life", "6 vs 4 years swings pre-tax profit by $3.6M per MW-year. GPU rents rose in 2026, but that reflects scarcity, "
     "not proof of a long life."),
    ("Who signs the cheque", "Investment-grade hyperscalers vs cash-burning labs. IREN about two-thirds investment grade; CoreWeave over 75% "
     "of committed capex tied to investment-grade and enterprise customers; SpaceX's tenants can give 90 days' notice from January 2027, "
     "and one of them, Anthropic, is over half of its AI run-rate."),
    ("\"Cancellable\" revenue", "CoreWeave reclassified $1.9B of deferred revenue to customer liabilities as contracts became cancellable. "
     "Read the termination terms."),
    ("The 2027 supply wave", "About 18 GW is paid for in 2026, more in 2027, plus SpaceX's 10 GW. Spot prices of $40–55M are a scarcity price."),
    ("Self-build caps prices", "A hyperscaler's own cost (about $14M per MW-year, or less with investment-grade money) plus a speed "
     "premium sets the long-run ceiling on renewals."),
    ("Power politics", "Texas and Georgia governors-elect pledge data-centre moratoria; the Texas grid audit reports on 10 Dec; xAI's "
     "Memphis turbines face lawsuits."),
    ("Nvidia turmoil", "The board ousted the CEO (12 Nov) and export curbs followed (16 Nov). Nvidia has been investor, supplier and "
     "backstop to the neoclouds, and is stepping back."),
    ("Dilution and insiders", "CoreWeave: a 35M-share at-the-market programme and $5.3B of insider sales. Nebius: $3.9B of share sales. "
     "IREN: $4.7B of equity in FY26."),
    ("Accounting flatters", "Adjusted EBITDA excludes stock pay (CoreWeave 12% of revenue, Nebius 16%), operating cash flow is swollen "
     "by prepayments, and interest is partly capitalised."),
    ("Custom chips", "Anthropic's about 3.5 GW of TPUs from 2027 and Trainium at AWS shrink the pool of tenants for rented Nvidia capacity."),
    ("Crowding", None),        # short interest from tonight's rows
    ("Rates", "CoreWeave's equity trades on credit spreads; the Fed leans towards hikes (FOMC 9 Dec). Every 1 point on $47B of debt "
     "is about $0.47B a year."),
    ("Inference vs training", "Inference (\"well over half\" of AWS AI revenue) is stickier and less bursty than training, so contracts "
     "tied to inference are steadier than training-only ones."),
]


def left_out_html(C):
    comps = C.get("companies") or {}
    si = [(name_of(C, s), (comps[s].get("live") or {}).get("si_pct")) for s in ("IREN", "NBIS", "CRWV") if s in comps]
    si = [(n, v) for n, v in si if _f(v)]
    items = []
    for i, (h, t) in enumerate(LEFT_OUT, 1):
        if t is None:
            if not si:
                continue
            t = ("Short interest: " + ", ".join(f"{n} {v:.0f}%" for n, v in si) + " of float "
                 f"({K.fmt_date(date_of(C))}). Moves are violent both ways.")
        items.append(f"<b>{esc(h)}.</b> {esc(t)}")
    return "<ol>" + "".join(f"<li>{x}</li>" for x in items) + "</ol>"


def report_page(C, items, D=None, pages=None):
    M = C.get("model") or {}
    g = M.get("gpus_per_mw") or {}
    A = M.get("A") or {}
    hw, bld, tot = _capex(C)
    floor = M.get("floor")
    new, short, spot = _mark(C, "new"), _mark(C, "short"), _mark(C, "spot")
    u22, u97 = _unit(C, 22), _unit(C, 9.7)
    asof = date_of(C)
    comps = C.get("companies") or {}
    order = ordered_neos(C)
    cw_q = dict((comps.get("CRWV") or {}).get("chain_q") or [])
    gpus_grid = round(g.get("GB300", 476) * 1000 / PUE / 1000) * 1000     # prose: about 381,000

    facts = []
    if _f(tot) and _f(hw):
        facts.append(f"<b>${tot:g}M</b> brings 1 MW of critical IT online (GB300): ${hw:g}M of hardware plus ${bld:g}M of building and "
                     f"power. That is about ${tot:g}B per GW of IT, or ${tot / PUE:.0f}B per GW from the grid.")
    if _f(g.get("GB300")):
        facts.append(f"<b>{g['GB300']} GPUs</b> fit in 1 MW of critical IT (GB300 at {KW_PER_GPU} kW each, all-in), or "
                     f"{g.get('VR', 306)} Vera Rubin: about {gpus_grid:,} GB300s per GW from the grid.")
    if new and _f(floor):
        facts.append(f"New five-year contracts sign at <b>{rng(new.get('lo'), new.get('hi'))}</b> per MW-year, against a cost floor of "
                     f"{mw(floor)} (a new build earning 10%). 2025 leases sit at $9.7–12.9M"
                     + (f", short-term at {rng(short.get('lo'), short.get('hi'))}" if short else "")
                     + (f" and spot at {rng(spot.get('lo'), spot.get('hi'))}" if spot else "") + ".")
    if _f(u22.get("payback")):
        facts.append(f"<b>{u22['payback']:.1f} years</b> payback at a $22M five-year price"
                     + (f"; at the 2025 Microsoft–IREN price ($9.7M) it takes {u97['payback']:.1f} years, longer than the contract."
                        if _f(u97.get("payback")) else "."))
    live = [_implied_sentence(C, s) for s in order]
    if any(live):
        facts.append(f"At the {esc(K.fmt_date(asof))} close: " + " ".join(x for x in live if x))

    body = [facts_html(facts), downloads_html(items, report_link=False)]

    # 1 · the money chain for 1 MW
    if u22:
        power = PUE * 8760 * POWER_MWH / 1e6
        rate = u22["interest"] / (A.get("ltv", 0.7) * tot) if _f(tot) and tot and _f(u22.get("interest")) else None
        walk = [["Revenue: five-year take-or-pay at $22M per MW-yr", "22.0"],
                [f"− Opex: power ({PUE} MW × 8,760 h × ${POWER_MWH}/MWh = {power:.2f}) + operations", f"−{A.get('opex', 2.5):.1f}"],
                [f"= EBITDA ({pct(100 * u22['ebitda'] / 22, 0).lstrip('+')} margin)", f"{u22['ebitda']:.1f}"],
                [f"− Depreciation: ${hw:g}M hardware ÷ {A.get('life_hw', 6)} yrs + ${bld:g}M building ÷ {A.get('life_shell', 20)} yrs",
                 f"−{u22['dep']:.1f}"],
                [f"− Interest: {round(100 * A.get('ltv', 0.7))}% × ${tot:g}M × {100 * rate:.1f}%" if rate else "− Interest",
                 f"−{u22['interest']:.1f}"],
                [f"= Pre-tax profit ({pct(u22.get('margin')).lstrip('+')} margin)", f"{u22['pretax']:.1f}"]]
        body.append('<h2 id="money-chain">The money chain for 1 MW</h2>'
                    f'<p>One MW of GB300 capacity, owned outright: ${tot:g}M of capex, {round(100 * A.get("ltv", 0.7))}% borrowed. '
                    'Walk a $22M five-year contract down to profit:</p>'
                    + K.table(["Line", "$M per MW-yr"], [[esc(a), b] for a, b in walk], caption="GB300, our unit model (E).")
                    + f'<p>Payback is ${tot:g}M ÷ {mw(u22["ebitda"])} = {u22["payback"]:.1f} years. Over a five-year contract EBITDA covers '
                    f'the capex {times(u22.get("cover5"))}, so the machine is paid off inside the contract. '
                    + (f'At the 2025 price ($9.7M) the same machine loses {mw(-u97["pretax"])} a year and needs {u97["payback"]:.1f} years '
                       'to pay back. ' if _f(u97.get("pretax")) and u97["pretax"] < 0 else "")
                    + (f'That is CoreWeave\'s P&amp;L today: interest ({bn(-cw_q["Interest"])}) above adjusted operating income '
                       f'({bn(cw_q["Adj. op. income"])}), because most of its book is still 2024–25 pricing.'
                       if _f(cw_q.get("Interest")) and _f(cw_q.get("Adj. op. income")) else "")
                    + "</p>"
                    + f'<p><b>Three numbers to remember.</b> Break-even (pre-tax = 0): ${BREAKEVEN[0]}M (${BREAKEVEN[1]}M with '
                    f'investment-grade debt at 6%). Cost floor (a 10% after-tax return): {mw(floor)} = '
                    + (f'${floor * 1e6 / (g.get("GB300", 476) * 8760):.2f} per GPU-hour' if _f(floor) else "")
                    + (f'. New contracts: {rng(new.get("lo"), new.get("hi"))}' if new else "")
                    + '. The gap between the floor and new contracts is the scarcity premium everyone is building to capture.</p>'
                    + "<h3>Same machine, different prices</h3>" + unit_table(C)
                    + '<p class="note">Depreciation life is the hidden lever: moving GPUs from 6 to 4 years cuts pre-tax profit by '
                    '$3.6M per MW-year, 16% of revenue at $22M. CoreWeave uses 6 years and Nebius 5.</p>')

    # 2 · GPUs per MW and cost per GW
    flow = (f"1 GW from the grid → {1000 / PUE:.0f} MW of critical IT (÷{PUE} for cooling and losses, PUE) → about "
            f"{gpus_grid:,} GB300 GPUs at {KW_PER_GPU} kW each → ${hw / PUE:.1f}B of hardware" if _f(hw) else "")
    if flow:
        flow += f" + ${bld / PUE:.1f}B of building, power gear, cooling and land ≈ ${tot / PUE:.0f}B per grid GW (${tot:g}B per IT GW)."
    grows = [[esc(k), f"{v:,}", f"{v * 1000 / PUE:,.0f}"] for k, v in (("H100", g.get("H100")), ("GB300", g.get("GB300")),
                                                                        ("Vera Rubin", g.get("VR"))) if _f(v)]
    caps = []
    for gen, lab in (("GB300", "GB300 NVL72"), ("VR", "Vera Rubin")):
        c = (M.get("capex") or {}).get(gen) or {}
        if c:
            caps.append([lab, f"${c.get('hw', 0):g}M", f"${c.get('shell', 0):g}M", f"${c.get('other', 0):g}M",
                         f"${sum(v for v in c.values() if _f(v)):g}M", f"${sum(v for v in c.values() if _f(v)):g}B"])
    body.append('<h2 id="gpus-per-mw">GPUs per MW and the cost of a gigawatt</h2>'
                + (f"<p>{esc(flow)}</p>" if flow else "")
                + (K.table(["GPU", "Per MW of critical IT", "Per GW from the grid"], grows,
                           caption=f"All-in power per GPU including CPUs, network and storage; grid = IT × {PUE}.") if grows else "")
                + chart_html(*CHART_PICK[1][::2])
                + (K.table(["Build", "IT hardware", "Building, power, cooling", "Land, grid, contingency", "Per MW of IT", "Per GW of IT"],
                           caps, caption="Capex to bring capacity online (E). Range $38M (Colossus 2 estimate) to $60M "
                                         "(top-down from rack list prices).") if caps else "")
                + "<h3>Why the $/MW quotes don't match</h3>"
                + K.table(["\"MW\" basis", "kW per GPU", "GPUs per MW", "$22M per MW-yr ="],
                          [[esc(a), f"{b:.2f}", f"{c}", f"${d:.2f} per GPU-hour"] for a, b, c, d in MW_BASIS])
                + '<p class="note">IREN states its prices per IT-MW, and CoreWeave calls active power "critical IT load". So $22M per '
                  'MW-year is about $5.28 per GB300-hour on a five-year take-or-pay, about half the $11.59 on-demand median; $40M is '
                  'about $9.59 an hour, close to spot. Vera Rubin packs fewer GPUs per MW (306), but each costs about 1.7× as much, so '
                  'cost per MW barely moves and a Rubin contract needs about 55% more per GPU-hour to earn the same per MW.</p>')
    body.append(components_section(C, D, pages))   # 2026-11-27 Inside a gigawatt (state/compute/components/)

    # 3 · price ladder
    body.append('<h2 id="price-ladder">The price ladder: what 1 MW rents for</h2>'
                '<p>The whole debate is one number: revenue per MW of critical IT per year. Contracts signed in 2025 sit below the '
                f'{mw(floor)} cost floor; this year\'s five-year deals sit at {rng(new.get("lo"), new.get("hi"))}, and spot capacity '
                f'at $40–55M.</p>' + chart_html(*CHART_PICK[0][::2]) + ladder_table(C)
                + '<p class="note">Two vintages, two prices. Microsoft–IREN (signed Nov 2025) is $9.7B ÷ 5 years ÷ 200 MW = $9.7M. '
                  'CoreWeave\'s whole book runs at about $11M. Both are 2024–25 pricing. Q3-26 deals sign at $20–25M after '
                  'CoreWeave\'s two price rises (+25% in July, +10% later) and +30–50% on old Hopper chips.</p>')

    # 4 · who earns what per GW-year
    direct = next((r for r in C.get("chain") or [] if str(r.get("label", "")).startswith("SpaceX direct") and _f(r.get("lo"))), None)
    fees = tenant_fees(C)
    body.append('<h2 id="per-gw-year">Who earns what per GW-year</h2>'
                '<p>Follow 1 GW of critical IT (about 476,000 GB300s) for one year.</p>' + chart_html(*CHART_PICK[2][::2])
                + chain_table(C)
                + ul(["<b>Nvidia</b> is paid first and in full: about $28B of systems up front (about $4.7B a year over six years) at "
                      "about 75% gross margin, whoever ends up renting the capacity.",
                      "<b>The landlord</b> gets about $1.9B a year ($155 per kW-month). The building is about 25% of the capex but earns "
                      "about 9% of what the GPU operator bills.",
                      "<b>The neocloud</b> earns $9.7–11.6B on 2025 leases, $20–25B on 2026 five-year leases and about $40B short-term.",
                      "<b>The hyperscaler</b> resells GPU-hours: at the $11.59 list price and 50–100% sold, $24–48B. The often-quoted "
                      "\"$50M per MW\" is this 100%-sold list case; real, discounted revenue is lower.",
                      "<b>Model labs</b> earn about 1.7× what they pay for compute: $38–75B.",
                      "<b>SpaceX</b> rents straight to the labs" + (f" ({esc(fees)})" if fees else "")
                      + (f" at about {rng(direct.get('lo'), direct.get('hi'), 'B')} per GW-year, from its May 2026 deal with Anthropic to its newest rentals"
                         if direct else "")
                      + ": landlord, neocloud and hyperscaler in one company with the lowest build cost."]))

    # 5 · the four companies
    tl = [f'<li><a href="{ai_path(_slug(s, D))}">{esc(name_of(C, s))} ({esc(s)})</a> — '
          f'{read_chip(((comps[s].get("calc") or {}).get("read")))} {esc(comps[s].get("headline") or "")}</li>'
          for s in order if pages is None or s in pages]
    body.append('<h2 id="companies">The four listed neoclouds, with tonight\'s numbers</h2>'
                + neo_matrix(C, D, None, pages) + (f'<ul>{"".join(tl)}</ul>' if tl else "")
                + '<p class="note">EV = market cap + debt − cash (operating leases left out; CoreWeave\'s lease liabilities are added '
                  'inside the implied-price solve, so its rent-paying model compares like-for-like with owners). Run-rate = each '
                  'company\'s own near-term target. Delivered = run-rate ÷ MW.</p>')

    # 6 · what prices imply
    body.append('<h2 id="implied">What the share prices imply</h2>'
                '<p>Instead of guessing what each company is worth, invert the price: what long-run revenue per MW does each share '
                'price need for the fleet to earn a 10% return, set beside what the fleet already delivers? A positive gap means the '
                'price asks for more than is delivered.</p>'
                + ul([x for x in (_implied_sentence(C, s) for s in order) if x])
                + '<p class="note">How it is solved: EV (with leases capitalised) is the value of today\'s MW; each MW is worth its '
                  'after-tax profit ÷ 10%, with replacement capex equal to depreciation; solve for the revenue per MW that makes the '
                  'two equal. "With growth plan" adds the MW each company says it will build by end-2027, net of their build cost. '
                  '+$8M of capex per MW lifts the floor by about $2.1M; a 9% (11%) cost of capital moves it about −$0.6M (+$0.6M); '
                  'the ranking does not change across those ranges.</p>' + NOT_ADVICE_LINE)

    body.append(gpu_table(C))   # 2026-11-26 GPU prices
    # 7 · hyperscalers
    H = C.get("hyper_text") or {}
    hb = sum(h.get("backlog") for h in (C.get("hyper") or {}).values() if _f(h.get("backlog")))
    body.append('<h2 id="hyperscalers">The hyperscalers: why they rent, and what they make on it</h2>'
                + (f"<p>{esc(H.get('headline'))}" + (f" Together the four cloud businesses report about {bn(hb)} of backlog." if hb else "")
                   + "</p>" if H.get("headline") else "")
                + ul([esc(p) for p in H.get("points") or []]) + hyper_matrix(C, D, None, pages)
                + "<h3>Worked example: what Microsoft makes on IREN's capacity</h3>" + resale_table(C)
                + '<p class="note">The 2025 leases were a good deal for the hyperscalers; on 2026-priced leases they earn little unless the '
                  'capacity is sold as higher-value services. Amazon says rented capacity runs about 35 points worse in operating margin; '
                  'Alphabet expects "margin headwinds". Today\'s $20–25M carries a $6–10M per MW speed premium over a hyperscaler\'s '
                  'own cost; it lasts only while power, turbines and permits are the bottleneck.</p>' + capex_table(C))

    # 8 · SpaceX arithmetic, 9 · what the framing leaves out
    body.append('<h2 id="spacex-arithmetic">Testing $500B–1T of SpaceX AI revenue</h2>'
                '<p>13 GW × $38.5 per watt-year = $500B, and × $77 = $1T. So $500B needs essentially all 13 GW rented at today\'s '
                'spot-like price; $1T needs about 20 GW or a ~50% Vera Rubin premium on top. The price per watt is a spot price. '
                + esc(tenant_exit_text(C)) + '</p>' + musk_table(C))
    body.append('<h2 id="left-out">What the usual framing leaves out</h2>' + left_out_html(C))

    faq = report_faq(C) + gpu_faq(C)
    body.append(faq_html(faq))
    body.append('<h2 id="method">Method and sources</h2>' + method_html(C)
                + sources_html(C, list(NEOS) + ["NVDA"])
                + '<p class="note">Bank research notes were used only as secondary sources and checked against the filings. Contradicted by '
                  'filings: IREN backlog ($20.3B, not $20.2B) and IREN\'s cost of debt (6.0% and 9.0% facilities, not 4%).</p>'
                + downloads_html(items, report_link=False, h2=False, note=False))

    doc = next((it for it in items if it.get("kind") == "pdf"), None)
    xl = next((it for it in items if it.get("kind") == "xlsx"), None)
    title = fit_title("AI Compute Economics: Who Gets Paid for a Gigawatt?", "AI Compute Economics: Who Gets Paid per GW?")
    desc = fit_desc(f"What 1 MW of AI compute costs (${tot:g}M), GPUs per MW ({g.get('GB300', 476)} GB300), what it rents for "
                    f"({rng(new.get('lo'), new.get('hi'))} a year) and what CoreWeave, Nebius, IREN and SpaceX prices imply.")
    url = K.SITE + REPORT
    org = {"@type": "Organization", "name": K.BRAND, "url": K.SITE + "/"}
    about = [{"@type": "Corporation", "name": name_of(C, s), "tickerSymbol": s} for s in list(order) + ["NVDA"] + list(HYPERS)]
    art = {"@type": "Article", "@id": url + "#report", "headline": title, "name": DOC_TITLE, "description": desc, "url": url,
           "mainEntityOfPage": url, "datePublished": PUBLISHED, "dateModified": updated_of(C), "inLanguage": "en",
           "author": org, "publisher": org, "isAccessibleForFree": True, "about": about,
           "keywords": "AI compute economics, neocloud, GPUs per MW, cost per GW, revenue per MW, CoreWeave, Nebius, IREN, "
                       "SpaceX xAI, hyperscaler capex, Nvidia GB300"}
    ld = [art]
    if doc:
        pdf_url = K.SITE + "/" + doc["href"]
        art["associatedMedia"] = {"@type": "MediaObject", "contentUrl": pdf_url, "encodingFormat": MIME["pdf"],
                                  "contentSize": doc.get("size"), "name": doc.get("title") or DOC_TITLE}
        dd = {"@type": "DigitalDocument", "@id": pdf_url, "name": doc.get("title") or DOC_TITLE, "url": pdf_url,
              "encodingFormat": MIME["pdf"], "inLanguage": "en", "dateModified": doc.get("modified"), "author": org,
              "publisher": org, "isPartOf": {"@id": url + "#report"},
              "description": f"The full report as a {doc.get('pages') or ''}-page PDF ({doc.get('size')}).".replace(" -page", "")}
        ld.append(dd)
    if xl:
        ld.append({"@type": "Dataset", "name": "AI compute unit-economics model (Excel, live formulas)",
                   "description": ("The spreadsheet behind the AI compute economics report: GPUs per MW, capex per MW and GW, the "
                                   "money chain from contract price to pre-tax profit, payback and the cost floor, and the price each "
                                   "neocloud share price implies per MW of critical IT. Every assumption is a live formula."),
                   "url": url, "creator": org, "publisher": org, "dateModified": xl.get("modified"), "isAccessibleForFree": True,
                   "keywords": ["AI compute", "neocloud", "GPU", "data centre", "unit economics", "revenue per MW"],
                   "distribution": [{"@type": "DataDownload", "encodingFormat": MIME["xlsx"], "contentUrl": K.SITE + "/" + xl["href"],
                                     "contentSize": xl.get("size")}]})
    ld.append(faq_ld(faq))
    ctas = (f'<div class="ctas"><a class="btn pri" href="/{esc(REPORT_ROUTE)}">Open the live AI compute view</a>'
            + "".join(f'<a class="btn" href="/{esc(it["href"])}" type="{MIME.get(it.get("kind"), "")}" download>⬇ {esc(dl_label(it))}</a>'
                      for it in items) + "</div>")
    lede = ("SpaceX's AI compute arm, CoreWeave, Nebius and IREN against the hyperscalers: what 1 MW of AI compute costs, what it "
            "rents for, who keeps the margin, and which share price asks the least of its business today.")
    return K.page(path=REPORT, title=title, desc=desc, h1="Who gets paid for a gigawatt? Neocloud and AI compute economics",
                  body="\n".join(b for b in body if b), crumbs=[("Research", "/research/"), ("AI compute economics", REPORT)],
                  ld=ld, updated=updated_of(C), lede=esc(lede), ctas=ctas, route=REPORT_ROUTE, nav_active="research")


# ═══════════════════════════════ per-company pages ═══════════════════════════════
def _crumbs(sym, slug, short, D=None):
    region = (D.by[sym].get("region") if D is not None and getattr(D, "by", None) and sym in D.by else None) or "United States"
    try:
        from seo_pages import mkt_display, mkt_url
        mk, mu = mkt_display(region), mkt_url(region)
    except Exception:                                          # pragma: no cover
        mk, mu = "United States", "/markets/united-states/"
    return [("Markets", "/markets/"), (mk, mu), (short, f"/stock/{slug}/"), ("AI compute", ai_path(slug))]


def _co_ld(sym, slug, short, title, desc, C, faq):
    url = K.SITE + ai_path(slug)
    ld = [{"@type": "WebPage", "url": url, "name": title, "description": desc, "dateModified": updated_of(C),
           "about": {"@type": "Corporation", "name": short, "tickerSymbol": sym, "@id": K.SITE + f"/stock/{slug}/#company"},
           "isBasedOn": K.SITE + REPORT, "isPartOf": {"@type": "WebSite", "name": K.BRAND, "url": K.SITE + "/"}}]
    if faq:
        ld.append(faq_ld(faq))
    return ld


def neo_page(C, sym, items, D=None, pages=None):
    co = (C.get("companies") or {})[sym]
    c, lv = co.get("calc") or {}, co.get("live") or {}
    nm, slug = name_of(C, sym), _slug(sym, D)
    inp = ((C.get("model") or {}).get("implied_inputs") or {}).get(sym) or {}
    floor = (C.get("model") or {}).get("floor")
    asof = K.fmt_date(date_of(C))
    order = ordered_neos(C)
    rank = order.index(sym) + 1 if sym in order else None
    ask = (f"At the {asof} close the share price asks {mw(c.get('implied_fleet'))} of revenue per MW of critical IT per year on "
           f"today's capacity, against {mw(co.get('delivered_per_mw'))} delivered ({co.get('delivered_basis') or 'run-rate ÷ MW'}): "
           f"a gap of {gap_txt(c.get('gap'))}."
           + (f" With the growth plan ({inp['mw_now'] / 1000:g} → {(inp['mw_now'] + (inp.get('mw_pipe') or 0)) / 1000:g} GW) it asks "
              f"{mw(c.get('implied_plan'))}." if _f(inp.get("mw_now")) and _f(c.get("implied_plan")) else ""))
    facts = [f"Read: {read_chip(c.get('read'))}. {esc(ask)}",
             esc(co.get("headline") or ""),
             (f"Share price {K.fmt_price(lv.get('close'))}, market cap {bn(c.get('mcap'))}, EV {bn(c.get('ev'))} "
              f"(+ debt {bn(co.get('debt'))} − cash {bn(co.get('cash'))}); {pct(lv.get('r_3m'))} over 3 months, "
              f"{pct(lv.get('from_52w_high'))} from the 52-week high." if _f(lv.get("close")) else ""),
             (f"Backlog {bn(co.get('backlog'))} ({esc(co.get('backlog_tag') or '')}): {times(c.get('backlog_ev'), 2)} EV. Run-rate "
              f"{esc(co.get('runrate_label') or bn(co.get('runrate')))}: EV is {times(c.get('ev_rr_rev'))} run-rate revenue and "
              f"{times(c.get('ev_rr_ebitda'))} run-rate EBITDA." if _f(co.get("backlog")) else ""),
             (f"Ranked {rank} of {len(order)} listed neoclouds by what the price asks, least first (a research order, not advice)."
              if rank else "")]
    marks = C.get("marks") or {}
    nl = numline_svg([("Delivered (run-rate ÷ MW)", co.get("delivered_per_mw"), None, "subj"),
                      ("Price asks: today's MW", c.get("implied_fleet"), None, "subj"),
                      ("Price asks: with growth plan", c.get("implied_plan"), None, "subj"),
                      ("New 4–5 yr deals, Q3-2026", (marks.get("new") or {}).get("lo"), (marks.get("new") or {}).get("hi"), "ref"),
                      ("Short-term contracts", (marks.get("short") or {}).get("lo"), (marks.get("short") or {}).get("hi"), "ref"),
                      ("SpaceX rentals (spot)", (marks.get("spot") or {}).get("lo"), (marks.get("spot") or {}).get("hi"), "ref")],
                     floor, f"{nm}: implied vs delivered revenue per MW")
    kv = [("Debt · cash", f"{bn(co.get('debt'))} · {bn(co.get('cash'))}" + (f" · leases {bn(co.get('op_leases'))}" if _f(co.get("op_leases")) and co["op_leases"] else "")),
          ("Cost of debt", f"{co['cost_debt']:.1f}%" if _f(co.get("cost_debt")) else ""),
          ("Latest quarter revenue", (f"{bn(co.get('rev_q'), 2)} ({pct(co.get('qoq'))} QoQ, {pct(co.get('rev_yoy'))} YoY)" if _f(co.get("rev_q")) else "")),
          ("Capex: this year · next", " · ".join(x for x in (co.get("capex_fy26"), co.get("capex_fy27")) if x)),
          ("Funding still to find", co.get("funding_gap")), ("New-deal pricing", co.get("pricing")),
          ("Customers", co.get("customers")), ("Ownership", co.get("ownership"))]
    kv_rows = [[esc(k), wrap(esc(v))] for k, v in kv if v]
    chain = [[esc(lab), bn(v, 2)] for lab, v in co.get("chain_q") or [] if _f(v)]
    watch = [[esc(d), wrap(esc(w))] for d, w in co.get("watch") or []]
    body = [facts_html(facts), tiles_html(co.get("tiles")),
            f'<h2 id="read">The read: what the price asks each MW to earn</h2>{nl}'
            f'<p class="note">Implied = the long-run revenue per MW of critical IT per year that today\'s EV needs if the capacity '
            f'earns a 10% return after tax, opex and depreciation (GB300 build cost). Read = implied (today\'s MW) ÷ delivered − 1: '
            f'at or below 0 Undemanding, 0 to +35% Fair, above +35% Demanding. Cost floor {mw(floor)}.</p>' + NOT_ADVICE_LINE]
    body.append(tenants_section(C, sym))      # 2026-11-30 SpaceX's tenant contracts (empty for the others)
    if kv_rows:
        body.append(f'<h2 id="numbers">{esc(nm)} in numbers</h2>' + K.table(["Item", "Detail"], kv_rows))
    if chain:
        body.append(f"<h2 id=\"money-chain\">Where {esc(nm)}'s quarter goes</h2>"
                    + K.table(["Line", "$B"], chain, caption=esc(co.get("chain_note") or "Latest quarter, $B.")))
    if co.get("bull") or co.get("bear"):
        body.append(f'<h2 id="case">The case</h2><h3>For</h3>{ul([esc(x) for x in co.get("bull") or []])}'
                    f'<h3>Against</h3>{ul([esc(x) for x in co.get("bear") or []])}'
                    + (f'<p><b>What would break the read:</b> {esc(co["kill"])}</p>' if co.get("kill") else ""))
    if watch:
        body.append('<h2 id="watch">What to watch, and when</h2>' + K.table(["When", "What decides it"], watch))
    body.append('<h2 id="group">The four listed neoclouds side by side</h2>' + neo_matrix(C, D, sym, pages))
    body.append(downloads_html(items))
    faq = [(f"What does {nm}'s share price imply per MW?", f"Read: {c.get('read') or 'n/a'}. {ask}")]
    if _f(co.get("delivered_per_mw")):
        faq.append((f"How much revenue does {nm} earn per MW?",
                    f"About {mw(co['delivered_per_mw'])} per MW of critical IT per year ({co.get('delivered_basis') or 'run-rate ÷ MW'}). "
                    + (f"New contracts are priced at {co['pricing']}." if co.get("pricing") else "")))
    if _f(co.get("backlog")):
        faq.append((f"What is {nm}'s backlog?",
                    f"{bn(co['backlog'])} ({co.get('backlog_tag') or 'latest filing'}), {times(c.get('backlog_ev'), 2)} its EV of "
                    f"{bn(c.get('ev'))} at the {asof} close."))
    faq += tenants_faq(C, sym)
    if co.get("kill"):
        faq.append((f"What would change the read on {nm}?", co["kill"]))
    body.append(faq_html(faq))
    body.append('<h2 id="method">Method and sources</h2>' + method_html(C) + sources_html(C, [sym]))
    title = fit_title(f"{nm} ({sym}) AI Compute: Revenue per MW vs Price", f"{nm} ({sym}) AI Compute Economics", f"{sym} AI Compute")
    desc = fit_desc(f"{nm} ({sym}): the share price asks {mw(c.get('implied_fleet'))} of revenue per MW-year vs "
                    f"{mw(co.get('delivered_per_mw'))} delivered ({gap_txt(c.get('gap'))}, {c.get('read') or 'n/a'}).",
                    "Backlog, money chain, case and dates.")
    ctas = (f'<div class="ctas"><a class="btn pri" href="{esc(app_link(sym))}">Open {esc(nm)} on AI compute in the cockpit</a>'
            f'<a class="btn" href="{REPORT}">The full report</a><a class="btn" href="/stock/{slug}/">{esc(nm)} competitor analysis</a></div>')
    return K.page(path=ai_path(slug), title=title, desc=desc, h1=f"{nm} ({sym}): AI compute economics",
                  body="\n".join(b for b in body if b), crumbs=_crumbs(sym, slug, nm, D), ld=_co_ld(sym, slug, nm, title, desc, C, faq),
                  updated=updated_of(C), nav_active="company", company={"sym": sym}, route=app_link(sym)[1:],
                  lede=esc(f"What {nm}'s share price asks each MW of critical IT to earn, set beside what its fleet delivers."), ctas=ctas)


def hyper_page(C, sym, items, D=None, pages=None):
    h = (C.get("hyper") or {})[sym]
    lv = h.get("live") or {}
    H = C.get("hyper_text") or {}
    nm, slug = name_of(C, sym), _slug(sym, D)
    asof = K.fmt_date(date_of(C))
    facts = [(f"{esc(h.get('name') or nm)} reported <b>{bn(h['cloud_rev_q'])}</b> of cloud revenue in Q3-26"
              + (f" ({pct(h.get('growth'))} YoY)" if _f(h.get("growth")) else "")
              + (f"; margin: {esc(h.get('op_margin'))}" if h.get("op_margin") and h["op_margin"] != "n/a" else "") + "."
              if _f(h.get("cloud_rev_q")) else f"{esc(h.get('name') or nm)} reports no cloud business; it rents capacity for its own use."),
             (f"Backlog {bn(h['backlog'])}." if _f(h.get("backlog")) else ""),
             (f"Capex {bn(h.get('capex_q'))} in the quarter and about {bn(h.get('capex_26'))} for 2026"
              + (f"; {h['inc_rev_per_capex']:.2f} of annualised cloud revenue added per $1 of capex." if _f(h.get("inc_rev_per_capex")) else ".")
              if _f(h.get("capex_q")) else ""),
             (f"Stance on rented capacity: {esc(h['stance'])}." if h.get("stance") else ""),
             (f"Share price {K.fmt_price(lv.get('close'))} ({asof}), market cap {bn(lv.get('mcap_b'))}, Fwd P/E {times(lv.get('fwd_pe'))}"
              + (f", PEG {lv['peg']:.2f}" if _f(lv.get("peg")) else "") + f", {pct(lv.get('r_3m'))} over 3 months."
              if _f(lv.get("close")) else ""),
             esc(H.get("headline") or "")]
    body = [facts_html(facts), ul([esc(p) for p in H.get("points") or []]),
            '<h2 id="resale">What a hyperscaler makes on rented capacity</h2>' + resale_table(C),
            '<h2 id="hyperscalers">The hyperscalers side by side</h2>' + hyper_matrix(C, D, sym, pages),
            '<h2 id="neoclouds">The neoclouds they rent from</h2>' + neo_matrix(C, D, None, pages) + NOT_ADVICE_LINE,
            downloads_html(items)]
    faq = [(f"Why does {nm} rent GPU capacity from neoclouds?",
            "Speed: power, turbines and permits are the bottleneck, so renting brings capacity online sooner. "
            + " ".join(H.get("points") or []))]
    if _f(h.get("capex_q")):
        faq.append((f"How much is {nm} spending on capex?",
                    f"{bn(h['capex_q'])} in Q3-26 and about {bn(h.get('capex_26'))} planned for 2026, per the company's release and call."))
    rs = [r for r in C.get("resale") or [] if _f(r.get("margin"))]
    if rs:
        faq.append(("What margin does a hyperscaler make on capacity rented from a neocloud?",
                    "; ".join(f"{'A' if i == 0 else 'a'} {r.get('lease_label')} at {mw(r.get('lease'))} resold as {r.get('resale_label')} "
                              f"({mw(r.get('resale'), 0)}): {pct(r.get('margin'))}" for i, r in enumerate(rs)) + " (our estimates)."))
    body.append(faq_html(faq))
    body.append('<h2 id="method">Method and sources</h2>' + method_html(C) + sources_html(C, [sym]))
    title = fit_title(f"{nm} ({sym}) AI Compute: Renting Neocloud Capacity", f"{nm} ({sym}) AI Compute Economics")
    desc = fit_desc(f"{nm} ({sym}) and neocloud capacity: "
                    + (f"cloud revenue {bn(h['cloud_rev_q'])} in Q3-26, " if _f(h.get("cloud_rev_q")) else "")
                    + f"capex {bn(h.get('capex_q'))} a quarter; why it rents GPUs, what it earns on them. Data as of {asof}.")
    ctas = (f'<div class="ctas"><a class="btn pri" href="{esc(app_link(sym))}">Open {esc(nm)} on AI compute in the cockpit</a>'
            f'<a class="btn" href="{REPORT}">The full report</a><a class="btn" href="/stock/{slug}/">{esc(nm)} competitor analysis</a></div>')
    return K.page(path=ai_path(slug), title=title, desc=desc, h1=f"{nm} ({sym}): AI compute and neocloud capacity",
                  body="\n".join(b for b in body if b), crumbs=_crumbs(sym, slug, nm, D), ld=_co_ld(sym, slug, nm, title, desc, C, faq),
                  updated=updated_of(C), nav_active="company", company={"sym": sym}, route=app_link(sym)[1:],
                  lede=esc(f"The hyperscaler view: what {nm} spends, why it rents neocloud capacity and what it keeps on it."), ctas=ctas)


def chip_page(C, sym, items, D=None, pages=None):
    n = C.get("nvda") or {}
    lv = n.get("live") or {}
    M = C.get("model") or {}
    g = M.get("gpus_per_mw") or {}
    hw, bld, tot = _capex(C)
    slug = _slug(sym, D)
    asof = K.fmt_date(date_of(C))
    tiles = [("Price", K.fmt_price(lv.get("close")), "last close"), ("1M", pct(lv.get("r_1m"), 1), "price change"),
             ("3M", pct(lv.get("r_3m"), 1), "price change"), ("From 52w high", pct(lv.get("from_52w_high")), ""),
             ("Mkt cap", bn(lv.get("mcap_b")), ""), ("Fwd P/E", times(lv.get("fwd_pe")), f"PEG {lv['peg']:.2f}" if _f(lv.get("peg")) else "")]
    facts = [esc(n.get("headline") or "")] + [esc(p) for p in n.get("points") or []]
    if _f(hw) and _f(tot):
        facts.append(f"Hardware is ${hw:g}M of the ${tot:g}M it costs to bring 1 MW online ({100 * hw / tot:.0f}%): about ${hw:g}B per GW of IT.")
    body = [facts_html(facts), tiles_html([t for t in tiles if t[1] != "n/a"]),
            '<h2 id="per-gw-year">Who earns what per GW-year</h2>' + chain_table(C),
            '<h2 id="gpus-per-mw">GPUs per MW</h2>'
            + K.table(["GPU", "Per MW of critical IT", "Per GW from the grid"],
                      [[esc(k), f"{v:,}", f"{v * 1000 / PUE:,.0f}"] for k, v in (("H100", g.get("H100")), ("GB300", g.get("GB300")),
                                                                               ("Vera Rubin", g.get("VR"))) if _f(v)],
                      caption=f"All-in power per GPU including CPUs, network and storage; grid = IT × {PUE}."),
            '<h2 id="price-ladder">What the capacity rents for</h2>' + ladder_table(C),
            '<h2 id="neoclouds">Nvidia\'s closest customers: the listed neoclouds</h2>' + neo_matrix(C, D, None, pages) + NOT_ADVICE_LINE,
            downloads_html(items)]
    faq = []
    if _f(g.get("GB300")):
        faq.append(("How many Nvidia GPUs fit in 1 MW?",
                    f"About {g['GB300']} GB300 GPUs per MW of critical IT ({KW_PER_GPU} kW each, all-in), {g.get('H100', 690)} H100s or "
                    f"{g.get('VR', 306)} Vera Rubin; about {round(g['GB300'] * 1000 / PUE):,} GB300s per GW drawn from the grid."))
    if _f(hw) and _f(tot):
        faq.append(("How much Nvidia hardware goes into 1 GW of AI capacity?",
                    f"About ${hw:g}B of IT hardware per GW of critical IT ({100 * hw / tot:.0f}% of the ${tot:g}B build), paid up front: "
                    "about $28B of Nvidia systems, or about $4.7B a year spread over six years, whoever ends up renting the capacity."))
    body.append(faq_html(faq))
    body.append('<h2 id="method">Method and sources</h2>' + method_html(C) + sources_html(C, [sym]))
    title = fit_title("Nvidia (NVDA) AI Compute: GPUs per MW and Cost per GW", "Nvidia (NVDA) AI Compute Economics")
    desc = fit_desc(f"Nvidia (NVDA) in AI compute economics: {g.get('GB300', 476)} GB300 GPUs per MW, about $28B of systems per GW, "
                    f"paid first in the chain. Price and the neocloud reads as of {asof}.")
    ctas = (f'<div class="ctas"><a class="btn pri" href="{esc(app_link(sym))}">Open Nvidia on AI compute in the cockpit</a>'
            f'<a class="btn" href="{REPORT}">The full report</a><a class="btn" href="/stock/{slug}/">Nvidia competitor analysis</a></div>')
    return K.page(path=ai_path(slug), title=title, desc=desc, h1="Nvidia (NVDA): the chip layer of AI compute economics",
                  body="\n".join(b for b in body if b), crumbs=_crumbs(sym, slug, "Nvidia", D),
                  ld=_co_ld(sym, slug, "Nvidia", title, desc, C, faq), updated=updated_of(C), nav_active="company",
                  company={"sym": sym}, route=app_link(sym)[1:],
                  lede=esc("Paid first and in full: what Nvidia earns per MW and per GW, whoever ends up renting the capacity."), ctas=ctas)


def company_page_for(C, sym, items, D=None, pages=None):
    if sym in (C.get("companies") or {}):
        return neo_page(C, sym, items, D, pages)
    if sym in (C.get("hyper") or {}):
        return hyper_page(C, sym, items, D, pages)
    if sym == "NVDA" and C.get("nvda"):
        return chip_page(C, sym, items, D, pages)
    raise KeyError(f"{sym} has no compute block")


# ═══════════════════════════════ family + hooks ═══════════════════════════════
def _with_titles(items):
    out = []
    for it in items:
        it = dict(it)
        if it.get("kind") == "pdf":
            it["title"] = pdf_title(ROOT / "web" / it["href"])
        out.append(it)
    return out


def pages(D=None, company_pages=None, C=None) -> dict:
    """{site path: html}: the report page + one page per covered symbol that has a /stock/ page."""
    C = C if C is not None else compute()
    if not C or not C.get("companies"):
        print("seo_compute: WARN compute.json missing or empty — no AI compute pages")
        return {}
    items = _with_titles(downloads())
    out = {}
    try:
        out[REPORT] = report_page(C, items, D, company_pages)
    except Exception as e:
        print(f"seo_compute: WARN report page: {type(e).__name__}: {e}")
    for sym in C.get("covered") or []:
        if company_pages is not None and sym not in company_pages:
            continue
        try:
            out[ai_path(_slug(sym, D))] = company_page_for(C, sym, items, D, company_pages)
        except Exception as e:
            print(f"seo_compute: WARN {sym}: {type(e).__name__}: {e}")
    return out


def _read_line(C, sym):
    co = (C.get("companies") or {}).get(sym)
    if co:
        c = co.get("calc") or {}
        if _f(c.get("implied_fleet")):
            return (f"Read: <b>{esc(c.get('read') or 'n/a')}</b>. At the {esc(K.fmt_date(date_of(C)))} close the share price asks "
                    f"{mw(c['implied_fleet'])} of revenue per MW of critical IT per year, against {mw(co.get('delivered_per_mw'))} "
                    f"delivered ({gap_txt(c.get('gap'))}).")
        return esc(co.get("headline") or "")
    h = (C.get("hyper") or {}).get(sym)
    if h:
        return esc((C.get("hyper_text") or {}).get("headline") or h.get("stance") or "")
    if sym == "NVDA":
        return esc((C.get("nvda") or {}).get("headline") or "")
    return ""


def company_bits(S, C=None):
    """(button, section) for the /stock/<slug>/ page of a covered company — only when its AI compute page builds."""
    C = C if C is not None else compute()
    sym = (S or {}).get("sym")
    if not C or not sym or sym not in (C.get("covered") or []):
        return "", ""
    slug = S.get("slug") or _slug(sym)
    try:
        company_page_for(C, sym, [], None, None)
    except Exception:
        return "", ""
    short = S.get("short") or name_of(C, sym)
    p = ai_path(slug)
    btn = f'<a class="btn" href="{p}">AI compute</a>'
    sec = (f'<section class="cv-card" id="ai-compute"><h2>{esc(short)} AI compute economics</h2><p>{_read_line(C, sym)}</p>'
           f'<div class="cv-links"><a class="btn pri" href="{p}">{esc(name_of(C, sym))}: what the price asks per MW of AI compute</a>'
           f'<a class="btn" href="{esc(app_link(sym))}">AI compute in the cockpit</a><a class="btn" href="{REPORT}">The full report</a></div></section>')
    return btn, sec


def reports_html(C=None):
    """The "Reports" block on /research/: the AI compute report with its downloads."""
    C = C if C is not None else compute()
    if not C or not C.get("companies"):
        return ""
    items = downloads()
    dl = " · ".join(f'<a href="/{esc(it["href"])}" type="{MIME.get(it.get("kind"), "")}" download>{esc(dl_label(it))}</a>' for it in items)
    return ('<h2 id="reports">Reports</h2><ul class="facts">'
            f'<li><a href="{REPORT}"><b>Who gets paid for a gigawatt? Neocloud and AI compute economics</b></a> '
            f'<span class="note">({esc(K.fmt_date(PUBLISHED))}, live numbers nightly)</span> — what 1 MW of AI compute costs, how many '
            'GPUs fit, what it rents for, who keeps the margin, and what CoreWeave, Nebius, IREN and SpaceX share prices imply.'
            + (f" {dl}" if dl else "") + "</li></ul>")


def llms_entry(C=None):
    """One llms.txt entry (2-line summary + the PDF/XLSX URLs); '' when there is nothing to point at."""
    C = C if C is not None else compute()
    if not C or not C.get("companies"):
        return ""
    items = downloads()
    files = " · ".join(f"{it.get('fmt')}: {K.SITE}/{it['href']}" for it in items)
    return (f"- [AI compute economics report]({K.SITE}{REPORT}): who gets paid for a gigawatt of AI compute — GPUs per MW, cost per\n"
            "  MW and GW, contract prices per MW-year, the money chain to profit, and what CoreWeave, Nebius, IREN and SpaceX\n"
            "  share prices imply per MW (live nightly). Per-company pages: " + K.SITE + "/stock/<ticker>/ai-compute/."
            + (f"\n  {files}" if files else "") + "\n")


def _md5(p: Path) -> str:
    h = hashlib.md5()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sitemap_files(out, note_changes=None) -> list:
    """[(path, lastmod)] for the download files shipped in <out>/downloads/ (lastmod = file mtime, UTC date). When <out> is
    the real public build (web_public/), a new or changed file is appended once to the IndexNow list."""
    out = Path(out)
    d = out / "downloads"
    if not d.is_dir():
        return []
    try:
        import build_compute_econ as bce
        pats = [pat for _, pat, *_ in bce.DOWNLOADS]
    except Exception:                                          # pragma: no cover
        pats = ["*.pdf", "*.xlsx"]
    files = sorted({p for pat in pats for p in d.glob(pat) if p.is_file() and p.stat().st_size > 0})
    res = [("/downloads/" + p.name, dt.datetime.fromtimestamp(p.stat().st_mtime, dt.timezone.utc).date().isoformat()) for p in files]
    if note_changes is None:
        note_changes = out.resolve() == (ROOT / "web_public").resolve()
    if note_changes and files:
        try:
            st = json.loads(DL_STATE.read_text(encoding="utf-8")) if DL_STATE.exists() else {}
        except (OSError, ValueError):
            st = {}
        new = {"/downloads/" + p.name: _md5(p) for p in files}
        changed = [u for u, h in new.items() if st.get(u) != h]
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
            print(f"seo_compute: {len(changed)} download URL(s) queued for IndexNow")
    return res


# ═══════════════════════════════ checks ═══════════════════════════════
def check(pages_: dict, known=None, dl_dir=None) -> list:
    """seo_extra's page checks (HTML balance, JSON-LD, size, title/desc length, facts block, unique titles) plus this
    family's: title ≤ 60, no script but JSON-LD, no banned wording in the visible text, internal links resolve."""
    import html as _h
    try:
        import seo_extra
        probs = list(seo_extra.check(pages_))
    except Exception as e:                                     # pragma: no cover
        probs = [f"seo_extra.check unavailable ({e})"]
    known = set(known or ()) | set(pages_) | {"/research/", "/markets/", "/sectors/"}
    for path, doc in pages_.items():
        t = _h.unescape((re.search(r"<title>(.*?)</title>", doc, re.S) or [None, ""])[1])
        if len(t) > TITLE_MAX:
            probs.append(f"{path}: title {len(t)} > {TITLE_MAX} chars")
        if re.search(r"<script(?![^>]*application/ld\+json)", doc):
            probs.append(f"{path}: a non-JSON-LD script")
        vis = re.sub(r"<script.*?</script>", " ", doc, flags=re.S)
        vis = re.sub(r'<footer class="site">.*?</footer>', " ", vis, flags=re.S)   # the shared not-advice footer
        vis = re.sub(r'href="https?://[^"]*"', "", vis)
        txt = _h.unescape(re.sub(r"<[^>]+>", " ", vis))
        for m in _BANNED.finditer(txt):                         # "no fair values or targets" (the method's disclaimer) is fine
            if not re.search(r"\b(?:no|not|without|never)\b[^.]{0,24}$", txt[max(0, m.start() - 40):m.start()], re.I):
                probs.append(f"{path}: banned wording {m.group(0)!r}")
                break
        if "not investment advice" not in doc.lower() and "Nothing on this page is investment advice" not in doc:
            probs.append(f"{path}: no not-advice line")
        if 'name="app-route" content="#company=' not in doc:
            probs.append(f"{path}: app-route is not a company view")
        for href in re.findall(r'href="(/[^"#]*)"', doc):
            if href.startswith(("/downloads/", "/assets/", "/#")) or href in ("/", "/bonds/", "/nation/", "/about/"):
                if href.startswith("/downloads/") and not ((Path(dl_dir) if dl_dir else ROOT / "web" / "downloads") / href[11:]).is_file():
                    probs.append(f"{path}: download link to a missing file {href}")
                continue
            if href.startswith(("/stock/", "/research/")) and href not in known and not re.fullmatch(r"/stock/[\w-]+/", href):
                probs.append(f"{path}: link to an unknown page {href}")
    return probs


# ═══════════════════════════════ charts (one-off per report edition) ═══════════════════════════════
def extract_charts(src: Path, dst: Path = CHARTS) -> list:
    """Copy CHART_PICK's charts out of the public report HTML: metadata dropped, ids prefixed per chart (several sit
    on one page), the global stroke style scoped to the chart, fixed pt size replaced by a fluid width."""
    s = Path(src).read_text(encoding="utf-8")
    svgs = [(m.start(), m.group(0)) for m in re.finditer(r"<svg\b.*?</svg>", s, re.S)]
    heads = [(m.start(), re.sub(r"<[^>]+>", "", m.group(2))) for m in re.finditer(r"<(h2|h3)[^>]*>(.*?)</\1>", s, re.S)]
    dst.mkdir(parents=True, exist_ok=True)
    done = []
    for fname, head, cap in CHART_PICK:
        pos = next((p for p, h in heads if head.lower() in h.lower()), None)
        svg = next((v for p, v in svgs if pos is not None and p > pos), None)
        if svg is None:
            print(f"seo_compute: WARN chart under {head!r} not found")
            continue
        pre = "rc-" + fname.split(".")[0].replace("_", "-")
        v = re.sub(r"<metadata>.*?</metadata>", "", svg, flags=re.S)
        v = re.sub(r"<!--.*?-->", "", v, flags=re.S)
        v = re.sub(r'\bid="([^"]+)"', lambda m: f'id="{pre}-{m.group(1)}"', v)
        v = re.sub(r"url\(#([^)]+)\)", lambda m: f"url(#{pre}-{m.group(1)})", v)
        v = re.sub(r'((?:xlink:)?href)="#([^"]+)"', lambda m: f'{m.group(1)}="#{pre}-{m.group(2)}"', v)
        v = re.sub(r'<style type="text/css">\s*\*\s*\{', "<style>#" + pre + " *{", v)
        vb = re.search(r'viewBox="([^"]+)"', v)
        w = float(vb.group(1).split()[2]) if vb else 600
        v = re.sub(r'^<svg\b[^>]*>', lambda m: (
            f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" id="{pre}" '
            f'viewBox="{vb.group(1) if vb else "0 0 600 300"}" role="img" aria-label="{esc(cap.split(". ")[0])}" '
            f'style="width:100%;max-width:{round(w * 1.333)}px;height:auto;display:block;margin:0 auto">'), v, count=1)
        v = re.sub(r">\s+<", "><", v).strip()
        (dst / fname).write_text(v + "\n", encoding="utf-8")
        done.append((fname, len(v)))
    return done


# ═══════════════════════════════ CLI ═══════════════════════════════
def _write(out_dir: Path, path: str, text: str):
    fp = out_dir / path.strip("/") / "index.html" if path.endswith("/") else out_dir / path.lstrip("/")
    fp.parent.mkdir(parents=True, exist_ok=True)
    tmp = fp.with_suffix(fp.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, fp)


def build_family(out_dir=None) -> dict:
    """Write this family + the covered /stock/ pages (they carry the AI compute card) + /research/ (its Reports block)
    into seo_site/ through seo_pages' manifest, so the next deploy ships them without the weekly full rebuild."""
    import seo_pages as SP
    out_dir = Path(out_dir) if out_dir else SP.SEO_DIR
    real = out_dir.resolve() == SP.SEO_DIR.resolve()
    D = SP.Data()
    chosen, _ = SP.page_set(D, extra_budget=SP.EXTRA_RESERVE)
    have = {c["sym"] for c in chosen}
    C = compute()
    docs = {}
    for sym in C.get("covered") or []:
        S = D.by.get(sym)
        if not S or S["dup"] or sym not in have:
            continue
        docs[SP.url_co(S)] = SP.company_page(D, S, SP.pick_peers(D, S), have, None)
    fam = pages(D, have, C)
    docs.update(fam)
    try:
        import seo_extra
        r = seo_extra.research_pages(have)
        if "/research/" in r:
            docs["/research/"] = r["/research/"]
    except Exception as e:
        print(f"seo_compute: WARN /research/ not rebuilt ({type(e).__name__}: {e})")
    man = SP.jload(SP.MANIFEST) if real and SP.MANIFEST.exists() else {"pages": {}}
    manifest = dict(man.get("pages") or {})
    today = dt.date.today().isoformat()
    changed = []
    for path, text in docs.items():
        SP.write_if_changed(out_dir, path, text, manifest, today, changed)
    gone = [p for p in manifest if p.endswith("/ai-compute/") and p not in fam]
    for p in gone:
        fp = out_dir / p.strip("/") / "index.html"
        if fp.exists():
            fp.unlink()
            try:
                fp.parent.rmdir()
            except OSError:
                pass
    css = out_dir / "assets" / K.css_name()
    if not css.exists():
        css.parent.mkdir(parents=True, exist_ok=True)
        css.write_bytes(K.css_bytes())
    if real:
        fresh = SP.jload(SP.MANIFEST) if SP.MANIFEST.exists() else {"pages": {}}    # re-read: never clobber a concurrent build
        fp_ = fresh.setdefault("pages", {})
        for p in docs:
            if p in manifest:
                fp_[p] = manifest[p]
        for p in gone:
            fp_.pop(p, None)
        tmp = SP.MANIFEST.with_suffix(".tmp")
        tmp.write_text(json.dumps(fresh, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, SP.MANIFEST)
        if changed:
            with open(SP.CHANGED, "a", encoding="utf-8") as f:
                f.write("".join(K.SITE + p + "\n" for p in changed))
    print(f"seo_compute: {len(fam)} AI compute pages + {len(docs) - len(fam)} refreshed (/stock/ cards, /research/) · "
          f"{len(changed)} changed · {len(gone)} removed → {out_dir}")
    return docs


def main(argv) -> int:
    args = [a for a in argv[1:] if not a.startswith("--")]
    cmd = args[0] if args else ""
    if cmd == "extract-charts" and len(args) == 2:
        for f, n in extract_charts(Path(args[1])):
            print(f"seo_compute: chart {f} {n / 1024:.1f} KB → {CHARTS}")
        return 0
    if cmd == "preview" and len(args) == 2:
        out = Path(args[1])
        known = None
        try:
            import seo_pages as SP
            D = SP.Data()
            chosen, _ = SP.page_set(D, extra_budget=SP.EXTRA_RESERVE)
            have = {c["sym"] for c in chosen}
        except Exception as e:                                 # pragma: no cover
            print(f"seo_compute: seo_pages unavailable ({e}); previewing without company links")
            D, have = None, None
        pg = pages(D, have)
        for p, doc in pg.items():
            _write(out, p, doc)
        css = out / "assets" / K.css_name()
        css.parent.mkdir(parents=True, exist_ok=True)
        css.write_bytes(K.css_bytes())
        if have is not None:
            known = {f"/stock/{_slug(s, D)}/" for s in have}
        probs = check(pg, known)
        big = max(pg.items(), key=lambda kv: len(kv[1].encode("utf-8")), default=("-", ""))
        print(f"seo_compute: {len(pg)} pages → {out} · largest {big[0]} {len(big[1].encode('utf-8')) / 1024:.0f} KB")
        for p in probs:
            print(f"seo_compute: CHECK {p}")
        print(f"seo_compute: check {'OK' if not probs else str(len(probs)) + ' problem(s)'}")
        return 0 if not probs else 1
    if cmd == "build":
        out = next((argv[i + 1] for i, a in enumerate(argv) if a == "--out" and i + 1 < len(argv)), None)
        docs = build_family(out)
        probs = check({p: d for p, d in docs.items() if p == REPORT or p.endswith("/ai-compute/")})
        for p in probs:
            print(f"seo_compute: CHECK {p}")
        return 0 if not probs else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
