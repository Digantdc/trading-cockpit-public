/* Cloudflare Pages Function: serve the LIVE cockpit at every public page (2026-10-20, owner: "EXACT same view as
   markets.digantdc.com").

   Every /stock/…, /markets/…, /sectors/…, /ipos/… and /research/… URL has a generated static page
   (pipeline/seo_pages.py, seo_extra.py). That page carries two things the app cannot give a crawler:
     - the per-page head (title, description, canonical, JSON-LD) between <!--ssr-head--> markers, plus the app
       view the page stands for in <meta name="app-route" content="#…">;
     - the crawlable text between <!--ssr-body--> markers.
   This function answers those URLs with the CURRENT app shell (/ — always the live code and data hashes), changed
   in three ways:
     1. <base href="/"> and a script placed first in <head> move the address to "/#<route>" before anything loads. The app then boots
        exactly as it does on markets.digantdc.com/#<route>: relative data paths, Back and share links all behave
        the same. For #company= routes it also sets CV_BOOT, the hook company.js reads to open a company cold.
     2. The page's own head tags replace the shell's, so search engines index this URL under its own title,
        description and canonical.
     3. The crawlable text sits at the end of <body> and is removed once the app has painted the view. JavaScript
        visitors never see it; crawlers that do not run JavaScript (GPTBot, ClaudeBot, PerplexityBot…) read it whole.
   Anything unexpected falls back to the static page itself (and passThroughOnException covers a crash), so a fault
   here can never blank a URL. Invoked only for the prefixes in _routes.json; every other request is a plain asset.
   Source of truth: sp500-dashboard/pipeline/seo_edge/. seo_pages.py publish copies it to sp500-dashboard/functions/
   when .seo-pages-live exists (wrangler pages deploy picks up ./functions). */

const HEAD_A = '<!--ssr-head-->', HEAD_B = '<!--/ssr-head-->';
const BODY_A = '<!--ssr-body-->', BODY_B = '<!--/ssr-body-->';

function cut(s, a, b) {
  const i = s.indexOf(a), j = s.indexOf(b);
  return i >= 0 && j > i ? s.slice(i + a.length, j) : null;
}

/* remove the crawlable copy once the app's view has painted; if the app never gets there (script blocked, old
   browser), the copy stays and the visitor still has the page */
const REMOVE = '<script>(function(){var t0=Date.now();function ready(){' +
  'if(location.hash.indexOf("#company=")===0){var L=document.querySelector(".cv-layer:not([hidden])");' +
  'return !!(L&&L.querySelector(".cv-head")&&!L.querySelector("#cv-biz .cv-skel"));}' +
  'return document.readyState==="complete"&&Date.now()-t0>2500;}' +
  '(function poll(){if(ready()){var e=document.getElementById("seo-ssr");if(e)e.parentNode.removeChild(e);return;}' +
  'if(Date.now()-t0<20000)setTimeout(poll,400);})();})();</script>';

export async function onRequest(context) {
  const { request, env } = context;
  context.passThroughOnException();
  /* the *.pages.dev mirror stays out of search results: _headers rules are not applied to Function responses,
     so its noindex has to be set here */
  const mirror = /\.pages\.dev$/i.test(new URL(request.url).hostname);
  const pageRes = await env.ASSETS.fetch(request);
  const ct = pageRes.headers.get('content-type') || '';
  if (request.method !== 'GET' || pageRes.status !== 200 || ct.indexOf('text/html') < 0) return pageRes;
  const page = await pageRes.text();
  const fallback = () => {
    const r = new Response(page, { status: 200, headers: pageRes.headers });
    if (mirror) r.headers.set('x-robots-tag', 'noindex');
    return r;
  };
  const head = cut(page, HEAD_A, HEAD_B), body = cut(page, BODY_A, BODY_B);
  const m = /<meta name="app-route" content="([^"]*)"/.exec(head || '');
  if (!head || !body || !m) return fallback();
  const route = m[1].replace(/&amp;/g, '&');
  if (route.charAt(0) !== '#') return fallback();

  const shellRes = await env.ASSETS.fetch(new Request(new URL('/', request.url).toString()));
  if (shellRes.status !== 200) return fallback();
  let shell = await shellRes.text();
  const charset = /<meta charset="[^"]*">/i.exec(shell);
  if (!charset || shell.lastIndexOf('</body>') < 0) return fallback();

  shell = shell
    .replace(/<title>[\s\S]*?<\/title>\s*/i, '')
    .replace(/<meta name="description"[^>]*>\s*/i, '')
    .replace(/<meta name="robots"[^>]*>\s*/i, '')
    .replace(/<link rel="canonical"[^>]*>\s*/i, '')
    .replace(/<meta property="og:[^"]*"[^>]*>\s*/gi, '')
    .replace(/<meta name="twitter:[^"]*"[^>]*>\s*/gi, '')
    .replace(/<script type="application\/ld\+json">[\s\S]*?<\/script>\s*/gi, '');

  /* app settings the address cannot carry (grid metric, Markets face, Countries family): written to localStorage
     before the app starts — exactly the state a visitor who picked them in the app would have */
  let seeds = '';
  const sm = /<meta name="app-state" content="([^"]*)"/.exec(head);
  if (sm) {
    try {
      const obj = JSON.parse(sm[1].replace(/&quot;/g, '"').replace(/&#x27;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&'));
      for (const k of Object.keys(obj)) {
        if (/^dash-[a-z0-9_-]+$/.test(k)) seeds += 'localStorage.setItem(' + JSON.stringify(k) + ',' + JSON.stringify(String(obj[k])) + ');';
      }
    } catch (e) { seeds = ''; }
  }
  const sym = /^#company=([^&?]+)/.exec(route);
  let symVal = null;
  if (sym) { try { symVal = decodeURIComponent(sym[1]); } catch (e) { symVal = sym[1]; } }
  const boot = '<script>try{' + seeds + '}catch(e){}try{history.replaceState(null,"","/"+' + JSON.stringify(route) + ');' +
    (symVal ? 'window.CV_BOOT=' + JSON.stringify(symVal) + ';window.CV_BOOT_HASH=' + JSON.stringify(route) + ';' : '') +
    '}catch(e){}</script>';
  /* <base href="/"> first: the browser's preload scanner resolves the shell's relative script/style URLs before
     any script runs — without it every one of them is requested under /stock/<x>/ (404s, and each would invoke
     this function). With it, relative URLs resolve from the root exactly as on markets.digantdc.com. */
  shell = shell.replace(charset[0], charset[0] + '\n<base href="/">' + boot + head);
  const end = shell.lastIndexOf('</body>');
  shell = shell.slice(0, end) + '<div id="seo-ssr">' + body + '</div>' + REMOVE + shell.slice(end);

  return new Response(shell, {
    status: 200,
    headers: {
      'content-type': 'text/html; charset=utf-8',
      'cache-control': 'no-cache, must-revalidate',
      'referrer-policy': 'no-referrer',
      ...(mirror ? { 'x-robots-tag': 'noindex' } : {}),
    },
  });
}
