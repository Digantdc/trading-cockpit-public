"""IPO history — fetch orchestrator: runs ipo_hist_<cc>.py per market and checkpoints each one.

    python3 pipeline/ipo_hist_fetch.py                     # full backfill 2021-01-01 -> today, every market
    python3 pipeline/ipo_hist_fetch.py --only us,jp,hk     # some markets
    python3 pipeline/ipo_hist_fetch.py --recent 2          # nightly: refetch this month and last, merge
    python3 pipeline/ipo_hist_fetch.py --offline           # no network: re-parse the raw archive
    python3 pipeline/ipo_hist_fetch.py --status            # print the checkpoints' market x year counts

Modules are discovered by name (ipo_hist_us, _in, _hk, _jp, _tw, _kr, _cn); each exposes
fetch(since, until, budget) -> list[row] and SOURCE {"id","label","url","market"}. A missing module, an
import error, an exception or zero rows is a WARN line and that market keeps its last checkpoint —
never fatal. After each module the market's checkpoint data/ipo_history/<cc>.json is written at once,
so an interruption loses at most the market in flight. Rows are merged into the existing checkpoint
(ipo_hist_common.dedupe_listings: tonight's values win, an earlier fetch's fields fill blanks, a row
only the checkpoint has is kept) — --replace drops the old rows of the refetched window instead.
Rows failing ipo_hist_common.validate_row are dropped and counted.
Exit status 0 unless --strict and a module failed.
"""
from __future__ import annotations

import argparse
import importlib
import json
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ipo_hist_common as hc  # noqa: E402

ORDER = ("us", "in", "hk", "jp", "tw", "kr", "cn")
DEFAULT_BUDGET = {"us": 120, "jp": 40, "hk": 40}
DEFAULT_BUDGET_OTHER = 200


def load_module(cc, importer=None):
    """(module | None, why). A module without fetch() counts as missing."""
    name = f"ipo_hist_{cc}"
    importer = importer or importlib.import_module
    try:
        mod = importer(name)
    except ModuleNotFoundError as e:
        if getattr(e, "name", None) == name:
            return None, "module not written yet"
        return None, f"import error: {e}"
    except Exception as e:                            # noqa: BLE001 — a broken module is skipped
        return None, f"import error: {type(e).__name__}: {e}"
    if not callable(getattr(mod, "fetch", None)):
        return None, "module has no fetch()"
    return mod, ""


def _source_of(mod, cc) -> dict:
    s = dict(getattr(mod, "SOURCE", None) or {})
    s.setdefault("id", f"{cc}_hist")
    s.setdefault("label", s.get("name") or s["id"])
    s.setdefault("url", None)
    s.setdefault("market", hc.MARKET_NAMES.get(cc.upper()))
    return {k: s.get(k) for k in ("id", "label", "url", "market")}


def clean_rows(rows, cc, log) -> tuple[list[dict], int]:
    good, bad = [], 0
    for r in rows or []:
        if not isinstance(r, dict):
            bad += 1
            continue
        r = hc.new_row(**{k: v for k, v in r.items() if k in hc.COLS or str(k).startswith("_")})
        if r.get("cc") != cc.upper():
            bad += 1
            continue
        probs = hc.validate_row(r)
        if probs:
            bad += 1
            if bad <= 3:
                log(f"  drop {r.get('id')}: {'; '.join(probs)[:160]}")
            continue
        good.append(r)
    return good, bad


def run_market(cc, since, until, budget, replace=False, importer=None, log=print) -> dict:
    """Fetch one market, merge into its checkpoint, write it. Returns a status dict (never raises)."""
    t0 = time.monotonic()
    mod, why = load_module(cc, importer)
    prev = hc.read_checkpoint(cc)
    status = {"cc": cc.upper(), "ok": False, "rows": len(prev["rows"]) if prev else 0, "new": 0, "dropped": 0,
              "note": "", "seconds": 0.0}
    if mod is None:
        status["note"] = why
        log(f"WARN {cc}: skipped — {why}; checkpoint kept ({status['rows']} rows)")
        return status
    source = _source_of(mod, cc)
    try:
        got = mod.fetch(since, until, budget)
    except Exception as e:                            # noqa: BLE001 — one market never stops the others
        status["note"] = f"{type(e).__name__}: {e}"[:200]
        log(f"WARN {cc}: fetch failed — {status['note']}; checkpoint kept ({status['rows']} rows)")
        if "--debug" in sys.argv:
            traceback.print_exc()
        _mark_failed(cc, prev, source, status["note"])
        return status
    rows, dropped = clean_rows(got, cc, log)
    status["dropped"] = dropped
    if not rows:
        status["note"] = "0 valid rows"
        log(f"WARN {cc}: 0 valid rows ({dropped} dropped); checkpoint kept ({status['rows']} rows)")
        _mark_failed(cc, prev, source, status["note"])
        return status
    old = (prev or {}).get("rows") or []
    if replace:
        old = [r for r in old if not hc.in_window(r.get("list_date"), since, until)]
    merged = hc.dedupe_listings(old + rows)
    info = getattr(mod, "LAST_INFO", None)
    src = dict(source, rows=len(merged), ok=True, asof=hc.today(), fetched=len(rows), window=[since, until],
               note=_note(info))
    full_since = min([since] + [(prev or {}).get("since") or since])
    hc.write_checkpoint(cc, merged, src, since=full_since, until=until)
    status.update(ok=True, rows=len(merged), new=len(merged) - len(old), seconds=round(time.monotonic() - t0, 1),
                  note=src["note"])
    log(f"OK   {cc}: {len(rows)} fetched, {len(merged)} in checkpoint ({status['new']:+d}), {dropped} dropped, "
        f"{status['seconds']}s")
    return status


def _note(info) -> str:
    if not isinstance(info, dict):
        return ""
    keep = {k: v for k, v in info.items() if k in ("requests", "errors", "months_failed", "technical",
                                                    "introductions", "skipped") and v}
    return json.dumps(keep, default=str)[:300] if keep else ""


def _mark_failed(cc, prev, source, why):
    """Keep the rows; record the failure on the checkpoint's source block."""
    if not prev:
        return
    src = dict(prev.get("source") or source)
    src.update(ok=False, failed_at=hc.now_iso(), error=why)
    hc.write_checkpoint(cc, prev["rows"], src, since=prev.get("since") or hc.SINCE, until=prev.get("until"))


def status_table(log=print):
    rows = []
    for cc in ORDER:
        ck = hc.read_checkpoint(cc)
        if ck:
            rows.extend(ck["rows"])
            s = ck.get("source") or {}
            log(f"{cc}: {ck['n']:>5} rows  as_of {ck.get('as_of')}  ok={s.get('ok')}  {s.get('label') or ''}")
        else:
            log(f"{cc}: no checkpoint")
    if rows:
        hc.print_year_table(rows)
    return rows


def main(argv=None, importer=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--only", default="", help="comma list of market codes (us,in,hk,jp,tw,kr,cn)")
    ap.add_argument("--since", default=hc.SINCE)
    ap.add_argument("--until", default=None)
    ap.add_argument("--recent", type=int, default=0, help="refetch only the last N months (nightly)")
    ap.add_argument("--offline", action="store_true", help="no network: modules re-parse the raw archive")
    ap.add_argument("--budget", type=int, default=0, help="request budget per market (0 = module default)")
    ap.add_argument("--replace", action="store_true", help="drop the checkpoint's rows inside the window first")
    ap.add_argument("--status", action="store_true", help="print the checkpoints and exit")
    ap.add_argument("--strict", action="store_true", help="exit 1 when any market failed")
    ap.add_argument("--debug", action="store_true")
    a = ap.parse_args(argv)
    if a.status:
        status_table()
        return 0
    if a.offline:
        hc.OFFLINE = True
    until = a.until or hc.today()
    since = hc.months_back(a.recent, until) if a.recent else a.since
    want = [c.strip().lower() for c in a.only.split(",") if c.strip()] or list(ORDER)
    unknown = [c for c in want if c not in ORDER]
    if unknown:
        print(f"WARN unknown market code(s) {unknown} ignored")
    want = [c for c in ORDER if c in want]
    print(f"ipo_hist_fetch {since} -> {until}  markets {','.join(want)}"
          f"{'  OFFLINE' if a.offline else ''}{'  recent=' + str(a.recent) if a.recent else ''}", flush=True)
    results = []
    for cc in want:
        budget = a.budget or DEFAULT_BUDGET.get(cc, DEFAULT_BUDGET_OTHER)
        results.append(run_market(cc, since, until, budget, replace=a.replace, importer=importer,
                                  log=lambda m: print(m, flush=True)))
    print("—" * 60)
    status_table()
    failed = [r["cc"] for r in results if not r["ok"]]
    if failed:
        print(f"WARN markets not refreshed: {','.join(failed)}")
    return 1 if (a.strict and failed) else 0


if __name__ == "__main__":
    sys.exit(main())
