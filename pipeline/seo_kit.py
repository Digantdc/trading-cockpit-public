#!/usr/bin/env python3
"""seo_kit.py — the shared toolkit for the crawlable pages (seo_pages.py and any page family after it).

Formatting, inline-SVG charts, the page shell (head tags, JSON-LD, header, breadcrumbs, footer) and the
stylesheet. Pages built with it are plain HTML with no JavaScript: search engines index them as they arrive
and answer-engine crawlers (GPTBot, ClaudeBot, PerplexityBot…), which do not run scripts, read them whole.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import math
from urllib.parse import quote

SITE = "https://markets.digantdc.com"
BRAND = "Trading Cockpit"
NOT_ADVICE = ("Research and education only. Nothing on this page is investment advice or a recommendation "
              "to buy or sell any security, and it does not take your circumstances into account.")
SOURCES = ("Prices, fundamentals and statements: exchange data via TradingView. Backlog: SEC filings (XBRL) "
           "and company disclosures. Bonds: TRACE and exchange prints. IPOs: exchange and regulator filings and calendars. "
           "Peer sets, base rates and lenses: Trading Cockpit's own models.")


# ───────────────────────────── formatting ─────────────────────────────
def esc(s) -> str:
    return html.escape("" if s is None else str(s), quote=True)


def fin(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def fmt_num(v, dp=1) -> str:
    if not fin(v):
        return "n/a"
    return f"{v:,.{dp}f}"


def fmt_pct(v, dp=1, sign=True) -> str:
    if not fin(v):
        return "n/a"
    if round(v, dp) == 0:                        # no "-0%" / "+0.0%"
        return f"{0:.{dp}f}%"
    return f"{v:+,.{dp}f}%" if sign else f"{v:,.{dp}f}%"


def fmt_pp(v, dp=1) -> str:
    return "n/a" if not fin(v) else f"{v:+,.{dp}f} pp"


def fmt_x(v, dp=1) -> str:
    return "n/a" if not fin(v) else f"{v:,.{dp}f}×"


def fmt_bp(v) -> str:
    return "n/a" if not fin(v) else f"{v:,.0f} bp"


CCY_SYM = {"USD": "$", "SGD": "S$", "HKD": "HK$", "TWD": "NT$", "CAD": "C$", "AUD": "A$", "INR": "₹", "JPY": "¥",
           "CNY": "CN¥", "KRW": "₩", "GBP": "£", "EUR": "€", "CHF": "CHF ", "SEK": "SEK ", "NOK": "NOK ", "DKK": "DKK ",
           "PLN": "PLN ", "GBX": "GBX "}


def fmt_scaled(v, ccy="USD", dp=None) -> str:
    """Large money: $33.9 bn, ₹1.72 tn, S$312 m."""
    if not fin(v):
        return "n/a"
    sym = CCY_SYM.get(ccy, (ccy + " ") if ccy else "")
    a = abs(v)
    for div, unit in ((1e12, "T"), (1e9, "B"), (1e6, "M")):     # the cockpit's compact style: $33.9B
        if a >= div:
            x = v / div
            d = dp if dp is not None else (2 if abs(x) < 10 else 1 if abs(x) < 100 else 0)
            return f"{'-' if x < 0 else ''}{sym}{abs(x):,.{d}f}{unit}"
    return f"{'-' if v < 0 else ''}{sym}{a:,.0f}"


def fmt_price(v, ccy="USD") -> str:
    if not fin(v):
        return "n/a"
    sym = CCY_SYM.get(ccy, (ccy + " ") if ccy else "")
    d = 0 if ccy in ("JPY", "KRW") or abs(v) >= 1000 else 2
    return f"{sym}{v:,.{d}f}"


def fmt_date(iso) -> str:
    try:
        d = dt.date.fromisoformat(str(iso)[:10])
    except Exception:
        return str(iso or "")
    return f"{d.day} {d.strftime('%b')} {d.year}"


def ordinal(n: int) -> str:
    n = int(n)
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


def median(vals):
    v = sorted(x for x in vals if fin(x))
    if not v:
        return None
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def slugify(s: str) -> str:
    out, prev = [], ""
    for ch in str(s).lower():
        c = ch if ch.isalnum() else "-"
        if c == "-" and prev == "-":
            continue
        out.append(c)
        prev = c
    return "".join(out).strip("-")


def content_hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


# ───────────────────────────── SVG charts ─────────────────────────────
def nice_ticks(lo, hi, n=5):
    if not (fin(lo) and fin(hi)) or hi <= lo:
        return [lo] if fin(lo) else []
    span = hi - lo
    raw = span / max(1, n - 1)
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    start = math.ceil(lo / step) * step
    out, t = [], start
    while t <= hi + step * 1e-9:
        out.append(round(t, 10))
        t += step
    return out


def _robust(vals, lo_q=0.05, hi_q=0.95):
    v = sorted(x for x in vals if fin(x))
    if not v:
        return None, None
    if len(v) < 6:
        lo, hi = v[0], v[-1]
    else:
        lo, hi = v[int(lo_q * (len(v) - 1))], v[int(math.ceil(hi_q * (len(v) - 1)))]
    if hi - lo < 1e-9:
        pad = abs(hi) * 0.1 or 1.0
        lo, hi = lo - pad, hi + pad
    pad = (hi - lo) * 0.08
    return lo - pad, hi + pad


def _tick_lab(t, fmt):
    try:
        return fmt(t)
    except Exception:
        return f"{t:g}"


def scatter_svg(points, xlab, ylab, xfmt, yfmt, *, diag=False, title="", w=600, h=380):
    """points: [{'lab','x','y','kind': 'subj'|'peer'}]. Outliers beyond the robust range are pinned to the edge
    and drawn hollow, so one extreme peer cannot flatten the chart."""
    pts = [p for p in points if fin(p.get("x")) and fin(p.get("y"))]
    if len(pts) < 3:
        return ""
    subj = [p for p in pts if p["kind"] == "subj"]
    xlo, xhi = _robust([p["x"] for p in pts])
    ylo, yhi = _robust([p["y"] for p in pts])
    for p in subj:                                   # the subject is always inside the frame
        xlo, xhi = min(xlo, p["x"]), max(xhi, p["x"])
        ylo, yhi = min(ylo, p["y"]), max(yhi, p["y"])
    if diag:                                         # same units: one shared range so the diagonal is y = x
        lo, hi = min(xlo, ylo), max(xhi, yhi)
        xlo = ylo = lo
        xhi = yhi = hi
    L, R, T, B = 62, 18, 16, 46
    pw, ph = w - L - R, h - T - B

    def X(v):
        return L + (min(max(v, xlo), xhi) - xlo) / (xhi - xlo) * pw

    def Y(v):
        return T + ph - (min(max(v, ylo), yhi) - ylo) / (yhi - ylo) * ph

    o = [f'<svg viewBox="0 0 {w} {h}" class="chart" role="img" aria-label="{esc(title or (ylab + " against " + xlab))}">']
    for t in nice_ticks(xlo, xhi, 6):
        x = X(t)
        o.append(f'<line x1="{x:.1f}" y1="{T}" x2="{x:.1f}" y2="{T + ph}" class="grid"/>'
                 f'<text x="{x:.1f}" y="{T + ph + 16}" class="tick" text-anchor="middle">{esc(_tick_lab(t, xfmt))}</text>')
    for t in nice_ticks(ylo, yhi, 5):
        y = Y(t)
        o.append(f'<line x1="{L}" y1="{y:.1f}" x2="{L + pw}" y2="{y:.1f}" class="grid"/>'
                 f'<text x="{L - 6}" y="{y + 4:.1f}" class="tick" text-anchor="end">{esc(_tick_lab(t, yfmt))}</text>')
    if xlo < 0 < xhi:
        o.append(f'<line x1="{X(0):.1f}" y1="{T}" x2="{X(0):.1f}" y2="{T + ph}" class="zero"/>')
    if ylo < 0 < yhi:
        o.append(f'<line x1="{L}" y1="{Y(0):.1f}" x2="{L + pw}" y2="{Y(0):.1f}" class="zero"/>')
    if diag:
        o.append(f'<line x1="{X(xlo):.1f}" y1="{Y(xlo):.1f}" x2="{X(xhi):.1f}" y2="{Y(xhi):.1f}" class="diag"/>')
    peers = [p for p in pts if p["kind"] != "subj"]
    mx, my = median(p["x"] for p in peers), median(p["y"] for p in peers)
    if fin(mx) and fin(my):
        o.append(f'<line x1="{X(mx):.1f}" y1="{T}" x2="{X(mx):.1f}" y2="{T + ph}" class="med"/>'
                 f'<line x1="{L}" y1="{Y(my):.1f}" x2="{L + pw}" y2="{Y(my):.1f}" class="med"/>')
    placed = []
    for p in sorted(pts, key=lambda q: q["kind"] == "subj"):
        out = not (xlo <= p["x"] <= xhi and ylo <= p["y"] <= yhi)
        x, y = X(p["x"]), Y(p["y"])
        if p["kind"] == "subj":
            o.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="6.5" class="pt-s"/>')
        else:
            o.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" class="{"pt-o" if out else "pt-p"}"/>')
        ly = y - 8
        if any(abs(ly - py) < 11 and abs(x - px) < 46 for px, py in placed):
            ly = y + 15
        if any(abs(ly - py) < 11 and abs(x - px) < 46 for px, py in placed) and p["kind"] != "subj":
            continue                                 # crowded: the table carries this peer's values
        placed.append((x, ly))
        anchor = "end" if x > L + pw - 40 else "start" if x < L + 40 else "middle"
        o.append(f'<text x="{x:.1f}" y="{ly:.1f}" class="{"lab-s" if p["kind"] == "subj" else "lab"}" '
                 f'text-anchor="{anchor}">{esc(p["lab"])}</text>')
    o.append(f'<text x="{L + pw / 2:.1f}" y="{h - 6}" class="axis" text-anchor="middle">{esc(xlab)} →</text>'
             f'<text x="14" y="{T + ph / 2:.1f}" class="axis" text-anchor="middle" transform="rotate(-90 14 {T + ph / 2:.1f})">{esc(ylab)} →</text>'
             '</svg>')
    return "".join(o)


def lines_svg(series, dates, *, ylab="", yfmt=lambda v: f"{v:g}", title="", w=600, h=300, base_line=None):
    """series: [(label, values, kind)] with kind 'subj'|'med'|'ref'; values aligned to dates (None allowed)."""
    allv = [v for _, vs, _ in series for v in vs if fin(v)]
    if len(allv) < 4 or not dates:
        return ""
    lo, hi = min(allv), max(allv)
    pad = (hi - lo) * 0.08 or 1.0
    lo, hi = lo - pad, hi + pad
    L, R, T, B = 52, 92, 14, 30
    pw, ph = w - L - R, h - T - B
    n = len(dates)

    def X(i):
        return L + i / max(1, n - 1) * pw

    def Y(v):
        return T + ph - (v - lo) / (hi - lo) * ph

    o = [f'<svg viewBox="0 0 {w} {h}" class="chart" role="img" aria-label="{esc(title)}">']
    for t in nice_ticks(lo, hi, 5):
        y = Y(t)
        o.append(f'<line x1="{L}" y1="{y:.1f}" x2="{L + pw}" y2="{y:.1f}" class="grid"/>'
                 f'<text x="{L - 6}" y="{y + 4:.1f}" class="tick" text-anchor="end">{esc(yfmt(t))}</text>')
    if base_line is not None and lo < base_line < hi:
        o.append(f'<line x1="{L}" y1="{Y(base_line):.1f}" x2="{L + pw}" y2="{Y(base_line):.1f}" class="zero"/>')
    for i in sorted({0, n // 2, n - 1}):
        o.append(f'<text x="{X(i):.1f}" y="{h - 8}" class="tick" text-anchor="{"start" if i == 0 else "end" if i == n - 1 else "middle"}">{esc(fmt_date(dates[i]))}</text>')
    ends = []
    for lab, vs, kind in series:
        pts = [(X(i), Y(v)) for i, v in enumerate(vs) if fin(v)]
        if len(pts) < 2:
            continue
        d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        o.append(f'<path d="{d}" class="ln-{kind}"/>')
        ends.append((pts[-1][1], lab, kind, [v for v in vs if fin(v)][-1]))
    last_y = -99
    for y, lab, kind, v in sorted(ends):
        yy = max(y, last_y + 13)
        last_y = yy
        o.append(f'<text x="{L + pw + 6}" y="{yy + 4:.1f}" class="{"lab-s" if kind == "subj" else "lab"}">{esc(lab)} {esc(yfmt(v))}</text>')
    o.append("</svg>")
    return "".join(o)


def bars_svg(labels, bars, *, line=None, bar_lab="", line_lab="", yfmt=lambda v: f"{v:g}", title="", w=600, h=300):
    """Vertical bars (e.g. backlog by quarter) with an optional line on the same axis (e.g. TTM revenue)."""
    vals = [v for v in bars if fin(v)] + ([v for v in line if fin(v)] if line else [])
    if not vals:
        return ""
    hi = max(vals) * 1.08 or 1.0
    lo = min(0.0, min(vals))
    L, R, T, B = 58, 12, 22, 34
    pw, ph = w - L - R, h - T - B
    n = len(labels)
    bw = pw / max(1, n)

    def Y(v):
        return T + ph - (v - lo) / (hi - lo) * ph

    o = [f'<svg viewBox="0 0 {w} {h}" class="chart" role="img" aria-label="{esc(title)}">']
    for t in nice_ticks(lo, hi, 5):
        y = Y(t)
        o.append(f'<line x1="{L}" y1="{y:.1f}" x2="{L + pw}" y2="{y:.1f}" class="grid"/>'
                 f'<text x="{L - 6}" y="{y + 4:.1f}" class="tick" text-anchor="end">{esc(yfmt(t))}</text>')
    step = max(1, math.ceil(n / 8))
    for i, (lab, v) in enumerate(zip(labels, bars)):
        x = L + i * bw
        if fin(v):
            y0, y1 = Y(max(v, 0)), Y(min(v, 0))
            o.append(f'<rect x="{x + bw * 0.15:.1f}" y="{y0:.1f}" width="{bw * 0.7:.1f}" height="{max(0.5, y1 - y0):.1f}" class="bar"/>')
        if i % step == 0 or i == n - 1:
            o.append(f'<text x="{x + bw / 2:.1f}" y="{h - 12}" class="tick" text-anchor="middle">{esc(lab)}</text>')
    if line:
        pts = [(L + i * bw + bw / 2, Y(v)) for i, v in enumerate(line) if fin(v)]
        if len(pts) >= 2:
            o.append('<path d="M' + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts) + '" class="ln-med"/>')
    if bar_lab or line_lab:
        o.append(f'<rect x="{L}" y="4" width="10" height="10" class="bar"/><text x="{L + 14}" y="13" class="lab">{esc(bar_lab)}</text>')
        if line:
            o.append(f'<line x1="{L + 150}" y1="9" x2="{L + 168}" y2="9" class="ln-med"/><text x="{L + 172}" y="13" class="lab">{esc(line_lab)}</text>')
    o.append("</svg>")
    return "".join(o)


# ───────────────────────────── page shell ─────────────────────────────
# The cockpit's own look (2026-10-20, owner: "match the app's look"): styles.css tokens (light, and the dark set under
# prefers-color-scheme — the app's Auto mode), its 13px system type, monospace figures, the page-header + nav-bar,
# and company.css's cv-* card, tile, strip and sub-nav vocabulary. Kept as one small file of our own rather than
# linking the app's 225 KB stylesheet, so these pages stay fast and cannot break when the app's styles change.
CSS = """
:root{--bg:#f6f8fa;--panel:#fff;--border:#e3e8ef;--accent:#2962ff;--accent-soft:#e8f0fe;--text:#1f2933;--muted:#6b7684;--bull:#1a7f37;--bull-bg:#e6f4ea;--bear:#c62828;--bear-bg:#fdecea;--amber:#9a6700;--amber-bg:#fff3d6;--blue-chip-bg:#e8f0fe;--blue-chip:#1a56c4;--grey-chip-bg:#eceff3;--grey-chip:#57606a;--thead:#f9fafc;--row-border:#eef1f5;--hover:#f4f7fb;--cvc-orange:#c2410c}
@media (prefers-color-scheme:dark){:root{--bg:#0d1117;--panel:#161b22;--border:#30363d;--accent:#3b82f6;--accent-soft:#1c2a44;--text:#e6edf3;--muted:#8b949e;--bull:#3fb950;--bull-bg:#12261e;--bear:#f85149;--bear-bg:#2d1618;--amber:#d29922;--amber-bg:#2b2205;--blue-chip-bg:#1c2a44;--blue-chip:#79b8ff;--grey-chip-bg:#21262d;--grey-chip:#8b949e;--thead:#1a2029;--row-border:#21262d;--hover:#1c2330;--cvc-orange:#fb923c}}
*{box-sizing:border-box}
html,body{margin:0;padding:0;background:var(--bg);color:var(--text);font:13px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
body{padding:4px 10px 6px}
a{color:var(--accent);text-decoration:none} a:hover{text-decoration:underline}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.mono,.cv-tile .v,.cv-strip .m .v,.cv-tk,td.n{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-variant-numeric:tabular-nums}
/* header: title + badge on one line, the nav bar on its own row (styles.css .page-header) */
.page-header{display:flex;align-items:center;gap:6px 12px;flex-wrap:wrap;margin-bottom:6px}
.page-header .brand{font-size:15px;font-weight:700;color:var(--text);white-space:nowrap;text-decoration:none}
.run-badge{margin-left:auto;font-size:11.5px;font-weight:600;white-space:nowrap;padding:3px 9px;border-radius:999px;color:var(--bull);background:var(--bull-bg)}
.nav-bar{flex:1 1 100%;display:flex;flex-wrap:wrap;align-items:center;gap:3px 0;background:var(--panel);border:1px solid var(--border);border-radius:8px;padding:3px 10px}
.nav-group{display:flex;align-items:center;gap:3px;flex-wrap:wrap}
.nav-group+.nav-group{border-left:1px solid var(--border);margin-left:7px;padding-left:7px}
.nav-group-label{font-size:12px;font-weight:700;color:var(--muted);margin-right:3px}
.nav-item{border-radius:14px;padding:3px 9px;font-size:12.5px;color:var(--text);white-space:nowrap}
.nav-item:hover{background:var(--accent-soft);color:var(--accent);text-decoration:none}
.nav-item.active{background:var(--accent);color:#fff;font-weight:600}
.nav-item.active:hover{color:#fff}
.nav-chip{display:inline-block;margin-left:5px;padding:0 5px;border-radius:8px;font:600 10.5px/1.5 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;background:var(--grey-chip-bg);color:var(--grey-chip)}
.nav-item.active .nav-chip{background:rgba(255,255,255,.22);color:#fff}
.nav-pub{background:transparent;border-style:dashed}
/* page body */
.cv-page{max-width:1280px;margin:0 auto}
.cv-top{display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px;padding:8px 0 7px;border-bottom:1px solid var(--border)}
.cv-btn,.btn{display:inline-block;font-size:12px;line-height:1.3;background:var(--panel);color:var(--text);border:1px solid var(--border);border-radius:6px;padding:4px 10px;white-space:nowrap}
.cv-btn:hover,.btn:hover{color:var(--accent);border-color:var(--accent);text-decoration:none}
.btn.pri{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:600}
.btn.pri:hover{color:#fff;opacity:.92}
.cv-crumb,.crumbs{font-size:12px;color:var(--muted)}
.cv-crumb b{color:var(--text)} .crumbs a{color:var(--muted)} .crumbs{margin:8px 0 2px}
.cv-subnav{display:inline-flex;gap:3px;flex-wrap:wrap}
.cv-subnav a{font-size:12px;line-height:1.3;color:var(--muted);border:1px solid var(--border);border-radius:14px;padding:2px 10px;white-space:nowrap}
.cv-subnav a:hover{color:var(--accent);border-color:var(--accent);text-decoration:none}
.cv-subnav a.on{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:600}
.cv-subnav .n{font-size:11px;margin-left:4px;color:var(--muted)} .cv-subnav a.on .n{color:rgba(255,255,255,.8)}
.cv-open{margin-left:auto}
.cv-card,.facts{background:var(--panel);border:1px solid var(--border);border-radius:8px;padding:10px 12px;margin-top:10px}
.cv-card>h2,.cv-card>h3,.cv-h3,main h2{margin:0 0 6px;font-size:12px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:var(--muted)}
main h2{margin:18px 0 6px} .cv-card>h2{margin-top:0}
main h3{font-size:12.5px;margin:12px 0 5px;color:var(--text)}
.cv-head{display:flex;flex-wrap:wrap;align-items:flex-start;justify-content:space-between;gap:8px 16px}
.cv-id h1,.ttl{margin:0;font-size:19px;font-weight:700;line-height:1.25}
.cv-id h1 .sub{display:block;font-size:12.5px;font-weight:400;color:var(--muted);margin-top:2px}
.cv-tk{display:inline-block;margin-left:6px;padding:0 7px;border-radius:5px;font-weight:700;font-size:13px;line-height:1.6;color:var(--accent);background:var(--accent-soft);vertical-align:2px}
.cv-meta{color:var(--muted);font-size:12.5px;margin-top:3px} .cv-meta b{color:var(--text);font-weight:600} .cv-meta .sep{margin:0 5px;opacity:.6}
.cv-one{margin:6px 0 0;font-size:13px}
.cv-links,.ctas{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-top:8px}
.cv-tags{display:flex;flex-wrap:wrap;gap:5px;margin-top:6px;align-items:center}
.cv-tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(128px,1fr));gap:7px;margin-top:10px}
.cv-tile{border:1px solid var(--border);border-radius:7px;padding:6px 9px 7px;background:var(--bg);min-width:0}
.cv-tile .k{font-size:11px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.cv-tile .v{font-weight:600;font-size:15px;line-height:1.35;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.cv-tile .s{font-size:11px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.cv-strip{display:flex;flex-wrap:wrap;gap:6px;align-items:stretch}
.cv-strip .m{border:1px solid var(--border);border-radius:7px;padding:4px 9px;min-width:64px;display:flex;flex-direction:column;background:var(--panel)}
.cv-strip .m .k{font-size:11px;color:var(--muted);white-space:nowrap}
.cv-strip .m .v{font-weight:600;font-size:13.5px;line-height:1.35;white-space:nowrap}
.cv-strip .m.close .v{font-size:15px}
.cv-strip .m.up{background:var(--bull-bg)} .cv-strip .m.up .v{color:var(--bull)}
.cv-strip .m.dn{background:var(--bear-bg)} .cv-strip .m.dn .v{color:var(--bear)}
.cv-range{display:flex;align-items:center;gap:8px;flex:1 1 260px;min-width:220px;border:1px solid var(--border);border-radius:7px;padding:4px 10px;background:var(--panel)}
.cv-range .k{font-size:11px;color:var(--muted);white-space:nowrap}
.cv-range .bar{position:relative;flex:1;height:6px;border-radius:3px;background:var(--grey-chip-bg);min-width:80px}
.cv-range .bar i{position:absolute;top:-3px;width:3px;height:12px;border-radius:2px;background:var(--accent);transform:translateX(-50%)}
.cv-range .t{font-size:12px;white-space:nowrap}
.cv-ovgrid{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(0,1fr);gap:10px;margin-top:10px;align-items:start}
.cv-ovgrid>.cv-card,.cv-ovcol{margin-top:0;min-width:0}
.cv-ovcol>.cv-card:first-child{margin-top:0}
.cv-verdict p,.cv-prose p{margin:0 0 6px;line-height:1.55;font-size:13px}
.cv-verdict .lab{display:inline-block;min-width:104px;font-weight:700;color:var(--muted);font-size:11.5px;text-transform:uppercase;letter-spacing:.04em}
.cv-charts{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:6px}
.cv-chart{border:1px solid var(--border);border-radius:7px;padding:8px 10px;background:var(--bg);min-width:0;margin:0}
.cv-chart figcaption,.cv-chart .cap{font-size:12px;color:var(--muted);margin-top:4px;line-height:1.45}
.cv-chart h3{margin:0 0 4px;font-size:12px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:var(--muted)}
.cv-caveats,footer.site{margin-top:12px;font-size:11.5px;color:var(--muted);line-height:1.55}
.cv-caveats p,footer.site p{margin:0 0 3px} .cv-caveats b{color:var(--text);font-weight:600}
footer.site{border-top:1px solid var(--border);padding:10px 0 16px;margin-top:16px}
footer.site .in{max-width:1280px;margin:0 auto}
/* hub pages */
.ttl-row{margin:10px 0 2px} .lede{font-size:13px;color:var(--muted);margin:4px 0 0} .asof{font-size:12px;color:var(--muted);margin:3px 0 0}
.facts{list-style:none;padding:8px 12px}
.facts li{margin:0;padding:5px 0;line-height:1.55;border-top:1px solid var(--row-border)} .facts li:first-child{border-top:none}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.note{font-size:12px;color:var(--muted);line-height:1.5}
.chips{display:flex;flex-wrap:wrap;gap:5px;margin:4px 0 8px;padding:0;list-style:none}
.chips li,.chip{display:inline-block;padding:2px 8px;border-radius:10px;font-size:11px;font-weight:600;line-height:1.5;background:var(--grey-chip-bg);color:var(--grey-chip)}
.chip-blue{background:var(--blue-chip-bg);color:var(--blue-chip)} .chip-green{background:var(--bull-bg);color:var(--bull)}
.chip-red{background:var(--bear-bg);color:var(--bear)} .chip-amber{background:var(--amber-bg);color:var(--amber)}
.faq dt{font-weight:700;margin-top:10px} .faq dd{margin:3px 0 0;line-height:1.55}
.cols{columns:3 220px;column-gap:20px;padding-left:18px;margin:4px 0} .cols li{break-inside:avoid;margin:2px 0}
/* tables: the cockpit's table.scanner */
.tw{overflow-x:auto;-webkit-overflow-scrolling:touch;margin-top:6px;border:1px solid var(--border);border-radius:6px;background:var(--panel)}
table{border-collapse:separate;border-spacing:0;width:100%;font-size:13px;white-space:nowrap;font-variant-numeric:tabular-nums}
th{background:var(--thead);font-weight:600;font-size:12px;color:var(--muted);text-align:right;padding:5px 8px;box-shadow:inset 0 -1px 0 var(--border)}
td{padding:4px 8px;border-top:1px solid var(--row-border);text-align:right}
tbody tr:first-child td{border-top:none}
tbody tr:hover td{background:var(--accent-soft)}
th.l,td.l{text-align:left;white-space:normal}
tr.subj td{font-weight:600;background:var(--accent-soft)} tr.subj td:first-child{box-shadow:inset 3px 0 0 var(--accent)}
caption{caption-side:top;text-align:left;font-size:12px;color:var(--muted);padding:6px 8px}
.pos{color:var(--bull)} .neg{color:var(--bear)}
/* charts */
figure{margin:0}
svg.chart{width:100%;max-width:760px;height:auto;display:block;margin:0 auto}
svg .grid{stroke:var(--row-border);stroke-width:1} svg .zero{stroke:var(--muted);stroke-width:1}
svg .diag{stroke:var(--cvc-orange);stroke-width:1.4;stroke-dasharray:5 4}
svg .med{stroke:var(--cvc-orange);stroke-width:1;stroke-dasharray:3 3;opacity:.85}
svg .tick{fill:var(--muted);font-size:11px} svg .axis{fill:var(--muted);font-size:12px}
svg .lab{fill:var(--muted);font-size:10.5px} svg .lab-s{fill:var(--accent);font-size:12px;font-weight:700}
svg .pt-p{fill:var(--grey-chip);opacity:.8} svg .pt-o{fill:none;stroke:var(--grey-chip);stroke-width:1.4}
svg .pt-s{fill:var(--accent);stroke:var(--panel);stroke-width:2}
svg .bar{fill:var(--accent);opacity:.85}
svg .ln-subj{fill:none;stroke:var(--accent);stroke-width:2.2} svg .ln-med{fill:none;stroke:var(--cvc-orange);stroke-width:1.8}
svg .ln-ref{fill:none;stroke:var(--muted);stroke-width:1.2;stroke-dasharray:4 3}
@media (max-width:1100px){.cv-ovgrid{grid-template-columns:1fr}}
@media (max-width:900px){.cv-charts,.grid2{grid-template-columns:1fr}.cv-open{margin-left:0}}
@media (max-width:560px){.cv-tiles{grid-template-columns:repeat(2,minmax(0,1fr))}.cv-verdict .lab{display:block;min-width:0}.cv-id h1,.ttl{font-size:17px}}
"""


def css_bytes() -> bytes:
    return CSS.strip().encode("utf-8")


def css_name() -> str:
    return f"seo.{hashlib.sha1(css_bytes()).hexdigest()[:10]}.css"


def jsonld(obj) -> str:
    return '<script type="application/ld+json">' + json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + "</script>"


def breadcrumb_ld(crumbs):
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": name, "item": SITE + url} for i, (name, url) in enumerate(crumbs)]}


def nav_html(active=None, company=None):
    """The cockpit's nav bar (index.html .nav-bar groups) as links into the app, plus the dashboard switcher and a
    second dashed row for these public pages. active: an app tab id or a public section ('markets', 'sectors', …)."""
    def item(href, label, key, chip=""):
        on = " active" if key == active else ""
        return f'<a class="nav-item{on}" href="{href}">{label}{chip}</a>'
    cv_href = ("/#company=" + quote(company["sym"], safe="")) if company else "/#rotation"
    cv_chip = f'<span class="nav-chip">{esc(company["sym"])}</span>' if company else ""
    groups = [("⓪", [item("/#home", "Home", "home")]),
              ("①", [item("/#msectors", "Macro", "macro")]),
              ("②", [item("/#rotation", "Markets", "rotation"), item(cv_href, "Competitor Analysis", "company", cv_chip), item("/#etf", "ETFs", "etf"), item("/#ipo", "IPOs", "ipo")]),
              ("③", [item("/#highlow", "Levels", "highlow")]), ("④", [item("/#gap", "Pre-open Gaps", "gap")]),
              ("⑤", [item("/#ma", "Technicals", "ma")]), ("⑥", [item("/#options", "Options", "options")]),
              ("⑦", [item("/#mrm", "Model Hub", "mrm")]),
              ("⇄", [item("/", "Cockpit", "cockpit"), item("/bonds/", "Bonds &amp; Credit", "bonds"), item("/nation/", "Nation Tracker", "nation")])]
    app = "".join(f'<div class="nav-group"><span class="nav-group-label">{g}</span>{"".join(x)}</div>' for g, x in groups)
    pub = [item("/markets/", "All markets", "markets"), item("/markets/compare/", "Compare markets", "compare"),
           item("/sectors/", "Sectors", "sectors"), item("/screens/", "Screens", "screens"), item("/scanners/", "Scanners", "scanners"),
           item("/macro/", "Macro", "macro-pub"), item("/etfs/", "ETFs", "etfs"), item("/ipos/", "IPO calendar", "ipos"),
           item("/research/", "Model research", "research"), item("/about/", "About", "about")]
    return (f'<nav class="nav-bar" aria-label="Cockpit">{app}</nav>'
            f'<nav class="nav-bar nav-pub" aria-label="Public pages"><div class="nav-group"><span class="nav-group-label">Browse</span>{"".join(pub)}</div></nav>')


_ROUTE_RE = None


def app_route(ctas, body):
    """The live-app view a page stands for: the first in-app link (/#…) among its buttons, else its body."""
    global _ROUTE_RE
    if _ROUTE_RE is None:
        import re
        _ROUTE_RE = re.compile(r'href="/(#[^"]+)"')
    for src in (ctas or "", body or ""):
        m = _ROUTE_RE.search(src)
        if m:
            return html.unescape(m.group(1))
    return "#home"


def page(*, path, title, desc, h1, body, crumbs, ld=None, updated=None, lede="", ctas="", og_type="article",
         nav_active=None, company=None, head_html=None, route=None, seeds=None):
    """One complete HTML document in the cockpit's look. path is the site-relative URL ('/stock/crwv/');
    crumbs [(name, path), …]. head_html replaces the default title block (the company page brings its own cv-card)."""
    url = SITE + path
    # app settings that are not in the address (grid metric, Markets face, board family): the edge composer writes
    # them to localStorage before the app starts, exactly as if the visitor had picked them in the app
    seed_meta = f'\n<meta name="app-state" content="{esc(json.dumps(seeds, separators=(",", ":")))}">' if seeds else ""
    if route is None:
        route = app_route(ctas, (head_html or "") + body)
    if nav_active is None:                         # light the nav entry for this page family
        nav_active = {"markets": "markets", "sectors": "sectors", "ipos": "ipos", "research": "research",
                      "stock": "company", "about": "about", "screens": "rotation", "scanners": "highlow",
                      "macro": "macro"}.get(path.strip("/").split("/")[0])
    graph = [breadcrumb_ld(crumbs)] + list(ld or [])
    crumb_html = " › ".join(
        (f'<a href="{esc(u)}">{esc(n)}</a>' if i < len(crumbs) - 1 else esc(n)) for i, (n, u) in enumerate(crumbs))
    badge = f'<span class="run-badge" title="When this page\'s numbers were taken">✓ data as of {esc(fmt_date(updated))}</span>' if updated else ""
    if head_html is None:
        upd = f'<p class="asof">Data as of <time datetime="{esc(updated)}">{esc(fmt_date(updated))}</time>.</p>' if updated else ""
        lede_html = ('<p class="lede">' + lede + "</p>") if lede else ""
        head_html = (f'<nav class="crumbs" aria-label="Breadcrumb">{crumb_html}</nav><div class="ttl-row"><h1 class="ttl">{esc(h1)}</h1>'
                     f'{lede_html}{upd}</div>{ctas}')
    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<!--ssr-head-->
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<meta name="robots" content="index, follow, max-snippet:-1, max-image-preview:large">
<link rel="canonical" href="{esc(url)}">
<link rel="icon" href="/favicon.ico" sizes="48x48"><link rel="icon" href="/favicon.svg" type="image/svg+xml"><link rel="apple-touch-icon" href="/apple-touch-icon.png">
<meta property="og:type" content="{og_type}"><meta property="og:site_name" content="{BRAND}">
<meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{esc(url)}"><meta property="og:image" content="{SITE}/og-card.png">
<meta name="twitter:card" content="summary_large_image">
{f'<meta property="article:modified_time" content="{esc(updated)}">' if updated else ''}
<meta name="app-route" content="{esc(route)}">{seed_meta}
{jsonld({"@context": "https://schema.org", "@graph": graph})}
<!--/ssr-head-->
<link rel="stylesheet" href="/assets/{css_name()}">
</head><body>
<header class="page-header"><a class="brand" href="/">{BRAND}</a>{badge}{nav_html(nav_active, company)}</header>
<!--ssr-body-->
<main class="cv-page">
{head_html}
{body}
</main>
<footer class="site"><div class="in">
<p>{esc(NOT_ADVICE)}</p>
<p>{esc(SOURCES)} Every probability on this site is a measured historical base rate; models are validated out of sample and their failures are published. <a href="/about/">How the numbers are made</a>.</p>
</div></footer>
<!--/ssr-body-->
</body></html>
"""


def table(head, rows, *, caption="", cls_rows=None, left_cols=1):
    """head: [labels]; rows: [[cell html]]; cls_rows: optional per-row class."""
    lc = ' class="l"'                    # no backslashes inside f-string braces: launchd may run Python 3.9
    th = "".join('<th%s scope="col">%s</th>' % (lc if i < left_cols else "", h) for i, h in enumerate(head))
    body = []
    for k, r in enumerate(rows):
        c = f' class="{cls_rows[k]}"' if cls_rows and cls_rows[k] else ""
        body.append(f"<tr{c}>" + "".join("<td%s>%s</td>" % (lc if i < left_cols else "", v) for i, v in enumerate(r)) + "</tr>")
    cap = f"<caption>{caption}</caption>" if caption else ""
    return f'<div class="tw"><table>{cap}<thead><tr>{th}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def signed_cls(v):
    return "" if not fin(v) else ("pos" if v > 0 else "neg" if v < 0 else "")
