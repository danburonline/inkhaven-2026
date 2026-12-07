// Vercel Routing Middleware (Edge runtime, no dependencies).
//
// Content negotiation for agents. The site is static HTML; every page has a
// build-time Markdown twin (tools/build.py writes <page>/index.md and 404.md).
//
//   GET /            Accept: text/markdown   -> /index.md  (200, text/markdown)
//   GET /<slug>/     Accept: text/markdown   -> /<slug>/index.md
//   GET /nope/ or /nope   Accept: text/markdown   -> /404.md with HTTP status 404
//   anything else (browsers, */*, text/html) -> continues untouched: the static
//   HTML is served from the CDN cache exactly as before.
//
// Every failure path returns undefined, which means "continue", so the worst
// case is that an agent receives the normal HTML page. Paths that contain a
// dot (files such as /index.md, /llms.txt, images) are excluded by the matcher,
// so the Markdown fetch below can never loop back into this function.
// The matcher must be a plain string: Vercel rejects objects with "has".

export const config = {
  matcher: ['/((?!.*\\.).*)'],
  runtime: 'edge',
};

const MD_TYPE = 'text/markdown; charset=utf-8';
const HOME = 'https://consciousness.ink/';

// True when the Accept header prefers Markdown over HTML. Only an explicit
// text/markdown counts; "*/*", "text/*" and "text/html" stay HTML. When both are
// listed, the higher q wins, and on a tie the one listed first.
export function wantsMarkdown(accept) {
  if (!accept) return false;
  let md = -1;
  let html = -1;
  let mdAt = 0;
  let htmlAt = 0;
  accept.split(',').forEach((part, i) => {
    const bits = part.trim().split(';');
    const type = bits[0].trim().toLowerCase();
    let q = 1;
    for (const p of bits.slice(1)) {
      const m = p.trim().match(/^q\s*=\s*([0-9.]+)$/i);
      if (m) q = Number(m[1]);
    }
    if (!(q >= 0)) q = 0;
    if (type === 'text/markdown' || type === 'text/x-markdown') {
      if (q > md) { md = q; mdAt = i; }
    } else if (type === 'text/html' || type === 'application/xhtml+xml') {
      if (q > html) { html = q; htmlAt = i; }
    }
  });
  if (md <= 0) return false;
  if (html <= 0) return true;
  return md > html || (md === html && mdAt < htmlAt);
}

function markdownResponse(body, status) {
  return new Response(body, {
    status,
    headers: {
      'content-type': MD_TYPE,
      vary: 'Accept',
      'cache-control': 'public, max-age=0, must-revalidate',
      'x-content-type-options': 'nosniff',
    },
  });
}

// Vercel drops content-type from a bodyless response made here, so a HEAD request
// for an existing page is rewritten to the static .md file instead (the platform
// then adds that file's real headers). This is what NextResponse.rewrite and
// @vercel/functions rewrite() send.
function rewriteTo(url) {
  return new Response(null, { headers: { 'x-middleware-rewrite': String(url) } });
}

const FALLBACK_404 = [
  '# 404: Page not found',
  '',
  'There is no page at the address you requested on consciousness.ink.',
  '',
  '- [Home page](' + HOME + ')',
  '- [llms.txt](' + HOME + 'llms.txt)',
  '- [sitemap.xml](' + HOME + 'sitemap.xml)',
  '',
].join('\n');

async function load(origin, file) {
  // Built from the origin string, never from the request path alone, so a path
  // such as "//host/" cannot point this fetch at another host.
  const res = await fetch(origin + file, { headers: { accept: '*/*' } });
  return res;
}

export default async function middleware(request) {
  try {
    if (request.method !== 'GET' && request.method !== 'HEAD') return;
    if (!wantsMarkdown(request.headers.get('accept'))) return;
    const url = new URL(request.url);
    const path = url.pathname;
    if (!path.startsWith('/') || path.includes('//')) return;
    // Pages end in "/". A path without it is checked against the same Markdown
    // file: if the page exists the normal redirect to the "/" form runs, and if
    // it does not, the Markdown 404 is returned straight away.
    const slashed = path.endsWith('/');
    const res = await load(url.origin, slashed ? path + 'index.md' : path + '/index.md');
    if (res.status === 200) {
      if (!slashed) return;
      if (request.method === 'HEAD') return rewriteTo(url.origin + path + 'index.md');
      return markdownResponse(await res.text(), 200);
    }
    if (res.status === 404) {
      let body = FALLBACK_404;
      try {
        const nf = await load(url.origin, '/404.md');
        if (nf.status === 200) body = await nf.text();
      } catch (err) {
        // keep the built-in text
      }
      return markdownResponse(body, 404);
    }
  } catch (err) {
    // fall through to the normal page
  }
}
