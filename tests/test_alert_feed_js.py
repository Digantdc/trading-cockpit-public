"""Locks down: the Earnings tab's model in web/alert_feed.js (lane F1 follow-up, 2026-10-16), run under node.

The bell panel has two tabs, Alerts and Earnings. The Earnings tab reads lane E2's
data/earnings_calendar.json (rows: s symbol, n name, d date, b basis tv|ledger|tv_est,
w usual release time bmo|amc|dmh, ws share of the last 8 releases, chk TV-minus-estimate days,
l indexes into lists, last previous report). alert_feed.js keeps the logic in one pure function,
earnModel(json, todayISO), exposed as window.__alertFeed. This test loads the real file in a node vm
with a document stub that never fires DOMContentLoaded, so mount() never runs and no DOM is needed.

Pins: past rows dropped; Today / Tomorrow / weekday labels; BMO, mid-day, AMC, unknown order within a day;
the M-026 expected-move join (2026-10-19, earnings_moves.json: same symbol + report date, else the same symbol
within 3 days; anything non-finite or further away gets no chip) and the chip's text and tooltip;
the Alerts tab's market filter (2026-10-19: markets counted over the whole feed, no market = Platform, a code
like TW read as its name, rule chips counted inside the picked market, sessionStorage key) and the same filter
on the Earnings tab (market read off the symbol suffix as alerts.py does, future rows per market, the lead and
the M-026 line following the pick, one pick shared by both tabs) and its sector row (2026-10-19: calendar `g`,
counted inside the picked market, composing both ways, a sector absent from a new market back to All, Other for
rows without one, its own sessionStorage key);
the lead's counts (distinct names, "this week" = today to the Sunday closing the trading week, the coming
week on a weekend); the timing / source / ⚠ chips and their tooltips; #company links URL-encoded; unknown
basis or timing shows no chip. The live calendar, when present, must paint with no undefined/NaN/null text.
The CSS must use tokens only. No network; skipped when node is not installed.
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'web' / 'alert_feed.js'
CSS = ROOT / 'web' / 'alert_feed.css'
LIVE = ROOT / 'web' / 'data' / 'earnings_calendar.json'
LIVE_MOVES = ROOT / 'web' / 'data' / 'earnings_moves.json'
NODE = shutil.which('node')

LOADER = r"""
const vm = require('vm'), fs = require('fs');
const store = {};
const sandbox = { window: {}, console: console,
                  sessionStorage: { getItem: k => (k in store ? store[k] : null),
                                    setItem: (k, v) => { store[k] = String(v); },
                                    removeItem: k => { delete store[k]; } },
                  document: { readyState: 'loading', addEventListener: function () {} } };
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(%s, 'utf8'), sandbox);
const api = sandbox.window.__alertFeed;
"""

FIXTURE = {
    'as_of': '2026-10-16', 'fetched_at': '2026-10-16T12:42:01Z', 'window_days': 30, 'method': 'test',
    'lists': ['L0', 'L1', 'L2'],
    'rows': [
        {'s': 'OLD', 'n': 'Old Co', 'd': '2026-10-15', 'b': 'tv', 'l': [0]},                  # past: dropped
        {'s': 'AAA', 'n': 'Aaa Inc', 'd': '2026-10-16', 'b': 'tv', 'w': 'amc', 'ws': 1.0, 'l': [0, 1],
         'last': '2026-07-16'},
        {'s': 'BBB', 'n': 'Bbb Inc', 'd': '2026-10-16', 'b': 'tv', 'w': 'bmo', 'ws': 0.88, 'l': [1]},
        {'s': 'CCC', 'n': 'CCC', 'd': '2026-10-16', 'b': 'tv_est', 'l': [2]},                 # name == symbol
        {'s': 'DDD', 'n': 'Ddd', 'd': '2026-10-16', 'b': 'tv', 'w': 'dmh', 'ws': 0.75, 'l': [0]},
        {'s': 'M&M.NS', 'n': 'Mahindra & Mahindra', 'd': '2026-10-17', 'b': 'tv', 'l': [2]},
        {'s': 'EEE', 'n': 'Eee', 'd': '2026-10-18', 'b': 'ledger', 'w': 'amc', 'l': [0]},
        {'s': 'FFF', 'n': 'Fff', 'd': '2026-10-19', 'b': 'tv', 'w': 'amc', 'l': [0], 'chk': -42},
        {'s': 'AAA', 'n': 'Aaa Inc', 'd': '2026-11-05', 'b': 'tv', 'w': 'amc', 'l': [0]},     # same name again
        {'s': 'GGG', 'n': 'Ggg', 'd': '2026-10-29', 'b': 'weird', 'w': 'xyz', 'l': [9], 'chk': 12},
        {'s': '', 'n': 'blank', 'd': '2026-10-20', 'b': 'tv'},
        {'s': 'HHH', 'n': 'bad date', 'd': 'soon', 'b': 'tv'},
        None,
    ],
}


def run_model(cal, today, moves=None):
    js = LOADER % json.dumps(str(JS)) + (
        'const cal = %s;\nconsole.log(JSON.stringify(api.earnModel(cal, %s, %s)));'
        % (json.dumps(cal), json.dumps(today), json.dumps(moves)))
    out = subprocess.run([NODE, '-e', js], capture_output=True, text=True, timeout=30)
    if out.returncode:
        raise AssertionError(out.stderr[-2000:])
    return json.loads(out.stdout)


def run_js(expr):
    js = LOADER % json.dumps(str(JS)) + 'console.log(JSON.stringify(%s));' % expr
    out = subprocess.run([NODE, '-e', js], capture_output=True, text=True, timeout=30)
    if out.returncode:
        raise AssertionError(out.stderr[-2000:])
    return json.loads(out.stdout)


HEADLINE = ('FORECAST, narrowly: the expected move (A3) has a lower out-of-sample error than every IV30-implied '
            'benchmark (2025-26 MAE 3.8% lower than k x IV30 move, 9.3% lower than the IV-excess event move).')


def mv(sym, report_date, q50, q25, q75, **kw):
    r = dict(symbol=sym, report_date=report_date, reaction_date=kw.pop('reaction_date', None),
             exp_move_model_pct=q50, band_q25=q25, band_q75=q75,
             implied_move_pct=kw.pop('implied', None), crush_ratio_expected=kw.pop('crush', None))
    r.update(kw)
    return r


MOVES = {
    'model': 'M-026', 'status': {'move': 'FORECAST', 'crush': 'DESCRIPTIVE'}, 'headline': HEADLINE,
    'rows': [
        mv('AAA', '2026-10-16', 12.76, 6.74, 23.74, reaction_date='2026-10-19', implied=7.84, crush=0.8),  # same date
        mv('BBB', '2026-10-18', 5.04, 3.1, 8.2, crush=0.9),             # 2 days off the calendar's 10-16: fallback
        mv('DDD', '2026-10-21', 4.0, 2.0, 7.0),                         # 5 days off: no chip
        mv('EEE', '2026-10-18', None, 1.0, 3.0),                        # no q50: no chip
        mv('FFF', '2026-10-19', 3.0, 1.0, 'NaN'),                       # band not a number: no chip
        mv('ZZZ', '2026-10-20', 9.0, 5.0, 14.0),                        # not on the calendar: ignored
        {'symbol': 'GGG'}, None,                                        # malformed rows: ignored
    ],
}


@unittest.skipUnless(NODE, 'node is not installed')
class EarningsTab(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = run_model(FIXTURE, '2026-10-16')                   # a Friday
        cls.items = {(it['sym'], g['d']): it for g in cls.m['groups'] for it in g['items']}

    def test_file_parses(self):
        r = subprocess.run([NODE, '--check', str(JS)], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr[-500:])

    def test_lead_counts_names_once_and_this_week(self):
        self.assertEqual(self.m['n'], 8)                            # AAA twice counts once; OLD and bad rows gone
        self.assertEqual(self.m['week'], 6)                         # Fri 16 to Sun 18
        self.assertEqual(self.m['weekEnd'], '2026-10-18')
        self.assertEqual(self.m['lead'], '8 names on your lists report in the next 30 days · 6 this week')
        self.assertEqual(self.m['asOf'], '2026-10-16')

    def test_groups_are_dated_and_labelled(self):
        self.assertEqual([g['label'] for g in self.m['groups']],
                         ['Today · Fri 16 Oct', 'Tomorrow · Sat 17 Oct', 'Sun 18 Oct', 'Mon 19 Oct',
                          'Thu 29 Oct', 'Thu 5 Nov'])
        self.assertEqual([it['sym'] for it in self.m['groups'][0]['items']], ['BBB', 'DDD', 'AAA', 'CCC'])

    def test_chips_and_tooltips(self):
        a = self.items[('AAA', '2026-10-16')]
        self.assertEqual(a['sess']['text'], 'AMC')
        self.assertIn('after the US close', a['sess']['tip'])
        self.assertIn('100% of its last 8 releases', a['sess']['tip'])
        self.assertEqual(a['src']['text'], 'TV')
        self.assertIsNone(a['chk'])
        self.assertEqual(a['tip'], 'On L0, L1 · last reported Thu 16 Jul')
        self.assertEqual(a['href'], '#company=AAA')
        self.assertEqual(self.items[('BBB', '2026-10-16')]['sess']['text'], 'BMO')
        self.assertEqual(self.items[('DDD', '2026-10-16')]['sess']['text'], 'mid-day')
        c = self.items[('CCC', '2026-10-16')]
        self.assertEqual(c['name'], '')                             # the name only repeated the symbol
        self.assertIsNone(c['sess'])
        self.assertEqual(c['src']['text'], 'est.')
        self.assertIn('guess', c['src']['tip'])
        e = self.items[('EEE', '2026-10-18')]
        self.assertEqual(e['src']['text'], 'est.')
        self.assertIn('52 weeks', e['src']['tip'])
        f = self.items[('FFF', '2026-10-19')]
        self.assertEqual(f['chk']['text'], '⚠ −42d')
        self.assertIn('42 days earlier', f['chk']['tip'])
        self.assertTrue(f['chk']['aria'].startswith('Date check: '))
        g = self.items[('GGG', '2026-10-29')]
        self.assertIsNone(g['src'])                                 # unknown basis: no chip, no guess
        self.assertIsNone(g['sess'])
        self.assertEqual(g['chk']['text'], '⚠ +12d')
        self.assertIn('12 days later', g['chk']['tip'])
        self.assertEqual(g['tip'], '')                              # list index out of range is ignored
        self.assertEqual(self.items[('M&M.NS', '2026-10-17')]['href'], '#company=M%26M.NS')

    def test_this_week_rolls_forward_on_a_weekend(self):
        got = run_js("['2026-10-16','2026-10-17','2026-10-18','2026-10-19','2026-10-21'].map(api.weekEnd)")
        self.assertEqual(got, ['2026-10-18', '2026-10-25', '2026-10-25', '2026-10-25', '2026-10-25'])
        sat = run_model(FIXTURE, '2026-10-17')
        self.assertEqual(sat['groups'][0]['label'], 'Today · Sat 17 Oct')
        self.assertEqual(sat['week'], 3)                            # M&M.NS, EEE, FFF (to Sun 25)
        one = run_model({'window_days': 30, 'rows': [{'s': 'ZZZ', 'd': '2026-11-02', 'b': 'tv'}]}, '2026-10-16')
        self.assertEqual(one['lead'], '1 name on your lists reports in the next 30 days · none this week')
        empty = run_model({'rows': []}, '2026-10-16')
        self.assertEqual((empty['n'], empty['groups']), (0, []))
        self.assertEqual(run_model(None, '2026-10-16')['n'], 0)

    @unittest.skipUnless(LIVE.exists(), 'no live earnings_calendar.json')
    def test_live_calendar_paints_clean(self):
        cal = json.loads(LIVE.read_text(encoding='utf-8'))
        today = cal.get('as_of')
        m = run_model(cal, today)
        upcoming = [r for r in cal['rows'] if r and r.get('s') and str(r.get('d', '')) >= today]
        self.assertEqual(sum(len(g['items']) for g in m['groups']), len(upcoming))
        self.assertEqual(m['n'], len({r['s'] for r in upcoming}))
        days = [g['d'] for g in m['groups']]
        self.assertEqual(days, sorted(days))
        blob = json.dumps(m, ensure_ascii=False)
        for bad in ('undefined', 'NaN', 'null ', '[object'):
            self.assertNotIn(bad, blob)
        for g in m['groups']:
            for it in g['items']:
                self.assertTrue(it['sym'])
                self.assertTrue(it['href'].startswith('#company='))


@unittest.skipUnless(NODE, 'node is not installed')
class ExpectedMoveChips(unittest.TestCase):
    """M-026 chips: joined by symbol + report date, else symbol within 3 days; grey, never a direction."""

    @classmethod
    def setUpClass(cls):
        cls.m = run_model(FIXTURE, '2026-10-16', MOVES)
        cls.items = {(it['sym'], g['d']): it for g in cls.m['groups'] for it in g['items']}

    def test_match_by_date_and_the_chip(self):
        a = self.items[('AAA', '2026-10-16')]['move']
        self.assertEqual(a['text'], '±12.8 % (6.7–23.7)')
        self.assertEqual(a['cls'], 'af-move')
        self.assertTrue(a['plain'])                                 # tip cards must not trim the caveat
        self.assertEqual(a['tip'],
                         'M-026 expected absolute move on the reaction day (Mon 19 Oct), q50 with the q25–q75 band — '
                         'a SHADOW forecast (beats the IV30-implied move by 3.8 % out of sample; not a traded-straddle '
                         'test). Implied (IV30): 7.8 %. Expected IV crush ×0.80 (descriptive).')

    def test_match_by_symbol_within_three_days(self):
        b = self.items[('BBB', '2026-10-16')]['move']
        self.assertEqual(b['text'], '±5.0 % (3.1–8.2)')
        self.assertNotIn('Implied (IV30)', b['tip'])                # no IV30 on the row: no implied clause
        self.assertIn('Expected IV crush ×0.90', b['tip'])
        self.assertNotIn('reaction day (', b['tip'])                # no reaction date: no date in brackets

    def test_no_match_or_bad_numbers_mean_no_chip(self):
        self.assertIsNone(self.items[('DDD', '2026-10-16')]['move'])    # 5 days apart
        self.assertIsNone(self.items[('EEE', '2026-10-18')]['move'])    # q50 missing
        self.assertIsNone(self.items[('FFF', '2026-10-19')]['move'])    # band not finite
        self.assertIsNone(self.items[('AAA', '2026-11-05')]['move'])    # its move row is 20 days earlier
        self.assertIsNone(self.items[('M&M.NS', '2026-10-17')]['move'])  # non-US: not in the moves file
        self.assertEqual(self.m['nMoves'], 2)
        self.assertEqual(self.m['moveLine'],
                         'Expected moves: M-026 shadow forecast on 2 of the 9 rows · bands are q25–q75')

    def test_without_moves_nothing_changes(self):
        for mj in (None, {'rows': 'not a list'}, {'rows': []}):
            m = run_model(FIXTURE, '2026-10-16', mj)
            self.assertEqual((m['nMoves'], m['moveLine']), (0, ''))
            self.assertTrue(all(it['move'] is None for g in m['groups'] for it in g['items']))
            self.assertEqual(m['lead'], self.m['lead'])

    def test_no_out_of_sample_claim_unless_the_status_says_forecast(self):
        other = dict(MOVES, status={'move': 'NOT FIT', 'crush': 'DESCRIPTIVE'})
        m = run_model(FIXTURE, '2026-10-16', other)
        tip = next(it for g in m['groups'] for it in g['items'] if it['sym'] == 'AAA')['move']['tip']
        self.assertNotIn('beats', tip)
        self.assertIn('a SHADOW forecast (not a traded-straddle test).', tip)

    @unittest.skipUnless(LIVE.exists() and LIVE_MOVES.exists(), 'no live calendar / moves file')
    def test_live_join_paints_clean(self):
        cal = json.loads(LIVE.read_text(encoding='utf-8'))
        moves = json.loads(LIVE_MOVES.read_text(encoding='utf-8'))
        m = run_model(cal, cal.get('as_of'), moves)
        chips = [it['move'] for g in m['groups'] for it in g['items'] if it['move']]
        self.assertEqual(len(chips), m['nMoves'])
        for c in chips:
            self.assertRegex(c['text'], r'^±\d+\.\d % \(\d+\.\d–\d+\.\d\)$')
            self.assertIn('SHADOW', c['tip'])
            for bad in ('undefined', 'NaN', 'null'):
                self.assertNotIn(bad, c['text'] + c['tip'])


ITEMS = [
    {'uid': 'u1', 'rule': 'gap', 'market': 'US'},
    {'uid': 'u2', 'rule': 'gap', 'market': 'US'},
    {'uid': 'u3', 'rule': 'snap', 'market': 'US'},
    {'uid': 'u4', 'rule': 'snap', 'market': 'US'},
    {'uid': 'u5', 'rule': 'snap', 'market': 'India'},
    {'uid': 'u6', 'rule': 'macro', 'market': 'Norway'},
    {'uid': 'u7', 'rule': 'qa', 'market': None},                    # QA: no market -> Platform
    {'uid': 'u8', 'rule': 'fresh'},                                 # no market key at all -> Platform
    {'uid': 'u9', 'rule': 'qa', 'market': '  '},                    # blank -> Platform
    {'uid': 'u10', 'rule': 'qa', 'market': 'TW'},                   # a country code -> Taiwan
    {'uid': 'u11', 'rule': 'macro', 'market': 'Taiwan'},
]


def view(market, rule):
    return run_js('api.alertsView(%s, %s, %s)' % (json.dumps(ITEMS), json.dumps(market), json.dumps(rule)))


def uids(v):
    return [it['uid'] for it in v['visible']]


@unittest.skipUnless(NODE, 'node is not installed')
class MarketFilter(unittest.TestCase):
    """The Alerts tab's market chips: derived from the feed, counted, composed with the rule chips."""

    def test_distinct_markets_counted_and_ordered(self):
        v = view('', '')
        self.assertEqual([(m['key'], m['label'], m['n']) for m in v['markets']],
                         [('US', 'US', 4), ('~platform', 'Platform', 3), ('Taiwan', 'Taiwan', 2),
                          ('India', 'India', 1), ('Norway', 'Norway', 1)])    # by count, ties A→Z
        self.assertEqual((v['market'], v['rule'], v['total']), ('', '', 11))
        self.assertEqual(len(v['visible']), 11)
        self.assertEqual(v['ruleCounts'], {'gap': 2, 'snap': 3, 'macro': 2, 'qa': 3, 'fresh': 1})

    def test_market_and_rule_compose(self):
        us = view('US', '')
        self.assertEqual(us['ruleCounts'], {'gap': 2, 'snap': 2})       # rule chips count inside the market
        self.assertEqual(uids(us), ['u1', 'u2', 'u3', 'u4'])
        self.assertEqual(uids(view('US', 'snap')), ['u3', 'u4'])
        self.assertEqual(uids(view('', 'snap')), ['u3', 'u4', 'u5'])
        self.assertEqual([m['n'] for m in view('US', 'snap')['markets']], [4, 3, 2, 1, 1])   # market counts stay whole

    def test_a_pick_that_matches_nothing_falls_back_to_all(self):
        v = view('India', 'gap')                                        # no gap alert in India
        self.assertEqual((v['market'], v['rule'], uids(v)), ('India', '', ['u5']))
        v = view('Atlantis', 'gap')                                     # a market gone from the feed
        self.assertEqual((v['market'], v['rule'], uids(v)), ('', 'gap', ['u1', 'u2']))

    def test_platform_bucket_and_codes(self):
        self.assertEqual(uids(view('~platform', '')), ['u7', 'u8', 'u9'])
        self.assertEqual(uids(view('Taiwan', '')), ['u10', 'u11'])
        got = run_js("[api.marketOf({market: 'TW'}), api.marketOf({}), api.marketOf({market: ' India '}), api.PLATFORM]")
        self.assertEqual(got, ['Taiwan', '~platform', 'India', '~platform'])

    def test_pick_persists_in_session_storage_only(self):
        got = run_js("""(() => {
          api.saveMarket('India');
          const a = [api.MARKET_KEY, store['dash-alerts-market'], api.readMarket()];
          api.saveMarket('');
          return a.concat(['dash-alerts-market' in store, api.readMarket()]); })()""")
        self.assertEqual(got, ['dash-alerts-market', 'India', 'India', False, ''])
        js = JS.read_text(encoding='utf-8')
        self.assertNotIn("localStorage.setItem(MARKET_KEY", js)          # this tab only, never across sessions


def emodel(market, moves=None, today='2026-10-16'):
    return run_model_mkt(FIXTURE, today, moves, market)


def run_model_mkt(cal, today, moves, market):
    js = LOADER % json.dumps(str(JS)) + (
        'console.log(JSON.stringify(api.earnModel(%s, %s, %s, %s)));'
        % (json.dumps(cal), json.dumps(today), json.dumps(moves), json.dumps(market)))
    out = subprocess.run([NODE, '-e', js], capture_output=True, text=True, timeout=30)
    if out.returncode:
        raise AssertionError(out.stderr[-2000:])
    return json.loads(out.stdout)


@unittest.skipUnless(NODE, 'node is not installed')
class EarningsMarket(unittest.TestCase):
    """The market row on the Earnings tab: suffix -> market, rows per market, the pick shared with Alerts."""

    def test_market_from_the_symbol_suffix(self):
        syms = ['AAPL', 'BRK.B', 'RELIANCE.NS', '7203.T', '2454.TW', '005930.KS', '0700.HK', 'SHOP.TO',
                'ASML.AS', 'D05.SI', 'BHP.AX', 'VOD.L', 'SAP.DE', 'ERIC-B.ST', 'EQNR.OL', '600519.SS']
        got = run_js('%s.map(s => api.calMarket({s: s}))' % json.dumps(syms))
        self.assertEqual(got, ['US', 'US', 'India', 'Japan', 'Taiwan', 'Korea', 'Hong Kong', 'Canada',
                               'Netherlands', 'Singapore', 'Australia', 'UK', 'Germany', 'Sweden', 'Norway', 'China'])
        self.assertEqual(run_js("[api.calMarket({s: 'X.NS', market: 'Japan'}), api.calMarket({s: 'Y', m: 'TW'})]"),
                         ['Japan', 'Taiwan'])                          # a market field, when present, wins

    def test_chip_counts_are_future_rows_per_market(self):
        m = emodel('')
        self.assertEqual([(x['key'], x['n']) for x in m['markets']], [('US', 8), ('India', 1)])   # OLD (past) left out
        self.assertEqual((m['market'], m['total']), ('', 9))

    def test_lead_week_and_groups_follow_the_pick(self):
        india = emodel('India')
        self.assertEqual(india['lead'], '1 India name on your lists reports in the next 30 days · 1 this week')
        self.assertEqual([g['label'] for g in india['groups']], ['Tomorrow · Sat 17 Oct'])
        us = emodel('US')
        self.assertEqual(us['lead'], '7 US names on your lists report in the next 30 days · 5 this week')
        self.assertEqual(sum(len(g['items']) for g in us['groups']), 8)
        self.assertEqual([x['n'] for x in us['markets']], [8, 1])      # the chips still count every market
        gone = emodel('Norway')                                         # nothing here: All, lead unchanged
        self.assertEqual((gone['market'], gone['lead']), ('', emodel('')['lead']))

    def test_m026_line_counts_only_visible_rows(self):
        self.assertEqual(emodel('US', MOVES)['moveLine'],
                         'Expected moves: M-026 shadow forecast on 2 of the 8 rows · bands are q25–q75')
        self.assertEqual(emodel('India', MOVES)['moveLine'], '')       # no US-only forecast among India rows

    def test_one_pick_serves_both_tabs(self):
        got = run_js("""(() => {
          api.saveMarket('India');
          const pick = api.readMarket();
          const a = api.alertsView(%s, pick, '');
          const e = api.earnModel(%s, '2026-10-16', null, pick);
          return [pick, a.visible.map(x => x.uid), [].concat(...e.groups.map(g => g.items.map(i => i.sym)))]; })()"""
                     % (json.dumps(ITEMS), json.dumps(FIXTURE)))
        self.assertEqual(got, ['India', ['u5'], ['M&M.NS']])
        js = JS.read_text(encoding='utf-8')
        self.assertEqual(js.count("sessionStorage.setItem(MARKET_KEY"), 1)   # one key for both tabs
        self.assertNotIn('market = v.market', js)                        # a fallback never overwrites the pick
        self.assertNotIn('market = m.market', js)


SECTOR_OF = {'AAA': 'Information Technology', 'BBB': 'Information Technology', 'CCC': 'Health Care',
             'M&M.NS': 'Consumer Discretionary', 'EEE': 'Information Technology', 'FFF': 'Health Care', 'GGG': '—'}
FIXTURE_G = dict(FIXTURE, rows=[dict(r, g=SECTOR_OF[r['s']]) if r and r.get('s') in SECTOR_OF else r
                                for r in FIXTURE['rows']])             # DDD carries no g at all -> Other


def smodel(market, sector, moves=None, today='2026-10-16'):
    js = LOADER % json.dumps(str(JS)) + (
        'console.log(JSON.stringify(api.earnModel(%s, %s, %s, %s, %s)));'
        % (json.dumps(FIXTURE_G), json.dumps(today), json.dumps(moves), json.dumps(market), json.dumps(sector)))
    out = subprocess.run([NODE, '-e', js], capture_output=True, text=True, timeout=30)
    if out.returncode:
        raise AssertionError(out.stderr[-2000:])
    return json.loads(out.stdout)


def syms_of(m):
    return [it['sym'] for g in m['groups'] for it in g['items']]


@unittest.skipUnless(NODE, 'node is not installed')
class EarningsSector(unittest.TestCase):
    """The sector row on the Earnings tab: counted inside the picked market, composing with it both ways."""

    def test_sectors_counted_within_the_picked_market(self):
        pairs = lambda m: [(x['key'], x['n']) for x in m['sectors']]
        self.assertEqual(pairs(smodel('', '')), [('Information Technology', 4), ('Health Care', 2), ('Other', 2),
                                                 ('Consumer Discretionary', 1)])   # by count, ties A→Z
        self.assertEqual(pairs(smodel('US', '')), [('Information Technology', 4), ('Health Care', 2), ('Other', 2)])
        self.assertEqual(pairs(smodel('India', '')), [('Consumer Discretionary', 1)])
        self.assertEqual(smodel('US', '')['inMarket'], 8)                       # the All sectors chip
        self.assertEqual([(x['key'], x['n']) for x in smodel('US', 'Health Care')['markets']],
                         [('US', 8), ('India', 1)])                             # market chips stay whole
        got = run_js("[api.sectorOf({g: '—'}), api.sectorOf({}), api.sectorOf({g: ' Energy '}), api.sectorOf({g: ''})]")
        self.assertEqual(got, ['Other', 'Other', 'Energy', 'Other'])

    def test_market_and_sector_compose_both_ways(self):
        both = smodel('US', 'Information Technology')
        self.assertEqual(both['lead'], '3 Information Technology names in the US report in the next 30 days · 3 this week')
        self.assertEqual(syms_of(both), ['BBB', 'AAA', 'EEE', 'AAA'])            # 16 Oct: BMO before AMC
        india = smodel('India', 'Consumer Discretionary')
        self.assertEqual(india['lead'], '1 Consumer Discretionary name in India reports in the next 30 days · 1 this week')
        only = smodel('', 'Health Care')
        self.assertEqual(only['lead'], '2 Health Care names on your lists report in the next 30 days · 1 this week')
        self.assertEqual(syms_of(only), ['CCC', 'FFF'])
        self.assertEqual(syms_of(smodel('', 'Other')), ['DDD', 'GGG'])          # no g, or '—'
        self.assertEqual(smodel('US', 'Information Technology', MOVES)['moveLine'],
                         'Expected moves: M-026 shadow forecast on 2 of the 4 rows · bands are q25–q75')
        self.assertEqual(smodel('US', 'Health Care', MOVES)['moveLine'], '')     # CCC has none, FFF is not finite

    def test_a_sector_missing_from_the_new_market_resets_to_all(self):
        m = smodel('India', 'Information Technology')
        self.assertEqual((m['market'], m['sector']), ('India', ''))
        self.assertEqual(m['lead'], '1 India name on your lists reports in the next 30 days · 1 this week')
        self.assertEqual(syms_of(m), ['M&M.NS'])
        js = JS.read_text(encoding='utf-8')
        self.assertIn("if (sector && m.sector !== sector) { sector = ''; saveSector(''); }", js)   # the pick resets too

    def test_sector_pick_has_its_own_session_key(self):
        got = run_js("""(() => {
          api.saveSector('Energy');
          const a = [api.SECTOR_KEY, store['dash-earnings-sector'], api.readSector(), api.readMarket()];
          api.saveSector('');
          return a.concat(['dash-earnings-sector' in store, api.readSector()]); })()""")
        self.assertEqual(got, ['dash-earnings-sector', 'Energy', 'Energy', '', False, ''])


class Css(unittest.TestCase):
    def test_tokens_only(self):
        css = CSS.read_text(encoding='utf-8')
        body = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
        self.assertEqual(re.findall(r'(?<![\w-])#[0-9a-fA-F]{3,8}\b(?![\w-])', body), [])     # no hex colour
        self.assertEqual(re.findall(r'\b(?:rgb|hsl|hsla)\(', body), [])
        move = re.search(r'\.af-etag\.af-move\s*\{([^}]*)\}', body)
        self.assertIsNotNone(move)
        self.assertNotRegex(move.group(1), r'--(bull|bear|amber|accent)')   # a size, never a direction
        self.assertIn('--grey-chip', move.group(1))
        for m in re.findall(r'rgba\(([^)]*)\)', body):              # only the neutral black shadow
            self.assertTrue(m.replace(' ', '').startswith('0,0,0,'), m)
        for cls in ('.af-tab', '.af-tabs', '.af-erow', '.af-etag', '.af-warn', '.af-lead', '.af-move', '.af-mline',
                    '.af-mchips'):
            self.assertIn(cls, body)
        row = re.search(r'\.af-mchips\s*\{([^}]*)\}', body)              # scrolls inside the panel, never wraps
        self.assertRegex(row.group(1), r'overflow-x:\s*auto')
        self.assertRegex(row.group(1), r'flex-wrap:\s*nowrap')


if __name__ == '__main__':
    unittest.main()
