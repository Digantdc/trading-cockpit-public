/* mrm_hub.js — MODEL HUB v5, CORE lane (2026-09-25). The hub's router, shared state,
   top bar and Home page, installed over the v4 Model Hub in app.js WITHOUT editing it.

   Contract: mrm-hub-research/SPEC_v5.md §3 (information architecture + hash grammar),
   §6.1 (Home), §9.4–9.5 (browser fallbacks, freshness guard) and §10 (install protocol,
   hook table, MRM.hub, global function contracts). Classic script loaded LAST of the
   three hub files (after mrm_hub_lists.js and mrm_hub_views.js, which only DEFINE
   functions): it rebinds app.js globals by name — the company.js idiom — so every call
   app.js makes by name (event handlers, refresh, the hashchange listener) reaches the
   wrapper. The two captured references (TABS.mrm.build / .custom) are reassigned
   explicitly. If any hook target is missing the install stops before touching anything
   and the v4 page works exactly as before.

   Numbers are never derived here. Every governance figure comes from mrm_hub.json
   (pipeline/build_mrm_hub.py); the only browser-side rules are the two §9.4 fallbacks
   used when that file is missing, and they mirror the builder's rules exactly.

   Global names: mrmh* exported helpers (§10.5 CORE table), mrmhCore* internals,
   MRMH_CORE constants. LISTS (mrmhList*) and VIEWS (mrmhView*) are called by name
   behind typeof guards, each with a fall-back to the original app function. */
'use strict';

const MRMH_CORE = {
  VIEWS: ['home', 'models', 'tools'],
  /* the filter keys a list segment owns — swapped as a block on every Models ⇄ Tools
     move so each segment keeps its own search, selects, flags, group and sort */
  SEG_KEYS: ['q', 'fCat', 'fStatus', 'fTier', 'fRegion', 'fUsed', 'fClass', 'fFreq', 'fRating'],
  LS_MORE: 'dash-mrm-hub-more',
  RATE_SLUG: { 'FIT': 'fit', 'LIMITED': 'limited', 'NOT FIT': 'notfit', 'NOT RELIABLE': 'notreliable', 'NOT VALIDATED': 'notvalidated' },
  RATE_TIP: {
    'FIT': 'Validated as fit for its stated use',
    'LIMITED': 'Fit for limited use, or with conditions — still a usable rating (policy §5: production needs at least "reliable with conditions")',
    'NOT FIT': 'Validated and found not fit for the stated use',
    'NOT RELIABLE': 'Validated and found not reliable',
    'NOT VALIDATED': 'No independent validation of the stated use yet',
  },
  ACT_TIP: 'Ranked by how bad (red, then amber, then grey), then by kind — policy exception, performance breach, ' +
    'overdue item, open High findings, stale outputs, change since validation, drift watch, decisions, due soon, ' +
    'monitoring coverage — then tier (1 first), then age (oldest first). Red and amber follow a written policy rule; ' +
    'grey rows have no response-time rule yet. One row per entry: its other reasons ride along muted.',
  VISIBLE_ACTS: 6,
};

/* ═══════════════════════════════ 1. DATA + STATE ═══════════════════════════════ */

/* a fresh filter snapshot for one list segment (§10.4). Models open worst-first on the
   attention key, Tools on the tier-first blast radius; both fall back to id when the
   summary is missing (every row then carries the 999 default). */
function mrmhCoreSegDefault(seg) {
  return { q: '', fCat: '', fStatus: '', fTier: '', fRegion: '', fUsed: '', fClass: '', fFreq: '', fRating: '',
           flags: [], sort: { key: seg === 'tools' ? '_hBlast' : '_hAttn', dir: 'asc' },
           group: 'none', cols: 'overview', _closed: {} };
}
function mrmhCoreSnap() {
  const s = {};
  for (const k of MRMH_CORE.SEG_KEYS) s[k] = MRM[k] || '';
  s.flags = (MRM.flags || []).slice();
  s.sort = Object.assign({}, MRM.sort);
  s.group = MRM.group || 'none';
  s.cols = MRM.cols || 'overview';
  s._closed = Object.assign({}, MRM._closed || {});
  return s;
}
function mrmhCoreRestore(s, target) {
  const t = target || MRM;
  for (const k of MRMH_CORE.SEG_KEYS) t[k] = s[k] || '';
  t.flags = (s.flags || []).slice();
  t.sort = Object.assign({}, s.sort || { key: 'id', dir: 'asc' });
  t.group = s.group || 'none';
  t.cols = s.cols || 'overview';
  t._closed = Object.assign({}, s._closed || {});
}

/* §9.5 FRESHNESS GUARD. The summary is built from one run of the feed; if the engine
   re-ran without the builder (or the other way round) the two disagree. The hub keeps
   using its own consistent summary — mixing sources would break "a number equals the
   rows it opens" — and every page says so in one muted banner. */
function mrmhData() {
  const H = MRM.hub;
  const d = H && H.data;
  if (!d) { if (H) H.stale = false; return null; }
  const env = MRM.env;
  let stale = false;
  if (env && env !== 'error' && Array.isArray(env.models) && d.src) {
    const s = d.src;
    const sum = env.summary || {};
    const pairs = [[s.run_date, env.run_date], [s.as_of, env.as_of], [s.n, env.models.length],
                   [s.open_high, sum.open_high], [s.alerts, Array.isArray(env.alerts) ? env.alerts.length : undefined]];
    stale = pairs.some(([a, b]) => !isNil(a) && !isNil(b) && String(a) !== String(b));
  }
  H.stale = stale;
  return d;
}
function mrmhE(id) {
  const d = mrmhData();
  return (d && d.entries && id && d.entries[id]) || null;
}
function mrmhSeg() {
  const v = MRM.view;
  return (v === 'home' || v === 'models' || v === 'tools') ? v : null;
}
/* model or tool, from the summary, then the (boot or full) feed, then the id prefix —
   the prefix is what the ids were designed to encode, so it is a safe last resort */
function mrmhCoreClsOf(id) {
  const e = mrmhE(id);
  if (e && e.cls) return e.cls === 'tool' ? 'tool' : 'model';
  try { const m = mrmModel(id); if (m) return mrmIsTool(m) ? 'tool' : 'model'; } catch (e2) { /* feed not usable */ }
  return /^T-/i.test(String(id || '')) ? 'tool' : 'model';
}

/* mrm_hub.json is ~30 KB and fetched only by the hub; Home paints from it alone. On
   arrival: the list lane refreshes its column tooltips, a chip parsed from the URL
   before the file existed is applied, and the page repaints. A missing or malformed
   file marks the summary ABSENT, which every page degrades on (§9.5). */
function mrmhLoad() {
  const H = MRM.hub;
  if (H.loading) return H.loading;
  H.loading = Promise.resolve().then(() => mrmFetch('mrm_hub.json')).then(d => {
    if (d && typeof d === 'object' && d.entries && typeof d.entries === 'object') { H.data = d; H.absent = false; }
    else { H.data = null; H.absent = true; }
  }, e => {
    H.data = null; H.absent = true;
    console.warn('[mrm-hub] summary load failed', e);
  }).then(() => {
    /* a failure while repainting must not mark a good summary as absent */
    if (typeof mrmhListSyncDefs === 'function') {
      try { mrmhListSyncDefs(); } catch (e) { console.warn('[mrm-hub] mrmhListSyncDefs failed', e); }
    }
    const p = H.pendingChip;
    H.pendingChip = null;
    try { if (p && H.data) mrmhCorePendingApply(p); } catch (e) { console.warn('[mrm-hub] pending chip failed', e); }
    try { if (typeof state !== 'undefined' && state.tab === 'mrm') render(); } catch (e) { console.warn('[mrm-hub] repaint after the summary failed', e); }
  });
  return H.loading;
}
/* the pending chip belongs to the segment that was entered; if the reader has moved to
   the other segment meanwhile it is written into that segment's parked snapshot. The
   lens the URL named wins over the chip's own, exactly as when the data was already
   here (mrmhEnterSeg applies the chip first, then the hash lens). */
function mrmhCorePendingApply(p) {
  const H = MRM.hub;
  const target = H.live === p.seg ? MRM : Object.assign(mrmhCoreSegDefault(p.seg), H.segState[p.seg] || {});
  if (!mrmhCoreApplyChip(p.seg, p.chip, target)) return;
  if (p.seg === 'models' && p.lens && mrmhCoreLensOk(p.lens)) target.cols = p.lens;
  if (target === MRM) { try { mrmFixSort(); } catch (e) { /* ignore */ } }
  else H.segState[p.seg] = target;
}

/* ═══════════════════════════════ 2. CHIPS ═══════════════════════════════
   A chip is a named view over a segment (§3.2). It lives in MRM.flags as the single
   'h:<chip>' key whose MRM_FLAGS entry is excl 'hview', so the app's own filter row
   lists it with a ✕ and mrmInvRows filters on it with no change. */
function mrmhCoreChipCat(chip, seg) {
  const d = mrmhData();
  const list = (d && d.chips && Array.isArray(d.chips[seg])) ? d.chips[seg] : [];
  return list.find(c => c && c.id === chip) || null;
}
function mrmhCoreActiveChip(target) {
  const t = target || MRM;
  for (const k of (t.flags || [])) {
    const f = MRM_FLAGS[k];
    if ((f && f.excl === 'hview') || /^h:/.test(k)) return k.replace(/^h:/, '');
  }
  return null;
}
/* dropping a chip also drops the sort it brought (Validation by Next due, Open High
   desc …) so the plain list reads worst-first again; a sort the reader chose stays.
   `was` names the chip when the caller already removed the flag (the app's Clear). */
function mrmhCoreDropChip(target, seg, was) {
  const t = target || MRM;
  const cur = was || mrmhCoreActiveChip(t);
  t.flags = (t.flags || []).filter(k => !(/^h:/.test(k) || (MRM_FLAGS[k] && MRM_FLAGS[k].excl === 'hview')));
  const s = cur && seg ? mrmhCoreSortOf((mrmhCoreChipCat(cur, seg) || {}).sort) : null;
  if (s && t.sort && t.sort.key === s.key && t.sort.dir === s.dir) t.sort = mrmhCoreSegDefault(seg).sort;
}
/* the list lane owns the flag definitions; without it the core defines the same flag
   from the entry's own chip list, so a Home link still opens exactly its rows */
function mrmhCoreChipFlag(chip, seg) {
  if (typeof mrmhListChipFlag === 'function') {
    try { return mrmhListChipFlag(chip, seg) || null; } catch (e) { console.warn('[mrm-hub] mrmhListChipFlag failed', e); }
  }
  const cat = mrmhCoreChipCat(chip, seg);
  if (!cat) return null;
  const k = 'h:' + chip;
  if (!MRM_FLAGS[k]) {
    MRM_FLAGS[k] = { label: cat.label || chip, excl: 'hview',
                     test: r => { const e = mrmhE(r.id); return !!(e && Array.isArray(e.chips) && e.chips.includes(chip)); } };
  }
  return k;
}
/* chip sort declarations are read loosely: "key", "key:desc", "-key" or {key, dir} */
function mrmhCoreSortOf(s) {
  if (!s) return null;
  if (typeof s === 'object' && s.key) return { key: String(s.key), dir: s.dir === 'desc' ? 'desc' : 'asc' };
  if (typeof s !== 'string') return null;
  if (s[0] === '-') return { key: s.slice(1), dir: 'desc' };
  const p = s.split(/[:\s]+/);
  return { key: p[0], dir: p[1] === 'desc' ? 'desc' : 'asc' };
}
/* THE CHIP RULE (§3.2). A new chip RESETS the segment's filters and applies only
   itself (plus its lens and sort), so the rows on screen are exactly the number the
   reader clicked. Returns false for a chip the catalogue does not know (dropped). */
function mrmhCoreApplyChip(seg, chip, target) {
  const t = target || MRM;
  const k = mrmhCoreChipFlag(chip, seg);
  if (!k) return false;
  const cat = mrmhCoreChipCat(chip, seg) || {};
  const d = mrmhCoreSegDefault(seg);
  for (const key of MRMH_CORE.SEG_KEYS) t[key] = d[key];
  t.flags = [k];
  t.group = 'none';
  t._closed = {};
  t.sort = d.sort;
  if (seg === 'models' && cat.lens && mrmhCoreLensOk(cat.lens)) t.cols = cat.lens;
  const s = mrmhCoreSortOf(cat.sort);
  if (s) t.sort = s;
  return true;
}
function mrmhCoreChipId(s) { return (s && /^[a-z0-9][a-z0-9-]{0,31}$/.test(s)) ? s : null; }

/* the Models lenses are the list lane's; without it the app's own column sets stand in,
   so a v4-fallback page still round-trips its hash */
function mrmhCoreLenses() {
  if (typeof mrmhListLenses === 'function') {
    try { const l = mrmhListLenses('models'); if (Array.isArray(l) && l.length) return l.map(x => x[0]); } catch (e) { /* fall through */ }
  }
  return MRM_COL_SETS.map(c => c[0]);
}
function mrmhCoreLensOk(l) { return !!l && mrmhCoreLenses().includes(l); }

/* ═══════════════════════════════ 3. SEGMENTS + ROUTING ═══════════════════════════════ */

/* Enter a hub page. For Models/Tools the segment's parked filters are swapped in (the
   other segment's parked), the scope is pinned, then the chip rule and the lens apply.
   `chip` present in opts means the call came from a URL: a different chip resets, no
   chip drops the active one (so Back from a chip view lands on the plain list), the
   same chip changes nothing. Without `chip` (a pill, a back button) the segment comes
   back exactly as it was left. */
function mrmhEnterSeg(seg, opts) {
  const o = opts || {};
  const H = MRM.hub;
  if (seg === 'home') { MRM.view = 'home'; H.seg = 'home'; return; }
  if (seg !== 'models' && seg !== 'tools') return;
  if (H.live !== seg) {
    if (H.live === 'models' || H.live === 'tools') H.segState[H.live] = mrmhCoreSnap();
    mrmhCoreRestore(Object.assign(mrmhCoreSegDefault(seg), H.segState[seg] || {}));
    H.live = seg;
  }
  MRM.view = seg; H.seg = seg; H.lastSeg = seg;
  MRM.scope = seg === 'tools' ? 'tool' : 'model';
  if (o.reset) {
    const d = mrmhCoreSegDefault(seg);
    d.cols = MRM.cols;
    mrmhCoreRestore(d);
    H.pendingChip = null;
  }
  if ('chip' in o) {
    const want = o.chip || null;
    const pend = (H.pendingChip && H.pendingChip.seg === seg) ? H.pendingChip.chip : null;
    const cur = mrmhCoreActiveChip() || pend;
    if (want && want !== cur) {
      if (mrmhData()) { mrmhCoreApplyChip(seg, want, MRM); H.pendingChip = null; }
      else if (!H.absent) H.pendingChip = { seg, chip: want, lens: o.lens || '' };
    } else if (!want && cur) {
      mrmhCoreDropChip(MRM, seg);
      if (pend) H.pendingChip = null;
    }
  }
  if (seg === 'models') {
    if (o.lens) MRM.cols = mrmhCoreLensOk(o.lens) ? o.lens : 'overview';
    if (!mrmhCoreLensOk(MRM.cols)) MRM.cols = 'overview';
  } else {
    MRM.cols = 'overview';                 // Tools has one column set, no lens
  }
  try { mrmFixSort(); } catch (e) { /* the list lane may not be loaded yet */ }
}
/* "← Inventory" / mrmGo('inventory'): an entry page returns to its own class's list,
   anything else to the last list the reader used */
function mrmhCoreBackSeg() {
  if (MRM.view === 'model' && MRM.modelId) {
    const c = MRM.hub.entryCls || mrmhCoreClsOf(MRM.modelId);
    return c === 'tool' ? 'tools' : 'models';
  }
  return MRM.hub.lastSeg || 'models';
}
/* Keep the URL truthful without a repaint. A LENS switch is a navigation — it gets its
   own history entry so Back returns to the previous lens (§11 check 8); chip and filter
   changes replace the entry, as mrmAfterRender does. */
function mrmhSyncHash() {
  if (typeof state === 'undefined' || state.tab !== 'mrm') return;
  let h = '';
  try { h = mrmHash(); } catch (e) { return; }
  if (!h || location.hash === h) return;
  let push = false;
  try {
    const cur = mrmParseHash(location.hash);
    push = !!(cur && mrmhSeg() === 'models' && cur.view === 'models' && cur.lens && cur.lens !== MRM.cols);
  } catch (e) { /* replace */ }
  try { history[push ? 'pushState' : 'replaceState'](null, '', h); } catch (e) { /* file:// */ }
}

/* ═══════════════════════════════ 4. SHARED MARKUP PRIMITIVES ═══════════════════════════════ */

/* ids inside the verdict become the app's own badges (links to the entry page); D-###
   opens the decision log. Text is escaped first — ids carry no escapable character. */
function mrmhIdsHtml(text) {
  return esc(isNil(text) ? '' : text)
    .replace(/\b([MT]-\d{3})\b/g, (s, id) => (typeof mrmBadge === 'function' ? mrmBadge(id) : `<span class="mrmh-id">${id}</span>`))
    .replace(/\bD-\d{3}\b/g, s => `<a class="mrmh-dec" href="#mrm/decisions" title="Open the decision log">${s}</a>`);
}
/* the same ids as plain spans, for text that sits INSIDE a link (a Do-next row, a
   health cell): a badge is itself an <a>, and links cannot nest */
function mrmhCorePlainIds(text) {
  return esc(isNil(text) ? '' : text).replace(/\b([MTD]-\d{3})\b/g, '<span class="mrmh-id">$1</span>');
}
/* one computed sentence; the bold lead is the clause before the first " — " or ":" —
   unless the first sentence ends before either (the Decisions verdict's colon sits in
   its second sentence), then that sentence; a clean-state verdict has neither. The
   separator stays in the plain part, so the sentence reads unchanged. */
function mrmhVerdictHtml(text, extraLineHtml) {
  const s = String(isNil(text) ? '' : text).trim();
  if (!s) return '';
  const dash = s.indexOf(' — '), colon = s.indexOf(':'), dot = s.search(/\.\s/);
  const cands = [dash, colon, dot >= 0 ? dot + 1 : -1].filter(i => i > 0);
  const cut = cands.length ? Math.min(...cands) : -1;
  const lead = cut > 0 ? s.slice(0, cut) : s;
  const rest = cut > 0 ? s.slice(cut) : '';
  return `<p class="mrmh-verdict"><b>${mrmhIdsHtml(lead)}</b>${mrmhIdsHtml(rest)}` +
    (extraLineHtml ? `<span class="mrmh-sub">${extraLineHtml}</span>` : '') + `</p>`;
}
function mrmhDotHtml(sev) {
  const s = String(sev || '').toLowerCase();
  return (s === 'red' || s === 'amber' || s === 'grey') ? `<span class="mrmh-dot mrmh-dot-${s}"></span>` : '';
}
/* monitoring state words. Only watch and breach carry a dot (the trigger's own policy
   severity); ok is a plain word because green is never drawn; anything unmeasured is
   "—" with its reason on the hover (§2 rule 6). */
function mrmhStateHtml(state_, tip, extra) {
  const s = String(state_ || '').toLowerCase();
  const t = tip ? ` title="${esc(tip)}"` : '';
  const x = isNil(extra) || extra === '' ? '' : ` <span class="mrmh-muted">· ${esc(extra)}</span>`;
  if (s === 'breach') return `<span class="mrmh-state mrmh-state-breach"${t}>${mrmhDotHtml('red')}breach${x}</span>`;
  if (s === 'watch') return `<span class="mrmh-state mrmh-state-watch"${t}>${mrmhDotHtml('amber')}watch${x}</span>`;
  if (s === 'ok') return `<span class="mrmh-state mrmh-state-ok"${t}>ok${x}</span>`;
  if (s === 'none') return `<span class="mrmh-state mrmh-muted"${t}>not monitored</span>`;
  return `<span class="mrmh-na" title="${esc(tip || 'not measurable yet')}">—</span>`;
}
function mrmhBannerHtml() {
  const H = MRM.hub;
  if (!H) return '';
  if (H.absent) {
    return `<div class="mrmh-banner">The estate summary has not been built on this deploy ` +
      `<span class="mrmh-muted">(pipeline/build_mrm_hub.py)</span>. Figures that need it read “—”.</div>`;
  }
  const d = mrmhData();
  if (!d || !H.stale) return '';
  const env = MRM.env || {};
  const s = d.src || {};
  const tip = `Summary fingerprint: run ${s.run_date || '—'}, as of ${s.as_of || '—'}, ${s.n} entries, ` +
    `${s.open_high} open High, ${s.alerts} alerts.\nFeed: run ${env.run_date || '—'}, as of ${env.as_of || '—'}, ` +
    `${(env.models || []).length} entries, ${(env.summary || {}).open_high} open High, ${(env.alerts || []).length} alerts.`;
  return `<div class="mrmh-banner" title="${esc(tip)}">Summary built from run ${esc(d.run_date || s.run_date || '—')}; ` +
    `the feed is run ${esc(env.run_date || '—')}. Numbers may lag — re-run pipeline/engine_models.py.</div>`;
}

/* ═══════════════════════════════ 5. TOP BAR (§3.1) ═══════════════════════════════ */

function mrmhCoreActivePill() {
  const v = MRM.view;
  if (['home', 'models', 'tools', 'compare', 'policy', 'decisions'].includes(v)) return v;
  if (v === 'model') return (MRM.hub.entryCls || mrmhCoreClsOf(MRM.modelId)) === 'tool' ? 'tools' : 'models';
  if (v === 'inventory') return MRM.hub.lastSeg || 'models';
  return '';
}
function mrmhCoreTopHtml(env) {
  const d = mrmhData();
  const c = (d && d.counts) || {};
  const ct = mrmCounts();
  const nM = isNil(c.models) ? ct.models : c.models;
  const nT = isNil(c.tools) ? ct.tools : c.tools;
  const decN = isNil(c.decisions_open) ? mrmDecOpenN() : c.decisions_open;
  const act = mrmhCoreActivePill();
  const pill = (v, label, extra, tip, cls) =>
    `<button type="button" class="mrm-pill${act === v ? ' active' : ''}${cls ? ' ' + cls : ''}" data-mrm-view="${v}"` +
    (tip ? ` title="${esc(tip)}"` : '') + `>${esc(label)}${extra}</button>`;
  const hd = d && (d.home_dot === 'red' || d.home_dot === 'amber') ? d.home_dot : '';
  const cmpN = MRM.compare.length;
  const e = env || {};
  return `<div class="mrm-top">` +
    `<span class="mrm-title">Model Hub</span>` +
    `<span class="mrm-nav">` +
      pill('home', 'Home', hd ? `<span class="mrmh-top-dot">${mrmhDotHtml(hd)}</span>` : '',
           'Estate summary: what needs you, health figures, where the risk sits' +
           (hd ? ` — the dot is the worst open action (${hd})` : '')) +
      pill('models', 'Models', ` <b>${fmtInt(nM)}</b>`,
           `The ${fmtInt(nM)} models: what each does, its validation, its monitoring`) +
      pill('tools', 'Tools', ` <b>${fmtInt(nT)}</b>`,
           `The ${fmtInt(nT)} tools: deterministic code the models depend on — reviewed, not validated`) +
      pill('compare', 'Compare', cmpN ? ` <b>${cmpN}</b>` : '') +      // exact inner markup: mrmRefreshInventory rewrites it
      pill('policy', 'Policy', '', 'The rules and whether the estate meets them') +
      pill('decisions', 'Decisions', decN ? ` <b>${fmtInt(decN)}</b>` : '', 'Calls only you can make, ranked',
           (decN || mrmHasDecisions()) ? '' : 'mrm-pill-empty') +
    `</span>` +
    `<span class="mrm-fresh scan-line">${freshHtml(e.as_of, e.as_of)}` +
      (e._stub ? ` · <span class="chip chip-amber" title="${esc(e._stub)}">STUB DATA</span>` : '') + `</span>` +
    `</div>`;
}

/* ═══════════════════════════════ 6. HOME (§6.1) ═══════════════════════════════ */

function mrmhCoreIdList(ids) {
  return (Array.isArray(ids) ? ids : []).filter(Boolean)
    .map(id => `<span class="mrmh-id">${esc(id)}</span>`).join('<span class="mrmh-muted">, </span>');
}
/* one Do-next row: the whole row is ONE link, so ids are plain spans (never mrmBadge) */
function mrmhCoreActHtml(a) {
  const since = a.since ? `since ${esc(a.since)}${isNil(a.age_days) ? '' : ` (${fmtInt(a.age_days)} d)`}` : '';
  const clauses = (Array.isArray(a.clauses) ? a.clauses : []).filter(Boolean).map(mrmhCorePlainIds).join(' · ');
  const tip = [a.detail, a.action].filter(Boolean).join('\n');
  return `<a class="mrmh-home-act" href="${esc(a.href || '#mrm/home')}"${tip ? ` title="${esc(tip)}"` : ''}>` +
    `<span class="mrmh-home-act-dot">${mrmhDotHtml(a.sev)}</span>` +
    `<span class="mrmh-home-act-ids">${mrmhCoreIdList(a.ids)}` +
      /* the tier belongs to ONE entry; a grouped row's tier is only its best one */
      (isNil(a.tier) || (a.ids || []).length !== 1 ? '' : ` <span class="mrmh-muted">T${esc(a.tier)}</span>`) + `</span>` +
    `<span class="mrmh-home-act-main"><b class="mrmh-home-act-t">${mrmhCorePlainIds(a.title || '')}</b>` +
      (since ? ` <span class="mrmh-muted">· ${since}</span>` : '') +
      (clauses ? ` <span class="mrmh-muted">· ${clauses}</span>` : '') +
      (a.action ? `<span class="mrmh-sub">${mrmhCorePlainIds(a.action)}</span>` : '') + `</span>` +
    `<span class="mrmh-home-act-go" aria-hidden="true">→</span></a>`;
}
/* 60×16 polyline in currentColor: a shape, not a colour (§2 rule 5) */
function mrmhCoreSparkSvg(vals) {
  const W = 60, Hh = 16, P = 1.5;
  const lo = Math.min(...vals), hi = Math.max(...vals);
  const span = hi - lo;
  const pts = vals.map((v, i) => {
    const x = vals.length === 1 ? W / 2 : P + (i * (W - 2 * P)) / (vals.length - 1);
    const y = span ? P + (1 - (v - lo) / span) * (Hh - 2 * P) : Hh / 2;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(' ');
  return `<svg class="mrmh-home-spark" width="${W}" height="${Hh}" viewBox="0 0 ${W} ${Hh}" aria-hidden="true">` +
    `<polyline points="${pts}" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round" stroke-linecap="round"/></svg>`;
}
function mrmhCoreKriHtml(k) {
  const val = isNil(k.value)
    ? `<span class="mrmh-na" title="${esc(k.na_reason ? 'not measurable yet: ' + k.na_reason : 'not measurable yet')}">—</span>`
    : `<b>${fmtInt(k.value)}</b>` + (isNil(k.denom) ? '' : `<span class="mrmh-muted"> / ${fmtInt(k.denom)}</span>`);
  const sp = Array.isArray(k.spark) ? k.spark.filter(v => typeof v === 'number' && isFinite(v)) : [];
  const trend = sp.length >= 7 ? mrmhCoreSparkSvg(sp)
    : `<span class="mrmh-muted">trend from ${esc(k.trend_from || '—')}</span>`;
  return `<a class="mrmh-home-kri-cell" href="${esc(k.href || '#mrm/home')}">` +
    `<span class="mrmh-home-kri-l">${esc(k.label || k.key || '')}` +
      (k.tip ? `<span class="info" data-tip="${esc(k.tip)}">ⓘ</span>` : '') + `</span>` +
    `<span class="mrmh-home-kri-v">${val}${mrmhDotHtml(k.sev === 'grey' ? '' : k.sev)}</span>` +
    (k.sub ? `<span class="mrmh-home-kri-sub">${mrmhCorePlainIds(k.sub)}</span>` : '') +
    `<span class="mrmh-home-kri-tr">${trend}</span></a>`;
}
/* THE TIER MATRIX, drawn from the summary with mrmMatrixHtml's own markup and classes
   (table.mrm-matrix, td.mrm-mx-<t>, .mrm-mx-t, .mrm-mx-ids, button.mrm-mx-id) so it
   looks exactly like v4 and needs no feed. Tools ride in the same cells, outlined and
   muted, instead of behind a toggle. The tier label is a link whose count is the number
   of rows it opens — models when the cell has any, else tools (the same-name rule). */
function mrmhCoreMatrixHtml(d) {
  const pol = d.policy || {};
  const mats = Array.isArray(pol.materiality_levels) && pol.materiality_levels.length ? pol.materiality_levels : ['High', 'Medium', 'Low'];
  const cxs = Array.isArray(pol.complexity_levels) && pol.complexity_levels.length ? pol.complexity_levels : ['High', 'Medium', 'Low'];
  const tm = pol.tier_matrix || {};
  const mx = d.matrix || {};
  const hrefs = d.matrix_href || {};
  const name = id => { try { return (typeof mrmBadgeName === 'function' && mrmBadgeName(id)) || id; } catch (e) { return id; } };
  let html = `<table class="mrm-matrix"><tr><th class="mrm-mx-corner"><span>Materiality ↓</span><span>Complexity →</span></th>` +
    cxs.map(c => `<th>${esc(c)}</th>`).join('') + `</tr>`;
  for (const mat of mats) {
    html += `<tr><th>${esc(mat)}</th>`;
    for (const cx of cxs) {
      const key = `${mat}|${cx}`;
      const t = tm[key];
      const ids = Array.isArray(mx[key]) ? mx[key] : [];
      const tool = id => mrmhCoreClsOf(id) === 'tool';
      const nT = ids.filter(tool).length, nM = ids.length - nT;
      const href = hrefs[key];
      const toTools = !!href && /^#mrm\/tools\b/.test(href);
      const n = toTools ? nT : nM;
      const tLabel = isNil(t) ? '—' : 'Tier ' + t;
      let label;
      if (href && ids.length && !isNil(t)) {
        const tip = `${n} ${toTools ? (n === 1 ? 'tool' : 'tools') : (n === 1 ? 'model' : 'models')} at materiality ${mat} × complexity ${cx} (Tier ${t})` +
          (!toTools && nT ? ` — plus ${nT} ${nT === 1 ? 'tool' : 'tools'} in this cell` : '') +
          ` — open ${toTools ? 'them in Tools' : 'them in Models'}`;
        label = `<a class="mrm-mx-t mrmh-home-mxlink" href="${esc(href)}" title="${esc(tip)}">${esc(tLabel)} · ${fmtInt(n)}</a>`;
      } else {
        label = `<span class="mrm-mx-t">${esc(tLabel)}</span>`;
      }
      html += `<td class="mrm-mx mrm-mx-${isNil(t) ? 'x' : esc(t)}">${label}` +
        (ids.length ? `<span class="mrm-mx-ids">${ids.map(id =>
          `<button type="button" class="mrm-mx-id${tool(id) ? ' mrmh-mx-tool' : ''}" data-mrm-open="${esc(id)}" ` +
          `title="${esc(name(id) + (tool(id) ? ' — tool (reviewed, not validated)' : ''))}">${esc(id)}</button>`).join('')}</span>` : '') +
        `</td>`;
    }
    html += `</tr>`;
  }
  return html + `</table>`;
}
/* TIER × VALIDATION RATING — inherent risk against how validation came out. Counts
   only; deliberately not a residual-risk score. The one colour is policy §5: a count is
   --bear only when that cell holds a production entry without a usable rating. */
function mrmhCoreTierRatingHtml(d) {
  const tr = d.tier_rating || {};
  const cols = Array.isArray(tr.cols) && tr.cols.length ? tr.cols : ['FIT', 'LIMITED', 'NOT FIT', 'NOT RELIABLE', 'NOT VALIDATED'];
  const rows = Array.isArray(tr.rows) ? tr.rows : [];
  const slug = c => (tr.slug && tr.slug[c]) || MRMH_CORE.RATE_SLUG[c] || String(c).toLowerCase().replace(/[^a-z]/g, '');
  const colSum = {}; let toolSum = 0, grand = 0;
  const body = rows.map(r => {
    const t = r.tier;
    const nd = r.next_due;
    const ndTip = nd && nd.id
      ? `Next due in Tier ${t}: ${nd.id} ${nd.kind || ''} on ${nd.date || '—'}`.replace(/\s+/g, ' ')
      : `Nothing dated falls due in Tier ${t}`;
    const counts = r.counts || {}, prod = r.prod || {};
    const cells = cols.map(c => {
      const n = Number(counts[c]) || 0;
      colSum[c] = (colSum[c] || 0) + n;
      if (!n) return `<td class="num"><span class="mrmh-muted">·</span></td>`;
      const p = Array.isArray(prod[c]) ? prod[c] : [];
      const tip = `${n} Tier ${t} ${n === 1 ? 'model' : 'models'} rated ${c}` +
        (p.length ? ` — in production without a usable rating: ${p.join(', ')} (policy §5)` : '') + ' — open them in Models';
      return `<td class="num"><a href="#mrm/models/overview/t${esc(t)}-${esc(slug(c))}"${p.length ? ' class="mrmh-red-text"' : ''} ` +
        `title="${esc(tip)}">${fmtInt(n)}</a></td>`;
    }).join('');
    const tools = Array.isArray(r.tools) ? r.tools : [];
    const nT = Array.isArray(r.tools) ? tools.length : (Number(r.tools) || 0);
    toolSum += nT;
    const total = isNil(r.total) ? cols.reduce((s, c) => s + (Number(counts[c]) || 0), 0) + nT : Number(r.total);
    grand += total;
    return `<tr><th scope="row" title="${esc(ndTip)}">Tier ${esc(t)}` +
        (r.obligation ? `<span class="mrmh-sub">${esc(r.obligation)}</span>` : '') + `</th>` + cells +
      `<td class="num mrmh-home-tr-tools">${nT ? `<a href="#mrm/tools/t${esc(t)}" title="${esc(`${nT} Tier ${t} ${nT === 1 ? 'tool' : 'tools'}${tools.length ? ': ' + tools.join(', ') : ''} — reviewed, not rated`)}">${fmtInt(nT)}</a>` : '<span class="mrmh-muted">·</span>'}</td>` +
      `<td class="num mrmh-home-tr-tot">${fmtInt(total)}</td></tr>`;
  }).join('');
  const foot = `<tr class="mrmh-home-tr-sum"><th scope="row">All tiers</th>` +
    cols.map(c => `<td class="num">${colSum[c] ? fmtInt(colSum[c]) : '<span class="mrmh-muted">·</span>'}</td>`).join('') +
    `<td class="num mrmh-home-tr-tools">${toolSum ? fmtInt(toolSum) : '<span class="mrmh-muted">·</span>'}</td>` +
    `<td class="num mrmh-home-tr-tot">${fmtInt(grand)}</td></tr>`;
  return `<table class="mrmh-home-tr"><thead><tr><th>Tier</th>` +
    cols.map(c => `<th class="num" title="${esc(MRMH_CORE.RATE_TIP[c] || c)}">${esc(c)}</th>`).join('') +
    `<th class="num mrmh-home-tr-tools" title="Tools are reviewed for correctness, not rated (policy §0)">Tools</th>` +
    `<th class="num mrmh-home-tr-tot">Total</th></tr></thead><tbody>${body}</tbody><tfoot>${foot}</tfoot></table>` +
    `<p class="mrmh-home-trnote">Tier = inherent risk (materiality × complexity). Rating = how validation came out. ` +
    `A red count is a production model without a usable rating.</p>`;
}
/* a <details> the reader opened stays open through the repaints that follow (the feed
   landing after Home painted, the summary arriving) — the DOM is read just before the
   new markup replaces it */
function mrmhCoreWasOpen(sel) {
  try { const el = document.querySelector('#table-wrap ' + sel); return !!(el && el.open); } catch (e) { return false; }
}
/* §9.5: no summary on this deploy. Say so, offer the two lists, and draw the original
   v4 matrix from the feed once it is here (the build wrapper starts that load). */
function mrmhCoreHomeAbsentHtml() {
  const feed = MRM.env && MRM.env !== 'error' && Array.isArray(MRM.env.models);
  return `<div class="mrmh-home mrmh-home-absent">` + mrmhBannerHtml() +
    `<p class="mrmh-home-links"><a href="#mrm/models/overview">Open Models →</a> ` +
    `<a href="#mrm/tools">Open Tools →</a></p>` +
    `<h3 class="mrmh-home-h">Where the risk sits</h3>` +
    (feed ? `<div class="mrmh-home-grid">${mrmMatrixHtml(mrmModels())}</div>`
      : MRM.env === 'error' ? `<div class="placeholder">The models feed did not load either — run <b>pipeline/engine_models.py</b>.</div>`
      : `<div class="placeholder">Loading the register…</div>`) +
    `</div>`;
}
function mrmhHomeHtml() {
  try {
    const d = mrmhData();
    if (!d) {
      if (MRM.hub.absent) return mrmhCoreHomeAbsentHtml();
      return `<div class="mrmh-home"><div class="placeholder">Loading the estate summary…</div></div>`;
    }
    const acts = Array.isArray(d.actions) ? d.actions : [];
    const vis = acts.slice(0, MRMH_CORE.VISIBLE_ACTS), more = acts.slice(MRMH_CORE.VISIBLE_ACTS);
    const kri = Array.isArray(d.kri) ? d.kri : [];
    const blind = Array.isArray(d.blind_spots) ? d.blind_spots.filter(Boolean) : [];
    const moreOpen = mrmhCoreWasOpen('.mrmh-home-more'), blindOpen = mrmhCoreWasOpen('.mrmh-home-blind');
    const actsHtml = acts.length
      ? `<div class="mrmh-home-acts">${vis.map(mrmhCoreActHtml).join('')}</div>` +
        (more.length ? `<details class="mrmh-home-more"${moreOpen ? ' open' : ''}><summary>Show all ${fmtInt(acts.length)}</summary>` +
          `<div class="mrmh-home-acts">${more.map(mrmhCoreActHtml).join('')}</div></details>` : '')
      : `<p class="mrmh-muted">Nothing needs action.</p>`;
    return `<div class="mrmh-home">` +
      mrmhBannerHtml() +
      mrmhVerdictHtml((d.verdicts || {}).home) +
      `<section class="mrmh-home-sec"><h3 class="mrmh-home-h">Do next` +
        `<span class="info" data-tip="${esc(MRMH_CORE.ACT_TIP)}">ⓘ</span></h3>${actsHtml}</section>` +
      `<section class="mrmh-home-sec"><h3 class="mrmh-home-h">Estate health</h3>` +
        `<div class="mrmh-home-kri">${kri.map(mrmhCoreKriHtml).join('')}</div></section>` +
      `<section class="mrmh-home-sec"><h3 class="mrmh-home-h">Where the risk sits</h3>` +
        `<div class="mrmh-home-grids">` +
          `<div class="mrmh-home-grid"><div class="mrmh-home-gh">Tier matrix — materiality × complexity (policy §3)` +
            `<span class="info" data-tip="Materiality × complexity sets the tier, straight from the tiering policy. Tier 1 is the highest inherent risk and gets the tightest retrain, re-validation and monitoring clock. Each entry sits in the cell its two ratings put it in; tools are outlined and muted. Click an ID to open it, a tier label to list what it holds.">ⓘ</span></div>` +
            mrmhCoreMatrixHtml(d) + `</div>` +
          `<div class="mrmh-home-grid"><div class="mrmh-home-gh">Tier × validation rating` +
            `<span class="info" data-tip="How many entries of each tier got each validation rating. Counts only — this is not a residual-risk score. Row text is the obligation the policy attaches to the tier; hover a tier for the next item due. Click a count to list those entries.">ⓘ</span></div>` +
            mrmhCoreTierRatingHtml(d) + `</div>` +
        `</div></section>` +
      (blind.length
        ? `<details class="mrmh-home-blind"${blindOpen ? ' open' : ''}><summary>Can’t see yet · ${fmtInt(blind.length)} blind ${blind.length === 1 ? 'spot' : 'spots'}</summary>` +
          `<ul>${blind.map(b => `<li>${mrmhCorePlainIds(b)}</li>`).join('')}</ul></details>` : '') +
      `</div>`;
  } catch (e) {
    console.warn('[mrm-hub] Home failed to render', e);
    return `<div class="mrmh-home"><div class="placeholder">The estate summary could not be drawn — ` +
      `<a href="#mrm/models/overview">open Models →</a></div></div>`;
  }
}

/* A matrix tier label opens the MODELS of its cell; when tools share that cell the
   Models list says so in one muted line that opens them (§6.1 D). */
function mrmhCoreMxNoteHtml(seg) {
  try {
    if (seg !== 'models') return '';
    const chip = mrmhCoreActiveChip();
    const m = /^mx-([hml])([hml])$/.exec(chip || '');
    const d = mrmhData();
    if (!m || !d || !d.matrix) return '';
    const lvl = { h: 'High', m: 'Medium', l: 'Low' };
    const ids = d.matrix[`${lvl[m[1]]}|${lvl[m[2]]}`];
    const tools = (Array.isArray(ids) ? ids : []).filter(id => mrmhCoreClsOf(id) === 'tool');
    if (!tools.length || !mrmhCoreChipCat(chip, 'tools')) return '';
    return `<p class="mrmh-mxnote"><a href="#mrm/tools/${esc(chip)}" title="${esc(`Tools in this matrix cell: ${tools.join(', ')} — reviewed, not validated, so they are listed under Tools`)}">` +
      `+${fmtInt(tools.length)} ${tools.length === 1 ? 'tool' : 'tools'} in this cell →</a></p>`;
  } catch (e) { return ''; }
}
/* the Validation summary's open-High line, from the §4 count: a number only where the
   card records finding status, else "not recorded" with the raised total beside it */
function mrmhCoreOpenHighHtml(e) {
  if (!isNil(e.oh)) return `<b class="${e.oh ? 'bear' : 'bull'}">${fmtInt(e.oh)}</b> open High`;
  const r = (e.raised && Number(e.raised.H)) || 0;
  const tip = 'not measurable yet: the card does not record a status per finding, so open and closed cannot be told apart' +
    (r ? ` — ${r} High ${r === 1 ? 'finding was' : 'findings were'} raised (open or closed)` : '') +
    '. The engine prints 0 here by default, which is not a count.';
  return `<span class="muted" title="${esc(tip)}">open High not recorded</span>`;
}

/* ═══════════════════════════════ 7. §9.4 FALLBACKS ═══════════════════════════════
   Used only for an entry the summary does not carry (file missing). They mirror the
   builder's §4 rules — QA C17 compares the two. */
function mrmhCoreOpenFallback(m, sev) {
  const v = m && m.validation;
  if (!v) return null;
  const s = String(sev || '').toLowerCase();
  const want = s === 'medium' || s === 'med' ? 'medium' : s === 'low' ? 'low' : 'high';
  const obs = Array.isArray(v.observations) ? v.observations : [];
  if (obs.some(o => o && !isNil(o.status) && String(o.status).trim() !== '')) {
    return obs.filter(o => o && String(o.severity || '').toLowerCase() === want &&
      !/closed|done|resolved|mitigated/.test(String(o.status || '').toLowerCase())).length;
  }
  if (want === 'high' && !isNil(v.open_high)) return Number(v.open_high);
  return null;          // not recorded — never validation.counts (raised totals), never summary.open_high
}
function mrmhCoreRatingFallback(m) {
  const s = (m && m.summary) || {};
  if (s.rating_class) return String(s.rating_class).trim();
  const v = (m && m.validation) || {};
  const full = String(v.rating || '').trim();
  if (String(v.status || '').trim().toLowerCase() === 'n/a' || !full) return 'n/a';
  const up = full.toUpperCase();
  const head = up.split(/\s+[\u2014\u2013]\s+|\s*\(/)[0].trim();
  if (/^NOT FIT/.test(head)) return 'NOT FIT';
  if (/NOT RELIABLE|UNRELIABLE/.test(head)) return 'NOT RELIABLE';
  if (/NOT VALIDATED/.test(head)) return 'NOT VALIDATED';
  if (/LIMITED|WITH CONDITIONS/.test(up)) return 'LIMITED';
  if (/^FIT|RELIABLE/.test(head)) return 'FIT';
  return 'UNRECOGNISED';
}

/* ═══════════════════════════════ 8. CLICK TARGETS (data-hub-*) ═══════════════════════════════ */

function mrmhCoreChipClick(chip) {
  const seg = mrmhSeg();
  if ((seg !== 'models' && seg !== 'tools') || !chip) return;
  const prevCols = MRM.cols;
  if (mrmhCoreActiveChip() === chip) mrmhCoreDropChip(MRM, seg);  // second click: back to all
  else if (!mrmhCoreApplyChip(seg, chip, MRM)) return;
  MRM.hub.pendingChip = null;
  if (MRM.cols !== prevCols) {
    /* mrmSetCols ignores a no-op, so the chip's lens is handed to it from the old one:
       it repaints the lens control and refixes the sort in one pass */
    const next = MRM.cols;
    MRM.cols = prevCols;
    mrmSetCols(next);
    if (MRM.cols !== next) { MRM.cols = next; mrmFixSort(); mrmRefreshInventory(); }
  } else {
    mrmFixSort();
    mrmRefreshInventory();
  }
  mrmhSyncHash();
}
function mrmhCoreToggleMore(el) {
  const H = MRM.hub;
  H.more = !H.more;
  const list = (el && el.closest && el.closest('.mrmh-list')) || document.querySelector('#table-wrap .mrmh-list');
  if (list) list.classList.toggle('mrmh-list-more-open', H.more);
  document.querySelectorAll('#table-wrap [data-hub-more]').forEach(b => b.setAttribute('aria-expanded', H.more ? 'true' : 'false'));
  mrmPrefSet(MRMH_CORE.LS_MORE, H.more ? '1' : '0');
}
function mrmhCoreCopyFallback(txt) {
  try {
    const ta = document.createElement('textarea');
    ta.value = txt; ta.setAttribute('readonly', ''); ta.style.position = 'fixed'; ta.style.opacity = '0';
    document.body.appendChild(ta); ta.select();
    const ok = document.execCommand('copy');
    ta.remove();
    return ok;
  } catch (e) { return false; }
}
/* Copy stub: a ready decisions.json object on the clipboard, "copied" for 2 s, no
   dialog (§6.7 B). The button keeps its own label to restore. */
function mrmhCoreCopy(el) {
  const d = mrmhData();
  const i = Number(el.dataset.hubCopy);
  const s = d && Array.isArray(d.suggested) ? d.suggested[i] : null;
  if (!s || !s.stub) return;
  const txt = JSON.stringify(s.stub, null, 2);
  const done = () => {
    if (!el.dataset.hubLabel) el.dataset.hubLabel = el.textContent;
    el.textContent = 'copied';
    clearTimeout(el._hubT);
    el._hubT = setTimeout(() => { el.textContent = el.dataset.hubLabel; }, 2000);
  };
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(txt).then(done, () => { if (mrmhCoreCopyFallback(txt)) done(); });
      return;
    }
  } catch (e) { /* fall back below */ }
  if (mrmhCoreCopyFallback(txt)) done();
}

/* ═══════════════════════════════ 9. INSTALL (§10.2) ═══════════════════════════════ */

(function mrmhInstall() {
  if (window.__mrmHub) return;
  const TARGETS = ['mrmParseHash', 'mrmApplyRoute', 'mrmHash', 'mrmGo', 'mrmTopHtml', 'mrmTopAlertsHtml',
    'mrmInventoryHtml', 'mrmKpiBlockHtml', 'mrmTbarHtml', 'mrmColKeys', 'mrmInvRow', 'mrmRefreshInventory',
    'mrmClearFilters', 'mrmWidenScopeFor', 'mrmOpenCount', 'mrmRatingShort', 'mrmVerdictStripHtml',
    'mrmPolicyHtml', 'mrmDecisionsHtml', 'mrmMatrixHtml', 'mrmFetch', 'mrmFixSort'];
  /* the functions the wrappers and Home call as-is — a missing one would fail later,
     inside a render, so it fails the install instead */
  const CALLED = ['mrmAfterRender', 'mrmSetCols', 'mrmSortKey', 'mrmLoad', 'mrmModels', 'mrmModel', 'mrmIsTool',
    'mrmCounts', 'mrmDecOpenN', 'mrmHasDecisions', 'mrmPrefSet', 'mrmPref', 'freshHtml', 'noteSession', 'chunkReset',
    'render', 'esc', 'isNil', 'fmtInt'];
  const missing = TARGETS.concat(CALLED).filter(n => typeof window[n] !== 'function');
  try {
    if (typeof TABS !== 'object' || !TABS || !TABS.mrm || typeof TABS.mrm.build !== 'function' || typeof TABS.mrm.custom !== 'function') missing.push('TABS.mrm');
    if (typeof MRM !== 'object' || !MRM) missing.push('MRM');
    if (typeof MRM_FLAGS !== 'object' || !MRM_FLAGS) missing.push('MRM_FLAGS');
    if (typeof MRM_INV_DEFS !== 'object' || !MRM_INV_DEFS) missing.push('MRM_INV_DEFS');
    if (!Array.isArray(MRM_COL_SETS)) missing.push('MRM_COL_SETS');
    if (typeof state !== 'object' || !state) missing.push('state');
  } catch (e) { missing.push('app constants (' + e.message + ')'); }
  if (missing.length) { console.warn('[mrm-hub] not installed: missing ' + missing.join(', ')); return; }

  /* ---- step 2: shared state (§10.4) ---- */
  MRM.hub = {
    data: null, loading: null, stale: false,
    seg: null, lastSeg: 'models', pendingChip: null,
    more: mrmPref(MRMH_CORE.LS_MORE, '0') === '1',
    segState: { models: mrmhCoreSegDefault('models'), tools: mrmhCoreSegDefault('tools') },
    /* core internals beyond the §10.4 contract: `absent` = mrm_hub.json missing on this
       deploy (distinct from not-yet-loaded); `live` = the segment whose filters are in
       MRM right now (entry pages keep them live); `entryCls` = class of the entry page
       on screen; `prefetch` = the idle feed prefetch is scheduled */
    absent: false, live: null, entryCls: null, prefetch: false,
  };
  const rateOrder = (typeof MRM_RATE_ORDER !== 'undefined' && Array.isArray(MRM_RATE_ORDER)) ? MRM_RATE_ORDER : null;
  if (rateOrder && !rateOrder.includes('NOT FIT')) {
    const at = rateOrder.indexOf('LIMITED');
    rateOrder.splice(at >= 0 ? at + 1 : rateOrder.length, 0, 'NOT FIT');
  }

  /* ---- step 3: the list lane mutates app constants here, never at load ---- */
  if (typeof mrmhListInstall === 'function') {
    try { mrmhListInstall(); } catch (e) { console.warn('[mrm-hub] mrmhListInstall failed', e); }
  }
  const guard = (name, fn, fb) => { try { return fn(); } catch (e) { console.warn('[mrm-hub] ' + name + ' failed', e); return fb(); } };
  const isList = s => s === 'models' || s === 'tools';

  /* ---- step 4: the wraps (§10.3), built first, then bound in one pass that rolls
     back on any failure — half a hub is worse than none ---- */
  const wraps = {
    mrmParseHash: o => function (h) {
      const m = /^#mrm(?:\/([^/]*))?(?:\/([^/]*))?(?:\/([^/]*))?$/.exec(h || '');
      if (!m) return o(h);
      let a = '', b = '', c = '';
      try { a = decodeURIComponent(m[1] || ''); b = decodeURIComponent(m[2] || ''); c = decodeURIComponent(m[3] || ''); } catch (e) { /* bad escape */ }
      if (!a || a === 'home') return { view: 'home' };
      if (a === 'models') {
        /* "#mrm/models/<chip>" with no lens reads the second segment as the chip */
        if (b && !mrmhCoreLensOk(b) && !c && mrmhCoreChipId(b)) return { view: 'models', lens: 'overview', chip: b };
        return { view: 'models', lens: b ? (mrmhCoreLensOk(b) ? b : 'overview') : '', chip: mrmhCoreChipId(c) };
      }
      if (a === 'tools') return { view: 'tools', lens: '', chip: mrmhCoreChipId(b) };
      if (a === 'inventory') {                       // §3.3 legacy links
        if (c === 'tool') return { view: 'tools', lens: '', chip: null };
        const lens = b === 'governance' ? (mrmhCoreLensOk('validation') ? 'validation' : 'governance') : 'overview';
        return { view: 'models', lens: mrmhCoreLensOk(lens) ? lens : 'overview', chip: null };
      }
      return o(h);
    },
    mrmApplyRoute: o => function (r) {
      if (r && MRMH_CORE.VIEWS.includes(r.view)) {
        mrmhEnterSeg(r.view, r.view === 'home' ? {} : { lens: r.lens || '', chip: r.chip || null });
        return;
      }
      MRM.hub.seg = null;
      const out = o(r);
      if (r && r.view === 'model') MRM.hub.entryCls = mrmhCoreClsOf(r.modelId);
      return out;
    },
    mrmHash: o => function () {
      const v = MRM.view;
      if (v === 'home') return '#mrm/home';
      if (isList(v) || v === 'inventory') {
        const seg = v === 'inventory' ? (MRM.hub.lastSeg || 'models') : v;
        let chip = mrmhCoreActiveChip();
        const p = MRM.hub.pendingChip;
        if (!chip && p && p.seg === seg) chip = p.chip;
        const tail = chip ? '/' + encodeURIComponent(chip) : '';
        return seg === 'models' ? `#mrm/models/${encodeURIComponent(MRM.cols || 'overview')}${tail}` : `#mrm/tools${tail}`;
      }
      return o();
    },
    mrmGo: o => function (view, modelId, sub) {
      let v = view;
      if (v === 'inventory') v = mrmhCoreBackSeg();
      if (isList(v)) mrmhEnterSeg(v, {});                 // the segment comes back as it was left
      else if (v === 'home') mrmhEnterSeg('home');
      if (v === 'model' && modelId) MRM.hub.entryCls = mrmhCoreClsOf(modelId);
      return o(v, modelId, sub);
    },
    mrmTopHtml: o => function (env) { return guard('mrmTopHtml', () => mrmhCoreTopHtml(env), () => o(env)); },
    mrmTopAlertsHtml: () => function () { return ''; },       // alerts are Home action rows now
    mrmInventoryHtml: o => function () {
      if (MRM.view === 'inventory') mrmhEnterSeg(mrmhCoreBackSeg(), {});    // unknown id / legacy view
      const seg = mrmhSeg();
      if (seg === 'home') return mrmhHomeHtml();
      if (isList(seg) && typeof mrmhListPageHtml === 'function') {
        const page = guard('mrmhListPageHtml', () => mrmhListPageHtml(seg), () => '');
        if (!page) return o();              // the list lane caught its own failure: v4 page
        /* the first paint builds #mrm-kpi from the list lane directly (refreshes go
           through mrmKpiBlockHtml), so the matrix-cell note joins the head here too */
        const note = mrmhCoreMxNoteHtml(seg);
        const at = page.indexOf('</div><div class="mrm-controls mrm-ctl-row1');
        return note && at > 0 ? page.slice(0, at) + note + page.slice(at) : page;
      }
      return o();
    },
    mrmKpiBlockHtml: o => function (ms) {
      const seg = mrmhSeg();
      if (isList(seg) && typeof mrmhListHeadHtml === 'function') {
        return guard('mrmhListHeadHtml', () => mrmhListHeadHtml(seg) + mrmhCoreMxNoteHtml(seg), () => o(ms));
      }
      return o(ms);
    },
    mrmTbarHtml: o => function () {
      const seg = mrmhSeg();
      if (isList(seg) && typeof mrmhListTbarHtml === 'function') return guard('mrmhListTbarHtml', () => mrmhListTbarHtml(seg), () => o());
      return o();
    },
    mrmColKeys: o => function () {
      const seg = mrmhSeg();
      if (isList(seg) && typeof mrmhListColKeys === 'function') {
        const k = guard('mrmhListColKeys', () => mrmhListColKeys(seg, MRM.cols), () => null);
        if (Array.isArray(k) && k.length) return k;
      }
      return o();
    },
    mrmInvRow: o => function (m) {
      const r = o(m);
      if (typeof mrmhListRowExtras === 'function') {
        const x = guard('mrmhListRowExtras', () => mrmhListRowExtras(m), () => null);
        if (x && typeof x === 'object') Object.assign(r, x);
      }
      return r;
    },
    /* the app's refresh returns SILENTLY when #mrm-inv is absent — on a hub page that
       would make a control do nothing, so it repaints the whole page instead */
    mrmRefreshInventory: o => function () {
      const seg = mrmhSeg();
      if (isList(seg)) MRM.scope = seg === 'tools' ? 'tool' : 'model';
      let out;
      if ((isList(seg) || seg === 'home') && !document.getElementById('mrm-inv')) {
        if (state.tab === 'mrm') render();
      } else {
        out = o();
      }
      mrmhSyncHash();
      return out;
    },
    /* Clear keeps the segment: the app's clear also resets the scope to All, and it
       empties MRM.flags itself — so the chip is read first to drop the sort it brought */
    mrmClearFilters: o => function () {
      const seg = mrmhSeg();
      const was = isList(seg) ? mrmhCoreActiveChip() : null;
      const out = o();
      if (isList(seg)) {
        MRM.scope = seg === 'tools' ? 'tool' : 'model';
        mrmhCoreDropChip(MRM, seg, was);
        MRM.hub.pendingChip = null;
        mrmFixSort();
        mrmRefreshInventory();
      }
      return out;
    },
    mrmWidenScopeFor: o => function (label) { return isList(mrmhSeg()) ? undefined : o(label); },
    /* DEVIATION from §10.3 ("nothing else is wrapped"): when a lens switch hides the sort
       column the app falls back to the ID column; on a hub list the fall-back is the
       segment's own default (Needs, worst first / blast radius) whenever it is visible */
    mrmFixSort: o => function () {
      const seg = mrmhSeg();
      if (isList(seg) && MRM.sort) {
        const keys = mrmColKeys().filter(k => MRM_INV_DEFS[k]).map(k => mrmSortKey(k));
        const d = mrmhCoreSegDefault(seg).sort;
        if (!keys.includes(MRM.sort.key) && keys.includes(d.key)) { MRM.sort = d; return undefined; }
      }
      return o();
    },
    mrmOpenCount: o => function (m, sev) {
      const e = m && mrmhE(m.id);
      if (e) {
        const s = String(sev || '').toLowerCase();
        const v = s === 'high' ? e.oh : (s === 'medium' || s === 'med') ? e.om : s === 'low' ? e.ol : undefined;
        return isNil(v) ? null : v;
      }
      return mrmhCoreOpenFallback(m, sev);
    },
    mrmRatingShort: o => function (m) {
      const e = m && mrmhE(m.id);
      if (e && e.rc) return e.rc;
      return guard('mrmRatingShort fallback', () => mrmhCoreRatingFallback(m), () => o(m));
    },
    mrmVerdictStripHtml: o => function (m) {
      let h = o(m);
      if (typeof mrmhViewStripFix === 'function') h = guard('mrmhViewStripFix', () => mrmhViewStripFix(h, m), () => h);
      if (typeof mrmhViewFactsHtml === 'function') h += guard('mrmhViewFactsHtml', () => mrmhViewFactsHtml(m) || '', () => '');
      return h;
    },
    mrmPolicyHtml: o => function () {
      const head = typeof mrmhViewPolicyHeadHtml === 'function' ? guard('mrmhViewPolicyHeadHtml', () => mrmhViewPolicyHeadHtml() || '', () => '') : '';
      const tail = typeof mrmhViewPolicyTailHtml === 'function' ? guard('mrmhViewPolicyTailHtml', () => mrmhViewPolicyTailHtml() || '', () => '') : '';
      return head + o() + tail;
    },
    mrmDecisionsHtml: o => function () {
      const orig = o();
      return typeof mrmhViewDecisionsHtml === 'function'
        ? guard('mrmhViewDecisionsHtml', () => mrmhViewDecisionsHtml(orig), () => orig) : orig;
    },
  };
  /* DEVIATION 2 from §10.3 (optional hook — the install does not depend on it): the
     entry page's Validation summary prints validation.summary.open_high, the engine's
     false 0 on 30 entries, as a green "0 open High". §6.4 / §11 check 24 want "not
     recorded" there too, so the one fragment is rewritten from the §4 count. */
  if (typeof window.mrmValSummaryHtml === 'function') {
    wraps.mrmValSummaryHtml = o => function (m) {
      const h = o(m);
      const e = m && mrmhE(m.id);
      if (!e || typeof h !== 'string' || h.indexOf('mrm-openhigh') < 0) return h;
      return guard('mrmValSummaryHtml', () => h.replace(
        /<span class="muted">open High not stated<\/span>|<b class="(?:bear|bull)">[\d,]+<\/b> open High/,
        () => mrmhCoreOpenHighHtml(e)), () => h);
    };
  }

  /* TABS.mrm.build — Home never waits for the 2.7 MB feed: while it is not here the
     summary stands in as the envelope, the tab is aged once from the summary's as_of,
     and the feed is prefetched when the browser is idle (after Home has painted). */
  const oBuild = TABS.mrm.build, oCustom = TABS.mrm.custom;
  const prefetch = () => {
    const H = MRM.hub;
    if (H.prefetch || MRM.env !== undefined) return;
    H.prefetch = true;
    const go = () => { if (MRM.env === undefined) mrmLoad(); };
    if (typeof requestIdleCallback === 'function') requestIdleCallback(go, { timeout: 3000 });
    else setTimeout(go, 1500);
  };
  const build = function () {
    mrmhLoad();
    const H = MRM.hub;
    if (MRM.view === 'home' && (MRM.env === undefined || MRM.env === 'error') && !H.absent) {
      const d = mrmhData();
      if (d) {
        if (!MRM._noted) { MRM._noted = true; noteSession(d.as_of); }
        prefetch();
      }
      return { rows: [], _mrm: 'hub', as_of: d ? d.as_of : undefined };
    }
    return oBuild.apply(this, arguments);
  };
  build._hub = true;
  const custom = function (env) {
    if (MRM.view === 'home') {
      const noFeed = env && env._mrm === 'error' && MRM.hub.absent;
      if (!noFeed) {
        try {
          chunkReset();
          const html = `<div class="mrm">${mrmTopHtml(env || {})}${mrmhHomeHtml()}</div>`;
          /* mrmAfterRender writes the hash only once the feed is in, so Home writes its
             own until then */
          setTimeout(() => { mrmAfterRender(); mrmhSyncHash(); }, 0);
          return html;
        } catch (e) { console.warn('[mrm-hub] Home shell failed', e); }
      }
    }
    let html = oCustom.call(this, env);
    if (env && env._mrm === 'loading') setTimeout(mrmhSyncHash, 0);    // keep a pending chip in the URL
    if (typeof html === 'string' && html.indexOf('← Inventory') >= 0) {
      const seg = mrmhCoreBackSeg();
      html = html.split('← Inventory').join(seg === 'tools' ? '← Tools' : '← Models');
    }
    return html;
  };
  custom._hub = true;

  const orig = {};
  try {
    for (const n of Object.keys(wraps)) {
      orig[n] = window[n];
      const w = wraps[n](orig[n]);
      w._hub = true;
      window[n] = w;
      if (window[n] !== w) throw new Error(n + ' is not rebindable');
    }
    TABS.mrm.build = build;
    TABS.mrm.custom = custom;
  } catch (e) {
    for (const n of Object.keys(orig)) { try { window[n] = orig[n]; } catch (e2) { /* nothing more to do */ } }
    try { TABS.mrm.build = oBuild; TABS.mrm.custom = oCustom; } catch (e3) { /* ignore */ }
    console.warn('[mrm-hub] not installed: ' + e.message);
    return;
  }
  window.__mrmHub = true;

  /* ---- step 5: listeners ---- */
  /* the nav button lands on Home. On the SAME element as app.js's capture listener
     (which sets 'inventory') and registered after it, so this one wins; both run before
     switchTab's bubble listener paints */
  document.querySelectorAll('.nav-item[data-tab="mrm"]').forEach(b =>
    b.addEventListener('click', () => { MRM.view = 'home'; MRM.hub.seg = 'home'; }, true));
  /* one delegated listener for the hub's own attributes. app.js's #table-wrap handler is
     registered first; it matches none of these and returns early on any button, so
     nothing else fires for them */
  const wrap = document.getElementById('table-wrap');
  if (wrap) {
    wrap.addEventListener('click', e => {
      if (state.tab !== 'mrm') return;
      const t = e.target;
      if (!t || !t.closest) return;
      let el;
      /* an ⓘ inside a Home link is for reading (a tap shows its tip), not a click-through */
      if (t.closest('.mrmh-home a .info')) { e.preventDefault(); return; }
      if ((el = t.closest('[data-hub-chip]'))) { e.preventDefault(); mrmhCoreChipClick(el.dataset.hubChip); return; }
      if ((el = t.closest('[data-hub-more]'))) { e.preventDefault(); mrmhCoreToggleMore(el); return; }
      if ((el = t.closest('[data-hub-copy]'))) { e.preventDefault(); mrmhCoreCopy(el); }
    });
  }

  /* ---- step 6: boot. app.js parsed the URL with its own parser and scrubbed it to
     "#mrm" before this file ran; the inline stash in index.html kept the original.
     Without the stash the original parser's reading is converted as best it can be
     (a hub page parsed as a "model" called home/models/tools, or a legacy inventory
     link whose set and scope were applied). ---- */
  try {
    const bootHash = window.MRM_BOOT_HASH || '';
    const r = bootHash ? mrmParseHash(bootHash) : null;
    if (r && MRMH_CORE.VIEWS.includes(r.view)) {
      mrmApplyRoute(r);
    } else if (!bootHash) {
      if (MRM.view === 'model' && MRMH_CORE.VIEWS.includes(MRM.modelId)) {
        const seg = MRM.modelId;
        MRM.modelId = null;
        MRM.sub = typeof MRM_DEFAULT_SUB !== 'undefined' ? MRM_DEFAULT_SUB : 'outputs';
        mrmhEnterSeg(seg, {});
      } else if (MRM.view === 'inventory') {
        const legacyCols = MRM.cols, legacyScope = MRM.scope;
        if (legacyScope === 'tool') mrmhEnterSeg('tools', {});
        else if (legacyScope === 'model' || legacyCols === 'governance' || legacyCols === 'all') {
          mrmhEnterSeg('models', { lens: legacyCols === 'governance' && mrmhCoreLensOk('validation') ? 'validation' : 'overview' });
        } else {
          MRM.view = 'home'; MRM.hub.seg = 'home';
        }
      }
    }
  } catch (e) { console.warn('[mrm-hub] boot route failed', e); }
  if (state.tab === 'mrm') {
    mrmhLoad();
    try { render(); } catch (e) { console.warn('[mrm-hub] first render failed', e); }
  }
})();
