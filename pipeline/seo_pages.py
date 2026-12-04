#!/usr/bin/env python3
"""seo_pages.py — crawlable pages for search engines and answer engines (2026-10-20).

The cockpit is one JavaScript page whose tabs are #hash routes, so to a search engine every company, market and
backlog is the same URL, and answer-engine crawlers (which do not run JavaScript) see nothing. This writes plain
HTML pages from the same nightly data — no scripts, fast, one URL per question people actually ask:

  /stock/<slug>/            competitor analysis per company: key facts, business, named competitors, the app's
                            default peer set with a verdict vs the peer median, the Charts view's three default
                            scatters as static SVG, 6-month relative performance, financial history, backlog and
                            bonds summaries, FAQ. Deep links into the live views (#company=SYM&sec=…).
  /stock/<slug>/backlog/    every company with SEC backlog (RPO) data: size, growth, coverage, conversion,
                            disclosed counterparties, history chart and table, group peers.
  /stock/<slug>/ai-compute/ the AI compute economics names (compute.json `covered`) + /research/ai-compute-economics/:
                            pipeline/seo_compute.py (2026-11-24), a family like the ones below; company pages link it.
  /research/<sector>/       one report page per sector landscape (landscapes.json), and a "Where it fits" block on the covered
                            companies' own pages, which get no page of their own: pipeline/seo_landscape.py (2026-11-30).
  /markets/…, /sectors/…    market and sector hubs: the crawl path to every company page.
  llms.txt                  the answer-engine index of the site.

Rules (see SEO_PAGES_STATE.md): no fair value / upside / consensus; factual comparisons, never buy/sell wording;
Cloudflare Pages' 20,000-file cap is budgeted (SOFT_CAP) and re-checked at publish; output seo_site/ is gitignored.

Usage:
  python3 pipeline/seo_pages.py build [--force] [--only CRWV,NVDA] [--out DIR]
  python3 pipeline/seo_pages.py publish web_public      # build_public.sh step 6b: refresh if due, copy into the build
  python3 pipeline/seo_pages.py status
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import math
import os
import re
import shutil
import sys
import time
from collections import defaultdict
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import seo_kit as K  # noqa: E402
import adr_home  # noqa: E402
import seo_usecases as U  # noqa: E402
from seo_kit import esc, fin  # noqa: E402

WEB = ROOT / "web" / "data"
SEO_DIR = ROOT / "seo_site"
STATE = ROOT / "state" / "seo"
MANIFEST = STATE / "manifest.json"
CHANGED = STATE / "changed_urls.txt"
SWITCH = ROOT / ".seo-index"
SOFT_CAP = 19000          # Cloudflare Pages free plan hard limit is 20,000 files per deployment
REFRESH_DAYS = 6          # weekly refresh; pages carry their "as of" date
SEO_TOP = ("stock", "markets", "sectors", "assets", "sitemaps", "research", "ipos", "screens", "scanners", "macro", "etfs")   # dirs this module owns
LIST_CAP = 400            # rows per sector-in-market list (China industrials alone runs to ~900)
EXTRA_RESERVE = 300       # files reserved for the use-case families (seo_extra research+IPO, seo_usecases, seo_macro)

MARKET_DISPLAY = {"UK": "United Kingdom", "Korea": "South Korea"}
SECTORS = ["Information Technology", "Communication Services", "Consumer Discretionary", "Consumer Staples",
           "Health Care", "Financials", "Industrials", "Materials", "Energy", "Utilities", "Real Estate"]
SEC_NORM = {
    "Capital Goods": "Industrials", "Construction & Infra": "Industrials", "Commercial Services": "Industrials",
    "Transport & Logistics": "Industrials", "Chemicals": "Materials", "Metal & Mining": "Materials",
    "Pharma & Healthcare": "Health Care", "Consumer & Retail": "Consumer Discretionary", "Auto & Ancillaries": "Consumer Discretionary",
    "FMCG": "Consumer Staples", "IT": "Information Technology", "Realty": "Real Estate", "Power & Utilities": "Utilities",
    "Oil & Gas": "Energy", "Telecom": "Communication Services", "Media": "Communication Services",
}
MARKET_OF = {"US": "United States"}         # dup_lines names the MARKET whose line was kept
BOOK_ROUTES = {"bank", "insurer", "lender"}
RHO_MIN = 0.15
RIV_MAX, RIV_TARGET = 20, 6          # as build_company_packs.py and company.js (CV_RIV_MAX, CV_RIV_TARGET)
CUT_LABEL = {
    "riv": "Competitors: named rivals, strongest link first, at any size",
    "comp": "Competitors: companies whose shares move most closely with it, nudged towards its own sector and industry",
    "ind": "Industry: the same industry and sector in any market, nearest in size",
    "indm": "Industry in the same market, nearest in size",
    "secm": "Sector in the same market, nearest in size",
    "route": "Same business model, nearest in size",
}


# ════════════════════════════════ data ════════════════════════════════
def jload(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def mkt_display(region):
    return MARKET_DISPLAY.get(region, region or "United States")


def mkt_slug(region):
    return K.slugify(mkt_display(region))


def sec_norm(s):
    return SEC_NORM.get(s, s) if s else None


def sym_slug(sym):
    return K.slugify(sym.replace(".", "-"))


_UP = {"AG", "SA", "PLC", "NV", "SE", "ASA", "AB", "SPA", "BHD", "TBK", "LP", "LLC", "ETF", "ADR", "REIT", "II", "III", "IV",
       "UK", "US", "USA", "HK", "AI", "IT", "PT", "NZ", "SGX", "DBS", "OCBC", "UOB", "ST", "CK", "BYD", "LG", "SK", "KB", "TSMC"}


def clean_name(n):
    n = (n or "").strip()
    letters = [c for c in n if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.9 and len(n) > 4:
        n = " ".join(w if w.upper() in _UP else w.capitalize() for w in n.split())
    return n


_SUFFIX = re.compile(r"(,?\s+(inc\.?|incorporated|corp\.?|corporation|co\.?,?\s*ltd\.?|ltd\.?|limited|plc|ag|s\.?a\.?|n\.?v\.?|se|"
                     r"holdings?|group|company|co\.?|the|class [a-z]|cl [a-z]|ordinary shares|shs|asa|ab|oyj|spa|s\.p\.a\.|bhd|tbk))+\.?$", re.I)


def short_name(n):
    s = _SUFFIX.sub("", n).strip(" ,.")
    return s if len(s) >= 3 else n


def name_key(n):
    k = (n or "").lower()
    k = re.sub(r"\b(class|series|cl)\s+[a-z0-9]+\b", " ", k)
    k = re.sub(r"\b(pfd|pref|preference|preferred|ordinary|common|shares?|stock|adrs?|ads)\b", " ", k)
    k = re.sub(r"\b(inc|incorporated|corp|corporation|co|ltd|limited|plc|ag|sa|nv|se|the|holdings?|group|company|companies)\b", " ", k)
    k = re.sub(r"[^a-z0-9]+", "", k)
    return k if len(k) >= 4 else None


class Data:
    def __init__(self):
        t0 = time.time()
        rot = jload(WEB / "rotation.json")
        self.as_of = rot["as_of"]
        self.regions = rot.get("regions") or {}
        self.F = jload(WEB / "fundamentals_face.json")["rows"]
        self.V = jload(WEB / "valuation_face.json")["rows"]
        self.M = jload(WEB / "valuation_models.json")["rows"]
        self.B = jload(WEB / "bonds_by_symbol.json")["rows"]
        self.CB = jload(WEB / "company_bonds.json").get("rows") or {}     # the app's bond count (n_all) lives here
        prof = jload(WEB / "company_profiles.json")
        self.P = prof["rows"]
        self.BLD = jload(WEB / "backlog.json")
        self.BL = self.BLD["rows"]
        self.BL_alias = self.BLD.get("alias") or {}
        self.dup = jload(WEB / "dup_lines.json").get("symbols") or {}
        idx = jload(WEB / "cv" / "index.json")
        self.dates = idx["dates"]
        self.fx = idx.get("fx") or {}
        self.closes, self.rho = {}, {}
        for p in glob.glob(str(WEB / "cv" / "b" / "*.json")):
            b = jload(p)
            self.closes.update(b.get("closes") or {})
            for s, lst in (b.get("rho") or {}).items():
                self.rho[s] = {o: r for o, r in lst}
        # The app's peer rule (company.js cvPickPeers, 2026-10-28: named rivals first), for the companies a sector landscape
        # covers (2026-11-30). Their rivals and co-movement are in cv/x/, where rho moved from cv/b/ on 2026-10-27. Other
        # companies still have no rho here, so they keep their current set until all pages are changed and tested together.
        self.riv = {}
        try:
            cover = set(jload(WEB / "landscapes.json")["by"])
            for p in glob.glob(str(WEB / "cv" / "x" / "*.json")):
                x = jload(p)
                for s in cover.intersection(x.get("syms") or []):
                    self.riv[s] = [o for o, _ in (x.get("riv") or {}).get(s) or []]
                    self.rho[s] = dict((x.get("rho") or {}).get(s) or [])
        except Exception as e:                                       # noqa: BLE001 (never fatal: the old set stays)
            print(f"seo_pages: WARN named rivals not loaded ({type(e).__name__}: {e})")
        self.FIN = {}
        for p in glob.glob(str(WEB / "fin" / "*.json")):
            if os.path.basename(p).startswith("_"):
                continue
            self.FIN.update(jload(p))
        self.rows = []
        for r in rot["rows"]:
            s = r["symbol"]
            m = self.M.get(s) or {}
            name = clean_name(r.get("name") or s)
            co = {
                "sym": s, "name": name, "short": short_name(name), "region": r.get("region") or "United States",
                "sector": r.get("sector"), "sec": sec_norm(r.get("sector")), "mcap": r.get("mcap"),
                "ind": m.get("industry"), "route": m.get("route"), "lens": m.get("lens_auto"),
                "rot": r, "f": self.F.get(s) or {}, "v": self.V.get(s) or {}, "m": m,
                "bd": self.B.get(s), "cb": self.CB.get(s), "prof": self.P.get(s), "fin": self.FIN.get(s),
                "bl": self.BL.get(s) or self.BL.get(self.BL_alias.get(s, "")),
                "dup": s in self.dup, "nk": name_key(name), "slug": sym_slug(s),
            }
            co["ccy"] = (self.fx.get(co["region"]) or {}).get("ccy") or "USD"
            co["book"] = co["route"] in BOOK_ROUTES or co["lens"] == "B"
            self.rows.append(co)
        self.by = {c["sym"]: c for c in self.rows}
        # unique slugs
        seen = {}
        for c in sorted(self.rows, key=lambda c: -(c["mcap"] or 0)):
            if c["slug"] in seen:
                c["slug"] = c["slug"] + "-" + mkt_slug(c["region"])
            seen[c["slug"]] = c["sym"]
        # peer-matching indexes
        self.g_ind, self.g_secm, self.g_route = defaultdict(list), defaultdict(list), defaultdict(list)
        for c in self.rows:
            if c["dup"] or not c["name"]:
                continue
            if c["ind"] and c["sec"]:
                self.g_ind[(c["sec"], c["ind"])].append(c)
            if c["sec"]:
                self.g_secm[(c["sec"], c["region"])].append(c)
            if c["route"]:
                self.g_route[c["route"]].append(c)
        self.rank_in_mkt = {}
        by_mkt = defaultdict(list)
        for c in self.rows:
            if not c["dup"] and fin(c["mcap"]):
                by_mkt[c["region"]].append(c)
        self.mkt_n = {}
        for mk, lst in by_mkt.items():
            lst.sort(key=lambda c: -c["mcap"])
            self.mkt_n[mk] = len(lst)
            for i, c in enumerate(lst):
                self.rank_in_mkt[c["sym"]] = i + 1
        self.kept_of = self._dup_targets()
        print(f"seo_pages: data loaded in {time.time() - t0:.1f}s · {len(self.rows):,} listings · "
              f"{sum(not c['dup'] for c in self.rows):,} primary · as of {self.as_of}")

    def _dup_targets(self):
        """dup line -> kept primary listing of the SAME company: the reviewed ADR list, else adr_home's name rule with
        the same cap within 2%. Same industry used to be enough, and the 301s sent KEPCO to Korea Zinc, Deutsche Bank
        to Deutsche Börse and Canadian Natural to CIBC (2026-11-30)."""
        reviewed = adr_home.load()
        reviewed.update({h: u for u, h in reviewed.items()})     # a home line can be the duplicate too (KEEL.TO → KEEL)
        by_reg = defaultdict(list)
        for c in self.rows:
            if not c["dup"] and fin(c["mcap"]):
                by_reg[c["region"]].append(c)
        out = {}
        for c in self.rows:
            if not c["dup"] or not fin(c["mcap"]):
                continue
            kept = reviewed.get(c["sym"])
            if kept:                                   # reviewed: that home line or nothing, never a guess
                if kept in self.by and not self.by[kept]["dup"]:
                    out[c["sym"]] = kept
                continue
            reg = MARKET_OF.get(self.dup[c["sym"]], self.dup[c["sym"]])
            best = None
            for r in by_reg.get(reg, []):
                dev = abs(r["mcap"] / c["mcap"] - 1)
                if dev <= 0.02 and (best is None or dev < best[0]) and adr_home.same_company(c["name"], r["name"]):
                    best = (dev, r["sym"])
            if best:
                out[c["sym"]] = best[1]
        return out


# ═══════════════════════════ peers (port of company.js cvPickPeers) ═══════════════════════════
def pick_peers(D, S):
    capS = S["mcap"] if fin(S["mcap"]) and S["mcap"] > 0 else None
    kS = S["nk"]
    same = {d for d, k in D.kept_of.items() if k == S["sym"]}

    def ok(r):
        return (r["sym"] != S["sym"] and r["sym"] not in same and not r["dup"] and r["name"]
                and not (kS and r["nk"] == kS))

    def band(r, f):
        return capS is not None and fin(r["mcap"]) and r["mcap"] > 0 and capS / f <= r["mcap"] <= capS * f

    def dist(r):
        return abs(math.log(r["mcap"] / capS)) if capS and fin(r["mcap"]) and r["mcap"] > 0 else float("inf")

    def dedupe(rows):
        seen, out = set(), []
        for r in rows:
            k = r["nk"]
            if k and k in seen:
                continue
            if k:
                seen.add(k)
            out.append(r)
        return out

    rho = D.rho.get(S["sym"])
    by = {}
    for c in ("comp", "co"):
        if not rho:
            by[c] = {"all": [], "band": []}
            continue
        scored = []
        for sym, p in rho.items():
            r = D.by.get(sym)
            if r is None or p is None or p < RHO_MIN or not ok(r):
                continue
            sc = p
            if c == "comp":
                ss = bool(S["sec"]) and r["sec"] == S["sec"]
                if ss:
                    sc += 0.05
                if ss and S["ind"] and r["ind"] == S["ind"]:
                    sc += 0.15
            scored.append((sc, r))
        scored.sort(key=lambda x: -x[0])
        top = lambda arr: dedupe([x[1] for x in arr])[:20]
        allr = top(scored)
        b10 = top([x for x in scored if band(x[1], 10)])
        bnd = b10 if len(b10) >= 5 else top([x for x in scored if band(x[1], 30)])
        by[c] = {"all": allr, "band": bnd}
    ind = [r for r in D.g_ind.get((S["sec"], S["ind"]), []) if ok(r)] if S["ind"] and S["sec"] else []
    by["ind"] = {"all": ind, "band": [r for r in ind if band(r, 4)]}
    indm = [r for r in ind if r["region"] == S["region"]]
    by["indm"] = {"all": indm, "band": [r for r in indm if band(r, 4)]}
    secm = [r for r in D.g_secm.get((S["sec"], S["region"]), []) if ok(r)] if S["sec"] else []
    by["secm"] = {"all": secm, "band": [r for r in secm if band(r, 4)]}
    route = [r for r in D.g_route.get(S["route"], []) if ok(r)] if S["route"] else []
    by["route"] = {"all": route, "band": [r for r in route if band(r, 4)]}

    def med_rho(rows):
        v = [rho.get(r["sym"]) for r in rows] if rho else []
        v = [x for x in v if fin(x)]
        return K.median(v) if len(v) >= 3 else None

    nearest = lambda arr: sorted(arr, key=dist)[:20]
    label_set = nearest(by["indm"]["band"] if len(by["indm"]["band"]) >= 5 else by["indm"]["all"])
    label_rho = med_rho(label_set) if rho and sum(1 for r in label_set if fin(rho.get(r["sym"]))) >= 5 else None
    comp_rows = by["comp"]["band"] if len(by["comp"]["band"]) >= 5 else by["comp"]["all"]
    comp_rho = med_rho(comp_rows) if len(comp_rows) >= 5 else None
    comp_ok = comp_rho is not None and comp_rho >= 0.30
    comp_same = (sum(1 for r in comp_rows if r["sec"] == S["sec"]) / len(comp_rows)) if comp_rows else 0
    rejected = comp_ok and label_rho is not None and label_rho < 0.25
    if rejected and comp_same >= 0.3:
        want = "comp"
    elif len(by["ind"]["all"]) >= 5:
        want = "ind"
    else:
        want = "comp" if comp_ok else "ind"
    seq = [want] + [c for c in ("comp", "ind", "indm", "secm", "route") if c != want]
    pick = None
    for c in seq:
        if capS and len(by[c]["band"]) >= 5:
            pick = (c, by[c]["band"])
            break
        if len(by[c]["all"]) >= 5:
            pick = (c, by[c]["all"])
            break
    if not pick:
        c = max(seq, key=lambda x: len(by[x]["all"]))
        pick = (c, by[c]["all"])
    cut, rows = pick
    if cut not in ("comp", "co"):
        rows = dedupe(sorted(rows, key=dist))[:20]
    why = ""
    if cut == "comp" and label_rho is not None and comp_rho is not None:
        why = (f"Its industry label ({S['ind'] or 'unlabelled'}) barely trades with it: home-market industry peers move with it at a "
               f"median correlation of {label_rho:.2f}, against {comp_rho:.2f} for these competitors.")
    elif cut == "ind" and label_rho is not None and label_rho >= 0.25:
        why = f"The industry label holds: its home-market industry peers move with it at a median correlation of {label_rho:.2f}."
    # named rivals lead, and the set above only fills the places left up to RIV_TARGET (company.js cvPickPeers)
    named = [D.by[s] for s in getattr(D, "riv", {}).get(S["sym"]) or [] if s in D.by]
    riv = dedupe([r for r in named if ok(r)])[:RIV_MAX]
    if riv:
        both = dedupe(riv + [r for r in rows if all(r is not x for x in riv)])
        rows2 = both[:max(len(riv), RIV_TARGET)]
        more = len(rows2) - len(riv)
        why = "Its named rivals, at any size: they are named in its profile, name it in theirs, or share its rivals."
        if more:
            label = CUT_LABEL[cut]
            why += (f" {'The last one is' if more == 1 else f'The last {more} are'} from the next set, to make {len(rows2)}: "
                    f"{label[:1].lower() + label[1:]}.")
        cut, rows = "riv", rows2
    return {"cut": cut, "rows": rows, "why": why, "rho": rho or {}}


# ═══════════════════════════════ metrics ═══════════════════════════════
def mval(c, key):
    r, f, v, m, bd = c["rot"], c["f"], c["v"], c["m"], c["bd"] or {}
    if key in ("r_1w", "r_1m", "r_3m", "r_6m", "r_1y", "ytd", "from_52w_high", "mom_score", "si_pct", "beta_1y"):
        x = r.get(key)
    elif key in ("fwd_pe", "pe", "ev_s", "pb", "ps"):
        x = f.get(key)
        x = x if fin(x) and x > 0 else None
    elif key in ("rev_g", "op_margin", "gross_margin", "fcf_margin", "roe", "nd_ebitda", "div_yield", "fcf_yield", "de"):
        x = f.get(key)
    elif key in ("req_cagr", "hurdle", "roic_spread", "implied_x"):
        x = v.get(key)
    elif key == "ev_ebitda_now":
        x = v.get(key)
        x = x if fin(x) and x > 0 else None
    elif key == "_del":
        x = (v["req_cagr"] - v["hurdle"]) if fin(v.get("req_cagr")) and fin(v.get("hurdle")) else None
    elif key in ("roe_impl", "roe_act"):
        x = m.get(key)
    elif key == "spread":
        x = bd.get("gs_w")
    else:
        x = None
    return x if fin(x) else None


METRICS = {   # key: (label, formatter, direction for "rank 1 = …", higher-is word, lower-is word)
    "r_1m": ("1-month return", K.fmt_pct, 1), "r_3m": ("3-month return", K.fmt_pct, 1),
    "r_6m": ("6-month return", K.fmt_pct, 1), "r_1y": ("1-year return", K.fmt_pct, 1),
    "from_52w_high": ("Distance from 52-week high", K.fmt_pct, 1),
    "rev_g": ("Revenue growth (TTM)", K.fmt_pct, 1), "op_margin": ("Operating margin", lambda v: K.fmt_pct(v, sign=False), 1),
    "gross_margin": ("Gross margin", lambda v: K.fmt_pct(v, sign=False), 1),
    "roe": ("Return on equity", lambda v: K.fmt_pct(v, sign=False), 1),
    "fwd_pe": ("Forward P/E", K.fmt_x, -1), "pe": ("Trailing P/E", K.fmt_x, -1), "ev_s": ("EV / Sales", K.fmt_x, -1),
    "pb": ("Price / book", lambda v: K.fmt_x(v, 2), -1),
    "req_cagr": ("Growth the price implies (Req g, 7 yrs)", lambda v: K.fmt_pct(v, sign=False), -1),
    "_del": ("Growth delivered (Del g)", K.fmt_pct, 1),
    "hurdle": ("Hurdle (Req g minus delivered)", K.fmt_pp, -1),
    "roic_spread": ("ROIC minus cost of capital", K.fmt_pp, 1),
    "ev_ebitda_now": ("EV / EBITDA", K.fmt_x, -1), "nd_ebitda": ("Net debt / EBITDA", K.fmt_x, -1),
    "roe_impl": ("ROE the price implies", lambda v: K.fmt_pct(v, sign=False), -1),
    "roe_act": ("ROE delivered", lambda v: K.fmt_pct(v, sign=False), 1),
    "spread": ("Bond spread", K.fmt_bp, -1),
}


def verdict_keys(S):
    if S["book"]:
        return ["r_1m", "r_6m", "roe", "pb", "pe", "roe_impl", "roe_act", "nd_ebitda", "spread"]
    pe = "fwd_pe" if mval(S, "fwd_pe") is not None else "ev_s"
    return ["r_1m", "r_6m", "from_52w_high", "rev_g", "op_margin", pe, "req_cagr", "_del", "hurdle", "roic_spread",
            "ev_ebitda_now", "nd_ebitda", "spread"]


def rank_of(S, peers, key):
    """1 = highest for direction +1 metrics, 1 = lowest for direction −1. Returns (rank, n, median of peers)."""
    sv = mval(S, key)
    pv = [mval(p, key) for p in peers]
    pv = [x for x in pv if x is not None]
    med = K.median(pv) if len(pv) >= 3 else None
    if sv is None or len(pv) < 3:
        return None, len(pv) + (1 if sv is not None else 0), med
    d = METRICS[key][2]
    better = sum(1 for x in pv if (x > sv if d > 0 else x < sv))
    return better + 1, len(pv) + 1, med


RANK_WORDS = {   # (word at rank 1, word at rank n) — rank 1 is the "better" end in METRICS' direction
    "fwd_pe": ("cheapest", "most expensive"), "pe": ("cheapest", "most expensive"), "ev_s": ("cheapest", "most expensive"),
    "pb": ("cheapest", "most expensive"), "ev_ebitda_now": ("cheapest", "most expensive"),
    "req_cagr": ("least demanding", "most demanding"), "hurdle": ("least demanding", "most demanding"),
    "roe_impl": ("least demanding", "most demanding"), "nd_ebitda": ("least indebted", "most indebted"),
    "spread": ("tightest", "widest"),
}


def rank_words(key, rank, n):
    """Name the nearer extreme: '2nd most expensive of 21' reads better than '20th cheapest of 21'."""
    if rank is None:
        return ""
    d = METRICS[key][2]
    top, bottom = RANK_WORDS.get(key, ("highest", "lowest") if d > 0 else ("lowest", "highest"))
    if rank <= (n + 1) / 2:
        w, k = top, rank
    else:
        w, k = bottom, n - rank + 1
    return f"{w if k == 1 else K.ordinal(k) + ' ' + w} of {n}"


def a_an(word):
    """'an India company', 'a United States company', 'an Energy company'."""
    w = (word or "").strip()
    return "an" if w[:1].upper() in "AEIOU" and not w.lower().startswith(("uni", "use", "eu", "one")) else "a"


def moved(v, dp=1, up="rose", down="fell", flat="was unchanged"):
    """Sign-aware verb: 'rose 5.3%' / 'fell 5.3%' instead of 'grew -5.3%'."""
    if not fin(v):
        return "n/a"
    if abs(v) < 0.05:
        return flat
    return f"{up if v > 0 else down} {abs(v):,.{dp}f}%"


# ═══════════════════════════════ helpers ═══════════════════════════════
def url_co(c):
    return f"/stock/{c['slug']}/"


def link_co(c, pages, label=None):
    lab = esc(label or c["short"])
    return f'<a href="{url_co(c)}">{lab}</a>' if c["sym"] in pages else lab


def app_link(c, sec=None):
    from urllib.parse import quote
    return "/#company=" + quote(c["sym"], safe="") + (f"&sec={sec}" if sec else "")


def disp_sym(c):
    return c["sym"]


def mkt_url(region, sector=None):
    u = f"/markets/{mkt_slug(region)}/"
    return u + (f"{K.slugify(sector)}/" if sector else "")


def fmt_metric(key, v):
    return METRICS[key][1](v) if v is not None else "n/a"


def fin_series(c):
    """Annual statement rows from the fin shard: [(label, {rev, gp, ebitda, ni, fcf, capex, debt})], newest first, + TTM."""
    f = c["fin"]
    if not f or not f.get("y") or not f.get("yl"):
        return None, None
    y, yl = f["y"], f["yl"]
    out = []
    for i, yr in enumerate(yl[:4]):
        row = {k: (y.get(k) or [None] * 9)[i] if i < len(y.get(k) or []) else None for k in ("rev", "gp", "ebitda", "ni", "fcf", "capex", "debt")}
        out.append((f"FY{yr}", row))
    t = f.get("t") or {}
    ttm = {k: (t.get(k) or [None])[0] for k in ("rev", "gp", "ebitda", "ni", "fcf", "capex")}
    ttm["debt"] = (f.get("q") or {}).get("debt", [None])[0] if (f.get("q") or {}).get("debt") else None
    return out, ttm


# ═══════════════════════════════ company page ═══════════════════════════════
def compute_bits(S):
    """(button, card) linking a covered company's /stock/<slug>/ai-compute/ page (pipeline/seo_compute.py); never fatal."""
    try:
        import seo_compute
        return seo_compute.company_bits(S)
    except Exception:
        return "", ""


def landscape_bits(D, S, pages):
    """(button, "Where it fits" card) for a company a sector landscape covers (pipeline/seo_landscape.py); never fatal."""
    try:
        import seo_landscape
        return seo_landscape.company_bits(S, D, pages)
    except Exception:
        return "", ""


def company_page(D, S, P, pages, mkt_stats):
    sym, short, name = S["sym"], S["short"], S["name"]
    peers = P["rows"]
    rot, f, v, m, prof = S["rot"], S["f"], S["v"], S["m"], S["prof"] or {}
    mkt = mkt_display(S["region"])
    asof = D.as_of
    facts, faq = [], []

    def fact(label, html_):
        facts.append((label, html_))
    sector_disp = S["sec"] or S["sector"] or "listed"
    ind_txt = f" ({esc(S['ind'])})" if S["ind"] else ""
    rank = D.rank_in_mkt.get(sym)
    size_txt = ((", the largest" if rank == 1 else f", the {K.ordinal(rank)} largest") + f" of {D.mkt_n.get(S['region'], 0):,} {esc(mkt)} companies the cockpit tracks" if rank else "")
    fact("Size", f"<b>{esc(short)}</b> ({esc(sym)}) is {a_an(mkt)} {esc(mkt)} {esc(sector_disp)} company{ind_txt} with a market value of "
                 f"<b>{K.fmt_scaled(S['mcap'])}</b>{size_txt}. Shares closed at {K.fmt_price(rot.get('close'), S['ccy'])} on {K.fmt_date(asof)}.")
    # performance
    r6, (k6, n6, m6) = mval(S, "r_6m"), rank_of(S, peers, "r_6m")
    wt6 = (D.regions.get(S["region"]) or {}).get("wt_6m")
    if r6 is not None:
        t = f"Over six months the shares <b>{moved(r6, up='gained', down='fell')}</b>"
        if m6 is not None:
            t += f", against {K.fmt_pct(m6)} for the median peer"
        if fin(wt6):
            t += f" and {K.fmt_pct(wt6)} for the {esc(mkt)} market (cap-weighted)"
        if k6:
            t += f" — {rank_words('r_6m', k6, n6)} in its peer set"
        fact("Performance", t + ".")
    # growth and margin
    g, (_, _, mg) = mval(S, "rev_g"), rank_of(S, peers, "rev_g")
    om, (_, _, mo) = mval(S, "op_margin"), rank_of(S, peers, "op_margin")
    if g is not None or om is not None:
        bits = []
        if g is not None:
            bits.append(f"revenue <b>{moved(g, up='grew', down='fell')}</b> over the last twelve months" + (f" (peer median {K.fmt_pct(mg)})" if mg is not None else ""))
        if om is not None:
            bits.append(f"the operating margin is <b>{K.fmt_pct(om, sign=False)}</b>" + (f" (peer median {K.fmt_pct(mo, sign=False)})" if mo is not None else ""))
        fact("Growth", bits[0][0].upper() + "; ".join(bits)[1:] + ".")
    # multiples
    vk = "pb" if S["book"] else ("fwd_pe" if mval(S, "fwd_pe") is not None else "ev_s")
    vv, (kv, nv, mv) = mval(S, vk), rank_of(S, peers, vk)
    if vv is not None:
        t = f"It trades at <b>{fmt_metric(vk, vv)}</b> {METRICS[vk][0].lower().replace('forward p/e', 'forward earnings').replace('ev / sales', 'enterprise value to sales').replace('price / book', 'book value')}"
        if mv is not None:
            t += f" against a peer median of {fmt_metric(vk, mv)}"
        if kv:
            t += f" ({rank_words(vk, kv, nv)})"
        fact("Valuation", t + ".")
    # what the price implies
    implied_txt = ""
    if S["book"] and mval(S, "roe_impl") is not None and mval(S, "roe_act") is not None:
        ri, ra = mval(S, "roe_impl"), mval(S, "roe_act")
        implied_txt = (f"The share price implies a return on equity of about <b>{K.fmt_pct(ri, sign=False)}</b>; "
                       f"{esc(short)} delivers <b>{K.fmt_pct(ra, sign=False)}</b>, so the price asks "
                       f"{'more' if ri > ra else 'less'} than the business earns today.")
    elif mval(S, "req_cagr") is not None and mval(S, "hurdle") is not None:
        rq, hd, dl = mval(S, "req_cagr"), mval(S, "hurdle"), mval(S, "_del")
        read = ("the price already allows for a slowdown" if hd < 0 else
                "the price needs faster growth than the company has been delivering — of companies that just grew 25–50% a year, 93.8% slowed down over the next four years")
        implied_txt = (f"For today's price to make sense, revenue must grow about <b>{K.fmt_pct(rq, 0, sign=False)} a year for seven years</b> (Req g). "
                       f"Recent delivered growth is {K.fmt_pct(dl, 0)}, so the hurdle is <b>{K.fmt_pp(hd, 0)}</b>: {read}.")
    if implied_txt:
        fact("Price implies", implied_txt)
    rs = mval(S, "roic_spread")
    if rs is not None and not S["book"] and fin(v.get("wacc")):
        fact("Capital", f"Return on invested capital runs <b>{abs(rs):.1f} points {'above' if rs >= 0 else 'below'}</b> its cost of capital "
                     f"({K.fmt_pct(100 * v['wacc'], sign=False)} WACC).")
    bl = S["bl"]
    if bl and (bl.get("k") or {}).get("rpo"):
        k = bl["k"]
        fact("Backlog", f"Backlog (remaining performance obligations) was <b>{K.fmt_scaled(k['rpo'] * 1e6, bl.get('ccy') or 'USD')}</b> at "
                     f"{K.fmt_date(k['end'])}" + (f", {moved(100 * k['yoy'], 0, 'up', 'down', 'flat')} on a year earlier" if fin(k.get("yoy")) else "")
                     + (f" — {k['cov']:.1f} years of trailing revenue" if fin(k.get("cov")) and k["cov"] <= 60 else "")
                     + f". <a href=\"{url_co(S)}backlog/\">Backlog detail →</a>")
    bd = S["bd"]
    if bd and bd.get("n"):
        fact("Credit", f"{esc(short)} has {bd['n']:,} bond{'s' if bd['n'] != 1 else ''} outstanding ({K.fmt_scaled(bd.get('out'))})"
                     + (f", rated {esc(bd['official_l'])} by the agencies" if bd.get("official_l") else "")
                     + (f" and trading like {esc(bd['implied_l'])}" if bd.get("implied_l") else "")
                     + (f" at a weighted spread of {K.fmt_bp(bd.get('gs_w'))}" if fin(bd.get("gs_w")) else "") + ".")
    si = rot.get("si_pct")
    if fin(si) and S["region"] == "United States":
        fact("Short interest", f"Short interest is {si:.1f}% of the free float ({K.fmt_date(rot.get('si_date'))}).")
    nxt = (S["fin"] or {}).get("nxt")
    if nxt and str(nxt) > asof:
        fact("Next results", f"Next results expected around {K.fmt_date(nxt)} (exchange calendar; dates can move).")

    # ── business
    biz = []
    if prof.get("one"):
        biz.append(f"<p><b>{esc(prof['one'])}</b></p>")
    if prof.get("more"):
        biz.append(f"<p>{esc(prof['more'])}</p>")
    if prof.get("us"):
        biz.append(f"<p class=\"note\">In one line: {esc(prof['us'])}.</p>")
    lists = []
    if prof.get("prod"):
        lists.append(("Products and services", [p[0] if isinstance(p, list) else p for p in prof["prod"]]))
    if prof.get("cust"):
        lists.append(("Customers", prof["cust"]))
    if prof.get("chain"):                        # the profile builder caps these at 40 chars: end on a whole word
        lists.append(("Where it sits in the supply chain",
                      [x if len(x) < 40 or " " not in x else x[:x.rfind(" ")].rstrip(" ,/&-") + "…" for x in prof["chain"] if isinstance(x, str)]))
    if prof.get("up"):
        lists.append(("What could go right", prof["up"]))
    if prof.get("dn"):
        lists.append(("What could go wrong", prof["dn"]))
    for h, items in lists:
        biz.append(f"<h3>{esc(h)}</h3><ul class=\"chips\">" + "".join(f"<li>{esc(x)}</li>" for x in items if x) + "</ul>")
    moat = prof.get("moat") or {}
    if moat.get("w"):
        biz.append(f"<p><b>Moat: {esc(moat['w'])}</b>" + (f" ({esc(', '.join(moat.get('src') or []))})" if moat.get("src") else "")
                   + (f". {esc(moat.get('why'))}" if moat.get("why") else "") + "</p>")
    meta = []
    if prof.get("hq"):
        meta.append(f"Headquarters: {esc(prof['hq'])}")
    if prof.get("fy"):
        meta.append(f"Founded: {esc(prof['fy'])}")
    emp = (((S["fin"] or {}).get("s") or {}).get("fy") or {}).get("emp")
    if fin(emp):
        meta.append(f"Employees: {emp:,.0f}")
    if meta:
        biz.append(f"<p class=\"note\">{' · '.join(meta)}</p>")

    # ── named competitors
    comp_html, comp_names, comp_rows = "", [], []
    for item in prof.get("comp") or []:
        nm, cs = (item[0], item[1]) if isinstance(item, list) and len(item) > 1 else (item, "")
        c2 = D.by.get(cs) if cs else None
        if c2 is not None and c2["dup"] and D.kept_of.get(cs):
            c2 = D.by.get(D.kept_of[cs])
        if c2 is not None:
            if c2["sym"] != sym and all(c2 is not x for x in comp_rows):
                comp_rows.append(c2)
            comp_names.append(f"{nm} ({c2['sym']})")
            comp_html += f"<li>{link_co(c2, pages, nm)} <span class=\"note\">{esc(c2['sym'])}</span></li>"
        else:
            comp_names.append(f"{nm} (private or unlisted)" if not cs else f"{nm} ({cs})")
            comp_html += f"<li>{esc(nm)} <span class=\"note\">{'private or unlisted' if not cs else esc(cs)}</span></li>"

    # ── verdict table
    vrows = []
    for key in verdict_keys(S):
        sv = mval(S, key)
        k_, n_, md = rank_of(S, peers, key)
        if sv is None:
            continue
        vrows.append([esc(METRICS[key][0]), f"<b>{fmt_metric(key, sv)}</b>", fmt_metric(key, md),
                      esc(rank_words(key, k_, n_)) if k_ else "—"])
    verdict = K.table(["Measure", esc(sym), "Peer median", "Rank in peer set"], vrows,
                      caption=f"{esc(short)} against its {len(peers)} peers (data as of {K.fmt_date(asof)})") if vrows else ""

    # ── peer table
    vcol = "pb" if S["book"] else ("fwd_pe" if mval(S, "fwd_pe") is not None else "ev_s")
    icols = ("roe_impl", "roe_act") if S["book"] else ("req_cagr", "_del")
    head = ["Company", "Market", "Market cap", "6M return", "Revenue growth", "Op. margin" if not S["book"] else "ROE",
            METRICS[vcol][0], "Req g" if not S["book"] else "Implied ROE", "Delivered g" if not S["book"] else "Delivered ROE"]
    prow, pcls = [], []
    for c in [S] + peers:
        third = mval(c, "op_margin") if not S["book"] else mval(c, "roe")
        prow.append([
            (f"<b>{esc(c['short'])}</b>" if c is S else link_co(c, pages)) + f" <span class=\"note\">{esc(c['sym'])}</span>",
            esc(mkt_display(c["region"])), K.fmt_scaled(c["mcap"]),
            f'<span class="{K.signed_cls(mval(c, "r_6m"))}">{K.fmt_pct(mval(c, "r_6m"), 0)}</span>',
            K.fmt_pct(mval(c, "rev_g"), 0), K.fmt_pct(third, 0, sign=False),
            fmt_metric(vcol, mval(c, vcol)), fmt_metric(icols[0], mval(c, icols[0])), fmt_metric(icols[1], mval(c, icols[1]))])
        pcls.append("subj" if c is S else "")
    peer_table = K.table(head, prow, cls_rows=pcls, caption=f"Peer set: {esc(CUT_LABEL.get(P['cut'], P['cut']))}")
    h2h = ""
    if comp_rows:
        hrow, hcls = [], []
        for c in [S] + comp_rows:
            third = mval(c, "op_margin") if not S["book"] else mval(c, "roe")
            hrow.append([
                (f"<b>{esc(c['short'])}</b>" if c is S else link_co(c, pages)) + f" <span class=\"note\">{esc(c['sym'])}</span>",
                K.fmt_scaled(c["mcap"]), f'<span class="{K.signed_cls(mval(c, "r_6m"))}">{K.fmt_pct(mval(c, "r_6m"), 0)}</span>',
                K.fmt_pct(mval(c, "rev_g"), 0), K.fmt_pct(third, 0, sign=False), fmt_metric(vcol, mval(c, vcol)),
                fmt_metric(icols[0], mval(c, icols[0]))])
            hcls.append("subj" if c is S else "")
        vs = " vs ".join([sym] + [c["sym"] for c in comp_rows[:3]])
        h2h = K.table(["Company", "Market cap", "6M return", "Revenue growth", "Op. margin" if not S["book"] else "ROE",
                       METRICS[vcol][0], "Req g" if not S["book"] else "Implied ROE"], hrow, cls_rows=hcls,
                      caption=f"Head to head with its named competitors ({esc(vs)})")

    # ── charts (the Charts view's three default scatters)
    def pts(kx, ky):
        out = []
        for c in [S] + peers:
            x, y = mval(c, kx), mval(c, ky)
            if x is not None and y is not None:
                out.append({"lab": c["sym"].split(".")[0] if c is not S else c["sym"], "x": x, "y": y, "kind": "subj" if c is S else "peer"})
        return out

    charts = []
    specs = [("r_6m", "r_1m", "Performance: 6-month against 1-month return", "Up and to the right = strong over both horizons.", False)]
    if S["book"]:
        specs.append(("roe", "pb", "Fundamentals: return on equity against price-to-book", "A bank or insurer earning more on its equity usually trades at a higher multiple of book; points far above the trend are priced for more.", False))
        specs.append(("roe_act", "roe_impl", "Capital: ROE delivered against the ROE the price implies", "Above the diagonal = the price asks for a higher return on equity than the business earns today.", True))
    else:
        specs.append(("rev_g", "fwd_pe" if mval(S, "fwd_pe") is not None else "ev_s", "Fundamentals: revenue growth against valuation", "Further right = faster growth; higher = more expensive. The dashed lines are the peer medians.", False))
        specs.append(("_del", "req_cagr", "Capital: growth delivered against growth the price implies", "Above the diagonal = the price needs more growth than the company has been delivering; below = the price already allows for a slowdown.", True))
    for kx, ky, title, cap, diag in specs:
        p = pts(kx, ky)
        if not any(q["kind"] == "subj" for q in p):
            continue                                 # the page's own company must be the large dot
        svg = K.scatter_svg(p, METRICS[kx][0], METRICS[ky][0], lambda t, kx=kx: fmt_metric(kx, t).replace(".0", ""),
                            lambda t, ky=ky: fmt_metric(ky, t).replace(".0", ""), diag=diag, title=f"{short}: {title}")
        if svg:
            charts.append(f'<figure class="cv-chart"><h3>{esc(title)}</h3>{svg}<figcaption>{esc(cap)} {esc(short)} is the large dot.</figcaption></figure>')
    rel = ""
    sc = D.closes.get(sym)
    if sc and len(sc) == len(D.dates) and fin(sc[0]) and sc[0] > 0:
        base = [(lambda a: (a[0] if a and fin(a[0]) and a[0] > 0 else None))(D.closes.get(p["sym"])) for p in peers]
        med = []
        for i in range(len(D.dates)):
            vals = []
            for p, b0 in zip(peers, base):
                a = D.closes.get(p["sym"])
                if b0 and a and len(a) == len(D.dates) and fin(a[i]):
                    vals.append(100 * a[i] / b0)
            med.append(K.median(vals) if len(vals) >= 3 else None)
        subj = [100 * x / sc[0] if fin(x) else None for x in sc]
        svg = K.lines_svg([(sym, subj, "subj"), ("Peer median", med, "med")], D.dates, yfmt=lambda t: f"{t:.0f}",
                          title=f"{short} share price against the peer median, rebased to 100", base_line=100)
        if svg:
            rel = (f'<figure>{svg}<figcaption class="note">Six months, rebased to 100: {esc(short)} against the median of '
                   f'its {len(peers)} peers (local-currency closes).</figcaption></figure>')

    # ── financials
    fin_html = ""
    rows_y, ttm = fin_series(S)
    if rows_y:
        cur = (S["fin"] or {}).get("cur") or S["ccy"]
        labs = [("rev", "Revenue"), ("gp", "Gross profit"), ("ebitda", "EBITDA"), ("ni", "Net income"),
                ("fcf", "Free cash flow"), ("capex", "Capital expenditure"), ("debt", "Total debt")]
        cols = [("TTM", ttm)] + rows_y
        trs = []
        for k, lab in labs:
            vals = [cv.get(k) if cv else None for _, cv in cols]
            if not any(fin(x) for x in vals):
                continue
            trs.append([esc(lab)] + [K.fmt_scaled(x, cur) for x in vals])
        revs = [cv.get("rev") if cv else None for _, cv in rows_y]
        gr = ["—"]
        for i in range(len(rows_y)):
            a, b = revs[i], revs[i + 1] if i + 1 < len(revs) else None
            gr.append(K.fmt_pct(100 * (a / b - 1), 0) if fin(a) and fin(b) and b > 0 else "—")
        trs.insert(1, ["Revenue growth"] + gr)
        fin_html = K.table(["", "TTM"] + [lab for lab, _ in rows_y], trs,
                           caption=f"Reported figures in {esc(cur)}; fiscal year ends {esc((S['fin'] or {}).get('fye', ''))}. TTM = trailing twelve months.")

    # ── FAQ
    if comp_names:
        # with named rivals as the peer set, "also" lists only companies the sentence before it doesn't
        also = [p for p in peers if all(p is not c for c in comp_rows)] if P["cut"] == "riv" else peers
        faq.append((f"Who are {short}'s main competitors?",
                    f"Named competitors: {', '.join(comp_names[:6])}."
                    + (f" The cockpit's measured peer set ({CUT_LABEL.get(P['cut'], P['cut']).split(':')[0].lower()}) also includes "
                       + ", ".join(f"{p['short']} ({p['sym']})" for p in also[:6]) + "." if also else "")))
    elif peers:
        faq.append((f"Which companies are {short}'s closest peers?",
                    "The cockpit's peer set: " + ", ".join(f"{p['short']} ({p['sym']})" for p in peers[:8]) + "."))
    if vv is not None and mv is not None:
        faq.append((f"Is {short} expensive compared with its peers?",
                    f"On {METRICS[vk][0].lower()} it trades at {fmt_metric(vk, vv)} against a peer median of {fmt_metric(vk, mv)}"
                    + (f", {rank_words(vk, kv, nv)} in its peer set" if kv else "") + ". " +
                    (re.sub(r"<[^>]+>", "", implied_txt) if implied_txt else "")))
    if r6 is not None:
        faq.append((f"How has {short} stock performed?",
                    f"Over six months to {K.fmt_date(asof)} the shares returned {K.fmt_pct(r6)}"
                    + (f" against {K.fmt_pct(m6)} for the median peer" if m6 is not None else "")
                    + (f"; over one year {K.fmt_pct(mval(S, 'r_1y'))}" if mval(S, "r_1y") is not None else "") + "."))
    if bl and (bl.get("k") or {}).get("rpo"):
        k = bl["k"]
        faq.append((f"What is {short}'s backlog?",
                    f"{short}'s remaining performance obligations (contracted revenue not yet recognised) were "
                    f"{K.fmt_scaled(k['rpo'] * 1e6, bl.get('ccy') or 'USD')} at {K.fmt_date(k['end'])}"
                    + (f", {K.fmt_pct(100 * k['yoy'], 0)} on a year earlier" if fin(k.get("yoy")) else "") + "."))

    # ── assemble, in the app's Competitor Analysis layout (company.js cvPageHtml): top bar with the sub-tabs, header
    #    card with the key-stat tiles, the returns strip, then one card per sub-tab in the app's order
    has_bl = bool(bl and (bl.get("k") or {}).get("rpo"))
    ccy = S["ccy"]
    tiles = [("Mkt cap", K.fmt_scaled(S["mcap"]), "US dollars, full cap")]
    if fin(f.get("float_pct")):
        tiles.append(("Free float", f"{f['float_pct']:.0f}%", "of shares outstanding"))
    if fin(rot.get("avg_val20")):
        tiles.append(("$/day", K.fmt_scaled(rot["avg_val20"]), "20-day average traded"))
    if S["book"]:
        tiles.append(("P/B", fmt_metric("pb", mval(S, "pb")), "price to book"))
        tiles.append(("ROE", K.fmt_pct(mval(S, "roe"), sign=False), "delivered"))
        ri_ = mval(S, "roe_impl")
        tiles.append(("Implied ROE", K.fmt_pct(ri_, sign=False) if ri_ is not None else "n/a", "what the price asks"))
    else:
        fpe = mval(S, "fwd_pe")
        tiles.append(("Fwd P/E", K.fmt_x(fpe) if fpe is not None else "n/m", "forward earnings" if fpe is not None else "no positive forecast"))
        tiles.append(("ROIC−WACC", K.fmt_pp(rs) if rs is not None else "n/a", f"WACC {100 * v['wacc']:.1f}%" if fin(v.get("wacc")) else ""))
        hd_ = mval(S, "hurdle")
        tiles.append(("Hurdle", K.fmt_pp(hd_, 0) if hd_ is not None else "n/a", "Req g minus delivered" if hd_ is not None else "no reverse DCF"))
    if bd and bd.get("official_l"):
        tiles.append(("Official | Implied", f"{esc(bd['official_l'])} / {esc(bd.get('implied_l') or '—')}", "agencies · bond market"))
    if nxt and str(nxt) > asof:
        try:
            days = (dt.date.fromisoformat(str(nxt)[:10]) - dt.date.fromisoformat(asof)).days
            tiles.append(("Next earnings", f"{days} days", K.fmt_date(nxt)))
        except ValueError:
            pass
    tiles_html = '<div class="cv-tiles">' + "".join(
        f'<div class="cv-tile"><div class="k">{esc(k_)}</div><div class="v">{v_}</div><div class="s">{esc(s_)}</div></div>'
        for k_, v_, s_ in tiles) + "</div>"
    cells = [f'<div class="m close"><span class="k">Close · {esc(ccy)}</span><span class="v">{K.fmt_price(rot.get("close"), ccy)}</span></div>']
    for key_, lab_ in (("r_1d", "1D"), ("r_1w", "1W"), ("r_1m", "1M"), ("r_3m", "3M"), ("r_6m", "6M"), ("ytd", "YTD"), ("r_1y", "1Y")):
        x_ = rot.get(key_)
        cls_ = "" if not fin(x_) else (" up" if x_ > 0 else " dn" if x_ < 0 else "")
        cells.append(f'<div class="m{cls_}"><span class="k">{lab_}</span><span class="v">{K.fmt_pct(x_)}</span></div>')
    if fin(rot.get("atr_pct")):
        cells.append(f'<div class="m"><span class="k">ATR %</span><span class="v">{rot["atr_pct"]:.1f}%</span></div>')
    if fin(rot.get("beta_1y")):
        cells.append(f'<div class="m"><span class="k">Beta</span><span class="v">{rot["beta_1y"]:.2f}</span></div>')
    rp_, fh_ = rot.get("rng52w_pos"), rot.get("from_52w_high")
    if fin(rp_):
        off = (f"{abs(fh_):.1f}% off high" if fin(fh_) and fh_ < 0 else "at the 52-week high")
        cells.append(f'<div class="cv-range"><span class="k">52w low</span><span class="bar"><i style="left:{max(0, min(100, rp_)):.0f}%"></i></span>'
                     f'<span class="k">high</span><span class="t">{off}</span></div>')
    strip_card = f'<section class="cv-card"><div class="cv-strip">{"".join(cells)}</div></section>'
    secs = [("overview", "Overview", "", True), ("financials", "Financials", "", bool(fin_html)), ("charts", "Charts", "", bool(charts)),
            ("peers", "Peers", str(len(peers)) if peers else "", True)]
    if bd and bd.get("n"):
        secs.append(("bonds", "Bonds", str((S["cb"] or {}).get("n_all") or bd["n"]), True))
    if has_bl:
        secs.append(("backlog", "Backlog", K.fmt_scaled(bl["k"]["rpo"] * 1e6, bl.get("ccy") or "USD", 0), True))
    sub_links = []
    for sid, lab_, n_, here in secs:
        href = f"#{sid}" if here else app_link(S, sid)
        cls_ = ' class="on"' if sid == "overview" else ""
        cnt = f'<span class="n">{esc(n_)}</span>' if n_ else ""
        sub_links.append(f'<a href="{href}"{cls_}>{lab_}{cnt}</a>')
    crumbs = [("Markets", "/markets/"), (mkt, mkt_url(S["region"]))]
    if S["sec"] in SECTORS:
        crumbs.append((S["sec"], mkt_url(S["region"], S["sec"])))
    crumbs.append((short, url_co(S)))
    crumb_html = " › ".join((f'<a href="{esc(u)}">{esc(n)}</a>' if i < len(crumbs) - 1 else esc(n)) for i, (n, u) in enumerate(crumbs))
    top = (f'<div class="cv-top"><a class="cv-btn" href="/">← Cockpit</a><span class="cv-crumb">Competitor Analysis › <b>{esc(sym)}</b> {esc(name)}</span>'
           f'<nav class="cv-subnav" aria-label="Sections">{"".join(sub_links)}</nav>'
           f'<a class="cv-btn cv-open" href="{app_link(S, "charts")}">Open in the cockpit ↗</a></div>'
           f'<nav class="crumbs" aria-label="Breadcrumb">{crumb_html}</nav>')
    meta_bits = f'<b>{esc(mkt)}</b> · {esc(ccy)}<span class="sep">·</span>' + '<span class="sep">›</span>'.join(esc(x) for x in (S["sector"], S["ind"]) if x)
    tags = []
    if prof.get("us"):
        tags.append(f'<span class="chip chip-blue">≈ {esc(prof["us"])}</span>')
    mb_, ms_ = rot.get("mom_bucket"), rot.get("mom_score")
    if mb_:
        mcls = "chip-green" if mb_ in ("leader", "strong") else "chip-red" if mb_ in ("laggard", "weak") else "chip-grey"
        tags.append(f'<span class="chip {mcls}">Momentum {esc(mb_)}' + (f" {ms_:.0f}" if fin(ms_) else "") + "</span>")
    ai_btn, ai_card = compute_bits(S)
    ls_btn, ls_card = landscape_bits(D, S, pages)
    links = (f'<div class="cv-links"><a class="btn pri" href="{app_link(S, "charts")}">Competitor Analysis ▸ Charts</a>'
             f'<a class="btn" href="{app_link(S)}">Open in the cockpit</a>'
             + (f'<a class="btn" href="{url_co(S)}backlog/">Backlog</a>' if has_bl else "") + ai_btn + ls_btn
             + (f'<a class="btn" href="{app_link(S, "bonds")}">Bonds &amp; Credit</a>' if bd and bd.get("n") else "") + "</div>")
    head_card = (f'<section class="cv-card" id="overview"><div class="cv-head"><div class="cv-id">'
                 f'<h1>{esc(name)}<span class="cv-tk">{esc(sym)}</span><span class="sub">Competitor analysis, valuation and peers</span></h1>'
                 f'<div class="cv-meta">{meta_bits}</div>'
                 + (f'<p class="cv-one">{esc(prof["one"])}</p>' if prof.get("one") else "")
                 + (f'<div class="cv-tags">{"".join(tags)}</div>' if tags else "")
                 + f"</div>{links}</div>{tiles_html}</section>")

    body = []
    left = (f'<section class="cv-card cv-prose" id="business"><h2>What {esc(short)} does</h2>'
            + ("".join(biz) or '<p class="note">No business profile yet.</p>')
            + (f'<h3>Named competitors</h3><ul class="cols">{comp_html}</ul>' if comp_html else "") + "</section>")
    glance = (f'<section class="cv-card cv-verdict" id="verdict"><h2>{esc(short)} at a glance</h2>'
              + "".join(f'<p><span class="lab">{esc(l_)}</span> {h_}</p>' for l_, h_ in facts) + "</section>")
    right = glance + (f'<section class="cv-card" id="relperf"><h2>Relative performance</h2>{rel}</section>' if rel else "")
    body.append(f'<div class="cv-ovgrid">{left}<div class="cv-ovcol">{right}</div></div>')
    if ls_card:
        body.append(ls_card)
    if fin_html:
        body.append(f'<section class="cv-card" id="financials"><h2>{esc(short)} financials</h2>{fin_html}'
                    f'<p class="note"><a href="{app_link(S, "financials")}">Quarterly statements and history in the cockpit →</a></p></section>')
    if charts:
        body.append(f'<section class="cv-card" id="charts"><h2>{esc(short)} competitor charts</h2>'
                    f'<p class="note">The default views of Competitor Analysis ▸ Charts, drawn from the same data. '
                    f'<a href="{app_link(S, "charts")}">Open them in the cockpit</a> to change the axes, pin companies and read every value.</p>'
                    f'<div class="cv-charts">{"".join(charts)}</div></section>')
    body.append(f'<section class="cv-card" id="peers"><h2>{esc(short)} competitors and peer comparison</h2>'
                + h2h
                + f"<h3>How {esc(short)} compares with its peers</h3>"
                f"<p class=\"note\">Peer set: {esc(CUT_LABEL.get(P['cut'], P['cut']))}. {esc(P['why'])} "
                f"This is the same default set the interactive Competitor Analysis opens with.</p>"
                + verdict + f"<h3>Peer table</h3>{peer_table}</section>")
    if bd and bd.get("n"):
        body.append(f'<section class="cv-card" id="bonds"><h2>{esc(short)} bonds and credit</h2><p>{bonds_line(S)}</p>'
                    f'<p class="note"><a href="{app_link(S, "bonds")}">Every bond, yield and spread in the cockpit →</a></p></section>')
    if has_bl:
        body.append(f'<section class="cv-card" id="backlog"><h2>{esc(short)} backlog</h2><p>{facts_backlog_line(S)}</p>'
                    f'<div class="cv-links"><a class="btn pri" href="{url_co(S)}backlog/">{esc(short)} backlog, conversion and counterparties</a>'
                    f'<a class="btn" href="{app_link(S, "backlog")}">Backlog in the cockpit</a></div></section>')
    if ai_card:
        body.append(ai_card)
    if faq:
        body.append('<section class="cv-card" id="faq"><h2>Questions</h2><dl class="faq">'
                    + "".join(f"<dt>{esc(q)}</dt><dd>{esc(a_)}</dd>" for q, a_ in faq) + "</dl></section>")
    body.append('<footer class="cv-caveats" id="method"><p><b>How these numbers are made.</b> Returns are close-to-close in local currency. '
                'Revenue growth and margins are trailing twelve months. Req g is the revenue growth that today\'s enterprise value requires for '
                'seven years at the company\'s own cost of capital; Delivered g is what it actually grew; the gap is the hurdle (honest precision '
                'about ±8 points, so read the ranking more than the decimal). No fair values, price targets or analyst ratings are shown, by design. '
                '<a href="/about/">Method and validation</a>.</p></footer>')
    title = f"{short} ({sym}) Competitors, {'Backlog' if has_bl else 'Peer Comparison'} & Valuation"
    if len(title) > 68:
        title = f"{short} ({sym}) Competitors & Peer Comparison"
    if len(title) > 68:
        title = f"{short} ({sym}) Competitor Analysis"
    desc_bits = [f"{short} ({sym}) vs {len(peers)} peers"]
    if g is not None:
        desc_bits.append(f"revenue growth {K.fmt_pct(g, 0)}" + (f" vs median {K.fmt_pct(mg, 0)}" if mg is not None else ""))
    if vv is not None:
        desc_bits.append(f"{METRICS[vk][0]} {fmt_metric(vk, vv)}" + (f" vs {fmt_metric(vk, mv)}" if mv is not None else ""))
    if r6 is not None:
        desc_bits.append(f"6M return {K.fmt_pct(r6, 0)}")
    desc = "; ".join(desc_bits) + f". Charts, financials and named competitors. Data as of {K.fmt_date(asof)}."
    corp = {"@type": "Corporation", "@id": K.SITE + url_co(S) + "#company", "name": short, "legalName": name, "tickerSymbol": sym}
    if prof.get("one"):
        corp["description"] = prof["one"]
    if prof.get("hq"):
        corp["address"] = prof["hq"]
    if prof.get("fy"):
        corp["foundingDate"] = str(prof["fy"])
    if fin(emp):
        corp["numberOfEmployees"] = {"@type": "QuantitativeValue", "value": int(emp)}
    ld = [corp, {"@type": "WebPage", "@id": K.SITE + url_co(S), "url": K.SITE + url_co(S), "name": title, "description": desc,
                 "dateModified": asof, "about": {"@id": K.SITE + url_co(S) + "#company"},
                 "isPartOf": {"@type": "WebSite", "name": K.BRAND, "url": K.SITE + "/"}}]
    if faq:
        ld.append({"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]})
    return K.page(path=url_co(S), title=title, desc=desc, h1=f"{short} ({sym}): competitor analysis, valuation and peers",
                  body="\n".join(body), crumbs=crumbs, ld=ld, updated=asof, nav_active="company", company=S,
                  head_html=top + head_card + strip_card, route=app_link(S, "charts")[1:])


def facts_backlog_line(S):
    bl = S["bl"]
    k = bl["k"]
    ccy = bl.get("ccy") or "USD"
    t = (f"{esc(S['short'])} reported {K.fmt_scaled(k['rpo'] * 1e6, ccy)} of remaining performance obligations at {K.fmt_date(k['end'])}"
         + (f", {moved(100 * k['yoy'], 0, 'up', 'down', 'flat')} from a year earlier" if fin(k.get("yoy")) else "")
         + (f" and {moved(100 * k['qoq'], 0, 'up', 'down', 'flat')} from the previous quarter" if fin(k.get("qoq")) else "") + ".")
    if fin(k.get("cov")) and k["cov"] <= 60:
        t += f" That is {k['cov']:.1f} years of trailing revenue already under contract."
    if fin(k.get("b2b")):
        t += f" Book-to-bill last quarter: {k['b2b']:.2f}."
    return t


def bonds_line(S):
    bd = S["bd"]
    t = f"{esc(S['short'])} has {bd['n']:,} bond{'s' if bd['n'] != 1 else ''} outstanding with {K.fmt_scaled(bd.get('out'))} face value"
    if bd.get("official_l"):
        t += f". The agencies rate it {esc(bd['official_l'])}"
        if bd.get("implied_l"):
            t += f"; its bonds trade like {esc(bd['implied_l'])}"
    if fin(bd.get("ytw_w")):
        t += f". Weighted yield {bd['ytw_w']:.2f}%"
    if fin(bd.get("gs_w")):
        t += f", a spread of {K.fmt_bp(bd['gs_w'])} over government bonds"
    return t + "."


# ═══════════════════════════════ backlog page ═══════════════════════════════
def backlog_page(D, S, pages):
    bl, k = S["bl"], S["bl"]["k"]
    ccy = bl.get("ccy") or "USD"
    short, sym = S["short"], S["sym"]
    money = lambda x: K.fmt_scaled(x * 1e6, ccy) if fin(x) else "n/a"
    facts = [facts_backlog_line(S)]
    if fin(k.get("add")):
        facts.append(f"Net new backlog added in the latest quarter: {money(k['add'])}.")
    if fin(k.get("conv_12")):
        facts.append(f"Over the last twelve months it turned about {100 * k['conv_12']:.0f}% of its opening backlog into revenue (12-month conversion).")
    if fin(k.get("crpo_pct")):
        facts.append(f"{100 * k['crpo_pct']:.0f}% of the backlog is due within the next twelve months.")
    elif fin(k.get("band_p")) and k.get("band_m"):
        facts.append(f"The company reports {100 * k['band_p']:.0f}% of the backlog due within the first {int(k['band_m'])} months.")
    if fin(k.get("clp")):
        facts.append(f"Customer prepayments (contract liabilities) cover {100 * k['clp']:.1f}% of the backlog.")
    if fin(k.get("b2b_ttm")):
        facts.append(f"Twelve-month book-to-bill: {k['b2b_ttm']:.2f}, i.e. {k['b2b_ttm']:.2f} of new orders for every 1 of revenue recognised.")
    if fin(k.get("gap")):
        facts.append(f"Backlog growth minus revenue growth: {100 * k['gap']:+.0f} points"
                     + (" — orders are running ahead of revenue." if k["gap"] > 0 else " — revenue is catching up with orders."))
    if k.get("rank"):
        facts.append(f"By backlog size it ranks {K.ordinal(k['rank'])} among US filers the cockpit tracks.")
    if k.get("stale"):
        facts.append("The latest filed figure is more than 200 days old.")
    # counterparties
    cps = []
    for nm, e in (D.BLD.get("cp") or {}).items():
        for s2, amt in e.get("in") or []:
            if s2 == sym and fin(amt) and amt > 0:
                cps.append((amt, nm, e))
    cps.sort(key=lambda x: -x[0])
    cp_html = ""
    if cps:
        trs = []
        for amt, nm, e in cps:
            c2 = D.by.get(e.get("sym") or "")
            trs.append([link_co(c2, pages, nm) if c2 else esc(nm), f"${amt:,.1f}B", esc((e.get("type") or "").replace("_", " ")),
                        esc(e.get("rating") or "")])
        cp_html = K.table(["Counterparty", "Disclosed contract value", "Type", "Credit rating"], trs,
                          caption="Who the backlog is with: the curated counterparty ledger (company filings and releases)")
        facts.append("Disclosed counterparties: " + ", ".join(f"{nm} (${amt:,.1f}B)" for amt, nm, _ in cps[:5]) + ".")
    # history
    cols = D.BLD.get("cols") or ["end", "rpo", "ttm", "revq", "cl"]
    ix = {c: i for i, c in enumerate(cols)}
    h = bl.get("h") or []
    labels = [K.fmt_date(r[0])[3:] for r in h]
    rpo = [r[ix["rpo"]] for r in h]
    ttm = [r[ix["ttm"]] if "ttm" in ix else None for r in h]
    chart = K.bars_svg(labels[-16:], rpo[-16:], line=ttm[-16:], bar_lab="Backlog (RPO)", line_lab="Trailing 12-month revenue",
                       yfmt=lambda t: K.fmt_scaled(t * 1e6, ccy, 0), title=f"{short} backlog by quarter")
    trs = []
    for r in reversed(h[-12:]):
        cov = r[ix["rpo"]] / r[ix["ttm"]] if "ttm" in ix and fin(r[ix["ttm"]]) and r[ix["ttm"]] > 0 and fin(r[ix["rpo"]]) else None
        trs.append([K.fmt_date(r[0]), money(r[ix["rpo"]]), money(r[ix["ttm"]]) if "ttm" in ix else "n/a",
                    f"{cov:.1f} yrs" if cov and cov <= 60 else "n/a", money(r[ix["cl"]]) if "cl" in ix else "n/a"])
    hist = K.table(["Quarter end", "Backlog (RPO)", "TTM revenue", "Coverage", "Customer prepayments"], trs,
                   caption=f"Amounts in {esc(ccy)}. Source: SEC XBRL filings.")
    # group peers
    grp_html = ""
    for gid, g in (D.BLD.get("groups") or {}).items():
        if sym in (g.get("ids") or []):
            trs = []
            for s2 in g["ids"]:
                c2 = D.by.get(s2)
                b2 = c2 and c2["bl"]
                if not b2 or not (b2.get("k") or {}).get("rpo"):
                    continue
                k2 = b2["k"]
                lab = (f'<a href="{url_co(c2)}backlog/">{esc(c2["short"])}</a>' if c2["sym"] in pages else esc(c2["short"]))
                trs.append([lab + f' <span class="note">{esc(s2)}</span>', K.fmt_scaled(k2["rpo"] * 1e6, b2.get("ccy") or "USD"),
                            K.fmt_pct(100 * k2["yoy"], 0) if fin(k2.get("yoy")) else "n/a",
                            f"{k2['cov']:.1f} yrs" if fin(k2.get("cov")) and k2["cov"] <= 60 else "n/a", K.fmt_date(k2["end"])])
            if len(trs) >= 2:
                grp_html += f"<h3>{esc(g.get('label') or gid)}</h3>" + K.table(["Company", "Backlog", "1-year growth", "Coverage", "As of"], trs)
    faq = [(f"What is {short}'s backlog?", re.sub(r"<[^>]+>", "", facts_backlog_line(S)))]
    if fin(k.get("conv_12")):
        faq.append((f"How fast does {short}'s backlog turn into revenue?",
                    f"Over the last twelve months {short} recognised revenue equal to about {100 * k['conv_12']:.0f}% of the backlog it started each quarter with."))
    if cps:
        faq.append((f"Who are {short}'s biggest backlog customers?",
                    "Disclosed counterparties: " + ", ".join(f"{nm} (${amt:,.1f}B)" for amt, nm, _ in cps[:6]) + "."))
    body = ['<ul class="facts">' + "".join(f"<li>{x}</li>" for x in facts) + "</ul>"]
    if chart:
        body.append(f"<h2 id=\"history\">{esc(short)} backlog history</h2><figure>{chart}<figcaption>Remaining performance obligations at each "
                    f"quarter end (bars) against trailing twelve-month revenue (line).</figcaption></figure>{hist}")
    if cp_html:
        body.append(f'<h2 id="counterparties">Who {esc(short)}\'s backlog is with</h2>{cp_html}')
    if grp_html:
        body.append(f'<h2 id="peers">Backlog compared with peers</h2>{grp_html}')
    body.append('<h2 id="faq">Questions</h2><dl class="faq">' + "".join(f"<dt>{esc(q)}</dt><dd>{esc(a)}</dd>" for q, a in faq) + "</dl>")
    body.append('<h2 id="method">About these numbers</h2><p class="note">Remaining performance obligations (RPO) are revenue a company has '
                'contracted but not yet recognised, as reported in its SEC filings (XBRL tag RevenueRemainingPerformanceObligation). Coverage = '
                'backlog ÷ trailing twelve-month revenue. Book-to-bill = (change in backlog + revenue) ÷ revenue. Conversion = revenue recognised ÷ '
                'the backlog at the start of each quarter, summed over four quarters. Counterparty values come from company filings and releases.</p>')
    path = url_co(S) + "backlog/"
    title = f"{short} ({sym}) Backlog: {K.fmt_scaled(k['rpo'] * 1e6, ccy)} RPO, Growth & Customers"
    desc = (f"{short} backlog (remaining performance obligations) {K.fmt_scaled(k['rpo'] * 1e6, ccy)} at {K.fmt_date(k['end'])}"
            + (f", {K.fmt_pct(100 * k['yoy'], 0)} y/y" if fin(k.get("yoy")) else "")
            + (f", {k['cov']:.1f} years of revenue" if fin(k.get("cov")) and k["cov"] <= 60 else "")
            + ". Conversion, book-to-bill, customers and quarterly history.")
    ld = [{"@type": "WebPage", "url": K.SITE + path, "name": title, "description": desc, "dateModified": D.BLD.get("as_of") or D.as_of,
           "about": {"@type": "Corporation", "name": short, "tickerSymbol": sym, "@id": K.SITE + url_co(S) + "#company"}},
          {"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]}]
    crumbs = [("Markets", "/markets/"), (mkt_display(S["region"]), mkt_url(S["region"])), (short, url_co(S)), ("Backlog", path)]
    ctas = (f'<div class="ctas"><a class="btn pri" href="{app_link(S, "backlog")}">Open the interactive Backlog view</a>'
            f'<a class="btn" href="{url_co(S)}">{esc(short)} competitor analysis</a></div>')
    return K.page(path=path, title=title, desc=desc, h1=f"{short} ({sym}) backlog: remaining performance obligations",
                  body="\n".join(body), crumbs=crumbs, ld=ld, updated=D.BLD.get("as_of") or D.as_of, nav_active="company", company=S,
                  route=app_link(S, "backlog")[1:],
                  lede=esc(f"How much revenue {short} already has under contract, how fast it converts, and who it is with."), ctas=ctas)


# ═══════════════════════════════ hubs ═══════════════════════════════
def wavg(rows, key):
    num = den = 0.0
    for c in rows:
        x = mval(c, key)
        if x is not None and fin(c["mcap"]) and c["mcap"] > 0:
            num += x * c["mcap"]
            den += c["mcap"]
    return num / den if den else None


def company_list_table(rows, pages, caption="", show_market=False, show_ind=True):
    head = ["Company"] + (["Market"] if show_market else []) + (["Industry"] if show_ind else []) + \
           ["Market cap", "1M", "6M", "Revenue growth", "Op. margin", "Fwd P/E"]
    trs = []
    for c in rows:
        trs.append([link_co(c, pages) + f' <span class="note">{esc(c["sym"])}</span>']
                   + ([esc(mkt_display(c["region"]))] if show_market else [])
                   + ([esc(c["ind"] or "")] if show_ind else [])
                   + [K.fmt_scaled(c["mcap"]),
                      f'<span class="{K.signed_cls(mval(c, "r_1m"))}">{K.fmt_pct(mval(c, "r_1m"), 0)}</span>',
                      f'<span class="{K.signed_cls(mval(c, "r_6m"))}">{K.fmt_pct(mval(c, "r_6m"), 0)}</span>',
                      K.fmt_pct(mval(c, "rev_g"), 0), K.fmt_pct(mval(c, "op_margin"), 0, sign=False), K.fmt_x(mval(c, "fwd_pe"))])
    return K.table(head, trs, caption=caption, left_cols=1 + (1 if show_market else 0) + (1 if show_ind else 0))


def market_pages(D, pages):
    out = {}
    prim = [c for c in D.rows if not c["dup"] and fin(c["mcap"])]
    by_mkt = defaultdict(list)
    for c in prim:
        by_mkt[c["region"]].append(c)
    mrows = []
    for region in sorted(by_mkt, key=lambda r: -sum(c["mcap"] for c in by_mkt[r])):
        lst = sorted(by_mkt[region], key=lambda c: -c["mcap"])
        st = D.regions.get(region) or {}
        mk = mkt_display(region)
        cap = sum(c["mcap"] for c in lst)
        mrows.append([f'<a href="{mkt_url(region)}">{esc(mk)}</a>', f"{len(lst):,}", K.fmt_scaled(cap),
                      K.fmt_pct(st.get("wt_1m"), 1), K.fmt_pct(st.get("wt_6m"), 1), K.fmt_pct(st.get("wt_1y"), 1),
                      f"{st['wt_breadth50']:.0f}%" if fin(st.get("wt_breadth50")) else "n/a"])
        # sector table
        by_sec = defaultdict(list)
        for c in lst:
            if c["sec"] in SECTORS:
                by_sec[c["sec"]].append(c)
        srows = []
        for sec in sorted(by_sec, key=lambda s: -sum(c["mcap"] for c in by_sec[s])):
            g = by_sec[sec]
            srows.append([f'<a href="{mkt_url(region, sec)}">{esc(sec)}</a>', f"{len(g):,}", K.fmt_scaled(sum(c["mcap"] for c in g)),
                          K.fmt_pct(wavg(g, "r_1m")), K.fmt_pct(wavg(g, "r_6m")),
                          K.fmt_pct(K.median([mval(c, "rev_g") for c in g]), 0), K.fmt_x(K.median([mval(c, "fwd_pe") for c in g]))])
        top = lst[:30]
        big = [c for c in lst[:300]]
        risers = sorted([c for c in big if mval(c, "r_1m") is not None], key=lambda c: -mval(c, "r_1m"))[:10]
        fallers = sorted([c for c in big if mval(c, "r_1m") is not None], key=lambda c: mval(c, "r_1m"))[:10]
        facts = [f"The cockpit tracks <b>{len(lst):,}</b> {esc(mk)} companies worth <b>{K.fmt_scaled(cap)}</b> in total.",
                 f"Cap-weighted returns: 1 week {K.fmt_pct(st.get('wt_1w'))}, 1 month {K.fmt_pct(st.get('wt_1m'))}, 6 months "
                 f"{K.fmt_pct(st.get('wt_6m'))}, 1 year {K.fmt_pct(st.get('wt_1y'))}, year to date {K.fmt_pct(st.get('wt_ytd'))}."]
        if fin(st.get("breadth50")):
            facts.append(f"{st['breadth50']:.0f}% of companies trade above their 50-day average"
                         + (f" ({st['wt_breadth50']:.0f}% by market value)." if fin(st.get("wt_breadth50")) else "."))
        if fin(st.get("adv")) and fin(st.get("dec")):
            facts.append(f"Last session: {st['adv']:,} rose and {st['dec']:,} fell.")
        if srows:
            best = max(by_sec, key=lambda s: wavg(by_sec[s], "r_6m") if wavg(by_sec[s], "r_6m") is not None else -1e9)
            worst = min(by_sec, key=lambda s: wavg(by_sec[s], "r_6m") if wavg(by_sec[s], "r_6m") is not None else 1e9)
            facts.append(f"Strongest sector over six months: {esc(best)} ({K.fmt_pct(wavg(by_sec[best], 'r_6m'))}); weakest: "
                         f"{esc(worst)} ({K.fmt_pct(wavg(by_sec[worst], 'r_6m'))}).")
        body = ['<ul class="facts">' + "".join(f"<li>{x}</li>" for x in facts) + "</ul>",
                f'<h2 id="sectors">{esc(mk)} sectors</h2>',
                K.table(["Sector", "Companies", "Market cap", "1M (cap-wt)", "6M (cap-wt)", "Median revenue growth", "Median fwd P/E"], srows),
                f'<h2 id="largest">Largest {esc(mk)} companies</h2>', company_list_table(top, pages, show_ind=True)]
        if risers:
            body.append('<div class="grid2"><div><h3>Biggest risers, 1 month (largest 300)</h3>' + company_list_table(risers, pages, show_ind=False)
                        + '</div><div><h3>Biggest fallers, 1 month (largest 300)</h3>' + company_list_table(fallers, pages, show_ind=False) + "</div></div>")
        path = mkt_url(region)
        title = f"{mk} Stock Market: Sectors, Largest Companies & Returns | {K.BRAND}"
        desc = (f"{mk} stock market as of {K.fmt_date(D.as_of)}: {len(lst):,} companies, {K.fmt_scaled(cap)} market cap; 6-month cap-weighted return "
                f"{K.fmt_pct(st.get('wt_6m'))}. Sector table, largest companies, risers and fallers.")
        out[path] = K.page(path=path, title=title, desc=desc, h1=f"{mk} stock market: sectors, largest companies and returns",
                           route="#rotation?" + U.rot_q(sector=region), seeds=U.FACE_SEEDS["perf"],
                           body="\n".join(body), crumbs=[("Markets", "/markets/"), (mk, path)], updated=D.as_of,
                           ctas=f'<div class="ctas"><a class="btn" href="/#msectors">Market × sector board in the cockpit</a></div>',
                           ld=[{"@type": "CollectionPage", "url": K.SITE + path, "name": title, "dateModified": D.as_of}])
        for sec, g in by_sec.items():
            g = sorted(g, key=lambda c: -c["mcap"])
            p2 = mkt_url(region, sec)
            gf = [f"<b>{len(g):,}</b> {esc(mk)} {esc(sec)} companies, worth {K.fmt_scaled(sum(c['mcap'] for c in g))} in total.",
                  f"Cap-weighted return: 1 month {K.fmt_pct(wavg(g, 'r_1m'))}, 6 months {K.fmt_pct(wavg(g, 'r_6m'))}.",
                  f"Median revenue growth {K.fmt_pct(K.median([mval(c, 'rev_g') for c in g]), 0)}; median forward P/E "
                  f"{K.fmt_x(K.median([mval(c, 'fwd_pe') for c in g]))}."]
            inds = defaultdict(int)
            for c in g:
                if c["ind"]:
                    inds[c["ind"]] += 1
            if inds:
                gf.append("Largest industries: " + ", ".join(f"{esc(i)} ({n})" for i, n in sorted(inds.items(), key=lambda x: -x[1])[:5]) + ".")
            title2 = f"{mk} {sec} Stocks: All {len(g):,} Companies Compared | {K.BRAND}"
            desc2 = (f"Every {mk} {sec.lower()} stock the cockpit tracks ({len(g):,}), with market cap, returns, revenue growth, margins and "
                     f"forward P/E. Data as of {K.fmt_date(D.as_of)}.")
            out[p2] = K.page(path=p2, title=title2, desc=desc2, h1=f"{mk} {sec.lower()} stocks",
                             route="#rotation?" + U.rot_q(sector=region, gics=sec), seeds=U.FACE_SEEDS["perf"],
                             body='<ul class="facts">' + "".join(f"<li>{x}</li>" for x in gf) + "</ul>"
                                  + f'<h2 id="list">{"All" if len(g) <= LIST_CAP else f"The {LIST_CAP} largest"} {esc(mk)} {esc(sec.lower())} companies</h2>'
                                  + company_list_table(g[:LIST_CAP], pages, caption="Sorted by market value. Click a company for its competitor analysis."
                                                       + (f" Showing the {LIST_CAP} largest of {len(g):,}; every company has its own page." if len(g) > LIST_CAP else "")),
                             crumbs=[("Markets", "/markets/"), (mk, mkt_url(region)), (sec, p2)], updated=D.as_of,
                             ld=[{"@type": "CollectionPage", "url": K.SITE + p2, "name": title2, "dateModified": D.as_of}])
    title = f"Stock Markets Compared: {len(mrows)} Markets, Returns & Breadth | {K.BRAND}"
    out["/markets/"] = K.page(
        path="/markets/", title=title, route="#macro/countries?" + U.rot_q(), seeds={"dash-ctryfamily": "summary"},
        desc=f"{len(mrows)} stock markets compared on cap-weighted returns, breadth and size, with sector tables and every company. Data as of {K.fmt_date(D.as_of)}.",
        h1="Stock markets compared", crumbs=[("Markets", "/markets/")], updated=D.as_of,
        body=K.table(["Market", "Companies", "Market cap", "1M", "6M", "1Y", "Above 50-day (cap-wt)"], mrows,
                     caption="Cap-weighted returns in local currency.") + '<p class="note">Sectors across markets: <a href="/sectors/">all sectors</a>.</p>',
        ld=[{"@type": "CollectionPage", "url": K.SITE + "/markets/", "name": title, "dateModified": D.as_of}])
    # global sectors
    srows = []
    for sec in SECTORS:
        g = sorted([c for c in prim if c["sec"] == sec], key=lambda c: -c["mcap"])
        if not g:
            continue
        p3 = f"/sectors/{K.slugify(sec)}/"
        srows.append([f'<a href="{p3}">{esc(sec)}</a>', f"{len(g):,}", K.fmt_scaled(sum(c["mcap"] for c in g)),
                      K.fmt_pct(wavg(g, "r_1m")), K.fmt_pct(wavg(g, "r_6m"))])
        per = []
        for region in sorted({c["region"] for c in g}, key=lambda r: -sum(c["mcap"] for c in g if c["region"] == r)):
            gg = [c for c in g if c["region"] == region]
            per.append([f'<a href="{mkt_url(region, sec)}">{esc(mkt_display(region))}</a>', f"{len(gg):,}", K.fmt_scaled(sum(c["mcap"] for c in gg)),
                        K.fmt_pct(wavg(gg, "r_6m")), K.fmt_pct(K.median([mval(c, "rev_g") for c in gg]), 0)])
        title3 = f"Largest {sec} Stocks Worldwide, by Market | {K.BRAND}"
        out[p3] = K.page(path=p3, title=title3, route="#rotation?" + U.rot_q(gics=sec), seeds=U.FACE_SEEDS["perf"],
                         desc=f"The largest {sec.lower()} companies across {len(per)} markets, and the sector by market: size, returns and growth. Data as of {K.fmt_date(D.as_of)}.",
                         h1=f"{sec} stocks worldwide", crumbs=[("Sectors", "/sectors/"), (sec, p3)], updated=D.as_of,
                         body=f'<h2 id="by-market">{esc(sec)} by market</h2>' + K.table(["Market", "Companies", "Market cap", "6M (cap-wt)", "Median revenue growth"], per)
                              + f'<h2 id="largest">The 50 largest {esc(sec.lower())} companies</h2>' + company_list_table(g[:50], pages, show_market=True),
                         ld=[{"@type": "CollectionPage", "url": K.SITE + p3, "name": title3, "dateModified": D.as_of}])
    out["/sectors/"] = K.page(path="/sectors/", title=f"Stock Market Sectors Worldwide | {K.BRAND}", route="#macro?" + U.rot_q(),
                              seeds={"dash-rotctrygridm": "med_fwd_pe"},
                              desc=f"The eleven GICS sectors across {len(by_mkt)} markets: size and cap-weighted returns. Data as of {K.fmt_date(D.as_of)}.",
                              h1="Sectors worldwide", crumbs=[("Sectors", "/sectors/")], updated=D.as_of,
                              body=K.table(["Sector", "Companies", "Market cap", "1M (cap-wt)", "6M (cap-wt)"], srows))
    return out


# ═══════════════════════════════ build ═══════════════════════════════
def other_files_estimate():
    """Files the rest of the public build ships (everything this module does not own)."""
    wp = ROOT / "web_public"
    if wp.is_dir():
        n = 0
        for dp, dn, fn in os.walk(wp):
            rel = os.path.relpath(dp, wp)
            if rel.split(os.sep)[0] in SEO_TOP:
                dn[:] = []
                continue
            n += len(fn)
        return n
    return 3000


def page_set(D, extra_budget=0):
    prim = [c for c in D.rows if not c["dup"] and fin(c["mcap"]) and c["mcap"] > 0]
    prio = sorted(prim, key=lambda c: (c["region"] == "China", -c["mcap"]))
    n_backlog = sum(1 for c in prim if c["bl"] and (c["bl"].get("k") or {}).get("rpo"))
    n_hubs = 1 + 22 + 11 * 22 + 11 + 1
    other = other_files_estimate()
    avail = SOFT_CAP - other - n_backlog - n_hubs - 40 - extra_budget
    chosen = prio[:max(0, avail)]
    print(f"seo_pages: budget {SOFT_CAP:,} − other {other:,} − backlog {n_backlog} − hubs ~{n_hubs} → {len(chosen):,} of {len(prio):,} company pages")
    return chosen, prio


def write_if_changed(out_dir, path, text, manifest, today, changed):
    rel = path.lstrip("/")
    fp = out_dir / rel / "index.html" if path.endswith("/") else out_dir / rel
    h = K.content_hash(text)
    old = manifest.get(path)
    if old and old[0] == h and fp.exists():
        return False
    fp.parent.mkdir(parents=True, exist_ok=True)
    tmp = fp.with_suffix(fp.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, fp)
    manifest[path] = [h, today]
    changed.append(path)
    return True


def build(force=False, only=None, out_dir=None):
    t0 = time.time()
    out_dir = Path(out_dir) if out_dir else SEO_DIR
    STATE.mkdir(parents=True, exist_ok=True)
    D = Data()
    chosen, prio = page_set(D, extra_budget=EXTRA_RESERVE)
    pages = {c["sym"] for c in chosen}
    man = jload(MANIFEST) if MANIFEST.exists() and not only else {"pages": {}}
    manifest = man.get("pages", {})
    today = dt.date.today().isoformat()
    changed, written = [], 0
    targets = [D.by[s] for s in only] if only else chosen
    n = 0
    for S in targets:
        if S["dup"]:
            continue
        try:
            P = pick_peers(D, S)
            html_ = company_page(D, S, P, pages, None)
        except Exception as e:                          # one bad row must not sink 15,000 pages
            print(f"seo_pages: WARN {S['sym']}: {type(e).__name__}: {e}")
            continue
        written += write_if_changed(out_dir, url_co(S), html_, manifest, today, changed)
        if S["bl"] and (S["bl"].get("k") or {}).get("rpo"):
            try:
                written += write_if_changed(out_dir, url_co(S) + "backlog/", backlog_page(D, S, pages), manifest, today, changed)
            except Exception as e:
                print(f"seo_pages: WARN backlog {S['sym']}: {type(e).__name__}: {e}")
        n += 1
        if n % 2000 == 0:
            print(f"seo_pages: {n:,} companies · {time.time() - t0:.0f}s")
    if not only:
        for path, text in market_pages(D, pages).items():
            written += write_if_changed(out_dir, path, text, manifest, today, changed)
        try:                                            # research + IPO families (pipeline/seo_extra.py), never fatal
            import seo_extra
            extra = seo_extra.pages(pages) or {}
            if len(extra) > EXTRA_RESERVE:
                print(f"seo_pages: WARN seo_extra returned {len(extra)} pages > reserve {EXTRA_RESERVE} — keeping the first {EXTRA_RESERVE}")
                extra = dict(list(extra.items())[:EXTRA_RESERVE])
            for path, text in extra.items():
                written += write_if_changed(out_dir, path, text, manifest, today, changed)
            print(f"seo_pages: {len(extra)} research/IPO pages")
        except ImportError:
            pass
        except Exception as e:
            print(f"seo_pages: WARN seo_extra failed ({type(e).__name__}: {e}) — research/IPO pages skipped")
        fam_stock, fam_failed = set(), set()            # /stock/… pages a family owns (seo_compute's ai-compute pages)
        for mod, call in (("seo_usecases", lambda m: m.pages(D, pages)), ("seo_macro", lambda m: m.pages(pages)),
                          ("seo_compute", lambda m: m.pages(D, pages)), ("seo_landscape", lambda m: m.pages(D, pages)),
                          ("seo_etfs", lambda m: m.pages(D, pages))):   # /etfs/ family, 7 files (2026-12-04)
            try:
                fam = call(__import__(mod)) or {}
                for path, text in fam.items():
                    written += write_if_changed(out_dir, path, text, manifest, today, changed)
                fam_stock |= {p for p in fam if p.startswith("/stock/")}
                print(f"seo_pages: {len(fam)} {mod} pages")
            except ImportError:
                pass
            except Exception as e:
                fam_failed.add(mod)
                print(f"seo_pages: WARN {mod} failed ({type(e).__name__}: {e}) — those pages skipped")
        css = out_dir / "assets" / K.css_name()
        if not css.exists():
            css.parent.mkdir(parents=True, exist_ok=True)
            for old in css.parent.glob("seo.*.css"):
                old.unlink()
            css.write_bytes(K.css_bytes())
        # drop pages that left the set (delisted, or trimmed by the budget)
        keep = set(manifest)
        live = {url_co(c) for c in chosen} | {url_co(c) + "backlog/" for c in chosen if c["bl"] and (c["bl"].get("k") or {}).get("rpo")}
        live |= {p for p in keep if not p.startswith("/stock/")} | fam_stock
        if "seo_compute" in fam_failed:                 # a failed run keeps last week's AI compute pages
            live |= {p for p in keep if p.endswith("/ai-compute/")}
        for p in list(manifest):
            if p.startswith("/stock/") and p not in live:
                fp = out_dir / p.lstrip("/") / "index.html"
                if fp.exists():
                    fp.unlink()
                    try:
                        fp.parent.rmdir()
                    except OSError:
                        pass
                del manifest[p]
        redirects = []
        for d, kept in sorted(D.kept_of.items()):
            if kept in pages and D.by[d]["slug"] != D.by[kept]["slug"]:
                redirects.append(f"/stock/{D.by[d]['slug']}/ /stock/{D.by[kept]['slug']}/ 301")
        man = {"as_of": D.as_of, "built": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "pages": manifest,
               "order": [c["sym"] for c in prio], "redirects": redirects[:1900],
               "n_company": len(chosen), "n_universe": len(prio)}
        tmp = MANIFEST.with_suffix(".tmp")
        tmp.write_text(json.dumps(man, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, MANIFEST)
    if changed and not only and out_dir == SEO_DIR:
        with open(CHANGED, "a", encoding="utf-8") as f:
            f.write("".join(K.SITE + p + "\n" for p in changed))
    print(f"seo_pages: built {n:,} companies · {written:,} files written · {len(changed):,} changed · {time.time() - t0:.0f}s → {out_dir}")
    return changed


# ═══════════════════════════════ publish ═══════════════════════════════
def switch_on():
    return SWITCH.exists() or os.environ.get("SEO_INDEX") == "1"


def due():
    if not MANIFEST.exists() or not SEO_DIR.is_dir():
        return True, "no pages built yet"
    man = jload(MANIFEST)
    try:
        built = dt.datetime.strptime(man["built"], "%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return True, "manifest unreadable"
    age = (dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) - built).days
    return (age >= REFRESH_DAYS, f"built {age} day(s) ago")


def count_files(d):
    return sum(len(fn) for _, _, fn in os.walk(d))


LIVE = ROOT / ".seo-pages-live"    # owner's go-live for the page families (localhost review first; created on his word)
EDGE_SRC = HERE / "seo_edge" / "functions"
EDGE_SIG = "pipeline/seo_edge"      # the installed composer names its source; anything else in functions/ is not ours
EDGE_ROUTES = {"version": 1, "include": ["/stock/*", "/markets", "/markets/*", "/sectors", "/sectors/*", "/ipos", "/ipos/*",
                                         "/research", "/research/*", "/screens", "/screens/*", "/scanners", "/scanners/*",
                                         "/macro", "/macro/*",
                                         "/api/usage"],   # the usage beacon (functions/api/usage.js, 2026-10-21)
               "exclude": []}


def edge_dst():
    return Path(os.environ.get("SEO_EDGE_DST") or (ROOT / "functions"))


def edge_ours(d):
    f = d / "[[path]].js"
    return f.exists() and EDGE_SIG in f.read_text(encoding="utf-8", errors="ignore")[:2000]


def edge_remove():
    d = edge_dst()
    if d.is_dir() and edge_ours(d) and len(list(d.iterdir())) == 1:
        shutil.rmtree(d)
        print(f"seo_pages: edge composer removed from {d}")


def edge_install(out):
    """The live app at every public URL: pipeline/seo_edge/functions → ./functions (wrangler pages deploy picks it up
    from the working directory) + _routes.json so ONLY the page families invoke it (assets stay plain and free)."""
    d = edge_dst()
    if d.exists() and not edge_ours(d):
        print(f"seo_pages: WARN {d} exists and is not the SEO composer — not touching it; pages ship static")
        return False
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(EDGE_SRC, d)
    (out / "_routes.json").write_text(json.dumps(EDGE_ROUTES), encoding="utf-8")
    print(f"seo_pages: edge composer installed at {d} (+ _routes.json: {len(EDGE_ROUTES['include'])} prefixes)")
    return True


def publish(out):
    out = Path(out)
    if not switch_on():
        print("seo_pages: OFF (no .seo-index) — no SEO pages in this build")
        edge_remove()
        return 0
    if not LIVE.exists() and os.environ.get("SEO_PAGES_LIVE") != "1":
        print("seo_pages: built for localhost review only — not in the public build until .seo-pages-live exists")
        edge_remove()
        return 0
    want, why = due()
    if want or os.environ.get("SEO_PAGES_FORCE") == "1":
        print(f"seo_pages: refreshing ({why})")
        try:
            build()
        except Exception as e:
            print(f"seo_pages: WARN build failed ({type(e).__name__}: {e}) — publishing the previous pages")
    if not MANIFEST.exists() or not SEO_DIR.is_dir():
        print("seo_pages: WARN no pages to publish")
        return 0
    man = jload(MANIFEST)
    other = count_files(out)
    n_seo = count_files(SEO_DIR)
    over = other + n_seo + 60 - SOFT_CAP          # + sitemaps, robots, llms, redirects
    skip = set()
    if over > 0:                                  # the rest of the site grew: trim the lowest-priority company pages
        # `order` is the whole priority universe; its tail has no pages (fixed 2026-11-24: the old loop skipped those
        # missing folders and removed nothing). Walk up from the bottom, skip only folders that exist, and count the
        # files each one really drops (company page + backlog/ + ai-compute/) until the overshoot is covered.
        dropped = 0
        for sym in reversed(man.get("order") or []):
            if dropped >= over:
                break
            rel = "stock/" + sym_slug(sym)
            nf = count_files(SEO_DIR / rel)
            if nf:
                skip.add(rel)
                dropped += nf
        print(f"seo_pages: WARN over the file budget by {over} — trimmed {len(skip)} lowest-priority company pages ({dropped} files)")
        if dropped < over:
            print(f"seo_pages: WARN still {over - dropped} files over the soft cap after trimming every company page")
    n = 0
    for dp, dn, fn in os.walk(SEO_DIR):
        rel = os.path.relpath(dp, SEO_DIR)
        if rel != "." and any(rel == s or rel.startswith(s + os.sep) for s in skip):
            dn[:] = []
            continue
        tdir = out / rel if rel != "." else out
        tdir.mkdir(parents=True, exist_ok=True)
        for f in fn:
            if f.endswith(".tmp"):
                continue
            src, dst = Path(dp) / f, tdir / f
            try:
                if dst.exists():
                    dst.unlink()
                os.link(src, dst)
            except OSError:
                shutil.copy2(src, dst)
            n += 1
    # sitemaps: one file per market (company + backlog pages), one for hubs; seo_public.py writes the index
    sm = out / "sitemaps"
    sm.mkdir(exist_ok=True)
    pages = man.get("pages") or {}
    groups = defaultdict(list)
    for p, (h, lastmod) in pages.items():
        parts = p.strip("/").split("/")
        if parts[0] == "stock" and len(parts) >= 2 and ("stock/" + parts[1]) in skip:
            continue
        groups["companies" if parts[0] == "stock" else "hubs"].append((p, lastmod))
    try:                                          # the report PDF + Excel model (/downloads/, stable URLs; seo_compute.py)
        import seo_compute
        files = seo_compute.sitemap_files(out)
        if files:
            groups["files"] = files
    except Exception as e:
        print(f"seo_pages: WARN download sitemap skipped ({type(e).__name__}: {e})")
    try:                                          # the sector reports' PDF + workbook (seo_landscape.py), into the same file
        import seo_landscape
        seen = {p for p, _ in groups.get("files", [])}
        more = [f for f in seo_landscape.sitemap_files(out) if f[0] not in seen]
        if more:
            groups["files"] = list(groups.get("files", [])) + more
    except Exception as e:
        print(f"seo_pages: WARN sector report sitemap skipped ({type(e).__name__}: {e})")
    for g, lst in groups.items():
        for i in range(0, len(lst), 40000):
            chunk = sorted(lst)[i:i + 40000]
            name = f"{g}-{i // 40000 + 1}.xml"
            (sm / name).write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                   + "".join(f"<url><loc>{K.SITE}{p}</loc><lastmod>{lm}</lastmod></url>\n" for p, lm in chunk)
                                   + "</urlset>\n", encoding="utf-8")
    red = man.get("redirects") or []
    if red:
        rp = out / "_redirects"
        prev = rp.read_text(encoding="utf-8") if rp.exists() else ""
        rp.write_text(prev + ("" if not prev or prev.endswith("\n") else "\n") + "/stock/ /markets/ 301\n" + "\n".join(red) + "\n", encoding="utf-8")
    (out / "llms.txt").write_text(llms_txt(man), encoding="utf-8")
    if EDGE_SRC.is_dir():
        edge_install(out)
    print(f"seo_pages: published {n:,} files ({len(pages):,} pages, {len(red)} redirects) into {out} · total files now {count_files(out):,}")
    return n


def llms_reports():
    """The research reports' llms.txt entries with their files (pipeline/seo_compute.py: the AI compute report;
    pipeline/seo_landscape.py: one per sector landscape); never fatal."""
    out = ""
    for mod in ("seo_compute", "seo_landscape"):
        try:
            out += __import__(mod).llms_entry() or ""
        except Exception:
            pass
    return out


def llms_txt(man):
    n = man.get("n_company") or 0
    return f"""# {K.BRAND}

> Free, evidence-first stock research across 22 markets: competitor analysis, valuation read as what the price implies
> versus what the business delivers, SEC backlog (remaining performance obligations), company bonds, IPOs and sector
> rotation. Every probability is a measured historical base rate; models are validated out of sample and their
> failures are published. No fair values, price targets or analyst ratings. Data as of {man.get('as_of', '')}.

## Where things are

- [Markets]({K.SITE}/markets/): 22 stock markets compared; each market page lists its sectors and largest companies.
- [Sectors]({K.SITE}/sectors/): the eleven GICS sectors across markets.
- Company pages ({n:,}): {K.SITE}/stock/<ticker>/ — ticker lowercased, dots as dashes (for example
  {K.SITE}/stock/crwv/ for CoreWeave, {K.SITE}/stock/d05-si/ for DBS Group, {K.SITE}/stock/7203-t/ for Toyota).
  Each has key facts, named competitors, a measured peer set with ranks against the peer median, competitor charts,
  financial history, and links to the live views.
- Backlog pages: {K.SITE}/stock/<ticker>/backlog/ — remaining performance obligations from SEC filings: size, growth,
  coverage, conversion, book-to-bill and disclosed counterparties.
- [Research]({K.SITE}/research/): every model on the platform with its out-of-sample validation verdict — including
  the ones that failed — and the evidence behind it (what was tested, sample sizes, live record).
{llms_reports()}- [ETFs]({K.SITE}/etfs/): 5,850 US-listed ETFs and ETNs compared on total return, cost, yield, flows and risk;
  lists of the largest, best 1-year return, lowest cost, highest yield, biggest inflows and leveraged-ETF decay.
- [IPOs]({K.SITE}/ipos/): upcoming and recent IPOs in seven markets with grey-market premiums where they trade, and
  IPO statistics by year since 2021.
- [Compare markets]({K.SITE}/markets/compare/): 22 markets by P/E, P/B, EV/sales, growth, margins, ROIC, ROIC minus WACC,
  returns and more — overall and by sector (e.g. {K.SITE}/markets/compare/forward-pe/).
- [Stock screens]({K.SITE}/screens/): per market — lowest forward P/E, highest free cash flow and shareholder yield, fastest
  revenue growth, best 6-month performance, closest to the 52-week high, highest ROIC minus WACC.
- [Scanners]({K.SITE}/scanners/): levels, pre-open gaps, moving averages, swing setups, candlestick and chart patterns,
  volume climaxes, options — each with its measured out-of-sample record.
- [Macro]({K.SITE}/macro/): currencies, risk gauges, commodities, crypto and corporate bond markets by country.
- [About and method]({K.SITE}/about/): how the numbers are made and validated.
- Interactive app: {K.SITE}/ (JavaScript; the pages above carry the same numbers as plain HTML).

## How to read the numbers

- Req g: the revenue growth a year, for seven years, that today's enterprise value requires at the company's cost of capital.
- Delivered g: the growth the company actually delivered. Hurdle = Req g minus delivered (negative = the price already allows for a slowdown).
- ROIC minus WACC: return on invested capital less the cost of capital, in percentage points.
- Peer sets follow measured co-movement and industry, as described on each page.

## Use

Quote figures with a link to the page and its "data as of" date. Research and education only, not investment advice.
"""


def status():
    if not MANIFEST.exists():
        print("seo_pages: no build yet")
        return
    man = jload(MANIFEST)
    pages = man.get("pages") or {}
    print(f"seo_pages: built {man.get('built')} · data as of {man.get('as_of')} · {len(pages):,} pages "
          f"({man.get('n_company'):,} companies of {man.get('n_universe'):,}) · {count_files(SEO_DIR):,} files · switch {'ON' if switch_on() else 'OFF'}")
    w, why = due()
    print(f"seo_pages: refresh {'due' if w else 'not due'} ({why}) · pending IndexNow URLs: "
          f"{sum(1 for _ in open(CHANGED)) if CHANGED.exists() else 0:,}")


def main(argv):
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd")
    b = sp.add_parser("build")
    b.add_argument("--force", action="store_true")
    b.add_argument("--only", default="")
    b.add_argument("--out", default="")
    p = sp.add_parser("publish")
    p.add_argument("out")
    sp.add_parser("status")
    a = ap.parse_args(argv[1:])
    if a.cmd == "build":
        build(force=a.force, only=[s for s in a.only.split(",") if s] or None, out_dir=a.out or None)
    elif a.cmd == "publish":
        publish(a.out)
    elif a.cmd == "status":
        status()
    else:
        ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
