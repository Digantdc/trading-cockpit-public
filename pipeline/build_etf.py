#!/usr/bin/env python3
"""ETFs tab build: scan + profiles + labels + metrics -> the files the UI reads.

  web/data/etf.json           one columnar table of every US ETF/ETN + taxonomy + summary + markets
  web/data/etf/m/<ID>.json    the same shape for one non-US market (JP KR TW HK IN; phase 2,
                              state/briefs/etf-asia.md), loaded by the UI on demand
  web/data/etf/p/NN.json      per-fund profile shards (description, top 10, exposures, weekly series)
  web/data/etf/holders.json   reverse lookup: stock -> ETFs whose top 10 hold it

Inputs (any may be partial; the build works on whatever exists):
  data/etf/scan.json      fetch_etf_scan.py (every fund; TradingView scanner)
  data/etf/profiles/f/    fetch_etf_profiles.py (fund pages; crawled largest-AUM first)
  data/etf/labels.json    fetch_etf_profiles.py (scanner code -> label maps)
  data/etf/metrics.json   lane B etf_metrics.py (total-return metrics from daily bars)
  data/etf/weekly.parquet lane B (weekly TR + price series for the fund page chart)

PHASE 2 (2026-11-06). Fund key `s` = plain ticker in the US, TICKER.MK elsewhere (069500.KR); `mk` =
market id; `xl` = the US fund a non-US line cross-lists (same ISIN; its AUM = that US fund's, never
summed into a market total, its flows null). `aum`, `dv30` and flows are US$ for every market (FX =
scan.json fx block, TradingView FX_IDC); prices and returns stay in the trading currency `cur`.
Relative metrics (beta, corr, capture, RS) use each market's own benchmark (etf_common.MARKETS) and
leveraged funds match plain funds of their OWN market only. Main scope: AUM >= $100M, or - AUM
unknown (most of India) or a cross-listing - >= $1M traded a day (is_main; etf.js mainOf mirrors it).

When metrics.json is missing or lacks a fund, returns fall back to TradingView's own
numbers (NAV total return for 1M/3M/6M/YTD/1Y/3Y/5Y, price Perf.* for the price
windows); windows TradingView does not serve stay null. Row column `rb` says which
basis a row uses and meta[col].basis says it in words.

  python3 pipeline/build_etf.py            # build + write
  python3 pipeline/build_etf.py --dry-run  # build, print counts and sizes, write nothing
  python3 pipeline/build_etf.py --check    # validate the written files against the contract
"""
import argparse
import collections
import datetime as dt
import json
import math
import re
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import etf_common as ec  # noqa: E402

V = 1
MAX_BYTES = 4_500_000   # 3.9 MB with every window filled (2026-11-03); ~1 MB brotli on the wire
WINS = ["1d", "1w", "2w", "3w", "1m", "3m", "6m", "ytd", "1y", "2y", "3y", "5y", "10y", "15y", "sl"]
R_KEYS = ["r" + w for w in WINS]
P_KEYS = ["p" + w for w in WINS]
A_KEYS = ["a2y", "a3y", "a5y", "a10y", "a15y", "asl"]
RISK_KEYS = ["vol1y", "mdd1y", "mdd5y", "mdda", "cdd", "beta1y", "corr1y", "shp3y", "srt3y",
             "upc3y", "dnc3y", "h52", "l52"]
TREND_KEYS = ["ma50", "ma200", "rsi", "mom", "rs1m", "rs3m"]
FLOW_KEYS = ["f1m", "f3m", "fytd", "f1y", "f1mp", "f1yp"]
# und = what the leverage multiplies: a plain ETF (uk "f") or, for a single-stock fund, the stock (uk "s",
# un its name, utv its TradingView symbol); ur* = the underlying's total return over the window
LEV_KEYS = ["und", "uk", "un", "utv", "ur1m", "ur3m", "ur1y", "dec1m", "dec3m", "dec1y"]
LEV_WINS = ("1m", "3m", "1y")
FLAG_KEYS = ["clos", "new", "oi", "single", "buf", "dq"]   # dq = data-quality flags (count), etf_metrics guard
ID_KEYS = ["s", "x", "tv", "n", "iss", "br", "ln", "age", "ac", "seg", "th", "geo", "lev", "kind",
           "act", "idx", "prov", "strat", "wt", "dom", "cur", "pb", "mk", "xl"]
SIZE_KEYS = ["aum", "dv30", "pd", "hc", "t10"]
COST_KEYS = ["er", "yld", "dfreq"]
# px (last close) and rb (return basis) are additive to the brief's contract
COLS = (ID_KEYS + ["px"] + SIZE_KEYS + COST_KEYS + R_KEYS + A_KEYS + P_KEYS + RISK_KEYS
        + TREND_KEYS + FLOW_KEYS + LEV_KEYS + FLAG_KEYS + ["rb"])
DICT_COLS = ["x", "iss", "br", "ac", "seg", "th", "geo", "kind", "idx", "prov", "strat", "wt",
             "dom", "cur", "dfreq", "und", "uk", "un", "utv", "mk", "xl"]
METRIC_KEYS = R_KEYS + A_KEYS + P_KEYS + RISK_KEYS + TREND_KEYS

# metrics key -> TradingView scanner fallback (fractions after /100)
TV_TR = {"r1m": "nav_total_return.1M", "r3m": "nav_total_return.3M", "r6m": "nav_total_return.6M",
         "rytd": "nav_total_return.YTD", "r1y": "nav_total_return.1Y",
         "r3y": "nav_total_return.3Y", "r5y": "nav_total_return.5Y"}
TV_PX = {"p1w": "Perf.W", "p1m": "Perf.1M", "p3m": "Perf.3M", "p6m": "Perf.6M",
         "pytd": "Perf.YTD", "p1y": "Perf.Y", "p3y": "Perf.3Y", "p5y": "Perf.5Y",
         "p10y": "Perf.10Y", "psl": "Perf.All"}

SECTOR_SPDRS = [("XLK", "Technology"), ("XLF", "Financials"), ("XLV", "Health care"),
                ("XLE", "Energy"), ("XLI", "Industrials"), ("XLY", "Consumer discretionary"),
                ("XLP", "Consumer staples"), ("XLU", "Utilities"), ("XLB", "Materials"),
                ("XLRE", "Real estate"), ("XLC", "Communication services")]
BENCH = ["SPY", "QQQ", "IWM", "AGG", "BIL", "GLD"]
HEAT_WINS = ["r1w", "r1m", "r3m", "rytd", "r1y", "r3y"]
MAIN_AUM = 100e6
MAIN_DV = 1e6              # main scope when AUM is unknown or the line cross-lists a US fund
MAX_BYTES_M = 1_500_000    # each web/data/etf/m/<ID>.json


def own_aum(rec):
    """The line's own AUM (US$): None for a cross-listing, whose AUM is the whole US fund's."""
    return None if rec.get("xl") else rec.get("aum")


def is_main(rec):
    """Main scope (brief decision 6): AUM >= $100M; when AUM is unknown or the line is a
    cross-listing, >= $1M traded a day instead. etf.js mainOf() applies the same rule."""
    a = own_aum(rec)
    if a is not None:
        return a >= MAIN_AUM
    return (rec.get("dv30") or 0) >= MAIN_DV


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


# --------------------------------------------------------------------------- small helpers
def rnd(v, nd):
    v = ec.num(v)
    if v is None:
        return None
    if nd == 0:
        return int(round(v))
    r = round(v, nd)
    return 0.0 if r == 0 else r


def sig(v, n=4):
    """Round to n significant digits (weekly series)."""
    v = ec.num(v)
    if v is None:
        return None
    if v == 0:
        return 0
    d = n - int(math.floor(math.log10(abs(v)))) - 1
    r = round(v, max(d, 0))
    return int(r) if d <= 0 else r


def pct(v):
    v = ec.num(v)
    return None if v is None else v / 100.0


def med(vals):
    vals = [v for v in vals if v is not None]
    return statistics.median(vals) if vals else None


def years_between(d0, d1):
    return (d1 - d0).days / 365.25


def parse_date(s):
    try:
        return dt.date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


INDEX_DROP = re.compile(r"\b(index|indices|total return|tr|net|gross|usd|price return|the)\b")


# Asian index names on TradingView carry currency / benchmark tails ("Taiwan 50 Index - TWD - Benchmark TR
# Net") and leveraged funds name the leveraged variant ("Nikkei 225 Leveraged Index - JPY", "Taiwan 50
# single-day positive 2x return index"). Outside the US only, these words are dropped too so a leveraged
# fund finds the plain fund on the same index of ITS market (US matching stays v1's).
LOCAL_DROP = re.compile(r"\b(twd|jpy|krw|hkd|inr|cny|benchmark|gross|price|returns?|leveraged|leverage|"
                        r"inverse|inversed|daily|single day|single|positive|negative|futures?|double|short|"
                        r"bull|bear|carry free|carry|pr|er|excess|twap|times|two|hedged to|hedged|"
                        r"taiwan dollar|japan yen|south korean won|korean won|hong kong dollar|indian rupee|"
                        r"dupe bi\d+|dupe|\d+(?:\.\d+)?x|x\d+)\b")
# 2026-11-06 D2: one key per index family, so KODEX Inverse ("F-KOSPI 200 Index - KRW - Benchmark TR Gross"),
# 2034.JP ("Korea Composite Stock Price Index 200 (Futures) Inverse"), 7262.HK ("Nikkei 225 Stock Average
# Index") and 3133.HK ("China Shenzhen SE / CSI 300 Index") meet the plain fund on the same index. A key is
# taken only when nothing but CANON_REST words is left around it ("S&P 500 Top 50" stays its own index).
JOIN_NUM = re.compile(r"\b(kospi|kosdaq|nasdaq|nikkei|sse|csi|nifty|s&p|a)(\d+)\b")
CANON = [(re.compile(p), k) for p, k in [
    (r"\bkospi 200\b|\bkorea composite stock 200\b", "kospi 200"), (r"\bkosdaq 150\b", "kosdaq 150"),
    (r"\btaiwan 50\b", "taiwan 50"), (r"\btaiex\b", "taiex"),
    (r"\bjpx nikkei 400\b", "jpx nikkei 400"), (r"\bnikkei 225\b", "nikkei 225"), (r"\btopix\b", "topix"),
    (r"\bhang seng (china enterprises|h shares?)\b|\bhscei\b|\bh shares?\b", "hang seng china enterprises"),
    (r"\bhang seng tech\b|\bhstech\b", "hang seng tech"), (r"\bhang seng\b|\bhsi\b", "hang seng"),
    (r"\bnasdaq 100\b", "nasdaq 100"), (r"\bs&p 500\b", "s&p 500"),
    (r"\bdow jones industrial average\b|\bdjia\b", "dow jones industrial average"),
    (r"\bcsi 300\b", "csi 300"), (r"\b(ftse )?china a 50\b", "ftse china a50"),
    (r"\bsse 180\b", "sse 180"), (r"\bsse 50\b", "sse 50"), (r"\bchinext\b", "chinext"),
    (r"\bnifty 50\b|^nifty$", "nifty 50"),
]]
CANON_KEYS = {k for _, k in CANON}
CANON_REST = {"china", "shenzhen", "shanghai", "se", "szse", "stock", "exchange", "average", "biaozhi", "fund",
              "japan", "korea", "taiwan", "hong", "kong", "of", "a", "shares", "share", "h", "etf", "etn",
              "linked", "units", "unit", "and", "&", "series", "synth", "synthetic", "ftse", "twse", "composite",
              "on", "tracker", "krx"}
NAME_GENERIC = re.compile(r"\b(etfs?|etns?|units?|funds?|exchange|traded|notes?|securities|investment|trust|"
                          r"co|ltd|corp|inc|asset|management|series|counter|class|product|max|the)\b")
NAME_KEEP = {"hang", "seng", "china", "japan", "korea", "taiwan", "india", "nikkei", "topix", "kospi", "kosdaq",
             "s&p", "nasdaq", "dow", "jones", "ftse", "msci", "csi", "sse", "nifty", "taiex", "us", "500", "200"}
HEDGED_RE = re.compile(r"\(h\)|\(synth h\b|\bhedged?\b", re.I)    # KR "(H)" / "(SYNTH H)" = FX-hedged


def canon_index(t, mk=None):
    """Family key of an already-normalised index text, or the text itself (see CANON)."""
    if not t:
        return None
    t = JOIN_NUM.sub(r"\1 \2", t)
    for rx, key in CANON:
        m = rx.search(t)
        if m and set((t[:m.start()] + " " + t[m.end():]).split()) <= CANON_REST:
            return key
    if mk == "KR" and re.fullmatch(r"(kodex |tiger )?200( tr)?", t):   # "KODEX 200", "PLUS 200 Futures"
        return "kospi 200"
    return t


def name_index(name, brand=None, issuer=None, mk=None):
    """Index family a fund's NAME implies outside the US, for funds whose page (index_tracked) is not
    crawled yet: brand / issuer / generic words dropped, then canon_index; only a CANON family counts
    (Sinopac TAIEX ETF -> taiex, Cathay TAIEX Daily Inversed -> taiex, KODEX 200 Futures Inverse 2x ->
    kospi 200); anything else is None."""
    t = norm_index(name)
    if not t:
        return None
    drop = set(re.findall(r"[a-z0-9&]+", f"{brand or ''} {issuer or ''}".lower())) - NAME_KEEP
    t = " ".join(w for w in t.split() if w not in drop)
    t = NAME_GENERIC.sub(" ", t)
    t = norm_index(t, local=True)
    k = canon_index(t, mk) if t else None
    return k if k in CANON_KEYS else None


def norm_index(s, local=False, mk=None):
    if not s:
        return None
    if local:
        t = norm_index(s)
        if not t:
            return None
        t = LOCAL_DROP.sub(" ", t.replace("single-day", "single day").replace("carry-free", "carry free"))
        t = re.sub(r"^japan (?=nikkei|topix)", "", ec.WS_RE.sub(" ", t).strip())
        t = re.sub(r"^f (?=kospi|kosdaq)", "", t)          # "F-KOSPI 200" = the KOSPI 200 futures index
        t = ec.WS_RE.sub(" ", t).strip()
        return canon_index(t, mk) or None
    t = str(s).lower().replace("®", "").replace("™", "")
    if "no underlying" in t:
        return None
    t = re.sub(r"[^a-z0-9&+% ]+", " ", t)
    t = INDEX_DROP.sub(" ", t)
    t = ec.WS_RE.sub(" ", t).strip()
    # S&P's Select Sector family is spelled with and without "S&P" and as "Industrials"/"Industrial"
    # ("Technology Select Sector Index - USD" = XLK's "S&P Technology Select Sector")
    if re.search(r"\bselect (sector|industry)$", t):
        t = re.sub(r"^s&p ", "", t).replace("industrials select", "industrial select")
    return t or None


def lev_factor(row):
    flag = (row.get("leveraged_flag") or "").lower()
    ratio = row.get("leverage_ratio")
    f = None
    if ratio:
        m = re.search(r"(-?\d+(?:\.\d+)?)", str(ratio))
        if m:
            f = abs(float(m.group(1)))
    if flag.startswith("inverse") or row.get("inverse_flag") in (True, 1, "1", "Inverse"):
        return -(f or 1.0)
    if flag.startswith("leveraged"):
        return f or 2.0
    return 1.0


# outside the US TradingView leaves the leverage flag off ~45 funds whose names say it (00651R "Daily Hang
# Seng Inversed", 261270 "USD Futures Inverse", KR ETNs "Inverse 2X KOSPI200 Futures"); 2026-11-06 D2
NAME_INV_RE = re.compile(r"\binverse|\binversed\b|\bbear\b|\bshort\b(?![- ]?(term|duration|maturity|dated|"
                         r"strangle|straddle))", re.I)
NAME_LEV_RE = re.compile(r"\bleverage[d]?\b|\bbull\b|\b[2-4](\.\d)?x\b|\bx[2-4]\b|\bdouble\b", re.I)
NAME_X_RE = re.compile(r"\b-?([1-4](?:\.\d)?)x\b|\bx([1-4])\b", re.I)


def name_lev(name):
    """Leverage a fund's name states (outside the US, when TradingView's flag says 1): -N for an
    inverse fund, N for a leveraged one (N from "2X" / "x2", else 1 inverse / 2 leveraged)."""
    nm = name or ""
    m = NAME_X_RE.search(nm)
    n = float(m.group(1) or m.group(2)) if m else None
    if NAME_INV_RE.search(nm):
        return -(n or 1.0)
    if NAME_LEV_RE.search(nm) and (n is None or n > 1):
        return n or 2.0
    return 1.0


# --------------------------------------------------------------------------- inputs
def load_profiles():
    out = {}
    if ec.PROFILE_FILES.exists():
        for p in ec.PROFILE_FILES.glob("*.json"):
            d = ec.read_json(p)
            if isinstance(d, dict) and d.get("tv"):
                out[d["tv"]] = d
    return out


def load_weekly(syms=None):
    """{tvsym: {"t0", "step", "tr", "px"}} from lane B's weekly.parquet (one point per week,
    W-FRI grid, forward-filled through holiday gaps)."""
    if not ec.WEEKLY_PARQUET.exists():
        return {}
    try:
        import pandas as pd
    except ImportError:  # pragma: no cover
        return {}
    try:
        df = pd.read_parquet(ec.WEEKLY_PARQUET)
    except Exception as e:  # noqa: BLE001
        log(f"weekly.parquet unreadable ({e}) - series skipped")
        return {}
    need = {"sym", "date"}
    if not need <= set(df.columns):
        log(f"weekly.parquet lacks {need - set(df.columns)} - series skipped")
        return {}
    df["date"] = pd.to_datetime(df["date"])
    out = {}
    for sym, g in df.groupby("sym", sort=False, observed=True):
        if syms is not None and sym not in syms:
            continue
        g = g.sort_values("date").set_index("date")
        wk = g.resample("W-FRI").last()
        cols = [c for c in ("tr", "px") if c in wk.columns]
        if not cols:
            continue
        wk = wk[cols].ffill().dropna(how="all")
        if wk.empty:
            continue
        rec = {"t0": wk.index[0].strftime("%Y-%m-%d"), "step": "W"}
        for c in cols:
            rec[c] = [sig(v) for v in wk[c].tolist()]
        out[sym] = rec
    return out


# --------------------------------------------------------------------------- per-fund row
ASIA_GEO = {"Japan", "China", "South Korea", "India", "Taiwan", "Hong Kong", "Singapore", "Vietnam",
            "Thailand", "Malaysia", "Indonesia", "Philippines", "Australia", "New Zealand"}
GEO_VOTES = {}      # holdings_region code -> {label: votes}; build() loads it from labels.json


def local_geography(labels, r, prof, text, mk, votes=None):
    """Geography for a fund listed outside the US (brief bug fix 2026-11-06). The fund page's own
    Classification wins. Otherwise a scanner region code that TradingView shares between countries
    (top label < 60% of the votes: the Asian single-country hash, voted China 54 / Japan 47 / Korea 33
    ...) is replaced by the place the fund's name / index names, or - for the Asian hash or no code at
    all - by the fund's home market (KODEX 200 -> South Korea, not China).
    2026-11-06 D2: the fund page's own Geography carries the same confusion (00675L "TAIEX Daily 2X" reads
    China, 00669R "Dow Jones Industrial Average Inversed" China, 3443 "FTSE Hong Kong Equity" China,
    00753L "MSCI China Free 50" Taiwan), so when the page names a single Asian country or "Global" and the
    fund's name / index names a different place, the name wins."""
    page = (prof.get("cls") or {}).get("Geography")
    if page:
        g = ec.geo_from_name(text)
        if (g and g != page and (page in ASIA_GEO or page == "Global")
                and page not in ec.geo_hits(text)                  # "Japan Global Moat Leaders" stays Japan
                and labels.get("Asset Class") not in ("Commodities", "Currency")):   # gold has no country
            out = dict(labels)
            out["Geography"] = g
            return out
        return labels
    votes = GEO_VOTES if votes is None else votes
    code = r.get("holdings_region")
    v = votes.get(str(code)) if code else None
    tot = sum(v.values()) if v else 0
    ambiguous = bool(v) and max(v.values()) < 0.6 * tot
    asia = bool(v) and sum(n for k, n in v.items() if k in ASIA_GEO or "asia" in k.lower()) >= 0.6 * tot
    if code and not ambiguous:
        return labels
    out = dict(labels)
    g = ec.geo_from_name(text)
    if g:
        out["Geography"] = g
    elif not code or asia:
        out["Geography"] = ec.HOME_GEO.get(mk, labels.get("Geography"))
    return out


def home_geo(tax, labels, name, prof, mk):
    """The `geo` column for a fund listed outside the US: its (corrected) Geography label, never the
    page's raw holdings_region text when local_geography replaced it; a cash / money-market fund that
    names no other place holds its own market's money (488770 KODEX Money Market, LIQUIDPLUS -> home)."""
    g = labels.get("Geography") or prof.get("holdings_region_specific_tr")
    if (tax.get("seg") == "T-bills & cash" and g in (None, "Global")
            and ec.geo_from_name(f"{name} | {prof.get('index_tracked') or ''}") in (None, ec.HOME_GEO.get(mk))):
        return ec.HOME_GEO.get(mk, g)
    return g


FLOW_MAX_X = 10.0   # |net flow| > 10x the fund's larger AUM (start or end of the window) = a feed glitch


def flow_implausible(r, w):
    """True when TradingView's fund_flows.<w> cannot be real: more than FLOW_MAX_X times the
    fund's AUM at either end of the window (end = aum, start = aum / (1 + aum_perf.<w>)), both in
    the fund's own currency. 2026-11-06: TSE:1328 gold +46x its AUM in a month, HKEX:7261 +146x,
    NASDAQ:SKDD -84x. Such a flow is shown blank (never fixed)."""
    f, aum = ec.num(r.get(f"fund_flows.{w}")), ec.num(r.get("aum"))
    if f is None or not aum or aum <= 0:
        return False
    perf = ec.num(r.get(f"aum_perf.{w}"))
    start = aum / (1 + perf / 100) if perf is not None and perf > -99 else aum
    return abs(f) > FLOW_MAX_X * max(aum, start)


def build_row(tv, r, prof, maps, met, as_of, spy_basis=None, fx=None, us_isin=None):
    """One fund's record. fx = scan.json's fx block; us_isin = {ISIN: US record} for cross-listings."""
    mk = ec.market_of(tv, r)
    s = ec.fund_key(tv, mk)
    rec = {k: None for k in COLS}
    name = r.get("description") or prof.get("instrument_name") or s
    labels = ec.labels_for(r, prof, maps)
    if mk != "US":
        labels = local_geography(labels, r, prof, f"{name} | {prof.get('index_tracked') or ''}", mk)
    lev = lev_factor(r)
    if mk != "US" and lev == 1:
        lev = name_lev(name)
    tax = ec.classify(name=name, labels=labels, index=prof.get("index_tracked"), lev=lev,
                      issuer=r.get("issuer") or prof.get("issuer"), home=None if mk == "US" else mk)
    struct = prof.get("legal_structure_tr") or ""
    kind = "ETN" if ("note" in struct.lower() or re.search(r"\bETNs?\b|exchange[- ]traded note",
                                                            name, re.I)) else "ETF"
    launch = r.get("launch_date") or prof.get("launch_date")
    ln = ec.epoch_to_date(launch)
    age = years_between(parse_date(ln), as_of) if ln and parse_date(ln) else None
    close = ec.num(r.get("close"))
    cur = r.get("currency")
    fcc = r.get("fundamental_currency_code") or cur     # AUM / flows are in the fund's currency
    xl = None
    if mk == "US":
        aum = ec.num(r.get("aum"))
        money = ec.num                                   # v1: US money columns are US$ as served
        dv_usd = (lambda v: v)
    else:
        aum = ec.to_usd(r.get("aum"), fcc, fx)
        money = (lambda v: ec.to_usd(v, fcc, fx))
        dv_usd = (lambda v: ec.to_usd(v, cur, fx))
        twin = (us_isin or {}).get(r.get("isin")) if r.get("isin") else None
        if twin is not None:                             # a local line of a US fund (brief decision 5)
            xl = twin["s"]
            aum = twin["aum"]                            # the whole fund, US$ (never summed)
    idx = prof.get("index_tracked")
    if idx and "no underlying" in idx.lower():
        idx = None
    rec.update(
        s=s, x=r.get("exchange") or tv.split(":")[0], tv=tv, n=name,
        iss=r.get("issuer") or prof.get("issuer"), br=r.get("brand") or prof.get("brand"),
        ln=ln, age=rnd(age, 2) if age is not None and age >= 0 else None,
        ac=tax["ac"], seg=tax["seg"], th=tax["th"],
        geo=(prof.get("holdings_region_specific_tr") or labels.get("Geography")) if mk == "US"
        else home_geo(tax, labels, name, prof, mk),
        lev=int(lev) if float(lev).is_integer() else lev, kind=kind,
        act=1 if str(r.get("actively_managed") or prof.get("actively_managed") or "0") == "1" else 0,
        idx=idx, prov=r.get("index_provider") or prof.get("index_provider"),
        strat=labels.get("Strategy"), wt=labels.get("Weighting scheme"),
        dom=r.get("country_code_fund"), cur=cur, pb=ec.bucket(s), mk=mk, xl=xl,
        px=rnd(close, 4 if (close or 0) < 10 else 2),
        aum=rnd(aum, 0),
        dv30=rnd(dv_usd((ec.num(r.get("average_volume_30d_calc")) or 0) * (close or 0)), 0)
        if r.get("average_volume_30d_calc") is not None and close else None,
        pd=rnd(pct(r.get("nav_discount_premium")), 5),
        hc=r.get("etf_holdings_count") or prof.get("etf_holdings_count"),
        er=rnd(pct(r.get("expense_ratio")), 6),
        yld=rnd(pct(r.get("dividends_yield")), 4),
        dfreq=r.get("dividends_frequency"),
        oi=tax["oi"], single=tax["single"], buf=tax["buf"],
    )
    top = prof.get("top_holdings") or []
    if top:
        rec["t10"] = rnd(sum(ec.num(h.get("weight")) or 0 for h in top) / 100.0, 4)
    # flows ($) and flows as % of the AUM they flowed into
    # (a cross-listing's flows are the whole US fund's: left null, they belong to the US row)
    for k, f in (("f1m", "fund_flows.1M"), ("f3m", "fund_flows.3M"), ("fytd", "fund_flows.YTD"),
                 ("f1y", "fund_flows.1Y")):
        rec[k] = None if xl or flow_implausible(r, f[11:]) else rnd(money(r.get(f)), 0)
    for k, f in (("f1mp", "f1m"), ("f1yp", "f1y")):
        fl = rec[f]
        if fl is not None and aum and aum - fl > 0:
            rec[k] = rnd(fl / (aum - fl), 4)
    # returns + risk + trend: lane B metrics first, TradingView's own numbers otherwise
    if met:
        rec["rb"] = 0
        for k in METRIC_KEYS:
            if k in met:
                rec[k] = met[k]
    else:
        rec["rb"] = 1
        for k, f in TV_TR.items():
            rec[k] = pct(r.get(f))
        for k, f in TV_PX.items():
            rec[k] = pct(r.get(f))
        c1 = ec.num(r.get("close[1]"))
        if close and c1:
            rec["p1d"] = close / c1 - 1
        for k, yrs in (("a3y", 3), ("a5y", 5)):
            base = rec["r" + k[1:]]
            if base is not None and base > -1:
                rec[k] = (1 + base) ** (1 / yrs) - 1
        rec["beta1y"] = ec.num(r.get("beta_1_year"))
        rec["rsi"] = ec.num(r.get("RSI"))
    # trend/range fields the scanner serves directly fill any gap
    for k, f in (("ma50", "SMA50"), ("ma200", "SMA200"), ("h52", "price_52_week_high"),
                 ("l52", "price_52_week_low")):
        ref = ec.num(r.get(f))
        if rec[k] is None and close and ref:
            rec[k] = close / ref - 1
    if rec["cdd"] is None and close and ec.num(r.get("High.All")) and rec["rb"] == 1:
        rec["cdd"] = close / ec.num(r["High.All"]) - 1
    if rec["rsi"] is None:
        rec["rsi"] = ec.num(r.get("RSI"))
    # flags
    rec["clos"] = 1 if (aum is not None and not xl and aum < 25e6 and age is not None and age >= 1) else 0
    rec["new"] = 1 if (age is not None and age * 365.25 <= 90) else 0
    return rec


def finish_row(rec):
    """Round in place (returns 4 dp, $ integers, ratios 3 dp, rsi 1 dp)."""
    four = set(R_KEYS + A_KEYS + P_KEYS + ["vol1y", "mdd1y", "mdd5y", "mdda", "cdd", "h52", "l52",
                                           "ma50", "ma200", "mom", "rs1m", "rs3m", "f1mp",
                                           "f1yp", "dec1m", "dec3m", "dec1y", "ur1m", "ur3m", "ur1y",
                                           "t10", "yld"])
    for k in four:
        rec[k] = rnd(rec[k], 4)
    for k in ("beta1y", "corr1y", "shp3y", "srt3y", "upc3y", "dnc3y"):
        rec[k] = rnd(rec[k], 3)
    rec["rsi"] = rnd(rec["rsi"], 1)
    if rec["hc"] is not None:
        rec["hc"] = int(rec["hc"])
    return rec


def add_relative(rows_by_s, as_of, unds=None, und_ret=None, bench_s="SPY"):
    """rs vs the market's benchmark (bench_s: SPY in the US, 069500.KR in Korea ...), and leveraged
    decay vs the underlying: the largest plain fund on the same index, or -- for a single-stock fund
    (US only) -- the stock itself. rows_by_s holds ONE market's funds (brief decision 8: a fund is
    matched only with funds of its own market).
    unds: {fund tv: {"s": stock tv, "n": name}} from etf_underlyings.py (underlyings.json);
    und_ret: {stock tv: {r1m, r3m, r1y}} from etf_metrics.py (metrics.json "und"), computed on the
    funds' calendar. Decay needs BOTH returns from daily bars (rb 0): TradingView's own figures use
    other start dates, so mixing them would measure the dates, not the decay."""
    spy = rows_by_s.get(bench_s)
    for rec in rows_by_s.values():
        if spy and rec is not spy:
            for k, w in (("rs1m", "r1m"), ("rs3m", "r3m")):
                if rec[k] is None and rec[w] is not None and spy[w] is not None and spy[w] > -1:
                    rec[k] = (1 + rec[w]) / (1 + spy[w]) - 1
        elif rec is spy:
            rec["rs1m"] = rec["rs1m"] if rec["rs1m"] is not None else 0.0
            rec["rs3m"] = rec["rs3m"] if rec["rs3m"] is not None else 0.0
    # underlying = largest plain (lev 1, not single-stock) fund tracking the same index
    local = bench_s != "SPY"

    def keys(rec):
        """Index keys of a fund: v1's normalised index in the US; outside the US the index family
        (canon_index) and, for a fund whose index is not known, the family its name implies -- each
        with a currency-hedge flag, so a hedged (H) leveraged fund never meets an unhedged plain one."""
        if not local:
            ni = norm_index(rec["idx"])
            return [ni] if ni else []
        mk = rec.get("mk")
        hedged = bool(HEDGED_RE.search(f"{rec['n'] or ''} {rec['idx'] or ''}"))
        out = [norm_index(rec["idx"], True, mk), name_index(rec["n"], rec.get("br"), rec.get("iss"), mk)]
        return [(k, hedged) for k in dict.fromkeys(out) if k]

    by_idx = {}
    for rec in rows_by_s.values():
        if rec["lev"] == 1 and not rec["single"]:
            for ni in keys(rec):
                cur = by_idx.get(ni)
                if cur is None or ((own_aum(rec) or 0), (rec["dv30"] or 0)) > ((own_aum(cur) or 0),
                                                                              (cur["dv30"] or 0)):
                    by_idx[ni] = rec
    by_tv = {r["tv"]: r for r in rows_by_s.values()}
    unds, und_ret = unds or {}, und_ret or {}
    for rec in rows_by_s.values():
        if rec["lev"] == 1:
            continue
        ur = None
        und = next((by_idx[k] for k in keys(rec) if k in by_idx), None)
        hit = unds.get(rec["tv"]) if rec["single"] else None
        if und is None and hit:
            und = by_tv.get(hit["s"])          # the named underlying is itself an ETF here (DRAM)
            if und is None and hit["s"] in und_ret:
                rec.update(und=ec.plain(hit["s"]), uk="s", un=hit.get("n"), utv=hit["s"])
                ur = und_ret[hit["s"]]
        if und is not None:
            rec["und"], rec["uk"] = und["s"], "f"
            ur = {"r" + w: und["r" + w] for w in LEV_WINS} if und["rb"] == 0 else {}
        if ur is None:
            continue
        for w in LEV_WINS:
            u = ur.get("r" + w)
            rec["ur" + w] = u
            if rec["rb"] == 0 and rec["r" + w] is not None and u is not None:
                rec["dec" + w] = rec["r" + w] - rec["lev"] * u


# --------------------------------------------------------------------------- profile shards
def shard_record(prof, ser, isin=None):
    out = {}
    if isin and not (prof or {}).get("isin"):
        out["isin"] = isin                     # from the scanner until the fund page is crawled
    if prof:
        out = {
            "d": prof.get("description"), "idx": prof.get("index_tracked"),
            "struct": prof.get("legal_structure_tr"), "repl": prof.get("replication_method_tr"),
            "tax": prof.get("tax_type_tr"), "taxd": prof.get("tax_type_dist_tr"),
            "divt": prof.get("dividend_treatment"), "adv": prof.get("primary_advisor"),
            "home": prof.get("homepage"), "isin": prof.get("isin") or isin, "cusip": prof.get("cusip"),
            "hd": ec.epoch_to_date(prof.get("holding_report_date")),
            "fa": (prof.get("fetched_at") or "")[:10] or None,
        }
        top = []
        for h in prof.get("top_holdings") or []:
            mv = ec.num(h.get("market_value"))
            top.append([h.get("symbol"), h.get("name"), rnd(pct(h.get("weight")), 4),
                        rnd(pct(h.get("shares_change_1m_pct")), 4),
                        int(round(mv)) if mv is not None else None])
        out["top"] = top
        sect, bsect, asset = [], [], []
        for a in prof.get("etf_asset_type_exposure") or []:
            asset.append([a.get("name"), rnd(pct(a.get("weight")), 4)])
            subs = [[sb.get("name"), rnd(pct(sb.get("weight")), 4)] for sb in a.get("subtypes") or []]
            if a.get("name") == "Stock":
                sect = subs
            elif a.get("name") == "Bond":
                bsect = subs
        out["sect"] = sorted(sect, key=lambda x: -(x[1] or 0))
        if bsect:
            out["bsect"] = sorted(bsect, key=lambda x: -(x[1] or 0))
        out["asset"] = sorted(asset, key=lambda x: -(x[1] or 0))
        out["reg"] = sorted(([g.get("name"), rnd(pct(g.get("weight")), 4)]
                             for g in prof.get("etf_region_exposure") or []),
                            key=lambda x: -(x[1] or 0))
    if ser:
        out["ser"] = ser
    return {k: v for k, v in out.items() if v not in (None, "", [])}


def build_holders(rows_by_s, profiles, as_of):
    h, names = collections.defaultdict(list), {}
    for rec in rows_by_s.values():
        prof = profiles.get(rec["tv"]) or {}
        for x in prof.get("top_holdings") or []:
            sym, w = x.get("symbol"), ec.num(x.get("weight"))
            if not sym or w is None or w <= 0:
                continue
            h[sym].append([rec["s"], rnd(w / 100.0, 4)])
            if x.get("name"):
                names.setdefault(sym, x["name"])
    for sym in h:
        h[sym].sort(key=lambda e: -(e[1] or 0))
    return {"v": V, "as_of": as_of, "n": len(h), "h": dict(sorted(h.items())),
            "names": dict(sorted(names.items()))}


# --------------------------------------------------------------------------- taxonomy + summary
def is_plain(rec):
    return rec["lev"] == 1 and not rec["single"]


def ranked_size(rec, aum_min=50e6):
    """Big enough to name as a group's best/worst: own AUM >= $50M; with no own AUM (India,
    cross-listings) >= $1M traded a day."""
    a = own_aum(rec)
    return a >= aum_min if a is not None else (rec["dv30"] or 0) >= MAIN_DV


def node_rows(recs):
    """Taxonomy table: ac -> seg -> th nodes, medians over PLAIN funds (leveraged, inverse and
    single-stock funds are counted in n_lev but kept out of the medians)."""
    nodes = collections.OrderedDict()
    for rec in recs:
        for lvl, key in (("ac", (rec["ac"],)), ("seg", (rec["ac"], rec["seg"])),
                         ("th", (rec["ac"], rec["seg"], rec["th"]))):
            nodes.setdefault((lvl,) + key, []).append(rec)
    out = []
    order = {"ac": 0, "seg": 1, "th": 2}
    for key, members in nodes.items():
        lvl = key[0]
        plain = [m for m in members if is_plain(m)]
        row = {"lvl": lvl, "ac": key[1], "seg": key[2] if len(key) > 2 else None,
               "th": key[3] if len(key) > 3 else None,
               "n": len(plain), "n_lev": len(members) - len(plain),
               "aum": int(sum(own_aum(m) or 0 for m in plain)),
               "f1m": int(sum(m["f1m"] or 0 for m in plain))}
        for w in ("r1w", "r1m", "r3m", "rytd", "r6m", "r1y", "r3y"):
            row[w] = rnd(med([m[w] for m in plain]), 4)
        ranked = [m for m in plain if m["r1y"] is not None and ranked_size(m)]
        if ranked:
            b = max(ranked, key=lambda m: m["r1y"])
            wst = min(ranked, key=lambda m: m["r1y"])
            row["best"] = [b["s"], rnd(b["r1y"], 4)]
            row["worst"] = [wst["s"], rnd(wst["r1y"], 4)]
        out.append(row)
    ac_rank = {a: i for i, a in enumerate(ec.AC_ORDER)}
    out.sort(key=lambda r: (ac_rank.get(r["ac"], 99), r["seg"] or "", order[r["lvl"]] > 1,
                            r["th"] or "", order[r["lvl"]]))
    # stable tree order: ac, then each seg followed by its themes (by AUM within the seg)
    tree = []
    for ac in sorted({r["ac"] for r in out}, key=lambda a: ac_rank.get(a, 99)):
        tree += [r for r in out if r["lvl"] == "ac" and r["ac"] == ac]
        segs = sorted((r for r in out if r["lvl"] == "seg" and r["ac"] == ac),
                      key=lambda r: -r["aum"])
        for sg in segs:
            tree.append(sg)
            tree += sorted((r for r in out if r["lvl"] == "th" and r["ac"] == ac
                            and r["seg"] == sg["seg"]), key=lambda r: -r["aum"])
    return tree


def fmt_money(v):
    a = abs(v)
    sgn = "+" if v >= 0 else "−"
    if a >= 1e12:
        return f"{sgn}${a / 1e12:.2f}T"
    if a >= 1e9:
        return f"{sgn}${a / 1e9:.1f}B"
    if a >= 1e6:
        return f"{sgn}${a / 1e6:.0f}M"
    return f"{sgn}${a:,.0f}"


def fmt_pct(v, nd=1):
    return "n/a" if v is None else f"{'+' if v >= 0 else '−'}{abs(v) * 100:.{nd}f}%"


def trend_size(rec, mk):
    """'Strongest trends' liquidity bar: US AUM >= $500M and >= $10M a day (v1); elsewhere
    (brief decision 9) AUM >= $100M or not served, and >= $1M a day."""
    dv = rec["dv30"] or 0
    if mk == "US":
        return (rec["aum"] or 0) >= 500e6 and dv >= 10e6
    a = own_aum(rec)
    return (a is None or a >= MAIN_AUM) and dv >= MAIN_DV


PREM_LO, PREM_HI = 0.10, 0.60


def premium_driven(rec, mk):
    """Outside the US: the fund trades 10-60% above its NAV (TradingView nav_discount_premium), so its
    price return measures the premium, not the holdings (India's MONQ50 +137% 1Y vs NAV +53%). Larger
    or negative readings are unit / currency mismatches in the NAV feed (1365.JP -90%, 3042.HK +690%)
    and are ignored. The US keeps v1's rules."""
    v = rec.get("pd")
    return mk != "US" and v is not None and PREM_LO <= v <= PREM_HI


def build_summary(recs, rows_by_s, tax_rows, as_of, basis_note, mk="US"):
    M = ec.MARKET[mk]
    bench_s = ec.fund_key(M["bench"], mk)
    bench_lab = "SPY" if mk == "US" else f"{M['bench_n']}"
    listed = "US-listed" if mk == "US" else f"{M['short']}-listed"
    main = [r for r in recs if is_main(r)]
    plain_main = [r for r in main if is_plain(r)]
    eq = [r for r in plain_main if r["ac"] == "Equity"]
    bd = [r for r in plain_main if r["ac"] == "Bonds"]
    above = [r for r in eq if r["ma200"] is not None]
    pct_above = (sum(1 for r in above if r["ma200"] > 0) / len(above)) if above else None
    lev_long = sum(r["f1m"] or 0 for r in recs if r["lev"] > 1)
    inverse = sum(r["f1m"] or 0 for r in recs if r["lev"] < 0)
    six = [
        {"k": "funds", "label": "Funds covered", "v": len(recs), "unit": "n",
         "tip": (f"{listed} ETFs and ETNs; {len(main)} in the main scope (AUM of $100M or more"
                 + (")" if mk == "US" and not any(own_aum(r) is None for r in main)
                    else "; $1M or more traded a day when AUM is not served or the line "
                         "cross-lists a US fund)"))},
        {"k": "aum", "label": "Total AUM", "v": int(sum(own_aum(r) or 0 for r in recs)), "unit": "$",
         "tip": "Assets under management across every fund"
                + ("" if mk == "US" else
                   f" (US$ at the {as_of} FX rate; {sum(1 for r in recs if own_aum(r) is None)} "
                   "lines without AUM and cross-listings of US funds are left out)")},
        {"k": "f1m", "label": "Net flows 1M", "v": int(sum(r["f1m"] or 0 for r in recs)),
         "unit": "$", "tip": "New money in minus money out over the last month, all funds"},
        {"k": "above200", "label": "Equity ETFs above 200-day", "v": rnd(pct_above, 4),
         "unit": "%", "n": len(above),
         "tip": "Share of plain equity ETFs (AUM ≥ $100M) trading above their 200-day average"},
        {"k": "eqbd1m", "label": "Median 1M total return: equity vs bonds",
         "v": [rnd(med([r["r1m"] for r in eq]), 4), rnd(med([r["r1m"] for r in bd]), 4)],
         "unit": "%", "tip": "Typical plain equity fund vs typical plain bond fund, last month"},
        {"k": "levinv", "label": "Leveraged-long minus inverse flows 1M",
         "v": int(lev_long - inverse), "unit": "$",
         "tip": f"Into leveraged long funds {fmt_money(lev_long)}, into inverse funds "
                f"{fmt_money(inverse)}; positive = traders adding bullish leverage"},
    ]
    # where money went: segments by 1M flows (all funds; leverage included - money is money)
    seg_flow = collections.Counter()
    for r in recs:
        seg_flow[(r["ac"], r["seg"])] += r["f1m"] or 0
    seg_sorted = sorted(seg_flow.items(), key=lambda kv: -kv[1])
    # outside the US a fund priced >= 10% above its NAV (India's US-index ETFs at +21% while RBI caps new
    # units) moves with its premium, not its holdings: kept out of the verdict's theme pick and the trends
    n_prem = sum(1 for r in recs if premium_driven(r, mk))
    v_rows = tax_rows if not n_prem else node_rows([r for r in recs if not premium_driven(r, mk)])
    th_nodes = [t for t in v_rows if t["lvl"] == "th" and t["ac"] == "Equity" and t["n"] >= 3
                and t["r3m"] is not None and not str(t["th"]).startswith("Other")]
    best_th = max(th_nodes, key=lambda t: t["r3m"]) if th_nodes else None
    worst_th = min(th_nodes, key=lambda t: t["r3m"]) if th_nodes else None
    parts = []
    if seg_sorted:
        (a1, s1), v1 = seg_sorted[0]
        (a2, s2), v2 = seg_sorted[-1]
        parts.append(f"Over the last month the most money went into {a1} › {s1} ({fmt_money(v1)}) "
                     f"and the most left {a2} › {s2} ({fmt_money(v2)})")
    if best_th and worst_th:
        parts.append(f"the strongest equity theme over 3 months is {best_th['th']} "
                     f"(median {fmt_pct(best_th['r3m'])}), the weakest {worst_th['th']} "
                     f"({fmt_pct(worst_th['r3m'])})")
    if pct_above is not None:
        parts.append(f"{pct_above * 100:.0f}% of equity ETFs trade above their 200-day average"
                     + (f" ({sum(1 for r in above if r['ma200'] > 0)} of {len(above)} in the main scope)"
                        if mk != "US" and len(above) < 50 else ""))
    verdict = "; ".join(parts) + "." if parts else "No data yet."
    verdict = verdict[0].upper() + verdict[1:]

    # heat map: segments and themes x windows, median TR of plain funds, n shown
    heat_rows = []
    for t in tax_rows:
        if t["lvl"] == "ac" or t["n"] < 3:
            continue
        if t["lvl"] == "th" and t["th"] == t["seg"]:
            continue
        heat_rows.append({"lvl": t["lvl"], "ac": t["ac"], "seg": t["seg"], "th": t["th"],
                          "n": t["n"], "aum": t["aum"], "v": [t[w] for w in HEAT_WINS]})
    # rotation: sector SPDRs (US) + the largest equity themes; x = RS 3M, y = RS 1M vs the benchmark
    spy = rows_by_s.get(bench_s) or {}
    pts = []
    for s, lab in (SECTOR_SPDRS if mk == "US" else []):
        r = rows_by_s.get(s)
        if r and r["rs3m"] is not None and r["rs1m"] is not None:
            pts.append({"s": s, "label": lab, "kind": "sector", "x": r["rs3m"], "y": r["rs1m"],
                        "aum": r["aum"]})
    themes = sorted((t for t in tax_rows if t["lvl"] == "th" and t["ac"] == "Equity"
                     and t["seg"] == "Theme" and t["n"] >= 3), key=lambda t: -t["aum"])[:10]
    for t in themes:
        mem = [r for r in recs if r["ac"] == "Equity" and r["seg"] == "Theme" and r["th"] == t["th"]
               and is_plain(r) and ranked_size(r)]
        m1, m3 = med([r["r1m"] for r in mem]), med([r["r3m"] for r in mem])
        if m1 is None or m3 is None or spy.get("r1m") is None or spy.get("r3m") is None:
            continue
        pts.append({"th": t["th"], "label": t["th"], "kind": "theme", "n": len(mem),
                    "x": rnd((1 + m3) / (1 + spy["r3m"]) - 1, 4),
                    "y": rnd((1 + m1) / (1 + spy["r1m"]) - 1, 4), "aum": t["aum"]})
    # flows: top / bottom 10 funds by 1M $
    fl = [r for r in recs if r["f1m"] is not None]
    fl.sort(key=lambda r: -r["f1m"])

    def frow(r):
        return {"s": r["s"], "n": r["n"], "f1m": r["f1m"], "f1mp": r["f1mp"], "th": r["th"],
                "aum": r["aum"]}
    flows = {"in": [frow(r) for r in fl[:10]], "out": [frow(r) for r in fl[::-1][:10]]}
    # strongest trends: liquid plain funds by 6M TR / max(1Y vol, 10%), <= 2 per theme
    cands = []
    for r in recs:
        if not is_plain(r) or not trend_size(r, mk):
            continue
        if r["seg"] == "T-bills & cash" or r["r6m"] is None or premium_driven(r, mk):
            continue
        vol, vb = r["vol1y"], "vol1y"
        if vol is None:
            raw = ec.num((r.get("_vm") or None))
            vol, vb = (raw * math.sqrt(252), "tv1m") if raw else (None, None)
        if not vol:
            continue
        cands.append((r["r6m"] / max(vol, 0.10), r, vol, vb))
    cands.sort(key=lambda c: -c[0])
    per_th, trends = collections.Counter(), []
    for score, r, vol, vb in cands:
        if per_th[r["th"]] >= 2:
            continue
        per_th[r["th"]] += 1
        trends.append({"s": r["s"], "n": r["n"], "th": r["th"], "r6m": r["r6m"],
                       "vol": rnd(vol, 4), "score": rnd(score, 3), "ma200": r["ma200"],
                       "vb": vb})
        if len(trends) == 15:
            break
    launches = sorted((r for r in recs if r["new"]), key=lambda r: r["ln"] or "", reverse=True)
    launches = [{"s": r["s"], "n": r["n"], "ln": r["ln"], "iss": r["iss"], "th": r["th"],
                 "ac": r["ac"], "aum": r["aum"], "lev": r["lev"]} for r in launches]
    return {
        "verdict": verdict, "six": six,
        "heat": {"cols": HEAT_WINS, "rows": heat_rows,
                 "note": "Median total return of plain funds (no leverage, no single-stock); n = funds"},
        "rot": {"x": "rs3m", "y": "rs1m", "pts": pts, "bench": bench_s,
                "note": f"Relative strength vs {bench_lab}: x = 3 months, y = 1 month; themes use the "
                        "median of plain funds with AUM ≥ $50M"
                        + ("" if mk == "US" else " (≥ $1M traded a day when AUM is not served)")},
        "flows": flows,
        "trends": {"rows": trends,
                   "note": "Descriptive, not a forecast: 6M total return ÷ max(1Y volatility, 10%), "
                           + ("plain funds with AUM ≥ $500M and ≥ $10M traded a day"
                              if mk == "US" else
                              "plain funds with AUM ≥ $100M (or AUM not served) and ≥ $1M traded a day")
                           + ", at most 2 per theme"
                           + (f"; {n_prem} funds priced 10% or more above their NAV left out" if n_prem else "")},
        "launches": {"days": 90, "rows": launches},
        "basis": basis_note,
    }


# --------------------------------------------------------------------------- meta
def meta(mk="US", fx_as_of=None):
    m = {}

    def put(keys, group, unit, label, tip):
        for k in ([keys] if isinstance(keys, str) else keys):
            m[k] = {"label": label, "unit": unit, "tip": tip, "group": group}
    put("s", "Profile", "text", "Ticker", "The fund's trading symbol")
    put("x", "Profile", "text", "Exchange", "Where the fund is listed (AMEX = NYSE Arca on TradingView)")
    put("tv", "Profile", "text", "TradingView symbol", "Exchange:ticker as TradingView names it")
    put("n", "Profile", "text", "Name", "The fund's full name")
    put("iss", "Profile", "text", "Issuer", "The company that runs the fund")
    put("br", "Profile", "text", "Brand", "The fund family's brand (iShares, SPDR, Vanguard…)")
    put("ln", "Profile", "date", "Launched", "Date the fund started trading")
    put("age", "Profile", "y", "Age", "Years since launch")
    put("ac", "Profile", "text", "Asset class", "What the fund owns: stocks, bonds, commodities, crypto or other")
    put("seg", "Profile", "text", "Segment", "The kind of fund within its asset class")
    put("th", "Profile", "text", "Theme", "The finest grouping: the sector, theme, factor, country or bond type")
    put("geo", "Profile", "text", "Region", "Where the fund's holdings are")
    put("lev", "Profile", "x", "Leverage", "Daily multiple of the underlying: 3 = three times, −1 = inverse; 1 = plain")
    put("kind", "Profile", "text", "Type", "ETF owns assets; an ETN is a bank's IOU tracking an index (carries the bank's credit risk)")
    put("act", "Profile", "flag", "Active", "1 = a manager picks the holdings; 0 = follows an index")
    put("idx", "Profile", "text", "Index", "The index the fund tracks (blank for active funds)")
    put("prov", "Profile", "text", "Index provider", "Who calculates the index")
    put("strat", "Profile", "text", "Strategy", "TradingView's strategy label (Vanilla = plain index tracking)")
    put("wt", "Profile", "text", "Weighting", "How holdings are weighted (market cap, equal, …)")
    put("dom", "Profile", "text", "Domicile", "Country where the fund is legally based")
    put("cur", "Profile", "text", "Currency", "Trading currency")
    put("pb", "Profile", "n", "Profile shard", "Which etf/p/NN.json file holds this fund's profile")
    put("px", "Profile", "$", "Price", "Last close")
    put("aum", "Flows & size", "$", "AUM", "Assets under management: the money in the fund")
    put("dv30", "Flows & size", "$", "$ traded/day", "Average dollars traded per day over 30 days (volume × price)")
    put("pd", "Flows & size", "%", "Prem/disc", "Price vs the value of the holdings (NAV); + = you pay a premium")
    put("hc", "Flows & size", "n", "Holdings", "Number of positions the fund holds")
    put("t10", "Flows & size", "%", "Top-10 %", "Share of the fund in its 10 largest positions (concentration)")
    put("er", "Cost & income", "%", "Expense ratio", "Yearly fee; 0.20% = $20 a year per $10,000")
    put("yld", "Cost & income", "%", "Yield", "Dividends paid over the last year ÷ price")
    put("dfreq", "Cost & income", "text", "Pays", "How often the fund pays dividends")
    win_lab = {"1d": "1D", "1w": "1W", "2w": "2W", "3w": "3W", "1m": "1M", "3m": "3M", "6m": "6M",
               "ytd": "YTD", "1y": "1Y", "2y": "2Y", "3y": "3Y", "5y": "5Y", "10y": "10Y",
               "15y": "15Y", "sl": "Since launch"}
    for w, lab in win_lab.items():
        put("r" + w, "Performance", "%", f"TR {lab}",
            f"Total return over {lab if w != 'sl' else 'the fund’s life'} with dividends reinvested")
        put("p" + w, "Performance", "%", f"Price {lab}",
            f"Price change over {lab if w != 'sl' else 'the fund’s life'}, dividends ignored")
    for k, lab in (("a2y", "2Y"), ("a3y", "3Y"), ("a5y", "5Y"), ("a10y", "10Y"), ("a15y", "15Y"),
                   ("asl", "since launch")):
        put(k, "Performance", "%", f"TR {lab} /yr",
            f"Total return {lab} expressed per year (compound annual rate)")
    put("vol1y", "Risk", "%", "Vol 1Y", "How much the fund swings: yearly standard deviation of daily returns")
    put("mdd1y", "Risk", "%", "Max DD 1Y", "Worst fall from a peak to a low in the last year")
    put("mdd5y", "Risk", "%", "Max DD 5Y", "Worst fall from a peak to a low in the last 5 years")
    put("mdda", "Risk", "%", "Max DD all", "Worst fall from a peak to a low since launch")
    put("cdd", "Risk", "%", "Off high", "How far below its all-time high (total return) the fund is now")
    put("beta1y", "Risk", "x", "Beta", "Moves vs SPY: 1.5 = typically 1.5% when SPY moves 1%")
    put("corr1y", "Risk", "x", "Corr SPY", "How closely daily moves follow SPY (1 = in lockstep, 0 = unrelated)")
    put("shp3y", "Risk", "x", "Sharpe 3Y", "Return above cash per unit of risk over 3 years; above 1 is strong")
    put("srt3y", "Risk", "x", "Sortino 3Y", "Like Sharpe but counts only downside swings")
    put("upc3y", "Risk", "x", "Up capture", "Share of SPY's up months the fund captured (3Y); 1.1 = 110%")
    put("dnc3y", "Risk", "x", "Down capture", "Share of SPY's down months the fund suffered (3Y); lower is better")
    put("h52", "Trend", "%", "vs 52w high", "How far below its 52-week high the price is")
    put("l52", "Trend", "%", "vs 52w low", "How far above its 52-week low the price is")
    put("ma50", "Trend", "%", "vs 50-day", "Price vs its 50-day average; + = above")
    put("ma200", "Trend", "%", "vs 200-day", "Price vs its 200-day average; + = above (uptrend)")
    put("rsi", "Trend", "n", "RSI", "14-day momentum gauge 0–100; above 70 = stretched, below 30 = washed out")
    put("mom", "Trend", "%", "12-1 mom", "Total return from 12 months ago to 1 month ago (skips the last month)")
    put("rs1m", "Trend", "%", "RS 1M", "1-month total return relative to SPY; + = beat SPY")
    put("rs3m", "Trend", "%", "RS 3M", "3-month total return relative to SPY; + = beat SPY")
    put("f1m", "Flows & size", "$", "Flows 1M", "New money in minus money out, last month")
    put("f3m", "Flows & size", "$", "Flows 3M", "Net new money, last 3 months")
    put("fytd", "Flows & size", "$", "Flows YTD", "Net new money since 1 January")
    put("f1y", "Flows & size", "$", "Flows 1Y", "Net new money, last 12 months")
    put("f1mp", "Flows & size", "%", "Flows 1M %", "1M flows as a share of the assets they flowed into")
    put("f1yp", "Flows & size", "%", "Flows 1Y %", "1Y flows as a share of the assets they flowed into")
    put("und", "Leveraged", "text", "Underlying",
        "What the leverage multiplies: the largest plain fund on the same index, or for a single-stock "
        "fund the stock itself (identified from the fund's name, holdings and index; blank when unsure)")
    put("uk", "Leveraged", "text", "Underlying kind", "f = a plain ETF, s = the stock itself (single-stock fund)")
    put("un", "Leveraged", "text", "Underlying name", "The stock's name, for a single-stock fund")
    put("utv", "Leveraged", "text", "Underlying symbol", "The stock's TradingView symbol (exchange:ticker), for a single-stock fund")
    put(["ur1m", "ur3m", "ur1y"], "Leveraged", "%", "Underlying",
        "The underlying's total return over the same window (same start date as the fund)")
    m["ur1m"]["label"], m["ur3m"]["label"], m["ur1y"]["label"] = "Underlying 1M", "Underlying 3M", "Underlying 1Y"
    put(["dec1m", "dec3m", "dec1y"], "Leveraged", "%", "Decay",
        "Fund return minus leverage × underlying return; negative = lost to daily resetting")
    m["dec1m"]["label"], m["dec3m"]["label"], m["dec1y"]["label"] = "Decay 1M", "Decay 3M", "Decay 1Y"
    put("clos", "Profile", "flag", "Closure risk", "AUM under $25M after a year or more: small funds often close")
    put("new", "Profile", "flag", "New", "Launched in the last 90 days")
    put("oi", "Profile", "flag", "Option income", "Sells options for income (covered call / YieldMax style)")
    put("single", "Profile", "flag", "Single stock", "Built on one company's shares")
    put("buf", "Profile", "flag", "Buffer", "Defined-outcome fund: caps gains to cushion losses over a set period")
    put("dq", "Profile", "flag", "Data check", "TradingView's price history has a one-day jump that reverses the next day — returns and drawdowns spanning that date may be wrong")
    put("rb", "Performance", "flag", "TV basis",
        "1 = returns from TradingView's NAV total return / price figures (no daily history yet)")
    put("mk", "Profile", "text", "Market",
        "Where the fund is listed: US, JP Japan, KR Korea, TW Taiwan, HK Hong Kong, IN India")
    put("xl", "Profile", "text", "Cross-listing of",
        "This line is a local listing of a US fund (same ISIN): its AUM is the whole US fund's, "
        "so it is never added to the market's total, and its flows are shown on the US fund")
    if mk != "US":
        M = ec.MARKET[mk]
        b = f"{M['bench_n']} ({ec.plain(M['bench'])})"
        cur, fxd = M["cur"], fx_as_of or "the as-of"
        m["px"]["tip"] = f"Last close, in the fund's trading currency ({cur} for {M['short']})"
        for k in R_KEYS + P_KEYS + A_KEYS:
            m[k]["tip"] += f" — in the fund's trading currency ({cur})"
        for k in ("aum", "dv30", "f1m", "f3m", "fytd", "f1y"):
            m[k]["tip"] += f" — in US$ at the {fxd} TradingView FX rate"
        m["beta1y"]["tip"] = f"Moves vs the benchmark {b}: 1.5 = typically 1.5% when it moves 1%"
        m["corr1y"].update(label="Corr bench", tip=f"How closely daily moves follow the benchmark {b} "
                                                   "(1 = in lockstep, 0 = unrelated)")
        m["upc3y"]["tip"] = f"Share of the benchmark's ({b}) up months the fund captured (3Y); 1.1 = 110%"
        m["dnc3y"]["tip"] = f"Share of the benchmark's ({b}) down months the fund suffered (3Y); lower is better"
        m["rs1m"]["tip"] = f"1-month total return relative to the benchmark {b}; + = beat it"
        m["rs3m"]["tip"] = f"3-month total return relative to the benchmark {b}; + = beat it"
        m["shp3y"]["tip"] = ("Return above cash per unit of risk over 3 years; above 1 is strong"
                             + (f" (cash = {ec.plain(M['cash'])} when its history passes the check, "
                                "else 0 — see markets[].rf)" if M.get("cash") else " (cash rate 0: no "
                                "local cash fund with 3 clean years on TradingView)"))
    return m


# --------------------------------------------------------------------------- encode + write
def encode(recs):
    dicts = {c: [] for c in DICT_COLS}
    index = {c: {} for c in DICT_COLS}
    for c in DICT_COLS:          # sorted dictionaries: stable across runs
        vals = sorted({str(r[c]) for r in recs if r[c] not in (None, "")})
        dicts[c] = vals
        index[c] = {v: i for i, v in enumerate(vals)}
    rows = []
    for r in recs:
        row = []
        for c in COLS:
            v = r[c]
            if c in index:
                v = index[c].get(str(v)) if v not in (None, "") else None
            row.append(v)
        rows.append(row)
    return dicts, rows


def market_entry(mk, recs, scan_mk, met_mk, fx, n_bars, as_of=None):
    """One element of the top-level `markets` list (contract v2, brief state/briefs/etf-asia.md)."""
    M = ec.MARKET[mk]
    per_usd = ec.fx_rate(fx, M["cur"])
    as_of = as_of or (met_mk or {}).get("as_of") or (scan_mk or {}).get("as_of")
    cash = (met_mk or {}).get("cash") or {}
    if mk == "US":
        rf = {"tv": M["cash"]}
    elif cash.get("ok") and cash.get("sym"):
        rf = {"tv": cash["sym"], "a3y": cash.get("a3y"), "note": cash.get("note")}
    else:
        rf = {"tv": None, "cand": M.get("cash"),
              "note": cash.get("note") or (
                  "Sharpe/Sortino use a cash rate of 0: no local cash/T-bill fund with 3 clean years "
                  "of daily total-return history on TradingView" if not M.get("cash") else
                  f"Sharpe/Sortino pending: {ec.plain(M['cash'])} is checked once daily bars exist")}
    return {
        "id": mk, "name": M["name"], "short": M["short"], "flag": M["flag"],
        "n": len(recs), "n_main": sum(1 for r in recs if is_main(r)),
        "n_xl": sum(1 for r in recs if r["xl"]), "n_bars": n_bars,
        "aum_usd": int(sum(own_aum(r) or 0 for r in recs)),
        "n_aum": sum(1 for r in recs if own_aum(r) is not None),
        "as_of": as_of, "cur": M["cur"],
        "fx_usd": 1 if mk == "US" else (round(1.0 / per_usd, 10) if per_usd else None),
        "fx_as_of": None if mk == "US" else fx.get("as_of"),
        "bench": {"s": ec.fund_key(M["bench"], mk), "tv": M["bench"], "n": M["bench_n"]},
        "rf": rf, "file": None if mk == "US" else f"etf/m/{mk}.json",
    }


def build(write=True):
    t0 = time.time()
    scan = ec.read_json(ec.SCAN_JSON, {}) or {}
    srows = scan.get("rows") or {}
    if not srows:
        raise SystemExit("no data/etf/scan.json - run pipeline/fetch_etf_scan.py first")
    fx = scan.get("fx") or {}
    scan_mk = scan.get("markets") or {}
    labj = ec.read_json(ec.LABELS_JSON, {}) or {}
    maps = labj.get("maps") or {}
    GEO_VOTES.clear()
    GEO_VOTES.update((labj.get("votes") or {}).get("holdings_region") or {})
    profiles = load_profiles()
    mj = ec.read_json(ec.METRICS_JSON, {}) or {}
    metrics = mj.get("m") or {}
    met_mk = mj.get("markets") or {"US": {"as_of": mj.get("as_of")}}
    dqmap = mj.get("dq") or {}                         # {tvsym: [[date, move, next], ...]}
    log(f"inputs: {len(srows)} funds, {len(profiles)} profiles, {len(metrics)} metric rows, "
        f"labels for {sum(len(v) for v in maps.values())} codes, fx {fx.get('how')} {fx.get('as_of')}")

    by_mk_rows = collections.defaultdict(dict)
    for tv, r in srows.items():
        by_mk_rows[ec.market_of(tv, r)][tv] = r
    # as_of: the US keeps v1's (the scan's last session); elsewhere the market's daily-bar metrics
    # date when there is one (a midday scan already sees today's part session), else the scan's
    as_of_s = {"US": scan.get("as_of") or time.strftime("%Y-%m-%d")}
    for mk in ec.MARKET_IDS[1:]:
        as_of_s[mk] = ((met_mk.get(mk) or {}).get("as_of") or (scan_mk.get(mk) or {}).get("as_of")
                       or time.strftime("%Y-%m-%d"))
    # US records first: a non-US line with a US fund's ISIN becomes its cross-listing (xl)
    recs_mk = {}
    us_isin = {}
    for mk in ec.MARKET_IDS:
        as_of = parse_date(as_of_s[mk])
        recs = []
        for tv, r in by_mk_rows.get(mk, {}).items():
            rec = build_row(tv, r, profiles.get(tv) or {}, maps, metrics.get(tv), as_of,
                            fx=fx, us_isin=us_isin if mk != "US" else None)
            rec["_vm"] = pct(r.get("Volatility.M"))       # summary-only fallback for vol
            rec["_isin"] = r.get("isin")
            rec["dq"] = len(dqmap.get(tv) or [])
            recs.append(rec)
        if mk == "US":
            us_isin = {rec["_isin"]: rec for rec in recs if rec["_isin"]}
        recs_mk[mk] = recs

    uj = ec.read_json(ec.UND_JSON, {}) or {}
    ust = uj.get("stocks") or {}
    unds = {tv: {"s": v["s"], "n": (ust.get(v["s"]) or {}).get("n")}
            for tv, v in (uj.get("u") or {}).items() if isinstance(v, dict) and v.get("s")}
    mt_by, payloads, all_recs, entries, stats_mk = {}, {}, [], [], {}
    for mk in ec.MARKET_IDS:
        recs = recs_mk[mk]
        M = ec.MARKET[mk]
        bench_s = ec.fund_key(M["bench"], mk)
        rows_by_s = {r["s"]: r for r in recs}
        # single-stock underlyings stay US-only (decision 8)
        add_relative(rows_by_s, parse_date(as_of_s[mk]), unds if mk == "US" else None,
                     (mj.get("und") or {}) if mk == "US" else None, bench_s=bench_s)
        for r in recs:
            finish_row(r)
        recs.sort(key=lambda r: (-(own_aum(r) or 0), -(r["dv30"] or 0), r["s"]))
        n_met = sum(1 for r in recs if r["rb"] == 0)
        mm = met_mk.get(mk) or {}
        basis_note = {
            "metrics_as_of": mm.get("as_of") if mm else None, "funds_bars": n_met,
            "funds_tv": len(recs) - n_met,
            "text": (f"{n_met} funds: returns and risk from daily total-return bars (dividends "
                     f"reinvested); {len(recs) - n_met} funds: TradingView's NAV total return "
                     "(1M–5Y) and price change; windows TradingView does not serve are blank"
                     + ("" if mk == "US" else f"; returns in the fund's trading currency ({M['cur']})")),
        }
        tax_rows = node_rows(recs)
        summary = build_summary(recs, rows_by_s, tax_rows, as_of_s[mk], basis_note, mk=mk)
        bench = {}
        for s in (BENCH if mk == "US" else [bench_s] + ([ec.fund_key(M["cash"], mk)] if M.get("cash") else [])):
            r = rows_by_s.get(s)
            if r:
                bench[s] = {k: r[k] for k in R_KEYS + A_KEYS + P_KEYS + RISK_KEYS + TREND_KEYS
                            + ["px", "aum", "rb"] if r[k] is not None}
        mt = meta(mk, fx.get("as_of"))
        for k in R_KEYS + A_KEYS:
            mt[k]["basis"] = basis_note["text"]
        for k in P_KEYS:
            mt[k]["basis"] = (f"{n_met} funds from split-adjusted daily bars; "
                              f"{len(recs) - n_met} from TradingView Perf.* (price change)")
        entries.append(market_entry(mk, recs, scan_mk.get(mk), met_mk.get(mk), fx, n_met, as_of_s[mk]))
        for r in recs:
            r.pop("_vm", None)
        dicts, rows = encode(recs)
        payloads[mk] = {"v": V, "as_of": as_of_s[mk], "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                        "mk": mk, "n": len(rows), "cols": COLS, "dict": dicts, "rows": rows,
                        "taxonomy": tax_rows, "summary": summary, "bench": bench, "meta": mt,
                        "ac_chips": {"Equity": ["Equity"], "Bonds": ["Bonds"],
                                     "Commodities": ["Commodities"], "Crypto": ["Crypto"],
                                     "Other": ["Currency", "Multi-asset & alternatives"]},
                        "basis": basis_note}
        all_recs += recs
        stats_mk[mk] = {"n": len(rows), "metrics": n_met}
    blobs = {}
    for mk, out in payloads.items():
        out["markets"] = entries
        blobs[mk] = json.dumps(out, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        stats_mk[mk]["bytes"] = len(blobs[mk].encode())

    # shards + holders (every market; a fund's shard comes from its key)
    weekly = load_weekly(set(srows))
    shards = collections.defaultdict(dict)
    for r in all_recs:
        rec = shard_record(profiles.get(r["tv"]), weekly.get(r["tv"]), r.get("_isin"))
        if dqmap.get(r["tv"]):
            rec["dq"] = dqmap[r["tv"]]
        if rec:
            shards[r["pb"]][r["s"]] = rec
    rows_all = {r["s"]: r for r in all_recs}
    holders = build_holders(rows_all, profiles, as_of_s["US"])
    for r in all_recs:
        r.pop("_isin", None)
    shard_bytes = {b: len(json.dumps(v, ensure_ascii=False, separators=(",", ":"))) for b, v in shards.items()}
    stats = {"funds": len(all_recs), "bytes": stats_mk["US"]["bytes"], "profiles": len(profiles),
             "metrics": sum(v["metrics"] for v in stats_mk.values()), "weekly": len(weekly),
             "shard_funds": sum(len(v) for v in shards.values()),
             "shard_bytes": sum(shard_bytes.values()), "shard_max": max(shard_bytes.values() or [0]),
             "holders": holders["n"], "markets": stats_mk, "secs": round(time.time() - t0, 1)}
    for mk, st in stats_mk.items():
        cap = MAX_BYTES if mk == "US" else MAX_BYTES_M
        if st["bytes"] > cap:
            log(f"WARNING {mk} file is {st['bytes'] / 1e6:.2f} MB > {cap / 1e6:.1f} MB budget")
    if write:
        ec.WEB_P_DIR.mkdir(parents=True, exist_ok=True)
        ec.WEB_M_DIR.mkdir(parents=True, exist_ok=True)
        for mk, blob in blobs.items():
            path = ec.WEB_ETF_JSON if mk == "US" else ec.WEB_M_DIR / f"{mk}.json"
            tmp = path.with_suffix(".json.tmp")
            tmp.write_text(blob, encoding="utf-8")
            tmp.replace(path)
        for b in range(ec.N_BUCKETS):
            ec.write_json_atomic(ec.WEB_P_DIR / f"{b:02d}.json", dict(sorted(shards.get(b, {}).items())))
        ec.write_json_atomic(ec.WEB_HOLDERS_JSON, holders)
    stats["_payloads"] = payloads        # every market's payload (tests, main's contract check)
    return payloads["US"], stats, all_recs


# --------------------------------------------------------------------------- contract check
CONTRACT_TOP = ["v", "as_of", "generated", "n", "cols", "dict", "rows", "taxonomy", "summary",
                "bench", "meta"]
CONTRACT_COLS = (ID_KEYS + SIZE_KEYS + COST_KEYS + R_KEYS + A_KEYS + P_KEYS + RISK_KEYS
                 + TREND_KEYS + FLOW_KEYS + LEV_KEYS + FLAG_KEYS)
SHARD_KEYS = {"d", "idx", "struct", "repl", "tax", "taxd", "divt", "adv", "home", "isin",
              "cusip", "hd", "fa", "top", "sect", "bsect", "asset", "reg", "ser", "dq"}


MARKET_KEYS = ["id", "name", "short", "flag", "n", "n_main", "aum_usd", "as_of", "cur", "fx_usd",
               "bench", "rf", "file"]


def check_markets(lst):
    """Contract v2 `markets` list problems (empty = valid)."""
    errs = []
    if not isinstance(lst, list) or not lst:
        return ["markets is not a non-empty list"]
    ids = [m.get("id") for m in lst if isinstance(m, dict)]
    if len(ids) != len(lst) or len(set(ids)) != len(ids):
        errs.append(f"markets ids bad/duplicate {ids}")
    if "US" not in ids:
        errs.append("markets lacks US")
    for m in lst:
        if not isinstance(m, dict):
            continue
        miss = [k for k in MARKET_KEYS if k not in m]
        if miss:
            errs.append(f"markets[{m.get('id')}] missing {miss}")
            continue
        want = None if m["id"] == "US" else f"etf/m/{m['id']}.json"
        if m["file"] != want:
            errs.append(f"markets[{m['id']}].file {m['file']!r} != {want!r}")
        if not (isinstance(m["bench"], dict) and m["bench"].get("s") and m["bench"].get("tv")):
            errs.append(f"markets[{m['id']}].bench {m['bench']!r}")
        if not isinstance(m["rf"], dict) or "tv" not in m["rf"]:
            errs.append(f"markets[{m['id']}].rf {m['rf']!r}")
        if m["fx_usd"] is not None and not (isinstance(m["fx_usd"], (int, float)) and m["fx_usd"] > 0):
            errs.append(f"markets[{m['id']}].fx_usd {m['fx_usd']!r}")
        if m["n_main"] > m["n"]:
            errs.append(f"markets[{m['id']}] n_main {m['n_main']} > n {m['n']}")
    return errs


def check_payload(d, shards=None, holders=None, size=None, mk=None):
    """List of contract violations (empty = valid). mk = the market the file holds (default: the
    payload's own "mk", else US)."""
    errs = []
    mk = mk or d.get("mk") or "US"
    for k in CONTRACT_TOP:
        if k not in d:
            errs.append(f"missing top-level key {k}")
    if errs:
        return errs
    if d["v"] != V:
        errs.append(f"v={d['v']}")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(d["as_of"])):
        errs.append(f"as_of {d['as_of']!r}")
    cols = d["cols"]
    miss = [c for c in CONTRACT_COLS if c not in cols]
    if miss:
        errs.append(f"cols missing {miss}")
    if len(set(cols)) != len(cols):
        errs.append("duplicate cols")
    if d["n"] != len(d["rows"]):
        errs.append(f"n={d['n']} but {len(d['rows'])} rows")
    ci = {c: i for i, c in enumerate(cols)}
    stray = [c for c in d["dict"] if c not in ci]
    if stray:
        errs.append(f"dict keys without a column {stray}")
    dict_cols = {c: vals for c, vals in d["dict"].items() if c in ci}
    mk_vals = d["dict"].get("mk") if "mk" in ci else None
    seen = set()
    for j, row in enumerate(d["rows"] if not miss else []):   # row checks read the contract columns
        if len(row) != len(cols):
            errs.append(f"row {j} has {len(row)} cells, cols {len(cols)}")
            break
        s = row[ci["s"]]
        if not s or s in seen:
            errs.append(f"row {j}: bad/duplicate ticker {s!r}")
        seen.add(s)
        if row[ci["pb"]] != ec.bucket(s):
            errs.append(f"{s}: pb {row[ci['pb']]} != bucket {ec.bucket(s)}")
        if mk_vals is not None:
            v = row[ci["mk"]]
            rm = mk_vals[v] if isinstance(v, int) and 0 <= v < len(mk_vals) else (mk if v is None else v)
            if rm != mk:
                errs.append(f"{s}: mk {rm!r} in the {mk} file")
            elif mk != "US" and not str(s).endswith("." + mk):
                errs.append(f"{s}: a {mk} key must end in .{mk}")
        for c, vals in dict_cols.items():
            v = row[ci[c]]
            if v is not None and not (isinstance(v, int) and 0 <= v < len(vals)):
                errs.append(f"{s}: {c} index {v!r} out of range")
        for c in R_KEYS + A_KEYS + P_KEYS + ["aum", "er", "yld", "vol1y"] + [
                k for k in ("ur1m", "ur3m", "ur1y", "dec1m", "dec3m", "dec1y") if k in ci]:
            v = row[ci[c]]
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float))):
                errs.append(f"{s}: {c} not numeric ({v!r})")
        if "uk" in ci and row[ci["uk"]] is not None:
            kind = d["dict"]["uk"][row[ci["uk"]]] if isinstance(row[ci["uk"]], int) else None
            if kind not in ("f", "s") or row[ci["und"]] is None:
                errs.append(f"{s}: underlying kind {kind!r} with und {row[ci['und']]!r}")
            elif kind == "s" and row[ci["utv"]] is None:
                errs.append(f"{s}: stock underlying without its TradingView symbol")
        for c in FLAG_KEYS:
            if c == "dq":                               # a count, not a 0/1 flag (True is not a count)
                if isinstance(row[ci[c]], bool) or not (isinstance(row[ci[c]], int) and row[ci[c]] >= 0):
                    errs.append(f"{s}: dq={row[ci[c]]!r}")
                continue
            if row[ci[c]] not in (0, 1):
                errs.append(f"{s}: flag {c}={row[ci[c]]!r}")
        if len(errs) > 30:
            errs.append("... (stopped after 30)")
            return errs
    for c in cols:
        if c not in d["meta"]:
            errs.append(f"meta missing {c}")
        else:
            for f in ("label", "unit", "tip", "group"):
                if not d["meta"][c].get(f):
                    errs.append(f"meta[{c}].{f} empty")
    for k in ("verdict", "six", "heat", "rot", "flows", "trends", "launches"):
        if k not in d["summary"]:
            errs.append(f"summary missing {k}")
    if len(d["summary"].get("six") or []) != 6:
        errs.append("summary.six must have 6 numbers")
    bkey = ec.fund_key(ec.MARKET[mk]["bench"], mk) if mk in ec.MARKET else "SPY"
    if bkey not in d["bench"] and (d["n"] or mk == "US"):     # an empty market has no benchmark row
        errs.append(f"bench lacks {bkey}")
    if "markets" in d:
        errs += check_markets(d["markets"])
    for t in d["taxonomy"]:
        if t.get("lvl") not in ("ac", "seg", "th") or "n" not in t:
            errs.append(f"bad taxonomy row {t}")
            break
    cap = MAX_BYTES if mk == "US" else MAX_BYTES_M
    if size is not None and size > cap:
        errs.append(f"{'etf.json' if mk == 'US' else f'etf/m/{mk}.json'} {size / 1e6:.2f} MB > "
                    f"{cap / 1e6:.1f} MB")
    if shards is not None:
        for b, sh in shards.items():
            for s, rec in sh.items():
                if ec.bucket(s) != b:
                    errs.append(f"shard {b:02d} holds {s} (bucket {ec.bucket(s)})")
                bad = set(rec) - SHARD_KEYS
                if bad:
                    errs.append(f"shard {b:02d} {s}: unknown keys {sorted(bad)}")
                for h in rec.get("top") or []:
                    if len(h) != 5:
                        errs.append(f"{s}: top row {h} not [tvsym,name,w,shchg1m,mv]")
                        break
                ser = rec.get("ser")
                if ser and not (ser.get("step") == "W" and parse_date(ser.get("t0"))):
                    errs.append(f"{s}: bad ser header")
    if holders is not None:
        for k in ("v", "as_of", "h", "names"):
            if k not in holders:
                errs.append(f"holders missing {k}")
        for sym, lst in list((holders.get("h") or {}).items())[:500]:
            if not all(isinstance(e, list) and len(e) == 2 for e in lst):
                errs.append(f"holders[{sym}] malformed")
                break
    return errs


def check_files():
    d = ec.read_json(ec.WEB_ETF_JSON)
    if not d:
        print("FAIL: web/data/etf.json missing or unreadable")
        return 1
    shards = {}
    for b in range(ec.N_BUCKETS):
        p = ec.WEB_P_DIR / f"{b:02d}.json"
        if not p.exists():
            print(f"FAIL: missing {p.relative_to(ec.ROOT)}")
            return 1
        shards[b] = ec.read_json(p, {})
    holders = ec.read_json(ec.WEB_HOLDERS_JSON, {})
    errs = check_payload(d, shards, holders, ec.WEB_ETF_JSON.stat().st_size, mk="US")
    if "markets" not in d:
        errs.append("etf.json lacks the markets list (contract v2)")
    files = {"US": d}
    for m in d.get("markets") or []:
        if not isinstance(m, dict) or not m.get("file"):
            continue
        path = ec.WEB_DATA / m["file"]
        dm = ec.read_json(path)
        if not dm:
            errs.append(f"{m['file']} missing or unreadable")
            continue
        errs += [f"{m['id']}: {e}" for e in check_payload(dm, size=path.stat().st_size, mk=m["id"])]
        if dm.get("markets") != d.get("markets"):
            errs.append(f"{m['file']}: markets list differs from etf.json's")
        if dm.get("n") != m.get("n"):
            errs.append(f"{m['file']}: n {dm.get('n')} != markets[{m['id']}].n {m.get('n')}")
        files[m["id"]] = dm
    keys = collections.Counter()
    for dm in files.values():
        si = dm["cols"].index("s")
        keys.update(r[si] for r in dm["rows"])
    dup = [k for k, n in keys.items() if n > 1]
    if dup:
        errs.append(f"fund keys in more than one file: {dup[:10]}")
    shard_keys = {k for sh in shards.values() for k in sh}
    stray = sorted(shard_keys - set(keys))
    if stray:
        errs.append(f"{len(stray)} shard funds in no market file, e.g. {stray[:5]}")
    for b, sh in shards.items():
        sz = len(json.dumps(sh, ensure_ascii=False, separators=(",", ":")).encode())
        if sz > 2_000_000:
            errs.append(f"etf/p/{b:02d}.json {sz / 1e6:.2f} MB > 2.0 MB")
    n_prof = sum(1 for sh in shards.values() for rec in sh.values() if rec.get("d") or rec.get("top"))
    n_ser = sum(1 for sh in shards.values() for rec in sh.values() if rec.get("ser"))
    for mk, dm in files.items():
        ci = {c: i for i, c in enumerate(dm["cols"])}
        rb = sum(1 for r in dm["rows"] if r[ci["rb"]] == 0)
        size = (ec.WEB_ETF_JSON if mk == "US" else ec.WEB_M_DIR / f"{mk}.json").stat().st_size
        print(f"{mk}: {size / 1e6:.2f} MB  as_of {dm['as_of']}  {dm['n']} funds ({rb} from daily bars)  "
              f"{len(dm['cols'])} cols  taxonomy {len(dm['taxonomy'])} nodes")
    ac_d = d["dict"]["ac"]
    ci = {c: i for i, c in enumerate(d["cols"])}
    by_ac = collections.Counter(ac_d[r[ci["ac"]]] if r[ci["ac"]] is not None else None for r in d["rows"])
    print(f"  US by asset class: {dict(by_ac)}")
    print(f"  shards: {n_prof} funds with a profile, {n_ser} with a weekly series, {len(shard_keys)} funds; "
          f"holders: {len(holders.get('h') or {})} stocks")
    if errs:
        print(f"FAIL: {len(errs)} contract violations")
        for e in errs[:40]:
            print("  -", e)
        return 1
    print("OK: contract valid")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="build and report, write nothing")
    ap.add_argument("--check", action="store_true", help="validate the written files")
    args = ap.parse_args(argv)
    if args.check:
        return check_files()
    out, stats, _ = build(write=not args.dry_run)
    payloads = stats.pop("_payloads", {"US": out})
    errs = []
    for mk, pl in payloads.items():
        errs += [f"{mk}: {e}" for e in check_payload(pl, size=stats["markets"][mk]["bytes"], mk=mk)]
    log(f"{'dry-run' if args.dry_run else 'wrote'}: {stats}")
    if errs:
        log(f"contract problems ({len(errs)}): " + "; ".join(errs[:10]))
        return 1
    for mk, pl in payloads.items():
        log(f"{mk} verdict: " + pl["summary"]["verdict"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
