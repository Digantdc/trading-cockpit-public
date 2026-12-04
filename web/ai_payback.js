/* ai_payback.js — Competitor Analysis ▸ All companies ▸ "AI payback" (2026-12-04, owner: "find the best place to include this
   research on markets.digantdc.com"). Does AI revenue pay for the AI build-out? Three views:
   · Revenue vs capex — paid AI revenue from end customers in Jul–Sep 2026, each dollar counted once, against that quarter's AI capex.
   · Break-even model — from which quarter paid AI revenue covers the fleet's yearly cost (a level charge for depreciation and return
     on every quarter's capex since 2024, plus power and operations) if it grows 1.5×, 2× or 3× a year. Every input is a one-click
     chip; a grid shows the answer by GPU life, 2027 capex or return.
   · Quick math check — a common back-of-envelope against the filings.
   Placement: a board in window.CV_BOARDS (contract: state/briefs/cv-revamp.md), order 61, between AI compute economics (60) and
   AI takeoff (62). Link: #company=MSFT&sec=market&board=payback. Brief and refresh recipe: state/briefs/ai-payback.md.
   The data block is strict JSON; tests/test_ai_payback.py ties every total to its parts and runs the model block in node against
   a Python copy. Tags: R filing or company release · P press, from company documents · E our estimate · S soft estimate (nothing
   disclosed). Rules: no broker names, no fair values, no holdings. Every colour is a site token (ai_payback.css). */
(function () {
  'use strict';
  const D = /*data*/{
    "as_of": "2026-12-04",
    "q": "Jul–Sep 2026",
    "demand": [{"id": "cloud", "label": "Cloud AI, other buyers", "v": 17.04, "lo": 8.04, "hi": 27.04, "tag": "E", "paid": true, "src": [3, 5, 15]}, {"id": "ant", "label": "Anthropic", "v": 16.96, "tag": "R", "paid": true, "src": [1], "sym": "ANT"}, {"id": "oai", "label": "OpenAI", "v": 10.0, "tag": "P", "paid": true, "src": [12]}, {"id": "apps", "label": "Copilot and Gemini apps", "v": 5.0, "lo": 3.0, "hi": 7.0, "tag": "E", "paid": true, "src": [3, 5]}, {"id": "xai", "label": "SpaceX AI: Grok, Cursor, API", "v": 1.98, "lo": 1.5, "hi": 2.5, "tag": "E", "paid": true, "src": [9], "sym": "SPCX"}, {"id": "meta", "label": "Meta’s AI ad gains", "v": 10.0, "lo": 6.0, "hi": 13.0, "tag": "S", "paid": false, "src": [6, 7], "sym": "META"}],
    "clouds": [{"label": "AWS", "rev": 45.98, "ai": 10.0, "lo": 8.5, "hi": 12.0, "src": [2, 15], "sym": "AMZN"}, {"label": "Azure", "rev": 33.17, "ai": 12.0, "lo": 10.0, "hi": 14.0, "src": [3, 4, 15], "sym": "MSFT"}, {"label": "Google Cloud", "rev": 30.71, "ai": 13.0, "lo": 11.0, "hi": 15.0, "src": [5], "sym": "GOOGL"}, {"label": "Oracle cloud", "rev": 7.39, "ai": 4.5, "lo": 4.0, "hi": 5.5, "src": [8], "sym": "ORCL"}],
    "lab_rent": {"v": 15.0, "lo": 12.0, "hi": 18.0, "src": [1, 12]},
    "csp_share": 0.44,
    "xai_seg": {"si": 7.022, "anthropic": 5.04, "src": [9]},
    "capex": [{"label": "Amazon", "v": 77.26, "sym": "AMZN", "src": [2], "b5": true}, {"label": "Alphabet", "v": 51.4, "sym": "GOOGL", "src": [5], "b5": true}, {"label": "Microsoft", "v": 45.2, "sym": "MSFT", "src": [3], "b5": true}, {"label": "Meta", "v": 34.9, "sym": "META", "src": [6, 7], "b5": true}, {"label": "Oracle (Jun–Aug)", "v": 28.5, "sym": "ORCL", "src": [8], "b5": true}, {"label": "SpaceX AI", "v": 16.44, "sym": "SPCX", "src": [9], "b5": false}, {"label": "CoreWeave", "v": 14.5, "sym": "CRWV", "src": [10], "b5": false}, {"label": "Nebius", "v": 7.3, "sym": "NBIS", "src": [11], "b5": false}],
    "fleet": {"t0": 10, "end": 2036, "y24": 279.9, "y25": 481.6, "w0": [0.22, 0.24, 0.26, 0.28], "w": [0.235, 0.245, 0.255, 0.265], "q26": {"Amazon": [46.0, 52.41, 77.26, 44.33], "Alphabet": [37.5, 43.05, 51.4, 68.05], "Microsoft": [31.9, 41.0, 45.2, 52.0], "Meta": [19.9, 31.0, 34.9, 54.2], "Oracle": [15.0, 20.0, 28.5, 21.0], "SpaceX AI": [7.72, 15.83, 16.44, 31.0], "CoreWeave": [7.0, 9.15, 14.5, 7.35], "Nebius": [3.5, 4.63, 7.3, 11.6]}, "hist": [61.58, 67.18, 72.77, 78.37, 105.95, 115.58, 125.22, 134.85, 168.52, 217.07, 275.5, 289.53], "y26": 950.62, "metaG": 1.25},
    "check": [{"q": "Anthropic revenue ≈ $17B a quarter", "a": "$16.96B in Jul–Sep", "s": "ok", "src": [1]}, {"q": "48% of it comes through cloud partners", "a": "44% through the AWS, Google and Azure marketplaces (Jan–Sep; 47% in 2025). Booked gross, so those dollars also sit in cloud revenue", "s": "close", "src": [1]}, {"q": "Three clouds ≈ $120B a quarter", "a": "$109.9B: AWS 46.0, Azure 33.2, Google 30.7 ($117.2B with Oracle)", "s": "ok", "src": [2, 3, 5, 8]}, {"q": "30% of cloud revenue is AI", "a": "≈34% (~$40B), but ~$15B of it is AI labs renting compute, paid out of lab revenue that is counted separately", "s": "dbl", "src": [5, 15]}, {"q": "OpenAI ≈ $6B a quarter", "a": "≈ $10B in Jul–Sep ($6.7B in Apr–Jun)", "s": "bad", "src": [12]}, {"q": "Half of OpenAI’s revenue comes through partners", "a": "No: OpenAI reports net of partners, and about half is its enterprise share. Count all of it", "s": "bad", "src": [14]}, {"q": "Meta revenue ≈ $75B a quarter", "a": "$64.6B in Jul–Sep; $73–76B is the Oct–Dec guide", "s": "bad", "src": [6]}, {"q": "20% of Meta’s revenue is AI", "a": "Not disclosed. We use ~$10B (range $6–13B) and keep it out of paid revenue", "s": "soft", "src": [6, 7]}, {"q": "Total ≈ $80B a quarter", "a": "Its own lines (cloud AI 36 + Anthropic 8.8 + Meta 15 + OpenAI 3) add to $62.8B. Counted once: $51B paid, $61B with Meta", "s": "bad", "src": []}, {"q": "Capex ≈ $600B a quarter", "a": "$276B in Jul–Sep ($237B for the five largest). $600B is more than two quarters; 2026 is near $1T", "s": "bad", "src": [2, 3, 5, 6, 8, 9, 10, 11]}],
    "sources": [{"id": 1, "t": "Anthropic, PBC final prospectus (Form 424B4)", "u": "https://www.sec.gov/Archives/edgar/data/2130357/000162828026074944/anthropicpbc-424b4.htm", "d": "2026-11-19"}, {"id": 2, "t": "Amazon.com announces third quarter 2026 results", "u": "https://ir.aboutamazon.com/news-release/news-release-details/2026/Amazon-com-Announces-Third-Quarter-Results/", "d": "2026-10-29"}, {"id": 3, "t": "Microsoft FY27 first quarter earnings release", "u": "https://www.microsoft.com/en-us/investor/earnings/fy-2027-q1/press-release-webcast", "d": "2026-10-28"}, {"id": 4, "t": "Microsoft revenue jumps as Azure and AI demand fuel growth (Redmond)", "u": "https://redmondmag.com/articles/2026/10/30/microsoft-revenue-jumps-as-azure-and-ai-demand--fuel-growth.aspx", "d": "2026-10-30"}, {"id": 5, "t": "Alphabet Q3 2026 earnings call transcript", "u": "https://s206.q4cdn.com/479360582/files/doc_events/2026/Oct/28/2026_Q3_Earnings_Transcript.pdf", "d": "2026-10-28"}, {"id": 6, "t": "Meta reports third quarter 2026 results", "u": "https://investor.atmeta.com/investor-news/press-release-details/2026/Meta-Reports-Third-Quarter-2026-Results/default.aspx", "d": "2026-10-21"}, {"id": 7, "t": "Meta Q3 2026 earnings call transcript", "u": "https://s21.q4cdn.com/399680738/files/content_files/META-Q3-2026-Earnings-Call-Transcript.pdf", "d": "2026-10-21"}, {"id": 8, "t": "Oracle announces fiscal 2027 first quarter results", "u": "https://www.oracle.com/news/announcement/q1fy27-earnings-release-2026-09-10/", "d": "2026-09-10"}, {"id": 9, "t": "SpaceX Form 10-Q, quarter ended 30 September 2026", "u": "https://www.sec.gov/Archives/edgar/data/1181412/000162828026066880/spcx-20260930.htm", "d": "2026-11"}, {"id": 10, "t": "CoreWeave Form 10-Q, third quarter 2026", "u": "https://s205.q4cdn.com/133937190/files/doc_financials/2026/q3/CoreWeave-Inc-10-Q-Q3-2026.pdf", "d": "2026-11"}, {"id": 11, "t": "Nebius third quarter 2026 results (Form 6-K exhibit)", "u": "https://www.sec.gov/Archives/edgar/data/0001513845/000110465926126008/tm2629571d1_ex99-1.htm", "d": "2026-11"}, {"id": 12, "t": "OpenAI revenue hits $10 billion in Q3 (Forbes)", "u": "https://www.forbes.com/sites/jonmarkman/2026/11/11/openai-revenue-hits-10-billion-in-q3-as-loss-per-dollar-falls-to-109/", "d": "2026-11-11"}, {"id": 13, "t": "OpenAI forecasts cash burn near $280 billion by 2030 (Reuters, FT report)", "u": "https://www.thestar.com.my/tech/tech-news/2026/09/19/openai-forecasts-cash-burn-near-280-billion-by-2030-ft-reports", "d": "2026-09-19"}, {"id": 14, "t": "OpenAI CFO tells investors enterprise is now bigger than consumer (CNBC)", "u": "https://www.cnbc.com/2026/08/14/openai-cfo-friar-tells-investors-that-enterprise-bigger-than-consumer.html", "d": "2026-08-14"}, {"id": 15, "t": "Moody's: hyperscaler capex forecasts marked up, to close in on $1trn by 2027 (DCD)", "u": "https://www.datacenterdynamics.com/en/news/moodys-hyperscaler-capex-forecasts-marked-up-by-85bn-to-close-in-on-1trn-by-2027/", "d": "2026-05-14"}],
    "amzn_net": 75.88
  }/*end*/;
  /*model*/
  const F = D.fleet, T0 = F.t0, END = F.end;
  function capexPath(g27, g28) {                                     // quarterly capex, 2024 Q1 on: history, then the 2027+ scenario
    const s = F.hist.slice();
    let y = F.y26 * (1 + g27);
    F.w.forEach(w => s.push(y * w));
    for (let yr = 2028; yr <= END; yr++) { y *= 1 + g28; F.w.forEach(w => s.push(y * w)); }
    return s;
  }
  const crf = (r, L) => r / (1 - Math.pow(1 + r, -L));             // level yearly charge that repays $1 over L years at return r
  function costs(P) {                                                // the fleet's cost in each quarter, and its four parts
    const C = capexPath(P.g27, P.g28), kc = crf(P.r, P.lc) / 4, kb = crf(P.r, P.lb) / 4, out = [], parts = [];
    for (let t = 0; t < C.length; t++) {
      let ch = 0, bl = 0, op = 0, bu = 0;
      for (let v = 0; v <= t; v++) {
        const c = C[v] * P.ai, age = t - v;
        if (age < P.lag) { bu += c * P.r / 4; continue; }            // not live yet: the money still earns its return
        const k = age - P.lag;
        if (k < 4 * P.lc) { ch += c * P.s * kc; op += c * P.p / 4; }
        if (k < 4 * P.lb) bl += c * (1 - P.s) * kb;
      }
      out.push(ch + bl + op + bu);
      parts.push([ch, bl, op, bu]);
    }
    return { out, parts };
  }
  function rev(P, m, t) {                                            // revenue in quarter t when it grows m-fold a year from Q3'26
    return P.f * (P.r0 * Math.pow(m, (t - T0) / 4) + (P.meta ? P.m0 * Math.pow(F.metaG, (t - T0) / 4) : 0));
  }
  function sustained(P, m, cost) {                                   // first quarter from which revenue stays at or above cost
    for (let t = cost.length - 1; t >= T0; t--) if (rev(P, m, t) < cost[t]) return t === cost.length - 1 ? null : t + 1;
    return T0;
  }
  function trough(P, m, cost, upto) {
    let lo = Infinity, at = T0;
    for (let t = T0; t <= upto; t++) { const c = rev(P, m, t) / cost[t]; if (c < lo) { lo = c; at = t; } }
    return [lo, at];
  }
  function need(P, cost, T) {                                        // lowest yearly growth that is covered from quarter T on
    const ok = m => { const s = sustained(P, m, cost); return s !== null && s <= T; };
    if (ok(1)) return 1;
    let lo = 1, hi = 8;
    if (!ok(hi)) return null;
    for (let i = 0; i < 50; i++) { const m = (lo + hi) / 2; if (ok(m)) hi = m; else lo = m; }
    return hi;
  }
  const lab = t => 'Q' + (t % 4 + 1) + "'" + (24 + Math.floor(t / 4));
  /*endmodel*/

  const sum = a => a.reduce((x, y) => x + y, 0);
  const PAIDL = D.demand.filter(d => d.paid), META = D.demand.find(d => d.id === 'meta'), ANT = D.demand.find(d => d.id === 'ant');
  const PAID = { lo: sum(PAIDL.map(d => d.lo != null ? d.lo : d.v)), mid: sum(PAIDL.map(d => d.v)), hi: sum(PAIDL.map(d => d.hi != null ? d.hi : d.v)) };
  const CAP_ALL = sum(D.capex.map(c => c.v)), CAP_B5 = sum(D.capex.filter(c => c.b5).map(c => c.v));
  const CLOUD_REV = sum(D.clouds.map(c => c.rev)), CLOUD_AI = sum(D.clouds.map(c => c.ai));
  const RESALE = D.csp_share * ANT.v, LAB = D.lab_rent.v, OTHER = CLOUD_AI - LAB - RESALE;
  const GROW = [1.5, 2, 3], T1 = 35;                                 // chart runs Q3'26 to Q4'32
  const ANCH_SRC = { 1.5: [2, 3], 2: [13], 3: [] };
  const ANCH = { 1.5: 'about today’s cloud growth (Azure +48%, AWS +39%)', 2: 'about OpenAI’s own plan: 1.8× a year to 2030', 3: 'about the past year’s pace (our estimate)' };
  const TAGS = { R: 'filing or company release', P: 'press, from company documents', E: 'our estimate', S: 'soft estimate: nothing disclosed' };
  const STAT = { ok: 'right', close: 'close', dbl: 'double count', bad: 'wrong', soft: 'assumption' };
  const DEF = { lc: 6, lb: 20, s: 0.65, r: 0.10, p: 0.035, lag: 2, ai: 1, g27: 0.37, g28: 0.15, rv: 'mid', meta: false, f: 1 };
  const PRE = [['books', 'Company books', { lc: 6, lb: 20, r: 0.10, p: 0.035, lag: 2 }], ['bear', 'Economic life (bear)', { lc: 3, lb: 15, r: 0.12, p: 0.05, lag: 0 }],
    ['bull', 'Long life (bull)', { lc: 7, lb: 30, r: 0.08, p: 0.02, lag: 2 }]];
  const OPTS = [                                                     // [key, label, [[value, chip]], shown before "More assumptions"]
    ['lc', 'GPU and server life', [[3, '3 yrs'], [4, '4'], [5, '5'], [6, '6 (books)'], [7, '7']], 1],
    ['g27', '2027 capex vs 2026', [[0, 'Flat'], [0.2, '+20%'], [0.37, '+37%'], [0.5, '+50%'], [0.58, '+58%']], 1],
    ['rv', 'Paid AI revenue, Jul–Sep 2026', [['lo', '$' + Math.round(PAID.lo) + 'B low'], ['mid', '$' + Math.round(PAID.mid) + 'B mid'], ['hi', '$' + Math.round(PAID.hi) + 'B high']], 1],
    ['meta', 'Count Meta’s AI ad gains', [[false, 'No'], [true, 'Yes, +$' + Math.round(META.v) + 'B']], 1],
    ['lb', 'Buildings and power gear', [[15, '15 yrs'], [20, '20'], [30, '30']], 0],
    ['s', 'Chips’ share of capex', [[0.55, '55%'], [0.65, '65%'], [0.75, '75%']], 0],
    ['r', 'Return on capital', [[0.08, '8%'], [0.10, '10%'], [0.12, '12%']], 0],
    ['p', 'Power and operations, a year', [[0.02, '2%'], [0.035, '3.5%'], [0.05, '5%']], 0],
    ['lag', 'Quarters before capex goes live', [[0, '0'], [1, '1'], [2, '2'], [4, '4']], 0],
    ['ai', 'AI share of capex', [[0.8, '80%'], [0.9, '90%'], [1, '100%']], 0],
    ['g28', 'Capex growth a year from 2028', [[-0.2, '−20%'], [0, '0%'], [0.15, '+15%'], [0.3, '+30%']], 0],
    ['f', 'Share of revenue that pays the fleet', [[1, '100%'], [0.8, '80%'], [0.6, '60%']], 0]];
  const ROWS = { lc: [3, 4, 5, 6, 7], g27: [0, 0.2, 0.37, 0.5, 0.58], r: [0.08, 0.10, 0.12] };

  let root = null, S = null, lastW = 0, uid = 0;
  const st = { v: 'rev', c: 'usd', g: 'lc', more: false, P: Object.assign({}, DEF) };
  try {                                                              // restore last visit, keeping only values a chip offers
    const o = JSON.parse(localStorage.getItem('pbk.st') || 'null');
    if (o && typeof o === 'object') {
      if (['rev', 'model', 'check'].includes(o.v)) st.v = o.v;
      if (['usd', 'cov'].includes(o.c)) st.c = o.c;
      if (ROWS[o.g]) st.g = o.g;
      st.more = !!o.more;
      if (o.P && typeof o.P === 'object') OPTS.forEach(([k, , vals]) => { if (vals.some(x => x[0] === o.P[k])) st.P[k] = o.P[k]; });
    }
  } catch (e) { /* private mode or bad JSON: defaults */ }
  const save = () => { try { localStorage.setItem('pbk.st', JSON.stringify(st)); } catch (e) { /* ignore */ } };

  const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const f1 = v => (Math.round(v * 10) / 10).toFixed(1).replace(/\.0$/, '');
  const usd = v => '$' + (v >= 100 ? String(Math.round(v)) : f1(v)) + 'B';
  const pct = v => Math.round(v * 100) + '%';
  const q = s => root && root.querySelector(s);
  const mine = () => (S && (S.symbol || S.sym)) || '';
  const tag = t => `<span class="pbk-tag" title="${esc(TAGS[t])}">${t}</span>`;
  const refs = ids => ids && ids.length ? `<span class="pbk-ref">[${ids.join(', ')}]</span>` : '';
  const when = sx => sx === null ? 'after 2036' : sx === T0 ? 'now' : lab(sx);
  const mp = () => Object.assign({}, st.P, { r0: PAID[st.P.rv], m0: META.v });
  const isPre = id => { const p = PRE.find(x => x[0] === id)[2]; return Object.keys(p).every(k => st.P[k] === p[k]); };
  const kpi = (label, v, sub) => `<div class="pbk-k"><div class="pbk-kl">${label}</div><div class="pbk-kv">${v}</div><div class="pbk-ks">${sub}</div></div>`;
  const chip = (attr, val, text, on) => `<button type="button" class="cv-chip cv-chip-sm${on ? ' on' : ''}" aria-pressed="${on}" ${attr}="${esc(val)}">${text}</button>`;
  const coBtn = (sym, text) => sym ? `<button type="button" class="pbk-co${sym === mine() ? ' me' : ''}" data-cvgo="${esc(sym)}">${esc(text)}</button>` : esc(text);
  const hatch = id => `<pattern id="${id}" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" class="pbk-hl"/></pattern>`;
  function rows(list, max) {                                         // label · bar with its value · tag
    return '<div class="pbk-rows">' + list.map(r => `<div class="pbk-r${r.me ? ' me' : ''}"><span class="pbk-rl">${r.label}</span>`
      + `<span class="pbk-rb"><i class="${r.cls}${r.h ? ' h' : ''}" style="width:${Math.max(0.6, 100 * r.v / max).toFixed(1)}%"></i></span>`
      + `<span class="pbk-rv">${usd(r.v)}${r.tag ? tag(r.tag) : ''}</span></div>`).join('') + '</div>';
  }

  /* ---------- view 1: revenue vs capex ---------- */
  function scaleSvg() {
    const W = Math.max(300, Math.min(1120, root.clientWidth || 720)), k = (W - 4) / CAP_ALL, id = 'pbk' + (++uid), wp = PAID.mid * k, wm = META.v * k;
    let s = `<svg viewBox="0 0 ${W} 100" width="100%" role="img" aria-label="Paid AI revenue of ${usd(PAID.mid)} against AI capex of ${usd(CAP_ALL)} in Jul–Sep 2026, on one scale"><defs>${hatch(id)}</defs>`
      + `<text class="pbk-tx" x="0" y="13">Paid AI revenue ${usd(PAID.mid)}</text>`
      + `<rect class="pbk-a" x="0" y="19" width="${wp.toFixed(1)}" height="22" rx="3"/><rect class="pbk-g" x="${(wp + 2).toFixed(1)}" y="19" width="${wm.toFixed(1)}" height="22" rx="3"/>`
      + `<rect fill="url(#${id})" x="${(wp + 2).toFixed(1)}" y="19" width="${wm.toFixed(1)}" height="22" rx="3"/>`;
    const note = `+ Meta’s AI ad gains ${usd(META.v)} (soft, not paid)`;
    if (W - wp - wm - 12 > note.length * 6.2) s += `<text x="${(wp + wm + 10).toFixed(1)}" y="34">${note}</text>`;
    s += `<text class="pbk-tx" x="0" y="64">AI capex ${usd(CAP_ALL)}</text>`;
    let x = 0;
    D.capex.forEach(c => {
      const w = c.v * k, t = c.label.replace(/ \(.*\)$/, '') + ' ' + Math.round(c.v);
      s += `<rect class="${c.b5 ? 'pbk-o' : 'pbk-ol'}${c.sym === mine() ? ' me' : ''}" x="${x.toFixed(1)}" y="70" width="${Math.max(1, w - 2).toFixed(1)}" height="26" rx="3"><title>${esc(c.label)}: ${usd(c.v)}</title></rect>`;
      if (w > t.length * 6.3 + 10) s += `<text class="pbk-in" x="${(x + w / 2 - 1).toFixed(1)}" y="87" text-anchor="middle">${esc(t)}</text>`;
      x += w;
    });
    return s + '</svg>';
  }
  function viewRev() {
    const me = mine(), all = PAID.mid + META.v;
    const vd = `Capex ran at ${(CAP_ALL / PAID.mid).toFixed(1)}× paid AI revenue in ${D.q}: ${usd(PAID.mid)} paid by end customers against ${usd(CAP_ALL)} spent on AI data centres.`;
    let h = `<p class="pbk-vd">${vd}</p><div class="pbk-kp">`
      + kpi('Paid AI revenue', usd(PAID.mid), `${usd(all)} with Meta’s AI ad gains`)
      + kpi('AI capex, same quarter', usd(CAP_ALL), `${usd(CAP_B5)} from the five largest`)
      + kpi('Revenue per $1 of capex', '$' + (PAID.mid / CAP_ALL).toFixed(2) + '–' + (all / CAP_ALL).toFixed(2), 'paid · with Meta’s ad gains')
      + kpi('Cloud AI paid by AI labs', pct(LAB / CLOUD_AI), `${usd(LAB)} of ~${usd(CLOUD_AI)}, already in lab revenue`) + '</div>';
    const neo = D.capex.filter(c => !c.b5).map(c => c.label + ' ' + f1(c.v)).join(' · ');
    h += `<div class="pbk-card"><div class="pbk-ct">Same quarter, same scale</div>${scaleSvg()}<div class="pbk-mu">Lighter orange: ${esc(neo)}. Oracle’s quarter is Jun–Aug.</div></div>`;
    const dem = D.demand.map(d => ({ label: coBtn(d.sym, d.label) + refs(d.src), v: d.v, tag: d.tag, cls: d.paid ? 'a' : 'g', h: d.tag === 'E' || d.tag === 'S', me: d.sym && d.sym === me }))
      .sort((a, b) => (b.cls === 'a') - (a.cls === 'a') || b.v - a.v);
    const cmax = Math.max.apply(null, D.clouds.map(c => c.rev));
    const cl = '<div class="pbk-rows">' + D.clouds.map(c => `<div class="pbk-r${c.sym === me ? ' me' : ''}"><span class="pbk-rl">${coBtn(c.sym, c.label)}${refs(c.src)}</span>`
      + `<span class="pbk-rb"><i class="t" style="width:${(100 * c.rev / cmax).toFixed(1)}%"><i class="a h" style="width:${(100 * c.ai / c.rev).toFixed(1)}%"></i></i></span>`
      + `<span class="pbk-rv">~${f1(c.ai)} of ${f1(c.rev)}${tag('E')}</span></div>`).join('') + '</div>';
    const seg = [[LAB, 'g h', 'AI labs renting compute'], [RESALE, 'g h', 'Claude sold through clouds'], [OTHER, 'a', 'Everyone else']];
    const stack = `<div class="pbk-stack">${seg.map(z => `<i class="${z[1]}" style="width:${(100 * z[0] / CLOUD_AI).toFixed(1)}%" title="${esc(z[2])}: ${usd(z[0])}"></i>`).join('')}</div>`
      + `<div class="pbk-lg">${seg.map(z => `<span><i class="pbk-sw ${z[1]}"></i>${z[2]} ${usd(z[0])}</span>`).join('')}</div>`;
    const cap = rows(D.capex.map(c => ({ label: coBtn(c.sym, c.label) + refs(c.src), v: c.v, tag: 'R', cls: c.b5 ? 'o' : 'ol', me: c.sym === me })), Math.max.apply(null, D.capex.map(c => c.v)));
    h += `<div class="pbk-g2"><div class="pbk-card"><div class="pbk-ct">Where the revenue comes from</div>${rows(dem, Math.max.apply(null, D.demand.map(d => d.v)))}`
      + `<div class="pbk-lg"><span><i class="pbk-sw a"></i>paid, counted once</span><span><i class="pbk-sw a h"></i>estimate</span><span><i class="pbk-sw g h"></i>soft, not paid</span></div></div>`
      + `<div class="pbk-card"><div class="pbk-ct">How much of each cloud is AI</div>${cl}<div class="pbk-ct pbk-ct2">Who pays for that ~${usd(CLOUD_AI)}</div>${stack}`
      + `<div class="pbk-mu">Grey is already counted in lab revenue, so it is left out of paid revenue.</div></div>`
      + `<div class="pbk-card"><div class="pbk-ct">Who spends the capex</div>${cap}</div></div>`;
    h += `<details class="cv-more"><summary>How it is counted</summary><ul>`
      + `<li>Paid AI revenue counts each dollar once, where an end customer pays: Anthropic (it books sales through the AWS, Google and Azure marketplaces gross: ${pct(D.csp_share)} of Jan–Sep revenue) [1], OpenAI (net of partners) [12, 14], SpaceX AI’s own sales [9], AI the clouds sell to everyone else, and the Copilot and Gemini apps.</li>`
      + `<li>No cloud reports its AI revenue, so those bars are estimates. Anchors: Microsoft’s AI run-rate of $37B and AWS’s of more than $15B in Jan–Mar 2026 [15], Google’s “tens of billions of dollars” of AI revenue so far this year [5], and each cloud’s growth above its pre-AI trend.</li>`
      + `<li>Left out to avoid double counting: AI labs renting compute (${usd(LAB)}, paid from lab revenue and investors’ money) and Claude sold through the clouds (${usd(RESALE)}, already in Anthropic’s revenue).</li>`
      + `<li>SpaceX AI: its compute and AI segment (${usd(D.xai_seg.si)}) less about ${usd(D.xai_seg.anthropic)} of compute rented to one customer, very likely Anthropic [9].</li>`
      + `<li>Meta reports no AI revenue. Its AI ad gains (~${usd(META.v)}, range $${Math.round(META.lo)}–${Math.round(META.hi)}B) are shown but not counted as paid [6, 7].</li>`
      + `<li>Capex is gross purchases of property and equipment, with finance leases where reported (Microsoft, Meta); Amazon’s ${usd(D.capex[0].v)} is ${usd(D.amzn_net)} net of sale proceeds and incentives [2]. Oracle’s quarter runs Jun–Aug.</li></ul></details>`;
    return h;
  }

  /* ---------- view 2: break-even model ---------- */
  function niceStep(span) { const raw = span / 4, p = Math.pow(10, Math.floor(Math.log10(raw))), f = raw / p; return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p; }
  function chartSvg(M, out) {
    const W = Math.max(300, Math.min(1120, root.clientWidth || 720)), H = 260, L = 46, R = 40, T = 18, B = 26, n = T1 - T0 + 1, id = 'pbk' + (++uid), cov = st.c === 'cov';
    const X = i => L + (W - L - R) * i / (n - 1), cost = [], ser = GROW.map(() => []);
    for (let t = T0; t <= T1; t++) { cost.push(out[t]); GROW.forEach((m, j) => ser[j].push(cov ? 100 * rev(M, m, t) / out[t] : rev(M, m, t))); }
    let lo = 0, hi;
    if (cov) { const mn = Math.min(100, Math.min.apply(null, ser.map(a => Math.min.apply(null, a)))); lo = Math.max(0, Math.floor((mn - 12) / 10) * 10); hi = 180; }
    else { const top = Math.max.apply(null, cost) * 1.15, s0 = niceStep(top); hi = Math.ceil(top / s0) * s0; }
    const step = niceStep(hi - lo), Y = v => T + (H - T - B) * (1 - (v - lo) / (hi - lo)), cl = v => Math.min(Math.max(v, lo - 60), hi + 600);
    const path = a => a.map((v, i) => (i ? 'L' : 'M') + X(i).toFixed(1) + ' ' + Y(cl(v)).toFixed(1)).join('');
    let s = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="${cov ? 'Paid AI revenue as a share of the fleet’s yearly cost' : 'Quarterly fleet cost against paid AI revenue'} at 1.5×, 2× and 3× a year, Q3 2026 to Q4 2032">`
      + `<defs><clipPath id="${id}"><rect x="${L}" y="${T - 4}" width="${W - L - R}" height="${H - T - B + 8}"/></clipPath></defs>`;
    for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) s += `<line class="pbk-gl" x1="${L}" x2="${W - R}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}"/><text x="${L - 6}" y="${(Y(v) + 4).toFixed(1)}" text-anchor="end">${cov ? Math.round(v) + '%' : '$' + Math.round(v) + 'B'}</text>`;
    for (let i = 0; i < n; i++) { const t = T0 + i; if (i === 0) s += `<text x="${L}" y="${H - 8}">${lab(T0)}</text>`; else if (t % 4 === 0 && i > 1) s += `<text x="${X(i).toFixed(1)}" y="${H - 8}" text-anchor="middle">${2024 + t / 4}</text>`; }
    s += `<g clip-path="url(#${id})">` + (cov ? `<line class="pbk-ln c" x1="${L}" x2="${W - R}" y1="${Y(100).toFixed(1)}" y2="${Y(100).toFixed(1)}"/>` : `<path class="pbk-ln c" d="${path(cost)}"/>`)
      + ser.map((a, j) => `<path class="pbk-ln d${j}" d="${path(a)}"/>`).join('') + '</g>';
    s += cov ? `<text class="pbk-tx" x="${W - R + 4}" y="${(Y(100) + 4).toFixed(1)}">cost</text>` : `<text class="pbk-tx" x="${W - R + 4}" y="${(Y(cost[n - 1]) + 4).toFixed(1)}">cost</text>`;
    if (cov) s += `<text class="pbk-tx" x="${L + 6}" y="${(Y(ser[0][0]) - 8).toFixed(1)}">today ${Math.round(ser[0][0])}%</text>`;
    GROW.forEach((m, j) => {
      const a = ser[j], sx = sustained(M, m, out);
      if (sx !== null && sx > T0 && sx - T0 < n && a[sx - T0] <= hi) { const i = sx - T0, y = Y(a[i]); s += `<circle class="pbk-dot" cx="${X(i).toFixed(1)}" cy="${y.toFixed(1)}" r="4.5"><title>${m}× a year: covered from ${lab(sx)}</title></circle><text class="pbk-tx" x="${X(i).toFixed(1)}" y="${(y - 9).toFixed(1)}" text-anchor="middle">${lab(sx)}</text>`; }
      if (cov) { const tr = trough(M, m, out, sx === null ? out.length - 1 : sx), i = tr[1] - T0; if (i > 0 && i < n) s += `<circle class="pbk-lo" cx="${X(i).toFixed(1)}" cy="${Y(a[i]).toFixed(1)}" r="4"/><text x="${X(i).toFixed(1)}" y="${(Y(a[i]) + 17).toFixed(1)}" text-anchor="middle">low ${Math.round(tr[0] * 100)}%</text>`; }
      let li = -1;
      for (let i = n - 1; i >= 0; i--) if (a[i] <= hi && a[i] >= lo) { li = i; break; }
      if (li > 0) s += `<text class="pbk-tx" x="${(X(li) + (li > n - 4 ? -4 : 5)).toFixed(1)}" y="${(Y(a[li]) - 6).toFixed(1)}" text-anchor="${li > n - 4 ? 'end' : 'start'}">${m}×</text>`;
    });
    return s + '</svg>';
  }
  function gridHtml(M) {
    const name = { lc: v => v + '-year GPUs', g27: v => (v ? '+' + Math.round(v * 100) + '%' : 'Flat') + ' 2027 capex', r: v => Math.round(v * 100) + '% return' }[st.g];
    let h = '<div class="pbk-grid"><span></span>' + GROW.map(m => `<span class="pbk-gh">${m}× a year</span>`).join('');
    ROWS[st.g].forEach(v => {
      const Q = Object.assign({}, M, { [st.g]: v }), o = costs(Q).out, cur = st.P[st.g] === v;
      h += `<span class="pbk-gr${cur ? ' cur' : ''}">${name(v)}</span>`;
      GROW.forEach(m => { const sx = sustained(Q, m, o), y = sx === null ? 99 : (sx - T0) / 4, k = y <= 1.5 ? 'ok' : y <= 3 ? 'mid' : 'bad'; h += `<span class="pbk-cell ${k}${cur ? ' cur' : ''}">${when(sx)}</span>`; });
    });
    return h + '</div>';
  }
  function optsHtml(main) {
    return '<div class="pbk-opts">' + OPTS.filter(o => !!o[3] === main).map(([k, label, vals]) => `<div><div class="pbk-ol">${label}</div><div class="pbk-ch">`
      + vals.map(([v, t]) => chip('data-pbk-k', k + '|' + JSON.stringify(v), t, st.P[k] === v)).join('') + '</div></div>').join('') + '</div>';
  }
  function viewModel() {
    const M = mp(), { out, parts } = costs(M), now = rev(M, 1, T0), n28 = need(M, out, 19), p = parts[T0];
    const who = st.P.meta ? 'AI revenue with Meta’s ad gains' : 'paid AI revenue';
    const vd = `${isPre('books') ? 'On company books (6-year GPUs)' : 'On these settings'}, ${who} covers ${pct(now / out[T0])} of the fleet’s yearly cost today. `
      + (n28 === 1 ? 'It stays covered even with no growth.' : n28 === null ? `No growth rate up to 8× a year covers it from ${lab(19)} on.` : `To cover it from ${lab(19)} on and stay covered, it has to grow ${n28.toFixed(2)}× a year.`);
    let h = `<p class="pbk-vd">${vd}</p><div class="pbk-bar" role="group" aria-label="Presets"><span>Presets</span>${PRE.map(x => chip('data-pbk-p', x[0], x[1], isPre(x[0]))).join('')}</div><div class="pbk-kp">`
      + kpi('Covered today', pct(now / out[T0]), `${usd(now)} against ${usd(out[T0])} of cost`)
      + kpi('Fleet cost a quarter', `${usd(out[T0])} → ${usd(out[15])}`, 'Jul–Sep 2026 → Oct–Dec 2027')
      + kpi('Today’s revenue vs end-2027 cost', pct(now / out[15]), 'if revenue stopped growing')
      + kpi(`Growth needed to be covered from ${lab(19)}`, n28 === 1 ? 'none' : n28 === null ? 'over 8×' : n28.toFixed(2) + '×', 'a year, and stay covered') + '</div><div class="pbk-kp">';
    GROW.forEach(m => {
      const sx = sustained(M, m, out), tr = trough(M, m, out, sx === null || sx === T0 ? out.length - 1 : sx);
      h += kpi(`${m}× a year: covered from`, when(sx), `low point ${pct(tr[0])} (${lab(tr[1])}) · ${ANCH[m]}${refs(ANCH_SRC[m])}`);
    });
    h += '</div>';
    const leg = `<span><i class="pbk-lk c"></i>${st.c === 'cov' ? '100% = revenue pays the full cost' : 'Fleet cost'}</span>` + GROW.map((m, j) => `<span><i class="pbk-lk d${j}"></i>Revenue ${m}× a year</span>`).join('') + `<span>${st.c === 'cov' ? '○ low point · ' : ''}● covered from here on</span>`;
    h += `<div class="pbk-card"><div class="pbk-bar" role="group" aria-label="Chart">${chip('data-pbk-c', 'usd', 'Dollars a quarter', st.c === 'usd')}${chip('data-pbk-c', 'cov', 'Share of cost covered', st.c === 'cov')}</div>`
      + `<div class="pbk-lg">${leg}</div><div class="pbk-chart">${chartSvg(M, out)}</div>`
      + `<div class="pbk-mu">Cost in Jul–Sep 2026: ${usd(out[T0])} = chips and servers ${f1(p[0])} · buildings and power gear ${f1(p[1])} · power and operations ${f1(p[2])} · return on capex not yet live ${f1(p[3])}</div></div>`;
    h += `<div class="pbk-ct pbk-ct2">Assumptions</div>${optsHtml(true)}<details class="cv-more" data-pbk-more${st.more ? ' open' : ''}><summary>More assumptions (${OPTS.filter(o => !o[3]).length})</summary>${optsHtml(false)}</details>`;
    h += `<div class="pbk-bar pbk-gb" role="group" aria-label="Grid rows"><span>Covered-from quarter by</span>${[['lc', 'GPU life'], ['g27', '2027 capex'], ['r', 'Return']].map(x => chip('data-pbk-g', x[0], x[1], st.g === x[0])).join('')}</div>${gridHtml(M)}`;
    h += `<details class="cv-more"><summary>How the cost is built</summary><ul>`
      + `<li>Fleet: AI capex since January 2024 at Amazon, Alphabet, Microsoft, Meta, Oracle, SpaceX AI, CoreWeave and Nebius. 2024 and 2025 come from yearly totals spread over the quarters; 2026 by quarter from filings, with Oct–Dec from company guides; 2027 on from the chips (2026 total ${usd(F.y26)}).</li>`
      + `<li>Each quarter’s capex costs a level yearly charge that repays it at the chosen return over its life (chips and servers on one life, buildings and power gear on another), plus power and operations while the chips run. Capex not yet live pays only the return.</li>`
      + `<li>Revenue is paid AI revenue from end customers in Jul–Sep 2026, compounding each quarter at the chosen yearly rate. “Covered from” is the first quarter from which revenue stays at or above cost through 2036; “low point” is the lowest revenue ÷ cost before that.</li>`
      + `<li>GPU life matters most now, while the fleet is young: a 3-year life costs about 1.75× a 6-year one. Once capex grows at a steady pace, both cost about the same a year, because the shorter life puts a higher charge on a smaller fleet still in service.</li>`
      + `<li>Alphabet depreciates servers over 6 years and data centres over 7–40 years; about 65% of its Jul–Sep capex was servers and networking [5].</li>`
      + `<li>Company guides give no 2027 capex numbers. Moody’s (May 2026) saw the largest spenders’ capex close to $1 trillion in 2027 [15]; estimates published after the October results run higher.</li></ul></details>`;
    return h;
  }

  /* ---------- view 3: quick math check ---------- */
  function viewCheck() {
    const bad = D.check.filter(c => c.s === 'bad').length;
    let h = `<p class="pbk-vd">A common back-of-envelope gets ${bad} of ${D.check.length} inputs wrong, yet lands near the right total: its errors offset.</p>`
      + '<table class="pbk-mx"><thead><tr><th>Quick math</th><th>Checked</th><th></th></tr></thead><tbody>';
    D.check.forEach(c => { h += `<tr><td>${esc(c.q)}</td><td>${esc(c.a)} ${refs(c.src)}</td><td><span class="pbk-st ${c.s}">${STAT[c.s]}</span></td></tr>`; });
    return h + '</tbody></table>';
  }

  function notesHtml() {
    return `<details class="cv-more pbk-notes"><summary>Notes and sources (${D.sources.length})</summary><ol>`
      + D.sources.map(s => `<li value="${s.id}"><a href="${esc(s.u)}" target="_blank" rel="noopener">${esc(s.t)}</a> <span class="pbk-mu">${esc(s.d)}</span></li>`).join('')
      + `</ol><div class="pbk-mu">Tags: ${Object.keys(TAGS).map(k => k + ' = ' + TAGS[k]).join(' · ')}.</div></details>`;
  }
  function shell() {
    return '<h4>AI payback: does AI revenue cover the build-out?</h4><p class="pbk-def">Paid AI revenue from end customers, each dollar counted once, against what is spent on AI data centres, and when revenue covers the fleet’s yearly cost.</p>'
      + `<div class="pbk-bar pbk-views" role="group" aria-label="View">${[['rev', 'Revenue vs capex'], ['model', 'Break-even model'], ['check', 'Quick math check']].map(x => chip('data-pbk-v', x[0], x[1], st.v === x[0])).join('')}</div>`
      + `<div class="pbk-body"></div><div class="pbk-nt"></div><div class="pbk-cap">Figures for ${D.q}, checked on 4 December 2026. Scenario analysis, not investment advice.</div>`;
  }
  function draw() {
    if (!root) return;
    lastW = root.clientWidth;
    q('.pbk-body').innerHTML = st.v === 'model' ? viewModel() : st.v === 'check' ? viewCheck() : viewRev();
    q('.pbk-nt').innerHTML = notesHtml();
    root.querySelectorAll('[data-pbk-v]').forEach(b => { const on = b.dataset.pbkV === st.v; b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on)); });
  }
  function openCo(e, sym) {                                          // a company name opens its Overview, not back on this board
    if (typeof CV !== 'object' || !CV || typeof cvGo !== 'function') return;
    e.preventDefault(); e.stopPropagation();
    if (CV.S && CV.S.symbol === sym && typeof cvSetSec === 'function') { cvSetSec('overview'); return; }
    CV.sec = 'overview';
    cvGo(sym);
  }
  function onClick(e) {
    const co = e.target.closest && e.target.closest('[data-cvgo]');
    if (co) { openCo(e, co.dataset.cvgo); return; }
    const b = e.target.closest && e.target.closest('[data-pbk-v],[data-pbk-p],[data-pbk-k],[data-pbk-c],[data-pbk-g]');
    if (!b) return;
    const d = b.dataset;
    if (d.pbkV) st.v = d.pbkV;
    else if (d.pbkP) Object.assign(st.P, PRE.find(x => x[0] === d.pbkP)[2]);
    else if (d.pbkK) { const i = d.pbkK.indexOf('|'); st.P[d.pbkK.slice(0, i)] = JSON.parse(d.pbkK.slice(i + 1)); }
    else if (d.pbkC) st.c = d.pbkC;
    else if (d.pbkG) st.g = d.pbkG;
    save();
    const sel = Object.keys(d).filter(k => k.indexOf('pbk') === 0).map(k => `[data-${k.replace(/[A-Z]/g, c => '-' + c.toLowerCase())}="${typeof CSS !== 'undefined' && CSS.escape ? CSS.escape(d[k]) : d[k]}"]`)[0];
    draw();
    const again = sel && q(sel); if (again) again.focus({ preventScroll: true });   // chips are redrawn: keep keyboard focus
  }
  function refit() {                                                 // CV_BOARDS redraw and window resize: only if the width really changed
    if (root && root.isConnected && root.clientWidth && Math.abs(root.clientWidth - lastW) > 60) draw();
  }
  function render(el, s) {                                           // CV_BOARDS render: an empty div and the open company (or null)
    if (!el) return;
    S = s || (typeof CV === 'object' && CV && CV.S) || null;
    el.innerHTML = '<div class="pbk"></div>';
    root = el.firstChild;
    root.innerHTML = shell();
    root.addEventListener('click', onClick);
    root.addEventListener('toggle', e => { if (e.target.matches && e.target.matches('[data-pbk-more]')) { st.more = e.target.open; save(); } }, true);
    draw();
  }
  if (typeof window !== 'undefined') {
    window.CV_BOARDS = window.CV_BOARDS || [];
    if (!window.CV_BOARDS.some(b => b && b.id === 'payback')) window.CV_BOARDS.push({ id: 'payback', label: 'AI payback', order: 61, render, redraw: refit });
    let rz = 0;
    window.addEventListener('resize', () => { clearTimeout(rz); rz = setTimeout(refit, 160); });
  }
})();
