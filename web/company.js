/* company.js — the COMPANY VIEW (2026-09-25). Click any ticker or company name on any
   cockpit table and a detailed page opens over the tab: identity, the returns strip,
   a verdict read against a rule-based peer set, the peer table on every Markets face
   (Performance · Fundamentals · Capital · Bonds · Models) with peer medians and the
   company's rank, and the credit block from the Bonds & Credit pack.
   2026-11-28 revamp: the full header shows on Overview only (a slim sticky band elsewhere,
   ▾ to expand); the peer table is ONE matrix — a Summary face (company_compare.js, the old
   Charts head-to-head) beside the Markets faces, one set of row options for all of them.

   Contract: COMPANY_VIEW_SPEC.md. Classic script loaded AFTER app.js: it calls app.js's
   top-level functions and reads its globals by name (same global lexical scope), and
   never re-implements a Markets number — rows come from the Markets envelope with the
   same merge* passes Markets runs, cells from the Markets column arrays through the
   same render / cellClass / heat logic renderTable applies. app.js is not edited.

   Global names: CV (state), cv* functions, CV_* constants. Charts come from CVC
   (company_charts.js), always behind a typeof guard. */
'use strict';

/* ═════════════════════════════ 1. STATE + ROUTING ═════════════════════════════ */

const CV = {
  open: false,          // layer showing
  sym: null,            // resolved cockpit symbol on screen (null = finder only)
  want: null,           // candidate symbols still to resolve (click on a display ticker)
  face: 'sum',          // sum (Summary: every face's key columns + the scores) | perf | fund | cap | bonds | val
  hdOpen: false,        // the full header on tabs other than Overview (▾ on the band; localStorage company-head-open)
  sec: 'overview',      // overview | peers | bonds — the sub-tab on screen (kept across companies)
  cut: null,            // requested peer cut (null = the default, Industry)
  sizeOnly: true,       // "Similar size only" toggle
  lens: null,           // ◇ Models lens for the peer table (null = the subject's own routed lens)
  sort: { key: 'mcap', dir: 'desc' },
  sc: {},               // face -> {x, y} scatter axes chosen in the selects
  el: null,             // #company-view
  token: 0,             // render generation — async work from an older open is dropped
  peers: null,          // {S, rows, cut, size, note, counts, auto, added}
  cbP: null, cb: undefined,          // company_bonds.json (promise, payload)
  hist: {}, us10yP: null, us10y: undefined,
  findMode: 'go',       // typeahead: 'go' (open company) | 'add' (add a peer)
  sug: [], sugI: -1,
  from: null,           // a stopped line the page was redirected from (EQR → VMRK), for the banner
  keep: null,           // a stopped line the reader chose to see as itself (&old=1): no redirect
};
/* 2026-11-28 revamp: 'sum' (Summary) is the Charts tab's old head-to-head table, now the Peers matrix's default face —
   the key columns of every face plus the scores; the other faces keep Markets column parity */
const CV_FACES = [['sum', 'Summary'], ['perf', 'Performance'], ['fund', 'Fundamentals'], ['cap', 'Capital'], ['bonds', 'Bonds'], ['val', 'Models']];
const CV_FACE_TIP = { sum: 'Summary: the key columns of every face side by side — returns and momentum, business and price, capital, credit — each value shaded by where it sits among these peers, the scores (share of peers beaten) last. The other chips show the Markets face’s own columns.' };
const CV_LS_HD = 'company-head-open';
/* 2026-10-28: 'riv' (Competitors) is the named-rival set and the default; 'comp' keeps its id (old links
   still work) but is labelled for what it is — co-movers nudged toward the sector, not rivals */
const CV_CUTS = [['riv', 'Competitors'], ['comp', 'Sector co-movers'], ['co', 'Trades with'], ['ind', 'Industry'], ['indm', 'Industry · same market'], ['secm', 'Sector · same market'], ['route', 'Business model'], ['size', 'Size class']];
const CV_LS_LAST = 'company-last';
const CV_LS_PEERS = 'company-peers:';
const CV_FACE_IDS = new Set(CV_FACES.map(f => f[0]));
const CV_CUT_IDS = new Set(CV_CUTS.map(c => c[0]));
const CV_SECS = [['overview', 'Overview'], ['dossier', '360°'], ['case', 'Case'], ['financials', 'Financials'], ['moves', 'Moves'], ['charts', 'Charts'], ['peers', 'Peers'], ['landscape', 'Landscape'], ['product', 'Product'], ['compute', 'AI compute'], ['ai', 'AI models'], ['market', 'All companies']];
const CV_SEC_IDS = new Set(CV_SECS.map(x => x[0]));
/* 2026-11-28 revamp: Earnings merged into Financials. Old links (#…&sec=earnings, data-cvsec="earnings") land on
   Financials with CV.fsub = 'earnings' — company_fin.js reads CV.fsub to open its earnings view, then clears it.
   2026-11-28 PM: Backlog too (owner: "possible to merge Backlog in Financials too?") — #…&sec=backlog, data-cvsec="backlog"
   and a direct CV.sec = 'backlog' (cvNormSec) land on Financials ▸ Backlog with CV.fsub = 'backlog'.
   2026-11-28 night: Bonds too (owner: "Move Bonds to Financials section") — #…&sec=bonds and data-cvsec="bonds" (the
   Overview Credit card's link) land on Financials ▸ Bonds & debt with CV.fsub = 'bonds'. */
const CV_SEC_ALIAS = { earnings: ['financials', 'earnings'], backlog: ['financials', 'backlog'], bonds: ['financials', 'bonds'] };
/* a section set straight on CV.sec (a board row, home.js h2OpenCompany: CV.sec = 'backlog' | 'earnings') → its tab + view */
function cvNormSec() {
  const a = CV_SEC_ALIAS[CV.sec];
  if (a) { CV.sec = a[0]; CV.fsub = a[1]; }
}

function cvLsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
function cvLsSet(k, v) {
  try { if (v === null || v === undefined) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) { /* private mode */ }
}
/* one guarded call: a column renderer written for the Markets table must never take the
   whole view down because a row here lacks a field it expected */
function cvSafe(fn, dflt) { try { const v = fn(); return v === undefined ? dflt : v; } catch (e) { return dflt; } }
const cvFin = v => typeof v === 'number' && isFinite(v);

/* ---- the hash: #company=<SYM>[&face=…][&peers=…] ---- */
function cvHashSym(h) {
  const m = /^#company=([^&?]+)/.exec(h || '');
  if (!m) return null;
  try { return decodeURIComponent(m[1]); } catch (e) { return m[1]; }
}
function cvHashOpts(h) {
  const o = {};
  const q = String(h || '').replace(/^#company=[^&?]*/, '');
  for (const part of q.split(/[&?]/)) {
    const i = part.indexOf('=');
    if (i < 1) continue;
    const k = part.slice(0, i), v = decodeURIComponent(part.slice(i + 1));
    if (k === 'face' && CV_FACE_IDS.has(v)) o.face = v;
    if (k === 'peers' && CV_CUT_IDS.has(v)) o.cut = v;
    if (k === 'sec' && CV_SEC_IDS.has(v)) o.sec = v;
    else if (k === 'sec' && CV_SEC_ALIAS[v]) { o.sec = CV_SEC_ALIAS[v][0]; o.fsub = CV_SEC_ALIAS[v][1]; }
    if (k === 'old' && v === '1') o.old = true;
    if (k === 'board' && /^[a-z0-9_-]{1,24}$/.test(v)) o.board = v;
  }
  return o;
}
function cvHashFor(sym) {
  cvNormSec();
  return '#company=' + encodeURIComponent(sym)
    + (CV.sec && CV.sec !== 'overview' ? '&sec=' + CV.sec : '')
    + (CV.sec === 'market' && CV.board ? '&board=' + CV.board : '')
    + (CV.face && CV.face !== 'sum' ? '&face=' + CV.face : '')
    + (CV.cut ? '&peers=' + CV.cut : '')
    + (CV.keep && CV.keep === sym ? '&old=1' : '');
}
/* history depth of the current company entry: 0 = the entry the page booted on (Back
   must not leave the site), n > 0 = n pushes deep (Back pops one). Carried on
   history.state so browser Back/Forward keep it honest. */
function cvDepth() {
  const s = history.state;
  return (s && typeof s.cv === 'number') ? s.cv : 1;
}
function cvSyncHash() {                    // face / cut changed: same entry, new hash
  if (!CV.open || !CV.sym) return;
  const h = cvHashFor(CV.sym);
  if (location.hash !== h) { try { history.replaceState(history.state, '', h); } catch (e) { /* file:// */ } }
}

/* ---- the layer ---- */
function cvLayer() {
  if (CV.el) return CV.el;
  const el = document.createElement('div');
  el.id = 'company-view';
  el.className = 'cv-layer';
  el.hidden = true;
  el.setAttribute('role', 'region');
  el.setAttribute('aria-label', 'Competitor Analysis');
  document.body.appendChild(el);
  CV.el = el;
  el.addEventListener('click', cvOnLayerClick);
  el.addEventListener('input', cvOnLayerInput);
  el.addEventListener('keydown', cvOnLayerKey);
  el.addEventListener('change', cvOnLayerChange);
  el.addEventListener('focusin', e => { if (e.target.matches && e.target.matches('.cv-find input')) cvSuggest(e.target.value); });
  el.addEventListener('pointerover', cvOnLayerHover);
  return el;
}
/* 2026-10-27 (load time): resting on a peer row or a company link for 150 ms starts that company's files —
   bucket, extras and its predicted peers' buckets — so the click opens on data already in hand. A pointer
   passing over the table fetches nothing. */
function cvOnLayerHover(e) {
  if (!CV_PK.ok || !e.target || !e.target.closest) return;
  const a = e.target.closest('[data-cvgo], table.cv-table tbody tr[data-sym]');
  const sym = a && (a.dataset.cvgo || a.dataset.sym);
  if (sym && sym === CV._hovS) return;
  clearTimeout(CV._hovT);
  CV._hovS = sym || null;
  if (sym && sym !== CV.sym) CV._hovT = setTimeout(() => cvSafe(() => cvPrefetchSym(sym)), 150);
}
function cvPrefetchSym(sym) {
  const r = CV_PK.by && CV_PK.by.get(sym);
  if (!r || !r._pk || r._pk.b === undefined || r._pk.b === null) return;
  cvLoadExtra(r._pk.b);
  cvLoadBucket(r._pk.b);
  for (const b of (r._pk.hint || [])) cvLoadBucket(b);
}
/* the layer starts under the header (which wraps, so its height is measured, not assumed).
   The page under the layer must not be scrolled: a Markets page scrolled past its header
   measured a negative bottom and the layer covered the nav, so the page is put back at
   the top first and re-measured whenever the header changes size. */
function cvPlace() {
  if (!CV.el) return;
  if (window.scrollY || window.pageYOffset) window.scrollTo(0, 0);
  const h = document.querySelector('.page-header');
  const top = h ? Math.max(0, Math.round(h.getBoundingClientRect().bottom + 4)) : 0;
  CV.el.style.top = top + 'px';
  if (h && !CV._ro && window.ResizeObserver) {
    CV._ro = new ResizeObserver(() => { if (CV.open) cvPlace(); });
    CV._ro.observe(h);
  }
}

/* ---- open / close ---- */
/* cvGo: an in-app navigation (click, peer row, finder) — pushes a history entry so the
   browser's Back returns to where the click happened. */
function cvGo(symOrList) {
  const list = Array.isArray(symOrList) ? symOrList : [symOrList];
  const first = String(list[0] || '').trim();
  if (!first) return;
  const depth = (CV.open && cvHashSym(location.hash)) ? cvDepth() + 1 : 1;
  CV.from = null;
  if (CV.keep !== first) CV.keep = null;
  CV.want = list.length > 1 ? list.slice() : null;
  const same = CV.open && CV.sym === first;
  if (!same) { CV.cut = null; CV.lens = null; CV.sort = { key: 'mcap', dir: 'desc' }; }
  CV.sym = first;
  try { history.pushState({ cv: depth }, '', cvHashFor(first)); } catch (e) { /* file:// */ }
  cvShow(!same);
}
/* cvOpenFromHash: the hash already says which company (boot, Back/Forward, a pasted link) */
function cvOpenFromHash() {
  const sym = cvHashSym(location.hash);
  if (!sym) return false;
  const o = cvHashOpts(location.hash);
  const same = CV.open && CV.sym === sym;
  if (!same) { CV.cut = null; CV.lens = null; CV.sort = { key: 'mcap', dir: 'desc' }; CV.want = null; CV.from = null; }
  CV.keep = o.old ? sym : null;
  if (o.face) CV.face = o.face;
  if (o.cut) CV.cut = o.cut;
  /* the hash is the whole location here (Back/Forward, a pasted link): no &sec means Overview.
     Sub-tab switches use replaceState, so every history entry carries its own sub-tab. */
  CV.sec = o.sec || 'overview';
  CV.fsub = o.fsub || null;
  if (o.board) CV.board = o.board;
  CV.sym = sym;
  cvShow(!same);
  return true;
}
function cvShow(fresh) {
  const el = cvLayer();
  CV.open = true;
  el.hidden = false;
  document.body.classList.add('cv-open');
  cvPlace();
  cvNavSync();
  if (fresh) el.scrollTop = 0;
  cvRender();
}
function cvClose() {
  if (!CV.open) return;
  CV.open = false;
  CV.token++;                                  // drop any render still in flight
  if (CV.el) { CV.el.hidden = true; }
  document.body.classList.remove('cv-open');
  cvNavSync();
}
/* ← Back and Esc: pop the history entry when there is one inside the app to pop to;
   on the entry the page booted on, close in place and let switchTab rewrite the hash
   to the tab underneath (replaceState — nothing is pushed, nothing leaves the site). */
function cvLeave() {
  if (CV.open && cvHashSym(location.hash) && cvDepth() > 0) { history.back(); return; }
  cvClose();
  try { switchTab(state.tab); } catch (e) { /* app not booted */ }
}

/* ---- which company did the click mean? ---- */
/* TradingView chart URL -> cockpit symbol, exact, from the rows Markets already holds */
function cvTvIndex() {
  const idx = cvIndex();
  if (!idx) return null;
  if (!CV._tv || CV._tvOf !== idx) {
    CV._tv = new Map();
    for (const s of idx.keys()) { const u = cvSafe(() => tvUrl(s), null); if (u && !CV._tv.has(u)) CV._tv.set(u, s); }
    CV._tvOf = idx;
  }
  return CV._tv;
}
/* …and before the rows have landed: invert TV_SUFFIX by hand. EURONEXT and KRX are
   ambiguous (.AS/.PA, .KS/.KQ), so this returns candidates and cvResolve picks the
   one that exists once rotation.json is in. */
function cvTvCandidates(href) {
  let s = '';
  try { s = new URL(href, location.href).searchParams.get('symbol') || ''; } catch (e) { return []; }
  if (!s) return [];
  const i = s.indexOf(':');
  if (i < 0) return [s.replace(/\./g, '-'), s];
  const ex = s.slice(0, i), code = s.slice(i + 1);
  const out = [];
  const list = (typeof TV_SUFFIX !== 'undefined') ? TV_SUFFIX : [];
  for (const [suf, fmt] of list) {
    const pre = cvSafe(() => String(fmt('X')).split(':')[0], '');
    if (pre !== ex) continue;
    if (suf === '.HK') { out.push(String(code).padStart(4, '0') + suf, code + suf); continue; }
    out.push(code.replace(/_/g, '-') + suf);
  }
  return out;
}
function cvSymFromEl(el, href) {
  const tr = el.closest('tr[data-sym]');
  if (tr && tr.dataset.sym) return [tr.dataset.sym];
  const ds = el.closest('[data-sym]');
  if (ds && ds.dataset.sym && !ds.classList.contains('wl-star')) return [ds.dataset.sym];
  if (href) {
    const tv = cvTvIndex();
    if (tv && tv.has(href)) return [tv.get(href)];
    const c = cvTvCandidates(href);
    if (c.length) return c;
  }
  const t = (el.textContent || '').trim();
  return t ? [t, t + '.NS'] : [];
}
/* The one delegated listener that turns every ticker and name on every tab into a way
   in. Capture phase, so it decides before a table's own row-click (shortlist mark) or
   a card's handler sees the event. Only a PLAIN left click is taken: cmd / ctrl /
   shift / alt / middle click keep the browser default, which on a ticker is the
   TradingView chart in a new tab, exactly as before. */
function cvOnDocClick(e) {
  if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  const t = e.target;
  if (!t || !t.closest) return;
  if (t.closest('.wl-star, .sl-mark, .paper-rm, .sl-rm, .wait-promote, .wait-target, [data-dcf], button, input, select, textarea, label')) return;
  let cands = null;
  const a = t.closest('a.sym');
  if (a) {
    const href = a.getAttribute('href') || '';
    if (!/tradingview\.com\//i.test(href)) return;          // bond-family links keep their own target
    cands = cvSymFromEl(a, href);
  } else {
    const td = t.closest('td.name-cell');
    if (!td || td.closest('tr.cv-foot')) return;
    const tr = td.closest('tr[data-sym]');
    if (!tr || !tr.dataset.sym) return;
    cands = [tr.dataset.sym];
  }
  if (!cands || !cands.length) return;
  /* a symbol Markets does not carry (an ETF on the options board, an index) is not a
     company here: leave the click alone so the ticker still opens TradingView */
  const idx = cvIndex();
  if (idx && !cands.some(s => idx.has(s))) return;
  e.preventDefault();
  e.stopPropagation();
  if (CV.open && cands[0] === CV.sym) return;
  cvGo(idx ? cands.filter(s => idx.has(s)) : cands);
}

/* ---- the Company nav button, right after Markets ---- */
function cvInjectNav() {
  if (document.querySelector('.nav-item.cv-nav')) return;
  const mk = document.querySelector('.nav-item[data-tab="rotation"]');
  if (!mk) return;
  const b = document.createElement('button');
  b.type = 'button';
  b.className = 'nav-item cv-nav';
  b.dataset.tip = 'COMPETITOR ANALYSIS — one company against its competitors: identity, returns, a verdict read against its peers, the peer table on every Markets face with peer medians and its rank, and its bonds. Click any ticker or company name on any table to open it here; this button reopens the last one.';
  b.innerHTML = 'Competitor Analysis<span class="cv-nav-chip" hidden></span>';
  mk.insertAdjacentElement('afterend', b);
  b.addEventListener('click', e => {
    e.preventDefault();
    if (CV.open) { cvFocusFind(); return; }
    const last = cvLsGet(CV_LS_LAST);
    if (last) cvGo(last);
    else { CV.sym = null; cvShow(true); cvFocusFind(); }
  });
  cvNavSync();
}
function cvNavSync() {
  const b = document.querySelector('.nav-item.cv-nav');
  if (!b) return;
  const last = cvLsGet(CV_LS_LAST);
  const chip = b.querySelector('.cv-nav-chip');
  if (chip) {
    chip.hidden = !last;
    chip.textContent = last ? cvSafe(() => dispSym(last), last) : '';
  }
  b.classList.toggle('cv-on', CV.open);
}

/* ---- wiring ---- */
document.addEventListener('click', cvOnDocClick, true);
/* switchTab rewrites the hash with replaceState, which fires no hashchange — so a nav
   click has to close the layer itself (capture: before the tab paints under it) */
document.addEventListener('click', e => {
  if (!CV.open || !e.target.closest) return;
  if (e.target.closest('.nav-item[data-tab]')) cvClose();
}, true);
window.addEventListener('hashchange', () => {
  if (cvHashSym(location.hash)) cvOpenFromHash();
  else if (CV.open) cvClose();
});
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape' || !CV.open) return;
  if (CV.el && !CV.el.querySelector('.cv-sug[hidden]') && CV.el.querySelector('.cv-sug')) { cvSugClose(); return; }
  const dcf = document.getElementById('dcfpanel');
  if (dcf && dcf.style.display && dcf.style.display !== 'none') return;     // the Expectations panel closes first
  if (document.querySelector('.nav-dd.open')) return;
  const cm = document.getElementById('colmenu');
  if (cm && cm.style.display && cm.style.display !== 'none') return;
  cvLeave();
});
window.addEventListener('scroll', () => { if (CV.open) cvPlace(); }, { passive: true });
window.addEventListener('resize', () => {
  if (!CV.open) return;
  cvPlace();
  clearTimeout(CV._rsz);
  CV._rsz = setTimeout(() => { const w = CV.el && CV.el.querySelector('.cv-tablewrap'); if (w) cvSafe(() => freezeIdentityCols(w)); }, 120);
});

/* ═════════════════════════════ 2. DATA ═════════════════════════════
   Everything Markets already holds is reused through app.js's own loaders — they
   memoise, so a feed Markets fetched is not fetched twice, and one fetched here is
   there for Markets. The rows are the Markets envelope (state.data.rotation) with the
   same merge passes the Markets faces run (all four are idempotent), so every number
   in this view IS the Markets number for that symbol. */

/* ═══ PACK MODE (2026-10-19, load-time wave 2) ═══
   data/cv/index.json is one slim row per listing (symbol, name, region, sector, mcap, industry, route, bucket)
   plus the envelope-level fields this page reads; data/cv/b/<n>.json holds ~50 listings' unmerged pieces,
   closes, one-liners and co-movement lists; data/cv/x/<n>.json the subject-only extras (full profile, bonds-pack
   row). pipeline/build_company_packs.py writes them nightly. The page resolves the symbol, runs the finder and
   PICKS peers on the index rows, then hydrates only the subject and its peers: each bucket's pieces are merged
   onto the index row objects by the very functions Markets uses (cvScoped lends them the pack envelopes for the
   duration of a synchronous call and restores app.js's own globals after, so Markets' loaders never see a partial
   feed). Without the index (an older build) everything falls back to the whole-file path below. */
const CV_PK = { p: null, ok: null, idx: null, env: null, by: null, hyd: new Set(), bp: new Map(), xp: new Map(),
                fund: null, val: null, vm: null, bd: null, sp: null, cb: null, rho: new Map(), riv: new Map(), vmFull: false, depth: 0 };
function cvPackLoad() {
  if (CV_PK.p) return CV_PK.p;
  /* 2026-10-27: a #company= link opened cold started the index (and the subject's buckets) from an inline
     script in index.html while the ~50 page scripts were still downloading (window.CV_PRE); reuse that
     parsed copy rather than wait for, and parse, a second one */
  const get = () => fetch(DATA_DIR + 'cv/index.json', { cache: 'no-store' }).then(r => (r.ok ? r.json() : null)).catch(() => null);
  const pre = window.CV_PRE && window.CV_PRE.idx;
  CV_PK.p = (pre ? Promise.resolve(pre).catch(() => null).then(x => x || get()) : get())
    .then(x => {
      /* v1 = one array per row; v2 (2026-10-27) = one array per column, mcap in $ thousands (mcap_k) and the
         hint bucket ids delta-coded from the row's own bucket — ~25% fewer bytes on the file every cold page waits for */
      const v2 = x && x.v === 2 && x.colv && Array.isArray(x.cols);
      if (!x || !(v2 || (x.v === 1 && Array.isArray(x.rows) && Array.isArray(x.cols)))) { CV_PK.ok = false; return false; }
      const cols = x.cols, dict = x.dict || {};
      const coded = new Set(['region', 'sector', 'industry', 'route']);
      const n = v2 ? (x.colv.symbol || []).length : x.rows.length;
      const at = v2 ? cols.map(k => x.colv[k] || []) : null;
      const rows = new Array(n);
      for (let j = 0; j < n; j++) {
        const a = v2 ? null : x.rows[j];
        const o = {}, pk = { hint: [] };
        for (let i = 0; i < cols.length; i++) {
          let k = cols[i], v = v2 ? at[i][j] : a[i];
          if (v === null || v === undefined) continue;
          if (coded.has(k) && dict[k]) v = dict[k][v];
          if (k === 'mcap_k') { k = 'mcap'; v *= 1e3; }
          if (k === 'b' || k === 'hb' || k === 'cb' || k === 'hint' || k === 'industry' || k === 'route') pk[k] = v;
          else o[k] = v;                                   // the public fields are exactly Markets' names
        }
        if (v2 && pk.hint.length) { let p = pk.b; pk.hint = pk.hint.map(d => (p += d)); }
        o._pk = pk;
        rows[j] = o;
      }
      const m = x.meta || {};
      CV_PK.idx = x;
      CV_PK.env = { rows, as_of: x.as_of, fx: x.fx || {}, _pack: true };
      /* 2026-10-28: the whole tape's cap totals behind Wt % / Wt % Sec (pipeline cap_totals), flattened to
         stampCapWeight's market + '\u0001' + sector keys. This page only ever holds a bucket or two, and
         summing those weighted a name against its peers (AMAT 37.95%) instead of its market (0.39%, as on
         Markets). false on an index without them: the weights stay blank rather than wrong. */
      const wt = x.wt;
      CV_PK.wt = (wt && wt.ff) ? {
        cap: wt.cap || {}, ff: wt.ff,
        sec: Object.fromEntries(Object.entries(wt.sec || {}).flatMap(([k, d]) => Object.entries(d || {}).map(([s, v]) => [k + '\u0001' + s, v]))),
      } : false;
      CV_PK.by = new Map(rows.map(r => [r.symbol, r]));
      CV_PK.fund = Object.assign({ rows: {} }, m.fund || {});
      CV_PK.val = Object.assign({ rows: {} }, m.val || {});
      CV_PK.vm = Object.assign({ rows: {} }, m.vm || {});
      CV_PK.bd = Object.assign({ rows: {} }, m.bd || {});
      CV_PK.sp = { as_of: x.spark_as_of, dates: x.dates || [], series: {} };
      CV_PK.cb = Object.assign({ rows: {} }, m.cb || {});
      if (typeof CMP_PROF !== 'undefined' && !CMP_PROF.p) { CMP_PROF.d = { rows: {}, emp: {}, _pack: true }; CMP_PROF.p = Promise.resolve(CMP_PROF.d); }
      CV.cb = CV_PK.cb;
      CV_PK.ok = true;
      return true;
    });
  return CV_PK.p;
}
/* lend app.js's face globals to one synchronous call: Markets' merge functions and column renderers read
   fundData / valData / vmData / bondsData by name. In pack mode each one that is undefined becomes the pack
   envelope for the duration of fn() and is restored after; entries vmHpctMap cached while lent are dropped
   again, so Markets never inherits percentiles computed over this page's subset. Re-entrant. */
function cvScoped(fn) {
  if (!CV_PK.ok) return fn();
  if (CV_PK.depth) { CV_PK.depth++; try { return fn(); } finally { CV_PK.depth--; } }
  const lent = [];
  const lend = (get, set, env) => { if (get() === undefined) { set(env); lent.push(set); } };
  lend(() => fundData, v => { fundData = v; }, CV_PK.fund);
  lend(() => valData, v => { valData = v; }, CV_PK.val);
  lend(() => vmData, v => { vmData = v; }, CV_PK.vm);
  lend(() => bondsData, v => { bondsData = v; }, CV_PK.bd);
  const hp = (typeof _vmHpctCache !== 'undefined' && _vmHpctCache instanceof Map) ? new Set(_vmHpctCache.keys()) : null;
  CV_PK.depth = 1;
  try { return fn(); }
  finally {
    CV_PK.depth = 0;
    for (const set of lent) set(undefined);
    if (hp) for (const k of [..._vmHpctCache.keys()]) if (!hp.has(k)) _vmHpctCache.delete(k);
  }
}
const cvBucketOf = s => { const r = CV_PK.by && CV_PK.by.get(s); return (r && r._pk && r._pk.b !== undefined) ? r._pk.b : null; };
function cvFetchJson(url) { return fetch(url, { cache: 'no-store' }).then(r => (r.ok ? r.json() : null)).catch(() => null); }
function cvLoadBucket(b) {
  if (CV_PK.bp.has(b)) return CV_PK.bp.get(b);
  const p = cvFetchJson(DATA_DIR + 'cv/b/' + b + '.json').then(pk => {
    if (pk) { cvAbsorb(pk); return true; }
    for (const r of CV_PK.env.rows) if (r._pk.b === b) CV_PK.hyd.add(r.symbol);   // a missing bucket: its rows stay slim, never re-asked
    return false;
  });
  CV_PK.bp.set(b, p);
  return p;
}
function cvLoadExtra(b) {
  if (CV_PK.xp.has(b)) return CV_PK.xp.get(b);
  const p = cvFetchJson(DATA_DIR + 'cv/x/' + b + '.json').then(x => {
    if (!x) return false;
    for (const s in (x.cb || {})) CV_PK.cb.rows[s] = x.cb[s];
    for (const s in (x.rho || {})) if (!CV_PK.rho.has(s)) CV_PK.rho.set(s, new Map(x.rho[s]));   // co-movers: subject-only since 2026-10-27
    for (const s in (x.riv || {})) if (!CV_PK.riv.has(s)) CV_PK.riv.set(s, x.riv[s]);             // rivals [[sym, score]]: subject-only, 2026-10-28
    if (typeof CMP_PROF !== 'undefined' && CMP_PROF.d) for (const s in (x.prof || {})) CMP_PROF.d.rows[s] = x.prof[s];
    return true;
  });
  CV_PK.xp.set(b, p);
  return p;
}
/* a bucket lands: its pieces go onto the index rows (the same objects, so every reference sees the full row)
   and through the four Markets merges; closes, one-liners, headcounts and co-movement lists into the page's stores */
function cvAbsorb(pk) {
  const fresh = [];
  for (const s of (pk.syms || [])) {
    const r = CV_PK.by.get(s);
    if (!r || CV_PK.hyd.has(s)) continue;
    if (pk.rot && pk.rot[s]) Object.assign(r, pk.rot[s]);
    if (pk.fund && pk.fund[s]) CV_PK.fund.rows[s] = pk.fund[s];
    if (pk.val && pk.val[s]) CV_PK.val.rows[s] = pk.val[s];
    if (pk.vm && pk.vm[s]) CV_PK.vm.rows[s] = pk.vm[s];
    if (pk.bd && pk.bd[s]) CV_PK.bd.rows[s] = pk.bd[s];
    if (pk.closes && pk.closes[s]) CV_PK.sp.series[s] = pk.closes[s];
    if (pk.rho && pk.rho[s]) CV_PK.rho.set(s, new Map(pk.rho[s]));
    if (typeof CMP_PROF !== 'undefined' && CMP_PROF.d) {
      if (pk.prof && pk.prof[s] && !CMP_PROF.d.rows[s]) CMP_PROF.d.rows[s] = pk.prof[s];   // the one-liner; the full profile lands with the extras
      if (pk.emp && pk.emp[s] !== undefined) CMP_PROF.d.emp[s] = pk.emp[s];
    }
    CV_PK.hyd.add(s);
    fresh.push(r);
  }
  if (!fresh.length) return;
  const env = { rows: fresh, _wtTot: CV_PK.wt === undefined ? false : CV_PK.wt };   // weigh against the whole market, never this bucket
  cvScoped(() => {
    cvSafe(() => mergeFundamentals(env));
    cvSafe(() => mergeValuation(env));
    cvSafe(() => mergeValModels(env));
    cvSafe(() => mergeBonds(env));
  });
}
/* full rows for these symbols (their buckets), plus the subject-only extras for `full` */
function cvHydrate(syms, full) {
  const bs = new Set(), xs = new Set();
  for (const s of (syms || [])) { const b = cvBucketOf(s); if (b !== null && !CV_PK.hyd.has(s)) bs.add(b); }
  for (const s of (full || [])) { const b = cvBucketOf(s); if (b !== null) { bs.add(b); xs.add(b); } }
  const jobs = [];
  for (const b of bs) jobs.push(cvLoadBucket(b));
  for (const b of xs) jobs.push(cvLoadExtra(b));
  return Promise.all(jobs);
}

function cvEnv() {
  if (CV_PK.ok && CV_PK.env) return CV_PK.env;
  const e = (typeof state !== 'undefined') && state.data && state.data.rotation;
  return (e && e !== 'error' && Array.isArray(e.rows)) ? e : null;
}
function cvIndex() {
  const env = cvEnv();
  if (!env) return null;
  if (CV._idxOf !== env.rows) {
    CV._idx = new Map(env.rows.map(r => [r.symbol, r]));
    CV._idxOf = env.rows;
    CV._tv = null; CV._pd = {}; CV._same = {};
  }
  return CV._idx;
}
const cvVm = s => {
  if (typeof vmData !== 'undefined' && vmData && vmData.rows && vmData.rows[s]) return vmData.rows[s];
  if (!CV_PK.ok) return null;
  const f = CV_PK.vm.rows[s];
  if (f) return f;
  const r = CV_PK.by.get(s);                          // not hydrated: the index still knows its industry and route
  return (r && r._pk && (r._pk.industry || r._pk.route)) ? { industry: r._pk.industry, route: r._pk.route } : null;
};
const cvSpark = () => {
  if (typeof sparkData !== 'undefined' && sparkData && sparkData.series) return sparkData;
  return (CV_PK.ok && CV_PK.sp) ? CV_PK.sp : null;
};

/* 2026-10-19 (load-time work): the page loads in TWO PHASES. Phase 1 is only what the first paint
   needs — rotation.json and the cross-listing file (~2.6 MB gzip) — and nothing else is on the wire
   while they download, so on a slow link the header appears as soon as it possibly can. Phase 2
   starts the moment rotation lands: the four face files, the closes, the bonds pack and the business
   profiles, all in parallel (~20 MB gzip); the peers table, charts and cards fill as they arrive.
   (A first cut started everything at once, and on a bandwidth-bound connection that held the whole
   page at "Loading…" until phase 2's 20 MB had shared the pipe with phase 1's 2.6 MB — the owner saw
   exactly that.) The promises are held, not the loaders re-called: loadValModels/loadBonds/loadSpark
   memoise only the RESULT, so a second call mid-flight would parse a 20 MB file twice. */
function cvPrefetch() {
  if (CV_PK.ok) return null;                                              // pack mode never pulls the whole files
  if (CV.pre) return CV.pre;
  CV.pre = { fund: loadFundamentals(), val: loadValuation(), vm: loadValModels(), bonds: loadBonds(), spark: loadSpark() };
  cvLoadCB();                                                             // the Bonds & Credit pack (8 MB)
  if (typeof cmpProfLoad === 'function') cvSafe(() => cmpProfLoad());   // the Business card's profiles (11 MB)
  return CV.pre;
}
/* phase 1 — the identity layer: the Markets envelope and the cross-listing file, enough to resolve
   the symbol and paint the page; phase 2 is kicked off as soon as it resolves. The closes
   (spark.json, 13 MB) do not gate this first paint: every reader of cvSpark() is null-safe and the
   post-cvFull repaint fills the 1D cell and the charts. */
function cvBase() {
  const dl = loadDupLines();                                              // in parallel with the index, not after it (2026-10-27)
  return cvPackLoad().then(ok => {
    if (ok) return dl;                                                    // pack mode: the slim index IS the universe
    return Promise.all([
      loadTab('rotation', { retry: true }),
      dl,
    ]).then(r => { cvPrefetch(); return r; });
  });
}
/* the four face payloads, folded onto the SAME rows exactly as the Markets faces fold
   them (each merge is a no-op the second time) — plus the closes, for the repaint that follows */
function cvFull() {
  if (CV_PK.ok) {
    /* pack mode: the subject's bucket and extras, its other share-class lines (the bond family may be filed
       there), and the buckets the builder expects its peers in — all in parallel, one round trip */
    const S = CV.S || (cvIndex() ? cvResolve() : null);
    if (!S) return Promise.resolve();
    const same = cvSafe(() => [...cvSameCompany(S).keys()], []) || [];
    const full = [S.symbol, ...same];
    /* 2026-10-27: the hinted buckets (the builder's prediction of the default peers) start with the subject's,
       but nothing waits on them as such. The peers are picked the moment the subject's own files are in (the
       pick reads only the index and the subject's co-movers), and the buckets those peers sit in are what the
       page waits for — already in flight when the prediction held, fetched right away when it did not. */
    for (const b of ((S._pk && S._pk.hint) || [])) cvLoadBucket(b);
    return cvHydrate(full, full).then(() => {
      if (CV.S && CV.S !== S) return null;
      const P = cvSafe(() => cvScoped(() => cvPickPeers(S)), null);
      if (!P) return null;
      CV._pk1 = { S, P, key: cvPickKey(S) };       // the paint reuses this pick (40-170 ms) unless the settings moved
      return cvHydrate(P.rows.map(r => r.symbol));
    });
  }
  const pre = cvPrefetch();
  return Promise.all([pre.fund, pre.val, pre.vm, pre.bonds, pre.spark]).then(() => {
    const env = cvEnv();
    if (!env) return;
    cvSafe(() => mergeFundamentals(env));
    cvSafe(() => mergeValuation(env));
    cvSafe(() => mergeValModels(env));
    cvSafe(() => mergeBonds(env));
  });
}
const cvHaveFull = () => CV_PK.ok ? !!((CV.S && CV_PK.hyd.has(CV.S.symbol)) || (CV.sym && CV_PK.hyd.has(CV.sym)))
  : typeof fundData !== 'undefined' && fundData !== undefined
  && typeof valData !== 'undefined' && valData !== undefined
  && typeof vmData !== 'undefined' && vmData !== undefined
  && typeof bondsData !== 'undefined' && bondsData !== undefined;

/* the Bonds & Credit pack: loaded the first time the view opens, never before */
function cvLoadCB() {
  if (CV_PK.ok) return Promise.resolve(CV.cb = CV_PK.cb);                 // pack mode: the subject's row came with its extras
  if (CV.cbP) return CV.cbP;
  CV.cbP = fetch(DATA_DIR + 'company_bonds.json', { cache: 'no-store' })
    .then(r => (r.ok ? r.json() : null))
    .catch(() => null)
    .then(x => (CV.cb = (x && x.rows) ? x : null));
  return CV.cbP;
}
const cvCbRow = s => (CV.cb && CV.cb.rows && CV.cb.rows[s]) || null;
/* per-company bond-vs-stock history, on demand; `/` in a symbol is `__` in the name */
function cvLoadHist(sym) {
  if (CV.hist[sym]) return CV.hist[sym];
  const f = String(sym).replace(/\//g, '__');
  CV.hist[sym] = fetch(DATA_DIR + 'bonds_hist/' + encodeURIComponent(f) + '.json', { cache: 'no-store' })
    .then(r => (r.ok ? r.json() : null))
    .catch(() => null);
  return CV.hist[sym];
}
function cvLoadUs10y() {
  if (CV.us10yP) return CV.us10yP;
  CV.us10yP = fetch(DATA_DIR + 'bonds_hist/_us10y.json', { cache: 'no-store' })
    .then(r => (r.ok ? r.json() : null))
    .catch(() => null)
    .then(x => (CV.us10y = x));
  return CV.us10yP;
}

/* the first candidate the Markets rows actually carry */
/* LINES THAT STOPPED TRADING (2026-11-11, pipeline/line_status.py → index `ls`). universe.csv never drops a
   row, so a delisted, merged or re-coded line kept its last price on this page as if it still traded. The
   index tags every line with no bar for over a week, with TradingView's verdict:
     moved   the same company under a new code — the page opens the new code (banner; &old=1 shows the old line)
     merged  absorbed by the company trading as `to` — banner links the buyer
     gone    TradingView no longer lists it · halted  listed, no newer price (suspended)
     stale   not confirmed with TradingView · feed  STILL TRADES: our stored history froze (banner says so)
   Every status but feed leaves the automatic peer picks (cvPickPeers) and ranks after live lines in the
   finder; rival chips (company_compare.js, company_product.js) follow successors and mute the rest. */
const CV_LS_NT = new Set(['moved', 'merged', 'gone', 'halted', 'stale']);
function cvLs(sym) {
  const m = CV_PK.ok && CV_PK.idx && CV_PK.idx.ls;
  const a = m && sym ? m[sym] : null;
  return a ? { st: a[0], last: a[1], to: a[2] || null, why: a[3] || null } : null;
}
const cvStopped = sym => { const x = cvLs(sym); return !!x && CV_LS_NT.has(x.st); };
function cvLsDate(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ''));
  return m ? `${+m[3]} ${['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][+m[2] - 1]} ${m[1]}` : String(iso || '');
}
function cvLsName(sym) { const idx = cvIndex(), r = idx && idx.get(sym); return (r && r.name) || ''; }
/* one plain sentence for a tooltip or a chip: what became of `sym` */
function cvLsLine(sym, x) {
  x = x || cvLs(sym);
  if (!x) return '';
  const tk = dispSym(sym), d = cvLsDate(x.last), to = x.to ? dispSym(x.to) : '', toN = x.to ? cvLsName(x.to) : '';
  const why = x.why ? ` (${x.why})` : '';
  if (x.st === 'moved') return `${tk} stopped trading on ${d}: the company now trades as ${to}${toN ? ' — ' + toN : ''}${why}.`;
  if (x.st === 'merged') return `${tk} stopped trading on ${d}: merged into ${to}${toN ? ' — ' + toN : ''}${why}.`;
  if (x.st === 'gone') return `${tk} stopped trading on ${d}: TradingView no longer lists it (delisted, taken private or acquired).`;
  if (x.st === 'halted') return `${tk} has not traded since ${d}: TradingView still lists it but has no newer price (suspended or halted).`;
  if (x.st === 'feed') return `${tk} still trades on TradingView, but the Cockpit's stored prices for it stop on ${d} (usually a split the nightly price check refused); price-based numbers are as of that day.`;
  return `${tk} has no price since ${d}, and TradingView has not confirmed why.`;
}
function cvLsTag(sym, x) {
  x = x || cvLs(sym);
  if (!x) return '';
  const lab = { moved: 'new code', merged: 'merged', gone: 'stopped', halted: 'suspended', feed: 'price stale', stale: 'no price' }[x.st] || 'stale';
  return `<span class="cv-lstag st-${esc(x.st)}" data-tip="${esc(cvLsLine(sym, x))}">${lab}</span>`;
}
/* the banner at the top of the company card */
function cvLsHtml(S) {
  const out = [];
  const fx = CV.from && cvLs(CV.from);
  if (fx && fx.to === S.symbol) {
    out.push(`<div class="cv-ls st-moved">You opened <b>${esc(dispSym(CV.from))}</b>, an old code: ${esc(cvLsName(CV.from) || dispSym(CV.from))} now trades as <b>${esc(dispSym(S.symbol))}</b>${fx.why ? ` (${esc(fx.why)})` : ''}. Its last trade under the old code was on ${esc(cvLsDate(fx.last))}. <a data-cvold="${esc(CV.from)}">Open the old ${esc(dispSym(CV.from))} line</a></div>`);
  }
  const x = cvLs(S.symbol);
  if (x) {
    const tk = esc(dispSym(S.symbol)), d = esc(cvLsDate(x.last));
    const toA = x.to && cvIndex() && cvIndex().has(x.to)
      ? `<a data-cvgo="${esc(x.to)}"><b>${esc(dispSym(x.to))}</b> ${esc(cvLsName(x.to))}</a>` : (x.to ? `<b>${esc(dispSym(x.to))}</b>` : '');
    const why = x.why ? ` (${esc(x.why)})` : '';
    const last = ' Prices, returns and ratios on this page are its last, as of that day, and it is left out of other companies’ peer sets.';
    let t;
    if (x.st === 'moved') t = `<b>${tk}</b> stopped trading on ${d}: the company now trades as ${toA}${why}.${last}`;
    else if (x.st === 'merged') t = `<b>${tk}</b> stopped trading on ${d}: merged into ${toA}${why}.${last}`;
    else if (x.st === 'gone') t = `<b>${tk}</b> stopped trading on ${d}: TradingView no longer lists it (delisted, taken private or acquired).${last}`;
    else if (x.st === 'halted') t = `<b>${tk}</b> has not traded since ${d}: TradingView still lists it but has no newer price (a suspension or halt).${last}`;
    else if (x.st === 'feed') t = `<b>${tk}</b> still trades on TradingView, but the Cockpit’s stored prices for it stop on ${d} — usually a split the nightly price check refused. Returns and price-based ratios here are as of that day until the history is repaired.`;
    else t = `<b>${tk}</b> has no price since ${d}, and TradingView has not confirmed why.${last}`;
    out.push(`<div class="cv-ls st-${esc(x.st)}">${t}</div>`);
  }
  return out.join('');
}
/* a stopped line that moved to a new code opens the new code (unless the reader asked for the old one) */
function cvResolve() {
  const r = cvResolve0();
  const x = r && CV.keep !== r.symbol ? cvLs(r.symbol) : null;
  const idx = x && x.st === 'moved' && x.to ? cvIndex() : null;
  if (idx && idx.has(x.to)) { CV.from = r.symbol; return idx.get(x.to); }
  return r;
}
function cvResolve0() {
  const idx = cvIndex();
  if (!idx) return null;
  const list = [CV.sym, ...(CV.want || [])].filter(Boolean);
  for (const s of list) if (idx.has(s)) return idx.get(s);
  // a display ticker typed or pasted (India drops .NS on screen; case-insensitive)
  const u = String(CV.sym || '').toUpperCase();
  for (const s of [u, u + '.NS']) if (idx.has(s)) return idx.get(s);
  for (const [s, r] of idx) if (String(dispSym(s)).toUpperCase() === u) return r;
  return null;
}

/* OTHER LINES OF THE SAME COMPANY: A+H share-class twins (dup_lines.json `split`) and
   cross-listings / second share classes (dup_lines.json `symbols`: a dup line names the
   MARKET whose line was kept, not the symbol, so the kept line is found as the row in
   that market with the same company cap within 2% and the same industry or first word
   of the name — GOOG → GOOGL, TSM → 2330.TW, TCEHY → 0700.HK). Never a peer. */
function cvSameCompany(S) {
  CV._same = CV._same || {};
  if (CV._same[S.symbol]) return CV._same[S.symbol];
  const out = new Map();                                   // sym -> 'twin' | 'line'
  const env = cvEnv();
  const sd = (typeof splitData !== 'undefined' && splitData) || {};
  const mine = sd[S.symbol];
  if (mine && Array.isArray(mine.twin)) mine.twin.forEach(t => out.set(t, 'twin'));
  for (const k in sd) { const x = sd[k]; if (x && Array.isArray(x.twin) && x.twin.includes(S.symbol)) out.set(k, 'twin'); }
  const dd = (typeof dupData !== 'undefined' && dupData) || null;
  if (env && dd && _pos(S.mcap)) {
    const regS = S.region || 'United States';
    const indS = (cvVm(S.symbol) || {}).industry;
    const w0 = s => String(s || '').toLowerCase().replace(/[^a-z0-9 ]/g, ' ').trim().split(/\s+/)[0] || '';
    for (const r of env.rows) {
      if (r === S || !_pos(r.mcap) || Math.abs(r.mcap / S.mcap - 1) > 0.02) continue;
      const regR = r.region || 'United States';
      const link = (dd[S.symbol] && regionOfMarket(dd[S.symbol]) === regR)
        || (dd[r.symbol] && regionOfMarket(dd[r.symbol]) === regS);
      if (!link) continue;
      const indR = (cvVm(r.symbol) || {}).industry;
      if ((indS && indS === indR) || (w0(S.name) && w0(S.name) === w0(r.name))) out.set(r.symbol, 'line');
    }
  }
  out.delete(S.symbol);
  if (typeof dupData !== 'undefined' && dupData !== undefined) CV._same[S.symbol] = out;   // cache once the dup file is in
  return out;
}
/* THE BOND FAMILY SPEAKS FOR THE COMPANY, not for one of its lines: GOOGL's bonds are
   filed under GOOG, TCEHY's under 0700.HK. When this line has no family of its own,
   the other line of the same company that does is read instead, and the page says so. */
function cvBondLine(S) {
  const has = s => !!(cvCbRow(s) || (typeof bondsData !== 'undefined' && bondsData && bondsData.rows && bondsData.rows[s])
    || (CV_PK.ok && CV_PK.by.get(s) && (CV_PK.by.get(s)._pk.cb || CV_PK.by.get(s)._pk.hb)));
  if (has(S.symbol)) return S.symbol;
  for (const [s] of cvSameCompany(S)) if (has(s)) return s;
  return S.symbol;
}
/* the row the bond fields are read from (the subject's own Markets row, or the other
   line's when the family is filed there) */
function cvBd(S) {
  const bs = cvBondLine(S);
  if (bs === S.symbol) return S;
  const o = cvIndex() && cvIndex().get(bs);
  if (!o) return S;
  const B = Object.assign({}, S);
  for (const k in o) if (k.startsWith('bd_')) B[k] = o[k];
  B._bdVia = bs;
  return B;
}
/* the header's share-class sentence, with the other line(s) as links into this view */
function cvShareHtml(S) {
  const same = cvSameCompany(S);
  const dd = (typeof dupData !== 'undefined' && dupData) || {};
  const lk = s => `<a data-cvgo="${esc(s)}" title="Open ${esc(s)} in Competitor Analysis">${esc(dispSym(s))}</a>`;
  const bits = [];
  const twins = [...same].filter(([, k]) => k === 'twin').map(([s]) => s);
  const lines = [...same].filter(([, k]) => k === 'line').map(([s]) => s);
  const note = cvSafe(() => splitNoteOf(S), null);
  if (twins.length) bits.push(`A+H twin of ${twins.map(lk).join(', ')}${note ? ' — ' + esc(note) : ''}. Twins are never listed as each other’s peers.`);
  if (dd[S.symbol]) {
    const home = regionOfMarket(dd[S.symbol]);
    bits.push(`${home === (S.region || 'United States') ? 'Second share class' : 'Second listing'} of a company counted at `
      + (lines.length ? lines.map(lk).join(', ') : 'its ' + esc(home) + ' line')
      + ' — its Wt % is blank for the same reason it is on Markets (the company is counted once).');
  } else if (lines.length) {
    bits.push(`Also trades as ${lines.map(lk).join(', ')} (a second line of the same company, kept out of the peer set).`);
  }
  return bits.length ? `<div class="cv-share">${bits.join(' ')}</div>` : '';
}

/* ═════════════════════════════ 3. PAGE, HEADER, TILES, STRIP ═════════════════════════════ */

/* the Markets column object for a key, by face — the one place tiles and the strip
   borrow a Markets renderer, so a tile prints exactly what the Markets cell prints */
function cvFaceArray(face) {
  return face === 'fund' ? rotFundCols() : face === 'cap' ? rotValCols()
    : face === 'bonds' ? rotBondsCols() : TABS.rotation.perfColumns;
}
function cvCol(face, key) { return cvSafe(() => cvFaceArray(face).find(c => c.key === key), null) || null; }
function cvCell(face, key, row) {
  const c = cvCol(face, key), v = row[key];
  if (!c || !c.render) return isNil(v) ? '—' : esc(v);
  return cvSafe(() => c.render(v, row), isNil(v) ? '—' : esc(v));
}
const cvCcy = S => { const env = cvEnv(); const f = env && env.fx && env.fx[S.region]; return (f && f.ccy) || (S.region === 'United States' ? 'USD' : ''); };
const cvRouteName = id => (id ? cvSafe(() => vmRouteName(id), id) : '');
const cvIndustry = S => (cvVm(S.symbol) || {}).industry || null;
const cvRoute = S => (cvVm(S.symbol) || {}).route || null;

function cvTopHtml(S) {
  const crumb = S ? `Competitor Analysis <span class="sep">›</span> <b>${esc(dispSym(S.symbol))}</b> ${esc(S.name || '')}${cvLsTag(S.symbol)}`
    : (CV.sym ? `Competitor Analysis <span class="sep">›</span> <b>${esc(CV.sym)}</b>` : 'Competitor Analysis');
  return `<div class="cv-top">
    <button type="button" class="cv-btn cv-back" data-cv="back" title="Back to where you opened this (Esc)">← Back</button>
    <span class="cv-crumb">${crumb}</span>
    <nav class="cv-subnav" aria-label="Sections" role="tablist">
      ${CV_SECS.map(([id, lab]) => `<button type="button" role="tab" data-cvsec="${id}"${id === 'case' || id === 'ai' || id === 'landscape' ? ' hidden' : ''} class="${CV.sec === id ? 'on' : ''}" aria-selected="${CV.sec === id}">${lab}<span class="n" id="cv-n-${id}"></span></button>`).join('')}
    </nav>
    <div class="cv-find${CV.findMode === 'add' ? ' cv-find-add' : ''}">
      <input type="search" autocomplete="off" spellcheck="false" placeholder="${CV.findMode === 'add' ? '+ add a peer — symbol or name' : '⌕ find a company'}" aria-label="Find a company">
      <div class="cv-sug" hidden></div>
    </div>
    ${S ? `<div class="cv-band" id="cv-band" role="group" aria-label="Company at a glance">${cvBandHtml(S)}</div>` : ''}
  </div>`;
}
function cvPageHtml(S) {
  /* the header and the returns strip sit above every sub-tab, as on the Bonds & Credit
     issuer page; each sub-tab is its own pane and only the chosen one is shown */
  const pane = id => `class="cv-pane" data-cvpane="${id}"${CV.sec === id ? '' : ' hidden'}`;
  /* 2026-11-28 revamp: the full header (card + tiles + returns strip) shows on Overview only; every other tab gets the
     slim band in the sticky bar (cvBandHtml) and its ▾ brings the full header back (cvHdCls / cvHdSync). A stopped
     line's banner sits outside the card so every tab keeps it. */
  return `<div class="cv-page${cvHdCls()}">${cvTopHtml(S)}
    <div class="cv-lsb" id="cv-lsb">${S ? cvLsHtml(S) : ''}</div>
    <section class="cv-card" id="cv-ov">${S ? cvHeadHtml(S) : '<div class="cv-skel">Loading the Markets rows…</div>'}</section>
    <section class="cv-card cv-stripcard" id="cv-strip">${S ? cvStripHtml(S) : ''}</section>
    <div ${pane('overview')}>
      <div class="cv-ovgrid">
        <!-- 2026-09-29 owner: Business first, right under the returns strip; Verdict + Relative performance below -->
        <section class="cv-card cmp-biz" id="cv-biz"><h3>Business</h3><div class="cv-skel">Loading the company profile…</div></section>
        <!-- 2026-11-30 where it fits: competitors + the whole sector map, for companies a landscape covers (company_landscape.js fills and shows it) -->
        <section class="cv-card" id="cv-lsc" hidden></section>
        <section class="cv-card cv-verdict" id="cv-verdict"><div class="cv-skel">Reading the peers…</div></section>
        <div class="cv-ovcol">
          <section class="cv-card cv-chart"><h3 class="cv-h3">Relative performance <span class="muted">— 6 months, rebased to 100, against the peer median</span></h3><div class="cv-box" id="cv-relperf"></div></section>
          <section class="cv-card cv-bonds cv-credit" id="cv-credit"><h3>Credit</h3><div class="cv-skel">Loading the bonds pack…</div></section>
        </div>
      </div>
    </div>
    <div ${pane('dossier')}>
      <!-- 2026-11-30 360° sub-tab (the one-stop company file, DOSSIER_SPEC.md: 14 lenses in 5 groups): painted by company_dossier.js (dosRender / dosRedraw); fetches nothing until shown -->
      <section class="cv-card" id="cv-dos"><div class="cv-skel">Loading the 360° view…</div></section>
    </div>
    <div ${pane('financials')}>
      <!-- 2026-10-01 Financials sub-tab: painted by company_fin.js (finRender / finPaint) -->
      <section class="cv-card" id="cv-fin"><h3 class="fin-h3">Financials</h3><div class="cv-skel">Loading the statements…</div></section>
      <!-- 2026-11-28 Earnings merged into Financials: company_earnings.js paints #cv-edd here (eddRender / eddRedraw);
           company_fin.js owns the view switch that shows or hides it -->
      <section class="cv-card" id="cv-edd"><h3>Earnings</h3><div class="cv-skel">Loading the earnings deep dive…</div></section>
      <!-- 2026-11-28 PM Backlog merged into Financials: company_backlog.js paints #cv-blg (+ #cv-blg-more after it; blgRender /
           blgRedraw); company_fin.js shows them on its Backlog view only, so the section starts hidden -->
      <section class="cv-card" id="cv-blg" hidden><div class="cv-skel">Loading the backlog pack…</div></section>
      <!-- 2026-11-28 night Bonds merged into Financials (owner: "Move Bonds to Financials section"): the bond family card
           (cvPaintBondsBlock) and the Debt & loans card (DDTLs, term loans, revolvers, vendor/project financing; painted by
           company_debt.js, dbtRender) share one wrapper; company_fin.js shows it on its Bonds & debt view only, one card at
           a time (Bonds · Debt & loans), so it starts hidden -->
      <div class="cv-bndv" id="cv-bnd" hidden>
        <section class="cv-card cv-bonds" id="cv-bonds"><h3>Bonds</h3><div class="cv-skel">Loading the bonds pack…</div></section>
        <section class="cv-card cv-debt" id="cv-debt"><h3>Debt &amp; loans</h3><div class="cv-skel">Loading the debt pack…</div></section>
      </div>
    </div>
    <div ${pane('charts')}>
      <section class="cv-card" id="cv-cmp"><h3>Charts</h3><div class="cv-skel">Loading fundamentals, capital and bonds for the charts…</div></section>
    </div>
    <div ${pane('peers')}>
      <section class="cv-card" id="cv-peers"><h3>Peers</h3><div class="cv-skel">Loading fundamentals, capital, models and bonds for the peer table…</div></section>
    </div>
    <div ${pane('landscape')}>
      <!-- 2026-11-30 Landscape sub-tab (its competitors, who pays whom, the whole sector map): painted by company_landscape.js (lscRender / lscRedraw); fetches nothing until shown -->
      <section class="cv-card" id="cv-lscp"><h3>Landscape</h3><div class="cv-skel">Loading the landscape…</div></section>
    </div>
    <div ${pane('product')}>
      <!-- 2026-10-27 Product sub-tab: painted by company_product.js (plabRender / plabRedraw) -->
      <section class="cv-card" id="cv-plab"><h3>Product</h3><div class="cv-skel">Loading the product profile…</div></section>
    </div>
    <div ${pane('moves')}>
      <!-- 2026-11-19 Moves sub-tab ("why did it move?"): painted by company_moves.js (mvRender / mvRedraw); fetches nothing until shown -->
      <section class="cv-card" id="cv-mv"><h3>Moves</h3><div class="cv-skel">Loading why it moved…</div></section>
    </div>
    <div ${pane('compute')}>
      <!-- 2026-11-24 AI compute sub-tab (neocloud economics): painted by company_compute.js (aicRender / aicRedraw); fetches nothing until shown -->
      <section class="cv-card" id="cv-aic"><h3>AI compute</h3><div class="cv-skel">Loading the compute economics…</div></section>
    </div>
    <div ${pane('case')}>
      <!-- 2026-11-30 Case sub-tab (unit economics, commitments, bear-to-bull, what the price implies, statement gaps, claims check): painted by company_case.js (caseRender / caseRedraw); fetches nothing until shown -->
      <section class="cv-card" id="cv-case"><h3>Case</h3><div class="cv-skel">Loading the case file…</div></section>
    </div>
    <div ${pane('ai')}>
      <!-- 2026-11-30 AI models sub-tab (token prices past/now/outlook, plans and compute per dollar, lab economics): painted by company_ai.js (aimRender / aimRedraw); fetches nothing until shown -->
      <section class="cv-card" id="cv-aim"><h3>AI models</h3><div class="cv-skel">Loading the model economics…</div></section>
    </div>
    <div ${pane('market')}>
      <!-- 2026-11-28 All companies sub-tab: every cross-company board (window.CV_BOARDS), painted by cvMktShow() -->
      <section class="cv-card cv-mkt" id="cv-mkt"><div class="cv-skel">Loading the boards…</div></section>
    </div>
    <footer class="cv-caveats" id="cv-cav"></footer>
  </div>`;
}
function cvFinderOnlyHtml(msg) {
  return `<div class="cv-page">${cvTopHtml(null)}<div class="cv-empty">${msg || 'Type a symbol or a company name in <b>⌕ find a company</b> above — or click any ticker or name on any tab.'}</div></div>`;
}

function cvHeadHtml(S) {
  const ind = cvIndustry(S), route = cvRoute(S);
  const ccy = cvCcy(S);
  const meta = [
    `<b>${esc(S.region || 'United States')}</b>${ccy ? ' · ' + esc(ccy) : ''}`,
    [S.sector, ind, route ? cvRouteName(route) + ' (business model)' : null].filter(Boolean).map(esc).join('<span class="sep">›</span>'),
  ].filter(Boolean).join('<span class="sep">·</span>');
  const bl = cvBondLine(S);
  const hasBonds = !!((typeof bondsData !== 'undefined' && bondsData && bondsData.rows && bondsData.rows[bl]) || cvCbRow(bl));
  const bt = cvBd(S).bd_t || (cvCbRow(bl) || {}).fam || bl;
  const links = [
    `<a href="${esc(tvUrl(S.symbol))}" target="_blank" rel="noopener" title="The TradingView chart for ${esc(dispSym(S.symbol))}">Stock on TradingView ↗</a>`,
    hasBonds ? `<a href="${esc(bondsUrl(bt))}" target="_blank" rel="noopener" title="Every bond in the family, the curve and the action history on Bonds &amp; Credit">Bonds &amp; Credit ↗</a>` : '',
  ].filter(Boolean).join('');
  const tier = cvStopped(S.symbol) ? null : cvSafe(() => momTier(S.mom_score, S.mom_bucket), null);   // no momentum read on a stopped line
  const vd = S.vdict && typeof VAL_VERDICT_META !== 'undefined' ? VAL_VERDICT_META[S.vdict] : null;
  const tags = [
    tier ? `<span class="lab">Momentum</span><span class="chip ${tier[2]}" data-tip="${esc(cvSafe(() => momTitle(S.mom_score, tier, S.mom_sec, S.region, S.sector), ''))}">${esc(tier[1])} ${isNil(S.mom_score) ? '' : fmtNum(S.mom_score, 0)}</span>` : '',
    vd ? `<span class="lab">Capital read</span><span class="chip ${vd[0]}" data-tip="${esc(vd[2])}">${esc(vd[1])}</span>` : '',
  ].filter(Boolean).join(' ');
  return `<div class="cv-head">
      <div class="cv-id">
        <h2>${esc(S.name || dispSym(S.symbol))}<span class="cv-tk">${esc(dispSym(S.symbol))}</span>${cvSafe(() => wlStar(S.symbol), '')}</h2>
        <div class="cv-meta">${meta}</div>
        ${typeof cmpOneHtml === 'function' ? cvSafe(() => cmpOneHtml(S), '') : ''}
        ${cvShareHtml(S)}
        ${tags ? `<div class="cv-tags">${tags}</div>` : ''}
      </div>
      <div class="cv-links">${links}</div>
    </div>
    <div class="cv-tiles">${cvTilesHtml(S)}</div>`;
}

function cvTilesHtml(S) {
  const full = cvHaveFull();
  const wait = '<span class="muted">…</span>';
  const tile = (k, v, s, tip, wrap) => `<div class="cv-tile"${tip ? ` data-tip="${esc(tip)}"` : ''}><div class="k">${k}</div><div class="v">${v}</div>${s ? `<div class="s${wrap ? ' wrap' : ''}">${s}</div>` : ''}</div>`;
  const loc = cvSafe(() => capLocal(S), '');
  const out = [];
  out.push(tile('Mkt cap', cvCell('perf', 'mcap', S), loc ? esc(loc) : 'US dollars, full cap'));
  out.push(tile('Wt % <span class="muted">float</span>', cvCell('perf', 'ff_wt', S), 'of ' + esc(S.region || 'United States') + ' covered cap'));
  out.push(tile('$/day', cvCell('perf', 'avg_val20', S), '20-day average traded'));
  /* PEG on the subline (2026-11-21): trailing P/E ÷ three-year EPS growth, the Fundamentals column's own value */
  const pegTxt = full && cvFin(S.peg) && S.peg > 0
    ? 'PEG ' + (S.peg >= 100 ? '>99' : fmtNum(S.peg, S.peg < 10 ? 2 : 1)) + (cvFin(S.eps_g3) && S.eps_g3 > 50 ? '↑' : '') : '';
  out.push(tile('Fwd P/E', full ? cvCell('fund', 'fwd_pe', S) : wait,
    !full ? '' : [isNil(S.fwd_pe) ? 'no positive forward EPS on file' : '', !isNil(S.pe) ? 'trailing ' + fmtNum(S.pe, 1) + '×' : '', pegTxt]
      .filter(Boolean).join(' · '),
    pegTxt ? 'PEG = trailing P/E ÷ the yearly growth in earnings per share over the last three fiscal years (growth counted at no more than 50%/yr; ↑ = capped). About 1 = paying one point of P/E per point of growth; under 1 = growth priced cheaply. Backward-looking: a yardstick, not a forecast. The Fundamentals line below ranks it against the peer group' : ''));
  out.push(tile('ROIC−WACC', full ? cvCell('cap', 'roic_spread', S) : wait,
    !full ? '' : isNil(S.roic_spread) ? 'return on capital or its cost not on file' : !isNil(S.wacc) ? 'WACC ' + fmtNum(S.wacc * 100, 1) + '%'
      // which beta priced it when not the 5-year (fetch_valuation.wacc_beta, 2026-10-30)
      + (S.beta_src === 'peer' ? ' · peer beta' : S.beta_src === '1y' ? ' · 1-year beta' : '') : ''));
  let hs = '';
  if (full && !isNil(S.req_cagr) && !isNil(S.hurdle)) {
    hs = 'needs ' + fmtSigned(S.req_cagr, 1) + '%/yr vs ' + fmtSigned(S.req_cagr - S.hurdle, 1) + '% delivered (' + esc(S.hurdle_basis || '5y') + ')';
  } else if (full) hs = 'no reverse DCF: it needs positive free cash flow';
  out.push(tile('Hurdle', full ? cvCell('cap', 'hurdle', S) : wait, hs,
    'Required revenue growth over the next seven years minus what the company has actually compounded — positive = the price needs it to accelerate (the Markets ◆ Capital Hurdle column)'));
  let rv, rs = '', rwrap = false;
  const B = full ? cvBd(S) : S;
  if (!full) rv = wait;
  else if (!isNil(B.bd_official_l) || !isNil(B.bd_implied_l)) {
    rv = cvSafe(() => bdRatingHtml(B.bd_official_l, B.bd_split), '—') + ' <span class="muted">/</span> ' + cvSafe(() => bdRatingHtml(B.bd_implied_l), '—');
    /* 2026-10-07: the letter alone means little to a reader without the ladder in their
       head — lead the line with the notch count to the junk line ("3 notches above junk") */
    const bits = [cvSafe(() => cvJunkLine(B.bd_official_l, B.bd_implied_l), '')];
    if (!isNil(B.bd_gs_w)) bits.push(fmtNum(B.bd_gs_w, 0) + ' bp g-spread');
    if (B._bdVia) bits.push('filed under ' + esc(dispSym(B._bdVia)));
    rs = bits.filter(Boolean).join(' · ');
    rwrap = true;
  } else { rv = '<span class="muted">no priced bonds</span>'; rs = 'none on TradingView’s bond screener'; }
  out.push(tile('Official / Implied', rv, rs, 'The bond family’s official rating (S&P’s, else Moody’s, else Fitch), then the rating its bonds actually trade at (from spreads). Notches above junk = how many one-notch downgrades it would take to fall below BBB-, the investment-grade floor; “spreads say” gives the same count for the market-implied rating when it differs', rwrap));
  const d = S.days_to_earnings;
  let es = '';
  if (cvFin(d)) {
    const dt = new Date(Date.now() + d * 864e5);
    es = '≈ ' + dt.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }) + (S.earn_est ? ' · estimated' : '');
  }
  out.push(tile('Next earnings', isNil(d) ? '—' : cvSafe(() => fmtEarnDte(d, S), fmtInt(d)) + ' <span class="muted">days</span>', es));
  return out.join('');
}

/* returns strip — the Markets return columns' own renderers and heat, so a +12.3% here
   is shaded exactly as the 3M cell on Markets is */
function cvOneDay(S) {
  const sp = cvSpark();
  const a = sp && sp.series[S.symbol];
  if (!Array.isArray(a)) return null;
  const v = a.filter(cvFin);
  if (v.length < 2 || !v[v.length - 2]) return null;
  return (v[v.length - 1] / v[v.length - 2] - 1) * 100;
}
function cvStripHtml(S) {
  const m = (k, v, style, cls, tip) => `<div class="m${cls ? ' ' + cls : ''}"${style ? ` style="${style}"` : ''}${tip ? ` data-tip="${esc(tip)}"` : ''}><span class="k">${k}</span><span class="v">${v}</span></div>`;
  const ret = key => {
    const c = cvCol('perf', key);
    const v = S[key];
    const html = c && c.render ? cvSafe(() => c.render(v, S), '—') : fmtSignedPct(v);
    const st = c && c.heat ? heatStyle(v, c.heat[0], c.heat[1]) : '';
    return m(esc(c ? c.label : key), html, st);
  };
  const d1 = cvOneDay(S);
  const sp = cvSpark();
  const out = [
    m('Close' + (cvCcy(S) ? ' · ' + esc(cvCcy(S)) : ''), isNil(S.close) ? '—' : fmtNum(S.close, 2), '', 'close',
      sp && sp.as_of ? 'Last close — closes as of ' + sp.as_of : 'Last close'),
    m('1D', isNil(d1) ? '—' : fmtSignedPct(d1), isNil(d1) ? '' : heatStyle(d1, 0, 3), '', 'Last session’s change, from the two latest closes in the 126-session close file'),
    ...['r_1w', 'r_1m', 'r_3m', 'r_6m', 'ytd', 'r_1y'].map(ret),
    m('ATR %', cvCell('perf', 'atr_pct', S), '', '', 'ATR(14) as a % of price — the daily movement budget'),
    m('Beta', cvSafe(() => betaCell(S.beta_1y, S), '—'), '', '', ''),
  ];
  let range = '';
  if (cvFin(S.rng52w_pos)) {
    const p = Math.max(0, Math.min(100, S.rng52w_pos));
    const off = S.from_52w_high;
    const txt = !cvFin(off) ? '' : off >= -0.05 ? 'at the 52-week high' : fmtNum(Math.abs(off), 1) + '% off high';
    const hi = S.hi_52w, lo = S.lo_52w, c = S.close;
    if (cvFin(hi) && cvFin(lo) && cvFin(c) && hi > lo && lo > 0) {
      /* 2026-10-28: the range in prices, not only a position. Low and high at the ends, the close over the
         marker, both distances on the right (hi_52w / lo_52w from engine_rotation, same as ibd.json) */
      const up = (c / lo - 1) * 100;
      const upTxt = up < 0.05 ? 'at the 52-week low' : '+' + fmtNum(up, 1) + '% above low';
      const px = v => fmtNum(v, 2), pp = p.toFixed(1), ccy = cvCcy(S);
      const tip = `Trailing 52-week range from daily highs and lows (last 252 sessions)${ccy ? ', in ' + ccy : ''}. `
        + `The close ${px(c)} sits ${fmtNum(p, 0)}% of the way up from the low ${px(lo)} to the high ${px(hi)}`
        + (cvFin(off) ? `: ${fmtNum(Math.abs(off), 1)}% below the high, ${fmtNum(up, 1)}% above the low.` : '.');
      range = `<div class="cv-range r52" data-tip="${esc(tip)}">`
        + `<span class="k">52w low</span><div class="now"><span style="left:${pp}%;transform:translateX(-${pp}%)">${px(c)}</span></div>`
        + `<span class="k hi">52w high</span><span class="t"><span>${esc(txt)}</span><span>${esc(upTxt)}</span></span>`
        + `<span class="n">${px(lo)}</span><div class="bar"><b style="width:${pp}%"></b><i style="left:${pp}%"></i></div>`
        + `<span class="n hi">${px(hi)}</span></div>`;
    } else {
      range = `<div class="cv-range" data-tip="Where the close sits in its trailing 52-week range (0 = at the low, 100 = at the high) — ${fmtNum(p, 0)}"><span class="k">52w low</span><div class="bar"><i style="left:${p.toFixed(1)}%"></i></div><span class="k">high</span><span class="t">${esc(txt)}</span></div>`;
    }
  }
  return `<div class="cv-strip">${out.join('')}${range}</div>`;
}

/* ── the slim band (2026-11-28 revamp) ── one line in the sticky bar on every tab but Overview: name, ticker, close,
   1D, 1M, YTD, market cap, Fwd P/E, days to earnings and the momentum chip, each from the renderer the header uses;
   ▾ brings the full header back (remembered in this browser) */
function cvBandHtml(S) {
  const full = cvHaveFull();
  const sgn = (v, html) => `<b class="${v > 0 ? 'pos' : v < 0 ? 'neg' : ''}">${html}</b>`;
  const m = (k, v, tip) => `<span class="cv-bm"${tip ? ` data-tip="${esc(tip)}"` : ''}><i>${k}</i>${v}</span>`;
  const ret = (k, key) => {
    const c = cvCol('perf', key), v = S[key];
    return m(k, cvFin(v) ? sgn(v, cvSafe(() => (c && c.render ? c.render(v, S) : fmtSignedPct(v)), fmtSignedPct(v))) : '<b class="muted">—</b>',
      c && c.tip ? cvSafe(() => tipShort(c.tip), '') : '');
  };
  const d1 = cvOneDay(S), ccy = cvCcy(S), d = S.days_to_earnings, sp = cvSpark();
  const tier = cvStopped(S.symbol) ? null : cvSafe(() => momTier(S.mom_score, S.mom_bucket), null);
  return [
    `<span class="cv-bnm" title="${esc(S.name || '')}">${esc(cvShortName(S.name) || dispSym(S.symbol))}</span><span class="cv-tk">${esc(dispSym(S.symbol))}</span>${cvLsTag(S.symbol)}`,
    m(ccy ? esc(ccy) : 'Close', `<b>${isNil(S.close) ? '—' : fmtNum(S.close, 2)}</b>`, sp && sp.as_of ? 'Last close — closes as of ' + sp.as_of : 'Last close'),
    m('1D', isNil(d1) ? '<b class="muted">—</b>' : sgn(d1, fmtSignedPct(d1)), 'Last session’s change, from the two latest closes'),
    ret('1M', 'r_1m'), ret('YTD', 'ytd'),
    m('Mkt cap', `<b>${cvCell('perf', 'mcap', S)}</b>`),
    m('Fwd P/E', `<b>${full ? cvCell('fund', 'fwd_pe', S) : '…'}</b>`),
    m('Earnings', isNil(d) ? '<b>—</b>' : `<b>${cvSafe(() => fmtEarnDte(d, S), fmtInt(d))}</b><i>days</i>`, 'Days to the next earnings report' + (S.earn_est ? ' (an estimated date)' : '')),
    tier ? `<span class="chip ${tier[2]}" data-tip="${esc(cvSafe(() => momTitle(S.mom_score, tier, S.mom_sec, S.region, S.sector), ''))}">${esc(tier[1])} ${isNil(S.mom_score) ? '' : fmtNum(S.mom_score, 0)}</span>` : '',
    `<button type="button" class="cv-hdtog" data-cvhd aria-expanded="${CV.hdOpen ? 'true' : 'false'}" title="${CV.hdOpen ? 'Back to the slim band' : 'Show the full company header: key-stat tiles and the returns strip'} (remembered in this browser)">${CV.hdOpen ? '▴ slim' : '▾ full header'}</button>`,
  ].filter(Boolean).join('');
}
const cvHdCls = () => (CV.sec === 'overview' ? ' cv-onov cv-hdfull' : CV.hdOpen ? ' cv-hdfull' : '');
/* the sticky bar's height as --cv-toph on the layer: what sits sticky under it (the Charts pin bar) follows the band
   showing, hiding or wrapping; the scroll-to-pane maths measure .cv-top itself, band included */
function cvTopVar() {
  const el = CV.el, top = el && el.querySelector('.cv-top');
  if (!top) return;
  if (top.offsetHeight) el.style.setProperty('--cv-toph', top.offsetHeight + 'px');
  if (window.ResizeObserver && CV._rotEl !== top) {
    if (!CV._rot) CV._rot = new ResizeObserver(() => { const t = CV.el && CV.el.querySelector('.cv-top'); if (t && t.offsetHeight) CV.el.style.setProperty('--cv-toph', t.offsetHeight + 'px'); });
    else CV._rot.disconnect();
    CV._rot.observe(top);
    CV._rotEl = top;
  }
}
function cvHdSync() {
  const pg = CV.el && CV.el.querySelector('.cv-page');
  if (!pg) return;
  pg.classList.toggle('cv-onov', CV.sec === 'overview');
  pg.classList.toggle('cv-hdfull', CV.sec === 'overview' || !!CV.hdOpen);
  const b = CV.el.querySelector('[data-cvhd]');
  if (b) {
    b.setAttribute('aria-expanded', CV.hdOpen ? 'true' : 'false');
    b.textContent = CV.hdOpen ? '▴ slim' : '▾ full header';
    b.title = (CV.hdOpen ? 'Back to the slim band' : 'Show the full company header: key-stat tiles and the returns strip') + ' (remembered in this browser)';
  }
  cvTopVar();
}
/* ▾ / ▴ on the band: opening scrolls up to the header it brought back; closing keeps the reading place */
function cvHdToggle() {
  if (!CV.el) return;
  const pane = CV.el.querySelector(`[data-cvpane="${CV.sec}"]`), y0 = pane ? pane.getBoundingClientRect().top : 0;
  CV.hdOpen = !CV.hdOpen;
  cvLsSet(CV_LS_HD, CV.hdOpen ? '1' : null);
  cvHdSync();
  if (CV.hdOpen) CV.el.scrollTop = 0;
  else if (pane) { const dy = pane.getBoundingClientRect().top - y0; if (dy) CV.el.scrollTop = Math.max(0, CV.el.scrollTop + dy); }
}

/* ═════════════════════════════ 4. PEERS ═════════════════════════════
   Rule-based and editable (spec §4). Pool = the Markets rows minus the subject, minus
   every other line of the same company, minus the fungible duplicate lines (the same
   de-dupe the Markets boards apply). Cuts: Industry (TradingView industry string from
   valuation_models.json, all markets — the default) · Industry in the same market ·
   Sector in the same market · Business model (the valuation route). "Similar size only"
   keeps ¼×–4× the subject's USD market cap. A cut under 5 names drops the size filter,
   then falls to the next cut; at most 20 peers, the 20 nearest in size. */

function cvPeerEdits(sym) {
  try {
    const o = JSON.parse(cvLsGet(CV_LS_PEERS + sym) || 'null') || {};
    return { rm: Array.isArray(o.rm) ? o.rm : [], add: Array.isArray(o.add) ? o.add : [] };
  } catch (e) { return { rm: [], add: [] }; }
}
function cvPeerEditsSave(sym, ed) {
  cvLsSet(CV_LS_PEERS + sym, (ed.rm.length || ed.add.length) ? JSON.stringify(ed) : null);
}
/* everything a pick depends on besides the data: a pick made with the same key is the same pick */
const cvPickKey = S => JSON.stringify([S && S.symbol, CV.cut, !!CV.sizeOnly, cvLsGet(CV_LS_PEERS + (S && S.symbol))]);
/* ═══════ CO-MOVEMENT — who actually trades like this company (2026-09-25) ═══════
   TradingView's industry string is a weak peer key on its own. CoreWeave is filed under
   Packaged Software (it rents out GPU capacity), IREN under Financials, and Veeva sits in
   Health Care while its industry string is Packaged Software. An audit of the 9,057
   companies over $1B found two in three Industry sets pulled in a name from another
   cockpit sector, and the median residual correlation between a company and its Industry
   set was 0.08, against 0.47 for the 20 names it actually trades with.
   The read: each listing's daily log return over the sessions in spark.json, minus beta ×
   its OWN market's median move that day (Toyota net of Japan, Veeva net of the US), then
   the correlation of those residuals. Only listings in the same time-zone block are
   compared (closes hours apart are not the same day's news), and a series unchanged on
   more than a fifth of its days (suspended, stale) is left out. Computed in the browser
   once per block, in tens of milliseconds. */
const CV_TZ = {
  'United States': 'AM', Canada: 'AM',
  UK: 'EU', Germany: 'EU', France: 'EU', Switzerland: 'EU', Netherlands: 'EU', Italy: 'EU', Spain: 'EU',
  Sweden: 'EU', Denmark: 'EU', Norway: 'EU', Poland: 'EU', Finland: 'EU',
  Japan: 'AP', Korea: 'AP', Taiwan: 'AP', 'Hong Kong': 'AP', China: 'AP', Singapore: 'AP', Australia: 'AP', India: 'AP',
};
const CV_TZ_NAME = { AM: 'US and Canadian listings', EU: 'European listings', AP: 'Asia-Pacific listings' };
const CV_CO_CUTS = new Set(['comp', 'co']);     // ranked by co-movement, not by nearness in size
const CV_RHO_MIN = 0.15;                        // below this a "peer" is noise, not a competitor
const CV_RIV_MAX = 20;                          // build_company_packs.py RIV_MAX
const CV_RIV_TARGET = 6;                        // a shorter Competitors set is topped up from the industry set (RIV_TARGET):
                                                // enough rows for peer medians; at 12 the top-up put Aena and MTR beside Uber's 7 rivals
/* The companies that compete with S for business, best first: [[symbol, score]]. Built nightly from the
   business profiles' named competitors as a graph (build_company_packs.rival_lists: named 3, names it 2,
   +1 per in-sector second-degree vote, 2 to qualify). Without the packs: S's own named rivals only. */
function cvRivals(S) {
  if (CV_PK.ok) return CV_PK.riv.get(S.symbol) || [];
  const p = (typeof CMP_PROF !== 'undefined' && CMP_PROF.d && CMP_PROF.d.rows) ? CMP_PROF.d.rows[S.symbol] : null;
  return ((p && p.comp) || []).filter(c => Array.isArray(c) && c[1]).map(c => [c[1], 3]);
}
const cvBlock = r => CV_TZ[(r && r.region) || 'United States'] || null;
/* ONE SECTOR VOCABULARY FOR PEER MATCHING. Most Indian rows carry the exchange's own sector
   names (Capital Goods, Pharma & Healthcare, Oil & Gas…: 918 of 1,088 on 2026-09-25) while
   every other market, and the rest of India, uses the eleven GICS sectors. Compared raw,
   Reliance could never meet a refiner outside India. Peer matching reads them on the GICS
   axis; the tables still print the label the Markets tab prints. */
const CV_SEC_NORM = {
  'Capital Goods': 'Industrials', 'Construction & Infra': 'Industrials', 'Commercial Services': 'Industrials',
  'Transport & Logistics': 'Industrials', Chemicals: 'Materials', 'Metal & Mining': 'Materials',
  'Pharma & Healthcare': 'Health Care', 'Consumer & Retail': 'Consumer Discretionary', 'Auto & Ancillaries': 'Consumer Discretionary',
  FMCG: 'Consumer Staples', IT: 'Information Technology', Realty: 'Real Estate', 'Power & Utilities': 'Utilities',
  'Oil & Gas': 'Energy', Telecom: 'Communication Services', Media: 'Communication Services',
};
const cvSec = r => { const x = r && r.sector; return (x && CV_SEC_NORM[x]) || x || null; };
function cvMedian(a) {
  const x = Float64Array.from(a).sort(), n = x.length;
  return n ? (n % 2 ? x[(n - 1) >> 1] : (x[n / 2 - 1] + x[n / 2]) / 2) : 0;
}
function cvResid(block) {
  CV._res = CV._res || {};
  if (CV._res[block] !== undefined) return CV._res[block];
  const sp = cvSpark(), env = cvEnv();
  if (!sp || !env || !Array.isArray(sp.dates)) return null;        // not cached: the feed may still land
  const T = sp.dates.length - 1;
  if (T < 40) { CV._res[block] = null; return null; }
  const dd = (typeof dupData !== 'undefined' && dupData) || {};
  const byMkt = new Map();
  for (const row of env.rows) {
    if (cvBlock(row) !== block) continue;
    const a = sp.series[row.symbol];
    if (!Array.isArray(a) || a.length !== T + 1) continue;
    const r = new Float64Array(T);
    let zeros = 0, ok = true;
    for (let t = 0; t < T; t++) {
      const p0 = a[t], p1 = a[t + 1];
      if (!(p0 > 0 && p1 > 0)) { ok = false; break; }
      r[t] = Math.log(p1 / p0);
      if (Math.abs(r[t]) < 1e-12) zeros++;
    }
    if (!ok || zeros > 0.2 * T) continue;
    const mk = row.region || 'United States';
    if (!byMkt.has(mk)) byMkt.set(mk, []);
    byMkt.get(mk).push({ sym: row.symbol, r, dup: !!dd[row.symbol] });
  }
  const factor = list => {                         // the market's median move, day by day
    const m = new Float64Array(T), col = new Float64Array(list.length);
    for (let t = 0; t < T; t++) { for (let i = 0; i < list.length; i++) col[i] = list[i].r[t]; m[t] = cvMedian(col); }
    return m;
  };
  const pooled = [].concat(...byMkt.values()).filter(x => !x.dup);
  const blockF = pooled.length >= 20 ? factor(pooled) : null;
  const out = new Map();
  for (const [, list] of byMkt) {
    const own = list.filter(x => !x.dup);
    const m = own.length >= 20 ? factor(own) : blockF;  // a thin market is read against its block
    if (!m) continue;
    let mm = 0; for (let t = 0; t < T; t++) mm += m[t]; mm /= T;
    let vm = 0; for (let t = 0; t < T; t++) vm += (m[t] - mm) * (m[t] - mm);
    for (const x of list) {
      let rm = 0; for (let t = 0; t < T; t++) rm += x.r[t]; rm /= T;
      let cv = 0; for (let t = 0; t < T; t++) cv += (x.r[t] - rm) * (m[t] - mm);
      const beta = vm > 0 ? cv / vm : 0;
      const e = new Float32Array(T);
      let em = 0; for (let t = 0; t < T; t++) { e[t] = x.r[t] - beta * m[t]; em += e[t]; }
      em /= T;
      let ev = 0; for (let t = 0; t < T; t++) { e[t] -= em; ev += e[t] * e[t]; }
      if (!(ev > 0)) continue;
      const k = 1 / Math.sqrt(ev);
      for (let t = 0; t < T; t++) e[t] *= k;       // unit length: a dot product IS the correlation
      out.set(x.sym, e);
    }
  }
  CV._res[block] = out;
  return out;
}
/* sym -> correlation of residual daily moves with S, for every listing in S's block */
function cvRho(S) {
  if (CV_PK.ok) return CV_PK.rho.get(S.symbol) || null;                  // precomputed by build_company_packs.py (same maths)
  if (CV._rhoFor === S.symbol && CV._rhoMap) return CV._rhoMap;
  const bl = cvBlock(S), R = bl ? cvResid(bl) : null;
  const es = R && R.get(S.symbol);
  if (!es) return null;
  const out = new Map(), T = es.length;
  for (const [sym, e] of R) {
    if (sym === S.symbol) continue;
    let d = 0;
    for (let t = 0; t < T; t++) d += es[t] * e[t];
    out.set(sym, d);
  }
  CV._rhoFor = S.symbol; CV._rhoMap = out;
  return out;
}
/* one company, one row: share classes, preference lines and A/H pairs that slipped past the
   duplicate-line file (FWONA/FWONK, a common + preferred pair) collapse on the company name */
function cvNameKey(n) {
  CV._nk = CV._nk || new Map();
  if (CV._nk.has(n)) return CV._nk.get(n);
  const k = String(n || '').toLowerCase()
    .replace(/\b(class|series|cl)\s+[a-z0-9]+\b/g, ' ')
    .replace(/\b(pfd|pref|preference|preferred|ordinary|common|shares?|stock|adrs?|ads)\b/g, ' ')
    .replace(/\b(inc|incorporated|corp|corporation|co|ltd|limited|plc|ag|sa|nv|se|the|holdings?|group|company|companies)\b/g, ' ')
    .replace(/[^a-z0-9]+/g, '');
  const v = k.length >= 4 ? k : null;
  CV._nk.set(n, v);
  return v;
}
function cvDedupeKeys(rows) {
  const seen = new Set();
  return rows.filter(r => { const k = cvNameKey(r.name); if (!k) return true; if (seen.has(k)) return false; seen.add(k); return true; });
}
function cvMedRho(rho, rows) {
  if (!rho) return null;
  const v = rows.map(r => rho.get(r.symbol)).filter(cvFin);
  return v.length >= 3 ? cvMedian(v) : null;
}

function cvCutMatch(cut, S, r, vS) {
  const vR = cvVm(r.symbol);
  const sameMkt = (r.region || 'United States') === (S.region || 'United States');
  /* the Industry cuts also need the same cockpit SECTOR: TradingView's industry strings span
     sectors (Packaged Software holds Veeva in Health Care and Take-Two in Communication
     Services), and the cockpit's sector axis is the corrected one */
  const sameInd = !!(vS && vR && vS.industry && vS.industry === vR.industry) && !!cvSec(S) && cvSec(r) === cvSec(S);
  if (cut === 'ind') return sameInd;
  if (cut === 'indm') return sameInd && sameMkt;
  if (cut === 'secm') return !!cvSec(S) && cvSec(r) === cvSec(S) && sameMkt;
  if (cut === 'route') return !!(vS && vR && vS.route && vS.route === vR.route);
  /* Size class: any industry, any market; the size band does the cutting. TradingView's
     industry strings split the largest platforms four ways (GOOG and META in Internet
     Software/Services, MSFT and Tencent in Packaged Software, AMZN in Internet Retail). */
  if (cut === 'size') return true;
  return false;
}
/* an A+H pair that both qualify is ONE company: keep the line in the subject's market,
   else the bigger class — never both, or the peer median counts it twice */
function cvDedupeTwins(rows, S) {
  const keep = new Map(rows.map(r => [r.symbol, r]));
  const regS = S.region || 'United States';
  for (const r of rows) {
    const sp = cvSafe(() => splitOf(r), null);
    if (!sp || !keep.has(r.symbol)) continue;
    for (const t of (sp.twin || [])) {
      const o = keep.get(t);
      if (!o) continue;
      const rIn = (r.region || 'United States') === regS, oIn = (o.region || 'United States') === regS;
      const so = cvSafe(() => splitOf(o), null);
      const drop = rIn !== oIn ? (rIn ? t : r.symbol)
        : ((r.mcap || 0) * (sp.w_cap || 1) >= (o.mcap || 0) * ((so && so.w_cap) || 1) ? t : r.symbol);
      keep.delete(drop);
      if (drop === r.symbol) break;
    }
  }
  return rows.filter(r => keep.has(r.symbol));
}
const cvCutLabel = c => (CV_CUTS.find(x => x[0] === c) || [c, c])[1];
function cvPickPeers(S) {
  const env = cvEnv();
  const same = cvSameCompany(S);
  const dd = (typeof dupData !== 'undefined' && dupData) || {};
  const vS = cvVm(S.symbol);
  const kS = cvNameKey(S.name);
  const pool = env.rows.filter(r => r.symbol !== S.symbol && !same.has(r.symbol) && !dd[r.symbol] && r.name
    && !(kS && cvNameKey(r.name) === kS) && !cvStopped(r.symbol));      // stopped lines are nobody's peer (2026-11-11)
  const capS = _pos(S.mcap) ? S.mcap : null;
  const inBand = r => !!capS && _pos(r.mcap) && r.mcap >= capS / 4 && r.mcap <= capS * 4;
  const inWide = r => !!capS && _pos(r.mcap) && r.mcap >= capS / 10 && r.mcap <= capS * 10;
  const inWider = r => !!capS && _pos(r.mcap) && r.mcap >= capS / 30 && r.mcap <= capS * 30;
  const dist = r => (capS && _pos(r.mcap)) ? Math.abs(Math.log(r.mcap / capS)) : Infinity;
  const rho = cvRho(S);
  const byCut = {}, counts = {};
  for (const [c] of CV_CUTS) {
    if (c === 'riv') {                              // named rivals, best first, any size (cvRivals)
      const pm = new Map(pool.map(r => [r.symbol, r]));
      const all = cvDedupeTwins(cvDedupeKeys(cvRivals(S).map(x => pm.get(x[0])).filter(Boolean)), S).slice(0, CV_RIV_MAX);
      byCut.riv = { all, band: all };
      counts.riv = { all: all.length, band: all.length };
      continue;
    }
    if (CV_CO_CUTS.has(c)) {
      if (!rho) { byCut[c] = { all: [], band: [] }; counts[c] = { all: 0, band: 0 }; continue; }
      const indS = vS && vS.industry, scored = [];
      for (const r of pool) {
        const p = rho.get(r.symbol);
        if (p === undefined || p < CV_RHO_MIN) continue;
        let sc = p;
        if (c === 'comp') {                         // a nudge, not a gate: the market still ranks
          const ss = !!cvSec(S) && cvSec(r) === cvSec(S), vr = cvVm(r.symbol);
          if (ss) sc += 0.05;
          if (ss && indS && vr && vr.industry === indS) sc += 0.15;
        }
        scored.push([sc, r]);
      }
      scored.sort((x, y) => y[0] - x[0]);
      const top = arr => cvDedupeTwins(cvDedupeKeys(arr.map(x => x[1])), S).slice(0, 20);
      /* the band widens a step before it is dropped: a $4T company has few rivals within 10× */
      const all = top(scored), b10 = top(scored.filter(x => inWide(x[1])));
      const wide = b10.length >= 5 ? { rows: b10, lab: '1/10–10×' } : { rows: top(scored.filter(x => inWider(x[1]))), lab: '1/30–30×' };
      byCut[c] = { all, band: wide.rows, bandLab: wide.lab };
      counts[c] = { all: all.length, band: wide.rows.length };
      continue;
    }
    const all = cvDedupeTwins(pool.filter(r => cvCutMatch(c, S, r, vS)), S);
    const band = all.filter(inBand);
    byCut[c] = { all, band };
    counts[c] = { all: all.length, band: band.length };
  }
  /* THE DEFAULT. Trust the industry label unless the market rejects it: when the company's
     home-market industry peers trade with it at a median correlation under 0.25 and the
     co-movement set is solid (median 0.30 or more), Competitors leads; otherwise the
     sector-consistent Industry set does. Measured over 7,077 companies above $1B with five or
     more home-market industry peers: the median is 0.18 (Toyota 0.62, MRVL 0.62, JPM 0.39;
     CoreWeave 0.05, Tesla 0.05, Visa 0.08). */
  const nearest = arr => arr.slice().sort((x, y) => dist(x) - dist(y)).slice(0, 20);
  const labelSet = nearest(byCut.indm.band.length >= 5 ? byCut.indm.band : byCut.indm.all);
  const labelN = rho ? labelSet.filter(r => cvFin(rho.get(r.symbol))).length : 0;
  const labelRho = labelN >= 5 ? cvMedRho(rho, labelSet) : null;
  const compRows = byCut.comp.band.length >= 5 ? byCut.comp.band : byCut.comp.all;
  const compRho = compRows.length >= 5 ? cvMedRho(rho, compRows) : null;
  const compOk = compRho !== null && compRho >= 0.30;
  /* …and the names that trade with it must look like competitors: at least 30% from its own
     sector. Tesla's co-movers in 2026 are chip stocks (QCOM, AMD, NVDA) — a trade, not rivals,
     so its default stays the automakers and the page points at Trades with instead. */
  const compSameSec = compRows.length ? compRows.filter(r => cvSec(r) === cvSec(S)).length / compRows.length : 0;
  const rejected = compOk && labelRho !== null && labelRho < 0.25;
  let dflt;
  if (rejected && compSameSec >= 0.3) dflt = 'comp';
  else if (byCut.ind.all.length >= 5) dflt = 'ind';
  else dflt = compOk ? 'comp' : 'ind';
  /* COMPETITORS LEAD (2026-10-28, owner: "the goal is competitor analysis — companies competing with it
     for business, not companies similar to its size"). Whenever a company has a named rival in the pool,
     the default is the rival set; the rule above then only picks the set that tops it up to
     CV_RIV_TARGET, and leads on its own where no rival is named. */
  const wantRiv = CV.cut === 'riv' || (!CV.cut && byCut.riv.all.length > 0);
  const want = wantRiv ? 'riv' : (CV.cut || dflt);
  const base = wantRiv ? dflt : want;
  /* 'size' is chosen explicitly, never fallen into: without its band it is the whole universe */
  const seq = [base, ...['comp', 'ind', 'indm', 'secm', 'route'].filter(c => c !== base)];
  let pick = null;
  for (const c of seq) {
    if (CV.sizeOnly && capS && byCut[c].band.length >= 5) { pick = { cut: c, size: true, rows: byCut[c].band, bandLab: byCut[c].bandLab }; break; }
    if (byCut[c].all.length >= 5) { pick = { cut: c, size: c === 'size', rows: byCut[c].all }; break; }
  }
  if (!pick) {
    const c = seq.reduce((bst, x) => (byCut[x].all.length > byCut[bst].all.length ? x : bst), base);
    pick = { cut: c, size: false, rows: byCut[c].all };
  }
  let fillPick = null;                              // the set that tops a short Competitors list up
  if (wantRiv && byCut.riv.all.length) {
    fillPick = pick;
    pick = { cut: 'riv', size: false, rows: byCut.riv.all };
  }
  const co = CV_CO_CUTS.has(pick.cut);
  let note = '';
  if (pick.cut !== want) {
    note = `${cvCutLabel(want)} has only ${counts[want].all} peer${counts[want].all === 1 ? '' : 's'}`
      + (CV_CO_CUTS.has(want) && !rho ? ' (this listing has no clean six-month price history to read co-movement from)' : '')
      + ` — showing ${cvCutLabel(pick.cut)} instead.`;
  } else if (CV.sizeOnly && !pick.size && capS && pick.cut !== 'size' && pick.cut !== 'riv') {
    note = `Only ${counts[want].band} within ${co ? '1/30–30×' : '¼–4×'} its market cap, so the size filter is off for this set.`
      + (!co && counts.size && counts.size.band >= 5 ? ' The Size class chip compares it with companies its own size in any industry.' : '');
  }
  /* say why this set leads when nobody picked one */
  let why = '', whyOk = '';
  if (!CV.cut && pick.cut === 'comp' && labelRho !== null) {
    why = `Its TradingView industry (${(vS && vS.industry) || 'unlabelled'}) barely trades with it: its home-market industry peers move with it at a median correlation of ${fmtNum(labelRho, 2)}, against ${fmtNum(compRho, 2)} for these co-movers.`;
  } else if (!CV.cut && pick.cut === 'comp' && byCut.ind.all.length < 5) {
    const k = byCut.ind.all.length;
    why = `${k === 0 ? 'No other company shares' : k === 1 ? 'Only one other company shares' : 'Only ' + k + ' other companies share'} its industry (${(vS && vS.industry) || 'unlabelled'}) and sector, so this set is ranked by how closely companies trade with it.`;
  } else if (!CV.cut && pick.cut === 'ind' && rejected) {
    const names = compRows.slice(0, 4).map(r => dispSym(r.symbol)).join(', ');
    why = `Its industry peers barely trade with it (median correlation ${fmtNum(labelRho, 2)}). The names that do sit mostly in other sectors (${names}…), so they are shown under Trades with rather than as competitors.`;
  } else if (!CV.cut && pick.cut === 'ind' && labelRho !== null && labelRho >= 0.25) {
    whyOk = `The industry label holds: its home-market industry peers move with it at a median correlation of ${fmtNum(labelRho, 2)}.`;
  }
  const ed = cvPeerEdits(S.symbol);
  const rm = new Set(ed.rm);
  let auto = pick.rows.filter(r => !rm.has(r.symbol));
  const riv = pick.cut === 'riv';
  const trimmed = !co && !riv && auto.length > 20;
  if (!co && !riv) auto = cvDedupeKeys(auto.slice().sort((x, y) => dist(x) - dist(y))).slice(0, 20);
  /* a short Competitors list is topped up from the set the old rule picks, the way that set is shown */
  let fill = [];
  if (riv && fillPick && auto.length < CV_RIV_TARGET) {
    let f = fillPick.rows.filter(r => !rm.has(r.symbol));
    if (!CV_CO_CUTS.has(fillPick.cut)) f = cvDedupeKeys(f.slice().sort((x, y) => dist(x) - dist(y))).slice(0, 20);
    const have = new Set(auto.map(r => r.symbol)), keys = new Set(auto.map(r => cvNameKey(r.name)).filter(Boolean));
    fill = f.filter(r => !have.has(r.symbol) && !keys.has(cvNameKey(r.name))).slice(0, CV_RIV_TARGET - auto.length);
  }
  const nRiv = riv ? auto.length : 0;
  auto = auto.concat(fill);
  if (!CV.cut && riv) {
    why = `The companies that compete with it for business, from business profiles: the rivals it names, the companies that name it, and the rivals two or more of those share in its sector — any size, any market.`
      + (fill.length ? ` ${nRiv} ${nRiv === 1 ? 'is' : 'are'} named, so ${fill.length} from ${cvCutLabel(fillPick.cut)} nearest in size top the set up.` : '');
  }
  const idx = cvIndex();
  const inAuto = new Set(auto.map(r => r.symbol));
  const added = ed.add.map(s => idx.get(s))
    .filter(r => r && r.symbol !== S.symbol && !same.has(r.symbol) && !inAuto.has(r.symbol) && !rm.has(r.symbol));
  return {
    S, cut: pick.cut, want, size: pick.size, bandLab: pick.bandLab, note, why, whyOk, counts, trimmed, rho,
    nRiv, fill: fill.map(r => r.symbol), fillCut: fill.length ? fillPick.cut : null,
    removed: ed.rm.filter(s => idx.has(s)), added: added.map(r => r.symbol),
    rows: [...auto, ...added], same,
  };
}
function cvPeerLineHtml(P) {
  const S = P.S;
  const co = CV_CO_CUTS.has(P.cut);
  const what = P.cut === 'riv' ? 'Competitors' : P.cut === 'comp' ? 'Sector co-movers' : P.cut === 'co' ? 'Trades with'
    : (P.cut === 'ind' || P.cut === 'indm') ? (cvIndustry(S) || 'Industry') + (S.sector ? ' within ' + S.sector : '')
    : P.cut === 'secm' ? (S.sector || 'Sector') : P.cut === 'size' ? 'Similar size, any industry'
    : (cvRouteName(cvRoute(S)) || 'Same') + ' business model';
  const where = co ? (CV_TZ_NAME[cvBlock(S)] || 'same time zone')
    : (P.cut === 'indm' || P.cut === 'secm') ? 'in ' + (S.region || 'United States') : 'worldwide';
  const n = P.rows.length;
  const size = P.size ? (co ? `within ${P.bandLab || '1/10–10×'} its market cap` : 'within ¼–4× its market cap') : 'of any size';
  const how = P.cut === 'riv' ? `: ${P.nRiv} named as rivals in business profiles`
      + ((P.fill && P.fill.length) ? ` + ${P.fill.length} from ${cvCutLabel(P.fillCut)} nearest in size` : '')
    : P.cut === 'comp' ? ', ranked by how closely each trades with it, nudged toward its own industry and sector'
    : P.cut === 'co' ? ', the names whose daily moves track it most closely' : '';
  const bits = [`<b>${esc(what)}</b>`, `${n} peer${n === 1 ? '' : 's'} ${size}${P.trimmed ? ' (the 20 nearest in size)' : ''}${how}`, where];
  const ed = [];
  if (P.removed.length) ed.push(`${P.removed.length} removed by you`);
  if (P.added.length) ed.push(`${P.added.length} added by you`);
  let rhoLine = '';
  if (P.rho && P.rows.length) {
    const xs = P.rows.map(r => [r, P.rho.get(r.symbol)]).filter(x => cvFin(x[1]));
    if (xs.length) {
      if (co) xs.sort((x, y) => y[1] - x[1]);
      rhoLine = `<div class="cv-rholine" data-tip="Correlation of daily moves over the last six months, after taking out each listing’s own market move — 1 = moves in lockstep, 0 = unrelated. Only listings in the same time-zone block can be compared.">Trades with it: `
        + xs.slice(0, 12).map(([r, p]) => `<a data-cvgo="${esc(r.symbol)}">${esc(dispSym(r.symbol))}</a> <b>${fmtNum(p, 2)}</b>`).join(' · ')
        + (xs.length > 12 ? ` <span class="muted">· ${xs.length - 12} more</span>` : '') + '</div>';
    }
  }
  /* one visible line (2026-11-28 revamp): why this set leads and who trades with it fold behind + on the same line */
  const more = (P.why ? `<div class="cv-why">${esc(P.why)}</div>` : '') + (P.whyOk ? `<div class="cv-whyok">${esc(P.whyOk)}</div>` : '') + rhoLine;
  const lab = (P.why || P.whyOk) ? 'Why these peers' + (rhoLine ? ' · who trades with it' : '') : 'Who trades with it';
  const fold = !more ? '' : (typeof finMore === 'function' ? finMore('cv-pmore', lab, more)
    : `<details class="cv-more"><summary>${lab}</summary><div class="cv-more-b">${more}</div></details>`).replace('<details class="cv-more"', '<details class="cv-more cv-pmore"');
  return bits.join(' · ') + (ed.length ? ` · <span class="muted">${ed.join(', ')}</span>` : '')
    + (P.note ? ` <span class="warn">— ${esc(P.note)}</span>` : '') + fold;
}

/* ── peer medians, ranks and the winner mark ──────────────────────────────────
   Direction = which way is better for the column. The cockpit's own shading already
   encodes it for most columns (a heat span's sign; a within-sector percentile that is
   oriented "100 = attractive"), and the explicit map below pins every column whose
   direction is not obvious or where the heat is absent. 0 = no better direction (size
   of the debt stack, beta, WACC): the median prints, no rank. */
const CV_DIR = {
  mcap: 1, ff_wt: 1, ff_wt_sec: 1, avg_val20: 1,
  mom_score: 1, mom_sec: 1, accel: 1, rs_sec_1m: 1, rs_reg_1m: 1, rng52w_pos: 1, from_52w_high: 1, vs50d: 1, atr_pct: -1,
  q_score: 1, v_score: 1, g_score: 1, garp: 1, f_score: 1, fcf_conv: 1, fcf_yield: 1, ret_val: 1, shy: 1,
  rev_g: 1, rev_accel: 1, gross_margin: 1, op_margin: 1, opm_delta: 1, eps_g: 1, surprise: 1,
  fwd_pe: -1, pe: -1, peg: -1, ebit_ev: 1, ev_s: -1, nd_ebitda: -1, de: -1,
  roic_spread: 1, implied_x: -1, ev_ebitda_now: -1, x_vs_now: -1, req_cagr: -1, hurdle: -1, implied_g: -1, fdep: 1,
  accruals: -1, ocf_ebitda: 1, goodwill_pct: -1, equity_assets: 1, dso: -1, dio: -1, cod_eff: -1, debt_raised_pct: -1, asset_turn: 1,
  bd_official_l: -1, bd_implied_l: -1, bd_gap: -1, bd_gs_w: -1, bd_gs_10y: -1, bd_ytw_w: -1, bd_out_dist: -1, bd_chg_v: 1,
  vm_implied: -1, vm_delivered: 1, vm_hurdle: -1, vm_h_pct: -1,
  vm_ddm_g_impl: -1, vm_dps_g5: 1, vm_div_hurdle: -1, vm_g_sust: 1, vm_div_yield: 1,
  vm_b_impl: -1, vm_b_del: 1, vm_roe_hurdle: -1, vm_b_mult: -1,
  vm_pe_norm: -1, vm_norm_prem: -1, vm_ev_ebitda_n5: -1, vm_n5_prem: -1,
  vm_mult_own: -1, vm_mult_prem: -1, vm_gvm: 1, vm_peg_g_impl: -1, vm_eps_g_fwd: 1, vm_peg_hurdle: -1,
  vm_epv_ev: 1, vm_growth_share: -1, vm_graham_g_impl: -1, vm_eps_g5: 1, vm_graham_hurdle: -1,
  vm_cap_years: -1, vm_roic_spread: 1, vm_floor_pct: 1,
};
/* median only, no rank */
const CV_NORANK = new Set(['beta_1y', 'wacc', 'capex_int', 'bd_px_w', 'bd_px_min', 'bd_out', 'bd_n',
  'vm_peer_pe', 'vm_mult_peer', 'vm_cycle_pos']);
/* neither: prices in different currencies, share counts, dates, words — and every
   consensus / fair-value column, which this view never summarises or ranks */
const CV_NOSTAT = new Set(['symbol', 'name', 'sector', 'close', 'avg_vol20', 'days_to_earnings',
  'upside', 'rating', 'vm_fv', 'vm_up', 'bd_last_date', 'bd_t', 'bd_mkt', 'bd_down_90']);
/* multiples: a zero or negative print is a loss, not a cheap stock */
const CV_POS_ONLY = new Set(['fwd_pe', 'pe', 'peg', 'ev_s', 'ev_ebitda_now', 'implied_x', 'vm_pe_norm', 'vm_mult_own',
  'vm_b_mult', 'vm_ev_ebitda_n5', 'vm_peer_pe', 'vm_mult_peer']);
const CV_RATING = new Set(['bd_official_l', 'bd_implied_l']);
/* ◇ Models in Auto runs every row on its own lens — eight units in one column — so
   the generic Implied / Delivered / Hurdle / H %ile pair is only summarised when one
   lens is forced on every row (the default here: the subject's own routed lens) */
const CV_AUTO_ONLY = new Set(['vm_implied', 'vm_delivered', 'vm_hurdle', 'vm_h_pct']);

function cvPctDir(pk, k) {
  CV._pd = CV._pd || {};
  const key = k + '|' + pk;
  if (key in CV._pd) return CV._pd[key];
  if (CV_PK.ok && CV_PK.idx.pctdir && (pk + '|' + k) in CV_PK.idx.pctdir) return (CV._pd[key] = CV_PK.idx.pctdir[pk + '|' + k]);
  const env = cvEnv();
  const pts = [];
  if (env) for (const r of env.rows) { const v = r[k], p = r[pk]; if (cvFin(v) && cvFin(p)) pts.push([v, p]); }
  let d = 0;
  if (pts.length >= 30) {
    pts.sort((a, b) => a[0] - b[0]);
    const n = pts.length, mi = (n - 1) / 2, mp = pts.reduce((s, x) => s + x[1], 0) / n;
    let c = 0;
    for (let i = 0; i < n; i++) c += (i - mi) * (pts[i][1] - mp);
    d = c > 0 ? 1 : c < 0 ? -1 : 0;
  }
  CV._pd[key] = d;
  return d;
}
function cvDir(col) {
  const k = col.key;
  if (k in CV_DIR) return CV_DIR[k];
  if (CV_NORANK.has(k)) return 0;
  if (Array.isArray(col.heat)) return col.heat[1] < 0 ? -1 : 1;
  if (col.heatPct) { const d = cvPctDir(col.heatPct, k); if (d) return d; }
  if (/^(r_\d|ytd)/.test(k)) return 1;
  return 0;
}
function cvStatable(col, face) {
  const k = col.key;
  if (CV_NOSTAT.has(k)) return false;
  if (col.identity && !['mcap', 'ff_wt', 'ff_wt_sec', 'avg_val20'].includes(k)) return false;
  if (face === 'val' && CV_AUTO_ONLY.has(k) && CV._lensNow === 'auto') return false;
  return true;
}
function cvVal(col, r) {
  const k = col.key;
  if (CV_RATING.has(k)) return cvSafe(() => bdRank(r[k]), null);
  const v = r[k];
  if (!cvFin(v)) return null;
  if (CV_POS_ONLY.has(k) && v <= 0) return null;
  return v;
}
function cvMedian(a) {
  if (!a.length) return null;
  const s = a.slice().sort((x, y) => x - y), m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}
/* {med, rank, n, dir, best:Set(sym)} for one column over subject + peers; null when the
   column is not a number this view summarises */
function cvStat(col, face, S, peers) {
  if (!cvStatable(col, face)) return null;
  const vs = cvVal(col, S);
  const pv = [];
  for (const p of peers) { const v = cvVal(col, p); if (v !== null) pv.push([p.symbol, v]); }
  if (vs === null && !pv.length) return null;
  const med = pv.length ? cvMedian(pv.map(x => x[1])) : null;
  const dir = cvDir(col);
  let rank = null, n = null;
  const best = new Set();
  if (dir) {
    const all = (vs === null ? [] : [[S.symbol, vs]]).concat(pv);
    n = all.length;
    if (vs !== null) rank = 1 + pv.filter(x => (dir > 0 ? x[1] > vs : x[1] < vs)).length;
    if (all.length >= 2) {
      const bv = all.reduce((b, x) => (b === null || (dir > 0 ? x[1] > b : x[1] < b) ? x[1] : b), null);
      for (const x of all) if (x[1] === bv) best.add(x[0]);
    }
  }
  return { med, rank, n, dir, best, nPeers: pv.length, vs };
}
/* the median printed through the column's OWN renderer (so a median P/E reads 21.4×
   and a median return +3.2%), on a neutral stand-in row, with every hover the renderer
   wrote for a real company stripped off */
function cvStrip(h) {
  return String(h).replace(/\s(data-tip|title|data-dcf)="[^"]*"/g, '').replace(/class="dcflink"/g, '');
}
function cvMedHtml(col, med, S) {
  if (med === null || med === undefined) return '<span class="muted">—</span>';
  const k = col.key;
  if (CV_RATING.has(k)) {
    const l = (typeof BD_LADDER !== 'undefined') ? BD_LADDER[Math.max(0, Math.min(BD_LADDER.length - 1, Math.round(med)))] : null;
    return l ? cvStrip(cvSafe(() => col.render(l, {}), esc(l))) : '—';
  }
  const p = { symbol: '', name: '', region: S.region, sector: S.sector, market: S.market, vm_lens: S.vm_lens, vm_tier: S.vm_tier };
  p[k] = med;
  let h = col.render ? cvSafe(() => col.render(med, p), null) : null;
  if (h === null || h === undefined || h === '' || /^\s*—\s*$/.test(h)) {
    const a = Math.abs(med);
    h = fmtNum(med, a >= 100 ? 0 : a >= 10 ? 1 : 2);
  }
  return cvStrip(h);
}
function cvRankHtml(st, col) {
  if (!st || !st.dir) return '<span class="muted">·</span>';
  if (st.rank === null) return '<span class="muted">—</span>';
  const better = st.dir > 0 ? 'higher is better' : 'lower is better';
  return `<span class="cv-rk${st.rank === 1 ? ' top' : ''}" data-tip="${esc(`Rank ${st.rank} of ${st.n} (this company + peers with a value), 1 = best · ${col.label}: ${better}`)}">${st.rank}<span class="of">/${st.n}</span></span>`;
}

/* ── the face table: the Markets column arrays, rendered cell-for-cell the way
   renderTable renders them (same td classes, same heatStyle fills, same clip, same
   gate bands, the same ★ / ⚠ playbook marks), on the subject + its peers, with two
   footer rows: Peer median (excludes the subject) and Rank (1 = best). ── */
const CV_PB = { perf: 'rotation', fund: 'rotation_fund', cap: 'rotation_val', bonds: 'rotation_bonds', val: 'rotation' };
function cvLensSel(S) { return CV.lens || (cvVm(S.symbol) || {}).lens_auto || 'auto'; }
function cvFaceCols(face, S) {
  const all = face === 'val' ? cvSafe(() => rotModelCols(cvLensSel(S)), []) : cvSafe(() => cvFaceArray(face), []);
  const hidden = cvSafe(() => hiddenColsFor('rotation'), new Set()) || new Set();
  let cols = all.filter(c => !hidden.has(c.key));      // the columns you hid on Markets stay hidden here
  if (!cols.length) cols = all;
  if (face === 'perf') cols = cvSafe(() => applyTabGates(all, cols, 'rotation'), cols);
  return cols;
}
/* ◇ Models: the lens is stamped on COPIES of the rows through mergeValModels itself, so
   the Markets rows keep whatever lens the Markets picker set */
function cvLensRows(rows, L) {
  const copies = rows.map(r => Object.assign({}, r));
  const prev = state.valModel;
  if (CV_PK.ok && L && L !== 'auto' && !CV_PK.vmFull && (typeof vmData === 'undefined' || vmData === undefined)) {
    /* a forced lens ranks its hurdle within route × market across the WHOLE universe (vmHpctMap); the pack holds
       only this page's rows, so the full feed is fetched once in the background and the table repainted */
    CV_PK.vmFull = true;
    cvSafe(() => loadValModels().then(() => { if (CV.open) cvRepaintTable(); }));
  }
  try { state.valModel = L || 'auto'; cvScoped(() => mergeValModels({ rows: copies })); } catch (e) { /* payload missing: the cells show — */ }
  finally { state.valModel = prev; }
  return copies;
}
function cvFaceRows(face, rows, S) {
  CV._lensNow = face === 'val' ? cvLensSel(S) : null;
  if (face !== 'val') return rows;
  return cvLensRows(rows, cvLensSel(S));
}
function cvSortVal(col, r) {
  const k = col.key;
  if (CV_RATING.has(k)) return cvSafe(() => bdRank(r[k]), null);
  let v = r[k];
  if (col.sortVal) v = cvSafe(() => col.sortVal(v, r), v);
  return v;
}
function cvSortPeers(peers, cols) {
  const s = CV.sort;
  const col = cols.find(c => c.key === s.key) || cols.find(c => c.key === 'mcap');
  if (!col) return peers;
  const dir = s.dir === 'asc' ? 1 : -1;
  return peers.slice().sort((a, b) => {
    const va = cvSortVal(col, a), vb = cvSortVal(col, b);
    const na = isNil(va) || va === '', nb = isNil(vb) || vb === '';
    if (na && nb) return 0;
    if (na) return 1;
    if (nb) return -1;
    if (typeof va === 'number' && typeof vb === 'number') return (va - vb) * dir;
    if (typeof va === 'boolean' || typeof vb === 'boolean') return (Number(va) - Number(vb)) * dir;
    return String(va).localeCompare(String(vb)) * dir;
  });
}
function cvThHtml(col, ci, stickyN, pb) {
  const isSorted = col.key === CV.sort.key;
  const arrow = isSorted ? `<span class="arrow">${CV.sort.dir === 'asc' ? '▲' : '▼'}</span>` : '';
  const cls = [col.num ? 'num' : '', isSorted ? 'sorted' : '', col.hideNarrow ? 'col-hide-narrow' : '',
    ci < stickyN ? 'sticky-c' : '', col.gate ? `gate-start gate-${col.gate}` : ''].filter(Boolean).join(' ');
  const gt = (typeof GATE_TIP !== 'undefined' && GATE_TIP[col.gate]) || ((col.gateLabel || '') + ' band');
  const band = col.gate ? `<span class="gate-tag" data-tip="${esc(gt)}">${esc(col.gateLabel || '')}</span>` : '';
  const use = pb && (pb.use || []).includes(col.key), avoid = pb && (pb.avoid || []).includes(col.key);
  const mark = use ? `<span class="pb-star" data-tip="★ Recommended filter for this tab. ${esc(tipShort(pb.why || ''))}">★</span>`
    : avoid ? `<span class="pb-warn" data-tip="⚠ No measured edge — do not screen on this. ${esc(tipShort(pb.avoidWhy || ''))}">⚠</span>` : '';
  return `<th class="${cls}" data-cvsort="${esc(col.key)}">${band}${mark}${esc(col.label)}${arrow}` +
    `<span class="info" data-tip="${esc(tipShort(col.tip || ''))}">ⓘ</span></th>`;
}
/* ONE CELL, exactly as renderTable builds it (app.js renderTable → renderRow) */
function cvTdHtml(col, row, ci, stickyN, extra, tail) {
  const v = row[col.key];
  const cls = [col.num ? 'num' : '', col.tdClass || '', col.hideNarrow ? 'col-hide-narrow' : '',
    ci < stickyN ? 'sticky-c' : '', col.gate ? `gate-start gate-${col.gate}` : '',
    col.cellClass ? (cvSafe(() => col.cellClass(v, row), '') || '') : '', extra || ''].filter(Boolean).join(' ');
  let html = col.render ? cvSafe(() => col.render(v, row), '—') : (isNil(v) ? '—' : esc(v));
  let style = '';
  if (col.heat) style = heatStyle(v, col.heat[0], col.heat[1]);
  else if (col.heatPct) style = heatStyle(row[col.heatPct], 50, 50);
  if (col.clip && html !== '') html = `<span class="clip" title="${esc(isNil(v) ? '' : v)}">${html}</span>`;
  return `<td class="${cls}"${style ? ` style="${style}"` : ''}>${html}${tail || ''}</td>`;
}
/* o (2026-11-28 revamp — the Peers matrix's row options, one state with the Summary face): {pins, rows: 'all' | 'pins',
   byMkt, foldM, sortCol, sortDir}. Group by market segments the rows by country, home market first; a country with
   two or more peers closes with its median row (peers only; text green/red when that median would sit in the top or
   bottom third of the whole set; a click folds the country). Pinned only keeps this company and its pinned peers.
   The footer rows stay the whole set's: Peer median and Rank. */
function cvTableHtml(face, cols, S, peers, stats, o) {
  o = o || {};
  let stickyN = 0;
  while (stickyN < cols.length && cols[stickyN].identity) stickyN++;
  if (!stickyN && cols.length) stickyN = 1;
  const pb = (typeof PLAYBOOK !== 'undefined' && PLAYBOOK[CV_PB[face]]) || null;
  const pins = o.pins || [], pinOk = typeof cmpTogglePin === 'function';
  const maxPin = typeof CMP_MAXPIN !== 'undefined' ? CMP_MAXPIN : 5, pinFull = pins.length >= maxPin;
  const head = `<th class="cv-ctl sticky-c" title="${pinOk ? '○ pins a peer (lit up on Charts, lined up by Pinned only) · ' : ''}✕ removes a peer from this set"></th>` + cols.map((c, i) => cvThHtml(c, i, stickyN, pb)).join('');
  const added = new Set((CV.peers && CV.peers.added) || []);
  const rowHtml = (r, self, g0, ct) => {
    const tds = cols.map((c, i) => {
      const st = stats[c.key];
      const win = st && st.best && st.best.has(r.symbol) ? 'cv-win' : '';
      const tail = c.key !== 'symbol' ? '' : (self ? '<span class="cv-selftag">this company</span>' : '') + cvLsTag(r.symbol)
        + (ct ? `<span class="cv-ct" title="Its market — the only peer from there">${esc(ct)}</span>` : '');
      return cvTdHtml(c, r, i, stickyN, win, tail);
    }).join('');
    const pi = pins.indexOf(r.symbol);
    const pinB = !pinOk ? '' : `<button type="button" class="cv-pinb${pi >= 0 ? ' on' : ''}" data-cmp-pinrow="${esc(r.symbol)}"${pi < 0 && pinFull ? ' disabled' : ''} aria-label="${pi >= 0 ? 'Unpin' : 'Pin'} ${esc(dispSym(r.symbol))}" title="${pi >= 0 ? 'Pinned — lit up on Charts · click to unpin' : pinFull ? maxPin + ' pinned — unpin one first' : 'Pin — lights it up on Charts; Pinned only lines the pins up'}"></button>`;
    const ctl = self ? '<td class="cv-ctl sticky-c"></td>'
      : `<td class="cv-ctl sticky-c">${pinB}<button type="button" class="cv-rm" data-cvrm="${esc(r.symbol)}" title="Remove ${esc(dispSym(r.symbol))} from this peer set (remembered for this company in this browser)">✕</button></td>`;
    const pc = pi >= 0 && typeof cmpColorOf === 'function' ? cvSafe(() => cmpColorOf(r.symbol), null) : null;
    const cls = [self ? 'cv-self' : '', added.has(r.symbol) ? 'cv-add' : '', pi >= 0 ? 'cv-pinned' : '', g0 ? 'cv-g0' : ''].filter(Boolean).join(' ');
    return `<tr class="${cls}" data-sym="${esc(r.symbol)}"${pc ? ` style="--c:${pc}"` : ''}>${ctl}${tds}</tr>`;
  };
  const footCls = (c, i) => [c.num ? 'num' : '', c.hideNarrow ? 'col-hide-narrow' : '', i < stickyN ? 'sticky-c' : '', c.gate ? `gate-start gate-${c.gate}` : ''].filter(Boolean).join(' ');
  const foot = (kind) => {
    const tds = cols.map((c, i) => {
      let h = '';
      if (c.key === 'symbol') h = `<span class="flab">${kind === 'med' ? 'Peer median' : 'Rank'}</span>`;
      else if (c.key === 'name') h = kind === 'med'
        ? `<span class="muted">${peers.length} peer${peers.length === 1 ? '' : 's'}, excluding this company</span>`
        : `<span class="muted">of this company + peers, 1 = best</span>`;
      else if (stats[c.key]) h = kind === 'med' ? cvMedHtml(c, stats[c.key].med, S) : cvRankHtml(stats[c.key], c);
      return `<td class="${footCls(c, i)}">${h}</td>`;
    }).join('');
    return `<tr class="cv-foot cv-${kind}"><td class="cv-ctl sticky-c"></td>${tds}</tr>`;
  };
  /* where a country's median would sit among this company + all its peers: green top third, red bottom third */
  const setV = {};
  const tone = (c, med) => {
    const st = stats[c.key];
    if (!st || !st.dir) return '';
    const all = setV[c.key] || (setV[c.key] = [S, ...peers].map(r => cvVal(c, r)).filter(v => v !== null));
    if (all.length < 4) return '';
    const better = all.filter(x => (st.dir > 0 ? x > med : x < med)).length, p = (all.length - better) / all.length;
    return p >= 2 / 3 ? 'cv-up' : p <= 1 / 3 ? 'cv-dn' : '';
  };
  const medRow = (k, ps, folded, g0) => {
    const tds = cols.map((c, i) => {
      let h = '', at = '';
      if (c.key === 'symbol') {
        h = `<span class="cv-gk">${folded ? '▸' : '▴'} ${esc(k || '—')}</span>`;
        at = ` data-h2h-foldm="${esc(k)}" title="${folded ? 'Show' : 'Fold'} ${esc(k || 'this market')}’s companies — its median stays"`;
      } else if (c.key === 'name') h = `<span class="muted">median · ${ps.length} peers${folded ? ' · folded' : ''}</span>`;
      else if (stats[c.key]) {
        const vs = ps.map(r => cvVal(c, r)).filter(v => v !== null);
        if (vs.length) { const med = cvMedian(vs); h = `<span class="${tone(c, med)}">${cvMedHtml(c, med, S)}</span>`; }
        else h = '<span class="muted">—</span>';
      }
      return `<td class="${footCls(c, i)}"${at}>${h}</td>`;
    }).join('');
    return `<tr class="cv-foot cv-gmed${g0 ? ' cv-g0' : ''}"><td class="cv-ctl sticky-c"></td>${tds}</tr>`;
  };
  const shown = o.rows === 'pins' ? peers.filter(p => pins.includes(p.symbol)) : peers;
  const grouped = !!o.byMkt && o.rows !== 'pins' && new Set([S, ...peers].map(r => r.region || '')).size > 1;
  let body = '';
  if (!grouped) body = rowHtml(S, true) + shown.map(p => rowHtml(p, false)).join('');
  else {
    const home = S.region || '', groups = new Map([[home, [S]]]);
    for (const p of peers) { const k = p.region || ''; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(p); }
    const peersOf = k => groups.get(k).filter(r => r !== S);
    const isM = k => peersOf(k).length >= 2;
    const sv = r => { if (!o.sortCol) return null; const x = cvSortVal(o.sortCol, r); return cvFin(x) ? x : null; };
    const gVal = k => {
      const ps = peersOf(k);
      if (!isM(k)) return ps.length === 1 ? sv(ps[0]) : null;
      const xs = ps.map(sv).filter(x => x !== null);
      return xs.length ? cvMedian(xs) : null;
    };
    const tier = k => (k === home ? 0 : isM(k) ? 1 : 2), dir = o.sortDir || -1;
    const gv = new Map([...groups.keys()].map(k => [k, gVal(k)]));
    const order = [...groups.keys()].sort((a, b) => tier(a) - tier(b)
      || (gv.get(a) === null || gv.get(b) === null ? (gv.get(a) === null) - (gv.get(b) === null) : dir * (gv.get(a) - gv.get(b)))
      || peersOf(b).length - peersOf(a).length || a.localeCompare(b));
    const fold = new Set(o.foldM || []);
    order.forEach((k, gi) => {
      const list = groups.get(k), ps = peersOf(k), m = ps.length >= 2, f = m && fold.has(k);
      const rows = f ? list.filter(r => r === S) : list;          // folded: the median, plus this company in its home market
      rows.forEach((r, i) => { body += rowHtml(r, r === S, gi > 0 && i === 0, r === S || m ? '' : k); });
      if (m) body += medRow(k, ps, f, gi > 0 && !rows.length);
    });
  }
  const banded = cols.some(c => c.gate) ? ' bands' : '';
  return `<table class="scanner cv-table${banded}"><thead><tr>${head}</tr></thead><tbody>` +
    body + foot('med') + foot('rank') +
    '</tbody></table>';
}

/* ── the Peers section: set chips, face chips, the table, then the two charts ── */
function cvPeersHtml(P, face) {
  const S = P.S;
  const cutChips = CV_CUTS.map(([c, lab]) => {
    const n = P.counts[c];
    const shown = (CV.sizeOnly && n.band >= 5) ? n.band : n.all;
    const tip = c === 'riv' ? 'Competitors (the default): the companies that compete with this one for business, from business profiles — the rivals it names, the companies that name it, and the rivals two or more of those share in its sector. Any size, any market; fewer than 6 are topped up from its industry set, nearest in size.'
      : c === 'comp' ? 'Sector co-movers: ranked by how closely each company trades with this one — daily moves over six months, net of each market’s own move — nudged toward the same industry and sector. Only correlations of 0.15 or more count. The default where no rival is named.'
      : c === 'co' ? 'Trades with: the 20 companies whose daily moves track this one most closely over six months, net of each market’s own move, in any industry.'
      : `${n.band} within ¼–4× its market cap · ${n.all} at any size` + (n.all > 20 ? ' — the table keeps the 20 nearest in size' : '');
    return `<button type="button" class="cv-chip${P.cut === c ? ' on' : ''}" data-cvcut="${c}" data-tip="${esc(tip)}">${esc(lab)}<span class="n">${shown}</span></button>`;
  }).join('');
  const faceChips = CV_FACES.map(([f, lab]) =>
    `<button type="button" class="cv-chip${face === f ? ' on' : ''}" data-cvface="${f}"${CV_FACE_TIP[f] ? ` data-tip="${esc(CV_FACE_TIP[f])}"` : ''}>${esc(lab)}</button>`).join('');
  let lens = '';
  if (face === 'val' && typeof VM_LENS_DEF !== 'undefined') {
    const own = (cvVm(S.symbol) || {}).lens_auto;
    const cur = cvLensSel(S);
    const opts = [`<option value="auto"${cur === 'auto' ? ' selected' : ''}>Auto · each row its own lens (as Markets)</option>`]
      .concat(Object.keys(VM_LENS_DEF).map(id => `<option value="${esc(id)}"${cur === id ? ' selected' : ''}>${esc(id + ' · ' + cvSafe(() => vmLensName(id), id))}${id === own ? ' — this company’s lens' : ''}</option>`));
    lens = `<span class="gap"></span><span class="lab">Lens</span><select class="cv-lens" data-cvlens title="Which lens every row is read on. Default: this company’s own routed lens forced on every peer, so Implied, Delivered and Hurdle are one unit down the column">${opts.join('')}</select>`;
  }
  const edited = P.removed.length || P.added.length;
  /* 2026-11-28 revamp — ONE comparison matrix: verdict line + scorecard on top, the peer set (chrome line 1), the face +
     row options (line 2), then the table — Summary (every face's key columns + the scores) or a Markets face (parity) */
  const score = typeof cmpScoreHtml === 'function' ? cvSafe(() => cmpScoreHtml(S, P, 'peers', face), '') : '';
  const opts = typeof cmpH2hOptsHtml === 'function' ? cvSafe(() => cmpH2hOptsHtml(S, P, face), '') : '';
  const hs = typeof cmpH2hState === 'function' ? cvSafe(() => cmpH2hState(), null) : null;
  const noPins = !!hs && hs.rows === 'pins' && !((typeof CMP !== 'undefined' && CMP.pins) || []).length;
  const note = face === 'sum'
    ? (typeof cmpH2hLegendHtml === 'function' ? cvSafe(() => cmpH2hLegendHtml(), '') : '')
    : '<p class="cv-note">Columns, order and shading are the Markets face’s own. <b>●</b> marks the best value in a column; <b>Rank</b> puts this company among itself and its peers (1 = best, direction per column — lower is better for multiples, spreads, hurdles and ATR). Consensus and fair-value context columns are shown as Markets shows them but never summarised or ranked. Click a peer to open it; ○ pins it; ✕ drops it from this set. Grouped by market, a country with two or more peers closes with its median row (click it to fold that country).</p>';
  return `<h3>Peers <span class="muted">— rule-based, editable; medians exclude this company</span></h3>
    ${score}
    <div class="cv-ctlrow"><span class="lab">Peer set</span>${cutChips}<span class="gap"></span>
      <button type="button" class="cv-chip${CV.sizeOnly ? ' on' : ''}" data-cvsize title="Keep peers within ¼×–4× this company’s US-dollar market cap (1/10×–10× for Competitors and Trades with, since direct competitors often differ in size)">Similar size only</button>
      <button type="button" class="cv-chip" data-cvaddpeer title="Add a peer with the finder">+ add</button>
      ${edited ? '<button type="button" class="cv-chip" data-cvreset title="Forget your removals and additions for this company">reset</button>' : ''}
    </div>
    <div class="cv-peerline">${cvPeerLineHtml(P)}</div>
    <div class="cv-ctlrow cv-facerow"><span class="lab">Face</span>${faceChips}${lens}${opts ? `<span class="gap"></span>${opts}` : ''}</div>
    ${noPins ? '<p class="cv-note cv-pinhint">Nothing pinned yet — ○ on a row pins it (up to five); pins light up on Charts too.</p>' : ''}
    <div class="cv-tablewrap${face === 'sum' ? ' cv-tw-sum' : ''}" id="cv-tw"></div>
    ${note}`;
}

/* ═════════════════════════════ 5. VERDICT ═════════════════════════════
   Four lines and a closing one, each read against the same peer set as the table and
   each ending on the company's rank. Plain English, numbers inline with units, the
   Capital line framed the inverted way the ◆ Capital face is (what the price needs vs
   what the business delivered) — never a fair value, a target or an upside. */
function cvStatFor(face, key, S, peers) {
  const col = cvCol(face, key);
  return col ? cvStat(col, face, S, peers) : null;
}
const cvOrd = n => n + (n % 100 >= 11 && n % 100 <= 13 ? 'th' : ({ 1: 'st', 2: 'nd', 3: 'rd' }[n % 10] || 'th'));
const cvSg = (v, d = 1, unit = '') => `<span class="${v > 0 ? 'pos' : v < 0 ? 'neg' : ''}">${fmtSigned(v, d)}${unit}</span>`;
const cvNum = (v, d = 1, unit = '') => fmtNum(v, d) + unit;
/* tertile of a rank: 1 = top third (best), 3 = bottom third, 2 = middle; null if too few */
function cvTier(st) {
  if (!st || !st.rank || !st.n || st.n < 4) return null;
  const t = Math.ceil(st.n / 3);
  return st.rank <= t ? 1 : st.rank > st.n - t ? 3 : 2;
}
/* "the 3rd most demanding" / "the 2nd least demanding" — from a rank where 1 = LEAST
   demanding (hurdles: lower is better) */
function cvDemandPhrase(st) {
  const dem = st.n - st.rank + 1, half = Math.ceil(st.n / 2);
  const ph = dem <= half ? (dem === 1 ? 'the most demanding' : `the ${cvOrd(dem)} most demanding`)
    : (st.rank === 1 ? 'the least demanding' : `the ${cvOrd(st.rank)} least demanding`);
  return `<b>${ph}</b>`;
}
function cvVerdictHtml(S, P) {
  const peers = P.rows;
  const N = peers.length;
  const L = [];
  /* ── performance ── */
  const r3 = cvStatFor('perf', 'r_3m', S, peers), mo = cvStatFor('perf', 'mom_score', S, peers),
    hi = cvStatFor('perf', 'from_52w_high', S, peers);
  if (r3 && cvFin(S.r_3m)) {
    const bits = [`${S.r_3m >= 0 ? 'Up' : 'Down'} <span class="${S.r_3m >= 0 ? 'pos' : 'neg'}">${fmtNum(Math.abs(S.r_3m), 1)}%</span> over three months against a peer median of ${r3.med === null ? '—' : cvSg(r3.med, 1, '%')}`];
    if (mo && cvFin(S.mom_score)) bits.push(`momentum score ${fmtNum(S.mom_score, 0)} vs ${mo.med === null ? '—' : fmtNum(mo.med, 0)}`);
    if (hi && cvFin(S.from_52w_high)) bits.push(`${fmtNum(Math.abs(S.from_52w_high), 1)}% off its 52-week high vs ${hi.med === null ? '—' : fmtNum(Math.abs(hi.med), 1) + '%'} for the median peer`);
    L.push(['Performance', bits.join('; ') + ` <span class="rk">— rank <b>${r3.rank}</b> of ${r3.n} in its peer group on 3-month return.</span>`]);
  } else {
    L.push(['Performance', '<span class="muted">No three-month return on file for this company.</span>']);
  }
  /* ── fundamentals ── */
  const q = cvStatFor('fund', 'ret_val', S, peers), g = cvStatFor('fund', 'rev_g', S, peers), p = cvStatFor('fund', 'fwd_pe', S, peers);
  const fb = [], fr = [];
  const basis = S.ret_basis || (isNil(S.roic) ? 'ROE' : 'ROIC');
  if (q && cvFin(S.ret_val)) { fb.push(`${esc(basis)} ${cvNum(S.ret_val, 1, '%')} vs a peer median of ${q.med === null ? '—' : cvNum(q.med, 1, '%')}`); if (q.rank) fr.push(`${esc(basis)} ${q.rank} of ${q.n}`); }
  if (g && cvFin(S.rev_g)) { fb.push(`revenue growth ${cvSg(S.rev_g, 1, '%')} vs ${g.med === null ? '—' : cvSg(g.med, 1, '%')}`); if (g.rank) fr.push(`revenue growth ${g.rank} of ${g.n}`); }
  if (p && cvVal(cvCol('fund', 'fwd_pe'), S) !== null) { fb.push(`forward P/E ${cvNum(S.fwd_pe, 1, '×')} vs ${p.med === null ? '—' : cvNum(p.med, 1, '×')}`); if (p.rank) fr.push(`forward P/E ${p.rank} of ${p.n}`); }
  else if (p) fb.push('no positive forward P/E');
  const pg = cvStatFor('fund', 'peg', S, peers);   /* PEG (2026-11-21): lower = cheaper growth, rank 1 = cheapest */
  if (pg && cvVal(cvCol('fund', 'peg'), S) !== null) { fb.push(`PEG ${cvNum(S.peg, 2)} vs ${pg.med === null ? '—' : cvNum(pg.med, 2)}`); if (pg.rank) fr.push(`PEG ${pg.rank} of ${pg.n}`); }
  const qvg = [['Q', S.q_score], ['V', S.v_score], ['G', S.g_score]].filter(x => cvFin(x[1])).map(x => x[0] + ' ' + fmtNum(x[1], 0));
  if (fb.length) {
    L.push(['Fundamentals', fb.join('; ') + (qvg.length ? ` (sector scores ${qvg.join(' · ')})` : '')
      + (fr.length ? ` <span class="rk">— ranks in its peer group: ${fr.join(', ')} (1 = best; for forward P/E and PEG, the cheapest).</span>` : '.')]);
  } else {
    L.push(['Fundamentals', '<span class="muted">No screener fundamentals on file for this company.</span>']);
  }
  /* ── capital: required vs delivered, the Hurdle column's own definition ── */
  const h = cvStatFor('cap', 'hurdle', S, peers), rs = cvStatFor('cap', 'roic_spread', S, peers);
  const years = (typeof valData !== 'undefined' && valData && valData.proj_years_max) || 7;
  const yw = years === 7 ? 'seven' : String(years);
  const bw = { '5y': 'five years', '3y': 'three years', TTM: 'twelve months' }[S.hurdle_basis] || 'five years';
  const rsTxt = (rs && cvFin(S.roic_spread)) ? ` ROIC−WACC is ${cvSg(S.roic_spread, 1, 'pp')} vs ${rs.med === null ? '—' : cvSg(rs.med, 1, 'pp')} for the median peer.` : '';
  let cap = '';
  if (cvFin(S.req_cagr) && cvFin(S.hurdle)) {
    const del = S.req_cagr - S.hurdle;
    const need = S.req_cagr >= 0 ? `needs revenue to compound ${cvNum(S.req_cagr, 1, '%')}/yr for ${yw} years`
      : `would be met even if revenue shrank ${cvNum(-S.req_cagr, 1, '%')}/yr for ${yw} years`;
    const got = del >= 0 ? `${cvNum(del, 1, '%')}/yr delivered over the last ${bw}` : `revenue shrinking ${cvNum(-del, 1, '%')}/yr over the last ${bw}`;
    const sense = S.hurdle > 0 ? 'the price needs growth to accelerate from its record' : 'the price already allows for a slowdown';
    const hMed = `peer median ${h && h.med !== null ? cvSg(h.med, 1, 'pp') : '—'}`;
    cap = `The price ${need} against ${got} — a ${cvSg(S.hurdle, 1, 'pp')} hurdle`
      + ((h && h.rank) ? ` <span class="rk">(${cvDemandPhrase(h)} of ${h.n} in its peer group; ${hMed})</span>` : ` (${hMed})`)
      + `, so ${sense}.${rsTxt}`;
  } else {
    /* no reverse DCF (banks, insurers, lenders, negative free cash flow): the ◇ Models
       face's routed lens is the company's inverted read instead */
    const vmr = cvLensRows([S, ...peers], (cvVm(S.symbol) || {}).lens_auto);
    const Sv = vmr[0], L = Sv && Sv.vm_lens, d = L && typeof VM_LENS_DEF !== 'undefined' ? VM_LENS_DEF[L] : null;
    if (d && d.imp && d.del && cvFin(Sv.vm_hurdle) && cvFin(Sv.vm_implied) && cvFin(Sv.vm_delivered)) {
      const dp = d.imp[3] ?? 1, iu = d.imp[2] || '', du = d.del[2] || '', hu = d.unitHur === 'pp' ? 'pp' : d.unitHur === 'yr' ? 'y' : '%';
      const same = vmr.slice(1).filter(r => r.vm_lens === L && cvFin(r.vm_hurdle));
      const st = { rank: 1 + same.filter(r => r.vm_hurdle < Sv.vm_hurdle).length, n: same.length + 1 };
      const vd = Sv.vm_vdict ? `, read <b>${esc(String(Sv.vm_vdict))}</b>` : '';
      const tang = (L === 'B' && Sv.vm_b_tang) ? ', tangible' : '';
      cap = `No reverse-DCF read (it needs positive free cash flow), so its ${esc(cvSafe(() => vmLensName(L), L))} lens speaks: the price implies ${fmtNum(Sv.vm_implied, dp)}${esc(iu)} against ${fmtNum(Sv.vm_delivered, dp)}${esc(du)} delivered (${esc(d.imp[1])} vs ${esc(d.del[1])}${tang}), a ${cvSg(Sv.vm_hurdle, 1, hu)} hurdle${vd}${rsTxt}`
        + (st.n >= 2 ? ` <span class="rk">— ${cvDemandPhrase(st)} of ${st.n} on that lens in its peer group.</span>` : '.');
    } else {
      cap = '<span class="muted">No reverse-DCF read — the model needs positive free cash flow, and no Models-face lens has a hurdle for it either.</span>'
        + (rs && cvFin(S.roic_spread) && rs.rank ? ` ROIC−WACC ${cvSg(S.roic_spread, 1, 'pp')} vs ${rs.med === null ? '—' : cvSg(rs.med, 1, 'pp')} for the median peer <span class="rk">— rank <b>${rs.rank}</b> of ${rs.n} in its peer group on ROIC−WACC.</span>` : '');
    }
  }
  L.push(['Capital', cap]);
  /* ── bonds (the company's family, whichever of its lines it is filed under) ── */
  const Bs = cvBd(S);
  const gs = cvStatFor('bonds', 'bd_gs_w', Bs, peers);
  const nb = peers.filter(r => cvFin(r.bd_gs_w)).length;
  let bd;
  if (cvFin(Bs.bd_gs_w) || !isNil(Bs.bd_official_l)) {
    const gap = Bs.bd_gap;
    const rel = !cvFin(gap) ? '' : gap === 0 ? ' (in line with the agencies)'
      : ` (${fmtNum(Math.abs(gap), Number.isInteger(gap) ? 0 : 1)} notch${Math.abs(gap) === 1 ? '' : 'es'} ${gap > 0 ? 'harsher' : 'kinder'})`;
    bd = `Rated ${cvSafe(() => bdRatingHtml(Bs.bd_official_l, Bs.bd_split), esc(Bs.bd_official_l || 'NR'))}`
      + (isNil(Bs.bd_implied_l) ? '' : `; the market prices it ${cvSafe(() => bdRatingHtml(Bs.bd_implied_l), esc(Bs.bd_implied_l))}${rel}`)
      + (cvFin(Bs.bd_gs_w) ? ` at ${fmtNum(Bs.bd_gs_w, 0)} bp` : '')
      + (Bs._bdVia ? ` (the family is filed under ${esc(dispSym(Bs._bdVia))}, the other line of this company)` : '');
    if (gs && gs.rank && cvFin(Bs.bd_gs_w)) {
      const wide = gs.n - gs.rank + 1, half = Math.ceil(gs.n / 2);
      const ph = wide <= half ? (wide === 1 ? 'the widest' : `the ${cvOrd(wide)} widest`)
        : (gs.rank === 1 ? 'the tightest' : `the ${cvOrd(gs.rank)} tightest`);
      bd += ` <span class="rk">— <b>${ph}</b> of ${gs.n} with priced bonds in its peer group (peer median ${gs.med === null ? '—' : fmtNum(gs.med, 0) + ' bp'}).</span>`;
    } else bd += '.';
  } else {
    bd = `<span class="muted">No priced bonds — the credit market gives no second opinion here; ${nb} of ${N} peers have priced bonds.</span>`;
  }
  L.push(['Bonds', bd]);
  /* ── the one tension worth reading, by rule ── */
  const tq = cvTier(q), tg = cvTier(g), tp = cvTier(p), tm = cvTier(mo) || cvTier(r3);
  const hDem = h && h.rank && cvFin(S.hurdle) && S.hurdle > 0 && cvTier(h) === 3;
  const gap = cvFin(Bs.bd_gap) ? Bs.bd_gap : null;
  let close;
  if (tq === 1 && tp && tp !== 3) close = tp === 1
    ? 'Quality leader on one of the cheaper multiples in the group — top-third returns on capital without the top-third price that usually comes with them.'
    : 'Quality leader priced like the median peer — top-third returns on capital at a middle-of-the-pack multiple.';
  else if (hDem && tg && tg !== 1) close = `Priced for growth it has not delivered — one of the most demanding hurdles in the group while its revenue growth sits ${tg === 3 ? 'in the bottom third' : 'mid-pack'}.`;
  else if (tm === 1 && ((tq === 3) || (tg === 3))) close = 'Momentum without fundamentals — the tape ranks it near the top of its peers while its ' + (tq === 3 ? 'returns on capital' : 'growth') + ' rank near the bottom.';
  else if (gap !== null && gap >= 2 && tm === 1) close = `Credit disagrees with equity — bond investors price it ${fmtNum(gap, 0)} notches harsher than the agencies while the stock leads its peers.`;
  else if (gap !== null && gap <= -2 && tm === 3) close = `Credit disagrees with equity — bond investors price it ${fmtNum(-gap, 0)} notches kinder than the agencies while the stock lags its peers.`;
  else if (tq === 1 && tm === 3 && tp === 1) close = 'Good business, cheap multiple, out of favour — top-third returns on capital and a bottom-third multiple while the tape looks elsewhere.';
  else if (tq === 3 && tm === 3) close = 'Weak on both fronts — bottom-third momentum and bottom-third returns on capital against these peers.';
  else close = 'No sharp tension — it sits mid-pack on the reads that usually disagree (performance, quality, price) against these peers.';
  const prose = `<h3>Verdict <span class="muted">— against ${N} peer${N === 1 ? '' : 's'} (${esc(cvCutLabel(P.cut))}${P.size ? ', similar size' : ''})</span></h3>`
    + L.map(([k, v]) => `<p><span class="lab">${k}</span> ${v}</p>`).join('')
    + `<p class="cv-close">${close}</p>`;
  /* the same reads as widgets (company_compare.js); the prose stays one click away */
  if (typeof cmpVerdictHtml !== 'function') return prose;
  try { return cmpVerdictHtml(S, P, { prose, lines: L, close }); } catch (e) { console.error('verdict widgets', e); return prose; }
}

/* ═════════════════════════════ 6. BONDS BLOCK + CHARTS ═════════════════════════════
   The Bonds & Credit issuer overview, ported: the five rating pills with the notch and
   market sentences, the last action per agency, the debt stack, then three charts from
   company_charts.js. Every CVC call sits behind cvHasCVC() — the charts file may land
   after this one; until it does each box says so and the text above it still reads. */
const cvHasCVC = () => typeof CVC !== 'undefined' && CVC && typeof CVC.scatter === 'function';
const CV_AG = { snp: 'S&P', moodys: 'Moody’s', fitch: 'Fitch' };
/* Notches to the junk line, read off the letter (2026-10-07): BBB-, the investment-grade
   floor, is 1 above junk; BB+ is the top of junk (0); BB is 2 notches into junk. Moody's
   letters go through bdRank's map, so Baa1 reads the same as BBB+. Used by the header tile
   and the compare page's Credit card; the Bonds sub-tab keeps its own junk_dist sentence. */
function cvJunkDist(l) { const k = cvSafe(() => bdRank(l), null); return k === null || k === undefined ? null : 10 - k; }
function cvJunkPhrase(l, short) {
  const jd = cvJunkDist(l);
  if (jd === null) return '';
  if (jd > 0) return short ? `${jd} above` : `${jd} notch${jd > 1 ? 'es' : ''} above junk`;
  if (jd === 0) return short ? 'top of junk' : 'top of junk, 1 notch below investment grade';
  const n = 1 - jd;
  return (short ? `${n} into junk` : `${n} notches into junk`);
}
/* the tile line: the official rating's count, then the market-implied one only where it differs */
function cvJunkLine(off, imp) {
  const o = cvJunkPhrase(off), i = cvJunkPhrase(imp, true);
  if (!o) return i ? 'spreads say ' + cvJunkPhrase(imp) : '';
  if (!i || cvJunkDist(off) === cvJunkDist(imp)) return o;
  return o + ' · spreads say ' + i;
}
const cvShortName = n => String(n || '').replace(/\s+Class [A-Z]$/i, '')
  .replace(/,?\s+(Inc\.?|Corp\.?|Corporation|Co\.?|Company|LLC|L\.P\.|LP|plc|PLC|Ltd\.?|Limited|N\.V\.|S\.A\.|AG|SE|Holdings?|Group)\.?$/i, '')
  .replace(/\s*&\s*$/, '');
function cvGradeSpan(label) {
  if (isNil(label) || label === '') return '<span class="muted">NR</span>';
  const g = cvSafe(() => bdGrade(label), '');
  return `<span class="${g ? 'bd-' + g : 'muted'}">${esc(label)}</span>`;
}
function cvCodeLabel(code, ag) {
  if (cvHasCVC() && CVC.ratingLabel) return cvSafe(() => CVC.ratingLabel(code, ag), String(code));
  return String(code);
}
function cvBoxWait(msg) { return `<div class="cv-wait">${esc(msg || 'chart loading…')}</div>`; }

/* convert-only (tab fix, 2026-10-19): every known bond is a convertible — the row's n_conv when the pack has it,
   else bond slot 15 on a complete list; false on an older pack (no slot 15) */
function cvAllConv(r) {
  if (cvFin(r.n_conv) && cvFin(r.n_all)) return r.n_all > 0 && r.n_conv === r.n_all;
  const b = Array.isArray(r.bonds) ? r.bonds : [];
  return b.length > 0 && b.length >= (cvFin(r.n_all) ? r.n_all : 0) && b.every(x => x[15] === 1);
}
/* the ratings read shared by the Overview credit card and the Bonds sub-tab */
function cvBondParts(S, r) {
  const pill = (k, label, tip) => `<div class="cv-pill" data-tip="${esc(tip)}"><span class="k">${k}</span><span class="v">${cvGradeSpan(label)}</span></div>`;
  const pills = [
    pill('S&amp;P', r.snp_l, 'S&P long-term rating carried by the family’s biggest unsecured bonds'),
    pill('Moody’s', r.moodys_l, 'Moody’s long-term rating carried by the family’s biggest unsecured bonds'),
    pill('Fitch', r.fitch_l, 'Fitch long-term rating carried by the family’s biggest unsecured bonds'),
    pill('Official · ' + esc(CV_AG[r.agency] || '—'), r.official_l, 'The rating the Bonds & Credit build treats as official: S&P’s when S&P rates the family, else Moody’s, else Fitch'),
    pill('Market-implied', r.implied_l, 'The notch whose median spread sits nearest this family’s outstanding-weighted spread'),
  ].join('');
  const jd = r.junk_dist;
  /* no rating: say why where we can (tab fix, 2026-10-19) — convertibles are rarely rated, and a company with
     no TradingView bond family has no rating source at all */
  const allConv = cvAllConv(r), nConv = cvFin(r.n_conv) ? r.n_conv : 0;
  let junk;
  if (!cvFin(jd) || r.official == null || r.official === 500) {
    junk = allConv ? 'Convertible notes are usually unrated — no agency rating is expected.'
      : r.tv === 0 ? 'No agency rating on file: ratings come with TradingView’s bond data, which has no bond family for this company.'
      : 'No agency rating on the family’s bonds.';
    if (!allConv && nConv > 0 && cvFin(r.n_all)) junk += ` ${fmtInt(nConv)} of the ${fmtInt(r.n_all)} bonds are convertible notes, which are usually unrated.`;
  }
  else if (jd > 0) junk = `<b>${esc(r.official_l)}</b>: ${jd} notch${jd > 1 ? 'es' : ''} above junk.`;
  else if (jd === 0) junk = `<b>${esc(r.official_l)}</b>: top of junk, 1 notch below investment grade.`;
  else junk = `<b>${esc(r.official_l)}</b>: ${1 - jd} notches below investment grade.`;
  const split = r.split ? `<p><b>Split-rated</b> — ${['snp', 'moodys', 'fitch'].filter(a => r[a + '_l']).map(a => CV_AG[a] + ' ' + esc(r[a + '_l'])).join(' · ')}; the official rating is S&amp;P’s when S&amp;P rates the family, else Moody’s, else Fitch.</p>` : '';
  let mkt;
  if (!cvFin(r.implied)) mkt = allConv ? 'Convertibles trade on the share price, so their spreads cannot imply a rating.' : 'Not enough unsecured priced bonds to imply a rating from spreads.';
  else {
    const g = r.gap, n = Math.abs(g || 0);
    const rel = g > 0 ? `${n} notch${n > 1 ? 'es' : ''} below` : g < 0 ? `${n} notch${n > 1 ? 'es' : ''} above` : 'in line with';
    mkt = `Market prices ${esc(cvShortName(r.name || S.name))} like <b>${esc(r.implied_l)}</b>, ${rel} ${esc(r.agency === 'moodys' ? 'Moody’s' : (CV_AG[r.agency] || 'the official') + '’s')} ${esc(r.official_l || 'rating')}, on a weighted g-spread of <b>${fmtNum(r.gs_w, 0)} bp</b>${cvFin(r.n_gs) ? ` across ${r.n_gs} unsecured priced bond${r.n_gs === 1 ? '' : 's'}` : ''}.`;
  }
  const lines = [];
  for (const ag of ['snp', 'moodys', 'fitch']) {
    const a = r.last_by && r.last_by[ag], h = r[ag + '_hist'];
    if (a) {
      const cls = a.dir === 'down' ? 'bear' : a.dir === 'up' ? 'bull' : '';
      lines.push({ d: a.date, html: `<span class="ag">${CV_AG[ag]}</span> <b>${esc(a.date)}</b> ${cvGradeSpan(a.from_l)} → ${cvGradeSpan(a.to_l)} <span class="${cls}">(${a.notches > 0 ? '+' : ''}${esc(a.notches)})</span>` });
    } else if (Array.isArray(h) && h.length) {
      const p = h[h.length - 1];
      lines.push({ d: p[0], html: `<span class="ag">${CV_AG[ag]}</span> ${cvGradeSpan(cvCodeLabel(p[1], ag))} since <b>${esc(p[0])}</b> <span class="muted">— no change on the trail yet</span>` });
    }
  }
  lines.sort((x, y) => (x.d < y.d ? 1 : x.d > y.d ? -1 : 0));
  const tally = `${fmtInt(r.n_actions || 0)} action${r.n_actions === 1 ? '' : 's'} on record; last 90 days ${r.down_90 || 0} down / ${r.up_90 || 0} up.`;
  const last = lines.length
    ? `<div class="lastby"><div class="k">Last action by agency</div>${lines.map(l => `<p>${l.html}</p>`).join('')}</div><p class="muted">${tally}</p>`
    : `<p class="muted">No rating actions on record for this family. ${tally}</p>`;
  const yr = s => (s ? String(s).slice(0, 4) : '?');
  /* count, face and maturities over every known bond when the pack carries the all-bonds fields (tab fix,
     2026-10-19: n_conv / face_all / mat_min_all / mat_max_all); an older pack keeps the TradingView family's.
     The issuing entities' face is the TradingView family's only, so it drops out beside the all-bonds face. */
  const allF = cvFin(r.n_all) && ['n_conv', 'face_all', 'mat_min_all'].some(k => k in r);
  const subs = (r.subs || []).slice(0, 3).map(x => esc(x.name) + (allF ? '' : ` <b>${fmtMoney(x.out)}</b>`)).join(' · ');
  const nB = allF ? r.n_all : r.n, m0 = allF ? r.mat_min_all : r.mat_min, m1 = allF ? r.mat_max_all : r.mat_max;
  const what = [];
  if (allF && cvFin(r.n_priced) && r.n_priced < r.n_all) what.push(r.n_priced ? `${fmtInt(r.n_priced)} priced` : 'none priced');
  if (allConv) what.push(nB === 1 ? 'convertible' : 'all convertible');
  else if (nConv > 0) what.push(`${fmtInt(nConv)} convertible`);
  const debt = `<div class="cv-debt"><b>${fmtInt(nB)}</b> bond${nB === 1 ? '' : 's'}${what.length ? ` (${what.join(', ')})` : ''}`
    + (allF && !cvFin(r.face_all) ? '' : ` · <b>${fmtMoney(allF ? r.face_all : r.out)}</b> face`)
    + (cvFin(r.dv01_usd) ? ` · DV01 <b>${fmtMoney(r.dv01_usd)}</b>/bp` : '')
    + (allF && !m0 && !m1 ? '' : ` · maturities ${yr(m0)}–${yr(m1)}`)
    + (Array.isArray(r.ccys) && r.ccys.length ? ` · ${r.ccys.map(esc).join(', ')}` : '')
    + (cvFin(r.n_subs) ? ` · ${r.n_subs} issuing entit${r.n_subs === 1 ? 'y' : 'ies'}${subs ? ': ' + subs : ''}` : '')
    + (Array.isArray(r.siblings) && r.siblings.length ? ` · other families on this stock: ${r.siblings.map(esc).join(', ')}` : '')
    + '</div>';
  return { pills, junk, split, mkt, last, debt };
}
/* Overview: the ratings read in one card; the charts and the bond list live on Financials ▸ Bonds & debt */
function cvCreditSnapHtml(S, r, bl) {
  const { pills, junk, split, mkt, debt } = cvBondParts(S, r);
  const via = bl && bl !== S.symbol ? ` · filed under ${esc(dispSym(bl))}` : '';
  const n = cvFin(r.n_all) ? r.n_all : cvFin(r.n) ? r.n : (r.bonds || []).length;
  return `<h3>Credit <span class="muted">— ${cvFamLabel(r, S)}${via}</span></h3>
    <div class="cv-pills">${pills}</div>
    <p>${junk}</p>${split}<p>${mkt}</p>${debt}
    <p class="cv-more"><a href="#" data-cvsec="bonds">Rating history, bond vs stock, the issuer curve and all ${fmtInt(n)} bond${n === 1 ? '' : 's'} are on Financials ▸ Bonds &amp; debt →</a></p>`;
}
/* every bond of the company, nearest maturity first — the Bonds & Credit site's own Bonds
   sub-tab plus (bond coverage, 2026-10-14) the bonds the TradingView family lacks, merged from
   IBKR and the official registers. Tuple positions 7+ (coupon and maturity, g-spread, duration,
   face, official and implied codes) come from the pack; slot 13 = source code, slot 14 = priced
   0/1 (non-TradingView bonds carry their ISIN or exchange code in slot 6). An older pack has no
   slot 13: the table then reads as before (no Source column, every row priced). */
const CV_BOND_SRC = {
  tv: ['TradingView', 'TradingView bond screener (FINRA/TRACE and European venues) — price and yield from there'],
  ibkr: ['IBKR', 'Interactive Brokers bond contract list; a price shown is IB’s last daily bid bar'],
  firds: ['FIRDS', 'ESMA / FCA FIRDS register of instruments traded in the EU / UK'],
  tpex: ['TPEx', 'Taipei Exchange bond issue list'],
  bondcentral: ['Bond Central', 'India’s Bond Central corporate-bond database (SEBI)'],
  sse: ['SSE', 'Shanghai Stock Exchange bond list'], szse: ['SZSE', 'Shenzhen Stock Exchange bond list'],
  hkex: ['HKEX', 'HKEX list of debt securities'], jpx: ['JPX', 'JPX TOKYO PRO-BOND Market listed issues'],
  sgx: ['SGX', 'SGX retail bond list'],
};
/* bond-list tips for convertibles and our own estimates (tab fix, 2026-10-19) */
const CV_BOND_TIP = {
  conv: 'Convertible note: the holder can swap it for shares, so it trades on the share price and has no meaningful credit yield',
  eq: 'Equity-linked: a convertible’s price follows the share price, so a credit yield would mean little; TradingView gives none',
  est: 'Our estimate: yield to maturity from price and coupon, ignores calls; TradingView gives none',
  estGs: 'Our estimate: the estimated yield minus the government yield of the same maturity, in basis points (100 bp = 1%); TradingView gives none',
};
/* the bond list shows the nearest CV_BOND_ROWS maturities and folds the rest behind "Show N more" (2026-11-28 night, with
   the move to Financials ▸ Bonds & debt: TSMC's long list made the view three screens tall); a list only a few rows longer
   shows whole */
const CV_BOND_ROWS = 12;
function cvBondListHtml(r) {
  const b = Array.isArray(r.bonds) ? r.bonds : [];
  if (!b.length) return '';
  const grade = c => (cvFin(c) && c !== 500 ? cvGradeSpan(cvCodeLabel(c)) : '<span class="muted">—</span>');
  const num = (v, d, u) => (cvFin(v) ? fmtNum(v, d) + (u || '') : '<span class="muted">—</span>');
  const tv = sym => 'https://www.tradingview.com/chart/?symbol=' + encodeURIComponent(sym);
  const merged = b.some(x => x.length > 13);
  const nAll = cvFin(r.n_all) ? r.n_all : (cvFin(r.n) ? r.n : b.length);
  const nPx = cvFin(r.n_priced) ? r.n_priced : b.filter(x => x[14] !== 0).length;
  const capped = merged ? nAll > b.length : (cvFin(r.n) && r.n > b.length);
  const cap = b.length > CV_BOND_ROWS + 3 ? CV_BOND_ROWS : b.length;
  const body = b.map((x, i) => {
    const [yrs, ytw, sec, dist, px, ccy, sym, desc, gs, dur, out, off, imp, src, priced, conv, eytw, egs] = x;
    const onTv = !src || src === 'tv', unpriced = priced === 0;
    const flags = (sec ? ' <span class="cv-flag" data-tip="Secured or pass-through paper — left out of the market-implied rating">secured</span>' : '')
      + (dist ? ' <span class="cv-flag bear" data-tip="Flagged distressed by the Bonds &amp; Credit build">distressed</span>' : '')
      + (conv === 1 ? ` <span class="cv-flag" data-tip="${CV_BOND_TIP.conv}">convertible</span>` : '');
    const name = onTv ? `<a href="${esc(tv(sym))}" target="_blank" rel="noopener" data-tip="${esc(sym)} on TradingView">${esc(desc || sym)}</a>`
      : `<span data-tip="${esc(sym || '')}">${esc(desc || sym)}</span>`;
    const so = CV_BOND_SRC[src || 'tv'] || [String(src), String(src)];
    /* a convertible has no credit yield; where TradingView gives none, the pack's own estimate (slots 16 / 17)
       shows muted behind a ~ */
    const ytwCell = cvFin(ytw) ? num(ytw, 2, '%')
      : conv === 1 ? `<span class="muted" data-tip="${CV_BOND_TIP.eq}">equity-linked</span>`
      : cvFin(eytw) ? `<span class="muted" data-tip="${CV_BOND_TIP.est}">~${fmtNum(eytw, 2)}%</span>` : num(null);
    const gsCell = cvFin(gs) ? num(gs, 0)
      : conv !== 1 && cvFin(egs) ? `<span class="muted" data-tip="${CV_BOND_TIP.estGs}">~${fmtNum(egs, 0)}</span>` : num(null);
    const cls = [unpriced ? 'muted cv-unpriced' : '', i >= cap ? 'cv-bl-x' : ''].filter(Boolean).join(' ');
    return `<tr${cls ? ` class="${cls}"` : ''}${unpriced ? ' data-tip="No price on TradingView or IBKR — listed from the source named on the right"' : ''}><td class="cv-bn">${name}${flags}</td>`
      + `<td>${esc(ccy || '')}</td><td class="num">${num(yrs, 1)}</td><td class="num">${ytwCell}</td><td class="num">${gsCell}</td>`
      + `<td class="num">${unpriced ? '<span class="muted">—</span>' : num(px, 2)}</td><td class="num">${num(dur, 1)}</td><td class="num">${cvFin(out) ? fmtMoney(out) : '<span class="muted">—</span>'}</td>`
      + `<td>${grade(off)}</td><td>${grade(imp)}</td>`
      + (merged ? `<td data-tip="${esc(so[1])}">${esc(so[0])}</td>` : '') + '</tr>';
  }).join('');
  const head = merged
    ? `All bonds <span class="muted">— ${fmtInt(nAll)} (${fmtInt(nPx)} priced)${capped ? ` · showing ${fmtInt(b.length)}: TradingView-priced first, then priced, then largest by face` : ''} · nearest maturity first; unpriced rows greyed${b.some(x => !cvFin(x[1]) && cvFin(x[16])) ? '; ~ = our estimated yield' : ''}</span>`
    : `All priced bonds <span class="muted">— ${fmtInt(b.length)}${capped ? ` largest by face, of ${fmtInt(r.n)}` : ''}, nearest maturity first</span>`;
  return `<div class="cv-chart cv-bondlist-wrap"><h3 class="cv-h3">${head}</h3>
    <div class="cv-tablewrap"><table class="scanner cv-bondlist"><thead><tr>
      <th>Bond</th><th>Ccy</th><th class="num" data-tip="Years to maturity">Years</th><th class="num" data-tip="Yield to worst, from TradingView; ~ marks our own estimate where TradingView gives none">YTW</th>
      <th class="num" data-tip="G-spread over the government curve, basis points">G-spread</th><th class="num">Price</th>
      <th class="num" data-tip="Modified duration, years">Dur</th><th class="num" data-tip="Face outstanding (or issue size from the register), US dollars">Face</th>
      <th data-tip="S&amp;P’s rating when S&amp;P rates the bond, else Moody’s, else Fitch">Official</th>
      <th data-tip="The notch whose median spread sits nearest this bond’s spread">Implied</th>
      ${merged ? '<th data-tip="Where the bond comes from: TradingView or IBKR when priced there, else the official list that has it (FIRDS, TPEx, Bond Central, SSE, SZSE, HKEX, JPX, SGX) or IBKR’s contract list">Source</th>' : ''}
    </tr></thead><tbody>${body}</tbody></table></div>${cap < b.length ? `<button type="button" class="cv-bl-more" data-cvbl="${b.length - cap}" aria-expanded="false">Show ${fmtInt(b.length - cap)} more</button>` : ''}</div>`;
}
/* the family line of the Bonds / Credit headings; a company with bonds but no TradingView
   family (bond coverage, 2026-10-14) names its sources instead */
function cvFamLabel(r, S) {
  if (r.fam || r.tv !== 0) return 'family ' + esc(r.fam || S.symbol);
  const src = Object.keys(r.sources || {}).map(k => (CV_BOND_SRC[k] || [k])[0]);
  return 'no TradingView bond family' + (src.length ? ' · listed by ' + esc(src.join(', ')) : '');
}
/* the issuer-curve heading follows what the chart can plot (CVC.curveMode, tab fix 2026-10-19): TradingView
   yields, else our estimates, else the coupon fixed at issue */
function cvCurveHead(r, gov) {
  const mode = cvHasCVC() && CVC.curveMode ? cvSafe(() => CVC.curveMode(r), 'ytw') : 'ytw';
  const g = esc(gov ? gov[1] : 'government curve');
  if (mode === 'est') return `<h3 class="cv-h3">Issuer curve <span class="muted">— our estimated yield vs years to maturity</span></h3><p class="cv-note">TradingView gives no yield for these bonds, so each hollow dot is our estimate from price and coupon (it ignores calls; red = distressed)${gov ? `; orange line: the ${g}` : ''}.</p>`;
  if (mode === 'coupon') return `<h3 class="cv-h3">Issuer curve <span class="muted">— coupon at issue vs years to maturity</span></h3><p class="cv-note">No yields to plot (the note under the chart says why), so each dot shows what the company pays to borrow: the coupon fixed when the bond was sold${(r.bonds || []).some(x => x[15] === 1) ? '; violet = convertible' : ''}${gov ? `; orange line: today’s ${g}, for scale` : ''}.</p>`;
  return `<h3 class="cv-h3">Issuer curve <span class="muted">— yield-to-worst vs years to maturity</span></h3><p class="cv-note">Each dot is one bond (hollow = secured, red = distressed); orange line: the ${g}; dashed: the median spread of bonds rated like this one, over that curve.</p>`;
}
function cvBondsHtml(S, r, bl) {
  const { pills, junk, split, mkt, last, debt } = cvBondParts(S, r);
  const bb = (r.bonds || []).find(x => x[6] === r.bench), bConv = (bb && bb[15] === 1) || cvAllConv(r);
  const bench = r.bench_desc ? `Benchmark bond ${esc(r.bench_desc)}${bConv ? ' (a convertible, so its price tends to follow the stock)' : ''} — price on the left axis, stock close on the right, the US 10-year yield faint.`
    : 'No benchmark bond selected for this family.';
  const gov = (CV.cb && CV.cb.curve && CV.cb.curve.ccy_gov && CV.cb.curve.ccy_gov[r.main_ccy || 'USD']) || null;
  const via = bl && bl !== S.symbol ? ` · filed under <a data-cvgo="${esc(bl)}">${esc(dispSym(bl))}</a>, the other line of this company` : '';
  return `<h3>Bonds <span class="muted">— ${esc(r.name || '')}, ${cvFamLabel(r, S)} · as of ${esc((CV.cb.meta && CV.cb.meta.as_of) || '')}${via}</span></h3>
    <div class="cv-bgrid">
      <div>
        <div class="cv-pills">${pills}</div>
        <p>${junk}</p>${split}<p>${mkt}</p>${last}${debt}
      </div>
      <div class="cv-chart"><h3 class="cv-h3">Rating history <span class="muted">— one line per agency, dots at actions</span></h3><div class="cv-box" id="cv-rh">${cvHasCVC() ? '' : cvBoxWait()}</div></div>
    </div>
    <div class="cv-charts">
      <div class="cv-chart"><h3 class="cv-h3">Bond vs stock</h3><p class="cv-note">${bench}</p><div class="cv-box" id="cv-bvs">${cvHasCVC() ? '' : cvBoxWait()}</div></div>
      <div class="cv-chart">${cvCurveHead(r, gov)}<div class="cv-box" id="cv-curve">${cvHasCVC() ? '' : cvBoxWait()}</div></div>
    </div>
    ${cvBondListHtml(r)}`;
}
function cvNoBondsHtml(S) {
  return `<h3>Bonds</h3><p class="cv-note">No corporate bond family is matched to ${esc(dispSym(S.symbol))} in the Bonds &amp; Credit pack — no priced bonds on FINRA/TRACE or the European venues, or the issuer is not mapped to this stock.</p>`;
}
function cvDrawBonds(S, r, tok) {
  const q = id => CV.el && CV.el.querySelector('#' + id);
  if (!cvHasCVC()) return;
  const curve = (CV.cb && CV.cb.curve) || {};
  const rhEmpty = cvAllConv(r) ? 'convertible notes are usually unrated — no rating history expected'
    : r.tv === 0 ? 'no agency ratings: TradingView has no bond family for this company' : undefined;
  CVC.ratingHistory(q('cv-rh'), { row: r, asOf: CV.cb && CV.cb.meta && CV.cb.meta.as_of, height: 190, empty: rhEmpty });
  CVC.issuerCurve(q('cv-curve'), { row: r, curve, height: 260 });
  const bvs = q('cv-bvs');
  if (r.hist === 1) {
    bvs.innerHTML = cvBoxWait('loading the price history…');
    Promise.all([cvLoadHist(S.symbol), cvLoadUs10y()]).then(([h, u]) => {
      if (tok !== CV.token || !bvs.isConnected) return;
      bvs.innerHTML = '';
      if (h) CVC.bondVsStock(bvs, { hist: h, us10y: u, stockName: dispSym(S.symbol), height: 260 });
      else CVC.empty(bvs, 'history file not found — seeding');
    });
  } else {
    CVC.empty(bvs, r.tv === 0 ? 'no TradingView-priced bond, so no bond-vs-stock history'
      : 'history seeding — this family is not on the daily bond-vs-stock history list yet');
  }
}

/* ── relative performance + positioning scatter under the peers table ── */
function cvCloses(sym) {
  const sp = cvSpark();
  const a = sp && sp.series[sym];
  if (!Array.isArray(a) || !Array.isArray(sp.dates)) return [];
  const out = [];
  for (let i = 0; i < a.length && i < sp.dates.length; i++) if (cvFin(a[i]) && a[i] > 0) out.push([sp.dates[i], a[i]]);
  return out;
}
const cvPlain = h => String(h == null ? '' : h).replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
/* derived axes: the two pairs where the diagonal means something */
const CV_SC_DERIVED = {
  _cv_del: { label: 'Delivered g', face: 'cap', get: r => (cvFin(r.req_cagr) && cvFin(r.hurdle)) ? r.req_cagr - r.hurdle : null, fmt: v => fmtNum(v, 1) + '%' },
  _cv_notch: { label: 'Official rating', face: 'bonds', get: r => { const k = cvSafe(() => bdRank(r.bd_official_l), null); return k === null ? null : 21 - k; },
    fmt: v => { const i = 21 - Math.round(v); return (typeof BD_LADDER !== 'undefined' && BD_LADDER[i]) || String(v); } },
  /* balance-sheet businesses (2026-09-26): P/B against ROE, and the Book lens's implied against delivered ROE */
  roe: { label: 'ROE', face: 'fund', get: r => (cvFin(r.roe) ? r.roe : null), fmt: v => fmtNum(v, 1) + '%' },
  pb: { label: 'P/B', face: 'fund', get: r => (cvFin(r.pb) && r.pb > 0 ? r.pb : null), fmt: v => fmtNum(v, 2) + '×' },
  vm_roe_act: { label: 'Delivered ROE (Book lens)', face: 'cap', get: r => (cvFin(r.vm_roe_act) ? r.vm_roe_act : null), fmt: v => fmtNum(v, 1) + '%' },
  vm_roe_impl: { label: 'Implied ROE (Book lens)', face: 'cap', get: r => (cvFin(r.vm_roe_impl) ? r.vm_roe_impl : null), fmt: v => fmtNum(v, 1) + '%' },
};
const CV_SC_DEFAULT = {
  perf: ['r_6m', 'r_1m'], fund: ['rev_g', 'fwd_pe'], cap: ['_cv_del', 'req_cagr'],
  bonds: ['_cv_notch', 'bd_gs_w'], val: ['vm_mult_peer', 'vm_mult_own'],
};
const CV_SC_BOOK = { fund: ['roe', 'pb'], cap: ['vm_roe_act', 'vm_roe_impl'] };   // banks, insurers, lenders: no DCF, book is the anchor
const CV_SC_DIAG = new Set(['_cv_del|req_cagr', 'vm_mult_peer|vm_mult_own', 'vm_roe_act|vm_roe_impl']);
function cvScOptions(face, cols) {
  const opts = [];
  for (const [k, d] of Object.entries(CV_SC_DERIVED)) if (d.face === face) opts.push({ key: k, label: d.label, get: d.get, fmt: d.fmt });
  for (const c of cols) {
    if (!cvStatable(c, face) || c.key === 'symbol' || c.key === 'name') continue;
    opts.push({ key: c.key, label: c.label, get: r => cvVal(c, r), fmt: v => cvPlain(cvMedHtml(c, v, CV.peers ? CV.peers.S : {})) });
  }
  return opts;
}
function cvDrawPeerCharts(S, P, face, cols, rows, tok) {
  const box = id => CV.el && CV.el.querySelector('#' + id);
  const rp = box('cv-relperf'), sc = box('cv-scatter'), sel = box('cv-scsel');
  const opts = cvScOptions(face, cols);
  const book = typeof cmpIsBook === 'function' && cvSafe(() => cmpIsBook(S), false);
  const dflt = (book && CV_SC_BOOK[face]) || CV_SC_DEFAULT[face] || CV_SC_DEFAULT.perf;   // the Summary face: the Performance pair
  const want = CV.sc[face] || { x: dflt[0], y: dflt[1] };
  let ox = opts.find(o => o.key === want.x), oy = opts.find(o => o.key === want.y);
  if ((!ox || !oy) && !CV.sc[face] && face === 'val' && typeof cmpLensPair === 'function') {
    const lp = cvSafe(() => cmpLensPair(S), null);    // the lens's own delivered → implied columns
    if (lp) { ox = opts.find(o => o.key === lp[0]) || ox; oy = opts.find(o => o.key === lp[1]) || oy; }
  }
  ox = ox || opts[0]; oy = oy || opts[1] || opts[0];
  if (sel) {
    const mk = (ax, cur) => `<label>${ax.toUpperCase()} <select data-cvsc="${ax}">${opts.map(o => `<option value="${esc(o.key)}"${cur && o.key === cur.key ? ' selected' : ''}>${esc(o.label)}</option>`).join('')}</select></label>`;
    const fsel = `<label>Face <select data-cvscface>${CV_FACES.map(([f, lab]) => `<option value="${f}"${f === face ? ' selected' : ''}>${esc(lab)}</option>`).join('')}</select></label>`;
    sel.innerHTML = fsel + (opts.length ? mk('x', ox) + mk('y', oy) : '');
  }
  if (!cvHasCVC()) {
    if (rp) rp.innerHTML = cvBoxWait();
    if (sc) sc.innerHTML = cvBoxWait();
    return;
  }
  if (sc && ox && oy && typeof cmpPositioning === 'function') {
    /* company_compare.js draws it: pinned peers in colour, corner labels, outliers on the edge */
    try { cmpPositioning(sc, { face, cols, rows, S, ox, oy }); } catch (e) { console.error('positioning', e); }
  } else if (sc && ox && oy) {
    const pts = rows.map(r => ({ sym: dispSym(r.symbol), name: r.name || '', x: ox.get(r), y: oy.get(r), self: r.symbol === S.symbol }));
    const pos = k => pts.every(p => p[k] === null || p[k] > 0);
    const logY = (oy.key === 'bd_gs_w') && pos('y');
    CVC.scatter(sc, {
      rows: pts, xLabel: ox.label, yLabel: oy.label, xFmt: ox.fmt, yFmt: oy.fmt,
      diag: CV_SC_DIAG.has(ox.key + '|' + oy.key), logX: false, logY, height: 280,
    });
  }
  if (rp) {
    CVC.relPerf(rp, {
      subject: { sym: dispSym(S.symbol), name: S.name || '', closes: cvCloses(S.symbol) },
      peers: P.rows.map(r => ({ sym: dispSym(r.symbol), name: r.name || '', closes: cvCloses(r.symbol) })),
      label: 'peer median', height: 280,
    });
  }
}

/* ═════════════════════════════ 7. CAVEATS, FINDER, ORCHESTRATION, BOOT ═════════════════════════════ */

function cvCaveatsHtml(S, P) {
  const env = cvEnv();
  const feeds = [
    ['Markets rows (identity, returns, momentum)', env && env.as_of],
    ['closes (1D, relative performance)', cvSpark() && cvSpark().as_of],
    ['fundamentals', (typeof fundData !== 'undefined' && fundData && fundData.as_of) || (CV_PK.ok && CV_PK.fund.as_of)],
    ['capital / reverse DCF', (typeof valData !== 'undefined' && valData && valData.as_of) || (CV_PK.ok && CV_PK.val.as_of)],
    ['valuation models', (typeof vmData !== 'undefined' && vmData && vmData.as_of) || (CV_PK.ok && CV_PK.vm.as_of)],
    ['bonds face', (typeof bondsData !== 'undefined' && bondsData && bondsData.meta && bondsData.meta.as_of) || (CV_PK.ok && CV_PK.bd.meta && CV_PK.bd.meta.as_of)],
    ['bonds pack (ratings, curve, history)', CV.cb && CV.cb.meta && CV.cb.meta.as_of],
  ].filter(f => f[1]);
  const rule = 'Peers: the Markets universe minus this company, its other share classes and listings, and duplicate lines (one row per company). '
    + 'Competitors ranks companies by how closely their daily moves track this one over six months, net of each market’s own move, with a nudge for the same industry and sector (correlations under 0.15 never count). '
    + 'It leads only when the market rejects the TradingView industry label (home-market industry peers trading with it at a median correlation under 0.25), the co-moving set is solid (0.30 or more) and at least 30% of it shares the sector; otherwise the Industry set leads. '
    + 'Industry cuts also require the same sector (Indian exchange sector names are read on the GICS axis). '
    + 'Similar size = ¼×–4× its US-dollar market cap (1/10×–10×, then 1/30×–30×, for Competitors and Trades with); under 5 peers the size filter is dropped, then the next cut is used; at most 20. '
    + 'Your ✕ removals and + additions are kept per company in this browser. Medians exclude this company; Rank 1 = best in the column’s own direction.';
  /* visible: one line (the date most feeds share, the exceptions, the no-fair-value rule); the rest folds behind + (2026-10-20) */
  const day = f => String(f[1]).slice(0, 10), cnt = {};
  feeds.forEach(f => { cnt[day(f)] = (cnt[day(f)] || 0) + 1; });
  const main = Object.keys(cnt).sort((a, b) => cnt[b] - cnt[a] || (a < b ? 1 : -1))[0];
  const odd = feeds.filter(f => day(f) !== main).map(f => `${esc(f[0].replace(/\s*\(.*\)$/, ''))} ${esc(day(f))}`);
  const full = `<p><b>As of</b> — ${feeds.map(f => `${esc(f[0])} <b>${esc(day(f))}</b>`).join(' · ') || '—'}.</p><p>${esc(rule)}</p>`
    + '<p>Sources: TradingView screener fundamentals and prices; bonds FINRA/TRACE (4h-delayed) + European venues; ratings from the Bonds &amp; Credit pack. '
    + 'The ◆ Capital reverse-DCF figures are descriptive (what the price needs), not a forecast — see each column’s ⓘ.</p>';
  /* one line (2026-11-28 revamp): the dates and the no-fair-value rule ride on the fold's own summary line */
  const lab = `Sources &amp; dates <span class="cv-more-s">— ${main ? `data as of <b>${esc(main)}</b>${odd.length ? ` (${odd.join(' · ')})` : ''} · ` : ''}nothing on this page is a fair value or a price target · how peers are picked</span>`;
  return typeof finMore === 'function' ? finMore('cv-cav', lab, full)
    : `<details class="cv-more"><summary>${lab}</summary><div class="cv-more-b">${full}</div></details>`;
}

/* ---- the finder: symbol or name over the Markets rows, top 8, keyboard-driven ---- */
function cvFindInput() { return CV.el && CV.el.querySelector('.cv-find input'); }
function cvSugBox() { return CV.el && CV.el.querySelector('.cv-find .cv-sug'); }
function cvSugClose() { const b = cvSugBox(); if (b) b.hidden = true; CV.sug = []; CV.sugI = -1; }
function cvFocusFind() { const i = cvFindInput(); if (i) { i.focus(); i.select(); } }
function cvSetFindMode(mode) {
  CV.findMode = mode;
  const f = CV.el && CV.el.querySelector('.cv-find');
  if (!f) return;
  f.classList.toggle('cv-find-add', mode === 'add');
  const i = f.querySelector('input');
  if (i) i.placeholder = mode === 'add' ? '+ add a peer — symbol or name' : '⌕ find a company';
}
function cvSuggest(q) {
  const box = cvSugBox();
  if (!box) return;
  q = String(q || '').trim();
  if (!q) { cvSugClose(); return; }
  const idx = cvIndex();
  if (!idx) {
    box.hidden = false;
    box.innerHTML = '<div class="cv-sug-empty">Loading the Markets rows…</div>';
    cvBase().then(() => { const i = cvFindInput(); if (i && i.value.trim()) cvSuggest(i.value); });
    return;
  }
  const Q = q.toUpperCase(), ql = q.toLowerCase();
  const res = [];
  for (const [s, r] of idx) {
    const d = String(dispSym(s)).toUpperCase(), su = s.toUpperCase(), nm = String(r.name || '').toLowerCase();
    let sc = -1;
    if (d === Q || su === Q) sc = 0;
    else if (d.startsWith(Q) || su.startsWith(Q)) sc = 1;
    else if (nm.startsWith(ql)) sc = 2;
    else if ((' ' + nm).includes(' ' + ql)) sc = 3;
    else if (ql.length >= 3 && nm.includes(ql)) sc = 4;
    if (sc >= 0) res.push([sc, cvStopped(s) ? 1 : 0, -(r.mcap || 0), r]);
  }
  /* a stopped line is still found (its old ticker lands on a page that explains), after the live ones */
  res.sort((a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2]);
  CV.sug = res.slice(0, 8).map(x => x[3]);
  CV.sugI = CV.sug.length ? 0 : -1;
  cvSugPaint();
}
function cvSugPaint() {
  const box = cvSugBox();
  if (!box) return;
  box.hidden = false;
  if (!CV.sug.length) { box.innerHTML = '<div class="cv-sug-empty">No company matches.</div>'; return; }
  box.innerHTML = CV.sug.map((r, i) => {
    const x = cvLs(r.symbol), dead = !!x && CV_LS_NT.has(x.st);
    const tag = !x ? '' : x.st === 'moved' && x.to ? `now ${dispSym(x.to)}` : x.st === 'merged' && x.to ? `merged → ${dispSym(x.to)}`
      : x.st === 'feed' ? 'price stale' : x.st === 'halted' ? 'suspended' : `stopped ${cvLsDate(x.last).replace(/^\d+ /, '')}`;
    return `<div class="cv-sug-it${i === CV.sugI ? ' on' : ''}${dead ? ' dead' : ''}" data-cvsug="${i}" role="option"${x ? ` data-tip="${esc(cvLsLine(r.symbol, x))}"` : ''}>`
      + `<b>${esc(dispSym(r.symbol))}</b><span class="nm">${esc(r.name || '')}</span>`
      + `<span class="mk">${tag ? `<em class="ls">${esc(tag)}</em> ` : ''}${esc(r.region || '')}${_pos(r.mcap) ? ' · ' + fmtMoney(r.mcap) : ''}</span></div>`;
  }).join('');
}
function cvPick(i) {
  const r = CV.sug[i];
  if (!r) return;
  const inp = cvFindInput();
  if (inp) inp.value = '';
  cvSugClose();
  if (CV.findMode === 'add' && CV.S) {
    cvSetFindMode('go');
    if (r.symbol === CV.S.symbol) return;
    const ed = cvPeerEdits(CV.S.symbol);
    ed.rm = ed.rm.filter(s => s !== r.symbol);
    if (!ed.add.includes(r.symbol)) ed.add.push(r.symbol);
    cvPeerEditsSave(CV.S.symbol, ed);
    cvRepaintPeers();
    return;
  }
  cvGo(r.symbol);
}

/* ---- orchestration: paint what is in hand, then fill in as each feed lands ---- */
function cvQ(id) { return CV.el ? CV.el.querySelector('#' + id) : null; }
function cvRender() {
  cvNormSec();                                           // the page markup picks its pane from CV.sec
  const tok = ++CV.token;
  const el = cvLayer();
  CV.S = null; CV.peers = null;
  if (!CV.sym) { el.innerHTML = cvFinderOnlyHtml(); return; }
  const S0 = cvIndex() ? cvResolve() : null;
  el.innerHTML = cvScoped(() => cvPageHtml(S0));
  cvTopVar();
  cvBase().then(() => {
    if (tok !== CV.token) return null;
    const S = cvResolve();
    if (!S) {
      const env = cvEnv();
      el.innerHTML = cvFinderOnlyHtml(env
        ? `<b>${esc(CV.sym)}</b> is not in the Markets universe (16k companies across 22 markets), so there is no company page for it. `
          + `Its chart is one click away: <a href="${esc(tvUrl(CV.sym))}" target="_blank" rel="noopener">${esc(CV.sym)} on TradingView ↗</a>.`
        : 'The Markets data (rotation.json) could not be loaded — try again in a moment.');
      return null;
    }
    CV.want = null;
    if (S.symbol !== CV.sym) { CV.sym = S.symbol; cvSyncHash(); }
    cvLsSet(CV_LS_LAST, S.symbol);                       // remembered only once it resolves
    cvNavSync();
    CV.S = S;
    if (S0 !== S) { el.innerHTML = cvScoped(() => cvPageHtml(S)); cvTopVar(); }
    cvPlace();                                           // the header may have re-wrapped while the feeds loaded
    const cav = cvQ('cv-cav'); if (cav) cav.innerHTML = cvCaveatsHtml(S);
    /* 2026-10-01: the Financials tab needs no feed beyond rotation.json — paint it now, before the 19 MB
       fundamentals arrive; the cvRepaintPeers call after cvFull only refreshes its "vs peers" line */
    /* 2026-10-27: only when that tab is the one open — otherwise their files (backlog.json alone is 400 KB
       gzip) shared the wire with the peer buckets; they are painted with the peers a moment later, or the
       moment their tab is clicked (cvSetSec) */
    cvSecEarly(S);
    return cvFull().then(() => {
      if (tok !== CV.token) return null;
      cvPlace();
      cvPaintHead(S);
      cvRepaintPeers();
      return cvLoadCB().then(() => {
        if (tok !== CV.token) return;
        cvPaintHead(S);                                  // the Bonds & Credit link needs the pack
        cvPaintBondsBlock(S, tok);
        const c2 = cvQ('cv-cav'); if (c2) c2.innerHTML = cvCaveatsHtml(S, CV.peers);
        if (CV.bootMarkets) {                                  // the page is up: Markets goes underneath when the browser is idle (cold boot only)
          if (window.requestIdleCallback) requestIdleCallback(() => { if (CV.bootMarkets) CV.bootMarkets(); }, { timeout: 6000 });
          else setTimeout(() => { if (CV.bootMarkets) CV.bootMarkets(); }, 400);
        }
      });
    });
  }).catch(err => {
    console.error('Company view failed', err);
    if (tok === CV.token) { const p = cvQ('cv-peers'); if (p) p.innerHTML = '<h3>Peers</h3><p class="cv-note">Something failed while building this page — the console has the error.</p>'; }
  });
}
function cvPaintHead(S) { return cvScoped(() => cvPaintHead0(S)); }
function cvPaintHead0(S) {
  const ov = cvQ('cv-ov'), st = cvQ('cv-strip'), bd = cvQ('cv-band'), lb = cvQ('cv-lsb');
  if (ov) ov.innerHTML = cvHeadHtml(S);
  if (st) st.innerHTML = cvStripHtml(S);
  if (bd) bd.innerHTML = cvBandHtml(S);
  if (lb) lb.innerHTML = cvLsHtml(S);
}
/* the peer SET changed (cut, size, edits, first paint): verdict + table + charts */
function cvRepaintPeers() {
  const S = CV.S;
  if (CV_PK.ok && S && cvEnv()) {
    /* pack mode: pick on the index, then make sure every chosen peer has its full row before painting */
    const k1 = CV._pk1; CV._pk1 = null;
    const P = (k1 && k1.S === S && k1.key === cvPickKey(S)) ? k1.P : cvSafe(() => cvScoped(() => cvPickPeers(S)), null);
    const need = P ? P.rows.filter(r => !CV_PK.hyd.has(r.symbol)).map(r => r.symbol) : [];
    if (need.length) {
      const tok = CV.token;
      const tw = cvQ('cv-tw'); if (tw) tw.innerHTML = '<p class="cv-note">Reading the peers…</p>';
      cvHydrate(need).then(() => { if (tok === CV.token && CV.open) cvRepaintPeers(); });
      return;
    }
    CV._pp = { S, P };
  }
  return cvScoped(cvRepaintPeers0);
}
function cvRepaintPeers0() {
  const S = CV.S;
  if (!S || !cvEnv()) return;
  CV.peers = (CV._pp && CV._pp.S === S) ? CV._pp.P : cvSafe(() => cvPickPeers(S), null);
  CV._pp = null;
  const v = cvQ('cv-verdict');
  if (!CV.peers) { if (v) v.innerHTML = '<p class="cv-note">No peer set could be built.</p>'; return; }
  if (v) v.innerHTML = cvSafe(() => cvVerdictHtml(S, CV.peers), '<p class="cv-note">The verdict could not be built.</p>');
  if (typeof cmpRender === 'function') { try { cmpRender(S, CV.peers); } catch (e) { console.error('charts tab', e); } }
  if (typeof cmpBizRender === 'function') { try { cmpBizRender(S, CV.peers); } catch (e) { console.error('business card', e); } }
  if (typeof finRender === 'function') { try { finRender(S, CV.peers); } catch (e) { console.error('financials tab', e); } }
  if (typeof blgRender === 'function') { try { blgRender(S, CV.peers); } catch (e) { console.error('backlog tab', e); } }
  if (typeof plabRender === 'function') { try { plabRender(S, CV.peers); } catch (e) { console.error('product tab', e); } }
  if (typeof eddRender === 'function') { try { eddRender(S, CV.peers); } catch (e) { console.error('earnings tab', e); } }
  if (CV.sec === 'market') cvSafe(() => cvMktShow());
  if (typeof mvRender === 'function') { try { mvRender(S, CV.peers); } catch (e) { console.error('moves tab', e); } }
  if (typeof dosRender === 'function') { try { cvScoped(() => dosRender(S, CV.peers)); } catch (e) { console.error('360° tab', e); } }
  if (typeof dbtRender === 'function') { try { dbtRender(S); } catch (e) { console.error('debt card', e); } }
  const np = cvQ('cv-n-peers'); if (np) np.textContent = String(CV.peers.rows.length);
  cvRepaintTable();
}
/* the VIEW of the set changed (face, sort, lens): table + charts only */
function cvRepaintTable() { return cvScoped(cvRepaintTable0); }
function cvRepaintTable0() {
  const S = CV.S, P = CV.peers;
  const sec = cvQ('cv-peers');
  if (!S || !P || !sec) return;
  let face = CV.face;
  if (face === 'sum' && typeof cmpH2hTableHtml !== 'function') face = 'perf';    // the charts file did not load: a Markets face
  sec.innerHTML = cvPeersHtml(P, face);
  const tw = cvQ('cv-tw');
  if (face === 'sum') {                                  // Summary: company_compare.js draws it (the old Charts ▸ Head to head)
    if (tw) {
      let h = '';
      try { h = cmpH2hTableHtml(S, P); } catch (e) { console.error('peers summary table', e); }
      tw.innerHTML = h || '<p class="cv-note">The summary table could not be built — the console has the error.</p>';
      if (typeof cmpH2hStick === 'function') cvSafe(() => cmpH2hStick());
    }
    cvDrawPeerCharts(S, P, 'perf', cvFaceCols('perf', S), [S, ...P.rows], CV.token);
    return;
  }
  const cols = cvFaceCols(face, S);
  const all = cvFaceRows(face, [S, ...P.rows], S);
  const Sf = all[0], peersF = all.slice(1);
  const stats = {};
  for (const c of cols) { const st = cvStat(c, face, Sf, peersF); if (st) stats[c.key] = st; }
  if (tw) {
    /* the row options are the Summary face's own (one state in company_compare.js): pins, Pinned only, Group by market */
    const hs = typeof cmpH2hState === 'function' ? cvSafe(() => cmpH2hState(), null) : null;
    const pins = (typeof CMP !== 'undefined' && CMP.S === S && Array.isArray(CMP.pins)) ? CMP.pins : [];
    const sortCol = cols.find(c => c.key === CV.sort.key) || cols.find(c => c.key === 'mcap') || null;
    const o = { pins, rows: hs ? hs.rows : 'all', byMkt: !!(hs && hs.byMkt), foldM: (hs && hs.foldM) || [], sortCol, sortDir: CV.sort.dir === 'asc' ? 1 : -1 };
    tw.innerHTML = cvTableHtml(face, cols, Sf, cvSortPeers(peersF, cols), stats, o);
    cvSafe(() => freezeIdentityCols(tw));
  }
  cvDrawPeerCharts(Sf, P, face, cols, all, CV.token);
}
function cvPaintBondsBlock(S, tok) {
  const r = cvScoped(() => cvPaintBondsBlock0(S, tok));
  if (typeof finHeadRefresh === 'function') cvSafe(() => finHeadRefresh());   // Financials ▸ Bonds & debt: its chip, badge and card need the pack
  return r;
}
function cvPaintBondsBlock0(S, tok) {
  const box = cvQ('cv-bonds'), cr = cvQ('cv-credit');
  if (!box && !cr) return;
  const bl = cvBondLine(S);
  const r = cvCbRow(bl);
  const nb = cvQ('cv-n-bonds'); if (nb) nb.textContent = r ? String(cvFin(r.n_all) ? r.n_all : cvFin(r.n) ? r.n : (r.bonds || []).length) : '';
  if (!CV.cb) {
    const msg = '<p class="cv-note">The bonds pack (company_bonds.json) could not be loaded.</p>';
    if (box) box.innerHTML = '<h3>Bonds</h3>' + msg;
    if (cr) cr.innerHTML = '<h3>Credit</h3>' + msg;
    return;
  }
  if (!r) {
    if (box) box.innerHTML = cvNoBondsHtml(S);
    if (cr) cr.innerHTML = cvNoBondsHtml(S).replace('<h3>Bonds</h3>', '<h3>Credit</h3>');
    return;
  }
  if (cr) cr.innerHTML = cvCreditSnapHtml(S, r, bl);
  if (box) box.innerHTML = cvBondsHtml(S, r, bl);
  cvDrawBonds(bl === S.symbol ? S : (cvIndex().get(bl) || S), r, tok);
}

/* ---- sub-tabs: Overview · Peers · Bonds ---- */
function cvSetSec(id) {
  if (CV_SEC_ALIAS[id]) { CV.fsub = CV_SEC_ALIAS[id][1]; id = CV_SEC_ALIAS[id][0]; }
  if (!CV_SEC_IDS.has(id)) return;
  CV.sec = id;
  cvSyncHash();
  cvShowPane();
  if (CV.S && !CV.peers) cvSecEarly(CV.S);       // clicked before the peers landed: paint that tab now
}
/* Financials (with its Earnings, Backlog and Bonds & debt views) and Product read their own files, not the peer buckets: painted ahead
   of the peers only when their tab is the one showing (each render is keyed on the company, so a repeat call just repaints) */
function cvSecEarly(S) {
  cvNormSec();
  if (CV.sec === 'financials' && typeof finRender === 'function') { try { cvScoped(() => finRender(S, null)); } catch (e) { console.error('financials tab', e); } }
  if (CV.sec === 'financials' && typeof blgRender === 'function') { try { cvScoped(() => blgRender(S, null)); } catch (e) { console.error('backlog view', e); } }
  if (CV.sec === 'product' && typeof plabRender === 'function') { try { cvScoped(() => plabRender(S, null)); } catch (e) { console.error('product tab', e); } }
  if (CV.sec === 'financials' && typeof eddRender === 'function') { try { cvScoped(() => eddRender(S, null)); } catch (e) { console.error('earnings tab', e); } }
  if (CV.sec === 'moves' && typeof mvRender === 'function') { try { mvRender(S, null); } catch (e) { console.error('moves tab', e); } }
  if (CV.sec === 'dossier' && typeof dosRender === 'function') { try { cvScoped(() => dosRender(S, null)); } catch (e) { console.error('360° tab', e); } }
  if (CV.sec === 'financials' && typeof dbtRender === 'function') { try { cvScoped(() => dbtRender(S)); } catch (e) { console.error('debt card', e); } }
  if (typeof aicRender === 'function') { try { aicRender(S); } catch (e) { console.error('AI compute tab', e); } }   // every open: shows the button only for covered companies; paints only when that tab shows
  if (typeof caseRender === 'function') { try { caseRender(S); } catch (e) { console.error('Case tab', e); } }   // every open: shows the button only for companies with a case file
  if (typeof aimRender === 'function') { try { aimRender(S); } catch (e) { console.error('AI models tab', e); } }   // every open: shows the button only for AI-lab companies
  if (typeof lscRender === 'function') { try { lscRender(S); } catch (e) { console.error('Landscape tab', e); } }   // every open: shows the button and the Overview card only for companies a sector landscape covers
}
function cvShowPane() {
  cvNormSec();
  if (!CV.el) return;
  CV.el.querySelectorAll('[data-cvpane]').forEach(p => { p.hidden = p.dataset.cvpane !== CV.sec; });
  cvHdSync();                                    // the full header on Overview, the band elsewhere — before the pane is measured
  CV.el.querySelectorAll('.cv-subnav [data-cvsec]').forEach(b => {
    const on = b.dataset.cvsec === CV.sec;
    b.classList.toggle('on', on); b.setAttribute('aria-selected', on ? 'true' : 'false');
  });
  /* keep the tab bar in view: if the page is scrolled past the pane's top, go back to it */
  const pane = CV.el.querySelector(`[data-cvpane="${CV.sec}"]`), top = CV.el.querySelector('.cv-top');
  if (pane) { const y = pane.offsetTop - (top ? top.offsetHeight : 0) - 6; if (CV.el.scrollTop > y) CV.el.scrollTop = Math.max(0, y); }
  /* a table or chart laid out while its pane was hidden measured zero widths */
  if (CV.sec === 'peers') {
    const tw = cvQ('cv-tw'); if (tw) cvSafe(() => freezeIdentityCols(tw));
    if (typeof cmpH2hStick === 'function') requestAnimationFrame(() => cvSafe(() => cmpH2hStick()));   // the Summary face's frozen columns
  }
  if (cvHasCVC() && CVC.redraw) requestAnimationFrame(() => cvSafe(() => CVC.redraw()));
  if (typeof cmpRedraw === 'function') requestAnimationFrame(() => cvSafe(() => cmpRedraw()));
  if (typeof finRedraw === 'function') requestAnimationFrame(() => cvSafe(() => finRedraw()));
  if (typeof blgRedraw === 'function') requestAnimationFrame(() => cvSafe(() => blgRedraw()));
  if (typeof plabRedraw === 'function') requestAnimationFrame(() => cvSafe(() => plabRedraw()));
  if (typeof eddRedraw === 'function') requestAnimationFrame(() => cvSafe(() => eddRedraw()));
  if (typeof mvRedraw === 'function') requestAnimationFrame(() => cvSafe(() => mvRedraw()));
  if (typeof dosRedraw === 'function') requestAnimationFrame(() => cvSafe(() => dosRedraw()));
  if (typeof aicRedraw === 'function') requestAnimationFrame(() => cvSafe(() => aicRedraw()));
  if (typeof caseRedraw === 'function') requestAnimationFrame(() => cvSafe(() => caseRedraw()));
  if (typeof aimRedraw === 'function') requestAnimationFrame(() => cvSafe(() => aimRedraw()));
  if (typeof lscRedraw === 'function') requestAnimationFrame(() => cvSafe(() => lscRedraw()));
  if (CV.sec === 'market') cvSafe(() => cvMktShow());
}

/* ---- All companies sub-tab (2026-11-28, owner: "thesis of all companies on one separate tab only") ----
   Every cross-company board lives here, not on the company tabs. Each module registers its boards in
   window.CV_BOARDS = [{ id, label, order, count?(), render(el, S), redraw?() }] (contract: state/briefs/cv-revamp.md);
   this tab draws one chip line from that list and paints the chosen board, keyed on board + company. */
function cvBoards() {
  const seen = new Set();
  return (window.CV_BOARDS || [])
    .filter(b => b && b.id && typeof b.render === 'function' && !seen.has(b.id) && seen.add(b.id))
    .sort((a, b) => (a.order || 99) - (b.order || 99));
}
function cvOpenBoard(id) {
  if (id) { CV.board = id; cvLsSet('cv.board', id); }
  if (CV.sec !== 'market') cvSetSec('market');
  else { cvSyncHash(); cvMktShow(); }
}
function cvMktShow() {
  const host = cvQ('cv-mkt');
  if (!host || !CV.el) return;
  const B = cvBoards();
  if (!B.length) { host.innerHTML = '<div class="cv-empty">No cross-company boards are loaded yet.</div>'; return; }
  let id = CV.board || cvLsGet('cv.board') || B[0].id;
  if (!B.some(b => b.id === id)) id = B[0].id;
  CV.board = id;
  const S = CV.S || null, sym = S ? S.symbol : '', b = B.find(x => x.id === id);
  const key = id + '|' + sym + '|' + B.length;
  if (host.dataset.key === key) {                 // already painted for this board + company: just re-measure
    if (typeof b.redraw === 'function') requestAnimationFrame(() => cvSafe(() => b.redraw()));
    return;
  }
  host.dataset.key = key;
  const chips = B.map(x => {
    const n = typeof x.count === 'function' ? cvSafe(() => x.count(), '') : '';
    return `<button type="button" role="tab" class="cv-chip${x.id === id ? ' on' : ''}" data-cvboard="${esc(x.id)}" aria-selected="${x.id === id}">${esc(x.label || x.id)}${n ? `<span class="n">${esc(String(n))}</span>` : ''}</button>`;
  }).join('');
  host.innerHTML = `<div class="cv-mkt-head"><h3>All companies <span class="muted">— boards that rank every covered company${sym ? ` · ${esc(dispSym(sym))} highlighted where it appears` : ''}</span></h3>`
    + `<nav class="cv-mkt-chips" role="tablist" aria-label="Cross-company boards">${chips}</nav></div><div class="cv-mkt-body"></div>`;
  const body = host.querySelector('.cv-mkt-body');
  try { b.render(body, S); } catch (e) { console.error('board ' + id, e); body.innerHTML = '<div class="cv-empty">This board could not be drawn.</div>'; }
  if (typeof b.redraw === 'function') requestAnimationFrame(() => cvSafe(() => b.redraw()));
}

/* ---- events inside the layer ---- */
function cvOnLayerClick(e) {
  const t = e.target;
  if (!t || !t.closest) return;
  if (t.closest('[data-cv="back"]')) { cvLeave(); return; }
  const blm = t.closest('[data-cvbl]');                  // the bond list's "Show N more" / "Show fewer"
  if (blm) {
    e.preventDefault();
    const w = blm.closest('.cv-bondlist-wrap'), open = !!w && w.classList.toggle('open');
    blm.textContent = open ? 'Show fewer' : `Show ${fmtInt(Number(blm.dataset.cvbl) || 0)} more`;
    blm.setAttribute('aria-expanded', open ? 'true' : 'false');
    return;
  }
  /* ☆/★ in the header. The star is painted by app.js's wlStar() and its click used to
     be handled only inside #table-wrap, so here it lit correctly and did nothing. The
     action lives in wlStarToggle() (app.js); this layer just routes the click to it. */
  const star = t.closest('.wl-star');
  if (star) {
    e.preventDefault(); e.stopPropagation();
    if (typeof wlStarToggle === 'function') wlStarToggle(star.dataset.sym);
    return;
  }
  if (t.closest('[data-cvhd]')) { e.preventDefault(); cvHdToggle(); return; }
  const bb = t.closest('[data-cvboard]');
  if (bb) { e.preventDefault(); cvOpenBoard(bb.dataset.cvboard); return; }
  const sb = t.closest('[data-cvsec]');
  if (sb) {
    e.preventDefault();
    const ft = sb.dataset.cvfaceTo;                      // "Full peer table on Peers →", an Overview scorecard cell: Peers on that face
    if (ft && CV_FACE_IDS.has(ft) && ft !== CV.face) { CV.face = ft; cvRepaintTable(); }
    cvSetSec(sb.dataset.cvsec);
    return;
  }
  const od = t.closest('[data-cvold]');                  // "Open the old EQR line": no redirect for that line
  if (od) { e.preventDefault(); CV.keep = od.dataset.cvold; cvGo(od.dataset.cvold); return; }
  const go = t.closest('[data-cvgo]');
  if (go) { e.preventDefault(); cvGo(go.dataset.cvgo); return; }
  const sg = t.closest('[data-cvsug]');
  if (sg) { cvPick(+sg.dataset.cvsug); return; }
  const cut = t.closest('[data-cvcut]');
  if (cut) { CV.cut = cut.dataset.cvcut; cvSyncHash(); cvRepaintPeers(); return; }
  const fc = t.closest('[data-cvface]');
  if (fc) { CV.face = fc.dataset.cvface; cvSyncHash(); cvRepaintTable(); return; }
  if (t.closest('[data-cvsize]')) { CV.sizeOnly = !CV.sizeOnly; cvRepaintPeers(); return; }
  if (t.closest('[data-cvaddpeer]')) { cvSetFindMode('add'); cvFocusFind(); return; }
  if (t.closest('[data-cvreset]')) { if (CV.S) cvPeerEditsSave(CV.S.symbol, { rm: [], add: [] }); cvRepaintPeers(); return; }
  const rm = t.closest('[data-cvrm]');
  if (rm && CV.S) {
    const s = rm.dataset.cvrm, ed = cvPeerEdits(CV.S.symbol);
    ed.add = ed.add.filter(x => x !== s);
    if (!ed.rm.includes(s)) ed.rm.push(s);
    cvPeerEditsSave(CV.S.symbol, ed);
    cvRepaintPeers();
    return;
  }
  const th = t.closest('table.cv-table th[data-cvsort]');
  if (th) {
    if (t.closest('.info, .gate-tag, .pb-star, .pb-warn')) return;
    const k = th.dataset.cvsort;
    const col = cvFaceCols(CV.face, CV.S).find(c => c.key === k);
    if (CV.sort.key === k) CV.sort.dir = CV.sort.dir === 'asc' ? 'desc' : 'asc';
    else CV.sort = { key: k, dir: col && !col.num && !CV_RATING.has(k) ? 'asc' : (CV_DIR[k] === -1 || CV_RATING.has(k) ? 'asc' : 'desc') };
    cvRepaintTable();
    return;
  }
  const tr = t.closest('table.cv-table tbody tr[data-sym]');
  if (tr && !tr.classList.contains('cv-self') && !tr.classList.contains('cv-foot')
      && !t.closest('a, button, input, select, .wl-star, [data-dcf], [role="button"]')) {
    cvGo(tr.dataset.sym);
  }
}
function cvOnLayerInput(e) {
  if (e.target.matches && e.target.matches('.cv-find input')) cvSuggest(e.target.value);
}
function cvOnLayerKey(e) {
  if (e.target.classList && e.target.classList.contains('wl-star') && (e.key === 'Enter' || e.key === ' ')) {
    e.preventDefault();
    if (typeof wlStarToggle === 'function') wlStarToggle(e.target.dataset.sym);
    return;
  }
  if (!e.target.matches || !e.target.matches('.cv-find input')) return;
  const open = CV.sug.length && cvSugBox() && !cvSugBox().hidden;
  if (e.key === 'ArrowDown' && open) { e.preventDefault(); CV.sugI = (CV.sugI + 1) % CV.sug.length; cvSugPaint(); }
  else if (e.key === 'ArrowUp' && open) { e.preventDefault(); CV.sugI = (CV.sugI - 1 + CV.sug.length) % CV.sug.length; cvSugPaint(); }
  else if (e.key === 'Enter') { e.preventDefault(); if (open && CV.sugI >= 0) cvPick(CV.sugI); else cvSuggest(e.target.value); }
  else if (e.key === 'Escape') {
    if (open) { e.stopPropagation(); cvSugClose(); }
    else if (CV.findMode === 'add') { e.stopPropagation(); cvSetFindMode('go'); e.target.blur(); }
  }
}
function cvOnLayerChange(e) {
  const t = e.target;
  if (t.matches && t.matches('[data-cvlens]')) { CV.lens = t.value; cvRepaintTable(); return; }
  if (t.matches && t.matches('[data-cvscface]')) { if (CV_FACE_IDS.has(t.value)) { CV.face = t.value; cvSyncHash(); cvRepaintTable(); } return; }
  if (t.matches && t.matches('[data-cvsc]')) {
    const sel = CV.el.querySelectorAll('[data-cvsc]');
    const o = {};
    sel.forEach(s => { o[s.dataset.cvsc] = s.value; });
    CV.sc[CV.face] = o;
    if (CV.S && CV.peers) {
      const cols = cvFaceCols(CV.face, CV.S);
      const all = cvFaceRows(CV.face, [CV.S, ...CV.peers.rows], CV.S);
      cvDrawPeerCharts(all[0], CV.peers, CV.face, cols, all, CV.token);
    }
  }
}
document.addEventListener('mousedown', e => {           // a click outside the finder closes its list
  if (!CV.open || !e.target.closest) return;
  if (!e.target.closest('.cv-find')) { cvSugClose(); if (CV.findMode === 'add' && !e.target.closest('[data-cvaddpeer]')) cvSetFindMode('go'); }
}, true);

/* ---- the URL belongs to the view while it is open ----
   Every Markets repaint ends in renderControls → saveTabFilters → syncViewHash, which
   replaceState()s "#rotation?…" over whatever the URL says. Under an open Company view
   that would erase #company=SYM (no hashchange fires, so nothing notices) and break
   reload and Back. syncViewHash is therefore skipped while the view owns the hash; the
   tab writes its own hash again the moment the view closes (switchTab / Back). No
   app.js edit: the wrapper replaces the global binding app.js calls by name. */
(function cvGuardHash() {
  if (typeof syncViewHash !== 'function' || syncViewHash._cv) return;
  const orig = syncViewHash;
  const wrapped = function () {
    if (CV.open && cvHashSym(location.hash)) return undefined;
    return orig.apply(this, arguments);
  };
  wrapped._cv = true;
  try { syncViewHash = wrapped; } catch (e) { /* binding not writable: the view still works, the URL may drift */ }
})();

/* ---- boot: a #company= link opened cold ----
   app.js has already routed the unknown hash to Home and rewritten it to #home, so the
   inline line in index.html kept the original in window.CV_BOOT(_HASH). Put Markets
   underneath, write the company hash back as the entry the page booted on (depth 0,
   so ← Back closes in place instead of leaving the site), and open. */
(function cvBoot() {
  cvInjectNav();
  CV.hdOpen = cvLsGet(CV_LS_HD) === '1';
  const bootSym = window.CV_BOOT || cvHashSym(location.hash);
  if (!bootSym) return;
  const o = cvHashOpts(window.CV_BOOT_HASH || location.hash);
  if (o.face) CV.face = o.face;
  if (o.cut) CV.cut = o.cut;
  if (o.sec) { CV.sec = o.sec; CV.fsub = o.fsub || null; }
  if (o.board) CV.board = o.board;
  /* 2026-10-19 (load-time wave 2): Markets goes underneath AFTER this page has painted. switchTab('rotation')
     pulls rotation.json (11.7 MB) and renders the 16k-row Markets table; done first, that CPU sat between the
     pack data landing (~1.3 s on a reload) and the peers appearing (~4.7 s). Nothing here needs Markets to be
     live — ← Back / close switch the tab themselves and the hash is already the company's — so it is queued
     for the end of the first paint chain (see cvRender), with a fallback should that chain not get there. */
  CV.bootMarkets = () => {
    CV.bootMarkets = null;
    try { if (state.tab !== 'rotation') switchTab('rotation'); } catch (e) { /* app not booted */ }
    /* switchTab writes #rotation; the URL belongs to the open view, so the company hash goes back at depth 0 */
    try { if (CV.open && CV.sym) history.replaceState({ cv: 0 }, '', cvHashFor(CV.sym)); } catch (e) { /* file:// */ }
  };
  setTimeout(() => { if (CV.bootMarkets) CV.bootMarkets(); }, 12000);
  CV.sym = bootSym;
  try { history.replaceState({ cv: 0 }, '', cvHashFor(bootSym)); } catch (e) { /* file:// */ }
  cvShow(true);
})();
