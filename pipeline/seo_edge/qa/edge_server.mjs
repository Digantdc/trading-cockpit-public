// edge_server.mjs — a sturdy local stand-in for Cloudflare Pages that runs the REAL edge function unchanged.
// node edge_server.mjs <site_dir> <functions_file> <port>
// Requests whose path matches _routes.json "include" go through the function's onRequest({request, env: {ASSETS}});
// everything else (and the function's own env.ASSETS.fetch calls) is served from site_dir like Pages serves assets:
// "/x/" → x/index.html, unknown paths → 404.html with status 404. _redirects/_headers are not emulated (not needed
// for the view QA). Sequential-load safe: no proxy layer, plain node:http.
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const [,, SITE, FN, PORT] = process.argv;
const { onRequest } = await import(pathToFileURL(FN).href);
const routes = JSON.parse(fs.readFileSync(path.join(SITE, '_routes.json'), 'utf8')).include.map(p =>
  new RegExp('^' + p.replace(/[.+?^${}()|[\]\\]/g, '\\$&').replace(/\*/g, '.*') + '$'));
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json',
  '.png': 'image/png', '.svg': 'image/svg+xml', '.xml': 'application/xml', '.txt': 'text/plain; charset=utf-8', '.ico': 'image/x-icon',
  '.woff2': 'font/woff2', '.webmanifest': 'application/manifest+json', '.geojson': 'application/json',
  '.pdf': 'application/pdf', '.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' };   // /downloads/ (2026-11-24)

function assetResponse(urlStr) {
  const u = new URL(urlStr);
  let p = decodeURIComponent(u.pathname);
  let f = path.join(SITE, p);
  if (!f.startsWith(path.resolve(SITE))) return new Response('forbidden', { status: 403 });
  try { if (fs.statSync(f).isDirectory()) f = path.join(f, 'index.html'); } catch (e) { /* not there */ }
  if (!fs.existsSync(f)) {
    const nf = path.join(SITE, '404.html');
    return new Response(fs.existsSync(nf) ? fs.readFileSync(nf) : 'not found', { status: 404, headers: { 'content-type': 'text/html; charset=utf-8' } });
  }
  return new Response(fs.readFileSync(f), { status: 200, headers: { 'content-type': TYPES[path.extname(f)] || 'application/octet-stream' } });
}
const ASSETS = { fetch: async req => assetResponse(typeof req === 'string' ? req : req.url) };

http.createServer(async (req, res) => {
  try {
    const url = `http://127.0.0.1:${PORT}${req.url}`;
    const pathname = new URL(url).pathname;
    let r;
    if (req.method === 'GET' && routes.some(rx => rx.test(pathname))) {
      const request = new Request(url, { method: 'GET', headers: req.headers });
      r = await onRequest({ request, env: { ASSETS }, passThroughOnException() {} });
    } else {
      r = assetResponse(url);
    }
    const body = Buffer.from(await r.arrayBuffer());
    const headers = {};
    r.headers.forEach((v, k) => { headers[k] = v; });
    res.writeHead(r.status, headers);
    res.end(body);
  } catch (e) {
    res.writeHead(500, { 'content-type': 'text/plain' });
    res.end('edge_server error: ' + e.message);
  }
}).listen(+PORT, '127.0.0.1', () => console.log(`edge_server on http://127.0.0.1:${PORT} (site ${SITE})`));
