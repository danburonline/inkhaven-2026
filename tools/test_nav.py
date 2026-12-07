"""In-post All meditations panel: oldest at the top.

Run after tools/build.py.
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which('node')

# Recreates the fetch callback in nav.js: sort by n ascending, then build(order).
# The mock build records the list it received.
HARNESS = r'''
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const posts = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const m = src.match(/fetch\('\/posts\.json[^']+'\)[\s\S]*?\.then\(function \(posts\) \{([\s\S]*?)\}\)\.catch/);
if (!m) {
  console.error('could not find the posts.json fetch callback in nav.js');
  process.exit(2);
}
let built = null;
function build(list) { built = list; }
let order = null;
eval(m[1]);
if (!built) {
  console.error('build() was not called');
  process.exit(3);
}
console.log(JSON.stringify({
  first: {n: built[0].n, short: built[0].short},
  last: {n: built[built.length - 1].n, short: built[built.length - 1].short},
  nums: built.map((p) => p.n),
  usedOrder: built === order
}));
'''


class NumMenuOrderTests(unittest.TestCase):
    def test_panel_lists_oldest_first(self):
        if not NODE:
            self.skipTest('node is not installed')
        nav = ROOT / 'nav.js'
        posts = ROOT / 'posts.json'
        r = subprocess.run(
            [NODE, '-e', HARNESS, str(nav), str(posts)],
            capture_output=True, text=True, timeout=20, cwd=str(ROOT),
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout.strip())
        self.assertEqual(out['first']['n'], 0)
        self.assertEqual(out['first']['short'], 'The Start')
        self.assertEqual(out['nums'], sorted(out['nums']))
        self.assertEqual(out['last']['n'], max(out['nums']))
        self.assertTrue(out['usedOrder'], 'the panel should be built from the oldest-first order')

    def test_current_highlight_and_scroll_still_present(self):
        js = (ROOT / 'nav.js').read_text(encoding='utf-8')
        self.assertIn("cur ? ' class=\"current\" aria-current=\"page\"'", js)
        self.assertIn('function revealCurrent()', js)
        self.assertIn("cur.scrollIntoView({ block: 'nearest', inline: 'nearest' });", js)
        # open() still scrolls the current item into view
        self.assertRegex(
            js,
            r'function open\(\) \{[\s\S]*?revealCurrent\(\);',
        )
        self.assertRegex(
            js,
            r'order = posts\.slice\(\)\.sort\(function \(a, b\) \{ return a\.n - b\.n; \}\);\s*build\(order\);',
            'the panel must be built from the oldest-first order, not raw posts.json',
        )


if __name__ == '__main__':
    unittest.main()
