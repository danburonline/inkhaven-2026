"""Markdown output and page content for agents (used by tools/build.py).

- html_to_md(): turns the article HTML the build already produces into Markdown,
  so the .md files and the HTML pages come from the same source.
- CONTACT_HTML / PRIVACY_HTML: the text of /contact/ and /privacy/. The Markdown
  versions of those pages are converted from the same fragments.
No em dashes anywhere in this file or its output.
"""
import re
from bs4 import BeautifulSoup, NavigableString

EMAIL = 'public@danielburger.online'
PRIVACY_UPDATED_ISO = '2026-12-06'
PRIVACY_UPDATED = '6 December 2026'


def _abs(href, site):
    if href.startswith('//'):
        return 'https:' + href
    if href.startswith('/'):
        return site + href
    return href


def _esc(t):
    t = t.replace('\\', '\\\\')
    t = t.replace('*', '\\*').replace('`', '\\`').replace('[', '\\[').replace(']', '\\]')
    t = re.sub(r'(?<![A-Za-z0-9])_|_(?![A-Za-z0-9])', r'\\_', t)
    t = re.sub(r'<(?=[A-Za-z/!?])', r'\\<', t)
    return t


def _line_start_escape(line):
    # keep a paragraph from turning into a heading, list, quote or rule
    if re.match(r'^(#{1,6}(\s|$)|>|[-+]\s|\d+[.)]\s|={3,}|-{3,})', line):
        return '\\' + line
    return line


def _inline(node, site):
    out = []
    for c in node.children:
        if isinstance(c, NavigableString):
            if type(c).__name__ in ('Comment', 'Doctype'):
                continue
            out.append(_esc(re.sub(r'\s+', ' ', str(c))))
            continue
        n = c.name
        classes = c.get('class') or []
        if n in ('script', 'style', 'svg', 'button', 'noscript') or 'sec-at' in classes or 'tcopy' in classes:
            continue
        if n == 'br':
            out.append('  \n')
        elif n in ('em', 'i'):
            inner = _inline(c, site).strip()
            if inner:
                out.append('*%s*' % inner)
        elif n in ('strong', 'b'):
            inner = _inline(c, site).strip()
            if inner:
                out.append('**%s**' % inner)
        elif n == 'code':
            out.append('`%s`' % c.get_text())
        elif n == 'img':
            src = c.get('src')
            if src:
                out.append('![%s](%s)' % (_esc(c.get('alt') or ''), _abs(src, site)))
        elif n == 'a':
            href = c.get('href') or ''
            raw = re.sub(r'\s+', ' ', c.get_text()).strip()
            if not href or href.startswith('javascript:'):
                out.append(_inline(c, site))
            elif raw and re.sub(r'/$', '', raw) == re.sub(r'/$', '', _abs(href, site)):
                out.append('<%s>' % _abs(href, site))
            else:
                inner = _inline(c, site).strip()
                out.append('[%s](%s)' % (inner or _abs(href, site), _abs(href, site)))
        else:
            out.append(_inline(c, site))
    return ''.join(out)


def _tidy(s):
    s = re.sub(r'[ \t]+\n', '\n', s) if '  \n' not in s else s
    return re.sub(r' {2,}(?!\n)', ' ', s).strip()


def _blocks(node, site, out):
    for c in node.children:
        if isinstance(c, NavigableString):
            t = re.sub(r'\s+', ' ', str(c)).strip()
            if t and type(c).__name__ not in ('Comment', 'Doctype'):
                out.append(_line_start_escape(_esc(t)))
            continue
        n = c.name
        classes = c.get('class') or []
        if n in ('script', 'style', 'svg', 'nav', 'button', 'noscript', 'header'):
            continue
        if 'tweet-embed' in classes:
            link = None
            for a in c.find_all('a', href=True):
                if '/status/' in a['href']:
                    link = a['href']
            if link:
                out.append('Embedded X post: <%s>' % link)
            continue
        if 'part-note' in classes:
            t = _tidy(_inline(c, site))
            if t:
                out.append('*%s*' % t)
            continue
        if n == 'p':
            t = _tidy(_inline(c, site))
            if t:
                out.append('\n'.join(_line_start_escape(l) if '  ' not in l[-2:] else l for l in t.split('\n')))
        elif n in ('h2', 'h3', 'h4'):
            t = _tidy(_inline(c, site))
            if t:
                out.append('%s %s' % ('#' * (int(n[1]) + 0), t))
        elif n in ('ul', 'ol'):
            items = []
            en = 'en-list' in classes
            for i, li in enumerate(c.find_all('li', recursive=False), 1):
                t = _tidy(_inline(li, site))
                if en:
                    t = re.sub(r'^[\u2013\u2014-]\s*', '', t)
                if t:
                    items.append(('%d. ' % i if n == 'ol' else '- ') + t.replace('\n', '\n  '))
            if items:
                out.append('\n'.join(items))
        elif n == 'blockquote':
            sub = []
            _blocks(c, site, sub)
            t = '\n\n'.join(sub)
            if t:
                out.append('\n'.join('> ' + l if l else '>' for l in t.split('\n')))
        elif n == 'pre':
            out.append('```\n%s\n```' % c.get_text().strip('\n'))
        elif n == 'figure':
            img = c.find('img')
            vid = c.find('video')
            cap = c.find('figcaption')
            if img is not None and img.get('src'):
                out.append('![%s](%s)' % (_esc(img.get('alt') or ''), _abs(img['src'], site)))
            elif vid is not None and (vid.get('src') or vid.find('source')):
                src = vid.get('src') or vid.find('source').get('src')
                out.append('[Video](%s)' % _abs(src, site))
            if cap is not None:
                t = _tidy(_inline(cap, site))
                if t:
                    out.append('*%s*' % t)
        elif n == 'img':
            if c.get('src'):
                out.append('![%s](%s)' % (_esc(c.get('alt') or ''), _abs(c['src'], site)))
        elif n == 'picture':
            img = c.find('img')
            if img is not None and img.get('src'):
                out.append('![%s](%s)' % (_esc(img.get('alt') or ''), _abs(img['src'], site)))
        elif n == 'video':
            src = c.get('src') or (c.find('source').get('src') if c.find('source') else None)
            if src:
                out.append('[Video](%s)' % _abs(src, site))
        elif n in ('a', 'span', 'em', 'strong', 'i', 'b', 'code'):
            t = _tidy(_inline(BeautifulSoup('<x></x>', 'html.parser'), site))
            wrapper = BeautifulSoup('<x></x>', 'html.parser').x
            wrapper.append(BeautifulSoup(str(c), 'html.parser'))
            t = _tidy(_inline(wrapper, site))
            if t:
                out.append(t)
        elif n == 'aside':
            continue
        else:
            _blocks(c, site, out)


def html_to_md(fragment, site):
    soup = BeautifulSoup(fragment, 'html.parser')
    out = []
    _blocks(soup, site, out)
    return '\n\n'.join(b for b in out if b.strip())


# ---------------------------------------------------------------------------
# /contact/ and /privacy/

CONTACT_TITLE = 'Contact'
CONTACT_DESC = ('How to reach Daniel Burger about the meditations on synthetic consciousness and hybrid '
                'mind uploading: one public email address, plus X, Substack and GitHub.')
CONTACT_HTML = '''<p class="intro">I am Daniel Burger. This site, <a href="/">Meditations on Synthetic Consciousness and Hybrid Mind Uploading</a>, is my daily writing for Inkhaven, 11 November to 10 December 2026. It is a personal writing project, not a company or an organisation.</p>
<h2>Email</h2>
<p><a href="mailto:public@danielburger.online">public@danielburger.online</a> is the public address for this site. Use it for feedback on a meditation, corrections, questions about a term in the <a href="/glossary/">glossary</a>, or a question about how to cite the series. Please include the address of the page you mean. It is a public address, so think twice before sending anything private.</p>
<h2>Elsewhere</h2>
<ul>
<li>X: <a href="https://x.com/danburonline">@danburonline</a>.</li>
<li>Substack: <a href="https://substack.com/@danburonline">substack.com/@danburonline</a>.</li>
<li>GitHub: <a href="https://github.com/danburonline/inkhaven-2026">danburonline/inkhaven-2026</a>, the source files of this site.</li>
<li>Personal site: <a href="https://danielburger.online/">danielburger.online</a>.</li>
</ul>
<h2>Feedback is welcome</h2>
<p>The meditations are working notes, not papers: messy, unfinished, sometimes wrong, and some will change as my thinking does. If a step does not hold for you, tell me which one and why. That is the point of reading along.</p>
<h2>What this site is not</h2>
<p>The Synconetics programme described in the meditations is not the same thing as the Synconetics Organisation (<a href="https://synconetics.org">synconetics.org</a>), and the programme does not belong to the Organisation. This site is the author's own writing.</p>'''

PRIVACY_TITLE = 'Privacy'
PRIVACY_DESC = ('What consciousness.ink does and does not do with visitor data: no accounts, no analytics scripts, '
                'no cookies of its own, a few settings kept in your browser, and X embeds on some pages.')
PRIVACY_HTML = '''<p class="intro">This page describes what the site does, as built. It is a personal website by Daniel Burger, not a company. Last updated: <time datetime="%(iso)s">%(updated)s</time>.</p>
<h2>The short version</h2>
<p>The site has no accounts, comments, forms, newsletters, advertising or analytics scripts, and it sets no cookies of its own. It does not load web fonts from anywhere else: text uses the fonts already on your device. The pages are static files that Vercel delivers to you as they are.</p>
<h2>What stays in your browser</h2>
<p>A few settings are saved in your browser's local storage on your own device. They are never sent to the server by the site.</p>
<ul>
<li>Your light, dark or automatic theme choice (key "theme").</li>
<li>Whether the home page shows the list or the grid (key "home-view").</li>
<li>Your reading position in each meditation, so you can pick up where you stopped (keys that start with "pos:").</li>
</ul>
<p>Clearing the site data in your browser removes all of them.</p>
<h2>Offline copy</h2>
<p>The site installs a service worker (sw.js). It keeps copies of pages you have opened, the home page, the glossary and the site's own scripts and images in your browser's cache, so they can be read without a connection. These copies live on your device. You can remove them by clearing site data or unregistering the service worker in your browser settings.</p>
<h2>Hosting and server logs</h2>
<p>The site is hosted on Vercel. When you load a page, your browser connects to Vercel, which receives your IP address and the usual request details (the address requested, browser type, time). Vercel's own privacy policy applies to that processing. The site does not add any tracking of its own on top.</p>
<h2>X embeds</h2>
<p>Some meditations embed a post from X. For those pages, the X script (platform.twitter.com) is only requested when an embed is about to scroll into view. When it loads, X receives your IP address and may set cookies or other identifiers under X's own policy. The embeds are marked with X's "do not track" setting (data-dnt). If you do not want this, you can read the same pages with the embed blocked; the link to the post stays visible.</p>
<h2>Links to other sites</h2>
<p>Pages link to other sites, including X, Substack, GitHub and the sources the meditations cite. Those sites have their own privacy practices, which apply once you follow a link. The hover previews of reference links come from a file stored with the site, so hovering a link does not contact the other site.</p>
<h2>Search engines</h2>
<p>After new pages are published, I run a script that tells search engines which support the IndexNow protocol (it is sent to api.indexnow.org, Bing and Yandex) the addresses of the site's public pages. That message contains page addresses and the site's public IndexNow key, and no visitor data.</p>
<h2>If you email me</h2>
<p>If you write to <a href="mailto:public@danielburger.online">public@danielburger.online</a>, I receive your email address and your message. Writing is optional, and the site works the same without it. See the <a href="/contact/">contact page</a> for other ways to reach me.</p>
<h2>Changes</h2>
<p>If the site starts to do anything new with visitor data, this page will be updated first and the date above will change.</p>''' % {'iso': PRIVACY_UPDATED_ISO, 'updated': PRIVACY_UPDATED}
