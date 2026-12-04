#!/usr/bin/env python3
"""seo_etfs.py — the ETFs tab as crawlable pages (2026-12-04).

The ETFs tab (#etf, web/etf.js) is one JavaScript view, so search engines and answer-engine crawlers (which mostly run
no scripts) saw nothing of its 5,850 US-listed funds. This writes a small family of plain-HTML pages, every number read
from web/data/etf.json (the tab's own file):

  /etfs/                              hub: verdict, asset-class table, largest funds, links
  /etfs/largest/                      top 50 by assets under management
  /etfs/best-1-year-return/           top 50 unleveraged funds (AUM ≥ $100M) by 1-year total return
  /etfs/lowest-cost/                  top 50 funds with AUM ≥ $1B by expense ratio
  /etfs/highest-yield/                top 50 unleveraged funds (AUM ≥ $100M) by trailing yield
  /etfs/biggest-inflows/              top 50 by last month's net flows
  /etfs/leveraged-decay/              leveraged and inverse funds: fund return vs leverage × underlying, 1 year

Seven files only: each one displaces a low-priority company page under the 20,000-file cap (seo_pages budgets it,
"etfs" is in seo_pages.SEO_TOP and its files are counted with the SEO set).
Rules as the other families: factual and comparative only, no buy/sell wording, "n/a" when missing.
Called by seo_pages.build() as pages(D, company_pages) → {path: html}. Python 3.9-compatible.
CLI preview: python3 pipeline/seo_etfs.py <out_dir>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import seo_kit as K
from seo_kit import esc, fin

ROUTE = "#etf"
MAIN_AUM = 100e6
N = 50


def load(web: Path):
    d = json.loads((web / "etf.json").read_text(encoding="utf-8"))
    cols, dic = d["cols"], d.get("dict") or {}
    rows = []
    for r in d["rows"]:
        x = dict(zip(cols, r))
        for k in ("iss", "ac", "kind"):
            v = x.get(k)
            if isinstance(v, int) and k in dic and 0 <= v < len(dic[k]):
                x[k] = dic[k][v]
        rows.append(x)
    return d, rows


def pct(v, dp=1, sign=True):
    return K.fmt_pct(v * 100, dp, sign=sign) if fin(v) else "n/a"


def money(v):
    return K.fmt_scaled(v) if fin(v) else "n/a"


def tick(x):
    return f'<b>{esc(x["s"])}</b>'


def faq_block(faq):
    html = ('<h2 id="faq">Questions</h2><dl class="faq">'
            + "".join("<dt>%s</dt><dd>%s</dd>" % (esc(q), esc(a)) for q, a in faq) + "</dl>")
    ld = {"@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]}
    return html, ld


def cta(label="Open the ETFs tab in the cockpit"):
    return f'<div class="ctas"><a class="btn pri" href="/{ROUTE}">{esc(label)}</a></div>'


LISTS = [  # slug, title, h1, filter, sort key, descending, extra column (label, fn), blurb
    ("largest", "Largest ETFs by Assets", "The largest US-listed ETFs by assets under management",
     lambda x: fin(x.get("aum")), "aum", True, ("Flows 1M", lambda x: money(x.get("f1m"))),
     "The 50 biggest US-listed ETFs and ETNs ranked by assets under management (AUM), with cost and total return."),
    ("best-1-year-return", "Best Performing ETFs: 1-Year Total Return", "Best-performing ETFs over one year (total return)",
     lambda x: fin(x.get("r1y")) and (x.get("aum") or 0) >= MAIN_AUM and x.get("lev") == 1 and not x.get("single"),
     "r1y", True, ("TR 3Y", lambda x: pct(x.get("r3y"))),
     "Unleveraged US-listed ETFs with at least $100M in assets, ranked by 1-year total return with dividends reinvested. "
     "Past returns describe what happened; they do not forecast."),
    ("lowest-cost", "Lowest-Cost ETFs by Expense Ratio", "The cheapest large ETFs by expense ratio",
     lambda x: fin(x.get("er")) and (x.get("aum") or 0) >= 1e9, "er", False, ("Yield", lambda x: pct(x.get("yld"), 2, False)),
     "US-listed ETFs with at least $1B in assets, ranked by yearly fee. 0.03% means $3 a year per $10,000 invested."),
    ("highest-yield", "Highest-Yield ETFs (Trailing 12 Months)", "The highest-yielding ETFs over the last 12 months",
     lambda x: fin(x.get("yld")) and (x.get("aum") or 0) >= MAIN_AUM and x.get("lev") == 1 and not x.get("single"),
     "yld", True, ("TR 1Y", lambda x: pct(x.get("r1y"))),
     "Unleveraged ETFs with at least $100M in assets ranked by dividends paid over the last year divided by price. "
     "Very high yields often come from option-income strategies that return capital; compare yield with total return."),
    ("biggest-inflows", "ETFs With the Biggest Inflows Last Month", "ETFs with the biggest net inflows last month",
     lambda x: fin(x.get("f1m")), "f1m", True, ("Flows 1Y", lambda x: money(x.get("f1y"))),
     "Net new money (creations minus redemptions) into US-listed ETFs over the last month."),
]


def row_cells(x, extra):
    return [tick(x), esc(x.get("n") or ""), esc(x.get("iss") or ""), esc(x.get("ac") or ""), money(x.get("aum")),
            pct(x.get("er"), 2, False), pct(x.get("r1y")), extra[1](x)]


def pages(D=None, company_pages=None, web: Path = None):
    if web is None:
        from seo_pages import WEB as web
    d, rows = load(Path(web))
    asof = d.get("as_of")
    summ = d.get("summary") or {}
    main = [x for x in rows if (x.get("aum") or 0) >= MAIN_AUM]
    out, links = {}, []
    head = ["Ticker", "Fund", "Issuer", "Asset class", "AUM", "Expense ratio", "TR 1Y"]

    for slug, title, h1, flt, key, desc_, extra, blurb in LISTS:
        top = sorted([x for x in rows if flt(x)], key=lambda x: x[key], reverse=desc_)[:N]
        if not top:
            continue
        path = f"/etfs/{slug}/"
        first = top[0]
        fact = (f"{len(top)} funds listed. First: {first['s']} ({first.get('n')}) at "
                + (money(first[key]) if key in ("aum", "f1m") else pct(first[key], 2, key not in ("er", "yld")))
                + f". Data as of {K.fmt_date(asof)}.")
        faq = [(f"Which ETF ranks first for {h1.lower().split(' by ')[0].replace('the ', '')}?",
                f"{first['s']} ({first.get('n')}), as of {K.fmt_date(asof)}. The full list of {len(top)} is on this page and updates daily."),
               ("Where does the data come from?",
                "TradingView fund data for every US-listed ETF and ETN, rebuilt each trading day by the Trading Cockpit. "
                "Total return includes reinvested dividends.")]
        fh, fld = faq_block(faq)
        body = (f"<p>{esc(blurb)}</p><ul class=\"facts\"><li>{esc(fact)}</li></ul>"
                + K.table(head + [esc(extra[0])], [row_cells(x, extra) for x in top], left_cols=3,
                          caption=f"A ranked list, not a recommendation. Data as of {K.fmt_date(asof)}.")
                + fh)
        out[path] = K.page(path=path, title=f"{title} | {K.BRAND}"[:90], desc=(blurb[:200] + f" As of {K.fmt_date(asof)}.")[:300],
                           h1=h1, body=body, crumbs=[("ETFs", "/etfs/"), (title.split(":")[0], path)], updated=asof,
                           ld=[fld], route=ROUTE, ctas=cta("Sort and filter all funds in the cockpit"))
        links.append((path, title, len(top)))

    lev = [x for x in rows if x.get("lev") not in (1, None) and fin(x.get("dec1y")) and (x.get("aum") or 0) >= 50e6]
    lev.sort(key=lambda x: x["dec1y"])
    if lev:
        path = "/etfs/leveraged-decay/"
        trs = [[tick(x), esc(x.get("n") or ""), esc(x.get("un") or x.get("uk") or ""), K.fmt_x(x.get("lev"), 0) if fin(x.get("lev")) else "n/a",
                pct(x.get("r1y")), pct(x.get("ur1y")), f"<b>{pct(x.get('dec1y'))}</b>", money(x.get("aum"))] for x in lev[:N]]
        worst = lev[0]
        blurb = ("Leveraged and inverse ETFs reset every day, so over a year they rarely deliver leverage × the underlying's return. "
                 "Decay = fund return minus leverage × underlying return over one year; negative means returns lost to daily resetting "
                 "and fees. Funds with at least $50M in assets, worst decay first.")
        faq = [("What is leveraged ETF decay?",
                "A 2x or 3x fund targets a multiple of one day's move. Compounding those daily moves in a choppy market loses money "
                "relative to the multiple of the longer-run return; this page measures that gap over one year."),
               ("Which leveraged ETF lost the most to decay over the last year?",
                f"{worst['s']} ({worst.get('n')}): {pct(worst['dec1y'])} versus leverage × its underlying, as of {K.fmt_date(asof)}.")]
        fh, fld = faq_block(faq)
        body = (f"<p>{esc(blurb)}</p>"
                + K.table(["Ticker", "Fund", "Underlying", "Leverage", "Fund TR 1Y", "Underlying TR 1Y", "Decay 1Y", "AUM"], trs, left_cols=3,
                          caption=f"{len(lev)} leveraged or inverse funds measured; the 50 with the most decay shown. Data as of {K.fmt_date(asof)}.")
                + fh)
        out[path] = K.page(path=path, title=f"Leveraged ETF Decay: Fund vs Leverage × Underlying | {K.BRAND}"[:90],
                           desc=f"How much {len(lev)} leveraged and inverse ETFs lost to daily resetting over one year, fund by fund. As of {K.fmt_date(asof)}.",
                           h1="Leveraged and inverse ETF decay over one year", body=body,
                           crumbs=[("ETFs", "/etfs/"), ("Leveraged decay", path)], updated=asof, ld=[fld], route=ROUTE,
                           ctas=cta("Explore leveraged funds in the cockpit"))
        links.append((path, "Leveraged ETF decay", len(lev)))

    # hub
    by_ac = {}
    for x in main:
        by_ac.setdefault(x.get("ac") or "Other", []).append(x)
    ac_rows = []
    for ac, xs in sorted(by_ac.items(), key=lambda kv: -sum(x.get("aum") or 0 for x in kv[1])):
        r1 = [x["r1y"] for x in xs if fin(x.get("r1y"))]
        ac_rows.append([esc(ac), f"{len(xs):,}", money(sum(x.get("aum") or 0 for x in xs)), pct(K.median(r1)) if r1 else "n/a"])
    largest = sorted([x for x in rows if fin(x.get("aum"))], key=lambda x: -x["aum"])[:10]
    def kfmt(s):
        v, u = s.get("v"), s.get("unit")
        if not fin(v):
            return "n/a"
        return money(v) if u == "$" else pct(v, 1, False) if u == "%" else f"{v:,.0f}"
    six = "".join(f"<li>{esc(s.get('label'))}: <b>{kfmt(s)}</b></li>" for s in (summ.get("six") or [])[:6]
                  if not isinstance(s.get("v"), (dict, list)))
    faq = [("How many ETFs does the Trading Cockpit cover?",
            f"{len(rows):,} US-listed ETFs and ETNs, {len(main):,} of them with at least $100M in assets, as of {K.fmt_date(asof)}."),
           ("What can I compare?",
            "Total and price return from 1 day to 15 years, cost, yield, assets, flows, volatility, drawdowns, beta, holdings concentration, "
            "and for leveraged funds the decay against the underlying."),
           ("Is it free?", "Yes. The cockpit and these pages are free to use, with no sign-up.")]
    fh, fld = faq_block(faq)
    body = ((f"<p>{esc(summ.get('verdict'))}</p>" if summ.get("verdict") else "")
            + (f'<ul class="facts">{six}</ul>' if six else "")
            + "<h2>ETF lists</h2><ul class=\"cols\">"
            + "".join(f'<li><a href="{p}">{esc(t)}</a> <span class="note">{n:,}</span></li>' for p, t, n in links) + "</ul>"
            + "<h2>By asset class</h2>" + K.table(["Asset class", "Funds (AUM ≥ $100M)", "Assets", "Median TR 1Y"], ac_rows,
                                                   caption=f"Data as of {K.fmt_date(asof)}.")
            + "<h2>Largest funds</h2>" + K.table(head + ["Flows 1M"], [row_cells(x, LISTS[0][6]) for x in largest], left_cols=3)
            + fh)
    out["/etfs/"] = K.page(path="/etfs/", title=f"ETF Screener: {len(rows):,} US ETFs Compared | {K.BRAND}"[:90],
                           desc=(f"Compare {len(rows):,} US-listed ETFs and ETNs on total return, cost, yield, flows, risk and leveraged decay. "
                                 f"Free, updated daily. As of {K.fmt_date(asof)}.")[:300],
                           h1="US ETFs compared", body=body, crumbs=[("ETFs", "/etfs/")], updated=asof, ld=[fld], route=ROUTE,
                           ctas=cta())
    return out


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parent))
    root = Path(__file__).resolve().parent.parent
    res = pages(web=root / "web" / "data")
    od = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    for p, html in res.items():
        print(f"{p:<34} {len(html):>7} bytes")
        if od:
            f = od / p.lstrip("/") / "index.html"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(html, encoding="utf-8")
