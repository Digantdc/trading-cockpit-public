/* mrm6_model.js — MODEL HUB v6, THE ENTRY PAGE (2026-09-30). Functions only; installed
   by mrm6_core.js.

   One entry, three layers:
     1. the header — what it is, how far to trust it, how often it runs, the way to its
        output — and a lifecycle strip (built → validated → in use → monitored);
     2. the SUMMARY tab (the landing): one small card per aspect, each a few facts and a
        shape, each with a "Details →" to the tab that holds the full text;
     3. the detail tabs, drawn by app.js exactly as before (Outputs, Development,
        Validation, Calibration, Versions, Monitoring, the two docs). Their long text
        blocks are folded to a few lines with "Show more".
   The Summary paints from mrm_cards.json + mrm_hub.json alone; only the detail tabs
   wait for the full feed. */
'use strict';

const H6_LINKS = [['github', 'GitHub'], ['code', 'Code'], ['dev_report', 'Dev report'], ['validation_report', 'Validation report'],
  ['workbook', 'Workbook'], ['spec', 'Spec'], ['state', 'Project state'], ['evidence', 'Evidence'], ['artifact', 'Artifact']];
const H6_TRIG = {                 // trigger id → the three words it is known by on a card
  psi_breach: 'Drift (PSI)', psi_sustained: 'Sustained drift', outcome_floor: 'Outcome vs floor',
  open_high_observation: 'High finding open', retrain_overdue: 'Retrain on time', validation_overdue: 'Re-validation on time',
};

function h6ModelHtml(id) {
  const r = h6Row(id);
  if (!r) return `<div class="h6-page"><div class="h6-empty">No entry called ${esc(id || '')}.</div></div>`;
  const sub = MRM.sub || 'summary';
  const m = h6FeedReady() ? mrmModel(id) : null;
  let body;
  if (sub === 'summary') {
    body = h6MSummary(r);
  } else if (!m) {
    if (MRM.env === undefined) mrmLoad();
    body = MRM.env === 'error'
      ? `<div class="h6-empty"><b>The full feed did not load.</b> The Summary tab still works; the detail tabs need web/data/mrm_models.json.</div>`
      : h6LoadingHtml('Loading the detail…');
  } else {
    const issues = typeof mrmCardIssuesPanel === 'function' ? mrmCardIssuesPanel(m) : '';
    body = `<div class="h6-detail">${issues}<div class="mrm-body">${mrmSubBody(m)}</div></div>`;
  }
  return `<div class="h6-page h6-model">${h6MHead(r)}${sub === 'summary' ? h6MSteps(r) : ''}${h6MTabs(r, m)}${body}</div>`;
}

/* ═══════════════════════════════ HEADER ═══════════════════════════════ */

function h6SafeHref(u) {
  const s = String(u || '').trim();
  return /^https?:\/\/[^\s"'<>]+$/i.test(s) ? s : '';
}
function h6MHead(r) {
  const c = r.c, h = r.h, tool = h6IsTool(r);
  const peers = h6Rows().filter(x => h6IsTool(x) === tool);
  const i = peers.findIndex(x => x.id === r.id);
  const nb = (x, ch, lab) => x ? `<a href="${h6Href(x.id)}" title="${esc(`${lab}: ${x.id} — ${x.c.name || ''}`)}">${ch}</a>` : `<span class="off">${ch}</span>`;
  const surf = c.surface || {};
  const acts = [];
  if (c.out) acts.push(`<a class="h6-btn h6-btn-p" href="${h6Href(r.id, 'outputs')}">Open the list →</a>`);
  const tabGo = surf.tab !== 'Model Hub' ? h6Hash(surf.href, '') : '';
  if (tabGo) acts.push(`<a class="h6-btn${c.out ? '' : ' h6-btn-p'}" href="${esc(tabGo)}">Open ${esc(h6SurfaceTab(r))} →</a>`);
  /* a doc link that points off-site opens there; a relative one gets a tab of its own (h6MTabs) */
  const ext = [['dev_doc_md', 'Dev doc'], ['validation_doc_md', 'Validation doc']].filter(([k]) => /^https?:\/\//i.test(String((c.links || {})[k] || '')));
  const links = H6_LINKS.concat(ext).map(([k, label]) => {
    const href = h6SafeHref((c.links || {})[k]);
    return href ? `<a class="h6-xl" href="${esc(href)}" target="_blank" rel="noopener">${esc(label)} ↗</a>` : '';
  }).join('');
  const facts = [c.owner ? `owner <b>${esc(c.owner)}</b>` : '', c.asset_class ? esc(c.asset_class) : '', c.category ? esc(c.category) : '',
    c.created ? `created ${esc(h6D(c.created, true))}` : ''].filter(Boolean).join('<i>·</i>');
  return `<div class="h6-head h6-tone-${h6RateTone(r)}">` +
    `<div class="h6-head-1"><a class="h6-back" href="#mrm/${tool ? 'tools' : 'models'}">← ${tool ? 'Tools' : 'Models'}</a>` +
      `<span class="h6-pn">${nb(peers[i - 1], '‹', 'Previous')}${nb(peers[i + 1], '›', 'Next')}</span>` +
      h6PinBtn(r.id) + `<span class="h6-head-id">${esc(r.id)}</span><h2 class="h6-head-nm">${esc(c.name || '')}</h2>` +
      `${h6TierHtml(h.tier)}${h6StageHtml(r)}<span class="h6-stage h6-t-mute">${esc(c.version || '—')}</span>${h6RateHtml(r)}` +
      `<span class="h6-head-act">${acts.join('')}</span></div>` +
    (c.problem ? `<p class="h6-head-q">${esc(c.problem)}</p>` : '') +
    `<div class="h6-head-2">${h6FreqHtml(c.freq)}` +
      (c.out ? `<span>last list <b>${esc(h6D(c.out.as_of))}</b> <span class="h6-dim">${esc(h6Rel(c.out.as_of))}</span></span>${h6FreshHtml(r)}` : `<span class="h6-dim">shows on</span> ${h6SurfaceHtml(r)}`) +
      `<span class="h6-head-facts">${facts}</span><span class="h6-head-links">${links}</span></div></div>`;
}

/* the lifecycle strip: four stops, each coloured by where the entry stands */
function h6MSteps(r) {
  const c = r.c, h = r.h, tool = h6IsTool(r);
  const steps = [];
  const nv = (c.versions || []).length;
  steps.push(['good', 'Built', `${c.version || 'v1'}${nv > 1 ? ` · ${nv} versions` : ''} · ${h6D(c.created, true)}`]);
  const rc = h.rc;
  if (tool && (!rc || rc === 'n/a')) {
    steps.push([h.lv ? 'good' : 'mute', h.lv ? 'Reviewed' : 'Not reviewed', h.lv ? `for correctness · ${h6D(h.lv, true)}` : 'no review on the card']);
  } else {
    const none = !rc || rc === 'NOT VALIDATED';
    steps.push([none ? 'mute' : (H6.RATE[rc] || [0, 'mute'])[1], none ? 'Not validated' : 'Validated',
      none ? (h.lv ? `reviewed ${h6D(h.lv, true)}, no rating of the stated use` : 'no independent validation yet') : `${rc} · ${h6D(h.lv, true)}`]);
  }
  const stg = h.status_kind || c.stage || 'other';
  const sm = H6.STAGE[stg] || H6.STAGE.other;
  steps.push([h.exception ? 'bad' : sm[1], sm[0], h.exception ? 'without a usable rating' : ((c.used_for || [])[0] || '')]);
  if (tool) {
    const n = (h.reach || []).length;
    steps.push([n ? 'info' : 'mute', n ? 'Feeds models' : 'Feeds nothing', n ? `${n} downstream${h.reach_min_tier ? ` · up to Tier ${h.reach_min_tier}` : ''}` : 'no declared consumer']);
  } else {
    const mon = h.mon || {}, w = mon.worst;
    const tone = w === 'ok' ? 'good' : w === 'watch' ? 'warn' : w === 'breach' ? 'bad' : 'mute';
    steps.push([tone, tone === 'mute' ? 'Not monitored' : 'Monitored',
      w === 'ok' ? 'every measured check is ok' : w === 'watch' ? 'a check is on watch' : w === 'breach' ? 'a check is in breach'
        : `no check wired${mon.policy_met === false ? ' — the tier requires one' : ''}`]);
  }
  return `<ol class="h6-steps">${steps.map(([tone, t, s], k) =>
    `<li class="h6-t-${tone}"><span class="h6-step-dot">${tone === 'good' ? '✓' : tone === 'bad' ? '!' : tone === 'warn' ? '▲' : k + 1}</span>` +
    `<span class="h6-step-t"><b>${esc(t)}</b><small title="${esc(s)}">${esc(s)}</small></span></li>`).join('')}</ol>`;
}

function h6MTabs(r, m) {
  const c = r.c, tool = h6IsTool(r), sub = MRM.sub || 'summary';
  const tabs = [['summary', 'Summary', null]];
  if (!tool || c.out || (c.vintages || []).length) tabs.push(['outputs', 'Outputs', c.out ? c.out.n : null]);
  tabs.push(['development', 'Development', null]);
  tabs.push(['validation', tool ? 'Review' : 'Validation', c.observations_n || null]);
  if (m && m.calibration) tabs.push(['calibration', 'Calibration', null]);
  tabs.push(['versions', 'Versions', (c.versions || []).length || null]);
  if (!tool || (m && (m.monitoring_live || m.monitoring_v2))) tabs.push(['monitoring', 'Monitoring', null]);
  const local = k => { const u = String((c.links || {})[k] || ''); return !!u && !/^https?:\/\//i.test(u); };
  if (local('dev_doc_md')) tabs.push(['docs/dev', 'Dev doc', null]);
  if (local('validation_doc_md')) tabs.push(['docs/val', 'Validation doc', null]);
  if (!tabs.some(t => t[0] === sub)) tabs.push([sub, sub.replace(/^docs\//, '').replace(/^./, ch => ch.toUpperCase()), null]);   // a deep link
  return `<nav class="h6-tabs">${tabs.map(([k, label, n]) =>
    `<a class="h6-tab${sub === k ? ' on' : ''}${k.indexOf('docs/') === 0 ? ' h6-tab-doc' : ''}" href="${h6Href(r.id, k)}">${esc(label)}` +
    (isNil(n) ? '' : `<b>${fmtInt(n)}</b>`) + `</a>`).join('')}</nav>`;
}

/* ═══════════════════════════════ SUMMARY TAB ═══════════════════════════════ */

/* Four lanes, each a question the page answers top to bottom. A lane is a column on a
   wide screen, so no card is stretched to match a taller neighbour. */
function h6MSummary(r) {
  const lanes = [
    ['Right now', [h6MNeeds, h6MOutput, h6MForward]],
    ['Can I trust it', [h6MStd, h6MUse, h6MValidation, h6MLimits]],
    ['How it works', [h6MHow, h6MEvidence, h6MLineage]],
    ['Upkeep', [h6MMonitoring, h6MSchedule, h6MVersions, h6MClass]],
  ].map(([title, fns]) => {
    const cards = fns.map(f => f(r)).filter(Boolean).join('');
    return cards ? `<div class="h6-lane"><div class="h6-lane-h">${title}</div>${cards}</div>` : '';
  }).join('');
  return h6MVerdict(r) + `<div class="h6-tiles h6-tiles-m">${h6MTiles(r)}</div><div class="h6-lanes">${lanes}</div>`;
}
/* the verdict: the rating in words, then the one sentence that qualifies it */
function h6MVerdict(r) {
  const c = r.c, h = r.h, tool = h6IsTool(r);
  let lead = h.rating_full || (c.rating && c.rating.full) || h.rc || '';
  let rest = c.verdict || '';
  /* cards often open the verdict with the rating itself ("FIT FOR LIMITED USE — …: the
     monthly rank-ordering can be relied on …") — then that prefix is the lead */
  const cut = rest.indexOf(': ');
  if (cut > 0 && cut < 110 && rest.slice(0, cut) === rest.slice(0, cut).toUpperCase()) {
    lead = rest.slice(0, cut);
    rest = rest.slice(cut + 2).replace(/^./, ch => ch.toUpperCase());
  }
  /* …or repeat its first words before a dash ("FIT FOR LIMITED USE — the ranking replicates …") */
  const head = String(lead).split(' — ')[0];
  if (head && rest.slice(0, head.length).toUpperCase() === head.toUpperCase()) {
    const sep = /^\s*(?:—|–|-|:)\s+/.exec(rest.slice(head.length));
    if (sep) rest = rest.slice(head.length + sep[0].length).replace(/^./, ch => ch.toUpperCase());
  }
  if (tool && (!h.rc || h.rc === 'n/a')) {
    lead = 'Tool — reviewed for correctness, not validated';
    rest = [h.why_tool ? `It ${h.why_tool}.` : '', c.dev_verdict || ''].filter(Boolean).join(' ');
  }
  if (!lead && !rest) return '';
  const when = h.lv ? `<span class="h6-dim">${h6LvWord(r)} ${esc(h6D(h.lv, true))}</span>` : '';
  return h6Call(tool && (!h.rc || h.rc === 'n/a') ? 'info' : h6RateTone(r) === 'mute' ? 'info' : h6RateTone(r), esc(lead || '—'), esc(rest), when);
}
function h6MTiles(r) {
  const c = r.c, h = r.h, tool = h6IsTool(r), out = [];
  const f = c.freq || {};
  out.push(h6Tile('Runs', esc(f.label || '—'), esc(f.note || ''), { tip: f.note || '' }));
  if (c.out) {
    const st = h.stale;
    out.push(h6Tile('Latest list', esc(h6D(c.out.as_of)), st ? `${fmtInt(st.behind)} sessions late` : `on time · ${h6Plural(c.out.n || 0, 'pick')}`,
      { tone: st ? 'warn' : 'good', href: h6Href(r.id, 'outputs') }));
  }
  if (h.fwd && !isNil(h.fwd.mean_excess)) {
    const x = h.fwd.mean_excess;
    out.push(h6Tile('Forward record', `<span class="${x > 0 ? 'bull' : x < 0 ? 'bear' : ''}">${h6Signed(x)}%</span>`,
      `vs SPY · ${fmtInt(h.fwd.beat)} of ${fmtInt(h.fwd.n)} lists beat · early read`,
      { tip: 'Mean of (picks’ return − SPY’s return) over the vintages with at least 5 days of forward returns. An early read, not a validated performance figure.' }));
  }
  const rs = h.raised || {};
  if (h.status_known && !isNil(h.oh)) {
    out.push(h6Tile('Open findings', `${fmtInt(h.oh)}<small> High</small>`, `${fmtInt(h.om || 0)} Medium · ${fmtInt(h.ol || 0)} Low open`,
      { tone: h.oh ? 'warn' : 'good', href: h6Href(r.id, 'validation') }));
  } else if ((rs.H || 0) + (rs.M || 0) + (rs.L || 0) > 0) {
    out.push(h6Tile('Findings raised', `${fmtInt(rs.H || 0)}<small> High</small>`, `${fmtInt(rs.M || 0)} Medium · ${fmtInt(rs.L || 0)} Low · open or closed not recorded`,
      { href: h6Href(r.id, 'validation'), tip: 'The card lists what the review raised but not which findings are still open.' }));
  }
  if (h.due && h.due.date) {
    const days = h6DayDiff(h6Today(), h.due.date);
    const kind = tool && h.due.kind === 'validation' ? 're-review' : (h.due.kind || 'review');
    const what = `${kind}${(h.due.ids || []).length ? ' ' + h.due.ids.join(', ') : ''}`;
    out.push(h6Tile('Next due', esc(h6Rel(h.due.date) || '—'), `${esc(what)} · ${esc(h6D(h.due.date, true))}`,
      { tone: days !== null && days < 0 ? 'bad' : days !== null && days <= 30 ? 'warn' : '' }));
  }
  if (!tool) {
    const mon = h.mon || {}, w = mon.worst;
    /* "ok" can rest on the live panel alone, with no drift or outcome check wired — say which */
    const panelOnly = w === 'ok' && !(mon.perf_measured > 0) && mon.panel;
    out.push(h6Tile('Monitoring', panelOnly ? 'Panel OK' : w === 'ok' ? 'OK' : w === 'watch' ? 'Watch' : w === 'breach' ? 'Breach' : 'Not wired',
      panelOnly ? `live panel ${esc(mon.panel)}${mon.panel_as_of ? ' · ' + esc(h6D(mon.panel_as_of)) : ''} · no drift or outcome check wired`
        : `${fmtInt(mon.perf_measured || 0)} of ${fmtInt(mon.perf_of || 0)} performance checks measured`,
      { tone: w === 'ok' ? 'good' : w === 'watch' ? 'warn' : w === 'breach' ? 'bad' : '', href: h6Href(r.id, 'monitoring') }));
  }
  return out.join('');
}

/* ---- the aspect cards ---- */

/* the class block (2026-10-07, metric standard): the headline metric of the model's class and two
   more from its development record, beside its LIVE record at its own horizon — the Scorecard's
   tiles (mrm6_pages.js). A metric the record lacks is a quiet "—"; a tool makes no claim. */
function h6MStd(r) {
  if (h6IsTool(r) || typeof h6ScTilesHtml !== 'function') return '';
  const k = h6ScClass(r), h = h6ScH(r), b = h6ScBench(r);
  const tr = Number((h6ScStd(r) || {}).target_return);
  const bits = [k ? H6_SC.CLASS[k][0] : 'class not declared', h ? `${h6ScHz(h)} horizon` : '', b ? `vs ${b}` : '',
    isFinite(tr) && tr > 0 && !isNil((h6ScStd(r) || {}).target_return) ? `target +${Math.round(tr * 100)}%` : ''].filter(Boolean);
  return h6Card('Performance', `<div class="h6-sts h6-sts-m">${h6ScTilesHtml(r)}</div>`,
    { cls: 'h6-card-std', badge: `<span class="h6-card-u"${h6TipAttr(k ? `${H6_SC.CLASS[k][0]} — ${H6_SC.CLASS[k][2]}` : '')}>${esc(bits.join(' · '))}</span>`,
      tip: 'The headline numbers of its class, from its development record, each against its benchmark — and LIVE: its own published lists scored at its horizon. Hover a tile for what it means.',
      more: [h6Href(r.id, 'development'), 'Record'] });
}

function h6MNeeds(r) {
  const h = r.h, rs = Array.isArray(h.reasons) ? h.reasons : [];
  if (!rs.length) return '';
  const d = h6Hub();
  const act = (d.actions || []).find(a => (a.ids || []).includes(r.id) && a.action);
  const body = `<ul class="h6-reasons">${rs.map(x => `<li>${h6DotHtml(x.sev) || '<i class="h6-dot h6-t-mute"></i>'}<span>${h6IdsInText(x.text)}</span></li>`).join('')}</ul>` +
    (act ? `<div class="h6-next"><span class="h6-lab">Do next</span>${h6IdsInText(act.action)}</div>` : '');
  return h6Card('Needs you', body, { tone: h6Tone(h.sev) || 'mute', cls: 'h6-card-needs',
    more: act && h6Hash(act.href, '') ? [h6Hash(act.href, ''), 'Where'] : null });
}
function h6MOutput(r) {
  const c = r.c, h = r.h, o = c.out, surf = c.surface || {};
  if (!o) {
    if (!surf.label && !c.output) return '';
    return h6Card('Output', `<p class="h6-lead">${esc(c.output || '—')}</p>` +
      `<div class="h6-kv"><span>Shows on</span><b>${h6SurfaceHtml(r)}</b></div>` +
      ((c.used_for || []).length ? `<div class="h6-kv"><span>Used for</span><b class="h6-clip2" title="${esc(c.used_for[0])}">${esc(c.used_for[0])}</b></div>` : ''),
      { more: h6Hash(surf.href, '') && surf.tab !== 'Model Hub' ? [h6Hash(surf.href, ''), 'Open ' + h6SurfaceTab(r)] : null });
  }
  return h6Card('Latest output', `<p class="h6-lead">${esc(c.output || '')}</p>` +
    `<div class="h6-oc-meta"><span>as of <b>${esc(h6D(o.as_of, true))}</b></span>${h6FreshHtml(r)}<span class="h6-dim">${h6Plural(o.n || 0, 'pick')}` +
      `${o.n_basket ? ` · core basket of ${fmtInt(o.n_basket)}` : ''}</span></div>` +
    h6PicksHtml(o, 8) + h6NewHtml(o, 6) +
    (surf.label && surf.tab !== 'Model Hub' ? `<div class="h6-kv"><span>Also shows on</span><b>${h6SurfaceHtml(r)}</b></div>` : ''),
    { more: [h6Href(r.id, 'outputs'), 'Full list'], tone: h.stale ? 'warn' : '' });
}
/* excess return vs SPY, one bar per scored vintage, around a zero line */
function h6VintChart(vs) {
  const v = (Array.isArray(vs) ? vs : []).filter(x => x && typeof x.excess === 'number');
  if (!v.length) return '';
  const W = 520, Hh = 150, L = 38, R = 10, T = 14, B = 22;
  const pw = W - L - R, ph = Hh - T - B;
  const hi = Math.max(0, ...v.map(x => x.excess)), lo = Math.min(0, ...v.map(x => x.excess));
  const span = (hi - lo) || 1, pad = span * 0.14;
  const y = val => T + ((hi + pad - val) / (span + 2 * pad)) * ph;
  const slot = Math.min(pw / v.length, 64), bw = Math.min(24, Math.max(4, slot - 4));
  const left = L + (pw - slot * v.length) / 2;                 // the group sits in the middle of the plot
  const y0 = y(0);
  const all = v.length <= 8;                                   // few bars: label each; many: the last and the extreme
  const lab = all ? v.map((_, i) => i) : [v.length - 1, v.reduce((bi, x, i) => (Math.abs(x.excess) > Math.abs(v[bi].excess) ? i : bi), 0)];
  const bars = v.map((x, i) => {
    const cx = left + slot * i + slot / 2, x0 = cx - bw / 2, x1 = cx + bw / 2, ye = y(x.excess);
    const up = x.excess >= 0, rr = Math.min(4, Math.abs(ye - y0), bw / 2);
    const e = up ? ye + rr : ye - rr;                          // rounded at the data end, square on the baseline
    const path = `M${x0.toFixed(1)},${y0.toFixed(1)}V${e.toFixed(1)}Q${x0.toFixed(1)},${ye.toFixed(1)} ${(x0 + rr).toFixed(1)},${ye.toFixed(1)}` +
      `H${(x1 - rr).toFixed(1)}Q${x1.toFixed(1)},${ye.toFixed(1)} ${x1.toFixed(1)},${e.toFixed(1)}V${y0.toFixed(1)}Z`;
    const tip = `${x.date || '—'} · ${isNil(x.days) ? '?' : x.days} days on\npicks ${h6Signed(x.ret, 2)}%  ·  SPY ${h6Signed(x.spy, 2)}%\nexcess ${h6Signed(x.excess, 2)} pp${isNil(x.n) ? '' : `  ·  ${x.n} names`}`;
    return `<path d="${path}" class="${up ? 'up' : 'dn'}"/>` +
      (lab.includes(i) ? `<text x="${cx.toFixed(1)}" y="${(up ? ye - 4 : ye + 11).toFixed(1)}" class="val" text-anchor="middle">${h6Signed(x.excess)}</text>` : '') +
      `<rect x="${(left + slot * i).toFixed(1)}" y="${T}" width="${slot.toFixed(1)}" height="${ph}" class="hit" data-tip="${esc(tip)}" data-tip-pre></rect>`;
  }).join('');
  const tick = val => `<line x1="${L}" x2="${W - R}" y1="${y(val).toFixed(1)}" y2="${y(val).toFixed(1)}" class="grid"/>` +
    `<text x="${L - 6}" y="${(y(val) + 3.5).toFixed(1)}" class="tick" text-anchor="end">${h6Signed(val, Math.abs(val) < 10 ? 1 : 0)}</text>`;
  const ticks = all ? '' : [hi, lo].filter(t => Math.abs(t) > span * 0.15).map(tick).join('');
  const xl = i => `<text x="${(left + slot * i + slot / 2).toFixed(1)}" y="${Hh - 6}" class="tick" text-anchor="middle">${esc(h6D(v[i].date))}</text>`;
  return `<svg class="h6-vchart" viewBox="0 0 ${W} ${Hh}" role="img" aria-label="Excess return versus SPY by vintage, in percentage points">` +
    ticks + `<line x1="${L}" x2="${W - R}" y1="${y0.toFixed(1)}" y2="${y0.toFixed(1)}" class="zero"/>` +
    `<text x="${L - 6}" y="${(y0 + 3.5).toFixed(1)}" class="tick" text-anchor="end">0</text>` + bars +
    xl(0) + (v.length > 1 ? xl(v.length - 1) : '') + `</svg>`;
}
function h6MForward(r) {
  const c = r.c, h = r.h;
  if (!h.fwd || !(c.vintages || []).length) return '';
  const pend = Number(c.vintages_pending) || 0, uns = Number(c.vintages_unscored) || 0;
  return h6Card('Forward record', h6VintChart(c.vintages) +
    `<div class="h6-cap">${h6FwdHtml(h.fwd)}${pend ? `<span class="h6-dim"> · ${h6Plural(pend, 'list')} too young to score</span>` : ''}` +
    `${uns ? `<span class="h6-dim"${h6TipAttr('Older lists the engine carries no forward return for')}> · ${fmtInt(uns)} not scored</span>` : ''}</div>`,
    { tip: 'Each bar is one published list: its picks’ mean return minus SPY over the same days, in percentage points. Hover a bar for the numbers. An early read, not a validated result.',
      more: [h6Href(r.id, 'outputs'), 'By vintage'], badge: `<span class="h6-card-u">excess vs SPY, pp</span>` });
}
function h6MUse(r) {
  const c = r.c;
  const mayAll = c.may_use || [], notAll = c.must_not || [];
  const may = mayAll.slice(0, 2), not = notAll.slice(0, 2);
  const rest = mayAll.length + notAll.length - may.length - not.length;
  const li = (x, ok) => `<li class="${ok ? 'ok' : 'no'}"><i>${ok ? '✓' : '✕'}</i><span title="${esc(x)}">${esc(x)}</span></li>`;
  if (!may.length && !not.length) {
    const uf = (c.used_for || []).slice(0, 3);
    if (!uf.length) return '';
    return h6Card('Used for', `<ul class="h6-use">${uf.map(x => li(x, true)).join('')}</ul>`);
  }
  return h6Card('Use it for · not for', `<ul class="h6-use">${may.map(x => li(x, true)).join('')}${not.map(x => li(x, false)).join('')}</ul>`,
    { more: [h6Href(r.id, 'validation'), rest > 0 ? `${rest} more` : 'Conditions'] });
}
function h6MHow(r) {
  const c = r.c;
  if (!c.method_name && !c.inputs && !c.output) return '';
  const box = (k, v) => `<div class="h6-flow-b"><small>${k}</small><span title="${esc(v || '')}">${esc(v || '—')}</span></div>`;
  return h6Card('How it works', `<div class="h6-flow">${box('Inputs', c.inputs)}<i>→</i>${box('Method', c.method_name)}<i>→</i>${box('Output', c.output)}</div>` +
    (c.universe ? `<div class="h6-kv"><span>Universe</span><b class="h6-clip2" title="${esc(c.universe)}">${esc(c.universe)}</b></div>` : '') +
    (c.horizon ? `<div class="h6-kv"><span>Horizon</span><b>${esc(c.horizon)}</b></div>` : ''),
    { more: [h6Href(r.id, 'development'), 'Method'] });
}
function h6MEvidence(r) {
  const c = r.c;
  const ev = (c.evidence || []).filter(x => x && (x.value || x.label)).slice(0, 4);
  const rows = ev.length ? ev.map(x => `<div class="h6-ev"${h6TipAttr(x.note || '')}><b>${esc(x.value || '—')}</b><span>${esc(x.label || '')}</span>` +
      (x.vs ? `<small>vs ${esc(String(x.vs).replace(/^vs\s+/i, ''))}</small>` : '') + `</div>`).join('')
    : (c.perf || []).slice(0, 4).map(p => `<div class="h6-ev"><b>${esc(isNil(p[1]) ? '—' : p[1])}</b><span>${esc(isNil(p[0]) ? '' : p[0])}</span></div>`).join('');
  if (!rows) return '';
  return h6Card('Evidence', `<div class="h6-evs">${rows}</div>`,
    { more: [h6Href(r.id, 'development'), 'Performance'], tip: 'The headline measurements from the development record, each against its benchmark. Hover a row for the sample and the caveat.' });
}
function h6MValidation(r) {
  const c = r.c, h = r.h, tool = h6IsTool(r);
  const rs = h.raised || {}, tot = (rs.H || 0) + (rs.M || 0) + (rs.L || 0) + (rs.other || 0);
  const who = c.rating && c.rating.validator ? `<span class="h6-dim h6-clip1" title="${esc(c.rating.validator)}">by ${esc(c.rating.validator)}</span>` : '';
  let body = `<div class="h6-row">${h6RateHtml(r)}<span>${h.lv ? `${h6LvWord(r)} <b>${esc(h6D(h.lv, true))}</b>` : 'no review on the card'}</span>${who}</div>`;
  if (tot) {
    body += `<div class="h6-barrow"><span class="h6-barrow-k">Findings raised</span>` +
      h6Stack([{ n: rs.H || 0, cls: 'h6-seg-high', label: 'High' }, { n: rs.M || 0, cls: 'h6-seg-med', label: 'Medium' },
        { n: rs.L || 0, cls: 'h6-seg-low', label: 'Low' }, { n: rs.other || 0, cls: 'h6-seg-tools', label: 'Unrated' }], tot, { minLabel: 8 }) +
      `<span class="h6-barrow-v">${fmtInt(tot)}</span></div>` +
      `<div class="h6-legend"><span><i class="h6-sw h6-seg-high"></i>High ${fmtInt(rs.H || 0)}</span><span><i class="h6-sw h6-seg-med"></i>Medium ${fmtInt(rs.M || 0)}</span>` +
      `<span><i class="h6-sw h6-seg-low"></i>Low ${fmtInt(rs.L || 0)}</span>` +
      (rs.other ? `<span><i class="h6-sw h6-seg-tools"></i>Unrated ${fmtInt(rs.other)}</span>` : '') +
      (h.status_known ? `<span class="h6-still"><b>${fmtInt(h.oh || 0)}</b> High still open</span>` : `<span class="h6-dim">open or closed not recorded</span>`) + `</div>`;
  }
  const cd = h.cond || {};
  if (cd.n) {
    const od = (cd.overdue || []).length;
    body += `<div class="h6-barrow"><span class="h6-barrow-k">Conditions closed</span>${h6Meter((cd.closed || 0) / cd.n, od ? 'bad' : cd.open ? 'warn' : 'good')}` +
      `<span class="h6-barrow-v">${fmtInt(cd.closed || 0)}/${fmtInt(cd.n)}</span></div>` +
      (od ? `<div class="h6-flag h6-t-bad">${fmtInt(od)} past due: ${esc(cd.overdue.join(', '))}</div>`
        : cd.next_due ? `<div class="h6-dim">next condition due ${esc(h6D(cd.next_due, true))}</div>` : '');
  }
  const tf = (c.findings_top || []).slice(0, 2);
  if (tf.length) {
    const sevCls = v => (['high', 'medium', 'low'].includes(String(v).toLowerCase()) ? ' h6-sev-' + String(v).toLowerCase() : '');
    body += `<ul class="h6-finds">${tf.map(x => `<li>${x.severity ? `<span class="h6-sev${sevCls(x.severity)}">${esc(x.severity)}</span>` : '<span class="h6-sev">note</span>'}` +
      `<span title="${esc(x.title || '')}">${esc(x.title || '')}</span></li>`).join('')}</ul>`;
  } else if ((c.tool_findings || []).length) {
    body += `<ul class="h6-finds">${c.tool_findings.slice(0, 2).map(x => {
      const mm = /^\s*(HIGH|MEDIUM|LOW)\s*[—–-]\s*(.*)$/i.exec(String(x));
      return `<li>${mm ? `<span class="h6-sev h6-sev-${mm[1].toLowerCase()}">${esc(mm[1][0] + mm[1].slice(1).toLowerCase())}</span>` : ''}` +
        `<span title="${esc(String(x))}">${esc(mm ? mm[2] : String(x))}</span></li>`;
    }).join('')}</ul>`;
  }
  return h6Card(tool ? 'Review' : 'Validation', body, { more: [h6Href(r.id, 'validation'), 'All findings'] });
}
function h6MMonitoring(r) {
  const c = r.c, h = r.h;
  if (h6IsTool(r)) return '';
  const trg = Array.isArray(c.triggers) ? c.triggers : [];
  if (!trg.length) return '';
  const cell = t => {
    const st = String(t.state || '');
    const tone = st === 'ok' ? 'good' : st === 'watch' ? 'warn' : st === 'breach' ? 'bad' : 'mute';
    const word = st === 'not_measurable' ? 'not measured' : st;
    const val = (/^psi_/.test(String(t.id)) && typeof t.value === 'number' && st !== 'not_measurable') ? ` ${t.value}` : '';
    return `<div class="h6-trg-c h6-t-${tone}"${h6TipAttr([t.name, t.note, isNil(t.threshold) ? '' : `Threshold: ${t.threshold}`].filter(Boolean).join('\n'), true)}>` +
      `<i class="h6-dot h6-t-${tone}"></i><span>${esc(H6_TRIG[t.id] || t.name || t.id)}</span><b>${esc(word + val)}</b></div>`;
  };
  const d = h6Hub();
  const psi = trg.find(t => t.id === 'psi_breach');
  let meter = '';
  if (psi && typeof psi.value === 'number' && psi.state !== 'not_measurable' && Number(psi.threshold) > 0) {
    const pol = ((d.policy || {}).triggers || []).find(t => t.id === 'psi_breach') || {};
    const mx = Math.max(Number(psi.threshold) * 1.3, psi.value * 1.1);
    const marks = [[Number(psi.threshold) / mx, `breach past ${psi.threshold}`]];
    if (!isNil(pol.watch_at)) marks.unshift([Number(pol.watch_at) / mx, `watch at ${pol.watch_at}`]);
    meter = `<div class="h6-barrow"><span class="h6-barrow-k">PSI now</span>${h6Meter(psi.value / mx, psi.state === 'breach' ? 'bad' : psi.state === 'watch' ? 'warn' : 'good', marks)}` +
      `<span class="h6-barrow-v">${esc(String(psi.value))}</span></div>`;
  }
  const mon = h.mon || {};
  const req = mon.policy_req && !/^n\/a/.test(mon.policy_req)
    ? `<div class="h6-flag h6-t-${mon.policy_met === false ? 'warn' : mon.policy_met ? 'good' : 'mute'}">The tier requires: ${esc(mon.policy_req)}` +
      `${mon.policy_met === false ? ' — not in place' : mon.policy_met ? ' — in place' : ''}</div>` : '';
  return h6Card('Monitoring', `<div class="h6-trg-g">${trg.map(cell).join('')}</div>${meter}${req}`,
    { more: [h6Href(r.id, 'monitoring'), 'Panels'], tip: 'The six policy checks on this entry. Grey means the check cannot be computed yet — hover it for why.' });
}
/* how far through a cycle: last → next, with today marked by the fill */
function h6CycleRow(label, months, last, next, overdue) {
  if (!next && !last) return '';
  const tot = h6DayDiff(last, next), done = h6DayDiff(last, h6Today());
  const left = h6DayDiff(h6Today(), next);
  const late = overdue === true || (left !== null && left < 0);
  const frac = tot && tot > 0 && done !== null ? done / tot : late ? 1 : 0;
  const tone = late ? 'bad' : left !== null && left <= 30 ? 'warn' : 'info';
  return `<div class="h6-cyc"><div class="h6-cyc-h"><span>${esc(label)}${isNil(months) ? '' : ` <small>every ${esc(months)} mo</small>`}</span>` +
    `<b class="${late ? 'h6-t-bad' : ''}">${next ? esc(h6D(next, true)) : '—'}<small> ${esc(late ? 'overdue' : h6Rel(next))}</small></b></div>` +
    h6Meter(frac, tone) + `<div class="h6-cyc-f"><small>${last ? 'last ' + esc(h6D(last, true)) : 'no date on the card'}</small></div></div>`;
}
function h6MSchedule(r) {
  const c = r.c, h = r.h, cad = c.cadence || {}, f = c.freq || {};
  const rows = `<div class="h6-row">${h6FreqHtml(f, { tip: false })}<span class="h6-clip2" title="${esc(f.note || '')}">${esc(f.note || 'no schedule note on the card')}</span></div>` +
    (cad.next_retrain || cad.last_retrain ? h6CycleRow('Retrain', cad.retrain_months, cad.last_retrain, cad.next_retrain, cad.overdue_retrain)
      : `<div class="h6-kv"><span>Retrain</span><b class="h6-dim">${esc(f.retrain || 'no retrain cycle — nothing is fitted')}</b></div>`) +
    h6CycleRow(h6IsTool(r) ? 'Re-review' : 'Re-validation', cad.revalidate_months, h.lv || cad.last_validation, h.nv || cad.next_validation, cad.overdue_validation) +
    (cad.monitor ? `<div class="h6-kv"><span>Monitoring</span><b>${esc(cad.monitor)}</b></div>` : '');
  return h6Card('Schedule', rows, { tip: 'When it scores, and how far it is through its retrain and re-validation cycles. The bar fills from the last date to the next.' });
}
function h6MLimits(r) {
  const c = r.c;
  const xs = (c.limits || []).length ? c.limits : (c.caveats || []);
  if (!xs.length) return '';
  const n = Number(c.limits_n) || xs.length, shown = xs.slice(0, 3);
  return h6Card('Limitations', `<ul class="h6-lims">${shown.map(x => `<li title="${esc(x)}">${esc(x)}</li>`).join('')}</ul>`,
    { more: [h6Href(r.id, 'development'), n > shown.length ? `All ${n}` : 'Details'] });
}
function h6MVersions(r) {
  const c = r.c, h = r.h;
  const vs = Array.isArray(c.versions) ? c.versions : [];
  if (!vs.length) return '';
  const last = vs[vs.length - 1];
  const dots = vs.slice(-6).map((v, i, a) => `<li class="${i === a.length - 1 ? 'cur' : ''}"${h6TipAttr(`${v.v} · ${v.date || ''}\n${v.summary || ''}`, true)}>` +
    `<i></i><b>${esc(v.v || '')}</b><small>${esc(h6D(v.date, true))}</small></li>`).join('');
  return h6Card('Versions', `<ol class="h6-tl">${dots}</ol>` +
    (last.summary ? `<p class="h6-clip3" title="${esc(last.summary)}"><b>${esc(last.v || '')}</b> — ${esc(last.summary)}</p>` : '') +
    (h.chg ? `<div class="h6-flag h6-t-warn">${esc(h.chg.v || '')} shipped ${esc(h6D(h.chg.date, true))}, after the last validation (${esc(h6D(h.lv, true))})</div>` : ''),
    { more: [h6Href(r.id, 'versions'), vs.length > 1 ? `All ${vs.length}` : 'Details'] });
}
function h6MLineage(r) {
  const c = r.c, h = r.h;
  const up = Array.isArray(h.fed_by) ? h.fed_by : [], dn = Array.isArray(h.feeds) ? h.feeds : [];
  const src = Array.isArray(c.sources) ? c.sources : [];
  if (!up.length && !dn.length && !src.length) return '';
  const ids = xs => xs.length ? xs.map(id => h6IdHtml(id, 'h6-id-s')).join('') : '<span class="h6-dim">none declared</span>';
  const reach = Array.isArray(h.reach) ? h.reach : [];
  return h6Card('Depends on · feeds',
    `<div class="h6-lin"><div><small>Fed by</small><span>${ids(up)}</span></div><i>→</i><div class="me"><small>This</small><span><span class="h6-idp">${esc(r.id)}</span></span></div>` +
      `<i>→</i><div><small>Feeds</small><span>${ids(dn)}</span></div></div>` +
    (reach.length > dn.length ? `<div class="h6-dim">Reaches ${h6Plural(reach.length, 'model')} downstream in all.</div>` : '') +
    (src.length ? `<div class="h6-srcs"><small>Data sources</small>${src.slice(0, 4).map(s =>
      `<span class="h6-src" title="${esc(s.name || '')}">${esc(s.name || '')}${s.pit === true ? '<em class="ok">PIT</em>' : s.pit === false ? '<em class="no">not PIT</em>' : ''}</span>`).join('')}` +
      (src.length > 4 ? `<span class="h6-dim">+${src.length - 4}</span>` : '') + `</div>` : ''),
    { more: [h6Href(r.id, 'development'), 'Data'], tip: 'What this entry reads and what reads it. PIT = point-in-time data (no look-ahead).' });
}
function h6MClass(r) {
  const c = r.c, h = r.h;
  const tests = c.tests && typeof c.tests === 'object' ? c.tests : {};
  const names = [['complex', 'T0 more than arithmetic'], ['estimates_unknown', 'T1 estimates an unknown'], ['theory_assumptions', 'T2 theory or fitted numbers'],
    ['decision_use', 'T3 changes a decision'], ['fitted_to_data', 'fitted to data']];
  const chips = names.filter(([k]) => !isNil(tests[k])).map(([k, label]) =>
    `<span class="h6-test ${tests[k] ? 'ok' : 'no'}">${tests[k] ? '✓' : '✕'} ${esc(label)}</span>`).join('');
  return h6Card('Class and tier',
    `<div class="h6-row">${h6TierHtml(h.tier)}<b>${esc(c.class_label || h.sub || '')}</b></div>` +
    `<div class="h6-kv"><span>Materiality</span><b>${esc(c.materiality || '—')}</b></div><div class="h6-kv"><span>Complexity</span><b>${esc(c.complexity || '—')}</b></div>` +
    (chips ? `<div class="h6-tests">${chips}</div>` : '') +
    (c.class_why ? `<p class="h6-clip3 h6-dim" title="${esc(c.class_why)}">${esc(c.class_why)}</p>` : ''),
    { more: ['#mrm/policy', 'Policy'] });
}

/* ═══════════════════════════════ DETAIL TABS — fold the long text ═══════════════════════════════
   app.js prints every narrative section in full. After a detail tab paints, any block
   taller than a few lines is folded, with its own "Show more". */
function h6ModelAfter() {
  if (MRM.view !== 'model' || MRM.sub === 'summary') return;
  document.querySelectorAll('#table-wrap .h6-detail .mrm-block').forEach(b => {
    const body = b.querySelector('.mrm-block-b');
    if (!body || b.classList.contains('h6-clampable') || body.scrollHeight <= 150) return;
    b.classList.add('h6-clampable');
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'h6-lnk h6-more-btn';
    btn.dataset.h6More = 'Show more';
    btn.textContent = 'Show more';
    b.appendChild(btn);
  });
  /* the Outputs table prints each pick's full reason — five lines a row on some models.
     Two lines, with the whole text on the hover (a [data-tip] element is also inert to
     app.js's row click, so reading it never toggles the shortlist). */
  document.querySelectorAll('#table-wrap .h6-detail td.mrm-thesis').forEach(td => {
    if (td.firstElementChild && td.firstElementChild.classList.contains('h6-thesis')) return;
    const full = td.textContent || '';
    if (full.length < 120) return;
    const div = document.createElement('div');
    div.className = 'h6-thesis';
    div.dataset.tip = full;
    div.textContent = full;
    td.textContent = '';
    td.appendChild(div);
  });
}
