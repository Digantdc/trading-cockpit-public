#!/usr/bin/env python3
"""build_company_guidance.py — company guidance for Competitor Analysis ▸ Financials ▸ Outlook (2026-10-01).

The company's OWN outlook (next quarter / fiscal year), written by researcher agents from the official
release or filing — brief: state/briefs/guidance.md — and merged into web/data/company_guidance.json.
Same model as the business profiles (build_company_profiles.py): plan → agents → merge → deploy.

  plan  --list FILE [--size 35] [--start 1]   symbols (one per line / whitespace / commas; "NSE:X" → X.NS,
                                              "NASDAQ:X" → X) → state/guidance/batches/gNN.json
  merge                                       state/guidance/out/*.jsonl → web/data/company_guidance.json
  status                                      batches, lines written, symbols still missing (for a resumed run)

Output shape: {"as_of", "n", "n_none", "rows": {sym: {asof, period, kind, src, items:[{m,p,lo,hi,u,t}],
note, none, conf, batch}}}. The newest `asof` wins when a symbol appears twice.
"""
import argparse
import csv
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402

ROOT = config.ROOT
BATCH_DIR = ROOT / "state" / "guidance" / "batches"
OUT_DIR = ROOT / "state" / "guidance" / "out"
WEB_OUT = config.WEB_DATA_DIR / "company_guidance.json"
TV_PREFIX = {"NSE": ".NS", "BSE": ".BO", "NASDAQ": "", "NYSE": "", "AMEX": "", "TSE": ".T", "HKEX": ".HK",
             "KRX": ".KS", "TWSE": ".TW", "TPEX": ".TWO", "SGX": ".SI", "LSE": ".L", "XETR": ".DE", "TSX": ".TO"}
KINDS = {"press release", "filing", "results deck", "call", "AGM", "profit warning", "other"}


def universe():
    rows = {}
    with open(config.UNIVERSE_CSV, newline="") as f:
        for r in csv.DictReader(f):
            if r.get("symbol"):
                rows[r["symbol"]] = r
    return rows


def norm_symbol(tok, uni):
    tok = tok.strip().strip(",;").upper()
    if not tok or tok.startswith("#"):
        return None
    if ":" in tok:
        ex, t = tok.split(":", 1)
        if ex not in TV_PREFIX:
            return None
        if ex == "HKEX":
            t = t.zfill(4)
        tok = t.replace("_", "-") + TV_PREFIX[ex]
    if tok in uni:
        return tok
    alt = tok.replace(".", "-")
    return alt if alt in uni else None


def cmd_plan(a):
    uni = universe()
    toks = re.split(r"[\s,]+", Path(a.list).read_text())
    syms, seen = [], set()
    for t in toks:
        s = norm_symbol(t, uni)
        if s and s not in seen:
            seen.add(s)
            syms.append(s)
    skipped = [t for t in toks if t.strip() and not norm_symbol(t, uni)]
    BATCH_DIR.mkdir(parents=True, exist_ok=True)
    n = a.start
    for i in range(0, len(syms), a.size):
        rows = [{"s": s, "name": uni[s].get("name"), "market": uni[s].get("region"),
                 "sector": uni[s].get("sector"), "industry": uni[s].get("industry")} for s in syms[i:i + a.size]]
        (BATCH_DIR / f"g{n:02d}.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
        print(f"g{n:02d}.json  {len(rows)} companies  ({rows[0]['s']} … {rows[-1]['s']})")
        n += 1
    print(f"planned {len(syms)} companies in {n - a.start} batches; not in the universe (skipped): {len(skipped)}"
          + (f" e.g. {' '.join(skipped[:12])}" if skipped else ""))


def parse_line(line):
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    line = line.rstrip(",")
    line = re.sub(r",\s*([}\]])", r"\1", line)          # trailing commas inside
    try:
        o = json.loads(line)
    except json.JSONDecodeError:
        return None
    return o if isinstance(o, dict) and o.get("s") else None


def clean_item(it):
    if not isinstance(it, dict) or not it.get("m"):
        return None
    def f(v):
        try:
            return None if v is None else float(v)
        except (TypeError, ValueError):
            return None
    lo, hi = f(it.get("lo")), f(it.get("hi"))
    if lo is not None and hi is not None and lo > hi:
        lo, hi = hi, lo
    return {"m": str(it["m"])[:60], "p": str(it.get("p") or "")[:30], "lo": lo, "hi": hi,
            "u": str(it.get("u") or "other")[:8], "t": str(it.get("t") or "")[:120]}


def cmd_merge(a):
    uni = universe()
    rows, bad, n_lines = {}, 0, 0
    for p in sorted(OUT_DIR.glob("g*.jsonl")):
        batch = p.stem
        for line in p.read_text().splitlines():
            if not line.strip():
                continue
            n_lines += 1
            o = parse_line(line)
            if not o:
                bad += 1
                continue
            s = str(o["s"]).strip()
            if s not in uni:
                bad += 1
                continue
            items = [clean_item(it) for it in (o.get("items") or [])]
            items = [it for it in items if it][:8]
            rec = {
                "asof": str(o.get("asof") or "")[:10], "period": str(o.get("period") or "")[:40],
                "kind": o.get("kind") if o.get("kind") in KINDS else "other",
                "src": str(o.get("src") or "")[:300] if str(o.get("src") or "").startswith("http") else "",
                "items": items, "note": str(o.get("note") or "")[:220],
                "none": bool(o.get("none")) or not items, "conf": o.get("conf") if o.get("conf") in ("h", "m", "l") else "m",
                "batch": batch,
            }
            if "yahoo" in rec["src"].lower():          # house rule: never a Yahoo source
                rec["src"] = ""
            prev = rows.get(s)
            if prev is None or (rec["asof"] or "") >= (prev["asof"] or ""):
                rows[s] = rec
    out = {"as_of": dt.date.today().isoformat(), "n": len(rows), "n_none": sum(1 for r in rows.values() if r["none"]),
           "note": "Company guidance written from official releases and filings by research agents; "
                   "Street estimates on the page come from TradingView and are shown separately.",
           "rows": dict(sorted(rows.items()))}
    WEB_OUT.write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False))
    print(f"merged {len(rows)} companies ({out['n_none']} with no guidance) from {n_lines} lines, {bad} rejected → {WEB_OUT}")


def cmd_status(a):
    done = {}
    for p in sorted(OUT_DIR.glob("g*.jsonl")):
        for line in p.read_text().splitlines():
            o = parse_line(line)
            if o:
                done.setdefault(p.stem, set()).add(str(o["s"]))
    for p in sorted(BATCH_DIR.glob("g*.json")):
        syms = [r["s"] for r in json.loads(p.read_text())]
        have = done.get(p.stem, set())
        missing = [s for s in syms if s not in have]
        print(f"{p.stem}: {len(have)}/{len(syms)} done" + (f"  missing: {' '.join(missing[:15])}{' …' if len(missing) > 15 else ''}" if missing else ""))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan"); p.add_argument("--list", required=True); p.add_argument("--size", type=int, default=35); p.add_argument("--start", type=int, default=1)
    sub.add_parser("merge"); sub.add_parser("status")
    a = ap.parse_args()
    {"plan": cmd_plan, "merge": cmd_merge, "status": cmd_status}[a.cmd](a)


if __name__ == "__main__":
    main()
