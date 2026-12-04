#!/usr/bin/env python3
"""build_company_packs.py — the Competitor Analysis page's own data: a slim universe index + symbol buckets.

    python3 pipeline/build_company_packs.py [--check] [--bucket N]

WHY (2026-10-19, load-time wave 2). The company view (#company=SYM) used to pull the whole Markets
envelope plus the four face files, the closes, the business profiles and the bonds pack — ~90 MB of
JSON, 23 MB gzip — to show one company and ~20 peers. Even from the browser cache that is ~5 s of
parsing. The page needs three things: a slim index of every listing (to resolve a symbol, run the
finder and PICK peers), the full rows of the subject and its peers (to PAINT), and per-company
extras (closes, profile, bonds pack, co-movement). So:

  web/data/cv/index.json   one slim row per Markets listing — symbol, name, region, sector, mcap,
                           industry, route (from the valuation models), bucket id, has-bonds flags,
                           peer-bucket hints — plus every envelope-level field the page reads (fx,
                           spark dates, per-feed as_of, vm lenses/routes/gate, val constants, bonds
                           meta, bonds-pack curve/meta) and the heat-percentile directions (pctdir).
  web/data/cv/b/<n>.json   ≤BUCKET listings each: an industry (GICS-normalised sector × vm industry)
                           is chunked by market cap when it is larger than a bucket and otherwise
                           bin-packed with other industries of its sector, so a company's industry
                           peers share its bucket. Per symbol: the UNMERGED pieces {rot, fund, val,
                           vm, bd} exactly as the source files hold them (the browser runs the same
                           merge functions Markets runs, so every number is the Markets number), the
                           closes and the profile one-liner (+emp).
  web/data/cv/x/<n>.json   the same bucket's SUBJECT-ONLY extras: full business profiles, the
                           bonds-pack rows and rho: the residual co-movement list company.js computed
                           in the browser from spark.json (cvResid/cvRho, ported here) — the top
                           co-movers at or above CV_RHO_MIN plus the nearest home-market industry
                           peers (any rho: the page takes that set's median). Fetched for the company
                           on the page, never for peers (rho moved here from b/ on 2026-10-27: it was
                           35% of every peer bucket and only the subject's list is ever read).
  Index `hint` (2026-10-27) = the buckets of the peers the page will pick by default (PeerPredictor, a
  port of cvPickPeers' default), so a page loads its subject and every peer in ONE round of downloads;
  index.html's inline #company= script starts those downloads before the page scripts have loaded.
                           The index is columnar with region/sector/industry/route dictionary-coded.

web/company.js switches to these when index.json loads and falls back to the old whole-file path
when it does not (an older build, or a localhost tree where this has not run). Nightly: runs after
make_spark in run_close_refresh.sh / run_all.sh (every input is written before that point).
--check verifies every listing sits in exactly one bucket and the pieces equal the source rows.
"""
from __future__ import annotations

import json
import math
import os
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import line_status                                  # noqa: E402 — lines that stopped trading (2026-11-11)

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web" / "data"
OUT = WEB / "cv"
BUCKET = 50          # listings per bucket (≈75 KB gzip)
TOP_RHO = 80         # co-movers kept per company (the page shows 20 after band + dedupe filters)
RHO_MIN = 0.15       # company.js CV_RHO_MIN — below this a co-mover is noise; the industry set keeps all values
IND_CAP = 60         # home-market industry peers whose rho is kept (nearest by cap when more; the page reads the nearest 20)
HINT_MAX = 24        # buckets prefetched with the subject's: those of its predicted default peers (≤22 peers)
PRED_K = 22          # peers predicted per company: the page shows 20; 2 spare cover twins the page drops
RIV_MAX = 20         # rivals kept per company (company.js CV_RIV_MAX)
RIV_TARGET = 6       # a Competitors set shorter than this is topped up from the industry set (CV_RIV_TARGET):
                     # enough rows for peer medians; at 12 the top-up put Aena and MTR beside Uber's 7 rivals

# company.js CV_TZ: the residual factor is read within a trading-time block
CV_TZ = {
    "United States": "AM", "Canada": "AM",
    "UK": "EU", "Germany": "EU", "France": "EU", "Switzerland": "EU", "Netherlands": "EU", "Italy": "EU", "Spain": "EU",
    "Sweden": "EU", "Denmark": "EU", "Norway": "EU", "Poland": "EU", "Finland": "EU",
    "Japan": "AP", "Korea": "AP", "Taiwan": "AP", "Hong Kong": "AP", "China": "AP", "Singapore": "AP", "Australia": "AP", "India": "AP",
}
# company.js CV_SEC_NORM: Indian exchange sector names read on the GICS axis (grouping only)
SEC_NORM = {
    "Capital Goods": "Industrials", "Construction & Infra": "Industrials", "Commercial Services": "Industrials",
    "Transport & Logistics": "Industrials", "Chemicals": "Materials", "Metal & Mining": "Materials",
    "Pharma & Healthcare": "Health Care", "Consumer & Retail": "Consumer Discretionary", "Auto & Ancillaries": "Consumer Discretionary",
    "FMCG": "Consumer Staples", "IT": "Information Technology", "Realty": "Real Estate", "Power & Utilities": "Utilities",
    "Oil & Gas": "Energy", "Telecom": "Communication Services", "Media": "Communication Services",
}


def load(name):
    with open(WEB / name, encoding="utf-8") as f:
        return json.load(f)


def expand(env):
    """Undo the columnar / meta envelope forms (app.js expandColumnar + hydrateMeta)."""
    rows = env.get("rows") or []
    cols = env.get("cols")
    if isinstance(cols, list):
        rows = [({c: v for c, v in zip(cols, r) if v is not None} if isinstance(r, list) else r) for r in rows]
    meta = env.get("meta")
    if isinstance(meta, dict) and rows and isinstance(rows[0], dict):
        rows = [dict(meta.get(r.get("symbol"), {}), **r) if r.get("symbol") in meta else r for r in rows]
    return rows


def fin(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def pos(x):
    return fin(x) and x > 0


def cap_totals(rows, dup):
    """The denominators behind Wt % and Wt % Sec, over the WHOLE tape (2026-10-28).

    The company page in pack mode only ever holds its subject and peers, so it cannot sum a market
    itself — doing so weighted AMAT against its 13 US peers (37.95%) instead of the United States
    (0.39%). This mirrors app.js stampCapWeight's sum exactly: cross-listings and second share
    classes (dup_lines `symbols`) are out, an A+H split line counts its class (`split[sym].w_cap`,
    both caps scaled), and a name with no float factor counts its full cap. Same rule as
    build_home.py's class_row and qa_checks C14."""
    dups = dup.get("symbols") or {}
    split = dup.get("split") or {}
    t, tf, ts = defaultdict(float), defaultdict(float), defaultdict(lambda: defaultdict(float))
    for r in rows:
        s = r["symbol"]
        if dups.get(s):
            continue
        sp = split.get(s) or {}
        w = sp["w_cap"] if pos(sp.get("w_cap")) and pos(sp.get("w_lvl")) else 1.0
        m = r.get("mcap")
        if not pos(m):
            continue
        ff = r.get("mcap_ff")
        ff = (ff if pos(ff) else m) * w
        k = r.get("region") or "United States"
        t[k] += m * w
        tf[k] += ff
        if r.get("sector"):
            ts[k][r["sector"]] += ff
    return {"cap": {k: round(v) for k, v in t.items()},
            "ff": {k: round(v) for k, v in tf.items()},
            "sec": {k: {x: round(v) for x, v in d.items()} for k, d in ts.items()}}


def dump(obj, path: Path):
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, separators=(",", ":"), ensure_ascii=False)
    os.replace(tmp, path)
    return path.stat().st_size


# ───────────────────────── co-movement (port of company.js cvResid / cvRho) ─────────────────────────
def residuals(rows, series, dates, dups):
    """{block: (syms, E)} with E the unit-length residual return matrix, row per listing."""
    T = len(dates) - 1
    if T < 40:
        return {}
    by_block = defaultdict(lambda: defaultdict(list))      # block -> market -> [(sym, r, dup)]
    for row in rows:
        sym = row.get("symbol")
        region = row.get("region") or "United States"
        block = CV_TZ.get(region)
        if not block:
            continue
        a = series.get(sym)
        if not isinstance(a, list) or len(a) != T + 1:
            continue
        arr = np.array([x if fin(x) else np.nan for x in a], dtype=np.float64)
        if np.isnan(arr).any() or not (arr > 0).all():
            continue                                   # JS: ok = false on the first non-positive price
        r = np.log(arr[1:] / arr[:-1])
        if int((np.abs(r) < 1e-12).sum()) > 0.2 * T:
            continue
        by_block[block][region].append((sym, r, sym in dups))

    def factor(lst):
        return np.median(np.stack([x[1] for x in lst]), axis=0)      # the market's median move, day by day

    out = {}
    for block, mkts in by_block.items():
        pooled = [x for lst in mkts.values() for x in lst if not x[2]]
        block_f = factor(pooled) if len(pooled) >= 20 else None
        syms, es = [], []
        for region, lst in mkts.items():
            own = [x for x in lst if not x[2]]
            m = factor(own) if len(own) >= 20 else block_f
            if m is None:
                continue
            mm = m.mean()
            vm = float(((m - mm) ** 2).sum())
            for sym, r, _dup in lst:
                rm = r.mean()
                cv = float(((r - rm) * (m - mm)).sum())
                beta = cv / vm if vm > 0 else 0.0
                e = (r - beta * m).astype(np.float32)
                e = e - e.mean()
                ev = float((e * e).sum())
                if not ev > 0:
                    continue
                syms.append(sym)
                es.append(e / math.sqrt(ev))
        if syms:
            out[block] = (syms, np.stack(es).astype(np.float32))
    return out


def rho_lists(rows, resid, ind_sets):
    """sym -> [[sym, rho], …]: top TOP_RHO co-movers at/above RHO_MIN, plus every home-market industry
    peer (any rho — the page takes the median of that set to decide which cut leads)."""
    out = {}
    for block, (syms, E) in resid.items():
        pos_of = {s: i for i, s in enumerate(syms)}
        n = len(syms)
        step = 1024
        for i0 in range(0, n, step):
            R = E[i0:i0 + step] @ E.T                                    # (step × n) correlations
            for k in range(R.shape[0]):
                i = i0 + k
                row = R[k]
                row[i] = -np.inf
                kk = min(TOP_RHO, n - 1)
                top = np.argpartition(-row, kk - 1)[:kk] if kk > 0 else np.array([], dtype=int)
                top = top[np.argsort(-row[top])]
                lst = [[syms[j], round(float(row[j]), 4)] for j in top if row[j] >= RHO_MIN]
                seen = {s for s, _ in lst}
                for s in ind_sets.get(syms[i], ()):
                    j = pos_of.get(s)
                    if j is None or s in seen or j == i:
                        continue
                    lst.append([s, round(float(row[j]), 4)])
                out[syms[i]] = lst
    return out


# ───────────────────────── heat-percentile directions (port of company.js cvPctDir) ─────────────────────────
def heat_pairs():
    """(percentile key, value key) for every Markets column with heatPct, read from app.js.

    The owner is the NEAREST column definition before the heatPct. The window was
    1,500 characters until 2026-11-21: PEG's tooltip runs 2,251, so peg_p (and
    roic_spread_p, ol_hurdle_h) never reached the index and Competitor Analysis fell
    back to sensing the direction from one bucket's rows."""
    s = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    pairs = set()
    for m in re.finditer(r"heatPct:\s*'([a-z_0-9]+)'", s):
        back = s[max(0, m.start() - 6000): m.start()]
        # ...and that nearest one must have a literal key: a computed one
        # (C('ol_' + field, ...)) is skipped, never paired with an older column.
        k = back.rfind("C('")
        c = re.match(r"C\('([a-z_0-9]+)',", back[k:]) if k >= 0 else None
        if c:
            pairs.add((m.group(1), c.group(1)))
    return sorted(pairs)


def pct_dirs(merged, pairs):
    out = {}
    for pk, k in pairs:
        pts = [(r[k], r[pk]) for r in merged if fin(r.get(k)) and fin(r.get(pk))]
        if len(pts) < 30:
            continue
        pts.sort(key=lambda x: x[0])
        n = len(pts)
        mi = (n - 1) / 2
        mp = sum(p for _, p in pts) / n
        c = sum((i - mi) * (p - mp) for i, (_, p) in enumerate(pts))
        d = 1 if c > 0 else -1 if c < 0 else 0
        if d:
            out[f"{pk}|{k}"] = d
    return out


# ───────────────────────── default peer set (port of company.js cvPickPeers) ─────────────────────────
# JS regexes without the u flag: \b is ASCII-only, hence re.ASCII
_NK_RES = [
    (re.compile(r"\b(class|series|cl)\s+[a-z0-9]+\b", re.A), " "),
    (re.compile(r"\b(pfd|pref|preference|preferred|ordinary|common|shares?|stock|adrs?|ads)\b", re.A), " "),
    (re.compile(r"\b(inc|incorporated|corp|corporation|co|ltd|limited|plc|ag|sa|nv|se|the|holdings?|group|company|companies)\b", re.A), " "),
    (re.compile(r"[^a-z0-9]+"), ""),
]
LN4, LN10, LN30 = math.log(4), math.log(10), math.log(30)


def name_key(n):
    """company.js cvNameKey: one key per company across share classes and preference lines."""
    k = str(n or "").lower()
    for rx, rep in _NK_RES:
        k = rx.sub(rep, k)
    return k if len(k) >= 4 else None


def _median(v):
    x = sorted(v)
    n = len(x)
    return (x[(n - 1) // 2] if n % 2 else (x[n // 2 - 1] + x[n // 2]) / 2) if n else 0.0


def rival_lists(rows, prof_rows, dups, sec_of_sym, ls=None):
    """symbol -> [[rival, score], ...]: the companies that compete with it for business (2026-10-28).

    Read from the business profiles' named competitors (company_profiles.json `comp`, tickers resolved
    by build_company_profiles.py), as a graph:
      3  it names the rival           (Advantest names Teradyne)
      2  the rival names it           (Teradyne names Advantest)
      +1 per vote: a rival of one of those, in the SAME sector (two votes make the list)
    A rival needs 2 or more. The second-degree votes stay in-sector because a profile names rivals for
    each line of business: Teradyne's robots name Fanuc and ABB, which do not compete with Advantest.

    Why not the industry label or co-movement: TradingView files Advantest under Electronic
    Equipment/Instruments with Keyence and Legrand and Teradyne under Electronic Production Equipment, and
    Advantest's top co-movers are Japanese industrials (Disco, Panasonic, Murata). Measured 2026-10-28:
    77% of companies above $10B get 5+ rivals this way, 51% above $2B.

    A named ticker that is a second listing resolves to the company's kept line (same name key), so a
    profile naming TSM lands on 2330.TW.

    2026-11-11 (line_status): a named rival that stopped trading resolves to its successor (EQR → VMRK, WBD →
    SKYD, the buyer) and drops out when it has none, so a dead line never takes a Competitors slot."""
    ls = ls or {}
    by = {r["symbol"]: r for r in rows}
    nk = {s: name_key(r.get("name")) for s, r in by.items()}
    kept = {}
    for r in sorted(rows, key=lambda r: -(r.get("mcap") if pos(r.get("mcap")) else 0)):
        s = r["symbol"]
        if s not in dups and r.get("name") and nk[s]:
            kept.setdefault(nk[s], s)

    def res(t):
        x = ls.get(t)
        if x and x["st"] in line_status.NOT_TRADING:
            t = x.get("to")
            if t in ls and ls[t]["st"] in line_status.NOT_TRADING:
                return None                                 # a successor that stopped too: no live line
        if not t or t not in by:
            return None
        if t in dups or not by[t].get("name"):
            return kept.get(nk[t])
        return t

    named = {}
    for s, p in prof_rows.items():
        if s not in by:
            continue
        out = []
        for c in (p.get("comp") or []):
            u = res(c[1] if isinstance(c, (list, tuple)) and len(c) > 1 else None)
            if u and u != s and not (nk.get(s) and nk.get(u) == nk.get(s)) and u not in out:
                out.append(u)
        if out:
            named[s] = out
    stopped = {s for s, x in ls.items() if x["st"] in line_status.NOT_TRADING}
    rev = defaultdict(list)
    for s, ts in named.items():
        if s in stopped:
            continue                                        # a stopped line still lists its rivals, but votes for none
        for t in ts:
            rev[t].append(s)

    out = {}
    for s in by:
        g = res(s) or s                                     # a second listing reads its company's graph
        src = list(dict.fromkeys(named.get(s, []) + named.get(g, [])))
        rv = [x for x in dict.fromkeys(rev.get(s, []) + rev.get(g, [])) if x not in dups]
        if not src and not rv:
            continue
        sc = defaultdict(int)
        for t in src:
            sc[t] += 3
        for t in rv:
            sc[t] += 2
        for t in dict.fromkeys(src + rv):
            for u in named.get(t, []):
                if u not in (s, g) and sec_of_sym.get(u) and sec_of_sym.get(u) == sec_of_sym.get(s):
                    sc[u] += 1
        kS = nk.get(s)
        lst = [(u, v) for u, v in sc.items()
               if v >= 2 and u not in (s, g) and u not in dups and u not in stopped and not (kS and nk.get(u) == kS)]
        lst.sort(key=lambda t: (-t[1], -(by[t[0]].get("mcap") if pos(by[t[0]].get("mcap")) else 0), t[0]))
        if lst:
            out[s] = [[u, v] for u, v in lst[:RIV_MAX]]
    return out


class PeerPredictor:
    """The peers company.js picks by default (no cut chosen, Similar size on, no ✕/+ edits), so the index can
    hint exactly the buckets the page will ask for. Mirrors cvPickPeers: the Competitors / Industry /
    Industry · same market / Sector · same market / Business model cuts, the size bands, the name-key dedupe
    and the rule that decides which set leads. Not mirrored (each costs at most a spare bucket or one late
    fetch): A+H twin dedupe, other lines of the same company, the browser's ✕/+ edits.

    2026-10-28: the default is now Competitors (rival_lists) whenever a company has one, topped up to
    RIV_TARGET from the set the old rule picks (_base_peers); the old rule leads only where none is named."""

    def __init__(self, rows, rho, group_of, vm_rows, dups, riv=None, dead=frozenset()):
        self.riv = riv or {}
        self.rho = rho
        self.info = {}
        groups = defaultdict(list)
        for r in rows:
            s = r["symbol"]
            v = vm_rows.get(s) or {}
            sec, ind = group_of[s]
            reg = r.get("region") or "United States"
            m = r.get("mcap")
            d = {"sym": s, "sec": sec or None, "ind": v.get("industry") or None, "route": v.get("route") or None,
                 "reg": reg, "lm": math.log(m) if pos(m) else None, "nk": name_key(r.get("name")),
                 "pool": bool(r.get("name")) and s not in dups and s not in dead}
            self.info[s] = d
            if not d["pool"]:
                continue                                   # dup lines, nameless rows and stopped lines are never peers
            if d["sec"] and d["ind"]:
                groups[("ind", d["sec"], d["ind"])].append(d)
                groups[("indm", d["sec"], d["ind"], reg)].append(d)
            if d["sec"]:
                groups[("secm", d["sec"], reg)].append(d)
            if d["route"]:
                groups[("route", d["route"])].append(d)
        self.groups = {}
        for k, lst in groups.items():                      # rows order kept: JS's stable sort on equal distances
            lm = np.array([x["lm"] if x["lm"] is not None else np.nan for x in lst], dtype=np.float64)
            self.groups[k] = (lst, lm)

    def _cut(self, key, S, kS, k):
        """(all count, band count, nearest-k of band-or-all deduped, nearest-20 of band-or-all raw) for a
        size-ranked cut: band = ¼–4× the subject's cap."""
        g = self.groups.get(key)
        if not g:
            return 0, 0, [], []
        lst, lm = g
        if S["lm"] is not None:
            d = np.abs(lm - S["lm"])
            d[np.isnan(d)] = np.inf
        else:
            d = np.full(len(lst), np.inf)
        ok = np.array([x is not S and not (kS and x["nk"] == kS) for x in lst], dtype=bool)
        band = ok & (d <= LN4 + 1e-12)
        n_all, n_band = int(ok.sum()), int(band.sum())
        use = band if (S["lm"] is not None and n_band >= 5) else ok
        order = np.argsort(d, kind="stable")
        raw, out, seen = [], [], set()
        for i in order:
            if not use[i]:
                continue
            x = lst[i]
            if len(raw) < 20:
                raw.append(x)
            if x["nk"]:
                if x["nk"] in seen:
                    continue
                seen.add(x["nk"])
            out.append(x["sym"])
            if len(out) >= k and len(raw) >= 20:
                break
        return n_all, n_band, out[:k], raw

    def peers(self, r, k=PRED_K):
        """company.js default: the rivals (pool lines, name-key deduped, score order), then the old rule's set
        until RIV_TARGET; the old rule's set alone when no rival is in the pool."""
        S = self.info[r["symbol"]]
        base = self._base_peers(r, k)
        riv, seen = [], set()
        for o, _sc in self.riv.get(S["sym"]) or []:
            x = self.info.get(o)
            if not x or not x["pool"] or x is S or (S["nk"] and x["nk"] == S["nk"]):
                continue
            if x["nk"]:
                if x["nk"] in seen:
                    continue
                seen.add(x["nk"])
            riv.append(o)
        if not riv:
            return base
        riv = riv[:RIV_MAX]
        fill = [o for o in base if o not in riv][:max(0, RIV_TARGET - len(riv))]
        return riv + fill

    def _base_peers(self, r, k=PRED_K):
        S = self.info[r["symbol"]]
        kS = S["nk"]
        rl = self.rho.get(S["sym"]) or []
        rmap = {o: p for o, p in rl}
        # ── Competitors: co-movers at or above CV_RHO_MIN, nudged toward the same sector / industry ──
        scored = []
        for o, p in rl:
            x = self.info.get(o)
            if p < RHO_MIN or not x or not x["pool"] or x is S or (kS and x["nk"] == kS):
                continue
            sc = p
            if S["sec"] and x["sec"] == S["sec"]:
                sc += 0.05
                if S["ind"] and x["ind"] == S["ind"]:
                    sc += 0.15
            scored.append((sc, x))
        scored.sort(key=lambda t: -t[0])

        def top(xs):
            out, seen = [], set()
            for x in xs:
                if x["nk"]:
                    if x["nk"] in seen:
                        continue
                    seen.add(x["nk"])
                out.append(x)
            return out[:k]

        def within(x, lim):
            return S["lm"] is not None and x["lm"] is not None and abs(x["lm"] - S["lm"]) <= lim + 1e-12
        comp_all = top([x for _, x in scored]) if rl else []
        b10 = top([x for _, x in scored if within(x, LN10)]) if rl else []
        comp_band = b10 if len(b10[:20]) >= 5 else (top([x for _, x in scored if within(x, LN30)]) if rl else [])
        cuts = {"comp": (len(comp_all[:20]), len(comp_band[:20]), None, None)}
        if S["sec"] and S["ind"]:
            cuts["ind"] = self._cut(("ind", S["sec"], S["ind"]), S, kS, k)
            cuts["indm"] = self._cut(("indm", S["sec"], S["ind"], S["reg"]), S, kS, k)
        else:
            cuts["ind"] = cuts["indm"] = (0, 0, [], [])
        # ── which set leads (cvPickPeers THE DEFAULT) ──
        label = cuts["indm"][3]
        lv = [rmap[x["sym"]] for x in label if x["sym"] in rmap]
        label_rho = _median(lv) if len(lv) >= 5 else None
        comp_rows = comp_band[:20] if len(comp_band[:20]) >= 5 else comp_all[:20]
        cv = [rmap[x["sym"]] for x in comp_rows if x["sym"] in rmap]
        comp_rho = _median(cv) if len(comp_rows) >= 5 and len(cv) >= 3 else None
        comp_ok = comp_rho is not None and comp_rho >= 0.30
        same_sec = (sum(1 for x in comp_rows if x["sec"] == S["sec"]) / len(comp_rows)) if comp_rows else 0
        rejected = comp_ok and label_rho is not None and label_rho < 0.25
        if rejected and same_sec >= 0.3:
            dflt = "comp"
        elif cuts["ind"][0] >= 5:
            dflt = "ind"
        else:
            dflt = "comp" if comp_ok else "ind"
        seq = [dflt] + [c for c in ("comp", "ind", "indm", "secm", "route") if c != dflt]
        has_cap = S["lm"] is not None
        for c in seq:
            if c not in cuts:
                if c == "secm":
                    cuts[c] = self._cut(("secm", S["sec"], S["reg"]), S, kS, k) if S["sec"] else (0, 0, [], [])
                else:
                    cuts[c] = self._cut(("route", S["route"]), S, kS, k) if S["route"] else (0, 0, [], [])
            n_all, n_band, near, _raw = cuts[c]
            if c == "comp":
                if has_cap and n_band >= 5:
                    return [x["sym"] for x in comp_band]
                if n_all >= 5:
                    return [x["sym"] for x in comp_all]
                continue
            if (has_cap and n_band >= 5) or n_all >= 5:
                return near
        best = max(seq, key=lambda c: cuts[c][0])          # nothing reaches 5: the biggest set
        return [x["sym"] for x in comp_all] if best == "comp" else cuts[best][2]


# ───────────────────────── build ─────────────────────────
def build(bucket_n=BUCKET):
    t0 = time.time()
    rot = load("rotation.json")
    rows = expand(rot)
    fund = load("fundamentals_face.json")
    val = load("valuation_face.json")
    vm = load("valuation_models.json")
    bd = load("bonds_by_symbol.json")
    sp = load("spark.json")
    prof = load("company_profiles.json")
    cb = load("company_bonds.json")
    dup = load("dup_lines.json")
    dups = set((dup.get("symbols") or {}).keys())
    fund_rows, val_rows, vm_rows, bd_rows = fund["rows"], val["rows"], vm["rows"], bd["rows"]
    series, prof_rows, emp, cb_rows = sp["series"], prof["rows"], prof.get("emp") or {}, cb["rows"]
    t1 = time.time()

    # ── grouping: (normalised sector, vm industry), chunked by cap ──
    def sec_of(r):
        x = r.get("sector")
        return SEC_NORM.get(x, x) or ""
    groups = defaultdict(list)
    for r in rows:
        v = vm_rows.get(r["symbol"]) or {}
        groups[(sec_of(r), v.get("industry") or "")].append(r)
    buckets = []                       # list of [rows]
    bucket_of = {}
    chunks_of_group = {}
    by_sector = defaultdict(list)
    for key in groups:
        by_sector[key[0]].append(key)
    for sec in sorted(by_sector):
        keys = sorted(by_sector[sec], key=lambda k: (-len(groups[k]), k[1]))
        bins = []                                       # [[size, [keys]]] for industries smaller than a bucket
        for key in keys:
            g = sorted(groups[key], key=lambda r: -(r.get("mcap") if pos(r.get("mcap")) else -1))
            if len(g) > bucket_n:                       # a big industry: its own buckets, chunked by cap
                n_chunks = math.ceil(len(g) / bucket_n)
                size = math.ceil(len(g) / n_chunks)
                ids = []
                for i in range(0, len(g), size):
                    chunk = g[i:i + size]
                    bid = len(buckets)
                    buckets.append(chunk)
                    ids.append(bid)
                    for r in chunk:
                        bucket_of[r["symbol"]] = bid
                chunks_of_group[key] = ids
                continue
            for b in bins:                              # first fit into a bucket of the same sector
                if b[0] + len(g) <= bucket_n:
                    b[0] += len(g)
                    b[1].append(key)
                    break
            else:
                bins.append([len(g), [key]])
        for _size, bkeys in bins:
            bid = len(buckets)
            chunk = []
            for key in bkeys:
                g = sorted(groups[key], key=lambda r: -(r.get("mcap") if pos(r.get("mcap")) else -1))
                chunk.extend(g)
                chunks_of_group[key] = [bid]
            buckets.append(chunk)
            for r in chunk:
                bucket_of[r["symbol"]] = bid
    group_of = {r["symbol"]: (sec_of(r), (vm_rows.get(r["symbol"]) or {}).get("industry") or "") for r in rows}

    # ── co-movement ──
    ind_sets = defaultdict(list)       # home-market industry set per symbol (what cvMedRho reads)
    by_mkt_group = defaultdict(list)
    for r in rows:
        by_mkt_group[(r.get("region") or "United States",) + group_of[r["symbol"]]].append(r)
    for key, lst in by_mkt_group.items():
        if not key[2]:
            continue                                       # no industry: no industry set
        for r in lst:
            others = [o for o in lst if o is not r]
            if len(others) > IND_CAP and pos(r.get("mcap")):
                others.sort(key=lambda o: abs(math.log(o["mcap"] / r["mcap"])) if pos(o.get("mcap")) else 1e9)
                others = others[:IND_CAP]
            ind_sets[r["symbol"]] = [o["symbol"] for o in others]
    resid = residuals(rows, series, sp["dates"], dups)
    rho = rho_lists(rows, resid, ind_sets)
    t2 = time.time()

    # ── hints: the buckets of the peers the page will pick by default ──
    # 2026-10-27 (load time): hints used to be the industry's neighbouring cap chunks + the top 4 co-movers'
    # buckets, capped at 6. Every Competitors-led page (a third of a random sample) then needed a SECOND round
    # of downloads for co-movers spread across 10-17 buckets. predict_peers mirrors company.js cvPickPeers'
    # default (no cut chosen, Similar size on, no edits), so the page gets every peer's bucket in one round.
    # A miss only costs that second round, as before.
    # lines that stopped trading (line_status, 2026-11-11): out of every peer pick, rivals follow successors
    try:
        lsr = line_status.build(write=True)
    except Exception as e:                                 # noqa: BLE001 — no status beats no packs
        print(f"  line_status failed ({e!r}): no stopped-line tags tonight")
        lsr = {}
    in_rows = {r["symbol"] for r in rows}
    lsr = {s: v for s, v in lsr.items() if s in in_rows}
    dead = frozenset(s for s, v in lsr.items() if v["st"] in line_status.NOT_TRADING)
    riv = rival_lists(rows, prof_rows, dups, {s: g[0] for s, g in group_of.items()}, lsr)
    pred = PeerPredictor(rows, rho, group_of, vm_rows, dups, riv, dead)
    hints = {}
    for r in rows:
        s = r["symbol"]
        own = bucket_of[s]
        h = []
        for o in pred.peers(r):
            b = bucket_of.get(o)
            if b is not None and b != own and b not in h:
                h.append(b)
        if not h:                                          # nothing predicted: the industry's next cap chunk
            ids = chunks_of_group[group_of[s]]
            k = ids.index(own)
            h = [ids[j] for j in (k - 1, k + 1) if 0 <= j < len(ids)]
        hints[s] = h[:HINT_MAX]

    # ── pctdir over the merged universe ──
    merged = []
    for r in rows:
        s = r["symbol"]
        m = dict(r)
        f = fund_rows.get(s)
        if f:
            m.update(f)
            m["ret_val"] = f.get("roe") if f.get("roic") is None else f.get("roic")
        v = val_rows.get(s)
        if v:
            m.update(v)
        x = vm_rows.get(s)
        if x:
            for k2, v2 in x.items():
                m["vm_" + k2] = v2
        merged.append(m)
    pairs = heat_pairs()
    pctdir = pct_dirs(merged, pairs)

    # ── write buckets ──
    OUT.mkdir(parents=True, exist_ok=True)
    bdir = OUT / "b"
    bdir.mkdir(exist_ok=True)
    xdir = OUT / "x"
    xdir.mkdir(exist_ok=True)
    written = set()
    sizes, xsizes = [], []
    for bid, chunk in enumerate(buckets):
        syms = [r["symbol"] for r in chunk]
        pack = {"v": 1, "b": bid, "as_of": rot.get("as_of"), "syms": syms,
                "rot": {s: r for s, r in zip(syms, chunk)},
                "fund": {s: fund_rows[s] for s in syms if s in fund_rows},
                "val": {s: val_rows[s] for s in syms if s in val_rows},
                "vm": {s: vm_rows[s] for s in syms if s in vm_rows},
                "bd": {s: bd_rows[s] for s in syms if s in bd_rows},
                "closes": {s: series[s] for s in syms if s in series},
                "prof": {s: {k: prof_rows[s].get(k) for k in ("one", "conf") if prof_rows[s].get(k) is not None}
                         for s in syms if s in prof_rows},
                "emp": {s: emp[s] for s in syms if s in emp}}
        # rho rides with the SUBJECT-ONLY extras (2026-10-27): the page reads only the subject's list, and it
        # was 35% of every peer bucket's bytes
        extra = {"v": 1, "b": bid, "syms": syms,
                 "prof": {s: prof_rows[s] for s in syms if s in prof_rows},
                 "cb": {s: cb_rows[s] for s in syms if s in cb_rows},
                 "rho": {s: rho[s] for s in syms if s in rho},
                 # rivals (rival_lists, 2026-10-28): subject-only like rho — the page reads only its own list
                 "riv": {s: riv[s] for s in syms if s in riv}}
        name = f"{bid}.json"
        sizes.append(dump(pack, bdir / name))
        xsizes.append(dump(extra, xdir / name))
        written.add(name)
    for d in (bdir, xdir):
        for p in d.glob("*.json"):
            if p.name not in written:
                p.unlink()

    # ── index ──
    cols = ["symbol", "name", "region", "sector", "mcap", "industry", "route", "b", "hb", "cb", "hint"]
    dicts = {"region": [], "sector": [], "industry": [], "route": []}
    codes = {k: {} for k in dicts}

    def code(k, v):
        if v is None:
            return None
        c = codes[k].get(v)
        if c is None:
            c = codes[k][v] = len(dicts[k])
            dicts[k].append(v)
        return c
    # v2 (2026-10-27, load time): COLUMNAR — one array per column (539 → ~390 KB gzip with the two codings below,
    # and the index gates every cold company page): mcap_k = market cap in $ thousands (integers; the full value
    # arrives with the row's bucket), hint = the hinted bucket ids sorted and delta-coded from the row's own
    # bucket (decode: prev = b; prev += d for each d).
    cols = ["symbol", "name", "region", "sector", "mcap_k", "industry", "route", "b", "hb", "cb", "hint"]
    colv = {c: [] for c in cols}

    def hint_code(own, h):
        out, prev = [], own
        for x in sorted(h):
            out.append(x - prev)
            prev = x
        return out
    for r in rows:
        s = r["symbol"]
        v = vm_rows.get(s) or {}
        m = r.get("mcap")
        vals = [s, r.get("name"), code("region", r.get("region")), code("sector", r.get("sector")),
                int(round(m / 1000)) if pos(m) else None,
                code("industry", v.get("industry")), code("route", v.get("route")), bucket_of[s],
                1 if s in bd_rows else 0, 1 if s in cb_rows else 0, hint_code(bucket_of[s], hints[s])]
        for c, x in zip(cols, vals):
            colv[c].append(x)
    meta = {
        "fund": {k: fund.get(k) for k in ("as_of", "fetched_at", "fx", "region", "gdp_as_of")},
        "val": {k: val.get(k) for k in ("as_of", "fetched_at", "region", "markets", "constants", "rf", "erp",
                                        "proj_years_min", "proj_years_max", "terminal_bar", "fdep_floor")},
        "vm": {k: vm.get(k) for k in ("as_of", "scanner_as_of", "version", "markets", "gate", "gate_detail", "method",
                                      "peer_rule", "lenses", "routes", "not_buildable")},
        "bd": {"meta": bd.get("meta"), "cols": bd.get("cols")},
        "cb": {"meta": cb.get("meta"), "curve": cb.get("curve")},
        "prof": {"as_of": prof.get("as_of"), "note": prof.get("note")},
    }
    index = {"v": 2, "as_of": rot.get("as_of"), "built": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
             "n": len(rows), "buckets": len(buckets), "bucket_size": bucket_n,
             "dates": sp["dates"], "spark_as_of": sp.get("as_of"), "fx": rot.get("fx"),
             "meta": meta, "pctdir": pctdir, "wt": cap_totals(rows, dup),
             # ls (2026-11-11): lines with no bar for over line_status.STALE_DAYS — symbol → [status, last bar,
             # successor or null, why or null]; status moved|merged|gone|halted|feed|stale (line_status.py)
             "ls": {s: [v["st"], v["last"], v.get("to"), v.get("why")] for s, v in sorted(lsr.items())},
             "cols": cols, "dict": dicts, "colv": colv}
    isz = dump(index, OUT / "index.json")
    t3 = time.time()
    n_rho = sum(len(v) for v in rho.values())
    print(f"build_company_packs: {len(rows)} listings → {len(buckets)} buckets "
          f"(median {int(np.median(sizes)) // 1024} KB, max {max(sizes) // 1024} KB, total {sum(sizes) / 1048576:.1f} MB; "
          f"extras median {int(np.median(xsizes)) // 1024} KB) + index {isz // 1024} KB · rho for {len(rho)} listings ({n_rho / max(1, len(rho)):.0f} pairs each) · "
          f"rivals for {len(riv)} listings ({sum(len(v) for v in riv.values()) / max(1, len(riv)):.1f} each) · "
          f"pctdir {len(pctdir)} of {len(pairs)} pairs · load {t1 - t0:.1f}s rho {t2 - t1:.1f}s write {t3 - t2:.1f}s")
    return 0


def check():
    index = json.load(open(OUT / "index.json", encoding="utf-8"))
    rows = expand(load("rotation.json"))
    cv = index["colv"]
    seen = dict(zip(cv["symbol"], cv["b"]))
    assert all(len(v) == index["n"] for v in cv.values()), "index columns differ in length"
    for k, lst in index["dict"].items():
        assert isinstance(lst, list), k
    missing = [r["symbol"] for r in rows if r["symbol"] not in seen]
    extra = set(seen) - {r["symbol"] for r in rows}
    bad = 0
    files = sorted((OUT / "b").glob("*.json"), key=lambda p: int(p.stem))
    fund, val, vm = load("fundamentals_face.json")["rows"], load("valuation_face.json")["rows"], load("valuation_models.json")["rows"]
    rot_by = {r["symbol"]: r for r in rows}
    n = 0
    for p in files:
        pack = json.load(open(p, encoding="utf-8"))
        for s in pack["syms"]:
            n += 1
            if seen.get(s) != pack["b"]:
                bad += 1
            if pack["rot"].get(s) != rot_by.get(s) or pack["fund"].get(s) != fund.get(s) \
                    or pack["val"].get(s) != val.get(s) or pack["vm"].get(s) != vm.get(s):
                bad += 1
        if not (OUT / "x" / p.name).is_file():
            bad += 1
    wt = index.get("wt") or {}
    wt_ok = bool(wt.get("ff")) and wt == json.loads(json.dumps(cap_totals(rows, load("dup_lines.json"))))
    ok = not missing and not extra and bad == 0 and n == len(rows) and wt_ok
    print(f"build_company_packs --check: {'OK' if ok else 'FAIL'} — {n} listings in {len(files)} buckets, "
          f"missing {len(missing)}, extra {len(extra)}, mismatched {bad}, weight totals {'ok' if wt_ok else 'MISSING/STALE'}, "
          f"index n={index['n']} as_of={index['as_of']}")
    return 0 if ok else 1


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(check())
    bn = BUCKET
    if "--bucket" in sys.argv:
        bn = int(sys.argv[sys.argv.index("--bucket") + 1])
    sys.exit(build(bn))
