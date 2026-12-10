"""Short citation labels for bare URLs, and a thinner link set on day 21.

Run after tools/build.py.
"""
import json
import re
import unittest
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent

X_STATUS_RE = re.compile(
    r'^https?://(?:www\.)?(?:x|twitter)\.com/(?:[^/]+/status|i/web/status|i/status)/(\d+)',
    re.I)
MONTHS_EN = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
             'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')


def x_snowflake_label(status_id):
    ts_ms = (int(status_id) >> 22) + 1288834974657
    dt = datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc)
    return '[%s %d]' % (MONTHS_EN[dt.month - 1], dt.year)


def citation_label(href):
    m = X_STATUS_RE.match((href or '').strip())
    if m:
        return x_snowflake_label(m.group(1))
    host = (urlparse(href).hostname or '').lower()
    if host.startswith('www.'):
        host = host[4:]
    return '[%s]' % host if host else None


def _norm_href(u):
    u = (u or '').strip()
    u = re.sub(r'^https?://', '', u, flags=re.I)
    u = re.sub(r'^www\.', '', u, flags=re.I)
    return u.rstrip('/')


def body_links(soup):
    art = soup.select_one('article')
    out = []
    for a in art.select('a[href]'):
        if a.find_parent(class_='x-callout') or a.find_parent(class_='tweet-embed') \
                or a.find_parent(class_='essence') or 'author-link' in (a.get('class') or []) \
                or 'x-callout' in (a.get('class') or []):
            continue
        out.append(a)
    return out


class CitationLabelTests(unittest.TestCase):
    def test_x_status_uses_utc_month_year(self):
        # The day-2 post cited from day 21, already labelled [Aug 2025] on day 2.
        self.assertEqual(
            citation_label('https://x.com/danburonline/status/1959952683374088678'),
            '[Aug 2025]')
        # Same id on twitter.com
        self.assertEqual(
            citation_label('https://twitter.com/danburonline/status/1959952683374088678'),
            '[Aug 2025]')

    def test_hostname_strips_www(self):
        self.assertEqual(
            citation_label('https://www.lesswrong.com/posts/RLScTpwc5W2gGGrL9/identity-isn-t-in-specific-atoms'),
            '[lesswrong.com]')
        self.assertEqual(
            citation_label('https://frc.ri.cmu.edu/~hpm/project.archive/general.articles/1986/dualism.html'),
            '[frc.ri.cmu.edu]')
        self.assertEqual(
            citation_label('https://danburonline.substack.com/p/death-is-an-engineering-challenge'),
            '[danburonline.substack.com]')


class BuiltSiteRefTests(unittest.TestCase):
    def setUp(self):
        self.day21 = ROOT / '21-assisted-suicide-with-extra-steps' / 'index.html'
        self.soup = BeautifulSoup(self.day21.read_text(), 'html.parser')

    def test_day_21_bare_urls_use_short_labels(self):
        expected = {
            'https://x.com/danburonline/status/1959952683374088678': '[Aug 2025]',
            'https://frc.ri.cmu.edu/~hpm/project.archive/general.articles/1986/dualism.html': '[frc.ri.cmu.edu]',
            'https://www.lesswrong.com/posts/RLScTpwc5W2gGGrL9/identity-isn-t-in-specific-atoms': '[lesswrong.com]',
        }
        found = {}
        for a in body_links(self.soup):
            href = a.get('href')
            if href in expected:
                found[href] = a
        self.assertEqual(set(found), set(expected))
        for href, label in expected.items():
            a = found[href]
            self.assertEqual(a.get_text('', strip=True), label, href)
            classes = a.get('class') or []
            self.assertIn('ref', classes, href)
            self.assertNotIn('prose', classes, href)
            self.assertIsNone(a.get('title'))

    def test_day_21_keeps_link_prefix_on_moravec(self):
        html = self.day21.read_text()
        self.assertIn('(link: <a class="ref" href="https://frc.ri.cmu.edu/~hpm/project.archive/general.articles/1986/dualism.html">[frc.ri.cmu.edu]</a>)', html)

    def test_day_21_body_has_no_repeat_internal_targets(self):
        hrefs = [a['href'] for a in body_links(self.soup) if not a['href'].startswith('http')]
        self.assertEqual(hrefs, list(dict.fromkeys(hrefs)), 'no repeated internal targets')
        # A small, helpful set only: first key glossary terms and the main day-18 cross-ref.
        self.assertLessEqual(len(hrefs), 6)
        self.assertIn('/glossary/#copy-based-survival', hrefs)
        self.assertIn('/18-process-world-line/', hrefs)

    def test_no_post_body_link_shows_its_own_url(self):
        bare = []
        for page in sorted(ROOT.glob('[0-9]*-*/index.html')):
            soup = BeautifulSoup(page.read_text(), 'html.parser')
            if not soup.select_one('article'):
                continue
            for a in body_links(soup):
                href = a.get('href') or ''
                text = a.get_text('', strip=True)
                if href.startswith('http') and _norm_href(text) == _norm_href(href):
                    bare.append((page.parent.name, href, text))
        self.assertEqual(bare, [], 'body links must use a short label, not the raw URL')

    def test_day_21_embed_has_measured_height(self):
        wrap = self.soup.select_one('.tweet-embed')
        self.assertIsNotNone(wrap)
        dh = wrap.get('data-h') or ''
        self.assertTrue(dh, 'day 21 tweet-embed needs a measured data-h series')
        pts = []
        for part in dh.split(','):
            w, h = part.split(':')
            pts.append((int(w), float(h)))
        self.assertGreaterEqual(len(pts), 2)
        widths = [w for w, _ in pts]
        self.assertIn(276, widths)
        self.assertIn(550, widths)
        self.assertTrue(all(h > 200 for _, h in pts), 'reserved height should match a long note tweet')

class Day22PublishTests(unittest.TestCase):
    def setUp(self):
        self.page = ROOT / '22-it-would-say-that-wouldnt-it' / 'index.html'
        self.soup = BeautifulSoup(self.page.read_text(), 'html.parser')

    def test_day_22_is_no_longer_a_stub(self):
        meta = json.loads((ROOT / 'tools/meta.json').read_text())['22-it-would-say-that-wouldnt-it']
        self.assertNotIn('part', meta)
        self.assertNotIn('continued', meta)
        self.assertNotIn('x_pending', meta)
        self.assertEqual(meta.get('x'), '2129812128592982201')
        self.assertIsNone(self.soup.select_one('.post-part'))
        self.assertIsNone(self.soup.select_one('.part-note'))
        img = self.soup.select_one('figure.post-media img')
        self.assertIsNotNone(img)
        self.assertIn('simulation-vs-replacement', img.get('src', ''))

    def test_day_22_substack_uses_a_short_label(self):
        href = 'https://danburonline.substack.com/p/death-is-an-engineering-challenge'
        found = [a for a in body_links(self.soup) if a.get('href') == href]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].get_text('', strip=True), '[danburonline.substack.com]')
        self.assertIn('ref', found[0].get('class') or [])
        self.assertNotIn('prose', found[0].get('class') or [])

    def test_day_22_body_links_are_first_mention_only(self):
        hrefs = [a['href'] for a in body_links(self.soup)]
        self.assertEqual(hrefs, list(dict.fromkeys(hrefs)), 'no repeated targets')
        self.assertLessEqual(len(hrefs), 10)
        self.assertIn('/17-synconetics-programme/', hrefs)
        self.assertIn('/glossary/#computational-functionalism', hrefs)

    def test_day_22_embed_has_measured_height(self):
        wrap = self.soup.select_one('.tweet-embed')
        self.assertIsNotNone(wrap)
        dh = wrap.get('data-h') or ''
        self.assertTrue(dh, 'day 22 tweet-embed needs a measured data-h series')
        pts = []
        for part in dh.split(','):
            w, h = part.split(':')
            pts.append((int(w), float(h)))
        self.assertGreaterEqual(len(pts), 2)
        widths = [w for w, _ in pts]
        self.assertIn(276, widths)
        self.assertIn(550, widths)
        self.assertTrue(all(h > 200 for _, h in pts), 'reserved height should match a long note tweet')


class Day23PublishTests(unittest.TestCase):
    def setUp(self):
        self.page = ROOT / '23-classical-mind-uploading-is-an-existential-risk-to-humanity' / 'index.html'
        self.soup = BeautifulSoup(self.page.read_text(), 'html.parser')

    def test_day_23_is_no_longer_a_stub(self):
        meta = json.loads((ROOT / 'tools/meta.json').read_text())['23-classical-mind-uploading-is-an-existential-risk-to-humanity']
        self.assertNotIn('part', meta)
        self.assertNotIn('continued', meta)
        self.assertNotIn('x_pending', meta)
        self.assertEqual(meta.get('x'), '2129819585700647238')
        self.assertIsNone(self.soup.select_one('.post-part'))
        self.assertIsNone(self.soup.select_one('.part-note'))
        img = self.soup.select_one('figure.post-media img')
        self.assertIsNotNone(img)
        self.assertIn('timescale-mismatch', img.get('src', ''))

    def test_day_23_essay_draft_uses_a_short_label(self):
        href = 'https://x.com/danburonline/status/2103997825839235148'
        found = [a for a in body_links(self.soup) if a.get('href') == href]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].get_text('', strip=True), '[Sep 2026]')
        self.assertIn('ref', found[0].get('class') or [])
        self.assertNotIn('prose', found[0].get('class') or [])

    def test_day_23_body_links_are_first_mention_only(self):
        hrefs = [a['href'] for a in body_links(self.soup)]
        self.assertEqual(hrefs, list(dict.fromkeys(hrefs)), 'no repeated targets')
        self.assertLessEqual(len(hrefs), 10)
        self.assertIn('/17-synconetics-programme/', hrefs)
        self.assertIn('/glossary/#existential-gambling', hrefs)
        self.assertIn('/22-it-would-say-that-wouldnt-it/', hrefs)

    def test_day_23_embed_has_measured_height(self):
        wrap = self.soup.select_one('.tweet-embed')
        self.assertIsNotNone(wrap)
        dh = wrap.get('data-h') or ''
        self.assertTrue(dh, 'day 23 tweet-embed needs a measured data-h series')
        pts = []
        for part in dh.split(','):
            w, h = part.split(':')
            pts.append((int(w), float(h)))
        self.assertGreaterEqual(len(pts), 2)
        widths = [w for w, _ in pts]
        self.assertIn(276, widths)
        self.assertIn(550, widths)
        self.assertTrue(all(h > 200 for _, h in pts), 'reserved height should match a long note tweet')


class Day24PublishTests(unittest.TestCase):
    def setUp(self):
        self.page = ROOT / '24-what-comes-after-solving-death' / 'index.html'
        self.soup = BeautifulSoup(self.page.read_text(), 'html.parser')

    def test_day_24_is_no_longer_a_stub(self):
        meta = json.loads((ROOT / 'tools/meta.json').read_text())
        m = meta['24-what-comes-after-solving-death']
        self.assertNotIn('part', m)
        self.assertNotIn('continued', m)
        self.assertNotIn('x_pending', m)
        self.assertEqual(m.get('x'), '2129827727842877445')
        self.assertIsNone(self.soup.select_one('.post-part'))
        self.assertIsNone(self.soup.select_one('.part-note'))
        img = self.soup.select_one('figure.post-media img')
        self.assertIsNotNone(img)
        self.assertIn('off-the-map', img.get('src', ''))

    def test_days_through_24_are_not_stubs(self):
        meta = json.loads((ROOT / 'tools/meta.json').read_text())
        leftover = [slug for slug, m in meta.items()
                    if any(k in m for k in ('part', 'continued', 'x_pending'))
                    and int(slug.split('-', 1)[0]) <= 24]
        self.assertEqual(leftover, [], leftover)
        for page in sorted(ROOT.glob('[0-9]*-*/index.html')):
            n = int(page.parent.name.split('-', 1)[0])
            if n >= 25:
                continue
            soup = BeautifulSoup(page.read_text(), 'html.parser')
            self.assertIsNone(soup.select_one('.post-part'), page.parent.name)
            self.assertIsNone(soup.select_one('article .part-note'), page.parent.name)
        home = BeautifulSoup((ROOT / 'index.html').read_text(), 'html.parser')
        self.assertNotIn('Part 1', home.get_text())
        self.assertIsNone(home.select_one('.part-note'))

    def test_day_25_is_a_coming_soon_stub(self):
        slug = '25-operational-consciousness-mechanics'
        meta = json.loads((ROOT / 'tools/meta.json').read_text())
        m = meta[slug]
        self.assertEqual(m.get('part'), 'Part 1')
        self.assertTrue(m.get('x_pending'))
        self.assertEqual(m.get('continued'),
                         'The visualisation and the rest of this meditation will be posted soon.')
        self.assertNotIn('x', m)
        page = ROOT / slug / 'index.html'
        soup = BeautifulSoup(page.read_text(), 'html.parser')
        self.assertEqual(soup.select_one('header.post-header .post-part').get_text(strip=True), 'Part 1')
        note = soup.select_one('article .part-note')
        self.assertIsNotNone(note)
        self.assertEqual(note.get_text(strip=True), m['continued'])
        self.assertIsNone(soup.select_one('a.x-callout'))
        self.assertIsNone(soup.select_one('.tweet-embed'))
        # fade is on the paragraph immediately before the soon-note
        css = (ROOT / 'styles.css').read_text(encoding='utf-8')
        self.assertIn('article p:has(+ .part-note)', css)

    def test_day_26_is_a_coming_soon_stub(self):
        slug = '26-the-bootloader'
        meta = json.loads((ROOT / 'tools/meta.json').read_text())
        m = meta[slug]
        self.assertEqual(m.get('part'), 'Part 1')
        self.assertTrue(m.get('x_pending'))
        self.assertEqual(m.get('continued'),
                         'The visualisation and the rest of this meditation will be posted soon.')
        self.assertNotIn('x', m)
        page = ROOT / slug / 'index.html'
        soup = BeautifulSoup(page.read_text(), 'html.parser')
        self.assertEqual(soup.select_one('header.post-header .post-part').get_text(strip=True), 'Part 1')
        note = soup.select_one('article .part-note')
        self.assertIsNotNone(note)
        self.assertEqual(note.get_text(strip=True), m['continued'])
        self.assertIsNone(soup.select_one('a.x-callout'))
        self.assertIsNone(soup.select_one('.tweet-embed'))
        self.assertEqual(soup.select_one('time.post-date')['datetime'], '2026-12-07')
        hrefs = [a['href'] for a in body_links(soup)]
        self.assertEqual(hrefs, list(dict.fromkeys(hrefs)), 'no repeated targets')
        self.assertLess(len(hrefs), 10)
        for href in (
            '/17-synconetics-programme/',
            '/13-brain-centredness/',
            'https://x.com/eightsixscience',
            '/glossary/#world-line-fidelity',
            '/18-process-world-line/',
            '/3-solving-death/',
            '/20-insane-maniacal-sense-of-urgency-to-solve-death/',
            '/11-morphological-independence/',
        ):
            self.assertIn(href, hrefs)

    def test_day_27_is_a_coming_soon_stub(self):
        slug = '27-isolated-from-what'
        meta = json.loads((ROOT / 'tools/meta.json').read_text())
        m = meta[slug]
        self.assertEqual(m.get('part'), 'Part 1')
        self.assertTrue(m.get('x_pending'))
        self.assertEqual(m.get('continued'),
                         'The visualisation and the rest of this meditation will be posted soon.')
        self.assertNotIn('x', m)
        page = ROOT / slug / 'index.html'
        soup = BeautifulSoup(page.read_text(), 'html.parser')
        self.assertEqual(soup.select_one('header.post-header .post-part').get_text(strip=True), 'Part 1')
        note = soup.select_one('article .part-note')
        self.assertIsNotNone(note)
        self.assertEqual(note.get_text(strip=True), m['continued'])
        self.assertIsNone(soup.select_one('a.x-callout'))
        self.assertIsNone(soup.select_one('.tweet-embed'))
        self.assertEqual(soup.select_one('time.post-date')['datetime'], '2026-12-08')
        self.assertIsNotNone(soup.select_one('article ul.en-list'))
        hrefs = [a['href'] for a in body_links(soup)]
        self.assertEqual(hrefs, list(dict.fromkeys(hrefs)), 'no repeated targets')
        self.assertLess(len(hrefs), 10)
        for href in (
            '/26-the-bootloader/',
            '/7-augmented-cognition/',
            '/6-substrate-independence/',
            '/13-brain-centredness/',
            'https://x.com/danburonline/status/2082061666993238220',
            'https://x.com/danburonline/status/2045374753444188486',
        ):
            self.assertIn(href, hrefs)
        # no glossary link on the unsettled name
        self.assertFalse(any('functional-brain-isolation' in h for h in hrefs))

    def test_day_28_is_a_coming_soon_stub(self):
        slug = '28-reorganisation-on-purpose'
        meta = json.loads((ROOT / 'tools/meta.json').read_text())
        m = meta[slug]
        self.assertEqual(m.get('part'), 'Part 1')
        self.assertTrue(m.get('x_pending'))
        self.assertEqual(m.get('continued'),
                         'The visualisation and the rest of this meditation will be posted soon.')
        self.assertNotIn('x', m)
        page = ROOT / slug / 'index.html'
        soup = BeautifulSoup(page.read_text(), 'html.parser')
        self.assertEqual(soup.select_one('header.post-header .post-part').get_text(strip=True), 'Part 1')
        note = soup.select_one('article .part-note')
        self.assertIsNotNone(note)
        self.assertEqual(note.get_text(strip=True), m['continued'])
        self.assertIsNone(soup.select_one('a.x-callout'))
        self.assertIsNone(soup.select_one('.tweet-embed'))
        self.assertEqual(soup.select_one('time.post-date')['datetime'], '2026-12-09')
        self.assertIsNotNone(soup.select_one('article ul.en-list'))
        hrefs = [a['href'] for a in body_links(soup)]
        self.assertEqual(hrefs, list(dict.fromkeys(hrefs)), 'no repeated targets')
        self.assertLess(len(hrefs), 10)
        for href in (
            '/11-morphological-independence/',
            '/26-the-bootloader/',
            'https://doi.org/10.1093/bjps/axs011',
            '/9-multiple-realisability/',
            'https://www.nature.com/articles/nature20113',
            '/25-operational-consciousness-mechanics/',
            '/19-abracadabra-is-not-a-brain-mechanism/',
        ):
            self.assertIn(href, hrefs)

    def test_day_29_is_a_coming_soon_stub(self):
        slug = '29-a-wbe-person-but-not-via-simulations'
        meta = json.loads((ROOT / 'tools/meta.json').read_text())
        m = meta[slug]
        self.assertEqual(m.get('part'), 'Part 1')
        self.assertTrue(m.get('x_pending'))
        self.assertEqual(m.get('continued'),
                         'The visualisation and the rest of this meditation will be posted soon.')
        self.assertNotIn('x', m)
        page = ROOT / slug / 'index.html'
        soup = BeautifulSoup(page.read_text(), 'html.parser')
        self.assertEqual(soup.select_one('header.post-header .post-part').get_text(strip=True), 'Part 1')
        note = soup.select_one('article .part-note')
        self.assertIsNotNone(note)
        self.assertEqual(note.get_text(strip=True), m['continued'])
        self.assertIsNone(soup.select_one('a.x-callout'))
        self.assertIsNone(soup.select_one('.tweet-embed'))
        self.assertEqual(soup.select_one('time.post-date')['datetime'], '2026-12-10')
        hrefs = [a['href'] for a in body_links(soup)]
        self.assertEqual(hrefs, list(dict.fromkeys(hrefs)), 'no repeated targets')
        for href in (
            '/2-hybrid-mind-uploading/',
            '/6-substrate-independence/',
            '/12-distributed-unification/',
            '/4-measurements-models-theories/',
            '/7-augmented-cognition/',
            '/18-process-world-line/',
            '/11-morphological-independence/',
            '/28-reorganisation-on-purpose/',
            'https://x.com/danburonline/status/1939742893691781259',
            'https://x.com/danburonline/status/2045451947109478566',
            'https://x.com/danburonline/status/2104351025863840183',
            'https://x.com/danburonline/status/1939759548446695785',
            'https://doi.org/10.1016/j.isci.2019.07.046',
        ):
            self.assertIn(href, hrefs)

    def test_day_24_x_refs_use_short_labels(self):
        expected = {
            'https://x.com/danburonline/status/2100608380771381677': '[Sep 2026]',
            'https://x.com/danburonline/status/2103087394266182045': '[Sep 2026]',
        }
        found = {a.get('href'): a for a in body_links(self.soup) if a.get('href') in expected}
        self.assertEqual(set(found), set(expected))
        for href, label in expected.items():
            a = found[href]
            self.assertEqual(a.get_text('', strip=True), label, href)
            self.assertIn('ref', a.get('class') or [])
            self.assertNotIn('prose', a.get('class') or [])

    def test_day_24_body_links_are_first_mention_only(self):
        hrefs = [a['href'] for a in body_links(self.soup)]
        self.assertEqual(hrefs, list(dict.fromkeys(hrefs)), 'no repeated targets')
        self.assertLessEqual(len(hrefs), 10)
        self.assertIn('/glossary/#phenometronics', hrefs)
        self.assertIn('/17-synconetics-programme/', hrefs)
        # "day seventeen" must not swallow a nested day-seven link
        html = self.page.read_text()
        self.assertNotIn('day seven</a>teen', html)

    def test_day_24_embed_has_measured_height(self):
        wrap = self.soup.select_one('.tweet-embed')
        self.assertIsNotNone(wrap)
        dh = wrap.get('data-h') or ''
        self.assertTrue(dh, 'day 24 tweet-embed needs a measured data-h series')
        pts = []
        for part in dh.split(','):
            w, h = part.split(':')
            pts.append((int(w), float(h)))
        self.assertGreaterEqual(len(pts), 2)
        widths = [w for w, _ in pts]
        self.assertIn(276, widths)
        self.assertIn(550, widths)
        self.assertTrue(all(h > 200 for _, h in pts), 'reserved height should match a long note tweet')



if __name__ == '__main__':
    unittest.main()
