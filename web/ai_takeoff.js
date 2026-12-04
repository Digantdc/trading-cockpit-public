/* ai_takeoff.js — Competitor Analysis ▸ All companies ▸ "AI takeoff" (2026-11-30, owner: "what if RSI comes in 2028 … both
   perspectives of both years and its implications", then "push it on markets.digantdc.com. find the best place to add it").
   What changes if AI starts doing nearly all the research that builds the next AI (recursive self-improvement) in 2027 or in
   2028: odds and dates, stress by area, eight supply layers, markets and signals. The year chips (2027 / 2028 / side by side)
   drive every view; a second pair (savings buy more compute / chip demand drops) drives Supply layers and Markets.
   Always labelled "AI takeoff": on this site RSI is the chart indicator.
   Placement: a board in window.CV_BOARDS (contract: state/briefs/cv-revamp.md), order 62, right after AI compute economics.
   Link: #company=NVDA&sec=market&board=takeoff. Supplier names open that company's Overview; the open company's layer is marked. Memory
   share prices and forward P/E are the site's own rows (cvIndex), never typed in.
   Model: levels per half-year, 1H27 to 2H31: 3 short · 2 tight · 1 easing · 0 balanced · -1 oversupply. Takeoff on 1 July adds
   `pull` levels until plants ordered then open (`lead` half-years), or takes them off for 4 half-years once signed orders end
   (`cover` = the first half-year they don't cover). The layers and tests blocks below are strict JSON and must match
   ai_takeoff_model.py (bottleneck-beneficiary-model repo, research/B27/): run it with --check <this file> after any edit.
   Rules: no broker names, no fair values, no holdings. Every fact has a source in the notes, checked on 30 Nov 2026.
   Also used, inlined, by the standalone copy next to the B27 report (window.TKO_STATIC = company links point at the live site). */
(function () {
  'use strict';
  const LAYERS = /*layers*/[
    {"id": "T1", "name": "Glass cloth, ABF, foil", "base": [3, 2, 2, 1, 1, 1, 0, 0, 0, 0], "lead": 5, "pull": 2, "cover": 2, "lng": [84, 8],
     "supply": "Nittobo plans to ship from a new plant in July 2027 and to reach 3.6× its FY2025 capacity by FY2029. Taiwan Glass expects the shortage to last to the end of 2027, half a year longer than our baseline.",
     "why": "High. It sits under every AI chip and server CPU.",
     "orders": "to the end of 2027 (our assumption, from Taiwan Glass’s outlook)",
     "co": [["3110.T", "Nittobo"], ["3037.TW", "Unimicron"], ["1802.TW", "Taiwan Glass"], ["8046.TW", "Nan Ya PCB"], ["5706.T", "Mitsui Kinzoku"]]},
    {"id": "T2", "name": "AI power MLCCs", "base": [3, 2, 1, 1, 0, 0, 0, 0, 0, 0], "lead": 3, "pull": 1, "cover": 2, "lng": [72, 5],
     "supply": "New high-end capacity due in late 2026 slipped into 2027. High-capacitance parts take 15–20 weeks, and some take about 40.",
     "why": "Medium, through 800-volt racks.",
     "orders": "to the end of 2027 (Samsung Electro-Mechanics has signed about KRW 745B of 2027 contracts)",
     "co": [["009150.KS", "Samsung Electro-Mechanics"], ["6981.T", "Murata"], ["2327.TW", "Yageo"], ["6976.T", "Taiyo Yuden"]]},
    {"id": "T3", "name": "Server CPUs", "base": [3, 3, 2, 1, 0, 0, 0, 0, 0, 0], "lead": 3, "pull": 2, "cover": 2, "lng": [61, 17],
     "supply": "Intel expects server CPU shortages through fiscal 2027 and into fiscal 2028. If they last to mid-2028, this layer flips: the squeeze is longer in the 2028 case.",
     "why": "High. AI agents run code and tests on CPUs, and TrendForce sees the CPU-to-GPU ratio moving from 1:8 toward 1:2.",
     "orders": "to the end of 2027 (our assumption, from Intel’s outlook)",
     "co": [["INTC", "Intel"], ["AMD", "AMD"], ["ARM", "Arm"]]},
    {"id": "T4", "name": "InP lasers", "base": [3, 3, 2, 2, 2, 2, 1, 1, 0, 0], "lead": 3, "pull": 1, "cover": 4, "lng": [11, 61],
     "supply": "Coherent doubled its InP output in a year, but buyers keep committing. Lumentum has over $5B of purchase commitments, and Coherent has a five-year optical agreement worth about $20B, starting in 2028.",
     "why": "Medium, but supply stays tight for years, so extra demand makes it short again.",
     "orders": "to the end of 2028 (our assumption, from those commitments)",
     "co": [["LITE", "Lumentum"], ["COHR", "Coherent"], ["AXTI", "AXT"]]},
    {"id": "T5", "name": "Fab tools, cleanrooms, wafers", "base": [3, 3, 3, 3, 2, 2, 1, 1, 0, 0], "lead": 4, "pull": 1, "cover": 4, "lng": [0, 70],
     "supply": "ASML says its planned supply falls short of demand in both 2027 and 2028. One broker estimate has 300mm wafer use rising from 84% in 2026 to 99% in 2028. A new cleanroom takes about two years.",
     "why": "Medium. Tool orders follow fab plans.",
     "orders": "to the end of 2028 (ASML’s outlook)",
     "co": [["ASML", "ASML"], ["6857.T", "Advantest"], ["3436.T", "SUMCO"], ["6920.T", "Lasertec"], ["6488.TWO", "GlobalWafers"]]},
    {"id": "T6", "name": "Nearline hard drives", "base": [3, 3, 1, 1, 0, 0, 0, 0, 0, 0], "lead": 3, "pull": 1, "cover": 4, "lng": [28, 11],
     "supply": "Seagate has committed the vast majority of its nearline output through 2028. We expect supply to be close to balanced by then.",
     "why": "Medium, through data, logs and checkpoints.",
     "orders": "to the end of 2028 (Seagate’s agreements)",
     "co": [["WDC", "Western Digital"], ["STX", "Seagate"], ["6762.T", "TDK"]]},
    {"id": "T7", "name": "Turbines, transformers", "base": [3, 3, 3, 3, 3, 3, 2, 2, 1, 1], "lead": 6, "pull": 2, "cover": 6, "lng": [0, 75],
     "supply": "Large transformers can take up to four years. GE Vernova has 122 GW of gas-turbine orders and reservations, and is taking reservations for 2032.",
     "why": "High. Every extra gigawatt needs them.",
     "orders": "to the end of 2029 (our assumption)",
     "co": [["GEV", "GE Vernova"], ["267260.KS", "HD Hyundai Electric"]]},
    {"id": "T8", "name": "Memory (HBM, DRAM)", "base": [3, 3, 3, 2, 1, 1, 0, 0, 0, 0], "lead": 4, "pull": 2, "cover": 2, "lng": [28, 34],
     "supply": "Samsung’s 2027 HBM is sold out. Micron’s CEO said on 30 September that supply could tighten further in its fiscal 2027 and 2028. Some new capacity arrives in 2027, but the next wave of plants comes from 2028.",
     "why": "High. HBM goes on every AI chip, and AI agents need more memory.",
     "orders": "to the end of 2027 (Samsung’s 2027 HBM is sold out)",
     "co": [["000660.KS", "SK hynix"], ["MU", "Micron"], ["005930.KS", "Samsung"]]}
  ]/*end*/;
  const TESTS = /*tests*/{
    "h": [["More layers are already short in the 2027 case", 100], ["Glass cloth is squeezed longer in the 2027 case", 84],
      ["Power gear is squeezed longer in the 2028 case", 75], ["More layers turn short again in the 2028 case", 75],
      ["Fab tools are squeezed longer in the 2028 case", 70], ["Lasers are squeezed longer in the 2028 case", 61],
      ["The total squeeze is bigger in the 2028 case", 48, "no clear lead"], ["Memory is squeezed longer in the 2028 case", 34, "toss-up"]],
    "s": [["Lasers, fab tools, drives and power gear: the same either year", 100], ["Total oversupply is bigger in the 2028 case", 96],
      ["Server CPUs are oversupplied longer in the 2028 case", 61], ["Memory is oversupplied longer in the 2028 case", 56],
      ["Glass cloth is oversupplied longer in the 2028 case", 50]]
  }/*end*/;

  const YN = { a: '2027', b: '2028' }, LAND = { a: 1, b: 3 };       // LAND: first half-year after a 1 July takeoff
  const st = { y: 'both', v: 'cmp', c: 'h', g: 1.5 };
  let root = null, S = null, lastW = 0;
  const fullW = (lo, hi) => Math.round(Math.min(hi, Math.max(lo, (root && root.clientWidth) || 900)));     // 1 SVG unit = 1 px
  const colW = (lo, hi) => { const w = (root && root.clientWidth) || 900; return Math.round(Math.min(hi, Math.max(lo, w >= 868 ? (w - 28) / 2 : w))); };
  const q = s => root && root.querySelector(s);
  const ys = () => ['a', 'b'].filter(y => st.y === 'both' || st.y === y), two = () => st.y === 'both';
  const key = y => `<span class="tko-k ${y}" aria-hidden="true"></span>`;
  const sg = v => (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v);
  const lg = () => ys().map(y => `<span class="tko-lg">${key(y)}${YN[y]}</span>`).join('');
  const lb = (t, x) => `<div class="tko-lb"><b>${t}</b>${x || ''}</div>`;
  const why = t => `<div class="tko-why">${ys().map(y => (t[y] ? `<div>${key(y)}${t[y]}</div>` : '')).join('')}</div>`;
  const sw = css => `<i class="tko-sw" style="${css}" aria-hidden="true"></i>`;
  const coLink = ([s, n]) => (typeof window !== 'undefined' && window.TKO_STATIC
    ? `<a href="https://markets.digantdc.com/#company=${encodeURIComponent(s)}" target="_blank" rel="noopener">${n}</a>`
    : `<a class="tko-co${S && S.symbol === s ? ' me' : ''}" data-cvgo="${s}" role="link" tabindex="0">${n}</a>`);
  const mine = () => (S ? LAYERS.find(l => l.co.some(c => c[0] === S.symbol)) : null);

  /* ---------- the two cases ---------- */
  const HEAD = {
    h: { a: ['Early and short of chips', 'Chips cap the speed, and all 8 supply layers are short at once. Labs, rules and markets aren’t ready.'],
      b: ['Later, faster and more stretched', '2–2.5× the chips raise the speed limit. Layers that had eased turn short again, amid two elections and more debt.'] },
    s: { a: ['Early and short of chips', 'If chip demand drops, signed orders hold most layers up until the end of 2027. Then the parts that are short today face about 17 months of oversupply.'],
      b: ['Later, faster and more stretched', 'If chip demand drops, new plants open into it. The parts that are short today face about 22 months of oversupply.'] }
  };
  const headHtml = () => {
    const H = HEAD[st.v === 'sup' || st.v === 'mkt' ? st.c : 'h'];
    return ys().map(y => `<div class="tko-card"><div class="tko-hd"><span class="tko-lg"><b>${key(y)}${YN[y]}</b></span><span class="tko-mu">~20% chance, our estimate</span></div><div class="tko-big">${H[y][0]}</div><div class="tko-mu">${H[y][1]}</div></div>`).join('');
  };

  /* ---------- Compare ---------- */
  const FACTS = [
    ['Chance it lands that year', ['~20%', '~20%'], [0.2], [0.2]],
    ['AI chips available (mid-2027 = 1)', ['1×', '2–2.5×'], [0.4], [0.8, 1]],
    ['Research speed limit (toy model)', ['5×', '10–12.5×'], [0.4], [0.8, 1]],
    ['Capacity to run AI agents, on trend', ['1×', '~4.6×'], [0.217], [1]],
    ['Supply layers already short', ['6 of 8', '2 of 8'], [0.75], [0.25]],
    ['Supply layers short after takeoff', ['8 of 8', '6 of 8'], [1], [0.75]],
    ['Expected big-cloud capex growth', ['+39%', '+10%'], [1], [0.256]],
    ['Against OpenAI’s March 2028 target', ['8–9 mo early', '3–4 mo late']]
  ];
  function factsHtml() {
    const n = ys().length;
    return `<div class="tko-rw tko-mu" style="--n:${n}"><span></span>${ys().map(y => `<span class="tko-lg">${key(y)}${YN[y]}</span>`).join('')}</div>`
      + FACTS.map(r => `<div class="tko-rw" style="--n:${n}"><span>${r[0]}</span>${ys().map(y => {
        const i = y === 'a' ? 0 : 1, f = r[2 + i];
        const bar = f ? `<span class="tko-tr"><i style="width:${f[0] * 100}%;background:var(--t${y})"></i>${f[1] ? `<u style="left:${f[0] * 100}%;width:${(f[1] - f[0]) * 100}%;background:var(--t${y})"></u>` : ''}</span>` : '<span class="tko-fx"></span>';
        return `<div class="tko-cl">${bar}<b>${r[1][i]}</b></div>`;
      }).join('')}</div>`).join('');
  }
  /* rows: [label, 2027, 2028, reason 2027, reason 2028, sublabel] */
  function dumbHtml(rows, lo, hi, fmt, ticks) {
    const P = v => (v - lo) / (hi - lo) * 96 + 2;
    return `<div class="tko-d3 tko-axr"><span></span><div class="tko-ax">${ticks.map(t => `<span style="left:${P(t[0])}%">${t[1]}</span>`).join('')}</div><span></span></div>`
      + rows.map(r => {
        const v = { a: r[1], b: r[2] }, Y = ys(), p = { a: P(v.a), b: P(v.b) };
        if (Y.length === 2 && Math.abs(p.a - p.b) < 4) { p.a -= 2.2; p.b += 2.2; }
        const join = Y.length === 2 ? `<span class="tko-cn" style="left:${Math.min(p.a, p.b)}%;width:${Math.abs(p.a - p.b)}%"></span>` : '';
        return `<details><summary class="tko-d3"><span>${r[0]}${r[5] ? `<small>${r[5]}</small>` : ''}</span><span class="tko-tk">${join}${Y.map(y => `<span class="tko-m ${y}" style="left:${p[y]}%"></span>`).join('')}</span><span class="tko-vl">${Y.map(y => fmt(v[y], y, r)).join(' · ')}<em aria-hidden="true">▾</em></span></summary>${why({ a: r[3], b: r[4] })}</details>`;
      }).join('');
  }
  const STRESS = [
    ['Takeoff speed', 3, 5, 'Chips ration the experiments. If 20% of research waits on chips, no AI can beat 5×.', '2–2.5× more chips lift that limit to 10–12.5×. Anthropic says compute or efficiency gains set the pace once the loop closes.'],
    ['Surprise', 5, 3, '8–9 months ahead of OpenAI’s own target. Named forecasters gave it 9–30%.', 'Close to OpenAI’s target, so more planning happens first.'],
    ['Oversight gap', 5, 4, 'OpenAI’s chief scientist says no lab has solved alignment and monitoring, and that reading models’ reasoning is getting less reliable.', 'The extra year helps only if safety work outpaces the models. Monitoring could be weaker by then.'],
    ['Rules gap', 4, 4, 'President Trump played down calls to slow AI in September 2026.', 'The same administration. The November 2028 election changes it only from January 2029.'],
    ['Speed of job losses', 3, 4, 'Scarce chips go to research first, so fewer AI agents reach customers.', 'Estimated capacity to run AI agents grew 4.6× in a year (Epoch AI). If that holds, agents reach far more jobs.'],
    ['US–China tension', 4, 5, 'China’s military has a 2027 modernization goal, tied to its centenary in August.', 'Taiwan is due to vote in January, and the US votes in November.'],
    ['Financing strain', 3, 4, 'Spending is still expected to grow 39%. Supply is the limit, not money.', 'Expected growth drops to 10% on about $1.2T. That’s when we see financing risk rising.'],
    ['Supply squeeze', 5, 4, '6 of 8 layers are already short, and takeoff makes it all 8.', 'Only 2 of 8 are still short, but takeoff adds 4 more.']
  ];
  const CASES = {
    a: ['Chip limits keep takeoff slow enough to react, and the scare brings rules early.', 'Labs race before oversight works, and whoever already has chips gains most of the power.'],
    b: ['The extra year goes into oversight and audits, and there are enough chips to spread the gains.', 'More chips are waiting, so takeoff is fast, in an election year and on stretched balance sheets.']
  };
  const cmpHtml = () => `<div class="tko-cols"><div>${lb('What each year runs into')}${factsHtml()}</div><div>${lb('Stress by area', lg() + '<span>1 low, 5 high. Our scores; tap for the reason.</span>')}${dumbHtml(STRESS, 1, 5, v => v, [[1, '1'], [2, '2'], [3, '3'], [4, '4'], [5, '5']])}</div></div>`
    + lb('Best and worst case') + `<div class="tko-g2">${ys().map(y => `<div class="tko-card"><b class="tko-lg">${key(y)}${YN[y]}</b><p><span class="tko-tag up">Best</span>${CASES[y][0]}</p><p><span class="tko-tag dn">Worst</span>${CASES[y][1]}</p></div>`).join('')}</div>`;

  /* ---------- What it is ---------- */
  const STEPS = [['2022–24', 'Tool', 'Autocomplete. People do the research.'], ['2025', 'Assistant', 'AI writes most code. People run the science.'],
    ['Now', 'Research intern', 'Multi-day tasks. People direct and check.'], ['Target 2028', 'AI researcher', 'AI picks and runs the work. People approve.'],
    ['Takeoff', 'Closed loop', 'Each generation builds the next, faster.']];
  const basHtml = () => lb('The loop')
    + '<div class="tko-loop"><div><b>AI model</b><small>version N</small></div><i aria-hidden="true">→</i><div class="on"><b>Does AI research</b><small>code, experiments</small></div><i aria-hidden="true">→</i><div><b>Better next model</b><small>version N+1</small></div></div><div class="tko-cap tko-c">↻ Version N+1 takes over the research, so each lap can run faster.</div>'
    + lb('Where AI labs are', '<span>November 2026</span>')
    + `<div class="tko-steps">${STEPS.map(s => `<div class="${s[0] === 'Now' ? 'on' : ''}"><small>${s[0]}</small><b>${s[1]}</b><span>${s[2]}</span></div>`).join('')}</div>`
    + `<div class="tko-tiles"><div><small>OpenAI’s research-intern goal</small><b>Met, Sep 2026</b><small>by its own measure</small></div><div><small>Claude-led share of Anthropic’s R&amp;D</small><b>26%</b><small>August 2026, under 1% in February</small></div><div><small>AI’s speed-up of AI research</small><b>~1.5×</b><small>METR, preliminary</small></div><div><small>Research gain per step in model ability</small><b>~9%</b><span class="tko-tr tko-gauge" role="img" aria-label="About 9 percent now; 15 percent is needed"><i style="width:45%;background:var(--ta)"></i><s style="left:75%"></s></span><small>15% needed for a self-feeding loop</small></div></div>`
    + lb('Takeoff or fizzle: one number decides')
    + '<div class="tko-sl"><span>Loop gain</span><input type="range" min="0.7" max="2" step="0.05" aria-label="Loop gain"><b class="tko-gv"></b></div>'
    + '<div class="tko-bar"><button type="button" class="cv-chip" data-tk-g="0.8">Fizzle 0.8×</button><button type="button" class="cv-chip" data-tk-g="1">Steady 1.0×</button><button type="button" class="cv-chip" data-tk-g="1.3">Compounding 1.3×</button><button type="button" class="cv-chip" data-tk-g="2">Runaway 2.0×</button></div>'
    + '<div class="tko-gen"></div>';
  function genDraw() {
    const el = q('.tko-gen'); if (!el) return;
    const f = st.g, W = fullW(520, 1400), x = m => 20 + m * (W - 40) / 60;
    let s = 0, n = 0, h = '';
    for (let k = 0; k < 30 && s < 60; k++) {
      const d = 12 / Math.pow(f, k), e = Math.min(s + d, 60), w = x(e) - x(s);
      h += `<rect x="${x(s).toFixed(1)}" y="8" width="${Math.max(w - 2, 0.6).toFixed(1)}" height="34" rx="3" class="tko-gb"/>${w >= 30 ? `<text x="${(x(s) + w / 2 - 1).toFixed(1)}" y="29" text-anchor="middle" class="tko-tt">G${k + 1}</text>` : ''}`;
      if (s + d <= 60.001) n++;
      s += d;
    }
    const wall = f > 1.03 ? 12 * f / (f - 1) : 0;
    if (wall && wall <= 60) h += `<line x1="${x(wall)}" x2="${x(wall)}" y1="2" y2="48" class="tko-wall"/>`;
    const g6 = 12 / Math.pow(f, 5);
    el.innerHTML = `<svg viewBox="0 0 ${W} 70" width="100%" role="img" aria-label="AI generations over five years at a loop gain of ${f.toFixed(2)}">${h}<line x1="20" x2="${W - 20}" y1="52" y2="52" class="tko-axl"/>${['Now', '+1 yr', '+2 yr', '+3 yr', '+4 yr', '+5 yr'].map((t, i) => `<text x="${x(i * 12)}" y="67" text-anchor="middle" class="tko-t">${t}</text>`).join('')}</svg>`
      + `<div class="tko-tiles three"><div><small>Generations in 5 years</small><b>${n >= 30 ? '30+' : n}</b></div><div><small>Generation 6 takes</small><b>${g6 < 1 ? (g6 * 4.35).toFixed(1) + ' weeks' : g6.toFixed(1) + ' months'}</b></div><div><small>What happens</small><b>${f < 0.97 ? 'Fizzles' : f <= 1.03 ? 'Steady' : wall <= 60 ? `Runs away by month ${Math.round(wall)}` : 'Speeds up'}</b></div></div>`
      + '<div class="tko-cap">Loop gain is how much faster each generation makes the next one, after allowing for ideas getting harder to find. It’s a toy model: generation 1 takes 12 months, and real limits such as chips and power come first.</div>';
    const r = q('.tko-sl input'); if (r && +r.value !== f) r.value = f;
    const gv = q('.tko-gv'); if (gv) gv.textContent = f.toFixed(2) + '×';
    root.querySelectorAll('[data-tk-g]').forEach(b => { const on = +b.dataset.tkG === f; b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on)); });
  }

  /* ---------- When ---------- */
  const FORECASTS = [
    ['Jack Clark, Anthropic', 30, 60, '30% by the end of 2027 (May 2026). On 12 October he said it now looks likelier to become possible in 2027 than in 2028, but gave no new odds.', '60% or more by the end of 2028 (May 2026).', 'AI R&amp;D with no people'],
    ['Daniel Kokotajlo, AI Futures', 23, 52, '23% by the end of 2027 (Aug 2026). His median for an automated coder is November 2027.', 'About 52%: his median for AGI is November 2028.', 'AGI, a harder bar'],
    ['Ryan Greenblatt, Redwood', 19, 30, '19% by the end of 2027 (Apr 2026).', '30% by the end of 2028. For full automation, about 26%.', 'AI matches human AI R&amp;D'],
    ['Eli Lifland, AI Futures', 9, 24, '9% by the end of 2027 (Aug 2026).', 'About 24%, read off his chart. His median for AGI is July 2032.', 'AGI, a harder bar'],
    ['Our estimate', 20, 40, 'The average of the four, rounded. They track slightly different milestones.', 'The four average 41.5%. That leaves about 60% for later or never.', 'AI does nearly all AI research']
  ];
  const DAY = 864e5, T0 = Date.UTC(2026, 3, 1), TS = Date.UTC(2026, 3, 7), T1 = Date.UTC(2029, 11, 31), H0 = 185.9 / 60;
  let CW = 680;                                                     // the clock chart's width, shared with its hover readout
  const X = t => 50 + (t - T0) / (T1 - T0) * (CW - 70), Yh = h => 206 - Math.log10(h) / Math.log10(500) * 186;
  const PACE = [[88.6, '89 days', 'since 2024', '', 'Aug 2027'], [130.8, '131 days', 'since 2023', '7 4', 'Apr 2028'], [196.5, '197 days', 'long run', '2 4', 'May 2029']];
  const hrs = (t, d) => H0 * Math.pow(2, (t - TS) / DAY / d);
  function clockHtml() {
    CW = colW(520, 760);
    let s = `<div class="tko-scr"><svg class="tko-mc" viewBox="0 0 ${CW} 230" width="100%" role="img" aria-label="From 3.1 hours in April 2026, the longest task AI finishes reliably reaches one work-month in August 2027, April 2028 or May 2029, depending on which of METR’s three doubling times holds">`;
    ys().forEach(y => { const u = +YN[y], a = X(Date.UTC(u, 0, 1)); s += `<rect x="${a}" y="14" width="${X(Date.UTC(u + 1, 0, 1)) - a}" height="192" style="fill:var(--t${y});opacity:.13"/>`; });
    [[1, '1 h'], [8, '1 day'], [40, '1 week'], [167, '1 month']].forEach(g => { s += `<line x1="50" x2="${CW - 20}" y1="${Yh(g[0])}" y2="${Yh(g[0])}" class="${g[0] === 167 ? 'tko-axl hi' : 'tko-axl'}"/><text x="44" y="${Yh(g[0]) + 4}" text-anchor="end" class="tko-t">${g[1]}</text>`; });
    [2027, 2028, 2029].forEach(u => { s += `<text x="${X(Date.UTC(u, 6, 1))}" y="224" text-anchor="middle" class="tko-t">${u}</text>`; });
    PACE.forEach(p => {
      const te = Math.min(T1, TS + Math.log2(500 / H0) * p[0] * DAY), tc = TS + Math.log2(167 / H0) * p[0] * DAY;
      s += `<line x1="${X(TS)}" y1="${Yh(H0)}" x2="${X(te)}" y2="${Yh(hrs(te, p[0]))}" class="tko-ln" stroke-dasharray="${p[3]}"/><circle cx="${X(tc)}" cy="${Yh(167)}" r="4.5" class="tko-pt"/><text x="${X(tc) - 9}" y="${Yh(167) - 8}" text-anchor="end" class="tko-tt">${p[4]}</text>`;
    });
    s += `<line x1="${X(TS)}" x2="${X(TS)}" y1="${Yh(1.62)}" y2="${Yh(6.64)}" class="tko-ln thin"/><circle cx="${X(TS)}" cy="${Yh(H0)}" r="4" class="tko-pt"/><text x="${X(TS) + 12}" y="${Yh(H0) + 24}" class="tko-t">3.1 h, Apr 2026</text><line class="tko-mx" y1="14" y2="206" x1="0" x2="0" style="display:none"/></svg></div>`;
    return `<div class="tko-lb sub">Doubling every ${PACE.map(p => `<span class="tko-lg"><svg width="24" height="8" aria-hidden="true"><line x1="0" x2="24" y1="4" y2="4" class="tko-ln" stroke-dasharray="${p[3]}"/></svg>${p[1]} (${p[2]})</span>`).join('')}</div>${s}<div class="tko-cap tko-mr" aria-live="polite">Move across the chart to read any date.</div><div class="tko-cap">${ys().map(y => `For takeoff in ${YN[y]}, it must double every ${{ a: 110, b: 174 }[y]} days or faster.`).join(' ')} The one-month line is our stand-in for being ready, not METR’s.</div>`;
  }
  const EVENTS = [[0, 6, 'Nittobo’s new plant'], [1, 10.5, 'Coder median'], [1, 14.5, 'OpenAI goal'], [1, 22.5, 'AGI median'], [2, 7, 'China military goal'], [2, 12.4, 'Taiwan votes'], [2, 22.2, 'US votes'], [3, 11.1, 'EU high-risk rules'], [3, 19.1, 'EU product rules']];
  function railHtml() {
    const W = fullW(620, 1400), m0 = st.y === 'b' ? 12 : 0, n = two() ? 24 : 12, x = m => 104 + (m - m0) / n * (W - 124);
    let s = `<svg viewBox="0 0 ${W} 178" width="100%" role="img" aria-label="Dated events in 2027 and 2028 for supply, AI labs, politics and rules, with a mid-year takeoff line for each year">`;
    ['Supply', 'AI labs', 'Politics', 'Rules'].forEach((l, i) => { s += `<text x="0" y="${44 + i * 32}" class="tko-t">${l}</text><line x1="104" x2="${W - 20}" y1="${40 + i * 32}" y2="${40 + i * 32}" class="tko-axl"/>`; });
    if (st.y !== 'a') { const a = x(12) + 3; s += `<rect x="${a}" y="32" width="${W - 20 - a}" height="16" rx="4" class="tko-bx"/><text x="${a + 8}" y="44" class="tko-t">New memory plants</text>`; }
    ys().forEach(y => { const p = x(y === 'a' ? 6 : 18); s += `<line x1="${p}" x2="${p}" y1="18" y2="152" class="tko-land" style="stroke:var(--t${y})"/><text x="${p}" y="12" text-anchor="middle" class="tko-t">Takeoff</text><text x="${p}" y="172" text-anchor="middle" class="tko-tt">${YN[y]}</text>`; });
    EVENTS.filter(e => e[1] >= m0 && e[1] < m0 + n).forEach(e => {
      const p = x(e[1]), yy = 40 + e[0] * 32, r = p + 9 + e[2].length * 6.8 > W - 12;
      s += `<circle cx="${p}" cy="${yy}" r="4" class="tko-pt"/><text x="${r ? p - 9 : p + 9}" y="${yy + 4}" text-anchor="${r ? 'end' : 'start'}" class="tko-t">${e[2]}</text>`;
    });
    return s + '</svg>';
  }
  const whnHtml = () => `<div class="tko-cols"><div>${lb('Chance by the end of each year', lg() + '<span>Tap a name for details.</span>')}${dumbHtml(FORECASTS, 0, 70, (v, y) => (y === 'b' && (v === 52 || v === 24) ? '~' : '') + v + (v === 60 ? '%+' : '%'), [[0, '0%'], [20, '20%'], [40, '40%'], [60, '60%']])}</div><div>${lb('Longest task AI finishes reliably', '<span>80% success, in human work time</span>')}${clockHtml()}</div></div>${lb('What else is on the calendar')}<div class="tko-scr">${railHtml()}</div><div class="tko-cap">The coder and AGI medians are Daniel Kokotajlo’s.</div>`;

  /* ---------- Supply layers ---------- */
  const adj = (L, y) => {
    const s = LAND[y], d = Math.max(s, L.cover);
    return L.base.map((b, i) => (st.c === 'h' ? (i >= s && i < s + L.lead ? Math.min(3, b + L.pull) : b) : (i >= d && i < d + 4 ? Math.max(-1, b - L.pull) : b)));
  };
  const nShort = A => A.filter(v => v === 3).length;
  const res = (L, y) => { const A = adj(L, y); return { e: (nShort(A) - nShort(L.base)) * 6, g: A.filter(v => v < 0).length * 6, pre: L.base[LAND[y]] === 3, post: A[LAND[y]] === 3 }; };
  function strip(L, y, W) {
    const A = adj(L, y), bw = W / 10, u = 8, z = 26, l = LAND[y] * bw;
    const R = (i, t, hh, cls, sty) => `<rect x="${(i * bw + 1.5).toFixed(1)}" y="${t}" width="${(bw - 3).toFixed(1)}" height="${hh}" rx="1.5" class="${cls}"${sty ? ` style="${sty}"` : ''}/>`;
    let h = '';
    L.base.forEach((b, i) => {
      const a = A[i], k = Math.max(0, Math.min(a, b));
      h += k ? R(i, z - k * u, k * u, 'tko-b0') : R(i, z - 1.5, 1.5, 'tko-b0');
      if (a > b) h += R(i, z - a * u, (a - b) * u - 1, '', `fill:var(--t${y})`);
      if (a < b && b > 0) h += R(i, z - b * u + 0.5, (b - Math.max(a, 0)) * u - 1.5, 'tko-bx0');
      if (a < 0) h += R(i, z + 1.5, u, 'tko-bg');
    });
    return `<svg viewBox="0 0 ${W} 38" width="100%" aria-hidden="true"><line x1="0" x2="${W}" y1="2" y2="2" class="tko-axl dash"/>${h}<line x1="${l}" x2="${l}" y1="0" y2="38" class="tko-land" style="stroke:var(--t${y})"/></svg>`;
  }
  const caseBar = () => `<div class="tko-bar" role="group" aria-label="Demand case"><span>As AI gets more efficient</span><button type="button" class="cv-chip" data-tk-c="h">Savings buy more compute</button><button type="button" class="cv-chip" data-tk-c="s">Chip demand drops</button></div>`;
  const lean = L => (L.lng[0] >= 60 ? `longer in 2027 in ${L.lng[0]}% of tests` : L.lng[1] >= 60 ? `longer in 2028 in ${L.lng[1]}% of tests` : 'no clear lean in tests');
  function supHtml() {
    const Y = ys(), W = two() ? 200 : 420, hot = st.c === 'h', G = `--g:minmax(0,${two() ? '1.15fr' : '1fr'}) ${Y.map(() => `minmax(0,${two() ? '1.25fr' : '2fr'}) 70px`).join(' ')}`;
    const me = mine();
    const score = L => { const r = {}; Y.forEach(y => { r[y] = res(L, y); }); return two() ? (hot ? r.a.e - r.b.e : r.b.g - r.a.g + r.b.g / 99) : (hot ? r[Y[0]].e : r[Y[0]].g); };
    const K = LAYERS.slice().sort((p, r) => score(r) - score(p));
    const tiles = Y.map(y => {
      const R = K.map(L => res(L, y)), sum = f => R.reduce((t, r) => t + r[f], 0);
      const peak = Math.max(...LAYERS[0].base.map((_, i) => K.filter(L => adj(L, y)[i] < 0).length));
      return `<div><small class="tko-lg">${key(y)}${YN[y]}: ${hot ? 'layers short at takeoff' : 'layers oversupplied at the worst point'}</small><b>${hot ? `${R.filter(r => r.pre).length} → ${R.filter(r => r.post).length} of 8` : `${peak} of 8`}</b><small>${hot ? `+${sum('e')} layer-months of extra shortage` : `${sum('g')} layer-months of oversupply`}</small></div>`;
    }).join('');
    const legend = `<span>Full height = short</span><span class="tko-lg">${sw('background:var(--tg)')}Our baseline</span>` + (hot ? Y.map(y => `<span class="tko-lg">${sw(`background:var(--t${y})`)}Added by takeoff in ${YN[y]}</span>`).join('') : `<span class="tko-lg">${sw('border:1px dashed var(--muted)')}Shortage removed</span><span class="tko-lg">${sw('background:var(--bear)')}Oversupply</span>`);
    const rows = K.map(L => `<details${me === L ? ' open' : ''}><summary class="tko-gb3${me === L ? ' me' : ''}" style="${G}"><span>${L.name}${me === L ? ` <em class="tko-me">${S.name ? String(S.name).split(/[ ,]/)[0] : 'open company'}</em>` : ''}${two() && hot ? `<small>${lean(L)}</small>` : ''}</span>${Y.map(y => { const r = res(L, y); return `<span class="tko-st">${strip(L, y, W)}</span><span class="tko-vl"><span class="tko-sr">${YN[y]}: </span>${hot ? (r.e ? `+${r.e} mo` : 'none') : (r.g ? `${r.g} mo` : 'none')}</span>`; }).join('')}</summary>`
      + `<div class="tko-why"><div><b>Supply.</b> ${L.supply}</div><div><b>Pull from takeoff.</b> ${L.why} ${hot ? `In our model, plants ordered at takeoff take about ${L.lead * 6} months to open.` : `Signed orders hold demand up ${L.orders}.`}</div><div><b>Suppliers include</b> ${L.co.map(coLink).join(', ')}.</div>${hot ? `<div><b>How solid?</b> The squeeze is longer in the 2027 case in ${L.lng[0]}% of tests, longer in the 2028 case in ${L.lng[1]}%, and the same in the rest.</div>` : ''}</div></details>`).join('');
    const tests = TESTS[st.c].map(r => `<div class="tko-ts"><span>${r[0]}</span><b>${r[1]}%${r[2] ? `, ${r[2]}` : ''}</b><span class="tko-tr"><i style="width:${r[1]}%;background:${r[1] < 60 ? 'var(--tg)' : 'var(--text)'}"></i></span></div>`).join('');
    return `${caseBar()}<div class="tko-tiles wide">${tiles}</div><div class="tko-split"><div>${lb('How short each layer gets, by half-year', legend)}`
      + `<div class="tko-gb3 tko-axh" style="${G}"><span></span>${Y.map(() => `<span class="tko-yrs">${[2027, 2028, 2029, 2030, 2031].map(n => `<span>${n}</span>`).join('')}</span><span class="tko-r">${hot ? 'Extra short' : 'Oversupply'}</span>`).join('')}</div>${rows}`
      + `<div class="tko-cap">The dashed line is takeoff in mid-year. ${hot ? 'Extra demand lasts until plants ordered at takeoff open.' : 'Signed orders hold demand up at first, then it falls for two years.'} Tap a layer for the evidence and its suppliers.</div></div>`
      + `<div>${lb('Does it hold if our assumptions are off?', '<span>Share of 20,000 tests</span>')}${tests}${hot ? '' : '<div class="tko-cap">When a layer isn’t oversupplied longer in the 2028 case, it’s the same in both years.</div>'}</div></div>`;
  }

  /* ---------- Markets and signals ---------- */
  const NOW_ = 'substrates, memory, CPUs, MLCCs, drives', LATER_ = 'power gear, fab tools, lasers';
  const MARKET = {
    h: [['Parts short now', 3, 2, 'About 12 more months of shortage per layer on average, while memory stocks look priced for a downturn.', 'About 8 more months. New plants soften it.', NOW_],
      ['Parts short for longer', 2, 3, 'About 8 more months. They’re already sold out, so prices rise more than volumes.', 'About 16 more months. New supply can’t arrive in time.', LATER_],
      ['AI labs and cloud', 2, 2, 'Whoever already has chips gains most.', 'More chips to go around, but more rivals and more debt.'],
      ['Long bonds', -2, -3, 'Faster growth expectations push up real yields.', 'The same, plus heavy borrowing to build.'],
      ['Seat-priced software', -2, -3, 'AI agents are rationed, so they replace seats slowly.', 'There’s enough capacity to replace seats at scale.'],
      ['IT services, outsourcing', -2, -3, 'The same rationing slows the hit.', 'AI agents can take over whole contracts.']],
    s: [['Parts short now', -2, -3, 'Most signed orders hold demand up until the end of 2027. Then about 17 months of oversupply per layer on average.', 'New plants open just as demand falls: about 22 months of oversupply.', NOW_],
      ['Parts short for longer', -1, -1, 'Signed orders run to 2028–29, so the physical hit is late and small.', 'The same: signed orders run to 2028–29.', LATER_],
      ['AI labs and cloud', 2, 0, 'Cheaper AI eases their chip shortage.', 'They’re left with costly capacity bought on debt.'],
      ['Long bonds', -1, -1, 'Less borrowing helps, but growth still pushes up yields.', 'The same trade-off.'],
      ['Seat-priced software', -3, -3, 'Cheap AI undercuts seat pricing fastest.', 'The same, with better AI agents.'],
      ['IT services, outsourcing', -3, -3, 'Cheaper AI agents undercut labor rates sooner.', 'The same, with better AI agents.']]
  };
  const SIGNALS = [
    ['Claude-led share of Anthropic’s R&amp;D', '26% in Aug 2026, under 1% in Feb', '90%+ by mid-2027', '90%+ by mid-2028'],
    ['AI’s speed-up of AI research', '~1.5× (METR, preliminary)', '5×+ by mid-2027', '5×+ by mid-2028'],
    ['Research gain per step in model ability', '~9%, needs 15%', 'Over 15% in 1H27', 'Over 15% by 1H28'],
    ['OpenAI’s automated researcher', 'Target: March 2028', 'Early, by mid-2027', 'On time'],
    ['Training pauses for safety', 'OpenAI paused twice: 2 weeks in Aug, 11 days to 1 Oct', 'They stay short', 'A long pause or a treaty pushes takeoff here or later'],
    ['Supply and spending', 'Expected capex growth: 39%, then 10%', 'Nittobo’s 2027 plant sells out early', '2028 capex plans above +10%']
  ];
  const CAPEX = [['2024', 241], ['2025', 416], ['2026', 777], ['2027', 1080], ['2028', 1190]];
  const SNAP = { d: '27 Nov 2026', r: [['MU', 'Micron', -48.45, 3.71], ['000660.KS', 'SK hynix', -62.84, 3.1], ['005930.KS', 'Samsung', -52.18, 3.81]] };
  function memHtml() {                                              // live site rows; the saved copy falls back to its snapshot
    let I = null;
    try { I = typeof cvIndex === 'function' ? cvIndex() : null; } catch (e) { I = null; }
    const live = I ? SNAP.r.map(([s, n]) => { const r = I.get(s); return r && isFinite(r.from_52w_high) && isFinite(r.fwd_pe) && r.fwd_pe > 0 ? [s, n, r.from_52w_high, r.fwd_pe] : null; }).filter(Boolean) : [];
    const rows = live.length ? live : (typeof window !== 'undefined' && window.TKO_STATIC ? SNAP.r : []);
    if (!rows.length) return '';
    return `<div class="tko-mem"><div class="tko-mu"><span></span><span>From 52-week high</span><span>Forward P/E</span></div>${rows.map(r => `<div><span>${coLink([r[0], r[1]])}</span><span><span class="tko-tr"><i style="width:${Math.min(100, Math.abs(r[2])).toFixed(0)}%;background:var(--bear)"></i></span>${sg(Math.round(r[2]))}%</span><b>${r[3].toFixed(1)}×</b></div>`).join('')}<small>${live.length ? 'This site’s latest daily data.' : `At the ${SNAP.d} close.`}</small></div>`;
  }
  function mktHtml() {
    const Y = ys();
    const cx = CAPEX.map((c, i) => {
      const y = c[0] === '2027' ? 'a' : c[0] === '2028' ? 'b' : '', col = y && Y.includes(y) ? `var(--t${y})` : 'var(--tg)';
      return `<div><span>${c[1].toLocaleString('en-US')}</span><i style="height:${Math.round(c[1] / 1190 * 72)}px;background:${col}"></i><span>${c[0]}</span><small>${i ? `+${Math.round((c[1] / CAPEX[i - 1][1] - 1) * 100)}%` : '&nbsp;'}</small></div>`;
    }).join('');
    const card = { a: `<div class="tko-card"><b class="tko-lg">${key('a')}A memory downturn</b><div class="tko-mu">Low multiples suggest investors expect memory profits to fall. Takeoff in 2027 would keep memory short.</div>${memHtml()}</div>`,
      b: `<div class="tko-card"><b class="tko-lg">${key('b')}A spending slowdown in 2028</b><div class="tko-mu">Expected big-cloud capex, $B (Vanguard)</div><div class="tko-cx">${cx}</div></div>` };
    const press = MARKET[st.c].map(r => `<details><summary class="tko-d3"><span>${r[0]}${r[5] ? `<small>${r[5]}</small>` : ''}</span><span class="tko-dv">${Y.map(y => { const v = y === 'a' ? r[1] : r[2]; return `<i class="${two() ? y : 'one'}" style="background:var(--t${y});${v < 0 ? 'right' : 'left'}:50%;width:${v ? Math.abs(v) / 3 * 49 : 0.8}%"></i>`; }).join('')}</span><span class="tko-vl">${Y.map(y => sg(y === 'a' ? r[1] : r[2])).join(' · ')}<em aria-hidden="true">▾</em></span></summary>${why({ a: r[3], b: r[4] })}</details>`).join('');
    return `${lb('What takeoff would overturn')}<div class="tko-g2">${Y.map(y => card[y]).join('')}</div><div class="tko-cols"><div>${lb('Market pressure', lg() + '<span>−3 to +3. Tap for the reason.</span>')}${caseBar()}${press}</div>`
      + `<div>${lb('Signals: what each year needs')}<div class="tko-tw"><table class="tko-tb"><thead><tr><th>Signal</th><th>Now</th>${Y.map(y => `<th>${key(y)}${YN[y]} needs</th>`).join('')}</tr></thead><tbody>${SIGNALS.map(r => `<tr><td>${r[0]}</td><td class="tko-mu">${r[1]}</td>${Y.map(y => `<td>${r[y === 'a' ? 2 : 3]}</td>`).join('')}</tr>`).join('')}</tbody></table></div></div></div>`;
  }

  /* ---------- notes and sources ---------- */
  const L_ = {
    epoch: ['Epoch AI: AI computing capacity', 'https://epoch.ai/data-insights/ai-computing-capacity-additions-doubling'],
    agents: ['Epoch AI: capacity to run AI agents', 'https://epoch.ai/data-insights/agentic-inference-capacity-growth'],
    intern: ['OpenAI: research intern and 2028 target', 'https://openai.com/index/research-acceleration-view-inside-openai/'],
    mind: ['Jakub Pachocki: An Alien Mind', 'https://openai.com/index/an-alien-mind/'],
    loop: ['Anthropic: When AI builds itself', 'https://www.anthropic.com/institute/recursive-self-improvement'],
    index: ['Anthropic: R&amp;D automation index', 'https://www.anthropic.com/institute/measuring-pace-of-ai-development'],
    npr: ['NPR: slowdown calls', 'https://www.opb.org/article/2026/09/14/ai-development-trump-anthropic/'],
    capex: ['Vanguard: big-cloud capex', 'https://corporate.vanguard.com/etc.clientlibs/corporatesite/clientlibs/clientlib-site/resources/dwcharts/2dC6s-2.htm'],
    metr55: ['METR on Claude Opus 5.5', 'https://metr.org/blog/2026-09-22-claude-opus-5-5/'],
    econ: ['The Economics of Recursive Self-Improvement', 'https://arxiv.org/abs/2609.15802'],
    clarkA: ['Jack Clark, May 2026', 'https://jack-clark.net/2026/05/04/import-ai-455-automating-ai-research/'],
    clarkB: ['Jack Clark, October 2026', 'https://jack-clark.net/2026/10/12/import-ai-476-creativity-and-rsi-worse-than-china-open-weight-models-ai-goes-to-space/'],
    futures: ['AI Futures update, August 2026', 'https://www.lesswrong.com/posts/ZPSsmRH5oMwLPXys4/q2-5-2026-timelines-update-uplift-and-revenue'],
    ryan: ['Ryan Greenblatt, April 2026', 'https://www.lesswrong.com/posts/dKpC6wHFqDrGZwnah/ais-can-now-often-do-massive-easy-to-verify-swe-tasks-and-i'],
    metr: ['METR: time horizons', 'https://metr.org/time-horizons/'],
    eu: ['EU rule dates (Loyens &amp; Loeff)', 'https://www.loyensloeff.com/insights/news--events/news/eu-ai-act-key-amendments-adopted-under-digital-omnibus-package/'],
    nitto: ['Nittobo expansion (TechNews, in Chinese)', 'https://finance.technews.tw/2026/11/06/fiberglass-cloth-boom-nitto-boseki-raises-forecast-boosts-t-glass-expansion/'],
    tglass: ['Taiwan Glass outlook (Commercial Times, in Chinese)', 'https://www.ctee.com.tw/news/20260612701074-430503'],
    mlcc: ['TrendForce: MLCC lead times', 'https://trendforce.com/news/2026/08/18/news-mlcc-lead-times-diverge-as-high-end-products-stretch-to-5-10-months-on-ai-demand-tightness-may-extend-into-2027'],
    intel: ['Futurum on Intel’s third quarter', 'https://futurumgroup.com/?p=97382'],
    cpu: ['TrendForce: server CPUs in 2027', 'https://www.trendforce.com/presscenter/news/20261022-13279.html'],
    lite: ['Lumentum results', 'https://investor.lumentum.com/financial-news-releases/news-details/2026/Lumentum-Announces-First-Quarter-of-Fiscal-Year-2027-Financial-Results/default.aspx'],
    cohr: ['Futurum on Coherent', 'https://futurumgroup.com/?p=97623'],
    asml: ['ASML supply outlook', 'https://investinglive.com/stocks/asml-says-2027-and-2028-supply-will-fall-short-of-demand-as-q3-sales-hit-a-record/'],
    stx: ['Seagate supply agreements', 'https://www.blocksandfiles.com/disk/2026/10/29/seagate-hyperscalers-hot-for-hamr/5306231'],
    xfmr: ['Transformer lead times (pv magazine)', 'https://pv-magazine-usa.com/2026/05/11/u-s-transformer-market-faces-severe-supply-constraints-as-lead-times-extend-to-four-years/'],
    gev: ['GE Vernova results', 'https://www.gevernova.com/news/ge-vernova-reports-strong-third-quarter-2026-financial-performance'],
    gevb: ['Utility Dive on GE Vernova', 'https://www.utilitydive.com/news/ge-vernova-in-9b-deal-to-buy-high-voltage-manufacturer-as-gas-turbine-orde/873223/'],
    hbm: ['Samsung’s 2027 HBM (Korea Herald)', 'https://www.koreaherald.com/article/10919169'],
    mem: ['TrendForce: Micron’s outlook and new plants', 'https://www.trendforce.com/news/?p=64868'],
    pauseA: ['OpenAI: August pause', 'https://openai.com/index/pacing-model-development-cyber-capabilities/'],
    pauseB: ['OpenAI: September–October pause', 'https://openai.com/index/securing-our-frontier-model-training-environment/'],
    ai27: ['AI 2027 takeoff forecast', 'https://ai-2027.com/research/takeoff-forecast']
  };
  const NOTES = {
    cmp: [['Both cases assume takeoff on 1 July of that year. The chance is our estimate (see When).', 'Chips: Epoch AI says total AI computing capacity grew 2.6× in the year to mid-2026, and new additions are growing about 2.5× a year. Expected spending, with chips 30–40% better per dollar each year (our assumption), gives about 2×, so we use 2–2.5×.', 'Speed limit: a toy model where 20% of research waits on chips. The limit is 5×, and it rises with chip supply.', 'Capacity to run AI agents is Epoch AI’s modeled estimate for chips sold to date. It grew 4.6× from Q2 2025 to Q2 2026, and we assume that pace continues.', '“Short” means demand is above what suppliers can deliver. Stress scores are our judgment. China’s 2027 goal and the election dates are general knowledge; Taiwan’s date is expected, not official.'],
      ['epoch', 'agents', 'capex', 'intern', 'mind', 'loop', 'npr']],
    bas: [['OpenAI set its research-intern goal, defined it and measured it itself. Its target for an automated AI researcher is March 2028.', 'Anthropic’s index is a prototype. “Claude-led” means Claude can do most of a task from a high-level prompt while a person supervises. It isn’t full autonomy.', 'METR calls its 1.5× estimate highly experimental and preliminary, with perhaps a 30% chance that it’s 2×.', 'A step in model ability is one point on the Epoch Capabilities Index. The paper’s rough estimate is about 9% more AI research productivity per point since coding agents launched; 15% would meet its test for self-sustaining acceleration.'],
      ['loop', 'index', 'intern', 'metr55', 'econ']],
    whn: [['AGI here means AI at least matches top human experts at almost every mental task. That’s harder than automating AI research, so those two forecasts probably understate the odds of takeoff. They also assume no government slowdown.', 'The task-length chart starts from Claude Mythos Preview (April 2026): 3.1 h at 80% success, with a range of 1.6–6.6 h. That range moves each date by about 3–7 months.', 'METR’s doubling times are for 50% success; we apply them to the 80% line. METR says readings above 16 h are unreliable, and it stopped updating this page after 8 September 2026.', 'EU high-risk rules apply from 2 December 2027, and to AI safety components in regulated products from 2 August 2028. China’s 2027 goal and the election dates are general knowledge; Taiwan’s date is expected, not official.'],
      ['clarkA', 'clarkB', 'futures', 'ryan', 'metr', 'intern', 'eu', 'nitto', 'mem']],
    sup: [['The baseline is our reading of company reports and trade press up to 11 November 2026, checked again on 30 November. Some points rest on one trade-press report, and the 300mm wafer estimate has no public link.', 'High pull adds 2 levels of shortage and medium adds 1, until plants ordered at takeoff open. If chip demand drops, the same amounts come off for two years, starting when signed orders run out.', 'Lead times are our assumptions. So are order end dates marked that way.', 'The tests vary pull (1 or 2 levels) and relief dates (half a year either way), plus lead times or the end of signed orders. They don’t vary the takeoff date or how long demand stays down.', 'Suppliers are examples, not recommendations.'],
      ['nitto', 'tglass', 'mlcc', 'intel', 'cpu', 'lite', 'cohr', 'asml', 'stx', 'xfmr', 'gev', 'gevb', 'hbm', 'mem']],
    mkt: [['Expected spending is Vanguard’s chart, which has no as-of date. It labels 2026 as actual, although the year isn’t over.', 'Months for the two parts groups are averages from the supply model. Market scores are our judgment.', 'The 5× signal is AI 2027’s mark for a superhuman coder. The 9% and 15% figures come from the economics paper. The 90% level and all the dates are our own tripwires.', 'Stocks can fall long before supply loosens.'],
      ['capex', 'index', 'metr55', 'econ', 'ai27', 'intern', 'pauseA', 'pauseB', 'nitto']]
  };
  const notesHtml = () => {
    const [n, src] = NOTES[st.v];
    return `<details class="tko-nt"><summary>+ Notes and sources (${n.length + src.length})</summary><ul>${n.map(t => `<li>${t}</li>`).join('')}</ul><p>${src.map(k => `<a href="${L_[k][1]}" target="_blank" rel="noopener">${L_[k][0]}</a>`).join(' · ')}</p></details>`;
  };

  /* ---------- paint and events ---------- */
  const VIEWS = [['cmp', 'Compare', cmpHtml], ['bas', 'What it is', basHtml], ['when', 'When', whnHtml], ['sup', 'Supply layers', supHtml], ['mkt', 'Markets and signals', mktHtml]];
  NOTES.when = NOTES.whn;
  function shell() {
    const me = mine();
    return '<h4>AI takeoff: 2027 or 2028?</h4><p class="tko-def">AI takeoff is when AI does nearly all the research that builds the next AI, and people only approve it. Researchers call it recursive self-improvement.</p>'
      + '<div class="tko-bar" role="group" aria-label="Takeoff year"><span>Takeoff in</span><button type="button" class="cv-chip" data-tk-y="a">2027</button><button type="button" class="cv-chip" data-tk-y="b">2028</button><button type="button" class="cv-chip" data-tk-y="both">Side by side</button></div>'
      + `<div class="tko-g2 tko-head"></div><div class="tko-bar tko-views" role="group" aria-label="View">${VIEWS.map(v => `<button type="button" class="cv-chip" data-tk-v="${v[0]}">${v[1]}${me && v[0] === 'sup' ? '<i class="tko-dot" aria-label="includes the open company"></i>' : ''}</button>`).join('')}</div>`
      + '<div class="tko-body"></div><div class="tko-notes"></div><div class="tko-cap">Sources checked on 30 November 2026. Scenario analysis, not investment advice.</div>';
  }
  function draw() {
    if (!root) return;
    lastW = root.clientWidth;
    q('.tko-head').innerHTML = headHtml();
    q('.tko-body').innerHTML = VIEWS.find(v => v[0] === st.v)[2]();
    q('.tko-notes').innerHTML = notesHtml();
    root.querySelectorAll('[data-tk-y],[data-tk-v],[data-tk-c]').forEach(b => {
      const d = b.dataset, on = d.tkY ? d.tkY === st.y : d.tkV ? d.tkV === st.v : d.tkC === st.c;
      b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on));
    });
    if (st.v === 'bas') genDraw();
  }
  function openCo(e, sym) {                                         // a supplier opens on its Overview, not back on this board
    if (typeof CV !== 'object' || !CV || typeof cvGo !== 'function') return;
    e.preventDefault(); e.stopPropagation();
    if (CV.S && CV.S.symbol === sym && typeof cvSetSec === 'function') { cvSetSec('overview'); return; }
    CV.sec = 'overview';                                            // cvGo writes the new hash from CV.sec
    cvGo(sym);
  }
  function onClick(e) {
    const co = e.target.closest && e.target.closest('[data-cvgo]');
    if (co) { openCo(e, co.dataset.cvgo); return; }
    const b = e.target.closest && e.target.closest('[data-tk-y],[data-tk-v],[data-tk-c],[data-tk-g]');
    if (!b) return;
    const d = b.dataset;
    if (d.tkG) { st.g = +d.tkG; genDraw(); return; }
    const group = d.tkY ? `[data-tk-y="${d.tkY}"]` : d.tkV ? `[data-tk-v="${d.tkV}"]` : `[data-tk-c="${d.tkC}"]`;
    if (d.tkY) st.y = d.tkY; else if (d.tkV) st.v = d.tkV; else st.c = d.tkC;
    draw();
    const again = q(group); if (again && again !== document.activeElement) again.focus({ preventScroll: true });   // the demand chips are redrawn
  }
  function onMove(e) {
    const c = e.target.closest && e.target.closest('.tko-mc');
    if (!c) return;
    const r = c.getBoundingClientRect(), x = (e.clientX - r.left) / r.width * CW, t = T0 + (x - 50) / (CW - 70) * (T1 - T0);
    if (t < TS || t > T1) return;
    const l = q('.tko-mx'); l.style.display = ''; l.setAttribute('x1', x); l.setAttribute('x2', x);
    q('.tko-mr').textContent = new Date(t).toLocaleDateString('en-US', { month: 'short', year: 'numeric', timeZone: 'UTC' }) + ': '
      + PACE.map(p => { const h = hrs(t, p[0]); return `${h > 2000 ? 'over a work-year' : h < 40 ? h.toFixed(1) + ' h' : Math.round(h) + ' h'} (${p[1]})`; }).join(' · ');
  }
  function refit() {                                                // CV_BOARDS redraw and window resize: redraw only if the width really changed
    if (root && root.isConnected && root.clientWidth && Math.abs(root.clientWidth - lastW) > 60) draw();
  }
  function render(el, s) {                                          // CV_BOARDS render: an empty div and the open company (or null)
    if (!el) return;
    S = s || null;
    el.innerHTML = '<div class="tko"></div>';
    root = el.firstChild;
    root.innerHTML = shell();
    root.addEventListener('click', onClick);
    root.addEventListener('pointermove', onMove);
    root.addEventListener('input', e => { if (e.target.matches('.tko-sl input')) { st.g = +e.target.value; genDraw(); } });
    root.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.matches('.tko-co')) e.target.click(); });
    draw();
  }
  if (typeof window !== 'undefined') {
    window.tkoRender = render;
    window.CV_BOARDS = window.CV_BOARDS || [];
    if (!window.CV_BOARDS.some(b => b && b.id === 'takeoff')) window.CV_BOARDS.push({ id: 'takeoff', label: 'AI takeoff', order: 62, render, redraw: refit });
    let rz = 0;
    window.addEventListener('resize', () => { clearTimeout(rz); rz = setTimeout(refit, 160); });
  }
})();
