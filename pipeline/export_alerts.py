#!/usr/bin/env python3
"""export_alerts.py — the in-app alert feed: data/alerts.jsonl -> web/data/alerts_feed.json (lane F1, 2026-10-13).

WHY. pipeline/alerts.py evaluates its crossing rules after every close run and appends what fired
to data/alerts.jsonl; the phone gets a push, the site showed nothing. This step turns the ledger
into a small public feed that web/alert_feed.js paints behind a header bell (unread count, a panel
grouped by session, rule chips, deep links). It never evaluates a rule itself and never touches the
ledger or the engine's state: it reads, filters, writes one file.

PRIVACY — HARD. The file is published as-is (build_public.sh copies web/ verbatim), so an alert about
a paper-book name must never reach it. Four gates, every one fail-closed:
  1. paper-only symbols: alerts._paper_only_symbols(), the ntfy sink's own definition (in paper.json,
     on no dashboard watchlist), so the push and the page can never disagree about what is private;
  2. allowlist: a symbol alert is kept only if its symbol is on a dashboard watchlist NOW
     (watchlists.json lists, already public). This also drops a former paper position that has left
     paper.json since it fired, which gate 1 alone cannot see. No readable watchlists -> no write;
  3. the paper book's own datasets (paper.json, paper_trades.json): a QA or freshness alert about
     them stays local;
  4. a symbol-less alert (QA, freshness, macro) whose text names a paper-only ticker is dropped.
Drop counts are printed to the run log only; the public file carries no trace of them.

SHAPE. {as_of, generated_at, window_days, engine_checked_at,
        rules: [{id, label, short, severity, n_window, n_latest_session}],
        items: [{uid, rule, label, severity, event, fired_at, symbol, name, market, as_of, session, tag,
                 evidence, href}]}
  - items: last `window_days` of fired_at, newest first, deduped by uid (newest kept);
  - evidence: <= 240 chars, cut at the last full sentence that fits (else a clause / word + "…");
  - session: the US session a run belongs to — the newest as_of among its symbol alerts, else the
    settled session at fire time (a macro alert's own as_of is its print date, often weeks old);
  - tag: the link text (symbol, else "<market> <metric>", "<check> <dataset>", dataset);
  - href: the deep link — gap -> #gap?search=SYM&wl=, Highs & Lows -> #highlow?search=SYM&wl=, any
    other symbol -> #company=SYM (company.js), macro -> #macro/countries, freshness / QA / other -> #home.
    The empty `wl=` puts the board on All markets (app.js applyViewQuery): those boards open on the
    S&P 500 (India 11:00-19:00 SGT) by default, and an alert on a followed name outside that scope
    landed on "No rows match" (seen 2026-10-16 on CALM). The $/day gate is left alone: the
    Highs & Lows rules only fire on names that already pass it;
  - as_of: data/meta.json's session (the panel's own), so run_status ages this file with the close
    run that writes it and it can never raise the platform's reference date.

CLI
  python3 pipeline/export_alerts.py            # write web/data/alerts_feed.json (atomic; skipped when unchanged)
  python3 pipeline/export_alerts.py --check    # counts only + audit the file on disk; exit 1 on a private symbol in it
  python3 pipeline/export_alerts.py --ledger /tmp/x.jsonl --out /tmp/feed.json --now 2026-10-10T01:00:00Z
Exit codes: 0 ok · 1 --check found a private symbol on disk · 2 inputs unreadable, nothing written.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import time
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

LEDGER = os.path.join(ROOT, 'data', 'alerts.jsonl')
STATE = os.path.join(ROOT, 'data', 'alerts_state.json')
META = os.path.join(ROOT, 'data', 'meta.json')
OUT = os.path.join(ROOT, 'web', 'data', 'alerts_feed.json')

WINDOW_DAYS = 30
EVIDENCE_MAX = 240
MIN_KEEP = 60                       # never cut evidence back to a stub shorter than this
RUN_GAP = dt.timedelta(minutes=30)  # alerts fired this close together came from one run
SEVERITIES = ('critical', 'warning', 'info')
PRIVATE_DATASETS = {'paper.json', 'paper_trades.json'}
PRIVATE_TEXT = re.compile(r'paper\.json|paper_trades|paper book', re.I)
DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}')

# chip names for the panel; a rule missing here falls back to its label
SHORT = {
    'gap_reversal_watchlist': 'Gap reversal',
    'highlow_snapback_candidate': 'Snapback',
    'highlow_ath_low_confirmed': 'All-time low',
    'value_buy_ready_cross': 'Buy-ready',
    'macro_threshold_move': 'Macro move',
    'freshness_stale': 'Stale data',
    'qa_red': 'QA red',
}


# ---------------------------------------------------------------- small helpers

def parse_ts(v):
    """ISO timestamp -> aware UTC datetime, or None."""
    if not isinstance(v, str) or not v:
        return None
    s = v.strip().replace('Z', '+00:00')
    try:
        t = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    return t.astimezone(dt.timezone.utc)


def iso(t):
    return t.astimezone(dt.timezone.utc).isoformat(timespec='seconds')


def day(v):
    """'2026-10-09' / '2026-10-09T…' -> '2026-10-09', else None."""
    return v[:10] if isinstance(v, str) and DATE_RE.match(v) else None


def settled_session(t):
    """The newest settled US session at instant t (common.settled_session: 16:00 ET cutoff,
    weekends roll back to Friday)."""
    try:
        import common
        return common.settled_session(now=t)
    except Exception:                                    # noqa: BLE001 — stdlib fallback
        ny = t - dt.timedelta(hours=5)
        d = ny.date() - (dt.timedelta(days=1) if ny.hour < 16 else dt.timedelta(0))
        while d.weekday() >= 5:
            d -= dt.timedelta(days=1)
        return d.isoformat()


def cut_evidence(text, limit=EVIDENCE_MAX):
    """Whitespace-collapsed text of at most `limit` chars: the last full sentence that fits, else
    the last clause or word boundary plus an ellipsis. A decimal point is not a sentence end."""
    s = ' '.join(str(text or '').split())
    if len(s) <= limit:
        return s
    best = -1
    for m in re.finditer(r'[.!?](?=\s|$)', s):
        if m.end() > limit:
            break
        best = m.end()
    if best >= MIN_KEEP:
        return s[:best]
    room = s[:limit - 1]                                 # one char kept for the ellipsis
    cuts = sorted((m.start() for m in re.finditer(r' — |; |, | \(', room) if m.start() >= MIN_KEEP), reverse=True)
    # the latest clause boundary that leaves no bracket open, else the latest one at all
    cut = next((c for c in cuts if room[:c].count('(') == room[:c].count(')')), cuts[0] if cuts else -1)
    if cut < MIN_KEEP:
        cut = room.rfind(' ')
    if cut < MIN_KEEP:
        cut = len(room)
    return room[:cut].rstrip(' ,;:—(') + '…'


def href_for(rec):
    rule = str(rec.get('rule') or '')
    sym = rec.get('symbol')
    if isinstance(sym, str) and sym:
        q = quote(sym, safe='')
        if rule.startswith('gap'):
            return '#gap?search=' + q + '&wl='           # wl= : All markets, see the docstring
        if rule.startswith('highlow'):
            return '#highlow?search=' + q + '&wl='
        if rule.startswith('si_decile') or rule == 'watchlist_tier_cross':
            return '#rotation?search=' + q + '&wl='     # the Markets tape, where SI dec / the tiers live
        return '#company=' + q
    if rule.startswith('macro'):
        return '#macro/countries'
    if rule == 'breadth_state_flip':
        return '#macro/gauges'
    return '#home'


def tag_for(rec):
    """The link text: alerts.py's own print/ntfy tag (symbol, else market, else dataset), made
    specific enough to read on its own."""
    sym = rec.get('symbol')
    if isinstance(sym, str) and sym:
        return sym
    mkt, ds = rec.get('market'), rec.get('dataset')
    if rec.get('metric') and mkt:
        return f"{mkt} {rec['metric']}"
    if rec.get('check_id') and ds:
        return f"{rec['check_id']} {ds}"
    return str(mkt or ds or rec.get('rule') or '?')


def short_for(rule_id, label):
    if rule_id in SHORT:
        return SHORT[rule_id]
    lab = str(label or rule_id or '').strip()
    return lab if len(lab) <= 24 else lab[:23].rstrip() + '…'


def token_regex(symbols):
    """A case-sensitive whole-token matcher for a set of tickers (None for an empty set)."""
    syms = sorted({s for s in symbols if isinstance(s, str) and s}, key=len, reverse=True)
    if not syms:
        return None
    return re.compile(r'(?<![A-Za-z0-9])(?:' + '|'.join(re.escape(s) for s in syms) + r')(?![A-Za-z0-9])')


# ---------------------------------------------------------------- the feed (pure)

def build_feed(records, rules, private, allowed, now, as_of=None, checked_at=None, names=None,
               window_days=WINDOW_DAYS):
    """records: parsed ledger lines (dicts). rules: alerts.RULES-shaped dicts (id, label, severity).
    private: paper-only symbols. allowed: every symbol on a dashboard watchlist. now: aware datetime.
    Returns (payload, stats); stats carries the drop counts that must NOT go into the payload."""
    stats = {'lines': len(records), 'bad': 0, 'dupes': 0, 'old': 0, 'paper_only': 0,
             'not_on_watchlist': 0, 'private_dataset': 0, 'private_mention': 0}
    newest = {}
    for i, r in enumerate(records):
        t = parse_ts(r.get('fired_at')) if isinstance(r, dict) else None
        if t is None or not isinstance(r.get('uid'), str) or not isinstance(r.get('rule'), str):
            stats['bad'] += 1
            continue
        prev = newest.get(r['uid'])
        if prev is not None:
            stats['dupes'] += 1
            if t < prev[0]:
                continue
        newest[r['uid']] = (t, i, r)

    cutoff = now - dt.timedelta(days=window_days)
    mention = token_regex(private)
    kept = []
    for t, i, r in newest.values():
        if t < cutoff:
            stats['old'] += 1
            continue
        sym = r.get('symbol')
        if isinstance(sym, str) and sym:
            if sym in private:
                stats['paper_only'] += 1
                continue
            if sym not in allowed:
                stats['not_on_watchlist'] += 1
                continue
        text = ' '.join(str(r.get(k) or '') for k in ('uid', 'evidence', 'name', 'market', 'dataset', 'metric'))
        if r.get('dataset') in PRIVATE_DATASETS or PRIVATE_TEXT.search(text):
            stats['private_dataset'] += 1
            continue
        if not (isinstance(sym, str) and sym) and mention is not None and mention.search(text):
            stats['private_mention'] += 1
            continue
        kept.append((t, i, r))

    # one run -> one session label (see the module docstring)
    kept.sort(key=lambda x: (x[0], x[1]))
    session_of, run, last = {}, [], None

    def close_run(run):
        if not run:
            return
        sym_days = [day(r.get('as_of')) for _, _, r in run if r.get('symbol') and day(r.get('as_of'))]
        s = max(sym_days) if sym_days else settled_session(run[0][0])
        for _, i, _ in run:
            session_of[i] = s

    for x in kept:
        if last is not None and x[0] - last > RUN_GAP:
            close_run(run)
            run = []
        run.append(x)
        last = x[0]
    close_run(run)

    names = names or {}
    items = []
    for t, i, r in kept:
        sym = r.get('symbol') if isinstance(r.get('symbol'), str) and r.get('symbol') else None
        name = r.get('name') if isinstance(r.get('name'), str) else None
        if sym and (not name or name == sym) and names.get(sym):
            name = names[sym]
        sev = r.get('severity') if r.get('severity') in SEVERITIES else 'info'
        items.append({
            'uid': r['uid'], 'rule': r['rule'], 'label': r.get('label') or r['rule'], 'severity': sev,
            'event': r.get('event') or 'enter', 'fired_at': iso(t), 'symbol': sym,
            'name': name if name and name != sym else None, 'market': r.get('market'),
            'as_of': day(r.get('as_of')), 'session': session_of[i], 'tag': tag_for(r),
            'evidence': cut_evidence(r.get('evidence')), 'href': href_for(r),
        })
    rank = {s: k for k, s in enumerate(SEVERITIES)}
    # newest first; within one run critical before warning before info, then tag A→Z (two stable sorts)
    items.sort(key=lambda it: (rank[it['severity']], it['tag']))
    items.sort(key=lambda it: it['fired_at'], reverse=True)

    sessions = [it['session'] for it in items if it['session']]
    as_of = day(as_of) or (max(sessions) if sessions else None)
    table = [dict(id=r['id'], label=r.get('label') or r['id'], severity=r.get('severity') or 'info')
             for r in rules if isinstance(r, dict) and r.get('id')]
    known = {r['id'] for r in table}
    for it in items:                                     # a retired rule still in the window
        if it['rule'] not in known:
            known.add(it['rule'])
            table.append(dict(id=it['rule'], label=it['label'], severity=it['severity']))
    out_rules = []
    for r in sorted(table, key=lambda r: rank.get(r['severity'], 9)):
        mine = [it for it in items if it['rule'] == r['id']]
        out_rules.append({
            'id': r['id'], 'label': r['label'], 'short': short_for(r['id'], r['label']),
            'severity': r['severity'] if r['severity'] in SEVERITIES else 'info',
            'n_window': len(mine),
            'n_latest_session': sum(1 for it in mine if as_of and it['session'] and it['session'] >= as_of),
        })
    payload = {'as_of': as_of, 'generated_at': iso(now), 'window_days': window_days,
               'engine_checked_at': checked_at, 'rules': out_rules, 'items': items}
    stats['kept'] = len(items)
    stats['dropped_private'] = (stats['paper_only'] + stats['not_on_watchlist']
                                + stats['private_dataset'] + stats['private_mention'])
    return payload, stats


def audit(payload, private, allowed):
    """Items in an already-written feed that would break the privacy contract (symbols listed)."""
    bad = []
    mention = token_regex(private)
    for it in (payload or {}).get('items') or []:
        sym = it.get('symbol')
        text = ' '.join(str(it.get(k) or '') for k in ('uid', 'evidence', 'name', 'tag'))
        if sym and (sym in private or sym not in allowed):
            bad.append(it.get('uid'))
        elif not sym and mention is not None and mention.search(text):
            bad.append(it.get('uid'))
    return bad


# ---------------------------------------------------------------- I/O

def read_ledger(path):
    recs = []
    try:
        with open(path, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    recs.append(json.loads(line))
                except ValueError:
                    recs.append(None)                    # counted as bad by build_feed
    except FileNotFoundError:
        pass
    return recs


def read_json(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:                                    # noqa: BLE001
        return None


def symbol_sets():
    """(private, allowed, rules). Raises RuntimeError when the watchlists cannot be read — without
    them no symbol can be proven public, so nothing is written."""
    import alerts                                        # pipeline/alerts.py — the engine's own tables
    private = set(alerts._paper_only_symbols())
    wl = alerts.bh.load('watchlists.json') or {}
    allowed = set()
    for lst in (wl.get('lists') or {}).values():
        allowed.update(s for s in lst if isinstance(s, str))
    if not allowed:
        raise RuntimeError('watchlists.json unreadable or empty — no symbol can be proven public')
    return private, allowed, alerts.RULES


def symbol_names():
    """{symbol: company name} from rotation.json, best effort (fills a value alert's missing name)."""
    try:
        import alerts
        rot = alerts.bh.load('rotation.json') or {}
        return {r['symbol']: r['name'] for r in rot.get('rows') or []
                if isinstance(r, dict) and r.get('symbol') and isinstance(r.get('name'), str)}
    except Exception:                                    # noqa: BLE001
        return {}


def strip_volatile(doc):
    if not isinstance(doc, dict):
        return doc
    return {k: v for k, v in doc.items() if k != 'generated_at'}


def write_atomic(path, payload):
    """Write unless the content (generated_at aside) is unchanged. Returns True when written."""
    if strip_volatile(read_json(path)) == strip_volatile(json.loads(json.dumps(payload))):
        return False
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    tmp = f'{path}.tmp{os.getpid()}'
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False, separators=(',', ':'))
            f.write('\n')
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):                          # a failed write never leaves a stray file in web/data
            os.remove(tmp)
    return True


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description='Export the alert ledger as the public in-app feed.')
    ap.add_argument('--check', action='store_true', help='print counts and audit the file on disk; write nothing')
    ap.add_argument('--ledger', default=LEDGER, help=f'alert ledger (default {LEDGER})')
    ap.add_argument('--out', default=OUT, help=f'feed path (default {OUT})')
    ap.add_argument('--now', default=None, help='ISO instant the 30-day window ends at (default: now)')
    ap.add_argument('--window-days', type=int, default=WINDOW_DAYS)
    return ap.parse_args(argv)


def main(argv=None):
    t0 = time.time()
    args = parse_args(argv)
    now = parse_ts(args.now) if args.now else dt.datetime.now(dt.timezone.utc)
    if now is None:
        print(f'export_alerts: --now must be an ISO timestamp, got {args.now!r}', file=sys.stderr)
        return 2
    try:
        private, allowed, rules = symbol_sets()
    except Exception as e:                               # noqa: BLE001 — fail closed
        print(f'export_alerts: NOT written — {e.__class__.__name__}: {e}', file=sys.stderr)
        return 2
    meta = read_json(META) or {}
    state = read_json(STATE) or {}
    payload, st = build_feed(read_ledger(args.ledger), rules, private, allowed, now,
                             as_of=meta.get('as_of'), checked_at=state.get('updated_at'),
                             names=symbol_names(), window_days=args.window_days)
    n_rules = sum(1 for r in payload['rules'] if r['n_window'])
    drops = (f"{st['dropped_private']} dropped as private (paper-only {st['paper_only']}, off-watchlist "
             f"{st['not_on_watchlist']}, paper datasets {st['private_dataset']}, text {st['private_mention']})")
    summary = (f"{st['kept']} item(s) in {payload['window_days']}d across {n_rules} of {len(payload['rules'])} rule(s); "
               f"{drops}; ledger {st['lines']} line(s), {st['dupes']} dupe(s), {st['old']} older, {st['bad']} bad")
    if args.check:
        print(f'export_alerts --check: {summary}')
        print(f"  as_of {payload['as_of']} · engine checked {payload['engine_checked_at']} · window ends {iso(now)}")
        for r in payload['rules']:
            print(f"  [{r['severity']:8s}] {r['id']:28s} window {r['n_window']:3d} · latest session {r['n_latest_session']:3d}")
        disk = read_json(args.out)
        if disk is None:
            print(f'  on disk: {args.out} absent or unreadable')
            return 0
        leaks = audit(disk, private, allowed)
        same = strip_volatile(disk) == strip_volatile(json.loads(json.dumps(payload)))
        print(f"  on disk: {len(disk.get('items') or [])} item(s), generated {disk.get('generated_at')} — "
              f"{'in sync' if same else 'differs from a fresh export'}; private symbols in it: {len(leaks)}")
        if leaks:
            print('  PRIVACY: the file on disk carries alerts that must stay local — re-run without --check',
                  file=sys.stderr)
            return 1
        return 0
    wrote = write_atomic(args.out, payload)
    print(f"export_alerts: {summary} -> {os.path.relpath(args.out, ROOT)} "
          f"[{'written' if wrote else 'unchanged'}] in {time.time() - t0:.1f}s")
    return 0


if __name__ == '__main__':
    sys.exit(main())
