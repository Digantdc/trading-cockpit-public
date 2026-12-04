/* surface3d.js — zero-dependency 3D charts for the Cockpit (public since 2026-10-23, moved out of web/lab3d/; the 3D lab page
   web/lab3d/index.html loads this file as ../surface3d.js — single source of truth). Owner: main session (perspective + peer plane added 2026-10-23); built by lane p2-core.
   ONE global: S3D. Canvas 2D, orthographic projection, painter's algorithm — no WebGL, no library.
     S3D.surface(el, o)  z = f(x, y) on a grid: o.x[], o.y[], o.z[iy][ix] (null = no data; never invented),
                         o.points[{x,y,z}] = measured quotes drawn as dots, o.diverging (colour centred on o.zCenter ?? 0)
     S3D.scatter(el, o)  labelled points: o.pts[{x,y,z,label,self}], o.color(p) → css colour (optional)
   Shared options: o.xLabel/yLabel/zLabel, o.xFmt/yFmt/zFmt, o.xScale/yScale ('lin'|'sqrt'|'log'), o.xTicks/yTicks/zTicks,
   o.zRange [lo,hi], o.height, o.aspect [x,y,z box], o.view ('iso'|'front'|'side'|'top'), o.views (allowed presets; a single
   entry locks the chart: no buttons, no drag), o.viewNames {iso,front,side,top} (button labels), o.tip(d) → html,
   o.bar false = no preset-button row (drag / double-click still work; a small "drag to rotate" hint sits in the corner) —
   CVW.surface (chart_views.js) uses this so a chart keeps ONE line of view chips.
   Drag rotates; ctrl/⌘ + wheel (trackpad pinch) zooms; double-click resets. In an edge-on preset (front / side) the surface
   is drawn as one line per row / column, coloured by the hidden axis — the 2D slices live inside the 3D chart.
   Colours are the page's CSS tokens, re-read when data-theme / data-skin changes.
   o.camera {az, el, zoom} = start angle in degrees (keeps a reader's rotation across redraws; camera() reads it back).
   Grid rows / columns with no neighbouring row are drawn as lines, lone nodes as dots — partial grids never vanish.
   o.mesh false = no quad outlines (dense grids); o.overlapPx = marker overlap radius for overlap() (default 5).
   Returns { view(name|{az,el}), occlusion(name?), misread(name?), overlap(name?), redraw(), camera(), destroy() }:
     overlap()   — scatter: markers whose centre lies under a nearer marker (share of points); surface: = occlusion();
     occlusion() — surface grid nodes hidden behind the surface at that angle (share of all nodes; .list = the hidden {x,y,z});
     misread()   — point pairs whose on-screen order contradicts their true order on an axis (what a reader gets wrong
                   without rotating); pairs closer than 10% of an axis's range are not counted on that axis.
   BEST ANGLE (2026-10-24): every chart with more than one view opens at its own most readable angle ('best', listed first;
   it replaces 'iso' and takes its label); o.autoView false keeps the old fixed angle; o.bestView {az,el} supplies one;
   o.onView(cur) reports view changes (null = rotated by hand); handle.best() → {az, el, cost, std, parts, stdParts, ms}
   (parts = what the best angle costs: mis / hidden / self / edge — stdParts the same at −38°/26°; ms = search time) /
   handle.current(). A camera passed in o.camera that sits at the best angle (e.g. only zoomed) still reports 'best'.
   At the best angle X runs left to right, mostly across, and Y never stacks on the height axis — the reader rules are
   under "the BEST ANGLE" below. A scatter seen with Y receding to the left draws its height ticks on the right.
   Perspective (main session, 2026-10-23, owner: "use perspective camera and plane fit"): o.fov = camera angle in degrees
   (scatter default 40, surface default 0 = orthographic); the box's bounding sphere fills that angle, so 40° draws the
   nearest corner ~2× the farthest. Perspective fades out toward the flat presets (elevation 0° / 90°) so Front, Side and
   Top stay true 2D readings.
   Peer plane (scatter): o.plane true fits z = a + b·x + c·y by least squares over the plotted points (in the axes' plotted
   scale), refits once without points more than 3.5 robust SDs off, and draws it as a translucent sheet clipped to the box.
   o.residuals 'self' (default with a plane) | 'all' | 'none' draws the line from a point to the plane; the subject (self)
   gets a ring. The plane is fitted on the PEERS only (self excluded; ≥ 5 peers; robust refit only from 10 peers).
   plane() → {a,b,c,r2,n,nAll,sd (typical peer gap),self:{x,y,z,zhat,resid,outside,outX,outY}|null} (null when < 5 points). It is a peer trend, not a
   fair value: callers word a residual as "above / below the peer plane", never upside.
   o.shadows true = faint projections of each point on the two back walls (drop lines to the floor are always drawn). */
(function () {
  'use strict';
  const D = Math.PI / 180;
  const VIR = [[68, 1, 84], [71, 44, 122], [59, 81, 139], [44, 113, 142], [33, 144, 141], [39, 173, 129], [92, 200, 99], [170, 220, 50], [253, 231, 37]];
  const PRESET = { iso: { az: -38, el: 26 }, front: { az: 0, el: 0 }, side: { az: -90, el: 0 }, top: { az: 0, el: 90 } };
  const SANS = '-apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,sans-serif';
  const MONO = 'ui-monospace,SFMono-Regular,"SF Mono",Menlo,monospace';
  const CSS = `
.s3d-box{position:relative;min-width:0}
.s3d-bar{display:flex;gap:4px;align-items:center;flex-wrap:wrap;margin:0 0 4px;font:11px ${SANS}}
.s3d-bar button{font:inherit;padding:2px 9px;border:1px solid var(--border,#d5dbe3);background:var(--panel,#fff);color:var(--muted,#6b7685);border-radius:11px;cursor:pointer}
.s3d-bar button.on{color:var(--accent,#2f6fde);border-color:var(--accent,#2f6fde);font-weight:600}
.s3d-hint{color:var(--muted,#6b7685);margin-left:4px}
.s3d-hint2{position:absolute;right:4px;top:0;font:10.5px ${SANS};color:var(--muted,#6b7685);pointer-events:none}
.s3d-cv{display:block;width:100%;cursor:grab;touch-action:pan-y}
.s3d-cv.s3d-lock{cursor:default}
.s3d-cv.s3d-drag{cursor:grabbing}
.s3d-tip{display:none;position:absolute;pointer-events:none;background:var(--panel,#fff);color:var(--text,#1f2a37);border:1px solid var(--border,#d5dbe3);
  border-radius:6px;padding:5px 8px;font:11px/1.45 ${SANS};z-index:40;box-shadow:0 6px 20px rgba(0,0,0,.16);white-space:nowrap;font-variant-numeric:tabular-nums}`;
  function injectCSS() {
    if (document.getElementById('s3d-css')) return;
    const s = document.createElement('style'); s.id = 's3d-css'; s.textContent = CSS; document.head.appendChild(s);
  }

  let pc;
  function rgbOf(s, fb) {
    pc = pc || document.createElement('canvas').getContext('2d');
    pc.fillStyle = fb; pc.fillStyle = (s || '').trim() || fb;
    const v = pc.fillStyle;
    if (v[0] === '#') return [1, 3, 5].map(i => parseInt(v.slice(i, i + 2), 16));
    const m = v.match(/[\d.]+/g); return m ? [+m[0], +m[1], +m[2]] : [128, 128, 128];
  }
  function tokens(el) {
    const cs = getComputedStyle(el), g = n => (cs.getPropertyValue(n) || '').trim();
    const panel = rgbOf(g('--panel'), '#ffffff');
    const dark = panel[0] * 0.299 + panel[1] * 0.587 + panel[2] * 0.114 < 128;
    return {
      // --cvw-line / --cvw-grid: set by the Bonds / Nation glue CSS (their skins own the Cockpit names); unset here.
      // --bull / --bear fall back to the siblings' --green / --red, which Classic on those sites does not alias (2026-11-21)
      text: g('--text') || '#1f2a37', muted: g('--muted') || '#6b7685',
      grid: g('--cvw-grid') || g('--row-border') || g('--border') || g('--line') || '#e3e7ee',
      border: g('--cvw-line') || g('--border') || g('--line') || '#d5dbe3', accent: g('--accent') || '#2f6fde', accentRGB: rgbOf(g('--accent'), '#2f6fde'),
      bull: rgbOf(g('--bull') || g('--green'), '#1a9a5b'), bear: rgbOf(g('--bear') || g('--red'), '#d0453a'), panel, dark,
      mid: lerp3(panel, [128, 128, 128], dark ? 0.35 : 0.3),
    };
  }
  function lerp3(a, b, f) { return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f]; }
  function viridis(t) {
    t = Math.max(0, Math.min(1, t)); const n = VIR.length - 1, i = Math.min(n - 1, Math.floor(t * n));
    return lerp3(VIR[i], VIR[i + 1], t * n - i);
  }
  function diverge(t, T) {
    t = Math.max(0, Math.min(1, t));
    return t < 0.5 ? lerp3(T.bear, T.mid, t / 0.5) : lerp3(T.mid, T.bull, (t - 0.5) / 0.5);
  }
  const rgba = (c, a, k) => {
    k = k || 1; const q = x => Math.round(Math.max(0, Math.min(255, x * k)));
    return `rgba(${q(c[0])},${q(c[1])},${q(c[2])},${a === undefined ? 1 : a})`;
  };
  function nice(lo, hi, n) {
    if (!(hi > lo)) return [lo];
    const raw = (hi - lo) / Math.max(1, n), p = Math.pow(10, Math.floor(Math.log10(raw))), m = raw / p;
    const st = p * (m < 1.5 ? 1 : m < 3 ? 2 : m < 7 ? 5 : 10), out = [];
    for (let v = Math.ceil(lo / st - 1e-9) * st; v <= hi + st * 1e-9; v += st) out.push(Math.abs(v) < st * 1e-9 ? 0 : +v.toPrecision(12));
    return out;
  }
  const fmt0 = v => (Math.abs(v) >= 100 ? v.toFixed(0) : Math.abs(v) >= 10 ? v.toFixed(1) : String(+v.toFixed(2)));
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const fin = v => v !== null && v !== undefined && isFinite(v);
  const TF = { lin: v => v, sqrt: v => Math.sqrt(Math.max(0, v)), log: v => Math.log(Math.max(1e-9, v)) };

  function chart(el, o, kind) {
    injectCSS();
    el.innerHTML = ''; el.classList.add('s3d-box');
    const names = Object.assign({ iso: '3D', front: 'Front', side: 'Side', top: 'Top' }, o.viewNames || {});
    names.best = (o.viewNames && (o.viewNames.best || o.viewNames.iso)) || '3D';
    const raw = (o.views || ['iso', 'front', 'side', 'top']).filter(k => (PRESET[k] || k === 'best') && names[k]);
    const AUTO = o.autoView !== false && raw.length > 1;   // a chart locked to one view keeps it
    const allowed = AUTO ? ['best', ...raw.filter(k => k !== 'best' && k !== 'iso')] : raw.filter(k => k !== 'best');
    const locked = allowed.length <= 1;
    const bar = document.createElement('div'); bar.className = 's3d-bar';
    if (!locked && o.bar !== false) {
      bar.innerHTML = allowed.map(k => `<button type="button" data-v="${k}">${esc(names[k])}</button>`).join('') +
        '<span class="s3d-hint">drag to rotate · double-click resets</span>';
      el.appendChild(bar);
    } else if (!locked) {
      const h = document.createElement('span'); h.className = 's3d-hint2'; h.textContent = 'drag to rotate · double-click resets';
      el.appendChild(h);
    }
    const cv = document.createElement('canvas'); cv.className = 's3d-cv' + (locked ? ' s3d-lock' : '');
    const tip = document.createElement('div'); tip.className = 's3d-tip';
    el.append(cv, tip);
    const ctx = cv.getContext('2d');
    const H = o.height || 340;
    const A = o.aspect || (kind === 'surface' ? [1, 1, 0.62] : [1, 1, 0.8]);
    const hx = A[0] / 2, hy = A[1] / 2, hz = A[2] / 2;
    const xF = o.xFmt || fmt0, yF = o.yFmt || fmt0, zF = o.zFmt || fmt0;
    const xL = o.xLabel || 'x', yL = o.yLabel || 'y', zL = o.zLabel || 'z';
    let T = tokens(el), W = 0, zoom = 1, hover = null, cand = [], anim = 0;
    let cur = o.view && (PRESET[o.view] || o.view === 'best') && allowed.includes(o.view) ? o.view : (allowed[0] || 'iso');
    let az = PRESET[cur === 'best' ? 'iso' : cur].az * D, elv = PRESET[cur === 'best' ? 'iso' : cur].el * D;
    const CAMERA = !!(o.camera && isFinite(o.camera.az) && isFinite(o.camera.el));
    let camBest = false;   // a camera on a chart that opens at 'best': still 'best' when it sits at the best angle (checked below)
    if (CAMERA) {   // keep a reader's angle across redraws of the same chart
      az = o.camera.az * D; elv = Math.max(0, Math.min(90, o.camera.el)) * D; zoom = o.camera.zoom > 0 ? o.camera.zoom : 1;
      const pz = cur === 'best' ? null : PRESET[cur];
      camBest = cur === 'best';
      if (!pz || Math.abs(pz.az - o.camera.az) > 0.5 || Math.abs(pz.el - o.camera.el) > 0.5) cur = null;
    }

    /* ---- data and axis ranges ---- */
    const xs = kind === 'surface' ? o.x.slice() : (o.pts || []).map(p => p.x);
    const ys = kind === 'surface' ? o.y.slice() : (o.pts || []).map(p => p.y);
    const grid = kind === 'surface' ? o.z : null;
    const pts = kind === 'surface' ? (o.points || []).filter(p => fin(p.x) && fin(p.y) && fin(p.z))
      : (o.pts || []).filter(p => fin(p.x) && fin(p.y) && fin(p.z));
    const zsAll = kind === 'surface' ? [].concat(...grid.map(r => r.filter(fin))) : pts.map(p => p.z);
    const mm = a => { const f = a.filter(fin); return f.length ? [Math.min(...f), Math.max(...f)] : [0, 1]; };
    let [xlo, xhi] = mm(kind === 'surface' ? xs : pts.map(p => p.x));
    let [ylo, yhi] = mm(kind === 'surface' ? ys : pts.map(p => p.y));
    let [zlo, zhi] = o.zRange || mm(zsAll);
    if (kind === 'scatter') {
      const pad = (lo, hi) => { const s = (hi - lo) || Math.abs(hi) || 1; return [lo - s * 0.06, hi + s * 0.06]; };
      [xlo, xhi] = pad(xlo, xhi); [ylo, yhi] = pad(ylo, yhi); if (!o.zRange) [zlo, zhi] = pad(zlo, zhi);
    }
    const zc = o.zCenter === undefined ? 0 : o.zCenter;
    if (o.diverging && !o.zRange) { const m = Math.max(Math.abs(zlo - zc), Math.abs(zhi - zc)) || 1; zlo = zc - m; zhi = zc + m; }
    const posOK = a => a.filter(fin).every(v => v > 0);   // a log axis with a value <= 0 falls back to linear
    const tx = (o.xScale === 'log' && !posOK(xs)) ? TF.lin : (TF[o.xScale] || TF.lin);
    const ty = (o.yScale === 'log' && !posOK(ys)) ? TF.lin : (TF[o.yScale] || TF.lin);
    const norm = (v, lo, hi, f, h) => { const a = f(lo), b = f(hi); return b > a ? ((f(v) - a) / (b - a) - 0.5) * 2 * h : 0; };
    const NX = v => norm(v, xlo, xhi, tx, hx), NY = v => norm(v, ylo, yhi, ty, hy);
    const NZ = v => norm(Math.max(zlo, Math.min(zhi, v)), zlo, zhi, TF.lin, hz);
    const zT = v => (zhi > zlo ? (v - zlo) / (zhi - zlo) : 0.5);
    const ramp = t => viridis(T.dark ? 0.15 + 0.85 * t : t);
    const lineRamp = t => viridis(T.dark ? 0.2 + 0.8 * t : 0.88 * t);
    const zCol = v => (o.diverging ? diverge(zT(v), T) : ramp(zT(v)));
    const FOV = Math.max(0, Math.min(80, o.fov === undefined ? (kind === 'scatter' ? 40 : 0) : +o.fov || 0));
    const RAD = Math.hypot(hx, hy, hz), DCAM = FOV > 0 ? RAD / Math.sin(FOV * D / 2) : 0;
    /* when Y recedes to the LEFT its tick labels run up the left side, so the height ticks move to the right edge
       (sin 2·az > 0 ⇔ the nearer end of X is on the left of the screen); a surface makes room for them before its colour bar */
    const zTicksRight = () => Math.sin(2 * az) > 0;
    let ZRW = 0;   // surface + height ticks on the right: the room they take between the box and the colour bar

    /* ---- peer plane: z = a + b·X + c·Y in plotted space (X = tx(x), Y = ty(y)) ---- */
    function fitPlane(ps) {
      const ols = rows => {
        const n = rows.length; if (n < 5) return null;
        let mx = 0, my = 0, mz = 0; rows.forEach(p => { mx += p.X; my += p.Y; mz += p.z; }); mx /= n; my /= n; mz /= n;
        let sxx = 0, syy = 0, sxy = 0, sxz = 0, syz = 0, szz = 0;
        rows.forEach(p => { const a = p.X - mx, b = p.Y - my, c = p.z - mz; sxx += a * a; syy += b * b; sxy += a * b; sxz += a * c; syz += b * c; szz += c * c; });
        const det = sxx * syy - sxy * sxy; if (!(Math.abs(det) > 1e-12 * (sxx * syy || 1)) || !(szz > 0)) return null;
        const b = (sxz * syy - syz * sxy) / det, c = (syz * sxx - sxz * sxy) / det, a = mz - b * mx - c * my;
        let ssr = 0; rows.forEach(p => { const e = p.z - (a + b * p.X + c * p.Y); ssr += e * e; });
        return { a, b, c, r2: 1 - ssr / szz, n, sd: n > 3 ? Math.sqrt(ssr / (n - 3)) : null };
      };
      // the plane is the PEERS' trend: the subject (self) never shapes it — with few peers it could otherwise fit itself
      // (audit 2026-10-24: 601138.SS, 7 points, R² 0.998 set by the company's own outlying x)
      const all = ps.map(p => ({ p, X: tx(p.x), Y: ty(p.y), z: p.z })).filter(r => fin(r.X) && fin(r.Y));
      const rows = all.filter(r => !r.p.self);
      if (rows.length < 5) return null;
      let f = ols(rows); if (!f) return null;
      if (rows.length >= 10) {   // one robust refit, only when there are enough peers to spare some
        const res = rows.map(r => r.z - (f.a + f.b * r.X + f.c * r.Y)), ab = res.map(Math.abs).sort((u, v) => u - v);
        const mad = 1.4826 * ab[Math.floor(ab.length / 2)];
        if (mad > 0) { const keep = rows.filter((r, i) => Math.abs(res[i]) <= 3.5 * mad); if (keep.length >= 5 && keep.length < rows.length) f = ols(keep) || f; }
      }
      const me = all.find(r => r.p.self), zh = r => f.a + f.b * r.X + f.c * r.Y;
      const rng = k => [Math.min(...rows.map(r => r[k])), Math.max(...rows.map(r => r[k]))];
      const [x0, x1] = rng('X'), [y0, y1] = rng('Y');
      return Object.assign(f, { nAll: rows.length, zhat: (x, y) => f.a + f.b * tx(x) + f.c * ty(y),
        self: me ? { x: me.p.x, y: me.p.y, z: me.p.z, zhat: zh(me), resid: me.p.z - zh(me),
          outside: me.X < x0 || me.X > x1 || me.Y < y0 || me.Y > y1, outX: me.X < x0 || me.X > x1, outY: me.Y < y0 || me.Y > y1 } : null });
    }
    const PL = kind === 'scatter' && o.plane ? fitPlane(pts) : null;
    const RES = o.residuals || 'self';

    /* ---- projection: rotate about the vertical, tilt by elevation, fit the box to the plot area ---- */
    let PADL = 58, PADR = kind === 'surface' ? 78 : 22;
    const PADT = 14, PADB = 40;
    const pads = () => {
      const nar = (W || 600) < 480; PADL = nar ? 42 : 58; PADR = kind === 'surface' ? (nar ? 60 : 78) : (nar ? 12 : 22); ZRW = 0;
      if (kind === 'scatter' && zTicksRight()) { const t = PADL; PADL = PADR; PADR = t; }   // height ticks on the right: room moves with them
      if (kind === 'surface') {   // the colour bar's tick labels get the room they need (phones clipped them, 2026-10-24)
        ctx.font = '10px ' + MONO;
        const lab = [].concat((o.zTicks || nice(zlo, zhi, 4)).map(zF), (o.yTicks || nice(ylo, yhi, 5)).map(yF), (o.xTicks || nice(xlo, xhi, 5)).map(xF));
        const w = Math.max(0, ...lab.map(t => ctx.measureText(String(t)).width));
        PADR = Math.max(PADR, Math.ceil(22 + 10 + 4 + w + 4));
        if (zTicksRight()) { ZRW = Math.ceil(10 + Math.max(0, ...(o.zTicks || nice(zlo, zhi, 4)).map(v => ctx.measureText(String(zF(v))).width))); PADR += ZRW; }
      }
    };
    function frame() {
      const ca = Math.cos(az), sa = Math.sin(az), ce = Math.cos(elv), se = Math.sin(elv);
      const pw = DCAM > 0 ? Math.min(1, elv / (12 * D)) * Math.min(1, (90 * D - elv) / (12 * D)) : 0;   // flat presets stay flat
      const pr = (u, v, w) => {
        const x1 = u * ca - v * sa, y1 = u * sa + v * ca, up = w * ce + y1 * se, dep = y1 * ce - w * se;
        const f = pw > 0 ? 1 + pw * (DCAM / (DCAM + dep) - 1) : 1;
        return [x1 * f, up * f, dep];
      };
      let a = 1e9, b = -1e9, c = 1e9, d = -1e9;
      for (const u of [-hx, hx]) for (const v of [-hy, hy]) for (const w of [-hz, hz]) {
        const p = pr(u, v, w); a = Math.min(a, p[0]); b = Math.max(b, p[0]); c = Math.min(c, p[1]); d = Math.max(d, p[1]);
      }
      const pwid = Math.max(40, (W || 600) - PADL - PADR), ph = Math.max(40, H - PADT - PADB);
      const s = Math.min(pwid / Math.max(1e-6, b - a), ph / Math.max(1e-6, d - c)) * zoom;
      const ox = PADL + pwid / 2 - ((a + b) / 2) * s, oy = PADT + ph / 2 + ((c + d) / 2) * s;
      return { P: (u, v, w) => { const p = pr(u, v, w); return [ox + p[0] * s, oy - p[1] * s, p[2]]; }, ca, sa };
    }
    function nodes(P) {   // surface grid nodes projected; null where the grid has no value
      return grid.map((row, iy) => row.map((z, ix) => {
        if (!fin(z) || !fin(xs[ix]) || !fin(ys[iy])) return null;
        const q = P(NX(xs[ix]), NY(ys[iy]), NZ(z));
        return { x: xs[ix], y: ys[iy], z, ix, iy, sx: q[0], sy: q[1], d: q[2] };
      }));
    }
    function quadsOf(V) {
      const out = [];
      for (let iy = 0; iy < V.length - 1; iy++) for (let ix = 0; ix < V[iy].length - 1; ix++) {
        const a = V[iy][ix], b = V[iy][ix + 1], c = V[iy + 1][ix + 1], d = V[iy + 1][ix];
        if (a && b && c && d) out.push({ k: [a, b, c, d], d: (a.d + b.d + c.d + d.d) / 4, z: (a.z + b.z + c.z + d.z) / 4 });
      }
      return out;
    }
    const scatterPts = P => pts.map(p => {
      const u = NX(p.x), v = NY(p.y), w = NZ(p.z), q = P(u, v, w), f = P(u, v, -hz);
      return { p, x: p.x, y: p.y, z: p.z, sx: q[0], sy: q[1], d: q[2], fx: f[0], fy: f[1] };
    });

    /* ---- drawing ---- */
    function draw() {
      W = el.clientWidth || W || 600; pads();
      const dpr = window.devicePixelRatio || 1;
      const cw = Math.round(W * dpr), chh = Math.round(H * dpr);   // resizing a canvas every frame was the drag stutter
      if (cv.width !== cw || cv.height !== chh) { cv.width = cw; cv.height = chh; cv.style.height = H + 'px'; }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
      const F = frame(), P = F.P;
      const edgeOn = kind === 'surface' && elv < 4 * D && (Math.abs(F.sa) < 0.07 || Math.abs(F.ca) < 0.07);
      const rowsMode = edgeOn && Math.abs(F.sa) < 0.07;      // looking along y: one curve per y row
      const uw = P(hx, 0, 0)[2] >= P(-hx, 0, 0)[2] ? hx : -hx, vw = P(0, hy, 0)[2] > P(0, -hy, 0)[2] ? hy : -hy;
      const uf = -uw, vf = -vw;   // x ends level with the camera (top / front views): uw = +x, so y labels sit on the left, clear of the colour bar
      const xt = (o.xTicks || nice(xlo, xhi, 5)).filter(v => v >= xlo - 1e-9 && v <= xhi + 1e-9);
      const yt = (o.yTicks || nice(ylo, yhi, 5)).filter(v => v >= ylo - 1e-9 && v <= yhi + 1e-9);
      const zt = (o.zTicks || nice(zlo, zhi, 4)).filter(v => v >= zlo - 1e-9 && v <= zhi + 1e-9);
      const seg = (p, q) => { ctx.beginPath(); ctx.moveTo(p[0], p[1]); ctx.lineTo(q[0], q[1]); ctx.stroke(); };
      const len = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1]);

      // back panes: floor + the two walls farther from the camera, gridded at the ticks
      ctx.lineWidth = 1; ctx.strokeStyle = T.grid;
      xt.forEach(x => { const u = NX(x); seg(P(u, -hy, -hz), P(u, hy, -hz)); seg(P(u, vw, -hz), P(u, vw, hz)); });
      yt.forEach(y => { const v = NY(y); seg(P(-hx, v, -hz), P(hx, v, -hz)); seg(P(uw, v, -hz), P(uw, v, hz)); });
      zt.forEach(z => { const w = NZ(z); seg(P(uw, -hy, w), P(uw, hy, w)); seg(P(-hx, vw, w), P(hx, vw, w)); });
      ctx.strokeStyle = T.border;
      [[[-hx, -hy], [hx, -hy]], [[hx, -hy], [hx, hy]], [[hx, hy], [-hx, hy]], [[-hx, hy], [-hx, -hy]]]
        .forEach(([p, q]) => seg(P(p[0], p[1], -hz), P(q[0], q[1], -hz)));
      seg(P(uw, vw, -hz), P(uw, vw, hz));

      cand = [];
      if (kind === 'surface') {
        const V = nodes(P);
        V.forEach(r => r.forEach(n => n && cand.push(n)));
        if (edgeOn) {
          const n = rowsMode ? V.length : (V[0] || []).length;
          const lines = [];
          for (let i = 0; i < n; i++) {
            const seq = rowsMode ? V[i] : V.map(r => r[i]);
            const val = rowsMode ? ys[i] : xs[i];
            const t = rowsMode ? (ty(val) - ty(ylo)) / ((ty(yhi) - ty(ylo)) || 1) : (tx(val) - tx(xlo)) / ((tx(xhi) - tx(xlo)) || 1);
            const dd = rowsMode ? P(0, NY(val), 0)[2] : P(NX(val), 0, 0)[2];
            lines.push({ seq, t: n === 1 ? 0.5 : t, dd });
          }
          lines.sort((a, b) => b.dd - a.dd).forEach(L => {
            ctx.strokeStyle = rgba(lineRamp(L.t), 1); ctx.lineWidth = 1.7; ctx.beginPath();
            let on = false;
            L.seq.forEach(q => { if (!q) { on = false; return; } if (on) ctx.lineTo(q.sx, q.sy); else { ctx.moveTo(q.sx, q.sy); on = true; } });
            ctx.stroke();
          });
          pts.forEach(p => {
            const q = P(NX(p.x), NY(p.y), NZ(p.z)), t = rowsMode ? (ty(p.y) - ty(ylo)) / ((ty(yhi) - ty(ylo)) || 1) : (tx(p.x) - tx(xlo)) / ((tx(xhi) - tx(xlo)) || 1);
            ctx.fillStyle = rgba(lineRamp(n === 1 ? 0.5 : t), 0.85); ctx.beginPath(); ctx.arc(q[0], q[1], 2, 0, 7); ctx.fill();
          });
          colourBar(rowsMode ? yL : xL, rowsMode ? ylo : xlo, rowsMode ? yhi : xhi, rowsMode ? yF : xF, t => lineRamp(t),
            rowsMode ? ty : tx, rowsMode ? (o.yTicks || null) : (o.xTicks || null));
        } else {
          const items = quadsOf(V).map(q => ({ t: 'q', ...q }));
          const inQ = new Set(), q1 = (iy, ix) => !!(V[iy] && V[iy + 1] && V[iy][ix] && V[iy][ix + 1] && V[iy + 1][ix] && V[iy + 1][ix + 1]);
          for (let iy = 0; iy < V.length; iy++) for (let ix = 0; ix < V[iy].length; ix++) {
            const a = V[iy][ix]; if (!a) continue;
            const used = q1(iy, ix) || q1(iy - 1, ix) || q1(iy, ix - 1) || q1(iy - 1, ix - 1);
            const rb = V[iy][ix + 1], cb = V[iy + 1] && V[iy + 1][ix];
            if (rb && !q1(iy, ix) && !q1(iy - 1, ix)) { items.push({ t: 's', a, b: rb, d: (a.d + rb.d) / 2, z: (a.z + rb.z) / 2 }); inQ.add(a); inQ.add(rb); }
            if (cb && !q1(iy, ix) && !q1(iy, ix - 1)) { items.push({ t: 's', a, b: cb, d: (a.d + cb.d) / 2, z: (a.z + cb.z) / 2 }); inQ.add(a); inQ.add(cb); }
            if (used) inQ.add(a);
          }
          V.forEach(r => r.forEach(a => { if (a && !inQ.has(a)) items.push({ t: 'n', a, d: a.d, z: a.z }); }));
          pts.forEach(p => {
            if (p.x < xlo || p.x > xhi || p.y < ylo || p.y > yhi || p.z < zlo || p.z > zhi) return;
            const q = P(NX(p.x), NY(p.y), NZ(p.z)), it = { t: 'p', sx: q[0], sy: q[1], d: q[2] - 0.002, x: p.x, y: p.y, z: p.z, measured: true, p };
            items.push(it); cand.push(it);
          });
          items.sort((a, b) => b.d - a.d);
          const Lv = [-0.35, -0.55, 0.76], mesh = T.dark ? 'rgba(0,0,0,.34)' : 'rgba(255,255,255,.38)';
          ctx.lineJoin = 'round';
          items.forEach(it => {
            if (it.t === 'p') {
              ctx.fillStyle = T.dark ? 'rgba(255,255,255,.9)' : 'rgba(20,24,30,.78)';
              ctx.beginPath(); ctx.arc(it.sx, it.sy, 1.9, 0, 7); ctx.fill(); return;
            }
            if (it.t === 's') {
              ctx.strokeStyle = rgba(zCol(it.z), 1); ctx.lineWidth = 2.4; ctx.lineCap = 'round';
              ctx.beginPath(); ctx.moveTo(it.a.sx, it.a.sy); ctx.lineTo(it.b.sx, it.b.sy); ctx.stroke(); return;
            }
            if (it.t === 'n') { ctx.fillStyle = rgba(zCol(it.z), 1); ctx.beginPath(); ctx.arc(it.a.sx, it.a.sy, 3, 0, 7); ctx.fill(); return; }
            const [a, b, c, d] = it.k;
            const e1 = [NX(b.x) - NX(a.x), NY(b.y) - NY(a.y), NZ(b.z) - NZ(a.z)], e2 = [NX(d.x) - NX(a.x), NY(d.y) - NY(a.y), NZ(d.z) - NZ(a.z)];
            const nv = [e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0]];
            const nl = Math.hypot(nv[0], nv[1], nv[2]) || 1, lam = Math.abs((nv[0] * Lv[0] + nv[1] * Lv[1] + nv[2] * Lv[2]) / nl / 1.0);
            const fill = rgba(zCol(it.z), 1, 0.8 + 0.3 * lam);
            ctx.beginPath(); ctx.moveTo(a.sx, a.sy); ctx.lineTo(b.sx, b.sy); ctx.lineTo(c.sx, c.sy); ctx.lineTo(d.sx, d.sy); ctx.closePath();
            ctx.fillStyle = fill; ctx.fill();
            if (o.mesh === false) { ctx.lineWidth = 0.6; ctx.strokeStyle = fill; ctx.stroke(); }   // dense grids: seam-free, no mesh
            else { ctx.lineWidth = 0.7; ctx.strokeStyle = mesh; ctx.stroke(); }
          });
          colourBar(zL, zlo, zhi, zF, t => (o.diverging ? diverge(t, T) : ramp(t)), TF.lin, o.zTicks || null);
        }
      } else {
        const S = scatterPts(P);
        cand = S;
        const ds = S.map(s => s.d), dmin = Math.min(...ds), dmax = Math.max(...ds);
        const near = s => (dmax > dmin ? (dmax - s.d) / (dmax - dmin) : 1);
        ctx.setLineDash([3, 3]); ctx.lineWidth = 1;
        S.forEach(s => {
          ctx.strokeStyle = rgba(T.mid, 0.55); seg([s.sx, s.sy], [s.fx, s.fy]);
          ctx.fillStyle = rgba(T.mid, 0.4); ctx.beginPath(); ctx.arc(s.fx, s.fy, 2.2, 0, 7); ctx.fill();
        });
        ctx.setLineDash([]);
        if (o.shadows) {   // faint projections on the two back walls
          ctx.fillStyle = rgba(T.mid, 0.28);
          S.forEach(s => {
            const u = NX(s.x), v = NY(s.y), w = NZ(s.z);
            [P(uw, v, w), P(u, vw, w)].forEach(q => { ctx.beginPath(); ctx.arc(q[0], q[1], 2, 0, 7); ctx.fill(); });
          });
        }
        const items = S.map(s => ({ t: 'pt', d: s.d, s }));
        if (PL) {   // the plane as an 8×8 sheet, each cell clipped to the box's z slab, depth-sorted with the points
          const wOf = (u, v) => {
            const X = tx(xlo) + (u / (2 * hx) + 0.5) * (tx(xhi) - tx(xlo)), Y = ty(ylo) + (v / (2 * hy) + 0.5) * (ty(yhi) - ty(ylo));
            const z = PL.a + PL.b * X + PL.c * Y; return zhi > zlo ? ((z - zlo) / (zhi - zlo) - 0.5) * 2 * hz : 0;
          };
          const clip = (poly, keep, cut) => {
            const out = [];
            poly.forEach((p, i) => {
              const q = poly[(i + 1) % poly.length], ip = keep(p[2]), iq = keep(q[2]);
              if (ip) out.push(p);
              if (ip !== iq) { const t = (cut - p[2]) / (q[2] - p[2]); out.push([p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t, cut]); }
            });
            return out;
          };
          const N = 8;
          for (let i = 0; i < N; i++) for (let j = 0; j < N; j++) {
            const u0 = -hx + 2 * hx * i / N, u1 = -hx + 2 * hx * (i + 1) / N, v0 = -hy + 2 * hy * j / N, v1 = -hy + 2 * hy * (j + 1) / N;
            let poly = [[u0, v0, wOf(u0, v0)], [u1, v0, wOf(u1, v0)], [u1, v1, wOf(u1, v1)], [u0, v1, wOf(u0, v1)]];
            poly = clip(clip(poly, w => w >= -hz, -hz), w => w <= hz, hz);
            if (poly.length < 3) continue;
            const sp = poly.map(p => P(p[0], p[1], p[2]));
            items.push({ t: 'pl', sp, d: sp.reduce((m, q) => m + q[2], 0) / sp.length });
          }
        }
        items.sort((a, b) => b.d - a.d).forEach(it => {
          if (it.t === 'pl') {
            ctx.beginPath(); it.sp.forEach((q, i) => (i ? ctx.lineTo(q[0], q[1]) : ctx.moveTo(q[0], q[1]))); ctx.closePath();
            ctx.fillStyle = rgba(T.accentRGB, T.dark ? 0.16 : 0.11); ctx.fill();
            ctx.lineWidth = 0.6; ctx.strokeStyle = rgba(T.accentRGB, T.dark ? 0.32 : 0.24); ctx.stroke();
            return;
          }
          const s = it.s;
          if (PL && (RES === 'all' || (RES === 'self' && s.p.self))) {
            const zh = PL.zhat(s.x, s.y), w = zhi > zlo ? ((zh - zlo) / (zhi - zlo) - 0.5) * 2 * hz : 0;
            if (w >= -hz - 1e-9 && w <= hz + 1e-9) {
              const q = P(NX(s.x), NY(s.y), w);
              ctx.lineWidth = s.p.self ? 1.8 : 1; ctx.strokeStyle = s.p.self ? T.accent : rgba(T.mid, 0.7);
              seg([s.sx, s.sy], [q[0], q[1]]);
              ctx.fillStyle = s.p.self ? T.accent : rgba(T.mid, 0.7); ctx.beginPath(); ctx.arc(q[0], q[1], s.p.self ? 2.6 : 1.8, 0, 7); ctx.fill();
            }
          }
          const k = near(s), r = (s.p.self ? 6 : 4.4) * (0.85 + 0.3 * k);
          ctx.globalAlpha = 0.5 + 0.5 * k;
          ctx.fillStyle = o.color ? o.color(s.p) : (s.p.self ? T.accent : T.muted);
          ctx.beginPath(); ctx.arc(s.sx, s.sy, r, 0, 7); ctx.fill();
          ctx.lineWidth = 1; ctx.strokeStyle = rgba(T.panel, 0.9); ctx.stroke();
          if (s.p.self) { ctx.globalAlpha = 1; ctx.lineWidth = 1.6; ctx.strokeStyle = T.accent; ctx.beginPath(); ctx.arc(s.sx, s.sy, r + 3.2, 0, 7); ctx.stroke(); }
          if (s.p.label && o.labels !== false) {
            ctx.font = (s.p.self ? '600 10.5px ' : '10px ') + SANS; ctx.fillStyle = s.p.self ? T.accent : T.muted;
            ctx.textAlign = 'left'; ctx.textBaseline = 'middle'; ctx.fillText(s.p.label, s.sx + r + 3, s.sy);
          }
          ctx.globalAlpha = 1;
        });
      }

      // hover ring
      if (hover) {
        ctx.lineWidth = 1.6; ctx.strokeStyle = T.text; ctx.beginPath(); ctx.arc(hover.sx, hover.sy, 5.5, 0, 7); ctx.stroke();
      }

      // ticks + axis titles on the front edges; an axis seen end-on (< 40 px long) gets no labels.
      // Collisions (lane p3-best-angle 2026-10-24): the height ticks and the three titles are placed first; an X / Y tick
      // label that would print over one of them, or over an earlier tick label, is left out (its gridline stays).
      const placed = [];
      const put = (txt, x, y, skip) => {   // fillText with the current align / baseline; false = skipped (it would overprint)
        const tw = ctx.measureText(txt).width, al = ctx.textAlign, bl = ctx.textBaseline, th = 11;
        const l = al === 'left' ? x : al === 'right' ? x - tw : x - tw / 2, t = bl === 'top' ? y : bl === 'bottom' ? y - th : y - th / 2;
        const r = [l, t, l + tw, t + th];
        if (skip && placed.some(q => r[0] < q[2] + 4 && r[2] > q[0] - 4 && r[1] < q[3] + 3 && r[3] > q[1] - 3)) return false;   // 4 px / 3 px apart: "1.30" + "7" read as 1.307
        placed.push(r); ctx.fillText(txt, x, y); return true;
      };
      const lab = (txt, edge, out, gap, skip) => {
        if (Math.hypot(out[0] - edge[0], out[1] - edge[1]) < 4) out = [edge[0], edge[1] + (gap || 8)];   // offset seen end-on
        const dx = out[0] - edge[0], dy = out[1] - edge[1];
        ctx.textAlign = Math.abs(dx) > Math.abs(dy) * 1.4 ? (dx > 0 ? 'left' : 'right') : 'center';
        ctx.textBaseline = Math.abs(dy) > Math.abs(dx) * 1.4 ? (dy > 0 ? 'top' : 'bottom') : 'middle';
        const tw = ctx.measureText(txt).width, al = ctx.textAlign;   // keep every label inside the canvas (narrow boxes clipped)
        const left = al === 'left' ? out[0] : al === 'right' ? out[0] - tw : out[0] - tw / 2;
        const sx = left < 2 ? 2 - left : left + tw > W - 2 ? (W - 2) - (left + tw) : 0;
        return put(txt, out[0] + sx, Math.max(8, Math.min(H - 4, out[1])), skip);
      };
      const sg = v => (v >= 0 ? 1 : -1);
      const TICK = () => { ctx.font = '10px ' + MONO; ctx.fillStyle = T.muted; }, TITLE = () => { ctx.font = '600 10.5px ' + SANS; ctx.fillStyle = T.text; };
      const showX = len(P(-hx, 0, -hz), P(hx, 0, -hz)) > 40, showY = len(P(0, -hy, -hz), P(0, hy, -hz)) > 40;
      if (len(P(0, 0, -hz), P(0, 0, hz)) > 40) {   // height ticks on the outermost vertical edge: left, or right when Y's ticks hold the left
        const zr = zTicksRight();
        let best = null;
        for (const u of [-hx, hx]) for (const v of [-hy, hy]) {
          const q = P(u, v, -hz); if (!best || (zr ? q[0] > best.q[0] + 0.5 : q[0] < best.q[0] - 0.5)) best = { u, v, q };
        }
        TICK();
        zt.forEach(z => {
          const q = P(best.u, best.v, NZ(z)), t = zF(z), tw = ctx.measureText(t).width;
          ctx.textAlign = 'left'; ctx.textBaseline = 'middle'; put(t, zr ? Math.min(W - 2 - tw, q[0] + 6) : Math.max(2, q[0] - 6 - tw), q[1]);
        });
        const top = P(best.u, best.v, hz);
        TITLE(); ctx.textAlign = 'left'; ctx.textBaseline = 'bottom';
        const zw = ctx.measureText(zL).width;   // a surface's colour bar already carries the title on the right
        if (!(zr && kind === 'surface')) put(zL, zr ? Math.max(4, Math.min(W - 4 - zw, top[0] + 40 - zw)) : Math.max(4, top[0] - 40), Math.max(12, top[1] - 8));
      }
      TITLE();
      if (showX) lab(xL, P(0, vf, -hz), P(0, vf + sg(vf) * 0.2, -hz), 24);
      if (showY) lab(yL, P(uf, 0, -hz), P(uf + sg(uf) * 0.2, 0, -hz), 24);
      TICK();
      if (showX) xt.forEach(x => lab(xF(x), P(NX(x), vf, -hz), P(NX(x), vf + sg(vf) * 0.06, -hz), 0, true));
      if (showY) yt.forEach(y => lab(yF(y), P(uf, NY(y), -hz), P(uf + sg(uf) * 0.06, NY(y), -hz), 0, true));
    }

    function colourBar(title, lo, hi, f, col, tf, tks) {
      const x = W - PADR + 22 + ZRW, y0 = PADT + 18, y1 = H - PADB, bw = 10, n = 64;
      for (let i = 0; i < n; i++) {
        const t = i / (n - 1); ctx.fillStyle = rgba(col(t), 1);
        ctx.fillRect(x, y1 - (y1 - y0) * (i + 1) / n, bw, (y1 - y0) / n + 0.6);
      }
      ctx.strokeStyle = T.border; ctx.lineWidth = 1; ctx.strokeRect(x, y0, bw, y1 - y0);
      const a = tf(lo), b = tf(hi);
      ctx.font = '10px ' + MONO; ctx.fillStyle = T.muted; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
      (tks || nice(lo, hi, 4)).filter(v => v >= lo - 1e-9 && v <= hi + 1e-9)
        .forEach(v => { const yy = y1 - (y1 - y0) * (b > a ? (tf(v) - a) / (b - a) : 0.5); ctx.fillText(f(v), x + bw + 4, yy); });
      ctx.font = '600 10px ' + SANS; ctx.fillStyle = T.text; ctx.textAlign = 'right'; ctx.textBaseline = 'bottom';
      ctx.fillText(title.length > 16 ? title.slice(0, 15) + '…' : title, W - 4, y0 - 5);
    }

    /* ---- measurements ---- */
    function withView(name, fn) {
      const keep = [az, elv];
      if (name) { const p = typeof name === 'string' ? (name === 'best' ? bestView() : PRESET[name]) : name; if (p) { az = p.az * D; elv = p.el * D; } }
      try { return fn(frame().P); } finally { [az, elv] = keep; }
    }
    function depthAt(px, py, a, b, c) {
      const v0x = b.sx - a.sx, v0y = b.sy - a.sy, v1x = c.sx - a.sx, v1y = c.sy - a.sy, v2x = px - a.sx, v2y = py - a.sy;
      const den = v0x * v1y - v1x * v0y; if (Math.abs(den) < 1e-9) return null;
      const v = (v2x * v1y - v1x * v2y) / den, w = (v0x * v2y - v2x * v0y) / den, u = 1 - v - w;
      return u >= -1e-6 && v >= -1e-6 && w >= -1e-6 ? u * a.d + v * b.d + w * c.d : null;
    }
    function occlusion(name) {
      if (kind !== 'surface') return null;
      return withView(name, P => {
        const V = nodes(P), Q = quadsOf(V), all = [].concat(...V).filter(Boolean);
        let hid = 0;
        const list = [];
        all.forEach(n => {
          for (const q of Q) {
            if (q.k.includes(n)) continue;
            const [a, b, c, d] = q.k;
            if (n.sx < Math.min(a.sx, b.sx, c.sx, d.sx) || n.sx > Math.max(a.sx, b.sx, c.sx, d.sx) ||
              n.sy < Math.min(a.sy, b.sy, c.sy, d.sy) || n.sy > Math.max(a.sy, b.sy, c.sy, d.sy)) continue;
            const dz = depthAt(n.sx, n.sy, a, b, c) ?? depthAt(n.sx, n.sy, a, c, d);
            if (dz !== null && dz < n.d - 0.004) { hid++; list.push({ x: n.x, y: n.y, z: n.z }); break; }
          }
        });
        return { hidden: hid, total: all.length, pct: all.length ? hid / all.length : 0, list };
      });
    }
    function misread(name) { return withView(name, P => misCore(P, 260)); }
    function misCore(P, cap) {
      {
        const S0 = kind === 'surface' ? [].concat(...nodes(P)).filter(Boolean) : scatterPts(P);
        const step = S0.length > cap ? Math.ceil(S0.length / cap) : 1, S = S0.filter((_, i) => i % step === 0);
        const span = { x: xhi - xlo, y: yhi - ylo, z: zhi - zlo };
        const ends = { x: [P(-hx, 0, 0), P(hx, 0, 0)], y: [P(0, -hy, 0), P(0, hy, 0)], z: [P(0, 0, -hz), P(0, 0, hz)] };
        const dir = {}, out = {};
        for (const k in ends) {
          const [a, b] = ends[k], dx = b[0] - a[0], dy = b[1] - a[1], L = Math.hypot(dx, dy);
          dir[k] = L < 20 ? null : [dx / L, dy / L]; out[k] = { bad: 0, n: 0 };
        }
        let anyBad = 0, pairs = 0;
        for (let i = 0; i < S.length; i++) for (let j = i + 1; j < S.length; j++) {
          let bad = false, counted = false;
          for (const k of ['x', 'y', 'z']) {
            const tv = S[i][k] - S[j][k]; if (Math.abs(tv) <= 0.1 * span[k]) continue;
            counted = true; out[k].n++;
            const dd = dir[k], sv = dd ? (S[i].sx - S[j].sx) * dd[0] + (S[i].sy - S[j].sy) * dd[1] : 0;
            if (!dd || sv * tv <= 0) { out[k].bad++; bad = true; }
          }
          if (counted) { pairs++; if (bad) anyBad++; }
        }
        out.any = { bad: anyBad, n: pairs }; out.pct = pairs ? anyBad / pairs : 0;
        return out;
      }
    }

    function overlap(name) {   // scatter: markers whose centre sits under a nearer marker (surface: same as occlusion)
      if (kind === 'surface') return occlusion(name);
      return withView(name, P => ovCore(P, Infinity));
    }
    function ovCore(P, cap) {   // .self = the subject (p.self) sits under a nearer marker
      const S0 = scatterPts(P), step = S0.length > cap ? Math.ceil(S0.length / cap) : 1;
      const S = S0.filter((s, i) => i % step === 0 || s.p.self).sort((a, b) => a.d - b.d), r = o.overlapPx || 5;
      let hid = 0, self = false;
      S.forEach((s, i) => { for (let j = 0; j < i; j++) if (Math.hypot(S[j].sx - s.sx, S[j].sy - s.sy) < r) { hid++; if (s.p.self) self = true; break; } });
      return { hidden: hid, total: S.length, pct: S.length ? hid / S.length : 0, self };
    }

    /* ---- the BEST ANGLE (owner 2026-10-24: "one default view, so I don't have to move it") ----
       Every 3D chart opens at the angle that reads best for ITS data: scatters minimise the share of point pairs read the
       wrong way round (misread) plus markers hidden under nearer ones (overlap); surfaces minimise hidden grid nodes
       (a coarse depth buffer) plus a little misread. Search: scatters azimuth −80…80° every 10° (20° on big data) ×
       elevation 15–55°; surfaces ±15–75° × 20–50°; the standard −38° / 26° is always a candidate (best never costs more)
       and a tiny pull toward it breaks ties. Computed once per chart; double-click returns to it.
       Reader rules (lane p3-best-angle 2026-10-24, measured on META's panels: the unconstrained best sat at 80° / 45°, X
       running up the screen into the page — fewer misread pairs, harder to read):
         · X reads left to right, mostly across: both floor edges of X within 40° of horizontal as drawn (perspective
           included), as on the flat chart;
         · Y (depth) at least 30° off vertical, so its ticks never pile onto the height axis's (META's return-vs-volatility
           panel opened at 10° / 25° with the two columns overprinted). A chart whose Y recedes to the LEFT draws its height
           ticks on the right (zTicksRight: a scatter swaps its paddings, a surface makes room before its colour bar) so
           the two columns of numbers never run together (AAPL's return-vs-volatility panel: 48% misread at any Y-right
           angle, 8% at 40° / 25°; the weekly Treasury surface: 41% of nodes hidden Y-right, 19% at 15° / 50°);
         · scatters: the subject (p.self) under a nearer marker costs +0.15 — the company is never the hidden one;
         · scatters with a peer plane: a plane seen within ~17° of edge-on costs up to +0.15 (it collapses to a line). */
    let BEST = null;
    function occFast(P) {   // share of surface nodes behind the surface, on a 72×48 depth buffer (search proxy only)
      const V = nodes(P), Q = quadsOf(V), all = [].concat(...V).filter(Boolean); if (!all.length || !Q.length) return 0;
      const GW = 72, GH = 48, buf = new Float64Array(GW * GH).fill(Infinity);
      let x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9;
      all.forEach(n => { x0 = Math.min(x0, n.sx); x1 = Math.max(x1, n.sx); y0 = Math.min(y0, n.sy); y1 = Math.max(y1, n.sy); });
      const sx = (x1 - x0) / (GW - 1) || 1, sy = (y1 - y0) / (GH - 1) || 1;
      Q.forEach(q => {
        const [a, b, c, d] = q.k, xs4 = [a.sx, b.sx, c.sx, d.sx], ys4 = [a.sy, b.sy, c.sy, d.sy];
        const i0 = Math.max(0, Math.ceil((Math.min(...xs4) - x0) / sx)), i1 = Math.min(GW - 1, Math.floor((Math.max(...xs4) - x0) / sx));
        const j0 = Math.max(0, Math.ceil((Math.min(...ys4) - y0) / sy)), j1 = Math.min(GH - 1, Math.floor((Math.max(...ys4) - y0) / sy));
        for (let i = i0; i <= i1; i++) for (let j = j0; j <= j1; j++) {
          const px = x0 + i * sx, py = y0 + j * sy, dz = depthAt(px, py, a, b, c) ?? depthAt(px, py, a, c, d);
          if (dz !== null && dz < buf[j * GW + i]) buf[j * GW + i] = dz;
        }
      });
      let hid = 0;
      all.forEach(n => { const v = buf[Math.round((n.sy - y0) / sy) * GW + Math.round((n.sx - x0) / sx)]; if (v < n.d - 0.03) hid++; });
      return hid / all.length;
    }
    function planeEdge() {   // 0 when the peer plane faces the camera well; up to 0.15 as it turns edge-on (scatter + plane only)
      if (!PL || !(zhi > zlo)) return 0;
      const k = 2 * hz / (zhi - zlo);
      const gu = PL.b * (tx(xhi) - tx(xlo)) / (2 * hx) * k, gv = PL.c * (ty(yhi) - ty(ylo)) / (2 * hy) * k;
      const ce = Math.cos(elv), c = Math.abs(-gu * Math.sin(az) * ce - gv * Math.cos(az) * ce - Math.sin(elv)) / Math.hypot(gu, gv, 1);
      return c < 0.3 ? 0.5 * (0.3 - c) : 0;   // c = |cos| between the line of sight and the plane's normal
    }
    const XSLOPE = Math.tan(40 * D), YSLOPE = Math.tan(30 * D);   // X within 40° of horizontal; Y 30°+ off vertical
    function bestView() {
      if (BEST) return BEST;
      if (o.bestView && isFinite(o.bestView.az) && isFinite(o.bestView.el)) return (BEST = { az: o.bestView.az, el: o.bestView.el, cost: null, std: null, ms: 0 });
      if (!W) { W = el.clientWidth || 600; pads(); }
      const t0 = performance.now();
      const big = (kind === 'surface' ? zsAll.length : pts.length) > 400;
      const azs = [];
      if (kind === 'surface') {   // surfaces keep x running across the screen (strike / tenor read left→right): ±15–75°
        for (let a = -75; a <= -15; a += 10) azs.push(a);
        for (let a = 15; a <= 75; a += 10) azs.push(a);
      } else for (let a = -80; a <= 80; a += big ? 20 : 10) azs.push(a);   // either side: zTicksRight() keeps the labels apart
      const els = kind === 'surface' ? [20, 30, 40, 50] : big ? [20, 32, 45] : [15, 25, 35, 45, 55];
      const keep = [az, elv];
      const costAt = (a, e) => {   // → {c, parts} or null when X would not read left to right
        az = a * D; elv = e * D; const P = frame().P;
        for (const v of [-hy, hy]) {   // both floor edges, as drawn (perspective steepens the far side of a receding X)
          const x0 = P(-hx, v, -hz), x1 = P(hx, v, -hz), dx = x1[0] - x0[0];
          if (!(dx > 0 && Math.abs(x1[1] - x0[1]) <= XSLOPE * dx)) return null;
        }
        for (const u of [-hx, 0, hx]) {   // Y clear of the height axis (centre line too: perspective leans the edges)
          const y0 = P(u, -hy, -hz), y1 = P(u, hy, -hz);
          if (Math.abs(y1[0] - y0[0]) < YSLOPE * Math.abs(y1[1] - y0[1])) return null;
        }
        if (kind === 'surface') {
          const hid = occFast(P), mis = misCore(P, 90).pct;
          return { c: hid + 0.4 * mis, parts: { hidden: hid, mis } };
        }
        const ov = ovCore(P, big ? 300 : Infinity), mis = misCore(P, big ? 90 : 260).pct, edge = planeEdge();
        return { c: mis + 0.5 * ov.pct + (ov.self ? 0.15 : 0) + edge, parts: { mis, hidden: ov.hidden, self: ov.self, edge } };
      };
      let best = null, std = null;
      try {
        std = costAt(PRESET.iso.az, PRESET.iso.el) || { c: Infinity, parts: null };
        best = { az: PRESET.iso.az, el: PRESET.iso.el, c: std.c, r: std };
        for (const a of azs) for (const e of els) {
          const r = costAt(a, e); if (!r) continue;
          const da = Math.abs(((a + 38) % 360 + 540) % 360 - 180), c = r.c + 0.0004 * (da + Math.abs(e - 26));
          if (c < best.c) best = { az: a, el: e, c, r };
        }
      } finally { [az, elv] = keep; }
      // parts / stdParts: what each angle costs (mis = share of pairs misread, hidden = markers or grid nodes hidden,
      // self = the subject hidden, edge = plane edge-on penalty) — callers word the gain from these
      return (BEST = { az: best.az, el: best.el, cost: best.r.c, std: std.c, parts: best.r.parts, stdParts: std.parts,
        ms: Math.round(performance.now() - t0) });
    }

    /* ---- interaction ---- */
    function mark() {
      bar.querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.v === cur));
      if (o.onView) { try { o.onView(cur); } catch (e) { /* caller's problem */ } }   // cur: 'best' | preset | null (rotated by hand)
    }
    function setView(name, animate) {
      const tgt = typeof name === 'string' ? (name === 'best' ? bestView() : PRESET[name]) : name; if (!tgt) return;
      cur = typeof name === 'string' ? name : null; mark();
      let a1 = tgt.az * D; const e1 = tgt.el * D;
      while (a1 - az > Math.PI) a1 -= 2 * Math.PI;
      while (az - a1 > Math.PI) a1 += 2 * Math.PI;
      const id = ++anim;
      if (animate === false) { az = a1; elv = e1; draw(); return; }
      const a0 = az, e0 = elv, t0 = performance.now();
      const step = now => {
        if (id !== anim) return;
        const f = Math.min(1, (now - t0) / 320), k = f < 0.5 ? 2 * f * f : 1 - Math.pow(-2 * f + 2, 2) / 2;
        az = a0 + (a1 - a0) * k; elv = e0 + (e1 - e0) * k; draw();
        if (f < 1) requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    }
    let raf = 0;   // one redraw per animation frame while dragging (big scatters fell behind the pointer)
    function schedule() { if (!raf) raf = requestAnimationFrame(() => { raf = 0; draw(); }); }
    function hoverAt(e) {
      const r = cv.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
      let best = null, bd = 14;
      cand.forEach(c => {
        const dd = Math.hypot(c.sx - mx, c.sy - my);
        if (dd < bd - 3 || (best && dd < bd + 3 && c.d < best.d && dd < 14)) { best = c; bd = Math.min(bd, dd); }
      });
      if (best !== hover) { hover = best; draw(); }
      if (!best) { tip.style.display = 'none'; return; }
      const info = { x: best.x, y: best.y, z: best.z, measured: !!best.measured, p: best.p || null,
        zhat: PL && kind === 'scatter' ? PL.zhat(best.x, best.y) : null };
      tip.innerHTML = o.tip ? o.tip(info) : (kind === 'scatter'
        ? `<b>${esc((best.p && best.p.label) || '')}</b><br>${esc(xL)}: ${xF(best.x)}<br>${esc(yL)}: ${yF(best.y)}<br>${esc(zL)}: ${zF(best.z)}` +
          (PL ? `<br>vs peer plane: ${(best.z - PL.zhat(best.x, best.y) >= 0 ? '+' : '−') + zF(Math.abs(best.z - PL.zhat(best.x, best.y)))}` : '')
        : `${esc(xL)}: ${xF(best.x)}<br>${esc(yL)}: ${yF(best.y)}<br><b>${esc(zL)}: ${zF(best.z)}</b>${best.measured ? '<br><i>measured quote</i>' : ''}`);
      tip.style.display = 'block';
      const tw = tip.offsetWidth, left = mx + 14 + tw > W ? mx - tw - 12 : mx + 14;
      tip.style.left = (cv.offsetLeft + left) + 'px'; tip.style.top = (cv.offsetTop + my + 10) + 'px';
    }
    let drag = null;
    if (!locked) {
      bar.addEventListener('click', e => { const b = e.target.closest('button[data-v]'); if (b) setView(b.dataset.v); });
      cv.addEventListener('pointerdown', e => {
        drag = { x: e.clientX, y: e.clientY, az, elv, moved: false }; anim++;
        try { cv.setPointerCapture(e.pointerId); } catch (_) { /* synthetic events */ }
      });
      cv.addEventListener('pointermove', e => {
        if (!drag) { hoverAt(e); return; }
        const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
        if (!drag.moved && Math.hypot(dx, dy) < 3) return;
        drag.moved = true; cv.classList.add('s3d-drag'); tip.style.display = 'none'; hover = null;
        az = drag.az - dx * 0.45 * D; elv = Math.max(0, Math.min(90 * D, drag.elv + dy * 0.35 * D));
        cur = null; mark(); schedule();
      });
      const end = () => { drag = null; cv.classList.remove('s3d-drag'); };
      cv.addEventListener('pointerup', end); cv.addEventListener('pointercancel', end);
      cv.addEventListener('dblclick', () => { zoom = 1; setView(allowed[0]); });
      cv.addEventListener('wheel', e => {
        if (!(e.ctrlKey || e.metaKey)) return;
        e.preventDefault(); zoom = Math.max(0.5, Math.min(3, zoom * Math.exp(-e.deltaY * 0.01))); draw();
      }, { passive: false });
    } else {
      cv.addEventListener('pointermove', hoverAt);
    }
    cv.addEventListener('pointerleave', () => { if (hover) { hover = null; draw(); } tip.style.display = 'none'; });

    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => { if (el.clientWidth && el.clientWidth !== W) draw(); }) : null;
    if (ro) ro.observe(el);
    const mo = new MutationObserver(() => { T = tokens(el); draw(); });
    const watch = { attributes: true, attributeFilter: ['data-theme', 'data-skin', 'class'] };
    mo.observe(document.documentElement, watch); if (document.body) mo.observe(document.body, watch);
    if (cur === 'best' && !CAMERA) { const b = bestView(); az = b.az * D; elv = b.el * D; }
    else if (camBest) {   // a remembered camera that sits at this chart's best angle (e.g. only zoomed) still reads 'best'
      const b = bestView(), da = Math.abs(((b.az - o.camera.az) % 360 + 540) % 360 - 180);
      if (da <= 0.5 && Math.abs(b.el - Math.max(0, Math.min(90, o.camera.el))) <= 0.5) cur = 'best';
    }
    mark(); draw();

    return {
      view: (n, animate) => setView(n, animate), occlusion, misread, overlap, redraw: draw,
      camera: () => ({ az: az / D, el: elv / D, zoom }),
      best: () => bestView(),   // {az, el, cost, std}: cost = readability cost at the best angle, std = at the standard −38°/26°
      current: () => cur,       // 'best' | a preset | null when rotated by hand
      plane: () => (PL ? { a: PL.a, b: PL.b, c: PL.c, r2: PL.r2, n: PL.n, nAll: PL.nAll, sd: PL.sd, self: PL.self } : null),
      destroy() { anim++; if (ro) ro.disconnect(); mo.disconnect(); el.innerHTML = ''; },
    };
  }

  window.S3D = {
    surface: (el, o) => chart(el, o || {}, 'surface'),
    scatter: (el, o) => chart(el, o || {}, 'scatter'),
    viridis, nice, tokens, PRESET,
  };
})();
