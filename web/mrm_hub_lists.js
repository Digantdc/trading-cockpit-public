/* mrm_hub_lists.js — Model Hub v5, the two LIST pages: MODELS (#mrm/models/<lens>[/<chip>])
   and TOOLS (#mrm/tools[/<chip>]). Contract: mrm-hub-research/SPEC_v5.md §6.2, §6.3, §10.5.

   Classic script loaded AFTER app.js and BEFORE mrm_hub.js (core). At load it only DEFINES
   functions — no wraps, no mutation of app constants. The core calls mrmhListInstall() once
   during its own install; that is the only place this file writes into app.js's config
   (MRM_COL_SETS / MRM_COL_KEYS / MRM_INV_DEFS / MRM_COL_SET_TIPS). app.js is not edited.

   Why reuse the v4 inventory rather than draw a new table: sorting, grouping, density,
   compare ticks, the "Filters: … ✕" row, the partial repaint (mrmRefreshInventory) and every
   click handler already work on MRM state. The hub adds COLUMNS (h_* defs whose cells read
   the builder's per-entry summary through the core's mrmhE) and a new HEAD + TOOLBAR; the
   page-as-scope pin, the chip flags and the per-segment state are the core's.

   Compute once, render only (spec §2 rule 3): every governance number here is read from
   mrm_hub.json. The only arithmetic is presentation — joining ids, counting the ids in a
   list the builder already produced, formatting a date. A missing entry reads "—".

   Global names: mrmhList* (exports, §10.5), _mrmhl* (private helpers), MRMHL_* (constants).
   Every export is total: a try/catch returns a safe default, so a bad row can never blank
   the page. */
'use strict';

/* ══════════════════════════════ 1. CONSTANTS ══════════════════════════════ */

/* the three Models lenses — pushed into MRM_COL_SETS so the app's own [data-mrm-cols]
   handler (mrmSetCols) accepts them and the hash round-trips #mrm/models/<lens> */
const MRMHL_LENSES = [['overview', 'Overview'], ['validation', 'Validation'], ['monitoring', 'Monitoring']];
const MRMHL_LENS_TIPS = {
  overview: 'What each model does: the question, the method, its data, today’s picks, how it scores and its forward record',
  validation: 'The file and the schedule: rating, when it was last validated, what is due next, changes since validation, open High findings, conditions of use',
  monitoring: 'Is it being watched: drift (PSI), the outcome loop, the live monitoring panel, output freshness, and what the policy requires',
};
/* §6.2 / §6.3 column sets. Every Models lens carries Needs (skey _hAttn, the default sort),
   so mrmFixSort never drops the default when the lens changes. */
const MRMHL_COLS = {
  overview: ['_cmp', '_idcls', '_name2', 'h_needs', '_problem2', '_method2', '_data', 'h_picks', '_perf2', 'h_fwd', '_gov'],
  validation: ['_cmp', '_idcls', '_name2', 'h_needs', 'h_status', 'tier', 'h_rating', 'h_lastval', 'h_due', 'h_changed',
               'h_openh', 'h_conds', '_docs'],
  monitoring: ['_cmp', '_idcls', '_name2', 'h_needs', 'h_worst', 'h_psi', 'h_outcome', 'h_panel', 'h_fresh', 'h_policy'],
  tools: ['h_tid', 'h_tname', 'h_tdoes', 'h_feeds', 'h_why', 'h_review', 'h_tfind', '_check', 'h_dec'],
};
/* the §5 reason kinds in their fixed order — used only to pick the primary reason when the
   builder did not name one, never to re-rank */
const MRMHL_KINDS = ['exception', 'breach', 'overdue', 'open_high', 'stale', 'changed', 'watch', 'decision', 'due_soon', 'coverage'];
const MRMHL_SEV = { red: 0, amber: 1, grey: 2 };
/* sort ranks for the chip-vocabulary columns (ascending = worst / most binding first) */
const MRMHL_RC_RANK = { 'NOT VALIDATED': 0, 'NOT FIT': 1, 'NOT RELIABLE': 2, LIMITED: 3, FIT: 4, 'n/a': 5, UNRECOGNISED: 6 };
const MRMHL_STATE_RANK = { breach: 0, watch: 1, ok: 2, none: 3, na: 3 };
/* the header tips; the Monitoring ones get the builder's coverage line appended on each
   data load (mrmhListSyncDefs), so a header says how much of the column is measurable */
const MRMHL_TIPS = {
  h_needs: 'Needs — the entry’s worst open reason. A red or amber dot means it needs action: in production without a usable rating, a performance breach, something past due, open High findings, stale outputs, a change since validation, a drift watch. Grey text (a decision, a date coming up) is not counted as needing action. "+n" = more reasons, all on hover. Default sort: worst first.',
  h_picks: 'Top picks — the model’s highest-ranked current names (click one to open it in Markets). Beneath: how often it scores and the date of the list; amber when the list is older than its scoring frequency allows.',
  h_fwd: 'Forward record — ranked lists only. Over the vintages with at least 5 days of forward returns: the mean of (the picks’ return − SPY’s return), and how many vintages beat SPY. An early read on n vintages, not a validated performance claim.',
  h_status: 'Status — the lifecycle state in one word (the engine\'s status_kind: production, research, context-only, retired). The card\'s full status sentence is on the chip\'s hover.',
  h_rating: 'Rating — the validation rating in the fixed vocabulary FIT / LIMITED / NOT FIT / NOT RELIABLE / NOT VALIDATED. Usable = FIT or LIMITED (policy §5: production needs at least "reliable with conditions"). The full wording is on the chip’s hover.',
  h_lastval: 'Last validated — the later of the validation report’s date and the card’s cadence date. ≠ marks an entry where the two differ; both dates are on hover.',
  h_due: 'Next due — the earliest date not yet past among open validation conditions, the next retrain and the next re-validation (days from the run date). Items already past due are in Needs, not here. Dates beyond 90 days are muted.',
  h_changed: 'Changed since validation — a version shipped after the last validation. Whether the change is material is not recorded (policy §4 trigger "material change"). Amber for a Tier 1–2 change older than 30 days.',
  h_openh: 'Open High findings — counted only where each finding’s status is recorded. Elsewhere it reads "not recorded", with the number of High findings ever raised (open or closed) in brackets — never the raised total as if it were open.',
  h_conds: 'Conditions of use set by the validation: how many are past due (amber), how many are open, and the next dated one. Standing conditions are restrictions, not actions; undated ones cannot fall past due.',
  h_worst: 'Worst monitoring state across drift (PSI), the outcome loop and the live monitoring panel, over the checks that can be measured. "not monitored" = none of the three can be measured yet.',
  h_psi: 'Drift (PSI) — how far this month’s inputs moved from the training data (population stability index). The dot shows watch or breach against the policy bands.',
  h_outcome: 'Outcome loop — whether live outputs still clear their floor on realised outcomes (policy trigger outcome_floor).',
  h_panel: 'Monitoring panel — the entry’s own live monitoring verdict (green / amber / red) and its date.',
  h_fresh: 'Outputs — ranked lists only: weekdays since the list was last scored, against the card’s scoring frequency (daily > 1, weekly > 5, monthly > 23 is stale; holidays are not excluded).',
  h_policy: 'Required by policy §4: Tier 1–2 production models need PSI and an outcome loop; Tier 3 a quarterly outcome check; Tier 4 is annual / on trigger. "met" only when every required check can be measured.',
  h_tid: 'Registry identifier (T-###) and the kind of tool — hover the chip for the classification rationale; DQM = reviewed as a model',
  h_tname: 'Tool name, and where it runs (tab › face)',
  h_tdoes: 'What the tool does (full text on hover)',
  h_feeds: 'Feeds → — the entries this tool’s output goes into (superscript = their tier). Beneath: how many models it reaches downstream and how many sit at the highest tier among them; every path is on hover. Declared lineage, partial: many cards declare no upstream yet. Default sort: tools that reach the highest-tier models first.',
  h_why: 'Why a tool — the first classification test the entry fails: T0 simple arithmetic or a fixed rule · T1 restates known data, estimates nothing unknown · T2 no theory assumptions or fitted parameters · T3 does not change a decision. Hover for the card’s rationale.',
  h_review: 'Review — a tool is reviewed for correctness, not validated (policy §0). The last review and the next one due; a tool reviewed as a model also shows its rating.',
  h_tfind: 'Review findings raised in the tool’s review, by severity — open or closed together, because their status is not recorded. The findings are listed on hover.',
  h_dec: 'The open decision logged against this tool and how long it has been open. Decisions carry no due dates.',
};
/* which coverage line (mrm_hub.json.coverage) belongs on which Monitoring header */
const MRMHL_COVERAGE = { h_psi: 'psi', h_outcome: 'outcome', h_panel: 'panel', h_fresh: 'fresh', h_policy: 'policy' };
let _mrmhlInstalled = false;

/* ══════════════════════════════ 2. SMALL HELPERS ══════════════════════════════ */

function _mrmhlData() {
  try { return typeof mrmhData === 'function' ? mrmhData() : null; } catch (e) { return null; }
}
function _mrmhlE(id) {
  try {
    if (typeof mrmhE === 'function') return mrmhE(id) || null;
    const d = _mrmhlData();
    return (d && d.entries && d.entries[id]) || null;
  } catch (e) { return null; }
}
function _mrmhlSegNow() {
  try { if (typeof mrmhSeg === 'function') return mrmhSeg(); } catch (e) { /* fall through */ }
  return (typeof MRM !== 'undefined' && (MRM.view === 'models' || MRM.view === 'tools')) ? MRM.view : null;
}
function _mrmhlClsOf(seg) { return seg === 'tools' ? 'tool' : 'model'; }
function _mrmhlSegModels(seg) {
  const cls = _mrmhlClsOf(seg);
  return mrmModels().filter(m => mrmEffClass(m) === cls);
}
function _mrmhlMd(d) { const s = dayOf(String(d || '')); return s ? s.slice(5) : ''; }
function _mrmhlDot(sev) {
  if (sev !== 'red' && sev !== 'amber' && sev !== 'grey') return '';
  try { if (typeof mrmhDotHtml === 'function') return mrmhDotHtml(sev); } catch (e) { /* fall through */ }
  return `<span class="mrmh-dot mrmh-dot-${sev}"></span>`;
}
/* "—" with the honest reason on hover (spec §2 rule 6) */
function _mrmhlNa(tip) { return `<span class="mrmh-na" title="${esc(tip || 'not recorded')}">—</span>`; }
function _mrmhlMissing() {
  return _mrmhlNa('Not in the estate summary — mrm_hub.json has not loaded, or does not list this entry (pipeline/build_mrm_hub.py)');
}
/* a monitoring word: the dot only for watch / breach (green is never drawn) */
function _mrmhlState(state, word, tip) {
  const dot = state === 'breach' ? _mrmhlDot('red') : state === 'watch' ? _mrmhlDot('amber') : '';
  return `<span class="mrmh-state mrmh-state-${esc(state)}" title="${esc(tip || word)}">${dot}${esc(word)}</span>`;
}
/* the app's cell() is called bare by mrmInvTableHtml: one throw would blank the whole
   table, so every hub cell runs inside this guard */
function _mrmhlSafe(key, fn) {
  return r => {
    try { return fn(r); } catch (e) {
      return `<td class="mrmh-list-c-${esc(key)}">${_mrmhlNa('could not draw this cell')}</td>`;
    }
  };
}
function _mrmhlTierOf(id) {
  const e = _mrmhlE(id);
  if (e && !isNil(e.tier)) return e.tier;
  const m = typeof mrmModel === 'function' ? mrmModel(id) : null;
  return m && !isNil(m.tier) ? m.tier : null;
}
function _mrmhlRunDate() { const d = _mrmhlData(); return (d && (d.run_date || (d.src && d.src.run_date))) || ''; }
function _mrmhlPrimary(e) {
  const rs = (e && Array.isArray(e.reasons)) ? e.reasons.filter(Boolean) : [];
  if (!rs.length) return null;
  const sevR = s => (s in MRMHL_SEV ? MRMHL_SEV[s] : 3);
  const kindR = k => { const i = MRMHL_KINDS.indexOf(k); return i < 0 ? 99 : i; };
  return rs.slice().sort((a, b) => sevR(a.sev) - sevR(b.sev) || kindR(a.kind) - kindR(b.kind))[0];
}
function _mrmhlReason(e, kind) {
  return (e && Array.isArray(e.reasons)) ? e.reasons.find(x => x && x.kind === kind) || null : null;
}
function _mrmhlPct(v) {
  const n = Number(v);
  return isNaN(n) ? '' : `${n > 0 ? '+' : n < 0 ? '−' : ''}${Math.abs(n).toFixed(1)}%`;
}
/* downstream paths of the declared lineage, for the Feeds → hover. The builder owns the
   reach COUNT; this only spells out the routes behind it (cycle-safe BFS, shortest route
   to each node, capped so the tooltip stays readable). */
function _mrmhlPaths(id) {
  const feedsOf = x => {
    const e = _mrmhlE(x);
    if (e && Array.isArray(e.feeds)) return e.feeds.filter(Boolean);
    const m = typeof mrmModel === 'function' ? mrmModel(x) : null;
    return (mrmClsOf(m).feeds || []).filter(Boolean);
  };
  const prev = new Map([[id, null]]);
  const order = [];
  const queue = [id];
  while (queue.length && order.length < 60) {
    const cur = queue.shift();
    for (const nx of feedsOf(cur)) {
      if (prev.has(nx)) continue;
      prev.set(nx, cur); order.push(nx); queue.push(nx);
    }
  }
  return order.map(n => {
    const path = [n];
    for (let p = prev.get(n); p; p = prev.get(p)) path.unshift(p);
    return path.join(' → ');
  });
}

/* ══════════════════════════════ 3. CELLS (h_* column defs) ══════════════════════════════ */

function _mrmhlNeedsCell(r) {
  const e = _mrmhlE(r.id);
  if (!e) return `<td class="mrmh-list-needs">${_mrmhlMissing()}</td>`;
  const rs = Array.isArray(e.reasons) ? e.reasons.filter(Boolean) : [];
  const p = _mrmhlPrimary(e);
  if (!p && !e.needs_text) return `<td class="mrmh-list-needs"><span class="mrmh-muted" title="Nothing open on this entry">—</span></td>`;
  const sev = e.sev || (p && p.sev) || 'grey';
  const text = e.needs_text || (p && p.text) || '';
  const tip = rs.map(x => `${x.sev === 'red' || x.sev === 'amber' ? x.sev : 'note'} · ${x.text || x.kind}`).join('\n');
  const nMore = isNil(e.needs_more) ? Math.max(0, rs.length - 1) : Number(e.needs_more) || 0;
  const more = nMore > 0 ? ` <span class="mrmh-muted mrmh-list-plus">+${nMore}</span>` : '';
  const body = (sev === 'red' || sev === 'amber')
    ? `${_mrmhlDot(sev)}<span class="mrmh-list-needs-t">${esc(text)}</span>`
    : `<span class="mrmh-muted mrmh-list-needs-t">${esc(text)}</span>`;
  return `<td class="mrmh-list-needs" title="${esc(tip || text)}">${body}${more}</td>`;
}
function _mrmhlPicksCell(r) {
  const m = r.m;
  const picks = r._out === 'empty' ? mrmNoPicksCell(m) : mrmPickChips(r._picks, r._picksAsOf);
  const e = _mrmhlE(r.id);
  const freq = String(mrmFreqOf(m).scoring || '').trim().toLowerCase();
  const bits = [freq];
  let amber = false, tip = mrmFreqTip(m);
  if (r._out !== 'empty') {
    const asOf = (e && e.stale && e.stale.as_of) || r._picksAsOf;
    if (asOf) bits.push(`as of ${_mrmhlMd(asOf)}`);
    if (e && e.stale && !isNil(e.stale.behind)) {
      bits.push(`${fmtInt(e.stale.behind)} sessions late`);
      amber = true;
      tip = `Last scored ${dayOf(asOf) || asOf}; scores ${e.stale.freq || freq}; ${e.stale.behind} weekdays behind the feed (holidays not excluded).\n` + tip;
    }
  }
  const line = bits.filter(Boolean).join(' · ');
  return `<td class="mrmh-list-picks">${picks}` +
    (line ? `<span class="mrmh-sub${amber ? ' mrmh-amber-text' : ''}" title="${esc(tip || line)}">${esc(line)}</span>` : '') + `</td>`;
}
function _mrmhlFwdCell(r) {
  const e = _mrmhlE(r.id);
  if (r._out === 'empty') return `<td class="mrmh-list-fwd">${_mrmhlNa('not measurable yet: this entry publishes no ranked list')}</td>`;
  if (!e) return `<td class="mrmh-list-fwd">${_mrmhlMissing()}</td>`;
  const f = e.fwd;
  if (!f || isNil(f.mean_excess) || !f.n) {
    return `<td class="mrmh-list-fwd">${_mrmhlNa('not measurable yet: no published vintage has 5 days of forward returns')}</td>`;
  }
  const tip = `Mean excess over SPY across ${f.n} vintage${f.n === 1 ? '' : 's'} with ≥ 5 days of forward returns; ` +
    `${f.beat} of ${f.n} beat SPY. Early read — not a validated performance claim.`;
  return `<td class="mrmh-list-fwd" title="${esc(tip)}"><span class="mrmh-list-fwd-v">${esc(_mrmhlPct(f.mean_excess))} vs SPY</span>` +
    `<span class="mrmh-sub">${fmtInt(f.beat)} of ${fmtInt(f.n)} vintages beat · early read</span></td>`;
}
/* the rating chip with the FULL wording on its hover (the app's chip titles the short form) */
function _mrmhlRatingChip(rc, full) {
  const chip = mrmRatingChip(rc);
  return full ? chip.replace(/title="[^"]*"/, `title="${esc(full)}"`) : chip;
}
function _mrmhlRatingCell(r) {
  const e = _mrmhlE(r.id);
  /* §9.4: without the summary the (core-wrapped) mrmRatingShort is the one sanctioned
     browser fallback, so the column still reads rather than going blank */
  const rc = e ? e.rc : mrmRatingShort(r.m);
  const full = (e && e.rating_full) || r._rating || '';
  return `<td class="mrmh-list-rating">${rc && rc !== 'n/a' ? _mrmhlRatingChip(rc, full) : _mrmhlNa('not rated — no validation rating on the card')}</td>`;
}
function _mrmhlLastValCell(r) {
  const e = _mrmhlE(r.id);
  if (!e) return `<td class="mrmh-list-date">${_mrmhlMissing()}</td>`;
  if (!e.lv) return `<td class="mrmh-list-date">${_mrmhlNa('not recorded: no validation date on the card')}</td>`;
  if (!e.lv_alt) return `<td class="mrmh-list-date">${esc(dayOf(e.lv) || e.lv)}</td>`;
  /* which date is the report's and which the card's is read off the card itself; the
     builder's lv is the later of the two */
  const v = (r.m && r.m.validation) || {}, c = (r.m && r.m.cadence) || {};
  const rep = dayOf(v.date) || '', card = dayOf(c.last_validation) || '';
  const tip = (rep && card)
    ? `Two dates recorded: report ${rep}, card ${card}. Next re-validation uses the card date until the engine reconciles them.`
    : `Two dates recorded: ${dayOf(e.lv)} and ${dayOf(e.lv_alt)}. Next re-validation uses the card date until the engine reconciles them.`;
  return `<td class="mrmh-list-date" title="${esc(tip)}">${esc(dayOf(e.lv) || e.lv)} <span class="mrmh-list-ne">≠</span></td>`;
}
/* the card's next retrain / re-validation when nothing falls inside the builder's window —
   read, not derived, and never a date already past (those are in Needs) */
function _mrmhlNextCardDate(e) {
  const run = _mrmhlRunDate();
  const c = [['retrain', e.nr], ['validation', e.nv]].filter(([, d]) => dayOf(String(d || '')) && (!run || dayOf(d) >= run));
  c.sort((a, b) => String(a[1]).localeCompare(String(b[1])));
  return c.length ? { kind: c[0][0], date: dayOf(c[0][1]) } : null;
}
function _mrmhlDueCell(r) {
  const e = _mrmhlE(r.id);
  if (!e) return `<td class="mrmh-list-due">${_mrmhlMissing()}</td>`;
  const d = e.due;
  if (d && d.date) {
    const ids = Array.isArray(d.ids) ? d.ids.filter(Boolean) : [];
    const what = d.kind === 'condition' && ids.length
      ? (ids.length > 2 ? `${ids.slice(0, 2).join(', ')} …` : ids.join(', '))
      : (d.kind || 'due');
    const days = isNil(d.days) ? '' : ` (${fmtInt(d.days)} d)`;
    const far = !isNil(d.days) && Number(d.days) > 90;
    const tip = `${d.kind === 'condition' ? 'Validation condition' + (ids.length > 1 ? 's ' : ' ') + ids.join(', ') : 'Next ' + (d.kind || 'item')} due ${dayOf(d.date)}` +
      (isNil(d.days) ? '' : `, ${d.days} days from the run date`);
    return `<td class="mrmh-list-due${far ? ' mrmh-muted' : ''}" title="${esc(tip)}">${esc(what)} · ${esc(dayOf(d.date) || d.date)}${esc(days)}</td>`;
  }
  const nx = _mrmhlNextCardDate(e);
  if (nx) {
    return `<td class="mrmh-list-due mrmh-muted" title="${esc(`Nothing due within 90 days; the next dated item on the card is the ${nx.kind} on ${nx.date}`)}">` +
      `${esc(nx.kind)} · ${esc(nx.date)}</td>`;
  }
  return `<td class="mrmh-list-due">${_mrmhlNa('nothing dated ahead on the card')}</td>`;
}
function _mrmhlChangedCell(r) {
  const e = _mrmhlE(r.id);
  if (!e) return `<td class="mrmh-list-date">${_mrmhlMissing()}</td>`;
  const c = e.chg;
  if (!c || !c.date) return `<td class="mrmh-list-date"><span class="mrmh-muted" title="No version shipped after the last validation">—</span></td>`;
  /* amber exactly when the builder rated the change red (Tier 1–2, > 30 days, §5 kind 5):
     the owner's palette keeps red for the policy exceptions, so the cell says it in amber */
  const rs = _mrmhlReason(e, 'changed');
  const amber = !!(rs && rs.sev === 'red');
  const tip = `${c.v || 'A new version'} shipped ${dayOf(c.date)}, after the validation of ${dayOf(e.lv) || '—'}. ` +
    `Materiality not recorded: re-validate, or note "not material" on the card (policy §4).`;
  return `<td class="mrmh-list-date" title="${esc(tip)}"><span class="${amber ? 'mrmh-amber-text' : ''}">` +
    `${esc(c.v || 'new')} · ${esc(_mrmhlMd(c.date))}</span>` +
    (e.lv ? ` <span class="mrmh-muted">(after ${esc(_mrmhlMd(e.lv))})</span>` : '') + `</td>`;
}
function _mrmhlOpenHCell(r) {
  const e = _mrmhlE(r.id);
  if (!e) return `<td class="num mrmh-list-openh">${_mrmhlMissing()}</td>`;
  if (isNil(e.oh)) {
    const raised = e.raised && !isNil(e.raised.H) ? Number(e.raised.H) : null;
    const tip = 'Status not recorded on this card: which of its findings are still open is unknown' +
      (raised === null ? '.' : `. ${raised} High finding${raised === 1 ? ' was' : 's were'} raised (open or closed).`);
    return `<td class="num mrmh-list-openh"><span class="mrmh-muted" title="${esc(tip)}">not recorded${raised ? ` (${fmtInt(raised)} raised)` : ''}</span></td>`;
  }
  const n = Number(e.oh);
  return `<td class="num mrmh-list-openh" title="${esc(`${n} High finding${n === 1 ? '' : 's'} with status open (status recorded on this card)`)}">` +
    (n > 0 ? `<span class="mrmh-amber-text">${fmtInt(n)}</span>` : fmtInt(n)) + `</td>`;
}
function _mrmhlCondsCell(r) {
  const e = _mrmhlE(r.id);
  if (!e) return `<td class="mrmh-list-conds">${_mrmhlMissing()}</td>`;
  const c = e.cond;
  if (!c || !c.n) return `<td class="mrmh-list-conds"><span class="mrmh-muted" title="No conditions of use on the card">—</span></td>`;
  const over = Array.isArray(c.overdue) ? c.overdue.filter(Boolean) : [];
  const parts = [];
  if (over.length) parts.push(`<span class="mrmh-amber-text">${fmtInt(over.length)} past due</span>`);
  if (c.open) parts.push(`${fmtInt(c.open)} open${!c.dated ? ' (undated)' : ''}`);
  if (c.next_due) parts.push(`next ${esc(_mrmhlMd(c.next_due))}`);
  if (!parts.length && c.standing) parts.push(`${fmtInt(c.standing)} standing`);
  if (!parts.length) parts.push(`<span class="mrmh-muted">${fmtInt(c.closed || c.n)} closed</span>`);
  const tip = [`${c.n} condition${c.n === 1 ? '' : 's'} of use: ${c.open || 0} open · ${c.standing || 0} standing (restrictions, not actions) · ${c.closed || 0} closed · ${c.dated || 0} dated`,
               over.length ? `Past due: ${over.join(', ')}` : '',
               c.due30 ? `${c.due30} due within 30 days` : '',
               c.next_due ? `Next due ${dayOf(c.next_due)}${Array.isArray(c.next_ids) && c.next_ids.length ? ' (' + c.next_ids.join(', ') + ')' : ''}` : ''].filter(Boolean).join('\n');
  return `<td class="mrmh-list-conds" title="${esc(tip)}">${parts.join(' · ')}</td>`;
}
function _mrmhlRank(st) { const k = String(st); return k in MRMHL_STATE_RANK ? MRMHL_STATE_RANK[k] : 3; }
function _mrmhlMon(e) { return (e && e.mon && typeof e.mon === 'object') ? e.mon : null; }
function _mrmhlWorstCell(r) {
  const e = _mrmhlE(r.id), mo = _mrmhlMon(e);
  if (!mo) return `<td class="mrmh-list-mon">${e ? _mrmhlNa('not recorded') : _mrmhlMissing()}</td>`;
  const w = String(mo.worst || 'none');
  const meas = isNil(mo.perf_measured) ? '' : ` Performance checks measurable: ${mo.perf_measured} of ${mo.perf_of}.`;
  if (w === 'breach' || w === 'watch' || w === 'ok') {
    return `<td class="mrmh-list-mon">${_mrmhlState(w, w, `Worst of drift (PSI), the outcome loop and the live panel, over the measurable ones: ${w}.${meas}`)}</td>`;
  }
  return `<td class="mrmh-list-mon"><span class="mrmh-muted" title="${esc('None of drift (PSI), the outcome loop or a live monitoring panel can be measured on this entry yet.' + meas)}">not monitored</span></td>`;
}
function _mrmhlPsiCell(r) {
  const e = _mrmhlE(r.id), mo = _mrmhlMon(e);
  if (!mo) return `<td class="mrmh-list-mon">${e ? _mrmhlNa('not recorded') : _mrmhlMissing()}</td>`;
  const st = String(mo.psi || 'na');
  if (st === 'na' || st === 'not_measurable') {
    const why = MRMHL_PSI_WHY[String(mo.psi_reason || '')] || 'not measurable yet: no drift (PSI) series is computed for this entry';
    return `<td class="mrmh-list-mon">${_mrmhlNa(why)}</td>`;
  }
  const v = isNil(mo.psi_val) ? '' : fmtNum(mo.psi_val, 3);
  const tip = `PSI ${v || '—'}${mo.psi_since ? ` since ${mo.psi_since}` : ''} — how far this month’s inputs moved from the training data.`;
  return `<td class="mrmh-list-mon">${_mrmhlState(st, v ? `${st} · ${v}` : st, tip)}</td>`;
}
const MRMHL_PSI_WHY = {
  not_wired: 'not measurable yet: not wired \u2014 no drift (PSI) series is computed for this entry',
  'n/a': 'not measurable yet: n/a \u2014 a tool has no drift check',
  na: 'not measurable yet: n/a \u2014 a tool has no drift check',
};
const MRMHL_OUTCOME_WHY = {
  waiting_labels: 'not measurable yet: waiting for labels — the forward outcomes have not matured',
  not_wired: 'not measurable yet: not wired — no monitoring panel computes the outcome check',
  'n/a': 'not measurable yet: n/a — a tool has no outcome loop',
  na: 'not measurable yet: n/a — a tool has no outcome loop',
};
function _mrmhlOutcomeCell(r) {
  const e = _mrmhlE(r.id), mo = _mrmhlMon(e);
  if (!mo) return `<td class="mrmh-list-mon">${e ? _mrmhlNa('not recorded') : _mrmhlMissing()}</td>`;
  const st = String(mo.outcome || 'na');
  if (st === 'breach' || st === 'watch' || st === 'ok') {
    return `<td class="mrmh-list-mon">${_mrmhlState(st, st, 'Outcome loop (policy trigger outcome_floor): ' + st)}</td>`;
  }
  const why = (MRMHL_OUTCOME_WHY[String(mo.outcome_reason || '')] ||
    `not measurable yet${mo.outcome_reason ? ': ' + String(mo.outcome_reason).replace(/_/g, ' ') : ''}`) +
    (mo.outcome_until ? ` (until ${dayOf(mo.outcome_until) || mo.outcome_until})` : '');
  return `<td class="mrmh-list-mon">${_mrmhlNa(why)}</td>`;
}
/* the panel arrives as a word with its date beside it (mon.panel + mon.panel_as_of), or
   as {rag|verdict|state, as_of}: read whichever shape is there */
function _mrmhlPanel(p, asOf) {
  if (!p) return null;
  if (typeof p === 'string') return { rag: p.toLowerCase(), as_of: asOf || '' };
  const rag = String(p.rag || p.verdict || p.state || p.overall_rag || p.color || '').toLowerCase();
  return rag ? { rag, as_of: p.as_of || p.date || '' } : null;
}
function _mrmhlPanelCell(r) {
  const e = _mrmhlE(r.id), mo = _mrmhlMon(e);
  if (!mo) return `<td class="mrmh-list-mon">${e ? _mrmhlNa('not recorded') : _mrmhlMissing()}</td>`;
  const p = _mrmhlPanel(mo.panel, mo.panel_as_of);
  if (!p) return `<td class="mrmh-list-mon">${_mrmhlNa('not measurable yet: no live monitoring panel for this entry')}</td>`;
  const st = /red/.test(p.rag) ? 'breach' : /amber/.test(p.rag) ? 'watch' : 'ok';
  const word = p.rag + (p.as_of ? ` · ${_mrmhlMd(p.as_of)}` : '');
  return `<td class="mrmh-list-mon">${_mrmhlState(st, word, `Live monitoring panel: ${p.rag}${p.as_of ? ' as of ' + dayOf(p.as_of) : ''}`)}</td>`;
}
function _mrmhlFreshCell(r) {
  const e = _mrmhlE(r.id);
  if (r._out === 'empty') return `<td class="mrmh-list-mon">${_mrmhlNa('not measurable yet: this entry publishes no ranked list')}</td>`;
  if (!e) return `<td class="mrmh-list-mon">${_mrmhlMissing()}</td>`;
  const s = e.stale;
  if (s && !isNil(s.behind)) {
    const tip = `Last scored ${dayOf(s.as_of) || '—'}; scores ${s.freq || mrmFreqOf(r.m).scoring || '—'}; ` +
      `${s.behind} weekdays behind the feed (holidays not excluded).`;
    return `<td class="mrmh-list-mon"><span class="mrmh-state mrmh-state-watch" title="${esc(tip)}">${_mrmhlDot('amber')}stale · ${fmtInt(s.behind)} sessions</span></td>`;
  }
  const asOf = (e.fresh && e.fresh.as_of) || r._picksAsOf;
  return `<td class="mrmh-list-mon"><span title="${esc('Scored within its frequency' + (asOf ? ' — last list ' + asOf : ''))}">fresh${asOf ? ` · ${esc(_mrmhlMd(asOf))}` : ''}</span></td>`;
}
function _mrmhlPolicyCell(r) {
  const e = _mrmhlE(r.id), mo = _mrmhlMon(e);
  if (!mo) return `<td class="mrmh-list-pol">${e ? _mrmhlNa('not recorded') : _mrmhlMissing()}</td>`;
  const req = String(mo.policy_req || '').trim();
  const prod = (e.status_kind || r._kind) === 'production';
  if (!prod) return `<td class="mrmh-list-pol"><span class="mrmh-muted" title="The policy's monitoring requirement applies to production entries">n/a (not in production)</span></td>`;
  if (!req) return `<td class="mrmh-list-pol">${_mrmhlNa('not recorded: no monitoring requirement for this tier')}</td>`;
  if (isNil(mo.policy_met)) return `<td class="mrmh-list-pol" title="${esc('Policy §4 requirement for Tier ' + (e.tier || '—'))}">${esc(req)}</td>`;
  /* the bracket says what IS measurable, so "not met" is never a bare verdict */
  const have = [mo.psi && mo.psi !== 'na' ? 'PSI' : '', mo.outcome && !/^(na|n\/a|not_measurable)$/.test(String(mo.outcome)) ? 'outcome loop' : ''].filter(Boolean);
  const brk = mo.policy_met ? '' : have.length ? ` (${have.join(' + ')} only)` : '';
  return `<td class="mrmh-list-pol" title="${esc('Policy §4 requirement for Tier ' + (e.tier || '—') + ': ' + req)}">` +
    `${esc(req)} · ${mo.policy_met ? 'met' : 'not met' + esc(brk)}</td>`;
}
/* ---- tools ---- */
function _mrmhlToolNameCell(r) {
  const sf = mrmSurface(r.m) || {};
  const where = sf.tab ? [sf.tab, sf.face].filter(Boolean).join(' › ') : '';
  return `<td class="mrmh-list-tname" title="${esc([r.name, where ? 'runs on: ' + where : ''].filter(Boolean).join('\n'))}">` +
    `<span class="mrm-nm2">${esc(r.name || r.id)}</span>` +
    (where ? `<span class="mrmh-sub">runs on: ${esc(where)}</span>` : '') + `</td>`;
}
function _mrmhlFeedsCell(r) {
  const e = _mrmhlE(r.id);
  const direct = e && Array.isArray(e.feeds) ? e.feeds.filter(Boolean) : (mrmClsOf(r.m).feeds || []).filter(Boolean);
  if (!direct.length) {
    return `<td class="mrmh-list-feeds"><span class="mrmh-muted" title="No downstream entry declared on this card (declared lineage is partial)">— none declared</span></td>`;
  }
  const chip = id => {
    const t = _mrmhlTierOf(id);
    return `<button type="button" class="mrm-feed mrmh-list-feed" data-mrm-open="${esc(id)}" title="${esc('Open ' + id + (isNil(t) ? '' : ' · Tier ' + t))}">` +
      `${esc(id)}${isNil(t) ? '' : `<sup>${esc(t)}</sup>`}</button>`;
  };
  const cap = 8;
  let reach = '';
  if (e) {
    const rch = Array.isArray(e.reach) ? e.reach.filter(Boolean) : [];
    if (rch.length) {
      const mt = e.reach_min_tier;
      const atMin = isNil(mt) ? 0 : rch.filter(id => String(_mrmhlTierOf(id)) === String(mt)).length;
      reach = `reaches ${fmtInt(rch.length)} model${rch.length === 1 ? '' : 's'}` + (atMin ? ` · ${fmtInt(atMin)} Tier ${esc(mt)}` : '');
    } else {
      reach = 'reaches no model';
    }
  }
  /* the builder lists the multi-hop routes (e.paths); the direct edges are the chips */
  const paths = (e && Array.isArray(e.paths)) ? direct.map(id => `${r.id} \u2192 ${id}`).concat(e.paths.filter(Boolean)) : _mrmhlPaths(r.id);
  const tip = 'Declared lineage (partial):\n' + (paths.length ? paths.slice(0, 24).join('\n') + (paths.length > 24 ? `\n… ${paths.length - 24} more` : '') : direct.join(', '));
  return `<td class="mrmh-list-feeds" title="${esc(tip)}"><span class="mrmh-list-feedchips">${direct.slice(0, cap).map(chip).join(' ')}` +
    (direct.length > cap ? ` <span class="mrmh-muted">+${direct.length - cap}</span>` : '') + `</span>` +
    (reach ? `<span class="mrmh-sub mrmh-list-reach">${reach}</span>` : '') + `</td>`;
}
function _mrmhlWhyCell(r) {
  const e = _mrmhlE(r.id);
  if (!e) return `<td class="mrmh-list-why">${_mrmhlMissing()}</td>`;
  const c = mrmClsOf(r.m);
  const w = e.why_tool;
  const text = w && typeof w === 'object' ? String(w.text || w.phrase || w.label || '') : String(w || '');
  const test = w && typeof w === 'object' ? String(w.test || w.id || '') : '';
  const chips = (e.as_model ? ` <span class="chip chip-grey mrmh-list-whychip" title="Deterministic quantitative method reviewed AS a model — material or input-sensitive (PRA SS1/23)">reviewed as a model</span>` : '') +
    (e.override ? ` <span class="chip chip-grey mrmh-list-whychip" title="${esc('Owner override — the classification test and the recorded class disagree' + (c.test_class ? '; the test said ' + c.test_class : ''))}">owner override</span>` : '');
  const tip = String(c.rationale || '').trim() || 'No classification rationale on the card';
  const body = text
    ? (test ? `<span class="mrmh-muted">${esc(test)} · </span>` : '') + esc(text)
    : _mrmhlNa('not recorded: no classification test is answered "no" on this card');
  return `<td class="mrmh-list-why" title="${esc(tip)}"><span class="mrmh-list-why-t">${body}</span>${chips}</td>`;
}
function _mrmhlReviewCell(r) {
  const e = _mrmhlE(r.id);
  if (!e) return `<td class="mrmh-list-review">${_mrmhlMissing()}</td>`;
  const over = !!_mrmhlReason(e, 'overdue');
  const last = e.lv ? `reviewed ${esc(dayOf(e.lv) || e.lv)}` : '<span class="mrmh-muted">not reviewed yet</span>';
  const next = e.nv ? ` · <span class="${over ? 'mrmh-amber-text' : ''}">next ${esc(dayOf(e.nv) || e.nv)}${over ? ' (past due)' : ''}</span>` : '';
  const chip = e.rc && e.rc !== 'n/a' ? ` ${_mrmhlRatingChip(e.rc, e.rating_full)}` : '';
  const tip = e.lv_alt ? `Two review dates recorded: ${dayOf(e.lv)} and ${dayOf(e.lv_alt)}` : 'Reviewed for correctness (inputs, formula, reconciliation), not validated as a model';
  return `<td class="mrmh-list-review" title="${esc(tip)}">${last}${next}${chip}</td>`;
}
/* tool_findings arrives as counts, a list of strings, or {counts, items}; e.raised is the
   builder's case-normalised count and is the fallback for the numbers */
function _mrmhlToolFindings(e, m) {
  const tf = e.tool_findings;
  let counts = e.raised || null, items = [];
  if (Array.isArray(tf)) items = tf;
  else if (tf && typeof tf === 'object') {
    if (!isNil(tf.H) || !isNil(tf.M) || !isNil(tf.L)) counts = tf;
    if (tf.counts && typeof tf.counts === 'object') counts = tf.counts;
    items = tf.items || tf.findings || tf.list || [];
  }
  if (!items.length) {
    const v = (m && m.validation) || {};
    items = Array.isArray(v.findings) ? v.findings : [];
  }
  return { counts: counts || {}, items: items.map(x => typeof x === 'string' ? x : String((x && (x.title || x.text)) || '')).filter(Boolean) };
}
function _mrmhlToolFindCell(r) {
  const e = _mrmhlE(r.id);
  if (!e) return `<td class="mrmh-list-tfind">${_mrmhlMissing()}</td>`;
  const { counts, items } = _mrmhlToolFindings(e, r.m);
  const parts = [['H', 'H'], ['M', 'M'], ['L', 'L']].filter(([k]) => Number(counts[k]) > 0)
    .map(([k, l]) => `${l} ${fmtInt(counts[k])}`);
  if (Number(counts.other) > 0) parts.push(`other ${fmtInt(counts.other)}`);
  if (!parts.length) return `<td class="mrmh-list-tfind"><span class="mrmh-muted" title="No review finding recorded on the card">—</span></td>`;
  const tip = (items.length ? items.slice(0, 16).join('\n') + (items.length > 16 ? `\n… ${items.length - 16} more` : '') : 'Findings raised in the review') +
    '\nRaised = open or closed; their status is not recorded.';
  return `<td class="mrmh-list-tfind" title="${esc(tip)}">${parts.join(' · ')} · raised` +
    (e.status_known ? '' : `<span class="mrmh-sub">status not recorded</span>`) + `</td>`;
}
function _mrmhlDecCell(r) {
  const e = _mrmhlE(r.id);
  if (!e) return `<td class="mrmh-list-dec">${_mrmhlMissing()}</td>`;
  const d = e.decision;
  if (!d || !d.id) return `<td class="mrmh-list-dec"><span class="mrmh-muted" title="No open decision on this entry">—</span></td>`;
  return `<td class="mrmh-list-dec"><a class="mrmh-dec" href="#mrm/decisions" title="${esc(`Open decision ${d.id} — open ${isNil(d.age_days) ? '?' : d.age_days} days; decisions carry no due date`)}">${esc(d.id)}</a>` +
    (isNil(d.age_days) ? '' : ` <span class="mrmh-muted">· ${fmtInt(d.age_days)} d</span>`) + `</td>`;
}

/* the new defs, in the exact shape of the app's MRM_INV_DEFS entries: label, tip, skey
   (the row property the header sorts on), num / sort:false, cell(r) → '<td>…</td>' */
function _mrmhlDefs() {
  const d = (key, label, extra, fn) => Object.assign({ label, tip: MRMHL_TIPS[key] || label, _hub: true }, extra, { cell: _mrmhlSafe(key, fn) });
  return {
    h_needs: d('h_needs', 'Needs', { skey: '_hAttn' }, _mrmhlNeedsCell),
    h_picks: d('h_picks', 'Top picks', { skey: '_picksAsOf' }, _mrmhlPicksCell),
    h_fwd: d('h_fwd', 'Forward record', { skey: '_hFwd' }, _mrmhlFwdCell),
    /* the app's Status cell prints the card's whole status sentence ("validated — NOT FIT
       for the stated use (shadow scoring only)"), which widened the Validation lens until
       Tier and Rating fell off a laptop screen. Here the engine's one-word status_kind is
       the chip and the sentence is its hover. */
    h_status: d('h_status', 'Status', { skey: '_kind' }, r => {
      const kind = String(r._kind || r.status || '').trim(), full = String(r.status || '').trim();
      const cls = (typeof MRM_KIND_CLS !== 'undefined' && MRM_KIND_CLS[kind]) || 'chip-grey';
      return `<td><span class="chip ${cls}" title="${esc(full && full.toLowerCase() !== kind.toLowerCase() ? full : 'Status: ' + (kind || '—'))}">${esc(kind || '—')}</span></td>`;
    }),
    h_rating: d('h_rating', 'Rating', { skey: '_hRc' }, _mrmhlRatingCell),
    h_lastval: d('h_lastval', 'Last validated', { skey: '_hLv' }, _mrmhlLastValCell),
    h_due: d('h_due', 'Next due', { skey: '_hDue' }, _mrmhlDueCell),
    h_changed: d('h_changed', 'Changed since validation', { skey: '_hChg' }, _mrmhlChangedCell),
    h_openh: d('h_openh', 'Open High', { skey: '_hOpenH', num: true }, _mrmhlOpenHCell),
    h_conds: d('h_conds', 'Conditions', { skey: '_hCondOver' }, _mrmhlCondsCell),
    h_worst: d('h_worst', 'Worst', { skey: '_hWorst' }, _mrmhlWorstCell),
    h_psi: d('h_psi', 'Drift (PSI)', { skey: '_hPsi' }, _mrmhlPsiCell),
    h_outcome: d('h_outcome', 'Outcome loop', { skey: '_hOutc' }, _mrmhlOutcomeCell),
    h_panel: d('h_panel', 'Monitoring panel', { skey: '_hPanel' }, _mrmhlPanelCell),
    h_fresh: d('h_fresh', 'Outputs', { skey: '_hFresh' }, _mrmhlFreshCell),
    h_policy: d('h_policy', 'Required by policy', { skey: '_hPol' }, _mrmhlPolicyCell),
    /* Tools. "ID / Kind" and "What it does" are the spec's names for the existing ID/Class
       and Problem cells: same content (the ID cell is delegated, so its td class and
       width rule stay the app's), the tool page's own words on the header. */
    h_tid: d('h_tid', 'ID / Kind', { skey: 'id' }, r => MRM_INV_DEFS._idcls.cell(r)),
    h_tname: d('h_tname', 'Tool', { skey: 'name' }, _mrmhlToolNameCell),
    h_tdoes: d('h_tdoes', 'What it does', { skey: '_problem' }, r => `<td class="mrmh-list-does">${mrmClamp(r._problem, 2)}</td>`),
    h_feeds: d('h_feeds', 'Feeds →', { skey: '_hBlast' }, _mrmhlFeedsCell),
    h_why: d('h_why', 'Why a tool', { skey: '_hWhy' }, _mrmhlWhyCell),
    h_review: d('h_review', 'Review', { skey: '_hRev' }, _mrmhlReviewCell),
    h_tfind: d('h_tfind', 'Review findings', { skey: '_hTF', num: false }, _mrmhlToolFindCell),
    h_dec: d('h_dec', 'Open decision', { skey: '_hDec' }, _mrmhlDecCell),
  };
}

/* ══════════════════════════════ 4. EXPORTS (§10.5 LISTS) ══════════════════════════════ */

/* called ONCE by the core during its install (never at load). Idempotent. */
function mrmhListInstall() {
  try {
    if (_mrmhlInstalled) return;
    for (const l of MRMHL_LENSES.slice(1)) {
      if (!MRM_COL_SETS.some(c => c[0] === l[0])) MRM_COL_SETS.push(l.slice());
    }
    /* the app's own mrmColKeys (the fallback path, and anything that reads the map
       directly) must resolve the two new set names rather than fall back to Overview */
    if (typeof MRM_COL_KEYS === 'object' && MRM_COL_KEYS) {
      MRM_COL_KEYS.validation = MRMHL_COLS.validation.slice();
      MRM_COL_KEYS.monitoring = MRMHL_COLS.monitoring.slice();
    }
    if (typeof MRM_COL_SET_TIPS === 'object' && MRM_COL_SET_TIPS) {
      MRM_COL_SET_TIPS.validation = MRMHL_LENS_TIPS.validation;
      MRM_COL_SET_TIPS.monitoring = MRMHL_LENS_TIPS.monitoring;
    }
    Object.assign(MRM_INV_DEFS, _mrmhlDefs());
    _mrmhlInstalled = true;
    mrmhListSyncDefs();
  } catch (e) {
    try { console.warn('[mrm-hub] lists install failed', e); } catch (e2) { /* no console */ }
  }
}

/* the Models / Tools page body — spec §10.5 markup. The table, compare bar, search and
   selects keep the app's ids so every app.js handler and mrmRefreshInventory work as-is. */
function mrmhListPageHtml(seg) {
  try {
    if (seg !== 'models' && seg !== 'tools') return '';
    const more = (MRM.hub && typeof MRM.hub === 'object') ? !!MRM.hub.more : mrmPref('dash-mrm-hub-more', '0') === '1';
    const ph = seg === 'tools' ? 'Search id / name / what it does…' : 'Search id / name / problem / method…';
    return `<div class="mrmh-list mrmh-list-${seg}${more ? ' mrmh-list-more-open' : ''}">` +
      `<div id="mrm-kpi" class="mrmh-list-head">${mrmhListHeadHtml(seg)}</div>` +
      `<div class="mrm-controls mrm-ctl-row1 mrmh-list-row1">` +
        `<input type="search" id="mrm-q" placeholder="${esc(ph)}" value="${esc(MRM.q)}" autocomplete="off">` +
        `<span class="mrm-tbar" id="mrm-tbar">${mrmhListTbarHtml(seg)}</span>` +
      `</div>` +
      _mrmhlSelectsHtml(seg) +
      (seg === 'models' ? mrmCmpBarHtml() : '') +
      `<div id="mrm-inv">${mrmInvTableHtml()}</div>` +
      `</div>`;
  } catch (e) {
    return '';
  }
}

/* repainted inside #mrm-kpi on every refresh (the core's mrmKpiBlockHtml wrap): banner,
   verdict (+ the monitoring line on the Monitoring lens), chip bar, "Filters: … ✕" row */
function mrmhListHeadHtml(seg) {
  try {
    const d = _mrmhlData();
    let banner = '';
    try { banner = typeof mrmhBannerHtml === 'function' ? mrmhBannerHtml() : ''; } catch (e) { banner = ''; }
    const v = (d && d.verdicts) || {};
    const text = seg === 'tools' ? v.tools : v.models;
    const second = (seg === 'models' && MRM.cols === 'monitoring' && v.models_monitoring)
      ? `<span class="mrmh-muted mrmh-list-v2">${esc(v.models_monitoring)}</span>` : '';
    let verdict = '';
    if (text) {
      try {
        verdict = typeof mrmhVerdictHtml === 'function' ? mrmhVerdictHtml(text, second)
          : `<p class="mrmh-verdict">${esc(text)}${second}</p>`;
      } catch (e) { verdict = `<p class="mrmh-verdict">${esc(text)}${second}</p>`; }
    }
    return banner + verdict + _mrmhlChipBarHtml(seg) + mrmFiltersRowHtml();
  } catch (e) {
    try { return mrmFiltersRowHtml(); } catch (e2) { return ''; }
  }
}
function _mrmhlActiveChip() {
  const k = (MRM.flags || []).find(f => MRM_FLAGS[f] && MRM_FLAGS[f].excl === 'hview');
  return k ? k.slice(2) : '';
}
function _mrmhlChipBarHtml(seg) {
  const d = _mrmhlData();
  const list = (d && d.chips && Array.isArray(d.chips[seg])) ? d.chips[seg].filter(c => c && c.visible) : [];
  if (!list.length) return '';
  const cur = _mrmhlActiveChip();
  return `<div class="mrmh-chipbar mrmh-list-chips">` + list.map(c =>
    `<button type="button" class="mrmh-chip${c.id === cur ? ' on' : ''}" data-hub-chip="${esc(c.id)}" aria-pressed="${c.id === cur}"` +
    ` title="${esc((c.tip || c.label) + (c.id === cur ? ' — click again to show every ' + (seg === 'tools' ? 'tool' : 'model') : ''))}">` +
    `${esc(c.label)} <b>${fmtInt(c.n)}</b></button>`).join('') + `</div>`;
}

/* row 1's #mrm-tbar: Lens (Models only) · More filters · [Group · Density] · count */
function mrmhListTbarHtml(seg) {
  try {
    const ctl = (label, inner) => `<span class="mrm-ctl"><span class="mrm-ctl-l">${esc(label)}</span>${inner}</span>`;
    const lenses = mrmhListLenses(seg);
    const lens = lenses.length ? ctl('Lens', mrmSegHtml('cols', lenses, MRM.cols, MRMHL_LENS_TIPS)) : '';
    const moreBtn = `<button type="button" class="mrmh-list-morebtn" data-hub-more="1" ` +
      `title="${esc((seg === 'tools' ? 'Kind, Tier, Region and Used for filters' : 'Region, Used for, Status, Tier, Rating, Frequency and Class filters') +
        ', plus Group and Density — open or closed is remembered')}">` +
      `More filters<span class="mrmh-list-arr" aria-hidden="true"></span></button>`;
    const group = ctl('Group', mrmSegHtml('group', MRM_GROUPS, MRM.group, {
      none: 'One flat list',
      surface: 'Group by where the entry runs — tab › face from the card',
      class: seg === 'tools' ? 'Group by kind of tool' : 'Group by class and subtype' }));
    const den = ctl('Density', mrmSegHtml('den', MRM_DENSITIES, MRM.density, {
      comfortable: 'Three-line rows — the default, remembered across reloads',
      compact: 'Two-line rows, smaller type — more rows on one screen' }));
    const nRows = mrmInvRows().length;
    const of = _mrmhlSegModels(seg).length;
    return lens + moreBtn + `<span class="mrmh-list-moreonly">${group}${den}</span>` +
      `<span class="mrm-count"><b>${fmtInt(nRows)}</b> of ${fmtInt(of)}` +
      `<span class="muted"> · click a row for its page${seg === 'models' ? ' · tick to compare' : ''}</span></span>`;
  } catch (e) {
    return '';
  }
}

/* row 2: the app's select ids (its change handler sets MRM.f* and refreshes), options
   counted over THIS segment only. Values are exactly what mrmInvRows filters on. */
function _mrmhlSelectsHtml(seg) {
  const ms = _mrmhlSegModels(seg);
  const tally = (f) => { const o = {}; for (const m of ms) for (const k of f(m)) if (k !== '' && !isNil(k)) o[k] = (o[k] || 0) + 1; return o; };
  const arr = v => Array.isArray(v) ? v.filter(x => !isNil(x) && x !== '') : (isNil(v) || v === '' ? [] : [v]);
  const opt = (v, label, cur) => `<option value="${esc(v)}"${v === cur ? ' selected' : ''}>${esc(label)}</option>`;
  const cnt = (o, k) => (o[k] ? ` (${fmtInt(o[k])})` : '');
  /* a value set earlier on this segment that no longer has members still shows as
     selected, so the select never silently disagrees with the Filters row */
  const keep = (keys, cur) => (cur && !keys.includes(cur) ? keys.concat([cur]) : keys);
  const sel = (id, tip, allLabel, keys, cur, labelOf) =>
    `<select id="${id}" title="${esc(tip)}">${opt('', allLabel, cur)}${keep(keys, cur).map(k => opt(k, labelOf(k), cur)).join('')}</select>`;

  const rg = tally(m => arr(mrmSum(m).region));
  const regions = [...Object.keys(MRM_REGION_META).filter(r => rg[r]), ...Object.keys(rg).filter(r => !MRM_REGION_META[r]).sort()];
  const used = tally(m => arr(mrmSum(m).used_for));
  const tiers = tally(m => [isNil(m.tier) ? '99' : String(Number(m.tier))]);
  const cls = tally(m => [mrmClassLabel(m)]);
  const short = l => String(l).replace(/^\s*(Model|Tool)\s*·\s*/i, '') || l;
  const region = regions.length ? sel('mrm-f-region', 'Where the entry operates', 'Region: all', regions, MRM.fRegion,
    r => `${(MRM_REGION_META[r] || ['', ''])[0]} ${r}${cnt(rg, r)}`.trim()) : '';
  const usedS = Object.keys(used).length ? sel('mrm-f-used', 'The sleeves and views that consume this entry', 'Used for: all',
    Object.keys(used).sort(), MRM.fUsed, u => mrmCut(u, 52) + cnt(used, u)) : '';
  const tier = sel('mrm-f-tier', 'Materiality × complexity tier — 1 is the highest risk', 'Tier: all',
    Object.keys(tiers).sort(), MRM.fTier, t => `${t === '99' ? 'No tier' : 'Tier ' + t}${cnt(tiers, t)}`);
  const clear = `<button type="button" class="mrm-btn mrm-btn-ghost mrm-btn-sm" data-mrm-clear="1" ` +
    `title="${esc('Clear every filter and the search box — you stay on ' + (seg === 'tools' ? 'Tools' : 'Models'))}">Clear</button>`;
  if (seg === 'tools') {
    const kind = sel('mrm-f-class', 'Kind of tool — data pipeline, report or calculator', 'Kind: all',
      Object.keys(cls).sort(), MRM.fClass, k => short(k) + cnt(cls, k));
    return `<div class="mrm-controls mrm-ctl-row2 mrmh-list-selects">${kind}${tier}${region}${usedS}${clear}</div>`;
  }
  const status = tally(m => [String(m.status_kind || String(m.status || '').toLowerCase())]);
  const rating = tally(m => [mrmRatingShort(m)]);
  const rOrder = (typeof MRM_RATE_ORDER !== 'undefined' && Array.isArray(MRM_RATE_ORDER)) ? MRM_RATE_ORDER : [];
  const ratings = [...rOrder.filter(k => rating[k]), ...Object.keys(rating).filter(k => !rOrder.includes(k)).sort()];
  const freq = tally(m => [mrmFreqBucket(m)]);
  const freqs = [...MRM_FREQ_BUCKETS.filter(f => freq[f]), ...Object.keys(freq).filter(f => !MRM_FREQ_BUCKETS.includes(f)).sort()];
  return `<div class="mrm-controls mrm-ctl-row2 mrmh-list-selects">` + region + usedS +
    sel('mrm-f-status', 'Lifecycle state — the engine’s status_kind vocabulary', 'Status: all',
      Object.keys(status).sort((a, b) => status[b] - status[a] || a.localeCompare(b)), MRM.fStatus, k => k + cnt(status, k)) +
    tier +
    sel('mrm-f-rating', 'Validation rating, reduced to the fixed vocabulary (FIT, LIMITED, NOT FIT, NOT RELIABLE, NOT VALIDATED)', 'Rating: all',
      ratings, MRM.fRating, k => k + cnt(rating, k)) +
    sel('mrm-f-freq', 'How often the model scores (frequency.scoring)', 'Frequency: all',
      freqs, MRM.fFreq, f => `${mrmLabel(f) === 'N/a' ? 'n/a' : mrmLabel(f)}${cnt(freq, f)}`) +
    sel('mrm-f-class', 'Class and subtype under the classification test (ML / fitted, Rule, Structural)', 'Class: all',
      Object.keys(cls).sort(), MRM.fClass, k => short(k) + cnt(cls, k)) +
    clear + `</div>`;
}

function mrmhListColKeys(seg, lens) {
  try {
    if (seg === 'tools') return MRMHL_COLS.tools.slice();
    return (MRMHL_COLS[lens] || MRMHL_COLS.overview).slice();
  } catch (e) {
    return ['_idcls', '_name2'];
  }
}

/* merged onto every inventory row by the core's mrmInvRow wrap. Numbers or ISO strings;
   the app comparator sorts nulls last in both directions, and a stable sort over a feed
   in id order gives "ties by id" for free. */
function mrmhListRowExtras(m) {
  const out = { _hAttn: 999, _hSev: null, _hDue: null, _hRc: null, _hLv: null, _hChg: null, _hOpenH: null,
                _hCondOver: null, _hWorst: null, _hPol: null, _hFwd: null, _hBlast: 999, _hChips: [],
                _hPsi: null, _hOutc: null, _hPanel: null, _hFresh: null, _hWhy: null, _hRev: null, _hTF: null, _hDec: null };
  try {
    const e = _mrmhlE(m && m.id);
    if (!e) {
      const rs = mrmRatingShort(m);                      // §9.4 fallback, as in the Rating cell
      out._hRc = rs in MRMHL_RC_RANK ? MRMHL_RC_RANK[rs] : null;
      return out;
    }
    if (!isNil(e.attn)) out._hAttn = Number(e.attn);
    out._hSev = e.sev || null;
    if (e.due && e.due.date) out._hDue = dayOf(e.due.date) || e.due.date;
    else { const nx = _mrmhlNextCardDate(e); out._hDue = nx ? nx.date : null; }
    out._hRc = e.rc in MRMHL_RC_RANK ? MRMHL_RC_RANK[e.rc] : 7;
    out._hLv = e.lv ? dayOf(e.lv) || e.lv : null;
    out._hChg = e.chg && e.chg.date ? dayOf(e.chg.date) || e.chg.date : null;
    out._hOpenH = isNil(e.oh) ? null : Number(e.oh);
    if (e.cond && e.cond.n) {
      /* past-due items first, then open ones: 4 past due + 12 open → 4012 */
      const over = Array.isArray(e.cond.overdue) ? e.cond.overdue.length : 0;
      out._hCondOver = over * 1000 + (Number(e.cond.open) || 0);
    }
    const mo = _mrmhlMon(e);
    if (mo) {
      out._hWorst = _mrmhlRank(mo.worst || 'none');
      out._hPsi = isNil(mo.psi_val) ? null : Number(mo.psi_val);
      out._hOutc = _mrmhlRank(mo.outcome || 'na');
      const p = _mrmhlPanel(mo.panel, mo.panel_as_of);
      out._hPanel = p ? (/red/.test(p.rag) ? 0 : /amber/.test(p.rag) ? 1 : 2) : null;
      const prod = (e.status_kind || m.status_kind) === 'production';
      out._hPol = !prod ? 3 : mo.policy_met === false ? 0 : mo.policy_met === true ? 1 : 2;
    }
    if (m.outputs_status !== 'empty') out._hFresh = e.stale && !isNil(e.stale.behind) ? Number(e.stale.behind) : 0;
    if (e.fwd && !isNil(e.fwd.mean_excess)) out._hFwd = Number(e.fwd.mean_excess);
    if (!isNil(e.blast)) out._hBlast = Number(e.blast);
    out._hChips = Array.isArray(e.chips) ? e.chips.slice() : [];
    const w = e.why_tool;
    out._hWhy = w ? (typeof w === 'object' ? String(w.test || w.text || '') : String(w)) : null;
    out._hRev = e.nv ? dayOf(e.nv) || e.nv : null;
    if (e.cls === 'tool' || mrmIsTool(m)) {
      const tf = _mrmhlToolFindings(e, m).counts;
      out._hTF = isNil(tf.H) ? null : Number(tf.H);
    }
    out._hDec = e.decision && !isNil(e.decision.age_days) ? Number(e.decision.age_days) : null;
  } catch (err) { /* the defaults above: hub columns read "—", the default sort is id order */ }
  return out;
}

/* the catalogue entry for a chip id on a segment, or null (an unknown chip is dropped) */
function mrmhListChip(chip, seg) {
  try {
    const d = _mrmhlData();
    const list = (d && d.chips && Array.isArray(d.chips[seg])) ? d.chips[seg] : [];
    return list.find(c => c && c.id === chip) || null;
  } catch (e) {
    return null;
  }
}
/* a chip IS an MRM flag — so the table filter, the "Filters: … ✕" row, mrmDropFilter and
   Clear all handle it with no new code. excl:'hview' makes chips single-select through
   mrmToggleFlag. The label is a getter: the same id (decision, t3, mx-..) can be named
   differently on Models and Tools, and the Filters row must use the page's own words. */
function mrmhListChipFlag(chip, seg) {
  try {
    if (!chip || !mrmhListChip(chip, seg)) return null;
    const k = 'h:' + chip;
    if (!MRM_FLAGS[k]) {
      const flag = { excl: 'hview', _hub: true, test: r => (r._hChips || []).includes(chip) };
      Object.defineProperty(flag, 'label', {
        enumerable: true,
        get() {
          try {
            const now = _mrmhlSegNow();
            const c = (now && mrmhListChip(chip, now)) || mrmhListChip(chip, 'models') || mrmhListChip(chip, 'tools');
            return (c && c.label) || chip;
          } catch (e) { return chip; }
        },
      });
      MRM_FLAGS[k] = flag;
    }
    return k;
  } catch (e) {
    return null;
  }
}
function mrmhListLenses(seg) {
  return seg === 'models' ? MRMHL_LENSES.map(l => l.slice()) : [];
}
/* after each data load: the Monitoring headers carry how much of their column is
   measurable ("measurable 1 of 22 · watch 1"), straight from the builder */
function mrmhListSyncDefs() {
  try {
    const d = _mrmhlData();
    const cov = (d && d.coverage) || {};
    for (const [key, ck] of Object.entries(MRMHL_COVERAGE)) {
      const def = MRM_INV_DEFS[key];
      if (!def) continue;
      def.tip = MRMHL_TIPS[key] + (cov[ck] ? `\nCoverage: ${cov[ck]}` : '');
    }
  } catch (e) { /* tips keep their base text */ }
}
