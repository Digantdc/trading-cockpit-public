"""IPO history — US deal terms from Nasdaq's deal overview: shares outstanding, lock-up, quiet period, holder shares.

    python3 pipeline/ipo_us_overview.py                 # backfill every US non-SPAC deal since 2021 lacking one
    python3 pipeline/ipo_us_overview.py --max 40        # at most 40 requests this run
    python3 pipeline/ipo_us_overview.py --status        # counts, no network
    python3 pipeline/ipo_us_overview.py --extract-only  # rebuild the extract from the archive, no network

Source: GET https://api.nasdaq.com/api/ipo/overview/?dealId=<dealID> (ipo_hist_us.OVERVIEW_URL with the live
module's NASDAQ_HEADERS), the deal page behind nasdaq.com/market-activity/ipos. Each reply is archived forever
under data/ipo_history/raw/nasdaq_overview/<dealId>.json(.meta.json) by ipo_hist_common.cached_get — the same
files ipo_hist_us.flag_direct reads for its direct-listing check, so a deal is never asked for twice. The deal
ids come from the US history checkpoint (data/ipo_history/us.json, `_deal_id` of each Nasdaq calendar row).

Politeness: one request at a time, ≥ MIN_GAP_S between requests, one retry, and the ipo_common.Http breaker
(a 429 or two failures in a row leave the host alone for the rest of the run); biggest deals first, so a cut-short
run has the deals that move the dollar totals. Resumable by construction (archived = done).

Extract: data/ipo_history/us_overview.json = {"as_of", "n", "by_id": {row id: {deal_id, shares_out,
shares_offered, holder_shares, overallot, lockup_days, lockup_end, quiet_end, price, offer_usd, status}}},
rewritten every EXTRACT_EVERY requests and at the end. build_ipo_perf.py reads it (value at IPO = offer ×
shares_out, lock-up and quiet-period dates, secondary share of the deal = holder_shares ÷ shares_offered).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ipo_common as ic  # noqa: E402
import ipo_hist_common as hc  # noqa: E402

SRC = "nasdaq_overview"
OVERVIEW_URL = "https://api.nasdaq.com/api/ipo/overview/"
MIN_GAP_S = 1.2
EXTRACT_EVERY = 25


def extract_path() -> Path:
    return hc.HIST_DIR / "us_overview.json"


def _headers():
    import ipo_src_us as live
    return live.NASDAQ_HEADERS


def _val(po, k):
    x = (po or {}).get(k)
    return x.get("value") if isinstance(x, dict) else x


def _num(v) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        f = float(v)
    else:
        s = re.sub(r"[,$\s]", "", str(v))
        if not s or s in ("--", "-", "N/A", "NA"):
            return None
        try:
            f = float(s)
        except ValueError:
            return None
    return f if f > 0 else None


def _day(v) -> str | None:
    s = str(v or "").strip()
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", s)
    if not m:
        return None
    try:
        return dt.date(int(m.group(3)), int(m.group(1)), int(m.group(2))).isoformat()
    except ValueError:
        return None


def extract(po) -> dict | None:
    """data.poOverview of one deal -> the compact terms record (None when there is no overview)."""
    if not isinstance(po, dict) or not po:
        return None
    lock = _num(_val(po, "LockupPeriodNumberofDays"))
    out = {
        "deal_id": str(_val(po, "DealId") or "") or None,
        "shares_out": _num(_val(po, "SharesOutstanding")),
        "shares_offered": _num(_val(po, "SharesOffered")),
        "holder_shares": _num(_val(po, "ShareholderSharesOffered")),
        "overallot": _num(_val(po, "SharesOverAllotment")),
        "lockup_days": int(lock) if lock else None,
        "lockup_end": _day(_val(po, "LockupPeriodExpirationDate")),
        "quiet_end": _day(_val(po, "QuietPeriodExpirationDate")),
        "price": _num(_val(po, "ProposedSharePrice")),
        "offer_usd": _num(_val(po, "DollarValueOfSharesOffered")),
        "status": str(_val(po, "DealStatus") or "") or None,
    }
    for k in ("shares_out", "shares_offered", "holder_shares", "overallot", "offer_usd"):
        if out[k] is not None:
            out[k] = round(out[k])
    return out


def archived(deal_id) -> dict | None:
    """The archived overview of a deal (no network), or None."""
    p, _ = hc.raw_paths(SRC, deal_id, "json")
    d = ic._read_json(p) if p.exists() else None
    if not isinstance(d, dict):
        return None
    return ((d.get("data") or {}).get("poOverview")) if isinstance(d.get("data"), dict) else None


def us_rows(ck=None) -> list[dict]:
    ck = ck if ck is not None else (hc.read_checkpoint("US") or {})
    return [r for r in (ck.get("rows") or []) if isinstance(r, dict)]


def targets(rows, since=hc.SINCE) -> list[dict]:
    """Non-SPAC rows since `since` with a Nasdaq deal id, biggest deal first."""
    out = [r for r in rows if r.get("_deal_id") and not r.get("is_spac") and (r.get("list_date") or "") >= since]
    out.sort(key=lambda r: (-(r.get("deal_size_usd") or 0), r.get("list_date") or ""))
    return out


def build_extract(rows) -> dict:
    by_id = {}
    for r in rows:
        did = r.get("_deal_id")
        if not did:
            continue
        rec = extract(archived(did))
        if rec:
            rec["deal_id"] = rec.get("deal_id") or did
            by_id[r["id"]] = {k: v for k, v in rec.items() if v is not None}
    return {"as_of": hc.today(), "written_at": hc.now_iso(), "source": OVERVIEW_URL, "n": len(by_id),
            "by_id": by_id}


def write_extract(rows) -> dict:
    env = build_extract(rows)
    ic.atomic_write_json(extract_path(), env)
    return env


def read_extract() -> dict:
    d = ic._read_json(extract_path())
    return d if isinstance(d, dict) and isinstance(d.get("by_id"), dict) else {"by_id": {}}


def backfill(budget=None, since=hc.SINCE, http=None, log=print, ck=None) -> dict:
    """Fetch up to `budget` missing overviews (None = all), archive them, rewrite the extract."""
    rows = us_rows(ck)
    want = [r for r in targets(rows, since) if archived(r["_deal_id"]) is None]
    info = {"targets": len(targets(rows, since)), "missing": len(want), "requests": 0, "ok": 0, "empty": 0,
            "failed": 0}
    http = http or ic.Http(min_gap_s=MIN_GAP_S, max_requests=budget, offline=hc._offline())
    for i, r in enumerate(want):
        if budget is not None and info["requests"] >= budget:
            break
        try:
            resp = hc.cached_get(http, OVERVIEW_URL, SRC, r["_deal_id"], "json", headers=_headers(),
                                 params={"dealId": r["_deal_id"]})
        except ic.IpoFetchError as e:
            info["failed"] += 1
            info.setdefault("errors", []).append(f"{r['_deal_id']}: {e}"[:120])
            if http.hosts_down:
                log(f"  Nasdaq breaker tripped ({http.hosts_down}) — stopping; resume later")
                break
            continue
        if not resp.from_cache:
            info["requests"] += 1
        po = None
        if resp.ok:
            try:
                po = ((resp.json() or {}).get("data") or {}).get("poOverview")
            except (ValueError, AttributeError):
                po = None
        if po:
            info["ok"] += 1
        else:
            info["empty"] += 1
        if info["requests"] and info["requests"] % EXTRACT_EVERY == 0:
            write_extract(rows)
            log(f"  [{dt.datetime.now():%H:%M:%S}] overviews {i + 1}/{len(want)} ok {info['ok']} "
                f"empty {info['empty']} failed {info['failed']}")
    env = write_extract(rows)
    info["extract_n"] = env["n"]
    return info


def status(log=print) -> dict:
    rows = us_rows()
    t = targets(rows)
    have = sum(1 for r in t if archived(r["_deal_id"]) is not None)
    ex = read_extract()
    info = {"targets": len(t), "archived": have, "missing": len(t) - have, "extract_n": len(ex.get("by_id") or {}),
            "extract_written": ex.get("written_at")}
    log(f"ipo_us_overview status: {json.dumps(info)}")
    return info


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--max", type=int, default=None)
    ap.add_argument("--since", default=hc.SINCE)
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--extract-only", action="store_true")
    a = ap.parse_args(argv)
    if a.status:
        status()
        return 0
    if a.extract_only:
        env = write_extract(us_rows())
        print(f"wrote {extract_path()} n={env['n']}")
        return 0
    info = backfill(budget=a.max, since=a.since, log=lambda m: print(m, flush=True))
    print(f"ipo_us_overview done: {json.dumps(info)[:600]}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
