/* company_charts.js — Company view charts. ONE global: CVC. Classic script, no dependencies.
   A namespaced port of the Bonds & Credit site's SVG charts (lineChart / stepChart / scatterChart) plus
   the Company panels (relPerf, scatter, ratingHistory, bondVsStock, issuerCurve) and the rating helpers.
   Colours are the cockpit's CSS custom properties written as inline styles (style="stroke:var(--accent)"),
   so a theme switch re-paints every chart with no redraw. Each chart takes a container element, clears it,
   draws an <svg viewBox="0 0 W H" width=100%> sized to the container's current width, wires a tooltip and
   redraws itself when the container's width changes (ResizeObserver, window resize as the fallback).
   Every class it needs is prefixed cvc- and injected once into document.head, so nothing else must load. */
(function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  /* Palette: the bonds site's PAL names mapped onto the cockpit tokens (--accent / --bull / --bear / --amber /
     --muted); the three the cockpit lacks (orange, violet, dim) are cvc- tokens defined per theme below. */
  const PAL = {
    blue: "var(--accent)", green: "var(--bull)", red: "var(--bear)", amber: "var(--amber)", orange: "var(--cvc-orange)",
    violet: "var(--cvc-violet)", muted: "var(--muted)", dim: "var(--cvc-dim)", accent: "var(--accent)", panel: "var(--panel)",
  };
  const CSS = `
:root{--cvc-orange:#d9701a;--cvc-violet:#6d4fe0;--cvc-dim:#8a94a1;--cvc-hl:#94a0af;--cvc-shadow:0 6px 20px rgba(0,0,0,.16);
  --cvc-mono:ui-monospace,SFMono-Regular,"SF Mono",Menlo,monospace;--cvc-sans:-apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,sans-serif}
:root[data-theme="dark"]{--cvc-orange:#f28c3a;--cvc-violet:#a78bfa;--cvc-dim:#66727f;--cvc-hl:#4a5666;--cvc-shadow:0 8px 28px rgba(0,0,0,.6)}
.cvc-box{position:relative;min-width:0}
.cvc-chart{width:100%;height:auto;display:block;overflow:visible}
.cvc-grid{stroke:var(--row-border,#e7ebf1);stroke-width:1}
.cvc-zero{stroke:var(--cvc-hl);stroke-width:1;opacity:.75}
.cvc-ax{fill:var(--cvc-dim);font-size:9.5px;font-family:var(--cvc-mono)}
.cvc-lab{fill:var(--muted);font-size:9.5px;font-family:var(--cvc-sans)}
.cvc-ptlab{fill:var(--muted);font-size:9px;font-family:var(--cvc-sans);pointer-events:none}
.cvc-ptlab.cvc-self{fill:var(--accent);font-size:10px;font-weight:600}
.cvc-end{font-size:10px;font-weight:700;font-family:var(--cvc-sans);font-variant-numeric:tabular-nums;pointer-events:none}
.cvc-end.cvc-med{font-weight:500}
.cvc-empty{fill:var(--cvc-dim);font-size:12px;font-family:var(--cvc-sans)}
.cvc-hl{stroke:var(--cvc-hl);stroke-width:1;stroke-dasharray:3 3}
.cvc-junk{stroke:var(--bear);stroke-width:1;stroke-dasharray:4 3;opacity:.6}
.cvc-ring{fill:none;stroke:var(--text);stroke-width:1.2;opacity:.6}
.cvc-faint{opacity:.22;transition:opacity .12s}
.cvc-faint.cvc-hot{opacity:1}
.cvc-tip{display:none;position:absolute;pointer-events:none;background:var(--panel);color:var(--text);border:1px solid var(--border);
  border-radius:6px;padding:6px 9px;font-size:11px;z-index:40;box-shadow:var(--cvc-shadow);min-width:130px;max-width:360px;
  font-family:var(--cvc-mono);font-variant-numeric:tabular-nums}
.cvc-tip b{display:block;margin-bottom:4px;color:var(--text);font-size:11px;font-family:var(--cvc-sans);white-space:normal}
.cvc-tip div{display:flex;align-items:center;gap:6px;line-height:1.55;white-space:nowrap}
.cvc-tip i{width:8px;height:8px;border-radius:2px;display:inline-block;flex:0 0 auto}
.cvc-tip span{margin-left:auto;padding-left:12px;color:var(--text)}
.cvc-tip em{color:var(--cvc-dim);font-style:normal;font-size:10px}
.cvc-legend{display:flex;flex-wrap:wrap;gap:4px 12px;margin-top:6px;font-size:11px;color:var(--muted);font-family:var(--cvc-sans)}
.cvc-legend i{width:9px;height:9px;border-radius:2px;display:inline-block;margin-right:5px;box-sizing:border-box}
.cvc-legend span{display:inline-flex;align-items:center}
.cvc-legend .cvc-note{color:var(--cvc-dim)}
`;
  function ensureStyle() {
    if (document.getElementById("cvc-style")) return;
    const st = document.createElement("style");
    st.id = "cvc-style";
    st.textContent = CSS;
    (document.head || document.documentElement).appendChild(st);
  }
  ensureStyle();

  /* ---------------------------------------------------------------- primitives */
  const isNum = v => typeof v === "number" && Number.isFinite(v);
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const num = (v, dp = 0) => isNum(v) ? v.toLocaleString("en-US", { minimumFractionDigits: dp, maximumFractionDigits: dp }) : "—";
  function sv(tag, attrs = {}, parent) {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) if (attrs[k] != null) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  function text(parent, x, y, s, cls, anchor = "start", attrs = {}) {
    const t = sv("text", { x, y, class: cls, "text-anchor": anchor, ...attrs }, parent);
    t.textContent = s;
    return t;
  }
  function frame(box, height) {
    ensureStyle();
    box.innerHTML = "";
    box.classList.add("cvc-box");
    box.__cvcW = box.clientWidth || 0;
    const W = Math.max(320, Math.round(box.clientWidth || 760));
    const svg = sv("svg", { viewBox: `0 0 ${W} ${height}`, class: "cvc-chart", width: "100%" }, box);
    const tip = document.createElement("div");
    tip.className = "cvc-tip";
    box.appendChild(tip);
    return { svg, tip, W, H: height };
  }
  function empty(svg, W, H, msg) { text(svg, W / 2, H / 2, msg || "no data", "cvc-empty", "middle"); }
  function emptyBox(box, msg, height = 120) { const { svg, W, H } = frame(box, height); empty(svg, W, H, msg); }
  function linScale(d0, d1, r0, r1) {
    const k = (r1 - r0) / ((d1 - d0) || 1);
    const f = v => r0 + (v - d0) * k;
    f.inv = p => d0 + (p - r0) / k;
    return f;
  }
  /* log10 scale over a positive domain, same interface as linScale (used by the peer scatter's logX / logY). */
  function logScale(d0, d1, r0, r1) {
    const l = linScale(Math.log10(d0), Math.log10(d1), r0, r1);
    const f = v => l(Math.log10(v));
    f.inv = p => Math.pow(10, l.inv(p));
    return f;
  }
  function niceTicks(lo, hi, n = 5) {
    const span = (hi - lo) || 1, raw = span / n;
    const mag = Math.pow(10, Math.floor(Math.log10(raw))), norm = raw / mag;
    const step = (norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 2.5 ? 2.5 : norm <= 5 ? 5 : 10) * mag;
    const out = [];
    for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-6; v += step) out.push(+v.toFixed(10));
    return out;
  }
  /* 1-2-5 × 10^k ticks inside a positive range; thins to decades when the range is wide. */
  function logTicks(lo, hi, maxN = 8) {
    const out = [];
    const k0 = Math.floor(Math.log10(lo)), k1 = Math.ceil(Math.log10(hi));
    for (let k = k0; k <= k1; k++) for (const m of [1, 2, 5]) { const v = m * Math.pow(10, k); if (v >= lo && v <= hi) out.push(+v.toPrecision(12)); }
    if (out.length <= maxN) return out;
    const dec = out.filter(v => /^[1-9]0*(\.0+)?$|^0\.0*1$/.test(String(v)) || Math.abs(Math.log10(v) - Math.round(Math.log10(v))) < 1e-9);
    return dec.length >= 2 ? dec : out.filter((_, i) => i % 2 === 0);
  }
  function padDomain(lo, hi, f = 0.06) {
    if (!(hi > lo)) { const d = Math.abs(lo) * 0.05 || 1; return [lo - d, hi + d]; }
    const p = (hi - lo) * f;
    return [lo - p, hi + p];
  }
  function padLog(lo, hi, f = 0.06) {
    const a = Math.log10(lo), b = Math.log10(hi), [x, y] = padDomain(a, b, f);
    return [Math.pow(10, x), Math.pow(10, y)];
  }
  function fmtNum(v) {
    if (v == null || !Number.isFinite(v)) return "—";
    if (Math.abs(v) >= 1000) return v.toLocaleString("en-US", { maximumFractionDigits: 0 });
    return Number.isInteger(v) ? String(v) : v.toFixed(Math.abs(v) < 10 ? 2 : 1);
  }
  const row = (color, name, val) => `<div><i style="background:${color}"></i>${name}<span>${val}</span></div>`;
  function legend(box, items) {
    if (!items || !items.length) return;
    const lg = document.createElement("div");
    lg.className = "cvc-legend";
    lg.innerHTML = items.filter(Boolean).map(i => i.note ? `<span class="cvc-note">${esc(i.note)}</span>`
      : `<span><i style="background:${i.hollow ? "transparent" : i.color};border:1.5px solid ${i.color}${i.dash ? ";border-style:dashed" : ""}"></i>${esc(i.name)}</span>`).join("");
    box.appendChild(lg);
  }
  /* Tooltip wiring: `onMove(mx,my)` gets viewBox coordinates and returns tooltip html (or null to hide). */
  function wireTip(svg, box, tip, W, onMove, onLeave) {
    svg.addEventListener("mousemove", e => {
      const r = svg.getBoundingClientRect(), k = W / (r.width || W);
      const html = onMove((e.clientX - r.left) * k, (e.clientY - r.top) * k);
      if (!html) { tip.style.display = "none"; return; }
      tip.innerHTML = html;
      tip.style.display = "block";
      const b = box.getBoundingClientRect();
      let x = e.clientX - b.left + 14, y = e.clientY - b.top + 12;
      if (x + tip.offsetWidth > b.width - 2) x = Math.max(0, e.clientX - b.left - tip.offsetWidth - 14);
      if (y + tip.offsetHeight > b.height - 2) y = Math.max(0, y - tip.offsetHeight - 24);
      tip.style.left = x + "px";
      tip.style.top = y + "px";
    });
    svg.addEventListener("mouseleave", () => { tip.style.display = "none"; if (onLeave) onLeave(); });
  }

  /* ---------------------------------------------------------------- time helpers */
  const ts = d => typeof d === "number" ? d : Date.parse(String(d).length === 10 ? d + "T00:00:00Z" : d);
  const iso = t => new Date(t).toISOString().slice(0, 10);
  const today = () => new Date().toISOString().slice(0, 10);
  const shiftDate = (d, days) => new Date(ts(d) + days * 864e5).toISOString().slice(0, 10);
  function monthTicks(t0, t1, maxN = 8) {
    const d = new Date(t0);
    d.setUTCDate(1); d.setUTCHours(0, 0, 0, 0);
    if (d.getTime() < t0) d.setUTCMonth(d.getUTCMonth() + 1);
    const all = [];
    while (d.getTime() <= t1) { all.push(d.getTime()); d.setUTCMonth(d.getUTCMonth() + 1); }
    const step = Math.max(1, Math.ceil(all.length / maxN));
    return all.filter((_, i) => i % step === 0);
  }
  const monthLabel = (t, year) => {
    const d = new Date(t);
    return MON[d.getUTCMonth()] + (year || d.getUTCMonth() === 0 ? " " + String(d.getUTCFullYear()).slice(2) : "");
  };
  /* Month ticks for a ~1y window, January ticks for multi-year rating histories. */
  function timeTicks(t0, t1, maxN = 8) {
    const yrs = (t1 - t0) / (365.25 * 864e5);
    if (yrs <= 2.5) return monthTicks(t0, t1, maxN).map((t, i) => ({ t, label: monthLabel(t, i === 0) }));
    const d = new Date(t0);
    d.setUTCMonth(0, 1); d.setUTCHours(0, 0, 0, 0);
    if (d.getTime() < t0) d.setUTCFullYear(d.getUTCFullYear() + 1);
    const all = [];
    while (d.getTime() <= t1) { all.push(d.getTime()); d.setUTCFullYear(d.getUTCFullYear() + 1); }
    const step = Math.max(1, Math.ceil(all.length / maxN));
    return all.filter((_, i) => i % step === 0).map(t => ({ t, label: String(new Date(t).getUTCFullYear()) }));
  }
  function nearest(pts, t) {
    let lo = 0, hi = pts.length - 1;
    while (lo < hi) { const m = (lo + hi) >> 1; if (pts[m][0] < t) lo = m + 1; else hi = m; }
    const a = pts[lo], b = pts[lo - 1];
    return b && Math.abs(b[0] - t) < Math.abs(a[0] - t) ? b : a;
  }

  /* ---------------------------------------------------------------- redraw on resize
     Every public draw registers (box → redraw). A shared ResizeObserver (window resize as the fallback) redraws a
     box whose width changed by 2px or more; boxes that left the document are forgotten. */
  const REG = new Map(), pending = new Set();
  let RO = null, raf = 0;
  function flush() {
    raf = 0;
    for (const box of pending) {
      const fn = REG.get(box);
      if (!fn) continue;
      if (!box.isConnected) { REG.delete(box); if (RO) RO.unobserve(box); continue; }
      const w = box.clientWidth;
      if (!w || Math.abs(w - (box.__cvcW || 0)) < 2) continue;
      try { fn(); } catch (e) { console.error("CVC redraw failed", e); }
    }
    pending.clear();
  }
  function queue(box) { pending.add(box); if (!raf) raf = requestAnimationFrame(flush); }
  function keep(box, fn) {
    if (!box) return;
    REG.set(box, fn);
    if (!RO && typeof ResizeObserver === "function") RO = new ResizeObserver(es => { for (const e of es) queue(e.target); });
    if (RO) RO.observe(box);
  }
  window.addEventListener("resize", () => { REG.forEach((_, box) => queue(box)); });
  const resizable = draw => (box, o) => { if (!box) return; const fn = () => draw(box, o); fn(); keep(box, fn); };
  function redraw(box) { if (box) { const fn = REG.get(box); if (fn) fn(); return; } REG.forEach(fn => fn()); }

  /* ---------------------------------------------------------------- line chart (time x, dual y)
     series: [{name, pts:[[date, v]…], axis:"l"|"r"|"free", color, width, dash, fmt, axisFmt, faint}]. A "free" series is
     scaled to its own range and drawn faint with no axis (the 10y Treasury behind a price chart). A `faint` series (a
     peer behind the subject) is drawn thin and pale and left out of the legend; the one nearest the cursor lights up
     (in `o.hotColor` when given) and is the only faint one named in the tooltip. A series with an `endLabel`
     ("SNPS +9.6%") is named at the right edge beside its last point (`endMuted` for the lighter weight); the right
     margin widens to fit. o: {series, height, empty, legend
     (false | items), note, ref (a left-axis value drawn as a reference line, 100 on a rebased chart), hotColor,
     tipExtra(t) → extra tooltip html}. */
  function lineChart(box, o = {}) {
    const H = o.height || 260, { svg, tip, W } = frame(box, H);
    const series = (o.series || []).map(s => ({
      ...s,
      pts: (s.pts || []).filter(p => p && p[1] != null && Number.isFinite(+p[1])).map(p => [ts(p[0]), +p[1]])
        .filter(p => Number.isFinite(p[0])).sort((a, b) => a[0] - b[0]),
    })).filter(s => s.pts.length);
    if (!series.length) { empty(svg, W, H, o.empty); return; }
    const hasR = series.some(s => s.axis === "r");
    const ends = series.filter(s => !s.faint && s.endLabel);         // named at the right edge (name + last value)
    const endW = ends.length ? Math.min(130, 10 + Math.max(...ends.map(s => String(s.endLabel).length)) * 6.3) : 0;
    const P = { l: 54, r: Math.max(hasR ? 54 : 14, endW), t: 12, b: 26 };
    const x0 = Math.min(...series.map(s => s.pts[0][0])), x1 = Math.max(...series.map(s => s.pts[s.pts.length - 1][0]));
    const sx = linScale(x0, x1, P.l, W - P.r);
    const axes = {};
    for (const a of ["l", "r", "free"]) {
      const ss = series.filter(s => (s.axis || "l") === a);
      if (!ss.length) continue;
      const vs = ss.flatMap(s => s.pts.map(p => p[1]));
      if (a === "l" && isNum(o.ref)) vs.push(o.ref);
      const [lo, hi] = padDomain(Math.min(...vs), Math.max(...vs));
      axes[a] = { sy: linScale(lo, hi, H - P.b, P.t), ticks: a === "free" ? [] : niceTicks(lo, hi, 5), fmt: ss[0].axisFmt || ss[0].fmt || fmtNum };
    }
    const g = sv("g", {}, svg), base = axes.l || axes.r || axes.free;
    for (const t of base.ticks) sv("line", { x1: P.l, x2: W - P.r, y1: base.sy(t), y2: base.sy(t), class: "cvc-grid" }, g);
    if (axes.l && isNum(o.ref)) sv("line", { x1: P.l, x2: W - P.r, y1: axes.l.sy(o.ref), y2: axes.l.sy(o.ref), class: "cvc-zero" }, g);
    if (axes.l) for (const t of axes.l.ticks) text(g, P.l - 6, axes.l.sy(t) + 3, axes.l.fmt(t), "cvc-ax", "end");
    if (axes.r) for (const t of axes.r.ticks) text(g, W - P.r + 6, axes.r.sy(t) + 3, axes.r.fmt(t), "cvc-ax", "start");
    for (const tk of timeTicks(x0, x1, Math.max(3, Math.min(8, Math.floor((W - P.l - P.r) / 62))))) {
      text(g, sx(tk.t), H - 8, tk.label, "cvc-ax", "middle");
      sv("line", { x1: sx(tk.t), x2: sx(tk.t), y1: H - P.b, y2: H - P.b + 4, class: "cvc-grid" }, g);
    }
    const solid = series.filter(s => !s.faint), faint = series.filter(s => s.faint), pathOf = new Map();
    for (const s of [...faint, ...solid]) {                        // faint lines first, so the subject sits on top
      const ax = axes[s.axis || "l"];
      const d = s.pts.map((p, i) => (i ? "L" : "M") + sx(p[0]).toFixed(1) + " " + ax.sy(p[1]).toFixed(1)).join("");
      pathOf.set(s, sv("path", { d, fill: "none", "stroke-linejoin": "round", "stroke-linecap": "round", class: s.faint ? "cvc-faint" : null,
        style: `stroke:${s.color || PAL.blue};stroke-width:${s.width || 1.6};${s.dash ? `stroke-dasharray:${s.dash};` : ""}${s.axis === "free" ? "opacity:.5;" : ""}` }, svg));
    }
    if (ends.length) {                                               // end labels: pushed apart, kept inside the plot
      const lab = ends.map(s => { const p = s.pts[s.pts.length - 1]; return { s, y: Math.max(P.t, Math.min(H - P.b, axes[s.axis || "l"].sy(p[1]))) }; })
        .sort((a, b) => a.y - b.y);
      for (let i = 1; i < lab.length; i++) if (lab[i].y - lab[i - 1].y < 11) lab[i].y = lab[i - 1].y + 11;
      const over = lab[lab.length - 1].y - (H - P.b + 2);
      if (over > 0) for (const l of lab) l.y -= over;
      for (const l of lab) text(svg, W - P.r + 5, l.y + 3.5, l.s.endLabel, "cvc-end" + (l.s.endMuted ? " cvc-med" : ""), "start", { style: `fill:${l.s.color || PAL.blue}` });
    }
    const hl = sv("line", { y1: P.t, y2: H - P.b, class: "cvc-hl", style: "display:none" }, svg);
    const dots = solid.map(s => sv("circle", { r: 3, style: `fill:${s.color || PAL.blue};display:none` }, svg));
    const hotDot = sv("circle", { r: 3, style: `fill:${o.hotColor || PAL.muted};display:none` }, svg);
    let hot = null;
    const setHot = s => {
      if (hot === s) return;
      if (hot) { const e = pathOf.get(hot); e.classList.remove("cvc-hot"); e.style.stroke = hot.color || PAL.blue; }
      hot = s;
      if (s) { const e = pathOf.get(s); e.classList.add("cvc-hot"); if (o.hotColor) e.style.stroke = o.hotColor; }
    };
    const off = () => { hl.style.display = "none"; dots.forEach(d => { d.style.display = "none"; }); hotDot.style.display = "none"; setHot(null); };
    wireTip(svg, box, tip, W, (mx, my) => {
      if (mx < P.l || mx > W - P.r) { off(); return null; }
      const t = sx.inv(mx);
      let html = "", tAt = null;
      solid.forEach((s, i) => {
        const p = nearest(s.pts, t);
        if (tAt === null || Math.abs(p[0] - t) < Math.abs(tAt - t)) tAt = p[0];
        const far = Math.abs(p[0] - t) > 5 * 864e5;               // series that stops earlier than the cursor
        dots[i].style.display = far ? "none" : "";
        dots[i].setAttribute("cx", sx(p[0]));
        dots[i].setAttribute("cy", axes[s.axis || "l"].sy(p[1]));
        html += row(s.color || PAL.blue, esc(s.name), (s.fmt || fmtNum)(p[1]) + (far ? ` <em>${iso(p[0])}</em>` : ""));
      });
      let best = null, bd = Infinity;                               // the faint line nearest the cursor, vertically
      for (const s of faint) {
        const p = nearest(s.pts, t);
        if (Math.abs(p[0] - t) > 5 * 864e5) continue;
        const dy = Math.abs(axes[s.axis || "l"].sy(p[1]) - my);
        if (dy < bd) { bd = dy; best = { s, p }; }
      }
      setHot(best ? best.s : null);
      if (best) {
        if (tAt === null) tAt = best.p[0];
        hotDot.setAttribute("cx", sx(best.p[0])); hotDot.setAttribute("cy", axes[best.s.axis || "l"].sy(best.p[1])); hotDot.style.display = "";
        html += row(o.hotColor || best.s.color || PAL.blue, `${esc(best.s.name)} <em>nearest line</em>`, (best.s.fmt || fmtNum)(best.p[1]));
      } else hotDot.style.display = "none";
      if (tAt === null) { off(); return null; }
      hl.setAttribute("x1", sx(tAt)); hl.setAttribute("x2", sx(tAt)); hl.style.display = "";
      return `<b>${iso(tAt)}</b>` + html + (o.tipExtra ? o.tipExtra(tAt) || "" : "");
    }, off);
    if (o.legend !== false) legend(box, Array.isArray(o.legend) ? o.legend
      : [...solid.map(s => ({ name: s.name, color: s.color || PAL.blue, dash: s.dash })), o.note ? { note: o.note } : null]);
  }

  /* ---------------------------------------------------------------- step chart (rating history)
     Single series: `pts` [{date, code}] (or [[date, code]]) with the 10-per-notch code; the level holds until the next
     action. Multi-series: `series` [{name, pts, color, dash, labelOf}] — one line per agency on one shared notch axis
     (axis labels from `labelOf`, each series' tooltip in its own spelling); lines at the same notch are nudged apart by
     a couple of pixels so two agencies on one level both stay visible. A one-point trail draws as a flat line from its
     date. `end` extends the last level to the as-of date; the IG/HY boundary (between 660 and 650) is drawn at 655
     when in range. */
  function stepChart(box, o = {}) {
    const H = o.height || 190, { svg, tip, W } = frame(box, H);
    const prep = pts => {
      const p = (pts || []).map(x => Array.isArray(x) ? { date: x[0], code: x[1] } : x)
        .filter(x => x && x.code != null && x.date && isNum(+x.code))
        .map(x => ({ t: ts(x.date), code: +x.code, date: String(x.date).slice(0, 10) })).filter(x => isNum(x.t)).sort((a, b) => a.t - b.t);
      return p.filter((x, i) => !i || x.code !== p[i - 1].code);
    };
    const labelOf = o.labelOf || String;
    const series = (o.series ? o.series.map(s => ({ ...s, pts: prep(s.pts) })) : [{ name: o.name, pts: prep(o.pts), color: o.color }])
      .filter(s => s.pts.length).map(s => ({ ...s, color: s.color || PAL.blue, labelOf: s.labelOf || labelOf }));
    if (!series.length) { empty(svg, W, H, o.empty || "no rating history"); return; }
    const all = series.flatMap(s => s.pts), n = series.length;
    const P = { l: 46, r: 16, t: 14, b: 26 };
    const tFirst = Math.min(...all.map(p => p.t)), tLast = Math.max(...all.map(p => p.t));
    const tEnd = Math.max(o.end ? ts(o.end) || 0 : 0, tLast + 864e5);
    const span = Math.max(tEnd - tFirst, 180 * 864e5);
    const x0 = tFirst - span * 0.04, x1 = tEnd + span * 0.02;
    const sx = linScale(x0, x1, P.l, W - P.r);
    const codes = all.map(p => p.code), cLo = Math.min(...codes) - 10, cHi = Math.max(...codes) + 10;
    const sy = linScale(cLo, cHi, H - P.b, P.t);
    const notches = [];
    for (let c = Math.ceil(cLo / 10) * 10; c <= cHi + 1e-6; c += 10) notches.push(c);
    const every = notches.length > 9 ? 2 : 1;
    notches.forEach((c, i) => {
      sv("line", { x1: P.l, x2: W - P.r, y1: sy(c), y2: sy(c), class: "cvc-grid" }, svg);
      if (i % every === 0) text(svg, P.l - 6, sy(c) + 3, labelOf(c), "cvc-ax", "end");
    });
    if (655 > cLo && 655 < cHi) {
      sv("line", { x1: P.l, x2: W - P.r, y1: sy(655), y2: sy(655), class: "cvc-junk" }, svg);
      text(svg, P.l + 4, sy(655) + 10, "junk ↓", "cvc-ax", "start");
    }
    for (const tk of timeTicks(x0, x1, Math.max(3, Math.min(7, Math.floor((W - P.l - P.r) / 62))))) {
      text(svg, sx(tk.t), H - 8, tk.label, "cvc-ax", "middle");
      sv("line", { x1: sx(tk.t), x2: sx(tk.t), y1: H - P.b, y2: H - P.b + 4, class: "cvc-grid" }, svg);
    }
    const nudge = i => n > 1 ? (i - (n - 1) / 2) * 2.4 : 0;
    series.forEach((s, si) => {
      const dy = nudge(si); let d = "";
      s.pts.forEach((p, i) => {
        const x = sx(p.t), y = sy(p.code) + dy;
        d += i ? `V${y.toFixed(1)}` : `M${x.toFixed(1)} ${y.toFixed(1)}`;
        d += `H${(i < s.pts.length - 1 ? sx(s.pts[i + 1].t) : sx(tEnd)).toFixed(1)}`;
      });
      sv("path", { d, fill: "none", "stroke-linejoin": "round", style: `stroke:${s.color};stroke-width:1.8;${s.dash ? `stroke-dasharray:${s.dash};` : ""}` }, svg);
    });
    series.forEach((s, si) => {
      const dy = nudge(si);
      s.pts.forEach((p, i) => {
        const up = i ? p.code > s.pts[i - 1].code : null;
        sv("circle", { cx: sx(p.t), cy: sy(p.code) + dy, r: i ? 3.8 : 2.6,
          style: `fill:${up == null ? PAL.muted : up ? PAL.green : PAL.red};stroke:${n > 1 ? s.color : "var(--panel)"};stroke-width:1.2` }, svg);
      });
    });
    const levelAt = (pts, t) => { let c = null; for (const p of pts) { if (p.t <= t) c = p; else break; } return c; };
    wireTip(svg, box, tip, W, mx => {
      let best = null, bd = 14;
      series.forEach(s => s.pts.forEach((p, i) => { const dx = Math.abs(sx(p.t) - mx); if (dx < bd) { bd = dx; best = { s, p, i }; } }));
      if (!best) return null;
      const { s, p, i } = best, q = s.pts[i - 1], k = q ? (p.code - q.code) / 10 : 0;
      let html = `<b>${p.date}</b>` + row(q ? (k > 0 ? PAL.green : PAL.red) : s.color,
        (n > 1 ? esc(s.name) + " " : "") + (q ? `${s.labelOf(q.code)} → ${s.labelOf(p.code)}` : `${s.labelOf(p.code)} (start of trail)`), q ? (k > 0 ? "+" : "") + k : "");
      if (n > 1) for (const t of series) { if (t === s) continue; const l = levelAt(t.pts, p.t); html += row(t.color, esc(t.name), l ? t.labelOf(l.code) : "—"); }
      return html;
    });
    if (o.series && o.legend !== false) legend(box, [...series.map(s => ({ name: s.name, color: s.color, dash: s.dash })), o.note ? { note: o.note } : null]);
  }

  /* ---------------------------------------------------------------- scatter with overlay lines
     points: [{x, y, label, hollow, color, r, self}]; lines: [{name, pts:[[x,y]…], color, dash, width, dots}];
     xTicks: optional [{v,label}] for an ordinal axis. Peer-scatter additions (all opt-in, so the issuer curve draws
     exactly as on the bonds site): logX / logY (a log10 axis; non-positive values are dropped), labels (each point's
     label beside it where it fits, the `self` point's always), diag (the y = x line, captioned with the string given or
     "priced as delivered"; x and y then share one domain so the vertical gap to the line reads in the axis unit),
     medians ({x, y} as a faint dashed crosshair), zero (0-lines on linear axes that straddle zero). */
  function scatterChart(box, o = {}) {
    const H = o.height || 280, { svg, tip, W } = frame(box, H);
    const okX = v => Number.isFinite(v) && (!o.logX || v > 0), okY = v => Number.isFinite(v) && (!o.logY || v > 0);
    const pts = (o.points || []).filter(p => p && okX(p.x) && okY(p.y));
    const lines = (o.lines || []).map(l => ({ ...l, pts: (l.pts || []).filter(p => okX(p[0]) && okY(p[1])).sort((a, b) => a[0] - b[0]) }))
      .filter(l => l.pts.length > 1);
    if (!pts.length && !lines.length) { empty(svg, W, H, o.empty); return; }
    const xs = [...pts.map(p => p.x), ...lines.flatMap(l => l.pts.map(p => p[0]))];
    const ys = [...pts.map(p => p.y), ...lines.flatMap(l => l.pts.map(p => p[1]))];
    const P = { l: 50, r: 16, t: 14, b: 30 };
    const same = o.diag && !o.xDomain && !o.yDomain && !o.logX === !o.logY;
    const xv = same ? [...xs, ...ys] : xs, yv = same ? [...xs, ...ys] : ys;
    const [xlo, xhi] = o.xDomain || (o.logX ? padLog : padDomain)(Math.min(...xv), Math.max(...xv), same ? 0.06 : 0.04);
    const [ylo, yhi] = o.yDomain || (same ? [xlo, xhi] : (o.logY ? padLog : padDomain)(Math.min(...yv), Math.max(...yv), 0.08));
    const sx = (o.logX ? logScale : linScale)(xlo, xhi, P.l, W - P.r), sy = (o.logY ? logScale : linScale)(ylo, yhi, H - P.b, P.t);
    const yFmt = o.yFmt || fmtNum, xFmt = o.xFmt || fmtNum;
    for (const t of o.logY ? logTicks(ylo, yhi, 6) : niceTicks(ylo, yhi, 5)) {
      sv("line", { x1: P.l, x2: W - P.r, y1: sy(t), y2: sy(t), class: "cvc-grid" }, svg);
      text(svg, P.l - 6, sy(t) + 3, yFmt(t), "cvc-ax", "end");
    }
    const xn = Math.max(3, Math.min(8, Math.floor((W - P.l - P.r) / 56)));
    const xt = o.xTicks || (o.logX ? logTicks(xlo, xhi, xn) : niceTicks(xlo, xhi, xn)).map(v => ({ v, label: xFmt(v) }));
    for (const tk of xt) {
      if (tk.v < xlo || tk.v > xhi) continue;
      sv("line", { x1: sx(tk.v), x2: sx(tk.v), y1: H - P.b, y2: H - P.b + 4, class: "cvc-grid" }, svg);
      text(svg, sx(tk.v), H - 9, tk.label, "cvc-ax", "middle");
    }
    if (o.zero && !o.logY && ylo < 0 && yhi > 0) sv("line", { x1: P.l, x2: W - P.r, y1: sy(0), y2: sy(0), class: "cvc-zero" }, svg);
    if (o.zero && !o.logX && xlo < 0 && xhi > 0) sv("line", { x1: sx(0), x2: sx(0), y1: P.t, y2: H - P.b, class: "cvc-zero" }, svg);
    const caps = [], capW = s => String(s).length * 5.3 + 2;          // caption boxes: point labels steer around them
    if (o.xLabel) { text(svg, W - P.r, H - P.b - 5, o.xLabel, "cvc-lab", "end"); caps.push({ x0: W - P.r - capW(o.xLabel), x1: W - P.r, y0: H - P.b - 14, y1: H - P.b - 3 }); }
    if (o.yLabel) { text(svg, P.l + 4, P.t + 4, o.yLabel, "cvc-lab", "start"); caps.push({ x0: P.l + 4, x1: P.l + 4 + capW(o.yLabel), y0: P.t - 5, y1: P.t + 6 }); }
    if (o.medians) {
      const { x: mX, y: mY } = o.medians;
      if (isNum(mX) && mX > xlo && mX < xhi) sv("line", { x1: sx(mX), x2: sx(mX), y1: P.t, y2: H - P.b, class: "cvc-hl" }, svg);
      if (isNum(mY) && mY > ylo && mY < yhi) sv("line", { x1: P.l, x2: W - P.r, y1: sy(mY), y2: sy(mY), class: "cvc-hl" }, svg);
    }
    if (o.diag) {                                                  // y = x, sampled so a mixed lin/log pair still draws true
      const a = Math.max(xlo, ylo), b = Math.min(xhi, yhi), N = 32;
      if (b > a) {
        const vs = Array.from({ length: N + 1 }, (_, i) => o.logX && o.logY ? a * Math.pow(b / a, i / N) : a + (b - a) * i / N);
        sv("path", { d: vs.map((v, i) => (i ? "L" : "M") + sx(v).toFixed(1) + " " + sy(v).toFixed(1)).join(""), fill: "none",
          style: `stroke:${PAL.amber};stroke-width:1.3;stroke-dasharray:6 4;opacity:.85` }, svg);
        const q = vs[Math.round(N * 0.86)], cap = typeof o.diag === "string" ? o.diag : "priced as delivered";   // above-left of a point near the top end
        const cx = sx(q) - 4, cy = Math.max(P.t + 9, sy(q) - 6);
        text(svg, cx, cy, cap, "cvc-lab", "end");
        caps.push({ x0: cx - capW(cap), x1: cx, y0: cy - 9, y1: cy + 2 });
      }
    }
    for (const l of lines) {
      const d = l.pts.map((p, i) => (i ? "L" : "M") + sx(p[0]).toFixed(1) + " " + sy(p[1]).toFixed(1)).join("");
      sv("path", { d, fill: "none", "stroke-linejoin": "round",
        style: `stroke:${l.color || PAL.muted};stroke-width:${l.width || 1.5};${l.dash ? `stroke-dasharray:${l.dash};` : ""}` }, svg);
      if (l.dots) for (const p of l.pts) sv("circle", { cx: sx(p[0]), cy: sy(p[1]), r: 3, style: `fill:${l.color || PAL.muted}` }, svg);
    }
    for (const p of [...pts.filter(q => !q.self), ...pts.filter(q => q.self)]) {   // the subject last, on top
      const c = p.color || PAL.blue;
      sv("circle", { cx: sx(p.x), cy: sy(p.y), r: p.r || 3.6,
        style: p.hollow ? `fill:var(--panel);stroke:${c};stroke-width:1.5` : p.self ? `fill:${c};stroke:var(--panel);stroke-width:1.5` : `fill:${c};opacity:.85` }, svg);
    }
    if (o.labels) {                                                // greedy placement: right, left, above, below; skip on collision
      const placed = [...caps, ...pts.map(p => { const r = (p.r || 3.6) + 1; return { x0: sx(p.x) - r, x1: sx(p.x) + r, y0: sy(p.y) - r, y1: sy(p.y) + r }; })];
      const hit = b => placed.some(q => b.x0 < q.x1 && b.x1 > q.x0 && b.y0 < q.y1 && b.y1 > q.y0);
      for (const p of [...pts.filter(q => q.self), ...pts.filter(q => !q.self)]) {
        const s = String(p.label ?? ""); if (!s) continue;
        const cx = sx(p.x), cy = sy(p.y), w = s.length * (p.self ? 6.3 : 5.5) + 2, h = 10, r = (p.r || 3.6) + 3;
        let done = false;
        for (const [x, y, anc] of [[cx + r, cy + 3, "start"], [cx - r, cy + 3, "end"], [cx, cy - r - 1, "middle"], [cx, cy + r + 8, "middle"]]) {
          const bx = anc === "start" ? x : anc === "end" ? x - w : x - w / 2, b = { x0: bx, x1: bx + w, y0: y - h + 2, y1: y + 2 };
          if (b.x0 < P.l - 4 || b.x1 > W - 2 || b.y0 < 0 || b.y1 > H - P.b + 2 || hit(b)) continue;
          text(svg, x, y, s, "cvc-ptlab" + (p.self ? " cvc-self" : ""), anc);
          placed.push(b); done = true; break;
        }
        if (!done && p.self) text(svg, cx + r, cy + 3, s, "cvc-ptlab cvc-self", "start");
      }
    }
    const ring = sv("circle", { r: 6, class: "cvc-ring", style: "display:none" }, svg);
    wireTip(svg, box, tip, W, (mx, my) => {
      let best = null, bd = 12;
      for (const p of pts) { const dd = Math.hypot(sx(p.x) - mx, sy(p.y) - my); if (dd < bd) { bd = dd; best = p; } }
      if (!best) { ring.style.display = "none"; return null; }
      ring.setAttribute("cx", sx(best.x)); ring.setAttribute("cy", sy(best.y)); ring.setAttribute("r", (best.r || 3.6) + 2.4); ring.style.display = "";
      return o.tipOf ? o.tipOf(best) : `<b>${esc(best.label || "")}</b>` + row(best.color || PAL.blue, xFmt(best.x), yFmt(best.y));
    }, () => { ring.style.display = "none"; });
    if (o.legend) legend(box, o.legend);
  }

  /* ---------------------------------------------------------------- rating scale
     10 per notch: 750 AAA … 660 BBB- (last investment grade) … 500 NR; junk below 660 (the chart line at 655). S&P and
     Fitch share one spelling; Moody's spells the same code its own way (730 = AA / Aa2). */
  const SP_L = { 750: "AAA", 740: "AA+", 730: "AA", 720: "AA-", 710: "A+", 700: "A", 690: "A-", 680: "BBB+", 670: "BBB", 660: "BBB-",
    650: "BB+", 640: "BB", 630: "BB-", 620: "B+", 610: "B", 600: "B-", 590: "CCC+", 580: "CCC", 570: "CCC-", 560: "CC", 550: "C", 540: "SD", 530: "D", 500: "NR" };
  const MD_L = { 750: "Aaa", 740: "Aa1", 730: "Aa2", 720: "Aa3", 710: "A1", 700: "A2", 690: "A3", 680: "Baa1", 670: "Baa2", 660: "Baa3",
    650: "Ba1", 640: "Ba2", 630: "Ba3", 620: "B1", 610: "B2", 600: "B3", 590: "Caa1", 580: "Caa2", 570: "Caa3", 560: "Ca", 550: "C", 540: "C", 530: "D", 500: "NR" };
  const AGENCY = { snp: "S&P", moodys: "Moody's", fitch: "Fitch" };
  const AG_ORDER = ["snp", "moodys", "fitch"];
  // one line per agency: three far-apart hues plus a dash pattern each, so overlapping lines stay apart for every reader
  const AG_COLOR = { snp: PAL.blue, moodys: PAL.green, fitch: PAL.orange };
  const AG_DASH = { snp: "", moodys: "6 3", fitch: "2 3" };
  const LABEL_CODE = (() => {
    const m = {};
    for (const [c, l] of Object.entries(MD_L)) if (!(l.toUpperCase() in m)) m[l.toUpperCase()] = +c;
    for (const [c, l] of Object.entries(SP_L)) m[l] = +c;       // S&P wins the shared spellings (C, D, NR)
    return m;
  })();
  const snap = c => { const v = typeof c === "string" && c.trim() !== "" ? +c : c; return isNum(v) ? Math.round(v / 10) * 10 : null; };
  /* 'AA+' for 740; agency "moodys" (or "Moody's") gives Moody's spelling ('Aa1'). '—' when the code is missing. */
  function ratingLabel(code, agency) {
    const c = snap(code);
    if (c == null) return "—";
    const m = /^mood/i.test(String(agency || "")) ? MD_L : SP_L;
    return m[c] ?? (c > 750 ? m[750] : String(code));
  }
  /* The inverse: a label in S&P/Fitch or Moody's spelling → code ('BBB-' / 'Baa3' → 660); null when unknown. */
  function ratingCode(label) {
    if (label == null) return null;
    if (isNum(label)) return snap(label);
    const k = String(label).trim().replace(/[−–]/g, "-").toUpperCase();
    return k in LABEL_CODE ? LABEL_CODE[k] : null;
  }
  /* Colour band: 'aaa' (AAA…AA-) | 'a' | 'bbb' (BBB+…BBB-) | 'bb' | 'b' | 'ccc' (CCC+…C) | 'd' (SD/D) | 'nr'. A label
     is parsed when the code is missing (actions carry labels only). */
  function ratingClass(code, label) {
    let c = snap(code);
    if (c == null && label != null) c = ratingCode(label);
    if (c == null) return "nr";
    return c >= 720 ? "aaa" : c >= 690 ? "a" : c >= 660 ? "bbb" : c >= 630 ? "bb" : c >= 600 ? "b" : c >= 550 ? "ccc" : c > 500 ? "d" : "nr";
  }

  /* ---------------------------------------------------------------- panel helpers */
  const pairs = a => (Array.isArray(a) ? a : []).filter(p => Array.isArray(p) && p[0] != null && p[1] != null && isNum(+p[1]))
    .map(p => [ts(p[0]), +p[1]]).filter(p => isNum(p[0])).sort((a, b) => a[0] - b[0]);
  function atOrBefore(pts, t) {                                     // last point at or before t (pts ascending), else null
    let lo = 0, hi = pts.length - 1, ans = null;
    while (lo <= hi) { const m = (lo + hi) >> 1; if (pts[m][0] <= t) { ans = pts[m]; lo = m + 1; } else hi = m - 1; }
    return ans;
  }
  const median = a => { const v = a.filter(isNum).sort((x, y) => x - y), n = v.length; return n ? (n % 2 ? v[(n - 1) / 2] : (v[n / 2 - 1] + v[n / 2]) / 2) : null; };
  const signed = (v, dp = 1) => { if (!isNum(v)) return "—"; const r = +v.toFixed(dp); return (r > 0 ? "+" : r < 0 ? "−" : "") + num(Math.abs(r), dp); };
  const tipRow = (k, v) => `<div>${k}<span>${v}</span></div>`;
  const bare = s => String(s ?? "").replace(/^[^:]*:/, "");        // "FINRA:GOOG5025300" → "GOOG5025300"
  const plain = f => v => String(f(v) ?? "").replace(/<[^>]*>/g, "");   // formatters feed SVG text: no markup
  /* A panel never throws at its caller: bad input logs once and leaves an explicit message in the box. */
  const guard = (draw, what) => (box, d) => {
    try { draw(box, d || {}); }
    catch (e) { console.error(`CVC ${what} failed`, e); try { emptyBox(box, `${what} unavailable`); } catch (_) { /* box gone */ } }
  };

  /* ---------------------------------------------------------------- panel: relative performance
     {subject:{sym,name,closes:[[date,px]]}, peers:[{sym,name,closes}], label}. Every line rebased to 100 at the subject's
     first close (a peer that starts later is rebased at its own first close). Peers are faint, the one nearest the cursor
     lights up; the peer median is the per-date median of the rebased peer lines (each peer counts once, whatever its
     size), read as of each subject date so peers on other exchange calendars still line up. The median is drawn in
     the fixed orange (--cvc-orange), never --muted: several skins tint --muted toward the accent, which made the median
     and the subject line near-identical (owner report 2026-10-07); no skin has an orange accent. */
  function drawRelPerf(box, d) {
    const S = d.subject || {};
    const sp = pairs(S.closes).filter(p => p[1] > 0);
    if (sp.length < 2) { emptyBox(box, "no price history for the relative-performance chart", 200); return; }
    const t0 = sp[0][0], tN = sp[sp.length - 1][0], STALE = 7 * 864e5;
    const rebase = pts => {
      let b = atOrBefore(pts, t0);
      if (!b || t0 - b[0] > STALE) b = pts.find(p => p[0] >= t0);
      if (!b || !(b[1] > 0) || b[0] > tN) return [];
      const out = pts.filter(p => p[0] >= t0 && p[0] <= tN).map(p => [p[0], 100 * p[1] / b[1]]);
      if (b[0] < t0 && (!out.length || out[0][0] > t0)) out.unshift([t0, 100]);
      return out;
    };
    const subj = rebase(sp);
    const peers = (Array.isArray(d.peers) ? d.peers : []).filter(p => p && !p.self && !(S.sym && p.sym === S.sym))
      .map(p => ({ sym: p.sym, name: p.name, pts: rebase(pairs(p.closes).filter(q => q[1] > 0)) })).filter(p => p.pts.length >= 2);
    const peerVals = t => { const vs = []; for (const p of peers) { const q = atOrBefore(p.pts, t); if (q && t - q[0] <= STALE) vs.push(q[1]); } return vs; };
    const med = [];
    if (peers.length) for (const [t] of subj) { const vs = peerVals(t); if (vs.length) med.push([t, median(vs)]); }
    const last = a => a.length ? a[a.length - 1][1] : null;
    const fmt = v => `${num(v, 1)} <em>${signed(v - 100)}%</em>`, axisFmt = v => num(v, 0);
    const sName = S.sym || S.name || "this company";
    const series = [
      ...peers.map(p => ({ name: p.name && p.name !== p.sym ? `${p.sym} · ${p.name}` : p.sym || p.name || "peer", pts: p.pts, color: PAL.dim, width: 1.1, faint: true, fmt, axisFmt })),
      med.length > 1 ? { name: `peer median (${peers.length})`, pts: med, color: PAL.orange, width: 2, fmt, axisFmt,
        endLabel: `median ${signed(last(med) - 100)}%`, endMuted: true } : null,
      { name: sName, pts: subj, color: PAL.accent, width: 2.3, fmt, axisFmt, endLabel: `${sName} ${signed(last(subj) - 100)}%` },
    ].filter(Boolean);
    const rankAt = t => {                                           // 1 = best return since the start of the window
      const s = atOrBefore(subj, t), vs = s ? peerVals(t) : [];
      return vs.length ? tipRow(`${esc(sName)} rank`, `${1 + vs.filter(v => v > s[1]).length} of ${vs.length + 1}`) : "";
    };
    lineChart(box, {
      series, height: d.height || 260, ref: 100, hotColor: PAL.amber, empty: "no price history", tipExtra: peers.length ? rankAt : null,
      legend: [
        { name: `${sName} ${signed(last(subj) - 100)}%`, color: PAL.accent },
        med.length > 1 ? { name: `peer median ${signed(last(med) - 100)}%`, color: PAL.orange } : null,
        peers.length ? { name: `${peers.length} peer${peers.length === 1 ? "" : "s"}, faint (hover names one)`, color: PAL.dim } : null,
        { note: `${d.label ? d.label + " · " : ""}rebased to 100 on ${iso(t0)} · right edge = change over the window` },
      ],
    });
  }

  /* ---------------------------------------------------------------- panel: positioning scatter
     {rows:[{sym,name,x,y,self}], xLabel, yLabel, xFmt, yFmt, diag, logX, logY}: the subject filled and labelled, peers
     hollow (labelled when ≤ 20), a dashed crosshair at the peer medians, `diag` the y = x line ("priced as delivered", or
     the string given). xFmt / yFmt return plain text. Rows lacking a value, or ≤ 0 on a log axis, are counted in a note. */
  function drawScatter(box, d) {
    const rows = (Array.isArray(d.rows) ? d.rows : []).filter(Boolean);
    const both = rows.filter(r => isNum(r.x) && isNum(r.y));
    const vis = both.filter(r => (!d.logX || r.x > 0) && (!d.logY || r.y > 0));
    const xL = d.xLabel || "x", yL = d.yLabel || "y";
    if (!vis.length) { emptyBox(box, rows.length ? `no company has both ${xL} and ${yL}` : "no peers to plot", 200); return; }
    const xF = plain(d.xFmt || fmtNum), yF = plain(d.yFmt || fmtNum);
    const peersV = vis.filter(r => !r.self), selfV = vis.find(r => r.self), selfRow = rows.find(r => r.self);
    const lab = peersV.length <= 20;
    const points = vis.map(r => ({ x: r.x, y: r.y, self: !!r.self, hollow: !r.self, r: r.self ? 5.5 : 3.8, color: r.self ? PAL.accent : PAL.muted,
      label: r.self || lab ? String(r.sym || r.name || "") : "", row: r }));
    const medians = peersV.length >= 2 ? { x: median(peersV.map(r => r.x)), y: median(peersV.map(r => r.y)) } : null;
    const miss = rows.length - both.length, neg = both.length - vis.length, notes = [];
    if (selfRow && !selfV) notes.push(`${selfRow.sym || "this company"} not plotted: ${isNum(selfRow.x) && isNum(selfRow.y) ? "≤ 0 on a log axis" : "no value"}`);
    if (miss) notes.push(`${miss} of ${rows.length} without both values`);
    if (neg) notes.push(`${neg} not shown (≤ 0 on a log axis)`);
    const tipOf = p => {
      const r = p.row, gap = d.diag ? r.y - r.x : null;
      return `<b>${esc(r.name || r.sym || "")}${r.name && r.sym && r.name !== r.sym ? ` <em>${esc(r.sym)}</em>` : ""}</b>`
        + (r.self ? tipRow("<em>this company</em>", "") : "")
        + tipRow(esc(xL), esc(xF(r.x))) + tipRow(esc(yL), esc(yF(r.y)))
        + (isNum(gap) ? tipRow(gap >= 0 ? "above the line by" : "below the line by", num(Math.abs(gap), 1)) : "");
    };
    scatterChart(box, {
      points, height: d.height || 280, xLabel: d.xLabel, yLabel: d.yLabel, xFmt: xF, yFmt: yF, logX: !!d.logX, logY: !!d.logY,
      diag: d.diag || false, medians, zero: true, labels: true, tipOf, empty: "no peers to plot",
      legend: [
        selfV ? { name: `${selfV.sym || selfV.name || "this company"} (this company)`, color: PAL.accent } : null,
        peersV.length ? { name: `peers (${peersV.length})`, color: PAL.muted, hollow: true } : null,
        medians ? { name: "peer median", color: "var(--cvc-hl)", dash: true } : null,
        d.diag ? { name: typeof d.diag === "string" ? d.diag : "y = x: priced as delivered", color: PAL.amber, dash: true } : null,
        ...notes.map(n => ({ note: n })),
      ],
    });
  }

  /* ---------------------------------------------------------------- panel: rating history
     {row, asOf?, empty?}: one step line per agency from the pack's issuer-level trails (snp_hist / moodys_hist / fitch_hist,
     [[date, code]]); an agency without a trail is rebuilt from its actions (labels only → codes), with a synthetic start
     six months before the first action showing the level it moved from. Axis in S&P spelling, each agency's tooltip in
     its own; the junk line sits at 655; the last level runs to `asOf` (default today). `empty` words the box when no agency
     has a trail (tab fix, 2026-10-19: company.js says why — convertibles are rarely rated, or no TradingView family). */
  function drawRatingHistory(box, d) {
    const r = d.row;
    if (!r) { emptyBox(box, "no rating history on record", 150); return; }
    const acts = (Array.isArray(r.actions) ? r.actions : []).filter(a => a && a.date && AGENCY[a.agency])
      .slice().sort((a, b) => a.date < b.date ? -1 : a.date > b.date ? 1 : 0);
    const series = AG_ORDER.map(ag => {
      let pts = Array.isArray(r[ag + "_hist"]) ? r[ag + "_hist"] : [];
      if (!pts.length) {
        const a = acts.filter(x => x.agency === ag).map(x => ({ date: String(x.date).slice(0, 10), from: ratingCode(x.from_l), to: ratingCode(x.to_l) }))
          .filter(x => x.to != null);
        if (a.length) pts = [...(a[0].from != null ? [{ date: shiftDate(a[0].date, -180), code: a[0].from }] : []), ...a.map(x => ({ date: x.date, code: x.to }))];
      }
      return { name: AGENCY[ag], pts, color: AG_COLOR[ag], dash: AG_DASH[ag], labelOf: c => ratingLabel(c, ag) };
    }).filter(s => s.pts.length);
    stepChart(box, { series, end: d.asOf || today(), labelOf: c => ratingLabel(c), height: d.height || 190, empty: d.empty || "no rating history on record" });
  }

  /* ---------------------------------------------------------------- panel: bond vs stock
     {hist, us10y, stockName}: hist = bonds_hist/<sym>.json {bond{sym,desc,price}, stock{sym,close}}, us10y = _us10y.json
     {y}. Benchmark bond price on the left axis, stock close on the right, the US 10y yield faint on its own scale
     (clipped to the bond/stock window). "history seeding" when the file is missing or empty. */
  function drawBondVsStock(box, d) {
    const h = d.hist || {}, b = h.bond || {}, st = h.stock || {};
    const bp = pairs(b.price), sc = pairs(st.close);
    if (!bp.length && !sc.length) { emptyBox(box, "history seeding", 160); return; }
    const all = [...bp, ...sc], t0 = Math.min(...all.map(p => p[0])), t1 = Math.max(...all.map(p => p[0]));
    const us = pairs(d.us10y && d.us10y.y).filter(p => p[0] >= t0 && p[0] <= t1);
    const px = v => num(v, 2), series = [];
    if (bp.length) series.push({ name: "bond price", pts: bp, axis: "l", color: PAL.blue, width: 1.8, fmt: px, axisFmt: fmtNum });
    if (sc.length) series.push({ name: `${d.stockName || bare(st.sym) || "stock"} close`, pts: sc, axis: bp.length ? "r" : "l", color: PAL.orange, width: 1.6, fmt: px, axisFmt: fmtNum });
    if (us.length) series.push({ name: "US 10y yield", pts: us, axis: "free", color: PAL.muted, dash: "3 3", width: 1.2, fmt: v => num(v, 2) + "%" });
    const parts = [bp.length ? "bond price, left axis" : null, sc.length ? `stock close, ${bp.length ? "right" : "left"} axis` : null,
      us.length ? "10y Treasury yield faint" : null].filter(Boolean).join(" · ");
    lineChart(box, {
      series, height: d.height || 280, empty: "history seeding",
      note: `${b.desc ? `Benchmark bond ${b.desc}${b.sym ? ` (${bare(b.sym)})` : ""}: ` : ""}${parts} · since ${iso(t0)}`,
    });
  }

  /* ---------------------------------------------------------------- panel: issuer curve
     {row, curve}: row.bonds = [years, ytw, secured, distressed, price, ccy, sym]; one dot per priced bond (hollow =
     secured / pass-through, red = distressed). Grey: the government curve of row.main_ccy (curve.ccy_gov → TVC prefix;
     curve.treasury for US, curve.curves for the rest; Treasuries when the pack has no curve for that currency). Dashed:
     what same-rated peers trade at, calibration[bucket][official].median / 100 added to that curve at curve.bucket_mid
     (calibration_eu for EU families and mixed families whose face is mostly non-USD).
     Tab fix (2026-10-19): a row with no TradingView yield no longer draws an empty box. curveMode() picks what to plot:
     "ytw" (as above) → "est" (the pack's own estimated yield to maturity, slot 16, hollow dots; price + coupon, ignores
     calls; only when it covers at least half the bonds a coupon chart would show, else a lone estimate hides the rest)
     → "coupon" (no yield at all — convertibles, register listings with no price: the coupon fixed at issue, read
     off the description, convertibles violet, twin ISINs of one note folded into one dot, a note saying why there is no
     yield) → "none" (the empty box). Slots 15-17 are absent in an older pack: it then reads ytw / coupon only. */
  const TENORS = [["US01MY", "1M", 1 / 12], ["US03MY", "3M", 0.25], ["US06MY", "6M", 0.5], ["US01Y", "1Y", 1], ["US02Y", "2Y", 2], ["US03Y", "3Y", 3],
    ["US05Y", "5Y", 5], ["US07Y", "7Y", 7], ["US10Y", "10Y", 10], ["US20Y", "20Y", 20], ["US30Y", "30Y", 30]];
  const BUCKET_MID = { "1-3y": 2, "3-7y": 5, "7-15y": 11, "15-30y": 22.5 };
  const CCY_GOV = { USD: ["US", "Treasury curve", "US Treasuries"] };          // the pack's curve.ccy_gov carries every currency
  const yOf = v => isNum(v) ? v : v && isNum(v.y) ? v.y : null;               // pack values are numbers; the bonds site's are {y}
  function govPts(curve, cc) {
    const tr = curve.treasury || {}, cv = curve.curves || {};
    return TENORS.map(([k, , yrs]) => {
      const v = cc === "US" ? yOf(tr[k]) ?? yOf(cv[k]) : yOf(cv[cc + k.slice(2)]);
      return isNum(v) ? [yrs, v] : null;
    }).filter(Boolean);
  }
  function curveAt(p, yrs) {
    if (!p || !p.length) return null;
    if (yrs <= p[0][0]) return p[0][1];
    for (let i = 1; i < p.length; i++) if (yrs <= p[i][0]) { const [x0, y0] = p[i - 1], [x1, y1] = p[i]; return y0 + (y1 - y0) * (yrs - x0) / (x1 - x0); }
    return p[p.length - 1][1];
  }
  function peerLine(code, cal, gov, curve) {
    if (!cal || !isNum(code)) return [];
    const mids = curve.bucket_mid || BUCKET_MID;
    return (curve.buckets || Object.keys(mids)).map(b => {
      const c = cal[b] && cal[b][String(code)], mid = mids[b], ty = mid != null ? curveAt(gov, mid) : null;
      return c && isNum(c.median) && isNum(ty) ? [mid, ty + c.median / 100] : null;
    }).filter(Boolean);
  }
  const cpnOf = b => { const m = /(\d+(?:\.\d+)?)\s*%/.exec(String(b[7] || "")); return m ? +m[1] : null; };   // "2.75% 15-SEP-2032" → 2.75
  const CURVE_Y = { ytw: b => b[1], est: b => b[16], coupon: cpnOf };
  function curveMode(r) {
    const all = r && Array.isArray(r.bonds) ? r.bonds.filter(Array.isArray) : [];
    const n = m => all.filter(b => isNum(b[0]) && isNum(CURVE_Y[m](b))).length, ne = n("est"), nc = n("coupon");
    if (n("ytw")) return "ytw";
    if (ne && ne * 2 >= nc) return "est";
    return nc ? "coupon" : ne ? "est" : "none";
  }
  function drawIssuerCurve(box, d) {
    const r = d.row, curve = d.curve || {};
    const all = r && Array.isArray(r.bonds) ? r.bonds.filter(Array.isArray) : [], mode = curveMode(r);
    if (!r || mode === "none") {   // bond coverage (2026-10-14): unpriced / yield-less bonds are listed below the charts
      const un = all.filter(b => b[14] === 0).length;
      emptyBox(box, all.length ? `no yield or coupon to plot — ${all.length} bond${all.length === 1 ? "" : "s"} listed below${un ? ` (${un} unpriced)` : ""}` : "no priced corporate bonds", 160);
      return;
    }
    const yv = CURVE_Y[mode], est = mode === "est", cpn = mode === "coupon";
    const bonds = all.filter(b => isNum(b[0]) && isNum(yv(b)));
    let dots = bonds.map(b => ({ b, n: 1, conv: b[15] === 1 }));
    if (cpn) {   // one dot per note: a note listed under 2-3 ISINs (144A / RegS / registered) shares coupon and maturity
      const g = new Map();
      for (const p of dots) {
        const k = [p.b[0], yv(p.b), p.b[5] || ""].join("|"), q = g.get(k);
        if (!q) { g.set(k, p); continue; }
        q.n++; q.conv = q.conv || p.conv;
        if (q.b[14] === 0 && p.b[14] !== 0) q.b = p.b;   // the priced listing speaks for the note
      }
      dots = [...g.values()];
    }
    // a currency with no curve of its own (CNY, INR, JPY …) used to borrow the USD entry and label Treasuries with its own
    // code; it now reads as Treasuries (USD) with the "no curve on file" note, and the fallback charts draw no curve at all
    const govMap = curve.ccy_gov || CCY_GOV, mc = r.main_ccy || "USD", own = govMap[mc];
    const gp = own ? govPts(curve, own[0]) : [], onOwn = gp.length > 1;
    const gpts = onOwn ? gp : est || cpn ? [] : govPts(curve, "US"), govName = onOwn ? own[1] : "Treasury curve", govCcy = onOwn ? mc : "USD";
    const useEU = !!curve.calibration_eu && (r.mkt === "EU" || (r.mkt === "US+EU" && mc !== "USD"));
    const peer = cpn ? [] : peerLine(r.official, useEU ? curve.calibration_eu : curve.calibration, gpts, curve);
    const ccys = [...new Set(dots.map(p => p.b[5] || "USD"))];
    const points = dots.map(p => ({ x: p.b[0], y: yv(p.b), hollow: est || (!cpn && !!p.b[2]), label: bare(p.b[6]), b: p.b, n: p.n, conv: p.conv,
      color: p.b[3] ? PAL.red : cpn && p.conv ? PAL.violet : PAL.blue }));
    // the fallback charts hug their bonds (10y floor) instead of the 30y yield-curve frame; the curve is cut to fit
    const xMax = Math.max(est || cpn ? 10 : 30, ...points.map(p => p.x)) * 1.04;
    const fit = ps => est || cpn ? [...ps.filter(q => q[0] < xMax), ...(ps.length > 1 && ps[ps.length - 1][0] >= xMax ? [[xMax, curveAt(ps, xMax)]] : [])] : ps;
    const lines = [];
    if (gpts.length > 1) lines.push({ name: cpn ? `today’s ${govName} (${govCcy}), for scale` : `${govName} (${govCcy})`, pts: fit(gpts), color: PAL.orange, width: 1.4 });   // fixed orange, never --muted (skins tint it toward the accent)
    if (peer.length > 1) lines.push({ name: `${r.official_l || ratingLabel(r.official)} peers (${useEU ? "European" : "US"} calibration median)`, pts: fit(peer), color: PAL.amber, dash: "5 4", width: 1.4 });
    const others = ccys.filter(c => c !== govCcy), notes = [];
    // the pack ships priced corporate bonds only, the largest 80 by face when there are more
    const nAll = isNum(r.n_all) ? r.n_all : r.n;   // n_all: every known bond incl. unpriced (bond coverage)
    if (cpn) {   // why there is no yield: all convertible / nothing priced / priced but TradingView gives none
      const allConv = isNum(r.n_conv) && isNum(r.n_all) ? r.n_all > 0 && r.n_conv === r.n_all : all.every(b => b[15] === 1);
      const pxB = all.filter(b => b[14] !== 0 && isNum(b[4])), nPx = pxB.length, noPx = isNum(r.n_priced) ? r.n_priced === 0 : !nPx;
      const pl = `${nPx} priced bond${nPx === 1 ? "" : "s"}`;
      notes.push(allConv ? "no yields: all convertible — their price follows the share price, so there is no credit yield"
        : noPx ? "no yields: no prices on TradingView or IBKR — the bonds are listed from the register"
        : pxB.every(b => b[13] === "ibkr") ? `no yields: IBKR gives a price but no yield for the ${pl}`
        : `no yields: TradingView gives none for the ${pl} (callable, floating-rate and perpetual paper often has none)`);
      const folded = points.reduce((t, p) => t + p.n - 1, 0);
      if (folded) notes.push(`${folded} twin listing${folded === 1 ? "" : "s"} (the same note under another ISIN) share${folded === 1 ? "s" : ""} a dot`);
    } else if (isNum(nAll) && nAll > bonds.length) {
      notes.push(!est && bonds.length >= 80 ? `the ${bonds.length} largest priced bonds by face, of ${nAll}` : `${bonds.length} of ${nAll} bonds plotted (the rest have no ${est ? "estimate" : "yield"})`);
    }
    if (est || cpn) {
      const nPerp = all.filter(b => !isNum(b[0])).length;
      if (nPerp) notes.push(`${nPerp} perpetual${nPerp === 1 ? "" : "s"} not plotted (no maturity date)`);
    }
    if (!est) {
      const nEst = all.filter(b => !isNum(b[1]) && isNum(b[16])).length;
      if (nEst) notes.push(`${nEst} ${cpn ? "with" : "more with only"} our estimated yield — marked ~ in the list`);
    }
    if (others.length && !cpn) notes.push(`bonds in ${others.join(", ")} sit on their own government curves`);   // coupons: the curve is for scale only
    if (!onOwn && mc !== "USD") notes.push(`no ${mc} government curve on file${est || cpn ? "" : ": Treasuries shown"}`);
    const tipOf = p => {
      const b = p.b, cc = b[5] || "USD", y = yv(b), gy = cc === govCcy ? curveAt(gpts, b[0]) : null, sym = String(b[6] || "");
      const head = `<b>${esc(bare(sym) || "bond")}${sym.includes(":") ? ` <em>${esc(sym.split(":")[0])}</em>` : ""}</b>`;
      const px = b[14] !== 0 && isNum(b[4]) ? num(b[4], 2) : "no price";
      if (cpn) return head + (b[7] ? tipRow("bond", esc(b[7])) : "") + tipRow("coupon at issue", esc(String(y)) + "%")
        + tipRow("years to maturity", num(b[0], 1)) + tipRow("price", px) + tipRow("currency", esc(cc))
        + (isNum(b[16]) ? tipRow("our est. yield", num(b[16], 2) + "%") : "")
        + (p.conv ? tipRow("convertible", "yes — follows the share price") : "") + (p.n > 1 ? tipRow("listings (ISINs)", String(p.n)) : "");
      if (est) return head + tipRow("our est. yield", num(y, 2) + "%") + tipRow("years to maturity", num(b[0], 1))
        + (isNum(b[17]) ? tipRow(`est. spread vs government`, signed(b[17], 0) + " bp") : isNum(gy) ? tipRow(`spread vs ${esc(govName)}`, signed((y - gy) * 100, 0) + " bp") : "")
        + tipRow("price", px) + tipRow("currency", esc(cc)) + tipRow("estimate", "price + coupon, ignores calls")
        + (b[2] ? tipRow("secured / pass-through", "yes") : "") + (b[3] ? tipRow("distressed", "yes") : "");
      return head
        + tipRow("YTW", num(b[1], 2) + "%") + tipRow("years to maturity", num(b[0], 1))
        + (isNum(gy) ? tipRow(`spread vs ${esc(govName)}`, signed((b[1] - gy) * 100, 0) + " bp") : "")
        + tipRow("price", num(b[4], 2)) + tipRow("currency", esc(cc))
        + (b[2] ? tipRow("secured / pass-through", "yes") : "") + (b[3] ? tipRow("distressed", "yes") : "");
    };
    scatterChart(box, {
      points, lines, height: d.height || 300, xDomain: [0, xMax], xLabel: "years to maturity",
      yLabel: cpn ? "coupon at issue" : est ? "est. yield" : "YTW",
      yFmt: v => num(v, 2) + "%", xFmt: v => num(v, 0) + "y", empty: "no priced corporate bonds", tipOf,
      legend: [
        cpn ? (points.some(p => !p.conv && !p.b[3]) ? { name: "bond: coupon at issue", color: PAL.blue } : null)
          : est ? { name: "our estimated yield (price + coupon, ignores calls)", color: PAL.blue, hollow: true } : { name: "bond", color: PAL.blue },
        !est && !cpn && points.some(p => p.hollow) ? { name: "secured / pass-through", color: PAL.blue, hollow: true } : null,
        cpn && points.some(p => p.conv) ? { name: "convertible: low coupon, the option to swap into shares pays the rest", color: PAL.violet } : null,
        points.some(p => p.b[3]) ? { name: "distressed", color: PAL.red } : null,
        ...lines.map(l => ({ name: l.name, color: l.color, dash: l.dash })),
        ...notes.map(n => ({ note: n })),
      ],
    });
  }

  /* ---------------------------------------------------------------- the one global
     Every draw function clears its box, is safe to re-call and redraws itself when the box's width changes.
     CVC.redraw(box) forces one box (e.g. after un-hiding it); CVC.redraw() redraws every live box. */
  window.CVC = {
    version: "1",
    lineChart: resizable(lineChart), stepChart: resizable(stepChart), scatterChart: resizable(scatterChart),
    relPerf: resizable(guard(drawRelPerf, "relative performance")),
    scatter: resizable(guard(drawScatter, "positioning scatter")),
    ratingHistory: resizable(guard(drawRatingHistory, "rating history")),
    bondVsStock: resizable(guard(drawBondVsStock, "bond vs stock")),
    issuerCurve: resizable(guard(drawIssuerCurve, "issuer curve")), curveMode,
    ratingLabel, ratingClass, ratingCode,
    empty: resizable((box, msg) => emptyBox(box, msg)),
    redraw, PAL, fmtNum,
  };
})();
