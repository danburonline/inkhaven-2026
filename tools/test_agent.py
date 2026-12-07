"""Checks for the agent-facing parts of the site: Markdown negotiation
(middleware.js, vercel.json, the generated .md files), llms.txt, the 404
Markdown, the contact and privacy pages, the footer links, the home page
metadata and the service worker. Run after tools/build.py:

    python3 tools/build.py && python3 -m unittest discover -s tools -p 'test_*.py'
"""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
SITE = 'https://consciousness.ink'
EM_DASH = '\u2014'
POSTS = sorted(ROOT.glob('[0-9]*-*/index.html'), key=lambda p: int(p.parent.name.split('-')[0]))


def read(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


def text_of(html):
    return re.sub(r'\s+', ' ', BeautifulSoup(html, 'html.parser').get_text(' ')).strip()


NODE = shutil.which('node')

HARNESS = r'''
import { pathToFileURL } from 'node:url';
const mod = await import(pathToFileURL(process.argv[2]).href);
const files = JSON.parse(process.argv[3]);
const calls = [];
globalThis.fetch = async (url) => {
  calls.push(String(url));
  if (files.__throw__) throw new Error('boom');
  const u = new URL(String(url));
  if (Object.prototype.hasOwnProperty.call(files, u.pathname) && u.host === 'consciousness.ink') {
    return new Response(files[u.pathname], { status: 200 });
  }
  return new Response('<html>not found</html>', { status: 404 });
};
async function run(method, url, accept) {
  const headers = accept === null ? {} : { accept };
  const res = await mod.default(new Request(url, { method, headers }));
  if (res === undefined) return { passthrough: true, calls: calls.splice(0) };
  return { status: res.status, rewrite: res.headers.get('x-middleware-rewrite'), type: res.headers.get('content-type'), vary: res.headers.get('vary'),
           body: await res.text(), calls: calls.splice(0) };
}
const cases = JSON.parse(process.argv[4]);
const out = [];
for (const c of cases) out.push(await run(c[0], c[1], c[2]));
console.log(JSON.stringify({ out, accept: JSON.parse(process.argv[5]).map((a) => mod.wantsMarkdown(a)), config: mod.config }));
'''


class NegotiationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not NODE:
            raise unittest.SkipTest('node is not installed')
        cls.tmp = Path(tempfile.mkdtemp())
        shutil.copy(ROOT / 'middleware.js', cls.tmp / 'middleware.mjs')
        (cls.tmp / 'harness.mjs').write_text(HARNESS)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_node(self, files, cases, accepts=()):
        r = subprocess.run([NODE, str(self.tmp / 'harness.mjs'), str(self.tmp / 'middleware.mjs'),
                            json.dumps(files), json.dumps(cases), json.dumps(list(accepts))],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1])

    FILES = {'/index.md': '# Home page markdown', '/glossary/index.md': '# Glossary markdown',
             '/404.md': '# 404: Page not found\n\n[Home](x) [llms.txt](x) [sitemap.xml](x)'}

    def test_accept_parsing(self):
        accepts = ['text/markdown', 'text/markdown, text/html', 'text/html, text/markdown',
                   'text/html;q=0.9, text/markdown;q=1', 'text/markdown;q=0.5, text/html', '*/*', 'text/*',
                   'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8', '', 'text/markdown;q=0',
                   'TEXT/MARKDOWN', 'application/json', 'text/markdown; charset=utf-8',
                   'text/markdown;q=1, text/html;q=0']
        got = self.run_node(self.FILES, [], accepts)['accept']
        self.assertEqual(got, [True, True, False, True, False, False, False, False, False, False,
                               True, False, True, True])

    def test_markdown_request_gets_markdown(self):
        out = self.run_node(self.FILES, [['GET', SITE + '/', 'text/markdown'],
                                         ['GET', SITE + '/glossary/', 'text/markdown, text/html;q=0.5'],
                                         ['HEAD', SITE + '/', 'text/markdown']])['out']
        for o in out[:2]:
            self.assertEqual(o['status'], 200)
            self.assertTrue(o['type'].startswith('text/markdown'), o)
            self.assertEqual(o['vary'], 'Accept')
        self.assertEqual(out[0]['body'], '# Home page markdown')
        self.assertEqual(out[1]['body'], '# Glossary markdown')
        # HEAD: rewritten to the static file, which carries the real headers
        self.assertEqual(out[2]['rewrite'], SITE + '/index.md')

    def test_html_and_other_requests_pass_through(self):
        cases = [['GET', SITE + '/', 'text/html'], ['GET', SITE + '/', '*/*'], ['GET', SITE + '/', None],
                 ['POST', SITE + '/', 'text/markdown'], ['GET', SITE + '/', 'text/html, text/markdown']]
        out = self.run_node(self.FILES, cases)['out']
        self.assertTrue(all(o.get('passthrough') for o in out), out)
        self.assertTrue(all(o['calls'] == [] for o in out), 'no subrequest for non-markdown requests')

    def test_unknown_path_is_a_markdown_404(self):
        out = self.run_node(self.FILES, [['GET', SITE + '/nope/', 'text/markdown'],
                                         ['GET', SITE + '/nope', 'text/markdown']])['out']
        for o in out:
            self.assertEqual(o['status'], 404)
            self.assertTrue(o['type'].startswith('text/markdown'))
            self.assertGreaterEqual(len(o['body']), 20)
            self.assertIn('llms.txt', o['body'])
            self.assertIn('sitemap.xml', o['body'])

    def test_existing_page_without_slash_continues_to_the_redirect(self):
        out = self.run_node(self.FILES, [['GET', SITE + '/glossary', 'text/markdown']])['out']
        self.assertTrue(out[0].get('passthrough'))

    def test_failures_fall_back_to_html(self):
        out = self.run_node({'__throw__': True}, [['GET', SITE + '/', 'text/markdown']])['out']
        self.assertTrue(out[0].get('passthrough'))

    def test_404_markdown_has_a_built_in_fallback(self):
        files = {'/other.md': 'x'}  # /404.md missing
        out = self.run_node(files, [['GET', SITE + '/nope/', 'text/markdown']])['out']
        self.assertEqual(out[0]['status'], 404)
        self.assertIn('llms.txt', out[0]['body'])

    def test_path_cannot_reach_another_host(self):
        out = self.run_node(self.FILES, [['GET', SITE + '//evil.example/', 'text/markdown'],
                                         ['GET', SITE + '/%2F%2Fevil.example/', 'text/markdown']])['out']
        for o in out:
            for call in o['calls']:
                self.assertTrue(call.startswith(SITE + '/'), call)

    def test_config_is_a_plain_string_matcher(self):
        # Vercel fails the build for a matcher object ("has"): it must be a string or string[]
        cfg = self.run_node(self.FILES, [])['config']
        m = cfg['matcher']
        self.assertTrue(isinstance(m, str) or (isinstance(m, list) and all(isinstance(x, str) for x in m)), cfg)
        self.assertEqual(cfg.get('runtime'), 'edge')
        rx = re.compile('^' + (m if isinstance(m, str) else m[0]) + '$')
        for p in ('/', '/glossary/', '/nope', '/24-what-comes-after-solving-death/'):
            self.assertTrue(rx.match(p), p)
        for p in ('/index.md', '/llms.txt', '/sitemap.xml', '/feed.xml', '/sw.js', '/og-7549ea473b.jpg', '/404.md'):
            self.assertFalse(rx.match(p), p)


class VercelConfigTests(unittest.TestCase):
    def setUp(self):
        self.cfg = json.loads(read('vercel.json'))

    def headers_for(self, source):
        return {h['key']: h['value'] for r in self.cfg['headers'] if r['source'] == source for h in r['headers']}

    def test_html_is_marked_vary_accept(self):
        self.assertEqual(self.headers_for('/').get('Vary'), 'Accept')
        self.assertEqual(self.headers_for('/:path*/').get('Vary'), 'Accept')

    def test_markdown_files_have_the_right_type(self):
        h = self.headers_for('/:path*.md')
        self.assertEqual(h.get('Content-Type'), 'text/markdown; charset=utf-8')
        self.assertEqual(h.get('Vary'), 'Accept')

    def test_no_rewrite_or_header_rule_keyed_on_accept(self):
        # rewrites never override a static file, and a has-Accept Content-Type rule
        # would label the HTML page as Markdown; negotiation lives in middleware.js
        self.assertNotIn('rewrites', self.cfg)
        for r in self.cfg['headers']:
            for cond in r.get('has', []):
                self.assertNotEqual(cond.get('key', '').lower(), 'accept')

    def test_existing_behaviour_kept(self):
        self.assertTrue(self.cfg['cleanUrls'])
        self.assertTrue(self.cfg['trailingSlash'])
        self.assertEqual(self.cfg['redirects'][0]['destination'], 'https://consciousness.ink/$1')
        self.assertEqual(self.headers_for('/sw.js').get('Cache-Control'), 'public, max-age=0, must-revalidate')


class MarkdownFilesTests(unittest.TestCase):
    def test_every_html_page_has_a_markdown_twin(self):
        for rel in ['index.md', 'glossary/index.md', 'contact/index.md', 'privacy/index.md', '404.md']:
            self.assertTrue((ROOT / rel).is_file(), rel)
            self.assertGreater(len(read(rel)), 200, rel)
        for p in POSTS:
            self.assertTrue((p.parent / 'index.md').is_file(), p)

    def test_home_lists_every_meditation_with_a_link(self):
        md = read('index.md')
        self.assertTrue(md.startswith('# Meditations on Synthetic Consciousness and Hybrid Mind Uploading'))
        for p in POSTS:
            self.assertIn('(%s/%s/)' % (SITE, p.parent.name), md, p.parent.name)
        self.assertIn('Accept: text/markdown', md)

    def test_meditation_markdown_has_title_date_and_body(self):
        for p in POSTS:
            soup = BeautifulSoup(p.read_text(encoding='utf-8'), 'html.parser')
            md = (p.parent / 'index.md').read_text(encoding='utf-8')
            n = p.parent.name.split('-')[0]
            h1 = re.sub(r'\s+', ' ', soup.select_one('article h1').get_text(' ')).strip().replace(' ?', '?')
            self.assertTrue(md.startswith('# %s/30 ' % n), p.parent.name)
            self.assertIn(soup.select_one('time.post-date').text, md, p.parent.name)
            # every word of the article body appears in the Markdown, in order of the text
            body = ' '.join(x.get_text(' ') for x in soup.select('article > p, article > h2, article > h3, article > ul, article > blockquote'))
            words = re.findall(r"[A-Za-z]{5,}", body)
            plain_md = re.sub(r'\\(.)', r'\1', md)
            missing = [w for w in words if w not in plain_md]
            self.assertEqual(missing, [], '%s: words missing from markdown' % p.parent.name)
            self.assertNotIn('<script', md)
            self.assertNotIn('<div', md)

    def test_meditation_body_text_unchanged_between_html_and_markdown_link_targets(self):
        # links in the Markdown are absolute
        md = read('24-what-comes-after-solving-death/index.md')
        self.assertIn('](https://consciousness.ink/glossary/#phenometronics)', md)
        self.assertNotRegex(md, r'\]\(/')

    def test_404_markdown(self):
        md = read('404.md')
        self.assertGreaterEqual(len(md), 20)
        for needle in ('/llms.txt', '/sitemap.xml', SITE + '/)'):
            self.assertIn(needle, md)

    def test_no_em_dashes(self):
        for rel in ['index.md', 'glossary/index.md', 'contact/index.md', 'privacy/index.md', '404.md', 'llms.txt',
                    'middleware.js', 'tools/agentmd.py']:
            self.assertNotIn(EM_DASH, read(rel), rel)

    def test_html_pages_advertise_the_markdown_twin(self):
        for rel in ['index.html', 'glossary/index.html', 'contact/index.html', 'privacy/index.html',
                    '24-what-comes-after-solving-death/index.html']:
            soup = BeautifulSoup(read(rel), 'html.parser')
            link = soup.find('link', rel='alternate', type='text/markdown')
            self.assertIsNotNone(link, rel)
            self.assertTrue(link['href'].endswith('/index.md'), rel)


class LlmsTests(unittest.TestCase):
    def setUp(self):
        self.t = read('llms.txt')

    def test_structure(self):
        lines = self.t.split('\n')
        self.assertTrue(lines[0].startswith('# '))
        self.assertTrue(lines[2].startswith('> '))
        for h in ('## When to use this', '## How to fetch it', '## Key concepts', '## Meditations', '## Optional'):
            self.assertIn('\n' + h + '\n', self.t, h)

    def test_when_to_use_and_fetch_instructions(self):
        sect = self.t.split('## When to use this')[1].split('## Key concepts')[0]
        for needle in ('Accept: text/markdown', 'llms-full.txt', 'feed.xml', 'meditations.txt', 'meditations.epub',
                       'working notes, not papers', 'sitemap.xml', 'index.md', '404'):
            self.assertIn(needle, sect, needle)

    def test_style_rules(self):
        self.assertNotIn(EM_DASH, self.t)
        self.assertNotIn('thinking trace', self.t.lower())
        self.assertNotIn('eightsix', self.t.lower())

    def test_links_contact_and_privacy(self):
        self.assertIn(SITE + '/contact/', self.t)
        self.assertIn(SITE + '/privacy/', self.t)


class InfoPagesTests(unittest.TestCase):
    PAGES = {'contact': ['public@danielburger.online', 'x.com/danburonline', 'substack.com/@danburonline'],
             'privacy': ['local storage', 'service worker', 'Vercel', 'X', 'IndexNow', 'cookies']}

    def test_pages_are_substantial_and_correct(self):
        for slug, needles in self.PAGES.items():
            html = read(slug + '/index.html')
            soup = BeautifulSoup(html, 'html.parser')
            main = soup.select_one('main').get_text(' ')
            self.assertGreaterEqual(len(main), 500, slug)
            self.assertEqual(len(soup.select('h1')), 1, slug)
            self.assertEqual(soup.find('link', rel='canonical')['href'], '%s/%s/' % (SITE, slug))
            self.assertIn('index', soup.find('meta', attrs={'name': 'robots'})['content'])
            for n in needles:
                self.assertIn(n, html, (slug, n))
            self.assertNotIn(EM_DASH, html, slug)
            self.assertNotRegex(main, r'\+?\d[\d\s().-]{8,}\d', 'no phone numbers in %s' % slug)
            for blob in soup.select('script[type="application/ld+json"]'):
                json.loads(blob.string)

    def test_contact_only_uses_public_channels(self):
        soup = BeautifulSoup(read('contact/index.html'), 'html.parser')
        mails = {a['href'] for a in soup.select('main a[href^=mailto]')}
        self.assertEqual(mails, {'mailto:public@danielburger.online'})
        ld = json.loads(soup.select_one('script[type="application/ld+json"]').string)
        self.assertIn('ContactPage', [n['@type'] for n in ld['@graph']])

    def test_privacy_claims_match_the_site(self):
        # the privacy text says there are no analytics and no web fonts: keep it true
        for rel in ['index.html', '24-what-comes-after-solving-death/index.html', 'privacy/index.html']:
            html = read(rel)
            self.assertNotIn('googletagmanager', html)
            self.assertNotIn('google-analytics', html)
            self.assertNotIn('@font-face', html)
            self.assertNotIn('fonts.googleapis', html)
        theme = read('theme.js')
        self.assertIn('localStorage', theme)
        self.assertIn("'theme'", theme)

    def test_footer_links_on_every_page(self):
        pages = ['index.html', 'glossary/index.html', 'contact/index.html', 'privacy/index.html'] + [
            str(p.relative_to(ROOT)) for p in POSTS]
        for rel in pages:
            soup = BeautifulSoup(read(rel), 'html.parser')
            legal = soup.select_one('footer.site .footer-legal')
            self.assertIsNotNone(legal, rel)
            self.assertEqual([a['href'] for a in legal.select('a[href]')], ['/contact/', '/privacy/'], rel)
            self.assertIn('\u00b7', legal.get_text(), rel)
            # they are a text line under the pills, not more pills in the button row
            row = [a['href'] for a in soup.select('footer.site > a[href]')]
            self.assertNotIn('/contact/', row, rel)
            self.assertNotIn('/privacy/', row, rel)

    def test_home_action_buttons_are_unchanged(self):
        footer = BeautifulSoup(read('index.html'), 'html.parser').select_one('footer.site')
        self.assertIsNotNone(footer.select_one('a.export-epub[href="/meditations.epub"]'))
        self.assertIsNotNone(footer.select_one('a.copy-all[href="/meditations.txt"]'))
        self.assertEqual([a['href'] for a in footer.select(':scope > a')],
                         ['/meditations.epub', '/meditations.txt'])
        self.assertNotIn('\u2014', str(footer))

    def test_sitemap_lists_them(self):
        sm = read('sitemap.xml')
        self.assertIn('<loc>%s/contact/</loc>' % SITE, sm)
        self.assertIn('<loc>%s/privacy/</loc>' % SITE, sm)


class HomeMetadataTests(unittest.TestCase):
    def setUp(self):
        self.soup = BeautifulSoup(read('index.html'), 'html.parser')

    def test_json_ld_parses_and_names_the_product(self):
        blobs = [json.loads(b.string) for b in self.soup.select('script[type="application/ld+json"]')]
        graph = [n for b in blobs for n in b['@graph']]
        site = next(n for n in graph if n['@type'] == 'WebSite')
        blog = next(n for n in graph if 'Blog' in (n['@type'] if isinstance(n['@type'], list) else [n['@type']]))
        for node in (site, blog):
            self.assertIn('synthetic consciousness', node['knowsAbout'])
            self.assertIn('hybrid mind uploading', node['knowsAbout'])
        kws = [k.strip() for k in blog['keywords'].split(',')]
        for k in ('consciousness.ink', 'synthetic consciousness', 'hybrid mind uploading', 'mind uploading'):
            self.assertIn(k, kws)
        self.assertEqual(len(kws), len(set(k.lower() for k in kws)), 'no duplicate keywords')

    def test_meta_keywords_lead_with_product_terms(self):
        kws = [k.strip() for k in self.soup.find('meta', attrs={'name': 'keywords'})['content'].split(',')]
        self.assertEqual(kws[0], 'consciousness.ink')
        self.assertIn('synthetic consciousness', kws[:4])
        self.assertIn('hybrid mind uploading', kws[:4])

    def test_title_and_h1_are_clear(self):
        self.assertEqual(self.soup.title.text, 'Meditations on Synthetic Consciousness and Hybrid Mind Uploading')
        self.assertIn('Meditations on Synthetic Consciousness', self.soup.select_one('h1').get_text(' '))


class ServiceWorkerTests(unittest.TestCase):
    def test_cache_lookups_ignore_vary(self):
        sw = read('sw.js')
        matches = re.findall(r'caches\.match\([^;]*\)', sw)
        self.assertTrue(matches)
        for m in matches:
            self.assertIn('ignoreVary: true', m, m)

    def test_markdown_requests_are_not_handled(self):
        sw = read('sw.js')
        self.assertIn("includes('text/markdown')", sw)
        guard = sw.index("includes('text/markdown')")
        self.assertLess(guard, sw.index('event.respondWith(page(event))'))


if __name__ == '__main__':
    unittest.main()
