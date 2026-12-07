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
  var m = String(search).match(/[?&]view=(grid|list)(?:&|$)/);
  var v = m ? m[1] : (stored || "grid");
  return v === "grid" ? "grid" : "list";
}
const cases = JSON.parse(process.argv[1]);
console.log(JSON.stringify(cases.map((c) => resolve(c[0], c[1]))));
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

    def test_view_script_defaults_to_grid_and_honours_a_saved_choice(self):
        # the early head script, so the gallery paints without a flash of the list
        head = self.soup.head.get_text('\n') if False else str(self.soup.head)
        self.assertIn('localStorage.getItem("home-view")||"grid"', self.html)
        self.assertIn('removeAttribute("data-home-view")', self.html)
        self.assertRegex(self.html, r'view=\(grid\|list\)')

    def test_view_resolution(self):
        if not NODE:
            self.skipTest('node is not installed')
        cases = [
            ['', ''],            # first visit
            ['', None],
            ['', 'grid'],        # saved gallery
            ['', 'list'],        # saved list
            ['?view=list', 'grid'],   # query wins
            ['?view=grid', 'list'],
            ['/foo?x=1&view=list', 'grid'],
            ['?view=list&ref=1', 'grid'],
            ['?view=other', ''],      # ignored, first visit
            ['?view=other', 'list'],  # ignored, saved list
        ]
        # None is JSON null; treat like missing storage by passing ""
        payload = [[s, ('' if st is None else st)] for s, st in cases]
        r = subprocess.run([NODE, '-e', RESOLVE, json.dumps(payload)],
                           capture_output=True, text=True, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout.strip()), [
            'grid', 'grid', 'grid', 'list', 'list', 'grid', 'list', 'list', 'grid', 'list',
        ])

    def test_posts_are_oldest_to_newest_in_both_views(self):
        # list and gallery share one .post-list, so one order covers both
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


if __name__ == '__main__':
    unittest.main()
