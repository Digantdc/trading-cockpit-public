#!/usr/bin/env python3
"""sec_filing_text.py — plain-text copies of a company's SEC financing filings, for the debt-ledger research lanes.

For one ticker (or CIK) it saves, under data/sec_text/<SYM>/:
  * every 8-K / 8-K/A of the last N months that carries Item 1.01 (material agreement) or Item 2.03 (a new direct
    financial obligation) — the primary document plus any EX-99.x press release and EX-10.x credit agreement header
    (first 60k characters of an exhibit; credit agreements run to 300 pages);
  * the latest 10-Q and 10-K (or 20-F / 40-F) primary document, whole, so the Debt note can be grepped.
Files are text (HTML stripped), named <filed>_<form>_<accession>[_<exhibit>].txt, plus an index.json listing each
file with its SEC URL. Already-saved accessions are never refetched.

Uses the cached Edgar client from build_earnings_ledger (SEC_CONTACT in the User-Agent) at 1.5 req/s, so several
research lanes plus a crawl stay under SEC's 10 req/s per address.

    python3 pipeline/sec_filing_text.py CRWV [--months 30] [--no-periodic]
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from build_earnings_ledger import Edgar, load_cik_map, norm_us  # noqa: E402

ROOT = HERE.parent
OUT = ROOT / "data" / "sec_text"
FIN_ITEMS = {"1.01", "2.03", "2.04", "1.02"}
PERIODIC = ("10-Q", "10-K", "20-F", "40-F")


def to_text(raw: bytes) -> str:
    s = raw.decode("utf-8", "replace")
    s = re.sub(r"(?is)<(script|style|ix:header)[^>]*>.*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d|table)>", "\n", s)
    s = re.sub(r"(?i)</t[dh]>", " | ", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s).replace("\xa0", " ")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n\n", s)
    return s.strip()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("who", help="ticker (US listing) or CIK number")
    ap.add_argument("--months", type=int, default=30)
    ap.add_argument("--no-periodic", action="store_true", help="skip the latest 10-Q / 10-K")
    a = ap.parse_args(argv)
    ed = Edgar(rate=1.5)   # research lanes run side by side with the build_debt crawl: SEC caps the IP at 10/s
    if a.who.isdigit():
        cik, sym = int(a.who), a.who
    else:
        sym = a.who.upper()
        cik = load_cik_map(ed).get(norm_us(sym))
        if not cik:
            print(f"no CIK for {sym} in SEC company_tickers.json", file=sys.stderr)
            return 2
    sub = ed.get_json(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", f"submissions/CIK{cik:010d}", 6 * 3600)
    rec = sub["filings"]["recent"]
    n = len(rec["form"])
    rows = [{k: rec[k][i] for k in ("form", "accessionNumber", "filingDate", "primaryDocument", "items", "reportDate")}
            for i in range(n)]
    cutoff = (dt.date.today() - dt.timedelta(days=31 * a.months)).isoformat()
    want = [r for r in rows if r["form"] in ("8-K", "8-K/A") and r["filingDate"] >= cutoff
            and FIN_ITEMS & set((r["items"] or "").split(","))]
    if not a.no_periodic:
        for f in PERIODIC:
            hit = next((r for r in rows if r["form"] == f), None)
            if hit:
                want.append(hit)
    out = OUT / sym
    out.mkdir(parents=True, exist_ok=True)
    idx_p = out / "index.json"
    idx = json.loads(idx_p.read_text()) if idx_p.exists() else {"sym": sym, "cik": cik, "files": []}
    have = {f["acc"] for f in idx["files"]}
    for r in want:
        acc = r["accessionNumber"]
        if acc in have:
            continue
        base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/"
        dirj = ed.get_json(base + "index.json", f"archives/{cik}/{acc}/index", None) or {}
        items = [i["name"] for i in dirj.get("directory", {}).get("item", [])]
        docs = [(r["primaryDocument"], None)]
        if r["form"].startswith("8-K"):
            for nm in items:
                low = nm.lower()
                if nm == r["primaryDocument"] or not low.endswith((".htm", ".html", ".txt")):
                    continue
                m = re.search(r"ex(?:hibit)?[-_]?((?:99|10)(?:[._]?\d+)*)", low)
                if m:
                    tag = "ex" + re.sub(r"\D", "", m.group(1))
                    while any(t == tag for _, t in docs):
                        tag += "b"
                    docs.append((nm, tag))
        for nm, tag in docs:
            raw = ed.get(base + nm, f"archives/{cik}/{acc}/{nm}", None, kind="text")
            if raw is None:
                continue
            txt = to_text(raw)
            if tag and tag.startswith("ex10"):
                txt = txt[:60000]
            fn = f"{r['filingDate']}_{r['form'].replace('/', '')}_{acc}{'_' + tag if tag else ''}.txt"
            (out / fn).write_text(txt)
            idx["files"].append({"acc": acc, "form": r["form"], "filed": r["filingDate"], "period": r.get("reportDate"),
                                 "items": r["items"], "file": fn, "url": base + nm, "chars": len(txt)})
            print(f"{fn}  {len(txt):>8} chars  {base + nm}")
    idx["files"].sort(key=lambda f: (f["filed"], f["file"]), reverse=True)
    idx_p.write_text(json.dumps(idx, indent=1))
    print(f"{sym}: {len(idx['files'])} files in {out.relative_to(ROOT)}  (requests {ed.stats.get('requests', 0)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
