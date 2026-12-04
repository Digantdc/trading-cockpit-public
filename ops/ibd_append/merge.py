#!/usr/bin/env python3
"""Merge lane_*.json (from parallel curation lanes) into data/ibd_emails.json, append-only.

  merge.py <scratch dir> --dry   validate only
  merge.py <scratch dir>         validate, md5-guard, write (round-trips byte-for-byte)
"""
import datetime as dt
import glob
import hashlib
import json
import sys

import pyarrow.dataset as ds

from pathlib import Path

ROOT = str(Path(__file__).resolve().parents[2])
F = f"{ROOT}/data/ibd_emails.json"
SCR = next((a for a in sys.argv[1:] if not a.startswith("--")), None) or sys.exit("usage: merge.py <scratch dir with lane_*.json> [--dry]")
ORDER = ["email_date", "section", "symbol", "name", "buy_point", "buy_zone_hi", "alt_entry", "pattern",
         "stage", "state", "comp", "rs", "eps", "ad_rating", "atr21_pct", "note"]
STATES = {"bases": {"broke_out", "in_buy_zone", "approaching", "extended", "back_below"},
          "breakdowns": {"below_50dma", "below_21ema", "below_10wk", "below_200dma", "sell_rule_7pct",
                         "round_trip", "approaching"}}

raw = open(F, "rb").read()
md5 = hashlib.md5(raw).hexdigest()
d = json.loads(raw)
assert (json.dumps(d, indent=1, ensure_ascii=True) + "\n").encode() == raw, "file does not round-trip"

lanes = sorted(glob.glob(f"{SCR}/lane_*.json"))
new_e, new_x = [], []
for p in lanes:
    L = json.load(open(p))
    new_e += L["emails"]
    new_x += L["entries"]
print(f"{len(lanes)} lanes: {len(new_e)} emails, {len(new_x)} entries")

old_dates = {e["date"] for e in d["emails"]}
dates = [e["date"] for e in new_e]
assert len(dates) == len(set(dates)), f"duplicate email dates {dates}"
assert not (set(dates) & old_dates), f"collides with existing {set(dates) & old_dates}"
for e in new_e:
    a, m = dt.date.fromisoformat(e["action_date"]), dt.date.fromisoformat(e["date"])
    assert a < m and m.weekday() < 5 and a.weekday() < 5, e
    assert set(e) == {"date", "action_date", "subject"} and e["subject"], e
    gap = sum(1 for i in range(1, (m - a).days + 1) if (a + dt.timedelta(i)).weekday() < 5)
    assert gap == 1, f"email_date is not the next session after action_date: {e}"

syms = sorted({x["symbol"] for x in new_x})
have = set(ds.dataset(f"{ROOT}/data/ohlcv.parquet").to_table(
    filter=ds.field("symbol").isin(syms), columns=["symbol"]).column("symbol").to_pylist())
assert not set(syms) - have, f"no bars for {set(syms) - have}"

keys = set()
per = {}
for x in new_x:
    assert x["email_date"] in dates, x["email_date"]
    assert x["section"] in STATES and x["state"] in STATES[x["section"]], (x["symbol"], x["state"])
    assert all(k in ORDER for k in x), (x["symbol"], set(x) - set(ORDER))
    assert all(v is not None for v in x.values()), (x["symbol"], "null value")
    assert [k for k in ORDER if k in x] == list(x), (x["symbol"], "key order")
    for k in ("buy_point", "buy_zone_hi", "alt_entry", "atr21_pct"):
        assert k not in x or isinstance(x[k], (int, float)), (x["symbol"], k)
    for k in ("stage", "comp", "rs", "eps"):
        assert k not in x or isinstance(x[k], int), (x["symbol"], k)
    if x["section"] == "breakdowns":
        assert "buy_zone_hi" not in x, x["symbol"]
    if "buy_zone_hi" in x and "buy_point" in x:
        assert x["buy_zone_hi"] > x["buy_point"], x["symbol"]
    k = (x["email_date"], x["symbol"], x["section"])
    assert k not in keys, k
    keys.add(k)
    per[x["email_date"]] = per.get(x["email_date"], 0) + 1
    w = len(x["note"].split())
    if not 60 <= w <= 220:
        print(f"  note length {w} words: {x['email_date']} {x['symbol']}")
print("entries per email:", dict(sorted(per.items())))

if "--dry" in sys.argv:
    print("DRY OK")
    sys.exit()

new_e.sort(key=lambda e: e["date"])
order = {e["date"]: i for i, e in enumerate(new_e)}
new_x.sort(key=lambda x: order[x["email_date"]])  # stable: keeps email order within an email
d["emails"] += new_e
d["entries"] += new_x
d["curated_at"] = dt.date.today().isoformat()
assert hashlib.md5(open(F, "rb").read()).hexdigest() == md5, "file changed under us — re-run"
open(F, "w").write(json.dumps(d, indent=1, ensure_ascii=True) + "\n")
print(f"WROTE {F}: {len(d['emails'])} emails / {len(d['entries'])} entries, curated_at {d['curated_at']}")
