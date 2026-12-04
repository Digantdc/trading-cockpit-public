/* cvw_demo.js — localhost 3D lab: CVW.gridViews (web/chart_views.js) on two grids, the way wave-1 lanes will use it
   (lane p2-core, 2026-10-23). Treasury: tenor × week → yield (primary = heat map); vol: strike ÷ spot × expiry → IV
   (primary = smile curves). Data: data/yield_curve_us.json, data/vol_surfaces.json (pipeline/build_lab3d.py). */
(function () {
  'use strict';
  const $ = id => document.getElementById(id);
  const yr = d => { const t = new Date(d + 'T00:00:00Z'); return t.getUTCFullYear() + (t - Date.UTC(t.getUTCFullYear(), 0, 1)) / 31557600000; };
  const fin = v => typeof v === 'number' && isFinite(v);
  function ust(j) {
    const x = j.weeks.map(yr), y = j.tenors, z = y.map((_, it) => j.y.map(row => (fin(row[it]) ? row[it] : null)));
    const y0 = Math.ceil(x[0]), y1 = Math.floor(x[x.length - 1]), yt = [];
    for (let v = y0; v <= y1; v++) if ((v - y0) % 2 === 0 || v === y1) yt.push(v);
    const grid = { x, y, z, xLabel: 'Week', yLabel: 'Tenor', zLabel: 'Yield %', xFmt: v => String(Math.round(v)), yFmt: v => v + 'Y', zFmt: v => v.toFixed(2) };
    CVW.gridViews($('cvwUst'), { id: 'lab-ust', grid, primary: 'heat', labels: { curves: 'Lines' },
      curves: { by: 'row', hTicks: yt, height: 260, lineName: v => v + 'Y',
        tip: d => `${d.line}Y · week of ${j.weeks[x.indexOf(d.x)] || ''}<br><b>${d.z.toFixed(2)}%</b>` },
      heat: { xTicks: yt, rowHeight: 26, tip: d => `${d.y}Y · week of ${j.weeks[x.indexOf(d.x)] || ''}<br><b>${d.z.toFixed(2)}%</b>` },
      surface: { mesh: false, xTicks: yt, height: 340 } });
    $('cvwUstNote').textContent = `${j.weeks.length} weeks × ${y.length} tenors, as of ${j.as_of}. Primary = heat map (the lab's best 2D); Lines = one line per tenor through time; 3D = the same grid as a surface.`;
  }
  function vol(j, sym) {
    const N = j.names[sym]; if (!N) return;
    const grid = { x: j.m, y: N.dte, z: N.iv, xLabel: 'Strike ÷ spot', yLabel: 'Days to expiry', zLabel: 'IV %',
      xFmt: v => v.toFixed(2), yFmt: v => String(v), zFmt: v => v.toFixed(1),
      points: (N.pts || []).map(p => ({ x: p[0], y: p[1], z: p[2] })) };
    CVW.gridViews($('cvwVol'), { id: 'lab-vol', grid, primary: 'curves', labels: { curves: 'Smiles' },
      curves: { by: 'row', lineName: (d, i) => `${d}d`, ref: [{ axis: 'h', v: 1, label: 'spot' }], height: 260 },
      surface: { yScale: 'sqrt' } });
    $('cvwVolNote').textContent = `${sym}: ${N.dte.length} expiries, data ${j.as_of}. Primary = smile curves; Heat map and 3D one click away.`;
  }
  Promise.all([fetch('data/yield_curve_us.json').then(r => r.json()), fetch('data/vol_surfaces.json').then(r => r.json())])
    .then(([u, v]) => { ust(u); vol(v, v.names.AAPL ? 'AAPL' : Object.keys(v.names)[0]); })
    .catch(e => { console.error('cvw demo', e); $('cvwUstNote').textContent = 'Data could not be loaded: ' + e; });
})();
