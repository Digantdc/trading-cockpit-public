#!/usr/bin/env python3
"""seo_extra.py — research and IPO pages for the crawlable site (2026-10-20).

Two page families beside seo_pages.py's company, market and sector pages, built only from data the site already
publishes, as plain HTML with no JavaScript (answer-engine crawlers do not run scripts):

  /research/              every model in the Model Hub with the verdict its validation review gave: how many
                          passed, failed or await validation, one table row per model
  /research/<slug>/       one model: the question it tries to answer, the verdict exactly as the hub states it,
                          what it predicts, the validation evidence, the live forward record, limitations, FAQ, and
                          a deep link into the hub (#mrm/<id>). Source: web/data/mrm_models.json ONLY — the hub's
                          public feed; never MODEL_CARD.json or the docs behind it.
  /ipos/                  upcoming and recent IPOs across the IPO monitor's markets, per-market counts, IPOs per
                          year since 2021 (web/data/ipo.json + web/data/ipo_history.json)
  /ipos/<market>/         the same for one market, plus its year-by-year history and its filed pipeline

seo_pages.build() calls pages(company_pages) and writes what comes back; company_pages is the set of cockpit
symbols that have a /stock/ page (a dict {symbol: slug or URL} works too), and only those are linked.
Every page is built inside its own try/except, so one bad record never sinks the rest.

Rules: factual and comparative only — no buy/sell wording, no price targets, fair values, upside or consensus
aggregates; every number is read from the data files ("n/a" when missing); jargon is defined where it is used.
Python 3.9-compatible (the nightly may run /usr/bin/python3): no match, no X | Y, no backslashes in f-string braces.

CLI preview (no network):
  python3 pipeline/seo_extra.py <out_dir> [--link-companies]
    writes <out_dir>/<path>/index.html for every page, checks each one (parses, JSON-LD is valid JSON, size,
    title/description length, unique titles) and prints a summary. --link-companies links IPOs to /stock/ pages
    using every primary cockpit listing (rotation.json minus dup_lines.json) as a stand-in for the build's set.
"""
from __future__ import annotations

import datetime as dt
import html.parser
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import seo_kit as K  # noqa: E402
from seo_kit import esc, fin  # noqa: E402

try:                      # seo_pages owns the URL scheme (company and market slugs); identical fallbacks if it cannot load
    from seo_pages import WEB, clean_name, jload, mkt_display, mkt_slug, sym_slug  # noqa: E402
except Exception:         # pragma: no cover — keeps the preview CLI working on its own
    WEB = ROOT / "web" / "data"

    def jload(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def mkt_display(region):
        return {"UK": "United Kingdom", "Korea": "South Korea"}.get(region, region or "United States")

    def mkt_slug(region):
        return K.slugify(mkt_display(region))

    def sym_slug(sym):
        return K.slugify(sym.replace(".", "-"))

    def clean_name(n):
        return (n or "").strip()

TITLE_MAX = 65
DESC_MAX = 160


# ═══════════════════════════════ shared helpers ═══════════════════════════════
def _date(s):
    try:
        return dt.date.fromisoformat(str(s)[:10])
    except Exception:
        return None


def _cut(s, n):
    """s shortened to at most n characters at a word boundary."""
    s = str(s or "")
    if len(s) <= n:
        return s
    c = s[:n + 1].rsplit(" ", 1)[0].rstrip(" ,;:—–-")
    return c or s[:n]


def fit_title(core):
    """'<core> | Trading Cockpit' when it fits in 65 characters, else the core alone (cut at a word if needed)."""
    full = f"{core} | {K.BRAND}"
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


def _end(s):
    """s with a closing full stop (kept as is when it already ends a sentence); leading space is kept."""
    s = (s or "").rstrip()
    return s if not s or s[-1] in ".!?…" else s + "."


def _cap(s):
    s = (s or "").strip()
    return s[:1].upper() + s[1:] if s else s


def mk_prose(mk):
    """'the United States' in running text; other market names as they are."""
    return "the " + mk if mk in ("United States", "United Kingdom", "Netherlands") else mk


def facts_html(items):
    return '<ul class="facts">' + "".join(f"<li>{x}</li>" for x in items if x) + "</ul>"


def ul(items):
    items = [x for x in items if x]
    return ("<ul>" + "".join(f"<li>{x}</li>" for x in items) + "</ul>") if items else ""


def faq_html(faq):
    """Visible FAQ; the FAQPage JSON-LD (faq_ld) carries the identical question and answer text."""
    return ('<h2 id="faq">Questions</h2><dl class="faq">'
            + "".join(f"<dt>{esc(q)}</dt><dd>{esc(a)}</dd>" for q, a in faq) + "</dl>")


def faq_ld(faq):
    return {"@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]}


def plural(n, word, many=None):
    return f"{n:,} {word if n == 1 else (many or word + 's')}"


def _pct0(v):
    return "n/a" if not fin(v) else f"{v:.0f}%"


def _warn(msg):
    print(f"seo_extra: WARN {msg}")


# ═══════════════════════════════ research family ═══════════════════════════════
MRM_FEED = "mrm_models.json"

# id → (H1: the question the model tries to answer, in plain English; title core, ≤ 47 characters so the brand fits).
# Each one restates the feed's own summary.problem; a model the map does not know falls back to that text.
QUESTIONS = {
    "M-001": ("Can a model find stocks likely to gain 150% or more in 12 months?",
              "Moonshot Odds: Can a Model Find +150% Stocks?"),
    "M-002": ("What growth and return on capital does a stock's price already require?",
              "Reverse DCF: What Growth Is Priced In?"),
    "M-003": ("What does a stock's price imply under eight valuation lenses, and do those reads predict returns?",
              "Do Valuation Lens Reads Predict Returns?"),
    "M-004": ("Is a stock's option implied volatility rich, cheap or event-distorted right now?",
              "Options Vol Tags: Rich or Cheap Volatility?"),
    "M-005": ("Which option structure, expiry and strikes express a volatility view, and what does it cost?",
              "Options Picks: Structure Selector Tested"),
    "M-006": ("Are a stock's options pricing more volatility than the stock is forecast to deliver?",
              "Option Lenses: Is Volatility Overpriced?"),
    "M-007": ("Do stocks make 2-standard-deviation moves more often than far out-of-the-money options price in?",
              "Wing Pricing: How Often Do 2-SD Moves Happen?"),
    "M-008": ("Which multi-leg option structures are priced away from what the stock's own moves deliver?",
              "Option Strategy Board: Priced vs Realised"),
    "M-009": ("How accurately does the Option Pricer turn option prices into implied volatility, Greeks and dividends?",
              "Option Pricer: Accuracy of IV and Greeks"),
    "M-010": ("Does dealer gamma positioning show whether market makers will dampen or amplify a move?",
              "Dealer Gamma (GEX): Does It Predict Moves?"),
    "M-011": ("Can a daily screen pick stocks that touch +10% within 10 sessions more often than chance?",
              "Daily Picks Screen: +10% Hit Rates Tested"),
    "M-012": ("When a stock retests a prior high or low, how often does the level break within 10 sessions?",
              "High/Low Retests: How Often Do Levels Break?"),
    "M-013": ("Do stocks that gap down 3–8% in an uptrend recover, and do big gap-ups fade?",
              "Gap-Downs in an Uptrend: Do They Recover?"),
    "M-014": ("Does a 0–100 swing setup score predict which stocks rise over the next 10 sessions?",
              "Swing Setup Score: Does It Predict Returns?"),
    "M-015": ("Do classic chart patterns such as flags, triangles and cups beat matched controls?",
              "Do Chart Patterns Work? A 36-Cell Backtest"),
    "M-016": ("Do candlestick patterns such as the hammer predict returns against matched controls?",
              "Do Candlestick Patterns Work? 15 Tests"),
    "M-017": ("Do moving-average stacks and support or resistance tests predict trend continuation?",
              "Moving-Average Stacks: Do They Predict Trends?"),
    "M-018": ("What happens after a stock prints record trading volume?",
              "Record Volume Days: What Happens Next?"),
    "M-019": ("Which method best forecasts a stock's realised volatility over 5, 21 and 63 trading days?",
              "Forecasting Realised Volatility: EWMA vs HAR"),
    "M-020": ("Can price and volume data predict a 40% crash within 12 months?",
              "Can a Model Predict a 40% Stock Crash?"),
    "M-021": ("Can any stock ranking make a +5% target, 1.5×ATR stop swing plan profitable?",
              "Swing Target Odds: Can a +5% Plan Pay?"),
    "M-022": ("Can a model rank which liquid US stocks beat the rest over the next 21 sessions?",
              "Swing Excess-Return Ranker: 21-Session Test"),
    "M-023": ("Can a model pick the US stocks that gain most overnight, from close to next open?",
              "Next-Day Ranker: Overnight Returns Tested"),
    "M-024": ("Which US companies are positioned to be paid by the AI build-out's bottlenecks?",
              "AI Bottleneck Beneficiaries: Shadow Model"),
    "M-025": ("What are the odds the US market turns risk-off within 21 sessions?",
              "Regime Model: Odds of a Risk-Off Month"),
    "M-026": ("How big will a US stock's earnings-day move be, compared with what options imply?",
              "Earnings Moves and IV Crush: Model Test"),
    "M-027": ("Can ranking US stocks within their sector beat 12-1 momentum over 12 months?",
              "Sector-Routed Ranker vs 12-1 Momentum"),
    "M-028": ("Can any rule predict which of 22 stock markets will beat the world next quarter?",
              "Country Rotation: Can Rankings Beat the World?"),
}

GROUPS = {   # verdict group: (result label for tables, order)
    "fit": ("Passed: fit for purpose", 0),
    "conditions": ("Passed with conditions or for limited use", 1),
    "failed": ("Failed", 2),
    "pending": ("Not yet validated", 3),
    "unrated": ("Not rated", 4),
}

SECTIONS = [("conceptual_soundness", "Is the design sound?"), ("data_quality", "Data quality"),
            ("backtesting", "Backtest"), ("benchmarking", "Against simple benchmarks"),
            ("replication", "Independent replication"), ("sensitivity", "Sensitivity"),
            ("calibration", "Calibration"), ("monitoring", "Monitoring")]   # governance/implementation left out

STAGE = {"production": "Production", "research": "Research", "context-only": "Context only", "retired": "Retired"}

GLOSSARY = [   # (term, regex on the page's visible text, plain-English definition): listed under "Terms" when used
    ("Out-of-sample", r"out[- ]of[- ]sample|\bOOS\b|\bOOT\b|\bOOF\b",
     "results measured on data the model never saw while it was built or tuned."),
    ("Walk-forward", r"walk[- ]forward|\bWF\b",
     "the model is refit on data up to a date and tested on the period after it, then the window rolls forward, so every test is out of sample."),
    ("Hold-out", r"hold[- ]?out", "a slice of data set aside and used once, for the final test."),
    ("AUC", r"\bAUC\b", "area under the ROC curve: how well a score ranks cases that happened above cases that did not; 0.5 is a coin flip, 1.0 is perfect."),
    ("Rank IC", r"\bIC\b|rank IC|information coefficient",
     "information coefficient: the rank correlation between a model's scores and the returns that followed; 0 means no skill."),
    ("Brier score", r"\bBrier\b", "the mean squared error of probability forecasts; lower is better."),
    ("Base rate", r"base[- ]rate", "how often the outcome happens with no model at all."),
    ("Precision@k", r"precision|prec@", "the share of the top k names on a list that met the target."),
    ("Percentage points (pp)", r"\d\s?pp\b|\bpp\b", "the plain difference between two percentages: 12% against 10% is 2 pp."),
    ("Basis points (bp)", r"\d\s?bp\b", "hundredths of a percentage point: 25 bp is 0.25%."),
    ("Standard error (s.e.)", r"\bs\.e\.|standard error",
     "the typical size of the error in an estimate; a result more than 2 standard errors from zero is unlikely to be luck."),
    ("Confidence interval", r"\bCI\b|confidence interval|\[[-−+]?\d",
     "the range that likely contains the true value (95% unless stated); [a, b] on this page is that range."),
    ("SPY", r"\bSPY\b", "the SPDR S&P 500 ETF, the US market benchmark used here."),
    ("ATR", r"\bATR", "average true range: a stock's typical daily price range, often expressed as a percentage of its price."),
    ("Shadow", r"\bshadow\b", "scored and tracked on paper only; no list is published and nothing is acted on."),
    ("BH correction", r"\bBH\b|Benjamini",
     "the Benjamini–Hochberg adjustment for running many tests at once, so chance hits are not counted as findings."),
    ("QLIKE", r"QLIKE", "a loss score for volatility forecasts that punishes under-forecasting; lower is better."),
    ("Diebold–Mariano test", r"\bDM\b|Diebold", "a test of whether one forecast is significantly more accurate than another."),
    ("Implied volatility (IV)", r"\bIV\d*\b|implied vol", "the volatility that an option's price implies."),
    ("VRP", r"\bVRP\b", "volatility risk premium: implied volatility minus the volatility later realised."),
    ("12-1 momentum", r"12-1 momentum", "the return over the past 12 months, leaving out the most recent month."),
    ("Equal-weighted (EW)", r"\bEW\b|equal[- ]weight", "every name counts the same, whatever its size."),
    ("Point-in-time (PIT)", r"\bPIT\b|point[- ]in[- ]time",
     "using only data that was available on each date, so a backtest cannot see the future."),
    ("Survivorship", r"survivor", "a sample that leaves out companies that later delisted, which flatters historical results."),
    ("Empirical-Bayes pooling", r"\bEB[- ]|empirical[- ]Bayes",
     "small samples are pulled toward the group average, so one lucky run does not dominate."),
    ("HAR and EWMA", r"\bHAR\b|EWMA",
     "two volatility forecasters: HAR blends daily, weekly and monthly realised volatility; EWMA weights the most recent days most."),
    ("Open interest (OI)", r"\bOI\b|open interest", "the number of option contracts outstanding."),
    ("Dealer gamma (GEX)", r"\bGEX\b|\bgamma\b",
     "an estimate of how much stock option dealers must buy or sell as the price moves to stay hedged."),
    ("PSI", r"\bPSI\b", "population stability index: how far today's inputs have drifted from those the model was built on."),
    ("MAE", r"\bMAE\b", "mean absolute error: the average size of a forecast miss."),
    ("Calibration", r"calibrat", "whether predicted probabilities match how often things actually happen."),
]

# ── sanitising feed text for a public, indexed page ──
# The feed is already public, but its prose cites repository files and, in a few places, personal sizing;
# those are trimmed so the pages carry the findings, not the plumbing.
_PATH_RE = re.compile(r"(?<![\w@])(?:[\w.-]+/)+[\w.-]+\.(?:md|py|jsonl|json|csv|sh|js|parquet|txt|log|pkl|yaml|yml|ipynb|html)\b")
_DOC_RE = re.compile(r"(?<![\w@/])[\w-]+\.(?:md|py|sh|js|ipynb)\b")
_DATA_RE = re.compile(r"(?<![\w@/])([\w-]+)\.(?:jsonl|json|csv|parquet|pkl)\b")
_BANNED = re.compile(r"fair[- ]?value|price target|upside (?:column|to)|analyst consensus|consensus (?:target|rating|estimate)"
                     r"|yahoo|\$\s?\d[\d,.]*\s?k\b|materiality figure", re.I)


def clean(s) -> str:
    if not isinstance(s, str):
        return ""
    t = _PATH_RE.sub("", s)
    t = _DOC_RE.sub("", t)
    t = _DATA_RE.sub(lambda m: m.group(1).replace("_", " "), t)
    # personal context → neutral wording (the pages describe the models, not anyone's book)
    t = re.sub(r"\bDigant's own watchlists\b", "curated watchlists", t)
    t = re.sub(r"\bDigant's\b", "the owner's", t)
    t = re.sub(r"\bDigant\b", "the owner", t)
    t = re.sub(r"\bthe owner's (?:own )?plan\b", "the tested plan", t)
    t = re.sub(r"\bthe owner's own\b", "a", t)
    t = re.sub(r"\bthe owner's\b", "a", t)
    t = re.sub(r"\b25% (?=(?:momentum|speculative|swing|sleeve))", "", t)
    # internal work-lane labels and repository wording
    t = re.sub(r"(^|[.!?]\s+)Lane [A-Z]\d+'s\s+", r"\1The ", t)
    t = re.sub(r"\bLane [A-Z]\d+'s\s+", "the ", t)
    t = re.sub(r"\(Lane [A-Z]\d+:\s*", "(", t)
    t = re.sub(r"\bthis codebase\b", "this platform", t)
    # tidy what a removed file reference leaves behind
    t = re.sub(r"\b(?:see|per|in|from|via)\s+(?=[);,]|$)", "", t)
    t = re.sub(r"\(\s*[;,:]?\s*\)", "", t)
    t = re.sub(r"\(\s*[;,]\s*", "(", t)
    t = re.sub(r"\s*[;,]\s*\)", ")", t)
    t = re.sub(r"\s{2,}", " ", t)
    t = re.sub(r"\s+([,;:.)])", r"\1", t)
    return t.strip(" ;,")


def clean_text(s) -> str:
    """clean() for one prose field; a sentence that trips the banned list is dropped, not the whole field."""
    c = clean(s)
    if not _BANNED.search(c):
        return c
    return " ".join(x for x in re.split(r"(?<=[.!?])\s+", c) if not _BANNED.search(x)).strip()


def clean_list(lst, limit=None):
    out = []
    for x in lst or []:
        if not isinstance(x, str) or _BANNED.search(x):
            continue
        c = clean(x)
        if c and c not in out:
            out.append(c)
    return out[:limit] if limit else out


def sentences(s, limit=420):
    """Leading whole sentences of s, up to about `limit` characters."""
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'“(])", s or "")
    out = ""
    for p in parts:
        if out and len(out) + 1 + len(p) > limit:
            break
        out = (out + " " + p).strip()
    return out if out else _cut(s, limit)


def model_name(m):
    n = clean(m.get("name") or m.get("id") or "")
    return re.sub(r"\s*\([^()]*fair[- ]?value[^()]*\)", "", n, flags=re.I).strip() or str(m.get("id"))


def headline(m):
    """The verdict as the hub's own verdict strip leads with it, else the validation rating, verbatim."""
    vs = m.get("verdict_strip")
    if isinstance(vs, str) and vs.strip():
        h = vs.split(" · ")[0].strip()
        if h:
            return h
    v = m.get("validation") or {}
    return str(v.get("rating") or (v.get("summary") or {}).get("rating") or (m.get("scorecard") or {}).get("rating_full") or "n/a")


def verdict_group(h):
    u = (h or "").upper().strip()
    if u.startswith("NOT FIT") or u.startswith("NOT RELIABLE"):
        return "failed"
    if u.startswith("NOT VALIDATED"):
        return "pending"
    if u.startswith("FIT FOR PURPOSE") and "CONDITION" not in u and "LIMITED" not in u:
        return "fit"
    if u.startswith("FIT") or u.startswith("SOUND"):
        return "conditions"
    return "unrated"


def verdict_word(h):
    """'NOT FIT (Use A: …)' → 'NOT FIT'; 'FIT FOR LIMITED USE — CONTEXT ONLY' → 'FIT FOR LIMITED USE'."""
    return re.split(r"\s+[—(;:]|\s+-\s+", (h or "").strip())[0].strip() or "n/a"


def _known(v):
    """A stated period or design ('none' is a statement: no out-of-sample test); 'not stated' and blanks are not."""
    return isinstance(v, str) and bool(v.strip()) and v.strip().lower() not in ("not stated", "n/a", "null")


def _st(v):
    return v.strip() if _known(v) else "not stated"


def fallback_question(m):
    p = clean((m.get("summary") or {}).get("problem"))
    if "?" in p:
        p = p[:p.index("?") + 1]
    p = re.sub(r"^Not which stock — which OPTION\.\s*", "", p)
    if len(p) > 140:
        p = _cut(p, 138).rstrip("?") + "?"
    return p or model_name(m)


def fmt_mval(v, unit):
    if not fin(v):
        return "n/a"
    u = (unit or "").strip()
    if u == "%":
        return f"{v:,.2f}%"
    if u == "pp":
        return f"{v:+,.2f} pp"
    if u == "bp":
        return f"{v:+,.1f} bp"
    if u in ("x", "×"):
        return f"{v:,.2f}×"
    if u == "vol pts":
        return f"{v:+,.2f} vol pts"
    if u == "days":
        return f"{v:,.0f} day" + ("" if v == 1 else "s")
    if abs(v) >= 100:
        return f"{v:,.0f}"
    return f"{v:.4g}"


def _ci(ci, unit):
    if isinstance(ci, (list, tuple)) and len(ci) == 2 and fin(ci[0]) and fin(ci[1]):
        u = (unit or "").strip()
        if u == "%":
            return f"[{ci[0]:,.2f}%, {ci[1]:,.2f}%]"
        return f"[{ci[0]:.4g}, {ci[1]:.4g}]" + (f" {u}" if u else "")
    return "n/a"


def _vs(v):
    if fin(v):
        return f"{v:.4g}"
    return clean(v) if isinstance(v, str) else "n/a"


def metric_rows(sc, labels):
    rows = []
    cand = [sc.get("primary")] + list(sc.get("secondary") or [])
    for i, r in enumerate(cand):
        if not isinstance(r, dict) or not r.get("measurable") or not fin(r.get("value")):
            continue
        lab = str(labels.get(r.get("key")) or r.get("key") or "metric")
        rows.append([esc(lab) + (" <span class=\"note\">(headline)</span>" if i == 0 else ""),
                     esc(clean(r.get("window")) or "n/a"), esc(_vs(r.get("vs")) or "n/a"),
                     esc(fmt_mval(r.get("value"), r.get("unit"))), esc(_ci(r.get("ci"), r.get("unit")))])
    return rows


def live_text(lv):
    """The forward record of a model that publishes lists, in plain sentences (definitions: policy.metric_standard.live)."""
    if not isinstance(lv, dict):
        return ""
    tot, mat, h = lv.get("vintages_total"), lv.get("vintages_matured"), lv.get("h")
    if not fin(tot) or tot <= 0 or not fin(h):
        return ""
    hs = f"{int(h)}-session"
    if not fin(mat) or mat <= 0:
        nm = lv.get("next_matures")
        return (f"Forward record: {plural(int(tot), 'published list')} {'is' if tot == 1 else 'are'} being tracked against SPY; "
                f"none has reached its {hs} horizon yet" + (f" (the first matures on {K.fmt_date(nm)})" if nm else "") + ".")
    out = [f"Forward record: {int(mat):,} of {plural(int(tot), 'published list')} "
           f"{'has reached its' if mat == 1 else 'have reached their'} {hs} horizon."]
    ex, se = lv.get("excess_h_mean"), lv.get("excess_h_se")
    if fin(ex):
        out.append(f"Average pick return minus SPY's over the same dates: {ex:+.2f} percentage points"
                   + (f" (standard error {se:.2f})" if fin(se) else "") + ".")
    if fin(lv.get("hit_h")):
        out.append(f"{lv['hit_h'] * 100:.0f}% of the matured picks beat SPY over the horizon.")
    if fin(lv.get("ic_h")):
        out.append(f"Mean rank IC of the matured lists: {lv['ic_h']:+.3f}.")
    return " ".join(out)


def glossary_html(text):
    used = [(t, d) for t, rx, d in GLOSSARY if re.search(rx, text)]
    if not used:
        return ""
    return ('<h2 id="terms">Terms used on this page</h2><ul>'
            + "".join(f"<li><b>{esc(t)}</b>: {esc(d)}</li>" for t, d in used) + "</ul>")


def _visible(html_):
    return re.sub(r"<[^>]+>", " ", html_)


def model_entry(m, used_slugs):
    mid = str(m.get("id"))
    name = model_name(m)
    q, short = QUESTIONS.get(mid, (None, None))
    q = q or fallback_question(m)
    short = short or _cut(name, 47)
    slug = K.slugify(m.get("slug") or name) or K.slugify(mid)
    if slug in used_slugs:
        slug = f"{slug}-{K.slugify(mid)}"
    used_slugs.add(slug)
    v = m.get("validation") or {}
    head = headline(m)
    vdate = v.get("date") or (v.get("summary") or {}).get("date") or (m.get("cadence") or {}).get("last_validation")
    st_kind = str(m.get("status_kind") or "")
    stage = STAGE.get(st_kind) or _cap(clean(m.get("status"))) or "n/a"
    return {"id": mid, "name": name, "q": q, "short": short, "slug": slug, "path": f"/research/{slug}/",
            "head": head, "group": verdict_group(head), "vdate": vdate, "stage": stage}


def model_page(e, m, labels, as_of, n_models):
    s = m.get("summary") or {}
    v = m.get("validation") or {}
    vs = v.get("summary") or {}
    dv = m.get("development") or {}
    ds = dv.get("summary") or {}
    sc = m.get("scorecard") or {}
    name, mid, head = e["name"], e["id"], e["head"]
    period = sc.get("period") or {}
    train, test, oos = period.get("train"), period.get("test"), period.get("oos")
    horizon = clean(s.get("horizon")) or clean(sc.get("horizon_text")) or "n/a"
    universe = clean(s.get("universe")) or "n/a"
    perf = [(clean(p[0]), clean(p[1])) for p in (s.get("perf") or [])
            if isinstance(p, (list, tuple)) and len(p) >= 2 and not _BANNED.search(" ".join(map(str, p[:2])))]
    perf = [p for p in perf if p[0] and p[1]]
    status = _cap(clean(m.get("status"))) or e["stage"]
    lv = sc.get("live") or (m.get("perf_std") or {}).get("live")
    live = live_text(lv)
    rating_full = str(v.get("rating") or "")
    vword = verdict_word(head)
    tested = _known(train) or _known(test)

    # ── answer first: the key facts as sentences ──
    facts = [f"<b>Verdict:</b> {esc(name)} ({esc(mid)}) is rated “{esc(head)}” in its validation review dated "
             f"{esc(K.fmt_date(e['vdate']) or 'n/a')}."]
    for lab, val in perf[:2]:
        facts.append(f"<b>Key result:</b> {esc(lab)}: {esc(_end(val))}")
    if tested:
        facts.append(f"<b>How it was tested:</b> training data {esc(_st(train))}, test data {esc(_st(test))}; out-of-sample "
                     f"design (how it was checked on data it never saw while being built): {esc(_end(_st(oos)))}")
    else:
        facts.append("<b>How it was tested:</b> the record does not state separate training and test periods"
                     + (f"; out-of-sample design: {esc(oos.strip())}." if _known(oos) else "."))
    facts.append(f"<b>Horizon:</b> {esc(_end(horizon))} <b>Coverage:</b> {esc(_end(universe))}")
    if live:
        facts.append(esc(live))
    facts.append(f"<b>Stage:</b> {esc(_end(status))} Version {esc(m.get('version') or 'n/a')}; the hub record is as of "
                 f"{esc(K.fmt_date(as_of))}.")

    body = [facts_html(facts)]

    # ── the verdict ──
    vtext = clean_text(vs.get("verdict"))
    leads = bool(vtext) and vtext.upper().startswith(vword.upper())     # the review's text already opens with the rating
    body.append('<h2 id="verdict">The verdict</h2>')
    if leads:
        body.append(f"<p><b>{esc(vtext[:len(vword)])}</b>{esc(_end(vtext[len(vword):]))}</p>")
    else:
        body.append(f"<p><b>{esc(_end(head))}</b>" + (f" {esc(_end(vtext))}" if vtext else "") + "</p>")
    if rating_full and rating_full != head:
        body.append(f'<p class="note">The validation record also states the rating as “{esc(rating_full)}”.</p>')
    dverdict = clean_text(ds.get("verdict"))
    if dverdict:
        body.append(f"<p>Development summary: {esc(_end(dverdict))}</p>")
    may, mustnot = clean_list(vs.get("may_use"), 6), clean_list(vs.get("must_not"), 6)
    if may or mustnot:
        body.append('<div class="grid2">'
                    + (f"<div><h3>What the review allows</h3>{ul([esc(x) for x in may])}</div>" if may else "")
                    + (f"<div><h3>What the review rules out</h3>{ul([esc(x) for x in mustnot])}</div>" if mustnot else "")
                    + "</div>")

    # ── what it predicts ──
    feats = [clean(f) for f in (s.get("features") or []) if isinstance(f, str)]
    rows = [["Question it answers", esc(clean_text(s.get("problem")) or e["q"])],
            ["Method", esc(clean(s.get("method_name")) or "n/a")],
            ["How it works", esc(clean_text(s.get("method")) or "n/a")],
            ["Inputs", esc(", ".join(f for f in feats if f) or clean(s.get("inputs_short")) or "n/a")],
            ["Output", esc(clean_text(s.get("output")) or clean(s.get("output_short")) or "n/a")],
            ["Horizon", esc(horizon)],
            ["Coverage", esc(universe)],
            ["Markets", esc(", ".join(str(r) for r in (s.get("region") or []) if r) or "n/a")],
            ["Model type", esc(clean(s.get("class_label")) or "n/a")],
            ["Stage", esc(status)],
            ["Version", esc(f"{m.get('version') or 'n/a'}, first recorded {K.fmt_date(m.get('created')) or 'n/a'}")]]
    body.append('<h2 id="predicts">What it predicts</h2>' + K.table(["Item", "Detail"], rows, left_cols=2))

    # ── validation evidence ──
    body.append('<h2 id="evidence">Validation evidence</h2>')
    if tested or _known(oos):
        body.append(f"<p>Training data: {esc(_end(_st(train)))} Test data: {esc(_end(_st(test)))} "
                    f"Out-of-sample design: {esc(_end(_st(oos)))}</p>")
    ev = []
    for x in ds.get("evidence") or []:
        if not isinstance(x, dict) or _BANNED.search(json.dumps(x, ensure_ascii=False)):
            continue
        lab, val = clean(x.get("label")), clean(str(x.get("value")) if x.get("value") is not None else "")
        if lab and val:
            ev.append([esc(lab), esc(val), esc(clean(str(x.get("vs") or "")) or "n/a"), esc(clean(x.get("note")) or "")])
    if ev:
        body.append(K.table(["Measure", "Result", "Compared with", "Note"], ev, left_cols=4,
                            caption="Headline results from the model's development record, as the hub publishes them."))
    elif perf:
        body.append(K.table(["Measure", "Result"], [[esc(a), esc(b)] for a, b in perf], left_cols=2,
                            caption="Headline results as the hub publishes them."))
    mr = metric_rows(sc, labels)
    if mr:
        body.append(K.table(["Metric", "Sample / window", "Compared with", "Value", "Range (CI)"], mr, left_cols=3,
                            caption="The hub's standard metrics for this model class (only those the record measured)."))
    if live:
        body.append(f"<p>{esc(live)}</p>")
    secs = [(lab, clean_text((v.get("sections") or {}).get(k))) for k, lab in SECTIONS]
    secs = [(lab, t) for lab, t in secs if t]
    if secs:
        body.append("<h3>What the validation review found</h3>"
                    + "".join(f"<p><b>{esc(_end(lab))}</b> {esc(_end(t))}</p>" for lab, t in secs))

    # ── limitations ──
    lim = clean_list(dv.get("limitations"), 6) or clean_list(ds.get("caveats"), 6) or clean_list(vs.get("top_findings"), 6)
    if lim:
        body.append('<h2 id="limits">Limitations</h2>' + ul([esc(x) for x in lim]))

    # ── FAQ: answers strictly from the feed ──
    faq = []
    vd = K.fmt_date(e["vdate"]) or "n/a"
    if leads:
        a1 = f"Its validation review dated {vd} rated it {sentences(vtext, 420)}"
    else:
        a1 = f"Its validation review dated {vd} rated it {_end(head)}" + (f" {sentences(vtext, 380)}" if vtext else "")
    faq.append((f"Is the {name} validated?", _end(a1)))
    out_txt = clean_text(s.get("output")) or clean(s.get("output_short"))
    if out_txt:
        faq.append((f"What does the {name} predict?",
                    f"It answers: {_end(clean_text(s.get('problem')) or e['q'])} Output: {_end(out_txt)} Horizon: {_end(horizon)} "
                    f"Coverage: {_end(universe)}"))
    if tested or _known(oos) or perf:
        a3 = []
        if tested or _known(oos):
            a3.append(f"Training data {_st(train)}, test data {_st(test)}, out-of-sample design: {_end(_st(oos))}")
        if perf:
            a3.append(_end("; ".join(f"{a}: {b}" for a, b in perf[:3])))
        if live:
            a3.append(live)
        faq.append((f"How was the {name} tested?", " ".join(a3)))
    body.append(faq_html(faq))

    body.append(f'<p class="note">Source: the Model Hub\'s public model register, as of {esc(K.fmt_date(as_of))}. The '
                f'<a href="/#mrm/{quote(mid, safe="")}">{esc(mid)} page in the live Model Hub</a> carries the full development '
                f'and validation record, monitoring and open decisions. <a href="/research/">All {n_models} models and their verdicts</a>.</p>')
    body.append(glossary_html(_visible("\n".join(body))))

    title = fit_title(e["short"])
    pick = next((p for p in perf if re.search(r"\d", p[1])), perf[0] if perf else None)   # a result with a number in it
    num = _end(f"{pick[0]}: {pick[1]}") if pick else f"Reviewed {K.fmt_date(e['vdate'])}."
    desc = fit_desc(f"{vword}: {_cut(num, 110)}",
                    (f"Verdict, evidence and limits of the {name} ({mid}).", f"Verdict, evidence and limits of {mid}.",
                     "Verdict, evidence and limits."))
    url = K.SITE + e["path"]
    ld = [{"@type": "TechArticle", "@id": url + "#article", "headline": _cut(e["q"], 110), "name": title,
           "description": desc, "url": url, "dateModified": as_of, "inLanguage": "en",
           "about": {"@type": "Thing", "name": name},
           "isPartOf": {"@type": "WebSite", "name": K.BRAND, "url": K.SITE + "/"},
           "publisher": {"@type": "Organization", "name": K.BRAND, "url": K.SITE + "/"}},
          faq_ld(faq)]
    ctas = (f'<div class="ctas"><a class="btn pri" href="/#mrm/{quote(mid, safe="")}">Open {esc(mid)} in the live Model Hub</a>'
            f'<a class="btn" href="/research/">All {n_models} models and verdicts</a></div>')
    lede = f"{esc(name)} ({esc(mid)}). Short answer: the hub rates it <b>{esc(vword)}</b>."
    return K.page(path=e["path"], title=title, desc=desc, h1=e["q"], body="\n".join(body),
                  crumbs=[("Research", "/research/"), (name, e["path"])], ld=ld, updated=as_of, lede=lede, ctas=ctas)


def reports_html():
    """The "Reports" block on /research/ with each report's files (pipeline/seo_compute.py: the AI compute economics
    report; pipeline/seo_landscape.py adds one entry per sector landscape to its list); never fatal."""
    try:
        import seo_compute
        block = seo_compute.reports_html() or ""
    except Exception:
        block = ""
    try:
        import seo_landscape
        return seo_landscape.reports_html(block)
    except Exception:
        return block


def research_index(entries, D, as_of):
    n = len(entries)
    cnt = Counter(e["group"] for e in entries)
    heads = Counter(verdict_word(e["head"]) for e in entries if e["group"] == "failed")
    n_nr, n_nf = heads.get("NOT RELIABLE", 0), heads.get("NOT FIT", 0)
    passed = cnt["fit"] + cnt["conditions"]
    by = defaultdict(list)
    for e in entries:
        by[e["group"]].append(e)
    lede = (f"Of the <b>{n}</b> models in the Model Hub as of {esc(K.fmt_date(as_of))}, <b>{passed}</b> passed validation "
            f"in some form ({cnt['fit']} rated fit for purpose and {cnt['conditions']} fit only with conditions or for limited use), "
            f"<b>{cnt['failed']}</b> failed ({n_nr} rated not reliable, {n_nf} not fit) and <b>{cnt['pending']}</b> "
            f"{'is' if cnt['pending'] == 1 else 'are'} not yet validated. Failures stay on the record with their evidence.")
    if cnt["unrated"]:
        lede += f" {cnt['unrated']} carry no rating."
    names = lambda g: ", ".join(e["name"] for e in by[g])   # noqa: E731
    facts = [f"The Model Hub records <b>{n}</b> quantitative models; each has a development record and a validation review "
             f"that rates it, and this page lists every one with that rating as of {esc(K.fmt_date(as_of))}."]
    if by["fit"]:
        facts.append(f"<b>{cnt['fit']}</b> {'is' if cnt['fit'] == 1 else 'are'} rated fit for purpose: {esc(names('fit'))}.")
    if by["conditions"]:
        facts.append(f"<b>{cnt['conditions']}</b> are rated fit only with conditions or for limited use, such as context "
                     f"rather than a trading signal: {esc(names('conditions'))}.")
    if by["failed"]:
        facts.append(f"<b>{cnt['failed']}</b> failed validation ({n_nr} not reliable, {n_nf} not fit): {esc(names('failed'))}.")
    if by["pending"]:
        facts.append(f"<b>{cnt['pending']}</b> {'has' if cnt['pending'] == 1 else 'have'} no passing verdict yet (not validated): "
                     f"{esc(names('pending'))}.")
    dated = [e for e in entries if _date(e["vdate"])]
    if dated:
        last = max(_date(e["vdate"]) for e in dated)
        newest = [e for e in dated if _date(e["vdate"]) == last]
        facts.append(f"The most recent {'review is' if len(newest) == 1 else 'reviews are'} dated {esc(K.fmt_date(last.isoformat()))}: "
                     + "; ".join(f"{esc(e['name'])} ({esc(verdict_word(e['head']))})" for e in newest) + ".")
    order = sorted(entries, key=lambda e: (GROUPS[e["group"]][1], e["id"]))
    rows = [[f'<a href="{e["path"]}">{esc(e["name"])}</a> <span class="note">{esc(e["id"])}</span>', esc(e["q"]),
             esc(GROUPS[e["group"]][0]), esc(e["head"]), esc(e["stage"]), esc(K.fmt_date(e["vdate"]) or "n/a")] for e in order]
    tools = [m for m in D.get("models") or [] if isinstance(m, dict) and (m.get("classification") or {}).get("class") == "tool"
             and "private" not in str(m.get("status") or "").lower()]
    body = [facts_html(facts), reports_html(),
            '<h2 id="models">Every model and its verdict</h2>',
            K.table(["Model", "What it tries to answer", "Result", "Verdict as recorded", "Stage", "Reviewed"], rows, left_cols=5,
                    caption="Sorted by result, then model number. The verdict column is the hub's wording, unedited."),
            '<h2 id="scale">How the verdicts read</h2>',
            ul(["<b>Fit for purpose</b>: the review found the model reliable for its stated use.",
                "<b>Fit with conditions / for limited use</b>: usable only as the review describes, often as context rather than a "
                "trading signal, with open conditions to close.",
                "<b>Not reliable / not fit</b>: the evidence did not support the stated use; the model is retired, shown as context "
                "only, or scored in shadow (tracked on paper, never acted on).",
                "<b>Not validated</b>: the arithmetic may be checked, but the forward claim has not been tested yet."])]
    if tools:
        body.append(f'<p class="note">The hub also reviews {plural(len(tools), "tool")} (data pipelines, calculators and reports) '
                    f'that make no forecast and are not rated; they are listed in the <a href="/#mrm/tools">live Model Hub</a>.</p>')
    faq = [("How many trading models passed validation?",
            f"{passed} of {n}: {cnt['fit']} rated fit for purpose and {cnt['conditions']} fit with conditions or for limited use. "
            f"{cnt['failed']} failed ({n_nr} not reliable, {n_nf} not fit) and {cnt['pending']} are not yet validated, per the "
            f"Model Hub as of {K.fmt_date(as_of)}.")]
    if by["failed"]:
        faq.append(("Which models failed validation?",
                    "; ".join(f"{e['name']} ({verdict_word(e['head'])})" for e in by["failed"]) + "."))
    rd = ((D.get("policy") or {}).get("definitions") or {}).get("ratings")
    if isinstance(rd, str) and rd.strip():
        scale = clean(re.split(r"(?<=[A-Z])\.\s", rd.strip(), maxsplit=1)[0]).rstrip(".")
        extra = sorted({verdict_word(e["head"]) for e in entries} - {x.strip() for x in re.split(r"[·/]", scale)} - {"n/a"})
        faq.append(("What rating scale does the validation review use?",
                    f"The hub's policy names the ratings {scale}." + (f" The recorded verdicts also use {', '.join(extra)}." if extra else "")))
    body.append(faq_html(faq))
    title = fit_title(f"Trading Model Validation Results: {n} Models")
    desc = fit_desc(f"{passed} of {n} trading models passed validation, {cnt['failed']} failed and {cnt['pending']} are not yet "
                    f"validated.", f"Verdicts, evidence and limits for each, as of {K.fmt_date(as_of)}.")
    ld = [{"@type": "CollectionPage", "url": K.SITE + "/research/", "name": title, "description": desc, "dateModified": as_of},
          {"@type": "ItemList", "name": "Model validation verdicts", "numberOfItems": n,
           "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": K.SITE + e["path"], "name": e["name"]}
                               for i, e in enumerate(order)]},
          faq_ld(faq)]
    ctas = ('<div class="ctas"><a class="btn pri" href="/#mrm/home">Open the live Model Hub</a>'
            '<a class="btn" href="/#mrm/scorecard">Scorecard: every model on one page</a></div>')
    return K.page(path="/research/", title=title, desc=desc, h1="Trading model research: what passed validation and what failed",
                  body="\n".join(body), crumbs=[("Research", "/research/")], ld=ld, updated=as_of, lede=lede, ctas=ctas)


def research_pages(company_pages=None):
    D = jload(WEB / MRM_FEED)
    as_of = str(D.get("as_of") or D.get("run_date") or dt.date.today().isoformat())[:10]
    labels = (((D.get("policy") or {}).get("metric_standard") or {}).get("key_labels") or {})
    models = []
    for m in D.get("models") or []:
        if not isinstance(m, dict) or not m.get("id"):
            continue
        cls = (m.get("classification") or {}).get("class")
        if cls != "model" and not str(m["id"]).startswith("M-"):
            continue                                   # tools make no forecast and carry no rating
        if "private" in str(m.get("status") or "").lower():
            continue
        models.append(m)
    used, entries, pages_ = set(), [], {}
    for m in models:
        try:
            entries.append((model_entry(m, used), m))
        except Exception as ex:
            _warn(f"research entry {m.get('id')}: {type(ex).__name__}: {ex}")
    out = {}
    try:
        out["/research/"] = research_index([e for e, _ in entries], D, as_of)
    except Exception as ex:
        _warn(f"research index: {type(ex).__name__}: {ex}")
    for e, m in entries:
        try:
            pages_[e["path"]] = model_page(e, m, labels, as_of, len(entries))
        except Exception as ex:
            _warn(f"research page {e['id']}: {type(ex).__name__}: {ex}")
    out.update(pages_)
    return out


# ═══════════════════════════════ IPO family ═══════════════════════════════
IPO_FEED = "ipo.json"
IPO_HIST = "ipo_history.json"
IPO_MARKETS = ["United States", "India", "Hong Kong", "Japan", "Taiwan", "Korea", "China"]   # the monitor's order
UPCOMING = ("open", "closed", "allotted", "approved")
ST_LABEL = {"filed": "Filed", "approved": "Approved", "open": "Open", "closed": "Closed", "allotted": "Allotted",
            "listed": "Listed", "withdrawn": "Withdrawn", "postponed": "Postponed"}
ST_MEAN = [("Filed", "registration filed; no terms or date yet."),
           ("Approved", "cleared to list (effective registration, red-herring prospectus or exchange approval); books not open yet."),
           ("Open", "books open: subscription or book-building is in progress."),
           ("Closed", "books closed; pricing or allotment pending."),
           ("Allotted", "shares allotted to applicants; listing pending."),
           ("Listed", "trading; prices after listing are TradingView's."),
           ("Withdrawn", "deal pulled.")]
EV_WORD = {"open": "books open", "close": "books close", "allot": "allotment", "list": "listing", "price": "pricing",
           "lockup": "lock-up ends"}
TV_SUFFIX = {"NASDAQ": ("",), "NYSE": ("",), "AMEX": ("",), "NYSEARCA": ("",), "NSE": (".NS",), "BSE": (".BO", ".NS"),
             "TSE": (".T",), "HKEX": (".HK",), "KRX": (".KS", ".KQ"), "TWSE": (".TW",), "TPEX": (".TWO", ".TW"),
             "SSE": (".SS",), "SZSE": (".SZ",), "BJSE": (".BJ",)}


SIZE_SANITY_X = 10   # a listing cannot raise more than the whole company is worth at its offer price; 10× leaves room
#                      for market caps that count only the traded float. Beyond it the size is a source error → n/a.


def hist_size_ok(usd, mcap, since):
    """ipo_history rows carry TODAY's market cap; the cap at the offer is today's ÷ (1 + return since offer)."""
    if not fin(usd) or not fin(mcap) or mcap <= 0 or not fin(since) or since <= -0.999:
        return True
    return usd <= SIZE_SANITY_X * mcap / (1 + since)


def bad_note(n):
    if not n:
        return ""
    return (f" {plural(n, 'deal size')} larger than {SIZE_SANITY_X} times the company's value at its offer price "
            f"{'is' if n == 1 else 'are'} treated as {'a source error' if n == 1 else 'source errors'} and left out of the totals.")


def deal_usd(r):
    """A live row's deal size in USD, unless it exceeds 10× the market cap the feed restates at the issue price."""
    usd, mc = r.get("deal_size_usd"), r.get("mcap_usd")
    if not fin(usd):
        return None
    if fin(mc) and mc > 0 and usd > SIZE_SANITY_X * mc:
        return None
    return usd


def _money(v, ccy):
    if not fin(v):
        return "n/a"
    sym = K.CCY_SYM.get(ccy, (ccy + " ") if ccy else "")
    d = 0 if (ccy in ("JPY", "KRW") or float(v).is_integer() or abs(v) >= 1000) else 2
    return f"{sym}{v:,.{d}f}"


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


def company_url(r, pmap):
    """/stock/ page of a LISTED IPO when the build made one: TradingView EXCH:TICKER → the cockpit's suffixed symbol."""
    if not pmap:
        return None
    ts = str(r.get("tv_symbol") or "")
    if ":" in ts:
        ex, t = ts.split(":", 1)
    else:
        ex, t = str(r.get("exchange") or ""), str(r.get("ticker") or "")
    ex, t = ex.upper().strip(), t.upper().strip()
    if not t:
        return None
    if ex == "HKEX":
        t = t.zfill(4)
    for suf in TV_SUFFIX.get(ex, ()):
        cands = [t + suf] + ([t.replace(".", "-"), t.replace("-", ".")] if suf == "" else [])
        for c in cands:
            if c in pmap:
                return pmap[c]
    return None


def deal_name_html(r, pmap=None, link=False):
    en = str(r.get("name_en") or "").strip()
    nat = str(r.get("name") or "").strip()
    base = clean_name(en or nat) or str(r.get("ticker") or "n/a")
    url = company_url(r, pmap) if link else None
    h = f'<a href="{esc(url)}">{esc(base)}</a>' if url else esc(base)
    if en and nat and nat != en:
        h += f' <span class="note">{esc(nat)}</span>'
    return h


def deal_name(r):
    en = str(r.get("name_en") or "").strip()
    return clean_name(en or str(r.get("name") or "").strip()) or str(r.get("ticker") or "n/a")


def exch_cell(r):
    ex, t = r.get("exchange"), r.get("ticker")
    board = r.get("board")
    s = " · ".join(str(x) for x in (ex, t) if x)
    if board in ("sme", "gem"):
        s += " (SME)" if board == "sme" else " (GEM)"
    return esc(s or "n/a")


def band_cell(r):
    ccy = r.get("currency")
    ip, lo, hi = r.get("issue_price"), r.get("price_lo"), r.get("price_hi")
    if fin(ip):
        return esc(_money(ip, ccy))
    if fin(lo) and fin(hi) and lo != hi:
        return esc(f"{_money(lo, ccy)}–{_money(hi, ccy)}")
    if fin(lo) or fin(hi):
        return esc(_money(lo if fin(lo) else hi, ccy))
    return "n/a"


def size_cell(r):
    usd = deal_usd(r)
    return esc(K.fmt_scaled(usd, "USD")) if fin(usd) else "n/a"


def gmp_cell(r):
    g = r.get("gmp")
    if not isinstance(g, dict) or g.get("quoted") is False:
        return "n/a"
    if fin(g.get("pct")):
        s = K.fmt_pct(g["pct"], 1)
        if fin(g.get("value")):
            s = f"{_money(g['value'], r.get('currency'))} ({s})"
        return esc(s)
    if fin(g.get("value")):
        return esc(_money(g["value"], r.get("currency")))
    return "n/a"


def demand_cell(r):
    sub = r.get("sub") if isinstance(r.get("sub"), dict) else {}
    if fin(sub.get("total")):
        return esc(f"subscribed {sub['total']:,.2f}×")
    d = r.get("demand") if isinstance(r.get("demand"), dict) else {}
    if fin(d.get("oversub_x")):
        return esc(f"public offer {d['oversub_x']:,.1f}× oversubscribed")
    if fin(d.get("inst_competition_x")):
        s = f"institutional {d['inst_competition_x']:,.0f}×"
        if fin(d.get("public_competition_x")):
            s += f", public {d['public_competition_x']:,.0f}×"
        return esc(s)
    if fin(d.get("public_competition_x")):
        return esc(f"public {d['public_competition_x']:,.0f}×")
    if fin(d.get("lottery_rate_pct")):
        return esc(f"lottery hit rate {d['lottery_rate_pct']:.3f}%")
    p = r.get("pre_price") if isinstance(r.get("pre_price"), dict) else {}
    if fin(p.get("value")):
        return esc(f"pre-listing price {_money(p['value'], r.get('currency'))}")
    return "n/a"


def next_step(r):
    """('books close: 20 Oct 2026', date) — the deal's next dated step, or its listing day."""
    ne = r.get("next_event") if isinstance(r.get("next_event"), dict) else {}
    what, when = ne.get("what"), ne.get("date")
    if not when:
        lst = (r.get("dates") or {}).get("list")
        if lst and r.get("status") != "listed":
            what, when = "list", lst
    d = _date(when)
    if not d:
        return ("date not set", None)
    ds = ("week of " + K.fmt_date(when)) if r.get("date_precision") == "week" else K.fmt_date(when)
    return (f"{EV_WORD.get(what, what or 'next step')}: {ds}", d)


def list_day(r):
    return _date((r.get("dates") or {}).get("list"))


class IpoData:
    def __init__(self):
        self.feed = jload(WEB / IPO_FEED)
        self.as_of = str(self.feed.get("as_of") or dt.date.today().isoformat())[:10]
        self.d0 = _date(self.as_of) or dt.date.today()
        allrows = [r for r in self.feed.get("rows") or [] if isinstance(r, dict)]
        self.n_spac = sum(1 for r in allrows if r.get("is_spac"))
        self.rows = [r for r in allrows if not r.get("is_spac")]       # the live tab hides SPACs by default; so do these pages
        self.stats = self.feed.get("stats") or {}
        self.hist_as_of, self.hrows, self.h_spac, self.h_bad = None, [], 0, []
        try:
            H = jload(WEB / IPO_HIST)
            self.hist_as_of = str(H.get("as_of") or "")[:10] or None
            ix = {c: i for i, c in enumerate(H.get("cols") or []) if isinstance(c, str)}

            def g(a, k):
                i = ix.get(k)
                return a[i] if i is not None and i < len(a) else None

            # IPO v3 (2026-10-20): ipo_perf.json carries split-corrected day 1 / since offer (history's since_ret is
            # last ÷ offer, wrong after any split or bonus issue: LIC −59% vs −17%); prefer it row by row when present
            perf = {}
            try:
                P = jload(WEB / "ipo_perf.json")
                pix = {c: i for i, c in enumerate(P.get("cols") or []) if isinstance(c, str)}
                for pr in P.get("rows") or []:
                    if isinstance(pr, list) and pr:
                        perf[pr[0]] = {k: (pr[pix[k]] if pix.get(k) is not None and pix[k] < len(pr) else None)
                                       for k in ("d1", "since")}
            except Exception:                                  # noqa: BLE001 — no perf file: the history values stand
                perf = {}
            for a in H.get("rows") or []:
                if not isinstance(a, list):
                    continue
                ld = _date(g(a, "list_date"))
                if not ld:
                    continue
                if g(a, "is_spac") is True:
                    self.h_spac += 1
                    continue
                usd = g(a, "deal_size_usd") if fin(g(a, "deal_size_usd")) else None
                pv = perf.get(g(a, "id")) or {}
                since = pv["since"] if fin(pv.get("since")) else (g(a, "since_ret") if fin(g(a, "since_ret")) else None)
                bad = usd is not None and not hist_size_ok(usd, g(a, "mcap_usd"), since)
                if bad:
                    self.h_bad.append({"id": g(a, "id"), "name": g(a, "name"), "market": g(a, "market"), "year": ld.year,
                                       "usd": usd, "mcap_usd": g(a, "mcap_usd")})
                self.hrows.append({"market": g(a, "market"), "year": ld.year, "ld": ld, "board": g(a, "board"),
                                   "usd": None if bad else usd, "bad": bad,
                                   "d1": pv["d1"] if fin(pv.get("d1")) else (g(a, "day1_ret") if fin(g(a, "day1_ret")) else None),
                                   "since": since})
            if self.h_bad:
                _warn(f"ipo history: {len(self.h_bad)} deal size(s) above {SIZE_SANITY_X}x the company's value at the offer "
                      f"left out of the totals: " + ", ".join(f"{b['id']} ${b['usd'] / 1e9:,.1f} bn" for b in self.h_bad[:6]))
        except Exception as ex:
            _warn(f"ipo history unreadable ({type(ex).__name__}: {ex}) — history tables left out")
        present = set(r.get("market") for r in self.rows) | set(r["market"] for r in self.hrows)
        self.markets = [m for m in IPO_MARKETS if m in present]
        self.years = sorted(set(r["year"] for r in self.hrows))

    def live(self, market=None):
        return [r for r in self.rows if market is None or r.get("market") == market]

    def upcoming(self, market=None, days=30):
        out = []
        for r in self.live(market):
            st = r.get("status")
            if st not in UPCOMING:
                continue
            lab, d = next_step(r)
            if st in ("open", "closed", "allotted"):
                out.append((d or self.d0, r))
                continue
            if d is None:
                continue
            lo = -6 if r.get("date_precision") == "week" else 0
            if lo <= (d - self.d0).days <= days:
                out.append((d, r))
        out.sort(key=lambda x: (x[0], -(deal_usd(x[1]) or 0), deal_name(x[1])))
        return [r for _, r in out]

    def recent(self, market=None, days=30):
        out = []
        for r in self.live(market):
            if r.get("status") != "listed":
                continue
            d = list_day(r)
            if d and 0 <= (self.d0 - d).days <= days:
                out.append((d, r))
        out.sort(key=lambda x: (x[0], deal_usd(x[1]) or 0), reverse=True)
        return [r for _, r in out]

    def status_counts(self, market=None):
        return Counter(r.get("status") for r in self.live(market))

    def hist(self, market=None, year=None):
        return [r for r in self.hrows if (market is None or r["market"] == market) and (year is None or r["year"] == year)]


def ystats(rows):
    sized = [r["usd"] for r in rows if fin(r.get("usd"))]
    d1 = [r["d1"] * 100 for r in rows if fin(r.get("d1"))]
    sn = [r["since"] * 100 for r in rows if fin(r.get("since"))]
    return {"n": len(rows), "sized": len(sized), "usd": sum(sized), "med_deal": K.median(sized),
            "d1n": len(d1), "med_d1": K.median(d1), "sn": len(sn),
            "above": (sum(1 for v in sn if v > 0) / len(sn) * 100) if sn else None, "med_since": K.median(sn),
            "sme": sum(1 for r in rows if r.get("board") in ("sme", "gem"))}


def recent_stats(rows):
    sn = [r["listing"]["since_ret"] for r in rows if isinstance(r.get("listing"), dict) and fin(r["listing"].get("since_ret"))]
    return {"n": len(rows), "sn": len(sn), "above": (sum(1 for v in sn if v > 0) / len(sn) * 100) if sn else None,
            "med": K.median(sn)}


def ipo_url(market):
    return f"/ipos/{mkt_slug(market)}/"


def tab_link(page, market=None):
    return "/#ipo" + (f"/{page}" if page else "") + (f"?m={quote(market)}" if market else "")


def status_sentence(c, label):
    parts = []
    for key, txt in (("open", "open for subscription"), ("approved", "approved and awaiting their offer"),
                     ("closed", "closed"), ("allotted", "allotted"), ("listed", "recently listed"),
                     ("filed", "filed"), ("withdrawn", "withdrawn"), ("postponed", "postponed")):
        if c.get(key):
            parts.append(f"{c[key]:,} {txt}")
    if not parts:
        return ""
    body = ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1]
    return f"{label}: {body}."


def upcoming_table(D, rows, pmap, show_market):
    gm = any(gmp_cell(r) != "n/a" for r in rows)
    dm = any(demand_cell(r) != "n/a" for r in rows)
    head = ["Company"] + (["Market"] if show_market else []) + ["Exchange · ticker", "Status", "Next step",
                                                               "Price band / issue price", "Deal size"]
    head += (["GMP"] if gm else []) + (["Demand"] if dm else [])
    body = []
    for r in rows:
        row = [deal_name_html(r)]
        if show_market:
            mk = r.get("market")
            row.append(f'<a href="{ipo_url(mk)}">{esc(mkt_display(mk))}</a>' if mk in D.markets else esc(mk or "n/a"))
        row += [exch_cell(r), esc(ST_LABEL.get(r.get("status"), r.get("status") or "n/a")), esc(next_step(r)[0]),
                band_cell(r), size_cell(r)]
        if gm:
            row.append(gmp_cell(r))
        if dm:
            row.append(demand_cell(r))
        body.append(row)
    return K.table([esc(h) for h in head], body, left_cols=(5 if show_market else 4))


def recent_table(D, rows, pmap, show_market):
    head = ["Company"] + (["Market"] if show_market else []) + ["Exchange · ticker", "Listed", "Issue price", "Deal size",
                                                               "First-day move", "Since offer", "Last close"]
    body = []
    for r in rows:
        L = r.get("listing") if isinstance(r.get("listing"), dict) else {}
        row = [deal_name_html(r, pmap, link=True)]
        if show_market:
            mk = r.get("market")
            row.append(f'<a href="{ipo_url(mk)}">{esc(mkt_display(mk))}</a>' if mk in D.markets else esc(mk or "n/a"))
        last = L.get("last")
        row += [exch_cell(r), esc(K.fmt_date((r.get("dates") or {}).get("list")) or "n/a"), band_cell(r), size_cell(r),
                f'<span class="{K.signed_cls(L.get("day1_ret"))}">{esc(K.fmt_pct(L.get("day1_ret"), 1))}</span>',
                f'<span class="{K.signed_cls(L.get("since_ret"))}">{esc(K.fmt_pct(L.get("since_ret"), 1))}</span>',
                esc(_money(last, r.get("currency")) + (f" ({K.fmt_date(L.get('last_asof'))})" if fin(last) and L.get("last_asof") else ""))]
        body.append(row)
    return K.table([esc(h) for h in head], body, left_cols=(3 if show_market else 2))


def history_table(D, market):
    rows, cy = [], D.d0.year
    any_sme = False
    for y in D.years:
        st = ystats(D.hist(market, y))
        if not st["n"]:
            continue
        any_sme = any_sme or st["sme"] > 0
        rows.append((y, st))
    if not rows:
        return "", []
    head = ["Year", "IPOs", "Raised (USD)", "Median deal", "Median first-day move", "Above offer now", "Median since offer"]
    if any_sme:
        head.insert(2, "On SME/GEM boards")
    body = []
    for y, st in rows:
        lab = f"{y} to {K.fmt_date(D.hist_as_of or D.as_of)}" if y == cy else str(y)
        cells = [esc(lab), f"{st['n']:,}"]
        if any_sme:
            cells.append(f"{st['sme']:,}")
        cells += [esc(K.fmt_scaled(st["usd"], "USD")) + (f' <span class="note">({st["sized"]:,} sized)</span>' if st["sized"] < st["n"] else ""),
                  esc(K.fmt_scaled(st["med_deal"], "USD")),
                  esc(K.fmt_pct(st["med_d1"], 1)) + f' <span class="note">(n={st["d1n"]:,})</span>',
                  esc(_pct0(st["above"])) + f' <span class="note">(n={st["sn"]:,})</span>',
                  esc(K.fmt_pct(st["med_since"], 1))]
        body.append(cells)
    nbad = sum(1 for r in D.hist(market) if r.get("bad"))
    cap = ("Medians, not means: half the listings did better than each figure, half worse. First-day move = first close against "
           "the offer price; since offer = latest TradingView close against the offer price; 'above offer now' = share of listings "
           "with a price that trade above it. SPACs are left out.")
    return K.table([esc(h) for h in head], body, caption=esc(cap + bad_note(nbad))), rows


def legend_html(gmp=False, demand=False):
    items = [f"<b>{esc(a)}</b>: {esc(b)}" for a, b in ST_MEAN]
    items.append("<b>Price band / issue price</b>: the range the shares are offered in, or the final offer price once set.")
    items.append("<b>Deal size</b>: shares offered × offer price (band midpoint until priced; India at the band top; China's "
                 "planned raise until priced), in US dollars.")
    if gmp:
        items.append("<b>GMP</b> (grey-market premium): the unofficial premium, over the top of the price band, at which dealers "
                     "quote the shares before they list. Indicative only, never an official price.")
    if demand:
        items.append("<b>Demand</b>: how many times the shares on offer were bid for (subscription or oversubscription), or the "
                     "market's own measure (Korea: institutional demand-forecast competition; China: online lottery hit rate, "
                     "lower is hotter; Taiwan: Emerging Stock Board price before listing).")
    items.append("<b>SPACs</b> (blank-cheque shells that list to buy a company later) are left out, as on the live tab.")
    return '<h2 id="legend">How to read these tables</h2>' + ul(items)


def ipo_hub(D, pmap):
    d0, cy = D.d0, D.d0.year
    up = D.upcoming(None, 30)
    rec = D.recent(None, 30)
    c = D.status_counts()
    st_all = ystats(D.hist())
    full_years = [y for y in D.years if y < cy]
    by_year = {y: ystats(D.hist(None, y)) for y in D.years}
    busiest = max(full_years, key=lambda y: by_year[y]["n"]) if full_years else None
    ytd = [r for r in D.hist(None, cy) if r["ld"] <= d0]
    prev_same = [r for r in D.hist(None, cy - 1) if (r["ld"].month, r["ld"].day) <= (d0.month, d0.day)]
    n14 = [r for r in up if next_step(r)[1] is None or (next_step(r)[1] - d0).days <= 14]
    rs = recent_stats(rec)
    mk_names = ", ".join(mkt_display(m) for m in D.markets)

    facts = [f"As of {esc(K.fmt_date(D.as_of))}, the IPO monitor tracks <b>{len(D.rows):,}</b> deals across {len(D.markets)} "
             f"markets ({esc(mk_names)}). " + esc(status_sentence(c, "By stage"))]
    if n14:
        big = max(n14, key=lambda r: deal_usd(r) or 0)
        facts.append(f"<b>{len(n14):,}</b> deals have books open or a subscription, pricing, allotment or listing step in the 14 days "
                     f"from {esc(K.fmt_date(D.as_of))}; the largest by deal size is {esc(deal_name(big))} "
                     f"({esc(mkt_display(big.get('market')))}, {esc(K.fmt_scaled(deal_usd(big), 'USD'))}).")
    if rec:
        facts.append(f"<b>{len(rec):,}</b> companies listed in the 30 days to {esc(K.fmt_date(D.as_of))}; "
                     f"{esc(_pct0(rs['above']))} of the {rs['sn']:,} with a TradingView price trade above their offer price "
                     f"(median return since offer {esc(K.fmt_pct(rs['med'], 1))}).")
    if fin(D.stats.get("debut_above_offer_pct")) and D.stats.get("debut_n"):
        facts.append(f"Of the last {int(D.stats['debut_n']):,} {esc(clean(str(D.stats.get('debut_basis') or 'debuts')))}, "
                     f"{D.stats['debut_above_offer_pct']:.0f}% trade above their offer price.")
    if st_all["n"] and D.years:
        facts.append(f"Since 1 Jan {D.years[0]}, <b>{st_all['n']:,}</b> companies have listed across these markets (SPACs left out), "
                     f"raising {esc(K.fmt_scaled(st_all['usd'], 'USD'))}"
                     + (f"; {busiest} was the busiest full year, with {by_year[busiest]['n']:,} listings" if busiest else "") + ".")
    if ytd:
        top = Counter(r["market"] for r in ytd).most_common(1)[0]
        facts.append(f"In {cy} to {esc(K.fmt_date(D.hist_as_of or D.as_of))}: <b>{len(ytd):,}</b> listings, against "
                     f"{len(prev_same):,} by the same date in {cy - 1}; {esc(mkt_display(top[0]))} leads with {top[1]:,}.")
    gq = [r for r in D.live("India") if r.get("status") != "listed" and isinstance(r.get("gmp"), dict) and fin(r["gmp"].get("pct"))
          and r["gmp"].get("quoted") is not False]
    if gq:
        hi = max(gq, key=lambda r: r["gmp"]["pct"])
        facts.append(f"In India the grey-market premium (GMP: the unofficial premium at which shares are quoted before they list) is "
                     f"quoted for {plural(len(gq), 'deal')} not yet listed; the highest is {esc(deal_name(hi))} at "
                     f"{esc(K.fmt_pct(hi['gmp']['pct'], 1))}.")

    # per-market counts
    lf = full_years[-1] if full_years else None
    mrows = []
    for m in D.markets:
        cm = D.status_counts(m)
        r30 = len(D.recent(m, 30))
        mrows.append([f'<a href="{ipo_url(m)}">{esc(mkt_display(m))}</a>', f"{cm.get('open', 0):,}", f"{cm.get('approved', 0):,}",
                      f"{cm.get('closed', 0) + cm.get('allotted', 0):,}", f"{r30:,}", f"{cm.get('filed', 0):,}",
                      f"{cm.get('withdrawn', 0):,}"]
                     + ([f"{len(D.hist(m, lf)):,}"] if lf else [])
                     + [f"{len([r for r in D.hist(m, cy) if r['ld'] <= d0]):,}"])
    mhead = ["Market", "Open", "Approved", "Closed / allotted", "Listed, last 30 days", "Filed", "Withdrawn"] \
        + ([f"IPOs in {lf}"] if lf else []) + [f"{cy} to date"]

    # IPOs per year by market
    yrows = []
    for y in D.years:
        st = by_year[y]
        yrows.append([esc(f"{y} to date" if y == cy else str(y))] + [f"{len(D.hist(m, y)):,}" for m in D.markets]
                     + [f"{st['n']:,}", esc(K.fmt_scaled(st["usd"], "USD"))])

    body = [facts_html(facts),
            '<h2 id="markets">IPOs by market</h2>',
            K.table([esc(h) for h in mhead], mrows, caption=esc(
                f"Live feed as of {K.fmt_date(D.as_of)} (deals by stage) and the listing history (IPOs per year); SPACs left out.")),
            f'<h2 id="upcoming">Upcoming IPOs: the next 30 days ({len(up):,})</h2>',
            (upcoming_table(D, up[:60], pmap, True) if up else '<p class="note">No deal has a dated step in the next 30 days.</p>')
            + (f'<p class="note">Showing the first 60 of {len(up):,}; every market page lists its own in full.</p>' if len(up) > 60 else ""),
            f'<h2 id="recent">Recent listings: the last 30 days ({len(rec):,})</h2>',
            (recent_table(D, rec[:60], pmap, True) if rec else '<p class="note">No listing in the last 30 days.</p>')
            + (f'<p class="note">Showing the 60 most recent of {len(rec):,}.</p>' if len(rec) > 60 else "")]
    if yrows:
        body += [f'<h2 id="history">IPOs per year since {D.years[0]}</h2>',
                 K.table([esc(h) for h in ["Year"] + [mkt_display(m) for m in D.markets] + ["All markets", "Raised (USD)"]], yrows,
                         caption=esc("Listings per year from each market's exchange or regulator lists; SPACs left out; deal sizes "
                                     "in US dollars at the listing month's exchange rate." + bad_note(len(D.h_bad))))]
    body.append(legend_html(gmp=any(gmp_cell(r) != "n/a" for r in up[:60]), demand=any(demand_cell(r) != "n/a" for r in up[:60])))

    faq = []
    op = [r for r in D.live() if r.get("status") == "open"]
    if op:
        faq.append(("Which IPOs are open for subscription right now?",
                    f"As of {K.fmt_date(D.as_of)}, {plural(len(op), 'deal has', 'deals have')} books open: "
                    + "; ".join(f"{deal_name(r)} ({mkt_display(r.get('market'))}, {next_step(r)[0]})" for r in op[:8])
                    + (f"; and {len(op) - 8} more" if len(op) > 8 else "") + "."))
    if lf:
        rk = sorted(D.markets, key=lambda m: -len(D.hist(m, lf)))
        faq.append((f"Which market had the most IPOs in {lf}?",
                    f"{mkt_display(rk[0])}, with {len(D.hist(rk[0], lf)):,} listings (SPACs left out). Then "
                    + ", ".join(f"{mkt_display(m)} {len(D.hist(m, lf)):,}" for m in rk[1:]) + "."))
    if rec and rs["sn"]:
        faq.append(("How have recent IPOs traded since listing?",
                    f"Of the {rs['sn']:,} companies that listed in the 30 days to {K.fmt_date(D.as_of)} and have a TradingView price, "
                    f"{_pct0(rs['above'])} trade above their offer price; the median return since offer is {K.fmt_pct(rs['med'], 1)}."))
    if faq:
        body.append(faq_html(faq))
    body.append(f'<p class="note">Sources: calendars and terms from the exchanges and regulators (Nasdaq, NYSE, SEC, NSE, HKEXnews, '
                f'JPX, TWSE/TPEx, KRX KIND) and demand figures from named trackers, each with its source and time on the live tab; '
                f'prices after listing from TradingView. Descriptive data only: no ratings or forecasts. Feed as of {esc(K.fmt_date(D.as_of))}.</p>')

    title = fit_title(f"IPO Calendar: Upcoming & Recent IPOs, {len(D.markets)} Markets")
    desc = fit_desc(f"{len(up):,} IPOs in the next 30 days and {len(rec):,} listed in the last 30, across {len(D.markets)} markets, "
                    f"as of {K.fmt_date(D.as_of)}.", ("Dates, price bands, deal sizes, GMP and first-day moves.",
                                                      "Dates, price bands, sizes and GMP.", "Dates, bands and sizes."))
    ld = [{"@type": "CollectionPage", "url": K.SITE + "/ipos/", "name": title, "description": desc, "dateModified": D.as_of},
          {"@type": "ItemList", "name": "IPO calendars by market", "numberOfItems": len(D.markets),
           "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": K.SITE + ipo_url(m), "name": f"{mkt_display(m)} IPOs"}
                               for i, m in enumerate(D.markets)]}]
    if faq:
        ld.append(faq_ld(faq))
    ctas = (f'<div class="ctas"><a class="btn pri" href="{tab_link("")}">Open the live IPO monitor</a>'
            f'<a class="btn" href="{tab_link("history")}">IPOs by year since {D.years[0] if D.years else 2021}</a></div>')
    mk_prose_list = ", ".join(mk_prose(mkt_display(m)) for m in D.markets[:-1]) + " and " + mk_prose(mkt_display(D.markets[-1])) \
        if len(D.markets) > 1 else ", ".join(mk_prose(mkt_display(m)) for m in D.markets)
    lede = esc(f"What is coming to market and how the latest listings have traded in {mk_prose_list}: calendars and terms from the "
               f"exchanges and regulators, prices after listing from TradingView.")
    return K.page(path="/ipos/", title=title, desc=desc, h1="IPO calendar: upcoming IPOs and recent listings", body="\n".join(body),
                  crumbs=[("IPOs", "/ipos/")], ld=ld, updated=D.as_of, lede=lede, ctas=ctas)


def ipo_market_page(D, m, pmap):
    d0, cy = D.d0, D.d0.year
    mk = mkt_display(m)
    path = ipo_url(m)
    up = D.upcoming(m, 30)
    rec = D.recent(m, 90)
    rec30 = [r for r in rec if (d0 - list_day(r)).days <= 30]
    pipe = sorted([r for r in D.live(m) if r.get("status") in ("filed", "withdrawn", "postponed")],
                  key=lambda r: (_date((r.get("dates") or {}).get("filed")) or dt.date(1900, 1, 1), deal_usd(r) or 0),
                  reverse=True)
    c = D.status_counts(m)
    rs = recent_stats(rec)
    full_years = [y for y in D.years if y < cy and D.hist(m, y)]
    lf = full_years[-1] if full_years else None
    st_lf = ystats(D.hist(m, lf)) if lf else None
    ytd = [r for r in D.hist(m, cy) if r["ld"] <= d0]
    prev_same = [r for r in D.hist(m, cy - 1) if (r["ld"].month, r["ld"].day) <= (d0.month, d0.day)]
    gq = [r for r in D.live(m) if r.get("status") != "listed" and isinstance(r.get("gmp"), dict) and fin(r["gmp"].get("pct"))
          and r["gmp"].get("quoted") is not False]
    gq.sort(key=lambda r: -r["gmp"]["pct"])

    facts = [f"As of {esc(K.fmt_date(D.as_of))}, the IPO monitor lists <b>{len(D.live(m)):,}</b> {esc(mk)} deals (SPACs left out). "
             + esc(status_sentence(c, "By stage"))]
    if up:
        r0 = up[0]
        facts.append(f"Next scheduled step: {esc(deal_name(r0))}, {esc(next_step(r0)[0])}; {plural(len(up), 'deal')} "
                     f"{'has' if len(up) == 1 else 'have'} books open or a dated step in the 30 days from {esc(K.fmt_date(D.as_of))}.")
    else:
        facts.append(f"No {esc(mk)} deal has books open or a dated step in the 30 days from {esc(K.fmt_date(D.as_of))}.")
    if rec:
        facts.append(f"<b>{len(rec):,}</b> {esc(mk)} companies listed in the 90 days to {esc(K.fmt_date(D.as_of))} "
                     f"({len(rec30):,} in the last 30); {esc(_pct0(rs['above']))} of the {rs['sn']:,} with a TradingView price trade "
                     f"above their offer price, and the median return since offer is {esc(K.fmt_pct(rs['med'], 1))}.")
    if st_lf and st_lf["n"]:
        facts.append(f"In {lf}, <b>{st_lf['n']:,}</b> {esc(mk)} companies listed, raising {esc(K.fmt_scaled(st_lf['usd'], 'USD'))}; "
                     f"the median first-day move (first close against the offer price) was {esc(K.fmt_pct(st_lf['med_d1'], 1))} "
                     f"across the {st_lf['d1n']:,} with a recorded first close.")
    if ytd or prev_same:
        facts.append(f"{cy} to {esc(K.fmt_date(D.hist_as_of or D.as_of))}: <b>{len(ytd):,}</b> listings, against "
                     f"{len(prev_same):,} by the same date in {cy - 1}.")
    if gq:
        facts.append(f"The grey-market premium (GMP: the unofficial premium at which shares are quoted before they list) is quoted "
                     f"for {plural(len(gq), 'deal')} not yet listed; the highest is {esc(deal_name(gq[0]))} at "
                     f"{esc(K.fmt_pct(gq[0]['gmp']['pct'], 1))} ({esc(str(gq[0]['gmp'].get('source') or 'tracker'))}, "
                     f"{esc(K.fmt_date(gq[0]['gmp'].get('asof')))}).")

    body = [facts_html(facts),
            f'<h2 id="upcoming">Upcoming {esc(mk)} IPOs: the next 30 days ({len(up):,})</h2>',
            (upcoming_table(D, up[:120], pmap, False) if up else f'<p class="note">No {esc(mk)} deal has a dated step in the next 30 days.</p>'),
            f'<h2 id="recent">Recent {esc(mk)} listings: the last 90 days ({len(rec):,})</h2>',
            (recent_table(D, rec[:150], pmap, False) if rec else '<p class="note">No listing in the last 90 days.</p>')]
    undated = sorted([r for r in D.live(m) if r.get("status") == "approved" and next_step(r)[1] is None],
                     key=lambda r: (_date((r.get("dates") or {}).get("approved")) or dt.date(1900, 1, 1), deal_name(r)), reverse=True)
    if undated:
        urow = [[deal_name_html(r), exch_cell(r), esc(K.fmt_date((r.get("dates") or {}).get("approved")) or "n/a"), band_cell(r),
                 demand_cell(r)] for r in undated[:40]]
        body += [f'<h2 id="approved">Approved, no date set yet ({len(undated):,})</h2>',
                 K.table(["Company", "Exchange · ticker", "Approved", "Price band / issue price", "Demand"], urow, left_cols=2,
                         caption=esc("Cleared to list; subscription and listing dates not announced. Newest approval first."
                                     + (f" Showing 40 of {len(undated):,}." if len(undated) > 40 else "")))]
    ht, hrows = history_table(D, m)
    if ht:
        body += [f'<h2 id="history">{esc(mk)} IPOs by year since {hrows[0][0]}</h2>', ht]
    if pipe:
        prow = [[deal_name_html(r), esc(ST_LABEL.get(r.get("status"), r.get("status") or "n/a")),
                 esc(K.fmt_date((r.get("dates") or {}).get("filed")) or "n/a"), exch_cell(r), size_cell(r)] for r in pipe[:40]]
        body += [f'<h2 id="pipeline">Pipeline: filed and withdrawn ({len(pipe):,})</h2>',
                 K.table(["Company", "Status", "Filed", "Exchange · ticker", "Deal size"], prow, left_cols=2,
                         caption=esc("Newest filing first." + (f" Showing 40 of {len(pipe):,}." if len(pipe) > 40 else "")))]
    body.append(legend_html(gmp=any(gmp_cell(r) != "n/a" for r in up),
                            demand=any(demand_cell(r) != "n/a" for r in up + undated[:40])))

    faq = []
    if st_lf and st_lf["n"]:
        faq.append((f"How many IPOs were there in {mk_prose(mk)} in {lf}?",
                    f"{st_lf['n']:,} companies listed in {mk_prose(mk)} in {lf} (SPACs left out), raising {K.fmt_scaled(st_lf['usd'], 'USD')} "
                    f"in total. The median first-day move was {K.fmt_pct(st_lf['med_d1'], 1)}, and {_pct0(st_lf['above'])} of those "
                    f"with a price trade above their offer price as of {K.fmt_date(D.hist_as_of or D.as_of)}."))
    if up:
        faq.append((f"Which {mk} IPOs are coming up?",
                    f"As of {K.fmt_date(D.as_of)}: " + "; ".join(f"{deal_name(r)} ({next_step(r)[0]})" for r in up[:6])
                    + (f"; and {len(up) - 6} more in the next 30 days" if len(up) > 6 else "") + "."))
    else:
        faq.append((f"Which {mk} IPOs are coming up?",
                    f"As of {K.fmt_date(D.as_of)}, no {mk} deal has books open or a dated subscription, pricing, allotment or "
                    f"listing step in the next 30 days."))
    if gq:
        faq.append((f"What is the grey-market premium (GMP) on upcoming {mk} IPOs?",
                    "GMP is the unofficial premium at which shares are quoted before they list; it is indicative, not an official "
                    f"price. As of {K.fmt_date(D.as_of)}: " + "; ".join(f"{deal_name(r)} {K.fmt_pct(r['gmp']['pct'], 1)}" for r in gq[:6])
                    + f" (source: {gq[0]['gmp'].get('source') or 'tracker'})."))
    elif ytd:
        st_y = ystats(ytd)
        faq.append((f"How have {mk} IPOs done in {cy}?",
                    f"{st_y['n']:,} listings to {K.fmt_date(D.hist_as_of or D.as_of)}: median first-day move {K.fmt_pct(st_y['med_d1'], 1)} "
                    f"across the {st_y['d1n']:,} with a recorded first close, and median return since offer {K.fmt_pct(st_y['med_since'], 1)}."))
    body.append(faq_html(faq))
    others = " · ".join(f'<a href="{ipo_url(x)}">{esc(mkt_display(x))}</a>' for x in D.markets if x != m)
    body.append(f'<p class="note">Other markets: {others} · <a href="/ipos/">all IPOs</a>. Calendars and terms come from the exchange '
                f'and regulator lists; prices after listing from TradingView; feed as of {esc(K.fmt_date(D.as_of))}.</p>')

    core = f"{mk} IPO Calendar: GMP, Upcoming & Recent IPOs" if gq else f"{mk} IPO Calendar & 5-Year IPO History"
    title = fit_title(core)
    desc = fit_desc(f"{mk} IPOs as of {K.fmt_date(D.as_of)}: {len(up):,} in the next 30 days, {len(rec30):,} listed in the last 30"
                    + (f"; {st_lf['n']:,} in {lf}." if st_lf else "."),
                    ("Dates, price bands, deal sizes" + (", GMP" if gq else "") + ", first-day moves and history by year.",
                     "Dates, price bands, sizes" + (", GMP" if gq else "") + " and history by year.",
                     "Calendar and history by year."))
    ld = [{"@type": "CollectionPage", "url": K.SITE + path, "name": title, "description": desc, "dateModified": D.as_of},
          faq_ld(faq)]
    ctas = (f'<div class="ctas"><a class="btn pri" href="{tab_link("live", m)}">Live {esc(mk)} deals in the IPO monitor</a>'
            f'<a class="btn" href="{tab_link("history", m)}">{esc(mk)} IPOs by year</a>'
            f'<a class="btn" href="/markets/{mkt_slug(m)}/">{esc(mk)} stock market</a></div>')
    lede = esc(f"Upcoming {mk} IPOs, the latest listings and how they have traded since, and every {mk} IPO since "
               f"{D.years[0] if D.years else 2021} year by year.")
    return K.page(path=path, title=title, desc=desc, h1=f"{mk} IPOs: calendar, recent listings and history",
                  body="\n".join(body), crumbs=[("IPOs", "/ipos/"), (mk, path)], ld=ld, updated=D.as_of, lede=lede, ctas=ctas)


def ipo_pages(company_pages=None):
    D = IpoData()
    pmap = _pages_map(company_pages)
    out = {}
    try:
        out["/ipos/"] = ipo_hub(D, pmap)
    except Exception as ex:
        _warn(f"ipo hub: {type(ex).__name__}: {ex}")
    for m in D.markets:
        try:
            out[ipo_url(m)] = ipo_market_page(D, m, pmap)
        except Exception as ex:
            _warn(f"ipo page {m}: {type(ex).__name__}: {ex}")
    return out


# ═══════════════════════════════ entry points ═══════════════════════════════
def pages(company_pages=None) -> dict:
    """{site path: html} for the research and IPO families. company_pages: symbols that have a /stock/ page."""
    out = {}
    for fam in (research_pages, ipo_pages):
        try:
            out.update(fam(company_pages))
        except Exception as ex:                       # a family whose source file is missing or malformed is skipped
            _warn(f"{fam.__name__} skipped: {type(ex).__name__}: {ex}")
    return out


class _Parse(html.parser.HTMLParser):
    VOID = {"meta", "link", "br", "img", "input", "hr", "col", "area", "base", "source", "wbr", "path", "line", "rect", "circle"}

    def __init__(self):
        super().__init__()
        self.stack, self.errors, self.ld, self._in_ld, self.title, self._in_t, self.desc = [], [], [], False, "", False, ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script" and a.get("type") == "application/ld+json":
            self._in_ld = True
            self.ld.append("")
        if tag == "title":
            self._in_t = True
        if tag == "meta" and a.get("name") == "description":
            self.desc = a.get("content") or ""
        if tag not in self.VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in self.VOID:
            return
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"unbalanced </{tag}> (open: {self.stack[-3:]})")
            if tag in self.stack:
                while self.stack and self.stack.pop() != tag:
                    pass
            return
        self.stack.pop()
        if tag == "script":
            self._in_ld = False
        if tag == "title":
            self._in_t = False

    def handle_data(self, data):
        if self._in_ld:
            self.ld[-1] += data
        if self._in_t:
            self.title += data


def check(pages_):
    """Problems per page: HTML balance, JSON-LD validity, size, title/description length, duplicate titles."""
    probs, titles = [], defaultdict(list)
    import html as _h
    for path, doc in pages_.items():
        p = _Parse()
        try:
            p.feed(doc)
            p.close()
        except Exception as ex:
            probs.append(f"{path}: parse error {ex}")
            continue
        for e in p.errors[:3]:
            probs.append(f"{path}: {e}")
        if p.stack:
            probs.append(f"{path}: unclosed tags {p.stack[-4:]}")
        for blk in p.ld:
            try:
                json.loads(blk)
            except Exception as ex:
                probs.append(f"{path}: JSON-LD invalid ({ex})")
        if not p.ld:
            probs.append(f"{path}: no JSON-LD")
        size = len(doc.encode("utf-8"))
        if size > 300 * 1024:
            probs.append(f"{path}: {size / 1024:.0f} KB > 300 KB")
        t = _h.unescape(p.title)
        if len(t) > TITLE_MAX:
            probs.append(f"{path}: title {len(t)} chars")
        if len(_h.unescape(p.desc)) > DESC_MAX:
            probs.append(f"{path}: description {len(_h.unescape(p.desc))} chars")
        titles[t].append(path)
        if 'class="facts"' not in doc:
            probs.append(f"{path}: no facts block")
    for t, ps in titles.items():
        if len(ps) > 1:
            probs.append(f"duplicate title {t!r}: {ps}")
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
    fams = Counter(p.strip("/").split("/")[0] for p in pg)
    biggest = max(pg.items(), key=lambda kv: len(kv[1].encode("utf-8")), default=("-", ""))
    print(f"seo_extra: {len(pg)} pages → {out_dir} · " + " · ".join(f"/{k}/ {v}" for k, v in sorted(fams.items()))
          + f" · {total / 1024:.0f} KB total · largest {biggest[0]} {len(biggest[1].encode('utf-8')) / 1024:.0f} KB"
          + (f" · company links from {len(comp):,} listings" if comp else ""))
    probs = check(pg)
    for p in probs:
        print(f"seo_extra: CHECK {p}")
    print(f"seo_extra: check {'OK' if not probs else str(len(probs)) + ' problem(s)'}")
    return 0 if not probs else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
