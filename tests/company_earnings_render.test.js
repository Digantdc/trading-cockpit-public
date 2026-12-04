/* Render suite for the Earnings deep dive's quarter read (web/company_earnings.js), 2026-11-28 visual first (owner on the
   Moves cards: "it looks like nothing changed. It just filled with text. Use Infographics, Cards").

   Loads the module in a bare node VM (no DOM, no network) in one-tab mode (company_fin.js present: finTab / FIN stubbed)
   and, for EVERY quarter of EVERY deep dive on disk (web/data/edd/co/*.json), renders The quarter · Numbers · Management ·
   Targets & contracts · Risks & scenarios, the Guidance view, the forensic scorecard (Quality tests) and the sources list.
   Fails on a thrown page (console.error), undefined / NaN / Infinity / [object Object] leaking into the HTML (unless the
   research text itself says it), an external link without rel="noopener", or — the context check — any research text
   that is no longer on its pages, whatever the cards fold. Compared letters-and-digits only, lower case: a card may drop
   the colon after its lead or capitalise the rest. Two fields stay hover-only as before (a headline figure's note, a
   red-flag test's note): those may sit in a data-tip. Also checks the gist helpers, the Text Off · On switch, that the
   prose sits behind taps (.edd-x parts) rather than on the default view, the risk grid's bubbles, the old (no
   company_fin.js) pages, and that the file has no regex lookbehind.

     node tests/company_earnings_render.test.js       # exit 0 = pass, prints "company_earnings_render: PASS"            */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const SRC = fs.readFileSync(path.join(ROOT, 'web', 'company_earnings.js'), 'utf8');
const BADG = /undefined|NaN|\[object Object\]|Infinity/g;
const fails = [], errors = [];
const check = (ok, msg) => { if (!ok) fails.push(msg); };

function makeCtx(uni) {
  const ctx = {
    console: { log: () => {}, warn: () => {}, error: (...a) => errors.push(a.map(x => (x && x.stack) || String(x)).join(' ')) },
    TextEncoder, Map, Set, Promise, JSON, Math, Date, Number, String, Array, Object, RegExp, isFinite, parseFloat, parseInt, setTimeout, clearTimeout,
    localStorage: { _m: {}, getItem(k) { return this._m[k] === undefined ? null : this._m[k]; }, setItem(k, v) { this._m[k] = String(v); } },
    requestAnimationFrame: () => 0,
    fetch: () => Promise.resolve({ ok: false, json: () => Promise.resolve(null) }),
    document: { getElementById: () => null, querySelector: () => null, querySelectorAll: () => [], addEventListener: () => {}, createElement: () => ({}) },
    window: { addEventListener: () => {} },
  };
  if (uni) { ctx.finTab = () => 'read'; ctx.FIN = { S: null }; }
  ctx.globalThis = ctx;
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx, { filename: 'company_earnings.js' });
  return ctx;
}
const run = (ctx, code) => vm.runInContext(code, ctx);
const unesc = s => String(s).replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');
const norm = s => unesc(String(s == null ? '' : s).replace(/<[^>]*>/g, ' ')).toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');
const tips = html => [...String(html).matchAll(/data-tip="([^"]*)"/g)].map(m => unesc(m[1])).join(' ');

function scan(html, where, texts) {
  if (typeof html !== 'string') { fails.push(`${where}: not a string`); return; }
  const ok = new Set();
  for (const t of texts) for (const m of String(t || '').matchAll(BADG)) ok.add(m[0]);
  for (const m of html.matchAll(BADG)) if (!ok.has(m[0])) { fails.push(`${where}: "${m[0]}" leaked — …${html.slice(Math.max(0, m.index - 90), m.index + 40).replace(/\s+/g, ' ')}…`); break; }
  if (/could not be built/.test(html)) fails.push(`${where}: a page fell back to "could not be built"`);
  for (const a of html.match(/<a [^>]*target="_blank"[^>]*>/g) || []) if (!/rel="noopener"/.test(a)) fails.push(`${where}: external link without rel="noopener"`);
}

/* every research text of a quarter: [key, text, hoverOk] */
function researchTexts(Q) {
  const out = [], add = (k, t, tip) => { if (t != null && String(t).trim()) out.push([k, String(t), !!tip]); };
  const v = Q.verdict || {};
  ['one', 'thesis_why', 'tone_why', 'stressed', 'avoided'].forEach(k => add('verdict.' + k, v[k]));
  (v.takeaways || []).forEach((x, i) => add(`takeaway[${i}]`, x));
  (v.watch || []).forEach((x, i) => { add(`watch[${i}].what`, x.what); add(`watch[${i}].why`, x.why); });
  (Q.headline || []).forEach((h, i) => { add(`headline[${i}].k`, h.k); add(`headline[${i}].note`, h.note, true); });
  (Q.highlighted || []).forEach((x, i) => { add(`shown[${i}].what`, x.what); add(`shown[${i}].why`, x.why); });
  (Q.downplayed || []).forEach((x, i) => { add(`downplayed[${i}].what`, x.what); add(`downplayed[${i}].evidence`, x.evidence); });
  (Q.flags || []).forEach((x, i) => add(`flag[${i}].note`, x.note, true));
  (Q.kpis || []).forEach((k, i) => { add(`kpi[${i}].k`, k.k); add(`kpi[${i}].def`, k.def); if (k.change && k.change !== 'same') add(`kpi[${i}].change_note`, k.change_note); });
  add('bridge.read', (Q.bridge || {}).read);
  const g = Q.guidance || {};
  ['gist', 'style', 'style_change'].forEach(k => add('guidance.' + k, g[k]));
  (g.items || []).forEach((x, i) => ['metric', 'prior', 'new', 'note'].forEach(k => add(`guide[${i}].${k}`, x[k])));
  (Q.said || []).forEach((x, i) => { add(`said[${i}].q`, x.q); add(`said[${i}].why`, x.why); });
  (Q.qa || []).forEach((x, i) => ['ask', 'answer', 'dodged'].forEach(k => add(`qa[${i}].${k}`, x[k])));
  add('qa_stats.note', (Q.qa_stats || {}).note);
  const lg = Q.language || {};
  add('language.note', lg.note); (lg.new || []).concat(lg.gone || []).forEach((x, i) => add(`language[${i}]`, x));
  (Q.targets || []).forEach((x, i) => { add(`target[${i}].what`, x.what); add(`target[${i}].progress`, x.progress); });
  (Q.milestones || []).forEach((x, i) => add(`milestone[${i}].what`, x.what));
  (Q.contracts || []).forEach((x, i) => ['cp', 'what', 'value', 'term', 'terms'].forEach(k => add(`contract[${i}].${k}`, x[k])));
  const b = Q.backlog || {};
  if (typeof b.v === 'number' && isFinite(b.v)) { add('backlog.concentration', b.concentration); add('backlog.read', b.read); }
  (Q.risks || []).forEach((x, i) => ['what', 'evidence', 'mitigant'].forEach(k => add(`risk[${i}].${k}`, x[k])));
  const sc = Q.scenarios || {};
  add('scenarios.anchor', sc.anchor);
  (sc.cases || []).forEach((c, i) => { add(`case[${i}].story`, c.story); add(`case[${i}].margin`, c.margin); (c.drivers || []).forEach((d, j) => add(`case[${i}].driver[${j}]`, d)); (c.signals || []).forEach((d, j) => add(`case[${i}].signal[${j}]`, d)); });
  add('notes', Q.notes);
  return out;
}

/* helpers */
const cx = makeCtx(true);
check(run(cx, 'eddUni()') === true, 'the VM should run in one-tab mode');
check(JSON.stringify(run(cx, `eddGist('Cash lagged badly: free cash flow fell to $554M as inventory rose.')`)) === JSON.stringify(['Cash lagged badly', 'Free cash flow fell to $554M as inventory rose.']), 'eddGist: the clause before a colon leads');
check(JSON.stringify(run(cx, `eddGist('Data Center revenue nearly doubled to $8.5B (64% of sales); Q4 Data Center guided up ~50% sequentially.')`)) === JSON.stringify(['Data Center revenue nearly doubled to $8.5B (64% of sales)', 'Q4 Data Center guided up ~50% sequentially.']), 'eddGist: the clause before a semicolon leads');
check(JSON.stringify(run(cx, `eddGist('Mostly the U.S. Treasury. It sold $1.5B of notes in the quarter to fund the build.')`)) === JSON.stringify(['Mostly the U.S. Treasury.', 'It sold $1.5B of notes in the quarter to fund the build.']), 'eddGist: a short first sentence leads, "U.S." does not end it');
check(run(cx, `eddGist('One sentence only, nothing to split here at all')[0]`) === '', 'eddGist: one sentence → no lead');
check(run(cx, `eddGist('Revenue (ex the one-off; see notes) grew 20% and margins held at 40% too.')[0]`) === '', 'eddGist: never cuts inside brackets');
check(run(cx, `eddRich('rose 110% to $13.4B; 14.7x; NT$1.2T; 2.75 GW; the 10-Q in 2026; $25–30B')`) === 'rose <b class="edd-n">110%</b> to <b class="edd-n">$13.4B</b>; <b class="edd-n">14.7x</b>; <b class="edd-n">NT$1.2T</b>; <b class="edd-n">2.75 GW</b>; the 10-Q in 2026; <b class="edd-n">$25–30B</b>', 'eddRich: amounts, %, ×, GW and ranges in bold — never years or form names');
check(run(cx, `eddRich('<script>')`) === '&lt;script&gt;', 'eddRich escapes');
check(run(cx, `eddTxt()`) === 'pic', 'Text defaults to Off (pictures and labels)');
run(cx, `eddLsSet(EDD_TXT_LS, 'all')`); check(run(cx, `eddTxt()`) === 'all', 'Text ▸ On is remembered'); run(cx, `eddLsSet(EDD_TXT_LS, 'pic')`);
check(JSON.stringify(run(cx, `[eddDateBlock('2027-02'), eddDateBlock('2027-Q1'), eddDateBlock('2026-11-05'), eddDateBlock('ongoing')]`)) === JSON.stringify([['Feb', '2027'], ['Q1', '2027'], ['5 Nov', '2026'], ['ongoing', '']]), 'eddDateBlock: month, quarter, day, free text');
check(/in \d+ (day|month)s?|this /.test(run(cx, `eddCountdown('${new Date().getFullYear() + 1}-Q2')`)), 'eddCountdown: a later quarter counts down');
check(/ago/.test(run(cx, `eddCountdown('2020-01')`)), 'eddCountdown: a past month says how long ago');
check(!/\(\?<[=!]/.test(SRC), 'company_earnings.js must not use regex lookbehind (older Safari cannot parse it)');

/* every quarter of every deep dive on disk */
const cdir = path.join(ROOT, 'web', 'data', 'edd', 'co');
const files = fs.existsSync(cdir) ? fs.readdirSync(cdir).filter(f => f.endsWith('.json')).sort() : [];
const PAGES = [['sum', 'eddSummaryHtml(__S, __P, __Q)'], ['num', 'eddNumbersHtml(__S, __P, __Q)'], ['mgmt', 'eddMgmtHtml(__S, __P, __Q)'], ['tgt', 'eddTargetsPageHtml(__S, __P, __Q)'],
  ['risk', 'eddRiskPageHtml(__S, __P, __Q)'], ['guide', 'eddGuideHtml(__Q)'], ['flags', 'eddFlagsHtml(__Q)'], ['srcs', 'eddSourcesList(__Q)'], ['nav', 'eddReadNavHtml(__P, __Q, "sum")']];
let nQ = 0, nFields = 0, nPages = 0, sawRsel = false, sawCase = false, sawMit = false;
const shares = [];
function splitX(html) {                           // [words inside .edd-x parts (on tap), words outside them (the default view)]
  let inside = '', outside = '', depth = 0, i = 0;
  html = html.replace(/<details[\s\S]*?<\/details>/g, ' ');   // folded How to read notes are not on the default view either
  const re = /<div class="edd-x">|<div\b|<\/div>/g;
  let m;
  while ((m = re.exec(html))) {
    const seg = html.slice(i, m.index);
    if (depth) inside += seg; else outside += seg;
    if (m[0] === '<div class="edd-x">') depth = depth ? depth + 1 : 1; else if (m[0] === '</div>') { if (depth) depth--; } else if (depth) depth++;
    i = m.index + m[0].length;
  }
  outside += html.slice(i);
  const w = t => unesc(t.replace(/<[^>]*>/g, ' ')).split(/\s+/).filter(x => /[A-Za-z0-9]/.test(x)).length;
  return [w(inside), w(outside)];
}
const old = makeCtx(false);
for (const f of files) {
  const P = JSON.parse(fs.readFileSync(path.join(cdir, f), 'utf8'));
  if (!P || !Array.isArray(P.quarters)) continue;
  P.quarters.forEach((Q, qi) => {
    cx.__P = P; cx.__Q = Q; cx.__S = { symbol: P.s || f.slice(0, -5) };
    run(cx, `EDD.co[__S.symbol] = __P; EDD.sym = __S.symbol; EDD.qi = ${qi}; EDD.S = __S;`);
    const texts = researchTexts(Q), raw = texts.map(t => t[1]);
    const html = PAGES.map(([k, code]) => { const h = run(cx, code); scan(h, `${f.slice(0, -5)} q${qi} ${k}`, raw); nPages++; return h; }).join(' ');
    const page = norm(html), tip = norm(tips(html));
    for (const [k, t, hoverOk] of texts) {
      const n = norm(t);
      if (!n) continue;
      nFields++;
      if (!page.includes(n) && !(hoverOk && tip.includes(n))) fails.push(`context lost: ${f.slice(0, -5)} q${qi} ${k} is not on its pages — "${t.slice(0, 80)}…"`);
    }
    if (/data-edd-rsel="1"/.test(html)) sawRsel = true;
    if (/class="edd-tap edd-cst"/.test(html)) sawCase = true;
    if (/class="edd-tap edd-rkr[^"]*"[\s\S]*?<div class="edd-x">[\s\S]*?Mitigant/.test(html)) sawMit = true;
    check(/data-edd-txt="pic"/.test(html) && /data-edd-txt="all"/.test(html), `${f} q${qi}: the quarter read's chip row should carry Text ▸ Off · On`);
    const sum = run(cx, 'eddSummaryHtml(__S, __P, __Q)') + run(cx, 'eddRiskPageHtml(__S, __P, __Q)') + run(cx, 'eddMgmtHtml(__S, __P, __Q)');
    const [wi, wo] = splitX(sum);
    shares.push(wi / Math.max(1, wi + wo));
    if (nQ < 6) {                                  // the old pages (no company_fin.js) still build
      old.__P = P; old.__Q = Q; old.__S = { symbol: P.s || f.slice(0, -5) };
      run(old, `EDD.co[__S.symbol] = __P; EDD.sym = __S.symbol; EDD.qi = ${qi}; EDD.S = __S;`);
      for (const code of ['eddSummaryHtml(__S, __P, __Q)', 'eddNumbersHtml(__S, __P, __Q)', 'eddCoHead(__P, __Q)', 'eddSourcesHtml(__Q)']) scan(run(old, code), `${f.slice(0, -5)} old ${code.slice(0, 16)}`, raw);
    }
    nQ++;
  });
}
if (files.length) {
  check(nQ > 0, 'no deep dive could be checked for lost context');
  check(sawRsel, 'the Risks page grid should carry bubbles that open their rows (data-edd-rsel)');
  check(sawCase, 'a case card should put its story and drivers on tap (.edd-cst)');
  check(sawMit, 'a risk row should carry its mitigant in its tap part');
  const med = shares.slice().sort((a, b) => a - b)[Math.floor(shares.length / 2)];
  check(med >= 0.3, `visual first: the median share of words behind taps on The quarter + Risks + Management should be ≥ 30%, got ${Math.round(med * 100)}%`);
  console.log(`company_earnings_render: words behind taps (The quarter + Risks + Management) — median ${Math.round(med * 100)}%`);
} else console.log('company_earnings_render: no deep dives on disk — context check skipped');
for (const e of errors.slice(0, 10)) fails.push('console.error: ' + e.slice(0, 300));

if (fails.length) {
  console.log(`company_earnings_render: FAIL (${fails.length})`);
  for (const x of fails.slice(0, 40)) console.log(' - ' + x);
  process.exit(1);
}
console.log(`company_earnings_render: PASS — ${files.length} deep dives, ${nQ} quarters, ${nPages} pages, ${nFields} research texts all on their pages`);
