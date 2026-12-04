#!/usr/bin/env python3
"""build_dossier.py — the 360° company dossier data layer (DOSSIER_SPEC.md, 2026-11-29).

Every listing the Company view can open (rotation.json rows = cv/index.json) gets fourteen lenses, each with a status
(R researched · A auto complete · P partial · N none, and a `why` on every P/N), a ≤20-word read built from fields, the
auto metrics drawn from data already on the platform, and — where a research module or a 360° lane covers the company —
the researched layer merged in (merge order per lens: 360° lane, newest first > EDD / Product Lab / Build-out / compute
ledger / backlog ledger / debt ledger / guidance > auto).

    python3 pipeline/build_dossier.py                 # build all -> web/data/dossier/
    python3 pipeline/build_dossier.py show DELL       # text coverage card + reads (from the built files)
    python3 pipeline/build_dossier.py due [--n 40]    # stale or missing researched lenses, ranked
    python3 pipeline/build_dossier.py plan --syms DELL,ORCL --lane D01   # lane input -> state/dossier/in/D01.json
    python3 pipeline/build_dossier.py --check [FILE…] # validate lane outputs (state/dossier/out/*.json)

Writes
  web/data/dossier/index.json   as_of, lenses, archetypes, coverage{Lxx:{R,A,P,N,Rs}}, nb, scheme,
                                co{SYM: [archetype, status14, nR, nA, nP, nN, due]}, queue (research next)
  web/data/dossier/b<hh>.json   NB buckets; bucket = "b%02x" % (fnv1a32(SYM) & (NB-1)) — the same FNV-1a the fin shards
                                (web/data/fin/<hh>.json, & 0xff) and the gap board (& 63) use, so the page computes it
                                with the function it already has.

Units: money is USD millions ($M) converted at the TradingView FX close the fin shard carries (`usd` = local units per
USD); percentages are plain numbers (24.5 = 24.5%); ratios are ×. Every block keeps its period label. Rules (spec §0):
inverted framing only — no fair value, target, upside or consensus aggregate ever leaves this file; cases at end-2027.

Stdlib + pandas/pyarrow (already used by the repo) for the two parquet reads. No network.
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import math
import os
import re
import sys
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import adr_home  # noqa: E402
import schedules as SCH  # noqa: E402

ROOT = HERE.parent
WEB = ROOT / "web" / "data"
OUT = WEB / "dossier"
SDIR = ROOT / "state" / "dossier"
LANE_IN, LANE_OUT = SDIR / "in", SDIR / "out"

NB = 256                          # buckets = the fin shards' fnv1a32 & 0xff, so b<hh> shares fin/<hh>.json's id
CASE_END = dt.date(2027, 12, 31)  # the one case date (spec §0.4)
STALE_DAYS = 120                  # researched lens older than this (or than the last report) is R·stale
VERSION = 1

LENSES = [
    ("L01", "Engine", "A", "Who pays it, for what, and how much repeats?"),
    ("L02", "Unit economics", "A", "What does one unit earn, cost and pay back?"),
    ("L03", "Moat", "A", "Why can't rivals take this?"),
    ("L04", "Growth quality", "B", "Is growth real, or carried by the balance sheet?"),
    ("L05", "Cash", "B", "Does profit become cash, after the real costs?"),
    ("L06", "Funding", "C", "Can it pay its debts and fund its plan?"),
    ("L07", "Commitments", "C", "What has it promised and signed, and what has been promised to it?"),
    ("L08", "Delivery", "C", "How does it get achieved, and how is it lost?"),
    ("L09", "Priced in", "D", "What does today's price assume?"),
    ("L10", "Cases", "D", "Bear to bull at end-2027, and which one is priced in?"),
    ("L11", "Positioning", "D", "Who is already in, and what is the market braced for?"),
    ("L12", "Risks", "E", "What kills it, and what would show it first?"),
    ("L13", "People", "E", "Do the people running it allocate capital well, and are they aligned?"),
    ("L14", "Watch", "E", "What happens next, and which numbers change the view?"),
]
LIDS = [x[0] for x in LENSES]
GROUPS = {"A": "How it makes money", "B": "Quality of the numbers", "C": "Obligations",
          "D": "The market's bet", "E": "Risks, people, triggers"}

# ── archetype library (spec §3): L02 unit KPIs · L10 drivers · L07 what to look for ──────────────────────────────────
ARCH = {
    "ai_lab": ("AI lab", ["$/M tokens in·out by tier", "tokens served", "compute $ per revenue $", "gross margin",
                          "revenue per GW", "ARR"], "tokens × price; compute $/GW",
               "multi-year cloud/compute contracts, chip deals, DC JVs"),
    "neocloud": ("Neocloud / AI campus", ["$/MW-yr (critical IT)", "$/GPU-hr", "capex per MW", "utilisation",
                                          "contract years", "cost of debt", "payback"],
                 "MW online × $/MW-yr × utilisation", "leases, DDTLs, take-or-pay, GPU orders"),
    "hyperscaler": ("Hyperscaler", ["cloud growth", "AI run-rate", "capex/revenue", "capex per GW", "RPO",
                                    "depreciation life", "cloud margin"], "GW × revenue per GW",
                    "RPO, leases not commenced, purchase obligations, PPAs"),
    "chip_design": ("Chip design", ["units × ASP", "data-centre share", "gross margin", "inventory days",
                                    "top-customer share"], "units × ASP × GM",
                    "foundry prepayments, purchase obligations"),
    "memory": ("Memory", ["bit growth", "ASP/GB", "cost/GB", "HBM share and price", "gross margin"],
               "bits × (ASP − cost/bit)", "capex plan, customer prepayments"),
    "foundry_osat": ("Foundry / OSAT", ["wafer ASP", "utilisation", "node mix", "advanced-packaging capacity",
                                        "capex/revenue"], "wafers × ASP", "capex, customer prepayments"),
    "semicap": ("Chip equipment", ["system ASP × units", "installed-base service %", "China mix", "backlog"],
                "WFE market × share", "backlog, customer deposits"),
    "hardware_systems": ("Hardware systems", ["AI server backlog and shipments", "GM per server",
                                              "inventory and receivable days", "vendor financing"],
                         "servers × ASP × GM", "backlog, financing receivables, inventory purchase commitments"),
    "networking_optics": ("Networking & optics", ["units × ASP", "800G/1.6T mix", "gross margin",
                                                  "top-customer share"], "units × ASP", "supply and capacity deals"),
    "software_saas": ("Software / SaaS", ["ARR", "NRR", "gross retention", "CAC payback", "Rule of 40", "SBC %"],
                      "customers × ARR/customer × NRR", "RPO, multi-year deals"),
    "internet_platform": ("Internet platform", ["users", "ARPU", "take rate", "ad price growth"], "users × ARPU",
                          "capex, content commitments"),
    "power_utility": ("Power producer / utility", ["rate base growth", "allowed ROE", "$/MWh realised",
                                                   "capacity factor", "PPA price and tenor", "$/kW capex"],
                      "MW × CF × $/MWh", "PPAs, data-centre contracts, capex plan"),
    "power_equipment": ("Power equipment", ["backlog", "book-to-bill", "price per MW", "margin on backlog",
                                            "lead time"], "orders × price × margin", "backlog, capacity expansion"),
    "nuclear_smr": ("Nuclear / SMR / fuel", ["overnight $/kW", "LCOE", "licensing timeline", "fuel cost/lb"],
                    "MW × $/MWh at COD", "offtake (binding vs MOU), government funding"),
    "oil_gas": ("Oil & gas", ["production", "breakeven $/bbl", "reserve life", "F&D cost"],
                "volume × (price − cost)", "capex, LNG contracts"),
    "miners": ("Miner", ["AISC per oz/lb/t", "grade", "reserve life"], "volume × (price − AISC)", "capex, streams"),
    "bank": ("Bank / lender", ["NIM", "loan growth", "cost of risk", "CET1", "ROTE", "deposit beta"],
             "loans × NIM − credit cost", "capital-return plan"),
    "insurer": ("Insurer", ["combined ratio", "reserve development", "investment yield"],
                "premium × (1 − CR) + float × yield", "reinsurance"),
    "reit": ("REIT", ["occupancy", "rent spreads", "NOI growth", "cap rate", "WALT"], "area/MW × rent × occupancy",
             "development pipeline, maturities"),
    "retail_consumer": ("Retail & restaurants", ["same-store sales", "traffic × ticket", "sales per sq ft",
                                                 "gross margin", "inventory turns"], "stores × sales/store × margin",
                        "leases"),
    "auto_ev": ("Autos / EV", ["units", "ASP", "GM per vehicle", "battery $/kWh"], "units × ASP × GM",
                "battery supply deals, capex"),
    "pharma_biotech": ("Pharma / biotech", ["sales per asset", "patent expiry $ by year", "pipeline by stage",
                                            "cash runway"], "assets × sales × success odds",
                       "milestones, royalties, licences"),
    "aero_defence": ("Aerospace & defence", ["backlog", "book-to-bill", "deliveries", "unit price", "margin"],
                     "deliveries × price × margin", "fixed-price exposure"),
    "transport": ("Airline", ["RASM vs CASM", "load factor", "fuel per ASM"], "ASMs × load × yield − CASM",
                  "aircraft orders, leases"),
    "telecom_media": ("Telecom & media", ["ARPU", "churn", "subs", "capex/sales", "content cost"], "subs × ARPU",
                      "spectrum, content"),
    "space": ("Space", ["launches/yr", "$/kg", "subs × ARPU", "constellation capex"], "launches × price; subs × ARPU",
              "launch and government contracts"),
    "crypto_miner": ("Crypto miner", ["hash price", "cost per BTC", "J/TH", "BTC per share"],
                     "EH/s × hash price − power", "power contracts, converts"),
    "general": ("General", ["gross margin", "incremental margin", "FCF margin", "ROIC vs WACC", "asset turn"],
                "revenue × margin", "—"),
}
FIN_ARCH = {"bank", "insurer"}                  # generic margins / funding test do not apply

# named AI-chain names (brief: ANT ai_lab; CRWV NBIS IREN neocloud; hyperscalers; SPCX space; DELL SMCI HPE hardware)
ARCH_OVERRIDE = {
    "ANT": "ai_lab",
    "CRWV": "neocloud", "NBIS": "neocloud", "IREN": "neocloud", "APLD": "neocloud", "WULF": "neocloud",
    "CIFR": "neocloud", "CORZ": "neocloud", "GLXY": "neocloud", "HUT": "neocloud", "WYFI": "neocloud",
    "MSFT": "hyperscaler", "GOOGL": "hyperscaler", "GOOG": "hyperscaler", "AMZN": "hyperscaler",
    "META": "hyperscaler", "ORCL": "hyperscaler", "BABA": "hyperscaler", "9988.HK": "hyperscaler",
    "SPCX": "space", "ASTS": "space", "RKLB": "space", "PL": "space", "LUNR": "space", "RDW": "space",
    "FLY": "space", "IRDM": "space", "VSAT": "space", "GSAT": "space", "SATS": "space", "MDA.TO": "space",
    "DELL": "hardware_systems", "SMCI": "hardware_systems", "HPE": "hardware_systems", "HPQ": "hardware_systems",
    "2382.TW": "hardware_systems", "6669.TW": "hardware_systems", "2317.TW": "hardware_systems",
    "3231.TW": "hardware_systems", "2356.TW": "hardware_systems", "0992.HK": "hardware_systems",
    "NVDA": "chip_design", "AMD": "chip_design", "AVGO": "chip_design", "MRVL": "chip_design", "ARM": "chip_design",
    "ALAB": "chip_design", "QCOM": "chip_design", "2454.TW": "chip_design", "INTC": "chip_design",
    "MU": "memory", "SNDK": "memory", "000660.KS": "memory", "SKHY": "memory", "005930.KS": "memory",
    "005935.KS": "memory", "285A.T": "memory", "WDC": "memory", "STX": "memory", "2408.TW": "memory",
    "2330.TW": "foundry_osat", "TSM": "foundry_osat", "2303.TW": "foundry_osat", "UMC": "foundry_osat",
    "GFS": "foundry_osat", "0981.HK": "foundry_osat", "688981.SS": "foundry_osat", "1347.HK": "foundry_osat",
    "3711.TW": "foundry_osat", "ASX": "foundry_osat", "AMKR": "foundry_osat", "TSEM": "foundry_osat",
    "ASML": "semicap", "ASML.AS": "semicap", "AMAT": "semicap", "LRCX": "semicap", "KLAC": "semicap",
    "8035.T": "semicap", "6146.T": "semicap", "6857.T": "semicap", "TER": "semicap", "ONTO": "semicap",
    "CAMT": "semicap", "ACMR": "semicap", "FORM": "semicap", "KLIC": "semicap", "BESI.AS": "semicap",
    "ANET": "networking_optics", "LITE": "networking_optics", "COHR": "networking_optics", "CRDO": "networking_optics",
    "CIEN": "networking_optics", "CSCO": "networking_optics", "FN": "networking_optics", "AAOI": "networking_optics",
    "300308.SZ": "networking_optics", "300502.SZ": "networking_optics", "GLW": "networking_optics",
    "CRM": "software_saas", "NOW": "software_saas", "SNOW": "software_saas", "DDOG": "software_saas",
    "PLTR": "software_saas", "ADBE": "software_saas", "SAP.DE": "software_saas", "SAP": "software_saas",
    "CEG": "power_utility", "VST": "power_utility", "NEE": "power_utility", "TLN": "power_utility",
    "GEV": "power_equipment", "ETN": "power_equipment", "VRT": "power_equipment", "BE": "power_equipment",
    "PWR": "power_equipment", "NVT": "power_equipment", "MOD": "power_equipment",
    "OKLO": "nuclear_smr", "SMR": "nuclear_smr", "CCJ": "nuclear_smr", "NNE": "nuclear_smr", "LEU": "nuclear_smr",
    "BWXT": "nuclear_smr", "UEC": "nuclear_smr", "NXE": "nuclear_smr", "DNN": "nuclear_smr", "CCO.TO": "nuclear_smr",
    "XOM": "oil_gas", "OXY": "oil_gas", "FCX": "miners", "NEM": "miners",
    "JPM": "bank", "D05.SI": "bank", "EQIX": "reit", "DLR": "reit", "COST": "retail_consumer",
    "WMT": "retail_consumer", "TSLA": "auto_ev", "LLY": "pharma_biotech", "BA": "aero_defence", "LMT": "aero_defence",
    "DAL": "transport", "MARA": "crypto_miner", "RIOT": "crypto_miner", "CLSK": "crypto_miner",
    "BTDR": "crypto_miner", "BITF": "crypto_miner", "HIVE": "crypto_miner", "CANG": "crypto_miner",
}
# backlog.json curated groups -> archetype (a group the owner's research already sorted)
GROUP_ARCH = {"gpu_cloud": "neocloud", "campus_host": "neocloud", "hyperscaler": "hyperscaler",
              "chip_supplier": "chip_design", "power_infra": "power_equipment", "power_grid": "power_equipment",
              "aero_defense": "aero_defence"}
ROUTE_ARCH = {"bank": "bank", "lender": "bank", "insurer": "insurer", "reit": "reit", "biotech_loss": "pharma_biotech"}
IND_ARCH = {
    "Semiconductors": "chip_design", "Electronic Production Equipment": "semicap",
    "Computer Processing Hardware": "hardware_systems", "Computer Peripherals": "hardware_systems",
    "Telecommunications Equipment": "networking_optics", "Computer Communications": "networking_optics",
    "Packaged Software": "software_saas", "Data Processing Services": "software_saas",
    "Internet Software/Services": "internet_platform", "Internet Retail": "internet_platform",
    "Electric Utilities": "power_utility", "Alternative Power Generation": "power_utility",
    "Gas Distributors": "power_utility", "Water Utilities": "power_utility",
    "Electrical Products": "power_equipment",
    "Integrated Oil": "oil_gas", "Oil & Gas Production": "oil_gas", "Oil Refining/Marketing": "oil_gas",
    "Oil & Gas Pipelines": "oil_gas", "Contract Drilling": "oil_gas", "Oilfield Services/Equipment": "oil_gas",
    "Precious Metals": "miners", "Other Metals/Minerals": "miners", "Coal": "miners",
    "Major Banks": "bank", "Regional Banks": "bank", "Savings Banks": "bank",
    "Multi-Line Insurance": "insurer", "Property/Casualty Insurance": "insurer", "Life/Health Insurance": "insurer",
    "Specialty Insurance": "insurer", "Real Estate Investment Trusts": "reit",
    "Specialty Stores": "retail_consumer", "Department Stores": "retail_consumer", "Discount Stores": "retail_consumer",
    "Food Retail": "retail_consumer", "Drugstore Chains": "retail_consumer", "Home Improvement Chains": "retail_consumer",
    "Apparel/Footwear Retail": "retail_consumer", "Electronics/Appliance Stores": "retail_consumer",
    "Restaurants": "retail_consumer", "Motor Vehicles": "auto_ev",
    "Pharmaceuticals: Major": "pharma_biotech", "Pharmaceuticals: Other": "pharma_biotech",
    "Pharmaceuticals: Generic": "pharma_biotech", "Biotechnology": "pharma_biotech",
    "Aerospace & Defense": "aero_defence", "Airlines": "transport",
    "Major Telecommunications": "telecom_media", "Wireless Telecommunications": "telecom_media",
    "Specialty Telecommunications": "telecom_media", "Cable/Satellite TV": "telecom_media",
    "Broadcasting": "telecom_media", "Movies/Entertainment": "telecom_media", "Media Conglomerates": "telecom_media",
    "Publishing: Books/Magazines": "telecom_media", "Publishing: Newspapers": "telecom_media",
}
SECTOR_ARCH = {"Utilities": "power_utility", "Power & Utilities": "power_utility", "Energy": "oil_gas",
               "Oil & Gas": "oil_gas", "Telecom": "telecom_media", "Media": "telecom_media"}
FIN_SECTORS = {"Financials", "Real Estate", "Realty"}

GAP_LABEL = {"real": "Backed by cash", "watch": "Watch", "stretched": "Stretched", "artificial": "Balance-sheet growth"}
VDICT = {"priced_low": "Priced low", "terminal_bet": "Terminal", "demanding": "Demanding", "credit_warn": "Credit",
         "burns_capital": "Burns capital"}
# words a researched lane may never write (spec §0.3, brief M3)
BANNED = re.compile(r"\b(fair[ -]value|price[ -]target|target[ -]price|upside|undervalued|overvalued|PT)\b", re.I)
MON = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


# ═════════════════════════════════════════ small helpers ═════════════════════════════════════════════════════════════
def fnv1a(s):
    h = 0x811C9DC5
    for b in s.encode("utf-8"):
        h ^= b
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h


def bucket_of(sym, nb=NB):
    return f"b{fnv1a(sym) & (nb - 1):02x}"


def num(x):
    if x is None or isinstance(x, bool):
        return None
    if isinstance(x, (int, float)) and math.isfinite(x):
        return float(x)
    return None


def rnd(x, nd=1):
    x = num(x)
    if x is None:
        return None
    return int(round(x)) if nd == 0 else round(x, nd)


def mny(x):
    """USD millions, compact: 1 dp under 100, whole millions above"""
    x = num(x)
    if x is None:
        return None
    return round(x, 1) if abs(x) < 100 else int(round(x))


def first(arr, i=0):
    try:
        return num(arr[i])
    except (TypeError, IndexError):
        return None


def d_iso(s):
    try:
        return dt.date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def mlabel(iso):
    d = d_iso(iso)
    return f"{MON[d.month]}-{d.year % 100:02d}" if d else None


def fm(v):
    """money in $M -> '$1.2B'"""
    v = num(v)
    if v is None:
        return "n/a"
    s = "-" if v < 0 else ""
    a = abs(v)
    if a < 0.05:
        return "$0"
    if a >= 1e6:
        return f"{s}${a / 1e6:.1f}T"
    if a >= 1e4:
        return f"{s}${a / 1e3:.0f}B"
    if a >= 1e3:
        return f"{s}${a / 1e3:.1f}B"
    if a >= 10:
        return f"{s}${a:.0f}M"
    return f"{s}${a:.1f}M"


def fp(v, nd=0, sign=False):
    v = num(v)
    if v is None:
        return "n/a"
    t = f"{v:+.{nd}f}%" if sign else f"{v:.{nd}f}%"
    return t


def fx_(v, nd=1):
    v = num(v)
    return "n/a" if v is None else f"{v:.{nd}f}×"


def fdate(iso, today):
    d = d_iso(iso)
    if not d:
        return "n/a"
    return f"{d.day} {MON[d.month]}" if abs((d - today).days) < 300 else f"{MON[d.month]} {d.year}"


def cap1(s):
    return s[:1].upper() + s[1:] if s else s


def words(s, n=20):
    w = s.split()
    return s if len(w) <= n else " ".join(w[:n]).rstrip(",;·") + "…"


def cagr(a, b, yrs):
    a, b = num(a), num(b)
    if a is None or b is None or a <= 0 or b <= 0 or yrs <= 0:
        return None
    return ((a / b) ** (1 / yrs) - 1) * 100


def pctile_in(v, vals):
    """rank of v among vals (descending) -> (rank, n)"""
    xs = sorted([x for x in vals if num(x) is not None], reverse=True)
    if num(v) is None or not xs:
        return None
    return [1 + sum(1 for x in xs if x > v), len(xs)]


def load(p, default=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def atomic_write(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp_", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(obj, f, separators=(",", ":"), ensure_ascii=False)
    os.chmod(tmp, 0o644)                                 # mkstemp makes 0600; data files are world-readable like the rest
    os.replace(tmp, path)
    return path.stat().st_size


NA_TXT = {}                       # structural-absence reasons, interned: text -> code (index.json `na_txt`)


def na_code(t):
    if t not in NA_TXT:
        NA_TXT[t] = f"n{len(NA_TXT) + 1}"
    return NA_TXT[t]


# the researched slots each lens still needs when it is not R (index.json lenses[].todo; per archetype KPIs for L02)
TODO = {
    "L01": ["segments (name, revenue, growth, margin)", "pricing model", "recurring %", "top customer % (+ who)", "geography"],
    "L02": ["archetype KPIs (index archetypes[].kpis) with period and source", "unit waterfall", "payback years"],
    "L03": ["share vs rivals", "moat grade with evidence", "who is gaining"],
    "L04": ["cause and management's explanation for each red test"],
    "L05": ["maintenance vs growth capex", "capitalised costs", "one-offs"],
    "L06": ["facilities (size, drawn, rate, maturity, recourse)", "off-balance-sheet obligations", "covenants"],
    "L07": ["two-sided commitments ledger (counterparty, amount, dates, status)", "funding mismatches"],
    "L08": ["≥2 gates (date, threshold, status)", "paths up / paths down", "guidance credibility"],
    "L09": ["note when the delivered base misleads (optional)"],
    "L10": ["bear / base / bull at end-2027 with drivers and must-be-true", "swing factors"],
    "L11": ["ownership shifts, insider programmes, index events"],
    "L12": ["≥5 risks with likelihood, severity and an early-warning metric"],
    "L13": ["management (role, name, since)", "pay tied to", "insider ownership", "governance flags"],
    "L14": ["≥3 thresholds that change the view (metric, level, meaning)", "dated gates"],
}


NOTES = {
    "money": "USD millions at the TradingView FX close in the fin shard (record fx = local units per USD)",
    "L05.wf": "ni + da + wc = ocf (nc = da + wc when D&A is not served); ocf + capex(neg) = fcf; fcf + sbc(neg) = fcf_sbc",
    "L07": "by = owed by it, to = owed to it. Firm amounts are added up; contingent (guarantees, letters of credit), "
           "optional (buybacks), planned (guided capex), part-of-another (time deposits), outdated and lender credit lines are "
           "shown, never added. The biggest commitments are only in the filing's text: those in commitments_text.json were "
           "read by hand and replace the tags. Schedules come from SEC tags, kept only when their rows add up to the filed total, dated by "
           "schedules.py; purchase commitments use the largest single tag, because tags overlap. wall = firm dated amounts "
           "by when they fall due, plus what carries no date. A missing backlog counts as an answer only in industries that "
           "sell on the spot (shops, restaurants, oil and gas producers, miners): never pipelines, drillers, shippers or banks.",
    "L06.mat": "what falls due, from the latest balance date: the filing's maturity table (a 10-Q's first row is only the "
               "rest of the fiscal year, so rows are dated first), never less than the current-debt line, because commercial "
               "paper and bank lines are not in the table; else bonds, when they are 80–110% of debt; else the short-term "
               "debt line, with later years unknown.",
    "L08.fund": "sources = cash + ocf2 (2 × TTM operating cash when positive) + undrawn credit (debt ledger, else the "
                "filing's own remaining-capacity tag); uses = mat24 (maturities ≤ 24 months) + capex2 (2 × guided annual "
                "capex, else 2 × TTM capex) + burn2 (2 × negative operating cash). OCF, not FCF, is the source because "
                "capex is a use (FCF would count it twice). mat_basis: known = dated maturities; worst = no dates, but "
                "covered even if every borrowing fell due; floor = no dates, and the known minimum alone must be partly "
                "refinanced; range = "
                "the answer depends on when the debt falls due (cover_lo to cover_hi). po_untimed = purchase obligations "
                "not split by year in filings: shown, not counted. kind: funded · refi (plans are funded, part of the debt must "
                "be rolled over) · short (short even before any debt falls due) · range. note: captive = much of the debt funds "
                "its customers' loans and leases, which repay it (not counted as a source); floorplan = dealers' credit on stock, repaid "
                "as it sells; power_utility and reit = raising "
                "outside money every year is how the business grows, so it is not flagged.",
    "L09.need": "the reverse DCF's required path (Capital, Solve A) replicated: revenue grows g0 fading to gt over 7 "
                "years, FCF margin m0 fading to the NOPAT margin mT; rev_2027 / fcf_2027 = the 12 months to "
                "2027-12-31 (h_yrs from the valuation date); cagr_chk reproduces req_cagr",
    "L10.paths": "reference paths, not forecasts. flat = TTM held; trend = revenue at the 3-year CAGR (2y on a short "
                 "record; '12m' when the last 12 months grew slower — never the faster rate) with the TTM FCF margin; "
                 "street = TradingView next-12-month revenue ('ntm', else next fiscal year 'fy1') extended `ext` years "
                 "to end-2027 at its own growth, FCF at the Street FY margin ('street') or TTM margin ('ttm'). "
                 "place = where the price's needed 2027 revenue sits among them (revenue, because the reverse DCF "
                 "solves revenue growth)",
    "L13.alloc3": "3 fiscal years to `fy`: ocf3 = Σ(FCF + capex), capex3, div3 = Σ DPS × diluted shares (est.), "
                  "ddebt3 = debt change; bb_ttm = net buybacks, last 12 months only",
    "status": "A = every auto metric that can exist for this listing is present (structural absences are listed in "
              "na, not counted); P = some present; N = none; R = researched (module or 360° lane, with sources); "
              "r = researched but stale (older than the last report or 120 days)",
}


def lens(st, read, auto=None, why=None, src=None, as_of=None, na=None, todo=None):
    """one lens record; `src` / `as_of` are set by the research merge (auto lenses read the record's dates)"""
    d = {"st": st, "read": words(read) if read else None}
    if why:
        d["why"] = why
    if src:
        d["src"] = src
    if as_of and src:
        d["as_of"] = as_of
    if auto:
        d["auto"] = {k: v for k, v in auto.items() if v is not None and v != [] and v != {}}
    if na:
        d["na"] = {k: na_code(v) for k, v in na.items()}
    return d


def grade(have, need, na):
    """A when every needed metric is present, P when some are, N when none; why lists what is missing"""
    miss = [k for k in need if k not in have and k not in na]
    if not have:
        return "N", ("; ".join(dict.fromkeys(na[k] for k in need if k in na)) or "no data") if not miss else \
            "missing: " + ", ".join(miss)
    if not miss:
        return "A", None
    st = "P" if have else "N"
    return st, "missing: " + ", ".join(miss)


# ═════════════════════════════════════════ inputs ════════════════════════════════════════════════════════════════════
class Inputs:
    """Every platform file the dossier reads, loaded once."""

    def __init__(self, log=print):
        t0 = time.time()
        self.t = {}

        def tick(k):
            self.t[k] = round(time.time() - t0, 2)

        rot = load(WEB / "rotation.json", {})
        self.as_of = rot.get("as_of")
        self.rot = {r["symbol"]: r for r in rot.get("rows") or [] if r.get("symbol")}
        self.rot_fx = rot.get("fx") or {}
        cvi = load(WEB / "cv" / "index.json", {}) or {}
        self.ls = cvi.get("ls") or {}
        cv_syms = set((cvi.get("colv") or {}).get("symbol") or [])
        self.universe = sorted(self.rot)
        self.cv_mismatch = len(cv_syms ^ set(self.universe)) if cv_syms else None
        tick("rotation")
        fu = load(WEB / "fundamentals.json", {})
        self.fund = fu.get("rows") or {}
        self.fx_mkt = {k: (v.get("ccy"), num(v.get("per_usd"))) for k, v in (fu.get("fx") or {}).items()}
        self.fx_ccy = {}
        for ccy, pu in self.fx_mkt.values():
            if ccy and pu:
                self.fx_ccy[ccy] = pu
        va = load(WEB / "valuation.json", {})
        self.val = va.get("rows") or {}
        self.val_as_of = va.get("as_of")
        self.consts = va.get("constants") or {}
        vm = load(WEB / "valuation_models.json", {})
        self.vm = {s: {"industry": r.get("industry"), "route": r.get("route"), "sector": r.get("sector")}
                   for s, r in (vm.get("rows") or {}).items()}
        tick("markets")
        self.fin = {}
        for p in glob.glob(str(WEB / "fin" / "[0-9a-f][0-9a-f].json")):
            self.fin.update(load(p, {}) or {})
        for r in self.fin.values():                     # fx table: reporting currency -> per USD
            if r.get("cur") and num(r.get("usd")):
                self.fx_ccy.setdefault(r["cur"], num(r["usd"]))
        self.fin_none = load(WEB / "fin" / "_none.json", {}) or {}
        tick("fin")
        gi = load(WEB / "gaps" / "index.json", {}) or {}
        self.gaps_as_of = gi.get("as_of")
        self.gaps_fin = set(gi.get("fin") or [])
        self.gaps_markets = gi.get("markets") or {}
        self.gaps = {}
        for p in glob.glob(str(WEB / "gaps" / "b" / "*.json")):
            self.gaps.update(load(p, {}) or {})
        cols = gi.get("cols") or []
        self.gaps_row = {r[0]: dict(zip(cols, r)) for r in gi.get("rows") or []}
        tick("gaps")
        bl = load(WEB / "backlog.json", {}) or {}
        self.backlog = bl.get("rows") or {}
        self.backlog_alias = bl.get("alias") or {}
        self.backlog_cur = bl.get("cur") or {}
        self.backlog_as_of = bl.get("as_of")
        self.group_of = {}
        for g, v in (bl.get("groups") or {}).items():
            for s in v.get("ids") or []:
                self.group_of.setdefault(s, g)
        di = load(WEB / "debt" / "index.json", {}) or {}
        self.debt = {}
        for p in glob.glob(str(WEB / "debt" / "b*.json")):
            self.debt.update(load(p, {}) or {})
        self.debt_as_of = (di.get("meta") or {}).get("as_of")
        cmx = load(ROOT / "data" / "commitments.json", {}) or {}
        self.commit, self.commit_meta = cmx.get("co") or {}, {k: cmx.get(k) for k in ("as_of", "offline", "n", "check")}
        self.ctext = (load(HERE / "commitments_text.json", {}) or {}).get("co") or {}   # read by hand in the filing
        self.commit_drop = Counter()                     # amounts refused by the size checks (printed by build())
        tick("backlog_debt")
        cb = load(WEB / "company_bonds.json", {}) or {}
        self.cb = cb.get("rows") or {}
        bb = load(WEB / "bonds_by_symbol.json", {}) or {}
        self.bd = bb.get("rows") or {}
        if isinstance(self.bd, list):
            self.bd = {r.get("t"): r for r in self.bd}
        self.bd_as_of = (bb.get("meta") or {}).get("as_of")
        gd = load(WEB / "company_guidance.json", {}) or {}
        self.guid = gd.get("rows") or {}
        tick("bonds_guidance")
        pr = load(WEB / "company_profiles.json", {}) or {}
        self.prof = pr.get("rows") or {}
        self.prof_as_of = pr.get("as_of")
        self.riv = {}
        for p in glob.glob(str(WEB / "cv" / "x" / "*.json")):
            self.riv.update((load(p, {}) or {}).get("riv") or {})
        tick("profiles")
        op = load(WEB / "options.json", {}) or {}
        self.opt = {r["symbol"]: r for r in (op.get("rows") or []) if r.get("symbol")}
        self.opt_as_of = op.get("as_of")
        em = load(WEB / "earnings_moves.json", {}) or {}
        self.emove = {r["symbol"]: r for r in (em.get("rows") or []) if r.get("symbol")}
        ipo = load(WEB / "ipo.json", {}) or {}
        self.lockup = {}
        for r in ipo.get("rows") or []:
            lk = (r.get("dates") or {}).get("lockup")
            if lk and r.get("ticker"):
                self.lockup[r["ticker"]] = lk
        tick("options_ipo")
        # research modules
        self.edd = {}
        for p in glob.glob(str(WEB / "edd" / "co" / "*.json")):
            d = load(p, {})
            if d and d.get("s"):
                self.edd[d["s"]] = d
        eddi = load(WEB / "edd" / "index.json", {}) or {}
        self.edd_next = eddi.get("next") or {}
        self.plab = {}
        for p in glob.glob(str(WEB / "plab" / "co" / "*.json")):
            d = load(p, {})
            if d and d.get("s"):
                self.plab[d["s"]] = d
        pli = load(WEB / "plab" / "index.json", {}) or {}
        self.plab_twins = pli.get("twins") or {}
        self.build = (load(WEB / "plab" / "build" / "index.json", {}) or {}).get("rows") or {}
        ci = load(WEB / "case" / "index.json", {}) or {}
        self.case = {}
        for sym in ci.get("covered") or []:                # build_case.py output (schema case-v1), validated there
            d = load(WEB / "case" / f"{sym}.json")
            if isinstance(d, dict) and d.get("schema") == "case-v1":
                self.case[sym] = d
        lb = load(ROOT / "state" / "labs" / "labs.json", {}) or load(WEB / "labs.json", {}) or {}
        self.labs = lb if lb.get("schema") == "labs-v1" else {}
        self.lab_of = (self.labs.get("covered") or {})
        self.lab_is = {t: L["id"] for L in self.labs.get("labs") or [] for t in L.get("tickers") or []}
        cp = load(WEB / "compute.json", {}) or {}
        self.compute = cp.get("companies") or {}
        self.compute_as_of = cp.get("as_of")
        self.compute_alias = cp.get("alias") or {}
        self.compute_hyper = cp.get("hyper") or {}
        self.compute_hyper_src = cp.get("hyper_sources") or []
        tick("research")
        # valuation history: first/last roic_spread and req_cagr per symbol (the 3-month trend)
        self.vh = {}
        try:
            import pyarrow.parquet as pq
            t = pq.read_table(str(ROOT / "data" / "valuation_history.parquet"),
                              columns=["date", "symbol", "roic_spread", "req_cagr"]).to_pandas()
            t = t.sort_values("date")
            for col in ("roic_spread", "req_cagr"):
                g = t.dropna(subset=[col]).groupby("symbol")
                f, l = g.first(), g.last()
                for s in f.index:
                    self.vh.setdefault(s, {})[col] = [str(f.at[s, "date"])[:10], rnd(f.at[s, col], 2),
                                                      str(l.at[s, "date"])[:10], rnd(l.at[s, col], 2)]
        except Exception as e:                           # noqa: BLE001 — optional context, never fatal
            log(f"WARN valuation_history unreadable: {e}")
        tick("history")
        self.lanes = load_lanes(log)
        tick("lanes")
        self.dups = set(((load(WEB / "dup_lines.json", {}) or {}).get("symbols") or {}).keys())
        self.twins = self._twins()
        tick("twins")

    def _twins(self):
        """other lines of the same company (ADR ↔ home line, share classes): the reviewed ADR list (adr_home.json), the
        modules' own aliases, then dup_lines matched by home market, adr_home's name rule and market cap within 3% —
        company-level modules (bonds, debt pack, research) fall back to a twin when the line itself has none. First
        words plus market cap used to be enough, and tied Canadian Natural to Canadian Imperial Bank (2026-11-30)"""
        tw = defaultdict(list)

        def link(a, b):
            if a and b and a != b and a in self.rot and b in self.rot:
                if b not in tw[a]:
                    tw[a].append(b)
                if a not in tw[b]:
                    tw[b].append(a)

        reviewed = adr_home.load()
        for a, b in reviewed.items():
            link(a, b)
        for m in (self.plab_twins, self.backlog_alias, self.compute_alias):
            for a, b in (m or {}).items():
                link(a, b)
        dup = (load(WEB / "dup_lines.json", {}) or {}).get("symbols") or {}
        by_reg = defaultdict(list)
        for s, r in self.rot.items():
            if s not in dup and num(r.get("mcap")):
                by_reg[r.get("region")].append(s)

        for d, home in dup.items():
            r = self.rot.get(d)
            mc = num((r or {}).get("mcap"))
            if not mc or d in reviewed:
                continue
            reg = {"US": "United States"}.get(home, home)
            best = None
            for s in by_reg.get(reg, []):
                m2 = num(self.rot[s].get("mcap"))
                dev = abs(m2 / mc - 1)
                if dev <= 0.03 and (best is None or dev < best[0]) \
                        and adr_home.same_company(self.rot[s].get("name"), r.get("name")):
                    best = (dev, s)
            if best:
                link(d, best[1])
        return tw

    def pick(self, table, sym):
        """table[sym], else the first twin line's entry: (value, symbol it came from)"""
        v = table.get(sym)
        if v:
            return v, sym
        for t in self.twins.get(sym, []):
            v = table.get(t)
            if v:
                return v, t
        return None, None

    def fx_of(self, ccy):
        return self.fx_ccy.get(ccy)


def load_lanes(log=print):
    """360° research lane outputs: {SYM: [(as_of, lane, company_record), …]} newest first"""
    out = defaultdict(list)
    for p in sorted(glob.glob(str(LANE_OUT / "*.json"))):
        d = load(p)
        if not isinstance(d, dict):
            log(f"WARN lane file unreadable: {p}")
            continue
        lane = d.get("lane") or Path(p).stem
        for sym, rec in (d.get("companies") or {}).items():
            out[sym].append((rec.get("as_of") or d.get("as_of") or "", lane, rec))
    for sym in out:
        out[sym].sort(key=lambda x: x[0], reverse=True)
    return out


# ═════════════════════════════════════════ archetype ═════════════════════════════════════════════════════════════════
CHAIN_RULES = [
    (re.compile(r"foundry|contract chip manufactur|wafer fabrication for", re.I), "foundry_osat"),
    (re.compile(r"\bOSAT\b|assembly(,| and| &) (packaging|test)|back-end|packaging & test", re.I), "foundry_osat"),
    (re.compile(r"memory|DRAM|NAND|\bHBM\b", re.I), "memory"),
    (re.compile(r"wafer-fab equipment|semiconductor equipment|lithograph", re.I), "semicap"),
    (re.compile(r"optical|transceiver|photonic", re.I), "networking_optics"),
]
CROSS_RULES = [
    (re.compile(r"\bnuclear\b|uranium|\bSMR\b|small modular reactor|enrichment", re.I), "nuclear_smr"),
    (re.compile(r"bitcoin min|crypto(currency)? min|hashrate", re.I), "crypto_miner"),
    (re.compile(r"launch (vehicle|services)|satellite (internet|constellation|broadband)|spacecraft", re.I), "space"),
]


def archetype(sym, S):
    """(archetype, how) — override > curated group > route > TV industry (+ chain refinement) > profile > sector"""
    if sym in ARCH_OVERRIDE:
        return ARCH_OVERRIDE[sym], "override"
    if sym in getattr(S, "lab_is", {}):
        return "ai_lab", "labs"
    g = S.group_of.get(sym)
    if g in GROUP_ARCH:
        return GROUP_ARCH[g], "group"
    vm = S.vm.get(sym) or {}
    route, ind = vm.get("route"), vm.get("industry")
    prof = S.prof.get(sym) or {}
    chain = " / ".join(prof.get("chain") or [])
    for rx, a in CROSS_RULES:
        if chain and rx.search(chain):
            return a, "profile"
    if route in ROUTE_ARCH:
        return ROUTE_ARCH[route], "route"
    a = IND_ARCH.get(ind)
    if a:
        if a in ("chip_design", "hardware_systems", "networking_optics") or ind in ("Electronic Components",):
            for rx, a2 in CHAIN_RULES:
                if chain and rx.search(chain):
                    return a2, "industry+profile"
        return a, "industry"
    if ind == "Electronic Components" and chain:
        for rx, a2 in CHAIN_RULES:
            if rx.search(chain):
                return a2, "industry+profile"
    sec = (S.rot.get(sym) or {}).get("sector")
    if sec in SECTOR_ARCH:
        return SECTOR_ARCH[sec], "sector"
    return "general", "fallback"


# ═════════════════════════════════════════ per-company context ══════════════════════════════════════════════════════
class Co:
    """One company's joined rows plus the derived basics every lens reads (money in USD $M)."""

    def __init__(self, sym, S):
        self.sym, self.S = sym, S
        self.rot = S.rot.get(sym) or {}
        self.fund = S.fund.get(sym) or {}
        self.val = S.val.get(sym) or {}
        self.vm = S.vm.get(sym) or {}
        self.fin = S.fin.get(sym)
        self.prof = S.prof.get(sym) or {}
        self.name = self.rot.get("name") or sym
        self.mkt = self.rot.get("region")
        self.sector = self.rot.get("sector")
        self.arch, self.arch_how = archetype(sym, S)
        # lenders / insurers / asset managers: margins, cash conversion and the funding test do not read them
        self.is_fin = self.arch in FIN_ARCH or self.vm.get("route") in ("bank", "lender", "insurer", "assetmgr", "bdc")
        self.today = d_iso(S.as_of) or dt.date.today()
        f = self.fin or {}
        self.ccy = f.get("cur")
        self.fx = num(f.get("usd")) or (S.fx_of(self.ccy) if self.ccy else None)
        self.rel, self.qe, self.nxt, self.nxt_t = f.get("rel"), f.get("qe"), f.get("nxt"), f.get("nxt_t")
        self.ql = f.get("ql") or []
        t, y, s = f.get("t") or {}, f.get("y") or {}, f.get("s") or {}
        self.t, self.y, self.q = t, y, f.get("q") or {}
        self.s_ttm, self.s_fq, self.s_fy = s.get("ttm") or {}, s.get("fq") or {}, s.get("fy") or {}
        self.est = f.get("est") or {}
        self.yl = f.get("yl") or []
        fye = d_iso(f.get("fye"))
        self.fye = fye
        self.t_from_q = False
        if not (t.get("rev") and first(t.get("rev")) is not None) and len(self.q.get("rev") or []) >= 4:
            # TradingView serves no TTM statement (a fresh listing such as SPCX): sum the last four quarters
            tt = {}
            for k in ("rev", "gp", "ebitda", "ni", "fcf", "capex"):
                arr = self.q.get(k) or []
                pts = []
                for i in range(0, max(0, len(arr) - 3)):
                    w = [num(x) for x in arr[i:i + 4]]
                    if len(w) < 4 or any(x is None for x in w):
                        break
                    pts.append(sum(w))
                if pts:
                    tt[k] = pts
            if tt.get("rev"):
                self.t = t = tt
                self.t_from_q = True
        # flow basis: TTM when TradingView serves TTM arrays (or four quarters sum to one), else the last fiscal year
        self.basis = "TTM" if t.get("rev") and first(t.get("rev")) is not None else ("FY" if y.get("rev") else None)
        self.per = (f"TTM {self.ql[0]}" if self.ql else "TTM") if self.basis == "TTM" else \
            (f"FY to {mlabel(f.get('fye'))}" if fye else "FY")
        if self.t_from_q:
            self.per += " (sum of 4 quarters)"
        self._flow = {}
        self.from_ = {}                                  # module -> the twin line it was read from (when not self)
        self.debt = self.pick("debt")
        self.cm = self.pick("commit")
        self.ct = self.pick("ctext")
        self.cb = self.pick("cb")
        self.bd = self.pick("bd")
        self.guid = self.pick("guid")

    def pick(self, attr):
        """a company-level module row for this line, else for a twin line (ADR ↔ home listing)"""
        v, src = self.S.pick(getattr(self.S, attr), self.sym)
        if v and src != self.sym:
            self.from_[attr] = src
        return v or {}

    def usd(self, v):
        """local currency units -> USD $M"""
        v = num(v)
        if v is None or not self.fx:
            return None
        return v / self.fx / 1e6

    def flow(self, k):
        """(USD $M, period label) for a 12-month flow line: TTM array (first non-null of the first two points),
        else the TTM scalar, else the last fiscal year"""
        if k in self._flow:
            return self._flow[k]
        out = (None, None)
        arr = self.t.get(k)
        if self.basis == "TTM" and arr:
            for i in (0, 1):
                v = first(arr, i)
                if v is not None:
                    out = (self.usd(v), f"TTM {self.ql[i]}" if i < len(self.ql) else "TTM")
                    break
        if out[0] is None and k in self.s_ttm and num(self.s_ttm.get(k)) is not None and self.basis == "TTM":
            out = (self.usd(self.s_ttm[k]), self.per)
        if out[0] is None:
            arr = self.y.get(k)
            v = first(arr, 0) if arr else None
            if v is None and k in self.s_fy:
                v = num(self.s_fy.get(k))
            if v is not None:
                out = (self.usd(v), f"FY to {mlabel(self.fye.isoformat())}" if self.fye else "FY")
        self._flow[k] = out
        return out

    def yoy(self, k):
        """12-month growth % of a flow line: TTM vs the TTM a year earlier, else FY vs FY"""
        arr = self.t.get(k)
        if self.basis == "TTM" and arr and len(arr) >= 5:
            a, b = first(arr, 0), first(arr, 4)
            if a is not None and b is not None and b > 0:
                return (a / b - 1) * 100, "TTM YoY"
        arr = self.y.get(k)
        if arr and len(arr) >= 2:
            a, b = first(arr, 0), first(arr, 1)
            if a is not None and b is not None and b > 0:
                return (a / b - 1) * 100, "FY YoY"
        return None, None

    def ocf(self):
        """(operating cash flow USD $M, period) on the same basis as the other flows"""
        if self.basis == "TTM" and num(self.s_ttm.get("ocf")) is not None:
            return self.usd(self.s_ttm["ocf"]), self.per
        f, fp_ = self.flow("fcf")
        cx, _ = self.flow("capex")
        if f is not None and cx is not None:
            return f + abs(cx), fp_
        if num(self.s_fy.get("ocf")) is not None:
            return self.usd(self.s_fy["ocf"]), f"FY to {mlabel(self.fye.isoformat())}" if self.fye else "FY"
        return None, None

    def filed_gm(self):
        """(gross margin %, period) from the company's own filing when the Case file has it, else None. TradingView's line
        can mix two cost definitions (Anthropic: 48.6% against 85.5% in its prospectus), and one page must not show both"""
        fn = (((getattr(self.S, "case", None) or {}).get(self.sym) or {}).get("unit_econ") or {}).get("functional") or {}
        vals, cols = fn.get("gross_margin_pct") or [], fn.get("cols") or []
        v = num(vals[-1]) if vals else None
        return None if v is None else (v, str(cols[-1]) if len(cols) == len(vals) else None)

    def bal(self, k):
        """balance-sheet scalar (USD $M): latest quarter, else latest fiscal year"""
        v = num(self.s_fq.get(k))
        if v is None:
            arr = self.q.get(k)
            v = first(arr, 0) if arr else None
        if v is None:
            v = num(self.s_fy.get(k))
            if v is None:
                arr = self.y.get(k)
                v = first(arr, 0) if arr else None
        return self.usd(v)

    def shares_hist(self):
        """diluted shares by fiscal year (newest first) from net income ÷ diluted EPS, where both are usable"""
        ni, eps = self.y.get("ni") or [], self.y.get("eps") or []
        out = []
        for i in range(min(len(ni), len(eps))):
            a, b = num(ni[i]), num(eps[i])
            if a is None or b is None or abs(b) < 0.005 or (a > 0) != (b > 0):
                out.append(None)
                continue
            out.append(a / b)
        return out


# ═════════════════════════════════════════ the lenses (auto layer) ═══════════════════════════════════════════════════
def L01(c):
    rev, rp = c.flow("rev")
    g, gb = c.yoy("rev")
    gp, _ = c.flow("gp")
    gm = num(c.s_ttm.get("gm")) if c.basis == "TTM" else None
    if gm is None and rev and gp is not None and rev > 0:
        gm = gp / rev * 100
    filed = c.filed_gm()
    if filed:
        gm = filed[0]
    p = c.prof
    # profile prose (`more`, chain, hq) ships in cv/x/<b>.json `prof` — the page already loads it for the subject
    auto = {"rev": mny(rev), "rev_per": rp if rp != c.per else None, "rev_g": rnd(g), "rev_g_basis": gb, "gm": rnd(gm),
            "gm_per": filed[1] if filed else None, "gm_p": None if filed else c.fund.get("gross_margin_p"), "one": p.get("one"),
            "prod": p.get("prod"), "cust": p.get("cust"), "up": p.get("up"), "dn": p.get("dn")}
    have = [k for k in ("rev", "rev_g", "gm", "one") if auto.get(k) is not None]
    na = {}
    if c.is_fin or c.arch in FIN_ARCH:
        na["gm"] = "banks and insurers report no gross profit line"
    if not c.fin:
        why = (c.S.fin_none.get(c.sym) or {}).get("why") if isinstance(c.S.fin_none.get(c.sym), dict) else None
        na_rev = why or "no TradingView statements for this line"
        if "one" in have:
            return lens("P", f"{p.get('one')}", auto, why=f"no statements: {na_rev}", as_of=c.S.prof_as_of)
        return lens("N", None, auto, why=f"no statements ({na_rev}) and no business profile yet")
    st, why = grade(have, ["rev", "rev_g", "gm", "one"], na)
    if "one" not in have:
        why = (why or "") .replace("one", "business profile (not written yet)")
    bits = [f"Revenue {fm(rev)} {('(' + rp + ')') if rp else ''}".strip()]
    if g is not None:
        bits.append(f"{fp(g, 0, True)} a year" + (" (last FY)" if gb == "FY YoY" and c.basis == "TTM" else ""))
    if gm is not None:
        bits.append(f"{fp(gm)} gross margin")
    prods = [x[0] for x in (p.get("prod") or []) if isinstance(x, list) and x and x[-1] == 1][:2]
    read = ", ".join(bits[:1] + bits[1:]) + (f"; core: {', '.join(prods)}" if prods else "") + "."
    return lens(st, read, auto, why=why, as_of=c.rel)


def L02(c):
    rev, _ = c.flow("rev")
    gp, _ = c.flow("gp")
    gm = num(c.s_ttm.get("gm")) if c.basis == "TTM" else None
    if gm is None and rev and gp is not None and rev > 0:
        gm = gp / rev * 100
    filed = c.filed_gm()
    if filed:
        gm = filed[0]
    inc, inc_b = None, None
    ta = c.t.get("ebitda") or []
    tr = c.t.get("rev") or []
    if c.basis == "TTM" and len(ta) >= 6 and len(tr) >= 6:
        for i in (0, 1):                                  # first TTM point with both lines, vs a year earlier
            e0, e1, r0, r1 = first(ta, i), first(ta, i + 4), first(tr, i), first(tr, i + 4)
            if None not in (e0, e1, r0, r1) and abs(r0 - r1) > 0.02 * abs(r1):
                inc = (e0 - e1) / (r0 - r1) * 100
                inc_b = f"Δ EBITDA ÷ Δ revenue, TTM {c.ql[i + 4] if i + 4 < len(c.ql) else ''}→{c.ql[i] if i < len(c.ql) else ''}"
                break
    v, fu = c.val, c.fund
    wacc = num(v.get("wacc"))
    auto = {"gm": rnd(gm), "gm_per": filed[1] if filed else None, "gm_p": None if filed else fu.get("gross_margin_p"), "inc_m": rnd(inc), "inc_basis": inc_b,
            "capex_int": rnd(v.get("capex_int")), "capex_int_p": v.get("capex_int_p"),
            "fcf_m": rnd(fu.get("fcf_margin")), "fcf_m_p": fu.get("fcf_margin_p"),
            "roic": rnd(v.get("roic") if v.get("roic") is not None else fu.get("roic")), "roic_p": fu.get("roic_p"),
            "roe": rnd(fu.get("roe")), "wacc": rnd(wacc * 100 if wacc else None),
            "spread": rnd(v.get("roic_spread")), "spread_p": v.get("roic_spread_p"),
            "asset_turn": rnd(v.get("asset_turn"), 2), "asset_turn_p": v.get("asset_turn_p")}
    kp = ARCH[c.arch][1]
    todo = [f"archetype KPI: {k}" for k in kp] if c.arch != "general" else None
    if c.is_fin:
        need = ["roe", "asset_turn"]
        na = {"gm": "no gross margin at a bank/insurer", "fcf_m": "FCF is not an operating measure for lenders",
              "capex_int": "n/a for lenders", "inc_m": "n/a for lenders"}
    else:
        need = ["gm", "inc_m", "capex_int", "fcf_m", "roic", "wacc", "asset_turn"]
        na = {}
        if auto["gm"] is None and c.fin and not c.t.get("gp") and not c.y.get("gp"):
            na["gm"] = "TradingView serves no gross-profit line for this company"
        if inc is None:
            na["inc_m"] = "needs two TTM EBITDA points a year apart (TTM history too short or EBITDA not served)"
    have = [k for k in need if auto.get(k) is not None]
    st, why = grade(have, need, na)
    if c.is_fin:
        read = f"Return on equity {fp(auto['roe'])}; asset turn {fx_(auto['asset_turn'], 2)}; bank KPIs (NIM, CET1) need research."
    else:
        b = []
        if gm is not None:
            b.append(f"gross margin {fp(gm)}")
        if auto["fcf_m"] is not None:
            b.append(f"FCF margin {fp(auto['fcf_m'])}")
        if auto["roic"] is not None and auto["wacc"] is not None:
            b.append(f"ROIC {fp(auto['roic'])} vs {fp(auto['wacc'])} cost of capital")
        if inc is not None and len(b) < 3:
            b.append(f"incremental EBITDA margin {fp(inc)}")
        read = cap1("; ".join(b[:3]) + ".") if b else "No unit-economics inputs on the platform yet."
    return lens(st, read, auto, why=why, as_of=c.rel, na=na or None, todo=todo)


def L03(c):
    S = c.S
    riv = [x[0] for x in (S.riv.get(c.sym) or [])][:8]
    names = riv                                          # symbols; names come from cv/index.json on the page
    gms = {r: num((S.fund.get(r) or {}).get("gross_margin")) for r in riv}
    rocs = {r: num((S.fund.get(r) or {}).get("roic")) for r in riv}
    filed = c.filed_gm()
    my_gm, my_roic = (filed[0] if filed else num(c.fund.get("gross_margin"))), num(c.fund.get("roic"))
    gm_rank = pctile_in(my_gm, [my_gm] + [x for x in gms.values() if x is not None]) if my_gm is not None and riv else None
    roic_rank = pctile_in(my_roic, [my_roic] + [x for x in rocs.values() if x is not None]) \
        if my_roic is not None and riv else None
    qg, qr = ([], []) if filed else (c.q.get("gp") or [], c.q.get("rev") or [])   # same mixed definition quarter by quarter
    gmq = []
    for i in range(min(8, len(qg), len(qr))):
        a, b = num(qg[i]), num(qr[i])
        if a is not None and b and b > 0:
            gmq.append(a / b * 100)
    sd = rng = None
    if len(gmq) >= 6:
        m = sum(gmq) / len(gmq)
        sd = (sum((x - m) ** 2 for x in gmq) / (len(gmq) - 1)) ** 0.5
        rng = [rnd(min(gmq)), rnd(max(gmq))]
    r = c.rot
    pm = c.prof.get("moat") or {}
    auto = {"riv": names, "gm_rank": gm_rank, "roic_rank": roic_rank,
            "gm_p": None if filed else c.fund.get("gross_margin_p"),
            "roic_p": c.fund.get("roic_p"), "gm_sd8": rnd(sd, 1), "gm_rng8": rng,
            "rs_3m": r.get("rs_3m"), "rs_sec_3m": r.get("rs_sec_3m"), "rs_6m": r.get("rs_6m"),
            "prof_moat": {"w": pm.get("w"), "src": pm.get("src")} if pm.get("w") else None}
    need = ["riv", "gm_rank", "gm_sd8", "rs_sec_3m"]
    na = {}
    if filed:
        na["gm_sd8"] = "gross margin is the company's own filed figure; TradingView's quarterly line mixes two definitions"
    if c.is_fin:
        na["gm_rank"] = "no gross margin at a bank/insurer"
        na["gm_sd8"] = "no gross margin at a bank/insurer"
        need = ["riv", "rs_sec_3m"]
    elif not c.q.get("gp"):
        na["gm_sd8"] = "no quarterly gross profit (half-yearly reporter or line not served)"
    have = [k for k in need if auto.get(k) not in (None, [])]
    if not riv:
        na_r = "no named rivals in the business profile yet"
        if "riv" in need:
            need = [k for k in need if k != "riv"]
            na["riv"] = na_r
            if "gm_rank" in need:
                need.remove("gm_rank")
                na["gm_rank"] = na_r
    st, why = grade(have, need, na)
    b = []
    if gm_rank:
        b.append(f"gross margin #{gm_rank[0]} of {gm_rank[1]} vs rivals")
    if sd is not None:
        b.append(f"steady, ±{sd:.1f} pp in 8 quarters" if sd < 3 else f"swings ±{sd:.1f} pp in 8 quarters")
    if r.get("rs_sec_3m") is not None:
        b.append(f"{r['rs_sec_3m']:+.0f} pp vs sector (3 months)")
    if pm.get("w") and len(b) < 3:
        b.append(f"profile reads a {pm['w']} moat")
    b = b[:3]
    read = cap1("; ".join(b) + ".") if b else "No rival or margin history to read a moat from yet."
    return lens(st, read, auto, why=why, as_of=c.rel, na=na or None,
                todo=["share vs rivals", "moat grade with evidence", "who is gaining"])


def L04(c):
    S = c.S
    g = S.gaps.get(c.sym)
    v = c.val
    auto = {"accruals": rnd(v.get("accruals"), 1), "accruals_p": v.get("accruals_p"), "dso": rnd(v.get("dso"), 0),
            "dso_p": v.get("dso_p"), "dio": rnd(v.get("dio"), 0), "dio_p": v.get("dio_p"),
            "gw_pct": rnd(v.get("goodwill_pct"), 1), "gw_pct_p": v.get("goodwill_pct_p")}
    na = {}
    if g:
        # [id, g|a|r|n]; the text of every red/amber test (the full series live in gaps/b/<hh>.json)
        tests = [[k, x[0], x[4] if len(x) > 4 and x[0] in ("r", "a") else None] for k, x in (g.get("t") or {}).items()]
        tests = [t if t[2] else t[:2] for t in tests]
        auto.update({"v": g.get("v"), "red": g.get("r"), "amber": g.get("a"),
                     "end": (g.get("ctx") or {}).get("end"), "tests": tests,
                     "scored": sum(1 for t in tests if t[1] in ("g", "a", "r"))})
    elif c.sym in S.gaps_fin or c.is_fin:
        na["tests"] = "the 12 balance-sheet tests skip banks, insurers and lenders (a sales-led read does not fit)"
    else:
        mk = c.mkt
        if mk not in ("United States", "Taiwan", "Korea", "Japan", "Hong Kong"):
            na["tests"] = f"the 12 gap tests cover US, Taiwan, Korea, Japan and Hong Kong filers — {mk} not covered yet"
        else:
            na["tests"] = "too little filed history to score (thin, no SEC/TradingView quarters, or no CIK)"
    need = ["tests", "accruals", "dso"]
    if c.is_fin:
        need = ["tests"]
    have = [k for k in need if auto.get(k) is not None]
    st, why = grade(have, need, na)
    if c.is_fin and not have:
        st, why = "N", na.get("tests")
    if g:
        reds = [t[0] for t in auto["tests"] if t[1] == "r"]
        lab = {x[0]: x[1] for x in TEST_LABELS}
        read = f"{GAP_LABEL.get(g.get('v'), g.get('v'))}: {g.get('r', 0)} red, {g.get('a', 0)} amber of {auto['scored']} scored tests"
        if reds:
            read += f" ({', '.join(lab.get(x, x).lower() for x in reds[:3])})"
        read += "."
    elif auto["accruals"] is not None:
        read = f"Gap tests n/a here; accruals {fp(auto['accruals'], 1)} of assets, receivable days {auto['dso'] or 'n/a'}."
    else:
        read = "No balance-sheet quality inputs for this listing."
    return lens(st, read, auto, why=why, as_of=(g or {}).get("ctx", {}).get("end") or S.gaps_as_of, na=na or None,
                todo=["cause and management's explanation for each red test"] if g and g.get("r") else None)


TEST_LABELS = [("rec", "Receivables vs sales"), ("unb", "Unbilled revenue"), ("inv", "Inventory vs sales"),
               ("vfin", "Customer financing"), ("pay", "Payables stretch"), ("cash", "Cash vs profit"),
               ("dref", "Deferred revenue"), ("gw", "Bought growth"), ("obs", "Off-balance commitments"),
               ("alw", "Bad-debt reserve"), ("mgn", "Profit lags sales"), ("capx", "Capex funding")]


def L05(c):
    v = c.val
    ni, nip = c.flow("ni")
    fcf, fcfp = c.flow("fcf")
    ocf, _ = c.ocf()
    capex, _ = c.flow("capex")
    rev, _ = c.flow("rev")
    ebit = c.usd(c.s_ttm.get("ebit")) if c.basis == "TTM" else None
    ebitda = c.usd(c.s_ttm.get("ebitda")) if c.basis == "TTM" and c.s_ttm.get("ebitda") is not None else None
    if ebitda is None and c.basis == "TTM" and first(c.t.get("ebitda") or [], 0) is not None:
        ebitda = c.usd(first(c.t.get("ebitda"), 0))
    da = (ebitda - ebit) if ebitda is not None and ebit is not None and ebitda >= ebit else None
    sbc = (num(v.get("sbc_rev")) / 100 * rev) if num(v.get("sbc_rev")) is not None and rev else None
    wf = None
    if ni is not None and ocf is not None and capex is not None:
        # profit → cash: ni + da + wc = ocf (nc = da + wc when D&A is not served); ocf − capex = fcf; fcf − sbc = fcf_sbc
        wf = {"ni": mny(ni), "ocf": mny(ocf), "capex": mny(-abs(capex)), "fcf": mny(ocf - abs(capex))}
        if da is not None:
            wf.update({"da": mny(da), "wc": mny(ocf - ni - da)})
        else:
            wf["nc"] = mny(ocf - ni)
        if sbc is not None:
            wf.update({"sbc": mny(-sbc), "fcf_sbc": mny(ocf - abs(capex) - sbc)})
    capq = [mny(c.usd(x)) for x in (c.q.get("capex") or [])[:8]]
    fcf_ni = (fcf / ni) if fcf is not None and ni and ni > 0 else None
    auto = {"ocf_ebitda": rnd(v.get("ocf_ebitda"), 2), "ocf_ebitda_p": v.get("ocf_ebitda_p"),
            "fcf_ni": rnd(fcf_ni, 2), "fcf": mny(fcf), "ni": mny(ni), "ocf": mny(ocf), "per": fcfp or nip,
            "sbc_rev": rnd(v.get("sbc_rev"), 1), "sbc_rev_p": v.get("sbc_rev_p"), "sbc": mny(sbc),
            "fcf_sbc_y": rnd(v.get("fcf_sbc_yield"), 1), "fcf_sbc_y_p": v.get("fcf_sbc_yield_p"),
            "wf": wf, "capex_q": capq if any(x is not None for x in capq) else None,
            "capex_q_end": c.ql[0] if capq and c.ql else None, "dso": rnd(v.get("dso"), 0), "dio": rnd(v.get("dio"), 0)}
    na = {}
    if c.is_fin:
        return lens("N", "Cash conversion does not apply to a lender's balance sheet.", auto,
                    why="profit-to-cash conversion is not meaningful for banks/insurers (cash flows are the book)",
                    as_of=c.rel)
    if num(v.get("sbc_rev")) is None:
        na["sbc_rev"] = "stock comp is read from SEC filings — US filers only" if c.mkt != "United States" \
            else "stock comp not tagged in the filings read"
    if fcf_ni is None and ni is not None and ni <= 0:
        na["fcf_ni"] = "loss-making: FCF ÷ net income is not meaningful"
    need = ["ocf_ebitda", "fcf_ni", "sbc_rev", "wf"]
    if v.get("ocf_ebitda") is None and ebitda is None:
        na["ocf_ebitda"] = "no EBITDA served for this line"
    have = [k for k in need if auto.get(k) is not None]
    st, why = grade(have, need, na)
    b = []
    if ocf is not None and ni:
        b.append(f"operating cash {fx_(ocf / ni, 2)} net income" if ni > 0 else f"operating cash {fm(ocf)} on a {fm(-ni)} loss")
    if fcf is not None:
        b.append(f"FCF {fm(fcf)}")
    if sbc is not None and rev:
        b.append(f"stock comp {fp(sbc / rev * 100, 1)} of revenue")
    read = cap1("; ".join(b) + ".") if b else "No cash-flow lines on the platform for this listing."
    return lens(st, read, auto, why=why, as_of=c.rel, na=na or None,
                todo=["maintenance vs growth capex", "capitalised costs", "one-offs"])


def trim_rows(rows, cap):
    """a maturity wall never adds up to more than the debt owed today: what has been repaid since the table comes off the
    furthest years first (the near ones are dated by the current-debt line)"""
    over = sum(v for _, v in rows) - cap if cap is not None else 0.0
    for r in reversed(rows):
        if over <= 0:
            break
        cut = min(r[1], over)
        r[1], over = r[1] - cut, over - cut
    return rows


def pull_forward(rows, amt):
    """debt the balance sheet now calls current but the schedule still lists in a later year (a convertible its holders
    can call, notes put back): take `amt` out of the later rows, the row that matches it first, then the nearest"""
    left = amt
    hit = min((r for r in rows[1:] if r[1] and abs(r[1] / amt - 1) <= 0.06), key=lambda r: abs(r[1] - amt), default=None) if amt > 0 else None
    if hit:
        hit[1] = 0.0
        return rows
    for r in rows[1:]:
        cut = min(r[1], left)
        r[1], left = r[1] - cut, left - cut
        if left <= 0:
            break
    return rows


BOND_SHARE = (0.8, 1.1)       # bonds stand for the whole debt only when they are 80–110% of it (the median is 46%)
TABLE_MAX_AGE_M = 15          # a maturity table older than this at the latest balance date is not used
ROOM = 0.05                   # principal in a table runs up to 5% above book value (issue discounts, fees)


def maturities(c):
    """What falls due, counted from the latest balance date (USD $M):
      d12, d24     due within 12 / 24 months (None when not known)
      lo24, hi24   when d24 is unknown: the least that is known to fall due, and all borrowings (the worst case)
      rows, basis  the maturity wall and where it comes from · extra: short-term borrowing outside the table

    The balance sheet's current-debt line dates the next 12 months; the pack has already checked it against TradingView
    at the same date (build_debt.totals_from). When TradingView's quarter is NEWER than the filing, its lines are the
    latest balance sheet: the total, the current line and the date everything is counted from (Spotify's $1.6B was
    repaid in March but still showed as due). At the same date it may raise a filing's table, never lower it (CRWV).

    The years after that, best evidence first: (1) the filing's maturity table, every row dated by schedules.py and moved
    on to the balance date. It holds long-term debt only, so commercial paper and bank lines are added, but only when
    total debt has room for them; otherwise the current line is debt the table lists later (a convertible holders can
    call), which moves up (Stride, Cheesecake Factory: shown twice). Inside one row the timing is unknown: current debt
    within the row's limits dates it (Domino's); (2) bonds, when they are 80–110% of total debt; (3) the short-term line
    alone: one year known, the rest bounded. Until 2026-11-30 the first table row was read as 12 months, the current line
    was ignored and bonds stood for all debt: near-term maturities were ~$695B short at 352 US companies."""
    S, d, bd = c.S, c.debt or {}, c.bd or {}
    tot, lad, le = d.get("tot") or {}, d.get("ladder") or {}, d.get("lease") or {}
    dfx = S.fx_of(d.get("ccy") or c.ccy) if d else None

    def usd(v):
        return num(v) / dfx if dfx and num(v) is not None else None
    lease, lease_cur = (usd(le.get("op_m")) or 0) + (usd(le.get("fin_m")) or 0), usd(le.get("cur_m"))
    tv, std, cur = c.bal("debt"), c.bal("std"), usd(tot.get("cur_m"))
    a_, q_ = SCH.to_date(tot.get("asof")), SCH.to_date(getattr(c, "qe", None))
    gap = (q_ - a_).days if a_ and q_ else None
    # TradingView's short-term line holds current leases too: the filing's own figure; else what TradingView's line held
    # above the filing's current debt at the filing's year end (Petrobras: 23% of its leases); else the usual share
    if lease_cur is None and lease:
        y0, f_ = c.usd(num(c.s_fy.get("std"))) if getattr(c, "s_fy", None) else None, SCH.to_date(getattr(c, "fye", None))
        over = y0 - cur if y0 is not None and cur is not None and a_ and f_ and abs((f_ - a_).days) <= 12 else None
        lease_cur = over if over is not None and 0.1 * lease <= over <= 0.3 * lease else SCH.LEASE_CUR * lease
    tvk = max(std - (lease_cur or 0.0), 0.0) if std is not None else None
    tvt = max(tv - lease, 0.0) if tv is not None else None
    newer = bool(gap is not None and gap > 12 and tvt is not None and tvk is not None)
    sec_cur = cur is not None and not newer
    cp, more = usd(tot.get("cp_m")) or 0.0, 0.0
    if newer:
        cur, cp, cap = tvk, 0.0, tvt
    else:
        if cur is not None and tvk is not None and not tot.get("chk") and (gap is None or gap >= -12) and tvk > cur * 1.1 + 25:
            more = tvk - cur                               # the pack could not check it (a bank, another currency)
        if cur is None:
            cur = tvk if d else (max(std, 0.0) if std is not None else None)
        caps = [x for x in (usd(tot.get("debt_m")), tvt) if x is not None]
        cap = max(caps) if caps else None                  # TradingView's debt includes leases; SEC debt does not
    out = {"d12": None, "d24": None, "lo24": None, "hi24": None, "rows": None, "basis": None, "extra": None, "debt": cap}

    def near(*xs):
        xs = [x for x in xs if x is not None]
        v = max(xs) if xs else None
        return min(v, cap) if v is not None and cap is not None else v
    known = cur + more if cur is not None else None
    when = f", {mlabel(q_)} balance sheet (TradingView)" if newer else ""

    r = lad.get("rows") or {}
    ps = SCH.parts(lad.get("asof"), r.get("rem"), r.get("y"), r.get("later"), lad.get("fye_m")) if r and dfx else []
    base = q_.isoformat() if newer else max([x for x in (lad.get("asof"), tot.get("asof")) if x], default=None)
    shift = SCH.months_between(lad.get("asof"), base) if ps and base else None
    repaid = ""
    if ps and shift and cap is not None and dfx and SCH.remaining(ps, shift) / dfx > cap * 1.1 + 5:
        # the table still lists more than the company owes today: it has repaid since (Teradata, SSR Mining), so the
        # older table cannot date what is left
        ps, repaid = [], f"; debt repaid since its {mlabel(lad.get('asof'))} maturity table"
    if cap is not None and cap < 0.5:                  # leases aside, nothing is borrowed
        out.update(d12=0.0, d24=0.0, basis="no borrowings on the balance sheet (leases aside)" + when + repaid)
        return out
    if ps and shift is not None and 0 <= shift <= TABLE_MAX_AGE_M:
        w12, t24 = SCH.window(ps, shift, 12), SCH.due(ps, shift, 24)
        if w12 is not None:
            lo, even, hi = (x / dfx for x in w12)
            t24 = t24 / dfx if t24 is not None else None
            left = SCH.remaining(ps, shift) / dfx
            cp = min(cp, cur) if cur is not None else 0.0
            in12, extra, moved = even, cp, 0.0             # in12: the table's share of the next 12 months
            if cur is not None:
                ltd = cur - cp
                if ltd > hi * 1.02 + 0.5:                  # more than the table can hold in that window
                    over, room = ltd - even, max(cap - left - cp, 0.0) if cap is not None else ltd - even
                    if over - room > ROOM * left + 5:      # no room outside the table: debt it lists later is now current
                        moved, over = over - room, room
                    extra = cp + over
                elif ltd >= lo * 0.98 - 0.5 and (sec_cur or ltd > even):
                    in12 = max(ltd, lo)                    # within the row's limits: it dates the lump
                elif newer and ltd > 0:
                    in12 = min(ltd, hi)                    # the newer balance sheet: part of the row is already repaid
            extra = extra + more if extra + more > 0.5 else 0.0
            d12 = near(in12 + extra + moved)
            d24 = near(max(t24, in12) + extra, in12 + extra + moved) if t24 is not None else None
            rows = [[k, v / dfx] for k, v in SCH.buckets(ps, shift)]
            if len(rows) >= 2:
                rows[1][1] = max(rows[1][1] - (in12 - even), 0.0)      # the lump moved into (or out of) the first year
            if moved and len(rows) >= 2:
                rows = pull_forward(rows, moved)
            if rows:
                rows[0][1] = in12 + extra + moved
            rows = trim_rows(rows, cap)
            out.update(d12=d12, d24=d24, extra=extra or None,
                       rows=[[k, mny(v)] for k, v in rows],
                       basis=f"SEC maturity table, {lad.get('form') or ''} {mlabel(lad.get('asof')) or ''}".strip()
                       + (f", counted from {mlabel(base)}" if shift else "")
                       + (f", plus {fm(extra)} of {'commercial paper' if cp and abs(extra - cp) < 0.5 and not more else 'short-term borrowing'} outside the "
                          "table" if extra else "")
                       + (f"; {fm(moved)} it lists later is now due within a year" if moved else ""))
            if out["d24"] is None:
                out["lo24"], out["hi24"] = d12, cap
            return out

    d5 = [num(x) or 0 for x in bd.get("due_5") or []]
    share = (num(bd.get("out")) or 0) / 1e6 / cap if cap and d5 else None
    if share is not None and BOND_SHARE[0] <= share <= BOND_SHARE[1] and len(d5) >= 2:
        d12 = near(d5[0], known)
        rows = [["≤12 m", d12]] + [[SCH.BUCKET_LABELS[i], d5[i]] for i in range(1, min(len(d5), 5))]
        moved = min(d12 - d5[0], sum(x[1] for x in rows) - cap)
        if moved > ROOM * cap + 5:                         # a convertible already counted as current is not due twice
            rows = pull_forward(rows, d12 - d5[0])
        rows.append(["5 y+", max(cap - sum(x[1] for x in rows), 0.0)])
        rows = trim_rows(rows, cap)
        out.update(d12=d12, d24=near(d12 + rows[1][1]), rows=[[k, mny(v)] for k, v in rows],
                   basis=f"bonds (TradingView/FINRA, {share * 100:.0f}% of debt)"
                   + (f" and the short-term debt line{when}" if known is not None and known > d5[0] else ""))
        return out
    if known is not None and cap is not None:
        d12 = near(known)
        bonds2 = d5[1] if share is not None and share <= BOND_SHARE[1] and len(d5) >= 2 else 0.0
        out.update(d12=d12, lo24=near(d12 + bonds2), hi24=cap, rows=[["≤12 m", mny(d12)], ["later", mny(max(cap - d12, 0.0))]],
                   basis=("current debt (SEC" + (" and TradingView)" if more else ")") if sec_cur else
                          f"short-term debt line (TradingView{', ' + mlabel(q_) if newer else ''})")
                   + (repaid or "; later years are not reported"))
        return out
    out["hi24"] = cap
    return out


def L06(c):
    S = c.S
    cash = c.bal("cash")
    debt = c.bal("debt")
    nd = c.bal("nd")
    if nd is None and cash is not None and debt is not None:
        nd = debt - cash
    ebitda = None
    if c.basis == "TTM":
        e = first(c.t.get("ebitda") or [], 0)
        if e is None:
            e = first(c.t.get("ebitda") or [], 1)
        ebitda = c.usd(e)
    if ebitda is None:
        ebitda = c.usd(first(c.y.get("ebitda") or [], 0))
    ebit = c.usd(c.s_ttm.get("ebit")) if c.basis == "TTM" else c.usd(c.s_fy.get("oi"))
    dr = c.debt
    tot = dr.get("tot") or {}
    dfx = S.fx_of(dr.get("ccy") or c.ccy) if dr else None
    intx, int_b = None, None
    if num(tot.get("int_exp_ttm_m")) and dfx:
        intx, int_b = num(tot["int_exp_ttm_m"]) / dfx, "interest expense TTM (SEC)"
    elif num(c.val.get("cod_eff")) and debt:
        intx, int_b = num(c.val["cod_eff"]) / 100 * debt, "est.: effective cost of debt × total debt (E)"
    cover = (ebit / intx) if ebit is not None and ebit > 0 and intx and intx > 0 else None
    M = maturities(c)
    d12, d24, lad, mbasis = M["d12"], M["d24"], M["rows"], M["basis"]
    cbr = c.cb
    rating = None
    if cbr:
        lb = cbr.get("last_by") or {}
        last = max(lb.values(), key=lambda x: x.get("date") or "") if lb else None
        rating = {"snp": cbr.get("snp_l"), "moodys": cbr.get("moodys_l"), "fitch": cbr.get("fitch_l"),
                  "official": cbr.get("official_l"), "implied": cbr.get("implied_l"), "gap": cbr.get("gap"),
                  "last": {"date": last.get("date"), "dir": last.get("dir"), "from": last.get("from_l"),
                           "to": last.get("to_l")} if last else None, "n_bonds": cbr.get("n")}
    fcf, _ = c.flow("fcf")
    ni, _ = c.flow("ni")
    ocf, _ = c.ocf()
    runway = burn = None
    # runway for loss-makers only (a profitable builder with negative FCF is read by the L08 funding test instead)
    if fcf is not None and fcf < 0 and cash is not None and ((ni is not None and ni < 0) or (ocf is not None and ocf < 0)):
        burn = -fcf
        runway = cash / burn * 12
    auto = {"cash": mny(cash), "debt": mny(debt), "nd": mny(nd),
            "nd_ebitda": rnd(nd / ebitda, 1) if nd is not None and ebitda and ebitda > 0 else None,
            "int_cover": rnd(cover, 1), "int_exp": mny(intx), "int_basis": int_b,
            "debt_raised_pct": rnd(c.val.get("debt_raised_pct"), 1), "due12": mny(d12), "due24": mny(d24),
            "due24_lo": mny(M["lo24"]), "due24_hi": mny(M["hi24"]), "st_extra": mny(M["extra"]),
            "mat": lad, "mat_basis": mbasis, "rating": rating, "burn": mny(burn), "runway_m": rnd(runway, 0),
            "per": c.per}
    if c.is_fin:
        return lens("P" if cash or debt else "N",
                    f"Lender: borrowings {fm(debt)} fund the book; capital ratios need research." if debt else
                    "Lender: funding is the business; capital ratios need research.", auto,
                    why="banks fund with deposits — net debt and maturities do not read a lender; CET1 / liquidity need research",
                    as_of=c.qe)
    na = {}
    if not rating:
        na["rating"] = "no rated bonds on file"
    if d12 is None and c.bal("debt") is None:
        na["due12"] = "no debt lines served for this listing"
    if cover is None and (ebit is None or ebit <= 0):
        na["int_cover"] = "operating loss: interest cover not meaningful" if ebit is not None else "no EBIT served"
    need = ["cash", "debt", "nd_ebitda", "int_cover", "due12", "rating"]
    if ebitda is None or ebitda <= 0:
        na["nd_ebitda"] = "EBITDA not positive"
    have = [k for k in need if auto.get(k) is not None]
    st, why = grade(have, need, na)
    b = []
    if nd is not None:
        b.append((f"net cash {fm(-nd)}" + (f" ({fm(cash)} cash, {fm(debt)} debt)" if d24 is None and d12 is None else "")) if nd < 0
                 else f"net debt {fm(nd)}" + (f" ({auto['nd_ebitda']}× EBITDA)" if auto["nd_ebitda"] is not None else ""))
    if d24 is not None:
        b.append(f"{fm(d24)} due in 24 months vs {fm(cash)} cash" if d24 > 0.05 else "nothing due in 24 months")
    elif d12 is not None:
        b.append(f"{fm(d12)} due in 12 months vs {fm(cash)} cash" if d12 > 0.05 else "nothing due in 12 months")
    if runway is not None:
        b.append(f"{runway:.0f} months' cash at current burn" if runway < 60 else "over 5 years' cash at current burn")
    if rating and rating.get("official"):
        b.append(f"rated {rating['official']}")
    b = b[:3]
    read = cap1("; ".join(b) + ".") if b else "No balance-sheet funding lines for this listing."
    return lens(st, read, auto, why=why, as_of=c.qe, na=na or None,
                todo=["facilities (size, drawn, rate, maturity, recourse)", "off-balance-sheet obligations", "covenants"])


def guided_capex(c):
    """(annual capex $M, period, text) from company_guidance.json"""
    g = c.guid
    best = None
    for it in g.get("items") or []:
        m = (it.get("m") or "").lower()
        if ("capex" in m or "capital expenditure" in m) and it.get("u") == "USD":
            lo, hi = num(it.get("lo")), num(it.get("hi"))
            mid = (lo + hi) / 2 if lo is not None and hi is not None else (lo or hi)
            p = it.get("p") or ""
            if mid and p.upper().startswith("FY"):
                best = (mid / 1e6, p, it.get("t"))
    return best


# industries that sell on the spot, so "no order backlog" is the answer and not a data gap. By industry, never by
# archetype: the oil and gas archetype also holds pipelines, drillers and tankers, which live on long contracts, and a
# bank's missing loans are missing data (the first version marked ~300 such companies as answered, 2026-11-30)
_TILL, _SPOT = "sells at the till: there is no order backlog to report", \
    "sells at market prices as it produces: there is no order backlog to report"
NO_BACKLOG = {**{k: _TILL for k in ("Specialty Stores", "Apparel/Footwear Retail", "Restaurants", "Food Retail",
                                    "Discount Stores", "Electronics/Appliance Stores", "Drugstore Chains",
                                    "Department Stores", "Home Improvement Chains")},
              **{k: _SPOT for k in ("Integrated Oil", "Oil & Gas Production", "Oil Refining/Marketing", "Precious Metals",
                                    "Other Metals/Minerals", "Coal")}}


def fye_month_of(c):
    """the month the fiscal year ends in; a year end in the first days of a month belongs to the month before"""
    if getattr(c, "fye", None):
        return (c.fye - dt.timedelta(days=10)).month
    return (((c.debt or {}).get("ladder") or {}).get("fye_m")) or 12


def dated(c, rec):
    """a filed payment schedule as [[≤12 m, $M], 1–2 y, …, 5 y+] from its own date, scaled to the newest filed total when
    that is later (by at most 2× either way); None when the rows cannot be dated"""
    sc = (rec or {}).get("s")
    ps = SCH.parts(sc.get("end"), sc.get("rem"), sc.get("y"), sc.get("later"), fye_month_of(c)) if sc else []
    tot = SCH.total(ps) if ps else None
    if not tot:
        return None
    k = rec["v"] / tot if rec.get("v") else 1.0
    return [[lab, v * k] for lab, v in SCH.buckets(ps)] if 0.5 <= k <= 2.0 else None


TEXT_OK_D = 135        # about one quarter and its filing lag: past that, a figure is shown with its date but not added
YEAR_OK_D = 400                  # a year-end figure: the next annual report is out by then (365 days + filing time)


def text_items(c):
    """{kind: (record, old, note, source)} from commitments_text.json: amounts filers state only in the filing's text"""
    e, out = getattr(c, "ct", None) or {}, {}
    for it in e.get("items") or []:
        per = it.get("period") or e["period"]            # a yearly table keeps its own 10-K date
        rec = {"v": num(it.get("v")), "end": per}
        if it.get("y") or it.get("rem") is not None:
            rec["s"] = {"end": per, "rem": it.get("rem"), "y": it.get("y") or [], "later": it.get("later")}
        if rec["v"]:
            out[it["kind"]] = (rec, outdated(c, per), it.get("note"),
                               f"{it.get('form') or e.get('form')} {mlabel(per)}, {it.get('where')} (read by hand)")
    return out


def outdated(c, end):
    """a figure newer reports have replaced: a quarter-end one over a quarter older than the latest balance sheet
    (Alphabet's 75.6B of March stood in for 924B), or a fiscal-year-end one the next annual report has passed
    (Petrobras still showed its Dec-2024 backlog). A yearly figure stays good until that next report."""
    e, q = SCH.to_date(end), SCH.to_date(getattr(c, "qe", None))
    if not e or not q:
        return False
    return (q - e).days > (YEAR_OK_D if SCH.is_year_end(e, fye_month_of(c)) else TEXT_OK_D)


def add_rows(*lists):
    """add several [[label, $M]] walls label by label, in the standard bucket order"""
    out = {}
    for rows in lists:
        for lab, v in rows or []:
            out[lab] = out.get(lab, 0.0) + (num(v) or 0.0)
    order = list(SCH.BUCKET_LABELS) + ["later"]
    return [[lab, out[lab]] for lab in order if lab in out]


def L07(c):
    """What it has promised (by) and what has been promised to it (to). `cls` decides what is added up: firm (counted),
    cont (contingent: guarantees, letters of credit) and opt (optional: buyback authority) are shown, never added."""
    S = c.S
    to, by = [], []
    cm = c.cm or {}
    ta, rev = c.bal("ta"), c.flow("rev")[0]
    big = 3 * max(ta or 0.0, rev or 0.0)                 # no single commitment is three times a company's assets or sales

    def sane(k, v, top=None):
        top = top or big
        if v is None or v <= 0.05 or (top and v > top):
            if v is not None and top and v > top:
                S.commit_drop[k] += 1
            return False
        return True

    def add(side, kind, label, amt, **kw):
        if not sane(kind, amt, kw.pop("top", None)):
            return
        kw["sched"] = [[a_, mny(v_)] for a_, v_ in kw["sched"]] if kw.get("sched") else None
        if kw.get("cls") is None and outdated(c, kw.get("as_of")):
            kw["cls"] = "old"                            # shown with its date, never added up
        side.append({k_: v_ for k_, v_ in {"kind": kind, "label": label, "amt": mny(amt), **kw}.items() if v_ is not None})

    # ---- owed TO it
    sym = S.backlog_alias.get(c.sym, c.sym)
    br = S.backlog.get(sym) or c.pick("backlog")
    k = br.get("k") or {}
    T = text_items(c)
    if "rpo" in T:                                       # stated only in words (Amazon): newer than any ledger
        rec, _old, note, src = T["rpo"]
        add(to, "rpo", "Contracted work still to deliver (RPO)", rec["v"], top=1e9, as_of=rec["end"], note=note, src=src,
            x_rev=rnd(rec["v"] / rev, 2) if rev else None)
    elif num(k.get("rpo")):
        bfx = S.fx_of(br.get("ccy") or "USD") or 1.0
        rpo = num(k["rpo"]) / bfx
        n12 = num(k.get("crpo_pct"))
        add(to, "rpo", "Remaining performance obligations (RPO)", rpo, top=1e9,
            n12_pct=rnd(n12 * 100, 0) if n12 is not None else None, as_of=k.get("end"),
            x_rev=rnd(rpo / rev, 2) if rev else None, src="SEC XBRL (backlog.json)",
            sched=[["≤12 m", rpo * n12], ["later", rpo * (1 - n12)]] if n12 is not None else None)
    elif not c.is_fin:
        bc = c.pick("backlog_cur")                       # no tagged total: the company's own published backlog
        pre = cm.get("prepaid") or cm.get("prepaid_cur")
        if bc.get("side") != "buyer" and num(bc.get("total_bn")):
            n12 = num(bc.get("next12m_pct"))
            n12 = n12 / 100 if n12 is not None and n12 > 1 else n12
            bk = num(bc["total_bn"]) * 1000
            add(to, "rpo", "Contracted backlog, as the company reports it", bk, top=1e9, as_of=bc.get("as_of"),
                n12_pct=rnd(n12 * 100, 0) if n12 is not None else None, x_rev=rnd(bk / rev, 2) if rev else None,
                note=bc.get("measure_note"), src="backlog ledger (sources on the Backlog view)",
                sched=[["≤12 m", bk * n12], ["later", bk * (1 - n12)]] if n12 is not None else None)
        elif pre:
            add(to, "prepaid", "Paid in advance by customers, still to deliver", pre["v"], as_of=pre["end"],
                src="SEC XBRL", note="deferred revenue: contracted and already collected; it becomes sales as it delivers")
    for key, label in (("rent_in", "Rent contracted from tenants"), ("lease_in", "Lease payments due from customers")):
        r = cm.get(key)
        if r:
            add(to, key, label, r["v"], as_of=r["end"], sched=dated(c, r), src="SEC XBRL")
    r = cm.get("loans")
    if r:
        add(to, "loans", "Loans to customers" if c.is_fin else "Customer loans owed to it", r["v"], as_of=r["end"], src="SEC XBRL")
    und, n_fac, usrc = (None, None, None) if c.is_fin else undrawn_credit(c)
    if und:
        add(to, "credit", "Undrawn credit lines (promised by lenders)", und, cls="fin",
            src="debt ledger" if usrc == "ledger" else "SEC XBRL (remaining capacity)")

    # ---- owed BY it
    d = c.debt
    dfx = S.fx_of(d.get("ccy") or c.ccy) if d else None
    dm, le = (d.get("cmt") or {}, d.get("lease") or {}) if d and dfx else ({}, {})
    liab = ((num(le.get("op_m")) or 0) + (num(le.get("fin_m")) or 0)) / dfx if dfx else 0.0
    if c.is_fin:
        r = cm.get("deposits")
        if r:
            add(by, "deposits", "Customer deposits", r["v"], as_of=r["end"], src="SEC XBRL", top=1.2 * ta if ta else None)
        r = cm.get("time_deposits")
        if r:
            add(by, "time_deposits", "of which time deposits, by maturity", r["v"], as_of=r["end"], sched=dated(c, r),
                cls="part", src="SEC XBRL")
        for key, label in (("claims", "Claims reserved"), ("policy", "Future policy benefits")):
            r = cm.get(key)
            if r:
                add(by, key, label, r["v"], as_of=r["end"], src="SEC XBRL")
    else:
        M = maturities(c)
        if M["debt"]:
            add(by, "debt", "Borrowings to repay", M["debt"], as_of=str(c.qe)[:10] if c.qe else None, sched=M["rows"],
                src=M["basis"], top=1e9)
    op, fin = cm.get("oplease"), cm.get("finlease")
    paid = sum(r["v"] for r in (op, fin) if r)
    # undiscounted payments are never below the discounted liability, and rarely over four times it
    if paid and (not liab or 0.85 * liab <= paid <= 4 * liab + 25):
        rows = [dated(c, r) for r in (op, fin) if r]
        add(by, "lease", "Lease payments", paid, as_of=max(r["end"] for r in (op, fin) if r),
            sched=add_rows(*rows) if rows and all(rows) else None, src="SEC XBRL (undiscounted)")
    else:
        if paid:
            S.commit_drop["lease"] += 1
        add(by, "lease", "Lease liabilities on the balance sheet", liab or None, src="SEC XBRL (debt pack)")

    def add_text(kind, label):
        rec, old, note, src = T[kind]
        add(by, kind, label, rec["v"], as_of=rec["end"], sched=dated(c, rec), note=note, src=src, top=1e9,
            cls="old" if old else None)
    if "lease_nc" in T:
        add_text("lease_nc", "Leases signed, not yet commenced")
    elif num(le.get("not_commenced_m")):
        add(by, "lease_nc", "Leases signed, not yet commenced", num(le["not_commenced_m"]) / dfx, src="SEC XBRL (debt pack)", top=1e9)
    if "capex" in T:
        add_text("capex", "Equipment and construction already ordered")
    # purchase commitments: the filer's largest tagged figure, never the sum of tags that can overlap
    cands = [(r, "SEC XBRL") for r in (cm.get(x) for x in ("purchase_upo", "purchase_po", "purchase_min")) if r]
    if num(dm.get("purchase_m")):
        cands.append(({"v": num(dm["purchase_m"]) / dfx, "end": dm.get("asof")}, "SEC XBRL (debt pack)"))
    if not cands:
        gp = S.gaps.get(c.sym) or {}
        po, ends_ = (gp.get("q") or {}).get("po") or [], gp.get("e") or []
        i = next((j for j in range(len(po) - 1, -1, -1) if num(po[j])), None)   # its own quarter, never the newest one's
        if i is not None:
            cands.append(({"v": num(po[i]), "end": ends_[i - len(po)] if len(ends_) >= len(po) - i else None}, "SEC XBRL (gap board)"))
    if "purchase" in T:
        add_text("purchase", "Purchase commitments")
    elif cands:
        best = max(r["v"] for r, _ in cands)
        r, src = max(cands, key=lambda x: (x[0]["v"] >= 0.99 * best, bool(dated(c, x[0])), str(x[0].get("end") or "")))
        add(by, "purchase", "Purchase obligations", r["v"], as_of=r.get("end"), sched=dated(c, r), src=src,
            cls="old" if outdated(c, r.get("end")) else None)
    r = cm.get("other_commit")
    if "other" in T:
        add_text("other", "Other commitments")
    elif r:
        add(by, "other", "Other commitments", r["v"], as_of=r["end"], sched=dated(c, r), src="SEC XBRL")
    if not cands and not r and not T and cm.get("contract"):
        r = cm["contract"]
        add(by, "contract", "Contractual obligations as the filing groups them", r["v"], as_of=r["end"], cls="part",
            src="SEC XBRL", note="can include debt and leases already listed, so it is not added")
    gc = guided_capex(c)
    if gc:
        add(by, "capex_plan", f"Guided capex {gc[1]}", gc[0], note=gc[2], src="company guidance", cls="plan", top=1e9)
    for key, label, cls in (("cleanup", "Site clean-up and closure", None), ("earnout", "Earn-outs on past deals", None),
                            ("pension_next", "Pension contributions planned for next year", None),
                            ("guarantee", "Guarantees, if all were called", "cont"), ("letters", "Letters of credit", "cont"),
                            ("unused_credit", "Credit promised to its customers, undrawn", "cont"),
                            ("buyback", "Buybacks authorised, not yet made", "opt")):
        r = cm.get(key)
        if r:
            add(by, key, label, r["v"], as_of=r["end"], cls=cls, src="SEC XBRL")

    firm = lambda xs: [x for x in xs if not x.get("cls")]              # noqa: E731
    t_by, t_to = sum(x["amt"] for x in firm(by)), sum(x["amt"] for x in firm(to))
    wb, wt = add_rows(*[x.get("sched") for x in firm(by)]), add_rows(*[x.get("sched") for x in firm(to)])
    wall = None
    if any(lab != "later" for lab, _ in wb + wt):
        db, dtt = dict(map(tuple, wb)), dict(map(tuple, wt))
        rows = [[lab, mny(db.get(lab)), mny(dtt.get(lab))] for lab in SCH.BUCKET_LABELS if lab in db or lab in dtt]
        nb, nt = t_by - sum(v for lab, v in wb if lab != "later"), t_to - sum(v for lab, v in wt if lab != "later")
        if nb > 0.5 or nt > 0.5:
            rows.append(["no date", mny(max(nb, 0.0)) or None, mny(max(nt, 0.0)) or None])
        wall = rows
    auto = {"to": to, "by": by, "t_by": mny(t_by) or None, "t_to": mny(t_to) or None, "wall": wall,
            # shown only when most of what it owes carries a date: Alphabet dates 3% of its 1.2T
            "by12": mny(dict(map(tuple, wb)).get("≤12 m")) if wb and sum(v for lab, v in wb if lab != "later") >= 0.5 * t_by
            else None}
    # ---- status: both sides filled, or a stated reason why one side is empty
    na = {}
    if c.mkt != "United States" and not cm:
        na["sec"] = "backlog, purchase, lease and rent commitments are read from SEC filings: US filers only"
    # a company that has ever reported a backlog has one: an out-of-date figure is a gap, not "nothing to report"
    # (Petrobras: 87.7B at Dec-2024, in an industry that mostly sells on the spot)
    spot = NO_BACKLOG.get(c.vm.get("industry") or "") if not firm(to) and not any(x["kind"] == "rpo" for x in to) else None

    def stale(side):
        ds = sorted(str(x["as_of"]) for x in side if x.get("cls") == "old" and x.get("as_of"))
        return f"only an older figure is on file ({mlabel(ds[-1])}), so it is not added" if ds else None
    if spot:
        na["to"] = spot
    real_by, real_to = bool(firm(by)), bool(firm(to))
    if real_by and (real_to or spot and (c.mkt == "United States" or cm)):
        st, why = "A", (spot if not real_to else None)
    elif real_by or real_to:
        st = "P"
        why = ("nothing current owed TO it: " + stale(to) if stale(to) else "nothing owed TO it on file: " + (
               na.get("sec") or ("its loans or premiums are not in our data yet" if c.is_fin
               else "no backlog, prepayments, rent or customer loans tagged; customer contracts need research"))) \
            if real_by else "nothing current owed BY it: " + stale(by) if stale(by) else "nothing owed BY it on file"
    else:
        st, why = "N", "; ".join(na.values()) or "no borrowings, leases, purchase commitments or backlog on file"
    b = []
    if firm(by):
        short = {"debt": "debt", "lease": "leases", "purchase": "purchases", "lease_nc": "leases not yet started", "capex": "equipment ordered",
                 "deposits": "deposits", "claims": "claims", "policy": "policy benefits", "other": "other", "cleanup": "clean-up",
                 "earnout": "earn-outs", "pension_next": "pensions"}
        parts_ = ", ".join(f"{short.get(x['kind'], x['kind'])} {fm(x['amt'])}" for x in sorted(firm(by), key=lambda x: -x["amt"])[:3])
        b.append(f"Owes {fm(t_by)} ({parts_})")
    if firm(to):
        t0 = max(firm(to), key=lambda x: x["amt"])
        tl = {"rpo": "backlog", "prepaid": "prepaid by customers", "rent_in": "contracted rent", "lease_in": "customer leases",
              "loans": "customer loans"}
        b.append(f"owed {fm(t_to)} ({tl.get(t0['kind'], t0['kind'])} {fm(t0['amt'])}"
                 + (f", {t0['n12_pct']:.0f}% within 12 months" if t0.get("n12_pct") else "") + ")")
    read = cap1("; ".join(b) + ".") if b else "No commitments on file in either direction."
    ends = [x.get("as_of") for x in by + to if x.get("as_of")]
    return lens(st, read, auto, why=why, as_of=max(map(str, ends)) if ends else c.qe, na=na or None,
                todo=["two-sided commitments ledger (counterparty, amount, dates, status)", "funding mismatches"])


# companies whose debt largely funds their own customer loans and leases (repaid by those customers, not by operations):
# the 24-month test counts that debt but not the loans coming back, so it overstates what must be refinanced
CAPTIVE = {"TM", "7203.T", "HMC", "7267.T", "7201.T", "7270.T", "7272.T", "7261.T", "7269.T", "7211.T", "005380.KS",
           "000270.KS", "GM", "F", "STLA", "STLAP.PA", "STLAM.MI", "VOW3.DE", "VOW.DE", "BMW.DE", "BMW3.DE", "MBG.DE", "DTG.DE",
           "8TRA.DE", "RNO.PA", "VOLV-A.ST", "VOLV-B.ST", "PCAR", "CAT", "DE", "CNH", "HOG", "6326.T", "6301.T", "7272.T",
           "DELL", "HPE", "CSCO", "IBM", "XRX", "SIE.DE", "TXT", "PII", "BC", "WHR"}
# car, truck, boat and machinery dealers: most short-term debt is floor-plan credit on stock, repaid as it sells
FLOORPLAN = {"AN", "PAG", "SAH", "GPI", "ABG", "LAD", "CWH", "RUSHA", "RUSHB", "HZO", "ONEW", "TITN", "ALTG", "KMX", "CVNA"}
UNDRAWN_TYPES = {"revolver", "ddtl", "abs", "government_loan", "equipment_financing", "project_finance", "term_loan",
                 "bridge_loan", "margin_loan", "vendor_financing"}


def undrawn_of(f, S):
    """committed, still-available credit on a ledger facility (USD $M): credit-line types only, live status only —
    notes, converts, leases signed-not-commenced, JV and off-balance items are not borrowing capacity"""
    if f.get("type") not in UNDRAWN_TYPES or f.get("status") not in ("active", "undrawn"):
        return None
    cm = num(f.get("commit_m"))
    dr = num(f.get("drawn_m"))
    if dr is None and f.get("status") == "undrawn":
        dr = 0.0
    if not cm or dr is None or cm <= dr:
        return None
    return (cm - dr) / (S.fx_of(f.get("ccy") or "USD") or 1.0)


def undrawn_credit(c):
    """(USD $M, facilities, source) lenders have promised and the company has not drawn: the researched ledger, else the
    filing's own remaining-capacity tag. Never capacity minus drawn (IBM and Accenture tag facilities twice)."""
    d = c.debt or {}
    dfx = c.S.fx_of(d.get("ccy") or c.ccy) if d else None
    got = [u for u in (undrawn_of(f, c.S) for f in ((d.get("led") or {}).get("facilities") or [])) if u]
    if got:
        return sum(got), len(got), "ledger"
    av = num((d.get("liq") or {}).get("rev_avail_m"))
    if dfx and av and av > 0:
        return av / dfx, None, "filing"
    return None, None, None


def funding_test(c, L06a, L07a):
    """24-month sources vs uses (spec L08; OCF as the source because capex is counted in uses — FCF would count capex twice)"""
    S = c.S
    cash = L06a.get("cash")
    ocf, _ = c.ocf()
    capex, cper = c.flow("capex")
    undrawn, und_n, und_src = undrawn_credit(c)
    due24, lo24, hi24 = L06a.get("due24"), L06a.get("due24_lo"), L06a.get("due24_hi")
    gc = guided_capex(c)
    # sources: cash + ocf2 (2 × TTM operating cash, when positive) + undrawn (ledger facilities, else the filing's tag)
    # uses: mat24 (maturities ≤ 24 m) + capex2 (2 × guided annual capex, else 2 × TTM) + burn2 (2 × negative OCF)
    # no maturity dates: test both ends — everything borrowed falls due (worst) and only what is known to (floor). When
    # both ends agree, that is the answer; otherwise the range is.
    f = {"cash": mny(cash), "ocf2": mny(2 * ocf) if ocf is not None and ocf > 0 else None,
         "undrawn": mny(undrawn), "n_fac": und_n, "und_src": und_src, "mat24": mny(due24), "capex2": None, "capex_src": None,
         "burn2": mny(-2 * ocf) if ocf is not None and ocf < 0 else None}
    if gc:
        f["capex2"], f["capex_src"] = mny(2 * gc[0]), f"guided {gc[1]}"
    elif capex is not None:
        f["capex2"], f["capex_src"] = mny(2 * abs(capex)), cper
    po = next((x for x in L07a.get("by", []) if x["kind"] == "purchase"), None)
    if po:
        f["po_untimed"] = po["amt"]                      # purchase obligations: not split by year in filings, not counted
    s_tot = sum(f[k] or 0 for k in ("cash", "ocf2", "undrawn"))
    rest = sum(f[k] or 0 for k in ("capex2", "burn2"))
    f["mat_basis"] = "known" if due24 is not None else None
    if due24 is None and hi24 is not None:
        lo = lo24 or 0.0
        worst, best = rest + hi24, rest + lo
        if not worst:
            return None
        x_lo, x_hi = s_tot / worst, (s_tot / best if best else None)
        f.update(debt24=mny(hi24), floor24=mny(lo), cover_lo=rnd(x_lo, 2), cover_hi=rnd(x_hi, 2))
        if x_lo >= 1:
            f["mat24"], f["mat_basis"] = mny(hi24), "worst"
        elif x_hi is not None and x_hi < 1:
            f["mat24"], f["mat_basis"] = mny(lo), "floor"
        else:
            f["mat24"], f["mat_basis"] = mny(hi24), "range"
    u_tot = rest + (f["mat24"] or 0)
    if cash is None or not u_tot:
        return None
    f.update({"src_total": mny(s_tot), "use_total": mny(u_tot), "ops": mny(rest) if rest else None,
              "ops_x": rnd(s_tot / rest, 2) if rest else None})
    if f["mat_basis"] != "range":
        f.update({"cover_x": rnd(s_tot / u_tot, 2), "gap": mny(u_tot - s_tot) if u_tot > s_tot else 0})
    # three different answers, never one "gap": plans and debt both covered · plans covered, some debt must be rolled
    # over · short even before any debt falls due (it needs new money)
    f["kind"] = ("short" if rest and s_tot < rest else "range" if f["mat_basis"] == "range"
                 else "funded" if f["cover_x"] >= 1 else "refi")
    if f["kind"] != "funded":
        if c.sym in CAPTIVE or any(t in CAPTIVE for t in (getattr(S, "twins", None) or {}).get(c.sym, [])):
            f["note"] = "captive"
        elif c.sym in FLOORPLAN:
            f["note"] = "floorplan"
        elif getattr(c, "arch", None) in ("power_utility", "reit"):
            f["note"] = c.arch
    return {k: v for k, v in f.items() if v is not None}


def L08(c, L06a, L07a):
    ft = None if c.is_fin else funding_test(c, L06a, L07a)
    auto = {"fund": ft}
    if c.is_fin:
        return lens("N", "The 24-month funding test does not apply to a deposit-funded lender.", auto,
                    why="banks/insurers: funding is the business — gates and paths need research",
                    todo=["gates (date, threshold, status)", "paths up / paths down"])
    if not ft:
        return lens("N", "No cash or capex lines to run the 24-month funding test.", auto,
                    why="needs cash and at least one use (capex or maturities) — not on the platform for this line",
                    todo=["gates (date, threshold, status)", "paths up / paths down"])
    cv, mb, kind = ft.get("cover_x"), ft.get("mat_basis"), ft.get("kind")
    if kind == "short":
        read = (f"Short {'at least ' if mb == 'floor' else ''}{fm(ft['gap'])}: {fm(ft['src_total'])} of sources against "
                f"{fm(ft['ops'])} of capex and burn" + (f" plus {fm(ft['mat24'])} of debt." if ft.get("mat24") else "."))
    elif mb == "worst":
        read = f"24-month test: {cv:.1f}× covered even if all {fm(ft['debt24'])} of borrowings fell due."
    elif kind == "refi":
        read = (f"Plans are funded, but it must refinance {'at least ' if mb == 'floor' else ''}{fm(ft['gap'])} of the "
                f"{fm(ft['mat24'])} falling due ({cv:.2f}× covered).")
    elif mb == "range":
        hi_x = f"{ft['cover_hi']:.1f}×" if ft.get("cover_hi") is not None else "fully"
        read = f"24-month test: {ft['cover_lo']:.1f}× to {hi_x} covered, depending on when {fm(ft['debt24'])} of debt falls due."
    else:
        read = f"24-month test: sources {fm(ft['src_total'])} vs uses {fm(ft['use_total'])}"
        read += f" → {cv:.1f}× covered." if cv is not None and cv >= 1 else \
            (f" → gap {fm(ft['gap'])} ({cv:.2f}×)." if cv is not None else ".")
    st = "A" if mb in ("known", "worst", "floor") else "P"
    why = None if st == "A" else ("no maturity dates on file: the answer depends on when the debt falls due" if mb == "range"
                                  else "maturities unknown (no debt lines on file) — test counts capex and burn only")
    return lens(st, read, auto, why=why, as_of=c.qe,
                todo=["gates (date, threshold, status)", "paths up / paths down", "guidance credibility"])


def needed_path(c):
    """the reverse DCF's required path (fetch_valuation Solve A, replicated): revenue grows on the fade g0 → gt over 7
    years, the FCF margin fades m0 → NOPAT margin; read at the 12 months to end-2027. Returns a dict in USD $M."""
    v = c.val
    g0, wacc = num(v.get("req_g0")), num(v.get("wacc"))
    rev0, fcf0, ebit0 = num(v.get("dcf_rev")), num(v.get("dcf_fcf")), num(v.get("dcf_ebit"))
    k = c.S.consts.get(v.get("market")) or {}
    bar, tax = num(k.get("terminal_bar")), num(k.get("tax"))
    if None in (g0, wacc, rev0, fcf0, bar, tax) or rev0 <= 0:
        return None
    g0 /= 100
    gt = bar if wacc - bar > 0.01 else wacc - 0.01
    m0 = fcf0 / rev0
    nopat = (ebit0 or 0) * (1 - tax)
    mT = nopat / rev0 if nopat > 0 and -0.5 <= nopat / rev0 <= 0.6 else m0
    revs, fs, rv = [rev0], [fcf0], rev0
    for yr in range(1, 8):
        rv *= 1 + g0 + (gt - g0) * yr / 7
        revs.append(rv)
        fs.append(rv * (m0 + (mT - m0) * yr / 7))
    base = d_iso(c.S.val_as_of) or c.today
    h = max(0.0, min(6.99, (CASE_END - base).days / 365.25))
    i, fr = int(h), h - int(h)
    rev_h = revs[i] * (revs[i + 1] / revs[i]) ** fr if revs[i] > 0 and revs[i + 1] > 0 else revs[i] + (revs[i + 1] - revs[i]) * fr
    f_h = fs[i] + (fs[i + 1] - fs[i]) * fr
    cg = ((revs[7] / rev0) ** (1 / 7) - 1) * 100 if revs[7] > 0 else None
    fxm = c.fx or 1.0                                    # dcf_* are millions of the reporting currency
    return {"h_yrs": round(h, 2), "rev0": mny(rev0 / fxm), "fcf0": mny(fcf0 / fxm), "m0": rnd(m0 * 100, 1),
            "mT": rnd(mT * 100, 1), "g0": rnd(g0 * 100, 1), "gt": rnd(gt * 100, 2), "rev_2027": mny(rev_h / fxm),
            "fcf_2027": mny(f_h / fxm), "cagr_chk": rnd(cg, 2)}


def L09(c):
    v = c.val
    r = c.rot
    y = c.y
    d3 = cagr(first(y.get("rev") or [], 0), first(y.get("rev") or [], 3), 3)
    d3f = cagr(first(y.get("fcf") or [], 0), first(y.get("fcf") or [], 3), 3)
    ttm_g, _ = c.yoy("rev")
    base = None
    if num(v.get("req_cagr")) is not None and num(v.get("hurdle")) is not None:
        base = num(v["req_cagr"]) - num(v["hurdle"])
    need = needed_path(c)
    wacc = num(v.get("wacc"))
    hist = (c.S.vh.get(c.sym) or {}).get("req_cagr")
    auto = {"px": r.get("close"), "req_cagr": rnd(v.get("req_cagr"), 1), "req_g0": rnd(v.get("req_g0"), 1),
            "gt": need["gt"] if need else None, "wacc": rnd(wacc * 100 if wacc else None, 1),
            "hurdle": rnd(v.get("hurdle"), 1), "hurdle_basis": v.get("hurdle_basis"), "base": rnd(base, 1),
            "implied_g": rnd(num(v.get("implied_g")) * 100 if num(v.get("implied_g")) is not None else None, 1),
            "g_unbounded": True if v.get("g_unbounded") else None,
            "implied_x": rnd(v.get("implied_x"), 1), "ev_ebitda": rnd(v.get("ev_ebitda_now"), 1),
            "x_vs_now": rnd(v.get("x_vs_now"), 1), "implied_x_p": v.get("implied_x_p"),
            "vdict": v.get("vdict"), "vlabel": VDICT.get(v.get("vdict")), "fdep": rnd(num(v.get("fdep")) * 100
                                                                                  if num(v.get("fdep")) is not None else None, 0),
            "lowconf": True if v.get("lowconf") else None, "thin": True if v.get("g0_thin") else None,
            "d3_rev": rnd(d3, 1), "d3_fcf": rnd(d3f, 1), "ttm_g": rnd(ttm_g, 1), "need": need,
            "req_hist": hist, "cf_basis": v.get("cf_basis")}
    if c.is_fin or c.sector in ("Real Estate",):
        return lens("N", "Capital's reverse DCF masks financials and real estate: debt is the business.", auto,
                    why="Capital masks Financials and Real Estate (debt is the business) — no reverse DCF",
                    as_of=c.S.val_as_of)
    if not v:
        return lens("N", "No Capital row for this listing.", auto,
                    why="no valuation row (below the scanner's size floor, or no statements)")
    if auto["req_cagr"] is None:
        if num(v.get("dcf_fcf")) is not None and num(v.get("dcf_fcf")) <= 0:
            why = "negative TTM free cash flow — the reverse DCF has no cash flow to compound"
        elif v.get("dcf_ok") is False:
            why = "the solve hit a bound (price far from any growth path) or inputs are thin"
        else:
            why = "the reverse DCF did not solve for this row"
        st = "P" if (auto["implied_x"] is not None or auto["ev_ebitda"] is not None) else "N"
        read = f"Required growth n/a ({why.split(' — ')[0]})."
        if auto["ev_ebitda"] is not None:
            read += f" Trades {auto['ev_ebitda']}× EBITDA."
        return lens(st, read, auto, why=why, as_of=c.S.val_as_of)
    rq, h = auto["req_cagr"], auto["hurdle"]
    px = r.get("close")
    sent = (f"At {px:,.2f} the price needs revenue to grow ~{rq:.1f}% a year for 7 years (then {auto['gt']:.1f}% "
            f"forever) at a {auto['wacc']:.1f}% cost of capital")
    if d3 is not None:
        sent += f"; it delivered {d3:.1f}% a year over 3 fiscal years"
    if ttm_g is not None:
        sent += f" ({ttm_g:+.0f}% in the last 12 months)"
    sent += "."
    auto["sentence"] = sent
    if h is not None:
        how = (f"must accelerate: needs {rq:.0f}%/yr vs {base:.0f}% delivered ({v.get('hurdle_basis')})" if h > 0
               else f"accepts a slowdown: needs {rq:.0f}%/yr vs {base:.0f}% delivered ({v.get('hurdle_basis')})")
    else:
        how = f"needs {rq:.0f}%/yr"
    lab = auto["vlabel"]
    read = (f"{lab} · " if lab else "") + how[0].upper() + how[1:] + "."
    st = "A" if (d3 is not None or base is not None) else "P"
    why = None if st == "A" else "no delivered growth record to compare with (short history)"
    return lens(st, read, auto, why=why, as_of=c.S.val_as_of, todo=["why the delivered base misleads (optional note)"])


def street_path(c):
    """(rev_2027 $M, fcf_2027 $M, g %, basis) — TradingView NTM (FY+1 where no NTM), extended at its own rate"""
    e = c.est
    rev_ttm, _ = c.flow("rev")
    ntm = c.usd(e.get("rev_ntm"))
    ny = c.usd(e.get("rev_ny"))
    fcf_fy = c.usd(e.get("fcf_fy"))
    qe = d_iso(c.qe)
    if ntm and rev_ttm and rev_ttm > 0 and qe and c.basis == "TTM":
        end = qe.replace(year=qe.year + 1) if not (qe.month == 2 and qe.day == 29) else qe + dt.timedelta(days=365)
        g = ntm / rev_ttm - 1
        src = "ntm"
    elif ny and c.fye:
        y0 = c.usd(first(c.y.get("rev") or [], 0))
        if not y0 or y0 <= 0:
            return None
        end = c.fye.replace(year=c.fye.year + 1)
        g = ny / y0 - 1
        src = "fy1"
    else:
        return None
    if g <= -1:
        return None
    yrs = (CASE_END - end).days / 365.25
    rev27 = (ntm if src == "ntm" else ny) * (1 + g) ** yrs
    m = (fcf_fy / ny) if fcf_fy is not None and ny else None
    fcfm = "street"
    if m is None:
        f, _ = c.flow("fcf")
        m = f / rev_ttm if f is not None and rev_ttm else None
        fcfm = "ttm"
    return rev27, (rev27 * m if m is not None else None), g * 100, \
        {"src": src, "end": mlabel(end.isoformat()), "ext": round(yrs, 2), "fcfm": fcfm}


def place(need, paths):
    """where the price's requirement sits among reference values: (label, nearest key)"""
    pts = sorted([(v, k) for k, v in paths.items() if num(v) is not None and v > 0], key=lambda x: x[0])
    if not pts or not num(need) or need <= 0:
        return None, None
    near = min(pts, key=lambda x: abs(math.log(need / x[0])))
    if abs(math.log(need / near[0])) <= 0.10:
        return f"≈ {near[1]}", near[1]
    if need < pts[0][0]:
        return f"below {pts[0][1]} (the price allows shrinkage)", pts[0][1]
    if need > pts[-1][0]:
        return f"above {pts[-1][1]}", pts[-1][1]
    for (a, ka), (b, kb) in zip(pts, pts[1:]):
        if a <= need <= b:
            return f"between {ka} and {kb}", near[1]
    return None, near[1]


def L10(c, L09a):
    rev, _ = c.flow("rev")
    fcf, _ = c.flow("fcf")
    y = c.y
    todo = ["bear / base / bull at end-2027 with drivers", "swing factors"]
    if c.is_fin:
        return lens("N", "Lender: revenue paths do not read a bank; cases need book value and ROE.",
                    {"note": "reference paths, not forecasts"},
                    why="banks/insurers: TradingView revenue includes gross interest while Street revenue is net — "
                        "paths would mislead; cases need research on book value and ROE", todo=todo)
    yr = y.get("rev") or []
    gk, kk = None, None
    for k in (3, 2):                                    # 3-year CAGR, else 2-year for a short record
        gk = cagr(first(yr, 0), first(yr, k), k)
        if gk is not None:
            kk = k
            break
    qe = (d_iso(c.qe) or d_iso(c.rel) or c.fye) if c.basis == "TTM" else c.fye
    if not rev or rev <= 0 or not qe:
        return lens("N", "No revenue base to draw reference paths from.", {"note": "reference paths, not forecasts"},
                    why="no revenue on the platform for this line", todo=todo)
    yrs = max(0.0, (CASE_END - qe).days / 365.25)
    m = fcf / rev if fcf is not None else None
    # flat = TTM held · trend = revenue on src ('3y'|'2y' CAGR, or '12m' when the last 12 months grew slower — the
    # trend never extrapolates the faster rate), FCF margin held · street = see street_path (src 'ntm'|'fy1', end,
    # fcfm 'street'|'ttm'). All three are reference paths, not forecasts.
    paths = {"flat": {"rev": mny(rev), "fcf": mny(fcf)}}
    if gk is not None:
        g12, _ = c.yoy("rev")
        g, gsrc = gk, f"{kk}y"
        if g12 is not None and g12 < gk:
            g, gsrc = g12, "12m"
        r27 = rev * (1 + g / 100) ** yrs
        paths["trend"] = {"rev": mny(r27), "fcf": mny(r27 * m) if m is not None else None, "g": rnd(g, 1),
                          "src": gsrc, **({"g_cagr": rnd(gk, 1)} if gsrc == "12m" else {})}
    sp = street_path(c)
    if sp:
        paths["street"] = {"rev": mny(sp[0]), "fcf": mny(sp[1]), "g": rnd(sp[2], 1), **sp[3]}
    need = (L09a or {}).get("need")
    auto = {"paths": paths, "yrs": round(yrs, 2)}
    if need:
        auto["need"] = {"rev": need["rev_2027"], "fcf": need["fcf_2027"]}
        lab, k = place(need["rev_2027"], {kk2: vv["rev"] for kk2, vv in paths.items()})
        auto["needs_near"], auto["place"] = k, lab
    st = "A" if (need and len(paths) >= 2) else "P"
    why = None
    if st == "P":
        miss = []
        if not need:
            miss.append("the price's requirement (no reverse DCF — see L09)")
        if len(paths) < 2:
            miss.append("trend/Street paths (short history, no estimates)")
        why = "missing: " + ", ".join(miss)
    pv = "; ".join(f"{k} {fm(v['rev'])}" for k, v in paths.items())
    read = f"End-2027 revenue paths (not forecasts): {pv}."
    if auto.get("place"):
        read = f"Price needs {fm(need['rev_2027'])} revenue in 2027, {auto['place']}; {pv}."
    return lens(st, read, auto, why=why, as_of=c.rel, todo=["bear / base / bull at end-2027 with drivers", "swing factors"])


def L11(c):
    S, r = c.S, c.rot
    o = S.opt.get(c.sym) or {}
    em = S.emove.get(c.sym) or {}
    lk = S.lockup.get(c.sym)
    iv, rv = num(o.get("iv30")), num(o.get("rv20"))
    auto = {"si_pct": r.get("si_pct"), "si_dtc": r.get("si_dtc"), "si_date": r.get("si_date"),
            "si_decile": r.get("si_decile"), "iv30": rnd(iv, 1), "rv20": rnd(rv, 1),
            "iv_rv": rnd(iv / rv, 2) if iv and rv else None, "iv_rank": o.get("iv_rank"), "exp_move": o.get("exp_move"),
            "earn_move": em.get("implied_move_pct"), "earn_date": em.get("report_date"),
            "rs_1m": r.get("rs_1m"), "rs_3m": r.get("rs_3m"), "rs_6m": r.get("rs_6m"), "r_3m": r.get("r_3m"),
            "rng52w_pos": r.get("rng52w_pos"), "from_52w_high": r.get("from_52w_high"),
            "lockup": lk, "line": (S.ls.get(c.sym) or [None])[0]}
    na = {}
    if r.get("r_1m") is None:
        na["rs_3m"] = na["rng52w_pos"] = "listing too new (under a month of trading)"
    elif r.get("r_3m") is None:
        na["rs_3m"] = "under 3 months of trading"
    if c.mkt != "United States":
        na["si_pct"] = "FINRA short interest covers US listings only"
        na["iv30"] = "IBKR options IV on the platform covers US names only"
    elif not o:
        na["iv30"] = "not in the platform's IBKR options universe (526 liquid US names)"
    if c.mkt == "United States" and r.get("si_pct") is None and r.get("r_1m") is None:
        na["si_pct"] = "new listing: no FINRA short-interest settlement yet"
    need = ["rs_3m", "rng52w_pos", "si_pct", "iv30"]
    have = [k for k in need if auto.get(k) is not None]
    st, why = grade(have, need, na)
    b = []
    if auto["si_pct"] is not None:
        b.append(f"short interest {fp(auto['si_pct'], 1)} of float" + (f" ({auto['si_dtc']:.0f}d to cover)" if num(auto['si_dtc']) else ""))
    if iv and rv:
        b.append(f"IV {iv:.0f}% vs realised {rv:.0f}%")
    if r.get("from_52w_high") is not None:
        b.append(f"{abs(r['from_52w_high']):.0f}% below 52-week high" if r["from_52w_high"] < -1 else "at its 52-week high")
    if r.get("rs_3m") is not None and len(b) < 3:
        b.append(f"3-month RS {r['rs_3m']:.0f}/100 in its market")
    b = b[:3]
    read = cap1("; ".join(b) + ".") if b else "No positioning data for this listing."
    return lens(st, read, auto, why=why, as_of=S.as_of, na=na or None,
                todo=["ownership shifts, insider programmes, index events"])


def L12(c, A):
    """auto flags drawn from the other lenses' auto layers"""
    fl = []

    def add(k, t, lens_id, v=None):
        fl.append({"k": k, "t": t, "lens": lens_id, **({"v": v} if v is not None else {})})

    a4, a6, a8, a2, a9, a5 = (A.get(x, {}).get("auto", {}) for x in ("L04", "L06", "L08", "L02", "L09", "L05"))
    reds = [t[0] for t in a4.get("tests", []) if t[1] == "r"]
    lab = dict(TEST_LABELS)
    if reds:
        add("gap_red", f"{len(reds)} red balance-sheet test(s): " + ", ".join(lab.get(x, x).lower() for x in reds), "L04", len(reds))
    if a6.get("due24") is not None and a6.get("cash") is not None:
        f2 = max(0, (A.get("L05", {}).get("auto", {}).get("fcf") or 0)) * 2
        if a6["due24"] > a6["cash"] + f2:
            add("maturity_wall", f"{fm(a6['due24'])} due in 24 months exceeds cash + 2 years of FCF", "L06", a6["due24"])
    if num(a6.get("runway_m")) is not None and a6["runway_m"] < 12:
        add("runway", f"negative FCF with ~{a6['runway_m']:.0f} months of cash", "L06", a6["runway_m"])
    rt = a6.get("rating") or {}
    lst = rt.get("last") or {}
    if lst.get("dir") == "down" and d_iso(lst.get("date")) and (c.today - d_iso(lst["date"])).days <= 365:
        add("rating_cut", f"rating cut {lst.get('from')}→{lst.get('to')} on {lst.get('date')}", "L06")
    cbr = c.cb
    off, imp = num(cbr.get("official")), num(cbr.get("implied"))
    # a market-implied rating below investment grade on an investment-grade name, or 4+ notches under it
    if off and imp and imp < off and (imp < 660 <= off or ((off - imp) >= 40 and imp <= 670)):
        add("credit_market", f"bonds trade like {rt.get('implied')} vs a {rt.get('official')} rating "
                             f"({(off - imp) / 10:.0f} notches)", "L06", rt.get("gap"))
    if num(a6.get("nd_ebitda")) is not None and a6["nd_ebitda"] > 4:
        add("leverage", f"net debt {a6['nd_ebitda']}× EBITDA", "L06", a6["nd_ebitda"])
    if num(a6.get("int_cover")) is not None and a6["int_cover"] < 2:
        add("interest_cover", f"EBIT covers interest only {a6['int_cover']}×", "L06", a6["int_cover"])
    ft = a8.get("fund") or {}
    if ft.get("kind") == "short" and not ft.get("note"):   # utilities and REITs raise money every year by design; a refinancing need is the maturity_wall flag, not a funding gap
        add("funding_gap", f"sources cover {ft.get('ops_x')}× of 24 months of capex and cash burn, before any debt falls due",
            "L08", mny(max((num(ft.get("ops")) or 0) - (num(ft.get("src_total")) or 0), 0)))
    if num(a2.get("spread")) is not None and a2["spread"] < 0:
        add("roic_below_wacc", f"ROIC below cost of capital by {abs(a2['spread']):.1f} pp", "L02", a2["spread"])
    a13 = A.get("L13", {}).get("auto", {})
    if num(a13.get("sh_cagr3")) is not None and a13["sh_cagr3"] > 5:
        add("dilution", f"share count growing {a13['sh_cagr3']:.1f}% a year", "L13", a13["sh_cagr3"])
    if num(a5.get("sbc_rev")) is not None and a5["sbc_rev"] > 10:
        add("sbc", f"stock comp {a5['sbc_rev']:.0f}% of revenue", "L05", a5["sbc_rev"])
    if a9.get("vdict") in ("terminal_bet", "credit_warn"):
        add("capital_read", f"Capital reads {VDICT[a9['vdict']].lower()}", "L09")
    tc = top_customer(c)
    if tc and tc[1] > 25:
        add("concentration", f"top customer {tc[0]} ≈ {tc[1]:.0f}% of revenue", "L01", tc[1])
    auto = {"flags": fl}
    n = len(fl)
    short = {"gap_red": "red gap tests", "maturity_wall": "maturity wall", "runway": "short cash runway",
             "rating_cut": "rating cut", "credit_market": "bonds price below rating", "leverage": "leverage over 4×",
             "interest_cover": "thin interest cover", "funding_gap": "24-month funding gap",
             "roic_below_wacc": "ROIC below WACC", "dilution": "dilution over 5%/yr", "sbc": "heavy stock comp",
             "capital_read": "Capital credit/terminal read", "concentration": "customer concentration"}
    read = (f"{n} auto flag{'s' if n != 1 else ''}: " + ", ".join(short.get(x["k"], x["k"]) for x in fl[:5])
            + ("…" if n > 5 else ".")) if fl else "No auto flags: no red test, maturity wall, funding gap or dilution."
    inputs = sum(1 for x in (a4, a6, a8, a2) if x)
    st = "A" if inputs >= 3 else ("P" if inputs else "N")
    why = None if st == "A" else ("flags check only the lenses with data — " +
                                  ", ".join(k for k, x in (("L04", a4), ("L06", a6), ("L08", a8), ("L02", a2)) if not x) +
                                  " empty")
    return lens(st, read, auto, why=why, todo=["≥5 researched risks with likelihood, severity and an early-warning metric"])


def top_customer(c):
    """(name, pct) from curated data on the platform: backlog ledger or Product Lab customer shares"""
    S = c.S
    cur = c.pick("backlog_cur")
    t = cur.get("top_customer_rev_pct") or {}
    if num(t.get("pct")):
        return t.get("name") or "undisclosed", num(t["pct"]) * 100
    pl = c.pick("plab")
    best = None
    for cu in ((pl.get("chain") or {}).get("customers") or []):
        sh = num(cu.get("share"))
        if sh and (best is None or sh > best[1]):
            best = (cu.get("name") or "undisclosed", sh * 100 if sh <= 1 else sh)
    return best


def L13(c):
    v = c.val
    sh = c.shares_hist()
    ch3 = cg3 = None
    yrs_used = None
    for k in (3, 2, 1):
        if len(sh) > k and sh[0] and sh[k]:
            ch3 = (sh[0] / sh[k] - 1) * 100
            cg3 = ((sh[0] / sh[k]) ** (1 / k) - 1) * 100
            yrs_used = k
            break
    rev, _ = c.flow("rev")
    sbc = (num(v.get("sbc_rev")) / 100 * rev) if num(v.get("sbc_rev")) is not None and rev else None
    bb = c.usd(c.s_ttm.get("bb")) if c.basis == "TTM" else None
    net_bb = -bb if bb is not None else None
    fu = c.fund
    payout = num(fu.get("payout"))
    alloc = None
    y = c.y
    fcfs, caps = (y.get("fcf") or [])[:3], (y.get("capex") or [])[:3]
    if len(fcfs) == 3 and len(caps) == 3 and all(num(x) is not None for x in fcfs + caps):
        ocf3 = sum(num(a) + abs(num(b)) for a, b in zip(fcfs, caps))
        cap3 = sum(abs(num(b)) for b in caps)
        dps = (y.get("dps") or [])[:3]
        div3 = None
        if len(dps) == 3 and len(sh) >= 3 and all(num(x) is not None for x in dps) and all(sh[:3]):
            div3 = sum(num(d) * s for d, s in zip(dps, sh[:3]))
        dbt = y.get("debt") or []
        ddebt = (num(dbt[0]) - num(dbt[3])) if len(dbt) >= 4 and num(dbt[0]) is not None and num(dbt[3]) is not None else None
        # 3 fiscal years: ocf3 (FCF + capex), capex3, div3 (DPS × diluted shares, est.), ddebt3 (debt change);
        # bb_ttm = net buybacks over the last 12 months only (no history served)
        alloc = {"ocf3": mny(c.usd(ocf3)), "capex3": mny(-c.usd(cap3)),
                 "div3": mny(-c.usd(div3)) if div3 is not None else None,
                 "bb_ttm": mny(-net_bb) if net_bb is not None else None,
                 "ddebt3": mny(c.usd(ddebt)) if ddebt is not None else None, "fy": c.yl[0] if c.yl else None}
        alloc = {k: v for k, v in alloc.items() if v is not None}
    hist = (c.S.vh.get(c.sym) or {}).get("roic_spread")
    auto = {"sh_chg": rnd(ch3, 1), "sh_cagr3": rnd(cg3, 1), "sh_yrs": yrs_used, "net_bb": mny(net_bb), "sbc": mny(sbc),
            "bb_vs_sbc": rnd(net_bb / sbc, 1) if net_bb is not None and net_bb > 0 and sbc and sbc > 0 else None,
            "payout": rnd(payout, 0), "div_cover": rnd(100 / payout, 1) if payout and payout > 0 else None,
            "div_yield": rnd(fu.get("div_yield"), 2), "roic_spread": rnd(v.get("roic_spread"), 1),
            "spread_hist": hist, "gw_pct": rnd(v.get("goodwill_pct"), 1),
            "debt_raised_pct": rnd(v.get("debt_raised_pct"), 1), "alloc3": alloc}
    need = ["sh_chg", "roic_spread", "alloc3"]
    na = {}
    if v.get("roic_spread") is None and c.is_fin:
        na["roic_spread"] = "ROIC − WACC is not computed for lenders"
    if not alloc and c.is_fin:
        na["alloc3"] = "capex-led allocation does not read a lender"
    have = [k for k in need if auto.get(k) is not None]
    st, why = grade(have, need, na)
    b = []
    if ch3 is not None:
        b.append(f"share count flat over {yrs_used} year{'s' if yrs_used != 1 else ''}" if abs(ch3) < 0.5 else
                 f"shares {ch3:+.0f}% over {yrs_used} year{'s' if yrs_used != 1 else ''}")
    if auto["bb_vs_sbc"] is not None:
        b.append(f"buybacks {auto['bb_vs_sbc']}× stock comp")
    elif net_bb is not None and net_bb < -0.05:
        b.append(f"net share issuance {fm(-net_bb)} TTM")
    if payout:
        b.append(f"pays out {payout:.0f}% of profit")
    if auto["roic_spread"] is not None and len(b) < 3:
        b.append(f"ROIC − WACC {auto['roic_spread']:+.1f} pp")
    read = cap1("; ".join(b[:3]) + ".") if b else "No capital-allocation history on the platform for this listing."
    return lens(st, read, auto, why=why, as_of=c.rel, na=na or None,
                todo=["management (role, name, since)", "pay tied to", "insider ownership", "governance flags"])


def L14(c, A):
    S = c.S
    nxt = c.nxt or (S.edd_next.get(c.sym) or [None])[0]
    nd = d_iso(nxt)
    days = (nd - c.today).days if nd else None
    a6 = A.get("L06", {}).get("auto", {})
    lk = S.lockup.get(c.sym)
    dates = []
    if nd and days is not None and days >= -7:
        dates.append([nxt, "Next results" + (" (projected)" if c.nxt_t == 10 else ""), "fin"])
    if lk:
        dates.append([lk, "IPO lock-up ends", "ipo"])
    auto = {"next": {"date": nxt, "conf": "confirmed" if c.nxt_t == 11 else ("projected" if c.nxt_t == 10 else None),
                     "days": days} if nxt else None,
            "due12": a6.get("due12"), "dates": dates, "lockup": lk}
    na = {"ex_div": "ex-dividend dates are not on the platform"}
    need = ["next"]
    have = [k for k in need if auto.get(k)]
    st, why = grade(have, need, na)
    if st != "A":
        why = "no next earnings date from TradingView"
    b = []
    if nd:
        b.append(f"next results {fdate(nxt, c.today)}" + (" (projected)" if c.nxt_t == 10 else ""))
    if a6.get("due12"):
        b.append(f"{fm(a6['due12'])} of debt due within 12 months")
    if lk:
        b.append(f"lock-up ends {fdate(lk, c.today)}")
    read = cap1("; ".join(b) + ".") if b else "No dated events on the platform for this listing."
    return lens(st, read, auto, why=why, as_of=S.as_of, na=na,
                todo=["≥3 thresholds that change the view (metric, level, what it means)", "dated gates"])


# ═════════════════════════════════════════ company assembly ══════════════════════════════════════════════════════════
def build_company(sym, S):
    c = Co(sym, S)
    A = {}
    A["L01"] = L01(c)
    A["L02"] = L02(c)
    A["L03"] = L03(c)
    A["L04"] = L04(c)
    A["L05"] = L05(c)
    A["L06"] = L06(c)
    A["L07"] = L07(c)
    A["L08"] = L08(c, A["L06"].get("auto", {}), A["L07"].get("auto", {}))
    A["L09"] = L09(c)
    A["L10"] = L10(c, A["L09"].get("auto", {}))
    A["L11"] = L11(c)
    A["L13"] = L13(c)
    A["L12"] = L12(c, A)
    A["L14"] = L14(c, A)
    top = {}
    research = merge_research(c, A, top)
    if top.get("arch_lane"):
        c.arch, c.arch_how = top["arch_lane"], "lane"
    lenses = {k: A[k] for k in LIDS}
    st = "".join(lenses[k]["st"] for k in LIDS)
    due_why = [f"{k} researched {lenses[k].get('as_of')} is stale" for k in LIDS if lenses[k]["st"] == "r"]
    rec = {"sym": sym, "name": c.name, "mkt": c.mkt, "sector": c.sector, "industry": c.vm.get("industry"),
           "arch": c.arch, "arch_how": c.arch_how, "ccy": c.ccy, "fx": rnd(c.fx, 4), "per": c.per,
           "rel": c.rel, "qe": c.qe, "mcap": mny((num(c.rot.get("mcap")) or 0) / 1e6) or None,
           "line": S.ls.get(sym), "via": c.from_ or None, "twins": S.twins.get(sym) or None, "status": st, "verdict": verdict(c, lenses), "lenses": lenses,
           "due": bool(due_why), "due_why": due_why or None, "research": research or None,
           "verify": top.get("verify"), "merge_errors": top.get("merge_errors")}
    return rec


def verdict(c, L):
    """one line of reads from fields — never a fair value"""
    parts = []
    a9 = L["L09"].get("auto", {})
    im = (L["L09"].get("res") or {}).get("implied") or {}
    if a9.get("req_cagr") is None and num(im.get("cagr")) is not None:
        parts.append(f"needs ~{im['cagr']:.0f}%/yr to {im.get('year')} (case)")
    elif a9.get("req_cagr") is not None:
        h, rq, base = a9.get("hurdle"), a9["req_cagr"], a9.get("base")
        lab, ig = a9.get("vlabel"), a9.get("implied_g")
        if h is not None and base is not None:
            # Capital's read is LONG-RUN (implied perpetual growth vs the terminal bar); the hurdle is the 7-year path —
            # two horizons, so each says which one (NVDA: Demanding long-run, yet the 7-year path accepts a slowdown)
            igs = ("−" if ig is not None and round(ig) < 0 else "") + (f"{abs(ig):.0f}" if ig is not None else "")
            lr = (f"{lab} long-run (implies {igs}% a year forever) · " if lab and ig is not None
                  else (lab + " · " if lab else ""))
            parts.append(f"{lr}{'must accelerate' if h > 0 else 'accepts a slowdown'} over 7 years "
                         f"(needs {rq:.0f}%/yr, did {base:.0f}%)")
        else:
            parts.append(f"needs {rq:.0f}%/yr")
    elif L["L09"]["st"] == "N" and c.is_fin:
        parts.append("lender: read on book value")
    else:
        parts.append("price read n/a" + (" (negative FCF)" if "negative" in (L["L09"].get("why") or "") else ""))
    r10 = L["L10"].get("res") or {}
    a10 = L["L10"].get("auto") or {}
    if r10.get("place"):
        parts.append(f"price needs {r10['place']}" if r10["place"].startswith("≈") else r10["place"])
    elif a10.get("place"):
        parts.append(f"2027 need {a10['place']}")
    a4 = L["L04"].get("auto", {})
    if a4.get("v"):
        parts.append(f"{GAP_LABEL.get(a4['v'], a4['v']).lower()} ({a4.get('red', 0)} red tests)")
    ft = L["L08"].get("auto", {}).get("fund") or {}
    if num(ft.get("cover_x")) is not None:
        floor = "at least " if ft.get("mat_basis") == "floor" else ""
        if ft.get("kind") == "short":
            parts.append(f"short {floor}{fm(ft['gap'])} over 24 m ({fm(max(ft['ops'] - ft['src_total'], 0))} before any debt)")
        elif ft["cover_x"] < 1:
            parts.append(f"must refinance {floor}{fm(ft['gap'])} over 24 m")
        else:
            parts.append(f"funded {'≥ ' if ft.get('mat_basis') == 'worst' else ''}{ft['cover_x']:.1f}× over 24 m")
    nx = (L["L14"].get("auto", {}).get("next") or {})
    if nx.get("date") and (nx.get("days") or 0) >= 0:
        parts.append(f"next print {fdate(nx['date'], c.today)}" + ("" if nx.get("conf") == "confirmed" else " (proj.)"))
    ln = c.S.ls.get(c.sym)
    if ln:
        parts.insert(0, f"line {ln[0]} since {ln[1]}")
    return " · ".join(parts)


# ═════════════════════════════════════════ research merge (M2) ═══════════════════════════════════════════════════════
LMH = {"h": 3, "m": 2, "l": 1}
MOD_ORDER = ["lane", "case", "labs", "edd", "plab", "build", "compute", "backlog", "debt", "guidance"]   # spec §4 order;
# case-v1 files (build_case.py, research-model cases such as ANT) rank right after 360° lanes (coordinator 2026-11-30)


class Research:
    """collects per-lens researched contributions and a de-duplicated, prefixed source list for one company"""

    def __init__(self, c):
        self.c = c
        self.by = defaultdict(list)          # Lxx -> [(order, module, as_of, res, weak)]
        self.sources = []
        self.mods = {}

    def src(self, prefix, items):
        """register module sources; returns {original id: prefixed id}"""
        m = {}
        for i, s in enumerate(items or []):
            if isinstance(s, dict):
                oid = s.get("id", i + 1)
                rec = {"t": s.get("t") or s.get("title") or s.get("what"), "u": s.get("u") or s.get("url"),
                       "d": s.get("d") or s.get("date"), "kind": s.get("kind")}
            elif isinstance(s, (list, tuple)) and s:
                oid, rec = i + 1, {"t": s[0], "u": s[1] if len(s) > 1 else None, "d": None, "kind": None}
            else:
                continue
            pid = f"{prefix}{oid}"
            m[oid] = m[str(oid)] = pid
            self.sources.append({"id": pid, **{k: v for k, v in rec.items() if v}})
        return m

    def add(self, lid, module, as_of, res, weak=False, order=None):
        res = {k: v for k, v in res.items() if v not in (None, [], {}, "")}
        if res:
            o = order if order is not None else MOD_ORDER.index(module)
            self.by[lid].append((o, module, as_of or "", res, weak))
            self.mods[module] = max(self.mods.get(module, ""), as_of or "")


def sid(m, x):
    """map a module's source reference (int, str or list) to prefixed ids"""
    if x is None:
        return None
    if isinstance(x, list):
        out = [m.get(i) or m.get(str(i)) for i in x]
        out = [o for o in out if o]
        return out or None
    return m.get(x) or m.get(str(x))


def _bn(x, nd=0):
    """$bn -> USD $M"""
    x = num(x)
    return None if x is None else mny(x * 1000)


def _unit(u):
    return {"$bn": "$B", "$m": "$M", "x": "×"}.get(u, u)


def m_case(R, c, rec_top):
    """web/data/case/<SYM>.json (case-v1, pipeline/build_case.py): unit economics, commitments, end-2027 cases,
    must/kill/watch, gaps, the claim check and the peer block — the research model's verified case, no hand copy"""
    d = c.S.case.get(c.sym)
    if not d:
        return
    as_of = d.get("as_of")
    m = R.src("k", d.get("sources"))
    if not m:
        return
    k1 = list(m.values())[0]
    ue = d.get("unit_econ") or {}
    kp = [{"k": k.get("k"), "v": k.get("v"), "unit": _unit(k.get("unit")), "period": k.get("d"), "tag": k.get("tag"),
           "note": k.get("note"), "src": sid(m, k.get("src")) or k1} for k in ue.get("kpis") or []]
    pdl = ue.get("per_dollar") or {}
    wf = [{"step": r.get("k"), "v": rnd(r.get("v"), 3), "unit": "$ per $1 of revenue", "kind": r.get("kind")}
          for r in pdl.get("rows") or []]
    qs = ue.get("quarters") or {}
    quarters = {k: qs.get(k) for k in ("cols", "revenue", "compute_infra", "op_income", "rev_per_compute", "compute_pct",
                                       "op_margin_pct", "qoq_pct") if qs.get(k)}
    R.add("L02", "case", as_of, {"kpis": kp, "waterfall": wf, "waterfall_period": pdl.get("period"),
                                 "op_margin": {"gaap": rnd((num(pdl.get("gaap_op_margin")) or 0) * 100, 1),
                                               "adj": rnd((num(pdl.get("adj_op_margin")) or 0) * 100, 1)} if pdl else None,
                                 "waterfall_note": pdl.get("note"), "quarters": {"unit": "$B", **quarters} if quarters else None,
                                 "src": k1})
    cm = d.get("commitments") or {}
    led = [{"dir": "by", "kind": "compute_contract", "counterparty": x.get("n"), "ticker": x.get("ticker"),
            "amount_usd": num(x.get("min_usd_m")), "max_usd": num(x.get("max_usd_m")), "start": x.get("start"),
            "end": x.get("end"), "cancel": x.get("cancel"), "status": "signed", "src": k1} for x in cm.get("ledger") or []]
    an = cm.get("annual") or {}
    R.add("L07", "case", as_of, {
        "ledger": led,
        "commit": {"total": _bn(cm.get("total")), "terminable": _bn(cm.get("terminable")), "next12": _bn(cm.get("next12")),
                   "unfixed": [_bn((cm.get("unfixed") or {}).get("lo")), _bn((cm.get("unfixed") or {}).get("hi"))],
                   "buckets": [{"k": b.get("k"), "v": _bn(b.get("v")), "tag": b.get("tag"), "note": b.get("note")}
                               for b in cm.get("buckets") or []], "src": k1},
        "compute_book": {"years": an.get("years"), "total": [_bn(x) for x in an.get("total") or []],
                         "exitable": [_bn(x) for x in an.get("exitable") or []],
                         "rows": [{"k": r.get("k"), "tag": r.get("tag"), "v": [_bn(x) for x in r.get("v") or []],
                                   "exit": r.get("exit"), "note": r.get("note")} for r in an.get("rows") or []],
                         "method": an.get("method"), "src": k1} if an else None,
        "exits": cm.get("exits")})
    pr = d.get("price") or {}
    if num(pr.get("net_cash")) is not None:
        R.add("L06", "case", as_of, {"facts": {"net_cash_pro_forma": _bn(pr.get("net_cash")), "note": pr.get("net_cash_note"),
                                               "src": k1}})
    sc = d.get("scenarios") or {}
    cases = {}
    for x in sc.get("cases") or []:
        y27 = next((y for y in x.get("years") or [] if y.get("y") == 2027), None)
        if x.get("id") in ("bear", "base", "bull") and y27:
            cases[x["id"]] = {"rev_2027": _bn(y27.get("rev")), "fcf_2027": _bn(y27.get("fcf")),
                              "fcf_margin_2027": y27.get("fcf_margin"), "compute_2027": _bn(y27.get("compute")),
                              "story": x.get("story"), "levers": x.get("levers"),
                              "drivers": [{"k": "monthly run-rate growth at start", "v": rnd((num(x.get("g0")) or 0) * 100, 1), "unit": "%"},
                                          {"k": "monthly fade of that growth", "v": rnd((num(x.get("fade")) or 0) * 100, 1), "unit": "%"},
                                          {"k": "compute share of 2027 revenue", "v": y27.get("compute_pct"), "unit": "%"}],
                              "src": k1}
    res10 = {"cases": cases, "case_metric": "calendar-2027 revenue and free cash flow (case model, $M)",
             "case_note": sc.get("method"), "must": d.get("must"), "kill": d.get("kill")}
    # the price's 2027 requirement by the case's own reverse method, read at the one case date (spec §0.4):
    # EV grown at the required return to 2027-12-31, divided by the exit multiple = the 2027 free cash the price needs
    lv = d.get("live") or {}
    im = lv.get("implied") or {}
    ev, r, xm, fm_ = num(im.get("ev")), num(im.get("r")), num(im.get("exit_mult")), num(im.get("fcf_margin"))
    pd_ = d_iso(lv.get("date"))
    if cases and ev and r is not None and xm and pd_:
        t = (CASE_END - pd_).days / 365.25
        f27 = ev * (1 + r) ** t / xm
        need = {"fcf_2027": mny(f27 * 1000), "rev_2027": mny(f27 / fm_ * 1000) if fm_ else None, "t_yrs": round(t, 2),
                "basis": f"case method at end-2027: EV ${ev:,.0f}B × (1 + {r:.0%})^{t:.2f} ÷ {xm:g}× exit multiple"
                         + (f"; revenue at a {fm_:.0%} FCF margin" if fm_ else "")}
        lab, k = place(need["fcf_2027"], {kk: vv.get("fcf_2027") for kk, vv in cases.items()})
        if lab is None or (num(need["fcf_2027"]) and all(num(v.get("fcf_2027")) is not None for v in cases.values())
                           and need["fcf_2027"] > max(v["fcf_2027"] for v in cases.values())):
            lab, k = "needs > bull at end-2027", "bull"
        res10.update({"need_2027": need, "place": lab, "needs_case": k})
    R.add("L10", "case", as_of, res10)
    R.add("L09", "case", as_of, {"implied": {k: im.get(k) for k in ("year", "r", "exit_mult", "fcf_margin", "shares", "fcf",
                                                                   "rev", "cagr")} if im else None,
                                 "reads": lv.get("reads"), "rule": (d.get("implied") or {}).get("rule"),
                                 "verdict": lv.get("verdict"), "price": lv.get("price"), "price_date": lv.get("date"),
                                 "src": k1})
    gates = [{"date": w.get("d"), "what": f"{w.get('k')}: {w.get('what')}" if w.get("what") else w.get("k"),
              "status": "pending" if (w.get("d") or "") >= c.today.isoformat() else "past", "src": k1}
             for w in d.get("watch") or []]
    R.add("L08", "case", as_of, {"gates": gates,
                                 "paths_up": [{"what": x.get("k"), "metric": x.get("v"), "watch": x.get("watch")} for x in d.get("must") or []],
                                 "paths_down": [{"what": x.get("k"), "metric": x.get("why")} for x in d.get("kill") or []]})
    R.add("L14", "case", as_of, {"dates": [{"date": g["date"], "what": g["what"], "src": k1} for g in gates if g["status"] == "pending"],
                                 "watch": [{"metric": x.get("k"), "threshold": x.get("v"), "means": x.get("watch"), "src": k1}
                                           for x in d.get("must") or []]})
    gp = d.get("gaps") or []
    R.add("L12", "case", as_of, {"risks": [{"risk": g.get("t"), "kind": g.get("cat"), "likelihood": g.get("val"),
                                            "severity": g.get("sev"), "early_metric": g.get("v"), "note": g.get("body"),
                                            "src": sid(m, g.get("src")) or k1} for g in gp]})
    qual = {"Balance sheet", "Income statement", "Revenue quality", "Share count", "Costs", "Data", "Commitments"}
    R.add("L04", "case", as_of, {"notes": [{"test": g.get("id"), "cause": g.get("t"), "sev": g.get("sev"),
                                            "validity": g.get("val"), "note": g.get("body"), "src": sid(m, g.get("src")) or k1}
                                           for g in gp if g.get("cat") in qual]})
    cl = (d.get("claims") or {}).get("claims") or []
    if cl:
        rec_top.setdefault("verify", {})["checks"] = {"n": len(cl), "by": dict(Counter(x.get("status") for x in cl)),
                                                       "as_of": (d.get("claims") or {}).get("as_of"), "src": "case"}
    pe = d.get("peers") or {}
    if pe.get("rows"):
        R.add("L03", "case", as_of, {"peers": {"vs": pe.get("vs"), "note": pe.get("note"), "as_of": pe.get("as_of"),
                                               "rows": [{"k": x.get("k"), "unit": x.get("unit"), "a": (x.get("a") or {}).get("v"),
                                                         "b": (x.get("b") or {}).get("v"), "b_tag": (x.get("b") or {}).get("tag"),
                                                         "hi": x.get("hi")} for x in pe["rows"]]}}, weak=True)


def m_labs(R, c):
    """state/labs/labs.json (labs-v1): $/M tokens by tier, capability per $, plans and lab financials -> L02 KPIs for a
    company that IS an AI lab; a company that owns one (GOOGL, META, MSFT, AMZN, SPCX, BABA) gets the read as a note"""
    S = c.S
    lab = S.lab_of.get(c.sym)
    if not lab or not S.labs:
        return
    lb = S.labs
    as_of = lb.get("as_of")
    srcs = lb.get("sources") or {}
    used = {}

    def ref(keys):
        out = []
        for k in keys or []:
            sx = srcs.get(k)
            if sx:
                used[k] = {"id": k, "t": sx.get("t"), "u": sx.get("u"), "d": sx.get("d"), "kind": sx.get("kind")}
                out.append(k)
        return out

    models = {(x.get("lab"), x.get("model")): x for x in lb.get("models") or []}
    kp = []
    for v in lb.get("vs_ago") or []:
        if v.get("lab") != lab or not v.get("now"):
            continue
        now, y1 = v["now"], v.get("y1") or {}
        mo = models.get((lab, now.get("model"))) or {}
        kp.append({"k": f"$/M tokens · {v.get('tier')}", "v": now.get("blend"), "unit": "$ per 1M tokens (blend)",
                   "period": as_of, "tag": "R", "src": ref(mo.get("src")) or None,
                   "note": f"{now.get('model')}: ${now.get('in')} in / ${now.get('out')} out"
                           + (f"; {y1['pct']:+.0f}% vs {y1.get('model')} a year ago" if num(y1.get("pct")) is not None else "")})
    aa = next((k for k, sx in srcs.items() if "artificialanalysis" in (sx.get("u") or "")), None)
    cap = lb.get("capability") or {}
    rows = [x for x in cap.get("rows") or [] if x.get("lab") == lab and num(x.get("score")) is not None]
    if rows:
        best = max(rows, key=lambda x: x["score"])
        kp.append({"k": f"Capability (Artificial Analysis {cap.get('version') or ''})".strip(), "v": best["score"],
                   "unit": "index", "period": cap.get("date"), "tag": "R", "src": ref([aa]) or None,
                   "note": f"{best.get('model')}: ${best.get('cost_per_task')} per task at ${best.get('blend')}/M blend"})
    pl = [x for x in lb.get("plans") or [] if x.get("lab") == lab and num(x.get("usd_mo")) is not None]
    if pl:
        kp.append({"k": "Plans ($/month)", "text": " · ".join(f"{x.get('plan')} ${x['usd_mo']:g}" for x in pl[:6]),
                   "tag": "R", "period": as_of, "src": ref([k for x in pl for k in (x.get("src") or [])][:3]) or None})
    fin = next((x for x in (lb.get("fin") or {}).get("rows") or [] if x.get("lab") == lab), None)
    if fin:
        for key, lab_k, unit in (("run_rate", "Run-rate revenue", "$B"), ("q_rev", "Quarterly revenue", "$B"),
                                 ("cash", "Cash", "$B"), ("share", "Usage share", "%")):
            t = fin.get(key)
            if isinstance(t, list) and t and num(t[0]) is not None:
                kp.append({"k": lab_k, "v": t[0], "unit": unit, "period": t[1] if len(t) > 2 else None,
                           "tag": t[-1] if t[-1] in ("R", "G", "E") else None, "note": fin.get("note")})
        for key, lab_k in (("growth", "Growth"), ("margin", "Margin"), ("cash_flow", "Cash flow"), ("commit", "Commitments"),
                           ("users", "Customers")):
            t = fin.get(key)
            if isinstance(t, list) and t:
                kp.append({"k": lab_k, "text": t[0], "tag": t[-1] if t[-1] in ("R", "G", "E") else None})
    dec = next((x for x in lb.get("decline") or [] if x.get("lab") == lab and x.get("tier") == "frontier"), None)
    if dec and num(dec.get("pct_per_year")) is not None:
        kp.append({"k": "Frontier list-price change per year", "v": dec["pct_per_year"], "unit": "%/yr", "tag": "E",
                   "note": f"fit over {dec.get('n')} price points {dec.get('span')}"})
    R.src("lb:", [{"id": "labs", "t": "AI lab economics model (labs-v1): official pricing pages, filings, Artificial Analysis",
                   "d": as_of, "kind": "model"}] + list(used.values()))
    for k in kp:
        k["src"] = [f"lb:{x}" for x in (k.get("src") or [])] or ["lb:labs"]
    is_lab = c.arch == "ai_lab"                         # a lab owner (GOOGL, MSFT, AMZN, META, SPCX, BABA) gets a note
    note = (lb.get("verdicts") or {}).get(lab)
    if is_lab:
        R.add("L02", "labs", as_of, {"kpis": kp, "lab_verdict": note})
    else:
        R.add("L02", "labs", as_of, {"lab_note": {"lab": lab, "why": (lb.get("cover_note") or {}).get(c.sym),
                                                   "verdict": note, "kpis": kp[:4]}}, weak=True)


def m_edd(R, c):
    d, _ = c.S.pick(c.S.edd, c.sym)
    if not d or not d.get("quarters"):
        return
    q = d["quarters"][0]
    as_of = q.get("as_of") or d.get("as_of")
    m = R.src("e", q.get("sources"))
    if not m:
        return
    seg = q.get("segments") or {}
    if seg.get("rows"):
        per = (seg.get("periods") or [None])[-1]
        R.add("L01", "edd", as_of, {"segments": [{"name": r.get("name"), "rev": (r.get("vals") or [None])[-1],
                                                  "unit": seg.get("unit"), "period": per, "margin": r.get("op_margin"),
                                                  "note": r.get("note"), "src": sid(m, seg.get("src"))}
                                                 for r in seg["rows"]], "seg_note": seg.get("note")})
    kp = []
    for k in (q.get("kpis") or [])[:8]:
        vals = k.get("vals") or []
        last = vals[-1] if vals else {}
        kp.append({"k": k.get("k"), "v": last.get("v"), "unit": k.get("unit"), "period": last.get("p"),
                   "trend": [x.get("v") for x in vals] if len(vals) > 1 else None, "tag": "R", "src": sid(m, k.get("src")),
                   "note": k.get("change_note") or k.get("def")})
    if kp:
        R.add("L02", "edd", as_of, {"kpis": kp})
    notes = [{"test": f.get("id"), "r": f.get("r"), "cause": f.get("note"), "src": sid(m, f.get("src"))}
             for f in q.get("flags") or [] if f.get("r") in ("r", "a")]
    if notes:
        R.add("L04", "edd", as_of, {"notes": notes})
    # the earnings research does not say who owes whom, and words cannot tell (a power company's PPA is a sale, a chip
    # maker's supply deal a purchase): no direction unless it is recorded
    led = [{"dir": x.get("dir") if x.get("dir") in ("to", "by") else "na", "kind": "contract", "counterparty": x.get("cp"),
            "amount_usd": x.get("usd_m"),
            "value": x.get("value"), "start": x.get("start"), "end": x.get("term"), "status": x.get("status"),
            "note": x.get("what"), "src": sid(m, x.get("src"))} for x in q.get("contracts") or []]
    bk = q.get("backlog") or {}
    R.add("L07", "edd", as_of, {"ledger": led, "backlog": {k: bk.get(k) for k in ("k", "v", "unit", "prior", "within_12m",
                                                                                   "concentration", "read")} if bk else None})
    st_map = {"done": "pass", "met": "pass", "hit": "pass", "missed": "fail", "miss": "fail", "cut": "fail"}
    gates = [{"date": t.get("by"), "what": t.get("what"), "status": st_map.get(t.get("status"), "pending"),
              "evidence": t.get("progress"), "src": sid(m, t.get("src"))} for t in q.get("targets") or []]
    rec = (q.get("guidance") or {}).get("record") or []
    graded = [x for x in rec if x.get("res") in ("beat", "inline", "in_line", "miss", "met")]
    hit = sum(1 for x in graded if x.get("res") != "miss")
    cred = {"hit": hit, "graded": len(graded), "basis": "guidance vs actual (EDD)"} if graded else None
    R.add("L08", "edd", as_of, {"gates": gates, "cred": cred})
    sc = q.get("scenarios") or {}
    if sc.get("cases"):
        R.add("L10", "edd", as_of, {"dated_note": {"horizon": sc.get("horizon"), "metric": sc.get("metric"),
                                                    "unit": sc.get("unit"), "now": sc.get("now"),
                                                    "cases": [{"case": x.get("case"), "p": x.get("p"), "v": x.get("v")}
                                                              for x in sc["cases"]]}}, weak=True)
    risks = [{"risk": r.get("what"), "kind": r.get("kind"), "likelihood": LMH.get(r.get("prob")),
              "severity": LMH.get(r.get("sev")), "status": r.get("trend"), "evidence": r.get("evidence"),
              "mitigant": r.get("mitigant"), "src": sid(m, r.get("src"))} for r in q.get("risks") or []]
    R.add("L12", "edd", as_of, {"risks": risks})
    mg = [{"role": s.get("role"), "name": s.get("name")} for s in q.get("speakers") or []
          if s.get("side") == "mgmt" and "release" not in (s.get("name") or "").lower()]
    R.add("L13", "edd", as_of, {"mgmt": mg, "cred": cred})
    w = [{"date": x.get("when"), "what": x.get("what"), "why": x.get("why"), "src": "edd"}
         for x in (q.get("verdict") or {}).get("watch") or []]
    R.add("L14", "edd", as_of, {"dates": w})


def m_plab(R, c):
    p, _ = c.S.pick(c.S.plab, c.sym)
    if not p:
        return
    as_of = p.get("as_of")
    m = R.src("p", p.get("sources"))
    if not m:
        return
    ch = p.get("chain") or {}
    bn = ch.get("bottleneck") or {}
    cust = [{"name": x.get("name"), "sym": x.get("sym") or None, "share": x.get("share"), "what": x.get("what")}
            for x in ch.get("customers") or []]
    tc = max((x for x in cust if num(x.get("share"))), key=lambda x: x["share"], default=None)
    R.add("L01", "plab", as_of, {"position": ch.get("position"),
                                 "bottleneck": {k: bn.get(k) for k in ("is", "what", "switch_cost", "sole_source")} if bn else None,
                                 "customers": cust,
                                 "top_customer": {"name": tc["name"], "pct": rnd(tc["share"] * 100 if tc["share"] <= 1 else tc["share"], 0)} if tc else None,
                                 "concentration": ch.get("concentration"),
                                 "products": [[x.get("name"), x.get("role"), x.get("stage")] for x in (p.get("products") or [])[:8]]})
    plan = (p.get("mgmt") or {}).get("plan_to_profit")
    if plan:
        R.add("L02", "plab", as_of, {"plan": plan})
        R.add("L08", "plab", as_of, {"plan": plan})
    mo = p.get("moat") or {}
    race = p.get("race") or {}
    R.add("L03", "plab", as_of, {"moat": {"grade": mo.get("w"), "score": mo.get("score"), "dims": mo.get("dims"),
                                          "evidence": mo.get("evidence"), "durability_yrs": mo.get("durability_yrs")} if mo else None,
                                 "threats": mo.get("erosion"),
                                 "race": {"arena": race.get("arena"), "metric": race.get("metric"), "verdict": race.get("verdict"),
                                          "players": [{"name": x.get("name"), "sym": x.get("sym"), "stage": x.get("stage"),
                                                       "lead": x.get("lead")} for x in race.get("players") or []]} if race else None,
                                 "position": (p.get("verdict") or {}).get("position"), "gap": (p.get("verdict") or {}).get("gap")})
    R.add("L12", "plab", as_of, {"risks": [{"risk": r.get("what"), "kind": r.get("kind"), "severity": LMH.get(r.get("sev")),
                                            "src": sid(m, r.get("src"))} for r in p.get("risks") or []]})
    R.add("L13", "plab", as_of, {"mgmt": [{"role": x.get("role"), "name": x.get("name"), "since": x.get("since"),
                                           "founder": x.get("founder")} for x in p.get("leaders") or []],
                                 "credibility": (p.get("mgmt") or {}).get("credibility")})
    dates = [{"date": x.get("when"), "what": x.get("what"), "why": x.get("why"), "src": "plab"}
             for x in (p.get("verdict") or {}).get("watch") or []]
    for x in p.get("roadmap") or []:
        if x.get("status") not in ("done", "shipped", "launched") and (x.get("when") or "") >= c.today.isoformat()[:7]:
            dates.append({"date": x.get("when"), "what": x.get("what"), "src": sid(m, x.get("src")) or "plab"})
    R.add("L14", "plab", as_of, {"dates": dates})


BROKER_ATTR = re.compile(r"\b(Nomura|Morgan Stanley|Goldman Sachs|Goldman|UBS|Mizuho|BofA|Bank of America|Jefferies|"
                         r"Bernstein|Citi(?:group)?|Barclays|Evercore|KeyBanc|Needham|Wedbush|Piper Sandler|Macquarie|"
                         r"Deutsche Bank|HSBC|Oppenheimer|Raymond James|Cowen)'s\b")


def unbroker(t):
    """spec §0.6: no broker names in the dossier's research text — "Nomura's top end" -> "a broker's top end" """
    return BROKER_ATTR.sub("a broker's", t) if isinstance(t, str) else t


def m_build(R, c):
    b, _ = c.S.pick(c.S.build, c.sym)
    if not b:
        return
    as_of = b.get("as_of")
    m = R.src("b", b.get("sources"))
    tag = {"r": "R", "g": "G", "e": "E", "d": "E"}
    cases = {}
    for x in b.get("scenarios") or []:
        k = x.get("k")
        if k in ("bear", "base", "bull"):
            cases[k] = {"runrate_2027": mny((num(x.get("runrate")) or 0) * 1000) if num(x.get("runrate")) is not None else None,
                        "capex_2027": mny(num(x.get("capex")) * 1000) if num(x.get("capex")) is not None else None,
                        "drivers": [{"k": "GW online end-2027", "v": x.get("gw"), "unit": "GW"},
                                    {"k": "price", "v": x.get("price"), "unit": "$M per MW-yr"}],
                        "must_be_true": [unbroker(t) for t in x.get("what") or []]}
    if cases:
        R.add("L10", "build", as_of, {"cases": cases, "case_metric": "exit run-rate at end-2027 (Build-out model, $M)",
                                      "case_note": b.get("scenario_note"), "case_when": b.get("scenario_when")})
    today = c.today.isoformat()
    gates = [{"date": g.get("when"), "what": g.get("what"), "sev": g.get("sev"),
              "status": "pending" if (g.get("when") or "") >= today[:len(g.get("when") or "")] else "past"}
             for g in b.get("gates") or []]
    cx = b.get("capex") or {}
    fund = None
    if cx.get("need"):
        fund = {"need": [mny(num(v) * 1000) for v in cx["need"] if num(v) is not None], "note": cx.get("funding_note"),
                "items": [[f.get("k"), mny((num(f.get("lo")) or 0) * 1000), mny((num(f.get("hi")) or 0) * 1000), tag.get(f.get("b"))]
                          for f in cx.get("funding") or []]}
    R.add("L08", "build", as_of, {"gates": gates, "paths_down": [{"what": b.get("kill")}] if b.get("kill") else None,
                                  "funding": fund})
    led = []
    for bar in cx.get("bars") or []:
        lo, hi = num(bar.get("lo")), num(bar.get("hi"))
        if lo is None:
            continue
        if already_spent(bar.get("k"), c.today) or (c.ct and "commitment" in str(bar.get("k")).lower()):
            continue                                    # spent money is not a commitment; filed ones come from the filing
        led.append({"dir": "by", "kind": "capex_plan", "what": bar.get("k"), "amount_usd": mny((lo + (hi or lo)) / 2 * 1000),
                    "lo": mny(lo * 1000), "hi": mny((hi or lo) * 1000), "tag": tag.get(bar.get("b")), "note": bar.get("note"),
                    "src": sid(m, cx.get("src"))})
    for t in b.get("targets") or []:
        led.append({"dir": "by", "kind": "target", "what": t.get("label"), "end": t.get("y"), "src": sid(m, t.get("src"))})
    R.add("L07", "build", as_of, {"ledger": led})
    pr = b.get("pricing") or {}
    kp = [{"k": x.get("k"), "v": x.get("w"), "unit": "$M per MW-yr", "tag": tag.get(x.get("b")),
           "need": True if x.get("need") else None, "src": sid(m, pr.get("src"))} for x in pr.get("ladder") or []]
    R.add("L02", "build", as_of, {"kpis": kp, "pricing_note": pr.get("note")})
    R.add("L14", "build", as_of, {"dates": [{"date": g["date"], "what": g["what"], "src": "build"}
                                            for g in gates if g["status"] == "pending"]})


def m_compute(R, c):
    S = c.S
    cp, _ = S.pick(S.compute, c.sym)
    as_of = S.compute_as_of
    if cp:
        m = R.src("c", cp.get("sources"))
        kp = [{"k": "Revenue per MW-yr (delivered)", "v": cp.get("delivered_per_mw"), "unit": "$M", "tag": "E",
               "note": cp.get("delivered_basis"), "src": "c1"},
              {"k": "Cost of debt", "v": cp.get("cost_debt"), "unit": "%", "tag": "R", "src": "c1"},
              {"k": "Run-rate EBITDA margin", "v": rnd((num(cp.get("ebitda_margin_rr")) or 0) * 100, 0)
               if cp.get("ebitda_margin_rr") is not None else None, "unit": "%", "tag": "G", "src": "c1"},
              {"k": "New-deal pricing", "text": cp.get("pricing"), "tag": "R", "src": "c1"}]
        kp = [k for k in kp if k.get("v") is not None or k.get("text")]
        wf = [{"step": k, "v": mny(num(v) * 1000), "unit": "$M"} for k, v in cp.get("chain_q") or [] if num(v) is not None]
        R.add("L02", "compute", as_of, {"kpis": kp, "waterfall": wf, "waterfall_note": cp.get("chain_note")})
        R.add("L06", "compute", as_of, {"facts": {"debt": mny((num(cp.get("debt")) or 0) * 1000),
                                                  "cash": mny((num(cp.get("cash")) or 0) * 1000),
                                                  "op_leases": mny((num(cp.get("op_leases")) or 0) * 1000), "src": "c1"}})
        R.add("L07", "compute", as_of, {"backlog": {"v": cp.get("backlog"), "unit": "$B", "tag": cp.get("backlog_tag")},
                                        "customers_text": cp.get("customers")})
        R.add("L08", "compute", as_of, {"funding_note": cp.get("funding_gap"),
                                        "capex_plan": [x for x in (cp.get("capex_fy26"), cp.get("capex_fy27")) if x]})
        _ = m
    hy, _ = S.pick(S.compute_hyper, c.sym)
    if hy:
        m = R.src("h", S.compute_hyper_src)
        kp = [{"k": "Cloud revenue (quarter)", "v": mny((num(hy.get("cloud_rev_q")) or 0) * 1000), "unit": "$M", "tag": "R"},
              {"k": "Cloud growth", "v": hy.get("growth"), "unit": "%", "tag": "R"},
              {"k": "Cloud backlog", "v": mny((num(hy.get("backlog")) or 0) * 1000), "unit": "$M", "tag": "R"},
              {"k": "Capex (quarter)", "v": mny((num(hy.get("capex_q")) or 0) * 1000), "unit": "$M", "tag": "R"},
              {"k": "Capex 2026", "v": mny((num(hy.get("capex_26")) or 0) * 1000), "unit": "$M", "tag": "G"},
              {"k": "Incremental revenue per $ of capex", "v": hy.get("inc_rev_per_capex"), "unit": "×", "tag": "E"}]
        kp = [dict(k, src=list(m.values())[:1] or None) for k in kp if num(k.get("v"))]
        if m:
            R.add("L02", "compute", as_of, {"kpis": kp, "cloud_margin": hy.get("op_margin"), "stance": hy.get("stance")})


def m_backlog(R, c):
    bc = c.pick("backlog_cur")
    if not bc:
        return
    as_of = bc.get("researched") or bc.get("as_of")
    m = R.src("l", bc.get("sources"))
    if not m:
        return
    # a buyer's ledger lists its own suppliers: those rows and its guarantees and investments are owed BY it; only a
    # warrant it was given is owed to it (Meta read "$643B owed to it", most of it what Meta owes CoreWeave and Oracle)
    buyer = bc.get("side") == "buyer"
    way = "by" if buyer else "to"
    rows = [x for x in bc.get("customers") or [] if not (buyer and c.ct and "undisclosed" in str(x.get("name")).lower())]
    led = [{"dir": way, "kind": "contract", "counterparty": x.get("name"), "cpty_type": x.get("type"),
            "amount_usd": mny((num(x.get("bn")) or 0) * 1000) if num(x.get("bn")) is not None else None,
            "status": "up_to" if x.get("up_to") else "signed", "delivered": x.get("delivered"), "note": x.get("what"),
            "src": sid(m, x.get("src"))} for x in rows]
    led += [{"dir": "to" if not buyer or re.search(r"\bwarrants?\b", str(x.get("what")), re.I) else "by",
             "kind": "other", "counterparty": x.get("party"), "note": f"{x.get('kind')}: {x.get('what')}",
             "src": sid(m, x.get("src"))} for x in bc.get("support") or []]
    R.add("L07", "backlog", as_of, {"ledger": led, "total_usd": mny((num(bc.get("total_bn")) or 0) * 1000)
                                    if num(bc.get("total_bn")) is not None and not buyer else None,
                                    "measure": None if buyer else bc.get("measure_note"), "ledger_note": bc.get("notes")})
    t = bc.get("top_customer_rev_pct") or {}
    if num(t.get("pct")):
        R.add("L01", "backlog", as_of, {"top_customer": {"name": t.get("name"), "pct": rnd(num(t["pct"]) * 100, 0),
                                                         "period": t.get("period"), "src": sid(m, t.get("src"))}})


def m_debt(R, c):
    led = (c.debt or {}).get("led") or {}
    if not led.get("facilities"):
        return
    as_of = led.get("as_of")
    srcs, facs = [], []
    for f in led["facilities"]:
        ids = []
        for s in f.get("src") or []:
            srcs.append(s)
            ids.append(len(srcs))
        fx = c.S.fx_of(f.get("ccy") or "USD") or 1.0
        facs.append({"name": f.get("name"), "type": f.get("type"), "status": f.get("status"),
                     "size": mny(num(f["commit_m"]) / fx) if num(f.get("commit_m")) is not None else None,
                     "drawn": mny(num(f["drawn_m"]) / fx) if num(f.get("drawn_m")) is not None else None,
                     "rate": f.get("rate_text"), "maturity": f.get("maturity"), "recourse": f.get("recourse"),
                     "secured": f.get("secured"), "backing": f.get("backing_kind"), "ccy": f.get("ccy"),
                     "undrawn": mny(undrawn_of(f, c.S)), "src": ids})
    m = R.src("d", srcs)
    for f in facs:
        f["src"] = [m.get(i) for i in f["src"] if m.get(i)] or None
    R.add("L06", "debt", as_of, {"facilities": facs, "summary": led.get("summary"), "open": led.get("gaps"),
                                 "claims": [{"claim": x.get("claim"), "finding": x.get("finding")} for x in led.get("claims") or []]})


def m_guidance(R, c):
    g = c.guid
    if not g or g.get("none") or not g.get("items"):
        return
    as_of = g.get("asof")
    R.src("g", [{"id": 1, "t": f"{g.get('kind') or 'guidance'} {g.get('period') or ''}".strip(), "u": g.get("src"),
                 "d": as_of, "kind": g.get("kind")}])
    w = [{"metric": f"{x.get('m')} ({x.get('p')})", "threshold": x.get("t"), "lo": x.get("lo"), "hi": x.get("hi"),
          "unit": x.get("u"), "means": "company guidance — the next print tests it", "src": "g1"} for x in g["items"][:8]]
    R.add("L14", "guidance", as_of, {"watch": w, "guide_note": g.get("note")})


def m_lanes(R, c, rec_top):
    """360° research lanes (state/dossier/out/*.json): highest priority, newest as_of first. A lane written for one
    line covers the company's other lines too (TSM ↔ 2330.TW, GOOGL ↔ GOOG), like every other research module"""
    recs, line = c.S.pick(c.S.lanes, c.sym)
    if recs and line != c.sym:
        c.from_["lane"] = line
    for i, (as_of, lane, rec) in enumerate(recs or []):
        errs, _w = check_company(c.sym, rec, as_of)
        comp_errs = [e for e in errs if not re.match(rf"{re.escape(c.sym)}\.L\d\d", e)]
        if comp_errs:                                     # sources without dates, bad as_of, banned words: skip the record
            rec_top.setdefault("merge_errors", []).append(f"{lane}: record skipped — {comp_errs[0]}"[:240])
            continue
        bad_l = {e.split(":")[0].split(".")[1] for e in errs if re.match(rf"{re.escape(c.sym)}\.L\d\d", e)}
        m = R.src(f"{lane}:", rec.get("sources"))
        if i == 0 and rec.get("archetype") in ARCH:
            rec_top["arch_lane"] = rec["archetype"]
        if i == 0 and rec.get("verify"):
            rec_top.setdefault("verify", {})["items"] = [{**v, "src": sid(m, v.get("src")) or v.get("src")}
                                                         for v in rec["verify"]]
        for lid, L in (rec.get("lenses") or {}).items():
            if lid not in LIDS or not isinstance(L, dict):
                continue
            if lid in bad_l:                              # fails --check: keep the module/auto layer for this lens
                rec_top.setdefault("merge_errors", []).append(f"{lane}.{lid}: not merged — fails --check")
                continue
            hit = next((BANNED.search(t) for t in _strings(L) if BANNED.search(t)), None)
            if hit:                                       # valuation language never reaches the public files
                rec_top.setdefault("merge_errors", []).append(f"{lane}.{lid}: dropped, banned wording {hit.group(0)!r}")
                continue
            body = dict(L)
            body["read_lane"] = body.pop("read", None)
            R.add(lid, f"lane:{lane}", as_of, body, order=-(100 - i))   # newest lane first, ahead of every module


def kfmt(k):
    """a KPI value with its unit, compact"""
    v, u = k.get("v"), (k.get("unit") or "").strip()
    if isinstance(v, (int, float)):
        vv = f"{v:,.1f}".rstrip("0").rstrip(".") if abs(v) < 1000 else f"{v:,.0f}"
    else:
        vv = str(v)
    if u == "$B":
        return f"${vv}B"
    if u == "$M":
        return fm(v) if isinstance(v, (int, float)) else f"${vv}M"
    if u.startswith("$M per"):
        return f"${vv}M/{u.split('per', 1)[1].strip()}"
    if u.startswith("$ per"):
        return f"${vv} per {u.split('per', 1)[1].strip()}"
    if u in ("×", "x"):
        return f"{vv}×"
    if u in ("%", "pp"):
        return f"{vv}{'%' if u == '%' else ' pp'}"
    return f"{vv} {u}".strip()


def research_read(lid, res, c, L):
    """a ≤20-word read for a researched lens, from its fields"""
    if res.get("read_lane"):
        return res["read_lane"]
    if lid == "L01":
        tc = res.get("top_customer")
        if tc and tc.get("pct"):
            return f"Top customer {tc.get('name')} ≈ {tc['pct']:.0f}% of revenue" + \
                (f" ({tc['period']})" if tc.get("period") else "") + "; " + (L.get("read") or "")
        if res.get("position"):
            return res["position"]
    if lid == "L02" and res.get("kpis"):
        toks = {w for k in ARCH[c.arch][1] for w in re.findall(r"[a-z0-9$/-]{3,}", k.lower())} - {"per", "and", "the"}
        ks = [k for k in res["kpis"] if k.get("v") is not None]
        ks.sort(key=lambda k: -sum(1 for w in toks if w in (k.get("k") or "").lower()))
        if ks:
            return "KPIs: " + "; ".join(f"{k['k']} {kfmt(k)}" + (f" ({k['period']})" if k.get("period") else "")
                                       for k in ks[:2]) + "."
    if lid == "L03" and res.get("moat"):
        mo = res["moat"]
        ev = (mo.get("evidence") or [""])[0]
        return f"{cap1(mo.get('grade') or '')} moat ({mo.get('score')}/10): {ev}"
    if lid == "L04" and res.get("notes"):
        return (L.get("read") or "").rstrip(".") + f"; {len(res['notes'])} filing note(s) on flagged items."
    if lid == "L06" and (res.get("facts") or {}).get("net_cash_pro_forma") is not None:
        f = res["facts"]
        return f"Pro-forma net cash {fm(f['net_cash_pro_forma'])} after the IPO" + \
            (f"; {len(res['facilities'])} facilities on file" if res.get("facilities") else "") + "."
    if lid == "L06" and res.get("facilities"):
        fa = res["facilities"]
        und = sum(f.get("undrawn") or 0 for f in fa)
        return f"{len(fa)} facilities on file" + (f", {fm(und)} undrawn credit" if und else "") + "; " + (L.get("read") or "")
    if lid == "L07" and (res.get("commit") or {}).get("total"):
        cm = res["commit"]
        n = sum(1 for x in res.get("ledger") or [] if x.get("kind") == "compute_contract")
        return (f"Commitments {fm(cm['total'])} by it ({fm(cm.get('terminable'))} terminable, {fm(cm.get('next12'))} due in "
                f"12 months); {n} named compute deals.")
    if lid == "L07" and (res.get("ledger") or res.get("backlog")):
        led = res.get("ledger") or []
        to = [x for x in led if x.get("dir") == "to"]
        sig = [x for x in led if x.get("dir") == "by" and x.get("kind") not in ("capex_plan", "target")]
        plan = [x for x in led if x.get("dir") == "by" and x.get("kind") == "capex_plan"]
        st = sum(num(x.get("amount_usd")) or 0 for x in to)
        auto_rd = L.get("read") if (L.get("auto") or {}).get("t_to") or (L.get("auto") or {}).get("t_by") else ""
        if auto_rd:                                     # filed totals first: a sum of named deals is only part of them
            return auto_rd
        b = []
        if to:
            b.append(f"{len(to)} contracts owed to it" + (f" ({fm(st)})" if st else " (amounts undisclosed)"))
        if sig:
            b.append(f"{len(sig)} signed by it ({fm(sum(num(x.get('amount_usd')) or 0 for x in sig))})")
        if plan:
            b.append("capex plans " + ", ".join(f"{x.get('what')} {fm(x.get('amount_usd'))}" for x in plan[:2]))
        return cap1("; ".join(b) + ".") if b else L.get("read")
    if lid == "L08" and (res.get("gates") or res.get("funding")):
        gs = [g for g in res.get("gates") or [] if g.get("status") == "pending" and g.get("date")]
        gs.sort(key=lambda g: g["date"])
        cr = res.get("cred")
        t = f"{len(res.get('gates') or [])} gates" + (f"; next {gs[0]['date']}: {gs[0]['what']}" if gs else "")
        if cr and cr.get("graded"):
            t += f"; guidance hit {cr['hit']}/{cr['graded']}"
        return t
    if lid == "L09" and res.get("verdict"):
        return res["verdict"]
    if lid == "L10" and res.get("cases") and res.get("need_2027"):
        cs = res["cases"]
        return (f"2027 FCF: bear {fm(cs.get('bear', {}).get('fcf_2027'))} · base {fm(cs.get('base', {}).get('fcf_2027'))} · "
                f"bull {fm(cs.get('bull', {}).get('fcf_2027'))}; price needs {fm(res['need_2027']['fcf_2027'])} "
                f"({res.get('place')}).")
    if lid == "L10" and res.get("cases"):
        cs = res["cases"]
        return "End-2027 run-rate: " + " · ".join(f"{k} {fm(cs[k].get('runrate_2027') or cs[k].get('rev_2027'))}"
                                                 for k in ("bear", "base", "bull") if k in cs) + "."
    if lid == "L12" and res.get("risks"):
        rs = sorted(res["risks"], key=lambda r: -((r.get("likelihood") or 2) * (r.get("severity") or 2)))
        return f"{len(rs)} researched risks; top: {rs[0].get('risk')}"
    if lid == "L13" and res.get("mgmt"):
        mg = res["mgmt"][0]
        return f"{mg.get('name')} ({mg.get('role')}" + (f", since {mg['since']}" if mg.get("since") and "since" not in
                                                         (mg.get("role") or "") else "") + "); " \
            + (L.get("read") or "")
    if lid == "L14" and (res.get("dates") or res.get("watch")):
        ds = sorted([d for d in res.get("dates") or [] if d.get("date")], key=lambda d: str(d["date"]))
        n = len(res.get("dates") or []) + len(res.get("watch") or [])
        return (f"Next: {ds[0]['date']} {ds[0]['what']}; " if ds else "") + f"{n} dated checks and thresholds on file."
    return None


_SIG_KEYS = ("risk", "what", "metric", "k", "event", "gate", "title", "name", "label", "driver", "claim", "counterparty")
_SIG_STOP = set("the a an of to and in on for by with at as is are be its it this that from vs per or than into its"
                .split())


def _item_text(x):
    """(text, date or None) of a researched list item"""
    if isinstance(x, str):
        return x, None
    if isinstance(x, dict):
        return " ".join(str(x.get(k) or "") for k in _SIG_KEYS), x.get("date")
    if isinstance(x, (list, tuple)) and len(x) >= 2 and isinstance(x[1], str):
        # [date, text] or [product, group, stage]: read as a date, the product's name was never compared, so most of a
        # company's "growing" or "core" lines counted as repeats of the first
        return (x[1], x[0]) if re.match(r"\d{4}\b", str(x[0])) else (str(x[0]), None)
    return None, None


def _sig(x):
    """(token set, yyyy-mm or None) for near-duplicate tests on a researched list item"""
    t, d = _item_text(x)
    if t is None:
        return None, None
    toks = {w for w in re.findall(r"[a-z0-9$%.]+", t.lower()) if w not in _SIG_STOP and len(w) > 1}
    return toks, (str(d)[:7] if d else None)


def _figures_agree(x, y):
    """no figure in one item's text contradicts the other's: 9.000% and 9.750% notes are two bonds, 5 and 10 points two
    targets. Read from the whole text (a lone "5" is not a token); 9.0% and 9.000% are one figure."""
    def figs(item):
        out = set()
        for t in re.findall(r"[a-z0-9$%.]+", (_item_text(item)[0] or "").lower()):
            t = t.strip(".$%")
            if any(ch.isdigit() for ch in t):
                try:
                    out.add(f"{float(t):g}")
                except ValueError:
                    out.add(t)
        return out
    fa, fb = figs(x), figs(y)
    return fa <= fb or fb <= fa


def _repeat(x, y):
    """the same item twice (its words already match): no field that both fill in differs, sources and notes aside"""
    if not isinstance(x, dict) or not isinstance(y, dict):
        return x == y
    return all(y.get(k) in (None, "", v) for k, v in x.items() if v not in (None, "") and k not in ("src", "_m", "why"))


def dedupe_items(lst, own=None, figures=False):
    """drop repeats, keeping the FIRST (highest-priority) wording.
      * two modules describe one gate, risk or date in different words, so a near-duplicate goes: token Jaccard ≥ 0.5,
        or ≥ 0.25 in the same month. The 360° lane's curated item comes first and wins; unmatched module items stay
        (live gate results). `figures`: their figures must agree too (debt facilities)
      * inside ONE module the rows of a list are different items however alike they read ("Purchase commitments due within
        12 months" / "… due later"), so only a true repeat goes. A module that joins several of its own lists (Product
        Lab's roadmap and watch items) also repeats an event: same date, ≥ 0.4 and figures that agree. Lanes and the
        Case never do.
    Until 2026-11-30 one rule covered both cases and dropped about 1,000 real items at more than 200 companies: product
    lines, guidance lines, note series, and $1.2T of commitments in the wave-2 lanes. `own`: each item's module, for
    plain text and [date, text] items (a dict carries its own `_m`)."""
    keep, sigs = [], []
    for i, x in enumerate(lst):
        toks, d = _sig(x)
        if not toks:
            keep.append(x)
            continue
        mod = x.get("_m") if isinstance(x, dict) else own[i] if own and len(own) == len(lst) else None
        curated = str(mod or "").startswith("lane") or mod == "case"

        def same(toks2, d2, mod2, x2):
            j = len(toks & toks2) / (len(toks | toks2) or 1)
            if mod and mod == mod2:
                return j == 1 and _repeat(x, x2) or \
                    not curated and bool(d and d == d2 and j >= 0.4) and _figures_agree(x, x2)
            return (j >= 0.5 or bool(d and d == d2 and j >= 0.25)) and (not figures or _figures_agree(x, x2))
        if not any(same(*q) for q in sigs):
            keep.append(x)
            sigs.append((toks, d, mod, x))
    return keep


def _monotonic(cs, m):
    """bear ≤ base ≤ bull on metric m (a placement needs ordered cases; build-heavy FCF falls as the bull builds more)"""
    try:
        return cs["bear"][m] <= cs["base"][m] <= cs["bull"][m]
    except (KeyError, TypeError):
        return False


# Parts of one whole, or one ordered bridge, and the fields that describe that list. Rows from two modules would
# double-count or mix units (CRWV's per-$100 waterfall ran on into the compute ledger's $M one).
WHOLE_LISTS = {"segments": ("seg_note",), "seg_groups": (), "geo": ("geo_src", "geo_note"), "flow": ("flow_note",),
               "waterfall": ("waterfall_period", "waterfall_note", "waterfall_src")}


MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}


def already_spent(label, today):
    """a Build-out bar for a year that has ended ("2025 capex", "FY26 (to Jun-26)"): money spent, not a commitment"""
    s = str(label or "").lower()
    m = re.search(r"\(to ([a-z]{3})-(\d\d)\)", s)
    if m and m.group(1) in MONTHS:
        y, mo = 2000 + int(m.group(2)), MONTHS[m.group(1)]
        return dt.date(y + (mo == 12), mo % 12 + 1, 1) <= today
    m = re.match(r"(20\d\d) capex\b", s)
    return "(actual)" in s or bool(m and int(m.group(1)) < today.year)


def prune_ledger(led):
    """Where a researched ledger (360° lane or Case) has rows on a side, the older modules' contracts on that side are the
    same deals in other words: keep the researched ones only (Broadcom's backlog counted twice, 358B for 179B)."""
    own = lambda x: str(x.get("_m") or "").startswith("lane") or x.get("_m") == "case"        # noqa: E731
    mine = [x for x in led if isinstance(x, dict) and own(x)]
    sides = {x.get("dir") for x in mine} & {"to", "by"}
    plans = any(x.get("kind") == "capex_plan" for x in mine)

    def keep(x):
        if not isinstance(x, dict) or own(x):
            return True
        if x.get("_m") in ("edd", "backlog") and x.get("kind") == "contract":
            return not (x.get("dir") in sides or x.get("dir") == "na" and sides == {"to", "by"})
        return not (x.get("_m") == "build" and x.get("kind") == "capex_plan" and plans)
    return [x for x in led if keep(x)]


def same_loans(facs):
    """Where a lane lists a company's loans, the debt ledger lists some of them again in other words (Micron's $2,808M of
    notes, Amazon's $17.5B term loan). A ledger row with a researched row's amount (drawn, or the size when nothing is
    drawn) and a word in common is that loan, matched one to one; the researched row keeps the ledger's undrawn figure."""
    def key(f):
        d, z = num(f.get("drawn")), num(f.get("size"))
        return ("drawn", d) if d else ("size", z) if z else None

    def curated(f):
        return str(f.get("_m") or "").startswith("lane") or f.get("_m") == "case"
    rows = [f for f in facs if isinstance(f, dict)]
    open_, gone = [f for f in rows if curated(f) and key(f)], set()
    for f in rows:
        if curated(f) or not key(f):
            continue
        words = _sig(f)[0] or set()
        for r in open_:
            k, q = key(f), key(r)
            if k[0] == q[0] and abs(k[1] - q[1]) <= 0.005 * q[1] and words & (_sig(r)[0] or set()):
                if r.get("undrawn") is None and f.get("undrawn") is not None:
                    r["undrawn"] = f["undrawn"]
                open_ = [x for x in open_ if x is not r]
                gone.add(id(f))
                break
    return [f for f in facs if id(f) not in gone]


def combine(items):
    """one lens's research from its modules, highest priority first → (fields, module names, {list field: each item's
    module}). Lists join (the page leads with the first module's items), except a WHOLE_LISTS list: the first module's
    stands alone, with its own notes."""
    res, mods, own = {}, [], {}
    for _, mod, _as_of, r, _w in items:
        skip = {f for k, extra in WHOLE_LISTS.items() if r.get(k) and res.get(k) for f in (k, *extra)}
        for k, v in r.items():
            if k in skip:
                continue
            if isinstance(v, list):              # each item remembers its module, so the page can lead with the lane's
                v = [dict(x, _m=x.get("_m") or mod) if isinstance(x, dict) else x for x in v]
            if isinstance(v, list) and isinstance(res.get(k), list):
                res[k], own[k] = res[k] + v, own[k] + [mod] * len(v)
            elif k not in res:
                res[k] = v
                if isinstance(v, list):
                    own[k] = [mod] * len(v)
            elif k == "top_customer" and isinstance(v, dict) and v.get("period") and not res[k].get("period"):
                res[k] = v                           # a dated share beats an undated one
        mods.append(mod)
    return res, mods, own


def merge_research(c, A, rec_top):
    """overlay researched layers on the auto lenses (merge order: lane > EDD > Product Lab > Build-out > compute
    ledger > backlog ledger > debt ledger > guidance > auto); returns the company's research block"""
    R = Research(c)
    try:
        m_case(R, c, rec_top)
    except Exception as e:                               # noqa: BLE001
        rec_top.setdefault("merge_errors", []).append(f"m_case: {e!r}"[:200])
    for f in (m_labs, m_edd, m_plab, m_build, m_compute, m_backlog, m_debt, m_guidance):
        try:
            f(R, c)
        except Exception as e:                           # noqa: BLE001 — one malformed module row never sinks a company
            rec_top.setdefault("merge_errors", []).append(f"{f.__name__}: {e!r}"[:200])
    m_lanes(R, c, rec_top)
    if not R.by:
        return None
    rel = c.rel or ""
    for lid, items in R.by.items():
        items.sort(key=lambda x: x[0])
        strong = [x for x in items if not x[4]]
        res, mods, own = combine(items)
        if lid == "L07" and res.get("ledger"):
            res["ledger"] = prune_ledger(res["ledger"])
            if any(x.get("dir") == "to" and str(x.get("_m")).startswith("lane") for x in res["ledger"] if isinstance(x, dict)):
                res.pop("total_usd", None)              # the older ledger's total, replaced by the lane's rows
        if lid == "L06" and isinstance(res.get("facilities"), list):
            res["facilities"] = same_loans(res["facilities"])
        for k, v in list(res.items()):
            if k != "kpis" and isinstance(v, list) and len(v) > 1 and any(isinstance(x, (dict, str, list)) for x in v):
                res[k] = dedupe_items(v, own.get(k), figures=k == "facilities")
        if isinstance(res.get("kpis"), list):
            seen, kk = set(), []
            for k in res["kpis"]:
                key = (k.get("k") or "").strip().lower()
                if key and key not in seen:
                    seen.add(key)
                    kk.append(k)
            res["kpis"] = kk
        L = A[lid]
        L["res"] = res
        L["src"] = "+".join(dict.fromkeys(mods))
        if not strong:                                   # only dated notes: context, the status stays auto
            continue
        newest = max(x[2] for x in strong)
        L["as_of"] = newest
        nd = d_iso(newest)
        stale = (rel and newest < rel) or (nd and (c.today - nd).days > STALE_DAYS)
        L["st"] = "r" if stale else "R"
        if L.get("why"):
            L["auto_why"] = L.pop("why")
        rd = research_read(lid, res, c, L)
        if rd:
            L["read_auto"] = L.get("read")
            L["read"] = words(rd)
        if lid == "L10" and res.get("cases") and not res.get("place"):
            need = (A["L09"].get("auto") or {}).get("need")
            cs = res["cases"]
            pref = res.get("place_by") or res.get("case_metric")
            order = ([pref] if pref in ("fcf_2027", "rev_2027") else []) + \
                [m for m in ("fcf_2027", "rev_2027") if m != pref]
            on = next((m for m in order if need and need.get(m) is not None
                       and all(cs.get(k, {}).get(m) is not None for k in cs) and _monotonic(cs, m)), None)
            if on:
                lab, k = place(need[on], {kk: vv.get(on) for kk, vv in cs.items()})
                res["needs_case"], res["place"], res["place_on"] = k, lab, on
            else:
                res["place_na"] = ("cases are an exit run-rate of the build-out, not total revenue — not placed against "
                                   "the price's requirement" if any("runrate_2027" in v for v in cs.values())
                                   else "no reverse DCF to place (see L09)")
    return {"sources": R.sources, "modules": R.mods}


# ═════════════════════════════════════════ build all ═════════════════════════════════════════════════════════════════
def build(nb=NB, only=None, log=print):
    t0 = time.time()
    S = Inputs(log=log)
    t1 = time.time()
    syms = only or S.universe
    buckets = defaultdict(dict)
    co = {}
    cov = {k: Counter() for k in LIDS}
    errors = []
    for sym in syms:
        try:
            rec = build_company(sym, S)
        except Exception as e:                           # noqa: BLE001 — one bad row never sinks the build
            errors.append((sym, repr(e)))
            continue
        b = bucket_of(sym, nb)
        buckets[b][sym] = rec
        st = rec["status"]
        n = Counter(ch.upper() for ch in st)
        co[sym] = [rec["arch"], st, n["R"], n["A"], n["P"], n["N"], 1 if rec["due"] else 0]
        for k, ch in zip(LIDS, st):
            cov[k][ch.upper()] += 1
            if ch == "r":
                cov[k]["Rs"] += 1
    t2 = time.time()
    if only:
        return buckets, co, errors, S
    OUT.mkdir(parents=True, exist_ok=True)
    sizes = []
    for i in range(nb):
        b = f"b{i:02x}"
        sizes.append(atomic_write(OUT / f"{b}.json", {"v": VERSION, "b": b, "as_of": S.as_of, "co": buckets.get(b, {})}))
    for p in OUT.glob("b*.json"):                        # a bucket count change leaves no orphans
        if not re.fullmatch(r"b[0-9a-f]{2}\.json", p.name) or int(p.stem[1:], 16) >= nb:
            p.unlink()
    queue = research_queue(co, S)
    index = {"v": VERSION, "as_of": S.as_of, "built": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "case_date": CASE_END.isoformat(), "nb": nb, "scheme": "bucket = 'b%02x' % (fnv1a32(SYM) & (nb-1))",
             "units": {"money": "USD millions", "pct": "percent", "x": "times"},
             "status_codes": {"R": "researched", "r": "researched, stale (older than the last report or 120 days)",
                              "A": "auto metrics complete", "P": "partial", "N": "none"},
             "lenses": [{"id": a, "label": b, "group": g, "group_label": GROUPS[g], "q": q, "todo": TODO[a]}
                        for a, b, g, q in LENSES],
             "na_txt": {v: k for k, v in NA_TXT.items()},
             "notes": NOTES,
             "archetypes": {k: {"label": v[0], "kpis": v[1], "drivers": v[2], "look_for": v[3]} for k, v in ARCH.items()},
             "coverage": {k: {x: cov[k].get(x, 0) for x in ("R", "A", "P", "N", "Rs")} for k in LIDS},
             "n": len(co), "co": co, "queue": queue,
             "inputs": {"rotation": S.as_of, "valuation": S.val_as_of, "gaps": S.gaps_as_of, "backlog": S.backlog_as_of,
                        "debt": S.debt_as_of, "bonds": S.bd_as_of, "options": S.opt_as_of, "profiles": S.prof_as_of,
                        "compute": S.compute_as_of, "lanes": sorted({l for v in S.lanes.values() for _, l, _ in v})}}
    isz = atomic_write(OUT / "index.json", index)
    meta = {k: index[k] for k in ("v", "as_of", "built", "case_date", "nb", "scheme", "units", "status_codes", "lenses",
                                  "archetypes", "na_txt", "notes", "inputs")}
    atomic_write(OUT / "meta.json", meta)            # what the company page needs without the 0.9 MB index
    t3 = time.time()
    log(f"build_dossier: {len(co):,} companies · {nb} buckets · {sum(sizes) / 1e6:.1f} MB buckets "
        f"(max {max(sizes) / 1e3:.0f} KB) + index {isz / 1e3:.0f} KB · load {t1 - t0:.1f}s build {t2 - t1:.1f}s "
        f"write {t3 - t2:.1f}s · errors {len(errors)}")
    if S.cv_mismatch:
        log(f"WARN universe differs from cv/index.json by {S.cv_mismatch} symbols (packs not rebuilt since rotation)")
    for e in errors[:10]:
        log(f"  ERROR {e[0]}: {e[1]}")
    return index, errors


def research_queue(co, S, n=200):
    """ranked 'research next': researched modules missing on the largest companies (public: by market cap only)"""
    rows = []
    for sym, (arch, st, nR, nA, nP, nN, due) in co.items():
        if (S.ls.get(sym) or [None])[0] or sym in S.dups:     # stopped lines and second listings: research the primary
            continue
        mc = num((S.rot.get(sym) or {}).get("mcap")) or 0
        if mc <= 0:
            continue
        missing = 14 - nR
        rows.append((-(1 if due else 0), -mc, sym, missing, due))
    rows.sort()
    return [[s, m, d] for _, _, s, m, d in rows[:n]]


# ═════════════════════════════════════════ CLI: show / due / plan / check ════════════════════════════════════════════
def read_company(sym):
    p = OUT / f"{bucket_of(sym, (load(OUT / 'index.json', {}) or {}).get('nb', NB))}.json"
    return ((load(p, {}) or {}).get("co") or {}).get(sym)


def show(sym):
    rec = read_company(sym)
    if not rec:
        print(f"{sym}: not in the dossier (run build_dossier.py first, or check the symbol)")
        return 1
    st = rec["status"]
    n = Counter(ch.upper() for ch in st)
    print(f"{sym} · {rec['name']} · {rec.get('mkt')} · archetype {rec['arch']} ({rec.get('arch_how')}) · {rec.get('per')}")
    print(f"status {st}  R{n['R']} A{n['A']} P{n['P']} N{n['N']}{'  DUE' if rec.get('due') else ''}")
    print(f"verdict: {rec['verdict']}")
    for k, lab, g, _ in LENSES:
        L = rec["lenses"][k]
        line = f"  {k} {lab:<15} {L['st']} {L.get('read') or ''}"
        print(line)
        if L.get("why"):
            print(f"      why: {L['why']}")
    return 0


def due(n=40, use_watchlist=True):
    """stale researched lenses first, then the largest names with the most lenses still unresearched (the owner's
    watchlist names first — terminal only, never written to a public file)"""
    idx = load(OUT / "index.json", {}) or {}
    co = idx.get("co") or {}
    rot = {r["symbol"]: r for r in (load(WEB / "rotation.json", {}) or {}).get("rows", [])}
    dups = set(((load(WEB / "dup_lines.json", {}) or {}).get("symbols") or {}).keys())
    wl = watchlist_syms() if use_watchlist else set()
    rows = []
    for sym, (arch, st, nR, nA, nP, nN, d) in co.items():
        if sym in dups:
            continue
        mc = num((rot.get(sym) or {}).get("mcap")) or 0
        stale = [LIDS[i] for i, ch in enumerate(st) if ch == "r"]
        rows.append((-len(stale), -(1 if sym in wl else 0), -mc, sym, st, 14 - nR - len(stale), stale, arch))
    rows.sort()
    print(f"due · {sum(1 for r in rows if r[0])} companies with stale research · ranked: stale, watchlist (*), market cap")
    print(f"{'sym':<11}{'arch':<18}{'status':<16}{'stale':<16}{'to research':>12}{'mcap $B':>9}")
    for nst, w, mc, sym, st, miss, stale, arch in rows[:n]:
        print(f"{sym:<11}{arch:<18}{st:<16}{','.join(stale) or '-':<16}{miss:>12}{-mc / 1e9:>9.0f} {'*' if w else ''}")
    return 0


def watchlist_syms():
    """owner watchlist names (localhost only — used to rank the CLI queue, never written to public files)"""
    out = set()
    for p in glob.glob(str(ROOT.parent / "watchlist" / "*.txt")):
        try:
            for tok in re.split(r"[,\s]+", Path(p).read_text(encoding="utf-8", errors="ignore")):
                tok = tok.strip().split(":")[-1]
                if tok and not tok.startswith("#"):
                    out.add(tok)
        except OSError:
            pass
    return out


# the researched fields a 360° lane writes per lens (spec §1 + §4); `plan` hands these to researchers, `--check` holds them
LANE_FIELDS = {
    "L01": "segments[{name, rev, rev_pct, growth, margin, period, src}], pricing, recurring_pct, "
           "top_customer_pct, top_customer, geo[{region, pct}]",
    "L02": "kpis[{k, v, unit, period, trend[], tag R|G|E, src, note}] (archetype KPIs), waterfall[{step, v, unit}], payback_yrs",
    "L03": "share[{product, pct, rivals[{name, pct}], src}], moat{grade none|narrow|wide, evidence[]}, threats[]",
    "L04": "notes[{test, cause, mgmt_says, fixable, src}] — one per red test",
    "L05": "capex_split{maint, growth, src}, capitalised[], oneoffs[]",
    "L06": "facilities[{name, size, drawn, rate, maturity, recourse, backing, src}], off_bs[{kind, amount, note, src}], covenants[]",
    "L07": "ledger[{dir by|to, kind capex_plan|purchase|compute_contract|offtake|lease|target|buyback|ma|other, "
           "counterparty, amount_usd, ccy, start, end, status, cpty_credit, src}], mismatch[]",
    "L08": "gates[{date, what, threshold, status pass|fail|pending, evidence, src}] (≥2), paths_up[{what, metric}], "
           "paths_down[{what, metric}] (2-3 each)",
    "L09": "note (optional: why the delivered base misleads)",
    "L10": "cases{bear|base|bull: {rev_2027, ebit_margin_2027, fcf_2027, drivers[{k, v, unit}], must_be_true[]}}, "
           "swing[{driver, delta, fcf_impact}] — end-2027 only",
    "L11": "notes[] (ownership shifts, insider programmes, index events)",
    "L12": "risks[{risk, kind, likelihood 1-3, severity 1-3, early_metric, status, src}] (≥5)",
    "L13": "mgmt[{role, name, since}], pay_tied_to[], insider{own_pct, net_12m}, flags[]",
    "L14": "watch[{metric, threshold, means}] (≥3), dates[{date, what}]",
}


def plan(syms, lane):
    """lane input: the auto layer + the research already merged, per lens, so researchers only fill the gaps"""
    buckets, co, errors, S = build(only=syms, log=lambda *_: None)
    comp, missing = {}, [x for x in syms if not any(x in b for b in buckets.values())]
    for b in buckets.values():
        for sym, rec in b.items():
            lz = {}
            for k in LIDS:
                L = rec["lenses"][k]
                todo = list(TODO[k])
                if k == "L02":
                    todo = [f"archetype KPI: {x}" for x in ARCH[rec["arch"]][1]] + todo[1:]
                lz[k] = {"st": L["st"], "read": L.get("read"), "why": L.get("why") or L.get("auto_why"),
                         "auto": L.get("auto"), "research_on_file": L.get("res"), "research_src": L.get("src"),
                         "research_as_of": L.get("as_of"), "fill": todo if L["st"] != "R" else
                         [t for t in todo if t] + ["(R on file — refresh only if stale or wrong)"],
                         "fields": LANE_FIELDS[k]}
            comp[sym] = {"name": rec["name"], "market": rec.get("mkt"), "archetype": rec["arch"],
                         "arch_kpis": ARCH[rec["arch"]][1], "arch_drivers": ARCH[rec["arch"]][2],
                         "arch_look_for": ARCH[rec["arch"]][3], "status": rec["status"], "last_report": rec.get("rel"),
                         "verdict": rec.get("verdict"), "lenses": lz,
                         "sources_on_file": (rec.get("research") or {}).get("sources")}
    out = {"lane": lane, "made": dt.date.today().isoformat(), "case_date": CASE_END.isoformat(),
           "contract": "DOSSIER_SPEC.md §4: write state/dossier/out/<lane>.json as "
                       "{lane, as_of, companies: {SYM: {as_of, archetype, lenses: {Lxx: {read (≤20 words), <fields>}}, "
                       "verify: [{claim, verdict confirmed|corrected|unverified, src}], sources: [{id, title, url, date, kind}]}}}. "
                       "Every researched number carries src (a sources id), a period/date and a tag R reported · "
                       "G guided · E our estimate (arithmetic in note). Amounts USD (amount_usd). Cases at end-2027. "
                       "No fair value, price target, upside, undervalued/overvalued, consensus aggregates, broker names, "
                       "holdings or local paths. Validate: python3 pipeline/build_dossier.py --check",
           "units": NOTES["money"], "companies": comp}
    p = LANE_IN / f"{lane}.json"
    LANE_IN.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    print(f"plan: {len(comp)} companies -> {p.relative_to(ROOT)}" + (f" · not in the universe: {', '.join(missing)}"
                                                                         if missing else "")
          + (f" ({len(errors)} errors)" if errors else ""))
    return 0 if comp else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", nargs="?", default="build", choices=["build", "show", "due", "plan"])
    ap.add_argument("sym", nargs="?")
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--syms")
    ap.add_argument("--lane")
    ap.add_argument("--nb", type=int, default=NB)
    ap.add_argument("--check", nargs="*", default=None, help="validate lane output files (default: state/dossier/out/*.json)")
    a = ap.parse_args(argv)
    if a.check is not None:
        return check(a.check or sorted(glob.glob(str(LANE_OUT / "*.json"))))
    if a.cmd == "show":
        return show(a.sym or (a.syms or "").split(",")[0])
    if a.cmd == "due":
        return due(a.n)
    if a.cmd == "plan":
        if not a.syms or not a.lane:
            ap.error("plan needs --syms A,B,C and --lane ID")
        return plan([s.strip() for s in a.syms.split(",") if s.strip()], a.lane)
    _, errors = build(nb=a.nb)
    return 1 if errors and len(errors) > 50 else 0


ISO = re.compile(r"^\d{4}-\d{2}(-\d{2})?$")
NO_SRC_KEYS = {"likelihood", "severity", "rev_pct", "pct", "score", "trend", "since", "v_prior",
               "hit", "graded", "total"}   # ordinal / derived / counts


def _strings(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for k, v in o.items():
            yield str(k)
            yield from _strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from _strings(v)


_UNIT_SFX = re.compile(r"_(pct|yrs|usd|x|m|b|bn|mn)$")


def _field_prov(o, k):
    """per-field provenance on a dict: `<k>_src` / `<k>_note`, also keyed by the field's stem
    (top_customer_pct → top_customer_src, payback_yrs → payback_note) → 'src' | 'note' | None"""
    for base in (k, _UNIT_SFX.sub("", k)):
        if o.get(base + "_src") is not None:
            return "src"
        if o.get(base + "_note"):
            return "note"
    return None


def _numbers_need_src(o, src_ids, path, errs, inherited=None):
    """every dict holding a researched number needs provenance: its own `src` (or a per-field `<k>_src`) resolving to
    a source id, an ancestor's, or — for our own estimates — tag E with the arithmetic in `note` (or `<k>_note`).
    An array under key k inherits its parent's `<k>_src` / `<k>_note` (e.g. L02 waterfall + waterfall_note); an E item
    inside it may lean on that note for its arithmetic. `inherited` is None | 'src' | 'note'."""
    if isinstance(o, dict):
        def resolves(v, where):
            ids = v if isinstance(v, list) else [v]
            bad = [str(i) for i in ids if str(i) not in src_ids]
            if bad:
                errs.append(f"{where}: src {', '.join(bad)} not in sources")
        prov = inherited
        if o.get("src") is not None:
            resolves(o.get("src"), path)
            prov = prov or "src"
        if o.get("tag") == "E" and o.get("note"):
            prov = "note"                     # our estimate: the arithmetic in `note` is its provenance
        for k, v in o.items():
            if k.endswith("_src") and v is not None:
                resolves(v, f"{path}.{k}")
        nums = [k for k, v in o.items() if isinstance(v, (int, float)) and not isinstance(v, bool) and k not in NO_SRC_KEYS]
        bare = [k for k in nums if not prov and not _field_prov(o, k)]
        if bare:
            errs.append(f"{path}: number(s) {', '.join(bare[:4])} without src")
        if o.get("tag") is not None and o.get("tag") not in ("R", "G", "E"):
            errs.append(f"{path}: tag {o.get('tag')!r} not R|G|E")
        if (o.get("tag") == "E" and nums and not o.get("note") and prov != "note"
                and not all(_field_prov(o, k) == "note" for k in nums)):
            errs.append(f"{path}: E (our estimate) needs the arithmetic in note")
        for k, v in o.items():
            if k != "src" and not k.endswith("_src"):
                _numbers_need_src(v, src_ids, f"{path}.{k}", errs, _field_prov(o, k) or prov)
    elif isinstance(o, list):
        for i, v in enumerate(o):
            _numbers_need_src(v, src_ids, f"{path}[{i}]", errs, inherited)


def check_company(sym, rec, lane_as_of=None):
    """(errors, warnings) for one company record of a 360° lane file (DOSSIER_SPEC.md §4)"""
    errs, warn = [], []
    if not isinstance(rec, dict):
        return [f"{sym}: record is not an object"], warn
    a = rec.get("as_of") or lane_as_of
    if not a or not ISO.match(str(a)):
        errs.append(f"{sym}: as_of missing or not ISO")
    if rec.get("archetype") and rec["archetype"] not in ARCH:
        errs.append(f"{sym}: archetype {rec['archetype']!r} not in the library")
    srcs = rec.get("sources") or []
    ids = set()
    for i, sx in enumerate(srcs):
        if not isinstance(sx, dict) or not sx.get("id"):
            errs.append(f"{sym}: sources[{i}] needs an id")
            continue
        ids.add(str(sx["id"]))
        if not (sx.get("url") or sx.get("u")):
            warn.append(f"{sym}: source {sx['id']} has no url")
        if not (sx.get("date") or sx.get("d")):
            errs.append(f"{sym}: source {sx['id']} has no date")
    lz = rec.get("lenses") or {}
    if not isinstance(lz, dict) or not lz:
        errs.append(f"{sym}: no lenses")
        lz = {}
    for lid, L in lz.items():
        p = f"{sym}.{lid}"
        if lid not in LIDS:
            errs.append(f"{p}: unknown lens id")
            continue
        if not isinstance(L, dict):
            errs.append(f"{p}: lens is not an object")
            continue
        rd = L.get("read")
        if not rd:
            errs.append(f"{p}: read missing")
        elif len(rd.split()) > 20:
            errs.append(f"{p}: read is {len(rd.split())} words (max 20)")
        _numbers_need_src({k: v for k, v in L.items() if k != "read"}, ids, p, errs)
        if lid == "L10":
            cs = L.get("cases") or {}
            for k, v in cs.items():
                if k not in ("bear", "base", "bull"):
                    errs.append(f"{p}: case {k!r} (bear|base|bull only)")
                for f in (v or {}):
                    m = re.search(r"_(20\d\d)$", f)
                    if m and m.group(1) != "2027":
                        errs.append(f"{p}.{k}.{f}: case date must be end-2027")
            if cs and not all(any(f.endswith("_2027") for f in (cs.get(k) or {})) for k in cs):
                errs.append(f"{p}: every case needs *_2027 values (rev_2027 / fcf_2027)")
            if L.get("case_date") and L["case_date"] != CASE_END.isoformat():
                errs.append(f"{p}: case_date must be {CASE_END.isoformat()}")
        if lid == "L12":
            for i, r in enumerate(L.get("risks") or []):
                for k in ("likelihood", "severity"):
                    if r.get(k) is not None and r[k] not in (1, 2, 3):
                        errs.append(f"{p}.risks[{i}]: {k} must be 1-3")
            if 0 < len(L.get("risks") or []) < 5:
                warn.append(f"{p}: {len(L['risks'])} risks (done-test wants ≥5)")
        if lid == "L07":
            for i, x in enumerate(L.get("ledger") or []):
                if x.get("dir") not in ("by", "to"):
                    errs.append(f"{p}.ledger[{i}]: dir must be by|to")
    for t in _strings({k: v for k, v in rec.items() if k != "sources"}):
        m = BANNED.search(t)
        if m:
            errs.append(f"{sym}: banned valuation wording {m.group(0)!r} in {t[:60]!r}")
    for i, v in enumerate(rec.get("verify") or []):
        if v.get("verdict") not in ("confirmed", "corrected", "unverified"):
            errs.append(f"{sym}: verify[{i}] verdict must be confirmed|corrected|unverified")
    if re.search(r"/Users/|\\Users\\|file://", json.dumps(rec)):
        errs.append(f"{sym}: local path in the record")
    return errs, warn


def check(files):
    """validate 360° lane output files; exit 1 on any error"""
    if not files:
        print(f"check: no lane files in {LANE_OUT.relative_to(ROOT)}/")
        return 0
    bad = 0
    for f in files:
        d = load(f)
        if not isinstance(d, dict):
            print(f"FAIL {f}: not JSON")
            bad += 1
            continue
        errs, warn = [], []
        if not d.get("lane"):
            errs.append("lane id missing")
        if not d.get("as_of") or not ISO.match(str(d.get("as_of"))):
            errs.append("as_of missing or not ISO")
        for sym, rec in (d.get("companies") or {}).items():
            e, w = check_company(sym, rec, d.get("as_of"))
            errs += e
            warn += w
        if not d.get("companies"):
            errs.append("no companies")
        name = Path(f).name
        print(f"{'FAIL' if errs else 'OK  '} {name}: {len(d.get('companies') or {})} companies · {len(errs)} errors · "
              f"{len(warn)} warnings")
        for e in errs[:40]:
            print(f"   ERROR {e}")
        for w in warn[:20]:
            print(f"   warn  {w}")
        bad += bool(errs)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
