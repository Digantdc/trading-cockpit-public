#!/usr/bin/env python3
"""adr_home.py — which home listing is the same company as a US line (ADRs, dual listings).

One answer for every builder. Until 2026-11-30 three builders each guessed from market value and first words, and the
guesses moved with prices: Keyera got Equinox Gold's debt, Foxtron got ChipMOS's, a rebuild would have given Korea Zinc
KEPCO's filings and Nongfu Spring NetEase's, and Canadian Natural was tied to Canadian Imperial Bank.

  home_of(us, rows)            reviewed pair from adr_home.json, else a strict name match, else None
  pairs(us_syms, rows)         {us: home} for many

`rows` is {symbol: {"name", "mcap", "region"}}. Market value only ever BREAKS a tie or VETOES a match (a pair more than
VETO apart is a different company or a unit error); it never makes one. Stdlib only.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

MAP = Path(__file__).resolve().parent / "adr_home.json"
VETO = 0.40                    # a reviewed pair whose values differ by more than this is skipped (and reported)
NEAR = 0.06                    # an unreviewed name match must also be this close in market value
# words that say what kind of company or where it is, not which one
GENERIC = set("""inc ltd corp corporation limited holdings holding group company co sponsored unsponsored adr ads american
depositary receipt receipts class common stock the plc and of reg registered ord ordinary shares share nv sa ag spa se ab asa
oyj as de kk bhd tbk pjsc new old global international worldwide united first national general royal imperial great central
north south east west northern southern eastern western pacific atlantic asia asian europe european africa african america
korea korean china chinese japan japanese taiwan canada canadian india indian hong kong singapore australia australian brazil
brazilian mexico israel swiss german british french italian spanish dutch nordic bank banking banco financial finance capital
insurance life trust fund energy power electric electricity gas oil petroleum natural water gold silver copper metals metal
mining mines minerals lithium uranium resources resource royalty royalties steel chemical chemicals pharma pharmaceutical
pharmaceuticals medicine medicines medical health healthcare biotech biotechnology bio therapeutics sciences science systems
system technologies technology tech digital software semiconductor semiconductors electronics electronic industries industrial
industry motor motors auto automotive airlines air rail railway railways transport shipping telecom telecommunications mobile
media entertainment games foods food beverage retail stores brands properties property real estate land infrastructure
construction engineering solutions services service partners products communications communication networks network navigation beijing shanghai shenzhen
guangzhou guangdong hangzhou zhejiang jiangsu nanjing suzhou shandong sichuan hubei wuhan hunan fujian xiamen anhui tianjin
chongqing hainan tokyo osaka seoul taipei mumbai delhi london york texas california ocean everbright""".split())


LEGAL = set("""inc ltd corp corporation limited holdings holding group company co sponsored unsponsored adr ads american
depositary receipt receipts class common stock the plc and of reg registered ord ordinary shares share nv sa ag spa se ab asa
oyj as de kk bhd tbk pjsc bond type bonds preferred preference pref series voting nonvoting non temp temporary rights
issued cumulative pfd shs redeemable convertible depository""".split())


def words(name):
    """every word except legal forms (generic words stay): for names made only of generic words (Japan Airlines)"""
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name or ""))
    return {w for w in re.findall(r"[a-z0-9]+", s.lower()) if len(w) > 1 and w not in LEGAL}


# a company and its listed REIT, fund, SPAC or warrant share a name but are different lines of different businesses
SEPARATE = {"reit", "etf", "fund", "warrant", "warrants", "acquisition", "spac", "royalty", "infrastructure", "partners"}


def tokens(name):
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name or ""))
    return {w for w in re.findall(r"[a-z0-9]+", s.lower()) if len(w) > 1 and w not in GENERIC}


def load(path=MAP):
    try:
        return dict((json.loads(Path(path).read_text(encoding="utf-8")) or {}).get("pairs") or {})
    except (OSError, ValueError):
        return {}


def same_company(a, b):
    """names share at least two thirds of the shorter name's distinctive words (one shared word of two is not enough:
    Charter vs Zoom Communications, BDStar vs Biocytogen (Beijing)); or, when a name has no distinctive word, the full
    names match to within one word (Japan Airlines, Swiss Life, Canadian Natural Resources)"""
    raw = [set(re.findall(r"[a-z0-9]+", str(x or "").lower())) & SEPARATE for x in (a, b)]
    if raw[0] != raw[1]:                               # Heiwa Real Estate is not Heiwa Real Estate REIT
        return False
    ta, tb = tokens(a), tokens(b)
    if ta and tb:
        return len(ta & tb) / min(len(ta), len(tb)) >= 0.66
    wa, wb = words(a), words(b)
    lo, hi = (wa, wb) if len(wa) <= len(wb) else (wb, wa)
    return len(lo) >= 2 and lo <= hi and len(hi) - len(lo) <= 1


def _ratio(a, b):
    try:
        return float(a["mcap"]) / float(b["mcap"])
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None


def home_of(us, rows, region=None, reviewed=None, taken=(), report=None):
    """The home symbol for a US line, or None. region: look only in this market for an unreviewed name match."""
    reviewed = load() if reviewed is None else reviewed
    r = rows.get(us)
    if not r:
        return None
    h = reviewed.get(us)
    if h:
        q = rows.get(h)
        if not q:
            return None                         # the reviewed home line is not carried: never substitute a guess
        x = _ratio(q, r)
        if x is not None and abs(x - 1) > VETO:
            if report is not None:
                report.append(f"{us}->{h}: reviewed pair skipped, market values differ {x:.2f}x")
            return None
        return h
    if region is None:
        return None
    best = None
    for s, q in rows.items():
        if s == us or s in taken or q.get("region") != region or not same_company(r.get("name"), q.get("name")):
            continue
        x = _ratio(q, r)
        if x is None or abs(x - 1) > NEAR:
            continue
        if best is None or abs(x - 1) < best[0]:
            best = (abs(x - 1), s)
    if best and report is not None:
        report.append(f"{us}->{best[1]}: not reviewed yet (name match) — add it to adr_home.json after reading both names")
    return best[1] if best else None


def pairs(us_regions, rows, report=None):
    """{us: home} for {us: home market}. Reviewed pairs first; a home line is never given to two US lines."""
    rev, out = load(), {}
    for us in us_regions:
        if us in rev:
            h = home_of(us, rows, reviewed=rev, report=report)
            if h:
                out[us] = h
    taken = set(out.values()) | set(rev.values())
    for us, region in us_regions.items():
        if us in rev or us in out:
            continue
        h = home_of(us, rows, region=region, reviewed=rev, taken=taken, report=report)
        if h:
            out[us] = h
            taken.add(h)
    return out
