#!/usr/bin/env python3
"""C25 -- strategy-board rows whose legs do not form the structure they are named
(2026-10-23).

WHY THIS EXISTS. web/data/options_strategies.json of 2026-10-22 shipped 122 of
3,278 rows (83 tradeable) with two option legs on the same contract: the banked
chain holds 1-3 strikes for most expiries, so options_structures.pick_strike
snapped distinct target deltas onto one listed strike. CTVA's "jade lizard" was
-1 P 12.5 / -1 C 15 / +1 C 15 -- the calls cancel, so it was a naked short put;
call spreads had zero width; butterfly wings sat on the body. Separately both
butterfly templates put their wings on the same side of the body, so every
"butterfly" was two credit spreads. options_structures.strike_layout_problem now
refuses both at build time; this check is the backstop on the written file.

WHAT IT DOES. Per row:
  DUP        two option legs share (right, strike, expiry);
  BUTTERFLY  a call_/put_butterfly whose -2 body is not strictly between its
             two +1 wings.
Severity: RED when any TRADEABLE row is hit (the board offers it as a trade);
AMBER when only gated rows are; one AMBER row when the file is missing or
unreadable. C25 is in qa_checks.PUBLISH_ADVISORY: it flags, it does not hold
the rest of the site back.

A LEAF MODULE like qa_stale_series: standard library only; no engine code.

  python3 pipeline/qa_option_legs.py        # print C25 rows standalone
"""
import json
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "web", "data", "options_strategies.json")
FILE = "options_strategies.json"


def _rows(d):
    rows = d.get("rows", []) if isinstance(d, dict) else d
    if isinstance(d, dict) and "cols" in d:          # columnar envelope
        rows = [dict(zip(d["cols"], r)) for r in rows]
    return rows


def leg_problem(r):
    """'DUP' / 'BUTTERFLY' / None for one strategy row."""
    opt = [l for l in (r.get("legs") or []) if l.get("right") in ("C", "P")]
    keys = [(l["right"], l.get("strike"), l.get("expiry") or r.get("expiry"))
            for l in opt]
    if len(set(keys)) < len(keys):
        return "DUP"
    if r.get("structure") in ("call_butterfly", "put_butterfly"):
        body = [l["strike"] for l in opt if l.get("qty") == -2]
        wings = sorted(l["strike"] for l in opt if l.get("qty") == 1)
        if len(body) != 1 or len(wings) != 2 or not wings[0] < body[0] < wings[1]:
            return "BUTTERFLY"
    return None


def c25_option_legs(rep, path=None):
    path = path or PATH
    try:
        with open(path) as fh:
            rows = _rows(json.load(fh))
    except FileNotFoundError:
        rep.add("C25", "AMBER", FILE, "US", "missing", "-",
                "options_strategies.json is missing; leg layout not checked.")
        return
    except Exception as e:                            # noqa: BLE001
        rep.add("C25", "AMBER", FILE, "US", "unreadable", "-",
                f"options_strategies.json unreadable ({type(e).__name__}).")
        return
    hits = [(leg_problem(r), r) for r in rows]
    hits = [(k, r) for k, r in hits if k]
    if not hits:
        rep.ok_summary("C25", len(rows), "strategy rows with distinct, correctly "
                       "ordered legs")
        return
    trade = [(k, r) for k, r in hits if r.get("tradeable")]
    kinds = Counter(f"{k}:{r.get('structure')}" for k, r in hits)
    eg = (trade or hits)[0][1]
    eg_legs = " / ".join(f"{l.get('qty'):+g} {l.get('right')} {l.get('strike')}"
                         for l in eg.get("legs") or [] if l.get("right") != "S")
    rep.add("C25", "RED" if trade else "AMBER", FILE, "US",
            f"{len(hits)} rows ({len(trade)} tradeable)", "0",
            f"Strategy rows whose legs are not the named structure: "
            f"{dict(kinds.most_common(6))}. e.g. {eg.get('symbol')} "
            f"{eg.get('structure')} {eg.get('expiry')}: {eg_legs}. "
            f"Re-run pipeline/engine_options_strategies.py; if it persists, "
            f"options_structures.strike_layout_problem is being bypassed.")


if __name__ == "__main__":
    class _Rep:
        def add(self, *a):
            print(*a, sep=" | ")

        def ok_summary(self, cid, n, what):
            print(cid, "OK", f"{n} {what} passed with no issue.", sep=" | ")
    c25_option_legs(_Rep(), sys.argv[1] if len(sys.argv) > 1 else None)
