#!/usr/bin/env python3
"""US IPO rows -> SEC EDGAR former names, to catch SPACs that merged (audit D3, 2026-10-20).

Nasdaq's IPO calendar rewrites a SPAC's IPO row with the merged company's name (HCAQ is "Hyperfine, Inc.", FWAA
"SmartRent, Inc.", ALCC "Oklo Inc."), so the name test in ipo_hist_common.is_spac misses them and their $10.00 unit
deals land in the institutional scope. EDGAR's submissions JSON keeps the registrant's formerNames
("HealthCor Catalio Acquisition Corp.") and its SIC code (6770 = blank checks).

Rule (conservative): a US row is a SPAC when its offer is exactly $10.00 AND (a former name passes the SPAC name test,
or its SIC code is 6770). Genuine $10.00 IPOs (mutual-bank conversions, Zeta, Kaltura, Credo, Newsmax, AIRO) have no
blank-check former name and stay IPOs.

Inputs : data/ipo_history/us.json (row id -> Nasdaq _deal_id), data/ipo_history/raw/nasdaq_overview/<deal>.json (SECCIK)
Output : data/ipo_history/us_sec_names.json {as_of, n, rows: {id: {cik, sic, former[], spac, why}}}
Fetch  : https://data.sec.gov/submissions/CIK##########.json through build_earnings_ledger.Edgar (cached under
         data/edgar_cache/, shared with the earnings ledger; <= 8 requests/s; User-Agent carries SEC_CONTACT).
CLI    : --max N (new CIKs per run) · --offline (cache only)
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import re  # noqa: E402

import config  # noqa: E402
import ipo_common as ic  # noqa: E402
import ipo_hist_common as hc  # noqa: E402

HIST = config.DATA_DIR / "ipo_history"
OV_DIR = HIST / "raw" / "nasdaq_overview"
OUT = HIST / "us_sec_names.json"
SUB_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
RATE = 8.0
# SPAC-shaped former names the IPO name test does not know (checked on the 2026-10-20 list: Novus Capital Corp II,
# FS Development Corp. II, SVF Investment Corp. 3, Dynamics Special Purpose Corp., Social Capital Suvretta Holdings
# Corp. I/III, GigCapital5, Perceptive Capital Solutions Corp) — none of the real $10.00 IPOs' former names match
SPAC_FORMER_RE = re.compile(r"(?i)\b(?:special purpose|gigcapital\d*|capital solutions corp|(?:capital|investment|"
                            r"development|holdings)\s+(?:corp\.?|corporation|co\.?)\s*(?:[ivx]+|\d+)\b)")


def _ov_value(po, key):
    v = po.get(key)
    return (v.get("value") if isinstance(v, dict) else v) if v is not None else None


def cik_of_deal(deal_id) -> int | None:
    """SECCIK from the archived Nasdaq overview for this deal (plain or gzipped JSON), else None."""
    if not deal_id:
        return None
    for p in (OV_DIR / f"{deal_id}.json", OV_DIR / f"{deal_id}.json.gz"):
        if not p.exists():
            continue
        raw = p.read_bytes()
        try:
            raw = gzip.decompress(raw)
        except OSError:
            pass
        try:
            po = ((json.loads(raw) or {}).get("data") or {}).get("poOverview") or {}
        except ValueError:
            return None
        v = str(_ov_value(po, "SECCIK") or "").strip()
        return int(v) if v.isdigit() and int(v) > 0 else None
    return None


def classify(row, sub) -> dict:
    """{cik, sic, former[], spac, why} for one US row from its submissions JSON."""
    former = [str(f.get("name") or "").strip() for f in (sub.get("formerNames") or []) if f.get("name")]
    sic = str(sub.get("sic") or "").strip()
    out = {"sic": sic or None, "former": former[:6], "spac": False, "why": None}
    try:
        ten = abs(float(row.get("issue_price")) - 10.0) < 1e-9
    except (TypeError, ValueError):
        ten = False
    if not ten:
        return out
    hit = next((n for n in former if hc.is_spac(n) or SPAC_FORMER_RE.search(n)), None)
    if hit:
        out.update(spac=True, why=f"former name {hit!r}")
    elif sic == "6770":
        out.update(spac=True, why="SIC 6770 (blank checks)")
    return out


def run(max_new=None, offline=False, log=print) -> dict:
    import build_earnings_ledger as bel                     # the SEC client: cache, rate limit, User-Agent
    rows = (json.loads((HIST / "us.json").read_text()) or {}).get("rows") or []
    prev = {}
    if OUT.exists():
        try:
            prev = (json.loads(OUT.read_text()) or {}).get("rows") or {}
        except ValueError:
            prev = {}
    edgar = bel.Edgar(rate=RATE, offline=offline)
    res, fetched, missing = {}, 0, 0
    for r in rows:
        if r.get("is_spac") or abs(float(r.get("issue_price") or 0) - 10.0) > 1e-9:
            continue                                            # only $10.00 rows not already SPACs matter
        cik = cik_of_deal(r.get("_deal_id"))
        if not cik:
            missing += 1
            continue
        rid = r["id"]
        if rid in prev and prev[rid].get("cik") == cik and max_new is not None and fetched >= max_new:
            res[rid] = prev[rid]
            continue
        try:
            raw = edgar.get(SUB_URL.format(cik=cik), f"submissions/CIK{cik:010d}.json")
            fetched += 1
            sub = json.loads(raw) if raw else {}
        except Exception as e:                                  # noqa: BLE001 — one company never stops the run
            log(f"  WARN {rid} CIK {cik}: {type(e).__name__}: {e}")
            if rid in prev:
                res[rid] = prev[rid]
            continue
        res[rid] = {"cik": cik, **classify(r, sub)}
    out = {"as_of": dt.date.today().isoformat(), "n": len(res), "n_spac": sum(1 for v in res.values() if v["spac"]),
           "rule": "offer exactly $10.00 AND (a former name passes ipo_hist_common.is_spac OR SIC 6770)", "rows": res}
    ic.atomic_write_json(OUT, out)
    log(f"ipo_us_sec_names: {len(res)} $10.00 US rows checked ({fetched} SEC reads, {missing} without a CIK) · "
        f"{out['n_spac']} merged SPACs found")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--max", type=int, default=None)
    ap.add_argument("--offline", action="store_true")
    a = ap.parse_args(argv)
    run(a.max, a.offline)
    return 0


if __name__ == "__main__":
    sys.exit(main())
