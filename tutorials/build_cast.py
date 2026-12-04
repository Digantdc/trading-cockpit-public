#!/usr/bin/env python3
"""build_cast.py — the small data file the tutorials read for their cast of companies.

    python3 tutorials/build_cast.py            → web/data/tutor_cast.json

Reads tutorials/cast.json (pairs + field lists) and extracts those fields from
web/data/rotation.json (row list), fundamentals.json and valuation.json (dicts by symbol).
Output: {"as_of", "built_at", "fields": {...}, "rows": {SYM: {field: value, "f": {...}, "v": {...}}}}.
Fields that do not exist in a source are listed under "missing" so a story author can see them.
Idempotent, ~20 KB, safe to run any time; nothing else is touched.
"""
import json, os, sys, datetime
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, 'web', 'data')

def load(name):
    with open(os.path.join(DATA, name)) as fh:
        return json.load(fh)

def rows_of(d):
    if isinstance(d, dict) and 'rows' in d:
        return d['rows']
    return d

def main():
    cfg = json.load(open(os.path.join(HERE, 'cast.json')))
    syms = sorted({s for pair in cfg['pairs'] for s in pair})
    rot = load('rotation.json'); fund = load('fundamentals.json'); val = load('valuation.json')
    try:
        spark = load('spark.json')
    except Exception:
        spark = {}
    rrows = rows_of(rot)
    by_sym = {}
    for r in rrows:
        s = str(r.get('symbol', ''))
        if s in syms and s not in by_sym:
            by_sym[s] = r
    frows = rows_of(fund); vrows = rows_of(val)
    if isinstance(frows, list): frows = {str(r.get('symbol')): r for r in frows}
    if isinstance(vrows, list): vrows = {str(r.get('symbol')): r for r in vrows}
    missing = {'rotation': [], 'fundamentals': [], 'valuation': []}
    sample_r = next(iter(by_sym.values()), {})
    sample_f = frows.get(syms[0], {}) if frows else {}
    sample_v = vrows.get(syms[0], {}) if vrows else {}
    # union of keys across the cast so a field present for anyone counts as existing
    fkeys = set(); vkeys = set(); rkeys = set()
    for s in syms:
        rkeys |= set((by_sym.get(s) or {}).keys()); fkeys |= set((frows.get(s) or {}).keys()); vkeys |= set((vrows.get(s) or {}).keys())
    for f in cfg['rotation_fields']:
        if f not in rkeys: missing['rotation'].append(f)
    for f in cfg['fundamentals_fields']:
        if f not in fkeys: missing['fundamentals'].append(f)
    for f in cfg['valuation_fields']:
        if f not in vkeys: missing['valuation'].append(f)
    out_rows = {}
    for s in syms:
        r = by_sym.get(s)
        if not r:
            continue
        row = {k: r.get(k) for k in cfg['rotation_fields'] if k in r}
        row['symbol'] = s
        fr = frows.get(s) or {}; vr = vrows.get(s) or {}
        row['f'] = {k: fr.get(k) for k in cfg['fundamentals_fields'] if k in fr}
        row['v'] = {k: vr.get(k) for k in cfg['valuation_fields'] if k in vr}
        ser = (spark.get('series') or {}).get(s)
        if isinstance(ser, list) and len(ser) > 5:
            row['closes'] = [None if x is None else round(float(x), 4) for x in ser]
            good = [float(x) for x in ser if x is not None]
            if len(good) > 5 and good[0]:
                row['path_6m'] = round((good[-1] / good[0] - 1) * 100, 2)   # the chart's own endpoint, so captions match the line
        out_rows[s] = row
    absent = [s for s in syms if s not in out_rows]
    out = {
        'as_of': rot.get('as_of') if isinstance(rot, dict) else None,
        'built_at': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'pairs': cfg['pairs'],
        'spark_dates': [(spark.get('dates') or [None])[0], (spark.get('dates') or [None])[-1]],
        'spark_days': spark.get('days'),
        'rows': out_rows,
        'absent': absent,
        'missing_fields': missing,
    }
    path = os.path.join(DATA, 'tutor_cast.json')
    tmp = path + '.tmp'
    with open(tmp, 'w') as fh:
        json.dump(out, fh, separators=(',', ':'))
    os.replace(tmp, path)
    print(f"tutor_cast.json: {len(out_rows)} rows, {os.path.getsize(path)/1024:.1f} KB, absent={absent}")
    for k, v in missing.items():
        if v: print(f"  missing {k}: {', '.join(v)}")
    return 0

if __name__ == '__main__':
    sys.exit(main())
