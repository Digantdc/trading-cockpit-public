/* mrm_hub_views.js — MODEL HUB v5, VIEWS lane (2026-09-25): the Policy verdict + controls
   checklist + alert-trigger table, the Decisions page (ranked cards, hub suggestions,
   recent changes), and the entry page's verdict-strip fix + facts line.

   Contract: mrm-hub-research/SPEC_v5.md §6.4, §6.6, §6.7, §10.5. Classic script loaded
   AFTER app.js and BEFORE mrm_hub.js (CORE, last). It only DEFINES functions — no side
   effects at load, no wraps, no mutation of app.js state. CORE's wrappers call them:
     mrmPolicyHtml()        → mrmhViewPolicyHeadHtml() + original + mrmhViewPolicyTailHtml()
     mrmDecisionsHtml()     → mrmhViewDecisionsHtml(original)
     mrmVerdictStripHtml(m) → mrmhViewStripFix(original, m) + mrmhViewFactsHtml(m)

   RENDER ONLY. Every count, state, ranking and id list on these pages comes from
   web/data/mrm_hub.json (pipeline/build_mrm_hub.py), read through CORE's mrmhData() /
   mrmhE(). Nothing here re-derives a governance number: a Home figure, a Policy row and a
   list page must agree because they are the same builder output, and a second copy of a
   rule in the browser is how they would drift apart. The only feed reads are presentation
   details the summary does not carry (a name for a tooltip, which of two validation dates
   is the report's, a condition's due date as the card states it).

   Without the summary every export returns '' or its input unchanged, so the v4 pages show
   exactly as before. Each export catches its own errors (they run inside app.js's
   render()): a malformed summary costs one section, never the page.

   Global names: mrmhView* functions (the five contract exports plus private helpers) and
   MRMH_VIEW_* tables. The tables are `var`, not `const`: the §10.1 smoke test injects this
   file from the console, and a second injection must not die on a redeclaration. */
'use strict';

/* ═════════════════════════════ 1. SMALL HELPERS ═════════════════════════════ */

/* the parsed summary, or null — CORE owns loading and the freshness guard */
function mrmhViewHub() {
  try {
    const d = (typeof mrmhData === 'function') ? mrmhData() : null;
    return (d && typeof d === 'object') ? d : null;
  } catch (e) { return null; }
}
function mrmhViewEntry(id) {
  try {
    if (!id) return null;
    if (typeof mrmhE === 'function') return mrmhE(id) || null;
    const d = mrmhViewHub();
    return (d && d.entries && d.entries[id]) || null;
  } catch (e) { return null; }
}
/* one section failing must not take the page with it; warn (not error) so the console
   check stays clean while the fault is still findable */
function mrmhViewSafe(fn, ...args) {
  try { return fn(...args) || ''; } catch (e) {
    try { console.warn('[mrm-hub] views: ' + (fn && fn.name) + ' skipped —', e); } catch (e2) { /* ignore */ }
    return '';
  }
}
function mrmhViewArr(v) { return Array.isArray(v) ? v.filter(x => !isNil(x) && x !== '') : []; }
function mrmhViewStr(v) { return isNil(v) ? '' : String(v).trim(); }
var MRMH_VIEW_ID_RE = /^[MT]-\d{3}$/;
/* "2026-09-16" → "09-16": the spec's short date, used wherever the year is today's */
function mrmhViewMd(iso) { const d = dayOf(iso); return d ? d.slice(5) : mrmhViewStr(iso); }
function mrmhViewPlural(n, one, many) { return `${fmtInt(n)} ${Number(n) === 1 ? one : (many || one + 's')}`; }
function mrmhViewName(id) {
  try { return (typeof mrmBadgeName === 'function') ? mrmBadgeName(id) : ''; } catch (e) { return ''; }
}

/* CORE's shared primitives when present (one look across the hub); a plain equivalent
   otherwise so this file also renders in isolation (tests, a CORE-less smoke run). */
function mrmhViewVerdict(text) {
  const t = mrmhViewStr(text);
  if (!t) return '';
  if (typeof mrmhVerdictHtml === 'function') return mrmhVerdictHtml(t);
  return `<p class="mrmh-verdict">${mrmhViewIds(t)}</p>`;
}
function mrmhViewIds(text) {
  const t = mrmhViewStr(text);
  if (typeof mrmhIdsHtml === 'function') return mrmhIdsHtml(t);
  return esc(t).replace(/\b([MT]-\d{3})\b/g, (_, id) => (typeof mrmBadge === 'function' ? mrmBadge(id) : id));
}
function mrmhViewDot(sev) {
  const s = mrmhViewStr(sev).toLowerCase();
  if (s !== 'red' && s !== 'amber' && s !== 'grey') return '';
  if (typeof mrmhDotHtml === 'function') return mrmhDotHtml(s);
  return `<span class="mrmh-dot mrmh-dot-${s}"></span>`;
}
function mrmhViewBanner() {
  try { return (typeof mrmhBannerHtml === 'function') ? (mrmhBannerHtml() || '') : ''; } catch (e) { return ''; }
}
/* §2 rule 6: an unmeasured value is a dash that says why, never an invented number */
function mrmhViewNa(reason) {
  const r = mrmhViewStr(reason);
  return `<span class="mrmh-na" title="${esc(r ? 'not measurable yet: ' + r : 'not recorded')}">—</span>`;
}
function mrmhViewTip(text) {
  return `<span class="info" data-tip="${esc(text)}">ⓘ</span>`;
}

/* ids as the app's own open buttons (data-mrm-open is routed by app.js's #table-wrap
   listener). max caps the visible list — the rest sit in the "+n" tooltip. Anything that
   is not an entry id (a D-### or a free word) is shown as text, never a dead button. */
function mrmhViewIdBtns(ids, max, sep) {
  const xs = mrmhViewArr(ids).map(x => (typeof x === 'object' ? mrmhViewStr(x.id) : mrmhViewStr(x))).filter(Boolean);
  if (!xs.length) return '';
  const shown = (isNil(max) || xs.length <= max) ? xs : xs.slice(0, max);
  const rest = xs.slice(shown.length);
  return shown.map(id => {
    if (!MRMH_VIEW_ID_RE.test(id)) return `<b class="mrm-id">${esc(id)}</b>`;
    const nm = mrmhViewName(id);
    return `<button type="button" class="mrm-feed mrmh-view-id" data-mrm-open="${esc(id)}" ` +
      `title="${esc(id + (nm ? ' — ' + nm : '') + ' · open its page')}">${esc(id)}</button>`;
  }).join(isNil(sep) ? ' ' : sep) +
    (rest.length ? ` <span class="mrmh-view-more" title="${esc(rest.join(', '))}">+${fmtInt(rest.length)}</span>` : '');
}

/* ═════════════════════════════ 2. POLICY (§6.6) ═════════════════════════════ */

/* Why a control that cannot be checked says what would make it checkable: "not measurable"
   with no way forward reads as a permanent shrug. The builder's own text wins
   (controls[].unlock, or a note that already names it); these are the owner decisions §6.6
   names for today's two rows, used only when the summary is silent. */
var MRMH_VIEW_UNLOCK = {
  C4: 'record a severity on each validation condition, or set remediation deadlines by severity in the policy',
  C9: 'record a challenger start date on the card',
};

function mrmhViewCtlState(s) {
  const l = mrmhViewStr(s).toLowerCase().replace(/[\s-]+/g, '_');
  if (l === 'met') return 'met';
  if (l === 'not_met' || l === 'notmet' || l === 'fail' || l === 'failed') return 'not_met';
  return 'na';
}

function mrmhViewControlsHtml(d) {
  const cs = mrmhViewArr(d.controls).filter(c => typeof c === 'object');
  if (!cs.length) return '';
  const cols = [
    ['#', 'The control’s id on this page'],
    ['Control', 'What the policy requires'],
    ['Policy §', 'Where the written policy says it'],
    ['Applies to', 'The entries the control is checked on — the denominator of Result'],
    ['Evidence', 'The card field the check reads'],
    ['Result', 'Entries that meet the control, of the entries it applies to'],
    ['Failing', 'Entries that do not meet it (six shown; the rest on hover of +n)'],
    ['State', 'met · not met · not measurable yet (the feed does not carry the evidence, and the row says which decision would change that)'],
  ];
  const th = cols.map(([l, t]) => `<th class="mrm-nosort" title="${esc(t)}">${esc(l)}</th>`).join('');
  const trs = cs.map(c => {
    const st = mrmhViewCtlState(c.state);
    const note = mrmhViewStr(c.note);
    const unlock = mrmhViewStr(c.unlock || c.unlocks || c.unlocked_by) ||
      (st === 'na' ? (MRMH_VIEW_UNLOCK[mrmhViewStr(c.id)] || '') : '');
    const noteHasUnlock = !!(unlock && note && note.toLowerCase().includes(unlock.toLowerCase().slice(0, 24)));
    const measured = st !== 'na' && !isNil(c.met) && !isNil(c.of);
    const result = measured ? `<b>${fmtInt(c.met)}</b> / ${fmtInt(c.of)}`
      : mrmhViewNa(note || 'the feed carries no field this control can be checked against');
    const failing = mrmhViewIdBtns(c.failing, 6);
    const state = st === 'met'
      ? `<span class="mrmh-view-st mrmh-view-st-met" title="Every entry it applies to meets it">met</span>`
      : st === 'not_met'
        ? `<span class="mrmh-view-st mrmh-view-st-notmet" title="Some entries it applies to do not meet it — they are listed under Failing">` +
          `${mrmhViewDot(c.sev === 'red' ? 'red' : 'amber')}<b>not met</b></span>`
        : `<span class="mrmh-view-st mrmh-view-st-na">not measurable yet</span>` +
          (unlock && !noteHasUnlock ? `<div class="mrmh-view-sub mrmh-view-unlock">Measurable once the owner decides to ${esc(unlock)}</div>` : '');
    return `<tr class="mrmh-view-ctl-${st}">` +
      `<td><b class="mrmh-view-cid">${esc(mrmhViewStr(c.id) || '—')}</b></td>` +
      `<td class="mrm-wrap"><span class="mrmh-view-cname">${esc(mrmhViewStr(c.name) || '—')}</span>` +
        (note ? `<div class="mrmh-view-sub">${esc(note)}</div>` : '') + `</td>` +
      `<td>${esc(mrmhViewStr(c.sec) || '—')}</td>` +
      `<td class="mrm-wrap">${esc(mrmhViewStr(c.applies) || '—')}</td>` +
      `<td class="mrm-wrap"><code class="mrmh-view-ev">${esc(mrmhViewStr(c.evidence) || '—')}</code></td>` +
      `<td class="num">${result}</td>` +
      `<td class="mrmh-view-fail">${failing || '<span class="mrmh-muted">none</span>'}</td>` +
      `<td class="mrm-wrap">${state}</td></tr>`;
  }).join('');
  return `<section class="mrm-card mrmh-view-ctl">` +
    `<div class="hc-head">Controls in force <span class="mrmh-view-hsub">· ${mrmhViewPlural(cs.length, 'control')} · a checklist, not a score</span> ` +
    mrmhViewTip('Each row is one thing the written policy requires, checked against what the model cards record. ' +
      '“Not measurable yet” means the cards do not carry the evidence — the row says which owner decision would make it checkable.') +
    `</div><div class="mrmh-view-tw"><table class="scanner mrm-t mrmh-view-ctl-t"><thead><tr>${th}</tr></thead><tbody>${trs}</tbody></table></div></section>`;
}

/* the plain-English reading of the not-measurable split (the builder's keys) */
var MRMH_VIEW_NM = {
  waiting_labels: ['waiting for labels', 'The check is wired but the outcomes it compares against have not matured yet'],
  not_wired: ['not wired', 'No monitoring panel computes this check for the entry'],
  'n/a': ['n/a', 'Does not apply to these entries (tools are reviewed, not validated or monitored)'],
  na: ['n/a', 'Does not apply to these entries (tools are reviewed, not validated or monitored)'],
  not_recorded: ['not recorded', 'The card does not record the field the check reads'],
  no_cycle: ['no retrain cycle', 'The card declares no retrain cycle (a rule or a fixed formula is not retrained), so there is no clock to be late on'],
};
var MRMH_VIEW_FAMILY = {
  performance: 'Performance: is the model still doing on live data what it did when validated',
  governance: 'Governance: the paperwork and the clocks — findings, retrains, re-validations',
};

/* a bare level ("2", "3") has no unit; the policy's own metric line (feed
   policy.triggers[].metric) rides in the tooltip so "3" reads as "3 months running" */
function mrmhViewTrigVal(v, what, metric) {
  if (isNil(v) || v === '') return `<span class="mrmh-na" title="${esc(`no single ${what} in the policy — see the rule`)}">—</span>`;
  const txt = esc(typeof v === 'number' ? String(v) : mrmhViewStr(v));
  return metric ? `<span class="mrmh-view-lvl" title="${esc('measured as: ' + metric)}">${txt}</span>` : txt;
}

function mrmhViewTriggersHtml(d) {
  const ts = mrmhViewArr(d.trigger_rows).filter(t => typeof t === 'object');
  if (!ts.length) return '';
  const n = d.counts || {};
  const polTrig = {};
  try {
    const pt = (typeof mrmPolicy === 'function' ? mrmPolicy() : null) || {};
    mrmhViewArr(pt.triggers).forEach(x => { if (x && x.id) polTrig[x.id] = x; });
  } catch (e) { /* feed not loaded: no metric tooltips */ }
  const cols = [
    ['Trigger', 'The alert, as the policy names it'],
    ['Family', 'Performance: live behaviour of the model. Governance: findings and the retrain / re-validation clocks'],
    ['Rule', 'When it fires, in the policy’s words'],
    ['Watch at', 'The early-warning level: the entry is flagged amber before the breach level is reached'],
    ['Breach at', 'The level at which the alert fires'],
    ['Severity', 'The severity the policy gives this alert'],
    ['Action', 'What the policy says to do when it fires'],
    ['Measurable on', 'Entries whose cards carry what this check reads'],
    ['Firing now', 'Entries where it is in watch or breach today'],
    ['Not measurable', 'Why the check cannot run on the other entries'],
  ];
  const th = cols.map(([l, t]) => `<th class="mrm-nosort" title="${esc(t)}">${esc(l)}</th>`).join('');
  const trs = ts.map(t => {
    const fam = mrmhViewStr(t.family).toLowerCase();
    const sev = mrmhViewStr(t.severity).toLowerCase();
    const sevCls = sev === 'red' ? 'mrmh-red-text' : sev === 'amber' ? 'mrmh-amber-text' : 'mrmh-muted';
    const meas = [
      isNil(t.meas_models) ? '' : `${fmtInt(t.meas_models)}${isNil(n.models) ? '' : ` of ${fmtInt(n.models)}`} models`,
      isNil(t.meas_tools) ? '' : `${fmtInt(t.meas_tools)}${isNil(n.tools) ? '' : ` of ${fmtInt(n.tools)}`} tools`,
    ].filter(Boolean).join(' · ');
    /* firing = ids, with their state in firing_state ({id: 'watch'|'breach'}) or on the
       item itself ({id, state, value}); the state rides as a muted suffix so a watch is
       never read as a breach */
    const fst = (t.firing_state && typeof t.firing_state === 'object') ? t.firing_state : {};
    const fire = mrmhViewArr(t.firing);
    const fireHtml = fire.length ? fire.map(f => {
      const id = typeof f === 'object' ? mrmhViewStr(f.id) : mrmhViewStr(f);
      const st = mrmhViewStr((typeof f === 'object' && (f.state || f.status)) || fst[id]);
      const val = (typeof f === 'object' && !isNil(f.value)) ? ` ${mrmhViewStr(f.value)}` : '';
      return `<span class="mrmh-view-firing">${mrmhViewIdBtns([id])}` +
        (st || val ? ` <span class="mrmh-muted">${esc((st + val).trim())}</span>` : '') + `</span>`;
    }).join(' ') : '<span class="mrmh-muted">none</span>';
    const metric = mrmhViewStr(polTrig[t.id] && polTrig[t.id].metric);
    const nm = (t.not_measurable && typeof t.not_measurable === 'object') ? t.not_measurable : {};
    const nmHtml = Object.entries(nm).filter(([, v]) => Number(v) > 0).map(([k, v]) => {
      const [lab, tip] = MRMH_VIEW_NM[k] || [k.replace(/_/g, ' '), ''];
      return `<span class="mrmh-view-nm"${tip ? ` title="${esc(tip)}"` : ''}>${esc(lab)} <b>${fmtInt(v)}</b></span>`;
    }).join('<span class="mrmh-muted"> · </span>');
    return `<tr>` +
      `<td class="mrm-wrap"><span class="mrmh-view-tname">${esc(mrmhViewStr(t.name) || mrmhViewStr(t.id) || '—')}</span>` +
        (t.id ? `<div class="mrmh-view-sub"><code>${esc(t.id)}</code></div>` : '') + `</td>` +
      `<td${MRMH_VIEW_FAMILY[fam] ? ` title="${esc(MRMH_VIEW_FAMILY[fam])}"` : ''}>${esc(fam || '—')}</td>` +
      `<td class="mrm-wrap mrmh-view-rule">${esc(mrmhViewStr(t.rule) || '—')}</td>` +
      `<td class="num">${mrmhViewTrigVal(t.watch_at, 'watch level', metric)}</td>` +
      `<td class="num">${mrmhViewTrigVal(t.threshold, 'breach level', metric)}</td>` +
      `<td>${sev ? `${mrmhViewDot(sev)}<span class="${sevCls}">${esc(sev)}</span>` : '<span class="mrmh-muted">—</span>'}</td>` +
      `<td class="mrm-wrap mrmh-view-act"><b>${esc(mrmhViewStr(t.action) || '—')}</b></td>` +
      `<td>${meas ? esc(meas) : '<span class="mrmh-muted">—</span>'}</td>` +
      `<td class="mrmh-view-fail">${fireHtml}</td>` +
      `<td>${nmHtml || '<span class="mrmh-muted">—</span>'}</td></tr>`;
  }).join('');
  return `<section class="mrm-card mrmh-view-trig">` +
    `<div class="hc-head">What fires an alert <span class="mrmh-view-hsub">· ${mrmhViewPlural(ts.length, 'trigger')} from the policy</span> ` +
    mrmhViewTip('The alerts the policy defines, what each one tells you to do, and on how many entries the check can actually run today. ' +
      'Performance checks watch live behaviour; governance checks watch findings and the retrain / re-validation clocks.') +
    `</div><div class="mrmh-view-tw"><table class="scanner mrm-t mrmh-view-trig-t"><thead><tr>${th}</tr></thead><tbody>${trs}</tbody></table></div></section>`;
}

/* §6.6 A + B, above the original page. The closing heading marks where the computed part
   ends and the policy text itself begins. */
function mrmhViewPolicyHeadHtml() {
  try {
    const d = mrmhViewHub();
    if (!d) return '';
    const v = d.verdicts && d.verdicts.policy;
    const body = mrmhViewSafe(mrmhViewControlsHtml, d) + mrmhViewSafe(mrmhViewTriggersHtml, d);
    if (!v && !body) return '';
    return `<div class="mrmh-view-pol">${mrmhViewBanner()}${mrmhViewVerdict(v)}${body}` +
      `<div class="mrmh-view-h mrmh-view-orig">The policy as written</div></div>`;
  } catch (e) { return ''; }
}

/* §6.6 C: the change log and PSI bands the feed already carried but no page showed —
   collapsed, because they are reference, not something to act on */
var MRMH_VIEW_PSI = {
  watch: 'inputs have started to move away from the training data — look again next month; three months running fires the sustained-drift trigger',
  breach: 'inputs have moved far enough that the scores are no longer the ones that were validated — the drift trigger fires',
};
function mrmhViewPolicyTailHtml() {
  try {
    if (!mrmhViewHub()) return '';
    const pol = (typeof mrmPolicy === 'function' ? mrmPolicy() : null) || {};
    const log = mrmhViewArr(pol.changelog);
    const bands = pol.psi_bands;
    const bandRows = [];
    if (Array.isArray(bands)) {
      bands.forEach(b => { if (b && typeof b === 'object') bandRows.push([mrmhViewStr(b.name || b.band || b.label), b.value !== undefined ? b.value : (b.min !== undefined ? b.min : b.threshold)]); });
    } else if (bands && typeof bands === 'object') {
      Object.entries(bands).forEach(([k, v]) => bandRows.push([k, v]));
    }
    if (!log.length && !bandRows.length) return '';
    const logHtml = log.length ? `<ul class="mrmh-view-log">${log.map(x => {
      if (typeof x === 'object') {
        const head = [mrmhViewStr(x.version || x.v), mrmhViewStr(x.date) ? `(${mrmhViewStr(x.date)})` : ''].filter(Boolean).join(' ');
        return `<li>${head ? `<b>${esc(head)}</b> ` : ''}${esc(mrmhViewStr(x.summary || x.text || x.note))}</li>`;
      }
      const s = mrmhViewStr(x);
      const i = s.indexOf(': ');
      return i > 0 && i < 40 ? `<li><b>${esc(s.slice(0, i))}</b> ${esc(s.slice(i + 2))}</li>` : `<li>${esc(s)}</li>`;
    }).join('')}</ul>` : '<div class="hc-empty">No change log on the policy.</div>';
    const bandHtml = bandRows.length
      ? `<table class="scanner mrm-t mrm-t-auto mrmh-view-psi"><thead><tr><th class="mrm-nosort">Band</th><th class="mrm-nosort num">PSI from</th><th class="mrm-nosort">What it means</th></tr></thead><tbody>` +
        bandRows.map(([k, v]) => `<tr><td><b>${esc(k || '—')}</b></td><td class="num">${isNil(v) ? '—' : esc(String(v))}</td>` +
          `<td class="mrm-wrap">${esc(MRMH_VIEW_PSI[String(k).toLowerCase()] || '')}</td></tr>`).join('') + `</tbody></table>`
      : '<div class="hc-empty">No PSI bands on the policy.</div>';
    const ver = [pol.version ? `v${mrmhViewStr(pol.version)}` : '', pol.effective ? `effective ${mrmhViewStr(pol.effective)}` : ''].filter(Boolean).join(', ');
    return `<details class="mrmh-view-poltail"><summary>Policy change log${ver ? ` <span class="mrmh-muted">(${esc(ver)})</span>` : ''} and PSI bands</summary>` +
      `<div class="mrmh-view-poltail-b"><div class="mrmh-view-poltail-c"><div class="hc-head">Change log</div>${logHtml}</div>` +
      `<div class="mrmh-view-poltail-c"><div class="hc-head">PSI bands ` +
      mrmhViewTip('PSI (population stability index) measures how far this month’s inputs have moved from the data the model was trained on. 0 means identical; bigger means further away.') +
      `</div>${bandHtml}</div></div></details>`;
  } catch (e) { return ''; }
}

/* ═════════════════════════════ 3. DECISIONS (§6.7) ═════════════════════════════ */

function mrmhViewDecText(x) {
  if (typeof x === 'string') return x.trim();
  if (typeof mrmDecOpt === 'function') return mrmDecOpt(x).trim();
  return mrmhViewStr(x && (x.label || x.name || x.title || x.id));
}

/* A. The builder ranks them (tier of the entry, then oldest, then id) and the page keeps
   that order. No colour: the policy sets no response time for a decision, so nothing here
   is late. No write buttons: the log is edited in decisions.json, not on this page. */
function mrmhViewDecCardsHtml(d) {
  const ds = mrmhViewArr(d.decisions).filter(x => typeof x === 'object' &&
    !/closed|done|decided|resolved|withdrawn/i.test(String(x.status || '')));
  const head = `<div class="mrmh-view-h">Open decisions, ranked <span class="mrmh-view-hsub">· ${fmtInt(ds.length)}</span> ` +
    mrmhViewTip('Calls only you can make. Ranked by the tier of the model or tool each is about (Tier 1 first), then oldest first. ' +
      'The policy sets no response time for a decision, so none is coloured as late.') + `</div>`;
  if (!ds.length) return head + `<div class="hc-empty">No open decisions.</div>`;
  const cards = ds.map(x => {
    const mid = mrmhViewStr(x.model_id || x.model);
    const opts = mrmhViewArr(x.options).map(mrmhViewDecText).filter(Boolean);
    const rec = mrmhViewDecText(x.recommendation);
    const q = mrmhViewStr(x.question);
    const opened = dayOf(x.opened) || mrmhViewStr(x.opened);
    const age = isNil(x.age_days) ? '' : `open ${fmtInt(x.age_days)} d`;
    return `<article class="mrmh-view-dec">` +
      `<div class="mrmh-view-dec-top"><b class="mrmh-view-dec-id">${esc(mrmhViewStr(x.id) || '—')}</b>` +
      (mid ? mrmhViewIdBtns([mid]) : '') +
      `<span class="mrmh-view-dec-tier">${isNil(x.tier) ? 'Tier —' : `Tier ${esc(x.tier)}`}</span>` +
      (age ? `<span class="mrmh-view-dec-age" title="${esc(`opened ${opened || '—'} · no due date is recorded and the policy sets no response time`)}">${esc(age)}</span>` : '') +
      `</div>` +
      `<div class="mrmh-view-dec-title">${esc(mrmhViewStr(x.title) || '—')}</div>` +
      `<div class="mrmh-view-dec-rec"><span class="mrmh-view-dec-lbl">Recommendation</span> ` +
        (rec ? `<b>${esc(rec)}</b>` : '<span class="mrmh-muted">none recorded</span>') + `</div>` +
      (q ? `<div class="mrmh-view-dec-q" title="${esc(q)}">${esc(q)}</div>` : '') +
      (opts.length ? `<details class="mrmh-view-dec-opts"><summary>${mrmhViewPlural(opts.length, 'option')}</summary>` +
        `<ol>${opts.map(o => `<li>${esc(o)}</li>`).join('')}</ol></details>` : '') +
      `</article>`;
  }).join('');
  return head + `<div class="mrmh-view-decs-l">${cards}</div>`;
}

/* B. Rule-derived only (an exception, a new version since validation). The button index is
   the item's position in mrm_hub.json.suggested — CORE's #table-wrap listener reads
   data.suggested[i].stub and does the clipboard write, so the order must not be changed. */
function mrmhViewSuggHtml(d) {
  const all = Array.isArray(d.suggested) ? d.suggested : [];
  const items = all.map((s, i) => [s, i]).filter(([s]) => s && typeof s === 'object');
  if (!items.length) return '';
  const li = items.map(([s, i]) => {
    const id = mrmhViewStr(s.id || s.model_id || (s.stub && s.stub.model_id));
    const q = mrmhViewStr(s.question);
    const basis = mrmhViewStr(s.basis);
    const stubId = mrmhViewStr(s.stub && s.stub.id);
    const copy = s.stub ? `<button type="button" class="mrmh-view-copy" data-hub-copy="${i}" ` +
      `title="${esc(`Copy a ready decisions.json entry${stubId ? ' (' + stubId + ')' : ''} to the clipboard — paste it into the decision log to make it official`)}">Copy stub</button>` : '';
    return `<li class="mrmh-view-sugg-i">` +
      `<div class="mrmh-view-sugg-top">${id ? mrmhViewIdBtns([id]) : ''}` +
      `<span class="mrmh-view-sugg-t">${esc(mrmhViewStr(s.title) || '—')}</span>${copy}</div>` +
      (q || basis ? `<div class="mrmh-view-sub">${esc(q)}${q && basis ? ' · ' : ''}${basis ? `<span class="mrmh-view-basis">${esc(basis)}</span>` : ''}</div>` : '') +
      `</li>`;
  }).join('');
  return `<section class="mrmh-view-sugg"><div class="mrmh-view-h">Suggested by the hub, not yet logged ` +
    `<span class="mrmh-view-hsub">· ${fmtInt(items.length)}</span> ` +
    mrmhViewTip('Derived from written rules only: each model in production without a usable rating (policy §5; PRA SS1/23 5.3) and each entry with a new version since its validation (policy §4, material change). ' +
      'Copy stub puts a ready decisions.json entry on the clipboard, numbered after the last decision in the log.') +
    `</div><ul class="mrmh-view-sugg-l">${li}</ul></section>`;
}

/* C. The audit trail — collapsed, newest first, grouped by week (Monday start). A version
   whose card summary is still the "See DEVELOPMENT.md change log." placeholder reads
   "summary not written" (muted) rather than a pointer to a file the reader cannot open
   from here — the builder writes that phrase itself; the raw placeholder is caught too. */
var MRMH_VIEW_CHG_KIND = {
  version: 'new version', validation: 'validated', registration: 'registered', registered: 'registered',
  decision: 'decision opened', decision_opened: 'decision opened', decision_decided: 'decision taken', decided: 'decision taken',
  alert: 'alert raised', alert_raised: 'alert raised',
};
var MRMH_VIEW_PLACEHOLDER = /see development\.md change log\.?/i;
function mrmhViewWeekOf(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(mrmhViewStr(iso));
  if (!m) return '';
  const t = Date.UTC(+m[1], +m[2] - 1, +m[3]);
  const dow = (new Date(t).getUTCDay() + 6) % 7;          // Monday = 0
  return new Date(t - dow * 864e5).toISOString().slice(0, 10);
}
var MRMH_VIEW_NOSUMMARY = /summary not written\.?/i;
function mrmhViewChgText(c) {
  const t = mrmhViewStr(c.text || c.summary);
  if (c.placeholder === true || MRMH_VIEW_PLACEHOLDER.test(t) || MRMH_VIEW_NOSUMMARY.test(t)) {
    const pre = t.replace(MRMH_VIEW_PLACEHOLDER, '').replace(MRMH_VIEW_NOSUMMARY, '').replace(/[\s\u2014\u2013:·-]+$/, '').trim();
    return (pre ? esc(pre) + ' · ' : '') +
      `<span class="mrmh-muted" title="The card’s version summary is still the placeholder “See DEVELOPMENT.md change log.”">summary not written</span>`;
  }
  /* the builder cuts long summaries at ~90 characters; the cut text is the tooltip too */
  return t ? `<span title="${esc(t)}">${esc(t)}</span>` : '<span class="mrmh-muted">—</span>';
}
/* the kind word, unless the text already opens with it ("validated — LIMITED",
   "alert raised — …", "registered in …", "D-006 opened — …") */
function mrmhViewChgKind(k, text) {
  const lab = MRMH_VIEW_CHG_KIND[k] || k.replace(/_/g, ' ') || 'change';
  const t = mrmhViewStr(text).toLowerCase();
  if (t.startsWith(lab.split(' ')[0]) || (/^decision/.test(k) && /^d-\d{3}\b/.test(t))) return '';
  return `<span class="mrmh-view-chg-k">${esc(lab)}</span>`;
}
function mrmhViewChangesHtml(d) {
  const cs = mrmhViewArr(d.changes).filter(c => typeof c === 'object')
    .map((c, i) => [c, i])
    .sort((a, b) => (dayOf(b[0].date) || '').localeCompare(dayOf(a[0].date) || '') || a[1] - b[1])
    .map(([c]) => c);
  const older = Number(d.changes_older) || 0;
  if (!cs.length && !older) return '';
  const weeks = [];
  cs.forEach(c => {
    const w = mrmhViewWeekOf(c.date) || 'undated';
    let g = weeks[weeks.length - 1];
    if (!g || g.w !== w) { g = { w, items: [] }; weeks.push(g); }
    g.items.push(c);
  });
  const body = weeks.map(g => `<div class="mrmh-view-chg-wk"><div class="mrmh-view-chg-wkh">` +
    `${g.w === 'undated' ? 'Undated' : `Week of ${esc(g.w)}`} <span class="mrmh-muted">· ${fmtInt(g.items.length)}</span></div><ul>` +
    g.items.map(c => {
      const k = mrmhViewStr(c.kind).toLowerCase();
      const id = mrmhViewStr(c.id || c.model_id);
      return `<li><span class="mrmh-view-chg-d">${esc(mrmhViewMd(c.date) || '—')}</span>` +
        (id ? mrmhViewIdBtns([id]) : '') +
        mrmhViewChgKind(k, c.text || c.summary) +
        `<span class="mrmh-view-chg-t">${mrmhViewChgText(c)}</span></li>`;
    }).join('') + `</ul></div>`).join('');
  return `<details class="mrmh-view-chg"><summary>What changed in the last 30 days <span class="mrmh-muted">· ${fmtInt(cs.length)}</span></summary>` +
    `<div class="mrmh-view-chg-b">${body || '<div class="hc-empty">Nothing dated in the last 30 days.</div>'}` +
    (older ? `<div class="mrmh-view-sub">${mrmhViewPlural(older, 'older change')} not listed here — each entry’s Versions view has its full history.</div>` : '') +
    `</div></details>`;
}

/* §6.7: verdict → A cards → B suggestions → C recent changes → D the original table,
   markup unchanged, inside "All fields" */
function mrmhViewDecisionsHtml(origHtml) {
  const orig = isNil(origHtml) ? '' : String(origHtml);
  try {
    const d = mrmhViewHub();
    if (!d) return orig;
    const v = d.verdicts && d.verdicts.decisions;
    return `<div class="mrmh-view-decs">${mrmhViewBanner()}${mrmhViewVerdict(v)}` +
      mrmhViewSafe(mrmhViewDecCardsHtml, d) + mrmhViewSafe(mrmhViewSuggHtml, d) + mrmhViewSafe(mrmhViewChangesHtml, d) +
      `<details class="mrmh-view-all"><summary>All fields <span class="mrmh-muted">· the decision log exactly as the feed carries it</span></summary>${orig}</details></div>`;
  } catch (e) { return orig; }
}

/* ═════════════════════════════ 4. ENTRY PAGE (§6.4) ═════════════════════════════ */

/* The engine writes "· 0 open High ·" into the strip for every card, but only 3 of 33 cards
   record whether a finding is open — on the other 30 the 0 is a default, not a count.
   Where the summary says status is not recorded the zero becomes the truth. The pattern
   is anchored so "10 open High" never matches; it runs on the escaped strip, title and
   body alike. Once the engine writes the honest text itself (Phase B E2) nothing matches. */
function mrmhViewStripFix(html, m) {
  try {
    if (isNil(html) || html === '' || !m || !m.id) return html;
    const e = mrmhViewEntry(m.id);
    if (!e || e.status_known !== false) return html;
    return String(html).replace(/(^|[^0-9.,])0 open High\b/g, '$1open High not recorded');
  } catch (e) { return html; }
}

/* The facts line: the handful of cross-entry facts a reader of one card cannot see from
   it — lineage, past-due conditions, a version newer than the validation, two different
   validation dates, stale outputs. Only the parts the builder listed in entry.facts[]
   (it decides what applies); this function only words them. Fixed order, most
   structural first. */
var MRMH_VIEW_FACT_KEYS = {
  fed_by: ['fed_by', 'fedby'],
  feeds: ['feeds'],
  overdue: ['overdue', 'cond_overdue', 'conditions_overdue', 'past_due', 'cond'],
  chg: ['chg', 'changed', 'change'],
  lv_alt: ['lv_alt', 'dated_twice', 'lv2'],
  stale: ['stale'],
};
function mrmhViewFactsHtml(m) {
  try {
    if (!m || !m.id) return '';
    const e = mrmhViewEntry(m.id);
    if (!e) return '';
    const want = new Set(mrmhViewArr(e.facts).map(x => String(x).toLowerCase()));
    if (!want.size) return '';
    const on = k => MRMH_VIEW_FACT_KEYS[k].some(a => want.has(a));
    const parts = [];

    if (on('fed_by') && mrmhViewArr(e.fed_by).length) {
      parts.push(`<span title="Declared upstream: entries whose outputs this one reads (declared lineage, partial)">Fed by</span> ${mrmhViewIdBtns(e.fed_by, null, ' · ')}`);
    }
    if (on('feeds') && mrmhViewArr(e.feeds).length) {
      parts.push(`<span title="Declared downstream: entries that read this one’s outputs (declared lineage, partial)">Feeds</span> ${mrmhViewIdBtns(e.feeds, null, ' · ')}`);
    }

    const cond = e.cond || {};
    const ov = mrmhViewArr(cond.overdue);
    if (on('overdue') && ov.length) {
      const ids = ov.map(x => (typeof x === 'object' ? mrmhViewStr(x.id) : mrmhViewStr(x))).filter(Boolean);
      let dues = ov.map(x => (typeof x === 'object' ? dayOf(x.due) : '')).filter(Boolean);
      if (!dues.length && dayOf(cond.overdue_due)) dues = [dayOf(cond.overdue_due)];
      if (!dues.length) {
        /* bare ids: the due date is read off the card, as the card states it */
        const cs = mrmhViewArr(m.validation && m.validation.conditions);
        ids.forEach(id => {
          const c = cs.find(x => x && String(x.id) === id);
          if (c && dayOf(c.due)) dues.push(dayOf(c.due));
        });
      }
      dues = [...new Set(dues)].sort();
      const n = isNil(cond.n_overdue) ? ov.length : Number(cond.n_overdue);
      parts.push(`<span class="mrmh-view-fact-warn" title="Open validation conditions whose due date has passed — close them or re-date them on the card (Validation → Conditions)">` +
        `${esc(mrmhViewPlural(n, 'condition'))} past due (${esc(ids.join(', '))}${dues.length ? ` · due ${esc(dues.map(mrmhViewMd).join(', '))}` : ''})</span>`);
    }

    const chg = (e.chg && typeof e.chg === 'object') ? e.chg : null;
    if (on('chg') && chg && (chg.v || chg.date)) {
      const after = dayOf(e.lv) ? ` after validation ${mrmhViewMd(e.lv)}` : '';
      parts.push(`<span class="mrmh-view-fact-warn" title="A version newer than the last validation, and nobody has recorded whether the change is material (policy §4: a material change triggers re-validation)">` +
        `${esc(mrmhViewStr(chg.v) || 'a new version')} shipped ${esc(mrmhViewMd(chg.date) || '—')}${esc(after)}</span>`);
    }

    if (on('lv_alt') && dayOf(e.lv) && dayOf(e.lv_alt)) {
      /* which date is which: the report's is validation.date, the card's is
         cadence.last_validation (§4 Last validated = the later of the two) */
      const a = dayOf(e.lv), b = dayOf(e.lv_alt);
      const rep = dayOf(m.validation && m.validation.date);
      const card = dayOf(m.cadence && m.cadence.last_validation);
      const aIs = (rep === a || card === b) ? 'report' : (card === a || rep === b) ? 'card' : '';
      const bIs = aIs === 'report' ? 'card' : aIs === 'card' ? 'report' : '';
      const tip = aIs
        ? `The validation report is dated ${aIs === 'report' ? a : b} and the card’s cadence says ${aIs === 'report' ? b : a}; the hub counts the later one. `
        : `Two different validation dates are recorded (${a} and ${b}); the hub counts the later one. `;
      parts.push(`<span title="${esc(tip + 'The next-due date is shown as the card states it until the engine reconciles the two.')}">` +
        `validation dated twice (${esc(mrmhViewMd(a) + (aIs ? ' ' + aIs : ''))} / ${esc(mrmhViewMd(b) + (bIs ? ' ' + bIs : ''))})</span>`);
    }

    const st = (e.stale && typeof e.stale === 'object') ? e.stale : null;
    if (on('stale') && st && !isNil(st.behind)) {
      const freq = mrmhViewStr(st.freq);
      parts.push(`<span class="mrmh-view-fact-warn" title="${esc(`Last scored ${mrmhViewStr(st.as_of) || '—'}: ${fmtInt(st.behind)} weekdays behind the feed${freq ? ` for a model scored ${freq}` : ''} (holidays not excluded). Re-run scoring.`)}">` +
        `outputs ${esc(mrmhViewPlural(st.behind, 'session'))} stale</span>`);
    }

    if (!parts.length) return '';
    return `<div class="mrmh-view-facts">` +
      parts.map(p => `<span class="mrmh-view-fact">${p}</span>`).join('<span class="mrmh-view-sep" aria-hidden="true">│</span>') +
      `</div>`;
  } catch (e) { return ''; }
}
