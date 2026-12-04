/* mrm6_pages.js — MODEL HUB v6, PAGES (2026-09-30): Home, Outputs, the Models and
   Tools summary tables, Decisions and Policy — and, since 2026-10-07, the Scorecard
   (every model on one page, as cards; last section). Functions only — mrm6_core.js (loaded
   last) installs the layer and calls these by name. Every page paints from
   mrm_hub.json + mrm_cards.json (see the core file's header); the long text a page
   used to print now sits behind a click, a hover or a "Show more". */
'use strict';

/* ═══════════════════════════════ OUTPUT CARD (Home + Outputs) ═══════════════════════════════
   One card answers, for one entry: how often does it run, when did it last publish, is
   that on time, what does it like right now, how far can it be trusted, and where do I
   open it. `mini` is the compact form for entries whose output is a column or a board
   on a Cockpit tab rather than a list of names. */
function h6OutCard(r, opt) {
  const c = r.c, h = r.h, o = c.out;
  const mini = !o;
  const late = !!h.stale;
  const head = `<header class="h6-oc-h">${h6PinBtn(r.id)}<a class="h6-oc-nm" href="${h6Href(r.id)}">` +
    `<span class="h6-id">${esc(r.id)}</span><b>${esc(c.name || '')}</b></a>${h6FreqHtml(c.freq)}</header>`;
  const what = c.output ? `<p class="h6-oc-what">${esc(c.output)}</p>` : '';
  const btn = (href, label, primary) => `<a class="h6-btn${primary ? ' h6-btn-p' : ''}" href="${esc(href)}">${esc(label)} →</a>`;
  const surf = c.surface || {};
  const onHub = surf.tab === 'Model Hub';
  const tabBtn = h6Hash(surf.href, '') && !onHub ? btn(h6Hash(surf.href, ''), 'Open ' + h6SurfaceTab(r), mini) : '';
  if (mini) {
    return `<article class="h6-oc h6-oc-mini">${head}${what}` +
      `<div class="h6-oc-on">${h6RateHtml(r)}<span class="h6-clip1" title="${esc(surf.label || '')}"><span class="h6-dim">on</span> ${esc(surf.label || '—')}</span></div>` +
      `<footer class="h6-oc-f">${tabBtn}<a class="h6-lnk" href="${h6Href(r.id)}">Summary</a></footer></article>`;
  }
  const n = Number(o.n) || 0;
  const age = h6Rel(o.as_of);
  const meta = `<div class="h6-oc-meta"><span>as of <b>${esc(h6D(o.as_of))}</b>${age && age !== 'today' ? ` <span class="h6-dim">${esc(age)}</span>` : ''}</span>${h6FreshHtml(r)}` +
    `<span class="h6-dim">${h6Plural(n, 'pick')}</span>${h6RateHtml(r)}</div>`;
  const fwd = h.fwd ? `<div class="h6-oc-fwd">${h6VintMini(c.vintages)}${h6FwdHtml(h.fwd)}</div>` : '';
  return `<article class="h6-oc${late ? ' h6-oc-late' : ''}">${head}${what}${meta}${h6PicksHtml(o, (opt && opt.picks) || 8)}${h6NewHtml(o, 5)}${fwd}` +
    `<footer class="h6-oc-f">${btn(h6Href(r.id, 'outputs'), n > 8 ? `All ${fmtInt(n)} picks` : 'Open the list', true)}${tabBtn}` +
    `<a class="h6-lnk" href="${h6Href(r.id)}">Summary</a></footer></article>`;
}
/* what is new in the list on screen against the list published before it (both from the
   card feed: a set difference of two published lists) */
function h6NewHtml(o, max) {
  if (!o || !o.prev || isNil(o.new_n)) return '';
  if (!o.new_n) {
    return `<div class="h6-new"><span class="h6-dim">${o.dropped_n ? `no new name since ${esc(h6D(o.prev))} · ${fmtInt(o.dropped_n)} dropped`
      : `same names as ${esc(h6D(o.prev))}`}</span></div>`;
  }
  const names = Array.isArray(o.new) ? o.new : [];
  const n = Math.min(max || 6, names.length), rest = o.new_n - n;
  return `<div class="h6-new"${h6TipAttr(`Names in this list that were not in the list of ${o.prev}.` + (o.dropped_n ? ` ${o.dropped_n} names from that list are gone.` : ''))}>` +
    `<span class="h6-new-k"><b>${fmtInt(o.new_n)} new</b> since ${esc(h6D(o.prev))}</span>` +
    names.slice(0, n).map(s => h6TkHtml({ s })).join('') + (rest > 0 ? `<span class="h6-picks-more">+${fmtInt(rest)}</span>` : '') + `</div>`;
}
/* a row of tiny bars, one per scored vintage, above or below a zero line — the shape of
   the forward record; the numbers are beside it and on the entry's page */
function h6VintMini(vs, opt) {
  const o = opt || {};
  const v = (Array.isArray(vs) ? vs : []).filter(x => x && typeof x.excess === 'number').slice(-(o.max || 12));
  if (v.length < 2) return '';
  const W = o.w || 5, G = o.g || 2, Hh = o.h || 22, mid = Hh / 2;
  const mx = Math.max(...v.map(x => Math.abs(x.excess)), 0.01);
  const bars = v.map((x, i) => {
    const hgt = Math.max(1.5, (Math.abs(x.excess) / mx) * (mid - 1));
    return `<rect x="${i * (W + G)}" y="${(x.excess >= 0 ? mid - hgt : mid).toFixed(1)}" width="${W}" height="${hgt.toFixed(1)}" rx="1.5" class="${x.excess >= 0 ? 'up' : 'dn'}"/>`;
  }).join('');
  const w = v.length * (W + G) - G;
  return `<svg class="h6-vmini" width="${w}" height="${Hh}" viewBox="0 0 ${w} ${Hh}" aria-hidden="true">${bars}` +
    `<line x1="0" x2="${w}" y1="${mid}" y2="${mid}" class="ax"/></svg>`;
}
function h6OutSort(rows) {
  const fo = k => { const i = H6.FREQ_ORDER.indexOf(k); return i < 0 ? 99 : i; };
  const pins = h6Pins();
  const po = id => { const i = pins.indexOf(id); return i < 0 ? 999 : i; };          // pinned first, in the order they were pinned
  return rows.slice().sort((a, b) =>
    (po(a.id) - po(b.id)) ||
    (fo(a.c.freq && a.c.freq.scoring) - fo(b.c.freq && b.c.freq.scoring)) ||
    a.id.localeCompare(b.id));
}

/* ═══════════════════════════════ HOME ═══════════════════════════════ */

function h6HomeHtml() {
  const d = h6Hub();
  return `<div class="h6-page h6-home">` +
    (typeof mrmhBannerHtml === 'function' ? mrmhBannerHtml() : '') +
    h6HomeCall(d) +
    h6Sec('Your outputs', `<div class="h6-pinrow" id="h6-pins">${h6HomePinsInner()}</div>`,
      { hint: '★ pin any model to keep its latest output here', right: `<a class="h6-lnk" href="#mrm/outputs">All outputs →</a>` }) +
    h6Sec('Health of the estate', `<div class="h6-tiles">${h6HomeTiles(d)}</div>`) +
    `<div class="h6-g2">${h6HomeNext(d)}${h6HomeRuns()}</div>` +
    `<div class="h6-g2">${h6HomeMix(d)}${h6HomeMatrix(d)}</div>` +
    h6HomeBlind(d) + `</div>`;
}
/* the call: how many need action, the one to start with, and the decisions waiting */
function h6HomeCall(d) {
  const c = d.counts || {}, acts = Array.isArray(d.actions) ? d.actions : [];
  const need = Number(c.needs_models) || 0;
  const first = acts.find(a => (a.sev === 'red' || a.sev === 'amber') && (a.ids || []).length);
  const tone = h6Tone(d.home_dot) === 'bad' ? 'bad' : need ? 'warn' : 'good';
  const lead = need ? `${fmtInt(need)} of ${fmtInt(c.models)} models need action`
    : `Nothing needs action across ${fmtInt(c.models)} models and ${fmtInt(c.tools)} tools`;
  const bits = [];
  if (first) bits.push(`Start with ${(first.ids || []).slice(0, 3).map(id => h6IdHtml(id)).join(', ')} — ${esc(String(first.title || '').replace(/^./, ch => ch.toLowerCase()))}.`);
  if (c.decisions_open) bits.push(`<a class="h6-lnk" href="#mrm/decisions">${h6Plural(c.decisions_open, 'decision')}</a> wait on you.`);
  return h6Call(tone, esc(lead), bits.join(' '),
    need ? `<a class="h6-btn" href="#mrm/models/attn">See all ${fmtInt(need)} →</a>` : '');
}
function h6HomePinsInner() {
  const rows = h6Pins().map(h6Row).filter(Boolean);
  const pinned = rows.length ? rows.map(r => h6OutCard(r, { picks: 8 })).join('')
    : `<div class="h6-empty h6-oc">Nothing pinned. Press ☆ on a list on the right, or on any card on the ` +
      `<a class="h6-lnk" href="#mrm/outputs">Outputs</a> board, and its latest output stays here.</div>`;
  return pinned + h6HomeOthers();
}
/* every OTHER ranked list, one line each, so any list is one click from Home */
function h6HomeOthers() {
  const rows = h6OutSort(h6Rows().filter(r => r.c.out && !h6IsPinned(r.id)));
  if (!rows.length) return '';
  const line = r => `<div class="h6-orow" data-h6-go="${h6Href(r.id, 'outputs')}" title="Open ${esc(r.id)}'s list">${h6PinBtn(r.id)}` +
    `<span class="h6-idp">${esc(r.id)}</span><b>${esc(r.c.name || '')}</b>${h6FreqHtml(r.c.freq, { tip: false })}` +
    `<span class="h6-orow-d">${esc(h6D(r.c.out.as_of))}</span>${h6FreshHtml(r) || '<span></span>'}${h6RateHtml(r)}</div>`;
  return `<section class="h6-card h6-others"><header class="h6-card-h"><span class="h6-card-t">Other lists</span>` +
    `<span class="h6-card-u">${rows.length} more models publish names</span></header><div class="h6-card-b h6-orows">${rows.map(line).join('')}</div></section>`;
}
function h6HomeTiles(d) {
  return (typeof h6ScHomeTile === 'function' ? h6ScHomeTile() : '') + (Array.isArray(d.kri) ? d.kri : []).map(k => {
    const tone = h6Tone(k.sev);
    const val = isNil(k.value) ? '<span class="h6-dim">—</span>'
      : `${fmtInt(k.value)}${isNil(k.denom) ? '' : `<small> / ${fmtInt(k.denom)}</small>`}`;
    const sp = Array.isArray(k.spark) ? k.spark.filter(x => typeof x === 'number' && isFinite(x)) : [];
    const fig = (!isNil(k.value) && Number(k.denom) > 0) ? h6Meter(k.value / k.denom, tone && tone !== 'mute' ? tone : 'info')
      : sp.length >= 7 ? h6Spark(sp) : '';
    return h6Tile(k.label || k.key || '', val, h6IdsPlain(k.sub || ''),
      { tone: tone === 'mute' ? '' : tone, href: h6Hash(k.href), tip: k.tip, fig });
  }).join('');
}
function h6HomeNext(d) {
  const acts = Array.isArray(d.actions) ? d.actions : [];
  const all = MRM.h6.actsAll;
  const shown = all ? acts : acts.slice(0, H6.VISIBLE_ACTS);
  const body = shown.length ? shown.map(a => {
    const ids = (a.ids || []).filter(Boolean);
    const tip = [a.detail, (a.clauses || []).join(' · '), a.action].filter(Boolean).join('\n');
    return `<a class="h6-act" href="${esc(h6Hash(a.href))}"${h6TipAttr(tip, true)}>${h6DotHtml(a.sev) || '<i class="h6-dot h6-t-mute"></i>'}` +
      `<span class="h6-act-ids">${ids.length ? ids.slice(0, 3).map(id => `<span class="h6-idp">${esc(id)}</span>`).join('') +
        (ids.length > 3 ? `<span class="h6-dim">+${ids.length - 3}</span>` : '') : '<span class="h6-dim">estate</span>'}</span>` +
      `<span class="h6-act-t"><b>${h6IdsPlain(a.title || '')}</b>${a.action ? `<small>${h6IdsPlain(a.action)}</small>` : ''}</span>` +
      `<span class="h6-act-age">${isNil(a.age_days) ? '' : `${fmtInt(a.age_days)} d`}</span><span class="h6-act-go" aria-hidden="true">→</span></a>`;
  }).join('') : `<div class="h6-empty">Nothing to do — no open action on any entry.</div>`;
  const more = acts.length > H6.VISIBLE_ACTS
    ? `<button type="button" class="h6-lnk h6-more-btn" data-h6-acts="1">${all ? 'Show fewer' : `Show all ${acts.length}`}</button>` : '';
  return h6Card('Do next', `<div class="h6-acts">${body}</div>${more}`,
    { tip: 'Ranked by how bad (red, then amber, then grey), then by kind, tier and age. Hover a row for the detail; click it to go there.' });
}
/* the rhythm of the estate: every entry under its scoring cadence, marked where its
   dated list is on time or late */
function h6HomeRuns() {
  const rows = h6Rows();
  const body = H6.FREQ_ORDER.map(k => {
    const xs = rows.filter(r => String((r.c.freq && r.c.freq.scoring) || 'n/a') === k);
    if (!xs.length) return '';
    const chips = xs.map(r => {
      const st = r.h.stale, fr = r.h.fresh;
      const tip = [`${r.id} — ${r.c.name || ''}`, r.c.freq && r.c.freq.note,
        st ? `Last list ${st.as_of || '—'} · ${isNil(st.behind) ? 'late' : st.behind + ' sessions late'}` : fr && fr.as_of ? `Last list ${fr.as_of} · on time` : ''].filter(Boolean).join('\n');
      const nm = xs.length <= 4 && r.c.name ? `<span>${esc(r.c.name)}</span>` : '';
      return `<a class="h6-runid${st ? ' late' : fr && fr.as_of ? ' ok' : ''}${h6IsTool(r) ? ' tool' : ''}" href="${h6Href(r.id)}"${h6TipAttr(tip, true)}>${esc(r.id)}${nm}</a>`;
    }).join('');
    return `<div class="h6-run"><span class="h6-run-k">${h6FreqHtml({ scoring: k }, { tip: false })}<b>${xs.length}</b></span>` +
      `<span class="h6-run-ids">${chips}</span></div>`;
  }).join('');
  const legend = `<div class="h6-legend"><span><i class="h6-dot h6-t-good"></i>dated list on time</span>` +
    `<span><i class="h6-dot h6-t-warn"></i>list late</span><span class="h6-dim">plain = shows on a Cockpit tab · dashed = tool</span></div>`;
  return h6Card('When models run', body + legend,
    { tip: 'Every entry under its scoring cadence, as its card records it. Hover an id for when it runs and its last dated list; click to open it.' });
}
/* trust by tier: one bar per tier, split by validation rating; tools ride at the end */
function h6HomeMix(d) {
  const tr = d.tier_rating || {};
  const rows = Array.isArray(tr.rows) ? tr.rows : [];
  const slug = tr.slug || {};
  const max = Math.max(1, ...rows.map(r => Number(r.total) || 0));
  const legend = H6.RATE_ORDER.map(k => `<span><i class="h6-sw h6-seg-${H6.RATE[k][0]}"></i>${esc(k)}</span>`).join('') +
    `<span><i class="h6-sw h6-seg-tools"></i>tools</span>`;
  const body = rows.map(r => {
    const segs = H6.RATE_ORDER.map(k => ({ n: (r.counts || {})[k] || 0, cls: 'h6-seg-' + H6.RATE[k][0], label: `Tier ${r.tier} · ${k}`,
      href: `#mrm/models/t${r.tier}-${slug[k] || H6.RATE[k][0]}` }));
    const nt = (r.tools || []).length;
    if (nt) segs.push({ n: nt, cls: 'h6-seg-tools', label: `Tier ${r.tier} · tools`, href: `#mrm/tools/t${r.tier}` });
    return `<div class="h6-mix"><span class="h6-mix-k"${h6TipAttr(r.obligation ? `Tier ${r.tier} obligation: ${r.obligation}` : '')}>${h6TierHtml(r.tier)}</span>` +
      h6Stack(segs, max, { minLabel: 7 }) + `<span class="h6-mix-n">${fmtInt(r.total)}</span></div>`;
  }).join('');
  return h6Card('Trust by tier', `<div class="h6-legend h6-legend-top">${legend}</div>${body}`,
    { tip: 'How many entries sit in each tier and how far each can be trusted. Tier 1 carries the heaviest obligations. Click a segment for its rows.' });
}
function h6HomeMatrix(d) {
  const p = d.policy || {}, mx = d.matrix || {}, tm = p.tier_matrix || {};
  const mats = p.materiality_levels || ['High', 'Medium', 'Low'], cxs = p.complexity_levels || ['High', 'Medium', 'Low'];
  const href = d.matrix_href || {};
  const cell = (m, c) => {
    const key = `${m}|${c}`, ids = Array.isArray(mx[key]) ? mx[key] : [];
    const models = ids.filter(id => !/^T-/.test(id)), tools = ids.filter(id => /^T-/.test(id));
    const t = Number.isInteger(Number(tm[key])) ? Number(tm[key]) : '';
    const mm = /(mx-[a-z]{2})$/.exec(h6Hash(href[key], ''));
    const slug = mm ? mm[1] : '';                       // the cell's chip id — the same id filters either list
    const n = models.length;
    return `<td class="h6-mx${ids.length ? '' : ' h6-mx-0'} h6-mx-t${t}"><span class="h6-mx-h"><span class="h6-mx-tier">T${t}</span>` +
      (n ? (slug ? `<a class="h6-mx-n" href="#mrm/models/${slug}">${n}</a>` : `<b class="h6-mx-n">${n}</b>`) : '') + `</span>` +
      `<span class="h6-mx-ids">${models.slice(0, 8).map(id => h6IdHtml(id, 'h6-id-s')).join('')}` +
      (tools.length ? (slug ? `<a class="h6-mx-tools" href="#mrm/tools/${slug}"${h6TipAttr(tools.join(', '))}>+${tools.length} tool${tools.length === 1 ? '' : 's'}</a>`
        : `<span class="h6-dim"${h6TipAttr(tools.join(', '))}>+${tools.length} tool${tools.length === 1 ? '' : 's'}</span>`) : '') + `</span></td>`;
  };
  const tbl = `<table class="h6-matrix"><thead><tr><th></th>${cxs.map(c => `<th>${esc(c)} complexity</th>`).join('')}</tr></thead><tbody>` +
    mats.map(m => `<tr><th>${esc(m)}<small>materiality</small></th>${cxs.map(c => cell(m, c)).join('')}</tr>`).join('') + `</tbody></table>`;
  return h6Card('Where the risk sits', tbl,
    { tip: 'Tier = materiality × complexity (policy §3). Each cell lists the models that land there; a tier-1 cell is where a wrong number costs the most.' });
}
function h6HomeBlind(d) {
  const b = Array.isArray(d.blind_spots) ? d.blind_spots.filter(Boolean) : [];
  if (!b.length) return '';
  return `<details class="h6-fold" data-h6-d="blind"><summary>What this page cannot see yet <b>${b.length}</b></summary>` +
    `<ul class="h6-ul">${b.map(x => `<li>${h6IdsInText(x)}</li>`).join('')}</ul></details>`;
}

/* ═══════════════════════════════ OUTPUTS ═══════════════════════════════ */

function h6OutputsHtml() {
  const rows = h6Rows();
  const lists = rows.filter(r => r.c.out);
  const late = lists.filter(r => r.h.stale);
  const lead = `${h6Plural(lists.length, 'ranked list')} — ${fmtInt(lists.length - late.length)} on time` +
    (late.length ? `, ${fmtInt(late.length)} late` : '');
  const sameDay = late.every(r => r.h.stale.as_of === late[0].h.stale.as_of);
  const lateTxt = sameDay ? `${late.map(r => h6IdHtml(r.id)).join(', ')} (last list ${esc(h6D(late.length ? late[0].h.stale.as_of : ''))})`
    : late.map(r => `${h6IdHtml(r.id)} (${esc(h6D(r.h.stale.as_of))})`).join(', ');
  const rest = (late.length ? `Late: ${lateTxt}. ` : '') +
    `The other ${fmtInt(rows.length - lists.length)} entries show their output on a Cockpit tab.`;
  return `<div class="h6-page h6-outputs">` + h6Call(late.length ? 'warn' : 'good', esc(lead), rest) +
    `<div id="h6-outbody">${h6OutputsInner()}</div></div>`;
}
function h6OutputsInner() {
  const s = MRM.h6.out, all = h6Rows();
  const kinds = [['all', 'All', all.length], ['lists', 'Ranked lists', all.filter(r => r.c.out).length],
    ['tabs', 'On a Cockpit tab', all.filter(r => !r.c.out).length], ['pins', '★ Pinned', all.filter(r => h6IsPinned(r.id)).length]];
  const inKind = r => s.kind === 'lists' ? !!r.c.out : s.kind === 'tabs' ? !r.c.out : s.kind === 'pins' ? h6IsPinned(r.id) : true;
  const pool = all.filter(inKind);
  const fk = r => String((r.c.freq && r.c.freq.scoring) || 'n/a');
  const freqChips = H6.FREQ_ORDER.map(k => [k, pool.filter(r => fk(r) === k).length]).filter(x => x[1]);
  const rows = h6OutSort(pool.filter(r => !s.freq || fk(r) === s.freq));
  const bar = `<div class="h6-bar"><span class="h6-segctl">${kinds.map(([k, label, n]) =>
      `<button type="button" class="${s.kind === k ? 'on' : ''}" data-h6-kind="${k}">${esc(label)}<b>${fmtInt(n)}</b></button>`).join('')}</span>` +
    `<span class="h6-bar-l">Runs</span>${freqChips.map(([k, n]) =>
      `<button type="button" class="h6-fchip${s.freq === k ? ' on' : ''}" data-h6-freq="${k}" data-h6-seg="outputs">${h6FreqHtml({ scoring: k }, { tip: false })}<b>${n}</b></button>`).join('')}</div>`;
  const lists = rows.filter(r => r.c.out), tabs = rows.filter(r => !r.c.out);
  const grid = (xs, cls) => `<div class="h6-ocards${cls ? ' ' + cls : ''}">${xs.map(r => h6OutCard(r)).join('')}</div>`;
  const body = (lists.length ? h6Sec('Ranked lists — open the names here', grid(lists), { n: lists.length }) : '') +
    (tabs.length ? h6Sec('Shown on a Cockpit tab', grid(tabs, 'h6-ocards-mini'), { n: tabs.length,
      hint: 'a column, a board or a read on its own tab — the button goes there' }) : '') ||
    `<div class="h6-empty">Nothing matches these filters.</div>`;
  return bar + body;
}
function h6OutputsRefresh() {
  const el = document.getElementById('h6-outbody');
  if (el) el.innerHTML = h6OutputsInner();
}

/* ═══════════════════════════════ MODELS / TOOLS — the summary tables ═══════════════════════════════
   One line of facts per entry and nothing else; the row is the way in. Columns are a
   [key, header, tooltip] list per segment; every cell renderer is in H6_CELL. */
const H6_COLS = {
  models: [['pin', '', ''], ['name', 'Model', 'What it is, its tier, and the question it answers'],
    ['freq', 'Runs', 'Scoring cadence, and when it runs'], ['out', 'Latest output', 'Its newest list, or the Cockpit tab that shows it'],
    ['trust', 'Trust', 'The independent validation rating, and beneath it the live forward record where a list exists'],
    ['needs', 'Needs you', 'The most urgent open item; hover for all of them'], ['cmp', '', 'Tick two to four to compare']],
  tools: [['pin', '', ''], ['name', 'Tool', 'What it is, its kind, and what it produces'],
    ['freq', 'Runs', 'Cadence, and when it runs'], ['surf', 'Shows on', 'The Cockpit tab that shows it'],
    ['feeds', 'Feeds', 'The models that read it directly; hover for everything downstream'],
    ['review', 'Review', 'A tool is reviewed for correctness, not validated'], ['needs', 'Needs you', ''], ['cmp', '', '']],
};
const H6_CELL = {
  pin: r => `<td class="h6-c-pin">${h6PinBtn(r.id)}</td>`,
  /* identity in one cell: id + name, then the small facts that used to be columns of
     their own (tier; the stage only when it is not the usual "in production"; a tool's kind) */
  name: r => {
    const stg = r.h.status_kind || r.c.stage;
    const extra = h6TierHtml(r.h.tier) + (h6IsTool(r) ? `<span class="h6-stage h6-t-mute">${esc(r.c.kind || 'tool')}</span>`
      : stg && stg !== 'production' ? h6StageHtml(r) : '');
    return `<td class="h6-c-name"><span class="h6-nm-l"><a class="h6-nm" href="${h6Href(r.id)}"><span class="h6-id">${esc(r.id)}</span><b>${esc(r.c.name || '')}</b></a>${extra}</span>` +
      `<span class="h6-sub"${h6TipAttr(r.c.problem || '')}>${esc(r.c.problem || r.c.output || '')}</span></td>`;
  },
  freq: r => `<td class="h6-c-freq">${h6FreqHtml(r.c.freq)}<span class="h6-sub"${h6TipAttr((r.c.freq && r.c.freq.note) || '')}>${esc((r.c.freq && r.c.freq.note) || '')}</span></td>`,
  out: r => {
    const o = r.c.out;
    if (!o) return `<td class="h6-c-out"><span class="h6-out-1 h6-dim">${esc(r.c.output || '')}</span><span class="h6-sub">${h6SurfaceHtml(r, 'on')}</span></td>`;
    return `<td class="h6-c-out"><span class="h6-out-1">as of <b>${esc(h6D(o.as_of))}</b>${h6FreshHtml(r)}</span>${h6PicksHtml(o, 4)}</td>`;
  },
  trust: r => `<td class="h6-c-trust">${h6RateHtml(r)}<span class="h6-sub">${r.h.fwd ? h6FwdHtml(r.h.fwd)
    : r.h.lv ? `${h6LvWord(r)} ${esc(h6D(r.h.lv, true))}` : ''}</span></td>`,
  needs: r => `<td class="h6-c-needs">${h6NeedsHtml(r)}</td>`,
  surf: r => `<td class="h6-c-surf">${h6SurfaceHtml(r)}</td>`,
  feeds: r => {
    const f = Array.isArray(r.h.feeds) ? r.h.feeds : [], reach = Array.isArray(r.h.reach) ? r.h.reach : [];
    if (!f.length) return `<td><span class="h6-dim">none declared</span></td>`;
    return `<td class="h6-c-feeds">${f.slice(0, 4).map(id => h6IdHtml(id, 'h6-id-s')).join('')}` +
      (f.length > 4 ? `<span class="h6-dim">+${f.length - 4}</span>` : '') +
      (reach.length > f.length ? `<span class="h6-sub"${h6TipAttr('Everything downstream: ' + reach.join(', '))}>reaches ${reach.length} models</span>` : '') + `</td>`;
  },
  review: r => {
    const tf = r.h.tool_findings || r.h.raised || {};
    const bits = [['H', 'High'], ['M', 'Med'], ['L', 'Low']].filter(([k]) => tf[k]).map(([k, l]) => `${tf[k]} ${l}`).join(' · ');
    return `<td class="h6-c-rev">${h6RateHtml(r)}<span class="h6-sub">${r.h.lv ? esc(h6D(r.h.lv, true)) : 'no date'}${bits ? ` · ${esc(bits)}` : ''}</span></td>`;
  },
  cmp: r => `<td class="h6-c-cmp"><input type="checkbox" data-h6-cmp="${esc(r.id)}"${MRM.compare.includes(r.id) ? ' checked' : ''} ` +
    `title="Tick two to four entries, then press Compare" aria-label="Compare ${esc(r.id)}"></td>`,
};
/* sort keys: a number or a string per column; null sorts last either way */
const H6_SORT = {
  name: r => r.id,
  freq: r => { const i = H6.FREQ_ORDER.indexOf((r.c.freq && r.c.freq.scoring) || 'n/a'); return i < 0 ? 99 : i; },
  out: r => (r.c.out && r.c.out.as_of) || null,
  trust: r => { const i = H6.RATE_ORDER.indexOf(r.h.rc); return i < 0 ? null : i; },
  needs: r => (isNil(r.h.attn) ? null : Number(r.h.attn)),
  surf: r => (r.c.surface && r.c.surface.label) || null,
  feeds: r => -((r.h.reach || []).length),
  review: r => r.h.lv || null,
};
function h6ListRows(seg) {
  const st = MRM.h6.list[seg];
  let rows = h6Rows().filter(r => h6IsTool(r) === (seg === 'tools'));
  const total = rows.length;
  if (st.chip === 'pins') rows = rows.filter(r => h6IsPinned(r.id));
  else if (st.chip === 'picks') rows = rows.filter(r => r.c.out);
  else if (st.chip) rows = rows.filter(r => Array.isArray(r.h.chips) && r.h.chips.includes(st.chip));
  if (st.freq) rows = rows.filter(r => String((r.c.freq && r.c.freq.scoring) || 'n/a') === st.freq);
  const q = String(st.q || '').trim().toLowerCase();
  if (q) {
    rows = rows.filter(r => [r.id, r.c.name, r.c.problem, r.c.method_name, r.c.output, r.c.kind, r.c.surface && r.c.surface.label,
      r.c.freq && r.c.freq.label, r.h.rc, r.h.needs_text, (r.c.out && r.c.out.top || []).map(p => p.s).join(' ')]
      .filter(Boolean).join(' ').toLowerCase().includes(q));
  }
  const attn = r => (isNil(r.h.attn) ? 9999 : Number(r.h.attn));
  if (st.sort && H6_SORT[st.sort.k]) {
    const f = H6_SORT[st.sort.k], dir = st.sort.dir;
    rows = rows.slice().sort((a, b) => {
      const x = f(a), y = f(b);
      if (x === null || y === null) return (x === null) - (y === null) || a.id.localeCompare(b.id);
      return (x < y ? -1 : x > y ? 1 : 0) * dir || a.id.localeCompare(b.id);
    });
  } else {
    rows = rows.slice().sort((a, b) => attn(a) - attn(b) || a.id.localeCompare(b.id));   // most urgent first
  }
  return { rows, total };
}
function h6ListGroups(seg, rows) {
  const st = MRM.h6.list[seg];
  if (st.sort || st.group === 'none') return [['', rows]];
  const by = (keyOf, order, labelOf) => {
    const groups = order.map(k => [labelOf(k), rows.filter(r => keyOf(r) === k)]).filter(g => g[1].length);
    const rest = rows.filter(r => !order.includes(keyOf(r)));
    if (rest.length) groups.push(['Other', rest]);
    return groups;
  };
  if (st.group === 'cadence') return by(r => String((r.c.freq && r.c.freq.scoring) || 'n/a'), H6.FREQ_ORDER, k => (H6.FREQ[k] || [k])[0]);
  if (st.group === 'tier') return by(r => String(r.h.tier), ['1', '2', '3', '4', 'null', 'undefined'], k => (/^\d$/.test(k) ? `Tier ${k}` : 'No tier'));
  return by(r => r.h.status_kind || r.c.stage || 'other', H6.STAGE_ORDER, k => (H6.STAGE[k] || [k])[0]);
}
function h6ListHead(seg) {
  const d = h6Hub(), st = MRM.h6.list[seg];
  const mine = h6Rows().filter(r => h6IsTool(r) === (seg === 'tools'));
  const defs = ((d.chips || {})[seg] || []);
  const base = `#mrm/${seg}`;
  const chip = (id, label, n, tip) => `<a class="h6-chip${st.chip === id ? ' on' : ''}" href="${st.chip === id || !id ? base : base + '/' + encodeURIComponent(id)}"` +
    `${h6TipAttr(tip)}>${esc(label)}<b>${fmtInt(n)}</b></a>`;
  let chips = `<a class="h6-chip${st.chip ? '' : ' on'}" href="${base}">All<b>${mine.length}</b></a>` +
    defs.filter(c => c.visible).map(c => chip(c.id, c.label, c.n, c.tip)).join('');
  if (seg === 'models') chips += chip('picks', 'Publishes a list', mine.filter(r => r.c.out).length, 'Models that publish a ranked list of names');
  const nPin = mine.filter(r => h6IsPinned(r.id)).length;
  if (nPin) chips += chip('pins', '★ Pinned', nPin, 'The entries you pinned');
  /* a chip that arrived from a link elsewhere (a tier cell, a health tile) and is not one of the visible ones */
  const act = st.chip && !['pins', 'picks'].includes(st.chip) ? defs.find(c => c.id === st.chip && !c.visible) : null;
  if (act) chips += `<a class="h6-chip on" href="${base}"${h6TipAttr(act.tip)}>${esc(act.label)}<b>${fmtInt(act.n)}</b><span class="x">✕</span></a>`;
  else if (st.chip && !['pins', 'picks'].includes(st.chip) && !defs.some(c => c.id === st.chip)) {
    chips += `<a class="h6-chip on" href="${base}">unknown filter “${esc(st.chip)}”<b>0</b><span class="x">✕</span></a>`;
  }
  /* the same entries as cards, one click away */
  const sc = typeof h6ScoreHtml === 'function' ? `<a class="h6-chip h6-chip-sc" href="#mrm/scorecard/${seg === 'tools' ? 'tool' : 'models'}"` +
    `${h6TipAttr(`Compare the ${seg} side by side on the Scorecard: rating, the class’s own metrics and the live record`)}>▦ Scorecard</a>` : '';
  return `<div class="h6-bar h6-bar-top"><span class="h6-chips">${chips}</span>${sc}` +
    `<input id="h6-q" data-h6-seg="${seg}" type="search" class="h6-q" placeholder="Filter this table…" value="${esc(st.q || '')}" autocomplete="off" spellcheck="false"></div>`;
}
function h6ListInner(seg) {
  const st = MRM.h6.list[seg], cols = H6_COLS[seg];
  const { rows, total } = h6ListRows(seg);
  const groups = h6ListGroups(seg, rows);
  const fk = r => String((r.c.freq && r.c.freq.scoring) || 'n/a');
  const pool = h6Rows().filter(r => h6IsTool(r) === (seg === 'tools'));
  const freqs = H6.FREQ_ORDER.map(k => [k, pool.filter(r => fk(r) === k).length]).filter(x => x[1]);
  const grpBtn = (k, label) => `<button type="button" class="${!st.sort && st.group === k ? 'on' : ''}" data-h6-group="${k}" data-h6-seg="${seg}">${label}</button>`;
  const bar = `<div class="h6-bar"><span class="h6-count"><b>${rows.length}</b> of ${total}</span>` +
    `<span class="h6-bar-l">Group</span><span class="h6-segctl h6-segctl-s">${grpBtn('stage', 'Stage')}${grpBtn('cadence', 'Cadence')}${grpBtn('tier', 'Tier')}${grpBtn('none', 'None')}</span>` +
    (freqs.length > 1 ? `<span class="h6-bar-l">Runs</span>${freqs.map(([k, n]) =>
      `<button type="button" class="h6-fchip${st.freq === k ? ' on' : ''}" data-h6-freq="${k}" data-h6-seg="${seg}">${h6FreqHtml({ scoring: k }, { tip: false })}<b>${n}</b></button>`).join('')}` : '') +
    `<span class="h6-bar-hint">click a row for everything about it</span></div>`;
  const th = cols.map(([k, label, tip]) => {
    const sortable = !!H6_SORT[k];
    const cur = st.sort && st.sort.k === k ? (st.sort.dir === 1 ? ' ▲' : ' ▼') : '';
    return `<th class="h6-th-${k}"${sortable ? ` data-h6-sort="${k}" data-h6-seg="${seg}"` : ''}${h6TipAttr(tip)}>${esc(label)}${cur}</th>`;
  }).join('');
  const tr = r => `<tr data-h6-row="${esc(r.id)}" class="${r.h.sev === 'red' ? 'h6-row-bad' : ''}">${cols.map(([k]) => H6_CELL[k](r)).join('')}</tr>`;
  const body = groups.map(([label, xs]) =>
    (label ? `<tr class="h6-grp"><td colspan="${cols.length}">${esc(label)}<b>${xs.length}</b></td></tr>` : '') + xs.map(tr).join('')).join('') ||
    `<tr><td colspan="${cols.length}" class="h6-empty">Nothing matches — clear the filter or the search.</td></tr>`;
  return bar + `<div class="h6-tw"><table class="h6-tbl h6-tbl-${seg}"><thead><tr>${th}</tr></thead><tbody>${body}</tbody></table></div>`;
}
function h6ListRefresh(seg) {
  const el = document.getElementById('h6-listbody');
  if (el) el.innerHTML = h6ListInner(seg);
}
function h6CmpBarInner() {
  const ids = MRM.compare || [];
  return `<span class="h6-dim">Compare</span>${ids.map(id => `<span class="h6-idp">${esc(id)}</span>`).join('')}` +
    (ids.length >= 2 ? `<a class="h6-btn h6-btn-p" href="#mrm/compare">Compare ${ids.length} side by side →</a>`
      : `<span class="h6-dim">tick one more</span>`) +
    `<button type="button" class="h6-lnk" data-h6-cmpclear="1">clear</button>`;
}
function h6ListHtml(seg) {
  const d = h6Hub(), c = d.counts || {};
  const tools = seg === 'tools';
  const rows = h6Rows().filter(r => h6IsTool(r) === tools);
  let call;
  if (tools) {
    const dec = rows.filter(r => r.h.decision).length;
    call = h6Call(dec ? 'info' : 'good', `${h6Plural(rows.length, 'tool')} — reviewed for correctness, not validated`,
      `${fmtInt(rows.filter(r => (r.h.reach || []).length).length)} feed a model` +
      (dec ? `; <a class="h6-lnk" href="#mrm/tools/decision">${h6Plural(dec, 'open decision')}</a> sit on tools.` : '.'));
  } else {
    const need = Number(c.needs_models) || 0;
    const inProd = rows.filter(r => r.h.status_kind === 'production');
    const prod = inProd.length, usable = inProd.filter(r => r.h.usable).length;
    call = h6Call(need ? 'warn' : 'good', `${h6Plural(rows.length, 'model')} — ${fmtInt(prod)} in production, ${fmtInt(usable)} of them with a usable rating`,
      need ? `<a class="h6-lnk" href="#mrm/models/attn">${fmtInt(need)} need action</a>; the table opens most urgent first.` : 'Nothing needs action.');
  }
  return `<div class="h6-page h6-list">${call}${h6ListHead(seg)}<div id="h6-listbody">${h6ListInner(seg)}</div>` +
    `<div class="h6-cmpbar" id="h6-cmpbar"${MRM.compare.length ? '' : ' hidden'}>${h6CmpBarInner()}</div></div>`;
}

/* ═══════════════════════════════ COMPARE ═══════════════════════════════
   Two to four entries side by side, one aspect per row, in the same small parts the
   other pages use. Built from the two small files, so it needs no feed; entries are
   added here (the select) or ticked in a table. "Differences only" hides every row
   whose cells read the same. Each row is [label, cell html, plain text for the diff]. */
const H6_CMP_ROWS = [
  ['Trust', r => `${h6RateHtml(r)}<span class="h6-sub">${r.h.lv ? `${h6LvWord(r)} ${esc(h6D(r.h.lv, true))}` : ''}</span>`, r => r.h.rc || ''],
  ['Stage · tier', r => `${h6StageHtml(r)} ${h6TierHtml(r.h.tier)}<span class="h6-sub">${esc(r.c.class_label || r.h.sub || '')}</span>`,
    r => `${r.h.status_kind}|${r.h.tier}|${r.c.class_label}`],
  ['Runs', r => `${h6FreqHtml(r.c.freq)}<span class="h6-sub h6-wrap2">${esc((r.c.freq && r.c.freq.note) || '')}</span>`, r => (r.c.freq && r.c.freq.scoring) || ''],
  ['Latest output', r => r.c.out
    ? `<span class="h6-out-1">as of <b>${esc(h6D(r.c.out.as_of))}</b>${h6FreshHtml(r)}</span>${h6PicksHtml(r.c.out, 5)}`
    : `<span class="h6-dim">${esc(r.c.output || '—')}</span><span class="h6-sub">${h6SurfaceHtml(r, 'on')}</span>`,
    r => (r.c.out ? r.c.out.as_of + (r.h.stale ? ' late' : '') : (r.c.surface || {}).label || '')],
  ['Forward record', r => r.h.fwd ? `<span class="h6-cmp-fwd">${h6VintMini(r.c.vintages)}${h6FwdHtml(r.h.fwd)}</span>` : '<span class="h6-dim">no ranked list to score</span>',
    r => (r.h.fwd ? String(r.h.fwd.mean_excess) : '')],
  ['Evidence', r => {
    const ev = (r.c.evidence || []).filter(x => x && x.value).slice(0, 2);
    return ev.length ? ev.map(x => `<span class="h6-cmp-ev"><b>${esc(x.value)}</b> ${esc(x.label || '')}</span>`).join('')
      : (r.c.perf || []).slice(0, 2).map(p2 => `<span class="h6-cmp-ev"><b>${esc(isNil(p2[1]) ? '—' : p2[1])}</b> ${esc(isNil(p2[0]) ? '' : p2[0])}</span>`).join('') || '<span class="h6-dim">—</span>';
  }, r => JSON.stringify((r.c.evidence || []).slice(0, 2).map(x => x.value))],
  ['Findings', r => {
    const rs = r.h.raised || {};
    const open = r.h.status_known && !isNil(r.h.oh) ? `<b>${fmtInt(r.h.oh)}</b> High open` : 'open or closed not recorded';
    return `raised ${fmtInt(rs.H || 0)} High · ${fmtInt(rs.M || 0)} Medium · ${fmtInt(rs.L || 0)} Low<span class="h6-sub">${open}</span>`;
  }, r => JSON.stringify([r.h.raised, r.h.oh])],
  ['Conditions', r => {
    const cd = r.h.cond || {};
    if (!cd.n) return '<span class="h6-dim">none</span>';
    const od = (cd.overdue || []).length;
    return `<span class="h6-cmp-m">${h6Meter((cd.closed || 0) / cd.n, od ? 'bad' : cd.open ? 'warn' : 'good')}<b>${fmtInt(cd.closed || 0)}/${fmtInt(cd.n)}</b> closed</span>` +
      (od ? `<span class="h6-sub bear">${fmtInt(od)} past due</span>` : '');
  }, r => JSON.stringify([(r.h.cond || {}).n, (r.h.cond || {}).closed])],
  ['Monitoring', r => {
    if (h6IsTool(r)) return '<span class="h6-dim">a tool is not monitored</span>';
    const mon = r.h.mon || {}, w = mon.worst;
    const tone = w === 'ok' ? 'good' : w === 'watch' ? 'warn' : w === 'breach' ? 'bad' : 'mute';
    return `<span class="h6-stage h6-t-${tone}">${w === 'none' || !w ? 'not wired' : esc(w)}</span>` +
      `<span class="h6-sub">${fmtInt(mon.perf_measured || 0)} of ${fmtInt(mon.perf_of || 0)} checks measured${isNil(mon.psi_val) ? '' : ` · PSI ${esc(String(mon.psi_val))}`}</span>`;
  }, r => ((r.h.mon || {}).worst || '')],
  ['Next due', r => r.h.due && r.h.due.date ? `<b>${esc(h6Rel(r.h.due.date))}</b><span class="h6-sub">${esc(r.h.due.kind || '')} · ${esc(h6D(r.h.due.date, true))}</span>` : '<span class="h6-dim">—</span>',
    r => ((r.h.due || {}).date || '')],
  ['Needs you', r => h6NeedsHtml(r), r => r.h.needs_text || ''],
  ['Answers', r => `<span class="h6-wrap3" title="${esc(r.c.problem || '')}">${esc(r.c.problem || '—')}</span>`, r => r.c.problem || ''],
  ['Method', r => `<b>${esc(r.c.method_name || '—')}</b><span class="h6-sub h6-wrap2" title="${esc(r.c.inputs || '')}">${esc(r.c.inputs || '')}</span>`, r => r.c.method_name || ''],
  ['Universe · horizon', r => `<span class="h6-wrap2" title="${esc(r.c.universe || '')}">${esc(r.c.universe || '—')}</span><span class="h6-sub">${esc(r.c.horizon || '')}</span>`,
    r => `${r.c.universe}|${r.c.horizon}`],
  ['Use it for', r => { const x = (r.c.may_use || [])[0] || (r.c.used_for || [])[0]; return x ? `<span class="h6-wrap3" title="${esc(x)}">${esc(x)}</span>` : '<span class="h6-dim">—</span>'; },
    r => (r.c.may_use || [])[0] || ''],
  ['Not for', r => { const x = (r.c.must_not || [])[0]; return x ? `<span class="h6-wrap3" title="${esc(x)}">${esc(x)}</span>` : '<span class="h6-dim">—</span>'; },
    r => (r.c.must_not || [])[0] || ''],
  ['Limitations', r => { const x = (r.c.limits || [])[0]; return x ? `<b>${fmtInt(r.c.limits_n || 0)}</b> listed<span class="h6-sub h6-wrap2" title="${esc(x)}">${esc(x)}</span>` : '<span class="h6-dim">—</span>'; },
    r => String(r.c.limits_n || 0) + ((r.c.limits || [])[0] || '')],
  ['Version', r => { const vs = r.c.versions || []; const last = vs[vs.length - 1] || {}; return `<b>${esc(r.c.version || '—')}</b> <span class="h6-dim">${h6Plural(vs.length, 'version')}</span><span class="h6-sub">${esc(h6D(last.date, true))}</span>`; },
    r => r.c.version || ''],
  ['Depends on · feeds', r => {
    const up = r.h.fed_by || [], dn = r.h.feeds || [];
    const ids = xs => xs.map(id => h6IdHtml(id, 'h6-id-s')).join('');
    return (up.length ? `<span class="h6-cmp-lin"><small>fed by</small>${ids(up)}</span>` : '') + (dn.length ? `<span class="h6-cmp-lin"><small>feeds</small>${ids(dn)}</span>` : '') ||
      '<span class="h6-dim">none declared</span>';
  }, r => JSON.stringify([r.h.fed_by, r.h.feeds])],
];
function h6CompareHtml() {
  const s = MRM.h6;
  MRM.compare = (MRM.compare || []).filter(id => h6Row(id)).slice(0, 4);
  const rows = MRM.compare.map(h6Row);
  const left = h6Rows().filter(r => !MRM.compare.includes(r.id));
  const add = rows.length < 4 ? `<select id="h6-cmp-add" class="h6-q h6-cmp-add" aria-label="Add an entry to the comparison"><option value="">＋ Add a model or tool…</option>` +
    left.map(r => `<option value="${esc(r.id)}">${esc(r.id)} — ${esc(r.c.name || '')}</option>`).join('') + `</select>` : '<span class="h6-dim">four is the ceiling</span>';
  const bar = `<div class="h6-bar">${add}` +
    (rows.length >= 2 ? `<span class="h6-segctl h6-segctl-s"><button type="button" class="${s.cmpDiff ? '' : 'on'}" data-h6-cmpdiff="0">All rows</button>` +
      `<button type="button" class="${s.cmpDiff ? 'on' : ''}" data-h6-cmpdiff="1">Differences only</button></span>` : '') +
    (rows.length ? `<button type="button" class="h6-lnk" data-h6-cmpclear="1">clear</button>` : '') + `</div>`;
  if (rows.length < 2) {
    return `<div class="h6-page h6-compare">` + h6Call('info', 'Pick two to four entries to set side by side',
      rows.length ? `${esc(rows[0].id)} is in — add one more.` : 'Use the box below, or tick rows in the Models or Tools table.') + bar + `</div>`;
  }
  const head = `<tr><th></th>${rows.map(r => `<th><span class="h6-cmp-h"><a class="h6-nm" href="${h6Href(r.id)}"><span class="h6-id">${esc(r.id)}</span><b>${esc(r.c.name || '')}</b></a>` +
    `<button type="button" class="h6-cmp-x" data-h6-cmprm="${esc(r.id)}" title="Remove from the comparison">✕</button></span></th>`).join('')}</tr>`;
  let hidden = 0;
  const body = H6_CMP_ROWS.map(([label, cell, plain]) => {
    const same = rows.every(r => plain(r) === plain(rows[0]));
    if (s.cmpDiff && same) { hidden++; return ''; }
    return `<tr class="${same ? 'same' : ''}"><th>${esc(label)}</th>${rows.map(r => `<td>${cell(r)}</td>`).join('')}</tr>`;
  }).join('');
  return `<div class="h6-page h6-compare">` + h6Call('info', `${rows.map(r => esc(r.id)).join(' · ')} side by side`,
      s.cmpDiff ? `${hidden} rows that read the same are hidden.` : 'One aspect per row; open an entry for the detail behind any cell.') + bar +
    `<div class="h6-tw"><table class="h6-cmp" style="--n:${rows.length}"><thead>${head}</thead><tbody>${body}</tbody></table></div></div>`;
}

/* ═══════════════════════════════ DECISIONS ═══════════════════════════════
   2026-10-26: the cards take an answer. Where the local server answers GET /api/decisions
   (this machine only) each open card carries ✓ Approve (take the recommended option),
   ✕ Reject (decline it; nothing changes) and a "choose" link on every other option, plus
   an optional note. One click acts — no confirm dialog — and the decided row keeps an Undo
   until work on its action starts. The public site shows the same page read-only.
   A decided call then has an ACTION (to do → in progress → waiting on data → done), filled
   in by whoever carries it out (pipeline/decisions_store.py), shown under "Being carried out". */
const H6_DEC_ACT = {
  todo: ['mute', 'To do'], doing: ['info', 'In progress'], waiting: ['warn', 'Waiting'],
  done: ['good', 'Done'], none: ['mute', 'Nothing to do'],
};
const H6_DEC_VIA = { chat: 'in chat', hub: 'on the hub', cli: 'from the command line', lane: 'by a build lane' };
function h6DecState() { const s = MRM.h6; return s.dec || (s.dec = { api: null, busy: {}, err: {}, note: {}, flash: null }); }
/* one probe per page load; a static host 404s it and the page stays read-only */
function h6DecProbe() {
  const st = h6DecState();
  if (st.api !== null) return;
  const host = location.hostname;
  if (host !== '127.0.0.1' && host !== 'localhost') { st.api = false; return; }
  st.api = 'probing';
  fetch('/api/decisions', { cache: 'no-store' }).then(r => (r.ok ? r.json() : null)).catch(() => null).then(j => {
    st.api = !!(j && j.ok && j.writable);
    if (st.api && state.tab === 'mrm' && MRM.view === 'decisions') render();
  });
}
function h6DecAct(el) {
  const st = h6DecState();
  const id = el.dataset.h6DecId, kind = el.dataset.h6Dec;            // approve | reject | option | reopen
  if (!id || !kind || st.busy[id] || st.api !== true) return;
  const route = kind === 'reopen' ? 'reopen' : 'decide';
  const body = kind === 'reopen' ? { id } : { id, verdict: kind, option: el.dataset.h6DecOpt ? Number(el.dataset.h6DecOpt) : null, note: st.note[id] || '' };
  st.busy[id] = kind; delete st.err[id]; st.flash = null;
  render();
  fetch('/api/decisions/' + route, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
    .then(r => r.json()).catch(() => ({ ok: false, error: 'the local server did not answer — is it running?' }))
    .then(j => {
      if (!j || !j.ok) { delete st.busy[id]; st.err[id] = (j && j.error) || 'not saved'; render(); return null; }
      delete st.note[id];
      st.flash = { id, kind, item: j.item || {}, t: Date.now() };
      return h6DecReload().then(() => { delete st.busy[id]; render(); });
    });
}
/* re-read the summary the server just rebuilt. A unique ?t= because dfetch.js memoises every
   data/*.json URL for the page session (mrmhLoad would get the copy from page load). */
function h6DecReload() {
  return fetch(DATA_DIR + 'mrm_hub.json?t=' + Date.now(), { cache: 'no-store' }).then(r => (r.ok ? r.json() : null)).catch(() => null).then(d => {
    if (!d || typeof d !== 'object' || !d.entries) return;
    MRM.hub.data = d; MRM.hub.absent = false;
    try { if (typeof mrmhListSyncDefs === 'function') mrmhListSyncDefs(); } catch (e) { /* tooltips only */ }
  });
}
function h6DecOptText(o) { return typeof o === 'string' ? o : (o && (o.label || o.text)) || ''; }
function h6DecActHtml(a, same) {               // same: the chosen option's text, not repeated as the action
  const k = (a && a.state) || 'todo', m = H6_DEC_ACT[k] || H6_DEC_ACT.todo;
  const tip = [a && a.evidence ? `Evidence: ${a.evidence}` : '', a && a.updated ? `Updated ${a.updated}` : ''].filter(Boolean).join('\n');
  return `<span class="h6-stage h6-t-${m[0]}"${h6TipAttr(tip, true)}>${esc(m[1])}</span>` +
    (k === 'waiting' && a.until ? `<small class="h6-dec-until">until ${esc(a.until)}</small>` : '') +
    (a && a.summary && k !== 'none' && a.summary !== same ? `<span class="h6-dec-sum">${h6IdsInText(a.summary)}</span>` : '');
}
function h6DecVerdictHtml(x) {
  const v = x.verdict || 'approved', n = x.chosen_option, opts = Array.isArray(x.options) ? x.options : [];
  const badge = v === 'rejected' ? ['mute', '✕ Rejected'] : v === 'other' ? ['info', `Chose option ${n}`] : ['good', '✓ Approved'];
  const txt = v === 'rejected' ? 'Recommendation declined; nothing changes' : (n && opts[n - 1] ? h6DecOptText(opts[n - 1]) : x.decision || '');
  return `<span class="h6-stage h6-t-${badge[0]}">${esc(badge[1])}</span> <span class="h6-dec-sum">${h6IdsInText(txt)}</span>` +
    (x.note ? `<small class="h6-dec-note-r"${h6TipAttr(x.note)}>“${esc(x.note.length > 90 ? x.note.slice(0, 88) + '…' : x.note)}”</small>` : '');
}
function h6DecTable(rows, api) {
  const st = h6DecState();
  const undoOk = x => api && ['todo', 'none', undefined, null].includes((x.action || {}).state);
  const body = rows.map(x => `<tr><td><span class="h6-dec-idc"><span class="h6-dec-id">${esc(x.id || '')}</span>${x.model_id ? h6IdHtml(x.model_id) : ''}${h6TierHtml(x.tier)}</span>` +
      `<span class="h6-dec-tt">${esc(x.title || '')}</span></td>` +
    `<td>${h6DecVerdictHtml(x)}</td><td>${h6DecActHtml(x.action, x.chosen_option && (x.options || [])[x.chosen_option - 1] ? h6DecOptText(x.options[x.chosen_option - 1]) : null)}</td>` +
    `<td><span class="h6-dec-when">${esc(h6D(x.decided))}</span>${x.via ? `<small class="h6-dim">${esc(H6_DEC_VIA[x.via] || x.via)}</small>` : ''}` +
      (undoOk(x) ? (st.busy[x.id] ? `<small class="h6-dim">Reopening…</small>` :
        `<button type="button" class="h6-lnk" data-h6-dec="reopen" data-h6-dec-id="${esc(x.id)}" title="Put ${esc(x.id)} back among the open decisions (only until work on it starts)">Undo</button>`) : '') +
      (st.err[x.id] ? `<small class="h6-dec-err">${esc(st.err[x.id])}</small>` : '') + `</td></tr>`).join('');
  return `<div class="h6-tw"><table class="h6-dtbl"><colgroup><col class="c1"><col class="c2"><col class="c3"><col class="c4"></colgroup>` +
    `<thead><tr><th>Decision</th><th>What was decided</th><th>Action</th><th>Decided</th></tr></thead><tbody>${body}</tbody></table></div>`;
}

function h6DecisionsHtml() {
  const d = h6Hub();
  h6DecProbe();
  const st = h6DecState(), api = st.api === true;
  const decs = Array.isArray(d.decisions) ? d.decisions : [], sug = Array.isArray(d.suggested) ? d.suggested : [];
  const done = Array.isArray(d.decided) ? d.decided : [];
  const chg = Array.isArray(d.changes) ? d.changes : [];
  const live = done.filter(x => ['todo', 'doing', 'waiting'].includes((x.action || {}).state));
  const closed = done.filter(x => !live.includes(x));
  const cnt = k => live.filter(x => x.action.state === k).length;
  const liveTxt = live.length ? `${fmtInt(live.length)} being carried out — ` +
    [['todo', 'to do'], ['doing', 'in progress'], ['waiting', 'waiting on data']].filter(([k]) => cnt(k)).map(([k, w]) => `${fmtInt(cnt(k))} ${w}`).join(', ') + '.' : '';
  const oldest = decs.reduce((a, x) => Math.max(a, Number(x.age_days) || 0), 0);
  const call = h6Call(decs.length ? (oldest > 30 ? 'warn' : 'info') : 'good',
    decs.length ? `${h6Plural(decs.length, 'decision')} ${decs.length === 1 ? 'waits' : 'wait'} on you` : 'No open decision',
    decs.length ? `${oldest ? `The oldest has been open ${h6Plural(oldest, 'day')}.` : 'All opened today.'} Each card gives the question, the options and a recommendation` +
      (api ? ' — approve, reject or choose another option right on the card.' : '.') + (liveTxt ? ' ' + liveTxt : '') +
      (sug.length ? ` The hub suggests ${fmtInt(sug.length)} more to log.` : '')
      : (liveTxt || (done.length ? `${h6Plural(done.length, 'decision')} closed in the last 90 days.` : '')));
  const fl = st.flash && Date.now() - st.flash.t < 180000 ? st.flash : null, flItem = fl && fl.item;
  const flash = fl ? h6Call(fl.kind === 'reopen' ? 'info' : flItem.verdict === 'rejected' ? 'info' : 'good',
    `${esc(fl.id)} ${fl.kind === 'reopen' ? 'is open again' : flItem.verdict === 'rejected' ? 'rejected' : flItem.verdict === 'other' ? `decided — option ${esc(flItem.chosen_option)}` : 'approved'}`,
    fl.kind === 'reopen' ? 'It is back among the open decisions.' : flItem.verdict === 'rejected' ? 'Nothing changes; it is listed under Closed.' : 'Its action is listed under Being carried out.',
    fl.kind !== 'reopen' ? `<button type="button" class="h6-lnk" data-h6-dec="reopen" data-h6-dec-id="${esc(fl.id)}">Undo</button>` : '') : '';
  const card = x => {
    const opts = Array.isArray(x.options) ? x.options : [];
    const age = Number(x.age_days) || 0, id = x.id || '';
    const rec = Number.isInteger(x.recommended_option) && x.recommended_option >= 1 && x.recommended_option <= opts.length ? x.recommended_option : null;
    const busy = st.busy[id];
    const optLi = (o, i) => {
      const n = i + 1, isRec = n === rec;
      return `<li class="${isRec ? 'rec' : ''}"><span>${esc(h6DecOptText(o))}</span>` +
        (isRec ? ` <span class="h6-dec-rtag">recommended</span>` :
          api && !busy ? ` <button type="button" class="h6-lnk h6-dec-pick" data-h6-dec="option" data-h6-dec-id="${esc(id)}" data-h6-dec-opt="${n}" ` +
            `title="Decide for option ${n} instead of the recommendation">choose</button>` : '') + `</li>`;
    };
    const doRow = !api ? '' : busy ? `<div class="h6-dec-do"><span class="h6-dim">Saving…</span></div>` :
      `<div class="h6-dec-do">` +
        (rec ? `<button type="button" class="h6-btn h6-btn-p" data-h6-dec="approve" data-h6-dec-id="${esc(id)}" title="Take the recommended option (${rec}) — its action then shows under Being carried out">✓ Approve</button>` : '') +
        `<button type="button" class="h6-btn h6-dec-no" data-h6-dec="reject" data-h6-dec-id="${esc(id)}" title="Decline the recommendation; nothing changes">✕ Reject</button>` +
        `<input type="text" class="h6-q h6-dec-note" data-h6-dec-note="${esc(id)}" maxlength="300" placeholder="Note (optional)" value="${esc(st.note[id] || '')}" aria-label="Note for ${esc(id)}">` +
      `</div>` + (st.err[id] ? `<div class="h6-dec-err">${esc(st.err[id])}</div>` : '');
    return `<article class="h6-dec h6-tone-${age > 30 ? 'warn' : 'info'}"><header class="h6-dec-h"><span class="h6-dec-id">${esc(id)}</span>` +
      (x.model_id ? h6IdHtml(x.model_id) : '') + h6TierHtml(x.tier) +
      `<span class="h6-dec-age"${h6TipAttr(x.opened ? `Opened ${x.opened}` : '')}>open ${fmtInt(age)} d</span></header>` +
      `<h4 class="h6-dec-t">${esc(x.title || '')}</h4>` +
      (x.recommendation ? `<div class="h6-dec-rec"><span class="h6-lab">Recommended</span>${h6IdsInText(x.recommendation)}</div>` : '') +
      (opts.length ? `<ol class="h6-dec-opts">${opts.map(optLi).join('')}</ol>` : '') +
      (x.question ? `<details class="h6-fold h6-fold-in" data-h6-d="q-${esc(id)}"><summary>The question in full</summary><p>${h6IdsInText(x.question)}</p></details>` : '') +
      doRow + `</article>`;
  };
  const sugRow = (x, i) => `<div class="h6-sugrow">${x.id ? h6IdHtml(x.id) : ''}<span class="h6-sug-t"><b>${esc(x.title || '')}</b>` +
    `<small>${h6IdsPlain(x.question || '')}${x.basis ? ` <i>${esc(x.basis)}</i>` : ''}</small></span>` +
    (x.stub ? `<button type="button" class="h6-btn" data-hub-copy="${i}" title="Copy a ready-made entry for pipeline/decisions.json">Copy stub</button>` : '') + `</div>`;
  return `<div class="h6-page h6-decisions">${call}${flash}` +
    (decs.length ? h6Sec('Open decisions', `<div class="h6-decs">${decs.map(card).join('')}</div>`,
      { n: decs.length, hint: api ? 'one click decides; Undo stays until work starts' : '' }) : '') +
    (live.length ? h6Sec('Being carried out', h6DecTable(live, api), { n: live.length, hint: 'approved calls and where their work stands' }) : '') +
    (closed.length ? `<details class="h6-fold" data-h6-d="dclosed"><summary>Closed in the last 90 days <b>${closed.length}</b></summary>${h6DecTable(closed, api)}</details>` : '') +
    (sug.length ? h6Sec('Suggested by the hub, not yet logged', `<div class="h6-card h6-card-flush">${sug.map(sugRow).join('')}</div>`,
      { n: sug.length, hint: 'each follows from a policy rule the estate is not meeting' }) : '') +
    (chg.length ? `<details class="h6-fold" data-h6-d="chg"><summary>What changed in the last 30 days <b>${chg.length}</b></summary><div class="h6-chg">` +
      chg.map(x => `<div class="h6-chg-r"><span class="h6-dim">${esc(h6D(x.date))}</span>${x.id ? h6IdHtml(x.id) : '<span></span>'}` +
        `<span class="h6-stage h6-t-mute">${esc(x.kind || '')}</span><span>${esc(x.text || '')}</span></div>`).join('') +
      (d.changes_older ? `<div class="h6-dim">${fmtInt(d.changes_older)} older changes are on each entry's Versions tab.</div>` : '') + `</div></details>` : '') +
    `</div>`;
}

/* ═══════════════════════════════ POLICY — the rules on one page ═══════════════════════════════
   The written policy is a long document nobody opens twice. This page is its
   cheat-sheet: the four tiers as cards, the rating scale, the ten controls as a
   scoreboard (is the estate following its own rules?), the six triggers, and the
   model-vs-tool test as four questions. The full text stays one fold away. */
const H6_TEST_STEPS = [
  ['T0', 'More than arithmetic?', 'Not simple arithmetic, a lookup or a fixed deterministic rule'],
  ['T1', 'Estimates an unknown?', 'A future return, a probability, an unobservable fair value — not a restatement of its inputs'],
  ['T2', 'Rests on theory or fitted numbers?', 'Assumptions or parameters that could be wrong; anything fitted to data counts'],
  ['T3', 'Changes a decision?', 'Screen membership, rank, size, entry, exit or hedge'],
];
function h6PolicyHtml() {
  const d = h6Hub(), p = d.policy || {};
  const ctl = Array.isArray(d.controls) ? d.controls : [];
  const met = ctl.filter(c => c.state === 'met').length, bad = ctl.filter(c => c.state === 'not_met').length;
  const nm = ctl.length - met - bad;
  const call = h6Call(bad ? 'warn' : 'good', `${fmtInt(met)} of ${fmtInt(ctl.length)} controls met`,
    `${bad ? `${fmtInt(bad)} not met` : 'none failing'}${nm ? `, ${fmtInt(nm)} not measurable yet` : ''} · policy v${esc(p.version || '—')}, effective ${esc(h6D(p.effective, true))}.`);

  /* the four tiers */
  const tm = p.tier_matrix || {}, cad = p.cadence || {}, trRows = (d.tier_rating && d.tier_rating.rows) || [];
  const every = m => (isNil(m) ? '—' : m >= 12 && m % 12 === 0 ? `${m / 12} y` : `${m} mo`);
  const tiers = [1, 2, 3, 4].map(t => {
    const cells = Object.keys(tm).filter(k => tm[k] === t).map(k => k.replace('|', ' × '));
    const c = cad[String(t)] || {}, row = trRows.find(x => x.tier === t) || {};
    const nModels = Object.values(row.counts || {}).reduce((a, n) => a + (Number(n) || 0), 0), nTools = (row.tools || []).length;
    return `<article class="h6-tierc h6-tierc-${t}"><header>${h6TierHtml(t)}<b>Tier ${t}</b>` +
      `<a class="h6-lnk" href="#mrm/models/t${t}">${h6Plural(nModels, 'model')}</a>${nTools ? `<span class="h6-dim">+ ${h6Plural(nTools, 'tool')}</span>` : ''}</header>` +
      `<div class="h6-tierc-s"><span><small>Retrain every</small><b>${esc(every(c.retrain_months))}</b></span>` +
        `<span><small>Re-validate every</small><b>${esc(every(c.revalidate_months))}</b></span></div>` +
      `<div class="h6-tierc-m"><small>Monitoring</small>${esc(c.monitor || '—')}</div>` +
      `<div class="h6-tierc-w"><small>Materiality × complexity</small>${cells.map(x => `<span class="h6-stage h6-t-mute">${esc(x)}</span>`).join('')}</div>` +
      `</article>`;
  }).join('');

  /* the rating scale */
  const totals = {};
  for (const r of trRows) for (const [k, n] of Object.entries(r.counts || {})) totals[k] = (totals[k] || 0) + (Number(n) || 0);
  const rates = H6.RATE_ORDER.map(k => `<div class="h6-ratec"><span class="h6-rate h6-rate-${H6.RATE[k][0]}">${esc(k)}</span>` +
    `<span>${esc(H6.RATE[k][2])}</span><b>${fmtInt(totals[k] || 0)}</b></div>`).join('');

  /* the controls scoreboard */
  const ctlRows = ctl.map(c => {
    const st = c.state === 'met' ? ['good', '✓'] : c.state === 'not_met' ? ['bad', '✕'] : ['mute', '–'];
    const frac = Number(c.of) > 0 ? Number(c.met) / Number(c.of) : 0;
    const fail = Array.isArray(c.failing) ? c.failing : [];
    return `<div class="h6-ctl"><span class="h6-ctl-ic h6-t-${st[0]}">${st[1]}</span>` +
      `<span class="h6-ctl-n"${h6TipAttr([c.evidence ? `Evidence: ${c.evidence}` : '', c.applies ? `Applies to: ${c.applies}` : '', c.note, c.unlock].filter(Boolean).join('\n'), true)}>` +
        `<b>${esc(c.name || '')}</b><small>${esc(c.id || '')}${c.sec ? ' · policy ' + esc(c.sec) : ''}</small></span>` +
      (isNil(c.of) ? `<span class="h6-ctl-m h6-dim">not measurable yet</span>`
        : `<span class="h6-ctl-m">${h6Meter(frac, st[0] === 'mute' ? 'info' : st[0])}<b>${fmtInt(c.met)}</b><small> / ${fmtInt(c.of)}</small></span>`) +
      `<span class="h6-ctl-f">${fail.slice(0, 6).map(id => h6IdHtml(id, 'h6-id-s')).join('')}${fail.length > 6 ? `<span class="h6-dim">+${fail.length - 6}</span>` : ''}</span></div>`;
  }).join('');

  /* the triggers */
  const trg = (Array.isArray(d.trigger_rows) ? d.trigger_rows : []).map(t => {
    const firing = Array.isArray(t.firing) ? t.firing : [];
    const lim = [isNil(t.watch_at) ? '' : `watch at ${t.watch_at}`, isNil(t.threshold) || Number(t.threshold) === 0 ? '' : `breach past ${t.threshold}`].filter(Boolean).join(' · ');
    const nmTot = Object.values(t.not_measurable || {}).reduce((a, n) => a + (Number(n) || 0), 0);
    return `<div class="h6-trg"><span class="h6-ctl-ic h6-t-${h6Tone(t.severity) || 'mute'}">${t.family === 'performance' ? '◔' : '§'}</span>` +
      `<span class="h6-ctl-n"${h6TipAttr([t.rule, t.action ? `If it fires: ${t.action}` : ''].filter(Boolean).join('\n'), true)}><b>${esc(t.name || '')}</b>` +
        `<small>${esc(t.family || '')}${lim ? ' · ' + esc(lim) : ''}</small></span>` +
      `<span class="h6-ctl-m"><b>${fmtInt(t.meas_models || 0)}</b><small> measured${nmTot ? ` · ${fmtInt(nmTot)} not yet` : ''}</small></span>` +
      `<span class="h6-ctl-f">${firing.length ? firing.map(id => `<span class="h6-fire h6-t-${(t.firing_state || {})[id] === 'breach' ? 'bad' : 'warn'}">${h6IdHtml(id, 'h6-id-s')}${esc((t.firing_state || {})[id] || '')}</span>`).join('')
        : '<span class="h6-dim">none firing</span>'}</span></div>`;
  }).join('');

  /* model or tool */
  const flow = H6_TEST_STEPS.map(([k, q, tip]) => `<div class="h6-step"${h6TipAttr(tip)}><span class="h6-step-k">${k}</span><b>${esc(q)}</b></div>`).join('<span class="h6-step-ar">→</span>');
  const test = `<div class="h6-testflow">${flow}</div><div class="h6-testout">` +
    `<div class="h6-tone-good"><b>Yes to all four → MODEL</b><span>validated, tiered, monitored; retrained when anything is fitted</span></div>` +
    `<div class="h6-tone-mute"><b>Any no → TOOL</b><span>registered and reviewed for correctness — not validated or monitored</span></div></div>`;

  const full = h6FeedReady()
    ? `<details class="h6-fold" data-h6-d="pol"><summary>The policy as written — full text</summary><div class="h6-legacy">${mrmPolicyHtml()}</div></details>`
    : `<div class="h6-dim h6-foot">The full written policy loads with the feed — it appears here in a moment.</div>`;
  return `<div class="h6-page h6-policy">${call}` +
    h6Sec('The four tiers — what each one obliges', `<div class="h6-tiercs">${tiers}</div>`) +
    `<div class="h6-g2">${h6Card('Model or tool? Four questions', test)}${h6Card('The rating scale', `<div class="h6-ratecs">${rates}</div>`,
      { tip: 'A model in production needs at least LIMITED (policy §5). The count is the number of models holding each rating today.' })}</div>` +
    `<div class="h6-g2">${h6Card('Controls — is the estate following its own rules?', ctlRows || '<div class="h6-empty">No controls in the summary.</div>',
      { tip: 'Each control is a policy rule with the evidence field that proves it. Hover a name for the evidence; the ids on the right are the entries failing it.' })}` +
      `${h6Card('Triggers — what raises an alert', trg || '<div class="h6-empty">No triggers in the summary.</div>',
      { tip: 'Six checks run on every entry. "Measured" is how many models the check can actually be computed on today.' })}</div>` +
    full + `</div>`;
}

/* ═══════════════════════════════ SCORECARD — every model on one page ═══════════════════════════════
   (2026-10-07, the metric standard.) One card per entry answers three things at a glance: what it
   is (class, tier, rating), what it is built on (method, features, inputs, the period it was
   developed on, universe, horizon) and how it measures up — its class's primary metric and two
   secondaries from its development record, plus its LIVE record scored at its own horizon. A card
   carries chips, badges and tiles only; every explanation is a hover tip.
   ITERATION 2 (the same day, the owner: "a lot of space is wasted … hard to compare models"): the
   default view is a COMPARISON MATRIX — #mrm/scorecard/table, the cards at #mrm/scorecard/cards —
   one table grouped by class whose class rows name that class's own three metric columns, with
   40-px bars scaled inside the class, so every column compares like with like.
   Reads `score` (the compact scorecard row) and `std` (perf_std) from each mrm_cards.json entry —
   schema v4, written by the engine. Anything absent degrades to a quiet "—"; nothing is derived. */
const H6_SC = {
  CLASS_ORDER: ['ranker', 'classifier', 'forecaster', 'pricing', 'descriptive', 'tool'],
  /* class → [name, plural, what it is judged by — the plain-English tip] */
  CLASS: {
    ranker: ['Ranker', 'Rankers', 'Orders names so the best come first. Judged by whether its top picks beat the benchmark over its horizon.'],
    classifier: ['Classifier', 'Classifiers', 'Gives the odds of an event, such as a +150% year. Judged by how well the odds separate hits from misses, against the base rate.'],
    forecaster: ['Forecaster', 'Forecasters', 'Predicts a number, such as next month’s volatility. Judged by its error against a naive forecast.'],
    pricing: ['Pricing', 'Pricing models', 'Turns inputs into a price or a rate. Judged by how exactly it reproduces reference numbers; it makes no forward claim.'],
    descriptive: ['Descriptive', 'Descriptive models', 'Describes patterns and base rates for context. Judged by coverage, and by whether any measured edge survives testing.'],
    tool: ['Tool', 'Tools', 'Data or arithmetic the models use. Reviewed for correctness; it makes no performance claim.'],
  },
  /* the metric vocabulary per class (metric standard §1), primary first */
  VOCAB: {
    ranker: ['rank_ic', 'icir', 'excess_h', 'spread_h', 'hit_h', 'precision_k', 'lift_k', 'n_obs'],
    classifier: ['auc', 'precision_k', 'lift_k', 'brier', 'gini', 'ks', 'bss', 'recall_k', 'f1_k', 'base_rate', 'n_obs'],
    forecaster: ['loss_ratio', 'dm_p', 'bias', 'n_obs'],
    pricing: ['repl_err_median', 'repl_err_p90', 'roundtrip_err', 'n_obs'],
    descriptive: ['coverage_pct', 'cells_tested', 'cells_surviving', 'edge_pp', 'n_obs'],
    tool: [],
  },
  /* metric key → [short label, plain-English meaning, colour the sign?] */
  KEY: {
    rank_ic: ['Rank IC', 'how well the ranking lined up with what happened next (0 = no link). +0.02 is small but real; +0.05 is strong for stock picking.', 1],
    excess_h: ['Excess', 'the picks’ average return minus the benchmark’s, over the model’s horizon.', 1],
    hit_h: ['Hit', 'the share of picks that beat the benchmark over the horizon; 50% is a coin flip.', 0],
    precision_k: ['Precision', 'of the top names flagged, the share that hit the target — read it against the base rate (how often any name hits).', 0],
    n_obs: ['Sample', 'how many observations the numbers rest on.', 0],
    auc: ['AUC', 'how often the model scores a real case above a non-case: 0.5 is a coin flip, 0.7 useful, 0.8 strong.', 0],
    /* vocabulary v2 (2026-10-08): the standard discrimination / calibration / steadiness measures. Gini and Brier skill are
       derived by the engine from AUC and Brier; KS, recall and F1 need per-row scores the cards do not keep yet. */
    gini: ['Gini', 'twice the AUC minus one — the accuracy ratio: 0 is a coin flip, 1 is perfect separation.', 0],
    ks: ['KS', 'the widest gap between the hit and non-hit score distributions (0–100%); 20 is useful, 40 strong.', 0],
    bss: ['Brier skill', 'how much better the probabilities are than always quoting the base rate: 0 is no better, 100% is perfect.', 1],
    recall_k: ['Recall', 'of all the names that hit, the share the model put in its top set.', 0],
    f1_k: ['F1', 'precision and recall at the top set balanced into one number (0–100%).', 0],
    icir: ['ICIR', 'the rank IC divided by its spread across periods — how steady the link is; 0.3 and above is dependable.', 1],
    /* vocabulary v3 (2026-10-08): lift is derived by the engine from precision@k and the base rate; the decile spread is declared */
    lift_k: ['Lift', 'precision at k divided by the base rate — how many times better than picking at random; 1 is no better.', 0],
    spread_h: ['Decile spread', 'the top decile’s excess minus the bottom decile’s over the horizon — the whole ranking’s pull, not just the top names.', 1],
    brier: ['Brier', 'the average squared miss of the probabilities. Lower is better, and it has to beat the base-rate-only score.', 0],
    base_rate: ['Base rate', 'how often the event happens anyway — the bar a model has to clear.', 0],
    loss_ratio: ['Loss ratio', 'the forecast’s error divided by a naive forecast’s. Below 1.0 beats naive; 0.75 means a quarter less error.', 0],
    dm_p: ['DM p-value', 'the Diebold–Mariano test: the chance the edge over naive is luck. Below 0.05 is unlikely to be luck.', 0],
    bias: ['Bias', 'the average forecast minus the actual; 0 means no systematic lean.', 0],
    repl_err_median: ['Repl. error', 'the median error reproducing reference prices or numbers; near 0 is exact.', 0],
    repl_err_p90: ['Repl. p90', 'the bad tail: nine replications in ten land closer than this.', 0],
    roundtrip_err: ['Round-trip', 'the error after converting forward and back again (price → input → price); near 0 is exact.', 0],
    coverage_pct: ['Coverage', 'the share of the universe the output covers.', 0],
    cells_tested: ['Cells tested', 'how many pattern × horizon cells were tested.', 0],
    cells_surviving: ['Surviving', 'the cells whose edge survives the multiple-testing correction; 0 means no measured edge.', 0],
    edge_pp: ['Edge', 'the outcome minus a matched control; 0 means no edge.', 1],
  },
  UNIT: { '%': '%', pp: 'pp', bp: 'bp', x: '×', 'vol pts': 'vol pts', days: 'd' },
  /* live state → [word, tone, plain meaning] */
  STATE: {
    measured: ['Measured', 'good', 'Its published lists have matured at its horizon and are scored'],
    early: ['Early', 'info', 'It publishes lists, but none is old enough to score at its horizon yet'],
    not_measurable: ['Not measurable', 'mute', 'Live tracking cannot be computed for it'],
    'n/a': ['n/a', 'mute', 'Nothing to track live — a tool, or a model that publishes no list'],
  },
  STATE_ORDER: ['measured', 'early', 'not_measurable', 'n/a'],
  /* THE COMPARISON MATRIX (iteration 2). Each class's three metric columns — alternatives in order,
     the first measurable one fills the cell — and their labels, printed on the class's own row. */
  MCOLS: {
    ranker: [['rank_ic'], ['excess_h'], ['hit_h', 'precision_k']],
    classifier: [['auc'], ['precision_k'], ['brier']],
    forecaster: [['loss_ratio'], ['dm_p'], ['bias']],
    pricing: [['repl_err_median'], ['repl_err_p90'], ['roundtrip_err']],
    descriptive: [['coverage_pct'], ['cells_surviving'], ['edge_pp']],
    tool: [],
  },
  MLAB: {
    ranker: ['Rank IC', 'Excess@h', 'Hit / Precision'],
    classifier: ['AUC', 'Precision@k', 'Brier'],
    forecaster: ['Loss ratio', 'DM p', 'Bias'],
    pricing: ['Repl. err median', 'p90', 'Round-trip'],
    descriptive: ['Coverage', 'Cells surviving', 'Edge'],
  },
  /* metric key → [bar, centre line, which way is better (1 higher · −1 lower · 0 neither), smallest scale].
     div = diverging from the centre line; lift = a precision against its comparator (log scale);
     prop = size from zero. The smallest scale keeps a lone small number from drawing a full bar. */
  BAR: {
    rank_ic: ['div', 0, 1, 0.05], excess_h: ['div', 0, 1, 1], edge_pp: ['div', 0, 1, 1], bias: ['div', 0, 0, 0],
    auc: ['div', 0.5, 1, 0.1], hit_h: ['div', 0.5, 1, 0.1], loss_ratio: ['div', 1, -1, 0.25],
    precision_k: ['lift', 0, 1, 1],
    coverage_pct: ['prop', 0, 1, 1], cells_surviving: ['prop', 0, 1, 1], brier: ['prop', 0, -1, 0.25], dm_p: ['prop', 0, -1, 0.05],
    repl_err_median: ['prop', 0, -1, 0], repl_err_p90: ['prop', 0, -1, 0], roundtrip_err: ['prop', 0, -1, 0], n_obs: ['prop', 0, 0, 0],
  },
  /* column sets: Compare (the default) · Profile · All (the union). ID and Name come first in each. */
  SETS: {
    compare: ['id', 'name', 'rating', 'tier', 'runs', 'horizon', 'm1', 'm2', 'm3', 'live', 'beat', 'churn', 'matured', 'state', 'asof'],
    profile: ['id', 'name', 'class', 'method', 'features', 'inputs', 'period', 'oos', 'universe', 'horizon', 'tier', 'rating'],
    all: ['id', 'name', 'class', 'rating', 'tier', 'runs', 'horizon', 'm1', 'm2', 'm3', 'live', 'beat', 'churn', 'matured', 'state', 'asof',
      'method', 'features', 'inputs', 'period', 'oos', 'universe'],
  },
  SET_LABEL: {
    compare: ['Compare', 'Rating, tier, cadence, horizon, the class’s three metrics and the live record — one line each'],
    profile: ['Profile', 'What each is built on: class, method, features, inputs, the period it was developed on, out-of-sample test, universe'],
    all: ['All', 'Every column — the table scrolls sideways; the id and the name stay put'],
  },
  /* on a phone the Compare set keeps these; the frame may scroll sideways for the rest */
  PHONE: ['id', 'name', 'rating', 'm1', 'live'],
};

/* ---- reading one entry (score first, then std, then the card's older fields) ---- */
function h6ScRow(r) { const s = r && r.c && r.c.score; return s && typeof s === 'object' ? s : null; }
function h6ScStd(r) { const s = r && r.c && r.c.std; return s && typeof s === 'object' ? s : null; }
function h6ScAny() { return h6Rows().some(r => h6ScRow(r) || h6ScStd(r)); }
function h6ScClass(r) {
  const k = String((h6ScRow(r) || {}).class || (h6ScStd(r) || {}).class || '').toLowerCase();
  return H6_SC.CLASS[k] ? k : h6IsTool(r) ? 'tool' : '';
}
function h6ScH(r) {
  const sc = h6ScRow(r) || {}, st = h6ScStd(r) || {};
  const v = !isNil(sc.horizon_sessions) && sc.horizon_sessions !== '' ? sc.horizon_sessions : st.h;
  const n = Number(v);
  return !isNil(v) && v !== '' && Number.isInteger(n) && n > 0 ? n : null;
}
function h6ScBench(r) { return String((h6ScStd(r) || {}).benchmark || (h6ScRow(r) || {}).benchmark || ''); }
function h6ScLive(r) {
  const sc = h6ScRow(r), st = h6ScStd(r);
  const l = (sc && sc.live) || (st && st.live);
  return l && typeof l === 'object' ? l : null;
}
function h6ScState(r) {
  const sc = h6ScRow(r), st = h6ScStd(r);
  const s = String((sc && sc.state) || (st && st.state) || '');
  return H6_SC.STATE[s] ? s : '';
}
function h6ScReason(r) { return String((h6ScStd(r) || {}).reason || ''); }
function h6ScOk(x) { return !!x && x.measurable !== false && !isNil(x.value) && x.value !== '' && typeof x.value !== 'boolean' && isFinite(Number(x.value)); }
/* the declared rows in record order — std.declared carries up to six declared rows plus the engine's derived
   ones (Gini, Brier skill; their source starts "derived:"), the score row the primary and two more. A
   tested/surviving pair of counts reads as one row: "0 of 36". */
function h6ScRows(r) {
  const st = h6ScStd(r), sc = h6ScRow(r);
  let xs = st && Array.isArray(st.declared) && st.declared.length ? st.declared
    : sc ? [sc.primary].concat(Array.isArray(sc.secondary) ? sc.secondary : []) : [];
  xs = xs.filter(x => x && typeof x === 'object');
  const it = xs.findIndex(x => x.key === 'cells_tested'), is = xs.findIndex(x => x.key === 'cells_surviving');
  if (it >= 0 && is >= 0 && h6ScOk(xs[it]) && h6ScOk(xs[is])) {
    const of = Number(xs[it].value);
    const merged = Object.assign({}, xs[is], { of, vs: null });
    const at = Math.min(it, is), drop = Math.max(it, is);
    xs = xs.map((x, i) => (i === at ? merged : x)).filter((x, i) => i !== drop);
  }
  return xs;
}
/* which row is the headline: the primary when it is measurable, else the first measurable row —
   the primary then stays on the card as a quiet "—" beside it */
/* context rows (a sample size, a base rate, a count of cells tested) describe a number; they are never its headline */
const H6_SC_CTX = ['n_obs', 'base_rate', 'cells_tested'];
function h6ScPick(r) {
  const xs = h6ScRows(r), primary = xs[0] || null;
  const cand = x => h6ScOk(x) && !H6_SC_CTX.includes(x.key);
  /* the engine says the live record is the headline when no declared row measures performance */
  if (String((h6ScRow(r) || {}).headline || '') === 'live' && h6ScLive(r)) return { live: true, head: null, rest: xs.slice(0, 3), primary };
  const j = cand(primary) ? 0 : xs.findIndex(cand);
  if (j <= 0) return { live: false, head: primary, rest: [xs[1] || null, xs[2] || null], primary };
  const others = xs.filter((x, i) => i !== 0 && i !== j);
  return { live: false, head: xs[j], rest: [primary, others[0] || null], primary };
}
/* green is a trust signal: a positive number is tinted only on an entry with a usable rating */
function h6ScGreen(r) { return ['FIT', 'LIMITED'].includes(h6ScRc(r)); }
function h6ScRc(r) { return String((h6ScRow(r) || {}).rating || r.h.rc || ''); }
function h6ScRateSlug(r) { const m = H6.RATE[h6ScRc(r)]; return m ? m[0] : 'na'; }
function h6ScTier(r) {
  const sc = h6ScRow(r) || {};
  const t = !isNil(sc.tier) && sc.tier !== '' ? sc.tier : r.h.tier;
  return !isNil(t) && t !== '' && Number.isInteger(Number(t)) ? Number(t) : null;
}
function h6ScFreq(r) {
  const f = r.c.freq;
  if (f && f.scoring) return f;
  const s = (h6ScRow(r) || {}).freq;
  return { scoring: s ? String(s) : 'n/a' };
}
function h6ScFreqKey(r) { return String(h6ScFreq(r).scoring || 'n/a').toLowerCase(); }
function h6ScPublishes(r) { const sc = h6ScRow(r); return sc && typeof sc.publishes_list === 'boolean' ? sc.publishes_list : !!r.c.out; }
function h6ScBeat(r) { const l = h6ScLive(r); return h6ScState(r) === 'measured' && !!l && Number(l.excess_h_mean) > 0; }
function h6ScAsOf(r) { return String((h6ScRow(r) || {}).as_of || (r.c.out && r.c.out.as_of) || (r.c.build && r.c.build.data_snapshot) || ''); }

/* ---- words and numbers ---- */
function h6ScClip(s, n) {
  const t = String(isNil(s) ? '' : s).trim();
  return t.length > n ? t.slice(0, n - 1).replace(/[\s,;·:—–-]+$/, '') + '…' : t;
}
/* a card's name stops before its parenthesis or its dash: "Valuation Lens Suite (8 lenses + …)" → "Valuation Lens Suite" */
function h6ScName(nm) {
  const s = String(nm || '');
  return h6ScClip(s.split(/\s+[—–(]\s*|\s+-\s+/)[0] || s, 40);
}
function h6ScSrc(s) {
  const t = String(s || '').split(/\s+[—–(]|\s+-\s+|:\s/)[0].replace(/\bTradingView\b/g, 'TV').replace(/\bInteractive Brokers\b/g, 'IBKR')
    /* a file path reads as its name: "web/data/options.json" → "options" */
    .replace(/(?:[\w.-]+\/)*([\w-]+)\.(?:json|parquet|csv|py|txt|feather)\b/g, (m, b) => b.replace(/_/g, ' ')).trim();
  return h6ScWords(t || s, 3, 22);
}
/* at most n words (and m characters) — a chip never carries a sentence */
function h6ScWords(s, n, m) {
  const w = String(isNil(s) ? '' : s).trim().split(/\s+/).filter(Boolean);
  const t = w.length > n ? w.slice(0, n).join(' ').replace(/[,;·:—–-]+$/, '') + '…' : w.join(' ');
  return h6ScClip(t, m || 24);
}
function h6ScWc(s) { return String(s || '').split(/\s+/).filter(x => /[A-Za-z]/.test(x)).length; }
function h6ScUnit(u) { return Object.prototype.hasOwnProperty.call(H6_SC.UNIT, u) ? H6_SC.UNIT[u] : (u ? String(u) : ''); }
function h6ScHz(h) { return isNil(h) ? '' : `${h}d`; }
function h6ScKeyLabel(key) {
  const m = H6_SC.KEY[key];
  return m ? m[0] : String(key || 'Metric').replace(/_/g, ' ');
}
/* one number in its unit's style: IC-like ratios 3 dp, percents 1 dp, pp 2 dp, counts compact,
   the vanishingly small as 4e−15; the sign is printed only where it carries meaning */
function h6ScNum(v, unit, key) {
  if (isNil(v) || v === '' || typeof v === 'boolean') return null;
  const x = Number(v);
  if (!isFinite(x)) return null;
  const a = Math.abs(x);
  if (key === 'n_obs' || key === 'cells_tested' || key === 'cells_surviving') {
    return a >= 1e6 ? (x / 1e6).toFixed(1).replace(/\.0$/, '') + 'M' : a >= 1e4 ? Math.round(x / 1e3) + 'k' : fmtInt(x);
  }
  if (key === 'dm_p' && a < 0.001) return '<0.001';
  if (a > 0 && a < 0.001) return x.toExponential(1).replace(/\.0e/, 'e').replace(/-/g, '−').replace('e+', 'e');
  const u = String(unit || '');
  const dp = u === '%' ? (a >= 100 ? 0 : 1) : u === 'x' ? (a < 1 ? 3 : 2) : u === 'days' ? 0
    : u === '' ? (a >= 100 ? 0 : a >= 10 ? 1 : a >= 1 ? 2 : 3) : (a >= 100 ? 0 : a >= 10 ? 1 : 2);
  if (H6_SC.KEY[key] && H6_SC.KEY[key][2]) return h6Signed(x, dp);
  const n = Number(x.toFixed(dp));
  return (n < 0 ? '−' : '') + Math.abs(n).toFixed(dp);
}
function h6ScVs(vs, unit, key) {
  if (isNil(vs) || vs === '') return '';
  /* a two-word unit ("vol pts") is printed once, on the value */
  if (typeof vs === 'number') { const n = h6ScNum(vs, unit, key), u = h6ScUnit(unit); return n === null ? '' : `vs ${n}${u.indexOf(' ') >= 0 ? '' : u}`; }
  return 'vs ' + h6ScWords(String(vs).replace(/^vs\.?\s+/i, ''), 3, 18);
}
/* a reason in two or three words, for a "—" tile; the full reason rides on the hover */
function h6ScWhy(reason, fallback) {
  const s = String(reason || '').trim();
  if (!s) return fallback || 'not declared';
  const t = s.toLowerCase();
  const map = [[/never tested/, 'never tested'], [/forward\b.*\btest|not tested|untested/, 'not tested'], [/horizon/, 'no horizon'], [/matur|too young/, 'not matured'],
    [/no (pick )?list|publishes no/, 'no list'], [/forward/, 'no forward claim'], [/\btool\b/, 'a tool'],
    [/not (in|on) the (record|card)|not in (the )?record|not recorded/, 'not recorded'], [/no score|not ranked/, 'no score'],
    [/not computed/, 'not computed'], [/descriptive/, 'descriptive only']];
  for (const [re, w] of map) if (re.test(t)) return w;
  const first = s.split(/\s*[;:(—]\s*/)[0] || s;          // the first clause: "rule board; IC not measured" → "rule board"
  const w = first.split(/\s+/);
  return w.length <= 3 ? first.replace(/[.;:,]+$/, '') : w.slice(0, 3).join(' ').replace(/[.;:,—–-]+$/, '') + '…';
}
/* a metric row → what a tile or a cell prints */
function h6ScMetric(row, h, noGreen) {
  const key = String(row.key || ''), unit = String(row.unit || '');
  const label = h6ScKeyLabel(key), meta = H6_SC.KEY[key];
  const head = `${label} — ${meta ? meta[1] : 'a metric outside the standard vocabulary.'}` +
    ((key === 'excess_h' || key === 'hit_h') && h ? ` Horizon: ${h} trading session${h === 1 ? '' : 's'}.` : '');
  const val = row.measurable === false ? null : h6ScNum(row.value, unit, key);
  if (val === null) {
    return { label, miss: true, why: h6ScWhy(row.reason, 'not measured'),
      tip: `${head}\nNot measurable: ${row.reason || 'no value in the record'}${row.source ? `\nSource: ${row.source}` : ''}` };
  }
  const vs = h6ScVs(row.vs, unit, key), u = h6ScUnit(unit);
  const ci = Array.isArray(row.ci) && row.ci.length === 2 && h6ScNum(row.ci[0], unit, key) !== null && h6ScNum(row.ci[1], unit, key) !== null
    ? `likely range ${h6ScNum(row.ci[0], unit, key)} to ${h6ScNum(row.ci[1], unit, key)}${u}` : '';
  const sign = meta && meta[2] ? (Number(row.value) > 0 ? (noGreen ? '' : 'bull') : Number(row.value) < 0 ? 'bear' : '') : '';
  const of = !isNil(row.of) && isFinite(Number(row.of)) ? h6ScNum(row.of, '', 'cells_tested') : null;
  const unitOut = of !== null ? `of ${of}` : u;
  const win = h6ScWords(String(row.window || '').split(/\s+·\s+/)[0], 3, 18);
  return { label, miss: false, val, unit: unitOut, vs, window: win, sign,
    tip: [head, [of !== null ? `${val} of ${of} tested cells` : `${val}${u}`, ci, vs].filter(Boolean).join(' · '), row.window ? `Window: ${row.window}` : '',
      row.source ? `Source: ${row.source}` : ''].filter(Boolean).join('\n') };
}

/* ---- the parts of a card ---- */
/* one metric tile: label · big value + small unit · "vs" + window. Missing = a quiet "—" + a short reason */
function h6ScTile(row, h, opt) {
  const o = opt || {};
  const cls = 'h6-st' + (o.primary ? ' h6-st-p' : '');
  if (!row || typeof row !== 'object') {
    return `<div class="${cls} h6-st-na"${h6TipAttr(o.missTip || `${o.label || 'This metric'} — not declared on the card yet`, true)}>` +
      `<span class="h6-st-k">${esc(o.label || 'Metric')}</span><span class="h6-st-v">—</span><span class="h6-st-c"><span>${esc(o.miss || 'not declared')}</span></span></div>`;
  }
  const m = h6ScMetric(row, h, o.noGreen);
  if (m.miss) {
    return `<div class="${cls} h6-st-na"${h6TipAttr(m.tip, true)}><span class="h6-st-k">${esc(m.label)}</span>` +
      `<span class="h6-st-v">—</span><span class="h6-st-c"><span>${esc(m.why)}</span></span></div>`;
  }
  const cap = [m.vs, o.noWindow ? '' : m.window].filter(Boolean);
  return `<div class="${cls}"${h6TipAttr(m.tip, true)}><span class="h6-st-k">${esc(m.label)}</span>` +
    `<span class="h6-st-v"><b class="${m.sign}">${esc(m.val)}</b>${m.unit ? `<small>${esc(m.unit)}</small>` : ''}</span>` +
    `<span class="h6-st-c">${cap.map(x => `<span>${esc(x)}</span>`).join(' ')}</span></div>`;
}
/* the shape of the forward record: one tiny bar per published list (open-ended excess vs SPY) */
function h6ScBars(r) {
  const svg = h6VintMini(r.c.vintages, { w: 4, g: 2, h: 16, max: 10 });
  return svg ? `<span class="h6-st-bars"${h6TipAttr('Each bar is one published list: its picks’ return minus SPY’s since it came out (open-ended, to today). Above the line = ahead of SPY.')}>${svg}</span>` : '';
}
/* the LIVE tile: the published lists scored at the model's own horizon */
function h6ScLiveTile(r, opt) {
  const o = opt || {};
  const st = h6ScState(r), l = h6ScLive(r), h = h6ScH(r), tool = h6IsTool(r);
  const bench = (l && l.vs) || 'SPY';
  const basis = l && l.basis ? String(l.basis) : '', dbasis = l && l.declared_basis ? String(l.declared_basis) : '';
  const off = !!basis && !!dbasis && basis !== dbasis;
  const base = `LIVE — the model’s own published lists, each scored ${h ? `${h} session${h === 1 ? '' : 's'} after it came out` : 'at its horizon'}` +
    `${basis ? ` (${basis})` : ''} against ${bench}: the average excess return, give or take one standard error, and how many lists beat ${bench}.` +
    (off ? `\nThe model’s own claim is measured ${dbasis}; this live read is ${basis}, so the two are not the same bet.` : '') +
    (l && Number(l.vintages_unpriced) > 0 ? `\n${fmtInt(l.vintages_unpriced)} published list${Number(l.vintages_unpriced) === 1 ? ' has' : 's have'} no price series here and ${Number(l.vintages_unpriced) === 1 ? 'is' : 'are'} not scored.` : '');
  const head = `<span class="h6-st-k">Live${h6ScBars(r)}</span>`;
  const offCap = off ? ` <span class="h6-st-off">${esc(basis)}</span>` : '';
  const tile = (na, v, cap, tip) => `<div class="h6-st h6-st-live${o.primary ? ' h6-st-p' : ''}${na ? ' h6-st-na' : ''}"${h6TipAttr(tip, true)}>${head}` +
    `<span class="h6-st-v">${v}</span><span class="h6-st-c">${cap}${offCap}</span></div>`;
  const now = l && l.now && !isNil(l.now.mean_excess)
    ? `Today’s open-ended read: ${h6Signed(l.now.mean_excess, 2)} pp over ${fmtInt(l.now.n)} lists, ${fmtInt(l.now.beat)} ahead.` : '';
  const next = l && l.next_matures ? `Next list to mature: ${l.next_matures}.` : '';
  if (st === 'measured' && l && !isNil(l.excess_h_mean) && isFinite(Number(l.excess_h_mean))) {
    const x = Number(l.excess_h_mean), se = isNil(l.excess_h_se) ? null : Math.abs(Number(l.excess_h_se));
    const beat = isNil(l.beat_h) ? null : Math.round(Number(l.beat_h) * 100);
    const lines = [base, `${h6Signed(x, 2)} pp${se === null ? '' : ` ± ${se.toFixed(2)}`} over ${fmtInt(l.vintages_matured)} matured of ${fmtInt(l.vintages_total)} lists` +
      (beat === null ? '' : ` · ${beat}% of them beat ${bench}`)];
    if (!isNil(l.hit_h)) lines.push(`Picks beating ${bench}: ${Math.round(Number(l.hit_h) * 100)}%${isNil(l.n_picks) ? '' : ` of ${fmtInt(l.n_picks)}`}`);
    if (!isNil(l.target_hit_h)) lines.push(`Picks reaching the target inside the horizon: ${Math.round(Number(l.target_hit_h) * 100)}%`);
    if (!isNil(l.ic_h)) lines.push(`Rank IC at ${h6ScHz(h)}: ${h6Signed(l.ic_h, 3)}${Number(l.ic_n) > 0 ? ` over ${fmtInt(l.ic_n)} list${Number(l.ic_n) === 1 ? '' : 's'}` : ''}`);
    if (now) lines.push(now);
    if (next) lines.push(next);
    const v = `<b class="${x > 0 ? (h6ScGreen(r) ? 'bull' : '') : x < 0 ? 'bear' : ''}">${h6Signed(x, Math.abs(x) >= 10 ? 1 : 2)}</b><small>pp</small>` +
      (se === null ? '' : `<small class="h6-st-se">±${se.toFixed(se >= 10 ? 0 : 1)}</small>`);
    return tile(false, v, `<span>${fmtInt(l.vintages_matured)} matured</span>${beat === null ? '' : ` <span>${beat}% beat</span>`}`, lines.join('\n'));
  }
  if (st === 'early') {
    const tot = l ? Number(l.vintages_total) || 0 : 0;
    const first = l && l.next_matures ? h6D(l.next_matures) : '';
    const done = `${fmtInt((l && l.vintages_matured) || 0)}/${fmtInt(tot)} matured`;
    return tile(true, 'early', `<span>${first ? `matures ${esc(first)}` : tot ? done : 'not yet matured'}</span>`,
      [base, `Early: it publishes lists, but none is ${h ? h + ' session' + (h === 1 ? '' : 's') : 'a full horizon'} old yet${tot ? ` (${done} of its lists)` : ''}.`, next, now].filter(Boolean).join('\n'));
  }
  if (st === 'n/a') {
    const why = h6ScReason(r);
    return tile(true, 'n/a', `<span>${tool ? 'a tool' : esc(why ? h6ScWhy(why, 'no list') : 'no list')}</span>`,
      `${base}\nNothing to track: ${why || (tool ? 'a tool makes no forward claim' : 'this model publishes no list of names')}.`);
  }
  if (st === 'not_measurable') {
    return tile(true, '—', `<span>${esc(h6ScWhy(h6ScReason(r), 'not measurable'))}</span>`, `${base}\nNot measurable: ${h6ScReason(r) || 'no reason given'}.`);
  }
  return tile(true, '—', `<span>not tracked</span>`, `${base}\nNot in the feed yet.`);
}
/* the four tiles: primary · LIVE / secondary · secondary. A tool has no claim: its tiles say what it feeds. */
function h6ScTilesHtml(r) {
  const h = h6ScH(r);
  if (h6IsTool(r) || h6ScClass(r) === 'tool') {
    const reach = Array.isArray(r.h.reach) ? r.h.reach.length : 0;
    const lv = r.h.lv;
    return h6ScTile(null, h, { primary: true, label: 'Performance', miss: 'no claim',
        missTip: 'A tool makes no performance claim — it is reviewed for correctness, not scored on outcomes.' }) +
      h6ScLiveTile(r) +
      `<div class="h6-st${reach ? '' : ' h6-st-na'}"${h6TipAttr(reach ? 'Models that read this tool, directly or downstream: ' + r.h.reach.join(', ') : 'No model declares that it reads this tool')}>` +
        `<span class="h6-st-k">Feeds</span><span class="h6-st-v">${reach ? `<b>${fmtInt(reach)}</b><small>model${reach === 1 ? '' : 's'}</small>` : '—'}</span>` +
        `<span class="h6-st-c"><span>${reach ? 'downstream' : 'none declared'}</span></span></div>` +
      `<div class="h6-st${lv ? '' : ' h6-st-na'}"${h6TipAttr(lv ? `Last reviewed for correctness on ${lv}` : 'No review date on the card')}>` +
        `<span class="h6-st-k">Reviewed</span><span class="h6-st-v">${lv ? `<b>${esc(h6D(lv))}</b>` : '—'}</span>` +
        `<span class="h6-st-c"><span>${lv ? esc(h6Rel(lv) || 'for correctness') : 'no date'}</span></span></div>`;
  }
  const k = h6ScClass(r), pick = h6ScPick(r), p = pick.head, sec = pick.rest;
  const declared = !!(h6ScStd(r) || h6ScRow(r)), noGreen = !h6ScGreen(r);
  /* a slot with no row is labelled with the class's next unused key, so the tile still says what it should hold */
  const used = [p, ...sec].filter(Boolean).map(x => x.key).concat(h6ScRows(r).some(x => !isNil(x.of)) ? ['cells_tested'] : []);
  if (pick.live) {
    const spare0 = ((H6_SC.VOCAB[k] || []).filter(x => !used.includes(x)));
    const fill = row => row ? h6ScTile(row, h, { noWindow: true, noGreen }) : h6ScTile(null, h, { label: spare0.length ? h6ScKeyLabel(spare0.shift()) : 'Metric',
      miss: 'not recorded', missTip: 'The development record has no value for it.' });
    return h6ScLiveTile(r, { primary: true }) + fill(sec[0] || null) + fill(sec[1] || null) + fill(sec[2] || null);
  }
  const spare = ((H6_SC.VOCAB[k] || []).filter(x => !used.includes(x)));
  const slot = (row, opt) => {
    opt.noGreen = noGreen;
    if (row) return h6ScTile(row, h, opt);
    const key = spare.shift();
    return h6ScTile(null, h, Object.assign({ label: key ? h6ScKeyLabel(key, h) : (opt.primary ? 'Primary metric' : 'Metric'),
      miss: declared ? 'not recorded' : 'not declared',
      missTip: `${key ? `${h6ScKeyLabel(key, h)} — ${(H6_SC.KEY[key] || ['', ''])[1]}\n` : ''}${declared ? 'The development record has no value for it.' : 'The card does not declare its performance standard yet.'}` }, opt));
  };
  return slot(p, { primary: true }) + h6ScLiveTile(r) + slot(sec[0] || null, { noWindow: true }) + slot(sec[1] || null, { noWindow: true });
}
function h6ScRateHtml(r, small) {
  const sc = h6ScRow(r) || {};
  const rr = sc.rating && sc.rating !== r.h.rc
    ? { id: r.id, c: r.c, h: Object.assign({}, r.h, { rc: sc.rating, rating_full: sc.rating_full || r.h.rating_full }) } : r;
  return h6RateHtml(rr, small ? null : { big: true });
}
function h6ScClassHtml(k) {
  if (!k) return `<span class="h6-sc-cls h6-sc-cls-none"${h6TipAttr('Performance class not declared on the card yet — the class sets which numbers the model is judged by')}>class —</span>`;
  const m = H6_SC.CLASS[k];
  return `<span class="h6-sc-cls h6-sc-cls-${k}"${h6TipAttr(`${m[0]} — ${m[2]}`)}>${esc(m[0])}</span>`;
}
function h6ScChips(xs, max, cls, what, fmt) {
  const list = (Array.isArray(xs) ? xs : []).map(x => String(isNil(x) ? '' : x).trim()).filter(Boolean);
  if (!list.length) return '';
  const f = fmt || (s => h6ScClip(s, 22));
  const rest = list.slice(max);
  return list.slice(0, max).map(x => `<span class="h6-sc-chip ${cls}"${h6TipAttr(`${what[0]}: ${x}`)}>${esc(f(x))}</span>`).join('') +
    (rest.length ? `<span class="h6-sc-chip h6-sc-more"${h6TipAttr(`More ${what[1]}:\n` + rest.join('\n'), true)}>+${rest.length}</span>` : '');
}
function h6ScFeats(r) {
  const f = (h6ScRow(r) || {}).features;
  return Array.isArray(f) && f.length ? f : (r.c.inputs ? [r.c.inputs] : []);
}
function h6ScIns(r) {
  const f = (h6ScRow(r) || {}).inputs;
  return Array.isArray(f) && f.length ? f : (Array.isArray(r.c.sources) ? r.c.sources.map(s => s && s.name) : []);
}
function h6ScMethod(r) { return String((h6ScRow(r) || {}).method || r.c.method_name || ''); }
/* the built-on row inside a word budget (a whole card carries ≤45 words): the method, the first
   feature and the first input always; more features, then a second input, while words are left;
   the rest fold into a "+n" chip whose hover lists them */
function h6ScBuiltHtml(r, budget) {
  const m = h6ScMethod(r);
  const mt = m ? h6ScWords(m, 3, 26) : '';
  const fs = h6ScFeats(r).map(x => String(isNil(x) ? '' : x).trim()).filter(Boolean);
  const seen = new Set();
  const ins = h6ScIns(r).map(x => String(isNil(x) ? '' : x).trim()).filter(Boolean)
    .filter(x => { const k = h6ScSrc(x).toLowerCase(); if (seen.has(k)) return false; seen.add(k); return true; });
  let left = (isNil(budget) ? 8 : budget) - h6ScWc(mt);
  const fShow = [], iShow = [];
  const take = (arr, out, max, force) => {
    for (const x of arr) {
      if (out.length >= max) break;
      const t = out === iShow ? h6ScSrc(x) : h6ScWords(x, 3, 22);
      if (!force(out) && h6ScWc(t) > left) break;
      out.push([x, t]); left -= h6ScWc(t);
    }
  };
  take(fs.slice(0, 1), fShow, 1, () => true);
  take(ins.slice(0, 1), iShow, 1, () => true);
  take(fs.slice(1), fShow, 4, () => false);
  take(ins.slice(1), iShow, 3, () => false);
  const chips = (shown, all, cls, what) => shown.map(([x, t]) => `<span class="h6-sc-chip ${cls}"${h6TipAttr(`${what[0]}: ${x}`)}>${esc(t)}</span>`).join('') +
    (all.length > shown.length ? `<span class="h6-sc-chip h6-sc-more"${h6TipAttr(`More ${what[1]}:\n` + all.slice(shown.length).join('\n'), true)}>+${all.length - shown.length}</span>` : '');
  return (mt ? `<span class="h6-sc-chip h6-sc-meth"${h6TipAttr(`Method: ${r.c.method || m}`)}>${esc(mt)}</span>` : '') +
    chips(fShow, fs, 'h6-sc-feat', ['Key feature', 'key features']) + chips(iShow, ins, 'h6-sc-in', ['Data input', 'data inputs']);
}
/* "2003-01→2015-12" → "2003–15"; "not stated" / "n/a" → nothing */
function h6ScSpan(s) {
  const t = String(s || '').trim();
  if (!t || /^(n\/a|none|not stated|—|-)$/i.test(t)) return '';
  const m = /^(\d{4})(?:-\d{2})?\s*(?:→|->|–|—|to)\s*(\d{4})(?:-\d{2})?$/.exec(t);
  if (!m) return h6ScClip(t, 14);
  return m[1] === m[2] ? m[1] : `${m[1]}–${m[1].slice(0, 2) === m[2].slice(0, 2) ? m[2].slice(2) : m[2]}`;
}
function h6ScPeriodHtml(r, bare) {
  const p = (h6ScRow(r) || {}).period;
  if (!p || typeof p !== 'object') return '';
  const tr = h6ScSpan(p.train), te = h6ScSpan(p.test);
  if (!tr && !te) return '';
  const oos = String(p.oos || '');
  const tip = `Developed on — trained ${p.train || '—'}, tested ${p.test || '—'}` +
    (oos && oos !== 'none' ? `, out of sample by ${oos}.` : '; no out-of-sample scheme.');
  return `<span class="h6-sc-per"${h6TipAttr(tip)}>${bare ? '' : '<small>Dev</small>'}${tr ? `<span>${esc(tr)}</span>` : ''}` +
    `${te ? `<span class="${tr ? 'te' : ''}">${esc(te)}</span>` : ''}</span>`;
}
function h6ScUnivHtml(r) {
  const u = (h6ScRow(r) || {}).universe || r.c.universe;
  if (!u) return '';
  const s = String(u).split(/\s*;\s*|,\s+|\s+\(/)[0].trim();      // a clause, not a thousands comma ("~1,800 names")
  const hz = h6ScH(r) ? '' : ((h6ScRow(r) || {}).horizon_text || r.c.horizon || '');
  return `<span class="h6-sc-un"${h6TipAttr('Universe: ' + u + (hz ? '\nHorizon: ' + hz : ''), true)}>${esc(h6ScWords(s || u, 3, 22))}</span>`;
}
function h6ScHzHtml(r) {
  const h = h6ScH(r), txt = (h6ScRow(r) || {}).horizon_text || r.c.horizon || '';
  if (h) {
    return `<span class="h6-sc-hz"${h6TipAttr(`Horizon: ${h} trading session${h === 1 ? '' : 's'} — the window its performance is measured over${txt ? '\n' + txt : ''}`, true)}>${esc(h6ScHz(h))}</span>`;
  }
  return '';
}
function h6ScMonHtml(r) {
  if (h6IsTool(r)) {
    return `<span class="h6-sc-mon h6-dim"${h6TipAttr('A tool is reviewed for correctness; it is not monitored for drift or outcomes')}>not monitored</span>`;
  }
  const m = (h6ScRow(r) || {}).monitoring, has = !!m && typeof m === 'object';
  const psi = has && typeof m.psi_max === 'number' && isFinite(m.psi_max) ? m.psi_max : null;
  const pt = psi === null ? 'mute' : psi >= 0.25 ? 'bad' : psi >= 0.10 ? 'warn' : 'good';
  const an = has && !isNil(m.alerts_n) && m.alerts_n !== '' && isFinite(Number(m.alerts_n)) ? Number(m.alerts_n) : null;
  const at = an === null ? 'mute' : an === 0 ? 'good' : h6Tone(m.sev) === 'bad' ? 'bad' : 'warn';
  const psiTip = 'PSI (population stability) = how far today’s inputs have drifted from the data the model was built on. Under 0.10 stable · 0.10–0.25 watch · above 0.25 breach.\n' +
    (psi === null ? (has ? 'No drift check is wired for this model yet.' : 'Not in the feed yet.') : `Worst feature now: ${psi.toFixed(2)}`);
  const alTip = 'Monitoring alerts open on this model — checks on watch or in breach.\n' + (an === null ? 'Not in the feed yet.' : `${fmtInt(an)} open now`);
  return `<span class="h6-sc-mon"><span${h6TipAttr(psiTip, true)}><i class="h6-dot h6-t-${pt}"></i>PSI</span>` +
    `<span${h6TipAttr(alTip, true)}><i class="h6-dot h6-t-${at}"></i>${an ? `${fmtInt(an)} alert${an === 1 ? '' : 's'}` : 'Alerts'}</span></span>`;
}
/* THE CARD. Six rows, the same six on every card, so the rows line up across a row of cards. */
function h6ScCard(r) {
  const c = r.c, asof = h6ScAsOf(r);
  const tone = (H6.RATE[h6ScRc(r)] || [0, 'mute'])[1];
  return `<article class="h6-sc h6-tone-${tone}">` +
    `<header class="h6-sc-h"><a class="h6-sc-nm" href="${h6Href(r.id)}"${h6TipAttr([`${r.id} — ${c.name || ''}`, c.problem || ''].filter(Boolean).join('\n'), true)}>` +
      `<span class="h6-id">${esc(r.id)}</span><b>${esc(h6ScName(c.name))}</b></a>${h6ScRateHtml(r)}</header>` +
    `<div class="h6-sc-p">${h6ScClassHtml(h6ScClass(r))}${h6TierHtml(h6ScTier(r))}${h6FreqHtml(h6ScFreq(r))}${h6ScHzHtml(r)}${h6PinBtn(r.id)}</div>` +
    `<div class="h6-sc-b"${h6TipAttr('Built on — the method, its key features and the data it reads')}>${h6ScBuiltHtml(r) || '<span class="h6-dim">—</span>'}</div>` +
    `<div class="h6-sc-x">${h6ScPeriodHtml(r)}${h6ScUnivHtml(r)}</div>` +
    `<div class="h6-sts">${h6ScTilesHtml(r)}</div>` +
    `<footer class="h6-sc-f">${h6ScMonHtml(r)}<span class="h6-sc-asof"${h6TipAttr(asof ? `Figures as of ${asof}` : 'No as-of date in the feed')}>${esc(asof ? h6D(asof) : '—')}</span>` +
      `<a class="h6-sc-open" href="${h6Href(r.id)}"${h6TipAttr('Everything about it — summary, outputs, development, validation, monitoring')}>Open</a></footer></article>`;
}

/* ---- the page. Iteration 2 (2026-10-07, the owner: "a lot of space is wasted … hard to compare
   models"): two lines of controls, then the COMPARISON MATRIX (the default view) or the cards. The
   verdict strip and the "n of m" line are gone — the rating chips ARE the rating filter and carry
   its counts. ---- */
function h6ScSt() {
  const s = MRM.h6;
  if (!s.sc || typeof s.sc !== 'object') s.sc = {};
  const st = s.sc;
  if (!st.f || typeof st.f !== 'object') st.f = {};
  if (typeof st.q !== 'string') st.q = '';
  if (st.view !== 'cards') st.view = 'table';
  if (!Object.prototype.hasOwnProperty.call(H6_SC.SETS, st.cols)) st.cols = 'compare';
  return st;
}
function h6ScView() { return h6ScSt().view; }
/* the address carries the view, the column set and the filters ("+"-joined slugs):
   #mrm/scorecard/table · #mrm/scorecard/table/profile+ranker · #mrm/scorecard/cards/t2+live.
   No view word reads as the table, so a link from before the views (#mrm/scorecard/ranker+t2) still works. */
function h6ScFromSlugs(str) {
  const f = {}, o = { f, view: 'table', cols: 'compare' };
  const own = (obj, k) => Object.prototype.hasOwnProperty.call(obj, k);
  const rates = Object.values(H6.RATE).map(m => m[0]).concat(['na']);
  String(str || '').split(/[+,\s/]/).map(x => x.trim().toLowerCase()).filter(Boolean).forEach(x => {
    if (x === 'table' || x === 'cards') o.view = x;
    else if (own(H6_SC.SETS, x)) o.cols = x;
    else if (x === 'models' || own(H6_SC.CLASS, x)) f.cls = x;
    else if (/^t[1-4]$/.test(x)) f.tier = x;
    else if (rates.includes(x)) f.rating = x;
    else if (/^runs-[a-z]+$/.test(x)) f.runs = x.slice(5);
    else if (x === 'list' || x === 'pins') f[x] = true;
    else if (x === 'live' || x === 'beat') f.live = x;
  });
  return o;
}
function h6ScSlugs() {
  const f = h6ScSt().f, out = [];
  if (f.cls) out.push(f.cls);
  if (f.tier) out.push(f.tier);
  if (f.rating) out.push(f.rating);
  if (f.runs) out.push('runs-' + f.runs);
  if (f.list) out.push('list');
  if (f.pins) out.push('pins');
  if (f.live) out.push(f.live);
  return out;
}
function h6ScHash() {
  const st = h6ScSt(), s = h6ScSlugs();
  if (st.view === 'table' && st.cols !== 'compare') s.unshift(st.cols);
  return `#mrm/scorecard/${st.view}${s.length ? '/' + s.join('+') : ''}`;
}
function h6ScRoute(chip) {
  const o = h6ScFromSlugs(chip), st = h6ScSt();
  st.f = o.f; st.view = o.view; st.cols = o.cols; st.more = false;
}
function h6ScMatch(r, f, q) {
  if (f.cls === 'models' ? h6IsTool(r) : f.cls === 'tool' ? !h6IsTool(r) : (f.cls && h6ScClass(r) !== f.cls)) return false;
  if (f.tier && h6ScTier(r) !== Number(f.tier.slice(1))) return false;
  if (f.rating && h6ScRateSlug(r) !== f.rating) return false;
  if (f.runs && (H6.FREQ[h6ScFreqKey(r)] || [0, 'na'])[1] !== f.runs) return false;
  if (f.list && !h6ScPublishes(r)) return false;
  if (f.pins && !h6IsPinned(r.id)) return false;
  if (f.live === 'live' && !['measured', 'early'].includes(h6ScState(r))) return false;
  if (f.live === 'beat' && !h6ScBeat(r)) return false;
  if (q) {
    const hay = [r.id, r.c.name, r.c.problem, h6ScMethod(r), h6ScClass(r), h6ScRc(r), r.c.universe,
      h6ScFeats(r).join(' '), h6ScIns(r).join(' '), (h6ScPick(r).head || {}).key].filter(Boolean).join(' ').toLowerCase();
    if (!hay.includes(q)) return false;
  }
  return true;
}
function h6ScFilter(all) {
  const st = h6ScSt(), q = String(st.q || '').trim().toLowerCase();
  return all.filter(r => h6ScMatch(r, st.f, q));
}

/* ---- the comparison matrix: each class's own three metric columns, compared inside the class ---- */
/* the record row behind one of a class's metric columns: the first measurable alternative, else the
   first one the record names (its "—" and its reason), else nothing (not declared) */
function h6ScSlotRow(r, k, i) {
  const keys = (H6_SC.MCOLS[k] || [])[i];
  if (!keys) return null;
  const xs = h6ScRows(r);
  const found = keys.map(key => xs.find(x => x.key === key)).filter(Boolean);
  return found.find(h6ScOk) || found[0] || null;
}
function h6ScLiveX(r) {
  const l = h6ScLive(r);
  return h6ScState(r) === 'measured' && l && !isNil(l.excess_h_mean) && isFinite(Number(l.excess_h_mean)) ? Number(l.excess_h_mean) : null;
}
/* the comparator's own number, from the record's "vs": a number as it is, or the last number in a
   phrase ("12-1 momentum +0.0071" → 0.0071, "decile 1 51.8%" → 51.8); null when it names none */
function h6ScVsNum(vs) {
  if (typeof vs === 'number') return isFinite(vs) ? vs : null;
  const m = /([+\-−]?\d+(?:\.\d+)?)\s*(?:%|pp|bp|×|x|vol pts)?\s*$/.exec(String(isNil(vs) ? '' : vs).trim());
  if (!m) return null;
  const n = Number(m[1].replace('−', '-'));
  return isFinite(n) ? n : null;
}
/* the comparator for a caption: its number in the metric's own format ("vs +0.007"), else its first word */
function h6ScVsShort(row) {
  const vs = row.vs;
  if (isNil(vs) || vs === '' || !isNil(row.of)) return '';
  const unit = String(row.unit || ''), key = String(row.key || '');
  const n = h6ScVsNum(vs);
  if (n !== null) {
    const t = h6ScNum(n, unit, key), u = h6ScUnit(unit);
    return t === null ? '' : `vs ${t}${u && u.indexOf(' ') < 0 ? u : ''}`;
  }
  const s = String(vs).replace(/^vs\.?\s+/i, '').trim();
  return 'vs ' + (s.length <= 14 ? s : `${s.split(/\s+/)[0].slice(0, 12)}…`);
}
/* where a metric's bar goes, in its column's own terms: the signed distance from the column's centre
   line, or (prop) its size from zero. bp read as pp, a share given in % as a fraction, a precision
   against its comparator as a log-ratio (twice the comparator is one step), a surviving count as its
   share of the cells tested. */
function h6ScBarVal(row) {
  if (!h6ScOk(row)) return null;
  const key = String(row.key || ''), spec = H6_SC.BAR[key];
  if (!spec) return null;
  const u = String(row.unit || '');
  let v = Number(row.value);
  if (u === 'bp') v /= 100;
  const share = u === '%' && (key === 'hit_h' || key === 'coverage_pct');
  if (share) v /= 100;
  const fam = share ? 'share' : u === 'bp' ? 'pp' : u;
  if (spec[0] === 'lift') {
    const base = u === 'x' ? 1 : h6ScVsNum(row.vs);
    const L = base > 0 && v > 0 ? v / base : null;
    return L ? { kind: 'div', d: Math.log2(L), better: spec[2], fam: 'lift', key } : null;
  }
  if (spec[0] === 'div') return { kind: 'div', d: v - spec[1], better: spec[2], fam, key };
  if (key === 'cells_surviving') {
    const of = Number(row.of);
    return of > 0 ? { kind: 'prop', d: v / of, better: spec[2], fam: 'share', key } : null;
  }
  return { kind: 'prop', d: v, better: spec[2], fam, key };
}
/* a class's bar scales: per metric column and unit family, the largest distance anywhere in the class
   (every row of it, not only the rows a filter leaves, so a bar keeps its length when the filter
   changes), never below the metric's own smallest scale — a lone small number does not draw a full bar */
function h6ScCtx(k) {
  const mx = {}, n = {};
  const put = (id, d) => { if (isFinite(d)) { mx[id] = Math.max(mx[id] || 0, Math.abs(d)); n[id] = (n[id] || 0) + 1; } };
  h6Rows().filter(r => h6ScClass(r) === k).forEach(r => {
    for (let i = 0; i < 3; i++) { const b = h6ScBarVal(h6ScSlotRow(r, k, i)); if (b) put(i + '|' + b.fam, b.d); }
    const x = h6ScLiveX(r);
    if (x !== null) put('live', x);
  });
  return {
    k,
    scale: (i, b) => Math.max((H6_SC.BAR[b.key] || [])[3] || 0, mx[i + '|' + b.fam] || 0),
    live: () => Math.max(1, mx.live || 0),
    /* a size-only bar with no natural scale needs a second number in its class to be scaled against */
    lone: (i, b) => b.kind === 'prop' && !((H6_SC.BAR[b.key] || [])[3]) && (n[i + '|' + b.fam] || 0) < 2,
  };
}
/* how good a metric cell is, for sorting: its place on its column's scale, turned so that higher is
   better (a smaller error or a loss ratio under 1 counts as better) */
function h6ScGood(r, k, i, ctx) {
  const row = h6ScSlotRow(r, k, i);
  if (!h6ScOk(row)) return null;
  const b = h6ScBarVal(row);
  if (!b) return Number(row.value) * (((H6_SC.BAR[row.key] || [])[2]) || 1);
  return (b.d / (ctx.scale(i, b) || 1)) * (b.better || 1);
}
/* a 40-px bar: diverging from a centre line, or growing from the left. Colour says only which way is
   better — green where the row's rating earns it, red the other way, grey for size alone. */
function h6ScMiniBar(b, scale, noGreen) {
  if (!b) return '<span class="h6-mb h6-mb-none" aria-hidden="true"></span>';
  const s = scale > 0 ? Math.min(1, Math.abs(b.d) / scale) : 0;
  const pc = x => `${(x * 100).toFixed(1)}%`;
  if (b.kind === 'prop') return `<span class="h6-mb" aria-hidden="true">${s > 0 ? `<i style="width:${pc(s)}"></i>` : ''}</span>`;
  const dir = !b.better || !b.d ? '' : (b.d > 0) === (b.better > 0) ? 'up' : 'dn';
  const w = s / 2;
  return `<span class="h6-mb h6-mb-div" aria-hidden="true">${w > 0 ? `<i class="${dir === 'up' && noGreen ? '' : dir}" ` +
    `style="left:${pc(b.d > 0 ? 0.5 : 0.5 - w)};width:${pc(w)}"></i>` : ''}</span>`;
}
function h6ScBarNote(b, k) {
  if (!b) return '';
  const who = `the other ${((H6_SC.CLASS[k] || [])[1] || 'models').toLowerCase()}`;
  if (b.fam === 'lift') return `Bar: how many times its comparator, against ${who} (log scale); the centre line is the comparator.`;
  if (b.key === 'auc' || b.key === 'hit_h') return `Bar: against ${who}; the centre line is a coin flip (0.5).`;
  if (b.key === 'loss_ratio') return `Bar: against ${who}; the centre line is the naive forecast (1.0) — left of it is better.`;
  if (b.kind === 'div') return `Bar: against ${who}; the centre line is 0.`;
  if (b.key === 'coverage_pct') return 'Bar: the share of the universe it covers.';
  if (b.key === 'cells_surviving') return 'Bar: the share of the tested cells that survive.';
  return `Bar: its size against ${who}${b.better < 0 ? ' — shorter is better' : ''}.`;
}
/* a not-measurable reason in at most two words for a matrix cell (the full reason rides on the hover) */
function h6ScWhy2(reason, fallback) {
  const s = String(reason || '').trim(), t = s.toLowerCase();
  if (!s) return fallback || 'not declared';
  const map = [[/^≈\s*0/, '≈ 0'], [/^range\b/, 'mixed'], [/never ranked/, 'never ranked'],
    [/\b0 of \d+\b.*tested|no (forward |held-out |structure-level )?(p&l )?test|never tested|not tested|untested/, 'not tested'],
    [/live scoreboard/, 'live only'], [/pre-rebuild/, 'pre-rebuild'], [/rule screen/, 'rule screen'], [/rule board/, 'rule board'],
    [/per[- ]lens/, 'per lens'], [/multiplicity/, 'uncorrected'], [/no (matched )?control/, 'no control'], [/probabilit/, 'no probability'],
    [/not logged/, 'not logged'], [/no (error )?stat\b/, 'no statistic'], [/not recorded|not in the record|not measured|no .*figure/, 'not recorded'],
    [/horizon/, 'no horizon'], [/matur/, 'not matured'], [/no (pick )?list|publishes no/, 'no list']];
  for (const [re, w] of map) if (re.test(t)) return w;
  const w = (s.split(/\s*[;:(—,]\s*/)[0] || s).split(/\s+/);
  return w.length <= 2 ? w.join(' ') : `${w.slice(0, 2).join(' ')}…`;
}
/* a quiet cell: an empty bar slot, "—" (or a word) and a two-word reason; the full story on hover */
function h6ScMcNa(main, cap, tip) {
  return `<span class="h6-mc h6-mc-na"${h6TipAttr(tip, true)}><span class="h6-mb h6-mb-none" aria-hidden="true"></span>` +
    `<span class="h6-mc-v"><b>${esc(main)}</b>${cap ? `<small>${esc(cap)}</small>` : ''}</span></span>`;
}
/* one metric cell: bar · value (its unit small) · the "vs" caption */
function h6ScMcell(r, k, i, ctx) {
  const lab = (H6_SC.MLAB[k] || [])[i];
  if (!lab) {
    return h6ScMcNa('—', '', h6IsTool(r) || k === 'tool' ? 'A tool makes no performance claim — it is reviewed for correctness, not scored on outcomes'
      : 'No performance class declared yet — the class sets which numbers it is judged by');
  }
  const row = h6ScSlotRow(r, k, i), h = h6ScH(r);
  if (!row) {
    const key = ((H6_SC.MCOLS[k] || [])[i] || [])[0];
    return h6ScMcNa('—', 'not declared', `${lab} — ${(H6_SC.KEY[key] || ['', 'a metric of this class.'])[1]}\nNot on the card’s performance standard yet.`);
  }
  const m = h6ScMetric(row, h, true);
  if (m.miss) return h6ScMcNa('—', h6ScWhy2(row.reason, 'not measured'), m.tip);
  const b0 = h6ScBarVal(row), lone = !!b0 && ctx.lone(i, b0), b = lone ? null : b0, dv = h6ScDerived(r, row), vs = dv ? dv[0] : h6ScVsShort(row);
  if (dv) m.tip += `\n${dv[1]}`;
  const sp = /^[a-z]/i.test(m.unit) && m.unit.length > 2 ? ' ' : '';
  const note = lone ? `Bar: none — no other ${((H6_SC.CLASS[k] || [])[1] || 'model').toLowerCase()} reports it, so there is nothing to scale it against.` : h6ScBarNote(b, k);
  return `<span class="h6-mc"${h6TipAttr([m.tip, note].filter(Boolean).join('\n'), true)}>` +
    h6ScMiniBar(b, b ? ctx.scale(i, b) : 0, !h6ScGreen(r)) +
    `<span class="h6-mc-v"><b>${esc(m.val)}${m.unit ? `<small>${sp}${esc(m.unit)}</small>` : ''}</b>${vs ? `<small>${esc(vs)}</small>` : ''}</span></span>`;
}
/* a companion metric shown as the caption of its parent: Gini under AUC, Brier skill under Brier, ICIR under rank IC
   (vocabulary v2, 2026-10-08). [caption, tip line] or null when the companion is not on the card. */
function h6ScDerived(r, row) {
  const want = { auc: 'gini', brier: 'bss', rank_ic: 'icir', precision_k: 'lift_k' }[String(row.key || '')];
  if (!want) return null;
  const x = h6ScRows(r).find(y => y && y.key === want);
  if (!h6ScOk(x)) return null;
  const v = Number(x.value), vsTxt = typeof x.vs === 'string' && x.vs ? ` · ${x.vs}` : '';
  if (want === 'gini') return [`Gini ${v.toFixed(2)}`, `Gini ${v.toFixed(3)} = 2·AUC − 1 (the accuracy ratio); KS is not recorded for it.`];
  if (want === 'bss') return [`skill ${h6Signed(v, 1)}%`, `Brier skill ${h6Signed(v, 1)}% — that much better than always quoting the base rate.`];
  if (want === 'lift_k') return [`lift ${v.toFixed(1)}×`, `Lift ${v.toFixed(1)}× = precision at k ÷ the base rate — that many times better than picking at random.`];
  return [`ICIR ${v.toFixed(2)}`, `ICIR ${v.toFixed(3)} — the IC divided by its spread across periods; 0.3 and above is dependable${vsTxt}.`];
}
/* the live cell: a signed bar and the average excess at the model's horizon, ± one standard error */
function h6ScLiveMx(r, k, ctx) {
  const st = h6ScState(r), l = h6ScLive(r), h = h6ScH(r), x = h6ScLiveX(r);
  const bench = (l && l.vs) || 'SPY';
  const hz = h ? `${h} session${h === 1 ? '' : 's'}` : 'its horizon';
  const base = `Live — its own published lists, each scored ${hz} after it came out${l && l.basis ? ` (${l.basis})` : ''}, against ${bench}.`;
  const now = l && l.now && !isNil(l.now.mean_excess) ? `Today’s open-ended read: ${h6Signed(l.now.mean_excess, 2)} pp over ${fmtInt(l.now.n)} lists.` : '';
  const next = l && l.next_matures ? `Next list to mature: ${l.next_matures}.` : '';
  if (x !== null) {
    const se = isNil(l.excess_h_se) || !isFinite(Number(l.excess_h_se)) ? null : Math.abs(Number(l.excess_h_se));
    const beat = isNil(l.beat_h) ? null : Math.round(Number(l.beat_h) * 100);
    const b = { kind: 'div', d: x, better: 1, fam: 'pp', key: 'live' };
    const tst = se ? `t-statistic ${(x / se).toFixed(1)} (the excess divided by its standard error; 2 or more in size would mark an edge unlikely to be luck).` : '';
    const seHow = l.se_note ? ` — ${l.se_note}` : '';
    const tip = [base, `${h6Signed(x, 2)} pp${se === null ? '' : ` ± ${se.toFixed(2)} (one standard error${seHow})`} over ${fmtInt(l.vintages_matured)} matured of ` +
      `${fmtInt(l.vintages_total)} lists${beat === null ? '' : ` · ${beat}% of them beat ${bench}`}.`, tst, now, next,
      `Bar: against the other ${((H6_SC.CLASS[k] || [])[1] || 'models').toLowerCase()}’ live records; the centre line is 0.`].filter(Boolean).join('\n');
    return `<span class="h6-mc"${h6TipAttr(tip, true)}>${h6ScMiniBar(b, ctx.live(), !h6ScGreen(r))}` +
      `<span class="h6-mc-v"><b>${esc(h6Signed(x, Math.abs(x) >= 10 ? 1 : 2))}<small>pp</small></b>` +
      `${se === null ? '' : `<small>±${esc(se.toFixed(se >= 10 ? 1 : 2))}</small>`}</span></span>`;
  }
  if (st === 'early') {
    const tot = l ? Number(l.vintages_total) || 0 : 0;
    const nd = l && l.next_matures ? dayOf(l.next_matures) : '';
    const nx = !nd ? '' : nd.slice(0, 4) === String(h6Today()).slice(0, 4) ? h6D(nd) : `${H6.MON[Number(nd.slice(5, 7)) - 1] || ''} ’${nd.slice(2, 4)}`;
    return h6ScMcNa('early', nx ? `next ${nx}` : 'not matured',
      [base, `Early: it publishes lists, but none is ${hz} old yet${tot ? ` (0 of ${fmtInt(tot)} matured)` : ''}.`, next, now].filter(Boolean).join('\n'));
  }
  if (st === 'not_measurable') return h6ScMcNa('—', h6ScWhy2(h6ScReason(r), 'not measurable'), `${base}\nNot measurable: ${h6ScReason(r) || 'no reason given'}.`);
  const why = h6ScReason(r);
  return h6ScMcNa('—', '', st === 'n/a' ? `Nothing to track live: ${why || (h6IsTool(r) ? 'a tool makes no forward claim' : 'it publishes no list of names')}.` : 'Not in the feed yet.');
}
function h6ScBeatCell(r) {
  const l = h6ScLive(r);
  if (h6ScState(r) !== 'measured' || !l || isNil(l.beat_h)) return '<span class="h6-dim">—</span>';
  const p = Math.round(Number(l.beat_h) * 100);
  return `<span class="h6-sct-num"${h6TipAttr(`${p}% of its ${fmtInt(l.vintages_matured)} matured lists beat ${l.vs || 'SPY'} at its horizon`)}>${p}%</span>`;
}
/* list turnover (vocabulary v3, 2026-10-08): the engine's live.turnover — the median share of a list that is new
   against the one before it, over pairs of lists the model's usual step apart. Neutral: no bar, no colour. */
function h6ScChurnCell(r) {
  const l = h6ScLive(r);
  if (!l || isNil(l.turnover)) {
    const why = l && l.turnover_reason ? `Churn not measured: ${l.turnover_reason}` : 'Churn needs a run of published lists';
    return `<span class="h6-dim"${h6TipAttr(why)}>—</span>`;
  }
  const t = Math.round(Number(l.turnover)), n = fmtInt(l.turnover_n), st = l.turnover_step;
  const tip = `${t}% of each list is new against the one before it — the median over ${n} pairs of lists` +
    `${st ? ` ${st} session${st === 1 ? '' : 's'} apart` : ''}${l.turnover_k ? ` (it scores the whole universe, so its top ${fmtInt(l.turnover_k)} by rank are compared)` : ''}. ` +
    'Steadier lists cost less to follow; this is not a performance measure.';
  return `<span class="h6-sct-num"${h6TipAttr(tip)}>${t}%</span>`;
}
function h6ScMatCell(r) {
  const st = h6ScState(r), l = h6ScLive(r);
  if (!l || (st !== 'measured' && st !== 'early')) return '<span class="h6-dim">—</span>';
  const n = Number(l.vintages_matured) || 0, t = Number(l.vintages_total) || 0;
  const tip = `${fmtInt(n)} of its ${fmtInt(t)} published lists are old enough to score at its horizon` + (l.next_matures ? `\nNext to mature: ${l.next_matures}` : '');
  return `<span class="h6-sct-num${n ? '' : ' h6-dim'}"${h6TipAttr(tip, true)}>${fmtInt(n)}<small>/${fmtInt(t)}</small></span>`;
}
function h6ScStCell(r) {
  const s = h6ScState(r);
  if (!s) return '<span class="h6-dim">—</span>';
  const m = H6_SC.STATE[s], why = h6ScReason(r);
  const tip = m[2] + (why ? ` — ${why}` : '');
  if (s === 'measured' || s === 'early') return `<span class="h6-stage h6-t-${s === 'measured' ? 'info' : 'mute'}"${h6TipAttr(tip)}>${esc(m[0])}</span>`;
  return `<span class="h6-dim"${h6TipAttr(tip)}>${s === 'n/a' ? 'n/a' : '—'}</span>`;
}
function h6ScRunsHtml(r) {
  const f = h6ScFreq(r);
  if (h6ScFreqKey(r) !== 'n/a') return h6FreqHtml(f);
  return `<span class="h6-freq h6-f-na"${h6TipAttr('Not scheduled — it does not run on a timetable')}><i></i>None</span>`;
}
function h6ScOosHtml(r) {
  const o = String((((h6ScRow(r) || {}).period) || {}).oos || '').trim();
  if (!o || /^(none|n\/a|—|-)$/i.test(o)) {
    return `<span class="h6-dim"${h6TipAttr(o ? 'No out-of-sample test declared' : 'Not declared on the card yet')}>${/^none$/i.test(o) ? 'none' : '—'}</span>`;
  }
  return `<span class="h6-sc-chip"${h6TipAttr('Tested out of sample: ' + o)}>${esc(h6ScWords(o.replace(/walk[- ]forward/i, 'WF'), 3, 16))}</span>`;
}
function h6ScUnivCell(r) {
  const u = String((h6ScRow(r) || {}).universe || r.c.universe || '');
  return u ? `<span class="h6-clip1"${h6TipAttr('Universe: ' + u, true)}>${esc(h6ScWords(u.split(/\s*;\s*|,\s+|\s+\(/)[0] || u, 4, 30))}</span>` : '<span class="h6-dim">—</span>';
}

/* sort keys: [value of a row, the direction of the first click (1 ascending, −1 best or latest first)].
   A sort orders the rows inside each class; nulls go last either way. */
const H6_SC_SORT = {
  id: [r => r.id, 1],
  name: [r => String(r.c.name || '').toLowerCase(), 1],
  class: [r => { const i = H6_SC.CLASS_ORDER.indexOf(h6ScClass(r)); return i < 0 ? null : i; }, 1],
  rating: [r => { const i = H6.RATE_ORDER.indexOf(h6ScRc(r)); return i < 0 ? null : i; }, 1],
  tier: [r => h6ScTier(r), 1],
  runs: [r => { const i = H6.FREQ_ORDER.indexOf(h6ScFreqKey(r)); return i < 0 ? null : i; }, 1],
  horizon: [r => h6ScH(r), 1],
  m1: [(r, k, ctx) => h6ScGood(r, k, 0, ctx), -1],
  m2: [(r, k, ctx) => h6ScGood(r, k, 1, ctx), -1],
  m3: [(r, k, ctx) => h6ScGood(r, k, 2, ctx), -1],
  live: [r => h6ScLiveX(r), -1],
  beat: [r => { const l = h6ScLive(r); return h6ScState(r) === 'measured' && l && !isNil(l.beat_h) ? Number(l.beat_h) : null; }, -1],
  churn: [r => { const l = h6ScLive(r); return l && !isNil(l.turnover) ? Number(l.turnover) : null; }, 1],
  matured: [r => { const l = h6ScLive(r); return l && !isNil(l.vintages_matured) && ['measured', 'early'].includes(h6ScState(r)) ? Number(l.vintages_matured) : null; }, -1],
  state: [r => { const i = H6_SC.STATE_ORDER.indexOf(h6ScState(r)); return i < 0 ? null : i; }, 1],
  asof: [r => h6ScAsOf(r) || null, -1],
  method: [r => h6ScMethod(r).toLowerCase() || null, 1],
  features: [r => (h6ScFeats(r)[0] ? String(h6ScFeats(r)[0]).toLowerCase() : null), 1],
  inputs: [r => (h6ScIns(r)[0] ? String(h6ScIns(r)[0]).toLowerCase() : null), 1],
  period: [r => { const p = (h6ScRow(r) || {}).period || {}; const m = /(\d{4})(?:-\d{2})?\s*$/.exec(String(p.test || '')); return m ? Number(m[1]) : null; }, -1],
  oos: [r => { const o = String(((h6ScRow(r) || {}).period || {}).oos || '').toLowerCase(); return o && o !== 'none' ? o : null; }, 1],
  universe: [r => String((h6ScRow(r) || {}).universe || r.c.universe || '').toLowerCase() || null, 1],
};
function h6ScRankOf(r) { const i = H6.RATE_ORDER.indexOf(h6ScRc(r)); return i < 0 ? 9 : i; }
/* inside a class: by the chosen column, else the trust ladder → the live record → the class's primary
   metric, best first each time */
function h6ScSortIn(xs, k, ctx) {
  const s = h6ScSt().sort;
  const none = v => v === null || v === undefined || (typeof v === 'number' && !isFinite(v));
  const hiFirst = (x, y) => (none(x) ? (none(y) ? 0 : 1) : none(y) ? -1 : y - x);
  const p = new Map(xs.map(r => [r.id, [h6ScLiveX(r), h6ScGood(r, k, 0, ctx)]]));
  const def = (a, b) => h6ScRankOf(a) - h6ScRankOf(b) || hiFirst(p.get(a.id)[0], p.get(b.id)[0]) ||
    hiFirst(p.get(a.id)[1], p.get(b.id)[1]) || a.id.localeCompare(b.id);
  if (!s || !H6_SC_SORT[s.k]) return xs.slice().sort(def);
  const f = H6_SC_SORT[s.k][0];
  const v = new Map(xs.map(r => [r.id, f(r, k, ctx)]));
  return xs.slice().sort((a, b) => {
    const x = v.get(a.id), y = v.get(b.id);
    if (none(x) || none(y)) return (none(x) - none(y)) || def(a, b);
    return (x < y ? -1 : x > y ? 1 : 0) * s.dir || def(a, b);
  });
}
/* grouped by class (a metric only compares within its class); each group carries its bar scales */
function h6ScGroups(rows) {
  return H6_SC.CLASS_ORDER.concat(['']).map(k => {
    const xs = rows.filter(r => h6ScClass(r) === k);
    if (!xs.length) return null;
    const ctx = h6ScCtx(k);
    return [k, h6ScSortIn(xs, k, ctx), ctx];
  }).filter(Boolean);
}
function h6ScGroupName(k) { return k ? H6_SC.CLASS[k][1] : 'Class not declared'; }
function h6ScCardsHtml(rows) {
  return h6ScGroups(rows).map(([k, xs]) => h6Sec(h6ScGroupName(k), `<div class="h6-scg">${xs.map(h6ScCard).join('')}</div>`,
    { n: xs.length, hint: `<span class="info"${h6TipAttr(k ? `${H6_SC.CLASS[k][0]} — ${H6_SC.CLASS[k][2]}` : 'The card does not declare a performance class yet')}>ⓘ</span>` })).join('');
}
const H6_SC_COLS = {
  id: ['ID', 'The register id — click a row for everything about it'],
  name: ['Name', 'What it is called; hover for the question it answers'],
  class: ['Class', 'Its performance class — it sets which numbers the model is judged by'],
  rating: ['Rating', 'The independent validation rating'],
  tier: ['Tier', 'Set by materiality × complexity (see Policy)'],
  runs: ['Runs', 'How often it scores — its cadence'],
  horizon: ['Horizon', 'The window its performance is measured over, in trading sessions'],
  m1: ['Primary metric', 'Its class’s primary metric from the development record — each class row names it (Rankers: rank IC · Classifiers: AUC · Forecasters: loss ratio · Pricing: replication error · Descriptive: coverage)'],
  m2: ['2nd metric', 'Its class’s second metric — the class row above names it (Rankers: excess at the horizon · Classifiers: precision at k · Forecasters: DM p-value · Pricing: p90 error · Descriptive: cells surviving)'],
  m3: ['3rd metric', 'Its class’s third metric — the class row above names it (Rankers: hit rate · Classifiers: Brier · Forecasters: bias · Pricing: round-trip error · Descriptive: edge)'],
  live: ['Live excess@h', 'Its published lists scored at its own horizon: the average excess return over the benchmark, ± one standard error'],
  beat: ['Beat', 'The share of its matured lists that beat the benchmark'],
  churn: ['Churn', 'How much of each list is new against the one before it (the median over comparable pairs) — steadiness and the cost of following it, not performance'],
  matured: ['Matured', 'Lists old enough to score at its horizon, of all it has published'],
  state: ['State', 'Measured · Early (nothing matured yet) · n/a (no list to track)'],
  asof: ['As of', 'The date its figures describe'],
  method: ['Method', 'How it turns its inputs into its output'],
  features: ['Features', 'The key features it reads'],
  inputs: ['Inputs', 'The data sources it reads'],
  period: ['Period', 'Developed on: the training span → the test span'],
  oos: ['OOS', 'How it was tested out of sample: walk-forward, a holdout, or none'],
  universe: ['Universe', 'The names it covers'],
};
/* a cell; on a phone the Compare set keeps only ID · Name · Rating · Primary · Live */
function h6ScTd(c, inner, cls) {
  const k = [cls || '', h6ScSt().cols === 'compare' && !H6_SC.PHONE.includes(c) ? 'h6-sct-np' : ''].filter(Boolean).join(' ');
  return `<td${k ? ` class="${k}"` : ''}>${inner}</td>`;
}
const H6_SC_CELL = {
  id: r => `<td class="h6-sct-id">${h6IdHtml(r.id)}</td>`,
  name: r => `<td class="h6-sct-name"><b${h6TipAttr([`${r.id} — ${r.c.name || ''}`, r.c.problem || ''].filter(Boolean).join('\n'), true)}>${esc(h6ScName(r.c.name))}</b></td>`,
  class: r => h6ScTd('class', h6ScClassHtml(h6ScClass(r))),
  rating: r => h6ScTd('rating', h6ScRateHtml(r, true)),
  tier: r => h6ScTd('tier', h6TierHtml(h6ScTier(r))),
  runs: r => h6ScTd('runs', h6ScRunsHtml(r)),
  horizon: r => h6ScTd('horizon', h6ScHzHtml(r) || '<span class="h6-dim">—</span>'),
  m1: (r, k, ctx) => h6ScTd('m1', h6ScMcell(r, k, 0, ctx), 'h6-sct-mx'),
  m2: (r, k, ctx) => h6ScTd('m2', h6ScMcell(r, k, 1, ctx), 'h6-sct-mx'),
  m3: (r, k, ctx) => h6ScTd('m3', h6ScMcell(r, k, 2, ctx), 'h6-sct-mx'),
  live: (r, k, ctx) => h6ScTd('live', h6ScLiveMx(r, k, ctx), 'h6-sct-mx'),
  beat: r => h6ScTd('beat', h6ScBeatCell(r), 'h6-sct-r'),
  churn: r => h6ScTd('churn', h6ScChurnCell(r), 'h6-sct-r'),
  matured: r => h6ScTd('matured', h6ScMatCell(r), 'h6-sct-r'),
  state: r => h6ScTd('state', h6ScStCell(r)),
  asof: r => h6ScTd('asof', `<span class="h6-sct-num">${esc(h6D(h6ScAsOf(r)))}</span>`),
  method: r => { const m = h6ScMethod(r); return h6ScTd('method', `<span class="h6-clip1"${h6TipAttr(r.c.method || m)}>${esc(m || '—')}</span>`); },
  features: r => h6ScTd('features', h6ScChips(h6ScFeats(r), 3, 'h6-sc-feat', ['Key feature', 'key features']) || '<span class="h6-dim">—</span>', 'h6-sct-chips'),
  inputs: r => h6ScTd('inputs', h6ScChips(h6ScIns(r), 2, 'h6-sc-in', ['Data input', 'data inputs'], h6ScSrc) || '<span class="h6-dim">—</span>', 'h6-sct-chips'),
  period: r => h6ScTd('period', h6ScPeriodHtml(r, true) || '<span class="h6-dim">—</span>'),
  oos: r => h6ScTd('oos', h6ScOosHtml(r)),
  universe: r => h6ScTd('universe', h6ScUnivCell(r)),
};
/* THE MATRIX. One table grouped by class; each class row names that class's three metric columns, so
   a column always compares like with like. It fills the window under the controls and scrolls inside
   its frame: the header and class rows stay on top, the id and name stay at the left. */
function h6ScTableHtml(rows) {
  const st = h6ScSt(), cols = H6_SC.SETS[st.cols] || H6_SC.SETS.compare, s = st.sort;
  const groups = h6ScGroups(rows);
  const one = groups.length === 1 ? groups[0][0] : '';
  const np = c => (st.cols === 'compare' && !H6_SC.PHONE.includes(c) ? ' h6-sct-np' : '');
  const mi = c => { const m = /^m([123])$/.exec(c); return m ? Number(m[1]) - 1 : -1; };
  const th = cols.map(c => {
    const meta = H6_SC_COLS[c], i = mi(c);
    const lab = i >= 0 && one && H6_SC.MLAB[one] ? H6_SC.MLAB[one][i] : meta[0];
    return `<th class="h6-sct-h-${c}${np(c)}" data-h6-scsort="${c}"${h6TipAttr(`${meta[1]}. Click to sort — inside each class.`)}>` +
      `${esc(lab)}${s && s.k === c ? `<span class="h6-sct-ar">${s.dir === 1 ? '▲' : '▼'}</span>` : ''}</th>`;
  }).join('');
  const body = groups.map(([k, xs, ctx]) => {
    const labs = H6_SC.MLAB[k] || [];
    const gtip = k ? `${H6_SC.CLASS[k][0]} — ${H6_SC.CLASS[k][2]}` : 'The card does not declare a performance class yet';
    const cells = cols.slice(2).map(c => {
      const i = mi(c), t = i >= 0 ? labs[i] || '' : '';
      const keys = t ? ((H6_SC.MCOLS[k] || [])[i] || []) : [];
      const tip = t ? keys.map(x => `${h6ScKeyLabel(x)} — ${(H6_SC.KEY[x] || ['', ''])[1]}`).join('\n')
        : i === 0 && k === 'tool' ? 'A tool makes no performance claim — it is reviewed for correctness' : '';
      return `<td class="h6-sct-gm${np(c)}"${h6TipAttr(tip, true)}>${esc(t || (i === 0 && k === 'tool' ? 'no claim' : ''))}</td>`;
    }).join('');
    return `<tbody><tr class="h6-grp"><th class="h6-sct-gl" colspan="2" scope="rowgroup"${h6TipAttr(gtip)}>${esc(h6ScGroupName(k))}<b>${fmtInt(xs.length)}</b></th>${cells}</tr>` +
      xs.map(r => `<tr data-h6-row="${esc(r.id)}">${cols.map(c => H6_SC_CELL[c](r, k, ctx)).join('')}</tr>`).join('') + `</tbody>`;
  }).join('');
  return `<div class="h6-tw h6-sct-w"><table class="h6-tbl h6-sct h6-sct-${st.cols}"><thead><tr>${th}</tr></thead>${body}</table></div>`;
}
function h6ScBodyInner() {
  const rows = h6ScFilter(h6Rows());
  if (!rows.length) return `<div class="h6-empty">Nothing matches these filters. <button type="button" class="h6-lnk" data-h6-sc="clear">Clear them</button></div>`;
  return h6ScView() === 'cards' ? h6ScCardsHtml(rows) : h6ScTableHtml(rows);
}
/* TWO LINES of controls. 1: which kind · search · Table | Cards · Compare | Profile | All.
   2: the rating chips (the rating filter, with counts) · tier · tracked live · beat benchmark · More ▾
   (cadence, publishes a list, pinned). Every chip acts on one click; a second click lets go. */
function h6ScCtlInner() {
  const all = h6Rows(), st = h6ScSt(), f = st.f, any = h6ScAny();
  const seg = (spec, label, n, on, tip) => `<button type="button" class="${on ? 'on' : ''}" data-h6-sc="${spec}" aria-pressed="${!!on}"${h6TipAttr(tip)}>` +
    `${label}${isNil(n) ? '' : `<b>${fmtInt(n)}</b>`}</button>`;
  const cls = H6_SC.CLASS_ORDER.map(k => [k, all.filter(r => h6ScClass(r) === k).length]).filter(x => x[1]);
  const clsCtl = `<span class="h6-segctl h6-segctl-s h6-sc-segs" role="group" aria-label="Class">${seg('cls:', 'All', all.length, !f.cls, 'Every model and tool')}` +
    seg('cls:models', 'Models', all.filter(r => !h6IsTool(r)).length, f.cls === 'models', 'Models only — no tools') +
    cls.filter(([k]) => k !== 'tool').map(([k, n]) => seg('cls:' + k, esc(H6_SC.CLASS[k][0]), n, f.cls === k, `${H6_SC.CLASS[k][0]} — ${H6_SC.CLASS[k][2]}`)).join('') +
    (cls.some(([k]) => k === 'tool') ? seg('cls:tool', 'Tools', all.filter(h6IsTool).length, f.cls === 'tool', `Tools — ${H6_SC.CLASS.tool[2]}`) : '') + `</span>`;
  const viewCtl = `<span class="h6-segctl h6-segctl-s" role="group" aria-label="View">` +
    seg('view:table', 'Table', null, st.view === 'table', 'One table grouped by class: each class’s own metrics side by side, with bars to compare them') +
    seg('view:cards', 'Cards', null, st.view === 'cards', 'One card per model and tool') + `</span>`;
  const setCtl = st.view === 'table' ? `<span class="h6-segctl h6-segctl-s h6-sc-sets" role="group" aria-label="Columns">` +
    Object.keys(H6_SC.SETS).map(c => seg('cols:' + c, H6_SC.SET_LABEL[c][0], null, st.cols === c, H6_SC.SET_LABEL[c][1])).join('') + `</span>` : '';
  const l1 = `<div class="h6-bar h6-sc-l1">${clsCtl}<span class="h6-sc-end">` +
    `<input id="h6-scq" type="search" class="h6-q" placeholder="Search…" value="${esc(st.q || '')}" autocomplete="off" spellcheck="false" aria-label="Search the scorecard">` +
    `${viewCtl}${setCtl}</span></div>`;
  const cnt = {};
  all.forEach(r => { const s = h6ScRateSlug(r); cnt[s] = (cnt[s] || 0) + 1; });
  const chip = (spec, inner, on, tip) => `<button type="button" class="h6-vchip${on ? ' on' : ''}" data-h6-sc="${spec}" aria-pressed="${!!on}"${h6TipAttr(tip)}>${inner}</button>`;
  const rates = H6.RATE_ORDER.filter(k => cnt[H6.RATE[k][0]]).map(k => {
    const m = H6.RATE[k];
    return chip('rating:' + m[0], `<span class="h6-rate h6-rate-${m[0]}">${esc(k)}</span><b>${fmtInt(cnt[m[0]])}</b>`, f.rating === m[0],
      `${k}: ${m[2]}. Click to show only these; click again for all.`);
  }).join('') + (cnt.na ? chip('rating:na', `<span class="h6-rate h6-rate-na">reviewed</span><b>${fmtInt(cnt.na)}</b>`, f.rating === 'na',
    'Tools — reviewed for correctness, not validated — and any model with no rating recorded. Click to show only these.') : '');
  const tiers = [1, 2, 3, 4].map(t => [t, all.filter(r => h6ScTier(r) === t).length]).filter(x => x[1]);
  const tierCtl = tiers.map(([t, n]) => `<button type="button" class="h6-fchip h6-sc-tier${f.tier === 't' + t ? ' on' : ''}" data-h6-sc="tier:t${t}" ` +
    `aria-pressed="${f.tier === 't' + t}"${h6TipAttr(`Tier ${t} only`)}><span class="mrm-tier mrm-tier-${t}">T${t}</span><b>${fmtInt(n)}</b></button>`).join('');
  const live = all.filter(r => ['measured', 'early'].includes(h6ScState(r))).length;
  const meas = all.filter(r => h6ScState(r) === 'measured').length, beat = all.filter(h6ScBeat).length;
  const runs = H6.FREQ_ORDER.map(k => [k, all.filter(r => h6ScFreqKey(r) === k).length]).filter(x => x[1]);
  const runCtl = runs.map(([k, n]) => `<button type="button" class="h6-fchip${f.runs === H6.FREQ[k][1] ? ' on' : ''}" data-h6-sc="runs:${H6.FREQ[k][1]}" ` +
    `aria-pressed="${f.runs === H6.FREQ[k][1]}"${h6TipAttr(`Only the ones that run ${H6.FREQ[k][0].toLowerCase()}`)}>${h6FreqHtml({ scoring: k }, { tip: false })}<b>${fmtInt(n)}</b></button>`).join('');
  const tog = (spec, on, label, n, tip) => `<button type="button" class="h6-chip h6-sc-tog${on ? ' on' : ''}" data-h6-sc="${spec}" aria-pressed="${!!on}"${h6TipAttr(tip)}>` +
    `${label}<b>${fmtInt(n)}</b></button>`;
  const nMore = (f.runs ? 1 : 0) + (f.list ? 1 : 0) + (f.pins ? 1 : 0);
  const more = `<details class="h6-sc-more"${st.more ? ' open' : ''}><summary class="h6-chip${nMore ? ' on' : ''}" data-h6-sc="more" aria-expanded="${!!st.more}"` +
    `${h6TipAttr('More filters: how often it runs, whether it publishes a list, and your pinned entries')}>More${nMore ? `<b>${nMore}</b>` : ''}` +
    `<span class="h6-sc-caret" aria-hidden="true">▾</span></summary><div class="h6-sc-pop">` +
    `<div class="h6-sc-grp"><span class="h6-bar-l"${h6TipAttr('How often it scores — its cadence')}>Runs</span>${runCtl}</div>` +
    `<div class="h6-sc-grp">${tog('list', !!f.list, 'Publishes a list', all.filter(h6ScPublishes).length, 'Only the models that publish a ranked list of names')}` +
    `${tog('pins', !!f.pins, '★ Pinned', all.filter(r => h6IsPinned(r.id)).length, 'Only the entries you pinned')}</div></div></details>`;
  const active = h6ScSlugs().length > 0 || !!String(st.q || '').trim();
  const l2 = `<div class="h6-bar h6-sc-l2">${rates}<span class="h6-vsep" aria-hidden="true"></span>` +
    `<span class="h6-sc-grp"><span class="h6-bar-l"${h6TipAttr('Tier is set by materiality × complexity; Tier 1 carries the heaviest obligations (see Policy)')}>Tier</span>${tierCtl}</span>` +
    `<span class="h6-vsep" aria-hidden="true"></span>` +
    chip('live:live', `<i class="h6-dot h6-t-info"></i>Tracked live<b>${any ? fmtInt(live) : '—'}</b>`, f.live === 'live',
      'Models whose published lists are scored live at their own horizon — measured, or still too young to score. Click to show only these.') +
    chip('live:beat', `<i class="h6-dot h6-t-good"></i>Beat benchmark<b>${any ? fmtInt(beat) : '—'}</b>${any ? `<small>/${fmtInt(meas)}</small>` : ''}`, f.live === 'beat',
      'Of the models whose lists have matured, how many beat their benchmark on average at their horizon. Click to show only those.') +
    more + `<button type="button" class="h6-lnk h6-sc-clear" data-h6-sc="clear"${active ? '' : ' hidden'}${h6TipAttr('Show everything again')}>Clear</button></div>`;
  return l1 + l2;
}
function h6ScoreHtml() {
  return `<div class="h6-page h6-score"><div id="h6-scctl">${h6ScCtlInner()}</div><div id="h6-scbody">${h6ScBodyInner()}</div></div>`;
}
/* the matrix frame fills the window under the controls, so its header row stays in sight while its
   rows scroll inside it. Called after every paint and on resize (mrm6_core.js). */
function h6ScFit() {
  const fr = document.querySelector('#h6-scbody .h6-sct-w'), wrap = document.getElementById('table-wrap');
  if (!fr || !wrap) return;
  const hd = fr.querySelector('thead');
  if (hd) fr.style.setProperty('--h6-sct-th', `${Math.round(hd.getBoundingClientRect().height)}px`);
  const wr = wrap.getBoundingClientRect();
  if (!wr.height) return;                                         // not on screen
  const mh = parseFloat(wrap.style.maxHeight);
  const bottom = Math.min(window.innerHeight, wr.top + (isFinite(mh) && mh > 0 ? mh : window.innerHeight));
  const top = fr.getBoundingClientRect().top + wrap.scrollTop;   // where it sits with the page at its top
  const vis = bottom - Math.max(0, wr.top);                       // the page's visible height
  const h = Math.floor(bottom - top - 10);
  fr.onscroll = () => { if (!fr._push) fr._push = requestAnimationFrame(() => { fr._push = 0; h6ScPush(fr); }); };
  if (h < Math.min(420, vis * 0.6)) {
    /* little room under the controls (a phone): one screen tall, reached by scrolling the page */
    fr.style.maxHeight = `${Math.max(240, Math.floor(vis - 12))}px`;
  } else {
    fr.style.maxHeight = `${Math.max(240, h)}px`;
    const over = wrap.scrollHeight - wrap.clientHeight;         // padding under the frame the estimate missed
    if (over > 0) fr.style.maxHeight = `${Math.max(240, h - over)}px`;
  }
  h6ScPush(fr);
}
/* the class rows stick under the header; as the next class arrives it pushes the stuck one up and out
   (sticky cells alone would stack, the old label peeking out above the new one) */
function h6ScPush(fr) {
  const rows = [...fr.querySelectorAll('tr.h6-grp')];
  rows.forEach(tr => { for (const c of tr.children) c.style.transform = ''; });
  if (rows.length < 2) return;
  const top0 = fr.getBoundingClientRect().top + fr.clientTop + (parseFloat(getComputedStyle(fr).getPropertyValue('--h6-sct-th')) || 30);
  const box = rows.map(tr => tr.firstElementChild.getBoundingClientRect());   // the cells stick, not the row
  for (let i = 0; i < rows.length - 1; i++) {
    const dy = box[i + 1].top - (box[i].top + box[i].height);
    if (dy < 0 && box[i].top <= top0 + 0.5) for (const c of rows[i].children) c.style.transform = `translateY(${dy.toFixed(1)}px)`;
  }
}
/* a filter, a sort or the search changes only what it has to; the address follows. keep: 'x' keeps the
   frame's sideways place, 'xy' its place both ways (a sort); nothing = back to its top-left corner. */
function h6ScRefresh(bodyOnly, keep) {
  const ctl = document.getElementById('h6-scctl'), body = document.getElementById('h6-scbody');
  if (!body) { render(); return; }
  const fr0 = body.querySelector('.h6-sct-w'), x = fr0 ? fr0.scrollLeft : 0, y = fr0 ? fr0.scrollTop : 0;
  if (!bodyOnly && ctl) ctl.innerHTML = h6ScCtlInner();
  body.innerHTML = h6ScBodyInner();
  if (bodyOnly && ctl) {
    const clr = ctl.querySelector('[data-h6-sc="clear"]');
    if (clr) clr.hidden = !(h6ScSlugs().length > 0 || String(h6ScSt().q || '').trim());
  }
  try { h6ScFit(); } catch (e) { /* layout only */ }
  const fr = body.querySelector('.h6-sct-w');
  if (fr && keep) { if (keep.indexOf('x') >= 0) fr.scrollLeft = x; if (keep.indexOf('y') >= 0) fr.scrollTop = y; }
  if (typeof h6SyncHash === 'function') h6SyncHash();
}
/* the "More" fold opens and shuts in place; its chips repaint with the bar, so its state lives here */
function h6ScMore(open) {
  const st = h6ScSt();
  st.more = !!open;
  const d = document.querySelector('#h6-scctl .h6-sc-more');
  if (d) d.open = st.more;
  const sm = d && d.querySelector('summary');
  if (sm) sm.setAttribute('aria-expanded', String(st.more));
}
/* a click outside the open fold shuts it (mrm6_core.js calls this first on every hub click) */
function h6ScOutside(t) {
  const st = MRM.h6 && MRM.h6.sc;
  if (st && st.more && !(t && t.closest && t.closest('.h6-sc-more'))) h6ScMore(false);
}
function h6ScToggle(spec) {
  const st = h6ScSt(), f = st.f;
  const i = String(spec).indexOf(':');
  const k = i < 0 ? String(spec) : String(spec).slice(0, i), v = i < 0 ? '' : String(spec).slice(i + 1);
  let keep = 'x';
  if (k === 'more') { h6ScMore(!st.more); return; }
  if (k === 'clear') { st.f = {}; st.q = ''; const q = document.getElementById('h6-scq'); if (q) q.value = ''; }
  else if (k === 'view') { st.view = v === 'cards' ? 'cards' : 'table'; keep = ''; }
  else if (k === 'cols') { st.cols = Object.prototype.hasOwnProperty.call(H6_SC.SETS, v) ? v : 'compare'; keep = ''; }
  else if (k === 'cls') f.cls = !v || f.cls === v ? '' : v;
  else if (k === 'tier' || k === 'rating' || k === 'runs' || k === 'live') f[k] = f[k] === v ? '' : v;
  else if (k === 'list' || k === 'pins') f[k] = !f[k];
  else return;
  h6ScRefresh(false, keep);
}
function h6ScSort(k) {
  const st = h6ScSt(), cur = st.sort, d0 = (H6_SC_SORT[k] || [0, 1])[1];
  st.sort = !cur || cur.k !== k ? { k, dir: d0 } : cur.dir === d0 ? { k, dir: -d0 } : null;
  h6ScRefresh(true, 'xy');
}
function h6ScSearch(v) { h6ScSt().q = String(v || ''); h6ScRefresh(true, 'x'); }
/* the Home tile: how many cards, and the rating mix as a bar */
function h6ScHomeTile() {
  const rows = h6Rows();
  const cnt = {};
  rows.forEach(r => { const s = h6ScRateSlug(r); cnt[s] = (cnt[s] || 0) + 1; });
  const segs = H6.RATE_ORDER.map(k => ({ n: cnt[H6.RATE[k][0]] || 0, cls: 'h6-seg-' + H6.RATE[k][0], label: k }))
    .concat([{ n: cnt.na || 0, cls: 'h6-seg-tools', label: 'reviewed (tools)' }]);
  return h6Tile('Scorecard', `${fmtInt(rows.length)}<small> cards</small>`, 'every model on one page',
    { href: '#mrm/scorecard', fig: h6Stack(segs, rows.length, { minLabel: 101 }),
      tip: 'Every model and tool on one page: a comparison table grouped by class — its rating, its class’s own metrics side by side and its live record — or one card each.' });
}
