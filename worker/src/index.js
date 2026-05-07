/**
 * Cloudflare Worker: auth gate + R2 content proxy.
 *
 * Routes:
 *   GET  /login            → password form (anonymous, no hints)
 *   POST /login            → verify password, set HMAC-signed cookie
 *   GET  /logout           → clear cookie
 *   GET  /<anything else>  → require valid cookie, serve from R2 bucket
 *
 * Secrets (via `wrangler secret put`):
 *   PASSWORD_HASH   sha256 hex of the password (`echo -n 'pw' | shasum -a 256`)
 *   COOKIE_SECRET   long random string (e.g. `openssl rand -hex 32`)
 *
 * Bindings (in wrangler.toml):
 *   CONTENT         R2 bucket containing index.html, audio/, Books/, etc.
 */

const COOKIE_NAME = 'fk_s';
const COOKIE_TTL = 60 * 60 * 24 * 30; // 30 days

const LOGIN_HTML = `<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title> </title>
<style>
*{box-sizing:border-box}
html,body{margin:0;height:100%}
body{display:grid;place-items:center;background:#0b1220;color:#e5e7eb;
     font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
form{background:#111827;padding:30px 26px;border-radius:14px;width:300px;
     box-shadow:0 10px 40px rgba(0,0,0,.45);border:1px solid #1f2937}
input{width:100%;padding:12px 14px;border:1px solid #374151;border-radius:8px;
      background:#0b1220;color:#e5e7eb;font:inherit;letter-spacing:.2em}
input:focus{outline:none;border-color:#6b7280}
button{width:100%;margin-top:12px;padding:12px;background:#374151;color:#e5e7eb;
       border:none;border-radius:8px;font:inherit;font-weight:500;cursor:pointer}
button:hover{background:#4b5563}
.e{color:#fca5a5;font-size:12px;margin-top:10px;text-align:center;min-height:14px}
</style></head><body>
<form method="POST" action="/login" autocomplete="off">
  <input type="password" name="p" autofocus required spellcheck="false">
  <button type="submit">·</button>
  <div class="e">__ERR__</div>
</form>
</body></html>`;

// ---- crypto helpers ----

const enc = new TextEncoder();

async function sha256Hex(s) {
  const buf = await crypto.subtle.digest('SHA-256', enc.encode(s));
  return [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, '0')).join('');
}

function timingSafeEqual(a, b) {
  if (typeof a !== 'string' || typeof b !== 'string' || a.length !== b.length) return false;
  let r = 0;
  for (let i = 0; i < a.length; i++) r |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return r === 0;
}

async function hmacHex(secret, data) {
  const key = await crypto.subtle.importKey(
    'raw', enc.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign'],
  );
  const sig = await crypto.subtle.sign('HMAC', key, enc.encode(data));
  return [...new Uint8Array(sig)].map(b => b.toString(16).padStart(2, '0')).join('');
}

async function makeSession(secret) {
  const exp = Math.floor(Date.now() / 1000) + COOKIE_TTL;
  const sig = await hmacHex(secret, String(exp));
  return `${exp}.${sig}`;
}

async function verifySession(secret, value) {
  if (!value || typeof value !== 'string') return false;
  const dot = value.indexOf('.');
  if (dot < 1) return false;
  const expStr = value.slice(0, dot);
  const sig = value.slice(dot + 1);
  const exp = parseInt(expStr, 10);
  if (!exp || exp < Math.floor(Date.now() / 1000)) return false;
  const expected = await hmacHex(secret, expStr);
  return timingSafeEqual(expected, sig);
}

function parseCookies(req) {
  const out = {};
  const h = req.headers.get('Cookie') || '';
  for (const part of h.split(';')) {
    const i = part.indexOf('=');
    if (i > 0) out[part.slice(0, i).trim()] = part.slice(i + 1).trim();
  }
  return out;
}

function cookieAttrs(value, maxAge) {
  return `${COOKIE_NAME}=${value}; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=${maxAge}`;
}

// ---- content types ----

const CT = {
  '.html': 'text/html; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.mp3': 'audio/mpeg',
  '.m4a': 'audio/mp4',
  '.wav': 'audio/wav',
  '.ogg': 'audio/ogg',
  '.pdf': 'application/pdf',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.svg': 'image/svg+xml',
  '.webp': 'image/webp',
  '.txt': 'text/plain; charset=utf-8',
};
function mime(key) {
  const i = key.lastIndexOf('.');
  return i < 0 ? 'application/octet-stream' : (CT[key.slice(i).toLowerCase()] || 'application/octet-stream');
}

// ---- main ----

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    const path = url.pathname;

    // Login GET
    if (path === '/login' && req.method === 'GET') {
      return new Response(LOGIN_HTML.replace('__ERR__', ''), {
        headers: { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store' },
      });
    }

    // Login POST
    if (path === '/login' && req.method === 'POST') {
      let pw = '';
      try {
        const fd = await req.formData();
        pw = String(fd.get('p') || '');
      } catch { /* noop */ }
      const ok = pw && timingSafeEqual(await sha256Hex(pw), env.PASSWORD_HASH || '');
      // small constant-ish delay to blunt brute force
      await new Promise(r => setTimeout(r, 400 + Math.floor(Math.random() * 200)));
      if (!ok) {
        return new Response(LOGIN_HTML.replace('__ERR__', ''), {
          status: 401,
          headers: { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store' },
        });
      }
      const session = await makeSession(env.COOKIE_SECRET);
      return new Response('', {
        status: 302,
        headers: {
          'Location': '/',
          'Set-Cookie': cookieAttrs(session, COOKIE_TTL),
          'cache-control': 'no-store',
        },
      });
    }

    // Logout
    if (path === '/logout') {
      return new Response('', {
        status: 302,
        headers: {
          'Location': '/login',
          'Set-Cookie': cookieAttrs('', 0),
          'cache-control': 'no-store',
        },
      });
    }

    // Auth gate for everything else
    const cookies = parseCookies(req);
    const authed = await verifySession(env.COOKIE_SECRET, cookies[COOKIE_NAME]);
    if (!authed) {
      return Response.redirect(new URL('/login', req.url).toString(), 302);
    }

    // Map path → R2 key
    let key = decodeURIComponent(path.replace(/^\/+/, ''));
    if (key === '' || key.endsWith('/')) key += 'index.html';
    // No traversal
    if (key.includes('..')) return new Response('Bad request', { status: 400 });

    // Range support for audio scrubbing
    const range = req.headers.get('Range');
    let r2opts = {};
    if (range) {
      const m = /^bytes=(\d+)-(\d*)$/.exec(range);
      if (m) {
        const start = parseInt(m[1], 10);
        const end = m[2] ? parseInt(m[2], 10) : undefined;
        r2opts.range = end !== undefined
          ? { offset: start, length: end - start + 1 }
          : { offset: start };
      }
    }

    const obj = await env.CONTENT.get(key, r2opts);
    if (!obj) return new Response('Not found', { status: 404 });

    const headers = new Headers();
    obj.writeHttpMetadata(headers);
    headers.set('etag', obj.httpEtag);
    if (!headers.has('content-type')) headers.set('content-type', mime(key));
    headers.set('cache-control', 'private, max-age=300');
    headers.set('x-content-type-options', 'nosniff');
    headers.set('referrer-policy', 'no-referrer');

    if (range && obj.range) {
      const total = obj.size;
      const start = obj.range.offset || 0;
      const len = obj.range.length || (total - start);
      headers.set('content-range', `bytes ${start}-${start + len - 1}/${total}`);
      headers.set('accept-ranges', 'bytes');
      return new Response(obj.body, { status: 206, headers });
    }
    headers.set('accept-ranges', 'bytes');
    return new Response(obj.body, { headers });
  },
};
