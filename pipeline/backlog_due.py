#!/usr/bin/env python3
"""backlog_due.py — which counterparty-ledger rows need fresh research (Backlog tab, 2026-10-19).

A ledger row is DUE when (cadence set 2026-10-19 from the reporting calendar — 69% of ledger companies report inside
one 4-week window each quarter, so research follows the reports, not the clock):
  1. the company has reported a quarter newer than the figure the ledger holds — TradingView's latest reported
     quarter-end (`qe`, Financials shards web/data/fin/*.json, refreshed daily by fetch_financials.py) is more than
     10 days after the row's as_of;
  2. (AI-infrastructure groups, US filers) it filed an 8-K with item 1.01 "material definitive agreement" since its
     last research — neocloud leases and compute contracts are announced that way between earnings; for defence and
     industrials those 8-Ks are mostly debt, so they are not used there (SEC submissions, one cached call per company);
  3. private companies: PRIVATE_DAYS since their last research.
Runs nightly in the close job (no LLM); the scheduled Claude task researches only what is due.

Writes state/backlog/due.json (summary + the next expected reports) and, when rows are due, chunk files
state/backlog/due_chunk_<k>.json holding the CURRENT rows for a research agent to update
(brief: state/briefs/backlog-refresh.md; output: state/backlog/ledger_r<YYYYMMDD>_<k>.json).

Usage: python3 pipeline/backlog_due.py [--chunk 20] [--max-chunks 2]     exit 0 always; prints a one-line verdict
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from build_earnings_ledger import Edgar, load_cik_map, load_fin  # noqa: E402

LEDGER = ROOT / "data" / "backlog_ledger.json"
OUTDIR = ROOT / "state" / "backlog"
RESEARCHED = "2026-10-19"          # the base lanes' research date (rows without a `refreshed` stamp)
PRIVATE_DAYS = 30
SLACK_DAYS = 10
DEAL_GROUPS = {"gpu_cloud", "campus_host", "hyperscaler", "chip_supplier", "power_infra"}
SUB_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"


def deals_since(rows, sym_of, last_of):
    """{id: latest 8-K item-1.01 filing date after the row's last research} for US AI-infrastructure rows."""
    out = {}
    try:
        edgar = Edgar(cache_dir=ROOT / "data" / "backlog_cache")
        cik_of = load_cik_map(edgar)
    except Exception as e:                                   # noqa: BLE001 — the trigger is optional
        print(f"backlog_due: 8-K trigger skipped ({str(e)[:80]})")
        return out
    for rid, r in rows.items():
        sym = sym_of(rid, r)
        if r.get("group") not in DEAL_GROUPS or not sym or "." in sym or sym not in cik_of:
            continue
        try:
            js = edgar.get_json(SUB_URL.format(cik=cik_of[sym]), f"sub/CIK{cik_of[sym]:010d}.json", 12 * 3600) or {}
        except Exception:                                    # noqa: BLE001
            continue
        rec = (js.get("filings") or {}).get("recent") or {}
        forms, dates, items = rec.get("form") or [], rec.get("filingDate") or [], rec.get("items") or []
        since = last_of(rid, r).isoformat()
        hits = [dates[i] for i in range(min(len(forms), len(dates), len(items)))
                if forms[i] in ("8-K", "8-K/A") and "1.01" in str(items[i] or "") and str(dates[i]) > since]
        if hits:
            out[rid] = max(hits)
    return out


def d(s):
    try:
        return dt.date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--chunk", type=int, default=20)
    ap.add_argument("--max-chunks", type=int, default=2)
    ap.add_argument("--no-deals", action="store_true", help="skip the 8-K item 1.01 trigger (no network)")
    a = ap.parse_args(argv)
    today = dt.date.today()
    rows = (json.loads(LEDGER.read_text()).get("rows") or {}) if LEDGER.exists() else {}
    sym_of = lambda rid, r: r.get("sym") or (None if rid.startswith("priv:") or r.get("listed") is False else rid)  # noqa: E731
    fin = load_fin([s_ for rid, r in rows.items() if (s_ := sym_of(rid, r))])
    due, upcoming = [], []
    last_of = lambda rid, r: d(r.get("refreshed")) or d(RESEARCHED)                     # noqa: E731
    deals = deals_since(rows, sym_of, last_of) if not a.no_deals else {}
    for rid, r in rows.items():
        sym = sym_of(rid, r)
        last = d(r.get("refreshed")) or d(RESEARCHED)
        as_of = d(r.get("as_of"))
        if not sym:
            if (today - last).days >= PRIVATE_DAYS:
                due.append({"id": rid, "name": r.get("name"), "why": f"private: last researched {last}"})
            continue
        f = fin.get(sym) or {}
        qe, rel, nxt = d(f.get("qe")), d(f.get("rel")), d(f.get("nxt"))
        if qe and as_of and qe > as_of + dt.timedelta(days=SLACK_DAYS) and (rel is None or rel > last - dt.timedelta(days=3)):
            due.append({"id": rid, "name": r.get("name"), "why": f"reported quarter to {qe} (release {rel}); ledger holds {as_of}"})
        elif rid in deals:
            due.append({"id": rid, "name": r.get("name"), "why": f"8-K material agreement filed {deals[rid]} (after research {last})"})
        elif not f and nxt is None and as_of and (today - as_of).days > 120:
            due.append({"id": rid, "name": r.get("name"), "why": f"no TradingView dates; figure is {(today - as_of).days} days old"})
        elif nxt and nxt >= today:
            upcoming.append({"id": rid, "name": r.get("name"), "next": nxt.isoformat()})
    upcoming.sort(key=lambda x: x["next"])
    for old in OUTDIR.glob("due_chunk_*.json"):
        old.unlink()
    chunks = [due[i:i + a.chunk] for i in range(0, len(due), a.chunk)][: a.max_chunks]
    for k, ch in enumerate(chunks, 1):
        (OUTDIR / f"due_chunk_{k}.json").write_text(json.dumps([rows[x["id"]] for x in ch], indent=1, ensure_ascii=False))
    summary = {"checked": dt.datetime.now().isoformat(timespec="seconds"), "n_rows": len(rows), "n_due": len(due),
               "chunks": [f"due_chunk_{k}.json" for k in range(1, len(chunks) + 1)],
               "due": due, "next_reports": upcoming[:15]}
    (OUTDIR / "due.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False))
    nxt = ", ".join(f"{u['id']} {u['next'][5:]}" for u in upcoming[:6])
    print(f"backlog_due: {len(due)} of {len(rows)} ledger rows due"
          + (f" → {len(chunks)} chunk file(s) in state/backlog/" if chunks else "")
          + (f" · next reports: {nxt}" if nxt else ""))
    for x in due[: a.chunk * a.max_chunks]:
        print(f"  {x['id']:<16} {x['why']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
