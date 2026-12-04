#!/usr/bin/env python3
"""build_compute_econ.py — Competitor Analysis ▸ AI compute sub-tab data (2026-11-24, brief state/briefs/compute-econ.md).

Reads the curated research ledger state/compute/ledger.json (neocloud economics: CoreWeave, Nebius, IREN, SpaceX/xAI
compute vs the hyperscalers and Nvidia; filings first, every figure tagged R/G/P/E) and today's TradingView rows already
in web/data (rotation.json: close, mcap, returns, from 52w high, short interest; fundamentals.json: pe, fwd_pe, peg,
ev_s), and writes ONE small file for the UI (web/company_compute.js): web/data/compute.json.

Market-dependent fields are recomputed every run for the four neoclouds ($B unless noted):
  mcap                   TradingView market cap
  ev                     mcap + debt − cash (operating leases left out)
  ev_rr_rev / ev_rr_ebitda   ev ÷ run-rate revenue, ev ÷ (run-rate × run-rate EBITDA margin)
  backlog_ev             backlog ÷ ev
  implied_fleet / implied_plan   the long-run revenue per MW of critical IT per year ($M per MW-yr) that today's price
                         needs if the capacity earns the model's 10% return (implied_price below): on today's MW only,
                         and with the stated MW pipeline built at k $M per MW
  gap                    implied_fleet ÷ delivered_per_mw − 1  (positive = the price asks for more than is delivered)
  read                   gap ≤ 0 "Undemanding" · 0 to +35% "Fair" · above +35% "Demanding"   (coordinator 2026-11-24:
                         the Read uses the FLEET-implied price so the site matches the research PDF)
  contracts              (2026-11-30, companies with a ledger `contracts` block: SpaceX) named tenants' rent at each
                         contract's LATEST dated fee, beside the first one; its share of the AI run-rate the delivered
                         figure rests on; each lock-in's first possible exit (lock-in end + notice); how much of the fee
                         is locked in; and the read re-run on the other ways to count delivered (contracts_calc)
Hyperscalers (MSFT, AMZN, GOOGL, ORCL, META) and NVDA: the ledger blocks plus live price / mcap / fwd P/E / PEG / 3M.
downloads (2026-11-24, brief state/briefs/compute-downloads-seo.md): the public report PDF and the Excel model in
web/downloads/ (latest edition by file name), with sizes read from the files now; a missing file is left out, so the
tab and the crawlable pages hide that link. Served at stable, unhashed URLs /downloads/<file>.
components (2026-11-27, brief state/briefs/compute-components.md): the "Inside a gigawatt" explorer — the research lanes'
state/compute/components/<lane>.json merged by id (pipeline/compute_components.py: parts / sliders / dated prices /
trends / listed players with today's TradingView rows), plus `electricity` as an operating cost.

No fair values, price targets, upside or consensus aggregates: the implied price is a reverse read (what the price
needs), set beside what the business delivers. Stdlib only, ~1 s. On a missing or unreadable price feed the last good
compute.json is kept and the run exits 1 (run_close_refresh.sh logs a WARN and carries on).

Usage:
  python3 pipeline/build_compute_econ.py            # build web/data/compute.json
  python3 pipeline/build_compute_econ.py --check    # build in memory, print the neocloud reads, write nothing
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "state" / "compute" / "ledger.json"
WEB = ROOT / "web" / "data"
ROTATION = WEB / "rotation.json"
FUNDAMENTALS = WEB / "fundamentals.json"
OUT = WEB / "compute.json"
DL_DIR = ROOT / "web" / "downloads"
COMP_DIR = ROOT / "state" / "compute" / "components"   # 2026-11-27 research lanes' component files (SCHEMA.md there)
REPORT_PAGE = "/research/ai-compute-economics/"   # the crawlable report page (pipeline/seo_compute.py)
DOWNLOADS = (   # (kind, file pattern in web/downloads/, label, format, note); the newest name wins (names carry YYYY-MM)
    ("pdf", "neocloud-ai-compute-economics-*.pdf", "Report", "PDF", None),
    ("xlsx", "neocloud-ai-compute-economics-*.xlsx", "Model", "Excel", "live formulas"),
)

NEOS = ("CRWV", "NBIS", "IREN", "SPCX")
HYPERS = ("MSFT", "AMZN", "GOOGL", "ORCL", "META")
CHIP = "NVDA"
ALIASES = {"GOOG": "GOOGL"}            # the other Alphabet share class opens the same page
ROT_COLS = ("close", "mcap", "r_1m", "r_3m", "from_52w_high", "si_pct")
FUND_COLS = ("pe", "fwd_pe", "peg", "ev_s")
FAIR_HI = 0.35                         # gap above +35% = Demanding; ≤ 0 = Undemanding; between = Fair
METHOD = ("Neocloud economics from the curated ledger (company filings first; figures tagged R reported, G guided, "
          "P press, E our estimate) with today's TradingView price rows. EV = market cap + debt − cash (operating "
          "leases left out). Implied = the long-run revenue per MW of critical IT per year that the price needs if "
          "the capacity earns a 10% return after tax, opex and depreciation (GB300 build cost); fleet = today's MW "
          "only, plan = with the stated MW pipeline. Read = implied (fleet) ÷ delivered − 1: ≤ 0 Undemanding, "
          "0 to +35% Fair, above +35% Demanding. A reverse read, not a valuation: no fair values or targets.")


def _fin(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _r(x, d=2):
    return round(float(x), d) if _fin(x) else None


def dep_gb300(model: dict) -> float:
    """Yearly depreciation per MW of a GB300 build: hardware over its life + shell and other over theirs ($M)."""
    c, a = model["CAPEX"]["GB300"], model["A"]
    return c["hw"] / a["life_hw"] + (c["shell"] + c["other"]) / a["life_shell"]


def implied_price(ev_b: float, inp: dict, A: dict, dep: float, fleet: bool) -> float | None:
    """$M per MW-yr the price needs (the research model's implied_price, ported exactly).

    a = (1-tax)/wacc ; b = (1-tax)*(opex+dep)/wacc ; EV$M = (ev + ev_add_leases − subtract)*1000
    P = (EV$M + mw_now*b + mw_pipe*(b+k)/(1+wacc)) / (a*(mw_now + mw_pipe/(1+wacc)))      # fleet: mw_pipe = 0
    """
    if not _fin(ev_b):
        return None
    tax, wacc, opex = A["tax"], A["wacc"], A["opex"]
    a = (1 - tax) / wacc
    b = (1 - tax) * (opex + dep) / wacc
    ev_m = (ev_b + (inp.get("ev_add_leases") or 0) - (inp.get("subtract") or 0)) * 1000
    mw_now = inp["mw_now"]
    mw_pipe = 0 if fleet else (inp.get("mw_pipe") or 0)
    k = inp.get("k") or 0
    den = a * (mw_now + mw_pipe / (1 + wacc))
    if not den:
        return None
    p = (ev_m + mw_now * b + mw_pipe * (b + k) / (1 + wacc)) / den
    return p if math.isfinite(p) else None


def read_of(gap):
    if not _fin(gap):
        return None
    if gap <= 0:
        return "Undemanding"
    return "Fair" if gap <= FAIR_HI else "Demanding"


def live_of(sym: str, rot: dict, fund: dict) -> dict:
    r, f = rot.get(sym) or {}, fund.get(sym) or {}
    out = {k: r.get(k) for k in ROT_COLS if _fin(r.get(k))}
    if "mcap" not in out and _fin(f.get("mcap")):
        out["mcap"] = f["mcap"]
    if _fin(out.get("mcap")):
        out["mcap_b"] = round(out.pop("mcap") / 1e9, 2)
    out.update({k: f[k] for k in FUND_COLS if _fin(f.get(k))})
    for k in ("r_1m", "r_3m", "from_52w_high", "si_pct", "pe", "fwd_pe", "peg", "ev_s"):
        if k in out:
            out[k] = _r(out[k], 2)
    return out


def lock_days(lock: str):
    """(first, last) possible end date of a lock-in: "2026-12-31" is one day; "2027-01" is any day of that month."""
    if len(lock) == 7:
        y, m = int(lock[:4]), int(lock[5:])
        first = dt.date(y, m, 1)
        return first, dt.date(y + m // 12, m % 12 + 1, 1) - dt.timedelta(days=1)
    d = dt.date.fromisoformat(lock)
    return d, d


def _months(a: dt.date, b: dt.date) -> float:
    return (b.year - a.year) * 12 + b.month - a.month + (b.day - a.day) / 30.4


def contracts_calc(ct: dict, co: dict, inp: dict, fleet) -> dict:
    """Signed rent against the AI run-rate behind delivered_per_mw ($B a year), the exit windows, the part that is locked
    in, and the read on each way to count delivered. Market-free except the gaps (fleet = today's implied price).

    now/first = each contract's fee × 12 at its latest / earliest dated step; a company target already contains the fees
    signed before it was set, so signed rent is compared with it, never added to it. `bases`: company target (the read) · signed rent + the AI
    segment's own products · the target plus the step signed after it was set (only if that step is extra)."""
    rows = [r for r in (ct.get("rows") or []) if r.get("steps")]
    total, mw = ct.get("ai_run_rate"), (inp or {}).get("mw_now")
    if not rows or not _fin(total) or not _fin(mw) or total <= 0 or mw <= 0:
        return {}
    notice = dt.timedelta(days=int(ct.get("notice_days") or 90))
    out_rows, exits = [], []
    for r in rows:
        steps = sorted(r["steps"], key=lambda x: x["d"])
        fee, fee0 = steps[-1]["fee"], steps[0]["fee"]
        out_rows.append({"cust": r["cust"], "fee": fee, "first_fee": fee0, "annual": round(fee * 12, 2), "first_annual": round(fee0 * 12, 2),
                         "quarter": round(fee * 3, 2), "share": _r(fee * 12 / total, 4), "first_share": _r(fee0 * 12 / total, 4),
                         "as_of": steps[-1]["d"], "src": steps[-1]["src"], "url": steps[-1]["url"]})
        for lk in r.get("locks") or []:
            a, b = lock_days(lk)
            exits.append({"cust": r["cust"], "lock": lk, "lock_from": a.isoformat(), "lock_to": b.isoformat(),
                          "exit_from": (a + notice).isoformat(), "exit_to": (b + notice).isoformat(), "to": r.get("to")})
    now, first = sum(x["annual"] for x in out_rows), sum(x["first_annual"] for x in out_rows)
    own = sum(x["v"] for x in ct.get("own") or [] if _fin(x.get("v")))
    top = max(out_rows, key=lambda x: x["annual"])
    top_steps = sorted(next(r for r in rows if r["cust"] == top["cust"])["steps"], key=lambda x: x["d"])
    late = (top_steps[-1]["fee"] - top_steps[-2]["fee"]) * 12 if len(top_steps) > 1 else 0   # signed after the target was set
    dl = co.get("delivered_per_mw")
    bases = [{"k": "target", "per_mw": dl, "run_rate": _r(total)},
             {"k": "signed", "per_mw": _r((now + own) * 1000 / mw), "run_rate": _r(now + own)},
             {"k": "extra", "per_mw": _r((total + late) * 1000 / mw), "run_rate": _r(total + late)}]
    for b in bases:
        g = fleet / b["per_mw"] - 1 if _fin(fleet) and _fin(b["per_mw"]) and b["per_mw"] > 0 else None
        b.update({"gap": _r(g, 5), "read": read_of(g)})
    out = {"rows": out_rows, "exits": sorted(exits, key=lambda x: (x["cust"] != top["cust"], x["exit_from"])),
           "run_rate": _r(total), "mw": mw, "now": _r(now), "first": _r(first), "own": _r(own),
           "now_share": _r(now / total, 4), "first_share": _r(first / total, 4),
           "open": _r(total - now - own), "first_open": _r(total - first - own), "late_step": _r(late), "bases": bases}
    if _fin(fleet):                                            # what the read would need to turn Fair on today's MW
        out["fair_per_mw"] = _r(fleet / (1 + FAIR_HI))
        out["fair_run_rate"] = _r(fleet / (1 + FAIR_HI) * mw / 1000, 1)
    mine = [e for e in exits if e["cust"] == top["cust"]]
    ceil = next((r.get("ceiling") for r in rows if r["cust"] == top["cust"]), None)
    if mine and ct.get("full_from"):                           # the split between lock-ins is not disclosed: all on the first … all on the last
        start = dt.date.fromisoformat(ct["full_from"])
        lo = top["fee"] * _months(start, min(dt.date.fromisoformat(e["exit_from"]) for e in mine))
        hi = top["fee"] * _months(start, max(dt.date.fromisoformat(e["exit_to"]) for e in mine))
        out["locked"] = {"cust": top["cust"], "from": ct["full_from"], "lo": _r(lo, 1), "hi": _r(hi, 1), "ceiling": ceil,
                         "lo_share": _r(lo / ceil, 3) if _fin(ceil) and ceil else None,
                         "hi_share": _r(hi / ceil, 3) if _fin(ceil) and ceil else None}
    return out


def neo_calc(sym: str, co: dict, model: dict, live: dict) -> dict:
    mc = live.get("mcap_b")
    inp = (model.get("implied_inputs") or {}).get(sym)
    if not _fin(mc):                                           # no price today: the contracts (market-free) still show
        ct = contracts_calc(co["contracts"], co, inp, None) if co.get("contracts") else {}
        return {"contracts": ct} if ct else {}
    A, dep = model["A"], dep_gb300(model)
    ev = mc + (co.get("debt") or 0) - (co.get("cash") or 0)
    rr, mg, blg, dl = co.get("runrate"), co.get("ebitda_margin_rr"), co.get("backlog"), co.get("delivered_per_mw")
    fleet = implied_price(ev, inp, A, dep, True) if inp else None
    plan = implied_price(ev, inp, A, dep, False) if inp else None
    gap = (fleet / dl - 1) if (_fin(fleet) and _fin(dl) and dl > 0) else None
    extra = {"contracts": contracts_calc(co["contracts"], co, inp, fleet)} if co.get("contracts") else {}
    return {
        **extra,
        "mcap": _r(mc), "ev": _r(ev),
        "ev_rr_rev": _r(ev / rr) if _fin(rr) and rr > 0 and ev > 0 else None,
        "ev_rr_ebitda": _r(ev / (rr * mg)) if _fin(rr) and _fin(mg) and rr * mg > 0 and ev > 0 else None,
        "backlog_ev": _r(blg / ev, 3) if _fin(blg) and ev > 0 else None,
        "implied_fleet": _r(fleet), "implied_plan": _r(plan),
        "gap": _r(gap, 5), "read": read_of(gap),
    }


def human_size(n: int) -> str:
    """1270913 -> '1.2 MB' (binary units, as file managers show them); under 1 MB in whole KB."""
    if n >= 1 << 20:
        return f"{n / (1 << 20):.1f} MB"
    return f"{max(1, round(n / 1024))} KB"


def pdf_pages(p: Path):
    """Page count of a PDF without a PDF library: its /Type /Page objects (uncompressed object tables), else the
    largest /Count of a page tree. None when neither is readable."""
    try:
        b = p.read_bytes()
    except OSError:
        return None
    n = len(re.findall(rb"/Type\s*/Page(?![s\w])", b))
    if n:
        return n
    counts = [int(x) for x in re.findall(rb"/Type\s*/Pages\b[^>]*?/Count\s+(\d+)", b)]
    return max(counts) if counts else None


def downloads_block(dl_dir: Path | None = None) -> dict:
    """{page, items: [{kind, href, file, label, fmt, bytes, size, modified[, pages][, note]}]} for the files present."""
    d = Path(dl_dir) if dl_dir else DL_DIR
    items = []
    for kind, pat, label, fmt, note in DOWNLOADS:
        files = sorted(x for x in d.glob(pat) if x.is_file() and not x.name.startswith(("~$", ".")) and x.stat().st_size > 0)
        if not files:
            continue
        p = files[-1]
        st = p.stat()
        it = {"kind": kind, "href": "downloads/" + p.name, "file": p.name, "label": label, "fmt": fmt,
              "bytes": st.st_size, "size": human_size(st.st_size),
              "modified": dt.datetime.fromtimestamp(st.st_mtime, dt.timezone.utc).date().isoformat()}
        if kind == "pdf":
            n = pdf_pages(p)
            if n:
                it["pages"] = n
        if note:
            it["note"] = note
        items.append(it)
    return {"page": REPORT_PAGE, "items": items}


def line_marks(ladder: list) -> dict:
    """The reference prices the number line draws, read off the ladder rows by their labels."""
    pats = {"new": r"new 4.5 ?yr", "short": r"short-term", "spot": r"spacex rentals"}
    out = {}
    for key, pat in pats.items():
        row = next((x for x in ladder if re.search(pat, str(x.get("label", "")), re.I)), None)
        if row and _fin(row.get("lo")):
            out[key] = {"lo": row["lo"], "hi": row.get("hi", row["lo"]), "tag": row.get("tag")}
        else:
            print(f"WARN: build_compute_econ: ladder row for '{key}' not found — the number line drops it", file=sys.stderr)
    return out


def components_block(comp_dir, rot_rows: dict, fund_rows: dict):
    """(components, meta) from the research lanes' files (pipeline/compute_components.py); none read when comp_dir is None."""
    if comp_dir is None:
        return {}, {}
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import compute_components as cc
    return cc.build_block(comp_dir, rot_rows, fund_rows)


def build(ledger: dict, rot_rows: dict, fund_rows: dict, prices_as_of: str | None = None, dl_dir: Path | None = None,
          comp_dir: Path | None = None) -> dict:
    model = ledger["model"]
    comps = ledger.get("companies") or {}
    neos = {}
    for sym in NEOS:
        co = comps.get(sym)
        if not co:
            continue
        live = live_of(sym, rot_rows, fund_rows)
        neos[sym] = dict(co, live=live, calc=neo_calc(sym, co, model, live))
    hyp = {s: dict(b, live=live_of(s, rot_rows, fund_rows)) for s, b in (ledger.get("peers_hyper") or {}).items()}
    nv = dict(ledger.get("nvda") or {}, live=live_of(CHIP, rot_rows, fund_rows))
    A = model["A"]
    dep = dep_gb300(model)
    comps, comps_meta = components_block(comp_dir, rot_rows, fund_rows)
    return {
        "as_of": ledger.get("as_of"),
        "prices_as_of": prices_as_of,
        "built": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "method": METHOD,
        "covered": list(ledger.get("covered") or []),
        "alias": {a: t for a, t in ALIASES.items() if a in rot_rows},
        "rank": [s for s in (ledger.get("rank") or []) if s in neos],
        "read_rule": {"undemanding_max": 0.0, "fair_max": FAIR_HI, "basis": "implied_fleet / delivered_per_mw - 1"},
        "model": {"A": A, "floor": model.get("floor"), "dep": round(dep, 3),
                  "a": round((1 - A["tax"]) / A["wacc"], 3),
                  "b": round((1 - A["tax"]) * (A["opex"] + dep) / A["wacc"], 3),
                  "capex": model.get("CAPEX"), "gpus_per_mw": model.get("GPUS_PER_MW"),
                  "implied_inputs": model.get("implied_inputs")},
        "marks": line_marks(ledger.get("ladder") or []),
        "ladder": ledger.get("ladder") or [], "chain": ledger.get("chain") or [], "unit": ledger.get("unit") or [],
        "resale": ledger.get("resale") or [], "musk": ledger.get("musk") or [],
        "gpu_prices": ledger.get("gpu_prices") or {}, "hyper_capex": ledger.get("hyper_capex") or {},
        "companies": neos,
        "hyper": hyp, "hyper_text": ledger.get("hyper_text") or {}, "hyper_sources": ledger.get("hyper_sources") or [],
        "nvda": nv,
        "downloads": downloads_block(dl_dir),
        "components": comps, "components_meta": comps_meta,     # 2026-11-27 Inside a gigawatt (state/compute/components/)
    }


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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="build in memory and print the reads; write nothing")
    ap.add_argument("--ledger", default=str(LEDGER))
    ap.add_argument("--rotation", default=str(ROTATION))
    ap.add_argument("--fundamentals", default=str(FUNDAMENTALS))
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--downloads", default=str(DL_DIR), help="folder holding the report PDF / Excel model")
    ap.add_argument("--components", default=str(COMP_DIR), help="folder of the research lanes' component files")
    a = ap.parse_args(argv)
    try:
        ledger = _load_json(Path(a.ledger))
    except (OSError, ValueError) as e:
        print(f"ERROR: build_compute_econ: ledger unreadable ({e}); keeping the last good compute.json", file=sys.stderr)
        return 1
    try:
        rdoc = _load_json(Path(a.rotation))
        rot = _rows_by_symbol(rdoc)
    except (OSError, ValueError) as e:
        print(f"ERROR: build_compute_econ: rotation.json unreadable ({e}); keeping the last good compute.json", file=sys.stderr)
        return 1
    try:
        fund = _rows_by_symbol(_load_json(Path(a.fundamentals)))
    except (OSError, ValueError) as e:
        print(f"WARN: build_compute_econ: fundamentals.json unreadable ({e}); P/E columns left empty", file=sys.stderr)
        fund = {}
    if not any(s in rot for s in NEOS):
        print("ERROR: build_compute_econ: no neocloud row in rotation.json; keeping the last good compute.json", file=sys.stderr)
        return 1
    out = build(ledger, rot, fund, rdoc.get("as_of"), Path(a.downloads), Path(a.components))
    cm = out.get("components_meta") or {}
    print(f"components: {len(cm.get('lanes') or [])} lane file(s), total ${cm.get('total_bn')}B per GW"
          + (f"; base split for {', '.join(cm['missing'])}" if cm.get("missing") else "")
          + (f"; {cm['warnings']} warning(s)" if cm.get("warnings") else ""))
    dl = out["downloads"]["items"]
    print("downloads: " + (" · ".join(f"{x['file']} ({x['size']})" for x in dl) if dl else "none in " + a.downloads))
    for s in out["rank"]:
        c = out["companies"][s]["calc"]
        print(f"{s:5} mcap {c.get('mcap')}B  ev {c.get('ev')}B  implied fleet/plan {c.get('implied_fleet')}/"
              f"{c.get('implied_plan')}  delivered {out['companies'][s].get('delivered_per_mw')}  "
              f"gap {c.get('gap')}  {c.get('read')}")
        ct = c.get("contracts") or {}
        if ct:
            print(f"      signed rent {ct['first']} -> {ct['now']}B a year = {ct['first_share']:.0%} -> {ct['now_share']:.0%} of the "
                  f"{ct['run_rate']}B AI run-rate; " + "; ".join(f"{b['k']} {b['per_mw']} {b['gap']:+.0%} {b['read']}" for b in ct["bases"] if b["read"])
                  + f"; locked in {ct.get('locked', {}).get('lo')}-{ct.get('locked', {}).get('hi')}B of {ct.get('locked', {}).get('ceiling')}B")
    if a.check:
        return 0
    atomic_write_json(Path(a.out), out)
    print(f"wrote {a.out} ({Path(a.out).stat().st_size:,} bytes; prices {out['prices_as_of']}, research {out['as_of']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
