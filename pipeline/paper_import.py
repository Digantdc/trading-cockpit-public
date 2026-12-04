"""Import a paper book EXPORTED FROM A BROWSER into data/paper_trades.json.

    python3 pipeline/paper_import.py ~/Downloads/paper_trades_local.json
    python3 pipeline/paper_import.py ~/Downloads/paper_trades_local.json --dry-run

WHY THIS EXISTS (2026-08-18). The Paper Trades tab has two backing stores: on
localhost it writes data/paper_trades.json through serve_local.py's /api/paper, and
anywhere else — the Cloudflare site, a plain static preview — it falls back to the
browser's localStorage, because a static host cannot write a file.

The tab's own "⬆ Import from browser" button only bridges those two WITHIN ONE
ORIGIN. localStorage is per-origin, so a book built at markets.digantdc.com is
invisible to localhost:8799 and that button reports "no saved paper trades to
import" while the trades are plainly on screen at the other address. The supported
crossing is the tab's ⬇ Export button, which is what this script consumes.

Entries are matched on (symbol, entry_date) so re-running is safe: an import that
overlaps an existing book adds only what is new. Everything else about the book is
left alone — `removed` is untouched, and nothing is ever deleted, because a track
record you can quietly drop losers from proves nothing.

Re-run engine_paper.py afterwards (or just wait for the nightly run_all.sh) to score
them: W1-W4, To Date, alpha vs SPY, alpha vs sector, MFE/MAE and Range all fill in.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config

TRADES_JSON = config.DATA_DIR / "paper_trades.json"
KEEP = ("symbol", "entry_date", "name", "note", "target", "added")


def _entries(doc):
    """Accept every shape the tab has ever exported: {entries:[…]}, {rows:[…]}, […]."""
    if isinstance(doc, list):
        return doc
    for k in ("entries", "rows", "trades"):
        v = doc.get(k)
        if isinstance(v, list):
            return v
    raise SystemExit("could not find an entry list in that file "
                     f"(top-level keys: {sorted(doc)[:8]})")


def main():
    ap = argparse.ArgumentParser(description="merge an exported browser paper book")
    ap.add_argument("path", help="paper_trades_local.json from the tab's ⬇ Export")
    ap.add_argument("--dry-run", action="store_true", help="report, change nothing")
    a = ap.parse_args()

    incoming = _entries(json.loads(Path(a.path).expanduser().read_text()))
    book = json.loads(TRADES_JSON.read_text())
    book.setdefault("entries", [])
    have = {(e.get("symbol"), e.get("entry_date")) for e in book["entries"]}

    new, dupes, bad = [], 0, 0
    for e in incoming:
        sym = (e.get("symbol") or "").upper().strip()
        date = e.get("entry_date") or e.get("date")
        if not sym or not date:
            bad += 1
            continue
        if (sym, date) in have:
            dupes += 1
            continue
        row = {k: e[k] for k in KEEP if k in e and e[k] not in (None, "")}
        row["symbol"], row["entry_date"] = sym, date
        new.append(row)
        have.add((sym, date))

    print(f"{a.path}: {len(incoming)} entries — {len(new)} new, {dupes} already in the "
          f"book, {bad} unusable")
    if new:
        print("  + " + ", ".join(f"{r['symbol']}@{r['entry_date']}" for r in new))
    if a.dry_run:
        return print("dry run — nothing written")
    if not new:
        return print("nothing to do")

    book["entries"].extend(new)
    TRADES_JSON.write_text(json.dumps(book, indent=2))
    print(f"wrote {TRADES_JSON} — {len(book['entries'])} trades total")
    print("now score them:  python3 pipeline/engine_paper.py")


if __name__ == "__main__":
    main()
