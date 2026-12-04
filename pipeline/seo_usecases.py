#!/usr/bin/env python3
"""seo_usecases.py — the cockpit's analysis use cases as public pages (2026-10-20).

Owner: "if someone wants to compare markets by P/E then it will show the exact same page as markets.digantdc.com …
ensure all use cases are covered." Every page here stands for one app view, given by its `route` (the app address)
and `seeds` (app settings the address cannot carry, written to localStorage by the edge composer before the app
starts), so a visitor lands on that exact view. The static text is what search engines and AI crawlers read.

  /markets/compare/                   Countries board, Summary family        #macro/countries   (dash-ctryfamily)
  /markets/compare/<family>/          valuation · returns · capital · macro-economy families of the same board
  /markets/compare/<metric>/          ▦ Market × sector grid on one metric   #macro             (dash-rotctrygridm)
                                      — the numbers are macro_grid.json's, the app's own precomputed grid
  /screens/, /screens/<screen>/[<market>/]   the Markets table for one market sorted by one measure
                                      #rotation?sector=…&sort=key.dir   (Markets face via dash-rotfund/rotval/…)
  /scanners/, /scanners/<scanner>/    the scanner tabs (#highlow, #gap, #ma, #swing, #candles, #chartpat, #volume,
                                      #options, #optstrat, #oi, #models) on the app's own defaults

Called by seo_pages.build() as pages(D, company_pages) → {path: html}. Python 3.9-compatible.
"""
from __future__ import annotations

import json
import os
import re
from collections import Counter
from urllib.parse import quote

import seo_kit as K
from seo_kit import esc, fin

DEFAULT_VAL = 50000000            # app.js DEFAULT_VAL: the Markets liquidity gate a fresh visitor sees ($/day)
FACE_SEEDS = {                    # app.js setFace: exactly one of these is '1' (all '0' = the Performance face)
    "perf": {"dash-rotmodels": "0", "dash-rotval": "0", "dash-rotfund": "0", "dash-rotbonds": "0"},
    "fund": {"dash-rotmodels": "0", "dash-rotval": "0", "dash-rotfund": "1", "dash-rotbonds": "0"},
    "cap": {"dash-rotmodels": "0", "dash-rotval": "1", "dash-rotfund": "0", "dash-rotbonds": "0"},
}


def rot_q(sector="", gics="", sort=None):
    """A complete Markets view query (app.js VIEW_KEYS): every filter stated, so nothing a visitor set on an earlier
    visit carries into this page's view."""
    parts = [("search", ""), ("sector", sector), ("gics", gics), ("signal", ""), ("stack", ""), ("dir", ""),
             ("status", ""), ("rvol", "0"), ("val", str(DEFAULT_VAL)), ("wl", "")]
    q = "&".join(f"{k}={quote(v, safe='')}" for k, v in parts)
    return q + (f"&sort={quote(sort, safe='.')}" if sort else "")


# ───────────────────────── market comparisons (macro_grid.json) ─────────────────────────
GRID = [  # key, slug, phrase used in titles and sentences
    ("cap", "market-cap", "market capitalisation"), ("cap_gdp", "market-cap-to-gdp", "market cap to GDP"),
    ("n", "number-of-companies", "number of listed companies"),
    ("med_fwd_pe", "forward-pe", "forward P/E"), ("med_pe", "pe-ratio", "P/E ratio"), ("med_pb", "price-to-book", "price-to-book"),
    ("med_ev_s", "ev-to-sales", "EV/sales"), ("med_fcf_yield", "free-cash-flow-yield", "free cash flow yield"),
    ("med_rev_g", "revenue-growth", "revenue growth"), ("med_eps_g", "earnings-growth", "EPS growth"),
    ("med_op_margin", "operating-margin", "operating margin"), ("med_roic", "return-on-capital", "return on capital"),
    ("med_nd_ebitda", "net-debt-to-ebitda", "net debt to EBITDA"), ("pct_profitable", "share-profitable", "share of profitable companies"),
    ("pct_margin_exp", "margin-expansion", "share of companies expanding margins"),
    ("pct_rev_accel", "revenue-acceleration", "share of companies with accelerating revenue"),
    ("med_roic_spread", "roic-minus-wacc", "ROIC minus WACC"), ("med_roic_cap", "roic", "ROIC"),
    ("med_req_cagr", "implied-growth", "growth the price implies (Req g)"), ("med_hurdle", "growth-hurdle", "growth hurdle"),
    ("med_wacc", "cost-of-capital", "cost of capital (WACC)"), ("med_ev_ebitda", "ev-to-ebitda", "EV/EBITDA"),
    ("pct_burns", "cash-burners", "share of companies burning cash"), ("med_capex_int", "capex-intensity", "capex intensity"),
    ("med_1w", "1-week-return", "1-week return"), ("med_1m", "1-month-return", "1-month return"),
    ("med_3m", "3-month-return", "3-month return"), ("med_6m", "6-month-return", "6-month return"),
    ("med_ytd", "ytd-return", "year-to-date return"), ("med_1y", "1-year-return", "1-year return"),
    ("breadth50", "breadth", "breadth (share above the 50-day average)"),
]
SMALL_WORDS = {"a", "an", "and", "by", "for", "in", "of", "on", "or", "the", "their", "to", "minus", "plus"}


def title_case(s):
    """'lowest forward P/E' → 'Lowest Forward P/E' for <title>s; acronyms and numbers stay as written
    (str.capitalize() would turn P/E into p/e)."""
    cap = lambda w: "-".join(p[:1].upper() + p[1:] if p[:1].islower() else p for p in w.split("-"))
    return " ".join(w if i and w in SMALL_WORDS else cap(w) for i, w in enumerate(s.split()))


def sentence(s):
    """first letter up, the rest as written: headings, crumbs, column heads"""
    return s[:1].upper() + s[1:]


FAMILIES = [  # slug, app family (dash-ctryfamily), face seed, title phrase, grid keys shown in the table
    ("valuation", "fund", "fund", "valuation", ["med_fwd_pe", "med_pe", "med_pb", "med_ev_s", "med_fcf_yield", "med_rev_g", "med_op_margin"]),
    ("returns", "perf", "perf", "returns", ["med_1w", "med_1m", "med_3m", "med_6m", "med_ytd", "med_1y", "breadth50"]),
    ("capital", "cap", "cap", "return on capital and what prices imply", ["med_roic_spread", "med_roic_cap", "med_wacc", "med_req_cagr", "med_hurdle", "med_ev_ebitda", "pct_burns"]),
    ("macro-economy", "macro", None, "size and the economy", ["cap", "cap_gdp", "rev_gdp", "n"]),
]


def gfmt(m, v):
    """The grid's cell formats (build_macro_grid.py metrics[].fmt)."""
    if not fin(v):
        return "—"
    f = m.get("fmt")
    if f == "x1":
        return f"{v:,.1f}×"
    if f == "pct1":
        return f"{v:,.1f}%"
    if f == "spct1":
        return f"{v:+,.1f}%"
    if f in ("bar", "pct0"):
        return f"{v:,.0f}%"
    if f == "pct2":
        return f"{v:,.2f}%"
    if f == "pp1":
        return f"{v:+,.1f} pp"
    if f == "sx1":
        return f"{v:+,.1f}×"
    if f == "money":
        return K.fmt_scaled(v)
    if f == "int":
        return f"{v:,.0f}"
    return f"{v:,.2f}"


def grid_load(web):
    try:
        with open(os.path.join(web, "macro_grid.json"), encoding="utf-8") as f:
            g = json.load(f)
        st, tape = g["defaults"]["stat"], g["defaults"]["tape"]
        return g, g["grid"][st][tape]
    except Exception as e:  # never fatal
        print(f"seo_usecases: WARN macro_grid.json unreadable ({e}) — comparison pages skipped")
        return None, None


def mkt_name(n):
    return {"UK": "United Kingdom", "Korea": "South Korea"}.get(n, n)


def compare_pages(g, G, asof):
    out = {}
    meta = {m["key"]: m for m in g["metrics"]}
    markets = [m["name"] for m in g["markets"]]
    secs = g["sectors"]
    clear = rot_q()

    def tot(key):
        e = G.get(key) or {}
        t = (e.get("tot") or {}).get("own") or []
        return [t[i] if i < len(t) else None for i in range(len(markets))]

    for key, slug, phrase in GRID:
        m, e = meta.get(key), G.get(key)
        if not m or not e or m.get("empty"):
            continue
        t = tot(key)
        ranked = sorted([(v, markets[i]) for i, v in enumerate(t) if fin(v)], key=lambda x: x[0], reverse=not m.get("low_good"))
        if len(ranked) < 3:
            continue
        good, bad = ("lowest", "highest") if m.get("low_good") else ("highest", "lowest")
        facts = [f"Across {len(ranked)} markets the {good} {esc(phrase)} is in <b>{esc(mkt_name(ranked[0][1]))}</b> "
                 f"({gfmt(m, ranked[0][0])}), then {esc(mkt_name(ranked[1][1]))} ({gfmt(m, ranked[1][0])}) and "
                 f"{esc(mkt_name(ranked[2][1]))} ({gfmt(m, ranked[2][0])}).",
                 f"The {bad}: <b>{esc(mkt_name(ranked[-1][1]))}</b> ({gfmt(m, ranked[-1][0])}), {esc(mkt_name(ranked[-2][1]))} "
                 f"({gfmt(m, ranked[-2][0])})."]
        if fin(e.get("corner")):
            facts.append(f"All markets together: {gfmt(m, e['corner'])}.")
        cells = []
        for i, mk in enumerate(markets):
            row = (e.get("v") or [])[i] if i < len(e.get("v") or []) else []
            for j, sec in enumerate(secs):
                v = row[j] if j < len(row) else None
                if fin(v) and sec != "Other":
                    cells.append((v, mk, sec))
        if cells:
            cells.sort(key=lambda x: x[0], reverse=not m.get("low_good"))
            facts.append(f"Market-sector extremes: {esc(mkt_name(cells[0][1]))} {esc(cells[0][2].lower())} ({gfmt(m, cells[0][0])}) at one "
                         f"end, {esc(mkt_name(cells[-1][1]))} {esc(cells[-1][2].lower())} ({gfmt(m, cells[-1][0])}) at the other.")
        shown = [s for s in secs if s != "Other"]
        head = ["Market", "All sectors"] + [esc(s) for s in shown]
        rows = []
        order = [mk for _, mk in ranked] + [mk for mk in markets if mk not in {x for _, x in ranked}]
        for mk in order:
            i = markets.index(mk)
            row = (e.get("v") or [])[i] if i < len(e.get("v") or []) else []
            rows.append([f'<a href="/markets/{K.slugify(mkt_name(mk))}/">{esc(mkt_name(mk))}</a>', f"<b>{gfmt(m, t[i])}</b>"]
                        + [gfmt(m, row[secs.index(s)] if secs.index(s) < len(row) else None) for s in shown])
        world = e.get("world") or []
        rows.append(["<b>All markets</b>", f"<b>{gfmt(m, e.get('corner'))}</b>"] + [gfmt(m, world[secs.index(s)] if secs.index(s) < len(world) else None) for s in shown])
        lab = m.get("label") or phrase
        body = ('<ul class="facts">' + "".join(f"<li>{x}</li>" for x in facts) + "</ul>"
                + f'<h2 id="grid">{esc(lab)} by market and sector</h2>'
                + K.table(head, rows, caption=f"Cap-weighted across companies, at the cockpit's default liquidity gate ($50M a day); "
                                              f"local currency. Ranked by the All-sectors column. Data as of {K.fmt_date(asof)}.")
                + '<p class="note">Other measures: ' + " · ".join(f'<a href="/markets/compare/{s}/">{esc(p)}</a>' for _, s, p in GRID if s != slug) + ".</p>")
        path = f"/markets/compare/{slug}/"
        title = f"Stock Markets Compared by {phrase[0].upper() + phrase[1:]} | {K.BRAND}"
        if len(title) > 70:
            title = f"Markets by {phrase} | {K.BRAND}"
        desc = (f"{len(ranked)} stock markets and 11 sectors compared by {phrase}: {good} {mkt_name(ranked[0][1])} {gfmt(m, ranked[0][0])}, "
                f"{bad} {mkt_name(ranked[-1][1])} {gfmt(m, ranked[-1][0])}. Data as of {K.fmt_date(asof)}.")
        faq = [(f"Which stock market has the {good} {phrase}?",
                f"{mkt_name(ranked[0][1])}, at {gfmt(m, ranked[0][0])} (cap-weighted, as of {K.fmt_date(asof)}), followed by "
                f"{mkt_name(ranked[1][1])} ({gfmt(m, ranked[1][0])}) and {mkt_name(ranked[2][1])} ({gfmt(m, ranked[2][0])}).")]
        body += '<h2 id="faq">Questions</h2><dl class="faq">' + "".join(f"<dt>{esc(q)}</dt><dd>{esc(a)}</dd>" for q, a in faq) + "</dl>"
        ld = [{"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]},
              {"@type": "Dataset", "name": f"{lab} by market and sector", "description": desc, "dateModified": asof,
               "creator": {"@type": "Organization", "name": K.BRAND}}]
        out[path] = K.page(path=path, title=title, desc=desc, h1=f"Stock markets compared by {phrase}", body=body,
                           crumbs=[("Markets", "/markets/"), ("Compare", "/markets/compare/"), (lab, path)], updated=asof, ld=ld,
                           route="#macro?" + clear, seeds={"dash-rotctrygridm": key},
                           ctas=f'<div class="ctas"><a class="btn pri" href="/#macro">Open ▦ Market × sector on {esc(lab)}</a></div>')
    # the Countries board: one row per market, by family
    fam_links = []
    for slug, fam, face, phrase, keys in FAMILIES:
        cols = [k for k in keys if meta.get(k) and G.get(k)]
        if not cols:
            continue
        rows = []
        for i, mk in enumerate(markets):
            rows.append([f'<a href="/markets/{K.slugify(mkt_name(mk))}/">{esc(mkt_name(mk))}</a>'] + [gfmt(meta[k], tot(k)[i]) for k in cols])
        path = f"/markets/compare/{slug}/"
        title = f"Stock Markets Compared on {title_case(phrase)} | {K.BRAND}"
        desc = f"{len(markets)} stock markets side by side on {phrase}: " + ", ".join(meta[k]["label"] for k in cols[:5]) + f". Data as of {K.fmt_date(asof)}."
        seeds = {"dash-ctryfamily": fam}
        if face:
            seeds.update(FACE_SEEDS[face])
        body = (f'<p>The cockpit\'s Countries board puts every market on one row. This view compares them on {esc(phrase)}; '
                f'each figure is cap-weighted across the market\'s companies at the default liquidity gate.</p>'
                + K.table(["Market"] + [esc(meta[k]["label"]) for k in cols], rows, caption=f"Data as of {K.fmt_date(asof)}.")
                + '<p class="note">One measure at a time, by sector too: ' + " · ".join(f'<a href="/markets/compare/{s}/">{esc(p)}</a>' for k, s, p in GRID if k in cols) + ".</p>")
        out[path] = K.page(path=path, title=title, desc=desc[:300], h1=f"Stock markets compared on {phrase}", body=body,
                           crumbs=[("Markets", "/markets/"), ("Compare", "/markets/compare/"), (sentence(phrase), path)], updated=asof,
                           route="#macro/countries?" + clear, seeds=seeds,
                           ctas='<div class="ctas"><a class="btn pri" href="/#macro/countries">Open the Countries board</a></div>')
        fam_links.append((slug, phrase))
    idx = ('<p>Compare the 22 stock markets the cockpit covers, on one measure at a time (with every sector) or on a family of measures.</p>'
           '<h2>By family</h2><ul class="cols">' + "".join(f'<li><a href="/markets/compare/{s}/">{esc(sentence(p))}</a></li>' for s, p in fam_links) + "</ul>"
           '<h2>By measure</h2><ul class="cols">' + "".join(f'<li><a href="/markets/compare/{s}/">{esc(p[0].upper() + p[1:])}</a></li>' for k, s, p in GRID if meta.get(k) and G.get(k)) + "</ul>")
    out["/markets/compare/"] = K.page(path="/markets/compare/", title=f"Compare Stock Markets: Valuation, Returns, Capital | {K.BRAND}",
                                      desc=f"Compare {len(markets)} stock markets by P/E, P/B, growth, margins, ROIC, returns and more, overall and by sector. Data as of {K.fmt_date(asof)}.",
                                      h1="Compare stock markets", body=idx, crumbs=[("Markets", "/markets/"), ("Compare", "/markets/compare/")],
                                      updated=asof, route="#macro/countries?" + clear, seeds={"dash-ctryfamily": "summary"},
                                      ctas='<div class="ctas"><a class="btn pri" href="/#macro/countries">Open the Countries board</a></div>')
    return out


# ───────────────────────── stock screens (the Markets table, one market, one sort) ─────────────────────────
SCREENS = [  # slug, face, key, dir, title phrase, value getter key in the merged company dict, sign filter
    ("lowest-forward-pe", "fund", "fwd_pe", "a", "lowest forward P/E", ("f", "fwd_pe"), "pos"),
    ("highest-free-cash-flow-yield", "fund", "fcf_yield", "d", "highest free cash flow yield", ("f", "fcf_yield"), None),
    ("fastest-revenue-growth", "fund", "rev_g", "d", "fastest revenue growth", ("f", "rev_g"), None),
    ("highest-shareholder-yield", "fund", "shy", "d", "highest shareholder yield (dividends plus buybacks)", ("f", "shy"), None),
    ("best-6-month-performance", "perf", "r_6m", "d", "best 6-month performance", ("rot", "r_6m"), None),
    ("closest-to-52-week-high", "perf", "from_52w_high", "d", "closest to their 52-week high", ("rot", "from_52w_high"), None),
    ("highest-roic-minus-wacc", "cap", "roic_spread", "d", "highest ROIC minus WACC", ("v", "roic_spread"), None),
]


def screen_pages(D, pages, asof):
    import seo_pages as SP
    out = {}
    regions = sorted({c["region"] for c in D.rows if not c["dup"]}, key=lambda r: -sum(c["mcap"] or 0 for c in D.rows if c["region"] == r))
    for slug, face, key, d, phrase, (src, fld), sign in SCREENS:
        fmt = (lambda v: K.fmt_x(v)) if key == "fwd_pe" else (lambda v: K.fmt_pct(v, 1, sign=key not in ("fcf_yield", "shy")))
        links = []
        for region in [""] + regions:
            rows = []
            for c in D.rows:
                if c["dup"] or (region and c["region"] != region):
                    continue
                av = c["rot"].get("avg_val20")
                if not fin(av) or av < DEFAULT_VAL:              # the app's default liquidity gate
                    continue
                v = (c[src] or {}).get(fld)
                if not fin(v) or (sign == "pos" and v <= 0):
                    continue
                rows.append((v, c))
            if len(rows) < 5:
                continue
            rows.sort(key=lambda x: x[0], reverse=(d == "d"))
            top = rows[:25]
            mk = mkt_name(region) if region else "all markets"
            path = f"/screens/{slug}/" + (f"{SP.mkt_slug(region)}/" if region else "")
            trs = [[(f'<a href="{SP.url_co(c)}">{esc(c["short"])}</a>' if c["sym"] in pages else esc(c["short"])) + f' <span class="note">{esc(c["sym"])}</span>']
                   + ([esc(SP.mkt_display(c["region"]))] if not region else [])
                   + [esc(c["sector"] or ""), K.fmt_scaled(c["mcap"]), f"<b>{fmt(v)}</b>"] for v, c in top]
            head = ["Company"] + (["Market"] if not region else []) + ["Sector", "Market cap", esc(sentence(phrase.split(" (")[0]))]
            facts = [f"{len(rows):,} {esc(mk)} companies trade at least $50M a day and report this measure; the 25 with the {esc(phrase)} are listed below.",
                     f"First: <b>{esc(top[0][1]['short'])}</b> ({esc(top[0][1]['sym'])}) at {fmt(top[0][0])}; 25th: {fmt(top[-1][0])}."]
            body = ('<ul class="facts">' + "".join(f"<li>{x}</li>" for x in facts) + "</ul>" + K.table(head, trs, left_cols=1 + (0 if region else 1),
                    caption=f"A screen, not a recommendation: the cockpit's Markets table, sorted. Data as of {K.fmt_date(asof)}."))
            ph = title_case(phrase.split(" (")[0])
            title = (f"{mk} Stocks With the {ph} | {K.BRAND}" if region
                     else f"Stocks With the {ph}: 22 Markets | {K.BRAND}")
            desc = (f"The {len(top)} {mk} stocks with the {phrase} (of {len(rows):,} that trade $50M+/day): {top[0][1]['short']} first at {fmt(top[0][0])}. "
                    f"Data as of {K.fmt_date(asof)}.")
            out[path] = K.page(path=path, title=title, desc=desc[:300], h1=f"{mk[0].upper() + mk[1:]} stocks with the {phrase}", body=body,
                               crumbs=[("Screens", "/screens/"), (sentence(phrase.split(" (")[0]), f"/screens/{slug}/")] + ([(mk, path)] if region else []),
                               updated=asof, route="#rotation?" + rot_q(sector=region, sort=f"{key}.{d}"), seeds=FACE_SEEDS[face],
                               ctas=f'<div class="ctas"><a class="btn pri" href="/#rotation">Open the Markets table, sorted</a></div>')
            if region:
                links.append((mk, path))
        if links and f"/screens/{slug}/" in out:   # the all-markets page also links every market's version
            out[f"/screens/{slug}/"] = out[f"/screens/{slug}/"].replace(
                "</main>", '<p class="note">By market: ' + " · ".join(f'<a href="{p}">{esc(n)}</a>' for n, p in links) + ".</p></main>", 1)
    idx = '<p>The cockpit\'s Markets table, sorted one way, for every market. Screens, not recommendations.</p><ul class="cols">' + "".join(
        f'<li><a href="/screens/{s}/">Stocks with the {esc(p)}</a></li>' for s, _, _, _, p, _, _ in SCREENS) + "</ul>"
    out["/screens/"] = K.page(path="/screens/", title=f"Stock Screens Across 22 Markets | {K.BRAND}",
                              desc=f"Stock screens for 22 markets: lowest P/E, highest free cash flow and shareholder yield, fastest growth, best performance, ROIC above WACC. Data as of {K.fmt_date(asof)}.",
                              h1="Stock screens", body=idx, crumbs=[("Screens", "/screens/")], updated=asof,
                              route="#rotation?" + rot_q(), seeds=FACE_SEEDS["perf"],
                              ctas='<div class="ctas"><a class="btn pri" href="/#rotation">Open the Markets table</a></div>')
    return out


# ───────────────────────── scanner tabs ─────────────────────────
SCANNERS = [  # slug, tab, file, title, what it answers, caveat (from the tab's own description), signal field, columns
    ("levels", "highlow", "highlow.json", "Stocks retesting 52-week and all-time highs and lows",
     "Retests of prior 100-day, 250-day and all-time highs and lows: the level was set at least 10 sessions ago and price is within one ATR of it today.",
     "The one scanner with a confirmed out-of-sample result: an all-time low tested from above has resolved −11.3 percentage points (an avoid filter). A low approached from below is a qualified candidate only; the other buckets are descriptive base rates.",
     "level_type", [("level_type", "Level"), ("approach", "Approach"), ("dist_atr", "Distance (ATR)"), ("strength", "Strength")]),
    ("pre-open-gaps", "gap", "gap.json", "Pre-open gaps: stocks gapping up and down today",
     "Every name that gapped away from its prior close, read by what the measurement says rather than by the size of the gap.",
     "The only measured-positive band is a gap down of 3–8% in a name above its 200-day average with strong 6-month relative strength (+1.14 pp of 10-session alpha over 8,642 cases) — a candidate, not a validated edge. Gap-ups fade the bigger they are.",
     "bucket", [("bucket", "Bucket"), ("gap", "Gap %"), ("gap_atr", "Gap (ATR)")]),
    ("moving-averages", "ma", "ma.json", "Stocks testing their moving averages (8, 21, 50, 100, 200-day)",
     "Every name against the full moving-average stack — EMA 8, EMA 21, EMA 50, SMA 100, SMA 200: above or below, streak, distance in ATRs.",
     "No measured edge: the cross and stack families failed the out-of-sample re-test. Kept as context for timing an entry decided elsewhere.",
     "side", [("ma", "Average"), ("side", "Side"), ("dist_atr", "Distance (ATR)")]),
    ("swing-setups", "swing", "swing.json", "Swing trade setups ranked across 22 markets",
     "Entry-readiness ranking for the full universe: relative strength, trend efficiency, pullback depth, volatility compression and volume accumulation per name.",
     "No measured edge: the score and its parts failed the out-of-sample re-test and the score is sign-unstable. Context, not a queue to trade down.",
     "setup", [("setup", "Setup"), ("score", "Score"), ("rs_6m", "RS 6M")]),
    ("candlestick-patterns", "candles", "candles.json", "Candlestick patterns completed in the last three sessions",
     "One- to three-bar candlestick patterns completed within the last three sessions, with their trend context.",
     "Context only: tested against matched controls, none of the 13 patterns beat the control once errors are clustered by date.",
     "pattern", [("pattern", "Pattern"), ("dir", "Direction"), ("days_ago", "Days ago")]),
    ("chart-patterns", "chartpat", "chartpat.json", "Chart patterns: flags, triangles, cups and double tops and bottoms",
     "Multi-week flag, triangle, cup and double patterns from ATR-zigzag pivots, forming or broken out within five sessions, with trigger, stop and target geometry.",
     "The structures are real, the direction call is not: none of the 9 patterns carried an edge against matched controls (181k instances).",
     "pattern", [("pattern", "Pattern"), ("status", "Status"), ("rr", "Reward/risk")]),
    ("volume-climax", "volume", "volume.json", "Record-volume days: highest volume of the quarter, year and ever",
     "Record-volume bars across the universe over the last 12 months — highest of the quarter, the year, or ever — with where they printed and whether they looked like accumulation or distribution.",
     "Never re-tested out of sample: untested is not the same as no edge, but it is not validated either. Treat as context.",
     "tier", [("tier", "Tier"), ("event_date", "Date"), ("rvol", "Rel. volume")]),
    ("options-scanner", "options", "options.json", "Options scanner: implied vs realised volatility and IV rank",
     "Per symbol from live option chains: implied against realised volatility, true IV rank, the variance risk premium, term structure, skew and the straddle edge.",
     "Strategy tags are rule-based starting points with no measured base rate — a way to sort the board, not calls.",
     "strategy", [("iv30", "IV 30d"), ("rv20", "RV 20d"), ("iv_rank", "IV rank")]),
    ("options-strategies", "optstrat", "options_strategies.json", "Options strategy board: 24 structures priced and ranked",
     "Every one of 24 named structures — verticals, straddles, strangles, butterflies, condors, calendars and more — priced off real listed strikes at each expiry, then ranked.",
     "Two probabilities ship: the model's risk-neutral probability (no edge by construction) and the empirical one; the difference between them is the point.",
     "structure", [("structure", "Structure"), ("expiry", "Expiry"), ("direction", "Direction")]),
    ("open-interest", "oi", "oi.json", "Biggest open-interest strikes: options call and put walls",
     "The single biggest open-interest strike per symbol, in two books: near (to 90 days, where pinning happens) and long (90–365 days, positioning).",
     "Descriptive: where option money sits, not a forecast.",
     "book", [("book", "Book"), ("oi_bias", "Bias"), ("max_pain", "Max pain")]),
    ("option-pricer", "models", "models.json", "Option pricer: what option prices imply against what stocks deliver",
     "What the option price implies against what the underlying has delivered, on six lenses that all read the same way: positive hurdle = the option charges more than the stock has delivered.",
     "A pricing lens, not a trade signal; the gate column says first whether the contract is tradeable at all.",
     "ol_vdict", [("ol_vdict", "Read"), ("ol_iv30", "IV 30d"), ("ol_iv_pctile", "IV pctile")]),
]


def _rows(web, fn):
    with open(os.path.join(web, fn), encoding="utf-8") as f:
        d = json.load(f)
    rows = d.get("rows") if isinstance(d, dict) else d
    cols = d.get("cols") if isinstance(d, dict) else None
    if rows and isinstance(rows[0], list) and cols:      # columnar files (ma.json, volume.json)
        rows = [dict(zip(cols, r)) for r in rows]
    return d, rows or []


def _cell(v):
    if isinstance(v, float):
        return f"{v:,.2f}"
    return esc(v if v is not None else "—")


def scanner_pages(D, pages, web, asof):
    import seo_pages as SP
    out, idx = {}, []
    for slug, tab, fn, title, what, caveat, sig, cols in SCANNERS:
        try:
            d, rows = _rows(web, fn)
        except Exception as e:
            print(f"seo_usecases: WARN scanner {tab}: {e}")
            continue
        a = (d.get("as_of") if isinstance(d, dict) else None) or asof
        counts = Counter(str(r.get(sig)) for r in rows if r.get(sig) not in (None, ""))
        facts = [f"{len(rows):,} rows on the board as of {K.fmt_date(a)}."]
        if counts:
            facts.append("By " + sig.replace("_", " ") + ": " + ", ".join(f"{esc(k.replace('_', ' '))} {n:,}" for k, n in counts.most_common(6)) + ".")
        facts.append(esc(caveat))
        trs = []
        for r in rows[:20]:
            c = D.by.get(r.get("symbol") or "")
            name = r.get("name") or (c["short"] if c else r.get("symbol"))
            lab = (f'<a href="{SP.url_co(c)}">{esc(name)}</a>' if c and c["sym"] in pages else esc(name)) + f' <span class="note">{esc(r.get("symbol") or "")}</span>'
            trs.append([lab] + [_cell(r.get(k)) for k, _ in cols])
        body = (f"<p>{esc(what)}</p>" + '<ul class="facts">' + "".join(f"<li>{x}</li>" for x in facts) + "</ul>"
                + (K.table(["Company"] + [esc(h) for _, h in cols], trs, caption="The first 20 rows of the board in its stored order; the cockpit sorts and filters them live.") if trs else ""))
        path = f"/scanners/{slug}/"
        out[path] = K.page(path=path, title=f"{title} | {K.BRAND}"[:90], desc=f"{what[:150]} {len(rows):,} rows, as of {K.fmt_date(a)}.",
                           h1=title, body=body, crumbs=[("Scanners", "/scanners/"), (title.split(":")[0], path)], updated=a,
                           route=f"#{tab}", ctas=f'<div class="ctas"><a class="btn pri" href="/#{tab}">Open this scanner in the cockpit</a></div>')
        idx.append((slug, title, len(rows)))
    out["/scanners/"] = K.page(path="/scanners/", title=f"Stock Scanners With Measured Base Rates | {K.BRAND}",
                               desc="Levels, pre-open gaps, moving averages, swing setups, candlestick and chart patterns, volume climaxes and options scanners — each with its measured record.",
                               h1="Stock scanners", crumbs=[("Scanners", "/scanners/")], updated=asof, route="#highlow",
                               body='<p>Every scanner states what its signals have actually done in out-of-sample tests — most say "no measured edge", and they say so.</p><ul class="cols">'
                                    + "".join(f'<li><a href="/scanners/{s}/">{esc(t)}</a> <span class="note">{n:,}</span></li>' for s, t, n in idx) + "</ul>",
                               ctas='<div class="ctas"><a class="btn pri" href="/#highlow">Open the scanners in the cockpit</a></div>')
    return out


def pages(D, company_pages):
    from seo_pages import WEB
    asof = D.as_of
    out = {}
    g, G = grid_load(str(WEB))
    if g:
        out.update(compare_pages(g, G, g.get("as_of") or asof))
    out.update(screen_pages(D, company_pages, asof))
    out.update(scanner_pages(D, company_pages, str(WEB), asof))
    return out
