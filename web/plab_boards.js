/* ▦ PRODUCT LAB boards on Competitor Analysis ▸ All companies (2026-11-28). Owner: "instead of having thesis of all
   companies in all tabs, can it be shown on one separate tab only?" + for these boards "do UI upgrades, use infographics,
   cards". The Product tab keeps only the open company (product · Production · Race); its three cross-company pages
   move here as boards registered in window.CV_BOARDS (contract: state/briefs/cv-revamp.md, Addendum 2026-11-28 PM):
     landscape  The map: themes in four status columns (active bottleneck · next · breakthrough · structural race),
                click a theme for its story and every company in it; best-positioned companies as ranked score cards
     coverage   Infographic strip (segments, roles, moat spread) + company cards by segment; ☰ Table = the dense
                filterable matrix as before
     buyers     Flow picture (suppliers → customers, ribbon width = share of the supplier's output) + customer cards
                (who depends on each buyer); ☰ Matrix = the matrix as before
   A company link on any board opens that company on its Product tab. Data: web/data/plab/index.json (+ prod/index.json). */
(function () {
  'use strict';
  const B = { el: null, S: null, grp: 'all', theme: null, cv: lsGet('plab.brd.cov', 'cards'), bv: lsGet('plab.brd.buy', 'flow'), seg: 'all' };
  function lsGet(k, d) { try { return localStorage.getItem(k) || d; } catch (e) { return d; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* private mode */ } }
  const X = s => plabX(s), A = plabArr, O = plabObj, F = plabFin;
  const ROLE = { owner: ['owner', 'var(--bull)'], enabler: ['enabler', 'var(--accent)'], beneficiary: ['beneficiary', 'color-mix(in srgb, var(--muted) 70%, var(--bg))'], challenger: ['challenger', 'var(--amber)'] };
  const STC = { bottleneck_owner: 'var(--bull)', enabler: 'var(--accent)', beneficiary: 'color-mix(in srgb, var(--muted) 70%, var(--bg))', challenger: 'var(--amber)', commodity: 'color-mix(in srgb, var(--muted) 45%, var(--bg))', optionality: 'var(--cvc-orange,#d9701a)' };
  const COLS = [['active', 'Active bottleneck', 'binds supply today'], ['next', 'Next bottleneck', 'tightens in 1–3 years'], ['breakthrough', 'Breakthrough', 'a step change is arriving'], ['structural', 'Structural race', 'a long race, no single choke point']];

  /* ---------- shared bits ---------- */
  function ring(score, max, size) {               // score ring: arc length = score / max
    const r = (size || 38) / 2 - 4, c = 2 * Math.PI * r, f = F(score) ? Math.max(0, Math.min(1, score / (max || 10))) : 0, s = size || 38;
    return `<svg class="pb-ring" width="${s}" height="${s}" viewBox="0 0 ${s} ${s}" aria-hidden="true"><circle cx="${s / 2}" cy="${s / 2}" r="${r}" class="bg"/><circle cx="${s / 2}" cy="${s / 2}" r="${r}" class="fg" stroke-dasharray="${(f * c).toFixed(1)} ${c.toFixed(1)}" transform="rotate(-90 ${s / 2} ${s / 2})"/><text x="${s / 2}" y="${s / 2 + 4}" text-anchor="middle">${F(score) ? (+score).toFixed(score >= 10 ? 0 : 1) : '—'}</text></svg>`;
  }
  const coLink = (s, label, cls) => `<a data-cvgo="${X(s)}" class="${cls || 'pb-co'}" data-tip="${X('Open ' + plabSym(s) + ' — Product')}">${label}</a>`;
  const meSym = () => (B.S && PLAB.idx ? plabKeyFor(B.S) : null);
  function stackBar(parts, total) {             // one 100% bar from [label, n, colour]
    return `<div class="pb-stack">${parts.filter(p => p[1] > 0).map(p => `<i style="flex:${p[1]};background:${p[2]}" data-tip="${X(p[0] + ': ' + p[1] + ' of ' + total)}"></i>`).join('')}</div>
      <div class="pb-sleg">${parts.filter(p => p[1] > 0).map(p => `<span><i style="background:${p[2]}"></i>${X(p[0])} <b>${p[1]}</b></span>`).join('')}</div>`;
  }
  function seg(btns, cur, attr) { return `<div class="cmp-seg pb-seg">${btns.map(([v, l]) => `<button type="button" data-${attr}="${v}" class="${v === cur ? 'on' : ''}">${l}</button>`).join('')}</div>`; }
  function wait(el, fn) {
    el.innerHTML = '<div class="cv-skel">Loading the product profiles…</div>';
    Promise.all([plabLoadIdx(), typeof plabpLoadIdx === 'function' ? plabpLoadIdx() : null]).then(() => { if (B.el === el) plabTry(fn); });
  }

  /* ═══════════ Landscape ═══════════ */
  function landHtml() {
    const D = PLAB.idx; if (!D) return '<p class="cv-note">The product index could not be loaded.</p>';
    const me = meSym(), groups = A(D.groups), all = A(D.themes).filter(t => A(t.cos).length);
    const themes = all.filter(t => B.grp === 'all' || t.group === B.grp);
    if (!B.theme || !all.some(t => t.id === B.theme)) { const mine = me && all.find(t => A(t.cos).some(c => c.s === me)); B.theme = (mine || themes.find(t => t.status === 'active') || themes[0] || {}).id || null; }
    const grpBtns = [['all', 'All']].concat(groups.filter(([g]) => all.some(t => t.group === g)).map(([g, l]) => [g, l]));
    const card = t => {
      const cos = A(t.cos).slice().sort((a, b) => (b.score || 0) - (a.score || 0)), mine = me && cos.some(c => c.s === me);
      return `<button type="button" class="pb-tc${t.id === B.theme ? ' sel' : ''}${mine ? ' me' : ''}" data-pb-theme="${X(t.id)}"><b>${X(t.name)}</b>
        <span class="pb-tcos">${cos.slice(0, 4).map(c => `<i class="pb-dot" style="background:${(ROLE[c.role] || ROLE.beneficiary)[1]}"></i>${X(plabSym(c.s))}`).join(' ')}${cos.length > 4 ? ` <em>+${cos.length - 4}</em>` : ''}</span></button>`;
    };
    const map = `<div class="pb-map">${COLS.map(([st, lab, sub]) => { const ts = themes.filter(t => t.status === st); return `<div class="pb-col st-${st}"><div class="pb-ch"><b>${lab}</b><span>${ts.length}</span><em>${sub}</em></div>${ts.map(card).join('') || '<p class="muted pb-none">none</p>'}</div>`; }).join('')}</div>`;
    const t = all.find(x => x.id === B.theme);
    let det = '';
    if (t) {
      const st = PLAB_STATUS[t.status] || ['', 'chip-grey'], cos = A(t.cos).slice().sort((a, b) => (b.score || 0) - (a.score || 0)), mx = Math.max(9.5, ...cos.map(c => c.score || 0));
      det = `<article class="pb-tdet"><header><h3>${X(t.name)}</h3>${plabChip(st[0], st[1])}</header>
        <div class="pb-tdg"><div><p class="pb-why">${X(t.why || '')}</p>
          <div class="pb-facts">${t.metric ? `<div><span>Decided by</span><b>${X(t.metric)}</b></div>` : ''}${t.ends ? `<div><span>Ends when</span><b>${X(t.ends)}</b></div>` : ''}</div>
          ${A(t.watch).length ? `<div class="pb-watch"><span>Watch</span>${A(t.watch).map(w => `<i>${X(w)}</i>`).join('')}</div>` : ''}
          ${A(t.private).length ? `<div class="pb-watch"><span>Private &amp; new</span>${A(t.private).map(p => `<i>${p.sym ? coLink(p.sym, `<b>${X(p.name)}</b>`) : `<b>${X(p.name)}</b>`} — ${X(p.what || '')}</i>`).join('')}</div>` : ''}</div>
          <div class="pb-who"><div class="lab">Who owns each step</div>${cos.map(c => { const r = D.rows[c.s] || {}, rl = ROLE[c.role] || ROLE.beneficiary; return `<div class="pb-wr${c.s === me ? ' me' : ''}">${coLink(c.s, `<b>${X(plabSym(c.s))}</b> ${X(plabShort(r.name || ''))}`)}<span class="pb-role" style="--c:${rl[1]}">${rl[0]}</span><span class="pb-bar"><i style="width:${((c.score || 0) / mx * 100).toFixed(0)}%"></i></span><b>${F(c.score) ? c.score.toFixed(1) : '—'}</b></div>`; }).join('')}</div></div></article>`;
    }
    const top = A(D.top).map(s => [s, D.rows[s]]).filter(x => x[1]).slice(0, 10);
    const cards = top.map(([s, r], i) => `<article class="pb-rc${s === me ? ' me' : ''}"><span class="pb-rk">${i + 1}</span>${ring(r.score, 9.5, 44)}
      <div class="pb-rb">${coLink(s, `<b>${X(plabSym(s))}</b> <span>${X(plabShort(r.name || ''))}</span>`)}
        <div class="pb-rch">${plabChip((PLAB_STANCE[r.stance] || ['—'])[0], (PLAB_STANCE[r.stance] || ['', 'chip-grey'])[1])}<span class="muted">${X(PLAB_POS[r.pos] || '')}</span></div>
        <div class="pb-rm"><span>moat</span>${plabBar(r.ms, 10, 'acc')}<b>${F(r.ms) ? r.ms : '—'}</b>${r.bt === 'yes' ? '<em class="bt">breakthrough</em>' : r.bt === 'partial' ? '<em>step change</em>' : ''}</div>
        <div class="pb-rt">${A(r.themes).slice(0, 2).map(x => `<i>${X((plabTheme(x.id) || { name: x.id }).name)}</i>`).join('')}</div></div></article>`).join('');
    const nAct = all.filter(t => t.status === 'active').length, nNext = all.filter(t => t.status === 'next').length, nBt = all.filter(t => t.status === 'breakthrough').length;
    return `<section class="cv-card pb-land"><div class="blg-head"><h3>Product landscape <span class="muted">— what binds the industry now, what comes next, who owns each step</span></h3>${seg(grpBtns, B.grp, 'pb-grp')}</div>
      <div class="pb-kpis"><div><b>${all.length}</b><span>themes tracked</span></div><div class="a"><b>${nAct}</b><span>active bottlenecks</span></div><div class="n"><b>${nNext}</b><span>next bottlenecks</span></div><div class="g"><b>${nBt}</b><span>breakthroughs arriving</span></div><div><b>${D.n}</b><span>companies profiled</span></div></div>
      ${map}<div class="pb-leg"><span><i class="pb-dot" style="background:var(--bull)"></i>owner of the step</span><span><i class="pb-dot" style="background:var(--accent)"></i>enabler</span><span><i class="pb-dot" style="background:var(--amber)"></i>challenger</span><span><i class="pb-dot" style="background:color-mix(in srgb, var(--muted) 70%, var(--bg))"></i>beneficiary</span><span class="muted">· click a theme for its story</span></div>
      ${det}</section>
      <section class="cv-card pb-best"><div class="blg-head"><h3>Best positioned today <span class="muted">— composite of role, moat, position, breakthrough and conviction (max 9.5)</span></h3><span class="muted plab-asof">profiles to ${plabDate(D.as_of)}</span></div><div class="pb-rgrid">${cards}</div></section>`;
  }

  /* ═══════════ Coverage ═══════════ */
  function covHtml() {
    const D = PLAB.idx; if (!D) return '<p class="cv-note">The product index could not be loaded.</p>';
    const me = meSym(), rows = Object.entries(D.rows), n = rows.length;
    const bySeg = PLAB_SEGS.map(([id, lab]) => [id, lab, rows.filter(([, r]) => plabSegOf(r) === id)]).filter(x => x[2].length);
    const mxSeg = Math.max(...bySeg.map(x => x[2].length));
    const segBars = `<div class="pb-ig"><div class="lab">Companies by segment</div>${bySeg.map(([id, lab, rs]) => `<button type="button" class="pb-sb${B.seg === id ? ' on' : ''}" data-pb-seg="${id}"><span>${X(lab)}</span><i style="width:${(rs.length / mxSeg * 100).toFixed(0)}%"></i><b>${rs.length}</b></button>`).join('')}</div>`;
    const stN = Object.keys(PLAB_STANCE).map(k => [PLAB_STANCE[k][0], rows.filter(([, r]) => r.stance === k).length, STC[k]]);
    const bins = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]; rows.forEach(([, r]) => { if (F(r.ms)) bins[Math.max(0, Math.min(10, Math.round(r.ms)))]++; });
    const mb = Math.max(...bins), mr = me && D.rows[me];
    const hist = `<div class="pb-hist">${bins.map((v, i) => `<div class="${mr && Math.round(mr.ms) === i ? 'me' : ''}" data-tip="${X(`moat ${i}/10: ${v} companies`)}"><i style="height:${(v / mb * 100).toFixed(0)}%"></i><span>${i}</span></div>`).join('')}</div>`;
    const lossN = rows.filter(([, r]) => r.loss).length, bnN = rows.filter(([, r]) => r.bn === 'yes').length, btN = rows.filter(([, r]) => r.bt === 'yes').length;
    const strip = `<div class="pb-strip">${segBars}<div class="pb-ig"><div class="lab">Role in the chain</div>${stackBar(stN, n)}
        <div class="pb-mini"><div><b>${bnN}</b><span>own a bottleneck</span></div><div><b>${btN}</b><span>with a breakthrough</span></div><div><b>${lossN}</b><span>still loss-making</span></div></div></div>
      <div class="pb-ig"><div class="lab">Moat score spread${mr ? ` · <b>${X(plabSym(me))}</b> ${mr.ms}/10 marked` : ''}</div>${hist}</div></div>`;
    const body = B.cv === 'table' ? plabTry(() => plabCoverageHtml(), '') : `<div class="pb-cgroups">${bySeg.filter(x => B.seg === 'all' || x[0] === B.seg).map(([id, lab, rs]) => `<div class="pb-cg"><h4>${X(lab)} <span>${rs.length}</span></h4><div class="pb-cgrid">${rs.sort((a, b) => (b[1].score || 0) - (a[1].score || 0)).map(([s, r]) => `<article class="pb-cc${s === me ? ' me' : ''}" style="--sc:${STC[r.stance] || 'var(--border)'}">
        <header>${coLink(s, `<b>${X(plabSym(s))}</b>`)}${ring(r.score, 9.5, 34)}</header><div class="pb-cn">${X(plabShort(r.name || ''))}</div>
        <div class="pb-cs">${plabChip((PLAB_STANCE[r.stance] || ['—'])[0], (PLAB_STANCE[r.stance] || ['', 'chip-grey'])[1], (PLAB_STANCE[r.stance] || [])[2] || '')}${r.bn === 'yes' ? '<i class="pb-tag bn" data-tip="owns a bottleneck">⛓</i>' : ''}${r.bt === 'yes' ? '<i class="pb-tag bt" data-tip="breakthrough product">✦</i>' : ''}${r.loss ? '<i class="pb-tag ls" data-tip="operating loss">−</i>' : ''}</div>
        <div class="pb-rm"><span>moat</span>${plabBar(r.ms, 10, 'acc')}<b>${F(r.ms) ? r.ms : '—'}</b></div>
        <p class="pb-one" data-tip="${X(r.one || '')}">${X(String(r.one || '').slice(0, 118))}${String(r.one || '').length > 118 ? '…' : ''}</p></article>`).join('')}</div></div>`).join('')}</div>`;
    return `<section class="cv-card pb-cov"><div class="blg-head"><h3>Product coverage <span class="muted">— ${n} companies with a researched product profile${B.seg !== 'all' && B.cv === 'cards' ? ` · <a href="#" data-pb-seg="all">show all segments</a>` : ''}</span></h3>${seg([['cards', '▦ Cards'], ['table', '☰ Table']], B.cv, 'pb-cv')}</div>${strip}</section>${B.cv === 'table' ? body : `<section class="cv-card pb-covc">${body}</section>`}`;
  }

  /* ═══════════ Buyers ═══════════ */
  function flowSvg(W) {
    const BU = PLABP.idx && PLABP.idx.buyers; if (!BU) return '';
    const cols = A(BU.cols), rows = A(BU.rows).filter(r => Object.keys(O(r.c)).length).slice(0, 14);
    const sup = cols.filter(c => rows.some(r => r.c[c.s]));
    if (!sup.length || !rows.length) return '';
    const unit = 46, gap = 10, L = 112, R = 150, top = 8;                  // a supplier box is as tall as 100% of its output (unit px)
    const sh = s => rows.reduce((a, r) => a + (r.c[s] ? r.c[s].sh : 0), 0);
    const sH = sup.map(c => Math.max(10, Math.min(1, sh(c.s)) * unit));
    const cTot = r => sup.reduce((a, c) => a + (r.c[c.s] ? Math.min(1, r.c[c.s].sh) * unit : 0), 0);
    const cH = rows.map(r => Math.max(8, cTot(r)));
    const Hs = sH.reduce((a, b) => a + b, 0) + gap * (sup.length - 1), Hc = cH.reduce((a, b) => a + b, 0) + 6 * (rows.length - 1), H = Math.max(Hs, Hc) + top * 2;
    const x0 = L, x1 = W - R, col = i => PLABP_PAL[i % PLABP_PAL.length];
    let ys = top + (H - top * 2 - Hs) / 2, g = '', lab = '';
    const sy = [], cy = [], sOff = sup.map(() => 0), cOff = rows.map(() => 0);
    sup.forEach((c, i) => { sy.push(ys); ys += sH[i] + gap; });
    let yc = top + (H - top * 2 - Hc) / 2; rows.forEach((r, j) => { cy.push(yc); yc += cH[j] + 6; });
    sup.forEach((c, i) => {
      rows.forEach((r, j) => {
        const v = r.c[c.s]; if (!v) return;
        const w = Math.max(1.5, Math.min(1, v.sh) * unit), a = sy[i] + sOff[i], b = cy[j] + cOff[j]; sOff[i] += w; cOff[j] += w;
        const mx = (x0 + x1) / 2;
        g += `<path d="M${x0},${a.toFixed(1)} C${mx},${a.toFixed(1)} ${mx},${b.toFixed(1)} ${x1},${b.toFixed(1)} L${x1},${(b + w).toFixed(1)} C${mx},${(b + w).toFixed(1)} ${mx},${(a + w).toFixed(1)} ${x0},${(a + w).toFixed(1)} Z" class="rib${v.b === 'e' ? ' e' : ''}" style="fill:${col(i)}" data-tip="${X(`${r.name} → ${plabSym(c.s)}: ${Math.round(v.sh * 100)}% of ${c.metric || 'output'}${v.p ? ' · ' + v.p : ''} · ${v.b === 'e' ? 'estimate' : 'reported'}`)}"/>`;
      });
      g += `<rect x="${x0 - 8}" y="${sy[i].toFixed(1)}" width="8" height="${sH[i].toFixed(1)}" style="fill:${col(i)}" rx="2"/>`;
      lab += `<text x="${x0 - 12}" y="${(sy[i] + sH[i] / 2 + 4).toFixed(1)}" text-anchor="end" class="sl" data-cvgo="${X(c.s)}">${X(plabSym(c.s))}</text>`;
    });
    rows.forEach((r, j) => { g += `<rect x="${x1}" y="${cy[j].toFixed(1)}" width="6" height="${cH[j].toFixed(1)}" class="cb" rx="2"/>`; lab += `<text x="${x1 + 10}" y="${(cy[j] + cH[j] / 2 + 4).toFixed(1)}" class="cl">${X(r.name)} <tspan class="n">${Object.keys(r.c).length}</tspan></text>`; });
    return `<svg class="pb-flow" viewBox="0 0 ${W} ${H.toFixed(0)}" width="${W}" height="${H.toFixed(0)}" role="img" aria-label="Who buys from whom">${g}${lab}</svg>`;
  }
  function buyHtml() {
    const BU = PLABP.idx && PLABP.idx.buyers;
    if (!BU || !A(BU.rows).length) return '<section class="cv-card"><h3>Who buys from whom</h3><p class="cv-note">No customer splits researched yet.</p></section>';
    const me = meSym(), rows = A(BU.rows), cols = A(BU.cols);
    const cards = rows.slice(0, 12).map(r => {
      const cs = Object.entries(O(r.c)).sort((a, b) => b[1].sh - a[1].sh);
      return `<article class="pb-bc"><header>${r.sym ? plabCo(r.sym, r.name) : `<b>${X(r.name)}</b>`}<span>${cs.length} supplier${cs.length > 1 ? 's' : ''}</span></header>
        ${cs.map(([s, v]) => `<div class="pb-bw${s === me ? ' me' : ''}">${coLink(s, `<b>${X(plabSym(s))}</b>`)}<span class="pb-bar${v.b === 'e' ? ' e' : ''}"><i style="width:${Math.min(100, v.sh * 100 / 0.7).toFixed(0)}%"></i></span><b>${Math.round(v.sh * 100)}%</b>${v.b === 'e' ? '<sup>e</sup>' : ''}</div>`).join('')}</article>`;
    }).join('');
    const conc = cols.map(c => { const sh = rows.map(r => r.c[c.s]).filter(Boolean).sort((a, b) => b.sh - a.sh); return [c, sh[0] ? sh[0].sh : 0, sh.reduce((a, v) => a + v.sh, 0)]; }).filter(x => x[1] > 0).sort((a, b) => b[1] - a[1]);
    const concHtml = `<div class="pb-conc">${conc.map(([c, top1, all]) => `<div class="${c.s === me ? 'me' : ''}" data-tip="${X(`${c.name || c.s}: largest named customer ${Math.round(top1 * 100)}%, all named ${Math.round(Math.min(1, all) * 100)}% of ${c.metric || 'output'}`)}">${coLink(c.s, `<b>${X(plabSym(c.s))}</b>`)}<span class="pb-cbar"><i class="a" style="width:${(Math.min(1, all) * 100).toFixed(0)}%"></i><i class="t" style="width:${(top1 * 100).toFixed(0)}%"></i></span><b>${Math.round(top1 * 100)}%</b></div>`).join('')}</div>`;
    const flow = B.bv === 'matrix' ? plabTry(() => plabpBuyersHtml(B.S).replace(/<div class="cmp-seg pp-seg">[\s\S]*?<\/div><\/div>/, '</div>'), '')
      : `<div class="pb-flowbox" id="pb-flow"></div><p class="cv-note">Left: suppliers we have researched; right: their customers. A ribbon's width is that customer's share of the supplier's output (units or revenue — hover for the metric and period); paler ribbons are third-party estimates.</p>`;
    return `<section class="cv-card pb-buy"><div class="blg-head"><h3>Who buys from whom <span class="muted">— ${rows.length} customers × ${cols.length} researched suppliers</span></h3>${seg([['flow', '⇉ Flow'], ['matrix', '☰ Matrix']], B.bv, 'pb-bv')}</div>
      ${B.bv === 'matrix' ? flow : `<div class="pb-bgrid"><div>${flow}</div><div><div class="lab">How dependent each supplier is <span class="muted">(dark = largest named customer, light = all named)</span></div>${concHtml}</div></div>`}</section>
      ${B.bv === 'matrix' ? '' : `<section class="cv-card pb-bcs"><div class="blg-head"><h3>Customer cards <span class="muted">— each buyer and the suppliers that depend on it</span></h3></div><div class="pb-bcgrid">${cards}</div></section>`}`;
  }
  function drawFlow() { const box = B.el && B.el.querySelector('#pb-flow'); if (box) box.innerHTML = plabTry(() => flowSvg(Math.max(320, box.clientWidth || 640)), ''); }

  /* ---------- paint + events ---------- */
  const PAINT = { landscape: landHtml, coverage: covHtml, buyers: buyHtml };
  function paint(id) {
    if (!B.el) return;
    B.id = id; PLAB.sym = meSym();
    const st = typeof CV === 'object' && CV && CV.el ? CV.el.scrollTop : 0;
    B.el.innerHTML = plabTry(() => PAINT[id](), '<p class="cv-note">This board could not be drawn.</p>');
    if (id === 'coverage' && B.cv === 'table') { plabBind(B.el); plabCovPlace(B.el.querySelector('.plab-cov')); }
    if (id === 'buyers') requestAnimationFrame(drawFlow);
    if (typeof CV === 'object' && CV && CV.el) CV.el.scrollTop = st;
  }
  function bind(el) {
    if (el.dataset.pbBound) return;
    el.dataset.pbBound = '1';
    el.addEventListener('click', e => {
      const t = e.target.closest ? e.target.closest('[data-cvgo], [data-pb-theme], [data-pb-grp], [data-pb-cv], [data-pb-bv], [data-pb-seg], [data-plab-pg]') : null;
      if (!t || !el.contains(t)) return;
      if (t.dataset.cvgo) {                          // a company on a board opens on its Product tab
        e.preventDefault(); e.stopPropagation();
        const s = t.dataset.cvgo;
        if (typeof CV === 'object' && CV) { PLAB.pg = 'co'; if (CV.S && CV.S.symbol === s) { cvSetSec('product'); return; } CV.sec = 'product'; }
        if (typeof cvGo === 'function') cvGo(s);
        return;
      }
      if (t.dataset.plabPg) return;                  // Coverage table's own controls (handled by plabBind)
      e.preventDefault(); e.stopPropagation();
      if (t.dataset.pbTheme) B.theme = t.dataset.pbTheme;
      if (t.dataset.pbGrp) { B.grp = t.dataset.pbGrp; B.theme = null; }
      if (t.dataset.pbCv) { B.cv = t.dataset.pbCv; lsSet('plab.brd.cov', B.cv); }
      if (t.dataset.pbBv) { B.bv = t.dataset.pbBv; lsSet('plab.brd.buy', B.bv); }
      if (t.dataset.pbSeg) { B.seg = B.seg === t.dataset.pbSeg ? 'all' : t.dataset.pbSeg; if (B.cv !== 'cards') { B.cv = 'cards'; lsSet('plab.brd.cov', 'cards'); } }
      paint(B.id);
    }, true);
  }
  function reg(id, label, order, count) {
    window.CV_BOARDS = window.CV_BOARDS || [];
    if (window.CV_BOARDS.some(b => b.id === id)) return;
    window.CV_BOARDS.push({ id, label, order, count,
      render(el, S) { B.el = el; B.S = S || null; bind(el); wait(el, () => paint(id)); },
      redraw() { if (B.id === 'buyers') drawFlow(); if (B.id === 'coverage' && B.cv === 'table' && B.el) plabCovPlace(B.el.querySelector('.plab-cov')); } });
  }
  reg('landscape', 'Product landscape', 70, () => (PLAB.idx ? String(A(PLAB.idx.themes).filter(t => A(t.cos).length).length) : ''));
  reg('coverage', 'Product coverage', 72, () => (PLAB.idx ? String(PLAB.idx.n) : ''));
  reg('buyers', 'Who buys from whom', 74, () => (typeof PLABP !== 'undefined' && PLABP.idx && PLABP.idx.buyers ? String(A(PLABP.idx.buyers.rows).length) : ''));
  plabLoadIdx(); if (typeof plabpLoadIdx === 'function') plabpLoadIdx();   // counts on the chips without a click
  if (typeof window !== 'undefined') window.addEventListener('resize', () => { if (B.id === 'buyers' && B.el && B.el.isConnected) drawFlow(); });
})();
