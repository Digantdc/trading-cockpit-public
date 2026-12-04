/* Render test for the Macro face pages (web/macro_insights.js + web/macro_pages.js).

   Runs both modules in a bare VM with stubbed app.js globals and the REAL feeds in
   web/data, paints every face × page, and fails on a thrown builder, a generic-page
   fallback, or "undefined" / "NaN" / "[object Object]" leaking into the HTML. Also
   checks the three degraded modes: feed missing, face-specific file missing, and the
   compat entry an older cached app.js calls — and the PUBLIC feed, sanitised the way
   build_public.sh does it (every private:true object and every applies_to dropped).

     node tests/macro_pages_render.test.js            # exit 0 = pass
     node tests/macro_pages_render.test.js --dump DIR # also writes <face>_<page>.html / .txt */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const read = f => fs.readFileSync(path.join(ROOT, 'web', f), 'utf8');
const json = f => JSON.parse(read('data/' + f));
const dumpAt = process.argv.indexOf('--dump');
const DUMP = dumpAt > 0 ? process.argv[dumpAt + 1] : null;

const FEED = json('macro_insights.json');
const ENV = { gauges: json('macro.json'), fx: json('fx.json'), commodities: json('commodities.json'), crypto: json('crypto.json') };
/* app.js flattens the term structure onto the row at load; mirror it */
ENV.commodities.rows.forEach(r => { r.curve_state = (r.term && r.term.state) || null; });

function boot(opts) {
  opts = opts || {};
  const warnings = [];
  const ctx = {
    console: { warn: (...a) => warnings.push(a.map(String).join(' ')), log() {}, error: (...a) => warnings.push(a.map(String).join(' ')) },
    setTimeout: fn => fn(),
    fetch: () => Promise.resolve({ ok: !opts.noFeed, json: () => Promise.resolve(opts.feed || FEED) }),
    document: { addEventListener() {}, querySelector: () => null },
    localStorage: { getItem: () => null, setItem() {} },
    state: { macroPage: {}, macroHorizon: '1D', fxNum: 'USD', fxBoardHidden: true },
    esc: s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])),
    render() {}, syncViewHash() {}, cvGo() {},
    DATA_DIR: './data/',
    curMacroFace: () => ctx.__face,
    fmtRate: v => Number(v).toLocaleString('en-US', { minimumFractionDigits: 4, maximumFractionDigits: 4 }),
    fxBoardHtml: () => (ctx.state.fxBoardHidden ? '' : '<div class="fx-board">BOARD</div>'),
    fxNumChipsHtml: () => '<div class="fx-numbar">NUMBAR</div>',
    __face: 'fx',
  };
  ctx.window = ctx;
  ctx.addEventListener = () => {};
  vm.createContext(ctx);
  vm.runInContext(read('macro_insights.js'), ctx, { filename: 'macro_insights.js' });
  if (!opts.noPages) vm.runInContext(read('macro_pages.js'), ctx, { filename: 'macro_pages.js' });
  return { ctx, warnings };
}
const text = html => html.replace(/<svg[\s\S]*?<\/svg>/g, ' ').replace(/ data-tip="[^"]*"/g, '').replace(/<[^>]+>/g, ' ')
  .replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/\s+/g, ' ').trim();
const words = html => text(html).split(' ').filter(Boolean).length;

const fails = [];
const check = (ok, msg) => { if (!ok) fails.push(msg); };
const BAD = /undefined|NaN|\[object Object\]|Infinity/;

(async () => {
  /* ---- 1. every face × page with the real feed ---- */
  const a = boot();
  await new Promise(r => setImmediate(r));          // let the stubbed fetch resolve
  await new Promise(r => setImmediate(r));
  const pages = a.ctx.MacroInsights.pages;
  const report = [];
  for (const face of Object.keys(pages)) {
    a.ctx.__face = face;
    for (const p of pages[face]) {
      const page = p[0];
      a.ctx.state.macroPage[face] = page;
      const before = a.warnings.length;
      const html = a.ctx.macroFaceTop(face, ENV[face], () => '<div class="pb-strip">LEGACY</div>');
      const tag = face + '/' + page;
      check(typeof html === 'string' && html.indexOf('class="mi-page') >= 0, tag + ': no page frame');
      check(html.indexOf(`data-mi-page="${page}"`) >= 0, tag + ': painted a different page');
      check(a.warnings.length === before, tag + ': warned → ' + a.warnings.slice(before).join(' | '));
      const vis = text(html);
      check(!BAD.test(vis), tag + ': bad token in visible text → ' + (BAD.exec(vis) || [''])[0] + ' …' + vis.slice(Math.max(0, vis.search(BAD) - 60), vis.search(BAD) + 40));
      const tips = (html.match(/data-tip="[^"]*"/g) || []).join(' ');
      check(!BAD.test(tips), tag + ': bad token in a tooltip → ' + tips.slice(Math.max(0, tips.search(BAD) - 60), tips.search(BAD) + 40));
      const wantTable = { gauges: ['board'], fx: ['pairs'], commodities: ['board'], crypto: ['board'] }[face].indexOf(page) >= 0;
      check(html.indexOf(`data-mi-table="${wantTable ? 1 : 0}"`) >= 0, tag + ': wrong table flag');
      report.push(`${tag.padEnd(22)} ${String(words(html)).padStart(5)} words  ${String(html.length).padStart(7)} bytes`);
      if (DUMP) {
        fs.mkdirSync(DUMP, { recursive: true });
        fs.writeFileSync(path.join(DUMP, `${face}_${page}.html`), html);
        fs.writeFileSync(path.join(DUMP, `${face}_${page}.txt`), vis + '\n');
      }
    }
  }
  /* the Summary must stay a summary. "Words" here are every token in the DOM text —
     each table cell, tile value and label counts — so 900 is mostly figures; the block
     this replaced measured 1,244-1,578 the same way and was nearly all prose. */
  for (const face of Object.keys(pages)) {
    a.ctx.state.macroPage[face] = 'summary';
    const w = words(a.ctx.macroFaceTop(face, ENV[face], () => ''));
    check(w < 900, `${face}/summary: ${w} tokens — a summary should stay under 900`);
  }
  /* FX: the board page paints the board even when the old hide-the-board switch is on,
     and leaves that switch as it found it */
  a.ctx.state.macroPage.fx = 'board';
  const fxb = a.ctx.macroFaceTop('fx', ENV.fx, () => '');
  check(fxb.indexOf('BOARD') >= 0, 'fx/board: board missing while fxBoardHidden is on');
  check(a.ctx.state.fxBoardHidden === true, 'fx/board: fxBoardHidden was not restored');
  a.ctx.state.macroPage.fx = 'pairs';
  const fxp = a.ctx.macroFaceTop('fx', ENV.fx, () => '');
  check(fxp.indexOf('NUMBAR') >= 0 && fxp.indexOf('BOARD') < 0, 'fx/pairs: expected the numeraire chips without the board');
  /* an unknown page id falls back to the Summary */
  a.ctx.state.macroPage.fx = 'nope';
  check(a.ctx.macroFaceTop('fx', ENV.fx, () => '').indexOf('data-mi-page="summary"') >= 0, 'unknown page id did not fall back to summary');
  /* the text tools only CUT engine prose, they never drop or add a word: a recommendation's
     topic + action + detail, and a folded sentence's lead + rest, give back the original */
  const K = a.ctx.MacroInsights.kit;
  const norm = t => String(t).toLowerCase().replace(/[:;]/g, ' ').replace(/\s+/g, ' ').trim();
  for (const face of Object.keys(pages)) {
    const blk = FEED.faces[face];
    (blk.recs || []).forEach(r => {
      const sp = K.splitRec(r.text);
      check(norm([sp.topic, sp.head, sp.tail].join(' ')) === norm(r.text), `${face} rec ${r.rank}: split lost or added text`);
      check(sp.head.length > 0 && sp.head.length <= 160, `${face} rec ${r.rank}: action line is ${sp.head.length} chars`);
    });
    [blk.verdict.equity_line].concat((blk.findings || []).map(f => f.implication), (blk.recs || []).map(r => r.text)).filter(Boolean).forEach(t => {
      const p = K.lead(t, 40);
      check(norm(p.join(' ')) === norm(t), `${face}: lead() lost or added text in "${String(t).slice(0, 50)}…"`);
    });
  }
  /* backdrop + compat entry */
  const bd = a.ctx.macroBackdropHtml('fx');
  check(/mi-bd-item/.test(bd) && !BAD.test(text(bd)), 'backdrop: missing or bad');
  const compat = a.ctx.macroInsightsHtml('gauges', ENV.gauges);
  check(/mi-compat/.test(compat) && !BAD.test(text(compat)), 'compat entry: missing or bad');

  /* ---- 2. the frame alone (macro_pages.js failed to load): generic pages ---- */
  const b = boot({ noPages: true });
  await new Promise(r => setImmediate(r));
  await new Promise(r => setImmediate(r));
  for (const face of Object.keys(pages)) for (const p of pages[face]) {
    b.ctx.state.macroPage[face] = p[0];
    const html = b.ctx.macroFaceTop(face, ENV[face], () => 'LEGACY');
    check(html.indexOf('class="mi-page') >= 0 && !BAD.test(text(html)), `generic ${face}/${p[0]}: bad`);
  }
  check(b.warnings.length === 0, 'generic pages warned → ' + b.warnings.join(' | '));

  /* ---- 3. feed missing: the face opens on its board, the legacy top is kept ---- */
  const c = boot({ noFeed: true });
  await new Promise(r => setImmediate(r));
  await new Promise(r => setImmediate(r));
  for (const face of Object.keys(pages)) {
    c.ctx.state.macroPage[face] = 'summary';
    const html = c.ctx.macroFaceTop(face, ENV[face], () => 'LEGACY');
    check(html.indexOf('data-mi-page="board"') >= 0, `no-feed ${face}: did not fall back to the board`);
    check(html.indexOf('data-mi-go="summary"') < 0, `no-feed ${face}: still offers the Summary tab`);
    check(!BAD.test(text(html)), `no-feed ${face}: bad token`);
  }
  check(c.ctx.macroBackdropHtml('fx') === '', 'no-feed: backdrop should be empty');

  /* ---- 4. the public build: private rows, tables and recommendations are gone ---- */
  const clean = o => (Array.isArray(o) ? o.filter(x => !(x && typeof x === 'object' && x.private === true)).map(clean)
    : (o && typeof o === 'object') ? Object.fromEntries(Object.entries(o)
      .filter(([k, v]) => k !== 'applies_to' && !(v && typeof v === 'object' && v.private === true)).map(([k, v]) => [k, clean(v)])) : o);
  const pub = Object.assign(clean(FEED), { public: true });
  check(JSON.stringify(pub).indexOf('"private":true') < 0, 'public feed: sanitiser left a private object');
  const d = boot({ feed: pub });
  await new Promise(r => setImmediate(r));
  await new Promise(r => setImmediate(r));
  for (const face of Object.keys(pages)) for (const p of pages[face]) {
    d.ctx.state.macroPage[face] = p[0];
    const html = d.ctx.macroFaceTop(face, ENV[face], () => 'LEGACY');
    check(html.indexOf(`data-mi-page="${p[0]}"`) >= 0 && !BAD.test(text(html)), `public ${face}/${p[0]}: bad`);
    check(html.indexOf('mi-priv') < 0, `public ${face}/${p[0]}: a "your list" badge survived`);
  }
  check(d.warnings.length === 0, 'public feed warned → ' + d.warnings.join(' | '));

  console.log(report.join('\n'));
  if (fails.length) { console.error('\nFAIL (' + fails.length + ')\n - ' + fails.join('\n - ')); process.exit(1); }
  console.log('\nPASS — ' + report.length + ' pages, 3 degraded modes, public feed');
})().catch(e => { console.error('FAIL: harness threw', e); process.exit(1); });
