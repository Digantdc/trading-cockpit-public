#!/usr/bin/env python3
"""build_home.py — the Home tab's own feed (2026-09-03).

WHY THIS EXISTS. Home used to fetch nine scanner envelopes (~59MB, two of them
20MB) to paint eight-row cards, and every card ranked on its family's raw stat,
so the page was an inventory of scanners rather than an answer. This script
does the ranking ONCE, pipeline-side, against the full tape, and writes ONE
small file (web/data/home.json, ~200KB) that the page paints in a single fetch:

  * world board      — 21 markets: cap-weighted composite (126 sessions),
                       returns, breadth, sovereign 10Y + change, macro prints
  * rotation heat    — GICS sector x market, cap-weighted 1D/1W/2W/3W/1M/2M/3M/6M/YTD/1Y + breadth
  * stock shortlist  — sectioned by EVIDENCE, never blended across families:
                       true level tests (the one confirmed technical edge),
                       gap reversals (the one 2-s.e. gap setup), the Daily
                       Picks tracks (measured tail-frequency finder), the
                       value sleeve (ROIC-WACC + hurdle, Capital-style)
  * options shortlist — Options Picks structures, Strategy Board top rows
                       (P(emp) - P(model)), the audited vol-regime cells
                       (PROVISIONAL), India long-premium + index vol
  * track record     — every forward scoreboard the platform keeps, verbatim
  * diff             — what entered / left each measured set since the last
                       build (rotated from the previous home.json)

HOUSE RULES HONOURED. No cross-family conviction score (measured worse, 49.1
vs 54.0 up10). Every row carries its own family's validated stat and a
templated why-line built from row fields — no free text. Rows are liquidity
gated at $50M/day like every tab. Nothing here is a new model; every number
already exists in a scanner envelope and is only selected and labelled.

Runs in a few seconds after the engines; wired into run_all.sh,
run_close_refresh.sh, run_india_and_notify.sh, run_options.sh, run_picks.sh
so any refresh that moves a source moves Home.
"""
import json, os, sys, time, datetime as dt
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, 'web', 'data')
OUT = os.path.join(DATA, 'home.json')
# Per-SESSION counts, kept outside web/data on purpose: it is pipeline state, not
# a feed the page fetches, and every file under web/data is aged by the freshness
# indicator. See counts_history() for why the existing diff block cannot serve it.
HIST = os.path.join(ROOT, 'data', 'home_counts_history.json')
HIST_KEEP = 40              # sessions retained; ~two months of trading
LIQ = 50_000_000.0          # DEFAULT_VAL liquidity gate, same as the tabs

MARKETS = [  # canonical id (fundamentals/valuation/country_macro/world_cap), rotation region, code, currency
    ('US', 'United States', 'US', 'USD'), ('India', 'India', 'IN', 'INR'), ('Japan', 'Japan', 'JP', 'JPY'),
    ('Korea', 'Korea', 'KR', 'KRW'), ('Hong Kong', 'Hong Kong', 'HK', 'HKD'), ('Taiwan', 'Taiwan', 'TW', 'TWD'),
    ('Canada', 'Canada', 'CA', 'CAD'), ('Singapore', 'Singapore', 'SG', 'SGD'),
    ('Australia', 'Australia', 'AU', 'AUD'), ('China', 'China', 'CN', 'CNY'),
    ('UK', 'UK', 'GB', 'GBP'),
    ('Germany', 'Germany', 'DE', 'EUR'), ('France', 'France', 'FR', 'EUR'), ('Switzerland', 'Switzerland', 'CH', 'CHF'),
    ('Netherlands', 'Netherlands', 'NL', 'EUR'), ('Italy', 'Italy', 'IT', 'EUR'), ('Spain', 'Spain', 'ES', 'EUR'),
    ('Sweden', 'Sweden', 'SE', 'SEK'), ('Denmark', 'Denmark', 'DK', 'DKK'), ('Norway', 'Norway', 'NO', 'NOK'),
    ('Poland', 'Poland', 'PL', 'PLN'), ('Finland', 'Finland', 'FI', 'EUR'),
]
ROT_OF = {m[0]: m[1] for m in MARKETS}
MKT_OF_ROT = {m[1]: m[0] for m in MARKETS}
SUFFIX_MKT = {'.NS': 'India', '.T': 'Japan', '.KS': 'Korea', '.HK': 'Hong Kong', '.TW': 'Taiwan', '.TO': 'Canada',
              '.SI': 'Singapore', '.AX': 'Australia', '.SS': 'China', '.SZ': 'China', '.L': 'UK', '.DE': 'Germany', '.PA': 'France', '.SW': 'Switzerland', '.AS': 'Netherlands',
              '.MI': 'Italy', '.MC': 'Spain', '.ST': 'Sweden', '.CO': 'Denmark', '.OL': 'Norway', '.WA': 'Poland', '.HE': 'Finland'}
GICS = ['Information Technology', 'Communication Services', 'Consumer Discretionary', 'Consumer Staples', 'Health Care',
        'Financials', 'Industrials', 'Materials', 'Energy', 'Utilities', 'Real Estate']
# India's rotation rows carry NSE-style sector names; fold them onto GICS for the heat matrix only
GICS_OF = {'Auto & Ancillaries': 'Consumer Discretionary', 'Capital Goods': 'Industrials', 'Chemicals': 'Materials',
           'Commercial Services': 'Industrials', 'Construction & Infra': 'Industrials', 'Consumer & Retail': 'Consumer Discretionary',
           'FMCG': 'Consumer Staples', 'IT': 'Information Technology', 'Media': 'Communication Services',
           'Metal & Mining': 'Materials', 'Oil & Gas': 'Energy', 'Pharma & Healthcare': 'Health Care',
           'Power & Utilities': 'Utilities', 'Realty': 'Real Estate', 'Telecom': 'Communication Services',
           'Transport & Logistics': 'Industrials'}
VDICT_LABEL = {'priced_low': 'Priced low', 'terminal_bet': 'Terminal bet', 'demanding': 'Demanding',
               'burns_capital': 'Burns capital', 'credit_warn': 'Credit warning'}
LEVEL_LABEL = {'ath_high': 'all-time high', '250d_high': '250-day high', '100d_high': '100-day high', '50d_high': '50-day high',
               'ath_low': 'all-time low', '250d_low': '250-day low', '100d_low': '100-day low', '50d_low': '50-day low'}


sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
import common as _common
import share_classes


def macro_backdrop(feed):
    """The Macro insight Backdrop for Home (2026-09-25): one line per cross-asset face
    (Risk, Dollar, Oil/metals, Crypto) from web/data/macro_insights.json, plus the
    Risk-gauges verdict fields the regime chip must not contradict. Pure selection:
    no number is computed here. None when the feed is absent (Home then omits the card)."""
    if not isinstance(feed, dict) or not isinstance(feed.get('faces'), dict):
        return None
    faces = feed['faces']
    items = []
    for b in feed.get('backdrop') or []:
        if not isinstance(b, dict) or b.get('face') not in ('gauges', 'fx', 'commodities', 'crypto'):
            continue
        blk = faces.get(b['face']) or {}
        items.append({'face': b['face'], 'name': b.get('name') or b['face'], 'href': b.get('href') or f"#macro/{b['face']}",
                      'label': b.get('label'), 'tone': b.get('tone') or 'neutral', 'line': b.get('line') or '',
                      'as_of': b.get('as_of') or blk.get('as_of'), 'status': b.get('status') or blk.get('status') or 'ok'})
    g = faces.get('gauges') or {}
    v = g.get('verdict') or {}
    nt = v.get('nearest_trigger') or {}
    risk = {'label': v.get('label'), 'tone': v.get('tone') or 'neutral', 'count': v.get('count'),
            'flags_on': v.get('flags_on') or [],
            'nearest_trigger': {k: nt.get(k) for k in ('flag', 'value', 'trigger', 'distance')} if nt else None,
            'status': g.get('status') or 'failed', 'as_of': g.get('as_of')}
    return {'built_at_utc': feed.get('built_at_utc'), 'items': items, 'risk': risk}


def load(name, required=False):
    p = os.path.join(DATA, name)
    try:
        with open(p) as f:
            # columnar envelopes (common.write_json(columnar=True)) expand here,
            # so every consumer below sees the row-of-dicts shape it always saw
            return _common.expand_columnar(json.load(f))
    except Exception as e:  # noqa
        if required:
            raise
        print(f'build_home: {name} unavailable ({e.__class__.__name__}) — section left empty', file=sys.stderr)
        return None


def num(v):
    return v if isinstance(v, (int, float)) and v == v else None


def r1(v, d=1):
    v = num(v)
    return None if v is None else round(v, d)


def sfmt(v, d=1, suf='', signed=False):
    v = num(v)
    if v is None:
        return '—'
    s = f'{v:+.{d}f}' if signed else f'{v:.{d}f}'
    return s + suf


def first_sentences(text, n=2, cap=220):
    if not text:
        return ''
    parts = [p.strip() for p in str(text).replace('CAVEATS:', '.CAVEATS:').split('. ') if p.strip()]
    out = '. '.join(parts[:n])
    out = out.split('.CAVEATS')[0].strip()
    if len(out) > cap:
        out = out[:cap - 1].rsplit(' ', 1)[0] + '…'
    if out and not out.endswith('.') and not out.endswith('…'):
        out += '.'
    return out


def wavg(pairs):
    """cap-weighted mean of (value, weight) with positive weights, None if empty"""
    num_ = den = 0.0
    for v, w in pairs:
        v, w = num(v), num(w)
        if v is None or w is None or w <= 0:
            continue
        num_ += v * w
        den += w
    return num_ / den if den > 0 else None


def wret(rows, key):
    """Cap-weighted return over `rows`, THE WAY EVERY OTHER TAB COMPUTES IT.

    Two things here are not free choices; both were wrong in the heat matrix
    until 2026-09-04 and each moved cells by percentage points.

    1. The weight is FULL market cap at the START of the window, not today's
       free float. Today's cap already contains the return being weighted, so
       weighting by it overstates whatever went up — cap_begin = cap / (1 + r)
       inverts that exactly. This is engine_rotation._cap_weighted's rule and
       app.js's; the heat matrix used today's mcap_ff and so answered a
       different question from the Markets sector board beside it. Measured on
       US Communication Services: the float-vs-full basis alone was worth
       ~3.5pp, because SpaceX carries $2,032B of full cap against $494B of
       float on a +38% month.
    2. Rows arrive de-duplicated. Counting GOOG beside GOOGL moved that same
       cell another 2.8pp.

    The +2% floor on (1 + r) is engine_rotation's too: a name down more than
    98% would otherwise be handed a near-infinite begin-of-window weight.
    """
    n_ = d_ = 0.0
    for r in rows:
        v, c = num(r.get(key)), num(r.get('mcap'))
        if v is None or c is None or c <= 0:
            continue
        g = 1 + v / 100.0
        if g <= 0.02:
            continue
        begin = c / g
        n_ += v * begin
        d_ += begin
    # FOUR decimals, not two. home.js renders one, and a value stored at 2dp
    # rounds a second time on the way to the screen: Japan's 1W is -0.8542, which
    # keeps -0.85 at 2dp and then prints "-0.8" while the board, formatting the
    # raw number once, prints "-0.9". Storing more precision than is displayed
    # is what makes the two faces round to the same digit.
    return r1(n_ / d_, 4) if d_ > 0 else None


def med(rows, key):
    """Median of a column over rows — the ≈ Typical estimator."""
    vs = sorted(v for v in (num(r.get(key)) for r in rows) if v is not None)
    if not vs:
        return None
    h = len(vs) // 2
    return r1(vs[h] if len(vs) % 2 else (vs[h - 1] + vs[h]) / 2, 4)


def wbreadth(rows, flag):
    """Share of CAPITALISATION above the moving average, not share of names.

    The ⚖ Weighted default on every other board, and the two answers are
    nowhere near each other in a top-heavy market. Denominator is the cap that
    actually carries the flag, so a fresh listing with no 200-day yet is out of
    both sides rather than counted as a miss.
    """
    ok = [r for r in rows if r.get(flag) is not None and (num(r.get('mcap')) or 0) > 0]
    base = sum(r['mcap'] for r in ok)
    if not ok or base <= 0:
        return None
    return r1(100 * sum(r['mcap'] for r in ok if r[flag]) / base, 2)


def counts_history(as_of, counts):
    """Record this session's counts and return the previous SESSION's, for tile deltas.

    The diff block above cannot do this job. It rotates off the previous BUILD of
    home.json, and Home is rebuilt by five different scripts several times a day —
    on 2026-09-17 the "previous" build was 12 minutes old and the same session, so
    every count delta was zero by construction. A tile delta has to compare
    sessions, so the sessions are kept here, keyed by date, newest write wins
    within a session (the last build of a session is that session's figure).

    Returns (prev_counts, prev_as_of), both None until a second session exists.
    """
    hist = {}
    try:
        with open(HIST) as f:
            hist = json.load(f)
        if not isinstance(hist, dict):
            hist = {}
    except Exception:
        pass                     # first run, or a file we cannot read: start fresh
    prev_key = max([k for k in hist if k < as_of], default=None) if as_of else None
    prev = hist.get(prev_key) if prev_key else None
    if as_of:
        hist[as_of] = {k: v for k, v in counts.items() if isinstance(v, (int, float))}
        for k in sorted(hist)[:-HIST_KEEP]:
            del hist[k]
        try:
            os.makedirs(os.path.dirname(HIST), exist_ok=True)
            tmp = HIST + '.tmp'
            with open(tmp, 'w') as f:
                json.dump(hist, f, separators=(',', ':'), sort_keys=True)
            os.replace(tmp, HIST)
        except Exception as e:
            print(f"build_home: could not write {HIST}: {e}", file=sys.stderr)
    return prev, prev_key


def main():
    t0 = time.time()
    prev = None
    try:
        with open(OUT) as f:
            prev = json.load(f)   # the previous build, for the diff block
    except Exception:
        pass
    rot = load('rotation.json', required=True)
    macro = load('macro.json')
    cm = load('country_macro.json')
    wc = load('world_cap.json')
    # dups = second listings, out of every total; split = A+H class lines, IN
    # every total at their class cap (share_classes.py). Shortlists skip dups only.
    dups, split = share_classes.load_lines(warn=lambda m: print(f'build_home:{m}', file=sys.stderr))

    def cls(r):
        """The row as a TOTAL sees it: an A+H line's mcap / mcap_ff scaled to its class."""
        w = num((split.get(r.get('symbol')) or {}).get('w_cap'))
        if w is None:
            return r
        return dict(r, **{k: r[k] * w for k in ('mcap', 'mcap_ff') if num(r.get(k)) is not None})
    spark = load('spark.json')
    hl = load('highlow.json')
    gap = load('gap.json')
    picks = load('picks.json')
    val = load('valuation.json')
    fund = load('fundamentals.json')
    wl = load('watchlists.json')
    opt = load('options.json')
    opicks = load('options_picks.json')
    ostrat = load('options_strategies.json')
    oindia = load('options_india.json')
    paper = load('paper.json')
    ibd = load('ibd.json')
    swing = load('swing.json')
    chartpat = load('chartpat.json')
    candles = load('candles.json')
    volume = load('volume.json')
    ma = load('ma.json')
    status = load('run_status.json')

    # ---------- symbol -> market, name, liquidity (rotation is the widest tape) ----------
    rows_rot = rot['rows']
    mkt_of, name_of, liq_of, rot_of = {}, {}, {}, {}
    for r in rows_rot:
        s = r['symbol']
        mkt_of[s] = MKT_OF_ROT.get(r.get('region'), r.get('region'))
        name_of[s] = r.get('name')
        liq_of[s] = num(r.get('avg_val20'))
        rot_of[s] = r

    def market(sym):
        m = mkt_of.get(sym)
        if m:
            return m
        for suf, mk in SUFFIX_MKT.items():
            if sym.endswith(suf):
                return mk
        return 'US'

    def liquid(row):
        v = num(row.get('avg_val20'))
        if v is None:
            v = liq_of.get(row.get('symbol'))
        return v is None or v >= LIQ

    # ---------- world board ----------
    regions = rot.get('regions') or {}
    by_exch = (wc or {}).get('by_exchange') or {}
    cms = (cm or {}).get('markets') or {}
    series = (spark or {}).get('series') or {}
    dates = (spark or {}).get('dates') or []
    top_by_mkt = defaultdict(list)
    for r in rows_rot:
        # Dupes out here too: the US top-40 was carrying GOOG beside GOOGL and
        # the ADR lines of TSMC, SK hynix, ASML, Tencent and HSBC, so the
        # "United States" composite double-weighted Alphabet and imported four
        # foreign tapes into an American curve.
        if num(r.get('mcap_ff')) and r['symbol'] in series and r['symbol'] not in dups and not r.get('ls'):
            top_by_mkt[MKT_OF_ROT.get(r['region'], r['region'])].append(cls(r))
    # ---- the ONE market size on this platform ------------------------------
    # Covered capitalisation and company count, de-duplicated exactly the way
    # app.js dropDupes() does it: drop every line that is a second listing of a
    # company already counted, then sum. This is what ② Markets prints in its
    # Mkt Cap / # columns and what ① Macro divides by GDP, so Home now prints
    # the same number rather than a different one under the same label.
    #
    # It replaces world_cap's by_exchange total, which was the old source here
    # and answers a DIFFERENT question — everything quoted on that exchange
    # above $50M, index and liquidity filters off, 3,101 lines for India where
    # we carry 1,063. That figure is still built (below, as `exch_cap_usd`) but
    # only ever appears as the DENOMINATOR of a coverage percentage, never as
    # "the market's cap".
    cov_cap, cov_n = defaultdict(float), defaultdict(int)
    cov_rows = defaultdict(list)
    for r in rows_rot:
        if r['symbol'] in dups or r.get('ls'):   # + stopped lines (engine_rotation `ls`), as dropDupes
            continue
        r = cls(r)        # A+H lines at class cap, as app.js scaleSplit() counts them
        mid = MKT_OF_ROT.get(r.get('region'), r.get('region'))
        cov_n[mid] += 1
        cov_rows[mid].append(r)
        if num(r.get('mcap')):
            cov_cap[mid] += r['mcap']
    markets = []
    sessions = rot.get('sessions') or {}
    for mid, rreg, code, ccy in MARKETS:
        reg = regions.get(rreg) or {}
        comp = None
        top = sorted(top_by_mkt.get(mid, []), key=lambda r: -r['mcap_ff'])[:40]
        if top:
            n = len(dates)
            acc = [0.0] * n
            wsum = [0.0] * n
            for r in top:
                ser = series[r['symbol']]
                base = next((x for x in ser if num(x) and x > 0), None)
                if not base or len(ser) != n:
                    continue
                w = r['mcap_ff']
                for i, x in enumerate(ser):
                    if num(x) and x > 0:
                        acc[i] += w * (x / base)
                        wsum[i] += w
            comp = [round(100 * acc[i] / wsum[i], 2) if wsum[i] > 0 else None for i in range(n)]
        trend = None
        if comp:
            valid = [x for x in comp if x is not None]
            if len(valid) > 60:
                m50 = sum(valid[-50:]) / 50
                trend = 'up' if valid[-1] >= m50 else 'down'
        c = cms.get(mid) or {}
        # A 10Y fetch_country_macro flagged as a vendor bad print (a >=100bp
        # one-session step, e.g. TVC:TW10Y 1.92% -> 3.34% on 2026-09-24) is left
        # out of every y10 field — level and changes — so neither the world board
        # nor the Sovereign 10-year card (home.js counts non-null y10_1m_bp) reads
        # a vendor re-point as a +150bp month. y10_suspect carries the reason.
        y10_sus = c.get('c_10Y_suspect')
        y10c = {} if y10_sus else (c.get('c_10Y_chg') or {})
        ex = by_exch.get(mid) or {}
        mrows = cov_rows.get(mid) or []
        ecap, ccap = num(ex.get('cap_usd')), cov_cap.get(mid) or None
        # Same suppression rule as the Countries board's Coverage column: past
        # 110% the two sides are not measuring the same market (Hong Kong quotes
        # mainland companies whose primary listing is in Shanghai) and the cell
        # must say nothing rather than a confident, wrong "fully covered".
        cpct = (100.0 * ccap / ecap) if (ecap and ccap) else None
        markets.append({
            'id': mid, 'name': rreg, 'code': code, 'ccy': ccy,
            'cap_usd': ccap, 'n': cov_n.get(mid) or None,
            'exch_cap_usd': ecap, 'n_lines': ex.get('n'),
            'cov_pct': None if (cpct is None or cpct > 110) else r1(min(100.0, cpct), 0),
            # EVERY MARKET STATISTIC IS RECOMPUTED FROM THE ROWS, at full
            # precision, by the same functions the heat matrix uses — not read
            # out of rotation.json's `regions` precompute. Two reasons, and the
            # second is the one that bites:
            #
            #  * BASIS. `regions.breadth50` is an equal-weight HEADCOUNT while
            #    its own sibling `wt_breadth200` is cap-weighted, so the tile
            #    drew two different statistics under one bar — and the 50-day
            #    figure disagreed with the identical label on ② Markets and ①
            #    Macro (both ⚖ Weighted by default) by up to 33pp: Singapore
            #    read 30% of names against 63% of value. The leader/laggard tag
            #    and the "breadth is thinnest in…" sentence rank on it, so the
            #    wrong estimator also named the wrong market.
            #  * DOUBLE ROUNDING. The engine rounds to 2dp and Home rounded that
            #    again to 1, so Japan's 1W went -0.854 -> -0.85 -> -0.8 while the
            #    board, recomputing from rows, printed -0.9. A tenth of a point
            #    apart on two faces, from arithmetic alone. Rounding once, from
            #    the rows, cannot produce that.
            #
            # rotation.json's `regions` block is still written and still correct
            # (qa_checks C14-D holds it to this same recompute); nothing reads it.
            # d1 was the top-40 composite's last step until 2026-09-30, the one
            # figure on the tile NOT on the whole-market basis; rotation.json
            # now carries r_1d (each market's last complete session), so it is
            # the same cap-weighted number the heat map's 1D row prints.
            # `sess` = that session's date, and partial=True when it was still
            # trading at fetch time (d1 is then None rather than a part-day).
            'sess': sessions.get(rreg),
            'r': {'d1': wret(mrows, 'r_1d'), 'w1': wret(mrows, 'r_1w'), 'w2': wret(mrows, 'r_2w'), 'w3': wret(mrows, 'r_3w'),
                  'm1': wret(mrows, 'r_1m'), 'm2': wret(mrows, 'r_2m'),
                  'm3': wret(mrows, 'r_3m'), 'm6': wret(mrows, 'r_6m'),
                  'ytd': wret(mrows, 'ytd'), 'y1': wret(mrows, 'r_1y')},
            'eq': {'w1': med(mrows, 'r_1w'), 'm1': med(mrows, 'r_1m'), 'm3': med(mrows, 'r_3m')},
            'breadth50': wbreadth(mrows, 'above50'), 'breadth200': wbreadth(mrows, 'above200'),
            # Strict on both sides: a name that did not move is neither an
            # advancer nor a decliner, and adv + dec must not exceed `n`.
            'adv': sum(1 for r in mrows if (num(r.get('r_1m')) or 0) > 0),
            'dec': sum(1 for r in mrows if (num(r.get('r_1m')) or 0) < 0),
            'y10': None if y10_sus else r1(c.get('c_10Y'), 2), 'y10_1m_bp': r1(y10c.get('1M'), 0), 'y10_3m_bp': r1(y10c.get('3M'), 0),
            'y10_suspect': y10_sus,
            'slope_10_2': None if c.get('slope_10_2_suspect') else r1(c.get('slope_10_2'), 2), 'cpi': r1(c.get('cpi_yy')), 'policy': r1(c.get('policy'), 2),
            'gdp_yy': r1(c.get('gdp_yy')), 'unemp': r1(c.get('unemp')),
            'spark': comp, 'trend': trend,
        })
    # rank tags: leader / laggard on 1M cap-weighted return, breadth qualifiers
    ranked = sorted([m for m in markets if m['r']['m1'] is not None], key=lambda m: -m['r']['m1'])
    for i, m in enumerate(ranked):
        b = m['breadth50'] or 0
        if i < 4:
            m['tag'] = 'leader' if b >= 50 else 'narrow leader'
        elif i >= len(ranked) - 4:
            m['tag'] = 'laggard' if b < 50 else 'laggard, broad'
        else:
            m['tag'] = 'broad' if b >= 65 else ('weak breadth' if b < 40 else '')
        m['rank_m1'] = i + 1

    # ---------- sector x market heat (cap-weighted, GICS) ----------
    cells = defaultdict(list)
    for r in rows_rot:
        mid = MKT_OF_ROT.get(r.get('region'), r.get('region'))
        # `sector_raw` IS the GICS-11 axis, in every market including India —
        # it is the field the country board standardizes on (app.js liveSecs(…,
        # 'sector_raw')). This used to fold India's 17 NSE buckets onto GICS
        # through the local GICS_OF table below, a SECOND mapping that disagreed
        # with the platform's on 106 of 1,065 India rows: 19 names the rest of
        # the site files under Materials sat in Industrials here, 18 more under
        # Information Technology. One row cannot be in two sectors, so the axis
        # has to come from the tape rather than from a table kept in parallel.
        sec = r.get('sector_raw')
        if sec not in GICS:
            sec = None if sec else (lambda x: x if x in GICS else GICS_OF.get(x))(r.get('sector'))
        if not sec or num(r.get('mcap')) is None or r['symbol'] in dups:
            continue
        cells[(mid, sec)].append(cls(r))
    mk_order = [m['id'] for m in sorted(markets, key=lambda m: -(m['cap_usd'] or 0))]
    heat = {'sectors': GICS, 'markets': mk_order, 'h': {}, 'breadth50': [], 'n': [], 'leader': []}
    # Ten windows (2026-09-24, was 1W/1M/3M/YTD; 1D added 2026-09-30). Dict
    # order is the order the chips render in on Home. A window whose r_* field
    # an older rotation.json lacks paints every cell as '·'.
    for hz, key in (('1D', 'r_1d'), ('1W', 'r_1w'), ('2W', 'r_2w'), ('3W', 'r_3w'), ('1M', 'r_1m'), ('2M', 'r_2m'),
                    ('3M', 'r_3m'), ('6M', 'r_6m'), ('YTD', 'ytd'), ('1Y', 'r_1y')):
        grid = []
        for sec in GICS:
            row = []
            for mid in mk_order:
                rs = cells.get((mid, sec)) or []
                row.append(wret(rs, key) if len(rs) >= 3 else None)
            grid.append(row)
        heat['h'][hz] = grid
    for sec in GICS:
        brow, nrow, lrow = [], [], []
        for mid in mk_order:
            rs = cells.get((mid, sec)) or []
            # CAP-weighted, not a headcount. The Markets sector board and the
            # Macro sector grid both default to ⚖ Weighted, where Breadth 50d
            # is the share of the sector's CAPITALISATION above its 50-day —
            # and the two answers are nowhere near each other: US Consumer
            # Discretionary reads 34% of names against 70% of value, because
            # the megacaps are above and the long tail is below. Home showing
            # the headcount under the same label made the same sector look
            # broken on one tab and healthy on the next.
            ok = [r for r in rs if r.get('above50') is not None and num(r.get('mcap'))]
            base = sum(r['mcap'] for r in ok)
            brow.append(round(100 * sum(r['mcap'] for r in ok if r['above50']) / base)
                        if len(ok) >= 3 and base > 0 else None)
            nrow.append(len(rs))
            lead = max(rs, key=lambda r: (r.get('r_1m') or -1e9)) if rs else None
            lrow.append([lead['symbol'], r1(lead.get('r_1m'))] if lead else None)
        heat['breadth50'].append(brow)
        heat['n'].append(nrow)
        heat['leader'].append(lrow)

    # ---------- stocks: levels (true tests) ----------
    levels = []
    if hl:
        for r in hl['rows']:
            if not liquid(r):
                continue
            lt = str(r.get('level_type') or '')
            is_high = lt.endswith('high')
            true_test = (is_high and r.get('approach') == 'below') or ((not is_high) and r.get('approach') == 'above')
            if not true_test or num(r.get('strength')) is None:
                continue
            levels.append(r)
        levels.sort(key=lambda r: -r['strength'])
    n_true_tests = len(levels)
    lev_rows = []
    for r in levels[:10]:
        lt = str(r.get('level_type') or '')
        is_high = lt.endswith('high')
        lev_rows.append({
            'symbol': r['symbol'], 'name': r.get('name') or name_of.get(r['symbol']), 'market': market(r['symbol']),
            'level_type': lt, 'level_label': LEVEL_LABEL.get(lt, lt.replace('_', ' ')), 'dir': 'up' if is_high else 'down',
            'strength': r1(r.get('strength')), 'up10': r1(r.get('up10')), 'pool_rate': r1(r.get('pool_rate')),
            'close': r.get('close'), 'level_price': r.get('level_price'), 'dist_atr': r1(r.get('dist_atr')),
            'days_to_earnings': r.get('days_to_earnings'),
            'why': (f"True test of its {LEVEL_LABEL.get(lt, lt)} from {'below' if is_high else 'above'} "
                    f"({sfmt(r.get('dist_atr'))} ATR away): the model gives a {sfmt(r.get('strength'), 0, '%')} chance of a "
                    f"{'break-out' if is_high else 'break-DOWN'} within 10 sessions; similar past events finished higher "
                    f"{sfmt(r.get('up10'), 0, '%')} of the time" +
                    (' — earnings inside 10 sessions.' if num(r.get('days_to_earnings')) is not None and r['days_to_earnings'] <= 10 else '.')),
        })

    # ---------- stocks: gap reversals ----------
    gaps = {'as_of': (gap or {}).get('as_of'), 'session': (gap or {}).get('session'), 'tradeable': (gap or {}).get('tradeable'),
            'note': (gap or {}).get('session_note'), 'counts': (gap or {}).get('counts'), 'rows': []}
    if gap:
        for r in sorted([x for x in gap['rows'] if x.get('bucket') == 'reversal'], key=lambda x: (x.get('gap') or 0)):
            gaps['rows'].append({
                'symbol': r['symbol'], 'name': r.get('name'), 'market': 'US', 'gap': r1(r.get('gap')), 'gap_atr': r1(r.get('gap_atr')),
                'rs_6m': r.get('rs_6m'), 'above200': r.get('above200'), 'premarket_val': r.get('premarket_val'),
                'why': (f"Gapped {sfmt(r.get('gap'), 1, '%', True)} pre-open ({sfmt(r.get('gap_atr'))} ATR) inside an intact trend "
                        f"(6m RS {sfmt(r.get('rs_6m'), 0)}, {'above' if r.get('above200') else 'below'} the 200-DMA) — the one gap band with a "
                        f"measured edge: +1.14pp of 10-session alpha vs SPY, n=8,642, ±0.44."),
            })

    # ---------- stocks: momentum sleeve (Daily Picks) ----------
    mom_rows, picks_open = [], 0
    if picks:
        pdates = sorted({r.get('pick_date') for r in picks['rows'] if r.get('pick_date')})
        recent = set(pdates[-2:])
        latest = pdates[-1] if pdates else None
        for r in picks['rows']:
            if r.get('verdict') in ('too_early', 'working') and (r.get('sessions_since') or 0) <= 10:
                picks_open += 1
            if r.get('pick_date') not in recent:
                continue
            mom_rows.append({
                'symbol': r['symbol'], 'name': r.get('name'), 'market': 'India' if r.get('market') == 'IN' else 'US',
                'pick_date': r.get('pick_date'), 'is_new': r.get('pick_date') == latest,
                'track': r.get('track'), 'track_label': r.get('track_label'), 'setup': r.get('setup'),
                'up10': r1(r.get('up10')), 'stop_pct': r1(r.get('stop_1_5_atr_pct')), 'atr_pct': r1(r.get('atr_pct_at_pick') or r.get('atr_pct')),
                'rs_1m': r.get('rs_1m'), 'rs_3m': r.get('rs_3m'), 'rs_6m': r.get('rs_6m'), 'off_52w': r1(r.get('off_52w_hi')),
                'sessions_since': r.get('sessions_since'), 'ret_now': r1(r.get('ret_now')), 'alpha_now': r1(r.get('alpha_now')),
                'verdict': r.get('verdict'), 'days_to_earnings': r.get('days_to_earnings'),
                'why': first_sentences(r.get('rationale'), 2, 230),
            })
        mom_rows.sort(key=lambda r: (r['pick_date'], -(r['up10'] or 0)), reverse=True)
    picks_latest = mom_rows[0]['pick_date'] if mom_rows else None

    # ---------- stocks: value sleeve ----------
    vrows = (val or {}).get('rows') or {}
    frows = (fund or {}).get('rows') or {}
    lists = (wl or {}).get('lists') or {}
    buy_ready = lists.get('Value_Core_BuyReady') or []
    crash = lists.get('Value_Watch_CrashList') or []

    def value_row(sym, v):
        f = frows.get(sym) or {}
        rr = rot_of.get(sym) or {}
        h = num(v.get('hurdle'))
        sp = num(v.get('roic_spread'))
        vd = v.get('vdict')
        why = []
        if sp is not None:
            why.append(f"ROIC−WACC {sp:+.0f}pp ({'earns its cost of capital' if sp > 0 else 'below its cost of capital'})")
        if h is not None:
            why.append(f"hurdle {h:+.0f}pp ({'the price already accepts a slowdown' if h < 0 else 'the price needs growth to accelerate'})")
        if num(f.get('fcf_yield')) is not None:
            why.append(f"FCF yield {f['fcf_yield']:.1f}%")
        off = num(rr.get('from_52w_high'))
        if off is not None:
            why.append('at its 52-week high' if off > -1 else f"{off:.0f}% off its 52-week high")
        return {
            'symbol': sym, 'name': name_of.get(sym) or f.get('name'), 'market': v.get('market') or market(sym),
            'vdict': vd, 'vdict_label': VDICT_LABEL.get(vd, vd or '—'), 'hurdle': r1(h, 0), 'roic_spread': r1(sp, 0),
            'req_cagr': r1(v.get('req_cagr'), 0), 'implied_x': r1(v.get('implied_x')), 'lowconf': bool(v.get('lowconf')),
            'fcf_yield': r1(f.get('fcf_yield')), 'fwd_pe': r1(f.get('fwd_pe')), 'rev_g': r1(f.get('rev_g')),
            'from_52w_high': r1(rr.get('from_52w_high')), 'r_1m': r1(rr.get('r_1m')), 'r_3m': r1(rr.get('r_3m')),
            'above200': rr.get('above200'), 'mom_score': r1(rr.get('mom_score'), 0), 'sector': rr.get('sector') or v.get('sector'),
            'why': ' · '.join(why) + '.',
        }

    def vrank(x):
        return (0 if x['vdict'] == 'priced_low' else 1, x['hurdle'] if x['hurdle'] is not None else 999)

    value_ready = sorted([value_row(s, vrows[s]) for s in buy_ready if s in vrows], key=vrank)
    cands = []
    for s, v in vrows.items():
        # A second listing is a real security and belongs in a screen, but not
        # in a SHORTLIST: without this the per-market cap of three could be
        # spent twice on one company, and the "183 value candidates" headline
        # counted share classes rather than businesses.
        if s in dups:
            continue
        if v.get('vdict') != 'priced_low' or v.get('lowconf'):
            continue
        if (num(v.get('roic_spread')) or -1) < 5 or (num(v.get('hurdle')) or 1) > -5:
            continue
        if (liq_of.get(s) or 0) < LIQ:
            continue
        cands.append(value_row(s, v))
    cands.sort(key=lambda x: x['hurdle'])
    n_value_cands = len(cands)
    value_global, per_mkt = [], defaultdict(int)
    for c in cands:
        if per_mkt[c['market']] >= 3:
            continue
        per_mkt[c['market']] += 1
        value_global.append(c)
        if len(value_global) >= 12:
            break
    crash_watch = []
    for s in crash:
        rr = rot_of.get(s)
        if not rr:
            continue
        v = vrows.get(s) or {}
        crash_watch.append({
            'symbol': s, 'name': rr.get('name'), 'market': 'US', 'r_1m': r1(rr.get('r_1m')), 'r_3m': r1(rr.get('r_3m')),
            'from_52w_high': r1(rr.get('from_52w_high')), 'above200': rr.get('above200'),
            'hurdle': r1(v.get('hurdle'), 0), 'roic_spread': r1(v.get('roic_spread'), 0), 'vdict': v.get('vdict'),
            'vdict_label': VDICT_LABEL.get(v.get('vdict'), '—'),
        })
    crash_watch.sort(key=lambda x: (x['r_1m'] if x['r_1m'] is not None else 0))

    # ---------- options ----------
    opt_rows = (opt or {}).get('rows') or []
    liquid_chains = [r for r in opt_rows if r.get('strategy') != 'avoid_illiquid' and num(r.get('iv30')) is not None]
    sellp = sorted([r for r in liquid_chains if r.get('strategy') == 'sell_premium'], key=lambda r: -(r.get('vrp') or 0))
    longp = sorted([r for r in liquid_chains if r.get('strategy') == 'long_premium'], key=lambda r: -(r.get('straddle_edge') or 0))

    def vol_row(r, kind):
        earn = r.get('days_to_earnings')
        if kind == 'sell':
            why = (f"VRP {sfmt(r.get('vrp'), 1, '', True)}: IV30 {sfmt(r.get('iv30'), 0, '%')} vs 20-day realised {sfmt(r.get('rv20'), 0, '%')}, "
                   f"realised at its {sfmt(r.get('rv_pctile'), 0)}th percentile — the audited sell-premium cell (VRP>8 & RV%ile>60, PROVISIONAL)")
        else:
            why = (f"Straddle edge {sfmt(r.get('straddle_edge'), 2)}: the name has moved {sfmt(r.get('emp_move'), 1, '%')} on average vs "
                   f"{sfmt(r.get('exp_move'), 1, '%')} priced — options historically underpriced its moves; VRP {sfmt(r.get('vrp'), 1, '', True)}")
        if num(earn) is not None and r.get('earnings_inside'):
            why += f'; ⚠ earnings in {int(earn)}d inside the near expiry'
        return {'symbol': r['symbol'], 'name': r.get('name'), 'market': market(r['symbol']), 'vrp': r1(r.get('vrp')),
                'iv30': r1(r.get('iv30')), 'rv20': r1(r.get('rv20')), 'rv_pctile': r1(r.get('rv_pctile'), 0), 'iv_rank': r1(r.get('iv_rank'), 0),
                'straddle_edge': r1(r.get('straddle_edge'), 2), 'emp_move': r1(r.get('emp_move')), 'exp_move': r1(r.get('exp_move')),
                'days_to_earnings': earn, 'earnings_inside': r.get('earnings_inside'), 'strategy': r.get('strategy'), 'why': why + '.'}

    us_picks = {'as_of': None, 'rows': [], 'scoreboard': (opicks or {}).get('scoreboard')}
    if opicks and opicks.get('rows'):
        latest = max(r.get('as_of') or '' for r in opicks['rows'])
        us_picks['as_of'] = latest
        for r in opicks['rows']:
            if r.get('as_of') != latest:
                continue
            legs = ' / '.join(f"{l['side']} {l['strike']:g}{l['right']}" for l in (r.get('legs') or []))
            us_picks['rows'].append({
                'symbol': r['symbol'], 'name': r.get('name'), 'market': 'US', 'strategy': r.get('strategy'), 'direction': r.get('direction'),
                'vol_regime': r.get('vol_regime'), 'legs': legs, 'exp_date': r.get('exp_date'), 'days_to_exp': r.get('days_to_exp'),
                'net': r.get('net'), 'debit_credit': r.get('debit_credit'), 'max_profit': r.get('max_profit'), 'max_loss': r.get('max_loss'),
                'rr': r.get('rr'), 'vrp': r1(r.get('vrp')), 'iv_rank': r1(r.get('iv_rank'), 0), 'days_to_earnings': r.get('days_to_earnings'),
                'verdict': r.get('verdict'), 'pnl_pct_of_risk': r1(r.get('pnl_pct_of_risk')), 'n_caveats': len(r.get('caveats') or []),
                'why': first_sentences(r.get('thesis'), 3, 260), 'caveats': r.get('caveats') or [],
            })
    board = []
    if ostrat:
        for r in sorted([x for x in ostrat['rows'] if x.get('top_pick') and x.get('tradeable') and num(x.get('edge_pp')) is not None],
                        key=lambda x: -x['edge_pp']):
            if r['edge_pp'] < 1.0:
                continue
            board.append({
                'symbol': r['symbol'], 'name': r.get('name'), 'market': 'US', 'structure': r.get('structure'), 'direction': r.get('direction'),
                'dte': r.get('dte'), 'expiry': r.get('expiry'), 'edge_pp': r1(r.get('edge_pp')), 'p_emp': r1(r.get('p_emp'), 0), 'p_model': r1(r.get('p_model'), 0),
                'ev_lot': r1(r.get('ev_lot'), 0), 'ev_on_risk': r1((r.get('ev_on_risk') or 0) * 100, 1) if num(r.get('ev_on_risk')) is not None else None,
                'max_loss': r1(r.get('max_loss'), 0), 'net_cost': r1(r.get('net_cost'), 0), 'credit': r.get('credit'),
                'theta_sign': r.get('theta_sign'), 'vega_sign': r.get('vega_sign'), 'iv_ref': r1(r.get('iv_ref'), 0),
                'why': (f"Finished profitable {sfmt(r.get('p_emp'), 0, '%')} of the time on the name's own realised returns vs "
                        f"{sfmt(r.get('p_model'), 0, '%')} implied by its IV — a {sfmt(r.get('edge_pp'), 1, 'pp', True)} edge over {r.get('dte')} days; "
                        f"average outcome {'+' if (r.get('ev_lot') or 0) >= 0 else '−'}${abs(r.get('ev_lot') or 0):,.0f}/lot against a max loss of ${abs(r.get('max_loss') or 0):,.0f}."),
            })
            if len(board) >= 8:
                break
    india = {'as_of': (oindia or {}).get('as_of'), 'index': [], 'long_premium': [], 'rich': []}
    if oindia:
        irows = oindia['rows']
        for r in irows:
            if r.get('sector') == 'Index Options':
                india['index'].append({'symbol': r['symbol'], 'name': r.get('name'), 'iv30': r1(r.get('iv30')), 'rv20': r1(r.get('rv20')),
                                       'vrp': r1(r.get('vrp')), 'straddle_edge': r1(r.get('straddle_edge'), 2), 'exp_move': r1(r.get('exp_move')),
                                       'emp_move': r1(r.get('emp_move')), 'term_slope': r1(r.get('term_slope'), 2), 'near_dte': r.get('near_dte')})
        lp = [r for r in irows if r.get('strategy') == 'long_premium' and num(r.get('straddle_edge')) is not None]
        for r in sorted(lp, key=lambda r: -r['straddle_edge'])[:6]:
            india['long_premium'].append(vol_row(r, 'long'))
        rich = [r for r in irows if r.get('strategy') not in ('avoid_illiquid',) and r.get('sector') != 'Index Options' and num(r.get('vrp')) is not None]
        for r in sorted(rich, key=lambda r: -r['vrp'])[:5]:
            x = vol_row(r, 'sell')
            x['why'] = (f"VRP {sfmt(r.get('vrp'), 1, '', True)} (IV30 {sfmt(r.get('iv30'), 0, '%')} vs realised {sfmt(r.get('rv20'), 0, '%')}) — rich vol, "
                        f"DESCRIPTIVE: India has no audited premium-selling cell yet.")
            india['rich'].append(x)

    # ---------- counts (liquidity-gated, like the Home chips) ----------
    def liq_rows(env):
        if not env:
            return []
        meta = env.get('meta') if isinstance(env.get('meta'), dict) else None
        out = []
        for r in env['rows']:
            if meta and r.get('symbol') in meta and 'avg_val20' not in r:
                r = dict(meta[r['symbol']], **r)
            if liquid(r):
                out.append(r)
        return out
    counts = {
        'levels_true_tests': n_true_tests, 'levels_all': len([r for r in (hl or {'rows': []})['rows'] if liquid(r)]),
        'swing': len([r for r in liq_rows(swing) if r.get('setup') and r.get('setup') != 'none']),
        'structures': len(liq_rows(chartpat)), 'candles': len(liq_rows(candles)),
        'climaxes_5d': len([r for r in liq_rows(volume) if (r.get('days_ago') if r.get('days_ago') is not None else 99) <= 5]),
        'ma_tests': len({r['symbol'] for r in liq_rows(ma) if r.get('side') is not None}) if ma else None,
        'ma_new': (ma or {}).get('new_count'), 'ma_expired': (ma or {}).get('expired_count'),
        'chains': len(liquid_chains), 'sell_premium': len(sellp), 'long_premium': len(longp),
        'pre_earnings_iv': len([r for r in liquid_chains if r.get('strategy') == 'pre_earnings_iv']),
        'picks_open': picks_open, 'picks_total': (picks or {}).get('n_picks'), 'value_candidates': n_value_cands,
        # Picks named on the latest pick date — the number Home's third tile shows.
        # Counted here for the same reason as markets_up_1m: a tile with no stored
        # value has nothing for the session history to compare against.
        'picks_called': len([r for r in mom_rows if r['is_new']]),
        'value_ready': len(value_ready), 'gap_reversal': len(gaps['rows']), 'gap_all': len((gap or {}).get('rows') or []),
        'options_picks_open': len(us_picks['rows']), 'board_edges': len(board), 'india_chains': len((oindia or {}).get('rows') or []),
        # The covered, de-duplicated tape — the same 10,722 the world board below
        # sums to and the same figure ① Macro's "All twenty markets" row prints.
        # It used to be fundamentals.json's row count (10,601), a NARROWER
        # universe, so Home's header contradicted Home's own table by 121 names.
        'symbols': sum(cov_n.values()) or len(rows_rot), 'markets': len(MARKETS),
        'models': ((load('mrm_models.json') or {}).get('summary') or {}).get('models'),
        # Home's first tile reads "N/22 markets up". It used to be counted in the
        # BROWSER off the markets rows, which is fine for today's number but leaves
        # nothing to compare against: the tile is the one KPI with no stored value.
        # Counting it here puts it in the session history with the other five.
        'markets_up_1m': len([m for m in markets if (m['r'].get('m1') or 0) > 0]),
    }

    # ---------- gauges (a dozen macro instruments, 30-point sparks) ----------
    gauges = []
    if macro:
        # NSEI -> NIFTY (2026-09-25): engine_macro dropped the ^NSEI country row, a
        # duplicate of the India Index block's NSE:NIFTY row. GOLD/CL/BTC now carry
        # the last SETTLED session (same bars as the Commodities/Crypto faces).
        want = ['SPY', 'QQQ', 'IWM', 'VIX', 'US10Y', 'US02Y', 'HYG/LQD', 'DXY', 'GOLD', 'CL', 'BTC', 'NIFTY', 'N225', 'KS11', 'HSI', 'TWII']
        by = {r['symbol']: r for r in macro['rows']}
        for s in want:
            r = by.get(s)
            if not r:
                continue
            sp = r.get('spark') or []
            gauges.append({'symbol': s, 'label': r.get('label'), 'cls': r.get('cls'), 'unit': r.get('unit'), 'last': r.get('last'),
                           'chg1d': r1(r.get('chg1d')), 'chg5d': r1(r.get('chg5d')), 'chg1m': r1(r.get('chg1m')), 'ytd': r1(r.get('ytd')),
                           'z90': r1(r.get('z90'), 2), 'trend': r.get('trend'), 'rng52w': r1(r.get('rng52w'), 0), 'spark': sp[-40:],
                           # own last close date + behind-its-exchange flag (engine_macro 2026-09-25)
                           'asof': r.get('asof'), 'stale': bool(r.get('stale'))})

    # ---------- sources / freshness ----------
    def asof(env):
        v = (env or {}).get('as_of')
        return v[:10] if isinstance(v, str) else None
    sources = {'rotation': asof(rot), 'macro': asof(macro), 'country_macro': asof(cm), 'spark': asof(spark), 'highlow': asof(hl),
               'gap': asof(gap), 'picks': asof(picks), 'valuation': asof(val), 'fundamentals': asof(fund), 'options': asof(opt),
               'options_picks': asof(opicks), 'options_strategies': asof(ostrat), 'options_india': asof(oindia), 'paper': asof(paper),
               'ibd': asof(ibd), 'swing': asof(swing), 'chartpat': asof(chartpat), 'candles': asof(candles), 'volume': asof(volume), 'ma': asof(ma),
               # The DENOMINATORS Home divides by, which were absent from this
               # block: the freshness chip could go green over a stale world-cap
               # or GDP figure, and the cross-listing flags decide every cap and
               # count on the page. A denominator nobody ages is a denominator
               # that can quietly be months old.
               'world_cap': asof(wc), 'dup_lines': asof({'as_of': (load('dup_lines.json') or {}).get('as_of')})}
    latest = max([d for d in sources.values() if d] + [((status or {}).get('latest') or '')])

    # ---------- diff vs the previous build ----------
    def sset(rows, k='symbol'):
        return sorted({r[k] for r in rows if r.get(k)})
    cur_sets = {'levels': sset(lev_rows), 'sell_premium': sset([{'symbol': r['symbol']} for r in sellp]),
                'long_premium': sset([{'symbol': r['symbol']} for r in longp]), 'value_global': sset(value_global),
                'gap_reversal': sset(gaps['rows']), 'board': sset(board), 'regime': (macro or {}).get('regime', {}).get('label')}
    diff = None
    if prev and prev.get('sets'):
        ps = prev['sets']
        def delta(k):
            a, b = set(ps.get(k) or []), set(cur_sets.get(k) or [])
            return {'in': sorted(b - a), 'out': sorted(a - b)}
        diff = {'prev_as_of': prev.get('as_of'), 'prev_built': prev.get('built_at'),
                'regime': {'prev': ps.get('regime'), 'now': cur_sets['regime'], 'changed': ps.get('regime') != cur_sets['regime']},
                'levels': delta('levels'), 'sell_premium': delta('sell_premium'), 'long_premium': delta('long_premium'),
                'value_global': delta('value_global'), 'gap_reversal': delta('gap_reversal'), 'board': delta('board'),
                'new_picks': [r['symbol'] for r in mom_rows if r['is_new']]}

    counts_prev, counts_prev_as_of = counts_history(latest, counts)

    out = {
        'as_of': latest, 'built_at': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'), 'sources': sources,
        'regime': (macro or {}).get('regime'), 'gauges': gauges, 'markets': markets, 'heat': heat,
        'backdrop': macro_backdrop(load('macro_insights.json')),
        'stocks': {'levels': lev_rows, 'gaps': gaps, 'momentum': mom_rows, 'picks_latest': picks_latest,
                   'value_ready': value_ready[:12], 'value_global': value_global, 'crash_watch': crash_watch[:8]},
        'options': {'us_picks': us_picks, 'board': board, 'sell_premium': [vol_row(r, 'sell') for r in sellp[:8]],
                    'long_premium': [vol_row(r, 'long') for r in longp[:6]], 'india': india,
                    'audit': {'baseline_vol_pnl': (load('options_audit.json') or {}).get('baseline_vol_pnl'),
                              'n_symbol_days': (load('options_audit.json') or {}).get('n_symbol_days')}},
        'track': {'picks': (picks or {}).get('scoreboard'), 'options_picks': (opicks or {}).get('scoreboard'),
                  'paper': (paper or {}).get('scoreboard'), 'ibd': ((ibd or {}).get('scoreboard') or {}).get('bases')},
        'counts': counts, 'counts_prev': counts_prev, 'counts_prev_as_of': counts_prev_as_of,
        'sets': cur_sets, 'diff': diff,
        'method': 'Home feed: every row is selected by its own family\'s validated statistic and labelled with that family\'s evidence; '
                  'no cross-family score exists because the platform measured one and it resolved worse (49.1% vs 54.0% up10). '
                  'Liquidity gate $50M/day. Market composites are free-float cap-weighted over the 40 largest names, local currency, '
                  'rebased to 100 at the start of the 126-session window. Market cap and company count are the COVERED tape, '
                  'de-duplicated for cross-listings and dual share classes (A+H companies split by share class: H-shares in Hong Kong, '
                  'A-shares in China) exactly as the Markets and Macro tabs sum them, so '
                  'the same country reads the same size on every face; coverage is that against everything quoted on the '
                  'market\u2019s own exchanges above $50M.',
    }
    tmp = OUT + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(out, f, separators=(',', ':'), allow_nan=False)
    os.replace(tmp, OUT)
    print(f"build_home: wrote {OUT} ({os.path.getsize(OUT)/1024:.0f}KB) as_of {latest} in {time.time()-t0:.1f}s — "
          f"levels {len(lev_rows)}/{n_true_tests} · picks {len(mom_rows)} · value {len(value_ready)}+{len(value_global)} · "
          f"options {len(us_picks['rows'])}+{len(board)}+{len(sellp[:8])}+{len(longp)} · india {len(india['long_premium'])} · "
          f"markets {sum(1 for m in markets if m['spark'])}/{len(MARKETS)} sparks")


if __name__ == '__main__':
    main()
    # The Home country lens (web/data/country_lens.json, fetched on the first
    # country click) rides every Home rebuild. Pure read, ~1s; never fatal.
    try:
        import build_country_lens
        build_country_lens.build()
    except Exception as e:
        print(f"WARN: build_country_lens failed: {type(e).__name__}: {e}")
