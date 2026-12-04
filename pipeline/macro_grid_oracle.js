#!/usr/bin/env node
/* macro_grid_oracle.js — run web/app.js's OWN grid path in Node, as a parity oracle for
   pipeline/build_macro_grid.py.

     node pipeline/macro_grid_oracle.js --app web/app.js --data web/data --out /tmp/oracle.json
          [--metrics med_fwd_pe,med_pb] [--quick]

   It lifts the needed top-level declarations out of app.js by name (no copy of the logic lives
   here), stubs the DOM/fetch/render edges, loads the same JSON files the browser would, merges
   them the way the default session does (fundamentals for the ▦ face's default Fwd P/E, then
   valuation on top for a Capital metric), and renders rotCountryHtml with the ▦ grid face on for
   every stat (⚖ wt / ≈ med) × tape (filtered / full) × currency × metric × mix. The rendered
   HTML table is parsed back into the text of every cell, the All-markets row and the
   All-sectors column — the printed values a reader sees. Nothing is fetched.
   If app.js renames a function this script fails loudly: that is the drift alarm. */
'use strict';
const fs = require('fs');
const vm = require('vm');
const path = require('path');

function arg(name, dflt) {
  const i = process.argv.indexOf('--' + name);
  return i > 0 ? process.argv[i + 1] : dflt;
}
const has = name => process.argv.includes('--' + name);
const APP = arg('app', path.join(__dirname, '..', 'web', 'app.js'));
const DATA = arg('data', path.join(__dirname, '..', 'web', 'data'));
const OUT = arg('out', null);
const ONLY = (arg('metrics', '') || '').split(',').filter(Boolean);
const MODES = (arg('modes', 'val') || 'val').split(',').filter(Boolean);   // val | vs | rank

/* ---- declaration extraction ------------------------------------------------------- */
const SRC = fs.readFileSync(APP, 'utf8');
const LINES = SRC.split('\n');

function scanEnd(text) {
  // index just past the statement starting at text[0], tracking brackets outside strings,
  // template literals and comments. Regex literals in the lifted consts are bracket-balanced.
  let depth = 0, i = 0, started = false;
  const n = text.length;
  while (i < n) {
    const ch = text[i];
    if (ch === '/' && text[i + 1] === '/') { while (i < n && text[i] !== '\n') i++; continue; }
    if (ch === '/' && text[i + 1] === '*') { i = text.indexOf('*/', i + 2) + 2; continue; }
    if (ch === '"' || ch === "'") {
      i++;
      while (i < n && text[i] !== ch) { if (text[i] === '\\') i++; i++; }
      i++; continue;
    }
    if (ch === '`') {
      i++;
      let d = 0;
      while (i < n) {
        if (text[i] === '\\') { i += 2; continue; }
        if (d === 0 && text[i] === '`') break;
        if (text[i] === '$' && text[i + 1] === '{') { d++; i += 2; continue; }
        if (d > 0 && text[i] === '}') { d--; i++; continue; }
        i++;
      }
      i++; continue;
    }
    if (ch === '(' || ch === '[' || ch === '{') { depth++; started = true; }
    else if (ch === ')' || ch === ']' || ch === '}') depth--;
    else if (ch === ';' && depth === 0) return i + 1;
    else if (ch === '\n' && depth === 0 && started) return i;
    i++;
  }
  return n;
}

function extract(name) {
  const reF = new RegExp('^function\\s+' + name.replace('$', '\\$') + '\\s*\\(');
  const reC = new RegExp('^(const|let|var)\\s+' + name.replace('$', '\\$') + '\\b');
  for (let i = 0; i < LINES.length; i++) {
    const L = LINES[i];
    if (reF.test(L)) {
      let j = i;
      while (j < LINES.length && LINES[j] !== '}') j++;
      return LINES.slice(i, j + 1).join('\n');
    }
    if (reC.test(L)) {
      const rest = LINES.slice(i).join('\n');
      return rest.slice(0, scanEnd(rest));
    }
  }
  throw new Error('app.js has no top-level declaration named ' + name + ' — the oracle has drifted');
}

const NAMES = [
  // value helpers and formatters
  'isNil', 'esc', 'fmtNum', 'fmtInt', 'fmtPct', 'fmtSignedPct', 'fmtSigned', 'fmtMoney',
  'heatStyle', 'barCell', '_pos', '_fin',
  // rows -> sector aggregates
  'expandColumnar', 'flatRows', 'applyFilters', 'boardRows', 'splitOf', 'scaleSplit', 'dropDupes',
  'MARKET_OF_REGION', 'REGION_OF_MARKET', 'marketOfRegion', 'regionOfMarket',
  'RATIO_CAP', 'BASE_EFF_RATIO', 'BASE_EFF_FLAG', 'CTRY_BASE_EFF', 'WINSOR_K', '_wtFloors', '_wtAgg', '_wtTop',
  'AGG_MAP', 'secWeighted', 'applyAgg', '_lsMed', '_lsShare', 'LEADER_MIN_VAL', 'leaderFloor',
  'secAggRow', 'liveSecs', 'tapeCapTotals', 'tapeCapOf', 'stampMktShare', 'mktShareOf', 'gdpOf',
  'DCF_YRS', 'dcfConst', 'dcfFade', 'dcfTerminal', 'pathCagr', 'dcfForwardEV', 'dcfRoicT',
  'dcfSolveG0', 'dcfSolvePerpG', 'aggDcf',
  'mergeFundamentals', 'mergeValuation',
  // the country board and the grid
  'CTRY_CCY', 'CTRY_FX_KEY', 'countryToUsd', 'CTRY_RATIO_KEYS', 'CTRY_RATIO_COV',
  'CTRY_WEIGHT_BASIS', 'CTRY_RET_W', 'countryAgg', 'countryCols', 'DEMEDIAN', 'basisTips',
  'CTRY_BLOC', 'CTRY_BLOC_LABEL', 'CTRY_MINN', 'ctryFilterBar', 'NUM_WORDS', 'numWord',
  'CTRY_LOWGOOD', 'ctryCombine', 'ctryHeatScale', 'CTRY_GRID_SIZE', 'CTRY_GRID_SUM', 'CTRY_GRID_GDP',
  'CTRY_GRID_SIZEK', 'ctryGridMetrics', 'ctryGridKey', 'ctryFamNeeds', 'ctryGridNeeds', 'ctryUnitOf',
  'ctryGridFaceHtml', 'countryGridHtml', 'CTRY_FAMILIES', 'ctryFamily', 'rotCountryHtml',
];

const PRELUDE = `
var state = {
  tab: 'rotation', rotCountry: true, rotCtryGridFace: true, rotCtryGridM: 'med_fwd_pe',
  secAgg: 'wt', rotBoardFull: false, rotCtryMix: 'own', rotCtryCcy: 'local', rotCtryGridV: 'val',
  rotCtrySel: [], rotCtryOnly: false, rotCtryBloc: '', rotCtryMinN: 0, rotCtrySec: '',
  rotCtryGridSort: {}, rotCtrySort: null, ctryFamily: 'summary',
  filters: { search: '', sector: '', signal: '', stack: '', dir: '', status: '', rvol: 0,
             val: 50000000, gics: '', wl: '' },
  colFilters: {}, shortOnly: false, data: {}, macroHorizon: '1M', macroShow: 'lvl',
};
let dupData, splitData = null, splitN = 0, BOARD_DUPES = [], BOARD_SPLIT = [];
let gdpData, valData, fundData, macroData = null;
let _tapeKey = '', _tapeTot = null;
const TABS = { rotation: { sectorFieldKey: 'region', hasRvol: false, hasWatchlist: true, columns: [] } };
const SHORTLIST = new Set(); const SHORT_TABS = new Set(['rotation']); let WL = null;
function render() {}
function loadTab() { return Promise.resolve(null); }
function loadCountryMacro() { return Promise.resolve(null); }
function stampCapWeight() {}            /* writes cap_wt / ff_wt only — the grid never reads them */
function fundVerdict() { return null; } /* the Read chip, not an aggregate input */
function saveTabFilters() {}
function colFilterPass() { return true; }
function wlFilterSet() { return null; }
`;

const code = PRELUDE + '\n' + NAMES.map(extract).join('\n\n') + `
;globalThis.__api = {
  setData(D) {
    dupData = (D.dup && D.dup.symbols) ? D.dup.symbols : null;
    splitData = (D.dup && D.dup.split) || {}; splitN = Object.keys(splitData).length;
    gdpData = (D.gdp && D.gdp.markets) ? D.gdp : null;
    fundData = D.fund; valData = D.val;
    state.data.fx = D.fx ? expandColumnar(D.fx) : undefined;
  },
  mkEnv(rot, withVal) {
    const env = expandColumnar(JSON.parse(rot));
    mergeFundamentals(env);
    if (withVal) mergeValuation(env);
    return env;
  },
  render(env, o) {
    Object.assign(state, o);
    state.data.rotation = env;            /* tapeCapTotals reads the tape from here */
    _tapeKey = ''; _tapeTot = null;
    return rotCountryHtml(env, null);
  },
  metrics() { return ctryGridMetrics().map(c => [c[0], c[5]]); },
  /* The 🌐 board rows exactly as rotCountryHtml builds them before its sort / bloc / min /
     picks: boardRows -> liveSecs('sector_raw') -> countryToUsd (perf, USD) -> countryAgg on the
     face's keys, then the two derived columns (typ_gap_pe on fund, perp_vs_bar on cap) — the
     only lines here that restate rotCountryHtml rather than call it. */
  board(env, face, o) {
    Object.assign(state, o);
    state.data.rotation = env;
    _tapeKey = ''; _tapeTot = null;
    const cRows = boardRows(env, null, { allRegions: true, skipShort: true });
    let src = liveSecs(cRows, 'sector_raw');
    if (o.rotCtryCcy === 'usd' && face === 'perf') { const c = countryToUsd(src); if (c) src = c; }
    const keys = countryCols(face).map(c => c[0]).filter(k => k !== 'perp_vs_bar');
    const rows = countryAgg(src, keys);
    if (face === 'fund') {
      for (const r of rows) {
        const tO = r.typ && r.typ.med_fwd_pe, mO = r.own && r.own.med_fwd_pe;
        const tW = r.typW && r.typW.med_fwd_pe, mW = r.world && r.world.med_fwd_pe;
        r.own.typ_gap_pe = (isNil(tO) || isNil(mO)) ? null : tO - mO;
        r.world.typ_gap_pe = (isNil(tW) || isNil(mW)) ? null : tW - mW;
        r.cov.typ_gap_pe = r.cov.med_fwd_pe;
      }
    }
    if (face === 'cap') {
      const K = (valData && valData.constants) || {};
      for (const r of rows) {
        const bar = K[r.market] && K[r.market].terminal_bar;
        for (const m of ['own', 'world']) {
          r[m].perp_vs_bar = (isNil(r[m].med_perp_g) || isNil(bar)) ? null : r[m].med_perp_g - bar * 100;
        }
        r.cov.perp_vs_bar = r.cov.med_perp_g;
      }
    }
    return rows.map(r => ({ market: r.market, n: r.n, cap: r.cap, cap_ff: r.cap_ff, rev: r.rev,
      cap_gdp: r.cap_gdp, rev_gdp: r.rev_gdp, mkt_share: r.mkt_share, base_eff: r.base_eff,
      own: r.own, world: r.world, cov: r.cov }));
  },
};
`;

const sandbox = { console, Math, JSON, Promise, Set, Map, Object, Array, Number, String, isFinite, Intl };
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(code, sandbox, { filename: 'app_extract.js' });
const api = sandbox.__api;

/* ---- data ---------------------------------------------------------------------------- */
const read = f => { try { return JSON.parse(fs.readFileSync(path.join(DATA, f), 'utf8')); } catch (e) { return null; } };
const rotText = fs.readFileSync(path.join(DATA, 'rotation.json'), 'utf8');
const D = { fund: read('fundamentals.json'), val: read('valuation.json'), dup: read('dup_lines.json'),
            gdp: read('gdp.json'), fx: read('fx.json') };
for (const k of ['fund', 'val']) {
  const e = D[k];
  if (e && Array.isArray(e.cols) && e.rows && !Array.isArray(e.rows)) {   // columnar dict envelope
    const cols = e.cols;
    for (const s of Object.keys(e.rows)) {
      const a = e.rows[s];
      if (!Array.isArray(a)) continue;
      const o = {}; cols.forEach((c, i) => { if (a[i] !== null && a[i] !== undefined) o[c] = a[i]; });
      e.rows[s] = o;
    }
  }
}
api.setData(D);
const envF = api.mkEnv(rotText, false);
const envFV = api.mkEnv(rotText, true);

/* ---- render + parse ------------------------------------------------------------------ */
const unesc = s => s.replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&lt;/g, '<')
  .replace(/&gt;/g, '>').replace(/&amp;/g, '&');
function parseGrid(html) {
  const t0 = html.indexOf('<table class="rot-lead ctry-grid">');
  if (t0 < 0) return null;
  const t1 = html.indexOf('</table>', t0);
  const tbl = html.slice(t0, t1);
  const trs = tbl.split('<tr').slice(1);
  const head = trs[0];
  const secs = [];
  const reTh = /<th class="rot-th[^"]*"[^>]*?data-tip="([^"]*)"[^>]*>/g;
  let m;
  while ((m = reTh.exec(head))) {
    const tip = unesc(m[1]);
    const cut = tip.indexOf(' — ');
    if (tip.startsWith('The market overall')) continue;
    secs.push(tip.slice(0, cut));
  }
  const rows = {}, world = {};
  let corner = null;
  const reTd = /<td class="num[^"]*"[^>]*>([\s\S]*?)<\/td>/g;
  for (const tr of trs.slice(1)) {
    const tds = [];
    let t;
    reTd.lastIndex = 0;
    while ((t = reTd.exec(tr))) tds.push(t[1]);
    const pick = tr.match(/data-cpick="([^"]*)"/);
    if (pick) {
      const cells = {};
      secs.forEach((s, i) => { cells[s] = tds[i]; });
      rows[unesc(pick[1])] = { cells, total: tds[secs.length] };
    } else if (tr.indexOf('ctry-gridworld') >= 0) {
      secs.forEach((s, i) => { world[s] = tds[i]; });
      corner = tds[secs.length];
    }
  }
  return { secs, rows, world, corner };
}

const metrics = api.metrics().filter(([k]) => !ONLY.length || ONLY.includes(k));
const RET = new Set(['med_1w', 'med_1m', 'med_3m', 'med_6m', 'med_ytd', 'med_1y']);
const grids = {};
const board = {};
const t0 = Date.now();
if (MODES.some(m => m !== 'val')) {
  for (const mode of MODES.filter(m => m !== 'val')) {
    for (const stat of ['wt', 'med']) {
      for (const tape of ['filtered', 'full']) {
        for (const [k, fam] of metrics) {
          const env = fam === 'Capital' ? envFV : envF;
          const html = api.render(env, { secAgg: stat, rotBoardFull: tape === 'full', rotCtryGridM: k,
                                         rotCtryMix: 'own', rotCtryCcy: 'local', rotCtryGridV: mode });
          grids[[stat, tape, 'local', k, 'own', mode].join('|')] = parseGrid(html);
        }
      }
    }
  }
  api.render(envF, { rotCtryGridV: 'val' });
}
if (has('board')) {
  for (const face of ['perf', 'fund', 'cap']) {
    for (const stat of ['wt', 'med']) {
      for (const tape of ['filtered', 'full']) {
        for (const ccy of (face === 'perf' ? ['local', 'usd'] : ['local'])) {
          board[[face, stat, tape, ccy].join('|')] = api.board(face === 'cap' ? envFV : envF, face,
            { secAgg: stat, rotBoardFull: tape === 'full', rotCtryCcy: ccy, rotCtryGridV: 'val' });
        }
      }
    }
  }
}
if (has('no-val')) metrics.length = 0;
for (const stat of (has('quick') ? ['wt'] : ['wt', 'med'])) {
  for (const tape of (has('quick') ? ['filtered'] : ['filtered', 'full'])) {
    for (const [k, fam] of metrics) {
      const env = fam === 'Capital' ? envFV : envF;
      for (const ccy of (RET.has(k) ? ['local', 'usd'] : ['local'])) {
        for (const mix of ['own', 'world']) {
          const html = api.render(env, { secAgg: stat, rotBoardFull: tape === 'full', rotCtryGridM: k,
                                         rotCtryMix: mix, rotCtryCcy: ccy });
          const g = parseGrid(html);
          if (!g) throw new Error('no grid rendered for ' + [stat, tape, ccy, k, mix].join('|'));
          grids[[stat, tape, ccy, k, mix].join('|')] = g;
        }
      }
    }
  }
}
const out = { as_of: ((rotText.slice(0, 4000).match(/"as_of"\s*:\s*"([^"]*)"/) || [])[1]) || null,
              metrics: api.metrics().map(([k]) => k),
              n_grids: Object.keys(grids).length, ms: Date.now() - t0, grids, board };
if (OUT) fs.writeFileSync(OUT, JSON.stringify(out));
else process.stdout.write(JSON.stringify(out));
