"""A+H share-class split — the ONE code path every capitalisation total uses.

WHY THIS EXISTS (2026-09-17). A company listed in both Hong Kong (H-shares) and
mainland China (A-shares) has two NON-FUNGIBLE share classes: an H-share cannot
be delivered in Shanghai, an A-share cannot be sold in Hong Kong. Until this
module the tape treated those two lines like a cross-listing (the NYSE line of
TSMC) and dropped the Hong Kong one, booking the WHOLE company in China. That
moved $5.6T — 54% of what is listed in Hong Kong, $3.0T of it banks and
insurers — out of the Hong Kong board, which is why HK read Communication
Services 24% / Financials 11% while TradingView's Hang Seng heatmap reads
Finance first by a mile. It also missed 21 newer A+H listings outright
(TradingView gives the H line an empty or different logoid, or quotes it
26-58% below the A line, beyond the 5% cross-listing window) and counted those
$366B twice.

THE CONVENTION, and why it is not a judgement call: index providers split these
companies by class. Hang Seng counts only the H-share capital of an H-share
constituent; CSI counts only the A-shares. So each line here carries

    w_cap  — its CLASS share of the company's capitalisation. `mcap * w_cap` is
             the class cap and `mcap_ff * w_cap` the class float cap, because a
             line's float_pct is already its own class's float (ICBC H 81%,
             ICBC A 6.9%).
    w_lvl  — its share of the company's SHARES, which is how revenue, earnings,
             book, debt and every other level splits in a sum-over-sum
             aggregate. Sums to exactly 1 across the lines of one company.

Class caps are TradingView's per-line share count x that line's close, then
SCALED so the lines sum to the home line's company cap. The scaling matters:
TV's class share counts are often stale or leave out unlisted domestic shares
(BYD, BoCom and Muyuan read 67-82% of company cap unscaled), and the rest of
the tape counts every single-listed company at full company cap — so the split
has to partition that same number, not a smaller one, or China and Hong Kong
would silently lose value no other market loses. A pair falls back to the old
rule (the whole company in its home market, the other line a duplicate) when
the share data cannot carry a split: both lines quoting the SAME share count
(company-level, not per class — BeOne), or unscaled class caps more than 50%
away from company cap (Hua Hong 1.51, Dtech 0.35).

Fungible cross-listings — HSBC in London and Hong Kong, an ADR and its home
line, TSX/NYSE — are untouched: those remain one security in two places, and
fetch_fundamentals.mark_duplicates() keeps its domicile survivor rule for them.

The weights ship in web/data/dup_lines.json next to the duplicate list, which
every face already loads; `weighted_view()` below is what every Python total
runs through, and web/app.js scaleSplit() mirrors it in the browser.
"""
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DUP_LINES = ROOT / "web" / "data" / "dup_lines.json"

HK, CN = "Hong Kong", "China"
# Unscaled class caps must land within this band of company cap for the split
# to be trusted; see the module docstring for the measured failures either side.
RATIO_LO, RATIO_HI = 0.5, 1.5

_CLASS_AH = re.compile(r"\bclass\s*[ah]\b")
_CLASS_H = re.compile(r"\bclass\s*h\b", re.I)
_LEGAL = re.compile(r"\b(co|ltd|limited|corp|corporation|company|inc)\b")


def norm_name(desc):
    """Company name with the share-class marker and legal-form noise removed.

    'Zhongji Innolight Co., Ltd. Class H' and '... Class A' both become
    'zhongji innolight'. GROUP and HOLDINGS are deliberately KEPT: Seazen Group
    (HK) and Seazen Holdings (Shanghai) are parent and subsidiary, two
    companies, and stripping those words would fuse them."""
    s = str(desc or "").lower()
    s = _CLASS_AH.sub(" ", s)
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = _LEGAL.sub(" ", s)
    return " ".join(s.split())


def is_h_line(desc):
    """TradingView marks an H-share line 'Class H' in its description."""
    return bool(_CLASS_H.search(str(desc or "")))


_ANY_CLASS = re.compile(r"\b(class|cl|series|serie)\s*[a-z0-9]\b")
_SHARE_WORDS = re.compile(
    r"\b(sponsored|unsponsored|adr|ads|gdr|pfd|preferred|pref|nonvoting|non|voting|"
    r"subordinate|restricted|registered|bearer|ordinary|common|shares?|shs|stock|"
    r"units?|depositary|deposit|receipts?|repr|npv|reg)\b")
_LEGAL_WIDE = re.compile(
    r"\b(co|ltd|limited|corp|corporation|company|inc|plc|sa|ag|nv|se|asa|ab|oyj|spa)\b")


def line_name_tokens(desc):
    """Name tokens with EVERY share-class and share-type word removed — the
    comparison key for two lines of one market (GOOG 'Alphabet Inc. Class C'
    and GOOGL '... Class A' -> ['alphabet'])."""
    s = _ANY_CLASS.sub(" ", str(desc or "").lower())
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = _LEGAL_WIDE.sub(" ", _SHARE_WORDS.sub(" ", s))
    return s.split()


def same_company_name(a, b, cross_market=False):
    """Can two lines in ONE market be share classes of one company, by name?

    The 1% same-market cap window alone fused group companies whenever their
    caps happened to meet: on 2026-09-17 Adani Enterprises ($41.25B) sat 0.5%
    from Adani Ports ($41.45B) under the shared logoid 'adani' and vanished
    from India's totals, and Mitsubishi Estate Logistics REIT / Mitsubishi
    Pencil, Lotte Wellfood / LOTTE REIT and CSSC S&T / China Marine Information
    did the same. Real same-market duplicates share at least a two-word name
    prefix even when TradingView words them differently (Arch Capital's
    preferred depositary lines, Japan Airlines' bond-type preferred) or have
    identical names (GOOG/GOOGL, BRK-A/B, Swire A/B). A line with no
    description is left to the cap window, as before.

    In ONE market the shorter name must also be the start of the longer one
    (2026-11-10). A two-word prefix can be a GROUP name: QA C16 went RED on
    Mirae Asset Venture Investment (100790.KS) vs Mirae Asset Maps Realty REIT
    (094800.KS), caps 1% apart, and the 11-09 tape held 85 such same-market
    pairs (SpareBank 1 x15, COSCO Shipping, China Resources, Santander's arms),
    every one two companies. One issuer's lines in one market carry one name,
    so the remainder of a real twin only adds share words (stripped already)
    or coupon/series numbers (ignored: ACGLN '4.55' vs ACGLO '5.45'). Replay:
    0 of 15,413 dedupe flags moved. cross_market=True keeps the bare two-word
    test: across markets TradingView spells one company two ways ('Fibre and
    Cable' vs 'Fibre & Cable'), and the domicile + cap window guard there."""
    ta, tb = line_name_tokens(a), line_name_tokens(b)
    if not ta or not tb:
        return True
    if ta == tb:
        return True
    n = 0
    for x, y in zip(ta, tb):
        if x != y:
            break
        n += 1
    if n < 2:
        return False
    if cross_market:
        return True
    sa = [t for t in ta if not t.isdigit()]
    sb = [t for t in tb if not t.isdigit()]
    short, long_ = sorted((sa, sb), key=len)
    return long_[:len(short)] == short


def _text(v):
    """'' for None / NaN, else the string."""
    return "" if v is None or (isinstance(v, float) and v != v) else str(v)


def _num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if np.isfinite(v) else None


def _demote_keepers(d, idx_of, keepers, pair):
    """{line: index of the line that was kept over it} -> each such keeper
    outside the pair (and every duplicate pointing at it) becomes a duplicate
    of that line. A no-op on the 2026-09-17 tape; guards a future name twin."""
    for k, j in keepers.items():
        if j is None or j in pair or d.at[j, "dup"]:
            continue
        j_sym = d.at[j, "symbol"]
        for jj in [j, *d.index[(d["dup"] == True) & (d["dup_sym"] == j_sym)]]:  # noqa: E712
            d.at[jj, "dup"] = True
            d.at[jj, "dup_of"] = d.at[k, "market"]
            d.at[jj, "dup_sym"] = d.at[k, "symbol"]


def link_share_classes(d, fx_of, dom_to_mkt=None, log=print):
    """Split every A+H company in `d` (the all-markets fundamentals frame,
    AFTER mark_duplicates) into its Hong Kong and China classes.

    Needs columns: symbol, market, dom, desc, shs, close, mcap, dup, dup_of,
    dup_sym. `fx_of(market)` returns local-currency units per USD — the same
    divisor `mcap` was built with, so class caps and mcap share one unit.

    Sets w_cap / w_lvl / split_twin / split_home on the linked lines, clears
    their dup flags, and returns (d, report) where report lists every split and
    every fallback for the hand check and for qa_checks C16."""
    dom_to_mkt = dom_to_mkt or {}
    d = d.copy()
    for c, v in (("w_cap", np.nan), ("w_lvl", np.nan),
                 ("split_twin", None), ("split_home", None)):
        d[c] = v
    if "dup_sym" not in d.columns:
        d["dup_sym"] = None
    need = {"symbol", "market", "dom", "desc", "shs", "close", "mcap"}
    missing = need - set(d.columns)
    if missing:
        log(f"  share classes: SKIPPED — frame lacks {sorted(missing)}")
        return d, {"split": [], "fallback": [], "skipped": sorted(missing)}

    idx_of = {s: i for i, s in zip(d.index, d["symbol"])}
    hk = d.index[d["market"] == HK]
    cn = d.index[d["market"] == CN]

    pairs, seen = [], set()

    def add(h, c, how):
        key = (h, c)
        if key not in seen:
            seen.add(key)
            pairs.append((h, c, how))

    # (a) pairs mark_duplicates already judged to be ONE company (same logoid,
    # inside its cap window, same domicile) — one line flagged dup of the other.
    for i in list(hk) + list(cn):
        if not d.at[i, "dup"]:
            continue
        j = idx_of.get(d.at[i, "dup_sym"])
        if j is None:
            continue
        mi, mj = d.at[i, "market"], d.at[j, "market"]
        if {mi, mj} == {HK, CN}:
            add(i if mi == HK else j, j if mi == HK else i, "dedupe")

    # (b) name twins the dedupe could not see: an HK 'Class H' line and a China
    # line of the same normalised name AND the same domicile. Catches the new
    # listings whose H line has an empty/different logoid or a cap 26-58% off.
    # An HK line WITHOUT 'Class H' in its description also qualifies when its
    # non-empty logoid equals the China line's (Sanhua 2050.HK / 002050.SZ, caps
    # 41% apart): sister companies differ by name, so name + logoid is one company.
    by_name = {}
    for j in cn:
        by_name.setdefault((norm_name(d.at[j, "desc"]), d.at[j, "dom"]), []).append(j)
    paired_hk = {h for h, _, _ in pairs}
    has_logo = "logoid" in d.columns
    # CHOOSING a line goes on TradingView's unmoved cap (fetch_fundamentals'
    # mcap_id, 2026-10-28), which reads the same on both lines of one company.
    # `mcap` is moved to each line's own close, so a "largest line" picked on it
    # flips with the day's moves (BeiGene's $41B home swapped Hong Kong <->
    # China in the test). Sizes still come from `mcap`.
    pick_cap = "mcap_id" if "mcap_id" in d.columns else "mcap"
    for h in hk:
        if h in paired_hk:
            continue
        nm = norm_name(d.at[h, "desc"])
        cands = by_name.get((nm, d.at[h, "dom"])) if nm else None
        if not cands:
            continue
        how = "name"
        if not is_h_line(d.at[h, "desc"]):
            lg = _text(d.at[h, "logoid"]) if has_logo else ""
            cands = [j for j in cands if lg and _text(d.at[j, "logoid"]) == lg]
            if not cands:
                continue
            how = "name+logoid"
        c = max(cands, key=lambda j: _num(d.at[j, pick_cap]) or 0)
        add(h, c, how)

    report = {"split": [], "fallback": []}
    for h, c, how in pairs:
        dom = d.at[h, "dom"]
        home_mkt = dom_to_mkt.get(dom, dom)
        if home_mkt == HK:
            home = h
        elif home_mkt == CN:
            home = c
        else:  # foreign-domiciled (BeOne: Switzerland) — largest line is home
            home = max((h, c), key=lambda k: _num(d.at[k, pick_cap]) or 0)
        other = c if home == h else h
        co_cap = _num(d.at[home, "mcap"])
        sh = {k: _num(d.at[k, "shs"]) for k in (h, c)}
        cl = {k: _num(d.at[k, "close"]) for k in (h, c)}
        mc = {k: _num(d.at[k, "mcap"]) for k in (h, c)}
        why = None
        if not co_cap or co_cap <= 0:
            why = "no company cap"
        elif any(not (sh[k] and sh[k] > 0 and cl[k] and cl[k] > 0 and mc[k] and mc[k] > 0)
                 for k in (h, c)):
            why = "share count or close missing"
        elif abs(sh[h] - sh[c]) <= 1e-9 * max(sh[h], sh[c]):
            why = "same share count on both lines (company-level, not per class)"
        cc, ratio = {}, None
        if why is None:
            cc = {k: sh[k] * cl[k] / fx_of(d.at[k, "market"]) for k in (h, c)}
            ratio = (cc[h] + cc[c]) / co_cap
            if not (RATIO_LO <= ratio <= RATIO_HI):
                why = f"class caps {ratio:.2f}x company cap"
        rec = {"h": d.at[h, "symbol"], "a": d.at[c, "symbol"], "how": how,
               "home": d.at[home, "market"], "company_cap": co_cap,
               "ratio": None if ratio is None else round(ratio, 4),
               "desc": str(d.at[h, "desc"] or "")[:60]}
        # A line the dedupe KEPT over one of the pair (a name twin whose H line
        # lost to a larger same-logoid ADR) must become that line's duplicate
        # once the pair's flags are cleared, or the company counts twice.
        keepers = {k: idx_of.get(d.at[k, "dup_sym"]) for k in (h, c) if d.at[k, "dup"]}
        if why is not None:
            # FALLBACK = the old rule, applied even to name twins the dedupe
            # never merged: the company is counted ONCE, whole, at home.
            d.at[home, "dup"] = False
            d.at[home, "dup_of"] = None
            d.at[home, "dup_sym"] = None
            d.at[other, "dup"] = True
            d.at[other, "dup_of"] = d.at[home, "market"]
            d.at[other, "dup_sym"] = d.at[home, "symbol"]
            _demote_keepers(d, idx_of, {home: keepers[home]} if home in keepers else {}, (h, c))
            report["fallback"].append({**rec, "why": why})
            continue
        scale = co_cap / (cc[h] + cc[c])
        tot_sh = sh[h] + sh[c]
        for k, twin in ((h, c), (c, h)):
            d.at[k, "dup"] = False
            d.at[k, "dup_of"] = None
            d.at[k, "dup_sym"] = None
            d.at[k, "w_cap"] = cc[k] * scale / mc[k]
            d.at[k, "w_lvl"] = sh[k] / tot_sh
            d.at[k, "split_twin"] = d.at[twin, "symbol"]
            d.at[k, "split_home"] = d.at[home, "market"]
        _demote_keepers(d, idx_of, keepers, (h, c))
        # Other lines of the company that were duplicates of the China line (a
        # US ADR represents H/ordinary shares) now point at the Hong Kong line.
        for j in d.index[(d["dup"] == True) & (d["dup_sym"] == d.at[c, "symbol"])]:  # noqa: E712
            if d.at[j, "market"] not in (HK, CN):
                d.at[j, "dup_of"] = HK
                d.at[j, "dup_sym"] = d.at[h, "symbol"]
        report["split"].append({**rec, "h_cap": cc[h] * scale, "a_cap": cc[c] * scale,
                                "h_w_lvl": round(sh[h] / tot_sh, 4)})
    n_s, n_f = len(report["split"]), len(report["fallback"])
    moved = sum(r["h_cap"] for r in report["split"])
    log(f"  share classes: {n_s} A+H companies split "
        f"(${moved / 1e12:.2f}T of H-share capital counted in Hong Kong), "
        f"{n_f} fell back to one line")
    return d, report


def fill_from_twin(d, fx_of, split=None, *, lvl_cols=(), lvl_local=False, ev_cols=(),
                   price_cols=(), inv_price_cols=(), rate_cols=(), derived=None,
                   close_col="close", sym_col="symbol", mkt_col="market"):
    """Fill a split line's MISSING company-level fields from its twin.

    Before the split a gap on the H line was invisible (the line was dropped);
    now each class piece needs its own levels, or ICBC's Hong Kong piece carries
    cap and no revenue. Fills only where the line's value is NaN and the twin's
    is present — a served value is never overwritten. Twins come from `split`
    (dup_lines.json) or the frame's own `split_twin` column.

      lvl_cols        company levels: copied, converted between the two listing
                      currencies when `lvl_local` (else they are already USD)
      ev_cols         [(ev_col, cap_col, cap_scale, positive)]: the line's own cap
                      plus the twin's EV-minus-cap (net debt), converted likewise
      price_cols      multiples on the line's OWN close (P/E, P/B): the twin's
                      times the USD price ratio close_x/fx_x / (close_y/fx_y)
      inv_price_cols  yields on the line's own price: the inverse ratio
      rate_cols       company rates: copied
      derived         {col: fn(frame) -> Series}, recomputed last from the
                      filled inputs (a P/S from the filled revenue)

    Returns (d, {field: rows filled})."""
    counts = {}
    if split:
        twin_of = {s: (v.get("twin") or [None])[0] for s, v in split.items()}
    elif "split_twin" in d.columns:
        twin_of = {s: t for s, t in zip(d[sym_col], d["split_twin"]) if _text(t)}
    else:
        return d, counts
    idx_of = {s: i for i, s in zip(d.index, d[sym_col])}
    xs, ys = [], []
    for i, s in zip(d.index, d[sym_col]):
        j = idx_of.get(twin_of.get(s))
        if j is not None and j != i:
            xs.append(i)
            ys.append(j)
    if not xs:
        return d, counts
    fx_x = np.array([fx_of(m) for m in d.loc[xs, mkt_col]], dtype=float)
    fx_y = np.array([fx_of(m) for m in d.loc[ys, mkt_col]], dtype=float)
    conv = fx_x / fx_y if lvl_local else np.ones(len(xs))

    def col(c, rows):
        if c not in d.columns:
            return np.full(len(rows), np.nan)
        return pd.to_numeric(d.loc[rows, c], errors="coerce").to_numpy(dtype=float)

    def put(c, vals):
        if c not in d.columns:
            return
        m = np.isnan(col(c, xs)) & np.isfinite(vals)
        if m.any():
            d.loc[np.asarray(xs)[m], c] = vals[m]
            counts[c] = counts.get(c, 0) + int(m.sum())

    for c in lvl_cols:
        put(c, col(c, ys) * conv)
    for c, cap_c, scale, positive in ev_cols:
        v = col(cap_c, xs) * scale + (col(c, ys) - col(cap_c, ys) * scale) * conv
        put(c, np.where(v > 0, v, np.nan) if positive else v)
    px_x = col(close_col, xs) / fx_x
    px_y = col(close_col, ys) / fx_y
    ok = (px_x > 0) & (px_y > 0)
    for c in price_cols:
        put(c, np.where(ok, col(c, ys) * px_x / np.where(ok, px_y, 1), np.nan))
    for c in inv_price_cols:
        put(c, np.where(ok, col(c, ys) * px_y / np.where(ok, px_x, 1), np.nan))
    for c in rate_cols:
        put(c, col(c, ys))
    for c, fn in (derived or {}).items():
        put(c, pd.to_numeric(fn(d.loc[xs]), errors="coerce").to_numpy(dtype=float))
    return d, counts


def load_lines(path=None, warn=print):
    """(dups, split) from dup_lines.json — `dups` maps a symbol excluded from
    every total to the market that keeps its company; `split` maps an A+H line
    to its {w_cap, w_lvl, twin, home}. Missing file -> ({}, {}) with a warning,
    the same degrade the rotation engine always had."""
    p = Path(path) if path else DUP_LINES
    try:
        env = json.loads(p.read_text())
    except Exception as e:                                   # noqa: BLE001
        warn(f"  WARN: {p.name} unavailable ({e.__class__.__name__}) — "
             "totals will count cross-listings twice")
        return {}, {}
    return (env.get("symbols") or {}), (env.get("split") or {})


def weights(df, split=None, sym_col="symbol"):
    """(w_cap, w_lvl) Series aligned to df.index; 1.0 for every line that is
    the only line of its company."""
    if split:
        sym = df[sym_col]
        wc = sym.map(lambda s: (split.get(s) or {}).get("w_cap"))
        wl = sym.map(lambda s: (split.get(s) or {}).get("w_lvl"))
    elif "w_cap" in df.columns:
        wc, wl = df["w_cap"], df["w_lvl"]
    else:
        one = pd.Series(1.0, index=df.index)
        return one, one
    return (pd.to_numeric(wc, errors="coerce").fillna(1.0),
            pd.to_numeric(wl, errors="coerce").fillna(1.0))


def weighted_view(df, dups=None, split=None, *, cap_cols=("mcap", "mcap_ff"),
                  lvl_cols=(), ev_cols=(), ev_cap_col=None, sym_col="symbol"):
    """The frame a TOTAL must be computed over.

    Drops fungible duplicates (from `dups`, or the frame's own `dup` column),
    then scales each A+H line to its class: cap columns by w_cap, level columns
    by w_lvl, and EV columns as class cap + the class's share of net debt —
    ev' = cap*w_cap + (ev - cap)*w_lvl, with `ev_cap_col` the company cap in
    the EV's own units. Rows that are the only line of their company pass
    through untouched, so on a tape with no A+H names this is exactly the old
    `d[~d.dup]`. Never feed its output to a per-company table: a class line's
    P/E is not the company's."""
    if dups is not None:
        out = df[~df[sym_col].isin(set(dups))]
    elif "dup" in df.columns:
        out = df[~df["dup"].fillna(False).astype(bool)]
    else:
        out = df
    wc, wl = weights(out, split, sym_col)
    if not ((wc != 1.0).any() or (wl != 1.0).any()):
        return out
    out = out.copy()
    if ev_cols:
        base = pd.to_numeric(out[ev_cap_col or cap_cols[0]], errors="coerce")
        for c in ev_cols:
            if c in out.columns:
                ev = pd.to_numeric(out[c], errors="coerce")
                out[c] = base * wc + (ev - base) * wl
    for c in cap_cols:
        if c in out.columns:
            out[c] = pd.to_numeric(out[c], errors="coerce") * wc
    for c in lvl_cols:
        if c in out.columns:
            out[c] = pd.to_numeric(out[c], errors="coerce") * wl
    return out
