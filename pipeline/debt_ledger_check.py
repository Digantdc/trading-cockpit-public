#!/usr/bin/env python3
"""debt_ledger_check.py — validate the curated loan & facility ledger (data/debt_ledger/<SYM>.json).

The ledger is hand-researched by agent lanes from official filings and company releases (brief:
state/briefs/debt-ledger.md). Every lane runs this before it reports; build_debt.py merge refuses a file that fails.

    python3 pipeline/debt_ledger_check.py            # every file
    python3 pipeline/debt_ledger_check.py CRWV NBIS  # just these
Exit 1 when any file has an error (warnings never fail).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "data" / "debt_ledger"

TYPES = {"ddtl", "term_loan", "revolver", "senior_notes", "secured_notes", "convertible", "abs", "project_finance",
         "vendor_financing", "equipment_financing", "bridge_loan", "commercial_paper", "government_loan",
         "private_credit", "margin_loan", "lease_financing", "jv_financing", "preferred", "other"}
STATUS = {"active", "undrawn", "repaid", "refinanced", "announced", "off_balance"}
BORROWER = {"parent", "subsidiary", "spv", "jv", "partner"}
RECOURSE = {"recourse", "limited", "non_recourse", None}
BACKING = {"contract", "assets", "corporate", "government", None}
RATE_KIND = {"fixed", "floating", "mixed", "zero", None}
CONF = {"filed", "company", "reported"}
SRC_KIND = {"8-K", "10-Q", "10-K", "20-F", "6-K", "40-F", "S-1", "424B", "EX-10", "press", "ir", "rating", "law_firm",
            "news", "regulator", "exchange", "other"}
VERDICT = {"true", "partly", "false", "unverified"}
DATE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")
ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")
LOCAL = re.compile(r"/Users/|/private/|/tmp/|~/|\\\\")
REQ_TOP = ("sym", "name", "as_of", "summary", "facilities")
REQ_FAC = ("id", "name", "type", "status", "borrower_kind", "ccy", "src", "conf")


def _num(v):
    return v is None or (isinstance(v, (int, float)) and not isinstance(v, bool))


def check(doc, fname):
    errs, warns = [], []
    e = errs.append
    w = warns.append
    for k in REQ_TOP:
        if k not in doc:
            e(f"missing top-level '{k}'")
    if doc.get("sym") and Path(fname).stem != doc["sym"].replace("/", "_"):
        e(f"file name {fname} does not match sym {doc['sym']}")
    for k in ("as_of", "period"):
        if doc.get(k) is not None and not DATE.match(str(doc[k])):
            e(f"{k} not ISO: {doc[k]}")
    s = doc.get("summary") or ""
    if len(s) > 420:
        w(f"summary is {len(s)} chars (aim <= 300)")
    if LOCAL.search(json.dumps(doc)):
        e("a local file path appears in the file")
    seen = set()
    for i, f in enumerate(doc.get("facilities") or []):
        at = f"facility[{i}] {f.get('id', '?')}"
        for k in REQ_FAC:
            if k not in f or f[k] in ("", []):
                e(f"{at}: missing '{k}'")
        if f.get("id"):
            if not ID.match(f["id"]):
                e(f"{at}: id must be kebab-case a-z0-9-")
            if f["id"] in seen:
                e(f"{at}: duplicate id")
            seen.add(f["id"])
        for k, allowed in (("type", TYPES), ("status", STATUS), ("borrower_kind", BORROWER), ("conf", CONF)):
            if f.get(k) is not None and f.get(k) not in allowed:
                e(f"{at}: {k}={f.get(k)!r} not in {sorted(allowed)}")
        for k, allowed in (("recourse", RECOURSE), ("backing_kind", BACKING), ("rate_kind", RATE_KIND)):
            if f.get(k) not in allowed:
                e(f"{at}: {k}={f.get(k)!r} not in {sorted(x for x in allowed if x)} or null")
        for k in ("commit_m", "drawn_m", "spread_bp", "fixed_pct", "eff_rate_pct", "undrawn_fee_bp"):
            if not _num(f.get(k)):
                e(f"{at}: {k} must be a number or null")
        for k in ("signed", "maturity", "drawn_asof", "draw_until"):
            if f.get(k) is not None and not DATE.match(str(f[k])):
                e(f"{at}: {k} not ISO (YYYY, YYYY-MM or YYYY-MM-DD): {f[k]}")
        if isinstance(f.get("spread_bp"), (int, float)) and not 0 <= f["spread_bp"] <= 2500:
            e(f"{at}: spread_bp {f['spread_bp']} outside 0..2500 — basis points, not percent?")
        for k in ("fixed_pct", "eff_rate_pct"):
            if isinstance(f.get(k), (int, float)) and not 0 <= f[k] <= 40:
                e(f"{at}: {k} {f[k]} outside 0..40 — percent, not a fraction?")
        if isinstance(f.get("commit_m"), (int, float)) and isinstance(f.get("drawn_m"), (int, float)) \
                and f["drawn_m"] > f["commit_m"] * 1.15 and f.get("type") not in ("vendor_financing", "other"):
            w(f"{at}: drawn {f['drawn_m']} > committed {f['commit_m']}")
        if f.get("drawn_m") is not None and not f.get("drawn_asof"):
            e(f"{at}: drawn_m needs drawn_asof")
        if f.get("rate_kind") == "floating" and not f.get("base"):
            w(f"{at}: floating rate without a base (SOFR, EURIBOR, ...)")
        if f.get("ccy") and not re.match(r"^[A-Z]{3}$", f["ccy"]):
            e(f"{at}: ccy must be an ISO code")
        srcs = f.get("src") or []
        if not isinstance(srcs, list):
            e(f"{at}: src must be a list")
            srcs = []
        for j, sr in enumerate(srcs):
            if not isinstance(sr, dict) or not str(sr.get("url", "")).startswith("https://"):
                e(f"{at}: src[{j}] needs an https url")
                continue
            if sr.get("kind") not in SRC_KIND:
                e(f"{at}: src[{j}].kind={sr.get('kind')!r} not in {sorted(SRC_KIND)}")
            if sr.get("date") and not DATE.match(str(sr["date"])):
                e(f"{at}: src[{j}].date not ISO")
        kinds = {sr.get("kind") for sr in srcs if isinstance(sr, dict)}
        if f.get("conf") == "filed" and not kinds & {"8-K", "10-Q", "10-K", "20-F", "6-K", "40-F", "S-1", "424B",
                                                     "EX-10", "regulator", "exchange"}:
            e(f"{at}: conf=filed needs a filing source (8-K/10-Q/10-K/20-F/6-K/EX-10/regulator/exchange)")
        if f.get("conf") == "reported" and not f.get("notes"):
            w(f"{at}: conf=reported — say in notes what is not confirmed by the company")
    for i, c in enumerate(doc.get("claims") or []):
        if c.get("verdict") not in VERDICT:
            e(f"claims[{i}]: verdict must be one of {sorted(VERDICT)}")
        if not c.get("claim") or not c.get("finding"):
            e(f"claims[{i}]: needs claim + finding")
    if not doc.get("facilities"):
        w("no facilities listed")
    return errs, warns


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    files = [LEDGER / f"{s.upper()}.json" for s in argv] if argv else sorted(LEDGER.glob("*.json"))
    bad = 0
    for p in files:
        if not p.exists():
            print(f"{p.name}: MISSING")
            bad += 1
            continue
        try:
            doc = json.loads(p.read_text())
        except json.JSONDecodeError as ex:
            print(f"{p.name}: JSON error {ex}")
            bad += 1
            continue
        errs, warns = check(doc, p.name)
        n = len(doc.get("facilities") or [])
        print(f"{p.name}: {n} facilities, {len(errs)} error(s), {len(warns)} warning(s)")
        for x in errs:
            print("   ERROR", x)
        for x in warns:
            print("   warn ", x)
        bad += bool(errs)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
