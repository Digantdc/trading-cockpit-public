"""Locks down: pipeline/export_alerts.py — the in-app alert feed (lane F1, 2026-10-16).

WHY. pipeline/alerts.py appends every fired alert to data/alerts.jsonl; export_alerts.py turns
the last 30 days of it into web/data/alerts_feed.json, which build_public.sh publishes AS-IS.
The one contract that must never break: an alert about a paper-book-only symbol (in paper.json,
on no dashboard watchlist — alerts._paper_only_symbols(), the ntfy sink's own definition) never
reaches that file, not as a symbol, not inside a uid, not named in a QA line's evidence.

REAL FUNCTIONS UNDER TEST: export_alerts.build_feed, .cut_evidence, .href_for, .audit,
.write_atomic, .main (CLI), and alerts._paper_only_symbols itself (the integration test patches
only build_home.load, so the real helper decides what is private). No network; every file is a
temp file; the real web/data/alerts_feed.json is never read or written.

Tickers: ZZPAPER is a made-up paper-only name (no real paper-book ticker is ever written into the
repo); AAPL sits in BOTH the paper book and a watchlist, so it is public; ZZGONE was on no list.
"""
import contextlib
import datetime as dt
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import export_alerts as ea  # noqa: E402

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 10, 16, 0, 0, tzinfo=UTC)
RUN = '2026-10-15T23:47:43+00:00'          # the latest close run (07:47 SGT 10-16)
PRIVATE = 'ZZPAPER'
RULES = [
    dict(id='gap_reversal_watchlist', severity='warning', label='Gap-down reversal band'),
    dict(id='highlow_snapback_candidate', severity='info', label='Highs & Lows snapback'),
    dict(id='value_buy_ready_cross', severity='info', label='Value buy-ready'),
    dict(id='macro_threshold_move', severity='warning', label='Macro move'),
    dict(id='freshness_stale', severity='warning', label='Stale dataset'),
    dict(id='qa_red', severity='critical', label='QA red'),
]


def rec(uid, rule, fired_at=RUN, symbol=None, evidence='Something happened.', as_of='2026-10-15', **kw):
    r = dict(uid=uid, rule=rule, label=rule, severity=kw.pop('severity', 'info'), event='enter',
             fired_at=fired_at, symbol=symbol, name=kw.pop('name', None), market=kw.pop('market', 'US'),
             as_of=as_of, evidence=evidence)
    r.update(kw)
    return r


def ledger_records():
    """The fixture ledger: every way a private name could leak, plus the public alerts around it."""
    return [
        rec('gap_reversal_watchlist::ZZPAPER|2026-10-15', 'gap_reversal_watchlist', symbol=PRIVATE,
            severity='warning', evidence='ZZPAPER gapped -4.1% into the REVERSAL band.'),
        rec('gap_reversal_watchlist::AAPL|2026-10-15', 'gap_reversal_watchlist', symbol='AAPL',
            severity='warning', name='Apple Inc.', evidence='AAPL gapped -3.2% into the REVERSAL band.'),
        rec('highlow_snapback_candidate::MSFT|250d_low|2026-10-15', 'highlow_snapback_candidate',
            symbol='MSFT', evidence='MSFT tested its 250-day low from below.'),
        rec('value_buy_ready_cross::MSFT', 'value_buy_ready_cross', symbol='MSFT',
            fired_at='2026-10-01T00:57:00+00:00', as_of='2026-09-30', evidence='MSFT entered buy-ready.'),
        rec('value_buy_ready_cross::ZZGONE', 'value_buy_ready_cross', symbol='ZZGONE',
            evidence='ZZGONE entered buy-ready.'),                       # on no watchlist now
        rec('qa_red::C9|prices|-', 'qa_red', severity='critical', market=None, dataset='prices.json',
            check_id='C9', evidence='qa_checks C9 RED on prices.json — ZZPAPER close differs by 9%.'),
        rec('freshness_stale::paper.json|-', 'freshness_stale', severity='warning', market=None,
            dataset='paper.json', evidence='paper.json is stale beyond its expected cadence.'),
        rec('qa_red::C21|macro|-', 'qa_red', severity='critical', market=None, dataset='macro',
            check_id='C21', evidence='qa_checks C21 RED on macro — CL read differently on two faces.'),
        rec('macro_threshold_move::Norway|cpi_yy|2026-09-30', 'macro_threshold_move', severity='warning',
            market='Norway', metric='CPI YoY', as_of='2026-09-30', fired_at='2026-10-10T00:57:29+00:00',
            evidence='Norway CPI YoY moved +0.30pp (now 3.40).'),
    ]


def fake_load_factory(paper_rows, lists, names=None):
    def fake_load(name, required=False):
        if name == 'paper.json':
            return {'rows': [{'symbol': s} for s in paper_rows]}
        if name == 'watchlists.json':
            return {'lists': lists}
        if name == 'rotation.json':
            return {'rows': [{'symbol': s, 'name': n} for s, n in (names or {}).items()]}
        return None
    return fake_load


class Tmp:
    """A temp dir with a ledger, meta.json and alerts_state.json; main() is pointed at them."""

    def __init__(self, records, as_of='2026-10-15'):
        self.td = tempfile.TemporaryDirectory()
        d = self.td.name
        self.ledger = os.path.join(d, 'alerts.jsonl')
        self.out = os.path.join(d, 'web', 'data', 'alerts_feed.json')
        with open(self.ledger, 'w') as f:
            for r in records:
                f.write((r if isinstance(r, str) else json.dumps(r)) + '\n')
        self.meta = os.path.join(d, 'meta.json')
        self.state = os.path.join(d, 'alerts_state.json')
        json.dump({'as_of': as_of}, open(self.meta, 'w'))
        json.dump({'updated_at': RUN}, open(self.state, 'w'))

    def main(self, *extra):
        argv = ['--ledger', self.ledger, '--out', self.out, '--now', NOW.isoformat()] + list(extra)
        buf_out, buf_err = io.StringIO(), io.StringIO()
        with mock.patch.object(ea, 'META', self.meta), mock.patch.object(ea, 'STATE', self.state), \
                contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
            rc = ea.main(argv)
        return rc, buf_out.getvalue() + buf_err.getvalue()

    def text(self):
        with open(self.out, encoding='utf-8') as f:
            return f.read()

    def close(self):
        self.td.cleanup()


class PaperBookNeverPublished(unittest.TestCase):
    """The hard rule, end to end through the CLI with the REAL alerts._paper_only_symbols()."""

    @classmethod
    def setUpClass(cls):
        import alerts                                   # the real engine module (pulls build_home)
        cls.alerts = alerts

    def setUp(self):
        self.tmp = Tmp(ledger_records())
        self._book_file = self.alerts.BOOK_POSITIONS_FILE          # the live book stays out of this fixture
        self.alerts.BOOK_POSITIONS_FILE = '/nonexistent/book_positions.json'
        self.load = fake_load_factory(paper_rows=[PRIVATE, 'AAPL'],
                                      lists={'Core': ['AAPL', 'MSFT'], 'Value_Core_BuyReady': ['MSFT']},
                                      names={'MSFT': 'Microsoft'})

    def tearDown(self):
        self.tmp.close()
        if getattr(self, '_book_file', None):
            self.alerts.BOOK_POSITIONS_FILE = self._book_file

    def run_main(self, *extra):
        with mock.patch.object(self.alerts.bh, 'load', self.load):
            return self.tmp.main(*extra)

    def test_real_helper_marks_only_the_paper_only_name(self):
        with mock.patch.object(self.alerts.bh, 'load', self.load):
            self.assertEqual(self.alerts._paper_only_symbols(), {PRIVATE})   # AAPL is on a list
            private, allowed, rules = ea.symbol_sets()
        self.assertEqual(private, {PRIVATE})
        self.assertEqual(allowed, {'AAPL', 'MSFT'})
        self.assertIs(rules, self.alerts.RULES)

    def test_paper_only_symbol_stripped_from_written_file(self):
        rc, log = self.run_main()
        self.assertEqual(rc, 0, log)
        raw = self.tmp.text()
        self.assertNotIn(PRIVATE, raw)                  # not a symbol, not in a uid, not in evidence
        self.assertNotIn('ZZGONE', raw)                 # off every watchlist -> not provably public
        self.assertNotIn('paper.json', raw)             # the paper book's own dataset stays local
        feed = json.loads(raw)
        syms = {it['symbol'] for it in feed['items']}
        self.assertEqual(syms, {'AAPL', 'MSFT', None})  # AAPL kept: it is on a public watchlist
        self.assertEqual(len(feed['items']), 5)
        self.assertIn('dropped as private', log)        # drop counts go to the run log only…
        self.assertNotIn('dropped', raw)                # …never into the public file
        self.assertNotIn('paper', raw.lower())

    def test_check_passes_on_clean_file_and_fails_on_a_leak(self):
        self.assertEqual(self.run_main()[0], 0)
        rc, log = self.run_main('--check')
        self.assertEqual(rc, 0, log)
        self.assertIn('private symbols in it: 0', log)
        feed = json.loads(self.tmp.text())              # plant a leak the way a stale build could
        feed['items'].append(dict(feed['items'][0], uid='x', symbol=PRIVATE, tag=PRIVATE))
        with open(self.tmp.out, 'w') as f:
            json.dump(feed, f)
        rc, log = self.run_main('--check')
        self.assertEqual(rc, 1, log)
        self.assertIn('PRIVACY', log)

    def test_unreadable_watchlists_write_nothing(self):
        self.load = fake_load_factory(paper_rows=[PRIVATE], lists={})
        rc, log = self.run_main()
        self.assertEqual(rc, 2, log)
        self.assertFalse(os.path.exists(self.tmp.out))
        self.assertIn('NOT written', log)


class FeedShape(unittest.TestCase):
    """build_feed is pure: records + symbol sets + an instant in, (payload, stats) out."""

    def build(self, records, private=frozenset({PRIVATE}), allowed=frozenset({'AAPL', 'MSFT'}),
              as_of='2026-10-15'):
        return ea.build_feed(records, RULES, set(private), set(allowed), NOW, as_of=as_of,
                             checked_at=RUN, names={'MSFT': 'Microsoft'})

    def test_payload_contract(self):
        feed, st = self.build(ledger_records())
        self.assertEqual(set(feed), {'as_of', 'generated_at', 'window_days', 'engine_checked_at', 'rules', 'items'})
        self.assertEqual(feed['window_days'], 30)
        self.assertEqual(feed['as_of'], '2026-10-15')
        for r in feed['rules']:
            self.assertTrue({'id', 'label', 'severity', 'n_window', 'n_latest_session'} <= set(r))
        need = {'uid', 'rule', 'label', 'severity', 'event', 'fired_at', 'symbol', 'name', 'market',
                'as_of', 'evidence', 'href'}
        for it in feed['items']:
            self.assertTrue(need <= set(it), set(need) - set(it))
            self.assertIn(it['severity'], ('critical', 'warning', 'info'))
        self.assertEqual(st['paper_only'], 1)
        self.assertEqual(st['not_on_watchlist'], 1)
        self.assertEqual(st['private_dataset'], 1)
        self.assertEqual(st['private_mention'], 1)
        self.assertEqual(st['kept'], 5)

    def test_newest_first_and_rule_counts(self):
        feed, _ = self.build(ledger_records())
        fired = [it['fired_at'] for it in feed['items']]
        self.assertEqual(fired, sorted(fired, reverse=True))
        self.assertEqual(feed['items'][0]['severity'], 'critical')   # within one run: critical first
        by = {r['id']: r for r in feed['rules']}
        self.assertEqual(by['gap_reversal_watchlist']['n_window'], 1)
        self.assertEqual(by['gap_reversal_watchlist']['n_latest_session'], 1)
        self.assertEqual(by['value_buy_ready_cross']['n_window'], 1)       # the 10-01 one
        self.assertEqual(by['value_buy_ready_cross']['n_latest_session'], 0)
        self.assertEqual(by['macro_threshold_move']['n_latest_session'], 0)
        self.assertEqual([r['severity'] for r in feed['rules']][0], 'critical')

    def test_dedupe_by_uid_keeps_newest(self):
        old = rec('value_buy_ready_cross::MSFT', 'value_buy_ready_cross', symbol='MSFT',
                  fired_at='2026-10-01T00:57:00+00:00', evidence='Old wording.')
        new = rec('value_buy_ready_cross::MSFT', 'value_buy_ready_cross', symbol='MSFT',
                  fired_at='2026-10-14T00:57:00+00:00', evidence='New wording.')
        for order in ([old, new], [new, old]):
            feed, st = self.build(order)
            self.assertEqual(len(feed['items']), 1)
            self.assertEqual(feed['items'][0]['evidence'], 'New wording.')
            self.assertEqual(st['dupes'], 1)

    def test_thirty_day_window(self):
        inside = rec('a', 'qa_red', fired_at=(NOW - dt.timedelta(days=29, hours=23)).isoformat(), market=None)
        outside = rec('b', 'qa_red', fired_at=(NOW - dt.timedelta(days=30, minutes=1)).isoformat(), market=None)
        feed, st = self.build([inside, outside])
        self.assertEqual([it['uid'] for it in feed['items']], ['a'])
        self.assertEqual(st['old'], 1)

    def test_bad_lines_are_skipped(self):
        feed, st = self.build([None, {'uid': 'x'}, rec('ok', 'qa_red', market=None), {'uid': 1, 'rule': 'qa_red', 'fired_at': RUN}])
        self.assertEqual([it['uid'] for it in feed['items']], ['ok'])
        self.assertEqual(st['bad'], 3)

    def test_href_deep_links(self):
        cases = [
            # wl= puts the board on All markets: its default scope (S&P 500, India by SGT day)
            # hid alerts on followed names outside it (CALM landed on "No rows match", 2026-10-16)
            (rec('1', 'gap_reversal_watchlist', symbol='AAPL'), '#gap?search=AAPL&wl='),
            (rec('2', 'highlow_snapback_candidate', symbol='MSFT'), '#highlow?search=MSFT&wl='),
            (rec('3', 'highlow_ath_low_confirmed', symbol='M&M.NS'), '#highlow?search=M%26M.NS&wl='),
            (rec('4', 'value_buy_ready_cross', symbol='7203.T'), '#company=7203.T'),
            (rec('5', 'value_buy_ready_cross', symbol='A&B/C'), '#company=A%26B%2FC'),
            (rec('6', 'macro_threshold_move', market='Norway'), '#macro/countries'),
            (rec('7', 'freshness_stale', market=None, dataset='gap.json'), '#home'),
            (rec('8', 'qa_red', market=None), '#home'),
        ]
        for r, want in cases:
            self.assertEqual(ea.href_for(r), want, r['rule'])

    def test_audit_catches_symbol_and_mention_leaks(self):
        feed, _ = self.build(ledger_records())
        self.assertEqual(ea.audit(feed, {PRIVATE}, {'AAPL', 'MSFT'}), [])
        feed['items'].append({'uid': 'q', 'symbol': None, 'evidence': 'C9 RED — ZZPAPER off by 9%'})
        feed['items'].append({'uid': 's', 'symbol': PRIVATE, 'evidence': ''})
        self.assertEqual(ea.audit(feed, {PRIVATE}, {'AAPL', 'MSFT'}), ['q', 's'])

    def test_five_thousand_lines_well_under_two_seconds(self):
        recs = [rec(f'gap_reversal_watchlist::AAPL|{i}', 'gap_reversal_watchlist', symbol='AAPL',
                    fired_at=(NOW - dt.timedelta(minutes=7 * i)).isoformat(), evidence='x. ' * 60)
                for i in range(5000)]
        t0 = time.perf_counter()
        feed, _ = self.build(recs)
        self.assertLess(time.perf_counter() - t0, 2.0)
        self.assertEqual(len(feed['items']), 5000)


class Evidence(unittest.TestCase):
    def test_short_text_is_untouched_but_whitespace_collapsed(self):
        self.assertEqual(ea.cut_evidence('  One   line.\n'), 'One line.')

    def test_cut_at_the_last_full_sentence(self):
        s1 = 'MSFT entered buy-ready on the Capital face with ROIC-WACC of +12.5pp and a hurdle of -3.1pp.'
        s2 = ' The reverse-DCF growth the price assumes is modest, and the business earns its cost of capital.'
        s3 = ' ' + 'This third sentence is long enough to push the whole text past the limit for sure. ' * 2
        out = ea.cut_evidence(s1 + s2 + s3)
        self.assertEqual(out, s1 + s2)
        self.assertLessEqual(len(out), ea.EVIDENCE_MAX)

    def test_decimal_point_is_not_a_sentence_end(self):
        # past MIN_KEEP, so a cut after "3." would be accepted if a decimal point counted as a stop
        text = 'Norway CPI YoY moved by a wide margin against its prior print and now reads 3.5 ' + \
               'percent with the ten-year yield rising alongside it ' * 6
        out = ea.cut_evidence(text)
        self.assertTrue(out.endswith('…'), out)
        self.assertLessEqual(len(out), ea.EVIDENCE_MAX)
        self.assertIn('3.5 percent', out)

    def test_no_boundary_falls_back_to_a_word_with_ellipsis(self):
        out = ea.cut_evidence('word ' * 100)
        self.assertTrue(out.endswith('…'))
        self.assertLessEqual(len(out), ea.EVIDENCE_MAX)
        self.assertFalse(out[:-1].endswith(' '))

    def test_feed_items_never_exceed_the_cap(self):
        long = rec('l', 'qa_red', market=None, evidence='A long clause, ' * 40 + 'end.')
        feed, _ = ea.build_feed([long], RULES, set(), {'AAPL'}, NOW)
        self.assertLessEqual(len(feed['items'][0]['evidence']), ea.EVIDENCE_MAX)


class AtomicIdempotent(unittest.TestCase):
    def test_second_run_is_a_no_op_and_leaves_no_temp_file(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, 'alerts_feed.json')
            feed, _ = ea.build_feed(ledger_records(), RULES, {PRIVATE}, {'AAPL', 'MSFT'}, NOW, as_of='2026-10-15')
            self.assertTrue(ea.write_atomic(out, feed))
            first = open(out).read()
            later = dict(feed, generated_at='2026-10-16T01:00:00+00:00')   # only the stamp moved
            self.assertFalse(ea.write_atomic(out, later))
            self.assertEqual(open(out).read(), first)
            changed = dict(feed, as_of='2026-10-16')
            self.assertTrue(ea.write_atomic(out, changed))
            self.assertEqual(sorted(os.listdir(d)), ['alerts_feed.json'])
            self.assertEqual(json.loads(open(out).read())['as_of'], '2026-10-16')


if __name__ == '__main__':
    unittest.main()
