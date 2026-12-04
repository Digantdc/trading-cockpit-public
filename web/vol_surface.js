/* vol_surface.js — the "Volatility surface" card in Competitor Analysis ▸ Charts (public; lane p2-core 2026-10-23, the
   public port of the localhost prototype web/lab3d/cv3d.js). Built on CVW (chart_views.js) + S3D (surface3d.js).
   Owner rule: best view PRIMARY, the others one click away → primary = SMILE CURVES (IV across strikes, one line per
   expiry); chips Heat map · Term (at-the-money IV by expiry) · 3D (the surface, drag to rotate); plus Level | 5-day change.
   The chip choice is remembered (CVW id 'vol-surface'), Level | Change too (localStorage 'vols.mode', try/catch).
   Shows only for names in data/vol_surfaces.json (pipeline/build_vol_surfaces.py, nightly with the options job). Until
   that file exists the card falls back, on localhost only, to lab3d/data/vol_surfaces.json (web/lab3d/ never ships).
   The file is fetched once, the first time the Charts section opens (0 requests elsewhere); dfetch.js content-addresses it
   on the public build. Lookup tries the US ticker forms (BRK-B / BRK.B / BRK B).
   Hook-in, ZERO edits to company*.js / app.js: wraps cmpRender / cmpRedraw (company_compare.js) and paints the card after
   #cv-cmp. Schema read: {as_of, prev_as_of, m[], names:{SYM:{spot, dte[], expiry[], iv[][], chg[][], pts[[m,dte,iv]],
   src, read:{atm30, put10, call10, term, n_quotes}}}}.  One global: VOLS (state + test hooks). */
(function () {
  'use strict';
  /* Dark launch (main session, 2026-10-23): live on localhost now; the public site gets it when CVW's PUBLIC_ON flips to true at
     the ship milestone (vol data landed + readability_sweep / header_sweep clean). Owner approved shipping; this only
     stops the nightly deploy from publishing it half-finished. */
  if (!(window.CVW && CVW.live && CVW.live())) return;   // the ship switch is CVW's PUBLIC_ON (chart_views.js, loads first)
  if (window.VOLS) return;
  const URLS = ['data/vol_surfaces.json'];
  if (/^(127\.0\.0\.1|localhost)$/.test(location.hostname)) URLS.push('lab3d/data/vol_surfaces.json');
  const LS_MODE = 'vols.mode';
  const ST = { mode: 'level', vol: null, volP: null, url: null, err: null, m: null };
  try { if (localStorage.getItem(LS_MODE) === 'chg') ST.mode = 'chg'; } catch (e) { /* storage blocked */ }

  const fin = v => typeof v === 'number' && isFinite(v);
  const X = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const ds = s => (typeof dispSym === 'function' ? dispSym(s) : String(s));
  const has = n => typeof window[n] === 'function';
  const dshort = d => { const t = new Date(d + 'T00:00:00Z'); return isNaN(t) ? String(d) : t.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' }); };
  const sgn = (v, dp) => (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(dp === undefined ? 1 : dp);
  const SRC = { close: 'IV from the last trade', mid: 'IV from the bid/ask mid', ibkr: 'IBKR chains', tv: 'TradingView chains' };

  /* ═══ data ═══ */
  function load() {
    if (ST.volP) return ST.volP;
    const tryUrl = i => (i >= URLS.length ? Promise.resolve(null) : fetch(URLS[i])
      .then(r => (r.ok ? r.json() : null))
      .catch(e => { ST.err = String(e); return null; })
      .then(j => (j && j.names ? (ST.url = URLS[i], j) : tryUrl(i + 1))));
    ST.volP = tryUrl(0).then(j => { ST.vol = j; return j; });
    return ST.volP;
  }
  function keyOf(S, names) {
    if (!S || !names) return null;
    const c = [S.symbol];
    if (S.market === 'US' || /United States/.test(S.region || '')) {
      const d = ds(S.symbol);
      c.push(d, d.replace(/[./ ]/g, '-'), d.replace(/[./-]/g, ' '), d.replace(/[-/ ]/g, '.'));
    }
    return c.find(k => k && Object.prototype.hasOwnProperty.call(names, k)) || null;
  }

  /* ═══ the plain-English read, with worked numbers ═══ */
  function atmNear(V, N, grid) {                     // the at-the-money node of the expiry nearest 30 days
    const ix = V.m.findIndex(m => Math.abs(m - 1) < 1e-6);
    if (ix < 0) return null;
    let best = null;
    (N.dte || []).forEach((d, i) => { const v = grid[i] && grid[i][ix]; if (fin(v) && (!best || Math.abs(d - 30) < Math.abs(best.dte - 30))) best = { dte: d, v }; });
    return best;
  }
  function skewWord(p, c) {
    if (p > 0 && c > 0) return `both sides cost more than at-the-money (a smile), ${p >= c ? 'downside' : 'upside'} slightly more`;
    if (p <= 0 && c <= 0) return 'both sides are cheaper than at-the-money';
    return p > c ? 'the market pays up for downside protection' : 'upside calls are bid over downside puts';
  }
  function levelRead(V, N) {
    const r = N.read || {}, f1 = v => Math.abs(v).toFixed(1), out = [];
    if (fin(r.atm30)) out.push(`30-day at-the-money IV <b>${r.atm30.toFixed(1)}%</b> — options price a typical one-month move of about ±${(r.atm30 / Math.sqrt(12)).toFixed(1)}% (${r.atm30.toFixed(1)} ÷ √12).`);
    else { const a = atmNear(V, N, N.iv || []); if (a) out.push(`At-the-money IV <b>${a.v.toFixed(1)}%</b> at ${a.dte} days (no expiries on both sides of 30 days, so no 30-day figure).`); }
    let p = r.put10, c = r.call10, at = '';
    if (!fin(p) && !fin(c)) {                        // no 30-day skew: read it off the expiry nearest 30 days (10–60)
      const ix = k => V.m.findIndex(m => Math.abs(m - k) < 1e-6), i0 = ix(1), ip = ix(0.9), ic = ix(1.1);
      let bi = -1;
      (N.dte || []).forEach((d, i) => { const row = (N.iv || [])[i] || []; if (d >= 10 && d <= 60 && fin(row[i0]) && (fin(row[ip]) || fin(row[ic])) && (bi < 0 || Math.abs(d - 30) < Math.abs(N.dte[bi] - 30))) bi = i; });
      if (bi >= 0) { const row = N.iv[bi]; p = fin(row[ip]) ? row[ip] - row[i0] : null; c = fin(row[ic]) ? row[ic] - row[i0] : null; at = ` at ${N.dte[bi]} days`; }
    }
    const mo = v => (v >= 0 ? 'more' : 'less');
    if (fin(p) && fin(c)) out.push(`Puts 10% below spot cost ${f1(p)} vol points ${mo(p)}${at}, calls 10% above ${f1(c)} ${mo(c)} — ${skewWord(p, c)}.`);
    else if (fin(p)) out.push(`Puts 10% below spot cost ${f1(p)} vol points ${mo(p)} than at-the-money${at}${p > 0 ? ' — the market pays up for downside protection' : ''}.`);
    else if (fin(c)) out.push(`Calls 10% above spot cost ${f1(c)} vol points ${mo(c)} than at-the-money${at}${c < 0 ? ' — upside is priced cheaper than the middle' : ''}.`);
    else out.push('Too few strikes quoted 10% either side of spot around 30 days to measure the skew.');
    const dd = N.dte || [];
    if (fin(r.term) && dd.length > 1) {
      const span = `(${Math.max(...dd)} vs ${Math.min(...dd)} days)`;
      out.push(r.term < 0 ? `Long-dated IV ${f1(r.term)} pts under short-dated ${span} — near-term risk is priced higher.`
        : r.term > 0 ? `Long-dated IV ${f1(r.term)} pts over short-dated ${span} — the usual upward slope.` : `Long- and short-dated IV are level ${span}.`);
    }
    return out.join(' ');
  }
  function chgRead(V, N) {
    let up = 0, dn = 0, n = 0, hi = null, lo = null;
    (N.chg || []).forEach((row, i) => (row || []).forEach((v, j) => {
      if (!fin(v)) return;
      n++; if (v >= 0.05) up++; else if (v <= -0.05) dn++;
      if (!hi || v > hi.v) hi = { v, m: V.m[j], d: N.dte[i] };
      if (!lo || v < lo.v) lo = { v, m: V.m[j], d: N.dte[i] };
    }));
    if (!n) return 'No 5-day change: none of today\'s expiries had clean quotes five sessions ago.';
    const a = atmNear(V, N, N.chg || []), at = p => `${p.m.toFixed(2)} × spot, ${p.d} days`;
    return `Since ${dshort(V.prev_as_of)}: IV rose on <b>${up}</b> of ${n} surface points and fell on <b>${dn}</b>.`
      + (a ? ` At-the-money ${a.dte}-day IV ${sgn(a.v)} pts.` : '')
      + (hi && hi.v > 0 ? ` Biggest rise ${sgn(hi.v)} pts at ${at(hi)}.` : '')
      + (lo && lo.v < 0 ? ` Biggest fall ${sgn(lo.v)} pts at ${at(lo)}.` : '');
  }

  /* ═══ the card ═══ */
  function paint() {
    const card = document.getElementById('vols-card'), V = ST.vol;
    if (!card || !V || typeof CMP === 'undefined' || !CMP.S || !window.CVW) return;
    const key = keyOf(CMP.S, V.names), N = key && V.names[key];
    if (!N || !Array.isArray(N.dte) || !N.dte.length) return;
    card.dataset.sym = key;
    const hasChg = (N.chg || []).some(r => (r || []).some(fin));
    const chg = ST.mode === 'chg' && hasChg, m = chg ? 'chg' : 'level';
    card.dataset.mode = m;
    const one = N.dte.length < 2, r = N.read || {};
    const b = (v, lab, dis) => `<button type="button" data-vols-mode="${v}" class="cvw-chip${m === v ? ' on' : ''}" aria-pressed="${m === v}"${dis ? ` disabled title="${X(dis)}"` : ''}>${lab}</button>`;
    if (ST.m) { ST.m.destroy(); ST.m = null; }
    const nq = fin(r.n_quotes) ? r.n_quotes : (N.pts || []).length;
    card.innerHTML = `<div class="vols-h"><h3>Volatility surface</h3>
        <span class="cvw-bar vols-seg" role="group" aria-label="Level or 5-day change">${b('level', 'Level')}${b('chg', '5-day change', hasChg ? '' : V.prev_as_of ? `None of today's expiries had clean quotes on ${V.prev_as_of}` : 'No earlier surface to compare with yet — the change view starts once a week of surfaces exists')}</span></div>
      <p class="vols-read">${chg ? chgRead(V, N) : levelRead(V, N)}</p>
      ${one ? '<p class="vols-one">Only one expiry has clean quotes, so this is its smile — a surface needs two or more.</p>' : ''}
      <div class="vols-views"></div>
      <p class="vols-terms"><b>IV</b> (implied volatility) = the yearly swing the option prices imply, 1 vol point = 1 point of IV ·
        <b>Skew</b> = how much more options away from spot cost than at-the-money · <b>Term structure</b> = how IV changes with time to expiry.</p>
      <p class="vols-foot">Data ${X(V.as_of)}${chg ? ` vs ${X(V.prev_as_of)} (same expiry, same strike ÷ spot)` : ''} · ${X(nq)} quotes used${N.src ? ` (${X(SRC[N.src] || N.src)})` : ''}
        · ${chg ? '' : 'dots = measured quotes · '}a grid point is filled only from quotes within 2.5% of spot of it — wider gaps are left blank</p>`;
    const host = card.querySelector('.vols-views');
    const lo = Math.min(...N.dte), hi = Math.max(...N.dte);
    let yt = [7, 30, 90, 180, 365].filter(t => t >= lo && t <= hi);
    if (yt.length < 2) yt = [...new Set([lo, ...yt, hi])];
    const m0 = V.m[0], m1 = V.m[V.m.length - 1];
    const xt = [0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3].filter(t => t >= m0 - 1e-9 && t <= m1 + 1e-9);
    const expOf = d => { const i = N.dte.indexOf(Math.round(d)); return i >= 0 && N.expiry ? N.expiry[i] : null; };
    const G = {
      x: V.m, y: N.dte, z: chg ? N.chg : N.iv,
      points: chg ? [] : (N.pts || []).filter(p => p && fin(p[0]) && fin(p[1]) && fin(p[2]) && p[0] >= m0 && p[0] <= m1).map(p => ({ x: p[0], y: p[1], z: p[2] })),
      diverging: chg, zCenter: 0,
      xLabel: 'Strike ÷ spot', yLabel: 'Days to expiry', zLabel: chg ? 'IV change, pts' : 'IV %',
      xFmt: v => v.toFixed(2), yFmt: v => String(Math.round(v)), zFmt: chg ? v => sgn(v) : v => v.toFixed(1),
    };
    const tip = d => {
      const e = expOf(d.y), k = fin(N.spot) ? ` (strike ≈ ${(d.x * N.spot).toFixed(N.spot < 20 ? 2 : 0)})` : '';
      return `Strike ÷ spot ${d.x.toFixed(2)}${k}<br>${Math.round(d.y)} days to expiry${e ? ' · ' + X(e) : ''}<br><b>`
        + (chg ? `IV ${sgn(d.z)} pts since ${X(dshort(V.prev_as_of))}` : `IV ${d.z.toFixed(1)}%`) + `</b>${d.measured ? '<br><i>measured quote</i>' : ''}`;
    };
    const lineName = (d, i) => `${d}d${N.expiry && N.expiry[i] ? ' · ' + dshort(N.expiry[i]) : ''}`;
    const atmIx = V.m.findIndex(v => Math.abs(v - 1) < 1e-6);
    const atmN = atmIx < 0 ? 0 : (G.z || []).filter(row => row && fin(row[atmIx])).length;
    const H = window.innerWidth < 600 ? 250 : 290;
    const views = [
      { key: 'smiles', label: 'Smiles', tip: 'IV across strikes, one line per expiry',
        draw: box => CVW.curves(box, G, { by: 'row', lineName, hTicks: xt, height: H, tip, ref: [{ axis: 'h', v: 1, label: 'spot' }] }) },
      { key: 'heat', label: 'Heat map', tip: 'the same grid as coloured cells — expiries down, strikes across',
        draw: box => CVW.heat(box, G, { tip, xTicks: xt }) },
    ];
    if (!one && atmN >= 2) views.push({ key: 'term', label: 'Term', tip: 'at-the-money IV by expiry (the term structure)',
      draw: box => CVW.curves(box, G, { by: 'col', lines: [1], hScale: 'sqrt', hTicks: N.dte.length <= 8 ? N.dte : yt, labels: true, height: H - 30,
        lineName: () => 'at the money', tip }) });
    if (!one && window.S3D) views.push({ key: '3d', label: '3D', tip: 'the grid as a surface — drag to rotate',
      draw: (box, ctx) => CVW.surface(box, G, { yScale: 'sqrt', yTicks: yt, xTicks: xt, tip, camera: ctx.camera,
        height: window.innerWidth < 600 ? 300 : 340 }) });
    ST.m = CVW.mount(host, { id: 'vol-surface', primary: 'smiles', views });
  }
  function ensure() {
    if (typeof CMP === 'undefined' || !CMP.S || !has('cvQ')) return;
    const cmpEl = cvQ('cv-cmp');
    if (!cmpEl) return;
    if (!ST.vol) {
      if (!ST.volP && typeof CV !== 'undefined' && CV.sec === 'charts') load().then(j => { if (j) ensure(); });
      return;
    }
    const key = keyOf(CMP.S, ST.vol.names);
    let card = document.getElementById('vols-card');
    const drop = () => { if (ST.m) { ST.m.destroy(); ST.m = null; } if (card) card.remove(); card = null; };
    if (!key) { drop(); return; }
    if (card && card.previousElementSibling !== cmpEl) drop();
    if (!card) { cmpEl.insertAdjacentHTML('afterend', '<section class="cv-card vols-card" id="vols-card"></section>'); card = document.getElementById('vols-card'); }
    if (card.dataset.sym !== key || !card.querySelector('.vols-views .cvw-view')) paint();
  }
  function hook() {
    for (const n of ['cmpRender', 'cmpRedraw']) {
      const orig = window[n];
      if (typeof orig !== 'function' || orig._vols) continue;
      const w = function () {
        const r = orig.apply(this, arguments);
        try { ensure(); } catch (e) { console.error('vol_surface · card', e); }
        return r;
      };
      w._vols = orig;
      window[n] = w;
    }
  }

  document.addEventListener('click', e => {
    const v = e.target && e.target.closest ? e.target.closest('[data-vols-mode]') : null;
    if (!v || v.disabled || ST.mode === v.dataset.volsMode) return;
    ST.mode = v.dataset.volsMode;
    try { localStorage.setItem(LS_MODE, ST.mode); } catch (err) { /* storage blocked */ }
    paint();
  });

  function boot() {
    hook();
    if (typeof CMP !== 'undefined' && CMP.S && has('cvQ') && cvQ('cv-cmp')) ensure();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot, { once: true });
  else boot();
  window.addEventListener('load', hook, { once: true });   // in case company*.js defined its globals late

  window.VOLS = {
    state: ST,
    use(j) { ST.vol = j; ST.volP = Promise.resolve(j); const c = document.getElementById('vols-card'); if (c) c.dataset.sym = ''; ensure(); },
    view: () => (ST.m ? ST.m.current() : null),
    set: k => ST.m && ST.m.set(k),
  };
})();
