// seo_qa.mjs — does every public page open the exact app view it stands for?
// node seo_qa.mjs <base> <paths.txt> <seo_site dir> <out.json> [--mode fresh|session] [--conc 4]
// For each path: read the static page's <meta app-route> + <meta app-state> (the intent), load the composed page
// through the local Cloudflare simulation in headless Chrome, wait for the app to paint, read the app's own state
// and compare. fresh = a new browser context (empty storage) per page, as a first-time visitor from a search
// engine; session = one context for every page in turn, as a returning visitor (catches state leaking between views).
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';

const [,, BASE, LIST, SITE, OUT, ...rest] = process.argv;
const MODE = rest.includes('--mode') ? rest[rest.indexOf('--mode') + 1] : 'fresh';
const CONC = rest.includes('--conc') ? +rest[rest.indexOf('--conc') + 1] : 4;
const PORT = 9300 + Math.floor(Math.random() * 400);
const CHROME = process.env.CHROME_BIN || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const prof = fs.mkdtempSync(path.join(os.tmpdir(), 'seoqa-'));
const chrome = spawn(CHROME, ['--headless=new', `--remote-debugging-port=${PORT}`, `--user-data-dir=${prof}`, '--no-first-run',
  '--no-default-browser-check', '--window-size=1400,1000', '--disable-gpu', 'about:blank'], { stdio: 'ignore' });
const sleep = ms => new Promise(r => setTimeout(r, ms));
const unesc = s => s.replace(/&quot;/g, '"').replace(/&#x27;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');

function intent(p) {
  const f = path.join(SITE, p.replace(/^\//, ''), 'index.html');
  const html = fs.readFileSync(f, 'utf8');
  const r = /<meta name="app-route" content="([^"]*)"/.exec(html);
  const s = /<meta name="app-state" content="([^"]*)"/.exec(html);
  return { route: r ? unesc(r[1]) : null, seeds: s ? JSON.parse(unesc(s[1])) : {} };
}

let ws, seq = 0;
const pending = new Map(), listeners = [];
function send(method, params = {}, sessionId) {
  const id = ++seq;
  ws.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
  return new Promise((res, rej) => pending.set(id, { res, rej }));
}
async function connect() {
  for (let i = 0; i < 60; i++) {
    try { const v = await (await fetch(`http://127.0.0.1:${PORT}/json/version`)).json(); ws = new WebSocket(v.webSocketDebuggerUrl); break; } catch (e) { await sleep(250); }
  }
  await new Promise(r => ws.addEventListener('open', r, { once: true }));
  ws.addEventListener('message', ev => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) { const p = pending.get(m.id); pending.delete(m.id); m.error ? p.rej(new Error(m.error.message)) : p.res(m.result); }
    else for (const l of listeners) l(m);
  });
}

const PROBE = `(() => { const q = s => document.querySelector(s); let o = { hash: location.hash, path: location.pathname, ssr: !!document.getElementById('seo-ssr'),
  title: document.title, canonical: (q('link[rel=canonical]') || {}).href || null, nav: !!q('.nav-bar') };
  try { o.tab = state.tab; o.rotCountry = !!state.rotCountry; o.grid = !!state.rotCtryGridFace; o.filters = { sector: state.filters.sector || '', gics: state.filters.gics || '', search: state.filters.search || '', wl: state.filters.wl || '', val: state.filters.val };
    o.sort = state.sort && state.sort[state.tab] ? state.sort[state.tab].key + '.' + (state.sort[state.tab].dir === 'asc' ? 'a' : 'd') : null;
    o.face = state.rotModels ? 'val' : state.rotVal ? 'cap' : state.rotFund ? 'fund' : state.rotBonds ? 'bonds' : 'perf';
    o.gridM = state.rotCtryGridM || ''; o.family = typeof ctryFamily === 'function' ? ctryFamily() : null;
    o.macroFace = typeof curMacroFace === 'function' ? curMacroFace() : null; o.macroPage = state.macroPage || null; } catch (e) { o.stateErr = String(e); }
  try { o.cv = { open: !!CV.open, sym: CV.sym || null, sec: CV.sec || null, painted: !!q('.cv-layer:not([hidden]) .cv-head') }; } catch (e) {}
  return JSON.stringify(o); })()`;

function expectFor(it) {
  const r = it.route || '', s = it.seeds || {};
  const [h, qs] = r.split('?');
  const qp = new URLSearchParams(qs || '');
  const E = [];
  let m;
  if ((m = /^#company=([^&]+)(?:&sec=(\w+))?/.exec(r))) {
    E.push(['cv.sym', decodeURIComponent(m[1])], ['cv.sec', m[2] || 'overview'], ['cv.painted', true]);
  } else if (h === '#rotation') {
    E.push(['tab', 'rotation'], ['rotCountry', false], ['filters.sector', qp.get('sector') || ''], ['filters.gics', qp.get('gics') || ''],
      ['filters.search', ''], ['filters.wl', '']);
    if (qp.get('sort')) E.push(['sort', qp.get('sort')]);
  } else if (h === '#macro') {
    E.push(['tab', 'rotation'], ['rotCountry', true], ['grid', true], ['filters.sector', ''], ['filters.gics', '']);
    if (s['dash-rotctrygridm']) E.push(['gridM', s['dash-rotctrygridm']]);
  } else if (h === '#macro/countries') {
    E.push(['tab', 'rotation'], ['rotCountry', true], ['grid', false], ['filters.sector', ''], ['filters.gics', '']);
    if (s['dash-ctryfamily']) E.push(['family', s['dash-ctryfamily']]);
  } else if ((m = /^#macro\/(fx|gauges|commodities|crypto|bonds)(?:\/(\w+))?$/.exec(h))) {
    E.push(['macroFace', m[1]]);
    if (m[2]) E.push(['macroPage.' + m[1], m[2]]);
  } else if ((m = /^#ipo(?:\/(\w+))?/.exec(h))) {
    E.push(['tab', 'ipo']);
  } else if ((m = /^#mrm(?:\/(.+))?/.exec(h))) {
    E.push(['tab', 'mrm']); if (m[1]) E.push(['hashStarts', '#mrm/' + m[1]]);
  } else if ((m = /^#([a-z_]+)$/.exec(h))) {
    E.push(['tab', m[1]]);
  }
  for (const k of ['dash-rotfund', 'dash-rotval', 'dash-rotbonds', 'dash-rotmodels']) if (s[k] === '1') E.push(['face', { 'dash-rotfund': 'fund', 'dash-rotval': 'cap', 'dash-rotbonds': 'bonds', 'dash-rotmodels': 'val' }[k]]);
  if (s['dash-rotfund'] === '0' && s['dash-rotval'] === '0' && s['dash-rotbonds'] === '0' && s['dash-rotmodels'] === '0' && h === '#rotation') E.push(['face', 'perf']);
  E.push(['nav', true]);
  return E;
}
const get = (o, k) => k === 'hashStarts' ? o.hash : k.split('.').reduce((a, x) => (a == null ? a : a[x]), o);

async function runOne(p, ctxId) {
  const it = intent(p);
  const res = { path: p, route: it.route, seeds: it.seeds, ok: false, fails: [], errors: [] };
  const { targetId } = await send('Target.createTarget', { url: 'about:blank', ...(ctxId ? { browserContextId: ctxId } : {}) });
  const { sessionId } = await send('Target.attachToTarget', { targetId, flatten: true });
  const onMsg = m => { if (m.sessionId === sessionId && m.method === 'Runtime.exceptionThrown') res.errors.push((m.params.exceptionDetails.exception || {}).description?.slice(0, 160) || m.params.exceptionDetails.text); };
  listeners.push(onMsg);
  try {
    await send('Runtime.enable', {}, sessionId);
    await send('Page.enable', {}, sessionId);
    await send('Page.navigate', { url: BASE + p }, sessionId);
    const company = /^#company=/.test(it.route || '');
    let o = null;
    for (let t = 0; t < 70; t++) {          // up to ~28 s
      await sleep(400);
      try {
        const r = await send('Runtime.evaluate', { expression: PROBE, returnByValue: true }, sessionId);
        o = JSON.parse(r.result.value);
        const ready = company ? (o.cv && o.cv.painted) : (o.tab && t > 8);
        if (ready && !o.ssr) break;
        if (ready && t > 40) break;
      } catch (e) { /* page still loading */ }
    }
    res.state = o;
    if (!o) { res.fails.push('no state'); return res; }
    for (const [k, want] of expectFor(it)) {
      const got = get(o, k);
      const ok = k === 'hashStarts' ? String(got || '').startsWith(want) : JSON.stringify(got) === JSON.stringify(want);
      if (!ok) res.fails.push(`${k}: want ${JSON.stringify(want)} got ${JSON.stringify(got)}`);
    }
    if (o.ssr) res.fails.push('crawler copy still on the page after the app painted');
    if (!o.canonical || !o.canonical.endsWith(p)) res.fails.push(`canonical ${o.canonical}`);
    res.ok = res.fails.length === 0;
  } catch (e) {
    res.fails.push('runner: ' + e.message);
  } finally {
    listeners.splice(listeners.indexOf(onMsg), 1);
    try { await send('Target.closeTarget', { targetId }); } catch (e) {}
  }
  return res;
}

(async () => {
  await connect();
  const paths = fs.readFileSync(LIST, 'utf8').split('\n').map(s => s.trim()).filter(Boolean);
  const results = [];
  let shared = null;
  if (MODE === 'session') shared = (await send('Target.createBrowserContext')).browserContextId;
  let i = 0;
  const worker = async () => {
    while (i < paths.length) {
      const p = paths[i++];
      let ctx = shared;
      if (MODE === 'fresh') ctx = (await send('Target.createBrowserContext')).browserContextId;
      const r = await runOne(p, ctx);
      if (MODE === 'fresh') { await sleep(1500); try { await send('Target.disposeBrowserContext', { browserContextId: ctx }); } catch (e) {} }
      results.push(r);
      if (results.length % 10 === 0) fs.writeFileSync(OUT, JSON.stringify({ done: results.length, of: paths.length, results }, null, 0));
      process.stdout.write(`${r.ok ? '.' : 'F'}`);
    }
  };
  await Promise.all(Array.from({ length: MODE === 'session' ? 1 : CONC }, worker));
  fs.writeFileSync(OUT, JSON.stringify({ done: results.length, of: paths.length, mode: MODE, results }, null, 0));
  const bad = results.filter(r => !r.ok);
  console.log(`\nQA ${MODE}: ${results.length - bad.length}/${results.length} pages open the exact app view`);
  for (const b of bad.slice(0, 40)) console.log(' FAIL', b.path, '|', b.fails.join(' ; '));
  chrome.kill('SIGTERM');
  process.exit(0);
})().catch(e => { console.error(e); chrome.kill('SIGTERM'); process.exit(1); });
