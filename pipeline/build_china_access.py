"""build_china_access.py — can an individual outside mainland China (e.g. in Singapore) buy this Shanghai /
Shenzhen line, and how? Writes web/data/china_access.json; web/china_access.js paints it as a small pill
after every China ticker on the site (2026-10-28).

ROUTES, best first (one per A line):
  h  the company also lists H shares in Hong Kong: any broker that sells Hong Kong stocks can buy them.
     A separate share class of the same company, often priced well below the A line.
  c  on HKEX's Stock Connect (northbound) list and on a MAIN board: open to individuals through any broker
     with China Connect access (IBKR included).
  i  on the list but on the STAR Market (688/689) or ChiNext (300/301/302): HKEX lets only institutional
     professional investors buy these northbound (Stock Connect FAQ, version of 6 July 2026), so an
     individual reaches them only through a fund.
  (no entry) not on Stock Connect and no Hong Kong line: no route for an individual outside China.
An "h" line also carries its own Connect status, so the hover can say both.

SOURCES. These are reference lists, not market data (no prices are read):
  - HKEX's daily lists of SSE and SZSE securities "eligible for both buy and sell" northbound (.xls, refreshed
    each trading day for the next one). Names that may only be SOLD northbound are left off, correctly: an
    individual cannot buy them.
  - A+H pairs from web/data/dup_lines.json (share_classes.py, the one A+H code path: `split` twins plus the
    `fallback` pairs), topped up from the TradingView scanner by matching "<name> Class A" to "<name> Class H"
    (catches H lines under the Hong Kong liquidity floor, which dup_lines never sees).

SAFE TO FAIL. Any HKEX download or parse problem (or a list that looks short) exits 1 WITHOUT writing, so the
last good file stays live and the pill's hover keeps showing the date of the list it came from. A TradingView
failure only drops the name-match top-up (logged), never the file.

Needs xlrd (HKEX ships legacy .xls). Run: python3 pipeline/build_china_access.py
"""
import datetime as dt
import json
import os
import re
import ssl
import sys
import tempfile
import time
import urllib.request

try:  # the python.org framework build has no system CAs wired up; certifi does
    import certifi
    _CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    _CTX = ssl.create_default_context()

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'web', 'data', 'china_access.json')
DUP = os.path.join(ROOT, 'web', 'data', 'dup_lines.json')
HKEX = ('https://www.hkex.com.hk/-/media/HKEX-Market/Mutual-Market/Stock-Connect/Eligible-Stocks/'
        'View-All-Eligible-Securities_xls/{}_Securities.xls')
LISTS = (('SSE', '.SS'), ('SZSE', '.SZ'))
MIN_ROWS = 500          # each list carries ~1,900-2,100 lines; fewer means a broken download
UA = {'User-Agent': 'Mozilla/5.0'}


def log(msg):
    print(f'[china_access] {msg}', flush=True)


def get(url, data=None, timeout=60, tries=3):
    hdr = dict(UA)
    if data is not None:
        hdr['Content-Type'] = 'application/json'
    for k in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers=hdr)
            with urllib.request.urlopen(req, context=_CTX, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001 — retried, then re-raised
            if k == tries - 1:
                raise
            log(f'retry {k + 1} {url[:80]}: {e}')
            time.sleep(3 * (k + 1))


def board(code):
    """Board of a 6-digit SSE/SZSE code; only STAR and ChiNext are institutions-only northbound."""
    if code.startswith(('688', '689')):
        return 'star'
    if code.startswith(('300', '301', '302')):
        return 'chinext'
    return 'main'


def hkex_list(name, suffix):
    """{symbol: route} from one HKEX eligible list, plus the 'Updated:' date printed in its header."""
    import xlrd  # noqa: PLC0415 — only this step needs it
    raw = get(HKEX.format(name))
    sh = xlrd.open_workbook(file_contents=raw).sheet_by_index(0)
    updated, hdr_row = None, None
    for r in range(min(12, sh.nrows)):
        row = [str(v).strip() for v in sh.row_values(r)]
        m = re.match(r'Updated:\s*(.+)$', row[0]) if row else None
        if m:
            updated = dt.datetime.strptime(m.group(1).strip(), '%d %B %Y').date().isoformat()
        if any(name + ' Stock Code' in v for v in row):
            hdr_row = r
            break
    if hdr_row is None:
        raise ValueError(f'{name}: header row "{name} Stock Code" not found')
    col = [str(v).strip() for v in sh.row_values(hdr_row)].index(name + ' Stock Code')
    out = {}
    for r in range(hdr_row + 1, sh.nrows):
        v = sh.row_values(r)[col]
        if v in ('', None):
            continue
        code = str(int(v)) if isinstance(v, float) else str(v).strip()
        if not code.isdigit():
            continue
        code = code.zfill(6)
        out[code + suffix] = 'i' if board(code) in ('star', 'chinext') else 'c'
    if len(out) < MIN_ROWS:
        raise ValueError(f'{name}: only {len(out)} lines (expected > {MIN_ROWS})')
    if not updated:
        raise ValueError(f'{name}: "Updated:" date not found in the header')
    return out, updated


def dup_pairs():
    """A line -> HK line from dup_lines.json (split twins first, then the fallback pairs)."""
    pairs = {}
    try:
        d = json.load(open(DUP))
    except Exception as e:  # noqa: BLE001
        log(f'WARN dup_lines.json unreadable ({e}); name match only')
        return pairs
    for k, v in (d.get('split') or {}).items():
        if not (isinstance(v, dict) and k.endswith('.HK')):
            continue
        for a in v.get('twin') or []:
            if a.endswith(('.SS', '.SZ')):
                pairs.setdefault(a, k)
    for f in d.get('fallback') or []:
        a, h = f.get('a'), f.get('h')
        if a and h and a.endswith(('.SS', '.SZ')) and h.endswith('.HK'):
            pairs.setdefault(a, h)
    return pairs


def _norm(s):
    s = re.sub(r'\b(class [ah]|shs [ah]|[ah] shares?)\b', '', (s or '').lower())
    return re.sub(r'[^a-z0-9]', '', s)


def tv_pairs():
    """A line -> HK line by TradingView name ('<name> Class A' = '<name> Class H'); {} on any failure."""
    def scan(mkt, n):
        body = {'filter': [{'left': 'type', 'operation': 'equal', 'right': 'stock'}],
                'columns': ['name', 'description', 'exchange'], 'range': [0, n]}
        js = json.loads(get(f'https://scanner.tradingview.com/{mkt}/scan', json.dumps(body).encode()))
        return [x['d'] for x in js.get('data') or []]
    try:
        hk = scan('hongkong', 6000)
        cn = scan('china', 9000)
    except Exception as e:  # noqa: BLE001
        log(f'WARN TradingView scan failed ({e}); dup_lines pairs only')
        return {}, set()
    hmap, hk_live = {}, set()
    for nm, ds, _ in hk:
        sym = str(nm).zfill(4) + '.HK'
        hk_live.add(sym)
        if 'Class H' in (ds or ''):
            hmap.setdefault(_norm(ds), []).append(sym)
    sfx = {'SSE': '.SS', 'SZSE': '.SZ'}
    pairs = {}
    for nm, ds, ex in cn:
        h = hmap.get(_norm(ds))
        if h and ex in sfx and len(h) == 1:         # an ambiguous name never pairs
            pairs[str(nm).zfill(6) + sfx[ex]] = h[0]
    return pairs, hk_live


def main():
    routes, dates = {}, {}
    try:
        for name, suffix in LISTS:
            r, d = hkex_list(name, suffix)
            routes.update(r)
            dates[name] = d
            log(f'{name}: {len(r)} lines eligible to buy, list of {d}')
    except Exception as e:  # noqa: BLE001
        log(f'FAIL HKEX list: {e} — kept the last good {os.path.relpath(OUT, ROOT)}')
        return 1

    hk = dup_pairs()
    n_dup = len(hk)
    tvp, hk_live = tv_pairs()
    for a, h in tvp.items():
        hk.setdefault(a, h)
    if hk_live:                                      # drop a pair whose HK line no longer trades
        hk = {a: h for a, h in hk.items() if h in hk_live}
    log(f'A+H pairs: {len(hk)} ({n_dup} from dup_lines, {len(tvp)} name-matched on TradingView)')

    c = sorted(s for s, r in routes.items() if r == 'c')
    i = sorted(s for s, r in routes.items() if r == 'i')
    doc = {
        'as_of': dt.date.today().isoformat(),
        'list_date': min(dates.values()),
        'method': ('How an individual outside mainland China can buy each Shanghai/Shenzhen line. '
                   'hk = the company also lists H shares in Hong Kong (A line -> HK line). '
                   'c = on HKEX\'s Stock Connect northbound buy list, main board: open to individuals. '
                   'i = on the list but STAR Market or ChiNext: northbound buying is for institutional '
                   'professional investors only. A line in none of these has no route for an individual. '
                   'Sources: HKEX eligible-securities lists (SSE + SZSE, both buy and sell); A+H pairs from '
                   'dup_lines.json plus TradingView Class A / Class H name matches.'),
        'counts': {'c': len(c), 'i': len(i), 'hk': len(hk)},
        'c': c,
        'i': i,
        'hk': dict(sorted(hk.items())),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(OUT), prefix='.china_access.', suffix='.json')
    with os.fdopen(fd, 'w') as f:
        json.dump(doc, f, separators=(',', ':'))
    os.replace(tmp, OUT)
    log(f'wrote {os.path.relpath(OUT, ROOT)}: {len(c)} Connect (individuals), {len(i)} institutions only, '
        f'{len(hk)} with a Hong Kong line, {os.path.getsize(OUT) // 1024} KB')
    return 0


if __name__ == '__main__':
    sys.exit(main())
