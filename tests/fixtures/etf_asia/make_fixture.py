"""Builds tests/fixtures/etf_asia/ (python3 tests/fixtures/etf_asia/make_fixture.py; deterministic) (the ETFs tab's market fixture) from tests/fixtures/etf/.

etf.json  = the 11 US fixture funds + mk / xl columns (appended at the END, unlike the real build) + a markets list
            (US, KR, JP, HK, IN — JP's file is deliberately absent: the "not built yet" path)
m/KR.json = 9 Korean funds, columns in a SHUFFLED order with their own dict order (tests the re-encode)
m/HK.json = 4 Hong Kong funds incl. a cross-listing of QQQ (xl) and a small fund dv30 cannot rescue
m/IN.json = 4 Indian funds, no AUM anywhere (Main scope on $/day), a 13-character key
p/NN.json = the US shards + profiles for 069500.KR (bench), 102110.KR, 122630.KR (crc32 buckets)
holders.json = the US index + a Korean holder of NVDA and Samsung's Korean holders
"""
import copy, json, os, random, zlib
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))   # the repo root
SRC = os.path.join(ROOT, 'tests/fixtures/etf')
OUT = os.path.join(ROOT, 'tests/fixtures/etf_asia')
os.makedirs(os.path.join(OUT, 'm'), exist_ok=True)
os.makedirs(os.path.join(OUT, 'p'), exist_ok=True)

J = json.load(open(os.path.join(SRC, 'etf.json')))
cols = J['cols']
ci = {c: i for i, c in enumerate(cols)}
dic = J['dict']


def dec(r):
    o = {}
    for c, i in ci.items():
        v = r[i]
        if c in dic and isinstance(v, int):
            v = dic[c][v]
        o[c] = v
    return o


US = {dec(r)['s']: dec(r) for r in J['rows']}
pb = lambda s: zlib.crc32(s.encode()) % 64


def fund(tpl, **kw):
    o = copy.deepcopy(US[tpl])
    for k in list(o):
        if k not in ('s',):
            pass
    o.update(kw)
    o['pb'] = pb(o['s'])
    return o


def scale_returns(o, f):
    for k in list(o):
        if (k[:1] in 'rpa' and k[1:] in ('1d', '1w', '2w', '3w', '1m', '3m', '6m', 'ytd', '1y', '2y', '3y', '5y', '10y', '15y', 'sl')) and isinstance(o[k], (int, float)):
            o[k] = round(o[k] * f, 4)
    return o


ALL_COLS = cols + ['mk', 'xl']
DICT_COLS = list(dic.keys()) + ['mk', 'xl', 'cur', 'uk']
DICT_COLS = [c for c in dict.fromkeys(DICT_COLS) if c in ALL_COLS]


def encode(rows, col_order, seed=None):
    D = {c: [] for c in DICT_COLS if c in col_order}
    if seed is not None:   # a different dict order per file: the indices mean different strings in each
        rnd = random.Random(seed)
        for c in D:
            vals = sorted({str(r.get(c)) for r in rows if r.get(c) is not None})
            rnd.shuffle(vals)
            D[c] = vals
    out = []
    for r in rows:
        row = []
        for c in col_order:
            v = r.get(c)
            if c in D and v is not None:
                v = str(v)
                if v not in D[c]:
                    D[c].append(v)
                v = D[c].index(v)
            row.append(v)
        out.append(row)
    return D, out


MK = [
    {'id': 'US', 'name': 'United States', 'short': 'US', 'flag': '🇺🇸', 'n': 11, 'n_main': 8, 'n_xl': 0, 'as_of': '2026-11-02', 'cur': 'USD', 'fx_usd': 1,
     'bench': {'s': 'SPY', 'tv': 'AMEX:SPY', 'n': 'SPDR S&P 500 ETF'}, 'rf': {'tv': 'AMEX:BIL'}, 'file': None},
    {'id': 'KR', 'name': 'South Korea', 'short': 'Korea', 'flag': '🇰🇷', 'n': 9, 'n_main': 8, 'n_xl': 0, 'as_of': '2026-11-03', 'cur': 'KRW', 'fx_usd': 0.000738, 'fx_as_of': '2026-11-03',
     'bench': {'s': '069500.KR', 'tv': 'KRX:069500', 'n': 'KODEX 200 (KOSPI 200)'}, 'rf': {'tv': None, 'cand': 'KRX:153130', 'note': 'pending'}, 'file': 'etf/m/KR.json'},
    {'id': 'JP', 'name': 'Japan', 'short': 'Japan', 'flag': '🇯🇵', 'n': 3, 'n_main': 2, 'as_of': '2026-11-03', 'cur': 'JPY', 'fx_usd': 0.00634,
     'bench': {'s': '1306.JP', 'tv': 'TSE:1306', 'n': 'NEXT FUNDS TOPIX ETF'}, 'rf': {'tv': None, 'note': 'no cash fund'}, 'file': 'etf/m/JP.json'},
    {'id': 'HK', 'name': 'Hong Kong', 'short': 'Hong Kong', 'flag': '🇭🇰', 'n': 4, 'n_main': 3, 'n_xl': 1, 'as_of': '2026-11-03', 'cur': 'HKD', 'fx_usd': 0.1276,
     'bench': {'s': '2800.HK', 'tv': 'HKEX:2800', 'n': 'Tracker Fund of Hong Kong'}, 'rf': {'tv': None, 'note': 'no cash fund'}, 'file': 'etf/m/HK.json'},
    {'id': 'IN', 'name': 'India', 'short': 'India', 'flag': '🇮🇳', 'n': 4, 'n_main': 3, 'as_of': '2026-11-03', 'cur': 'INR', 'fx_usd': 0.01131,
     'bench': {'s': 'NIFTYBEES.IN', 'tv': 'NSE:NIFTYBEES', 'n': 'Nippon India ETF Nifty 50 BeES'}, 'rf': {'tv': None, 'note': 'no cash fund'}, 'file': 'etf/m/IN.json'},
]
asia = lambda mk, **kw: dict(kw, mk=mk, rb=1, dom={'KR': 'KR', 'HK': 'HK', 'IN': 'IN'}[mk], cur=kw.get('cur', {'KR': 'KRW', 'HK': 'HKD', 'IN': 'INR'}[mk]))
KR = [
    fund('SPY', **asia('KR', s='069500.KR', tv='KRX:069500', x='KRX', n='Samsung KODEX 200 ETF', iss='Samsung Asset', br='KODEX', th='Korea large cap', idx='KOSPI 200', px=79005.0, aum=16.4e9, dv30=1.6e9, er=0.0015, ln='2002-10-14', geo='Korea')),
    fund('VOO', **asia('KR', s='102110.KR', tv='KRX:102110', x='KRX', n='Mirae Asset TIGER 200 ETF', iss='Mirae Asset', br='TIGER', th='Korea large cap', idx='KOSPI 200', px=79400.0, aum=6.0e9, dv30=2.0e8, er=0.0005, ln='2008-04-03', geo='Korea')),
    fund('TQQQ', **asia('KR', s='122630.KR', tv='KRX:122630', x='KRX', n='Samsung KODEX Leverage ETF', iss='Samsung Asset', br='KODEX', th='Korea large cap', idx='KOSPI 200', lev=2, und='069500.KR', uk='f', px=31500.0, aum=2.5e9, dv30=9.0e8, er=0.0064, ln='2010-02-22', geo='Korea')),
    fund('SQQQ', **asia('KR', s='114800.KR', tv='KRX:114800', x='KRX', n='Samsung KODEX Inverse ETF', iss='Samsung Asset', br='KODEX', th='Korea large cap', idx='KOSPI 200', lev=-1, und='069500.KR', uk='f', px=3400.0, aum=7.0e8, dv30=2.0e8, er=0.0064, ln='2009-09-16', geo='Korea')),
    fund('XLK', **asia('KR', s='091160.KR', tv='KRX:091160', x='KRX', n='Samsung KODEX Semicon ETF', iss='Samsung Asset', br='KODEX', seg='Theme', th='Semiconductors', idx='KRX Semicon', px=52000.0, aum=1.2e9, dv30=3.0e7, er=0.0045, ln='2006-06-27', geo='Korea')),
    fund('SPY', **asia('KR', s='360750.KR', tv='KRX:360750', x='KRX', n='Mirae Asset TIGER S&P500 ETF', iss='Mirae Asset', br='TIGER', th='US large cap', idx='S&P 500', px=24755.0, aum=1.5e10, dv30=6.0e8, er=0.0007, ln='2020-08-07', geo='United States')),
    fund('NEWF', **asia('KR', s='381170.KR', tv='KRX:381170', x='KRX', n='Mirae Asset TIGER US Tech TOP10 INDXX ETF', iss='Mirae Asset', br='TIGER', px=21000.0, aum=3.0e9, dv30=1.1e8, er=0.0049, ln='2021-04-09', geo='United States')),
    fund('TINY', **asia('KR', s='999990.KR', tv='KRX:999990', x='KRX', n='Tiny Korea Theme ETF', iss='Nobody', br='Nobody', px=9100.0, aum=5.0e6, dv30=1.0e4, er=0.005, ln='2021-03-01', geo='Korea')),
    fund('AGG', **asia('KR', s='153130.KR', tv='KRX:153130', x='KRX', n='Samsung KODEX Short-term Bond ETF', iss='Samsung Asset', br='KODEX', seg='T-bills & cash', th='Short-term', idx='KIS short bond', px=110000.0, aum=4.0e9, dv30=5.0e7, er=0.0015, ln='2012-01-10', geo='Korea')),
]
for o in KR:
    for k in ('f1m', 'f3m', 'fytd', 'f1y', 'vol1y', 'mdd1y', 'beta1y', 'corr1y', 'shp3y', 'srt3y', 'upc3y', 'dnc3y', 'mom', 'dq', 'dec1m', 'dec3m', 'dec1y'):
        if k in o and k not in ('f1m',):
            o[k] = None   # scanner fallback: no daily-bar metrics yet
    o['f1m'] = round((o['aum'] or 0) * 0.01, -3)
scale_returns(KR[2], 1.0)
HK = [
    fund('SPY', **asia('HK', s='2800.HK', tv='HKEX:2800', x='HKEX', n='Tracker Fund of Hong Kong', iss='State Street', br='Tracker', th='Hong Kong large cap', idx='Hang Seng', px=26.5, aum=1.8e10, dv30=2.0e8, er=0.0008, ln='1999-11-12', geo='Hong Kong')),
    fund('QQQ', **asia('HK', s='3455.HK', tv='HKEX:3455', x='HKEX', n='CSOP NASDAQ-100 Index ETF', iss='CSOP', br='CSOP', xl='QQQ', px=13.2, aum=3.9e11, dv30=2.0e6, er=0.0099, ln='2022-11-10', geo='United States')),
    fund('XLK', **asia('HK', s='3033.HK', tv='HKEX:3033', x='HKEX', n='CSOP Hang Seng TECH Index ETF', iss='CSOP', br='CSOP', seg='Theme', th='Internet', idx='Hang Seng TECH', px=5.1, aum=2.0e9, dv30=8.0e7, er=0.0099, ln='2020-08-28', geo='China')),
    fund('TINY', **asia('HK', s='2802.HK', tv='HKEX:2802', x='HKEX', n='Small HK Dividend ETF', iss='Nobody', br='Nobody', th='Dividend', px=12.0, aum=3.0e7, dv30=5.0e6, er=0.006, ln='2018-05-01', geo='Hong Kong')),
]
for o in HK:
    for k in ('f1m', 'f3m', 'fytd', 'f1y'):
        o[k] = None if o.get('xl') else round(o['aum'] * 0.005, -3)
    o['vol1y'] = None
IN = [
    fund('SPY', **asia('IN', s='NIFTYBEES.IN', tv='NSE:NIFTYBEES', x='NSE', n='Nippon India ETF Nifty 50 BeES', iss='Nippon Life India', br='Nippon India', th='India large cap', idx='Nifty 50', px=285.4, aum=None, dv30=5.0e7, er=0.0004, ln='2001-12-28', geo='India')),
    fund('AGG', **asia('IN', s='GOLDBEES.IN', tv='NSE:GOLDBEES', x='NSE', n='Nippon India ETF Gold BeES', iss='Nippon Life India', br='Nippon India', ac='Commodities', seg='Precious metals', th='Gold', idx='Gold', px=92.1, aum=None, dv30=3.0e7, er=0.0079, ln='2007-03-08', geo='India')),
    fund('VOO', **asia('IN', s='HDFCSENSEX.IN', tv='NSE:HDFCSENSEX', x='NSE', n='HDFC BSE Sensex ETF', iss='HDFC', br='HDFC', th='India large cap', idx='BSE Sensex', px=88.0, aum=None, dv30=2.0e6, er=0.0005, ln='2015-12-09', geo='India')),
    fund('TINY', **asia('IN', s='TINYBEES.IN', tv='NSE:TINYBEES', x='NSE', n='Tiny India Theme ETF', iss='Nobody', br='Nobody', px=10.0, aum=None, dv30=2.0e5, er=0.009, ln='2021-03-01', geo='India')),
]
for o in IN:
    for k in ('f1m', 'f3m', 'fytd', 'f1y', 'f1mp', 'f1yp', 'vol1y', 'clos'):
        o[k] = None
for o in KR + HK + IN:
    o.setdefault('xl', None)
    if not o.get('lev'):
        o['lev'] = 1

meta = copy.deepcopy(J['meta'])
meta['mk'] = {'label': 'Market', 'unit': 'text', 'tip': 'The market the fund is listed in', 'group': 'Profile'}
meta['xl'] = {'label': 'Cross-listing of', 'unit': 'text', 'tip': 'The US fund this line cross-lists', 'group': 'Profile'}


def basis(n):
    return {'metrics_as_of': None, 'funds_bars': 0, 'funds_tv': n, 'text': f'0 funds: daily bars; {n} funds: TradingView figures'}


def mfile(mk, rows, order, seed, extra=None):
    D, R = encode(rows, order, seed)
    m = next(x for x in MK if x['id'] == mk)
    o = {'v': 1, 'as_of': m['as_of'], 'generated': '2026-11-06T16:40:00+0800', 'mk': mk, 'n': len(rows), 'cols': order, 'dict': D, 'rows': R,
         'taxonomy': [], 'summary': {'basis': basis(len(rows))}, 'bench': {}, 'meta': meta, 'ac_chips': J['ac_chips'], 'basis': basis(len(rows)), 'markets': MK}
    o.update(extra or {})
    return o


# the US file: the 11 fixture funds, mk / xl appended at the end
us_rows = [dict(v, mk='US', xl=None) for v in US.values()]
D, R = encode(us_rows, ALL_COLS)
main = dict(J, cols=ALL_COLS, dict=D, rows=R, meta=meta, markets=MK, mk='US')
json.dump(main, open(os.path.join(OUT, 'etf.json'), 'w'), ensure_ascii=False)

kr_order = ALL_COLS[:]
random.Random(7).shuffle(kr_order)
kr_order.remove('s'); kr_order.insert(3, 's')
kr = mfile('KR', KR, kr_order, 11, {
    'summary': {'basis': basis(len(KR)), 'trends': {'rows': [{'s': '091160.KR', 'n': 'Samsung KODEX Semicon ETF', 'th': 'Semiconductors', 'r6m': 0.6, 'vol': 0.4, 'score': 1.5},
                                                           {'s': '381170.KR', 'n': 'TIGER US Tech TOP10', 'th': 'AI & robotics', 'r6m': 0.3, 'vol': 0.25, 'score': 1.2}]}},
    'bench': {'069500.KR': {k: KR[0][k] for k in ('r1d', 'r1w', 'r1m', 'r3m', 'r6m', 'rytd', 'r1y', 'r3y', 'r5y') if isinstance(KR[0].get(k), (int, float))}}})
json.dump(kr, open(os.path.join(OUT, 'm', 'KR.json'), 'w'), ensure_ascii=False)
json.dump(mfile('HK', HK, ALL_COLS, None), open(os.path.join(OUT, 'm', 'HK.json'), 'w'), ensure_ascii=False)
json.dump(mfile('IN', IN, ALL_COLS, 5), open(os.path.join(OUT, 'm', 'IN.json'), 'w'), ensure_ascii=False)
for f in ('JP.json',):
    p = os.path.join(OUT, 'm', f)
    if os.path.exists(p):
        os.remove(p)

# profiles: the US shards (their own pb buckets) + three Korean funds in their crc32 buckets
shards = {}
for f in os.listdir(os.path.join(SRC, 'p')):
    shards[f] = json.load(open(os.path.join(SRC, 'p', f)))
spy = shards['01.json']['SPY']
for s, top in (('069500.KR', [['KRX:005930', 'Samsung Electronics Co., Ltd.', 0.31, 0.0, 5.0e9], ['KRX:000660', 'SK hynix Inc.', 0.12, 0.0, 2.0e9]]),
               ('102110.KR', [['KRX:005930', 'Samsung Electronics Co., Ltd.', 0.30, 0.0, 1.8e9]]),
               ('122630.KR', [['KRX:005930', 'Samsung Electronics Co., Ltd.', 0.29, 0.0, 7.0e8]])):
    p = copy.deepcopy(spy)
    p.update({'d': 'Tracks the KOSPI 200.', 'idx': 'KOSPI 200', 'adv': 'Fixture Asset', 'home': 'https://example.com/' + s, 'isin': 'KR7' + s[:6] + '00', 'cusip': '', 'top': top,
              'sect': [['Electronic Technology', 0.45], ['Finance', 0.12]], 'reg': [['Asia', 1.0]]})
    if s == '122630.KR':
        p['ser']['tr'] = [round(v * v / 100, 4) for v in p['ser']['tr']]
    f = '%02d.json' % pb(s)
    shards.setdefault(f, {})[s] = p
for f, o in shards.items():
    json.dump(o, open(os.path.join(OUT, 'p', f), 'w'), ensure_ascii=False)

H = json.load(open(os.path.join(SRC, 'holders.json')))
H['h']['NASDAQ:NVDA'].append(['381170.KR', 0.15])
H['h']['NASDAQ:NVDA'].append(['3455.HK', 0.09])
H['h']['KRX:005930'] = [['069500.KR', 0.31], ['102110.KR', 0.30], ['122630.KR', 0.29]]
H['names']['KRX:005930'] = 'Samsung Electronics Co., Ltd.'
json.dump(H, open(os.path.join(OUT, 'holders.json'), 'w'), ensure_ascii=False)
print('wrote', sorted(os.listdir(OUT)), sorted(os.listdir(os.path.join(OUT, 'p'))), sorted(os.listdir(os.path.join(OUT, 'm'))))
print({s: pb(s) for s in ('069500.KR', '102110.KR', '122630.KR')})
