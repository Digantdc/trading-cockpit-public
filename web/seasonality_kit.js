/* seasonality_kit.js — the numbers behind Macro ▸ 📅 Seasonality (2026-10-23). No DOM.
   One global, SeasonKit (and module.exports for node tests). It decodes the lazy daily packs, derives every
   per-year series the face shows, and carries the ONE evidence rule every label on the face uses:

     For a pattern we take one number per year (October's return minus the average of that year's other eleven
     months; H1 minus H2; …) and run a Student t-test on the mean. The label is
       Holds up — the Benjamini–Hochberg q (false-discovery control across every test on that screen) ≤ 0.10,
                  the early and late halves of the window agree in sign, and the median agrees with the mean;
       Leans    — p ≤ 0.10 before the correction and the halves agree;
       Noise    — anything else; Too few — under 8 years.
   Deterministic on purpose (no bootstrap): the browser recomputes it for any window, currency or year filter and
   pipeline/seasonality_stats.py reproduces it exactly, which tests/seasonality_kit.test.js checks. */
(function (root) {
  'use strict';
  const K = {};
  const fin = v => typeof v === 'number' && isFinite(v);
  K.fin = fin;
  const vals = a => { const o = []; if (a) for (const v of a) if (fin(v)) o.push(v); return o; };
  K.vals = vals;
  K.mean = a => { const v = vals(a); if (!v.length) return null; let s = 0; for (const x of v) s += x; return s / v.length; };
  K.median = a => {
    const v = vals(a).sort((x, y) => x - y), n = v.length;
    if (!n) return null;
    return n % 2 ? v[(n - 1) / 2] : (v[n / 2 - 1] + v[n / 2]) / 2;
  };
  /* linear interpolation between order statistics (numpy's default), on an already sorted finite array */
  K.qs = (sorted, q) => {
    const n = sorted.length;
    if (!n) return null;
    if (n === 1) return sorted[0];
    const h = (n - 1) * q, lo = Math.floor(h), hi = Math.ceil(h);
    return sorted[lo] + (h - lo) * (sorted[hi] - sorted[lo]);
  };
  K.sd = a => {
    const v = vals(a), n = v.length;
    if (n < 2) return null;
    const m = K.mean(v);
    let s = 0;
    for (const x of v) s += (x - m) * (x - m);
    return Math.sqrt(s / (n - 1));
  };
  K.hit = a => { const v = vals(a); return v.length ? 100 * v.filter(x => x > 0).length / v.length : null; };
  K.minOf = a => { const v = vals(a); return v.length ? Math.min.apply(null, v) : null; };
  K.maxOf = a => { const v = vals(a); return v.length ? Math.max.apply(null, v) : null; };
  /* compound a run of % returns into one %; null when any leg is missing */
  K.comp = a => {
    if (!a || !a.length) return null;
    let g = 1;
    for (const v of a) { if (!fin(v)) return null; g *= 1 + v / 100; }
    return (g - 1) * 100;
  };

  /* ---------------- Student t (two-sided p) via the regularized incomplete beta ---------------- */
  function gammaln(x) {
    const c = [76.18009172947146, -86.50532032941677, 24.01409824083091,
      -1.231739572450155, 0.1208650973866179e-2, -0.5395239384953e-5];
    let y = x, tmp = x + 5.5;
    tmp -= (x + 0.5) * Math.log(tmp);
    let ser = 1.000000000190015;
    for (let j = 0; j < 6; j++) ser += c[j] / ++y;
    return -tmp + Math.log(2.5066282746310005 * ser / x);
  }
  function betacf(a, b, x) {
    const FPMIN = 1e-300;
    const qab = a + b, qap = a + 1, qam = a - 1;
    let c = 1, d = 1 - qab * x / qap;
    if (Math.abs(d) < FPMIN) d = FPMIN;
    d = 1 / d;
    let h = d;
    for (let m = 1; m <= 300; m++) {
      const m2 = 2 * m;
      let aa = m * (b - m) * x / ((qam + m2) * (a + m2));
      d = 1 + aa * d; if (Math.abs(d) < FPMIN) d = FPMIN;
      c = 1 + aa / c; if (Math.abs(c) < FPMIN) c = FPMIN;
      d = 1 / d; h *= d * c;
      aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2));
      d = 1 + aa * d; if (Math.abs(d) < FPMIN) d = FPMIN;
      c = 1 + aa / c; if (Math.abs(c) < FPMIN) c = FPMIN;
      d = 1 / d;
      const del = d * c;
      h *= del;
      if (Math.abs(del - 1) < 3e-14) break;
    }
    return h;
  }
  function betai(a, b, x) {
    if (x <= 0) return 0;
    if (x >= 1) return 1;
    const bt = Math.exp(gammaln(a + b) - gammaln(a) - gammaln(b) + a * Math.log(x) + b * Math.log(1 - x));
    return x < (a + 1) / (a + b + 2) ? bt * betacf(a, b, x) / a : 1 - bt * betacf(b, a, 1 - x) / b;
  }
  K.pT = (t, df) => (fin(t) && df > 0 ? Math.min(1, Math.max(0, betai(df / 2, 0.5, df / (df + t * t)))) : null);

  /* ---------------- the evidence rule ---------------- */
  K.MIN_N = 8;
  /* xs in YEAR ORDER (nulls skipped). early = the first floor(n/2) years, late = the rest. */
  K.test = xs => {
    const v = vals(xs), n = v.length;
    const T = { n, mean: K.mean(v), median: K.median(v), hit: K.hit(v), sd: K.sd(v), t: null, p: null,
      early: null, late: null, agree: false, robust: false, vals: v };
    if (n >= 2 && T.sd > 0) { T.t = T.mean / (T.sd / Math.sqrt(n)); T.p = K.pT(T.t, n - 1); }
    if (n >= 4) { const h = Math.floor(n / 2); T.early = K.mean(v.slice(0, h)); T.late = K.mean(v.slice(h)); }
    const s = Math.sign(T.mean || 0);
    T.agree = s !== 0 && Math.sign(T.early || 0) === s && Math.sign(T.late || 0) === s;
    T.robust = s !== 0 && Math.sign(T.median || 0) === s;
    return T;
  };
  /* Two groups of years (A = cond true): Welch's t on the outcome. Halves: the difference measured inside the
     early and the late half of the years separately must keep its sign; robust: the medians differ the same way. */
  K.condTest = (ys, out, cond) => {
    const A = [], B = [], idx = [];
    ys.forEach((y, i) => { if (fin(out[i]) && cond[i] != null) idx.push(i); });
    for (const i of idx) (cond[i] ? A : B).push(out[i]);
    const R = { n: A.length + B.length, na: A.length, nb: B.length, ma: K.mean(A), mb: K.mean(B),
      hitA: K.hit(A), hitB: K.hit(B), mean: null, median: null, t: null, p: null, df: null,
      early: null, late: null, agree: false, robust: false };
    if (A.length < 2 || B.length < 2) return R;
    const va = Math.pow(K.sd(A), 2) / A.length, vb = Math.pow(K.sd(B), 2) / B.length;
    R.mean = R.ma - R.mb;
    R.median = K.median(A) - K.median(B);
    if (va + vb > 0) {
      R.t = R.mean / Math.sqrt(va + vb);
      R.df = Math.pow(va + vb, 2) / (va * va / (A.length - 1) + vb * vb / (B.length - 1));
      R.p = K.pT(R.t, R.df);
    }
    const h = Math.floor(idx.length / 2);
    const diff = sub => {
      const a = [], b = [];
      for (const i of sub) (cond[i] ? a : b).push(out[i]);
      return a.length && b.length ? K.mean(a) - K.mean(b) : null;
    };
    R.early = diff(idx.slice(0, h));
    R.late = diff(idx.slice(h));
    const s = Math.sign(R.mean || 0);
    R.agree = s !== 0 && Math.sign(R.early || 0) === s && Math.sign(R.late || 0) === s;
    R.robust = s !== 0 && Math.sign(R.median || 0) === s;
    return R;
  };
  /* Benjamini–Hochberg step-up q-values; nulls stay null and do not count as tests */
  K.bh = ps => {
    const idx = [];
    ps.forEach((p, i) => { if (fin(p)) idx.push(i); });
    const m = idx.length, q = ps.map(() => null);
    idx.sort((a, b) => ps[a] - ps[b]);
    let prev = 1;
    for (let k = m - 1; k >= 0; k--) {
      const i = idx[k], v = Math.min(prev, ps[i] * m / (k + 1));
      q[i] = v; prev = v;
    }
    return q;
  };
  K.verdict = (T, q) => {
    if (!T || T.n < K.MIN_N || T.p == null) return 'few';
    if (fin(q) && q <= 0.10 && T.agree && T.robust) return 'hold';
    if (T.p <= 0.10 && T.agree) return 'lean';
    return 'noise';
  };
  /* label every test in a family at once: tests = [T…] → same tests with .q and .lab set */
  K.family = tests => {
    const q = K.bh(tests.map(T => (T && T.n >= K.MIN_N ? T.p : null)));
    tests.forEach((T, i) => { if (T) { T.q = q[i]; T.lab = K.verdict(T, q[i]); } });
    return tests;
  };

  /* ---------------- calendar arithmetic on day numbers (days since 1970-01-01) ---------------- */
  K.civil = z => {
    z += 719468;
    const era = Math.floor(z / 146097), doe = z - era * 146097;
    const yoe = Math.floor((doe - Math.floor(doe / 1460) + Math.floor(doe / 36524) - Math.floor(doe / 146096)) / 365);
    const doy = doe - (365 * yoe + Math.floor(yoe / 4) - Math.floor(yoe / 100));
    const mp = Math.floor((5 * doy + 2) / 153), d = doy - Math.floor((153 * mp + 2) / 5) + 1;
    const m = mp + (mp < 10 ? 3 : -9);
    return [yoe + era * 400 + (m <= 2 ? 1 : 0), m, d];
  };
  K.days = (y, m, d) => {
    y -= m <= 2 ? 1 : 0;
    const era = Math.floor(y / 400), yoe = y - era * 400;
    const doy = Math.floor((153 * (m + (m > 2 ? -3 : 9)) + 2) / 5) + d - 1;
    return era * 146097 + yoe * 365 + Math.floor(yoe / 4) - Math.floor(yoe / 100) + doy - 719468;
  };
  K.parseDay = s => { const p = String(s).split('-').map(Number); return K.days(p[0], p[1], p[2]); };
  K.wday = z => ((z % 7) + 11) % 7;              // 0 = Sunday … 6 = Saturday
  /* 365-slot grid index of a month/day (Feb 29 shares Feb 28's slot) */
  const CUM = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334];
  K.slot = (m, d) => CUM[m - 1] + Math.min(d, m === 2 ? 28 : 31) - 1;
  K.slotLabel = s => {
    let m = 11;
    while (m > 0 && CUM[m] > s) m--;
    return [m + 1, s - CUM[m] + 1];
  };
  K.isoWeek = z => {
    const mon0 = (K.wday(z) + 6) % 7, thu = z - mon0 + 3;
    const iy = K.civil(thu)[0];
    return [iy, Math.floor((thu - K.days(iy, 1, 1)) / 7) + 1];
  };

  /* ---------------- daily packs ---------------- */
  K.decodePack = d => {
    const n = d.dt.length;
    const day = new Int32Array(n), c = new Float64Array(n);
    let z = K.parseDay(d.t0), acc = 0;
    for (let i = 0; i < n; i++) {
      z += d.dt[i]; day[i] = z;
      acc = i === 0 ? d.c[0] : acc + d.c[i];
      c[i] = acc / d.s;
    }
    let cu = null;
    if (d.cu && d.cu.length && d.iu != null) {
      cu = new Float64Array(n).fill(NaN);
      let a2 = 0;
      for (let k = 0; k < d.cu.length && d.iu + k < n; k++) { a2 = k === 0 ? d.cu[0] : a2 + d.cu[k]; cu[d.iu + k] = a2 / d.su; }
    }
    const Y = new Int16Array(n), M = new Int8Array(n), D = new Int8Array(n), W = new Int8Array(n);
    for (let i = 0; i < n; i++) { const t = K.civil(day[i]); Y[i] = t[0]; M[i] = t[1]; D[i] = t[2]; W[i] = K.wday(day[i]); }
    return { id: d.id, n, day, c, cu, Y, M, D, W, _cache: {} };
  };

  /* Everything daily the face needs, for one pack and one currency, computed once and cached on the pack.
     Definitions match pipeline/seasonality_stats.py (see state/briefs/season-data.md). */
  K.daily = (P, usd) => {
    const key = usd ? 'usd' : 'loc';
    if (P._cache[key]) return P._cache[key];
    const c = usd && P.cu ? P.cu : P.c, n = P.n, Y = P.Y, M = P.M, W = P.W, day = P.day;
    const r = new Float64Array(n).fill(NaN);
    for (let i = 1; i < n; i++) if (c[i] > 0 && c[i - 1] > 0) r[i] = (c[i] / c[i - 1] - 1) * 100;
    /* month runs: [start, end] session indexes of each (year, month) */
    const runs = [];
    for (let i = 0; i < n; i++) {
      if (i === 0 || Y[i] !== Y[i - 1] || M[i] !== M[i - 1]) runs.push([i, i]);
      else runs[runs.length - 1][1] = i;
    }
    const off = new Int8Array(n);            // +1..+5 first sessions of a month, -1..-5 last; 0 = mid-month
    const tom = new Uint8Array(n);
    for (const [a, b] of runs) {
      /* a short month (under ten sessions) keeps its opening labels; the closing ones fill what is left */
      for (let k = 0; k < 5 && a + k <= b; k++) off[a + k] = k + 1;
      for (let k = 0; k < 5 && b - k > a + 4; k++) off[b - k] = -(k + 1);
      tom[b] = 1;
      for (let k = 0; k < 3 && a + k <= b; k++) tom[a + k] = 1;
    }
    /* pre-holiday: the next WEEKDAY after the session's date has no session (a weekend special session in
       between, like India's Diwali Muhurat, does not count); the final session is in neither group */
    const pre = new Uint8Array(n), daySet = new Set(day);
    for (let i = 0; i + 1 < n; i++) {
      let z = day[i] + 1;
      const w = K.wday(z);
      if (w === 6) z += 2; else if (w === 0) z += 1;
      if (!daySet.has(z)) pre[i] = 1;
    }
    const byYear = new Map();               // year → { tomS, tomN, othS, othN, … }
    const Yr = y => {
      let o = byYear.get(y);
      if (!o) {
        o = { tom: [0, 0, 0, 0], mon: [0, 0, 0, 0], ph: [0, 0, 0, 0], all: [0, 0],
          offS: {}, offN: {}, dowS: [0, 0, 0, 0, 0, 0, 0], dowN: [0, 0, 0, 0, 0, 0, 0] };
        byYear.set(y, o);
      }
      return o;
    };
    for (let i = 1; i < n; i++) {
      const v = r[i];
      if (!isFinite(v)) continue;
      const o = Yr(Y[i]);
      o.all[0] += v; o.all[1]++;
      if (tom[i]) { o.tom[0] += v; o.tom[1]++; } else { o.tom[2] += v; o.tom[3]++; }
      const w = W[i];
      if (w === 1) { o.mon[0] += v; o.mon[1]++; } else if (w >= 2 && w <= 5) { o.mon[2] += v; o.mon[3]++; }
      if (i < n - 1) { if (pre[i]) { o.ph[0] += v; o.ph[1]++; } else { o.ph[2] += v; o.ph[3]++; } }
      const k = off[i];
      o.offS[k] = (o.offS[k] || 0) + v; o.offN[k] = (o.offN[k] || 0) + 1;
      o.dowS[w] += v; o.dowN[w]++;
    }
    const dif = (a) => (a[1] && a[3] ? a[0] / a[1] - a[2] / a[3] : null);
    const years = Array.from(byYear.keys()).sort((a, b) => a - b);
    const per = {};
    for (const y of years) {
      const o = byYear.get(y);
      const offX = {};
      for (const k of [-5, -4, -3, -2, -1, 0, 1, 2, 3, 4, 5]) {
        const sN = o.offN[k] || 0, oN = o.all[1] - sN;
        offX[k] = sN && oN ? o.offS[k] / sN - (o.all[0] - o.offS[k]) / oN : null;
      }
      const dowX = {};
      let wS = 0, wN = 0;
      for (let w = 1; w <= 5; w++) { wS += o.dowS[w]; wN += o.dowN[w]; }
      for (let w = 1; w <= 5; w++) {
        const sN = o.dowN[w], oN = wN - sN;
        dowX[w] = sN && oN ? o.dowS[w] / sN - (wS - o.dowS[w]) / oN : null;
      }
      per[y] = { tom: dif(o.tom), mon: dif(o.mon), ph: dif(o.ph), offX, dowX,
        offM: Object.fromEntries([-5, -4, -3, -2, -1, 0, 1, 2, 3, 4, 5].map(k => [k, o.offN[k] ? o.offS[k] / o.offN[k] : null])),
        dowM: [1, 2, 3, 4, 5].map(w => (o.dowN[w] ? o.dowS[w] / o.dowN[w] : null)),
        allM: o.all[1] ? o.all[0] / o.all[1] : null };
    }
    /* year-end / January windows */
    const yEnd = new Map(), janIdx = new Map(), decIdx = new Map();
    for (let i = 0; i < n; i++) {
      if (!(c[i] > 0)) continue;
      yEnd.set(Y[i], i);
      if (M[i] === 1) { const a = janIdx.get(Y[i]) || []; if (a.length < 5) { a.push(i); janIdx.set(Y[i], a); } }
      if (M[i] === 12) { const a = decIdx.get(Y[i]) || []; a.push(i); decIdx.set(Y[i], a); }
    }
    for (const y of years) {
      const p = per[y];
      const dec = decIdx.get(y), jan1 = janIdx.get(y + 1);
      p.santa = (dec && dec.length >= 6 && jan1 && jan1.length >= 2 && dec[dec.length - 6] >= 0)
        ? (c[jan1[1]] / c[dec[dec.length - 6]] - 1) * 100 : null;
      const jan = janIdx.get(y), pe = yEnd.get(y - 1), e = yEnd.get(y);
      p.f5 = (jan && jan.length >= 5 && pe != null) ? (c[jan[4]] / c[pe] - 1) * 100 : null;
      p.f5r = (jan && jan.length >= 5 && e != null && M[e] === 12) ? (c[e] / c[jan[4]] - 1) * 100 : null;
    }
    /* ISO-week returns: last close of the week ÷ last close of the previous week present */
    const weeks = [];
    let lastClose = null, cur = null;
    for (let i = 0; i < n; i++) {
      if (!(c[i] > 0)) continue;
      const wk = K.isoWeek(day[i]), k = wk[0] * 100 + wk[1];
      if (cur && cur.k !== k) {
        if (lastClose != null) weeks.push({ y: cur.y, w: cur.w, r: (cur.c / lastClose - 1) * 100 });
        lastClose = cur.c;
      }
      if (!cur || cur.k !== k) cur = { k, y: wk[0], w: wk[1], c: c[i] };
      else cur.c = c[i];
    }
    /* the last (possibly unfinished) week is left out on purpose */
    /* seasonal path: % from the prior year-end close on a 365-slot calendar grid; a slot before the year's first
       session reads 0 (nothing has happened yet), pathEnd = the last slot a session of that year reached */
    const path = new Map(), pathEnd = new Map();
    let i0 = 0;
    for (const y of years) {
      const pe = yEnd.get(y - 1);
      if (pe == null) continue;
      const base = c[pe];
      if (!(base > 0)) continue;
      const g = new Float64Array(365);
      while (i0 < n && Y[i0] < y) i0++;
      let j = i0, lastV = 0, end = -1;
      for (let s = 0; s < 365; s++) {
        while (j < n && Y[j] === y && K.slot(M[j], P.D[j]) <= s) {
          if (c[j] > 0) { lastV = (c[j] / base - 1) * 100; end = s; }
          j++;
        }
        g[s] = lastV;
      }
      path.set(y, g);
      pathEnd.set(y, end);
    }
    const out = { r, per, years, weeks, path, pathEnd, yEnd, tom, off, pre };
    P._cache[key] = out;
    return out;
  };

  if (typeof module !== 'undefined' && module.exports) module.exports = K;
  root.SeasonKit = K;
})(typeof window !== 'undefined' ? window : globalThis);
