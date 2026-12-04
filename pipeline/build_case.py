#!/usr/bin/env python3
"""build_case.py — Competitor Analysis ▸ Case sub-tab data (2026-11-30, brief state/briefs/case-tab.md).

For each case file state/case/<SYM>.json (schema `case-v1`, written by the research model, e.g. the AI-lab economics
model for ANT) this writes web/data/case/<SYM>.json — the case file, validated, plus a `live` block recomputed at
today's TradingView close from web/data/rotation.json — and web/data/case/index.json {as_of, covered, price_asof}.
web/company_case.js draws the tab from these files; symbols missing from `covered` hide the tab button.

The `live` block, at the close (the same math as the research model's fd_shares / implied / reads; the browser ports
it to re-run the assumption chips, and tests/company_case_render.test.js checks both agree on the whole choice grid):
  fd_shares        legal shares + options by the treasury method at the close (strike / close of each option is
                   bought back) + RSUs + convertible-note shares + other obligations (price.fd_parts)
  ev               shares x close - pro-forma net cash (fully diluted or legal shares, the `shares` choice)
  fcf2030          ev grown at the required return to the end of the target year, divided by the exit multiple:
                   the free cash that year must earn if nothing is paid out before (a reverse read, not a valuation)
  rev2030          fcf2030 / the chosen free-cash margin;  cagr = (rev2030 / run-rate) ^ (1 / years) - 1
  reads            per scenario: gap = fcf2030 / the scenario's free cash that year - 1, rounded to a whole percent;
                   <= 0 Undemanding, <= +35% Fair, above Demanding; a scenario with no free cash that year is Demanding
  verdict          one computed sentence (price, what it needs, what the base case delivers, what a stall burns)
Rounding is half-up (floor(x + 0.5)) everywhere so the browser's Math.round prints the same figures.

2026-11-30 (house rule: company-page cases share ONE date, end-2027; the 360° tab reads it): a Year choice. The built file
gains `implied.choices.year` (the case file's own list, else end-2027 + the model's default year, each only if the scenarios
run to it) and `live.case_date` {year, fcf, rev, cagr, t, reads, verdict} = the default assumptions at end-2027. implied()
takes the year; the verdict's stall clause sums the bear rows through the chosen year (= cum_fcf_27_30 at 2030) and, when
every case reads Demanding before the last scenario year, says so plainly. --grid iterates the year too. Field contract:
other pipelines read web/data/case/<SYM>.json by field name, so case-v1 fields are only ever ADDED here, never renamed or
removed (a change to one must be noted in this docstring).

Rules: no fair values, price targets, upside or consensus anywhere (validate() rejects the words); claims whose
`filing` is a broker / third-party estimate have their figures masked, and `claims.doc` (where the checked write-up
came from) is not published. A malformed case file fails the run loudly (exit 1) and nothing is written, so the last
good files stay. A symbol with no close in rotation.json keeps its last good built file; with none on disk it is built
at the case file's reference price (live.src = "ref"). Stdlib only, well under a second.

Usage:
  python3 pipeline/build_case.py                 # build web/data/case/
  python3 pipeline/build_case.py --check         # validate + build in memory, print the reads, write nothing
  python3 pipeline/build_case.py --grid FILE     # the implied/reads/verdict over every assumption choice for a BUILT
                                                 # file, as JSON on stdout (the browser-math test compares against it)
"""
from __future__ import annotations

import argparse
import datetime as dt
import itertools
import json
import math
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CASE_DIR = ROOT / "state" / "case"
ROTATION = ROOT / "web" / "data" / "rotation.json"
OUT_DIR = ROOT / "web" / "data" / "case"

SCHEMA = "case-v1"
FAIR_HI = 35                      # gap above +35% = Demanding; <= 0 Undemanding; between Fair (= model_case.py)
STALL = 1.25                      # a bear case whose run-rate ends below 1.25x today's is "a stall" in the verdict
CASE_YEAR = 2027                  # house rule (2026-11-30): company-page cases share ONE date, end-2027 (Year chip + live.case_date)
TAGS = {"R", "E"}
SHARES = ("fd", "legal")
SYM_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,11}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MONTH_RE = re.compile(r"^\d{4}(-\d{2}){0,2}$")
# valuation language the site never prints (accounting "fair value" of notes is allowed: it is a balance-sheet term)
BANNED = re.compile(r"price target|target price|\bupside\b|consensus|fair value (?:estimate|per share|of the stock)|intrinsic value",
                    re.I)
BROKER = re.compile(r"broker|third-party estimate", re.I)
MONEY = re.compile(r"\$\s?\d[\d,]*(?:\.\d+)?\s?(?:[BMKT]\b|bn\b|tn\b)?")


class CaseError(ValueError):
    pass


# ---------------------------------------------------------------------------------------------------- small helpers
def _fin(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def rnd(x: float, n: int = 0) -> float:
    """Half-up rounding, the browser's Math.round(x * 10^n) / 10^n (Python's round() is banker's)."""
    f = 10 ** n
    return math.floor(x * f + 0.5) / f


def r1(x, n=1):
    return None if x is None else rnd(x, n)


def money0(v: float) -> str:
    """$85B · $1.4T · −$164B (whole billions; trillions to one decimal)."""
    s = "−" if v < 0 else ""
    a = abs(v)
    if a >= 1000:
        return f"{s}${rnd(a / 1000, 1):.1f}T"
    return f"{s}${int(rnd(a)):d}B"


def pct0(v: float, signed: bool = False) -> str:
    k = int(rnd(v))
    if signed:
        return ("+" if k > 0 else "−" if k < 0 else "") + f"{abs(k)}%"
    return ("−" if k < 0 else "") + f"{abs(k)}%"


# ---------------------------------------------------------------------------------------------------- validation
def _strings(o, path=""):
    if isinstance(o, str):
        yield path, o
    elif isinstance(o, dict):
        for k, v in o.items():
            yield from _strings(v, f"{path}.{k}" if path else str(k))
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from _strings(v, f"{path}[{i}]")


def validate(doc, name: str = "case") -> list:
    """Every problem with a case file, as text (an empty list = good). Required: schema, s, name, as_of, price,
    scenarios, implied. Optional blocks are checked when present."""
    E = []
    err = E.append
    if not isinstance(doc, dict):
        return [f"{name}: not a JSON object"]
    if doc.get("schema") != SCHEMA:
        err(f"{name}: schema is {doc.get('schema')!r}, want {SCHEMA!r}")
    s = doc.get("s")
    if not isinstance(s, str) or not SYM_RE.match(s):
        err(f"{name}: s (symbol) missing or malformed: {s!r}")
    if not isinstance(doc.get("name"), str) or not doc.get("name"):
        err(f"{name}: name missing")
    if not isinstance(doc.get("as_of"), str) or not DATE_RE.match(doc.get("as_of") or ""):
        err(f"{name}: as_of must be YYYY-MM-DD")

    P = doc.get("price")
    if not isinstance(P, dict):
        err(f"{name}: price block missing")
    else:
        for k in ("ref_price", "shares_legal"):
            if not _fin(P.get(k)) or P.get(k) <= 0:
                err(f"{name}: price.{k} must be a positive number")
        if not _fin(P.get("net_cash")):
            err(f"{name}: price.net_cash must be a number")
        if not isinstance(P.get("ref_date"), str) or not DATE_RE.match(P.get("ref_date") or ""):
            err(f"{name}: price.ref_date must be YYYY-MM-DD")
        parts = P.get("fd_parts")
        if not isinstance(parts, list) or not parts:
            err(f"{name}: price.fd_parts must be a non-empty list")
        else:
            for i, x in enumerate(parts):
                if not isinstance(x, dict) or not isinstance(x.get("k"), str) or not _fin(x.get("v")) or x["v"] < 0:
                    err(f"{name}: price.fd_parts[{i}] needs k and a non-negative v")
                    continue
                if x.get("tsm") and (not _fin(x.get("strike")) or x["strike"] < 0):
                    err(f"{name}: price.fd_parts[{i}] is treasury-method and needs a strike")
                if x.get("tag") is not None and x.get("tag") not in TAGS:
                    err(f"{name}: price.fd_parts[{i}].tag {x.get('tag')!r} not R/E")

    SC = doc.get("scenarios")
    years = []
    if not isinstance(SC, dict):
        err(f"{name}: scenarios block missing")
    else:
        years = SC.get("years")
        if not isinstance(years, list) or not years or not all(isinstance(y, int) for y in years) or years != sorted(set(years)):
            err(f"{name}: scenarios.years must be ascending whole years")
            years = []
        if not _fin(SC.get("rr0")) or SC.get("rr0") <= 0:
            err(f"{name}: scenarios.rr0 (today's run-rate) must be positive")
        if not isinstance(SC.get("rr0_date"), str) or not DATE_RE.match(SC.get("rr0_date") or ""):
            err(f"{name}: scenarios.rr0_date must be YYYY-MM-DD")
        cases = SC.get("cases")
        if not isinstance(cases, list) or not cases:
            err(f"{name}: scenarios.cases must be a non-empty list")
        else:
            ids = [c.get("id") for c in cases if isinstance(c, dict)]
            if len(ids) != len(cases) or len(set(ids)) != len(ids) or not all(isinstance(i, str) and i for i in ids):
                err(f"{name}: every scenario needs a unique id")
            if "base" not in ids:
                err(f"{name}: scenarios need a 'base' case (the verdict reads it)")
            for c in cases:
                if not isinstance(c, dict):
                    continue
                cid = c.get("id")
                if not isinstance(c.get("label"), str):
                    err(f"{name}: scenario {cid} needs a label")
                rows = c.get("years")
                if not isinstance(rows, list) or [r.get("y") for r in rows if isinstance(r, dict)] != years:
                    err(f"{name}: scenario {cid} years must match scenarios.years")
                    continue
                for r in rows:
                    for k in ("rev", "fcf"):
                        if not _fin(r.get(k)):
                            err(f"{name}: scenario {cid} {r.get('y')} {k} must be a number")
                for k in ("cum_fcf_27_30", "cash_end_2030", "rr_dec30"):
                    if c.get(k) is not None and not _fin(c.get(k)):
                        err(f"{name}: scenario {cid} {k} must be a number")

    IM = doc.get("implied")
    if not isinstance(IM, dict):
        err(f"{name}: implied block missing")
    else:
        dfl, ch = IM.get("defaults"), IM.get("choices")
        if not isinstance(dfl, dict) or not isinstance(ch, dict):
            err(f"{name}: implied.defaults and implied.choices are required")
        else:
            for k in ("r", "exit_mult", "fcf_margin"):
                lst = ch.get(k)
                if not isinstance(lst, list) or not lst or not all(_fin(v) and v > 0 for v in lst):
                    err(f"{name}: implied.choices.{k} must be a list of positive numbers")
                elif not _fin(dfl.get(k)) or not any(abs(dfl[k] - v) < 1e-9 for v in lst):
                    err(f"{name}: implied.defaults.{k} must be one of the choices")
            sh = ch.get("shares")
            if not isinstance(sh, list) or not sh or any(v not in SHARES for v in sh) or dfl.get("shares") not in sh:
                err(f"{name}: implied shares choices must be fd/legal with the default among them")
            if not isinstance(dfl.get("year"), int) or (years and dfl.get("year") not in years):
                err(f"{name}: implied.defaults.year must be one of the scenario years")
            yc = ch.get("year")
            if yc is not None and (not isinstance(yc, list) or not yc or not all(isinstance(y, int) and not isinstance(y, bool) for y in yc)
                                   or (years and any(y not in years for y in yc)) or dfl.get("year") not in yc):
                err(f"{name}: implied.choices.year must be scenario years with the default among them")

    src_ids = set()
    if doc.get("sources") is not None:
        if not isinstance(doc["sources"], list):
            err(f"{name}: sources must be a list")
        else:
            for i, x in enumerate(doc["sources"]):
                if not isinstance(x, dict) or not isinstance(x.get("id"), int) or not isinstance(x.get("t"), str):
                    err(f"{name}: sources[{i}] needs an id and a title")
                    continue
                if x["id"] in src_ids:
                    err(f"{name}: sources id {x['id']} repeats")
                src_ids.add(x["id"])
                if not isinstance(x.get("u"), str) or not x["u"].startswith("https://"):
                    err(f"{name}: sources[{i}].u must be an https:// link")

    def _src(lst, where):
        if lst is None:
            return
        if not isinstance(lst, list) or any(i not in src_ids for i in lst):
            err(f"{name}: {where}.src points at a source that is not listed: {lst!r}")

    UE = doc.get("unit_econ")
    if UE is not None:
        if not isinstance(UE, dict):
            err(f"{name}: unit_econ must be an object")
        else:
            pdr = UE.get("per_dollar")
            if pdr is not None:
                rows = pdr.get("rows") if isinstance(pdr, dict) else None
                if not isinstance(rows, list) or not all(isinstance(r, dict) and _fin(r.get("v")) and r.get("kind") in ("cost", "noncash") for r in rows):
                    err(f"{name}: unit_econ.per_dollar.rows need numbers and kind cost/noncash")
            q = UE.get("quarters")
            if q is not None:
                cols = q.get("cols") if isinstance(q, dict) else None
                if not isinstance(cols, list) or not cols:
                    err(f"{name}: unit_econ.quarters.cols missing")
                else:
                    for k, v in q.items():
                        if k != "cols" and (not isinstance(v, list) or len(v) != len(cols) or not all(x is None or _fin(x) for x in v)):
                            err(f"{name}: unit_econ.quarters.{k} must be {len(cols)} numbers")
            for i, k in enumerate(UE.get("kpis") or []):
                if not isinstance(k, dict) or not isinstance(k.get("k"), str) or not _fin(k.get("v")) or k.get("tag") not in TAGS:
                    err(f"{name}: unit_econ.kpis[{i}] needs k, a number and an R/E tag")
                else:
                    _src(k.get("src"), f"unit_econ.kpis[{i}]")

    CM = doc.get("commitments")
    if CM is not None:
        if not isinstance(CM, dict) or not _fin(CM.get("total")):
            err(f"{name}: commitments.total must be a number")
        else:
            for i, b in enumerate(CM.get("buckets") or []):
                if not isinstance(b, dict) or not _fin(b.get("v")) or b.get("tag") not in TAGS:
                    err(f"{name}: commitments.buckets[{i}] needs a number and an R/E tag")
            A = CM.get("annual")
            if A is not None:
                ys = A.get("years") if isinstance(A, dict) else None
                if not isinstance(ys, list) or not ys:
                    err(f"{name}: commitments.annual.years missing")
                else:
                    for i, r in enumerate(A.get("rows") or []):
                        if not isinstance(r, dict) or r.get("tag") not in TAGS or not isinstance(r.get("v"), list) or len(r["v"]) != len(ys) \
                                or not all(_fin(x) for x in r["v"]):
                            err(f"{name}: commitments.annual.rows[{i}] needs {len(ys)} numbers and an R/E tag")
            for i, x in enumerate(CM.get("ledger") or []):
                if not isinstance(x, dict) or not isinstance(x.get("n"), str):
                    err(f"{name}: commitments.ledger[{i}] needs a name")

    for i, g in enumerate(doc.get("gaps") or []):
        if not isinstance(g, dict) or not isinstance(g.get("t"), str) or g.get("sev") not in (1, 2, 3) or g.get("val") not in (1, 2, 3):
            err(f"{name}: gaps[{i}] needs a title and sev/val of 1-3")
        else:
            _src(g.get("src"), f"gaps[{i}]")
    CL = doc.get("claims")
    if CL is not None:
        leg = CL.get("status_legend") if isinstance(CL, dict) else None
        if not isinstance(leg, dict) or not isinstance(CL.get("claims"), list):
            err(f"{name}: claims needs status_legend and a claims list")
        else:
            for i, c in enumerate(CL["claims"]):
                if not isinstance(c, dict) or not isinstance(c.get("claim"), str) or c.get("status") not in leg:
                    err(f"{name}: claims[{i}] needs a claim and a status from the legend")
                else:
                    _src(c.get("src"), f"claims[{i}]")
    for blk, keys in (("must", ("k",)), ("kill", ("k",)), ("watch", ("d", "k"))):
        lst = doc.get(blk)
        if lst is not None and (not isinstance(lst, list) or not all(isinstance(x, dict) and all(isinstance(x.get(k), str) for k in keys) for x in lst)):
            err(f"{name}: {blk} must be a list of items with {', '.join(keys)}")
    for i, w in enumerate(doc.get("watch") or []):
        if isinstance(w, dict) and isinstance(w.get("d"), str) and not (MONTH_RE.match(w["d"]) or re.match(r"^[a-z ]+$", w["d"])):
            err(f"{name}: watch[{i}].d must be a date (YYYY[-MM[-DD]]) or a word like 'quarterly'")

    for path, t in _strings(doc):
        if BANNED.search(t):
            err(f"{name}: valuation language at {path}: {BANNED.search(t).group(0)!r}")
    return E


# ---------------------------------------------------------------------------------------------------- the math
def fd_shares(price: dict, p: float) -> float:
    s = 0.0
    for x in price["fd_parts"]:
        v = float(x["v"])
        if x.get("tsm"):
            s += v * max(0.0, 1.0 - float(x.get("strike") or 0) / p)
        else:
            s += v
    return s


def years_to(date: str, year: int) -> float:
    """Years from the price date to the end of `year` (= model_case.py: 2031.0 - ym('2026-11') - 27/365)."""
    y, m, d = (int(x) for x in date.split("-"))
    return (year + 1.0) - (y + (m - 1) / 12.0) - d / 365.0


def read_of(gap):
    if gap is None or gap > FAIR_HI:
        return "Demanding"
    return "Fair" if gap > 0 else "Undemanding"


def year_choices(doc: dict) -> list:
    """The Year chips: implied.choices.year when the case file has it, else end-2027 (the house case date) and the model's
    default year, each only if the scenarios run to it."""
    IM, years = doc["implied"], doc["scenarios"]["years"]
    lst = IM["choices"].get("year")
    if isinstance(lst, list) and lst:
        return [int(y) for y in lst]
    return sorted({y for y in (CASE_YEAR, int(IM["defaults"]["year"])) if y in years})


def implied(doc: dict, price: float, date: str, r: float, exit_mult: float, fcf_margin: float, shares: str = "fd",
            year=None) -> dict:
    P, SC = doc["price"], doc["scenarios"]
    year = int(doc["implied"]["defaults"]["year"] if year is None else year)
    fd = fd_shares(P, price)
    sh = fd if shares == "fd" else float(P["shares_legal"])
    ev = sh * price - float(P["net_cash"])
    t = years_to(date, year)
    fcf = ev * (1 + r) ** t / exit_mult
    rev = fcf / fcf_margin
    rr0, n = float(SC["rr0"]), year - int(SC["rr0_date"][:4])
    cagr = ((rev / rr0) ** (1.0 / n) - 1) * 100 if rev > 0 and n > 0 else None
    return {"r": r, "exit_mult": exit_mult, "fcf_margin": fcf_margin, "shares": shares, "year": year,
            "fd_shares": fd, "shares_used": sh, "ev": ev, "t": t, "fcf": fcf, "rev": rev, "cagr": cagr}


def scen_row(case: dict, year: int) -> dict:
    rows = [r for r in case["years"] if r.get("y") == year]
    return rows[0] if rows else case["years"][-1]


def reads(doc: dict, imp: dict) -> list:
    out = []
    for c in doc["scenarios"]["cases"]:
        f = scen_row(c, imp["year"])["fcf"]
        gap = None if f <= 0 else rnd((imp["fcf"] / f - 1) * 100)
        out.append({"id": c["id"], "fcf": f, "gap": gap, "read": read_of(gap)})
    return out


def stall_word(doc: dict, case: dict) -> str:
    rr0, end = doc["scenarios"]["rr0"], case.get("rr_dec30")
    return "a stall" if _fin(end) and end < STALL * rr0 else "the " + str(case.get("label") or case["id"]).lower() + " case"


def burned_by(case: dict, year: int) -> float:
    """A scenario's cumulative free cash through `year`: cum_fcf_27_30 at 2030 when the case file has it (rows from 2027),
    else its yearly rows summed up to that year, left to right (the browser adds in the same order)."""
    rows = case["years"]
    cum = case.get("cum_fcf_27_30")
    if year == 2030 and _fin(cum) and rows and rows[0].get("y") == 2027:
        return float(cum)
    s = 0.0
    for r in rows:
        if r.get("y") <= year:
            s += float(r["fcf"])
    return s


def verdict(doc: dict, price: float, imp: dict, rd: list) -> str:
    SC, year = doc["scenarios"], imp["year"]
    cases = {c["id"]: c for c in SC["cases"]}
    by = {x["id"]: x for x in rd}
    lead = (f"At ${rnd(price, 2):.2f} the price needs ~{money0(imp['fcf'])} of free cash in {year} "
            f"(≈{money0(imp['rev'])} revenue at a {pct0(imp['fcf_margin'] * 100)} margin"
            + (f", ~{pct0(imp['cagr'])} a year from the {money0(SC['rr0'])} run-rate" if imp["cagr"] is not None else "") + ").")
    bits = []
    b = by.get("base")
    if b:
        lab = cases["base"].get("label") or "Base"
        bits.append(f"{lab} delivers {money0(b['fcf'])} → {b['read']} ({pct0(b['gap'], True)})" if b["gap"] is not None
                    else f"{lab} earns no free cash in {year} → {b['read']}")
    w = by.get("bear")
    if w:
        c = cases["bear"]
        cum = burned_by(c, year)
        if w["gap"] is not None:
            bits.append(f"{c.get('label') or 'Bear'} delivers {money0(w['fcf'])} → {w['read']} ({pct0(w['gap'], True)})")
        elif cum < 0:
            bits.append(f"{stall_word(doc, c)} burns {money0(-cum)} by {year} → {w['read']}")
        else:
            bits.append(f"{stall_word(doc, c)} earns no free cash in {year} → {w['read']}")
    out = lead + (" " + "; ".join(bits) + "." if bits else "")
    later = [y for y in SC["years"] if y > year]
    if rd and later and all(x["read"] == "Demanding" for x in rd):     # e.g. end-2027: say plainly what the price is a bet on
        span = f"{later[0]}-{later[-1] % 100:02d}" if len(later) > 1 else f"{later[0]}"
        out += (f" Every case reads Demanding at end-{year}: the price is a bet on {span}"
                + (", when the compute book is filled" if isinstance(doc.get("commitments"), dict) else "") + ".")
    return out


def grid(doc: dict) -> list:
    """Every assumption choice at the built file's live price: what the browser math must reproduce."""
    L, ch = doc["live"], doc["implied"]["choices"]
    out = []
    for r, m, f, sh, y in itertools.product(ch["r"], ch["exit_mult"], ch["fcf_margin"], ch["shares"], year_choices(doc)):
        imp = implied(doc, L["price"], L["date"], r, m, f, sh, y)
        rd = reads(doc, imp)
        out.append({"r": r, "exit_mult": m, "fcf_margin": f, "shares": sh, "year": y, "ev": imp["ev"], "fcf": imp["fcf"], "rev": imp["rev"],
                    "cagr": imp["cagr"], "t": imp["t"], "fd_shares": imp["fd_shares"],
                    "reads": [[x["id"], x["gap"], x["read"]] for x in rd], "verdict": verdict(doc, L["price"], imp, rd)})
    return out


# ---------------------------------------------------------------------------------------------------- the build
def publishable(doc: dict) -> dict:
    """A deep copy fit for the public site: claims.doc dropped, broker / third-party figures masked."""
    out = json.loads(json.dumps(doc))
    CL = out.get("claims")
    if isinstance(CL, dict):
        CL.pop("doc", None)
        for c in CL.get("claims") or []:
            if isinstance(c, dict) and BROKER.search(str(c.get("filing") or "")) and MONEY.search(c.get("claim") or ""):
                c["claim"] = MONEY.sub("$…", c["claim"])
                c["masked"] = True
    return out


def build_one(doc: dict, close, mcap, price_date: str) -> dict:
    """The published file for one case: the case + `live` at the close (or at the reference price when close is None)."""
    out = publishable(doc)
    P, dfl = doc["price"], doc["implied"]["defaults"]
    src = "tv" if _fin(close) and close > 0 else "ref"
    price = float(close) if src == "tv" else float(P["ref_price"])
    date = price_date if src == "tv" else P["ref_date"]
    imp = implied(doc, price, date, dfl["r"], dfl["exit_mult"], dfl["fcf_margin"], dfl["shares"])
    rd = reads(doc, imp)
    fd = imp["fd_shares"]
    legal = float(P["shares_legal"])
    live = {
        "price": price, "date": date, "src": src,
        "fd_shares": r1(fd, 3), "legal_shares": r1(legal, 3),
        "mcap_legal": r1(legal * price), "mcap_fd": r1(fd * price),
        "ev_fd": r1(fd * price - P["net_cash"]), "ev_legal": r1(legal * price - P["net_cash"]),
        "t": r1(imp["t"], 3),
        "implied": {k: (r1(imp[k], 3) if k in ("ev", "fcf", "rev", "cagr", "fd_shares", "shares_used") and imp[k] is not None else imp[k])
                    for k in ("r", "exit_mult", "fcf_margin", "shares", "year", "ev", "fcf", "rev", "cagr", "fd_shares", "shares_used")},
        "reads": rd,
        "verdict": verdict(doc, price, imp, rd),
    }
    if src == "tv" and _fin(mcap) and mcap > 0:
        live["mcap_tv"] = r1(mcap / 1e9)
        live["shares_tv"] = r1(mcap / 1e9 / price, 3)
    if CASE_YEAR in doc["scenarios"]["years"]:      # the house case date at the default assumptions (other tabs read this block)
        ic = implied(doc, price, date, dfl["r"], dfl["exit_mult"], dfl["fcf_margin"], dfl["shares"], CASE_YEAR)
        rc = reads(doc, ic)
        live["case_date"] = {"year": CASE_YEAR, "fcf": r1(ic["fcf"], 3), "rev": r1(ic["rev"], 3),
                             "cagr": r1(ic["cagr"], 3) if ic["cagr"] is not None else None, "t": r1(ic["t"], 3),
                             "reads": rc, "verdict": verdict(doc, price, ic, rc)}
    out["implied"]["choices"].setdefault("year", year_choices(doc))   # added field: the Year chips (2027 | 2030 for ANT)
    out["live"] = live
    return out


def _rows_by_symbol(doc) -> dict:
    rows = doc.get("rows") if isinstance(doc, dict) else None
    if isinstance(rows, dict):
        return rows
    if isinstance(rows, list):
        return {r["symbol"]: r for r in rows if isinstance(r, dict) and r.get("symbol")}
    return {}


def _load_json(p: Path):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def atomic_write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        os.chmod(tmp, 0o644)                       # mkstemp makes 0600; the local server and the deploy read it
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load_cases(case_dir: Path):
    """[(path, doc)] and every validation problem; a file that does not parse is a problem too."""
    docs, errs = [], []
    for p in sorted(case_dir.glob("*.json")):
        if p.name.startswith(("_", ".")):
            continue
        try:
            doc = _load_json(p)
        except (OSError, ValueError) as e:
            errs.append(f"{p.name}: unreadable ({e})")
            continue
        e = validate(doc, p.name)
        if not e and doc.get("s") != p.stem:
            e = [f"{p.name}: s is {doc.get('s')!r} but the file is named {p.stem}"]
        errs.extend(e)
        docs.append((p, doc))
    return docs, errs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="validate and build in memory; write nothing")
    ap.add_argument("--cases", default=str(CASE_DIR))
    ap.add_argument("--rotation", default=str(ROTATION))
    ap.add_argument("--out", default=str(OUT_DIR))
    ap.add_argument("--grid", metavar="FILE", help="print the assumption grid for a built case file (JSON) and exit")
    a = ap.parse_args(argv)

    if a.grid:
        try:
            doc = _load_json(Path(a.grid))
        except (OSError, ValueError) as e:
            print(f"ERROR: build_case: {a.grid} unreadable ({e})", file=sys.stderr)
            return 1
        if not isinstance(doc, dict) or not isinstance(doc.get("live"), dict):
            print(f"ERROR: build_case: {a.grid} is not a built case file (no live block)", file=sys.stderr)
            return 1
        json.dump(grid(doc), sys.stdout, ensure_ascii=False)
        return 0

    docs, errs = load_cases(Path(a.cases))
    if errs:
        for e in errs:
            print(f"ERROR: build_case: {e}", file=sys.stderr)
        print("ERROR: build_case: malformed case file(s); nothing written, the last good files stay", file=sys.stderr)
        return 1
    if not docs:
        print(f"ERROR: build_case: no case files in {a.cases}", file=sys.stderr)
        return 1
    try:
        rdoc = _load_json(Path(a.rotation))
        rot = _rows_by_symbol(rdoc)
    except (OSError, ValueError) as e:
        print(f"ERROR: build_case: rotation.json unreadable ({e}); keeping the last good case files", file=sys.stderr)
        return 1
    price_asof = rdoc.get("as_of") if isinstance(rdoc.get("as_of"), str) and DATE_RE.match(rdoc.get("as_of") or "") \
        else dt.date.today().isoformat()

    out_dir = Path(a.out)
    built, covered = {}, []
    for p, doc in docs:
        sym = doc["s"]
        row = rot.get(sym) or {}
        close, mcap = row.get("close"), row.get("mcap")
        last = out_dir / f"{sym}.json"
        if not (_fin(close) and close > 0):
            if last.exists():
                print(f"WARN: build_case: no TradingView close for {sym}; keeping the last good {last.name}", file=sys.stderr)
                covered.append(sym)
                continue
            print(f"WARN: build_case: no TradingView close for {sym} and no earlier build; using the reference price", file=sys.stderr)
        b = build_one(doc, close, mcap, price_asof)
        built[sym] = b
        covered.append(sym)
        L = b["live"]
        print(f"{sym}: ${L['price']:.2f} ({L['src']}, {L['date']})  fd {L['fd_shares']}B  ev ${L['ev_fd']}B  "
              f"needs ${L['implied']['fcf']}B fcf / ${L['implied']['rev']}B rev in {L['implied']['year']}  "
              + "  ".join(f"{x['id']} {x['read']}{'' if x['gap'] is None else ' %+d%%' % x['gap']}" for x in L["reads"]))
        print(f"  {L['verdict']}")
        if L.get("case_date"):
            C = L["case_date"]
            print(f"  end-{C['year']}: needs ${C['fcf']}B fcf  "
                  + "  ".join(f"{x['id']} {x['read']}{'' if x['gap'] is None else ' %+d%%' % x['gap']}" for x in C["reads"]))
    index = {"as_of": max(d["as_of"] for _, d in docs), "covered": sorted(set(covered)), "price_asof": price_asof}
    if a.check:
        print("check: nothing written")
        return 0
    for sym, b in built.items():
        atomic_write_json(out_dir / f"{sym}.json", b)
    atomic_write_json(out_dir / "index.json", index)
    print(f"wrote {len(built)} case file(s) + index.json to {out_dir} (covered {', '.join(index['covered'])}; prices {price_asof})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
