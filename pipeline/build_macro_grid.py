#!/usr/bin/env python3
"""Precompute the Macro tab's ▦ Market × sector grid and the 🌐 Countries board's
per-market company aggregates, so the faces open from two small files instead of
aggregating ~16.6k companies (rotation 11 MB + fundamentals 20 MB + valuation 12 MB)
in the browser on every visit.

  python3 pipeline/build_macro_grid.py              build -> web/data/macro_grid.json + countries_board.json
  python3 pipeline/build_macro_grid.py --check      build in memory, print the parity table, no write
  python3 pipeline/build_macro_grid.py --check --oracle   ...and diff EVERY cell against web/app.js run in Node
  python3 pipeline/build_macro_grid.py --data-dir state/snapshots/web_public.pre-data-1013/data --check

A FAITHFUL PORT of the browser path in web/app.js (function names are app.js's):
  rotCountryHtml -> boardRows (applyFilters at the default $/day gate | full tape; dropDupes +
  scaleSplit) -> liveSecs(rows, 'sector_raw') -> secAggRow (medians, breadth, _wtFloors, _wtAgg,
  aggDcf) -> applyAgg (⚖ Weighted stamps wt_* onto med_*) -> countryToUsd (Performance returns,
  USD chip) -> countryAgg (the board rows; the grid's Performance totals) -> countryGridHtml
  (cells, the All-markets row, the All-sectors column, the corner).
Row merges follow the browser's default session: the ▦ face opens on Fwd P/E, which merges
fundamentals.json; picking a Capital metric then merges valuation.json on top (val last). So
Size/Fundamentals/Performance metrics are built on rotation+fundamentals and Capital metrics on
rotation+fundamentals+valuation. Nothing is fetched; only local web/data/*.json is read.

OUTPUT 1 — web/data/macro_grid.json (schema "macro_grid/1"); every per-sector array is indexed
by `sectors`, every per-market array by `markets`:
  as_of (rotation), as_of_fund, as_of_val, built_at, schema, inputs{file: as_of}
  defaults   {stat:"wt", tape:"filtered", mix:"own", ccy:"local", metric:"med_fwd_pe", val_gate:5e7}
  metrics[]  45 = ctryGridMetrics(): {key, label, group, fmt, dp, low_good, heat:[mid,span]|null,
             empty?}. fmt is the cell formatter countryGridHtml prints: x1 | pct1 | spct1 | bar
             (fmtNum(v,0)+'%') | pp1 | sx1 | pct2 | pct0 | money | int. low_good = Rank/shade
             direction. typ_gap_pe is `empty` (sector rows carry no such key: the browser prints '—').
  markets[]  {code, name, bloc, ccy, gdp_usd}, largest full-tape cap first.  sectors[] GICS-11
             (+ 'Other' when the tape has it).
  cells      {n|cap|be_rev|be_eps: {tape: [[per sector] per market]}}: n = companies in the
             market x sector cell (null = no cell: "no data"; < 5 = faded), cap = covered $ cap,
             be_* = base-effect % behind the Rev G / EPS G mark (>= 20).
  mkt        {tape: {n:[per market], cap:[per market]}}: the Min-size filter and default row order.
  rows       {all, filtered}: the scan-line's "N of M" companies at the default toolbar.
  grid       {stat: {tape: {metric: G}}}, stat wt (⚖ Weighted) | med (≈ Typical), tape filtered
             (default $/day gate) | full.   usd: same for the six returns in USD (Currency chip).
  G = {v:[[per sector] per market], world:[per sector] (All-markets row), corner, tot:{own:[per
       market], world:[per market]} (All-sectors column per Mix), order:[sector idx, display
       order], wp:[% of world weight per sector, header tip]}
  Mix moves ONLY tot (the world row and corner do not depend on it). Bloc / Min-size / picks only
  hide ROWS (the world row is always every market), so they stay client-side. vs-World, Rank and
  shading are derived client-side (client_cells() below is the reference); values are stored so
  all three print exactly what the browser prints from exact values (round_grid).

OUTPUT 2 — web/data/countries_board.json (schema "countries_board/1"): the 🌐 board rows
countryAgg returns, before the client's sort / bloc / min / picks:
  faces{perf|fund|cap: [keys]}, board{face: {stat: {tape: [row per market]}}}, usd{stat: {tape:
  [perf rows in USD]}}; row = {market, n, nSecs, cap, cap_ff, rev, cap_gdp, rev_gdp, mkt_share,
  base_eff{med_rev_g, med_eps_g}, own{k}, world{k}, cov{k}} incl. typ_gap_pe (fund) and
  perp_vs_bar (cap) derived as rotCountryHtml does. A board narrowed to ONE sector is the grid
  cell itself (own = world = cell, cov = 1), so it needs nothing more.

Values keep printed precision + 2 digits (more only where a print would change). Idempotent;
atomic writes (tmp + os.replace). Runtime ~3 s.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / 'web' / 'data'
GRID_FILE = 'macro_grid.json'
BOARD_FILE = 'countries_board.json'
ORACLE_JS = ROOT / 'pipeline' / 'macro_grid_oracle.js'

# ---- constants copied from web/app.js (names kept) ---------------------------------------
DEFAULT_VAL = 50_000_000            # DEFAULT_VAL: the toolbar's $/day gate = the "Filtered" tape
WINSOR_K = 8
RATIO_CAP = 20
BASE_EFF_RATIO = 10
BASE_EFF_FLAG = 20
DCF_YRS, DCF_GT, DCF_TAX = 7, 0.04, 0.21

MARKET_OF_REGION = {'United States': 'US'}
REGION_OF_MARKET = {'US': 'United States'}
CTRY_BLOC = {
    'US': 'AMER', 'Canada': 'AMER',
    'India': 'APAC', 'Japan': 'APAC', 'Korea': 'APAC', 'Hong Kong': 'APAC',
    'Taiwan': 'APAC', 'Singapore': 'APAC', 'Australia': 'APAC',
    'UK': 'EMEA', 'Germany': 'EMEA', 'France': 'EMEA', 'Switzerland': 'EMEA',
    'Netherlands': 'EMEA', 'Italy': 'EMEA', 'Spain': 'EMEA', 'Sweden': 'EMEA',
    'Denmark': 'EMEA', 'Norway': 'EMEA', 'Poland': 'EMEA', 'Finland': 'EMEA',
}
CTRY_CCY = {
    'US': None, 'India': 'INR', 'Japan': 'JPY', 'Korea': 'KRW',
    'Hong Kong': 'HKD', 'Taiwan': 'TWD', 'Canada': 'CAD', 'Singapore': 'SGD',
    'Australia': 'AUD',
    'UK': 'GBP', 'Germany': 'EUR', 'France': 'EUR', 'Switzerland': 'CHF',
    'Netherlands': 'EUR', 'Italy': 'EUR', 'Spain': 'EUR', 'Sweden': 'SEK',
    'Denmark': 'DKK', 'Norway': 'NOK', 'Poland': 'PLN', 'Finland': 'EUR',
}
_NO_CCY = object()                  # a market absent from CTRY_CCY (e.g. China): left in local
CTRY_FX_KEY = {'med_1w': 'chg5d', 'med_1m': 'chg1m', 'med_3m': 'chg3m',
               'med_6m': 'chg6m', 'med_ytd': 'ytd', 'med_1y': None}
CTRY_RATIO_KEYS = {'med_fwd_pe', 'med_pe', 'med_pb'}
CTRY_RATIO_COV = {'med_fwd_pe': 'cov_fwd_pe', 'med_pe': 'cov_pe', 'med_pb': 'cov_pb'}
CTRY_WEIGHT_BASIS = {
    'med_op_margin': 'den_op_margin', 'med_roic': 'den_roic',
    'med_rev_g': 'den_rev_g', 'med_eps_g': 'den_eps_g', 'med_ev_s': 'den_ev_s',
    'breadth50': 'den_b50', 'breadth200': 'den_b200',
}
CTRY_RET_W = {'med_1w': 'capb_1w', 'med_1m': 'capb_1m', 'med_3m': 'capb_3m',
              'med_6m': 'capb_6m', 'med_ytd': 'capb_ytd', 'med_1y': 'capb_1y'}
CTRY_BASE_EFF = {'med_rev_g': 'base_eff_rev', 'med_eps_g': 'base_eff_eps'}
CTRY_LOWGOOD = {
    'med_fwd_pe', 'med_pe', 'med_pb', 'med_ev_s', 'med_ev_ebitda', 'med_nd_ebitda',
    'med_wacc', 'med_perp_g', 'perp_vs_bar', 'med_hurdle', 'med_x_vs_now',
    'med_implied_x', 'med_req_cagr', 'med_cod_eff', 'med_accruals', 'med_dso',
    'pct_demanding', 'pct_must_accelerate', 'pct_burns', 'pct_lowconf', 'pct_accrual_pos',
}
AGG_MAP = [
    ('med_fwd_pe', 'wt_fwd_pe'), ('med_pe', 'wt_pe'), ('med_pb', 'wt_pb'),
    ('med_ev_s', 'wt_ev_s'), ('med_fcf_yield', 'wt_fcf_yield'),
    ('med_rev_g', 'wt_rev_g'), ('med_eps_g', 'wt_eps_g'),
    ('med_op_margin', 'wt_op_margin'), ('med_roic', 'wt_roic'),
    ('med_upside', 'wt_upside'), ('med_shy', 'wt_shy'),
    ('pct_margin_exp', 'wt_margin_exp'), ('pct_rev_accel', 'wt_rev_accel'),
    ('pct_beat_both', 'wt_beat_both'), ('pct_profitable', 'wt_profitable'),
    ('med_implied_x', 'wt_implied_x'), ('med_ev_ebitda', 'wt_ev_ebitda'),
    ('med_x_vs_now', 'wt_x_vs_now'), ('med_perp_g', 'wt_perp_g'),
    ('med_roic_spread', 'wt_roic_spread'), ('med_fdep', 'wt_fdep'),
    ('med_wacc', 'wt_wacc'), ('med_req_g0', 'wt_req_g0'),
    ('med_req_cagr', 'wt_req_cagr'), ('med_hurdle', 'wt_hurdle'),
    ('med_accruals', 'wt_accruals'), ('med_cod_eff', 'wt_cod_eff'),
    ('med_dso', 'wt_dso'), ('med_capex_int', 'wt_capex_int'),
    ('med_roic_cap', 'wt_roic_cap'), ('pct_demanding', 'wt_demanding'),
    ('pct_burns', 'wt_burns'), ('pct_must_accelerate', 'wt_must_accelerate'),
    ('pct_lowconf', 'wt_lowconf'), ('pct_accrual_pos', 'wt_accrual_pos'),
    ('med_1w', 'wt_1w'), ('med_1m', 'wt_1m'), ('med_3m', 'wt_3m'),
    ('med_6m', 'wt_6m'), ('med_ytd', 'wt_ytd'), ('med_1y', 'wt_1y'),
    ('breadth50', 'wt_breadth50'), ('breadth200', 'wt_breadth200'),
]

# ctryGridMetrics(): Size & weight, then countryCols('fund'|'cap'|'perf'), perp_vs_bar excluded.
# (key, label, fmt, heat spec countryCols carries or None)
SIZE_METRICS = [
    ('cap', 'Market cap ($)', 'money', None),
    ('cap_share', 'Weight in its own market', 'pct1', None),
    ('cap_gdp', 'Market cap / GDP', 'pct1', None),
    ('rev_gdp', 'Revenue / GDP', 'pct1', None),
    ('n', 'Companies', 'int', None),
]
FUND_METRICS = [
    ('med_fwd_pe', 'Fwd P/E', 'x1', None), ('med_pe', 'P/E', 'x1', None),
    ('med_pb', 'P/B', 'x1', None), ('med_ev_s', 'EV/S', 'x1', None),
    ('med_fcf_yield', 'FCF Yld', 'pct1', [3, 3]), ('med_rev_g', 'Rev G', 'spct1', [5, 10]),
    ('med_eps_g', 'EPS G', 'spct1', [5, 20]), ('med_op_margin', 'Op Mgn', 'pct1', None),
    ('med_roic', 'Return', 'pct1', [8, 10]), ('med_nd_ebitda', 'ND/EBITDA', 'x1', None),
    ('pct_margin_exp', 'Mgn Exp', 'bar', None), ('pct_rev_accel', 'Rev Acc', 'bar', None),
    ('pct_beat_both', 'Beat Both', 'bar', None), ('pct_profitable', 'Profit%', 'bar', None),
    ('typ_gap_pe', 'Typ − Mkt', 'sx1', [0, -6]),
]
CAP_METRICS = [
    ('med_roic_spread', 'ROIC−WACC', 'pp1', [-2, 8]),
    ('med_perp_g', 'Perp g', 'pct2', None), ('med_hurdle', 'Hurdle', 'pp1', [0, -10]),
    ('med_roic_cap', 'ROIC', 'pct1', [8, 10]), ('med_req_cagr', 'Req g', 'pct1', None),
    ('med_wacc', 'WACC', 'pct1', None), ('med_implied_x', 'Exit ×', 'x1', None),
    ('med_ev_ebitda', 'EV/EBITDA', 'x1', None), ('med_x_vs_now', 'Re-rate', 'sx1', [0, -4]),
    ('pct_demanding', 'Demanding', 'bar', None), ('pct_must_accelerate', 'Must accel', 'bar', None),
    ('pct_burns', 'Burns', 'pct0', [40, -35]), ('med_accruals', 'Accruals', 'pct1', [0, -4]),
    ('pct_accrual_pos', 'Accr +', 'bar', None), ('med_fdep', 'FDep', 'pct0', None),
    ('pct_lowconf', 'Low-conf', 'bar', None), ('med_capex_int', 'Capex %', 'pct1', None),
    ('med_cod_eff', 'CoD', 'pct1', None),
]
PERF_METRICS = [
    ('med_1w', '1W', 'spct1', [0, 4]), ('med_1m', '1M', 'spct1', [0, 8]),
    ('med_3m', '3M', 'spct1', [0, 15]), ('med_6m', '6M', 'spct1', [0, 25]),
    ('med_ytd', 'YTD', 'spct1', [0, 20]), ('med_1y', '1Y', 'spct1', [0, 30]),
    ('breadth50', 'Breadth 50d', 'bar', None),
]
GROUPS = [('Size & weight', SIZE_METRICS), ('Fundamentals', FUND_METRICS),
          ('Capital', CAP_METRICS), ('Performance', PERF_METRICS)]
SIZE_KEYS = {m[0] for m in SIZE_METRICS}
GRID_SUM = {'cap', 'n'}
GRID_GDP = {'cap_gdp': 'cap', 'rev_gdp': 'rev'}
PERF_KEYS = [m[0] for m in PERF_METRICS]
FUND_KEYS = [m[0] for m in FUND_METRICS]
CAP_FACE_KEYS = ['med_roic_spread', 'perp_vs_bar'] + [m[0] for m in CAP_METRICS[1:]]
RET_KEYS = [k for k in PERF_KEYS if k in CTRY_FX_KEY]
FMT_DP = {'x1': 1, 'pct1': 1, 'spct1': 1, 'bar': 0, 'pp1': 1, 'pp2': 2, 'sx1': 1, 'pct2': 2,
          'pct0': 0, 'money': None, 'int': 0}
# ctryUnitOf(fn): the unit a vs-World delta carries — a percentage difference is points.
FMT_UNIT = {'x1': '×', 'sx1': '×', 'pct1': 'pp', 'spct1': 'pp', 'bar': 'pp', 'pp1': 'pp',
            'pp2': 'pp', 'pct2': 'pp', 'pct0': 'pp', 'money': '', 'int': ''}
BOARD_FMT = dict({m[0]: m[2] for _, lst in GROUPS for m in lst}, perp_vs_bar='pp2')

# ---- JS value semantics ------------------------------------------------------------------


def _fin(v):
    """app.js _fin: a finite number (booleans are not numbers in JS)."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _pos(v):
    return _fin(v) and v > 0


def is_nil(v):
    """app.js isNil: null/undefined or a non-finite number."""
    if v is None:
        return True
    if isinstance(v, float) and not math.isfinite(v):
        return True
    return False


def _num(v):
    return float(v) if _fin(v) else math.nan


def _nn(x):
    """numpy scalar / NaN -> JSON-able float or None."""
    if x is None:
        return None
    x = float(x)
    return x if math.isfinite(x) else None


def js_round(v, dp):
    """Number.toLocaleString rounding: ICU rounds the SHORTEST decimal form of the double half
    away from zero — (15.95).toLocaleString(…1 digit) is "16.0" where toFixed gives "15.9".
    Python's repr is the same shortest round-trip form."""
    q = Decimal(1).scaleb(-dp) if dp > 0 else Decimal(1)
    return float(Decimal(repr(float(v))).quantize(q, rounding=ROUND_HALF_UP))


def fmt_num(v, dp):
    if is_nil(v):
        return '—'
    return f'{js_round(v, dp):,.{dp}f}'


def fmt_cell(v, fmt):
    """The text countryGridHtml's cell() prints for a value."""
    if is_nil(v):
        return '—'
    if fmt == 'x1':
        return fmt_num(v, 1) + '×'
    if fmt == 'pct1':
        return fmt_num(v, 1) + '%'
    if fmt == 'spct1':
        return ('+' if v > 0 else '') + fmt_num(v, 1) + '%'
    if fmt in ('bar', 'pct0'):
        return fmt_num(v, 0) + '%'
    if fmt == 'pp1':
        return ('+' if v > 0 else '') + fmt_num(v, 1) + 'pp'
    if fmt == 'pp2':
        return ('+' if v > 0 else '') + fmt_num(v, 2) + 'pp'
    if fmt == 'sx1':
        return ('+' if v > 0 else '') + fmt_num(v, 1) + '×'
    if fmt == 'pct2':
        return fmt_num(v, 2) + '%'
    if fmt == 'int':
        return f'{int(js_round(v, 0)):,}'
    if fmt == 'num1':
        return fmt_num(v, 1)
    if fmt == 'num0':
        return fmt_num(v, 0)
    if fmt == 'money':
        a = abs(v)
        if a >= 1e12:
            return '$' + fmt_num(v / 1e12, 2) + 'T'
        if a >= 1e9:
            return '$' + fmt_num(v / 1e9, 1) + 'B'
        if a >= 1e6:
            return '$' + fmt_num(v / 1e6, 1) + 'M'
        if a >= 1e3:
            return '$' + fmt_num(v / 1e3, 1) + 'K'
        return '$' + fmt_num(v, 0)
    return fmt_num(v, 1)


# ---- inputs ------------------------------------------------------------------------------


def _load(path):
    with open(path, encoding='utf-8') as fh:
        return json.load(fh)


def expand_rows(env):
    """expandColumnar semantics for both a row list and a row dict keyed by symbol."""
    rows, cols = env.get('rows'), env.get('cols')
    if not isinstance(cols, list):
        return rows
    def ex(a):
        if not isinstance(a, list):
            return a
        return {c: a[i] for i, c in enumerate(cols) if i < len(a) and a[i] is not None}
    if isinstance(rows, list):
        return [ex(a) for a in rows]
    if isinstance(rows, dict):
        return {k: ex(a) for k, a in rows.items()}
    return rows


def load_inputs(data_dir: Path):
    rot = _load(data_dir / 'rotation.json')
    fund = _load(data_dir / 'fundamentals.json')
    val = _load(data_dir / 'valuation.json')
    def opt(name):
        p = data_dir / name
        try:
            return _load(p) if p.exists() else None
        except (OSError, ValueError):
            return None
    dup = opt('dup_lines.json') or {}
    gdp = opt('gdp.json') or {}
    fx = opt('fx.json') or {}
    rows = expand_rows(rot)
    if not isinstance(rows, list) or not rows:
        raise SystemExit('rotation.json has no rows')
    frows = expand_rows(fund) or {}
    vrows = expand_rows(val) or {}
    split = {}
    for sym, s in (dup.get('split') or {}).items():
        if isinstance(s, dict) and _pos(s.get('w_cap')) and _pos(s.get('w_lvl')):
            split[sym] = s
    fx_rows = expand_rows(fx) if isinstance(fx.get('rows'), list) else []
    cross = {}
    for r in fx_rows or []:
        if isinstance(r, dict) and r.get('base') == 'USD':
            cross[r.get('quote')] = r
    gdp_m = {m: (e or {}).get('gdp_usd') for m, e in (gdp.get('markets') or {}).items()}
    return {
        'rot_rows': rows, 'fund_rows': frows, 'val_rows': vrows,
        'dups': dup.get('symbols') or {}, 'split': split,
        'gdp': {m: g for m, g in gdp_m.items() if g}, 'cross': cross,
        'constants': val.get('constants') or {},
        'as_of': rot.get('as_of'), 'as_of_fund': fund.get('as_of'), 'as_of_val': val.get('as_of'),
        'inputs': {'rotation.json': rot.get('as_of'), 'fundamentals.json': fund.get('as_of'),
                   'valuation.json': val.get('as_of'), 'dup_lines.json': dup.get('as_of'),
                   'gdp.json': gdp.get('as_of'), 'fx.json': fx.get('as_of')},
    }


# ---- boardRows: filter, then dropDupes / scaleSplit --------------------------------------


def scale_split(r, s):
    """app.js scaleSplit: a share-class line as a company row."""
    wc, wl = s['w_cap'], s['w_lvl']
    k = wc / wl
    o = dict(r)
    def put(key, ok, fn):
        if _fin(r.get(key)):
            o[key] = fn(r[key]) if ok else None
    for key in ('mcap', 'mcap_ff', 'mcap_u'):
        put(key, True, lambda v: v * wc)
    put('ps', True, lambda v: v * k)
    for key in ('fcf_yield', 'fcf_sbc_yield'):
        put(key, True, lambda v: v / k)
    for key in ('dcf_rev', 'dcf_fcf', 'dcf_ebit', 'dcf_ebitda'):
        put(key, True, lambda v: v * wl)
    ps = r['ps'] if _pos(r.get('ps')) else None
    put('ev_s', ps, lambda v: v + ps * (k - 1))
    f = (1 + ps * (k - 1) / r['ev_s']) if (ps and _pos(r.get('ev_s'))) else None
    fp = f if _pos(f) else None
    put('dcf_ev', f is not None, lambda v: v * wl * f)
    put('ev_ebitda_now', f is not None, lambda v: v * f)
    put('ebit_ev', fp, lambda v: v / fp)
    put('fdep', fp, lambda v: v / fp)
    fd = r.get('fdep')
    put('implied_x', bool(fp and _fin(fd) and fd < 1), lambda v: v * (fp - fd) / (1 - fd))
    put('x_vs_now', _fin(o.get('implied_x')) and _fin(o.get('ev_ebitda_now')),
        lambda v: o['implied_x'] - o['ev_ebitda_now'])
    return o


def board_rows(rows, tape, dups, split):
    """boardRows(env, filtered, {allRegions:true, skipShort:true}) at the default toolbar:
    'filtered' keeps avg_val20 >= DEFAULT_VAL (search/watchlist/column funnels empty by default);
    'full' is the whole tape. Cross-listings cut, share classes scaled."""
    out = []
    for r in rows:
        if tape == 'filtered':
            av = r.get('avg_val20')
            if not (_fin(av) and av >= DEFAULT_VAL):
                continue
        if r.get('symbol') in dups:
            continue
        s = split.get(r.get('symbol'))
        out.append(scale_split(r, s) if s else r)
    return out


# ---- liveSecs / secAggRow / _wtAgg, vectorised over buckets ------------------------------

NUM_FIELDS = ['mcap', 'mcap_ff', 'ps', 'pe', 'fwd_pe', 'pb', 'ev_s', 'op_margin', 'fcf_yield',
              'rev_g', 'ni_g', 'eps_g', 'roic', 'roe', 'upside', 'shy', 'opm_delta', 'rev_accel',
              'eps_surp', 'rev_surp', 'nd_ebitda', 'implied_x', 'ev_ebitda_now', 'x_vs_now',
              'implied_g', 'roic_spread', 'fdep', 'wacc', 'req_g0', 'req_cagr', 'hurdle',
              'accruals', 'dcf_rev', 'dcf_fcf', 'dcf_ebit', 'dcf_ebitda', 'dcf_ev', 'dcf_g0',
              'cod_eff', 'dso', 'capex_int', 'gbar', 'r_1w', 'r_1m', 'r_3m', 'r_6m', 'ytd', 'r_1y']
BOOL_FIELDS = ['above50', 'above200', 'lowconf']
RET_FIELDS = [('1w', 'r_1w'), ('1m', 'r_1m'), ('3m', 'r_3m'), ('6m', 'r_6m'),
              ('ytd', 'ytd'), ('1y', 'r_1y')]


def dcf_const(market, constants):
    c = constants.get(market) if market else None
    tax = c['tax'] if (c and _fin(c.get('tax'))) else DCF_TAX
    gt = c['terminal_bar'] if (c and _fin(c.get('terminal_bar'))) else DCF_GT
    return tax, gt


def dcf_fade(d, g0, wacc, gt, tax):
    rev, fcf, ebit = d['rev'], d['fcf'], d['ebit']
    m0 = fcf / rev if rev > 0 else math.nan
    nopat = ebit * (1 - tax)
    mT = nopat / rev if rev > 0 else math.nan
    if not (nopat > 0) or not (-0.5 <= mT <= 0.6):
        mT = m0
    pv, fade, revT, f = 0.0, 1.0, rev, fcf
    for yr in range(1, DCF_YRS + 1):
        g = g0 + (gt - g0) * (yr / DCF_YRS)
        revT *= (1 + g)
        fade *= (1 + g)
        m = m0 + (mT - m0) * (yr / DCF_YRS)
        f = revT * m
        pv += f / math.pow(1 + wacc, yr - 0.5)
    return pv, f, fade


def dcf_terminal(f, g, wacc, roic_t):
    rr = min(0.95, max(0.0, g / roic_t))
    return f * (1 + g) * (1 - rr) / (wacc - g)


def path_cagr(g0, gt, yrs=7):
    m = 1.0
    for yr in range(1, yrs + 1):
        m *= 1 + g0 + (gt - g0) * (yr / yrs)
    return math.pow(m, 1 / yrs) - 1


def dcf_forward_ev(d, g0, wacc, roic_t, gt, tax):
    pv, f, _ = dcf_fade(d, g0, wacc, gt, tax)
    return pv + dcf_terminal(f, gt, wacc, roic_t) / math.pow(1 + wacc, DCF_YRS - 0.5)


def dcf_roic_t(roic_pct, wacc):
    if is_nil(roic_pct):
        return wacc
    return max(wacc, wacc + 0.5 * (min(roic_pct / 100, 0.60) - wacc))


def dcf_solve_g0(d, wacc, roic_t, gt, tax):
    lo, hi = -0.50, 1.50
    for _ in range(60):
        mid = (lo + hi) / 2
        if dcf_forward_ev(d, mid, wacc, roic_t, gt, tax) < d['ev']:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def dcf_solve_perp_g(tv_req, f, wacc, roic_t):
    if not _fin(tv_req) or not _fin(f) or not (f > 0) or not (tv_req > 0):
        return None
    lo0, hi0 = -0.50, wacc - 0.005
    if not (hi0 > lo0):
        return None
    lo, hi = lo0, hi0
    for _ in range(60):
        mid = (lo + hi) / 2
        if dcf_terminal(f, mid, wacc, roic_t) < tv_req:
            lo = mid
        else:
            hi = mid
    g = (lo + hi) / 2
    return {'g': g, 'unbounded': g > hi0 - 1e-4, 'floored': g < lo0 + 1e-4}


def agg_dcf(A, wacc, roic_pct, gt, tax):
    """app.js aggDcf: the reverse DCF run once on a sector's summed levels."""
    if not A or not (A['ev'] > 0) or not _fin(A['rev']) or not _fin(A['fcf']):
        return None
    roic_t = dcf_roic_t(roic_pct, wacc)
    out = {'ev_ebitda': A['ev'] / A['ebitda'] if A['ebitda'] > 0 else None}
    own_g = min(0.25, max(-0.05, A['ownG'] if _fin(A.get('ownG')) else 0.05))
    pv, f, fade = dcf_fade(A, own_g, wacc, gt, tax)
    disc_n = 1 / math.pow(1 + wacc, DCF_YRS - 0.5)
    tv_req = (A['ev'] - pv) / disc_n
    ebitda_n = A['ebitda'] * fade
    out['fdep'] = 100 * pv / A['ev'] if A['ev'] > 0 else None
    out['implied_x'] = (tv_req * math.pow(1 + wacc, 0.5) / ebitda_n
                        if (ebitda_n > 0 and tv_req > 0) else None)
    out['x_vs_now'] = (out['implied_x'] - out['ev_ebitda']
                       if (_fin(out['implied_x']) and _fin(out['ev_ebitda'])) else None)
    pg = dcf_solve_perp_g(tv_req, f, wacc, roic_t)
    out['perp_unbounded'] = bool(pg and pg['unbounded'])
    out['perp_g'] = None if (not pg or pg['unbounded'] or pg['floored']) else 100 * pg['g']
    g0 = dcf_solve_g0(A, wacc, roic_t, gt, tax)
    if g0 <= -0.4995 or g0 >= 1.4995:
        out['req_g0'] = out['req_cagr'] = None
    else:
        out['req_g0'] = 100 * g0
        out['req_cagr'] = 100 * path_cagr(g0, gt)
    return out


def _frame(rows):
    """Company rows -> numeric / boolean / string columns with JS null semantics."""
    cols = {f: np.array([_num(r.get(f)) for r in rows], dtype=float) for f in NUM_FIELDS}
    for f in BOOL_FIELDS:
        vals = [r.get(f) for r in rows]
        cols[f + '__seen'] = np.array([v is not None for v in vals], dtype=bool)
        cols[f + '__hit'] = np.array([bool(v) for v in vals], dtype=bool)
    cols['ret_is_roe'] = np.array([r.get('ret_basis') == 'ROE' for r in rows], dtype=bool)
    cols['unb'] = np.array([r.get('vdict') in ('demanding', 'terminal_bet') for r in rows],
                           dtype=bool)
    cols['market_s'] = [r.get('market') for r in rows]
    return cols


def live_secs(rows, gdp, constants):
    """liveSecs(rows, 'sector_raw') -> one dict per market x sector bucket (before applyAgg),
    in first-appearance order, with every field secAggRow / _wtAgg / liveSecs set."""
    keys, meta = [], []
    for r in rows:
        sec = r.get('sector_raw') or r.get('sector')
        reg = r.get('region') or 'United States'
        if not sec:
            keys.append(None)
            continue
        keys.append(reg + ' ' + sec)
    keep = [i for i, k in enumerate(keys) if k is not None]
    rows = [rows[i] for i in keep]
    keys = [keys[i] for i in keep]
    codes, uniq = pd.factorize(pd.Series(keys, dtype=object), sort=False)
    G = len(uniq)
    first = {}
    for i, g in enumerate(codes):
        first.setdefault(int(g), i)
    for g in range(G):
        r0 = rows[first[g]]
        reg = r0.get('region') or 'United States'
        meta.append((reg, MARKET_OF_REGION.get(reg, reg), r0.get('sector_raw') or r0.get('sector')))
    X = _frame(rows)
    n_rows = np.bincount(codes, minlength=G).astype(float)

    def gsum(x, mask=None):
        w = np.where(mask, x, 0.0) if mask is not None else x
        return np.bincount(codes, weights=w, minlength=G)

    def gmedian(x, mask=None):
        """_lsMed per bucket: median of the non-nil values, null under three."""
        m = np.isfinite(x) if mask is None else (mask & np.isfinite(x))
        s = pd.Series(x[m]).groupby(codes[m])
        med, cnt = s.median(), s.size()
        out = np.full(G, np.nan)
        ok = cnt[cnt >= 3].index
        out[ok.values] = med[ok].values
        return out

    def gshare(seen, hit):
        sn = np.bincount(codes, weights=seen.astype(float), minlength=G)
        ht = np.bincount(codes, weights=(seen & hit).astype(float), minlength=G)
        with np.errstate(invalid='ignore', divide='ignore'):
            return np.where(sn >= 3, 100 * ht / np.where(sn > 0, sn, 1), np.nan)

    fin = np.isfinite
    mcap = X['mcap']
    c = np.where(fin(mcap) & (mcap > 0), mcap, 0.0)
    live = c > 0
    mff = X['mcap_ff']
    cap = gsum(c)
    cap_ff = gsum(np.where(live, np.where(fin(mff) & (mff > 0), mff, mcap), 0.0))

    # _wtFloors: per bucket, a fifth-of-a-median... median/WINSOR_K of the positive multiples
    floors = {}
    for k in ('pe', 'fwd_pe', 'pb', 'ev_s'):
        x = X[k]
        pos = fin(x) & (x > 0)
        s = pd.Series(x[pos]).groupby(codes[pos])
        med, cnt = s.median(), s.size()
        fl = np.zeros(G)
        ok = cnt[cnt >= 5].index
        fl[ok.values] = np.where(med[ok].values > 0, med[ok].values / WINSOR_K, 0.0)
        floors[k] = fl[codes]

    def wz(v, k):
        fl = floors[k]
        return np.where((fl != 0) & (v < fl), fl, v)

    with np.errstate(invalid='ignore', divide='ignore', over='ignore'):
        ps, pe, fpe, pb, evs = X['ps'], X['pe'], X['fwd_pe'], X['pb'], X['ev_s']
        rev = np.where(live & fin(ps) & (ps > 0), c / ps, np.nan)
        ni = np.where(live & fin(pe) & (pe > 0), c / pe, np.nan)
        bk = np.where(live & fin(pb) & (pb > 0), c / pb, np.nan)
        niW = np.where(live & fin(pe) & (pe > 0), c / wz(pe, 'pe'), np.nan)
        feW = np.where(live & fin(fpe) & (fpe > 0), c / wz(fpe, 'fwd_pe'), np.nan)
        bkW = np.where(live & fin(pb) & (pb > 0), c / wz(pb, 'pb'), np.nan)
        evW = np.where(fin(evs) & fin(rev), wz(evs, 'ev_s') * rev, np.nan)
        opm = X['op_margin']
        eb = np.where(fin(opm) & fin(rev), opm / 100 * rev, np.nan)
        fy = X['fcf_yield']
        fcf = np.where(live & fin(fy), fy / 100 * c, np.nan)
        rg_, nig = X['rev_g'], X['ni_g']
        revp = np.where(fin(rev) & fin(rg_) & (rg_ > -95), rev / (1 + rg_ / 100), np.nan)
        nip = np.where(fin(ni) & fin(nig) & (nig > -95), ni / (1 + nig / 100), np.nan)
        roic = X['roic']
        icx = np.where(fin(eb) & fin(roic) & (roic != 0), 100 * eb / roic, np.nan)

        def rc(cur, prev):
            both = fin(cur) & fin(prev)
            return np.where(both, np.minimum(np.maximum(prev, cur / RATIO_CAP), cur * RATIO_CAP), prev)

        acc = {}

        def put(k, num, den):
            m = live & fin(num) & fin(den) & (den > 0)
            acc[k] = (gsum(num, m), gsum(den, m), gsum(c, m))

        put('fwd_pe', c, feW)
        put('pe', c, niW)
        put('pb', c, bkW)
        put('ev_s', evW, rev)
        put('fcf_yield', fcf * 100, c)
        put('rev_g', rev, rc(rev, revp))
        put('eps_g', ni, rc(ni, nip))
        put('op_margin', eb * 100, rev)
        roe_rows = X['ret_is_roe']
        put('roic', np.where(roe_rows, ni * 100, eb * 100), np.where(roe_rows, bk, icx))

        be_rev_m = live & fin(rev) & fin(revp) & (rev > 0) & (revp > 0)
        be_ni_m = live & fin(ni) & fin(nip) & (ni > 0) & (nip > 0)
        BE_rev = (gsum(rev, be_rev_m & (rev > revp * BASE_EFF_RATIO)), gsum(rev, be_rev_m))
        BE_ni = (gsum(ni, be_ni_m & (ni > nip * BASE_EFF_RATIO)), gsum(ni, be_ni_m))

        wm = {}

        def putW(k, v):
            m = live & fin(v)
            wm[k] = (gsum(c, m), gsum(v * c, m))

        for k, f in (('upside', 'upside'), ('shy', 'shy'), ('implied_x', 'implied_x'),
                     ('ev_ebitda', 'ev_ebitda_now'), ('x_vs_now', 'x_vs_now'),
                     ('roic_spread', 'roic_spread'), ('req_g0', 'req_g0'),
                     ('req_cagr', 'req_cagr'), ('hurdle', 'hurdle'), ('accruals', 'accruals'),
                     ('cod_eff', 'cod_eff'), ('dso', 'dso'), ('capex_int', 'capex_int'),
                     ('roic_cap', 'roic')):
            putW(k, X[f])
        putW('perp_g', X['implied_g'] * 100)
        putW('fdep', X['fdep'] * 100)
        putW('wacc', X['wacc'] * 100)
        rq, hu = X['req_cagr'], X['hurdle']
        putW('hbase', np.where(fin(rq) & fin(hu), rq - hu, np.nan))

        br = {}

        def putB(k, ok, hit):
            m = live & ok
            br[k] = (gsum(c, m & hit), gsum(c, m))

        nil = lambda f: ~fin(X[f])
        putB('margin_exp', ~nil('opm_delta'), X['opm_delta'] > 0)
        putB('rev_accel', ~nil('rev_accel'), X['rev_accel'] > 0)
        bb_ok = ~nil('eps_surp') & ~nil('rev_surp')
        putB('beat_both', bb_ok, (X['eps_surp'] > 0) & (X['rev_surp'] > 0))
        putB('profitable', np.ones(len(c), dtype=bool), ~nil('pe'))
        unb = X['unb']
        putB('demanding', unb | (~nil('implied_g') & ~nil('gbar')), unb | (X['implied_g'] > X['gbar']))
        putB('burns', ~nil('roic_spread'), X['roic_spread'] < 0)
        putB('must_accelerate', ~nil('hurdle'), X['hurdle'] > 0)
        putB('lowconf', X['lowconf__seen'], X['lowconf__hit'])
        putB('accrual_pos', ~nil('accruals'), X['accruals'] > 0)
        putB('b50', X['above50__seen'], X['above50__hit'])
        putB('b200', X['above200__seen'], X['above200__hit'])

        for k, f in RET_FIELDS:
            v = X[f]
            g = 1 + v / 100
            m = live & fin(v) & (g > 0.02)
            begin = np.where(m, c / np.where(m, g, 1.0), 0.0)
            wm['ret_' + k] = (gsum(begin, m), gsum(v * begin, m))

        dcf_m = live & fin(X['dcf_rev']) & fin(X['dcf_fcf']) & fin(X['dcf_ebit']) \
            & fin(X['dcf_ebitda']) & fin(X['dcf_ev']) & (X['dcf_ev'] > 0)
        g0 = X['dcf_g0']
        rprev = np.where(fin(g0) & (g0 > -95), X['dcf_rev'] / (1 + g0 / 100), X['dcf_rev'])
        AG = {k: gsum(X['dcf_' + k], dcf_m) for k in ('rev', 'fcf', 'ebit', 'ebitda', 'ev')}
        AG['revPrev'] = gsum(rprev, dcf_m)
        AG['cap'] = gsum(c, dcf_m)
        AG['n'] = np.bincount(codes, weights=dcf_m.astype(float), minlength=G)
    ag_mkt = [None] * G
    mk = X['market_s']
    for i in np.nonzero(dcf_m)[0]:
        g = codes[i]
        if not ag_mkt[g] and mk[i]:
            ag_mkt[g] = mk[i]
    rev_seen = np.bincount(codes, weights=fin(rev).astype(float), minlength=G)
    rev_sum = gsum(np.where(fin(rev), rev, 0.0))

    # ---- medians and breadth (secAggRow), all rows of the bucket ----
    med = {}
    for k, f in (('med_1w', 'r_1w'), ('med_1m', 'r_1m'), ('med_3m', 'r_3m'), ('med_6m', 'r_6m'),
                 ('med_ytd', 'ytd'), ('med_1y', 'r_1y'), ('med_fwd_pe', 'fwd_pe'),
                 ('med_pe', 'pe'), ('med_ev_s', 'ev_s'), ('med_pb', 'pb'),
                 ('med_fcf_yield', 'fcf_yield'), ('med_rev_g', 'rev_g'), ('med_eps_g', 'eps_g'),
                 ('med_op_margin', 'op_margin'), ('med_nd_ebitda', 'nd_ebitda'),
                 ('med_shy', 'shy'), ('med_upside', 'upside'), ('med_implied_x', 'implied_x'),
                 ('med_ev_ebitda', 'ev_ebitda_now'), ('med_x_vs_now', 'x_vs_now'),
                 ('med_roic_spread', 'roic_spread'), ('med_req_g0', 'req_g0'),
                 ('med_req_cagr', 'req_cagr'), ('med_hurdle', 'hurdle'),
                 ('med_accruals', 'accruals'), ('med_cod_eff', 'cod_eff'), ('med_dso', 'dso'),
                 ('med_capex_int', 'capex_int'), ('med_roic_cap', 'roic')):
        med[k] = gmedian(X[f])
    for k, f in (('med_perp_g', 'implied_g'), ('med_fdep', 'fdep'), ('med_wacc', 'wacc')):
        med[k] = gmedian(X[f]) * 100
    med['med_roic'] = gmedian(np.where(X['ret_is_roe'], X['roe'], X['roic']))
    fin_ = lambda f: fin(X[f])
    med['pct_margin_exp'] = gshare(fin_('opm_delta'), X['opm_delta'] > 0)
    med['pct_rev_accel'] = gshare(fin_('rev_accel'), X['rev_accel'] > 0)
    med['pct_beat_both'] = gshare(fin_('eps_surp') & fin_('rev_surp'),
                                  (X['eps_surp'] > 0) & (X['rev_surp'] > 0))
    med['pct_profitable'] = gshare(np.ones(len(codes), dtype=bool), fin_('pe'))
    unb = X['unb']
    med['pct_demanding'] = gshare(unb | (fin_('implied_g') & fin_('gbar')),
                                  unb | (X['implied_g'] > X['gbar']))
    med['pct_burns'] = gshare(fin_('roic_spread'), X['roic_spread'] < 0)
    med['pct_must_accelerate'] = gshare(fin_('hurdle'), X['hurdle'] > 0)
    med['pct_lowconf'] = gshare(X['lowconf__seen'], X['lowconf__hit'])
    med['pct_accrual_pos'] = gshare(fin_('accruals'), X['accruals'] > 0)
    med['breadth50'] = gshare(X['above50__seen'], X['above50__hit'])
    med['breadth200'] = gshare(X['above200__seen'], X['above200__hit'])

    out = []
    for g in range(G):
        reg, mkt, sec = meta[g]
        capg = cap[g]
        V = lambda k: (acc[k][0][g] / acc[k][1][g]) if acc[k][1][g] else None
        C = lambda k: (100 * acc[k][2][g] / capg) if capg else None
        D = lambda k: acc[k][1][g] if acc[k][1][g] > 0 else None
        W = lambda k: (wm[k][1][g] / wm[k][0][g]) if wm[k][0][g] else None
        B = lambda k: (100 * br[k][0][g] / br[k][1][g]) if br[k][1][g] else None
        BD = lambda k: br[k][1][g] if br[k][1][g] > 0 else None
        CB = lambda k: wm['ret_' + k][0][g] or None
        rgv, egv = V('rev_g'), V('eps_g')
        wacc_ = W('wacc')
        roic_ = V('roic') if _fin(V('roic')) else W('roic_cap')
        tax, gt_bar = dcf_const(ag_mkt[g], constants)
        w_ = wacc_ / 100 if _fin(wacc_) else math.nan
        gt = gt_bar if (w_ - gt_bar > 0.01) else w_ - 0.01
        A = None
        if AG['n'][g] >= 3 and _fin(w_) and w_ > 0:
            rp = AG['revPrev'][g]
            A = agg_dcf({'rev': AG['rev'][g], 'fcf': AG['fcf'][g], 'ebit': AG['ebit'][g],
                         'ebitda': AG['ebitda'][g], 'ev': AG['ev'][g],
                         'ownG': (AG['rev'][g] / rp - 1) if rp > 0 else None},
                        w_, roic_, gt, tax)
        hb = W('hbase')
        x = {
            'region': reg, 'market': mkt, 'sector': sec, 'n': int(n_rows[g]),
            'cap': capg or None, 'cap_ff': cap_ff[g] or None,
            'rev': rev_sum[g] if rev_seen[g] else None,
            'wt_fwd_pe': V('fwd_pe'), 'wt_pe': V('pe'), 'wt_pb': V('pb'), 'wt_ev_s': V('ev_s'),
            'wt_fcf_yield': V('fcf_yield'),
            'wt_rev_g': None if rgv is None else (rgv - 1) * 100,
            'wt_eps_g': None if egv is None else (egv - 1) * 100,
            'base_eff_rev': (100 * BE_rev[0][g] / BE_rev[1][g]) if BE_rev[1][g] else None,
            'base_eff_eps': (100 * BE_ni[0][g] / BE_ni[1][g]) if BE_ni[1][g] else None,
            'wt_op_margin': V('op_margin'), 'wt_roic': V('roic'),
            'wt_upside': W('upside'), 'wt_shy': W('shy'),
            'wt_margin_exp': B('margin_exp'), 'wt_rev_accel': B('rev_accel'),
            'wt_beat_both': B('beat_both'), 'wt_profitable': B('profitable'),
            'cov_fwd_pe': C('fwd_pe'), 'cov_pe': C('pe'), 'cov_ev_s': C('ev_s'),
            'cov_fcf_yield': C('fcf_yield'), 'cov_rev_g': C('rev_g'), 'cov_eps_g': C('eps_g'),
            'cov_op_margin': C('op_margin'), 'cov_roic': C('roic'), 'cov_pb': C('pb'),
            'den_op_margin': D('op_margin'), 'den_roic': D('roic'), 'den_rev_g': D('rev_g'),
            'den_eps_g': D('eps_g'), 'den_ev_s': D('ev_s'),
            'wt_implied_x': A['implied_x'] if A else None,
            'wt_ev_ebitda': A['ev_ebitda'] if A else None,
            'wt_x_vs_now': A['x_vs_now'] if A else None,
            'wt_perp_g': A['perp_g'] if A else None,
            'wt_fdep': A['fdep'] if A else None,
            'wt_req_g0': A['req_g0'] if A else None,
            'wt_req_cagr': A['req_cagr'] if A else None,
            'wt_hurdle': (A['req_cagr'] - hb) if (A and _fin(A['req_cagr']) and _fin(hb)) else None,
            'wt_roic_spread': (roic_ - wacc_) if (A and _fin(roic_) and _fin(wacc_)) else None,
            'wt_wacc': wacc_,
            'wt_accruals': W('accruals'), 'wt_cod_eff': W('cod_eff'), 'wt_dso': W('dso'),
            'wt_capex_int': W('capex_int'), 'wt_roic_cap': W('roic_cap'),
            'wt_demanding': B('demanding'), 'wt_burns': B('burns'),
            'wt_must_accelerate': B('must_accelerate'), 'wt_lowconf': B('lowconf'),
            'wt_accrual_pos': B('accrual_pos'),
            'wt_1w': W('ret_1w'), 'wt_1m': W('ret_1m'), 'wt_3m': W('ret_3m'),
            'wt_6m': W('ret_6m'), 'wt_ytd': W('ret_ytd'), 'wt_1y': W('ret_1y'),
            'capb_1w': CB('1w'), 'capb_1m': CB('1m'), 'capb_3m': CB('3m'),
            'capb_6m': CB('6m'), 'capb_ytd': CB('ytd'), 'capb_1y': CB('1y'),
            'wt_breadth50': B('b50'), 'wt_breadth200': B('b200'),
            'den_b50': BD('b50'), 'den_b200': BD('b200'),
        }
        for k, arr in med.items():
            x[k] = _nn(arr[g])
        for k in list(x):
            if isinstance(x[k], (np.floating, np.integer)):
                x[k] = _nn(x[k])
        out.append(x)
    # liveSecs tail: cap_share (float-adjusted share of its own market) and the GDP ratios
    mkt_ff = {}
    for x in out:
        if x['cap']:
            mkt_ff[x['region']] = mkt_ff.get(x['region'], 0) + (x['cap_ff'] or x['cap'])
    for x in out:
        tf = mkt_ff.get(x['region'])
        x['cap_share'] = (100 * (x['cap_ff'] or x['cap']) / tf) if (tf and x['cap']) else None
        gg = gdp.get(x['market'])
        x['cap_gdp'] = (100 * x['cap'] / gg) if (gg and x['cap']) else None
        x['rev_gdp'] = (100 * x['rev'] / gg) if (gg and x['rev']) else None
    return out


def apply_agg(secs, weighted):
    """applyAgg: stash the median under typ_*, stamp the ⚖ aggregate onto med_* when weighted."""
    out = []
    for s in secs:
        o = dict(s)
        for m, w in AGG_MAP:
            o['typ_' + m] = s.get(m)
            if weighted:
                o[m] = s.get(w)
        out.append(o)
    return out


def country_to_usd(secs, cross):
    """countryToUsd: restate the return keys of each market's sector rows into USD."""
    out = []
    for s in secs:
        ccy = CTRY_CCY.get(s['market'], _NO_CCY)
        if ccy is None or ccy is _NO_CCY:
            out.append(s)
            continue
        q = cross.get(ccy)
        if not q:
            out.append(s)
            continue
        o = dict(s)
        for k, fxk in CTRY_FX_KEY.items():
            if is_nil(o.get(k)):
                continue
            if not fxk or is_nil(q.get(fxk)):
                o[k] = None
                continue
            o[k] = ((1 + o[k] / 100) / (1 + q[fxk] / 100) - 1) * 100
        out.append(o)
    return out


# ---- countryAgg ---------------------------------------------------------------------------


def country_agg(secs, keys, weighted, gdp, tape_ff=None):
    """app.js countryAgg: one row per market, own-mix and world-mix recombinations."""
    rows = [s if s.get('market') else dict(s, market='US') for s in secs]
    def wOf(s, wk):
        if weighted:
            return (s.get(wk) if wk else s.get('cap')) or 0
        return s.get('n') or 0
    wc = {}
    for s in rows:
        wc[s['sector']] = wc.get(s['sector'], 0) + (s.get('n') or 0)
    worlds = {}
    def world_of(wk):
        e = worlds.get(wk or '')
        if e:
            return e
        m = {}
        for s in rows:
            m[s['sector']] = m.get(s['sector'], 0) + wOf(s, wk)
        e = (m, sum(m.values()) or 1)
        worlds[wk or ''] = e
        return e
    by_mkt = {}
    for s in rows:
        g = by_mkt.setdefault(s['market'], {'market': s['market'], 'n': 0, 'secs': []})
        g['n'] += s.get('n') or 0
        g['secs'].append(s)
    res = []
    for g in by_mkt.values():
        own, world, cov, typ, typW = {}, {}, {}, {}, {}
        for k in keys:
            harm = weighted and k in CTRY_RATIO_KEYS
            covK = CTRY_RATIO_COV.get(k)
            wk = (CTRY_RET_W.get(k) or CTRY_WEIGHT_BASIS.get(k)) if weighted else None
            WDm, WDt = world_of(wk)
            on = od = wn = wd = seen = 0.0
            for s in g['secs']:
                v = s.get(k)
                if is_nil(v):
                    continue
                if harm and not (v > 0):
                    continue
                w0 = WDm.get(s['sector']) or 0
                seen += w0
                nOwn, nW = wOf(s, wk), w0
                if harm and covK and not is_nil(s.get(covK)):
                    f = max(0, s[covK]) / 100
                    nOwn *= f
                    nW *= f
                if harm:
                    on += nOwn
                    od += nOwn / v
                    wn += nW
                    wd += nW / v
                else:
                    on += v * nOwn
                    od += nOwn
                    wn += v * nW
                    wd += nW
            own[k] = on / od if od else None
            world[k] = wn / wd if wd else None
            cov[k] = seen / WDt
            tn = td = twn = twd = 0.0
            for s2 in g['secs']:
                tv = s2.get('typ_' + k)
                if is_nil(tv):
                    continue
                w2 = s2.get('n') or 0
                if w2 > 0:
                    tn += tv * w2
                    td += w2
                ww = wc.get(s2['sector']) or 0
                if ww > 0:
                    twn += tv * ww
                    twd += ww
            typ[k] = tn / td if td else None
            typW[k] = twn / twd if twd else None
        cap = sum(x.get('cap') or 0 for x in g['secs'])
        rev = sum(x.get('rev') or 0 for x in g['secs'])
        cap_ff = sum(x.get('cap_ff') or x.get('cap') or 0 for x in g['secs'])
        def b_eff(f, level_of):
            n = d = 0.0
            for x in g['secs']:
                lv = level_of(x)
                if is_nil(x.get(f)) or not (lv > 0):
                    continue
                n += x[f] * lv
                d += lv
            return n / d if d else None
        gg = gdp.get(g['market'])
        region = (g['secs'][0].get('region') if g['secs'] else None) or REGION_OF_MARKET.get(g['market'], g['market'])
        tot = (tape_ff or {}).get(region)
        res.append({
            'market': g['market'], 'n': g['n'], 'own': own, 'world': world, 'cov': cov,
            'typ': typ, 'typW': typW, 'nSecs': len(g['secs']),
            'base_eff': {
                'med_rev_g': b_eff('base_eff_rev', lambda x: x.get('rev') or 0),
                'med_eps_g': b_eff('base_eff_eps', lambda x: (x['cap'] / x['wt_pe'])
                                   if (_pos(x.get('cap')) and _pos(x.get('wt_pe'))) else 0),
            },
            'cap': cap or None, 'rev': rev or None, 'cap_ff': cap_ff or None,
            'region': region,
            'mkt_share': (100 * (cap_ff or cap) / tot) if (tot and (cap_ff or cap)) else None,
            'cap_gdp': (100 * cap / gg) if (gg and cap) else None,
            'rev_gdp': (100 * rev / gg) if (gg and rev) else None,
        })
    return res


def ctry_combine(items, k, weighted):
    harm = weighted and k in CTRY_RATIO_KEYS
    n = d = 0.0
    for v, w in items:
        if is_nil(v) or not (w is not None and w > 0):
            continue
        if harm:
            if not (v > 0):
                continue
            n += w
            d += w / v
        else:
            n += v * w
            d += w
    return n / d if d else None


# ---- countryGridHtml: one metric's cells and margins -------------------------------------


def grid_for(src, k, weighted, perf_rows, gdp, sectors, markets):
    """Everything countryGridHtml computes for metric k from the sector rows `src`.
    perf_rows: countryAgg(src, PERF_KEYS) — the grid face's own board rows."""
    is_size = k in SIZE_KEYS
    wbK = CTRY_WEIGHT_BASIS.get(k) if weighted else None
    def wOf(x):
        if weighted:
            return (x.get(wbK) if wbK else x.get('cap')) or 0
        return x.get('n') or 0
    by_sec, sec_w = {}, {}
    for x in src:
        sec = x.get('sector')
        if not sec:
            continue
        sec_w[sec] = sec_w.get(sec, 0) + wOf(x)
        by_sec.setdefault(sec, {})[x['market']] = {
            'v': x.get(k), 'w': wOf(x), 'n': x.get('n'), 'cap': x.get('cap'),
            'rev': x.get('rev'), 'market': x['market']}
    secs = sorted(sec_w, key=lambda s: -sec_w[s])          # stable, like Array.sort
    w_tot = sum(sec_w.values()) or 1

    def margin_of(items):
        live = [it for it in items if it and not is_nil(it['v'])]
        if not is_size:
            return ctry_combine([(it['v'], it['w']) for it in items], k, weighted)
        if k in GRID_SUM:
            if not live:
                return None
            return sum((it['v'] or 0) for it in live)
        if k in GRID_GDP:
            num = sum((it.get(GRID_GDP[k]) or 0) for it in items)
            den = 0
            for m in dict.fromkeys(it['market'] for it in items):
                if m:
                    den += gdp.get(m) or 0
            return 100 * num / den if (num and den) else None
        return None

    world = {sec: margin_of(list(by_sec[sec].values())) for sec in secs}
    if is_size:
        corner = margin_of([c for sec in secs for c in by_sec[sec].values()])
    else:
        corner = ctry_combine([(world[sec], sec_w[sec]) for sec in secs], k, weighted)
    agg = {r['market']: r for r in perf_rows}
    def row_total(mkt, mix):
        r = agg.get(mkt)
        if r is None:
            return None
        if is_size:
            if k == 'cap_share':
                return 100
            if k == 'n':
                return r['n']
            if k == 'cap':
                return r['cap']
            return r.get(k)
        if k in r[mix]:
            return r[mix][k]
        items = []
        for sec in secs:
            c = by_sec[sec].get(mkt)
            if c:
                items.append((c['v'], sec_w[sec] if mix == 'world' else c['w']))
        return ctry_combine(items, k, weighted)
    sidx = {s: i for i, s in enumerate(sectors)}
    v = []
    for m in markets:
        row = [None] * len(sectors)
        for sec in secs:
            c = by_sec[sec].get(m)
            if c is not None:
                row[sidx[sec]] = c['v']
        v.append(row)
    wl = [None] * len(sectors)
    wp = [None] * len(sectors)
    for sec in secs:
        wl[sidx[sec]] = world[sec]
        wp[sidx[sec]] = 100 * sec_w[sec] / w_tot
    return {
        'v': v, 'world': wl, 'corner': corner,
        'tot': {'own': [row_total(m, 'own') for m in markets],
                'world': [row_total(m, 'world') for m in markets]},
        'order': [sidx[s] for s in secs], 'wp': wp,
    }


# ---- build -----------------------------------------------------------------------------


EXACT = False                            # --exact: keep full precision (oracle diffs)


def _round(x, dp, fmt=None):
    """Round for storage without changing what the browser prints. dp = decimals kept
    (None = money, nearest $1M). With `fmt`, a value whose rounded form would PRINT differently
    from the exact one (a half-up tie, a sign on a tiny value: '+0.0%') keeps more digits."""
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return None
    x = float(x)
    if EXACT:
        return x
    r = float(round(x / 1e6) * 1e6) if dp is None else round(x, dp)
    if fmt and fmt_cell(r, fmt) != fmt_cell(x, fmt):
        r = round(x, (dp or 0) + 4)
        if fmt_cell(r, fmt) != fmt_cell(x, fmt):
            r = x
    return r


def _round_tree(o, dp, fmt=None):
    if isinstance(o, dict):
        return {k: (v if k == 'order' else
                    _round_tree(v, 2, 'num1') if k == 'wp' else _round_tree(v, dp, fmt))
                for k, v in o.items()}
    if isinstance(o, list):
        return [_round_tree(v, dp, fmt) for v in o]
    if isinstance(o, (int, float)) and not isinstance(o, bool):
        return _round(o, dp, fmt)
    return o


def store_dp(fmt):
    """Decimals kept by default: the vs-World delta prints to 1 decimal whatever the cell does, so
    every metric keeps printed precision + 2 with a floor of 3 (money: nearest $1M, int: 0)."""
    if fmt == 'money':
        return None
    if fmt == 'int':
        return 0
    return max(FMT_DP.get(fmt, 1), 1) + 2


def round_grid(G, fmt):
    """Round one grid for the file so that EVERY mode the client derives from it prints exactly
    what the browser prints from the exact values: Value (fmt), vs World (cell - world row, 1 dp,
    0 dp at |d| >= 100) and Rank (no tie the exact values do not have). Cells start at the
    default precision and keep more digits only where a print or an order would change."""
    if EXACT:
        return G
    dp = store_dp(fmt)
    unit = FMT_UNIT.get(fmt, '')

    def vs_txt(d):
        if d is None:
            return '—'
        return ('+' if d > 0 else '') + fmt_num(d, 0 if abs(d) >= 100 else 1) + unit

    def cands(x, base):
        if base is None:
            yield float(round(x / 1e6) * 1e6)
        else:
            for extra in range(0, 8):
                yield round(x, base + extra)
        yield float(x)

    nm, ns = len(G['v']), len(G['world'])
    V = [[None] * ns for _ in range(nm)]
    W = [None] * ns
    for si in range(ns):
        w = G['world'][si]
        col = [G['v'][mi][si] for mi in range(nm)]
        for wr in ([None] if w is None else cands(w, dp if dp is None else dp + 1)):
            if wr is not None and fmt_cell(wr, fmt) != fmt_cell(w, fmt):
                continue
            ok, out = True, []
            for x in col:
                if x is None:
                    out.append(None)
                    continue
                want_v, want_d = fmt_cell(x, fmt), vs_txt(None if w is None else x - w)
                got = None
                for c in cands(x, dp):
                    if fmt_cell(c, fmt) == want_v and vs_txt(None if wr is None else c - wr) == want_d:
                        got = c
                        break
                if got is None:
                    ok = False
                    break
                out.append(got)
            if ok:
                W[si] = wr
                for mi in range(nm):
                    V[mi][si] = out[mi]
                break
        # Rank: a tie the exact values do not have would reorder the column — widen those cells.
        for _ in range(2):
            seen, clash = {}, set()
            for mi in range(nm):
                c, x = V[mi][si], G['v'][mi][si]
                if c is None:
                    continue
                if c in seen and G['v'][seen[c]][si] != x:
                    clash.update((mi, seen[c]))
                seen.setdefault(c, mi)
            if not clash:
                break
            for mi in clash:
                V[mi][si] = float(G['v'][mi][si])     # rare: keep the exact double

    def r1(x):
        return None if x is None else next(c for c in cands(x, dp) if fmt_cell(c, fmt) == fmt_cell(x, fmt))

    tot = {}
    for mix, arr in G['tot'].items():
        vals = [r1(x) for x in arr]
        # the board order (and so Rank's tie-break) sorts on these: keep exact-distinct distinct
        for i in range(len(vals)):
            for j in range(i):
                if vals[i] is not None and vals[i] == vals[j] and arr[i] != arr[j]:
                    vals[i], vals[j] = float(arr[i]), float(arr[j])
        tot[mix] = vals
    return {'v': V, 'world': W, 'corner': r1(G['corner']), 'tot': tot, 'order': G['order'],
            'wp': [_round(x, 2, 'num1') for x in G['wp']]}


def metric_list():
    out = []
    for group, lst in GROUPS:
        for key, label, fmt, heat in lst:
            low = bool((heat and heat[1] < 0) or key in CTRY_LOWGOOD)
            m = {'key': key, 'label': label, 'group': group, 'fmt': fmt,
                 'dp': FMT_DP.get(fmt), 'low_good': low, 'heat': heat}
            if key == 'typ_gap_pe':
                m['empty'] = True      # sector rows carry no typ_gap_pe: the browser grid prints '—'
            out.append(m)
    return out


def merged_rows(inp, with_val):
    fr, vr = inp['fund_rows'], inp['val_rows']
    out = []
    for r in inp['rot_rows']:
        o = dict(r)
        f = fr.get(r.get('symbol'))
        if f:
            o.update(f)
        if with_val:
            v = vr.get(r.get('symbol'))
            if v:
                o.update(v)
        out.append(o)
    return out


def tape_rows(rows):
    """The scan-line's "N of M" on the Countries / ▦ faces: rows the default toolbar leaves
    (the $/day gate, before de-duplication) and the whole tape."""
    return {'all': len(rows),
            'filtered': sum(1 for r in rows if _fin(r.get('avg_val20')) and r['avg_val20'] >= DEFAULT_VAL)}


def tape_ff_totals(rows, dups, split):
    """tapeCapTotals().ff: full-tape float cap per region, cross-listings dropped."""
    ff = {}
    for r in board_rows(rows, 'full', dups, split):
        if not _pos(r.get('mcap')):
            continue
        k = r.get('region') or 'United States'
        ff[k] = ff.get(k, 0) + (r['mcap_ff'] if _pos(r.get('mcap_ff')) else r['mcap'])
    return ff


def build(data_dir: Path):
    t0 = time.time()
    inp = load_inputs(data_dir)
    gdp, cross, consts = inp['gdp'], inp['cross'], inp['constants']
    rows_f = merged_rows(inp, with_val=False)          # Size / Fundamentals / Performance
    rows_fv = merged_rows(inp, with_val=True)          # Capital (valuation merged last)
    ff_tot = tape_ff_totals(rows_f, inp['dups'], inp['split'])

    base = {}                                          # (family, tape) -> sector rows
    for fam, rows in (('f', rows_f), ('fv', rows_fv)):
        for tape in ('filtered', 'full'):
            br = board_rows(rows, tape, inp['dups'], inp['split'])
            base[(fam, tape)] = live_secs(br, gdp, consts)

    sec_names = sorted({x['sector'] for b in base.values() for x in b},
                       key=lambda s: (s == 'Other', s))
    present = {x['market'] for b in base.values() for x in b}
    mkt_cap = {}
    for x in base[('f', 'full')]:
        mkt_cap[x['market']] = mkt_cap.get(x['market'], 0) + (x['cap'] or 0)
    markets = sorted(present, key=lambda m: -mkt_cap.get(m, 0))
    sidx = {s: i for i, s in enumerate(sec_names)}

    metrics = metric_list()
    grid, usd = {}, {}
    board, board_usd = {}, {}
    cells = {'n': {}, 'cap': {}, 'be_rev': {}, 'be_eps': {}}
    mkt = {}
    for tape in ('filtered', 'full'):
        bf = base[('f', tape)]
        for fld, src_k in (('n', 'n'), ('cap', 'cap'), ('be_rev', 'base_eff_rev'), ('be_eps', 'base_eff_eps')):
            arr = [[None] * len(sec_names) for _ in markets]
            for x in bf:
                arr[markets.index(x['market'])][sidx[x['sector']]] = x.get(src_k)
            dp = 0 if fld == 'n' else (None if fld == 'cap' else 1)
            cells[fld][tape] = _round_tree(arr, dp)
        nm, cm = {}, {}
        for x in bf:
            nm[x['market']] = nm.get(x['market'], 0) + (x['n'] or 0)
            cm[x['market']] = cm.get(x['market'], 0) + (x['cap'] or 0)
        mkt[tape] = {'n': [nm.get(m) for m in markets],
                     'cap': _round_tree([cm.get(m) or None for m in markets], None)}

    for stat, weighted in (('wt', True), ('med', False)):
        grid[stat], usd[stat] = {}, {}
        for tape in ('filtered', 'full'):
            src_f = apply_agg(base[('f', tape)], weighted)
            src_fv = apply_agg(base[('fv', tape)], weighted)
            perf_rows = country_agg(src_f, PERF_KEYS, weighted, gdp, ff_tot)
            perf_rows_fv = country_agg(src_fv, PERF_KEYS, weighted, gdp, ff_tot)
            g = {}
            for m in metrics:
                k = m['key']
                src = src_fv if m['group'] == 'Capital' else src_f
                pr = perf_rows_fv if m['group'] == 'Capital' else perf_rows
                g[k] = round_grid(grid_for(src, k, weighted, pr, gdp, sec_names, markets), m['fmt'])
            grid[stat][tape] = g
            src_u = country_to_usd(src_f, cross)
            perf_u = country_agg(src_u, PERF_KEYS, weighted, gdp, ff_tot)
            usd[stat][tape] = {k: round_grid(grid_for(src_u, k, weighted, perf_u, gdp, sec_names, markets),
                                             'spct1')
                               for k in RET_KEYS}
            # the 🌐 Countries board rows (rotCountryHtml, no sector filter)
            for face, keys, src in (('perf', PERF_KEYS, src_f), ('fund', FUND_KEYS, src_f),
                                    ('cap', CAP_FACE_KEYS, src_fv)):
                rws = country_agg(src, [k for k in keys if k != 'perp_vs_bar'], weighted, gdp, ff_tot)
                if face == 'fund':
                    for r in rws:
                        tO, mO = r['typ'].get('med_fwd_pe'), r['own'].get('med_fwd_pe')
                        tW, mW = r['typW'].get('med_fwd_pe'), r['world'].get('med_fwd_pe')
                        r['own']['typ_gap_pe'] = None if (is_nil(tO) or is_nil(mO)) else tO - mO
                        r['world']['typ_gap_pe'] = None if (is_nil(tW) or is_nil(mW)) else tW - mW
                        r['cov']['typ_gap_pe'] = r['cov'].get('med_fwd_pe')
                if face == 'cap':
                    for r in rws:
                        bar = (consts.get(r['market']) or {}).get('terminal_bar')
                        for mx in ('own', 'world'):
                            pg = r[mx].get('med_perp_g')
                            r[mx]['perp_vs_bar'] = None if (is_nil(pg) or is_nil(bar)) else pg - bar * 100
                        r['cov']['perp_vs_bar'] = r['cov'].get('med_perp_g')
                board.setdefault(face, {}).setdefault(stat, {})[tape] = _board_round(rws)
            board_usd.setdefault(stat, {})[tape] = _board_round(
                country_agg(src_u, PERF_KEYS, weighted, gdp, ff_tot))

    built = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    head = {'as_of': inp['as_of'], 'as_of_fund': inp['as_of_fund'], 'as_of_val': inp['as_of_val'],
            'built_at': built, 'inputs': inp['inputs']}
    out_grid = dict(head, schema='macro_grid/1',
                    defaults={'stat': 'wt', 'tape': 'filtered', 'mix': 'own', 'ccy': 'local',
                              'metric': 'med_fwd_pe', 'val_gate': DEFAULT_VAL},
                    metrics=metrics,
                    markets=[{'code': m, 'name': REGION_OF_MARKET.get(m, m),
                              'bloc': CTRY_BLOC.get(m),
                              'ccy': 'USD' if m == 'US' else CTRY_CCY.get(m),   # None: no USD cross (stays local)
                              'gdp_usd': gdp.get(m)} for m in markets],
                    sectors=sec_names, cells=cells, mkt=mkt, grid=grid, usd=usd,
                    rows=tape_rows(inp['rot_rows']))
    out_board = dict(head, schema='countries_board/1',
                     faces={'perf': PERF_KEYS, 'fund': FUND_KEYS, 'cap': CAP_FACE_KEYS},
                     board=board, usd=board_usd)
    return out_grid, out_board, {'secs': time.time() - t0, 'base': base, 'markets': markets,
                                 'sectors': sec_names}


def _board_round(rows):
    """Board rows for the file: own/world/cov per key (typ/typW are only inputs to typ_gap_pe,
    which is already derived), each value kept to its column's printed precision + 2."""
    out = []
    for r in rows:
        o = {'market': r['market'], 'n': r['n'], 'nSecs': r['nSecs'],
             'cap': _round(r['cap'], None, 'money'), 'cap_ff': _round(r['cap_ff'], None, 'money'),
             'rev': _round(r['rev'], None), 'cap_gdp': _round(r['cap_gdp'], 2, 'num1'),
             'rev_gdp': _round(r['rev_gdp'], 2, 'num1'), 'mkt_share': _round(r['mkt_share'], 3, 'num1'),
             'base_eff': {k: _round(v, 2, 'num0') for k, v in r['base_eff'].items()}}
        for part in ('own', 'world'):
            o[part] = {k: _round(v, store_dp(BOARD_FMT.get(k, 'pct1')), BOARD_FMT.get(k, 'pct1'))
                       for k, v in r[part].items()}
        o['cov'] = {k: _round(v, 4) for k, v in r['cov'].items()}
        out.append(o)
    return out


def write_atomic(path: Path, obj):
    tmp = path.with_name(path.name + '.tmp')
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(obj, fh, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    os.replace(tmp, path)


# ---- parity -----------------------------------------------------------------------------

# The brief's targets: live site, tape of 2026-10-09, defaults (Weighted · Filtered · Own mix ·
# All blocs · Any size), metric Fwd P/E. Market None = the "All markets" row.
BRIEF_AS_OF = '2026-10-09'
BRIEF_TARGETS = [
    ('US', 'Information Technology', '25.4×'), ('US', 'Financials', '14.9×'),
    ('US', None, '20.3×'), ('China', 'Information Technology', '33.2×'),
    ('China', 'Financials', '7.3×'), ('Japan', None, '16.1×'),
    ('India', 'Health Care', '69.9×'), ('India', 'Materials', '70.3×'), ('India', None, '18.7×'),
    ('Korea', 'Information Technology', '5.4×'), ('Singapore', None, '16.5×'),
    (None, 'Information Technology', '21.0×'), (None, None, '17.6×'),
]
# Extra cells on other metrics: (metric, market, sector) — sector None = All-sectors column.
EXTRA_CELLS = [
    ('med_pb', 'US', 'Financials'), ('med_pb', 'Japan', None),
    ('med_fcf_yield', 'Korea', None), ('med_fcf_yield', None, 'Energy'),
    ('med_roic_spread', 'US', 'Information Technology'), ('med_roic_spread', 'India', None),
    ('med_1m', 'Taiwan', 'Information Technology'), ('med_1m', None, None),
    ('breadth50', 'Hong Kong', None), ('breadth50', 'Germany', 'Industrials'),
]
JS_LINES = {     # where each value is defined in web/app.js (function names; lines move)
    'med_fwd_pe': '_wtAgg put(fwd_pe, c, c/wz(fwd_pe)) · ctryCombine harmonic',
    'med_pb': '_wtAgg put(pb, c, c/wz(pb)) · ctryCombine harmonic',
    'med_fcf_yield': '_wtAgg put(fcf_yield, fcf*100, c) · ctryCombine on cap',
    'med_roic_spread': '_wtAgg wt_roic_spread = _roic - _wacc (aggDcf gate)',
    'med_1m': '_wtAgg wm.ret_1m begin-cap · countryAgg capb_1m',
    'breadth50': '_wtAgg putB(b50) · countryAgg den_b50',
}


def cell_value(out, metric, mkt_code, sector, stat='wt', tape='filtered', mix='own'):
    G = out['grid'][stat][tape][metric]
    if mkt_code is None:
        if sector is None:
            return G['corner']
        return G['world'][out['sectors'].index(sector)]
    mi = [m['code'] for m in out['markets']].index(mkt_code)
    if sector is None:
        return G['tot'][mix][mi]
    return G['v'][mi][out['sectors'].index(sector)]


def parity_table(out, oracle=None):
    fmts = {m['key']: m['fmt'] for m in out['metrics']}
    lines, bad = [], 0
    hdr = f"{'metric':<16}{'market':<12}{'sector':<24}{'python':>10}{'target':>10}  ok"
    lines.append(hdr)
    for mk, sec, tgt in BRIEF_TARGETS:
        got = fmt_cell(cell_value(out, 'med_fwd_pe', mk, sec), 'x1')
        want = tgt if out['as_of'] == BRIEF_AS_OF else (oracle or {}).get(('med_fwd_pe', mk, sec))
        ok = (want is None) or got == want
        bad += 0 if ok else 1
        lines.append(f"{'med_fwd_pe':<16}{(mk or 'All markets'):<12}{(sec or 'All sectors'):<24}"
                     f"{got:>10}{(want or '-'):>10}  {'Y' if ok else 'N'}")
    for metric, mk, sec in EXTRA_CELLS:
        got = fmt_cell(cell_value(out, metric, mk, sec), fmts[metric])
        want = (oracle or {}).get((metric, mk, sec))
        ok = (want is None) or got == want
        bad += 0 if ok else 1
        lines.append(f"{metric:<16}{(mk or 'All markets'):<12}{(sec or 'All sectors'):<24}"
                     f"{got:>10}{(want or '-'):>10}  {'Y' if ok else 'N'}")
    return lines, bad


def run_oracle(data_dir: Path, scratch: Path):
    """Run web/app.js's own functions in Node over the same files (pipeline/macro_grid_oracle.js)
    and return its JSON (every displayed cell, as text). None when node is unavailable."""
    node = shutil.which('node')
    if not node or not ORACLE_JS.exists():
        return None
    out = scratch / 'macro_grid_oracle_out.json'
    cmd = [node, '--max-old-space-size=6144', str(ORACLE_JS), '--app', str(ROOT / 'web' / 'app.js'),
           '--data', str(data_dir), '--out', str(out)]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if res.returncode != 0:
        print(res.stderr[-3000:], file=sys.stderr)
        return None
    return _load(out)


def client_cells(out, metric, stat='wt', tape='filtered', mode='val', mix='own', ccy='local',
                 shown=None):
    """REFERENCE FOR THE CLIENT WIRING: what countryGridHtml prints for every cell, derived from
    macro_grid.json alone. mode: 'val' | 'vs' (cell minus the All-markets row) | 'rank' (position
    down its own sector column among the markets SHOWN, best first, stable on the board order).
    shown: market codes left on screen by bloc / min-size / picks (default: every market with a
    cell). Returns {market: {sector: text, '_tot': text}}, plus '_world' / '_corner'."""
    meta = {m['key']: m for m in out['metrics']}[metric]
    fmt, low = meta['fmt'], meta['low_good']
    src = out['usd'] if (ccy == 'usd' and metric in out['usd'][stat][tape]) else out['grid']
    G = src[stat][tape][metric]
    codes = [m['code'] for m in out['markets']]
    ncell = out['cells']['n'][tape]
    have = [c for i, c in enumerate(codes) if any(x is not None for x in ncell[i])]
    shown = [c for c in have if (shown is None or c in shown)]
    # rows arrive in the board's order (default sort: the 3M return on this mix, desc, blanks last)
    m3 = (out['usd'] if ccy == 'usd' else out['grid'])[stat][tape]['med_3m']['tot'][mix]
    base = sorted(shown, key=lambda c: (m3[codes.index(c)] is None, -(m3[codes.index(c)] or 0)))
    order = [out['sectors'][i] for i in G['order']]
    res = {}
    rank = {}
    if mode == 'rank':
        for si in G['order']:
            live = [(c, G['v'][codes.index(c)][si]) for c in base]
            live = [(c, v) for c, v in live if not is_nil(v)]
            live.sort(key=lambda t: t[1] if low else -t[1])
            for i, (c, _) in enumerate(live):
                rank[(si, c)] = i + 1
    unit = FMT_UNIT.get(fmt, '')
    for c in base:
        mi = codes.index(c)
        row = {}
        for si in G['order']:
            v = G['v'][mi][si]
            if mode == 'rank':
                d = rank.get((si, c))
                txt = '—' if d is None else '#' + fmt_num(d, 0)
            elif mode == 'vs':
                w = G['world'][si]
                d = None if (is_nil(v) or is_nil(w)) else v - w
                txt = '—' if d is None else (('+' if d > 0 else '') + fmt_num(d, 0 if abs(d) >= 100 else 1) + unit)
            else:
                txt = fmt_cell(v, fmt)
            row[out['sectors'][si]] = txt
        row['_tot'] = fmt_cell(G['tot'][mix][mi], fmt)
        res[c] = row
    res['_world'] = {out['sectors'][si]: fmt_cell(G['world'][si], fmt) for si in G['order']}
    res['_corner'] = fmt_cell(G['corner'], fmt)
    res['_order'] = order
    return res


def compare_modes(out, orc):
    """vs-World and Rank cells derived client-side from the file vs the oracle's renders."""
    n = bad = 0
    ex = []
    for key, og in orc['grids'].items():
        parts = key.split('|')
        if len(parts) != 6:
            continue
        stat, tape, ccy, metric, mix, mode = parts
        mine = client_cells(out, metric, stat, tape, mode, mix, ccy)
        for mkt_code, row in og['rows'].items():
            for sec, txt in row['cells'].items():
                n += 1
                got = mine.get(mkt_code, {}).get(sec)
                if got != txt:
                    bad += 1
                    if len(ex) < 12:
                        ex.append((key, mkt_code, sec, got, txt))
    return n, bad, ex


def compare_board(board, orc_board):
    """countries_board.json vs countryAgg run by the oracle: every own/world value as printed by
    its column, n, cap, the cov < 0.6 fade and the base-effect flag."""
    n = bad = 0
    ex = []
    for key, rows in orc_board.items():
        face, stat, tape, ccy = key.split('|')
        mine_rows = (board['usd'] if ccy == 'usd' else board['board'][face])[stat][tape]
        mine = {r['market']: r for r in mine_rows}
        for r in rows:
            m = mine.get(r['market'])
            checks = [('n', r['n'], m and m['n'], 'int'), ('cap', r['cap'], m and m['cap'], 'money'),
                      ('mkt_share', r['mkt_share'], m and m['mkt_share'], 'num1'),
                      ('cap_gdp', r['cap_gdp'], m and m['cap_gdp'], 'num1')]
            for part in ('own', 'world'):
                for k, v in r[part].items():
                    checks.append((part + '.' + k, v, m and m[part].get(k), BOARD_FMT.get(k, 'pct1')))
            for k, v in r['cov'].items():
                mv = m and m['cov'].get(k)
                checks.append(('cov<0.6.' + k, v is not None and v < 0.6, mv is not None and mv < 0.6, None))
            for k, v in (r.get('base_eff') or {}).items():
                mv = m and m['base_eff'].get(k)
                checks.append(('be.' + k, fmt_cell(v, 'num0') if (v is not None and v >= BASE_EFF_FLAG) else '',
                               fmt_cell(mv, 'num0') if (mv is not None and mv >= BASE_EFF_FLAG) else '', None))
            for name, want, got, fmt in checks:
                n += 1
                if fmt:
                    want, got = fmt_cell(want, fmt), fmt_cell(got, fmt)
                if want != got:
                    bad += 1
                    if len(ex) < 12:
                        ex.append((key, r['market'], name, got, want))
    return n, bad, ex


def oracle_cells(out, orc):
    """(metric, market, sector) -> printed text, from the oracle's default-view grids."""
    cells = {}
    for metric, mk, sec in [('med_fwd_pe', m, s) for m, s, _ in BRIEF_TARGETS] + EXTRA_CELLS:
        og = orc['grids'].get(f'wt|filtered|local|{metric}|own')
        if not og:
            continue
        if mk is None:
            cells[(metric, mk, sec)] = og['corner'] if sec is None else og['world'].get(sec)
        else:
            row = og['rows'].get(mk) or {}
            cells[(metric, mk, sec)] = row.get('total') if sec is None else (row.get('cells') or {}).get(sec)
    return cells


def compare_with_oracle(out, orc):
    """Diff every printed cell of every grid against the oracle's rendered grid: cell text,
    All-sectors column, All-markets row, corner, column order and which cells exist."""
    fmts = {m['key']: m['fmt'] for m in out['metrics']}
    codes = [m['code'] for m in out['markets']]
    n = bad = 0
    examples = []
    def miss(*e):
        nonlocal bad
        bad += 1
        if len(examples) < 15:
            examples.append(e)
    if orc.get('metrics') is not None and list(orc['metrics']) != [m['key'] for m in out['metrics']]:
        miss('METRIC LIST', [m['key'] for m in out['metrics']], orc['metrics'])
    for key, og in orc['grids'].items():
        if key.count('|') != 4:
            continue                       # vs / rank renders: compare_modes
        stat, tape, ccy, metric, mix = key.split('|')
        G = (out['usd'] if ccy == 'usd' else out['grid'])[stat][tape][metric]
        fmt = fmts[metric]
        order = [out['sectors'][i] for i in G['order']]
        n += 1
        if order != og['secs']:
            miss(key, 'ORDER', order, og['secs'])
        ncell = out['cells']['n'][tape]
        for mi, code in enumerate(codes):
            present = any(x is not None for x in ncell[mi])
            if present != (code in og['rows']):
                miss(key, code, 'ROW PRESENCE', present, code in og['rows'])
        for mkt_code, row in og['rows'].items():
            mi = codes.index(mkt_code)
            for si, sec in enumerate(out['sectors']):
                has_cell = ncell[mi][si] is not None
                if sec in row['cells']:
                    mine = fmt_cell(G['v'][mi][si], fmt) if has_cell else '(no cell)'
                    txt = row['cells'][sec]
                    if txt == '—' and not has_cell:
                        mine = '—'
                    n += 1
                    if mine != txt:
                        miss(key, mkt_code, sec, mine, txt)
            mine = fmt_cell(G['tot'][mix][mi], fmt)
            n += 1
            if mine != row['total']:
                miss(key, mkt_code, 'ALL', mine, row['total'])
        for sec, txt in og['world'].items():
            mine = fmt_cell(G['world'][out['sectors'].index(sec)], fmt)
            n += 1
            if mine != txt:
                miss(key, 'WORLD', sec, mine, txt)
        mine = fmt_cell(G['corner'], fmt)
        n += 1
        if mine != og['corner']:
            miss(key, 'WORLD', 'ALL', mine, og['corner'])
    return n, bad, examples


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--data-dir', default=str(DATA_DIR))
    ap.add_argument('--out-dir', default=None, help='default: --data-dir')
    ap.add_argument('--check', action='store_true', help='build in memory, print parity, no write')
    ap.add_argument('--oracle', action='store_true', help='with --check: diff every cell vs app.js in Node')
    ap.add_argument('--scratch', default=None, help='where the oracle writes its JSON')
    ap.add_argument('--exact', action='store_true', help='no rounding (diagnostics)')
    ap.add_argument('--oracle-json', default=None, help='reuse an oracle output instead of running node')
    a = ap.parse_args(argv)
    global EXACT
    EXACT = bool(a.exact)
    data_dir = Path(a.data_dir).resolve()
    out_grid, out_board, info = build(data_dir)
    if a.check:
        orc, orc_cells = None, None
        if a.oracle:
            scratch = Path(a.scratch or os.environ.get('TMPDIR', '/tmp'))
            orc = _load(Path(a.oracle_json)) if a.oracle_json else run_oracle(data_dir, scratch)
            if orc is None:
                print('oracle: node or pipeline/macro_grid_oracle.js unavailable — skipped')
            else:
                orc_cells = oracle_cells(out_grid, orc)
        lines, bad = parity_table(out_grid, orc_cells)
        print(f"as_of {out_grid['as_of']} · built in {info['secs']:.1f}s · "
              f"{len(info['markets'])} markets × {len(info['sectors'])} sectors")
        print('\n'.join(lines))
        if orc is not None:
            n, nbad, ex = compare_with_oracle(out_grid, orc)
            print(f'oracle: {n} printed Value cells compared, {nbad} differ')
            for e in ex:
                print('  differs:', e)
            bad += nbad
            n2, nbad2, ex2 = compare_modes(out_grid, orc)
            if n2:
                print(f'oracle: {n2} vs-World / Rank cells derived client-side compared, {nbad2} differ')
                for e in ex2:
                    print('  differs:', e)
            if orc.get('board'):
                n3, nbad3, ex3 = compare_board(out_board, orc['board'])
                print(f'oracle: {n3} countries-board values compared, {nbad3} differ')
                for e in ex3:
                    print('  differs:', e)
                bad += nbad3
        size = len(json.dumps(out_grid, ensure_ascii=False, separators=(',', ':')).encode())
        bsize = len(json.dumps(out_board, ensure_ascii=False, separators=(',', ':')).encode())
        print(f'macro_grid.json would be {size/1024:.0f} KB · countries_board.json {bsize/1024:.0f} KB')
        return 1 if bad else 0
    out_dir = Path(a.out_dir).resolve() if a.out_dir else data_dir
    write_atomic(out_dir / GRID_FILE, out_grid)
    write_atomic(out_dir / BOARD_FILE, out_board)
    print(f"wrote {out_dir / GRID_FILE} ({(out_dir / GRID_FILE).stat().st_size/1024:.0f} KB) and "
          f"{BOARD_FILE} ({(out_dir / BOARD_FILE).stat().st_size/1024:.0f} KB) in {info['secs']:.1f}s, "
          f"as_of {out_grid['as_of']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
