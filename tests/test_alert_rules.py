"""Locks down: the five transition-rule families lane F1b added to pipeline/alerts.py (2026-10-16).

WHY. The engine fires only on a CROSSING. Rules 8-13 compare today's reading with the one their
own baseline remembers (a short-interest decile, a reverse-DCF read, an earnings date, the breadth
state, a WL_15 / WL_16 membership), so the things that must never happen are: a first run that
floods, an unchanged reading that re-fires, a data gap read as a crossing, and a paper-book-only
symbol reaching the phone push or the public feed.

REAL FUNCTIONS UNDER TEST: alerts.evaluate (with its two TRANSITIONS hooks), every new ev_*,
alerts.send_ntfy (cockpit.notify is replaced by an in-memory recorder, so nothing can be sent),
and export_alerts.build_feed (the public feed's privacy gates). Contexts are built in memory;
the only file written is a temp ledger. No network.

Tickers: ZZPAPER is a made-up paper-only name (in the paper book, on no watchlist); ZZAA..ZZEE
are made-up followed names. No real paper-book ticker is written into the repo.
"""
import contextlib
import copy
import datetime as dt
import io
import os
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import alerts as al  # noqa: E402
import export_alerts as ea  # noqa: E402

PAPER = 'ZZPAPER'
NEW_RULES = ('si_decile_10_enter', 'si_decile_10_exit', 'hurdle_cross', 'earnings_within_5',
             'breadth_state_flip', 'watchlist_tier_cross')
LISTS = {'0_Cockpit': ['ZZAA', 'ZZBB', 'ZZCC'],
         'Value_Core_BuyReady': ['ZZDD'], 'Value_Watch_CrashList': ['ZZEE']}
CUTS = [2.0, 2.5, 2.9, 3.3, 3.8, 4.3, 4.9, 5.8, 7.2]
BREADTH_FACT = ('facts registry vf_breadth_two_sided_rule: verdict validated (2026-06-30); n=1, '
                'regime observation, 2026 Mar-Jun regime sample; source: owner research notes')


def make_ctx(rot_rows=(), as_of='2026-10-15', val_rows=None, val_as_of='2026-10-15', lists=None,
             wl_as_of='2026-10-15', macro_rows=None, paper=(PAPER,)):
    lists = copy.deepcopy(LISTS if lists is None else lists)
    followed = set(paper)
    for lst in lists.values():
        followed.update(lst)
    rows = [dict(name=f"{r['symbol']} Inc.", **r) for r in rot_rows]
    return dict(rot={'as_of': as_of, 'rows': rows, 'si_deciles': {'cuts': CUTS}},
                gap=None, highlow=None, valuation={'as_of': val_as_of, 'rows': val_rows or {}},
                watchlists={'as_of': wl_as_of, 'lists': lists},
                paper={'rows': [{'symbol': s} for s in paper]}, country_macro=None, qa_report=None,
                macro={'rows': macro_rows or []}, liquid=lambda r: True, mkt_of={}, followed=followed)


def run(ctx, state, rule):
    """One evaluate() pass for one rule -> (fired alerts, the state a --commit would persist)."""
    fired, sets = al.evaluate(ctx, copy.deepcopy(state), {rule})
    nxt = copy.deepcopy(state)
    nxt.setdefault('rules', {})[rule] = {'set': sets[rule]}
    return fired, nxt


def si(sym, dec, day, dtc=8.0, pct=12.5):
    return dict(symbol=sym, region='United States', si_decile=dec, si_date=day, si_dtc=dtc, si_pct=pct)


def breadth(state, value, day):
    return [dict(symbol='S5FI', cls='Breadth', state=state, value=value, asof=day,
                 thresholds={'oversold_below': 30.0, 'euphoria_above': 95.0,
                             'extension': 'S&P 500 RSI14 > 70 on the same session'},
                 fact_id='vf_breadth_two_sided_rule', evidence=BREADTH_FACT)]


def ntfy_lines(fired, paper=(PAPER,), lists=None):
    """send_ntfy with cockpit.notify swapped for a recorder; returns the pushed message ('' if none)."""
    sent = []
    pkg, mod = types.ModuleType('cockpit'), types.ModuleType('cockpit.notify')
    mod.send = lambda title, message='', **kw: sent.append(title + '\n' + message) or True
    pkg.notify = mod
    lists = LISTS if lists is None else lists

    def fake_load(name, required=False):
        if name == 'paper.json':
            return {'rows': [{'symbol': s} for s in paper]}
        if name == 'watchlists.json':
            return {'lists': lists}
        return None

    with tempfile.TemporaryDirectory() as td, \
            mock.patch.dict(sys.modules, {'cockpit': pkg, 'cockpit.notify': mod}), \
            mock.patch.object(al.bh, 'load', fake_load), contextlib.redirect_stdout(io.StringIO()):
        al.send_ntfy(fired, os.path.join(td, 'alerts.jsonl'))
    return '\n'.join(sent)


def feed_items(fired, lists=None):
    allowed = {s for lst in (LISTS if lists is None else lists).values() for s in lst}
    now = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=1)
    payload, stats = ea.build_feed(copy.deepcopy(fired), al.RULES, {PAPER}, allowed, now)
    return payload['items'], stats


class Base(unittest.TestCase):
    def assertEvidence(self, alert, *needles):
        ev = alert['evidence']
        self.assertLessEqual(len(ev), 240, ev)
        self.assertIsNone(re.search(r'paper\.json|paper_trades|paper book', ev, re.I), ev)
        for n in needles:
            self.assertIn(n, ev)

    def assertPrivateStripped(self, fired, public_sym=None):
        """The paper-only alert stays in the local ledger but reaches neither sink."""
        self.assertIn(PAPER, {a.get('symbol') for a in fired})
        msg = ntfy_lines(fired)
        self.assertNotIn(PAPER, msg)
        items, stats = feed_items(fired)
        self.assertNotIn(PAPER, ' '.join(str(it) for it in items))
        self.assertGreaterEqual(stats['paper_only'], 1)
        if public_sym:
            self.assertIn(public_sym, msg)
            self.assertIn(public_sym, {it['symbol'] for it in items})


class TestTable(Base):
    def test_rules_registered_with_brief_severity_and_grain(self):
        want = {'si_decile_10_enter': 'warning', 'si_decile_10_exit': 'info', 'hurdle_cross': 'info',
                'earnings_within_5': 'info', 'breadth_state_flip': 'warning', 'watchlist_tier_cross': 'info'}
        rules = {r['id']: r for r in al.RULES}
        self.assertEqual(set(al.EVALUATORS), set(rules))
        for rid, sev in want.items():
            self.assertEqual(rules[rid]['severity'], sev)
            self.assertIn(rules[rid]['grain'], ('daily', 'state'))
            self.assertLessEqual(len(rules[rid]['label']), 24)      # the feed chip shows it whole
            self.assertEqual(ea.short_for(rid, rules[rid]['label']), rules[rid]['label'])

    def test_silent_members_are_persisted_but_never_fired(self):
        ctx = make_ctx(rot_rows=[si('ZZAA', 10, '2026-09-30')])
        fired, nxt = run(ctx, {'rules': {}}, 'si_decile_10_enter')
        self.assertEqual(fired, [])                                  # first sight: seed only
        self.assertIn('ZZAA|10|2026-09-30', nxt['rules']['si_decile_10_enter']['set'])

    def test_existing_rule_unchanged(self):
        ctx = make_ctx()
        fired, nxt = run(ctx, {'rules': {}}, 'value_buy_ready_cross')
        self.assertEqual([a['uid'] for a in fired], ['value_buy_ready_cross::ZZDD'])
        self.assertEqual(run(make_ctx(), nxt, 'value_buy_ready_cross')[0], [])


class TestShortInterest(Base):
    def test_enter_fires_only_when_settlement_advanced(self):
        s0, _ = {'rules': {}}, None
        _, s1 = run(make_ctx(rot_rows=[si('ZZAA', 9, '2026-09-15')]), s0, 'si_decile_10_enter')
        # same settlement, decile drifted to 10 on a lower ADV20: not a crossing
        fired, s2 = run(make_ctx(rot_rows=[si('ZZAA', 10, '2026-09-15')], as_of='2026-09-29'), s1,
                        'si_decile_10_enter')
        self.assertEqual(fired, [])
        self.assertIn('ZZAA|9|2026-09-15', s2['rules']['si_decile_10_enter']['set'])
        fired, s3 = run(make_ctx(rot_rows=[si('ZZAA', 10, '2026-09-30', 9.1, 14.2)]), s2, 'si_decile_10_enter')
        nopct, _ = run(make_ctx(rot_rows=[si('ZZAA', 10, '2026-09-30', 9.1, None)]), s2, 'si_decile_10_enter')
        self.assertNotIn('n/a', nopct[0]['evidence'])          # no shares-outstanding figure: clause dropped
        self.assertEqual(len(fired), 1)
        a = fired[0]
        self.assertEqual((a['rule'], a['severity'], a['symbol'], a['event']),
                         ('si_decile_10_enter', 'warning', 'ZZAA', 'enter'))
        self.assertEvidence(a, '2026-09-30', 'decile 9 at 2026-09-15', '9.1 days', '14.2%', '1.19pp', 't -11.2')
        # same tape again: idempotent
        self.assertEqual(run(make_ctx(rot_rows=[si('ZZAA', 10, '2026-09-30')]), s3, 'si_decile_10_enter')[0], [])

    def test_no_fire_when_staying_in_10_or_on_a_data_gap(self):
        _, s1 = run(make_ctx(rot_rows=[si('ZZAA', 10, '2026-09-15')]), {'rules': {}}, 'si_decile_10_enter')
        fired, s2 = run(make_ctx(rot_rows=[]), s1, 'si_decile_10_enter')          # SI join missing
        self.assertEqual(fired, [])
        self.assertIn('ZZAA|10|2026-09-15', s2['rules']['si_decile_10_enter']['set'])
        fired, _ = run(make_ctx(rot_rows=[si('ZZAA', 10, '2026-09-30')]), s2, 'si_decile_10_enter')
        self.assertEqual(fired, [])                                                # stayed in 10

    def test_exit_fires_info_and_enter_does_not(self):
        st = {'rules': {}}
        for rule in ('si_decile_10_enter', 'si_decile_10_exit'):
            _, st = run(make_ctx(rot_rows=[si('ZZBB', 10, '2026-09-15')]), st, rule)
        ctx = make_ctx(rot_rows=[si('ZZBB', 7, '2026-09-30', 4.6, 6.0)])
        self.assertEqual(run(ctx, st, 'si_decile_10_enter')[0], [])
        fired, _ = run(make_ctx(rot_rows=[si('ZZBB', 7, '2026-09-30', 4.6, 6.0)]), st, 'si_decile_10_exit')
        self.assertEqual([(a['severity'], a['event']) for a in fired], [('info', 'exit')])
        self.assertEvidence(fired[0], 'left short-interest decile 10', 'decile 7 now', 'above 7.2', '2026-09-15')

    def test_paper_only_symbol_stripped(self):
        rows0 = [si('ZZAA', 8, '2026-09-15'), si(PAPER, 8, '2026-09-15')]
        rows1 = [si('ZZAA', 10, '2026-09-30'), si(PAPER, 10, '2026-09-30')]
        _, s1 = run(make_ctx(rot_rows=rows0), {'rules': {}}, 'si_decile_10_enter')
        fired, _ = run(make_ctx(rot_rows=rows1), s1, 'si_decile_10_enter')
        self.assertEqual(sorted(a['symbol'] for a in fired), ['ZZAA', PAPER])
        self.assertPrivateStripped(fired, 'ZZAA')


class TestHurdleCross(Base):
    @staticmethod
    def val(h, vdict='demanding', rq=12.0):
        return {'market': 'US', 'hurdle': h, 'req_cagr': rq, 'vdict': vdict, 'hurdle_basis': '5y'}

    def step(self, state, rows, day, rule='hurdle_cross'):
        return run(make_ctx(val_rows=rows, val_as_of=day), state, rule)

    def test_sign_cross_prints_both_numbers_and_the_day(self):
        _, s1 = self.step({'rules': {}}, {'ZZAA': self.val(-3.0)}, '2026-10-14')
        fired, s2 = self.step(s1, {'ZZAA': self.val(2.5, rq=14.5)}, '2026-10-15')
        self.assertEqual(len(fired), 1)
        a = fired[0]
        self.assertEqual((a['severity'], a['symbol'], a['event']), ('info', 'ZZAA', 'cross'))
        self.assertEvidence(a, '2026-10-15', 'Req g 14.5%', 'trailing 5y revenue CAGR 12.0%', 'Hurdle +2.5pp',
                            'was -3.0pp on 2026-10-14', 'accelerate', 'not a forecast')
        self.assertEqual(self.step(s2, {'ZZAA': self.val(2.5, rq=14.5)}, '2026-10-15')[0], [])   # same session
        fired, _ = self.step(s2, {'ZZAA': self.val(-1.6)}, '2026-10-16')                          # and back
        self.assertEqual(len(fired), 1)
        self.assertIn('accepts a slowdown', fired[0]['evidence'])

    def test_no_fire_inside_the_band_or_on_first_sight(self):
        fired, s1 = self.step({'rules': {}}, {'ZZAA': self.val(-3.0)}, '2026-10-14')
        self.assertEqual(fired, [])
        fired, s2 = self.step(s1, {'ZZAA': self.val(0.6)}, '2026-10-15')         # inside +-1pp
        self.assertEqual(fired, [])
        fired, _ = self.step(s2, {'ZZAA': self.val(-0.4)}, '2026-10-16')
        self.assertEqual(fired, [])
        fired, _ = self.step(s1, {}, '2026-10-15')                                # row gone: hold, no fire
        self.assertEqual(fired, [])

    def test_verdict_change_fires_after_holding_two_readings(self):
        _, s1 = self.step({'rules': {}}, {'ZZAA': self.val(-3.0, 'demanding')}, '2026-10-13')
        fired, s2 = self.step(s1, {'ZZAA': self.val(-3.1, 'priced_low')}, '2026-10-14')
        self.assertEqual(fired, [])                                               # pending
        fired, s3 = self.step(s2, {'ZZAA': self.val(-3.2, 'priced_low')}, '2026-10-15')
        self.assertEqual(len(fired), 1)
        self.assertEvidence(fired[0], 'Capital read Demanding -> Priced low', 'held since 2026-10-14',
                            'Hurdle -3.2pp')
        self.assertEqual(self.step(s3, {'ZZAA': self.val(-3.2, 'priced_low')}, '2026-10-16')[0], [])

    def test_verdict_flicker_never_fires(self):
        _, s1 = self.step({'rules': {}}, {'ZZAA': self.val(-3.0, 'demanding')}, '2026-10-13')
        fired, s2 = self.step(s1, {'ZZAA': self.val(-3.0, 'terminal_bet')}, '2026-10-14')
        fired2, _ = self.step(s2, {'ZZAA': self.val(-3.0, 'demanding')}, '2026-10-15')
        self.assertEqual(fired + fired2, [])

    def test_paper_only_symbol_stripped(self):
        _, s1 = self.step({'rules': {}}, {'ZZAA': self.val(-3.0), PAPER: self.val(-4.0)}, '2026-10-14')
        fired, _ = self.step(s1, {'ZZAA': self.val(3.0), PAPER: self.val(4.0)}, '2026-10-15')
        self.assertPrivateStripped(fired, 'ZZAA')


class TestEarnings(Base):
    @staticmethod
    def row(sym, dte, est=False, **kw):
        r = dict(symbol=sym, region='United States', days_to_earnings=dte, atr_pct=2.4, r_1m=3.1, **kw)
        if est:
            r['earn_est'] = True
        return r

    def test_fires_once_per_report_with_est_flag(self):
        # as_of Thu 2026-10-15: +4d = Mon (2 sessions), +7d = Thu (5 sessions), +8d = Fri (6 sessions)
        rows = [self.row('ZZAA', 4.0), self.row('ZZBB', 7.0, est=True), self.row('ZZCC', 8.0)]
        fired, s1 = run(make_ctx(rot_rows=rows), {'rules': {}}, 'earnings_within_5')
        got = {a['symbol']: a for a in fired}
        self.assertEqual(set(got), {'ZZAA', 'ZZBB'})
        self.assertEvidence(got['ZZAA'], 'Mon 2026-10-19', '2 sessions after the 2026-10-15 close', 'ATR 2.4%')
        self.assertNotIn('est.', got['ZZAA']['evidence'])
        self.assertEvidence(got['ZZBB'], 'Thu 2026-10-22 (est.', '5 sessions')
        self.assertEqual(got['ZZAA']['uid'], 'earnings_within_5::ZZAA|2026-10-19')
        # next session: same report dates, one day closer -> silent
        rows2 = [self.row('ZZAA', 3.0), self.row('ZZBB', 6.0, est=True), self.row('ZZCC', 7.0)]
        fired, s2 = run(make_ctx(rot_rows=rows2, as_of='2026-10-16'), s1, 'earnings_within_5')
        self.assertEqual([a['symbol'] for a in fired], ['ZZCC'])
        # the estimate is replaced by a real date two days later: same report, no second alert
        rows3 = [self.row('ZZAA', 3.0), self.row('ZZBB', 8.0), self.row('ZZCC', 7.0)]
        fired, _ = run(make_ctx(rot_rows=rows3, as_of='2026-10-16'), s2, 'earnings_within_5')
        self.assertEqual(fired, [])

    def test_no_fire_on_report_day_or_out_of_window(self):
        rows = [self.row('ZZAA', 0.0), self.row('ZZBB', 30.0), self.row('ZZCC', None)]
        self.assertEqual(run(make_ctx(rot_rows=rows), {'rules': {}}, 'earnings_within_5')[0], [])

    def test_paper_only_symbol_stripped(self):
        rows = [self.row('ZZAA', 4.0), self.row(PAPER, 4.0)]
        fired, _ = run(make_ctx(rot_rows=rows), {'rules': {}}, 'earnings_within_5')
        self.assertPrivateStripped(fired, 'ZZAA')


class TestBreadth(Base):
    def step(self, state, st, value, day):
        return run(make_ctx(macro_rows=breadth(st, value, day)), state, 'breadth_state_flip')

    def test_flip_fires_after_two_readings_with_value_bands_and_fact(self):
        _, s1 = self.step({'rules': {}}, 'neutral', 31.9, '2026-10-01')
        fired, s2 = self.step(s1, 'oversold', 27.8, '2026-10-02')
        self.assertEqual(fired, [])                                               # pending
        fired, s3 = self.step(s2, 'oversold', 25.4, '2026-10-05')
        self.assertEqual(len(fired), 1)
        a = fired[0]
        self.assertEqual((a['rule'], a['severity'], a['event'], a.get('symbol')),
                         ('breadth_state_flip', 'warning', 'flip', None))
        self.assertEvidence(a, 'neutral -> oversold', '25.4% on 2026-10-05', 'oversold since 2026-10-02',
                            'under 30%', 'over 95%', 'RSI14 over 70', 'vf_breadth_two_sided_rule', 'validated', 'n=1')
        self.assertEqual(self.step(s3, 'oversold', 25.4, '2026-10-05')[0], [])   # same reading again
        # symbol-less and names no private ticker: it reaches both sinks
        self.assertIn('S5FI breadth', ntfy_lines(fired))
        items, _ = feed_items(fired)
        self.assertEqual([it['tag'] for it in items], ['US Breadth (S5FI)'])

    def test_whipsaw_and_first_sight_never_fire(self):
        fired0, s1 = self.step({'rules': {}}, 'oversold', 28.0, '2026-10-01')
        fired1, s2 = self.step(s1, 'neutral', 30.2, '2026-10-02')
        fired2, s3 = self.step(s2, 'oversold', 29.8, '2026-10-05')
        fired3, _ = run(make_ctx(macro_rows=[]), s3, 'breadth_state_flip')       # row missing: hold
        self.assertEqual(fired0 + fired1 + fired2 + fired3, [])


class TestWatchlistTiers(Base):
    def step(self, state, core, crash, day='2026-10-15', vals=None):
        lists = {'0_Cockpit': ['ZZAA'], 'Value_Core_BuyReady': core, 'Value_Watch_CrashList': crash}
        return run(make_ctx(lists=lists, wl_as_of=day, val_rows=vals or {}), state, 'watchlist_tier_cross')

    def test_first_run_seeds_then_each_move_fires_once(self):
        fired, s1 = self.step({'rules': {}}, ['ZZBB', 'ZZCC'], ['ZZDD', 'ZZEE'], '2026-10-14')
        self.assertEqual(fired, [])
        vals = {'ZZEE': {'market': 'US', 'roic_spread': 22.4, 'hurdle': -6.2, 'vdict': 'priced_low'}}
        # ZZEE promoted 16->15, ZZBB demoted 15->16, ZZCC left 15, ZZDD left 16, ZZFF joined 16, ZZGG joined 15
        fired, s2 = self.step(s1, ['ZZEE', 'ZZGG'], ['ZZBB', 'ZZFF'], '2026-10-15', vals)
        got = {a['symbol']: a for a in fired}
        self.assertEqual({k: a['event'] for k, a in got.items()},
                         {'ZZEE': 'promote', 'ZZBB': 'demote', 'ZZCC': 'exit', 'ZZDD': 'exit', 'ZZFF': 'enter'})
        self.assertNotIn('ZZGG', got)                    # a plain WL_15 arrival is value_buy_ready_cross's
        self.assertEvidence(got['ZZEE'], 'crossed from WL_16 (crash list) into WL_15 (buy-ready) on 2026-10-15',
                            'ROIC-WACC +22pp', 'Hurdle -6pp', 'Priced low')
        self.assertEvidence(got['ZZFF'], 'joined WL_16 (crash list)')
        self.assertEvidence(got['ZZCC'], 'left WL_15 (buy-ready)', 'neither value list')
        self.assertTrue(all(a['severity'] == 'info' for a in fired))
        self.assertEqual(self.step(s2, ['ZZEE', 'ZZGG'], ['ZZBB', 'ZZFF'], '2026-10-15')[0], [])

    def test_missing_list_is_not_a_mass_exit(self):
        _, s1 = self.step({'rules': {}}, ['ZZBB'], ['ZZDD', 'ZZEE'], '2026-10-14')
        fired, s2 = self.step(s1, ['ZZBB'], [], '2026-10-15')
        self.assertEqual(fired, [])
        self.assertIn('ZZEE|WL_16', s2['rules']['watchlist_tier_cross']['set'])

    def test_paper_only_symbol_stripped(self):
        # ZZPAPER sat on WL_16 (so it was public); it leaves every list but stays in the paper book
        _, s1 = self.step({'rules': {}}, ['ZZBB'], [PAPER, 'ZZEE'], '2026-10-14')
        fired, _ = self.step(s1, ['ZZBB'], ['ZZEE', 'ZZFF'], '2026-10-15')
        self.assertEqual(sorted(a['symbol'] for a in fired), ['ZZFF', PAPER])
        lists_now = {'0_Cockpit': ['ZZAA'], 'Value_Core_BuyReady': ['ZZBB'], 'Value_Watch_CrashList': ['ZZEE', 'ZZFF']}
        msg = ntfy_lines(fired, lists=lists_now)
        self.assertNotIn(PAPER, msg)
        self.assertIn('ZZFF', msg)
        items, stats = feed_items(fired, lists=lists_now)
        self.assertEqual([it['symbol'] for it in items], ['ZZFF'])
        self.assertEqual(stats['paper_only'], 1)


class TestEngineIdempotency(Base):
    def test_full_run_twice_fires_nothing_the_second_time(self):
        ctx_rows = [si('ZZAA', 10, '2026-09-30'), dict(symbol='ZZBB', days_to_earnings=4.0)]
        state = {'rules': {}}
        fired, sets = al.evaluate(make_ctx(rot_rows=ctx_rows, macro_rows=breadth('neutral', 40.0, '2026-10-15'),
                                           val_rows={'ZZAA': {'hurdle': 2.0, 'req_cagr': 9.0}}), state, set(NEW_RULES))
        self.assertEqual([a['rule'] for a in fired], ['earnings_within_5'])
        state = {'rules': {k: {'set': v} for k, v in sets.items()}}
        fired, _ = al.evaluate(make_ctx(rot_rows=ctx_rows, macro_rows=breadth('neutral', 40.0, '2026-10-15'),
                                        val_rows={'ZZAA': {'hurdle': 2.0, 'req_cagr': 9.0}}), state, set(NEW_RULES))
        self.assertEqual(fired, [])


if __name__ == '__main__':
    unittest.main()
