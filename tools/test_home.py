"""Homepage defaults: gallery for a first visit, posts oldest to newest.

Run after tools/build.py.
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
SITE = 'https://consciousness.ink'
NODE = shutil.which('node')

# Mirrors VIEW_HEAD in tools/build.py / the homepage <head> script.
RESOLVE = r'''
function resolve(search, stored) {
  var m = String(search).match(/[?&]view=(grid|list|tldr)(?:&|$)/);
  var v = m ? m[1] : (stored || "grid");
  if (v !== "grid" && v !== "list" && v !== "tldr") v = "grid";
  return v;
}
const cases = JSON.parse(process.argv[1]);
console.log(JSON.stringify(cases.map((c) => resolve(c[0], c[1]))));
'''


# Mirrors the sort half of VIEW_HEAD. Query wins; invalid values fall back.
RESOLVE_SORT = r'''
function resolveSort(search, stored) {
  var m = String(search).match(/[?&]sort=(old|new|long|short)(?:&|$)/);
  var s = m ? m[1] : (stored || "old");
  if (s !== "old" && s !== "new" && s !== "long" && s !== "short") s = "old";
  return s;
}
const cases = JSON.parse(process.argv[1]);
console.log(JSON.stringify(cases.map((c) => resolveSort(c[0], c[1]))));
'''


class HomeDefaultsTests(unittest.TestCase):
    def setUp(self):
        self.soup = BeautifulSoup((ROOT / 'index.html').read_text(encoding='utf-8'), 'html.parser')
        self.html = (ROOT / 'index.html').read_text(encoding='utf-8')

    def test_html_defaults_to_gallery(self):
        self.assertEqual(self.soup.html.get('data-home-view'), 'grid')
        pressed = {b['data-view']: b['aria-pressed'] for b in self.soup.select('.view-btn')}
        self.assertEqual(pressed.get('grid'), 'true')
        self.assertEqual(pressed.get('list'), 'false')
        self.assertEqual(pressed.get('tldr'), 'false')

    def test_view_script_defaults_to_grid_and_honours_a_saved_choice(self):
        # the early head script, so the gallery paints without a flash of the list
        self.assertIn('localStorage.getItem("home-view")||"grid"', self.html)
        self.assertIn('removeAttribute("data-home-view")', self.html)
        self.assertRegex(self.html, r'view=\(grid\|list\|tldr\)')

    def test_view_resolution(self):
        if not NODE:
            self.skipTest('node is not installed')
        cases = [
            ['', ''],            # first visit
            ['', None],
            ['', 'grid'],        # saved gallery
            ['', 'list'],        # saved list
            ['', 'tldr'],        # saved TL;DR
            ['?view=list', 'grid'],   # query wins
            ['?view=grid', 'list'],
            ['?view=tldr', 'grid'],
            ['?view=tldr', 'list'],
            ['?view=list', 'tldr'],
            ['/foo?x=1&view=list', 'grid'],
            ['?view=list&ref=1', 'grid'],
            ['?view=other', ''],      # ignored, first visit
            ['?view=other', 'list'],  # ignored, saved list
            ['?view=other', 'tldr'],
            ['', 'weird'],           # unknown stored value -> default gallery
        ]
        payload = [[s, ('' if st is None else st)] for s, st in cases]
        r = subprocess.run([NODE, '-e', RESOLVE, json.dumps(payload)],
                           capture_output=True, text=True, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout.strip()), [
            'grid', 'grid', 'grid', 'list', 'tldr',
            'list', 'grid', 'tldr', 'tldr', 'list',
            'list', 'list', 'grid', 'list', 'tldr', 'grid',
        ])

    def test_posts_are_oldest_to_newest_in_both_views(self):
        # list, gallery and TL;DR share one .post-list, so one order covers all
        ns = [int(li['data-n']) for li in self.soup.select('.post-list li')]
        self.assertEqual(ns, sorted(ns))
        self.assertEqual(ns[0], min(ns))
        self.assertEqual(ns[-1], max(ns))
        self.assertEqual(ns[0], 0, 'the series starts at day 0, the oldest meditation')
        first_title = self.soup.select_one('.post-list li .title').get_text(' ', strip=True)
        self.assertTrue(first_title.startswith('0/30'), first_title)
        sel = self.soup.select_one('.sort option[selected]')
        self.assertIsNotNone(sel)
        self.assertEqual(sel['value'], 'old')
        opts = self.soup.select('.sort option')
        self.assertEqual([(o['value'], o.get_text(strip=True), o.has_attr('selected')) for o in opts], [
            ('old', 'First to last', True),
            ('new', 'Last to first', False),
            ('long', 'Longest first', False),
            ('short', 'Shortest first', False),
        ])

    def test_home_markdown_matches_that_order(self):
        md = (ROOT / 'index.md').read_text(encoding='utf-8')
        links = re.findall(r'^\- \[.*?\]\(https://consciousness\.ink/([^/]+)/\)', md, re.M)
        # drop non-meditation links that might appear later; only the list under Meditations
        section = md.split('## Meditations', 1)[1].split('## Glossary', 1)[0]
        slugs = re.findall(r'\]\(https://consciousness\.ink/([^/]+)/\)', section)
        self.assertTrue(slugs[0].startswith('0-'), slugs[:3])
        self.assertTrue(slugs[-1].startswith(str(max(int(s.split('-')[0]) for s in slugs)) + '-'), slugs[-1])
        nums = [int(s.split('-')[0]) for s in slugs]
        self.assertEqual(nums, sorted(nums))

    def test_feed_stays_newest_first(self):
        feed = (ROOT / 'feed.xml').read_text(encoding='utf-8')
        links = re.findall(r'<item>\s*<title>.*?</title>\s*<link>([^<]+)</link>', feed, re.S)
        self.assertTrue(links)
        nums = [int(re.search(r'/(\d+)-', u).group(1)) for u in links]
        self.assertEqual(nums, sorted(nums, reverse=True))
        self.assertEqual(nums[0], max(nums))

    def test_llms_txt_and_sitemap_order_unchanged(self):
        # llms.txt already listed oldest first; sitemap lists newest first (same as before)
        llms = (ROOT / 'llms.txt').read_text(encoding='utf-8')
        section = llms.split('## Meditations', 1)[1].split('## Optional', 1)[0]
        slugs = re.findall(r'\]\(https://consciousness\.ink/([^/]+)/\)', section)
        nums = [int(s.split('-')[0]) for s in slugs]
        self.assertEqual(nums, sorted(nums))
        sm = (ROOT / 'sitemap.xml').read_text(encoding='utf-8')
        post_urls = re.findall(r'<loc>%s/(\d+-[^/<]+)/</loc>' % re.escape(SITE), sm)
        post_nums = [int(s.split('-')[0]) for s in post_urls]
        self.assertEqual(post_nums, sorted(post_nums, reverse=True))

    def test_tldr_toggle_sits_next_to_gallery(self):
        btns = self.soup.select('.view-toggle .view-btn')
        self.assertEqual([b['data-view'] for b in btns], ['list', 'grid', 'tldr'])
        tldr = btns[2]
        self.assertEqual(tldr['aria-label'], 'TL;DR')
        self.assertEqual(tldr['title'], 'TL;DR')
        self.assertTrue(tldr.select_one('svg'))

    def test_tldr_cards_cover_every_post_and_skip_part_clutter(self):
        essences = json.loads((ROOT / 'tools/essence.json').read_text(encoding='utf-8'))
        items = self.soup.select('.post-list li')
        self.assertGreaterEqual(len(items), 8)
        for li in items:
            card = li.select_one('aside.home-tldr')
            self.assertIsNotNone(card, 'day %s needs a TL;DR card' % li['data-n'])
            self.assertIn('essence', card.get('class', []))
            self.assertEqual(card.select_one('.essence-label').get_text(strip=True), 'TL;DR')
            heading = card.select_one('.tldr-heading a')
            self.assertIsNotNone(heading)
            n = li['data-n']
            href = heading['href']
            self.assertTrue(href.startswith('/%s-' % n) or href == '/%s/' % n or re.match(r'/%s-[^/]+/' % n, href), href)
            self.assertTrue(heading.get_text(' ', strip=True).startswith('%s/30 ' % n), heading.get_text())
            slug = href.strip('/').split('/')[0] if False else href.strip('/').rstrip('/').split('/')[0]
            # href is /slug/
            slug = href.strip('/')
            text = re.sub(r'\s+', ' ', card.select_one('.essence-text').get_text('')).strip()
            self.assertEqual(text, essences[slug])
            self.assertIsNone(card.select_one('.x-callout'))
            self.assertIsNone(card.select_one('.part-note'))
            self.assertNotIn('Part 1', card.get_text())
            # every published day, including a coming-soon stub, still has a card
        stub_ns = {int(li['data-n']) for li in items}
        for n in (22, 23, 24, 25, 26, 27, 28, 29):
            self.assertIn(n, stub_ns)

    def test_tldr_is_hidden_outside_tldr_view(self):
        css = (ROOT / 'styles.css').read_text(encoding='utf-8')
        self.assertIn('html:not([data-home-view="tldr"]) .home-tldr { display: none; }', css)
        self.assertIn('html[data-home-view="tldr"] .post-list', css)

    def test_sort_script_persists_like_view(self):
        # early head script reads home-sort; the blocking script after the list
        # applies it before first paint, so the order does not flash.
        self.assertIn('localStorage.getItem("home-sort")||"old"', self.html)
        self.assertIn('setAttribute("data-home-sort",s)', self.html)
        self.assertRegex(self.html, r'sort=\(old\|new\|long\|short\)')
        self.assertIn("localStorage.setItem('home-sort', k)", (ROOT / 'nav.js').read_text())
        # applied next to the list, not only in deferred nav.js
        after_list = self.html.split('<ul class="post-list">', 1)[1].split('<!-- posts:end -->', 1)[0]
        self.assertIn('data-home-sort', after_list)
        self.assertIn('list.appendChild(li)', after_list)

    def test_sort_resolution(self):
        if not NODE:
            self.skipTest('node is not installed')
        cases = [
            ['', ''],              # first visit
            ['', None],
            ['', 'old'],           # saved first-to-last
            ['', 'new'],           # saved last-to-first
            ['', 'long'],
            ['', 'short'],
            ['?sort=new', 'old'],  # query wins
            ['?sort=old', 'new'],
            ['?sort=long', 'short'],
            ['?sort=short', 'long'],
            ['?view=tldr&sort=new', 'old'],
            ['?sort=new&view=list', 'grid'],
            ['?sort=new&ref=1', 'old'],
            ['?sort=other', ''],       # ignored, first visit
            ['?sort=other', 'new'],    # ignored, saved new
            ['?sort=other', 'long'],
            ['', 'weird'],             # unknown stored value -> default old
        ]
        payload = [[s, ('' if st is None else st)] for s, st in cases]
        r = subprocess.run([NODE, '-e', RESOLVE_SORT, json.dumps(payload)],
                           capture_output=True, text=True, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout.strip()), [
            'old', 'old', 'old', 'new', 'long', 'short',
            'new', 'old', 'long', 'short',
            'new', 'new', 'new',
            'old', 'new', 'long', 'old',
        ])



if __name__ == '__main__':
    unittest.main()
