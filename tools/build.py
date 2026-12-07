#!/usr/bin/env python3
"""Rebuild the home page list, thumbnails, share images, SEO tags, sitemap and feed.
Run from the repo root after adding or editing a post: python3 tools/build.py"""
import html, json, os, re, io, hashlib, zipfile
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse
from xml.sax.saxutils import escape as xml_esc
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = 'consciousness.ink'
SITE_URL = 'https://%s' % SITE
SERIES = 'Meditations on Synthetic Consciousness'
SERIES_SUB = 'and Hybrid Mind Uploading'
SITE_TITLE = SERIES + ' ' + SERIES_SUB
AUTHOR = 'Daniel Burger'
AUTHOR_X = 'https://x.com/danburonline'
INKHAVEN_URL = 'https://inkhaven.blog'
INKHAVEN_LINK = ('<a class="inkhaven" href="%s" target="_blank" rel="noopener">Inkhaven</a>'
                 % INKHAVEN_URL)
PT = timezone(timedelta(hours=-8))
OG_W, OG_H = 1200, 630

def image_obj(url, width=None, height=None, name=None, description=None):
    """A complete schema.org ImageObject: url plus contentUrl, optional size and alt."""
    obj = {'@type': 'ImageObject', 'url': url, 'contentUrl': url}
    if width is not None:
        obj['width'] = int(width)
    if height is not None:
        obj['height'] = int(height)
    if name:
        obj['name'] = name
    if description:
        obj['description'] = description
    return obj

OG_SITE = '  <meta property="og:site_name" content="%s">\n' % SITE
def min_css(css):
    """Small, safe minifier: comments and whitespace only (selectors are left alone)."""
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    css = re.sub(r'\s+', ' ', css)
    css = re.sub(r'\s*([{};])\s*', r'\1', css)
    return css.replace(';}', '}').strip()

# styles.css is the source; it is inlined into every page so the first paint
# does not wait for a second request. Re-run the build after editing it.
CSS_INLINE = min_css(open(os.path.join(ROOT, 'styles.css'), encoding='utf-8').read())
THEME_HEAD = '''  <meta name="color-scheme" content="light dark">
  <script>(function(){var r=document.documentElement;window.__inkTheme=function(t){var x=t==='light'||t==='dark',m=document.querySelectorAll('meta[name="theme-color"]'),c=document.querySelector('meta[name="color-scheme"]');if(x){r.setAttribute('data-theme',t);r.style.colorScheme=t}else{r.removeAttribute('data-theme');r.style.removeProperty('color-scheme')}for(var i=0;i<m.length;i++){m[i].content=x?(t==='dark'?'#15130f':'#f6f1e8'):(i===0?'#f6f1e8':'#15130f');if(x)m[i].removeAttribute('media');else m[i].setAttribute('media','(prefers-color-scheme: '+(i===0?'light':'dark')+')')}if(c)c.content=x?t:'light dark'};var t='auto';try{t=localStorage.getItem('theme')||'auto'}catch(e){}window.__inkTheme(t)})()</script>
  <style>%s</style>''' % CSS_INLINE
# First visit and no-JS: gallery (grid), first-to-last sort. A saved
# home-view / home-sort or ?view= / ?sort= still wins.
VIEW_HEAD = (
    '  <script>(function(){document.documentElement.classList.add("js");'
    'try{var m=location.search.match(/[?&]view=(grid|list|tldr)(?:&|$)/),'
    'v=m?m[1]:(localStorage.getItem("home-view")||"grid");'
    'if(v!=="grid"&&v!=="list"&&v!=="tldr")v="grid";'
    'if(v==="list")document.documentElement.removeAttribute("data-home-view");'
    'else document.documentElement.setAttribute("data-home-view",v);'
    'var sm=location.search.match(/[?&]sort=(old|new|long|short)(?:&|$)/),'
    's=sm?sm[1]:(localStorage.getItem("home-sort")||"old");'
    'if(s!=="old"&&s!=="new"&&s!=="long"&&s!=="short")s="old";'
    'document.documentElement.setAttribute("data-home-sort",s)}'
    'catch(e){}})()</script>'
)
FEED_LINK = '  <link rel="alternate" type="application/rss+xml" title="%s" href="%s/feed.xml">' % (
    html.escape(SITE_TITLE), SITE_URL)
# Crimson Pro is close to the site's Iowan/Palatino stack and supports weight axes.
CRIMSON = '/usr/share/fonts/truetype/sand-box/google/Crimson Pro/CrimsonPro-VariableFont_wght.ttf'
SERIF_FALLBACK = '/usr/share/fonts/truetype/sand-box/custom/Source Serif Pro/SourceSerifPro-Regular.ttf'
FONT_PATH = CRIMSON if os.path.exists(CRIMSON) else SERIF_FALLBACK

def is_post_path(path):
    return bool(re.search(r'[/\\]\d+-[^/\\]+[/\\]index\.html$', path))

def ensure_chrome(path):
    """Add og:site_name, and strip the old wordmark, so older templates
    stay consistent after a build. Post pages get their chrome from
    rewrite_post_chrome instead (no masthead, no series-in-h1)."""
    s = open(path, encoding='utf-8').read()
    changed = False
    if 'property="og:site_name"' not in s and "property='og:site_name'" not in s:
        if re.search(r'<meta property="og:url"[^>]*>\n', s):
            s = re.sub(r'(<meta property="og:url"[^>]*>\n)', r'\1' + OG_SITE, s, count=1)
        else:
            s = s.replace('</head>', OG_SITE + '</head>', 1)
        changed = True
    if 'class="masthead"' in s:
        s = re.sub(r'\s*<p class="masthead">.*?</p>', '', s, count=1, flags=re.S)
        changed = True
    if changed:
        open(path, 'w', encoding='utf-8').write(s)

SOCIAL_ICON_RE = re.compile(
    r'<a\b(?=[^>]*\bclass="[^"]*\bicon\b[^"]*")[^>]*href="https://(?:www\.)?(?:x\.com|twitter\.com|github\.com|substack\.com)[^"]*"[^>]*>',
    re.I)

def ensure_social_newtab(path):
    """Give X / GitHub / Substack icon links target=_blank rel=noopener.
    Glossary and other same-origin links stay in this tab."""
    s = open(path, encoding='utf-8').read()
    def add_blank(m):
        tag = m.group(0)
        if re.search(r'\btarget=', tag):
            if 'noopener' not in tag and 'rel=' not in tag:
                tag = re.sub(r'\btarget="[^"]*"', 'target="_blank" rel="noopener"', tag, count=1)
            return tag
        if tag.endswith('/>'):
            return tag[:-2] + ' target="_blank" rel="noopener"/>'
        return tag[:-1] + ' target="_blank" rel="noopener">'
    s2, n = SOCIAL_ICON_RE.subn(add_blank, s)
    if n:
        open(path, 'w', encoding='utf-8').write(s2)


X_STATUS_RE = re.compile(
    r'^https?://(?:www\.)?(?:x|twitter)\.com/(?:[^/]+/status|i/web/status|i/status)/(\d+)',
    re.I)
MONTHS_EN = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
             'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')

def x_snowflake_label(status_id):
    """Short [Mon YYYY] label from an X snowflake id, in UTC."""
    ts_ms = (int(status_id) >> 22) + 1288834974657
    dt = datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc)
    return '[%s %d]' % (MONTHS_EN[dt.month - 1], dt.year)

def citation_label(href):
    """Short citation text for a bare URL: [Mon YYYY] for X, [hostname] otherwise."""
    if not href:
        return None
    m = X_STATUS_RE.match(href.strip())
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

BARE_REF_RE = re.compile(
    r'<a\b([^>]*\bhref="(https?://[^"]+)"[^>]*)>(https?://[^<]+)</a>',
    re.I)

def shorten_bare_refs(path):
    """Replace a body link whose visible text is the URL itself with a short
    [label], class="ref" (no prose). Preview tooltips stay keyed on the href.
    Idempotent. Leaves author / essence / x-callout / tweet-embed links alone."""
    s = open(path, encoding='utf-8').read()
    m_art = re.search(r'<article\b.*?</article>', s, flags=re.S)
    if not m_art:
        return

    def skip_span(art, pos):
        for cls in ('essence', 'tweet-embed'):
            for m in re.finditer(r'<[^>]*class="[^"]*\b%s\b[^"]*"[^>]*>' % cls, art):
                start = m.start()
                open_tag = m.group(0)
                name = re.match(r'<(\w+)', open_tag).group(1)
                close = art.find('</%s>' % name, m.end())
                if close != -1 and start <= pos < close + len('</%s>' % name):
                    return True
        for m in re.finditer(r'<a\b[^>]*class="[^"]*\bx-callout\b[^"]*"[^>]*>', art):
            close = art.find('</a>', m.end())
            if close != -1 and m.start() <= pos < close + 4:
                return True
        return False

    def in_article(m0):
        art = m0.group(0)

        def repl(m):
            attrs, href, text = m.group(1), m.group(2), m.group(3)
            if skip_span(art, m.start()):
                return m.group(0)
            if _norm_href(text) != _norm_href(href):
                return m.group(0)
            label = citation_label(href)
            if not label or text == label:
                return m.group(0)
            if re.search(r'\bclass="', attrs):
                attrs = re.sub(r'\bclass="[^"]*"', 'class="ref"', attrs, count=1)
            else:
                attrs = ' class="ref"' + attrs
            attrs = re.sub(r'\s*\btitle="[^"]*"', '', attrs)
            return '<a%s>%s</a>' % (attrs, label)
        return BARE_REF_RE.sub(repl, art)

    s2 = s[:m_art.start()] + in_article(m_art) + s[m_art.end():]
    if s2 != s:
        open(path, 'w', encoding='utf-8').write(s2)

def apply_embed_height(path, slug):
    """Copy a per-post measured tweet-card height series (meta embed_h) onto
    the .tweet-embed so theme.js can reserve the right space while it loads."""
    h = META.get(slug, {}).get('embed_h')
    if not h:
        return
    s = open(path, encoding='utf-8').read()
    orig = s

    def repl(m):
        tag = m.group(0)
        if re.search(r'\bdata-h="', tag):
            return re.sub(r'\bdata-h="[^"]*"', 'data-h="%s"' % h, tag, count=1)
        return tag[:-1] + ' data-h="%s">' % h

    s2, n = re.subn(r'<div class="tweet-embed"[^>]*>', repl, s, count=1)
    if n and s2 != orig:
        open(path, 'w', encoding='utf-8').write(s2)

NUM_WRAP_RE = re.compile(r'(<span class="num-wrap">.*?</span>)', re.S)
DEFAULT_NUM_WRAP = (
    '<span class="num-wrap"><button class="num-menu" type="button" '
    'aria-haspopup="dialog" aria-expanded="false" title="All meditations">'
    '%s/30<svg aria-hidden="true" viewBox="0 0 12 12" width="11" height="11">'
    '<path d="M2.5 4.5 6 8l3.5-3.5" fill="none" stroke="currentColor" '
    'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>'
    '</svg></button></span>'
)

def words_label(n):
    return '{:,} words'.format(n)

def slim_nav_html(end_inner=''):
    """Slim sticky site nav: back chevron + series title, optional right slot
    (4/30 menu on posts; empty on glossary/404/offline so theme.js can add
    the icon-only toggle)."""
    end = ('\n        %s\n      ' % end_inner) if end_inner else ''
    return (
        '    <nav class="post-nav" aria-label="Site">\n'
        '      <a class="post-nav-brand" href="/" title="%s" aria-label="%s">'
        '<svg class="brand-back" aria-hidden="true" viewBox="0 0 12 12" width="11" height="11">'
        '<path d="M7.5 2.5 4 6l3.5 3.5" fill="none" stroke="currentColor" '
        'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>'
        '<span class="brand-full">%s</span>'
        '<span class="brand-short">Meditations</span></a>\n'
        '      <div class="post-nav-end">%s</div>\n'
        '    </nav>\n' % (html.escape(SERIES),
                           html.escape('Back to home: ' + SERIES),
                           html.escape(SERIES), end)
    )

def title_with_slot(short):
    head, _, last = short.rpartition(' ')
    end = '<span class="h1-end">%s <span class="tcopy"></span></span>' % html.escape(last)
    return (html.escape(head) + ' ' + end) if head else end


def rewrite_post_chrome(path, num, short, iso, date_text, words, part=None):
    """Idempotent: turn a post's top chrome into the slim nav + title + byline."""
    s = open(path, encoding='utf-8').read()
    m = NUM_WRAP_RE.search(s)
    # keep the existing menu button, but always with this post's number (a new
    # post usually starts as a copy of the previous one)
    num_wrap = re.sub(r'>\d+/30<', '>%s/30<' % num, m.group(1), count=1) if m else (DEFAULT_NUM_WRAP % num)
    s = re.sub(r'\s*<p class="masthead">.*?</p>', '', s, count=1, flags=re.S)
    s = re.sub(r'\s*<p class="back">.*?</p>', '', s, count=1, flags=re.S)
    s = re.sub(r'\s*<nav\b(?=[^>]*\bclass="post-nav")[^>]*>.*?</nav>', '', s, flags=re.S)
    s = re.sub(r'\s*<header class="post-header">.*?</header>', '', s, count=1, flags=re.S)
    s = re.sub(
        r'\s*<h1>(?:<span class="num-wrap">.*?</span>\s*)?'
        r'(?:<span class="series">.*?</span>:\s*)?.*?</h1>\s*'
        r'<time class="post-date"[^>]*>.*?</time>',
        '', s, count=1, flags=re.S)
    nav = slim_nav_html(num_wrap)
    header = (
        '      <header class="post-header">\n'
        # empty .tcopy slot: titlecopy.js fills it; reserving its width here
        # keeps the title from rewrapping when the script runs. The last word
        # and the slot share a nowrap span, so the control never wraps onto a
        # line of its own: if it doesn't fit, the last word moves down with it.
        '%s'
        '        <h1>%s</h1>\n'
        '        <p class="post-byline"><a class="author-link post-author" href="%s" target="_blank" rel="author me noopener">%s</a>'
        '<span class="post-meta-sep" aria-hidden="true">·</span>'
        '<time class="post-date" datetime="%s">%s</time>'
        '<span class="post-meta-sep" aria-hidden="true">·</span>'
        '<span class="post-words">%s</span></p>\n'
        '      </header>\n' % (('        <p class="post-part">%s</p>\n' % html.escape(part)) if part else '', title_with_slot(short), AUTHOR_X, html.escape(AUTHOR), iso, html.escape(date_text), words_label(words))
    )
    s2, n = re.subn(r'(<div class="wrap">\n)', r'\1' + nav, s, count=1)
    if n != 1:
        raise SystemExit('could not insert post-nav in %s' % path)
    s = s2
    s2, n = re.subn(r'(<article>\s*)', r'\1' + header, s, count=1)
    if n != 1:
        raise SystemExit('could not insert post-header in %s' % path)
    open(path, 'w', encoding='utf-8').write(s2)

ABBREV = re.compile(r'\b(i\.e|e\.g|vs|Mr|Mrs|Ms|Dr|Prof)\.', re.I)

def excerpt(text, limit=170):
    """Faithful ~150-170 character summary from the opening, no invented claims."""
    text = re.sub(r'\[[^\]]*\]', '', text)
    text = re.sub(r'\([^)]{40,}\)', '', text)
    text = text.replace('*', '')
    text = re.sub(r'\s+', ' ', text).replace(' ,', ',').replace(' .', '.').strip()
    marks = []
    def hold(m):
        marks.append(m.group(0))
        return '‹%d›' % (len(marks) - 1)
    def restore(s):
        return re.sub(r'‹(\d+)›', lambda m: marks[int(m.group(1))], s)
    tmp = ABBREV.sub(hold, text)
    if len(text) <= limit:
        return text
    acc, chosen = '', ''
    for part in re.findall(r'.+?(?:[.?!](?=\s|$)|$)', tmp):
        cand = (acc + part).strip()
        out = restore(cand)
        if len(out) <= limit and part.strip():
            chosen, acc = out, cand + ' '
        else:
            break
    if chosen and len(chosen) >= 70:
        rest = text[len(chosen):].lstrip()
        if rest:
            m = re.match(r'(.+?)(, (?:and|or)\b)', rest)
            if m:
                extra = m.group(1).strip()
                cand = (chosen + ' ' + extra).strip()
                if not cand.endswith(('.', '?', '!')):
                    cand += '.'
                if len(cand) <= limit:
                    chosen = cand
        return close_excerpt(chosen, text, limit)
    window = tmp[:limit + 1]
    for punct in '.!?)':
        i = window.rfind(punct)
        if i >= 110:
            return close_excerpt(restore(window[:i + 1]).strip(), text, limit)
    i = window.rfind(' ')
    return close_excerpt(restore(window[:i]).rstrip(' ,;:'), text, limit, ellipsis=True)

def close_excerpt(chosen, text, limit, ellipsis=False):
    chosen = re.sub(r' +', ' ', chosen).strip()
    # If we stopped just before a closing parenthesis or period in the source,
    # keep it so the summary does not hang open.
    if chosen in text:
        rest = text[text.find(chosen) + len(chosen):]
        take = ''
        for ch in rest:
            if ch in ').' and len(chosen) + len(take) + 1 <= limit + 2:
                take += ch
            else:
                break
        chosen = (chosen + take).strip()
    chosen = re.sub(r' +', ' ', chosen).strip()
    if ellipsis and not chosen.endswith(('.', '?', '!', '…', ')')):
        chosen += '…'
    return chosen

def first_para(art):
    body = BeautifulSoup(str(art), 'html.parser').find('article')
    for sel in ['h1', 'time', '.post-nav', '.post-header', '.post-byline', '.essence', '.x-callout', '.tweet-embed', 'script', 'figcaption', '.num-menu-pop', '.part-note']:
        for el in body.select(sel):
            el.decompose()
    for p in body.find_all('p'):
        t = p.get_text(' ', strip=True)
        if t:
            return t
    return body.get_text(' ', strip=True)

# Dark typographic share cards, 1200x630, drawn at 2x then downsampled.
# Palette matches the site's dark theme. No pills, boxes, bars or gradients.
OG_BG, OG_TEXT, OG_MUTED = '#15130f', '#e8e1d5', '#a69d90'
OG_SCALE = 2
OG_BYLINE = AUTHOR + ' · Inkhaven 2026'

def wrap_text(draw, text, font, max_width):
    words = text.split()
    lines, cur = [], ''
    for w in words:
        trial = w if not cur else cur + ' ' + w
        if draw.textlength(trial, font=font) <= max_width:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines

def wrap_balanced(draw, text, font, max_width):
    """Greedy wrap, then rebalance so the last line is not a single leftover word."""
    words = text.split()
    n = len(words)
    if n <= 1:
        return words or ['']
    widths = [draw.textlength(w, font=font) for w in words]
    space = draw.textlength(' ', font=font)
    def lw(i, j):
        return sum(widths[i:j]) + space * max(0, j - i - 1)
    if lw(0, n) <= max_width:
        return [' '.join(words)]
    best = None
    for mid in range(1, n):
        w1, w2 = lw(0, mid), lw(mid, n)
        if w1 <= max_width and w2 <= max_width:
            cost = abs(w1 - w2) + (max_width if n - mid == 1 else 0)
            if best is None or cost < best[0]:
                best = (cost, [' '.join(words[:mid]), ' '.join(words[mid:])])
    if best:
        return best[1]
    best = None
    for a in range(1, n - 1):
        for b in range(a + 1, n):
            ws = [lw(0, a), lw(a, b), lw(b, n)]
            if all(w <= max_width for w in ws):
                cost = max(ws) - min(ws) + (max_width * 0.5 if n - b == 1 else 0)
                if best is None or cost < best[0]:
                    best = (cost, [' '.join(words[:a]), ' '.join(words[a:b]), ' '.join(words[b:])])
    if best:
        return best[1]
    return wrap_text(draw, text, font, max_width)

def og_font(size, weight=400):
    f = ImageFont.truetype(FONT_PATH, size * OG_SCALE)
    if hasattr(f, 'set_variation_by_axes'):
        try:
            f.set_variation_by_axes([weight])
        except Exception:
            pass
    return f

def og_fh(f):
    a, d = f.getmetrics()
    return a + d

def og_underline(dr, x, y, text, font, size):
    w = dr.textlength(text, font=font)
    thick = max(2 * OG_SCALE, round(0.055 * size * OG_SCALE))
    offset = round(0.18 * size * OG_SCALE)
    uy = y + font.getmetrics()[0] + offset
    dr.rectangle([x, uy, x + w, uy + thick], fill=OG_MUTED)

def fit_title(draw, text, max_width, min_size=44, max_size=80, max_lines=3):
    for size in range(max_size, min_size - 1, -1):
        f = og_font(size, 650)
        lines = wrap_balanced(draw, text, f, max_width)
        if len(lines) <= max_lines:
            return f, size, lines
    f = og_font(min_size, 650)
    return f, min_size, wrap_balanced(draw, text, f, max_width)

def _og_canvas():
    sw, sh = OG_W * OG_SCALE, OG_H * OG_SCALE
    im = Image.new('RGB', (sw, sh), OG_BG)
    return im, ImageDraw.Draw(im), sw, sh

def _og_down(im):
    return im.resize((OG_W, OG_H), Image.LANCZOS)

def compose_home_og():
    im, dr, sw, sh = _og_canvas()
    word, by = og_font(32, 400), og_font(26, 400)
    size, max_w = 56, (OG_W - 160) * OG_SCALE
    while size >= 36 and dr.textlength(SERIES, font=og_font(size, 650)) > max_w:
        size -= 1
    title = og_font(size, 650)
    gap1, gap_t, gap2 = 48 * OG_SCALE, 12 * OG_SCALE, 44 * OG_SCALE
    block = og_fh(word) + gap1 + og_fh(title) + gap_t + og_fh(title) + gap2 + og_fh(by)
    y = (sh - block) // 2
    def cx(text, font):
        return (sw - dr.textlength(text, font=font)) // 2
    dr.text((cx(SITE, word), y), SITE, font=word, fill=OG_MUTED)
    y += og_fh(word) + gap1
    x = cx(SERIES, title)
    dr.text((x, y), SERIES, font=title, fill=OG_TEXT)
    og_underline(dr, x, y, SERIES, title, size)
    y += og_fh(title) + gap_t
    dr.text((cx(SERIES_SUB, title), y), SERIES_SUB, font=title, fill=OG_TEXT)
    y += og_fh(title) + gap2
    dr.text((cx(OG_BYLINE, by), y), OG_BYLINE, font=by, fill=OG_MUTED)
    return _og_down(im)

def compose_post_og(num, short, date):
    im, dr, sw, sh = _og_canvas()
    mx = 96 * OG_SCALE
    word, kicker = og_font(30, 400), og_font(32, 400)
    series_f, date_f = og_font(28, 400), og_font(26, 400)
    tf, size, lines = fit_title(dr, short, sw - 2 * mx)
    lead = int(round(size * 1.12 * OG_SCALE))
    title_h = lead * (len(lines) - 1) + og_fh(tf) if lines else 0
    gap_k, gap_s, gap_d = 10 * OG_SCALE, 28 * OG_SCALE, 32 * OG_SCALE
    block = (og_fh(word) + 52 * OG_SCALE + og_fh(kicker) + gap_k + title_h
             + gap_s + og_fh(series_f) + gap_d + og_fh(date_f))
    y = (sh - block) // 2
    dr.text((mx, y), SITE, font=word, fill=OG_MUTED)
    y += og_fh(word) + 52 * OG_SCALE
    dr.text((mx, y), '%s/30' % num, font=kicker, fill=OG_MUTED)
    y += og_fh(kicker) + gap_k
    for i, line in enumerate(lines):
        dr.text((mx, y), line, font=tf, fill=OG_TEXT)
        y += lead if i < len(lines) - 1 else og_fh(tf)
    y += gap_s
    dr.text((mx, y), SERIES, font=series_f, fill=OG_MUTED)
    y += og_fh(series_f) + gap_d
    dr.text((mx, y), date, font=date_f, fill=OG_MUTED)
    return _og_down(im)

def compose_glossary_og():
    im, dr, sw, sh = _og_canvas()
    word, hero = og_font(32, 400), og_font(72, 650)
    size, max_w = 36, (OG_W - 160) * OG_SCALE
    while size >= 28 and dr.textlength(SERIES, font=og_font(size, 650)) > max_w:
        size -= 1
    title, by = og_font(size, 650), og_font(26, 400)
    gap0, gap1, gap_t, gap2 = 40 * OG_SCALE, 36 * OG_SCALE, 10 * OG_SCALE, 44 * OG_SCALE
    block = (og_fh(word) + gap0 + og_fh(hero) + gap1 + og_fh(title)
             + gap_t + og_fh(title) + gap2 + og_fh(by))
    y = (sh - block) // 2
    def cx(text, font):
        return (sw - dr.textlength(text, font=font)) // 2
    dr.text((cx(SITE, word), y), SITE, font=word, fill=OG_MUTED)
    y += og_fh(word) + gap0
    dr.text((cx('Glossary', hero), y), 'Glossary', font=hero, fill=OG_TEXT)
    y += og_fh(hero) + gap1
    x = cx(SERIES, title)
    dr.text((x, y), SERIES, font=title, fill=OG_TEXT)
    og_underline(dr, x, y, SERIES, title, size)
    y += og_fh(title) + gap_t
    dr.text((cx(SERIES_SUB, title), y), SERIES_SUB, font=title, fill=OG_TEXT)
    y += og_fh(title) + gap2
    dr.text((cx(OG_BYLINE, by), y), OG_BYLINE, font=by, fill=OG_MUTED)
    return _og_down(im)

def write_thumb(im, dest, w, h, quality=82):
    """Center-crop a JPEG thumbnail to exactly w by h."""
    scale = max(w / im.width, h / im.height)
    thumb = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
    left, top = (thumb.width - w) // 2, (thumb.height - h) // 2
    thumb.crop((left, top, left + w, top + h)).save(dest, quality=quality, optimize=True)


def write_og(im, directory):
    """Save a content-hashed og-<hash>.jpg and remove stale share images."""
    os.makedirs(directory, exist_ok=True)
    buf = io.BytesIO()
    im.save(buf, 'JPEG', quality=92, optimize=True, progressive=True, subsampling=0)
    data = buf.getvalue()
    name = 'og-%s.jpg' % hashlib.sha1(data).hexdigest()[:10]
    path = os.path.join(directory, name)
    if not os.path.exists(path):
        open(path, 'wb').write(data)
    for f in os.listdir(directory):
        if f != name and (f == 'og.jpg' or re.match(r'^og-[0-9a-f]+\.jpg$', f)):
            os.remove(os.path.join(directory, f))
    return name

def set_head(path, lines):
    s = open(path, encoding='utf-8').read()
    head = '<head>\n' + '\n'.join(lines) + '\n</head>'
    s2, n = re.subn(r'<head>.*?</head>', head, s, count=1, flags=re.S)
    if n != 1:
        raise SystemExit('could not replace head in %s' % path)
    open(path, 'w', encoding='utf-8').write(s2)

def rfc822(iso):
    d = datetime.strptime(iso, '%Y-%m-%d').replace(tzinfo=PT)
    return d.strftime('%a, %d %b %Y %H:%M:%S %z')

def ld(obj):
    return '  <script type="application/ld+json">%s</script>' % json.dumps(obj, ensure_ascii=False, separators=(',', ':'))

# ---------------------------------------------------------------------------
# Identity, topics and discoverability
# ---------------------------------------------------------------------------
import hashlib, subprocess, sys
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from glossary import TERMS, MENTIONS

PERSON_ID = SITE_URL + '/#daniel-burger'
WEBSITE_ID = SITE_URL + '/#website'
BLOG_ID = SITE_URL + '/#blog'
GLOSSARY_URL = SITE_URL + '/glossary/'
TERMSET_ID = GLOSSARY_URL + '#terms'
# Verified profile URLs only (see README "Identity links"). No bio facts.
SAME_AS = [
    'https://danielburger.online/',
    'https://x.com/danburonline',
    'https://www.linkedin.com/in/danburonline/',
    'https://github.com/danburonline',
    'https://substack.com/@danburonline',
]
PERSON = {
    '@type': 'Person',
    '@id': PERSON_ID,
    'name': AUTHOR,
    'url': 'https://danielburger.online/',
    'sameAs': SAME_AS,
    'knowsAbout': [{'@id': GLOSSARY_URL + '#' + t['slug']} for t in TERMS],
}
REL_ME = '\n'.join('  <link rel="me" href="%s">' % u for u in SAME_AS)
def file_v(name):
    return hashlib.sha1(open(os.path.join(ROOT, name), 'rb').read()).hexdigest()[:10]

# Icon URLs carry a content hash so browsers, the service worker and Vercel's
# week-long image cache pick up a new file as soon as the mark is regenerated.
ICON_FILES = ('favicon.svg', 'favicon.ico', 'favicon-32.png', 'apple-touch-icon.png',
              'icon-192.png', 'icon-512.png', 'icon-maskable-512.png')
ICON_V = {n: file_v(n) for n in ICON_FILES}

def icon_src(name):
    return '/%s?v=%s' % (name, ICON_V[name])

ICONS = '''  <link rel="icon" href="%s" type="image/svg+xml">
  <link rel="icon" href="%s" type="image/png" sizes="32x32">
  <link rel="icon" href="%s" sizes="16x16 32x32 48x48">
  <link rel="apple-touch-icon" href="%s" sizes="180x180">
  <link rel="manifest" href="/manifest.webmanifest">
  <meta name="theme-color" content="#f6f1e8" media="(prefers-color-scheme: light)">
  <meta name="theme-color" content="#15130f" media="(prefers-color-scheme: dark)">''' % (
    icon_src('favicon.svg'), icon_src('favicon-32.png'),
    icon_src('favicon.ico'), icon_src('apple-touch-icon.png'))
SERIES_KEYWORDS = ['synthetic consciousness', 'hybrid mind uploading', 'mind uploading',
                   'gradual brain replacement']
HOME_TITLE = SITE_TITLE
TOPICS_RE = re.compile(r'\n?\s*<!-- topics:start -->.*?<!-- topics:end -->', re.S)
META = json.load(open(os.path.join(ROOT, 'tools', 'meta.json'), encoding='utf-8'))
HOME_DESC = META.get('home', {}).get('description') or (
    'Daniel Burger\'s 30 meditations on synthetic consciousness and hybrid mind uploading, '
    'from gradual brain replacement to the process world-line.')
MOD_PATH = os.path.join(ROOT, 'tools', 'modified.json')
MODIFIED = json.load(open(MOD_PATH, encoding='utf-8')) if os.path.exists(MOD_PATH) else {}
TODAY = datetime.now(PT).strftime('%Y-%m-%d')

def term_ref(t, full=False):
    node = {'@type': 'DefinedTerm', '@id': GLOSSARY_URL + '#' + t['slug'], 'name': t['name'],
            'url': GLOSSARY_URL + '#' + t['slug'], 'inDefinedTermSet': {'@id': TERMSET_ID}}
    if t.get('also'):
        node['alternateName'] = t['also']
    if t.get('sameAs'):
        node['sameAs'] = t['sameAs']
    if full:
        node['description'] = t['text']
        node['termCode'] = t['slug']
    return node

def plain_name(t):
    return re.sub(r'\s*\([A-Z]+\)$', '', t['name'])

def topic_name(t):
    # topic lists are lower case, except where a term keeps a proper noun (proper=...)
    n = plain_name(t).lower()
    return n.replace(t['proper'].lower(), t['proper']) if t.get('proper') else n

def body_text(art):
    body = BeautifulSoup(str(art), 'html.parser').find('article')
    for sel in ['h1', 'time', '.post-nav', '.post-header', '.post-byline', '.essence', '.x-callout', '.tweet-embed', 'script', 'figcaption', '.num-menu-pop', '.part-note']:
        for el in body.select(sel):
            el.decompose()
    return re.sub(r'\s+', ' ', body.get_text(' ')).strip()

def article_hash(text):
    return hashlib.sha1(text.encode('utf-8')).hexdigest()

# same markup as the home page's Glossary pill
FOOTER_GLOSSARY = '<a href="/glossary/">' + '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19.5V5a2 2 0 0 1 2-2h14v15H6a2 2 0 0 0-2 2 1.5 1.5 0 0 0 1.5 1.5H20"/><path d="M8 7.5h8M8 11h6"/></svg>' + '<span>Glossary</span></a>'

# Contact and Privacy sit under the footer pills, as a quiet line of text
# links (not more pills). A middle dot separates them.
FOOTER_LEGAL = (
    '<p class="footer-legal">'
    '<a href="/contact/">Contact</a>'
    '<span class="sep" aria-hidden="true"> \u00b7 </span>'
    '<a href="/privacy/">Privacy</a>'
    '</p>'
)

def add_legal_footer(s):
    m = re.search(r'<footer class="site">.*?</footer>', s, flags=re.S)
    if not m:
        return s
    block = m.group(0)
    block = re.sub(r'<p class="footer-legal">.*?</p>', '', block, flags=re.S)
    block = re.sub(r'<a href="/(?:contact|privacy)/">[^<]*</a>', '', block)
    block = re.sub(r'(\s*)</footer>$', lambda k: FOOTER_LEGAL + k.group(1) + '</footer>', block)
    return s[:m.start()] + block + s[m.end():]

def ensure_extras(path, topics):
    """Glossary link in the footer and the Topics line after the article."""
    s = open(path, encoding='utf-8').read()
    s = TOPICS_RE.sub('', s)
    if topics:
        links = ', '.join('<a href="/glossary/#%s">%s</a>' % (t['slug'], html.escape(topic_name(t)))
                          for t in topics)
        block = ('\n    <!-- topics:start -->\n    <p class="topics">Topics: %s</p>\n    <!-- topics:end -->' % links)
        s = s.replace('</article>', '</article>' + block, 1)
    if '<main>' not in s:
        s = s.replace('<article>', '<main>\n    <article>', 1)
        end = '<!-- topics:end -->' if topics else '</article>'
        s = s.replace(end, end + '\n    </main>', 1)
    # a new post skeleton may omit footer.site; put it after the pager (or main)
    if '<footer class="site">' not in s:
        footer = (
            '    <footer class="site">\n'
            '      <a href="/">&larr; All posts</a>'
            '<a href="https://x.com/danburonline">@danburonline</a>\n'
            '    </footer>\n'
        )
        if '<!-- pager:end -->' in s:
            s = s.replace('<!-- pager:end -->', '<!-- pager:end -->\n' + footer, 1)
        else:
            s, n = re.subn(r'</main>\s*', '</main>\n' + footer, s, count=1)
            if not n:
                raise SystemExit('could not insert footer.site in %s' % path)
    # the footer's Glossary pill matches the home page one (book icon + label)
    s = re.sub(r'(<footer class="site">\s*<a href="/">[^<]*</a>)(?:<a href="/glossary/">.*?</a>)?', lambda m: m.group(1) + FOOTER_GLOSSARY, s, count=1, flags=re.S)
    s = add_legal_footer(s)
    open(path, 'w', encoding='utf-8').write(s)

READ_WPM = 230  # twitter:data1 reading time

def ensure_media(path, q):
    """Idempotent: the top image / video sits in a <figure> (no caption), and a
    video gets an accessible name from the post title."""
    s = open(path, encoding='utf-8').read()
    s = re.sub(r'<p>\s*(<picture data-r>.*?</picture>)\s*</p>', r'<figure class="post-media">\1</figure>', s, flags=re.S)
    s = re.sub(r'<p>\s*(<video\b[^>]*>\s*</video>)\s*</p>', r'<figure class="post-media">\1</figure>', s, flags=re.S)
    label = 'Video: %s/30 %s' % (q['n'], q['short'])
    def vid(m):
        tag = re.sub(r'\saria-label="[^"]*"', '', m.group(0))
        return tag[:-1] + ' aria-label="%s">' % html.escape(label)
    s = re.sub(r'<video\b[^>]*>', vid, s)
    open(path, 'w', encoding='utf-8').write(s)

PAGER_RE = re.compile(r'\n?\s*<!-- pager:start -->.*?<!-- pager:end -->', re.S)

def ensure_pager(path, prev_q, next_q):
    """Idempotent: quiet previous / next line between </main> and the footer."""
    s = PAGER_RE.sub('', open(path, encoding='utf-8').read())
    parts = []
    def link(q, kind, word):
        name = '%s/30 %s' % (q['n'], q['short'])
        arrow = '<span class="pager-arrow" aria-hidden="true">%s</span>' % ('&larr;' if kind == 'prev' else '&rarr;')
        text = ('<span class="pager-text"><span class="pager-n">%s/30</span> <span class="pager-t">%s</span></span>'
                % (q['n'], html.escape(q['short'])))
        inner = arrow + text if kind == 'prev' else text + arrow
        return ('<a class="pager-%s" rel="%s" href="/%s/" title="%s" aria-label="%s: %s">%s</a>'
                % (kind, kind, q['slug'], html.escape(name), word, html.escape(name), inner))
    if prev_q:
        parts.append(link(prev_q, 'prev', 'Previous'))
    if next_q:
        parts.append(link(next_q, 'next', 'Next'))
    if parts:
        block = ('\n    <!-- pager:start -->\n    <nav class="pager" aria-label="Previous and next meditations">%s</nav>\n    <!-- pager:end -->'
                 % ''.join(parts))
        s2, n = re.subn(r'(</main>)', lambda m: m.group(1) + block, s, count=1)
        if n != 1:
            raise SystemExit('could not insert pager in %s' % path)
        s = s2
    open(path, 'w', encoding='utf-8').write(s)

def common_head(title, desc, canonical):
    return [
        '  <meta charset="utf-8">',
        '  <meta name="viewport" content="width=device-width, initial-scale=1">',
        '  <title>%s</title>' % html.escape(title),
        '  <meta name="description" content="%s">' % html.escape(desc),
        '  <meta name="author" content="%s">' % AUTHOR,
        '  <meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1">',
        '  <link rel="canonical" href="%s">' % canonical,
        FEED_LINK,
        '  <link rel="alternate" type="text/plain" title="llms.txt" href="%s/llms.txt">' % SITE_URL,
        '  <link rel="alternate" type="text/markdown" title="Markdown version" href="%sindex.md">' % canonical,
        REL_ME,
        ICONS,
    ]

def absolutize(fragment):
    fragment = re.sub(r'(src|href|poster)="/(?!/)', r'\1="%s/' % SITE_URL, fragment)
    return fragment

# ---------------------------------------------------------------------------
# Responsive images: every local article image gets AVIF and WebP variants at
# several widths in <post>/img/ (file names carry a content hash, so they can be
# cached forever). The first image above the text is the LCP candidate: it is
# loaded eagerly with fetchpriority=high and preloaded from <head>.
IMG_WIDTHS = [480, 720, 960, 1280, 1920]
IMG_SIZES = '(min-width: 760px) 640px, calc(100vw - 40px)'
PIC_RE = re.compile(r'<picture data-r>(?:\s*<source[^>]*>)*\s*(<img[^>]*>)\s*</picture>', re.S)
GEN_ATTRS = ('srcset', 'sizes', 'loading', 'decoding', 'fetchpriority', 'data-full')

def strip_attrs(tag, names):
    for n in names:
        tag = re.sub(r'\s%s="[^"]*"' % re.escape(n), '', tag)
    return tag

def add_attrs(tag, attrs):
    extra = ''.join(' %s="%s"' % (k, v) for k, v in attrs)
    return re.sub(r'\s*/?>$', extra + '>', tag)

def responsive_images(path, slug):
    s = open(path, encoding='utf-8').read()
    s = PIC_RE.sub(r'\1', s)
    a0, a1 = s.find('<article'), s.find('</article>')
    if a0 < 0 or a1 < 0:
        return None
    art = s[a0:a1]
    outdir = os.path.join(ROOT, slug, 'img')
    keep, state = set(), {'preload': None, 'first': True}

    def one(m):
        tag = m.group(0)
        sm = re.search(r'\ssrc="([^"]+)"', tag)
        if not sm:
            return tag
        src = sm.group(1)
        if (not src.startswith('/%s/' % slug) or '/img/' in src
                or not src.lower().endswith(('.jpg', '.jpeg', '.png'))):
            return tag
        fpath = os.path.join(ROOT, src.lstrip('/'))
        raw = open(fpath, 'rb').read()
        hh = hashlib.sha1(raw + repr(IMG_WIDTHS).encode()).hexdigest()[:8]
        im = Image.open(fpath)
        im = im.convert('RGBA' if im.mode in ('RGBA', 'LA', 'P') else 'RGB')
        stem = os.path.splitext(os.path.basename(src))[0]
        widths = sorted({w for w in IMG_WIDTHS if w < im.width} | {min(im.width, IMG_WIDTHS[-1])})
        os.makedirs(outdir, exist_ok=True)
        sets = {'avif': [], 'webp': []}
        for w in widths:
            resized = None
            for fmt in ('avif', 'webp'):
                name = '%s-%s-%d.%s' % (stem, hh, w, fmt)
                keep.add(name)
                out = os.path.join(outdir, name)
                if not os.path.exists(out):
                    if resized is None:
                        resized = im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
                    if fmt == 'avif':
                        resized.save(out, 'AVIF', quality=60)
                    else:
                        resized.save(out, 'WEBP', quality=82, method=6)
                sets[fmt].append('/%s/img/%s %dw' % (slug, name, w))
        before = re.sub(r'<p>\s*$', '', art[:m.start()])
        hero = state['first'] and '<p>' not in before
        state['first'] = False
        img = strip_attrs(tag, GEN_ATTRS)
        if not re.search(r'\swidth="', img):
            img = add_attrs(img, [('width', im.width), ('height', im.height)])
        full = sets['webp'][-1].rsplit(' ', 1)[0]
        # data-fullw="N" on a figure with small print (a table, references) adds
        # one larger WebP, only for the lightbox, so the text stays legible when zoomed
        fw = re.search(r'\sdata-fullw="(\d+)"', tag)
        if fw and int(fw.group(1)) > widths[-1]:
            w = min(int(fw.group(1)), im.width)
            name = '%s-%s-%d.webp' % (stem, hh, w)
            keep.add(name)
            out = os.path.join(outdir, name)
            if not os.path.exists(out):
                big = im if w == im.width else im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
                big.save(out, 'WEBP', quality=82, method=6)
            full = '/%s/img/%s' % (slug, name)
        attrs = [('data-full', full)]
        attrs += [('fetchpriority', 'high')] if hero else [('loading', 'lazy'), ('decoding', 'async')]
        img = add_attrs(img, attrs)
        if hero:
            state['preload'] = ('  <link rel="preload" as="image" type="image/avif" imagesrcset="%s" imagesizes="%s" fetchpriority="high">'
                                % (', '.join(sets['avif']), IMG_SIZES))
        return ('<picture data-r><source type="image/avif" srcset="%s" sizes="%s">'
                '<source type="image/webp" srcset="%s" sizes="%s">%s</picture>'
                % (', '.join(sets['avif']), IMG_SIZES, ', '.join(sets['webp']), IMG_SIZES, img))

    art = re.sub(r'<img\b[^>]*>', one, art)
    s = s[:a0] + art + s[a1:]
    open(path, 'w', encoding='utf-8').write(s)
    if os.path.isdir(outdir):
        for f in os.listdir(outdir):
            if f not in keep:
                os.remove(os.path.join(outdir, f))
        if not os.listdir(outdir):
            os.rmdir(outdir)
    return state['preload']

# Section outline (tools/outline.json): the posts are continuous prose, so the
# build gives the paragraph where each section starts a stable id and renders a
# <nav class="toc" aria-label="Sections"> before the article. outline.js makes it
# a sticky sidebar on wide screens and a bottom sheet on narrow ones.
OUTLINE_PATH = os.path.join(ROOT, 'tools', 'outline.json')
OUTLINE = {k: v for k, v in json.load(open(OUTLINE_PATH, encoding='utf-8')).items() if not k.startswith('_')}
TOC_RE = re.compile(r'\s*<nav\b(?=[^>]*\bclass="toc")[^>]*>.*?</nav>', re.S)
SEC_ID_RE = re.compile(r'<p id="sec-[^"]*"')
P_RE = re.compile(r'<p(\s[^>]*)?>(.*?)</p>', re.S)

def sec_id(label):
    return 'sec-' + (re.sub(r'[^a-z0-9]+', '-', label.lower()).strip('-') or 'part')

def norm_text(fragment):
    t = html.unescape(re.sub(r'<[^>]+>', ' ', fragment))
    return re.sub(r'\s+', ' ', t).strip()

SEC_AT_RE = re.compile(r'<span class="sec-at" id="sec-[^"]*"></span>')

def text_positions(fragment):
    """(non-space text, html offset of each of its characters) for an HTML fragment."""
    chars, offs, i = [], [], 0
    while i < len(fragment):
        c = fragment[i]
        if c == '<':
            i = fragment.index('>', i) + 1
            continue
        if c == '&':
            m = re.match(r'&(#x[0-9a-fA-F]+|#[0-9]+|[a-zA-Z]+);', fragment[i:])
            if m:
                for ch in html.unescape(m.group(0)):
                    if not ch.isspace():
                        chars.append(ch); offs.append(i)
                i += len(m.group(0))
                continue
        if not c.isspace():
            chars.append(c); offs.append(i)
        i += 1
    return ''.join(chars), offs

# Essence card (tools/essence.json): a short summary under the chart that also
# carries the "Originally posted on X" line as its footer. Idempotent: an existing
# card is unwrapped back to the plain banner first, so removing a key reverts it.
ESSENCE_PATH = os.path.join(ROOT, 'tools', 'essence.json')
ESSENCE = {k: v for k, v in json.load(open(ESSENCE_PATH, encoding='utf-8')).items() if not k.startswith('_')} if os.path.exists(ESSENCE_PATH) else {}
ESSENCE_RE = re.compile(r'<aside class="essence"[^>]*>.*?(<a class="x-callout".*?</a>)</aside>', re.S)
# a card for a post that has no X post (yet): no "Originally posted on X" footer
SOLO_RE = re.compile(r'\s*<aside class="essence essence-solo"[^>]*>.*?</aside>', re.S)
XC_RE = re.compile(r'<a class="x-callout".*?</a>', re.S)
X_ICON = '<svg aria-hidden="true" viewBox="0 0 24 24" width="15" height="15"><path fill="currentColor" d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z"/></svg>'

def x_callout(status_id):
    return ('<a class="x-callout" href="https://x.com/danburonline/status/%s" target="_blank" rel="noopener">'
            '<span class="x-callout-icon">%s</span><span class="x-callout-text"><strong>Originally posted on X</strong>'
            '<span>Replies and discussion happen there.</span></span><span class="x-callout-cta">Open on X&nbsp;&rarr;</span></a>'
            % (status_id, X_ICON))

def top_anchor(s):
    """Where a TL;DR card / X line goes when the page has none yet: after the
    top image or video, else after the title header."""
    a0 = s.index('<article>')
    m = re.compile(r'<figure class="post-media">.*?</figure>|<p>\s*<(?:video\b[^>]*>\s*</video>|picture data-r>.*?</picture>)\s*</p>', re.S).search(s, a0)
    if m and m.start() < s.index('</article>', a0):
        return m.end()
    return s.index('</header>', a0) + len('</header>')


# Optional first-occurrence links in a TL;DR. Wording in essence.json stays plain;
# test_essence compares .text, so tags are fine as long as the words do not change.
ESSENCE_LINKS = {
    '17-synconetics-programme': [
        ('world-line fidelity', '/18-process-world-line/', 'int'),
        ('empirical primacy', '/19-abracadabra-is-not-a-brain-mechanism/', 'int'),
        ('near-term urgency', '/20-insane-maniacal-sense-of-urgency-to-solve-death/', 'int'),
    ],
    '20-insane-maniacal-sense-of-urgency-to-solve-death': [
        ('Near-term urgency', '/glossary/#near-term-urgency', 'ref prose'),
        ('fidelity wins', '/18-process-world-line/', 'int', 'fidelity'),
    ],
    '21-assisted-suicide-with-extra-steps': [
        ('Copy-based survival', '/glossary/#copy-based-survival', 'ref prose'),
    ],
    '22-it-would-say-that-wouldnt-it': [
        ('Computational functionalism', '/glossary/#computational-functionalism', 'ref prose'),
    ],
    '23-classical-mind-uploading-is-an-existential-risk-to-humanity': [
        ('Existential gambling', '/glossary/#existential-gambling', 'ref prose'),
    ],
    '24-what-comes-after-solving-death': [
        ('Phenometronics', '/glossary/#phenometronics', 'ref prose'),
    ],
    '25-operational-consciousness-mechanics': [
        ('Operational Consciousness Mechanics', '/glossary/#operational-consciousness-mechanics', 'ref prose'),
    ],
}

def link_essence(escaped, slug):
    """Wrap listed phrases in escaped essence text. First match only; no rewrite of words."""
    for item in ESSENCE_LINKS.get(slug, []):
        needle, href, cls = item[0], item[1], item[2]
        wrap = item[3] if len(item) > 3 else needle
        i = escaped.find(needle)
        if i < 0:
            print('WARNING: essence link %r not found in %s' % (needle, slug))
            continue
        w = escaped.find(wrap, i, i + len(needle))
        if w < 0:
            print('WARNING: essence link wrap %r not in %r for %s' % (wrap, needle, slug))
            continue
        a = '<a class="%s" href="%s">%s</a>' % (cls, href, wrap)
        escaped = escaped[:w] + a + escaped[w + len(wrap):]
    return escaped

def apply_essence(path, slug):
    s = open(path, encoding='utf-8').read()
    orig = s
    s = ESSENCE_RE.sub(lambda m: m.group(1), s)
    solo = SOLO_RE.search(s)
    if solo:
        s = s[:solo.start()] + s[solo.end():]
    # tools/meta.json "x": status id adds the X line to a post published before its X post
    xid = META.get(slug, {}).get('x')
    if xid and not XC_RE.search(s):
        pos = top_anchor(s)
        s = s[:pos] + '\n      ' + x_callout(xid) + s[pos:]
    text = ESSENCE.get(slug)
    if text:
        words = len(text.split())
        if words >= 50:
            raise SystemExit('essence for %s has %d words; keep it under 50' % (slug, words))
        m = XC_RE.search(s)
        body = ('<p class="essence-label" id="essence-label">TL;DR</p>'
                '<p class="essence-text">%s</p>' % link_essence(html.escape(text, quote=False), slug))
        if m:
            card = '<aside class="essence" id="sec-essence" aria-labelledby="essence-label">%s%s</aside>' % (body, m.group(0))
            s = s[:m.start()] + card + s[m.end():]
        else:
            if not META.get(slug, {}).get('x_pending'):
                print('WARNING: essence for %s: no x-callout to attach to' % slug)
            card = '<aside class="essence essence-solo" id="sec-essence" aria-labelledby="essence-label">%s</aside>' % body
            pos = top_anchor(s)
            s = s[:pos] + '\n      ' + card + s[pos:]
    if s != orig:
        open(path, 'w', encoding='utf-8').write(s)

# tools/meta.json "continued": a post published in parts. The end of the text
# fades out and a quiet note says the rest follows. Removing the key (once the
# rest of the text is in) drops both.
PART_NOTE_RE = re.compile(r'\s*<p class="part-note">.*?</p>', re.S)

def apply_part_note(path, slug):
    s = open(path, encoding='utf-8').read()
    orig = s
    s = PART_NOTE_RE.sub('', s)
    note = META.get(slug, {}).get('continued')
    if note:
        a1 = s.index('</article>')
        s = s[:a1].rstrip() + '\n<p class="part-note">%s</p>\n    ' % html.escape(note, quote=False) + s[a1:]
    if s != orig:
        open(path, 'w', encoding='utf-8').write(s)

def apply_outline(path, slug):
    """Idempotent: section anchors (an id on the paragraph, or an empty
    <span class="sec-at"> before a sentence inside it) plus the Sections nav."""
    s = open(path, encoding='utf-8').read()
    orig = s
    s = TOC_RE.sub('', s)
    s = SEC_ID_RE.sub('<p', s)
    s = SEC_AT_RE.sub('', s)
    entries = OUTLINE.get(slug)
    if not entries:
        print('WARNING: no outline for %s; add it to tools/outline.json' % slug)
    else:
        a0 = s.index('<article>')
        a1 = s.index('</article>', a0)
        art = s[a0:a1]
        items, used, ids = [], set(), set()
        paras = list(P_RE.finditer(art))
        for e in entries:
            want = re.sub(r'\s+', '', html.unescape(e['starts']))
            hit = next((m for m in paras if re.sub(r'\s+', '', norm_text(m.group(2))).startswith(want)), None)
            if not hit:
                print('WARNING: outline for %s: no paragraph starts with %r' % (slug, want))
                continue
            sid = e.get('id') or sec_id(e['label'])
            if not re.fullmatch(r'sec-[a-z0-9-]+', sid):
                raise SystemExit('invalid outline id for %s: %s' % (slug, sid))
            if sid in ids:
                raise SystemExit('duplicate outline id for %s: %s' % (slug, sid))
            ids.add(sid)
            if e.get('at'):
                txt, offs = text_positions(hit.group(2))
                at = re.sub(r'\s+', '', html.unescape(e['at']))
                k = txt.find(at)
                if k < 0:
                    print('WARNING: outline for %s: %r not found in the paragraph starting %r' % (slug, e['at'], e['starts']))
                    continue
                items.append((sid, e['label'], hit.start(2) + offs[k], 'span'))
            else:
                if hit.start() in used:
                    raise SystemExit('two outline entries start the same paragraph in %s' % slug)
                used.add(hit.start())
                items.append((sid, e['label'], hit.start(), 'p'))
        for sid, _, pos, kind in sorted(items, key=lambda x: -x[2]):
            if kind == 'p':
                art = art[:pos] + '<p id="%s"' % sid + art[pos + 2:]
            else:
                art = art[:pos] + '<span class="sec-at" id="%s"></span>' % sid + art[pos:]
        s = s[:a0] + art + s[a1:]
        # The TL;DR card stays on the page but is not a section in the outline.
        items.sort(key=lambda x: x[2])
        nav = ('    <nav class="toc" id="toc" aria-label="Sections">\n'
               '      <p class="toc-head" aria-hidden="true">Sections</p>\n      <ol>\n'
               + ''.join('        <li><a href="#%s">%s</a></li>\n' % (sid, html.escape(lab, quote=False)) for sid, lab, _, _ in items)
               + '      </ol>\n    </nav>\n')
        s2, n = re.subn(r'(<main>\n)', lambda m: m.group(1) + nav, s, count=1)
        if n != 1:
            raise SystemExit('could not insert outline in %s' % path)
        s = s2
    if s != orig:
        open(path, 'w', encoding='utf-8').write(s)

posts = []
for d in sorted(os.listdir(ROOT)):
    m = re.match(r'^(\d+)-', d)
    p = os.path.join(ROOT, d, 'index.html')
    if not m or not os.path.exists(p):
        continue
    preload = responsive_images(p, d)
    apply_essence(p, d)
    apply_part_note(p, d)
    apply_outline(p, d)
    shorten_bare_refs(p)
    apply_embed_height(p, d)
    soup = BeautifulSoup(open(p, encoding='utf-8').read(), 'html.parser')
    art = soup.find('article')
    h1 = art.find('h1')
    raw = re.sub(r'\s+', ' ', h1.get_text(' ', strip=True)).replace(' /', '/').replace(' :', ':').strip()
    t = art.find('time')
    num = int(m.group(1))
    # New chrome: h1 is only the post title. Old chrome: "N/30 Series: Title".
    if art.find(class_='post-header') or ':' not in raw:
        short = raw
    else:
        short = raw.split(':', 1)[1].strip()
    # Keep the historical full title so JSON-LD, llms.txt and search stay stable.
    title = '%s/30 %s: %s' % (num, SERIES, short)
    page_title = '%s/30 %s · Meditations on Synthetic Consciousness' % (num, short)
    meta = META.get(d, {})
    desc = meta.get('description') or excerpt(first_para(art))
    img_el = art.find('img')
    video = art.find('video')
    lead_img = art.select_one('figure.post-media img') or img_el
    # List thumbs come from an optional 3:2 thumb.jpg, else the lead
    # media (video poster, or the post-media image). A later inline
    # figure must not win, or a wide image gets center-cropped badly.
    if os.path.isfile(os.path.join(ROOT, d, 'thumb.jpg')):
        src_file = 'thumb.jpg'
        alt = 'Video poster for %s/30 %s' % (num, short) if video else (lead_img.get('alt') if lead_img else short) or short
    elif video and video.get('poster'):
        src_file = video['poster'].rsplit('/', 1)[-1]
        alt = 'Video poster for %s/30 %s' % (num, short)
    elif lead_img and lead_img.get('src'):
        src_file = lead_img['src'].rsplit('/', 1)[-1]
        alt = lead_img.get('alt') or short
    else:
        ogm = soup.find('meta', property='og:image')
        src_file = ogm['content'].rsplit('/', 1)[-1]
        alt = short
    src_path = os.path.join(ROOT, d, src_file)
    os.makedirs(os.path.join(ROOT, 'thumbs'), exist_ok=True)
    im = Image.open(src_path).convert('RGB')
    t360 = os.path.join(ROOT, 'thumbs', d + '.jpg')
    t720 = os.path.join(ROOT, 'thumbs', d + '-720.jpg')
    write_thumb(im, t360, 360, 240)
    write_thumb(im, t720, 720, 480)
    h360 = hashlib.sha1(open(t360, 'rb').read()).hexdigest()[:8]
    h720 = hashlib.sha1(open(t720, 'rb').read()).hexdigest()[:8]
    og_name = write_og(compose_post_og(num, short, t.get_text(strip=True)), os.path.join(ROOT, d))
    text = body_text(art)
    words = len(re.findall(r"[\w'’-]+", text))
    # dateModified: the day the article text last changed (tracked in tools/modified.json)
    h = article_hash(text)
    rec = MODIFIED.get(d)
    if not rec or rec.get('hash') != h:
        rec = {'hash': h, 'date': max(TODAY, t['datetime']) if rec else t['datetime']}
        MODIFIED[d] = rec
    modified = max(rec['date'], t['datetime'])
    topics = [x for x in TERMS if re.search(x['pattern'], text, re.I)]
    mentions = [x for x in MENTIONS if re.search(x['pattern'], text, re.I)]
    xc = art.find('a', class_='x-callout')
    url = '%s/%s/' % (SITE_URL, d)
    og_url = '%s/%s/%s' % (SITE_URL, d, og_name)
    og_alt = '%s/30 %s' % (num, short)
    video_src = None
    if video and video.get('src'):
        video_src = SITE_URL + video['src']
    # the post's own top image (or video poster) for BlogPosting.image
    hero_img = None
    if img_el and img_el.get('src'):
        hero_img = {'@type': 'ImageObject', 'url': SITE_URL + img_el['src'],
                    'contentUrl': SITE_URL + img_el['src'],
                    'name': '%s/30 %s' % (num, short), 'description': alt}
        if img_el.get('width') and img_el.get('height'):
            hero_img.update(width=int(img_el['width']), height=int(img_el['height']))
    elif video and video.get('poster'):
        poster_url = SITE_URL + video['poster']
        hero_img = image_obj(poster_url, name='Video poster for %s/30 %s' % (num, short), description=alt)
        poster_path = os.path.join(ROOT, video['poster'].lstrip('/'))
        if os.path.isfile(poster_path):
            with Image.open(poster_path) as im:
                hero_img.update(width=im.width, height=im.height)
    video_poster = SITE_URL + video['poster'] if video is not None and video.get('poster') else None
    # full article HTML for the feed and plain text for llms-full.txt
    clean = BeautifulSoup(str(art), 'html.parser').find('article')
    for sel in ['h1', 'time', '.post-nav', '.post-header', '.post-byline', '.essence', '.x-callout', 'script', '.num-menu-pop']:
        for el in clean.select(sel):
            el.decompose()
    for el in clean.select('p[id^="sec-"]'):
        del el['id']
    for el in clean.select('span.sec-at'):
        el.decompose()
    for pic in clean.select('picture'):
        im_el = pic.find('img')
        for k in GEN_ATTRS:
            im_el.attrs.pop(k, None)
        pic.replace_with(im_el)
    rewrite_post_chrome(p, num, short, t['datetime'], t.get_text(strip=True), words, META.get(d, {}).get('part'))
    posts.append(dict(preload=preload,
        n=num, slug=d, title=title, short=short, page_title=page_title,
        date=t.get_text(strip=True), iso=t['datetime'], modified=modified, words=words,
        thumb='/thumbs/%s.jpg?v=%s' % (d, h360), thumb_srcset='/thumbs/%s.jpg?v=%s 360w, /thumbs/%s-720.jpg?v=%s 720w' % (d, h360, d, h720), desc=desc, alt=alt, og_alt=og_alt, url=url, og=og_url,
        video=video_src, video_poster=video_poster, hero_img=hero_img, vw=video.get('width') if video else None,
        vh=video.get('height') if video else None, topics=topics, mentions=mentions,
        x=xc['href'] if xc else None, html=absolutize(clean.decode_contents().strip()),
        text=text, path=p))

posts.sort(key=lambda x: -x['n'])
BY_N = {q['n']: q for q in posts}
json.dump(MODIFIED, open(MOD_PATH, 'w', encoding='utf-8'), indent=1, sort_keys=True)
last_mod = max(q['modified'] for q in posts)

for q in posts:
    kw = [topic_name(x) for x in q['topics']] + [k for k in SERIES_KEYWORDS
                                                         if k.lower() not in [topic_name(x).lower() for x in q['topics']]]
    q['keywords'] = kw
    posting = {
        '@type': 'BlogPosting',
        '@id': q['url'] + '#post',
        'headline': q['title'][:110],
        'name': q['title'],
        'description': q['desc'],
        'url': q['url'],
        'datePublished': q['iso'],
        'dateModified': q['modified'],
        'wordCount': q['words'],
        'inLanguage': 'en-GB',
        'author': {'@id': PERSON_ID},
        'publisher': {'@id': PERSON_ID},
        'image': [image_obj(q['og'], OG_W, OG_H, q['og_alt'], q['og_alt'])] + ([q['hero_img']] if q.get('hero_img') else []),
        'mainEntityOfPage': {'@id': q['url']},
        'isPartOf': {'@id': BLOG_ID},
        'articleSection': SITE_TITLE,
        'position': q['n'],
        'keywords': ', '.join(kw),
        'about': [{'@id': GLOSSARY_URL + '#' + x['slug']} for x in q['topics']],
    }
    if q['mentions']:
        posting['mentions'] = [{'@type': 'Thing', 'name': x['name'], 'sameAs': x['sameAs']} for x in q['mentions']]
    if q['x']:
        posting['discussionUrl'] = q['x']
    if q['video']:
        vmeta = META.get(q['slug'], {})
        posting['video'] = {'@type': 'VideoObject', 'name': q['title'], 'description': vmeta.get('video_description') or q['desc'],
                            'contentUrl': q['video'],
                            'thumbnailUrl': [u for u in (q.get('video_poster'), q['og']) if u],
                            'uploadDate': q['iso'], 'inLanguage': 'en-GB',
                            'author': {'@id': PERSON['@id']}}
        if vmeta.get('video_duration'):
            posting['video']['duration'] = vmeta['video_duration']
        if q.get('vw') and q.get('vh'):
            posting['video'].update(width=int(q['vw']), height=int(q['vh']))
    crumbs = {
        '@type': 'BreadcrumbList', '@id': q['url'] + '#breadcrumb',
        'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': SITE, 'item': SITE_URL + '/'},
            {'@type': 'ListItem', 'position': 2, 'name': q['title'], 'item': q['url']},
        ],
    }
    graph = {'@context': 'https://schema.org', '@graph': [
        posting,
        {'@type': 'WebPage', '@id': q['url'], 'url': q['url'], 'name': q['page_title'],
         'description': q['desc'], 'datePublished': q['iso'], 'dateModified': q['modified'],
         'isPartOf': {'@id': WEBSITE_ID}, 'inLanguage': 'en-GB',
         'primaryImageOfPage': image_obj(q['og'], OG_W, OG_H, q['og_alt'], q['og_alt']),
         'breadcrumb': {'@id': q['url'] + '#breadcrumb'}},
        crumbs,
        {'@type': ['Blog', 'CreativeWorkSeries'], '@id': BLOG_ID, 'name': SITE_TITLE, 'url': SITE_URL + '/'},
        PERSON,
    ] + [term_ref(x) for x in q['topics']]}
    lines = common_head(q['page_title'], q['desc'], q['url'])
    prev_q, next_q = BY_N.get(q['n'] - 1), BY_N.get(q['n'] + 1)
    lines += (['  <link rel="prev" href="%s">' % prev_q['url']] if prev_q else []) + \
             (['  <link rel="next" href="%s">' % next_q['url']] if next_q else [])
    if q['preload']:
        lines.insert(3, q['preload'])
    lines += [
        '  <meta name="keywords" content="%s">' % html.escape(', '.join(kw)),
        '  <meta property="og:type" content="article">',
        '  <meta property="og:title" content="%s">' % html.escape(q['page_title']),
        '  <meta property="og:description" content="%s">' % html.escape(q['desc']),
        '  <meta property="og:url" content="%s">' % q['url'],
        '  <meta property="og:site_name" content="%s">' % SITE,
        '  <meta property="og:locale" content="en_GB">',
        '  <meta property="og:image" content="%s">' % q['og'],
        '  <meta property="og:image:width" content="%s">' % OG_W,
        '  <meta property="og:image:height" content="%s">' % OG_H,
        '  <meta property="og:image:type" content="image/jpeg">',
        '  <meta property="og:image:alt" content="%s">' % html.escape(q['og_alt']),
    ]
    if q['video']:
        lines += [
            '  <meta property="og:video" content="%s">' % q['video'],
            '  <meta property="og:video:type" content="video/mp4">',
            '  <meta property="og:video:width" content="%s">' % (q['vw'] or '1280'),
            '  <meta property="og:video:height" content="%s">' % (q['vh'] or '720'),
        ]
    lines += [
        '  <meta property="article:published_time" content="%s">' % q['iso'],
        '  <meta property="article:modified_time" content="%s">' % q['modified'],
        '  <meta property="article:author" content="%s">' % 'https://danielburger.online/',
        '  <meta property="article:section" content="%s">' % html.escape(SITE_TITLE),
    ] + ['  <meta property="article:tag" content="%s">' % html.escape(k) for k in kw] + [
        '  <meta name="twitter:card" content="summary_large_image">',
        '  <meta name="twitter:site" content="@danburonline">',
        '  <meta name="twitter:creator" content="@danburonline">',
        '  <meta name="twitter:title" content="%s">' % html.escape(q['page_title']),
        '  <meta name="twitter:description" content="%s">' % html.escape(q['desc']),
        '  <meta name="twitter:image" content="%s">' % q['og'],
        '  <meta name="twitter:image:alt" content="%s">' % html.escape(q['og_alt']),
        '  <meta name="twitter:label1" content="Reading time">',
        '  <meta name="twitter:data1" content="%d min read">' % max(1, round(q['words'] / READ_WPM)),
        ld(graph),
        THEME_HEAD,
    ]
    set_head(q['path'], lines)
    ensure_extras(q['path'], q['topics'])
    ensure_media(q['path'], q)
    ensure_pager(q['path'], prev_q, next_q)

# ---------------------------------------------------------------------------
# Home
# Oldest to newest in list, gallery and TL;DR (they share this one list). The
# sort menu can still switch to newest-first or by length. Feed and sitemap
# keep using `posts`, which stays newest first.
def essence_text_html(path):
    """Inner HTML of the post's TL;DR paragraph, or '' if it has none."""
    m = re.search(r'<p class="essence-text">(.*?)</p>',
                  open(path, encoding='utf-8').read(), flags=re.S)
    return m.group(1).strip() if m else ''

items = []
for q in sorted(posts, key=lambda x: x['n']):
    summary = essence_text_html(q['path'])
    search = ' '.join((q['title'], q['date'], re.sub(r'<[^>]+>', ' ', summary))).lower()
    search = re.sub(r'\s+', ' ', html.unescape(search)).strip()
    tldr = ''
    if summary:
        tldr = (
            f'<aside class="essence essence-solo home-tldr">'
            f'<p class="essence-label">TL;DR</p>'
            f'<h2 class="tldr-heading"><a href="/{q["slug"]}/">{q["n"]}/30 {html.escape(q["short"])}</a></h2>'
            f'<p class="essence-text">{summary}</p>'
            f'</aside>'
        )
    items.append(f'''        <li data-n="{q['n']}" data-words="{q['words']}" data-search="{html.escape(search)}">
          <div class="thumb"><img src="{q['thumb']}" srcset="{q['thumb_srcset']}" sizes="(max-width: 35.99rem) calc(50vw - 1.7rem), 13rem" width="360" height="240" alt="" loading="lazy" decoding="async"></div>
          <div class="post-info">
            <h2 class="title-h"><a class="title" href="/{q['slug']}/" title="{q['n']}/30 {html.escape(q['short'])}"><span class="day">{q['n']}/30</span> <span class="title-text">{html.escape(q['short'])}</span></a></h2>
            <span class="meta"><time datetime="{q['iso']}">{q['date']}</time><span class="dot" aria-hidden="true">&middot;</span>{q['words']:,} words</span>
          </div>
          {tldr}
        </li>''')
total = sum(q['words'] for q in posts)
view_toggle = (
    '<div class="view-toggle" role="group" aria-label="View">'
    '<button type="button" class="view-btn" data-view="list" aria-pressed="false" aria-label="List view">'
    '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" fill="none" '
    'stroke="currentColor" stroke-width="1.6" stroke-linecap="round">'
    '<path d="M3 4h10M3 8h10M3 12h10"/></svg></button>'
    '<button type="button" class="view-btn" data-view="grid" aria-pressed="true" aria-label="Grid view">'
    '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" fill="none" '
    'stroke="currentColor" stroke-width="1.6" stroke-linejoin="round">'
    '<rect x="2.5" y="2.5" width="4.5" height="4.5" rx="0.6"/>'
    '<rect x="9" y="2.5" width="4.5" height="4.5" rx="0.6"/>'
    '<rect x="2.5" y="9" width="4.5" height="4.5" rx="0.6"/>'
    '<rect x="9" y="9" width="4.5" height="4.5" rx="0.6"/></svg></button>'
    '<button type="button" class="view-btn" data-view="tldr" aria-pressed="false" aria-label="TL;DR" title="TL;DR">'
    '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" fill="none" '
    'stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">'
    '<rect x="3" y="2.5" width="10" height="11" rx="1.2"/>'
    '<path d="M5.5 6h5M5.5 8.5h5M5.5 11h3"/></svg></button>'
    '</div>'
)
view_sync = (
    '      <script>(function(){'
    'var view=document.documentElement.getAttribute("data-home-view");'
    'if(view!=="grid"&&view!=="tldr")view="list";'
    'var s=view==="grid"?"(max-width: 35.99rem) calc(50vw - 1.7rem), 13rem":"(max-width: 520px) 84px, 108px",'
    'imgs=document.querySelectorAll(".post-list .thumb img");'
    'for(var i=0;i<imgs.length;i++)imgs[i].sizes=s;'
    'var btns=document.querySelectorAll(".view-btn");'
    'for(var i=0;i<btns.length;i++)'
    'btns[i].setAttribute("aria-pressed",btns[i].getAttribute("data-view")===view?"true":"false");'
    'var sortEl=document.querySelector(".sort"),list=document.querySelector(".post-list"),'
    'k=document.documentElement.getAttribute("data-home-sort");'
    'if(k!=="new"&&k!=="long"&&k!=="short")k="old";'
    'if(sortEl){sortEl.value=k;for(var i=0;i<sortEl.options.length;i++)sortEl.options[i].selected=sortEl.options[i].value===k}'
    'if(list&&k!=="old"){var key=k==="new"||k==="old"?"data-n":"data-words",dir=k==="old"||k==="short"?1:-1,'
    'lis=[].slice.call(list.querySelectorAll("li"));'
    'lis.sort(function(a,b){return dir*(+a.getAttribute(key)-+b.getAttribute(key))}).forEach(function(li){list.appendChild(li)})}'
    '})();</script>\n'
)
block = ('<!-- posts:start -->\n'
         f'      <div class="list-tools"><div class="filter-wrap"><input class="filter" type="search" placeholder="Filter meditations" aria-label="Filter meditations"><div class="sort-wrap"><select class="sort" aria-label="Sort meditations"><option value="old" selected>First to last</option><option value="new">Last to first</option><option value="long">Longest first</option><option value="short">Shortest first</option></select><button type="button" class="sort-btn" aria-label="Sort" aria-haspopup="menu" aria-expanded="false"><svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M3 4h10M3 8h7M3 12h4"/></svg></button></div></div>{view_toggle}<span class="list-count" data-total="{len(posts)}">{len(posts)} of 30 published &middot; {total:,} words</span></div>\n'
         '      <ul class="post-list">\n' + '\n'.join(items) + '\n      </ul>\n'
         + view_sync +
         '      <p class="no-match" hidden>No meditations match that.</p>\n'
         '      <!-- posts:end -->')
ip = os.path.join(ROOT, 'index.html')
s = open(ip, encoding='utf-8').read()
s = re.sub(r'<!-- posts:start -->.*?<!-- posts:end -->', lambda _: block, s, flags=re.S)
if 'href="/glossary/"' not in s:
    s = s.replace('<a href="https://github.com/danburonline/inkhaven-2026">GitHub</a>',
                  '<a href="https://github.com/danburonline/inkhaven-2026">GitHub</a><a href="/glossary/">Glossary</a>', 1)
if 'copyall.js' not in s:
    s = re.sub(r'(\s*<script src="/nav\.js)', '\n  <script src="/copyall.js" defer></script>\\1', s, count=1)
# Homepage footer uses the same footer.site pill links as the article pages
# (Glossary, socials): EPUB first, then copy-all, centred and wrapping
# (stacked on small screens). The copy label stays in the layout when the
# button shows "Copied", so the pill does not change size.
HOME_FOOTER = (
    '<footer class="site">\n'
    '<a class="export-epub" href="/meditations.epub">'
    '<svg aria-hidden="true" viewBox="0 0 16 16" width="16" height="16">'
    '<g fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M8 2.5v8"/><path d="M4.5 7.5 8 11l3.5-3.5"/><path d="M3 13.5h10"/>'
    '</g></svg>'
    '<span>Download all as EPUB</span></a>'
    '<a class="copy-all" href="/meditations.txt" '
    'aria-label="Copy all meditations as plain text to the clipboard">'
    '<svg class="copy-all-icon" aria-hidden="true" viewBox="0 0 16 16" width="16" height="16">'
    '<g fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">'
    '<rect x="5.5" y="5.5" width="8" height="8.5" rx="1.5"/>'
    '<path d="M10.5 3.5V3A1.5 1.5 0 0 0 9 1.5H3.5A1.5 1.5 0 0 0 2 3v6.5A1.5 1.5 0 0 0 3.5 11H4"/>'
    '</g></svg>'
    '<span class="copy-all-text">'
    '<span class="copy-all-label">Copy all meditations as plain text</span>'
    '<span class="copy-all-feedback" aria-hidden="true"></span></span></a>'
    '<span class="copy-all-status" role="status" aria-live="polite"></span>\n'
    '</footer>'
)
if '<footer class="site">' in s:
    s, nfoot = re.subn(r'<footer class="site">.*?</footer>', HOME_FOOTER, s, count=1, flags=re.S)
    if not nfoot:
        print('WARNING: could not refresh the home footer')
else:
    s2, nfoot = re.subn(r'</main>(\s*</div>)', '</main>\n    ' + HOME_FOOTER + r'\1', s, count=1)
    if nfoot:
        s = s2
    else:
        print('WARNING: could not insert the home footer')
if 'class="copy-all"' not in s:
    print('WARNING: home footer is missing a copy-all link')

# Linked ontology items in the expanded home explainer, from tools/meta.json "item".
item_links = []
for q in sorted(posts, key=lambda x: x['n']):
    name = META.get(q['slug'], {}).get('item')
    if name:
        item_links.append('<a class="int" href="/%s/">%s</a>' % (q['slug'], html.escape(name)))
if item_links:
    items_html = ('<p class="about-items">'
                  + '<span class="about-items-sep" aria-hidden="true"> · </span>'.join(item_links)
                  + '</p>\n          ')
else:
    items_html = ''
s2, nitems = re.subn(
    r'<!-- ontology-items:start -->.*?<!-- ontology-items:end -->',
    '<!-- ontology-items:start -->\n          ' + items_html + '<!-- ontology-items:end -->',
    s, count=1, flags=re.S)
if nitems:
    s = s2
else:
    print('WARNING: could not insert ontology items into the home explainer')

s = add_legal_footer(s)
open(ip, 'w', encoding='utf-8').write(s)

home_desc = HOME_DESC
home_og_name = write_og(compose_home_og(), ROOT)
home_og_url = SITE_URL + '/' + home_og_name
about_terms = [{'@id': GLOSSARY_URL + '#' + x['slug']} for x in TERMS]
# Product and brand terms first (what the site is called and is about), then every
# glossary term. Only names that really appear on the site: its own name, its
# title, the author, the Inkhaven residency it was written for, and the core topics.
HOME_KEYWORD_LEAD = ['consciousness.ink', SITE_TITLE, 'synthetic consciousness', 'hybrid mind uploading',
                     'mind uploading', 'daily meditations', 'Synconetics', 'Phenometronics', AUTHOR, 'Inkhaven 2026']
_term_names = [topic_name(x) for x in TERMS]
_seen = set()
HOME_KEYWORDS = []
for _k in HOME_KEYWORD_LEAD + _term_names:
    if _k.lower() not in _seen:
        _seen.add(_k.lower())
        HOME_KEYWORDS.append(_k)
# schema.org knowsAbout for the site and series: plain-text topics a reader or an
# agent can match, limited to topics that are glossary terms.
_lower_terms = {n.lower() for n in _term_names}
HOME_KNOWS_ABOUT = [k for k in ['synthetic consciousness', 'hybrid mind uploading', 'classical mind uploading',
                                'mind uploading', 'whole brain emulation', 'gradual brain replacement',
                                'Synconetics', 'Phenometronics', 'process world-line', 'solving death']
                    if k.lower() in _lower_terms]
home_ld = {
    '@context': 'https://schema.org',
    '@graph': [
        {
            '@type': 'WebSite', '@id': WEBSITE_ID, 'name': SITE, 'alternateName': SITE_TITLE,
            'url': SITE_URL + '/', 'description': home_desc, 'inLanguage': 'en-GB',
            'author': {'@id': PERSON_ID}, 'publisher': {'@id': PERSON_ID},
            'knowsAbout': HOME_KNOWS_ABOUT, 'keywords': ', '.join(HOME_KEYWORD_LEAD[:6]),
        },
        {
            '@type': ['Blog', 'CreativeWorkSeries'], '@id': BLOG_ID, 'name': SITE_TITLE, 'url': SITE_URL + '/',
            'description': home_desc, 'inLanguage': 'en-GB', 'isPartOf': {'@id': WEBSITE_ID},
            'author': {'@id': PERSON_ID}, 'publisher': {'@id': PERSON_ID},
            'image': image_obj(home_og_url, OG_W, OG_H, SITE_TITLE, home_desc), 'dateModified': last_mod, 'numberOfItems': len(posts),
            'keywords': ', '.join(HOME_KEYWORDS),
            'knowsAbout': HOME_KNOWS_ABOUT,
            'about': about_terms,
            'blogPost': [{'@type': 'BlogPosting', '@id': q['url'] + '#post', 'headline': q['title'][:110],
                          'url': q['url'], 'datePublished': q['iso'], 'author': {'@id': PERSON_ID}}
                         for q in posts],
        },
        {'@type': 'WebPage', '@id': SITE_URL + '/', 'url': SITE_URL + '/', 'name': HOME_TITLE,
         'description': home_desc, 'dateModified': last_mod,
         'isPartOf': {'@id': WEBSITE_ID}, 'about': {'@id': BLOG_ID}, 'inLanguage': 'en-GB',
         'primaryImageOfPage': image_obj(home_og_url, OG_W, OG_H, SITE_TITLE, home_desc)},
        PERSON,
        {'@type': 'DefinedTermSet', '@id': TERMSET_ID, 'name': 'Glossary', 'url': GLOSSARY_URL},
    ] + [term_ref(x) for x in TERMS],
}
set_head(ip, common_head(HOME_TITLE, home_desc, SITE_URL + '/') + [
    '  <meta name="keywords" content="%s">' % html.escape(', '.join(HOME_KEYWORDS)),
    '  <meta property="og:type" content="website">',
    '  <meta property="og:title" content="%s">' % html.escape(HOME_TITLE),
    '  <meta property="og:description" content="%s">' % html.escape(home_desc),
    '  <meta property="og:url" content="%s/">' % SITE_URL,
    '  <meta property="og:site_name" content="%s">' % SITE,
    '  <meta property="og:locale" content="en_GB">',
    '  <meta property="og:image" content="%s">' % home_og_url,
    '  <meta property="og:image:width" content="%s">' % OG_W,
    '  <meta property="og:image:height" content="%s">' % OG_H,
    '  <meta property="og:image:type" content="image/jpeg">',
    '  <meta property="og:image:alt" content="%s">' % html.escape(SITE_TITLE),
    '  <meta name="twitter:card" content="summary_large_image">',
    '  <meta name="twitter:site" content="@danburonline">',
    '  <meta name="twitter:creator" content="@danburonline">',
    '  <meta name="twitter:title" content="%s">' % html.escape(HOME_TITLE),
    '  <meta name="twitter:description" content="%s">' % html.escape(home_desc),
    '  <meta name="twitter:image" content="%s">' % home_og_url,
    '  <meta name="twitter:image:alt" content="%s">' % html.escape(SITE_TITLE),
    ld(home_ld),
    THEME_HEAD,
    VIEW_HEAD,
])

for q in posts:
    ensure_chrome(q['path'])
ensure_chrome(ip)
# Home header icons live in a nav, not a paragraph, so the page has a landmark.
hs = open(ip, encoding='utf-8').read()
hs2, n = re.subn(
    r'<p class="site-links">',
    '<nav class="site-links" aria-label="Site">',
    hs, count=1)
if n:
    hs2, n2 = re.subn(
        r'</p>(\s*</header>)',
        r'</nav>\1',
        hs2, count=1)
    if n2:
        hs = hs2
        open(ip, 'w', encoding='utf-8').write(hs)

# Link the home intro's Inkhaven mention to the official residency site.
def _link_intro_inkhaven(m):
    block = m.group(0)
    if 'inkhaven.blog' in block or 'class="inkhaven"' in block:
        return block
    if 'Inkhaven' not in block:
        return block
    return block.replace('Inkhaven', INKHAVEN_LINK, 1)
hs = open(ip, encoding='utf-8').read()
hs2, n = re.subn(r'<p class="intro">.*?</p>', _link_intro_inkhaven, hs, count=1, flags=re.S)
if n and hs2 != hs:
    open(ip, 'w', encoding='utf-8').write(hs2)


# ---------------------------------------------------------------------------
# Glossary page
by_slug = {q['slug']: q for q in posts}
gl_desc = ('Working definitions of synthetic consciousness, hybrid mind uploading, gradual brain replacement '
           'and related terms, as used in Daniel Burger\'s meditations.')
gl_title = 'Glossary · Meditations on Synthetic Consciousness'
sections = []
for x in TERMS:
    used = [by_slug[sl] for sl in x['sources'] if sl in by_slug]
    used += [q for q in sorted(posts, key=lambda q: q['n']) if x in q['topics'] and q not in used]
    used = sorted(used, key=lambda q: q['n'])
    also = ''
    if x.get('also'):
        also = '\n        <p class="term-also">Also: %s</p>' % ', '.join(html.escape(a) for a in x['also'])
    src = ''
    if used:
        src = '\n        <p class="term-src">Discussed in %s</p>' % ', '.join(
            '<a href="/%s/">%s/30 %s</a>' % (q['slug'], q['n'], html.escape(q['short'])) for q in used)
    sections.append(f'''      <section class="term" id="{x['slug']}">
        <h2>{html.escape(x['name'])}</h2>
        <p>{html.escape(x['text'])}</p>{also}{src}
      </section>''')
gl_body = f'''<body>
  <div class="wrap glossary">
{slim_nav_html()}
    <main>
      <h1>Glossary</h1>
      <p class="intro">Terms as they are used in <a href="/">{html.escape(SITE_TITLE)}</a> by {AUTHOR}. These are working definitions and will change as the series does.</p>
{chr(10).join(sections)}
    </main>
    <footer class="site">
      <a href="/">&larr; All posts</a><a href="https://x.com/danburonline">@danburonline</a>{FOOTER_LEGAL}
    </footer>
  </div>
  <script src="/theme.js"></script>
</body>
</html>
'''
gdir = os.path.join(ROOT, 'glossary')
os.makedirs(gdir, exist_ok=True)
gl_og_name = write_og(compose_glossary_og(), gdir)
gl_og_url = SITE_URL + '/glossary/' + gl_og_name
gl_og_alt = 'Glossary · ' + SERIES
gl_ld = {'@context': 'https://schema.org', '@graph': [
    {'@type': ['DefinedTermSet', 'WebPage'], '@id': TERMSET_ID, 'url': GLOSSARY_URL, 'name': 'Glossary',
     'description': gl_desc, 'inLanguage': 'en-GB', 'isPartOf': {'@id': WEBSITE_ID},
     'author': {'@id': PERSON_ID}, 'dateModified': last_mod,
     'hasDefinedTerm': [{'@id': GLOSSARY_URL + '#' + x['slug']} for x in TERMS],
     'primaryImageOfPage': image_obj(gl_og_url, OG_W, OG_H, gl_og_alt, gl_desc)},
    PERSON,
] + [term_ref(x, full=True) for x in TERMS]}
gl_head = common_head(gl_title, gl_desc, GLOSSARY_URL) + [
    '  <meta name="keywords" content="%s">' % html.escape(', '.join(topic_name(x) for x in TERMS)),
    '  <meta property="og:type" content="website">',
    '  <meta property="og:title" content="%s">' % html.escape(gl_title),
    '  <meta property="og:description" content="%s">' % html.escape(gl_desc),
    '  <meta property="og:url" content="%s">' % GLOSSARY_URL,
    '  <meta property="og:site_name" content="%s">' % SITE,
    '  <meta property="og:locale" content="en_GB">',
    '  <meta property="og:image" content="%s">' % gl_og_url,
    '  <meta property="og:image:width" content="%s">' % OG_W,
    '  <meta property="og:image:height" content="%s">' % OG_H,
    '  <meta property="og:image:type" content="image/jpeg">',
    '  <meta property="og:image:alt" content="%s">' % html.escape(gl_og_alt),
    '  <meta name="twitter:card" content="summary_large_image">',
    '  <meta name="twitter:site" content="@danburonline">',
    '  <meta name="twitter:creator" content="@danburonline">',
    '  <meta name="twitter:title" content="%s">' % html.escape(gl_title),
    '  <meta name="twitter:description" content="%s">' % html.escape(gl_desc),
    '  <meta name="twitter:image" content="%s">' % gl_og_url,
    '  <meta name="twitter:image:alt" content="%s">' % html.escape(gl_og_alt),
    ld(gl_ld),
    THEME_HEAD,
]
open(os.path.join(gdir, 'index.html'), 'w', encoding='utf-8').write(
    '<!DOCTYPE html>\n<html lang="en-GB">\n<head>\n' + '\n'.join(gl_head) + '\n</head>\n' + gl_body)

# ---------------------------------------------------------------------------
# Contact and privacy pages (content in tools/agentmd.py; same design as the
# glossary: slim nav, one main column, footer pills).
import agentmd
CONTACT_URL = SITE_URL + '/contact/'
PRIVACY_URL = SITE_URL + '/privacy/'
INFO_PAGES = []   # (slug, h1, desc, body html, url)

def build_info_page(slug, h1, desc, body_html, page_node):
    url = SITE_URL + '/' + slug + '/'
    title = h1 + ' \u00b7 ' + SERIES
    node = dict(page_node, **{'@id': url, 'url': url, 'name': h1, 'description': desc, 'inLanguage': 'en-GB',
                              'isPartOf': {'@id': WEBSITE_ID}, 'dateModified': last_mod})
    graph = {'@context': 'https://schema.org', '@graph': [node, dict(PERSON, email=agentmd.EMAIL)]}
    head = common_head(title, desc, url) + [
        '  <meta property="og:type" content="website">',
        '  <meta property="og:title" content="%s">' % html.escape(title),
        '  <meta property="og:description" content="%s">' % html.escape(desc),
        '  <meta property="og:url" content="%s">' % url,
        '  <meta property="og:site_name" content="%s">' % SITE,
        '  <meta property="og:locale" content="en_GB">',
        '  <meta property="og:image" content="%s">' % home_og_url,
        '  <meta property="og:image:width" content="%s">' % OG_W,
        '  <meta property="og:image:height" content="%s">' % OG_H,
        '  <meta property="og:image:type" content="image/jpeg">',
        '  <meta property="og:image:alt" content="%s">' % html.escape(SITE_TITLE),
        '  <meta name="twitter:card" content="summary_large_image">',
        '  <meta name="twitter:site" content="@danburonline">',
        '  <meta name="twitter:creator" content="@danburonline">',
        '  <meta name="twitter:title" content="%s">' % html.escape(title),
        '  <meta name="twitter:description" content="%s">' % html.escape(desc),
        '  <meta name="twitter:image" content="%s">' % home_og_url,
        '  <meta name="twitter:image:alt" content="%s">' % html.escape(SITE_TITLE),
        ld(graph),
        THEME_HEAD,
    ]
    page = ('<!DOCTYPE html>\n<html lang="en-GB">\n<head>\n' + '\n'.join(head) + '\n</head>\n'
            + '<body>\n  <div class="wrap info">\n' + slim_nav_html() + '\n    <main>\n      <h1>' + html.escape(h1)
            + '</h1>\n' + body_html + '\n    </main>\n    <footer class="site">\n      <a href="/">&larr; All posts</a>'
            + FOOTER_GLOSSARY + '<a href="https://x.com/danburonline">@danburonline</a>' + FOOTER_LEGAL
            + '\n    </footer>\n  </div>\n  <script src="/theme.js"></script>\n</body>\n</html>\n')
    d = os.path.join(ROOT, slug)
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, 'index.html')
    open(p, 'w', encoding='utf-8').write(page)
    INFO_PAGES.append((slug, h1, desc, body_html, url))
    return p

info_paths = [
    build_info_page('contact', agentmd.CONTACT_TITLE, agentmd.CONTACT_DESC, agentmd.CONTACT_HTML, {'@type': 'ContactPage', 'mainEntity': {'@id': PERSON_ID}}),
    build_info_page('privacy', agentmd.PRIVACY_TITLE, agentmd.PRIVACY_DESC, agentmd.PRIVACY_HTML, {'@type': 'WebPage', 'datePublished': agentmd.PRIVACY_UPDATED_ISO}),
]

# 404 page
nf_head = [
    '  <meta charset="utf-8">',
    '  <meta name="viewport" content="width=device-width, initial-scale=1">',
    '  <title>Page not found · Meditations on Synthetic Consciousness</title>',
    '  <meta name="description" content="There is nothing at this address. The meditations are listed on the home page, and the terms they use are in the glossary.">',
    '  <meta name="robots" content="noindex">',
    ICONS,
    THEME_HEAD,
]
open(os.path.join(ROOT, '404.html'), 'w', encoding='utf-8').write(
    '<!DOCTYPE html>\n<html lang="en-GB">\n<head>\n' + '\n'.join(nf_head) + '\n</head>\n' + f'''<body>
  <div class="wrap">
{slim_nav_html()}
    <main>
      <h1>Page not found</h1>
      <p>There is nothing at this address. The meditations are listed on the <a href="/">home page</a>, and the terms they use are in the <a href="/glossary/">glossary</a>.</p>
    </main>
  </div>
  <script src="/theme.js"></script>
</body>
</html>
''')

# ---------------------------------------------------------------------------
# sitemap, robots, feed, llms.txt
smap = ['<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
smap.append('  <url><loc>%s/</loc><lastmod>%s</lastmod><changefreq>daily</changefreq></url>' % (SITE_URL, last_mod))
smap.append('  <url><loc>%s</loc><lastmod>%s</lastmod></url>' % (GLOSSARY_URL, last_mod))
smap.append('  <url><loc>%s</loc><lastmod>%s</lastmod></url>' % (CONTACT_URL, last_mod))
smap.append('  <url><loc>%s</loc><lastmod>%s</lastmod></url>' % (PRIVACY_URL, last_mod))
smap.append('  <url><loc>%s/meditations.txt</loc><lastmod>%s</lastmod></url>' % (SITE_URL, last_mod))
smap.append('  <url><loc>%s/meditations.epub</loc><lastmod>%s</lastmod></url>' % (SITE_URL, last_mod))
for q in posts:
    smap.append('  <url><loc>%s</loc><lastmod>%s</lastmod></url>' % (xml_esc(q['url']), q['modified']))
smap.append('</urlset>\n')
open(os.path.join(ROOT, 'sitemap.xml'), 'w', encoding='utf-8').write('\n'.join(smap))

BOTS = ['Googlebot', 'Google-Extended', 'Bingbot', 'Applebot', 'Applebot-Extended', 'DuckDuckBot',
        'GPTBot', 'OAI-SearchBot', 'ChatGPT-User', 'ClaudeBot', 'Claude-SearchBot', 'Claude-User',
        'anthropic-ai', 'PerplexityBot', 'Perplexity-User', 'CCBot', 'Google-CloudVertexBot',
        'Meta-ExternalAgent', 'Amazonbot', 'YandexBot', 'cohere-ai', 'MistralAI-User', 'xAI-Bot']
robots = ['# Search engines and AI systems are welcome to read and cite this site.',
          '# Summary for language models: %s/llms.txt' % SITE_URL, '']
for b in BOTS:
    robots += ['User-agent: %s' % b, 'Allow: /', '']
robots += ['User-agent: *', 'Allow: /', '', 'Sitemap: %s/sitemap.xml' % SITE_URL, '']
open(os.path.join(ROOT, 'robots.txt'), 'w', encoding='utf-8').write('\n'.join(robots))

feed = [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:content="http://purl.org/rss/1.0/modules/content/">',
    '  <channel>',
    '    <title>%s</title>' % xml_esc(SITE_TITLE),
    '    <link>%s/</link>' % SITE_URL,
    '    <description>%s</description>' % xml_esc(home_desc),
    '    <language>en-gb</language>',
    '    <lastBuildDate>%s</lastBuildDate>' % rfc822(last_mod),
    '    <atom:link href="%s/feed.xml" rel="self" type="application/rss+xml"/>' % SITE_URL,
]
for q in posts:
    feed += [
        '    <item>',
        '      <title>%s</title>' % xml_esc(q['page_title']),
        '      <link>%s</link>' % xml_esc(q['url']),
        '      <guid isPermaLink="true">%s</guid>' % xml_esc(q['url']),
        '      <pubDate>%s</pubDate>' % rfc822(q['iso']),
        '      <dc:creator>%s</dc:creator>' % xml_esc(AUTHOR),
    ] + ['      <category>%s</category>' % xml_esc(k) for k in q['keywords'][:len(q['topics'])]] + [
        '      <description>%s</description>' % xml_esc(q['desc']),
        '      <content:encoded><![CDATA[%s]]></content:encoded>' % q['html'].replace(']]>', ']]&gt;'),
        '    </item>',
    ]
feed += ['  </channel>', '</rss>', '']
open(os.path.join(ROOT, 'feed.xml'), 'w', encoding='utf-8').write('\n'.join(feed))

chron = sorted(posts, key=lambda q: q['n'])
llms = [
    '# %s' % SITE_TITLE, '',
    '> %s is the home of "%s", a series of thirty daily essays by %s (11 November to 10 December 2026). '
    'They work through the ideas of synthetic consciousness (the vision) and hybrid mind uploading (the mission), '
    'one concept per day, as meditations in Descartes\' sense: first-person working through, not settled claims.' % (SITE, SITE_TITLE, AUTHOR), '',
    'Author: %s. Profiles: %s.' % (AUTHOR, ', '.join(SAME_AS)), '',
    'When citing, please attribute the concepts below as used here to %s and link the relevant page. '
    'Hybrid mind uploading (HMU) is distinct from classical mind uploading (CMU): HMU keeps one process '
    'world-line going through a hybrid biological and engineered state with gradual replacement, while CMU '
    'scans, stores and simulates a brain, and the series does not treat the resulting copy as survival.' % AUTHOR, '',
    '## When to use this', '',
    'Use this site when you need one author\'s worked-through position on any of these, with a stable URL to cite:', '',
    '- Reading or citing a single meditation on synthetic consciousness, hybrid mind uploading or classical mind uploading (%d of 30 are published; the list is under "Meditations" below).' % len(posts),
    '- Looking up how the series defines a term such as process world-line, gradual brain replacement, solving death, Synconetics or Phenometronics: each has a short working definition in the [glossary](%s) and under "Key concepts" below.' % GLOSSARY_URL,
    '- Comparing hybrid mind uploading (HMU) with classical mind uploading (CMU), and finding the argument for why a copy is not survival.',
    '- Finding the Synconetics programme (its principles and what it rejects) and the second programme, Phenometronics (what comes after solving death).',
    '- Not a source for medical or legal advice, and not peer-reviewed research. The meditations are working notes, not papers: messy, unfinished, sometimes wrong, and some will change as the thinking does. Cite them as one author\'s evolving position and give the date of the page you read.',
]
if any(META.get(q['slug'], {}).get('part') for q in posts):
    llms.append('- A meditation marked "Part 1" on its page is an early version that will be extended; check the page again before relying on it.')
llms += ['', '## How to fetch it', '',
    '- Any page: send `Accept: text/markdown` and the same URL returns Markdown instead of HTML (for example `curl -H "Accept: text/markdown" %s/`). Responses carry `Vary: Accept`. A page also has a fixed Markdown address: add `index.md` to its path.' % SITE_URL,
    '- Everything at once: [llms-full.txt](%s/llms-full.txt) has the full text of all published meditations in one plain-text file.' % SITE_URL,
    '- [meditations.txt](%s/meditations.txt) is the same text in the order of publication, and [meditations.epub](%s/meditations.epub) is the EPUB.' % (SITE_URL, SITE_URL),
    '- [feed.xml](%s/feed.xml) is an RSS feed with full content, and [sitemap.xml](%s/sitemap.xml) lists every page.' % (SITE_URL, SITE_URL),
    '- An unknown address returns HTTP 404; with `Accept: text/markdown` the error body is Markdown that links back to this file, the sitemap and the home page.',
    '', '## Key concepts', '',
]
for x in TERMS:
    llms.append('- [%s](%s#%s): %s' % (x['name'], GLOSSARY_URL, x['slug'], x['short']))
llms += ['', '## Meditations', '']
for q in chron:
    llms.append('- [%s](%s): %s' % (q['title'], q['url'], q['desc']))
llms += ['', '## Optional', '',
         '- [Glossary](%s): working definitions of every term above' % GLOSSARY_URL,
         '- [Full text of all meditations](%s/llms-full.txt)' % SITE_URL,
         '- [All meditations as EPUB](%s/meditations.epub)' % SITE_URL,
         '- [All meditations as a single plain-text file](%s/meditations.txt)' % SITE_URL,
         '- [RSS feed with full content](%s/feed.xml)' % SITE_URL,
         '- [Contact](%s): how to reach the author (public email address, X, Substack)' % CONTACT_URL,
         '- [Privacy](%s): what the site does and does not do with visitor data' % PRIVACY_URL,
         '- [Source on GitHub](https://github.com/danburonline/inkhaven-2026)', '']
open(os.path.join(ROOT, 'llms.txt'), 'w', encoding='utf-8').write('\n'.join(llms))


# ---------------------------------------------------------------------------
# meditations.txt: every post as plain text (day number, title, body), in order,
# for the home export row. Same rules as the "Copy text"
# control on a post title (titlecopy.js): links as written in the original post
# ([domain] stand-ins become the raw URL), site-added links as text only.
def plain_text(article_html):
    soup_p = BeautifulSoup(article_html, 'html.parser')
    for el in soup_p.select('.tweet-embed, figure, picture, img, video, audio, iframe, svg, script, style, noscript, '
                            'button, nav, .toc, .sec-at, .tcopy, .part-note, .essence, .x-callout, [hidden]'):
        el.decompose()
    def bare(u):
        return re.sub(r'/$', '', re.sub(r'^www\.', '', re.sub(r'^https?://', '', u)))
    def link_text(a):
        href = a.get('href') or ''
        tx = re.sub(r'\s+', ' ', a.get_text()).strip()
        cls = a.get('class') or []
        if not href or href.startswith('javascript:'):
            return tx
        if 'int' in cls or 'add' in cls:
            return tx
        if re.fullmatch(r'@\w+', tx) and re.fullmatch(r'https://x\.com/\w+/?', href) and href.rstrip('/').split('/')[-1].lower() == tx[1:].lower():
            return tx
        if 'ref' in cls:
            # Running-text refs (glossary terms, names) keep their words;
            # bracketed citation labels still expand to the raw URL.
            if 'prose' in cls and tx and bare(tx) != bare(href):
                return tx
            return href
        if not tx or bare(tx) == bare(href):
            return href
        return '%s (%s)' % (tx, href)
    def inline(node):
        out = ''
        for c in node.children:
            if isinstance(c, str):
                out += str(c)
            elif c.name == 'br':
                out += '\n'
            elif c.name == 'a':
                out += link_text(c)
            else:
                out += inline(c)
        return out
    def clean(x):
        x = '\n'.join(re.sub(r'[ \t\u00a0]+', ' ', l).strip() for l in x.split('\n'))
        return re.sub(r'\n{2,}', '\n', x).strip()
    blocks = []
    def walk(node):
        for c in node.children:
            if isinstance(c, str):
                t = clean(str(c))
                if t:
                    blocks.append(t)
            elif c.name in ('ul', 'ol'):
                items = []
                for i, li in enumerate(c.find_all('li', recursive=False), 1):
                    t = clean(inline(li))
                    if t:
                        if c.name == 'ol':
                            prefix = '%d. ' % i
                        elif t[:1] in ('–', '—') or t.startswith('- '):
                            prefix = ''
                        else:
                            prefix = '- '
                        items.append(prefix + t.replace('\n', '\n  '))
                if items:
                    blocks.append('\n'.join(items))
            elif c.name in ('p', 'h1', 'h2', 'h3', 'h4', 'blockquote', 'pre', 'figcaption'):
                t = clean(inline(c))
                if t:
                    blocks.append(t)
            else:
                walk(c)
    walk(soup_p)
    return '\n\n'.join(blocks)

allp = []
for q in chron:
    allp.append('%d/30 %s\n\n%s' % (q['n'], q['short'], plain_text(q['html'])))
open(os.path.join(ROOT, 'meditations.txt'), 'w', encoding='utf-8').write('\n\n\n'.join(allp) + '\n')

# meditations.epub: EPUB 3, one chapter per published day, in order. Text follows
# the same plain-text rules as meditations.txt.
def write_meditations_epub(path, chapters, title, author, modified, ident):
    def xf(s):
        return xml_esc(s)

    def chapter_xhtml(ch_title, body):
        paras = []
        for block in body.split('\n\n'):
            block = block.strip()
            if not block:
                continue
            paras.append('<p>%s</p>' % xf(block).replace('\n', '<br/>\n'))
        inner = '\n'.join(paras) or '<p></p>'
        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE html>\n'
            '<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en-GB" lang="en-GB">\n'
            '<head>\n'
            '<meta charset="utf-8"/>\n'
            '<title>%s</title>\n'
            '<link rel="stylesheet" type="text/css" href="style.css"/>\n'
            '</head>\n'
            '<body>\n'
            '<h1>%s</h1>\n'
            '%s\n'
            '</body>\n'
            '</html>\n'
        ) % (xf(ch_title), xf(ch_title), inner)

    css = (
        'body { font-family: Palatino, Palatino Linotype, Book Antiqua, Georgia, serif; '
        'line-height: 1.5; margin: 1.2em; }\n'
        'h1 { font-size: 1.35em; line-height: 1.25; font-weight: 650; margin: 0 0 0.8em; }\n'
        'p { margin: 0 0 0.9em; }\n'
        'nav ol { list-style: none; padding-left: 0; }\n'
        'nav li { margin: 0 0 0.4em; }\n'
    )
    nav_items = '\n'.join(
        '<li><a href="%s">%s</a></li>' % (ch['href'], xf(ch['title'])) for ch in chapters
    )
    nav = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE html>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" '
        'xml:lang="en-GB" lang="en-GB">\n'
        '<head>\n'
        '<meta charset="utf-8"/>\n'
        '<title>Contents</title>\n'
        '<link rel="stylesheet" type="text/css" href="style.css"/>\n'
        '</head>\n'
        '<body>\n'
        '<nav epub:type="toc" id="toc" role="doc-toc">\n'
        '<h1>Contents</h1>\n'
        '<ol>\n%s\n</ol>\n'
        '</nav>\n'
        '</body>\n'
        '</html>\n'
    ) % nav_items
    manifest_items = [
        '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
        '<item id="css" href="style.css" media-type="text/css"/>',
    ]
    spine_items = []
    for ch in chapters:
        manifest_items.append(
            '<item id="%s" href="%s" media-type="application/xhtml+xml"/>' % (ch['id'], ch['href'])
        )
        spine_items.append('<itemref idref="%s"/>' % ch['id'])
    # dcterms:modified must be UTC with seconds
    if 'T' not in modified:
        modified_iso = modified + 'T00:00:00Z'
    else:
        modified_iso = modified
        if not modified_iso.endswith('Z') and '+' not in modified_iso:
            modified_iso += 'Z'
    opf = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="pub-id" xml:lang="en-GB">\n'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
        '<dc:identifier id="pub-id">%s</dc:identifier>\n'
        '<dc:title>%s</dc:title>\n'
        '<dc:creator>%s</dc:creator>\n'
        '<dc:language>en-GB</dc:language>\n'
        '<meta property="dcterms:modified">%s</meta>\n'
        '</metadata>\n'
        '<manifest>\n%s\n</manifest>\n'
        '<spine>\n%s\n</spine>\n'
        '</package>\n'
    ) % (
        xf(ident), xf(title), xf(author), xf(modified_iso),
        '\n'.join(manifest_items), '\n'.join(spine_items)
    )
    container = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
        '<rootfiles>\n'
        '<rootfile full-path="EPUB/package.opf" media-type="application/oebps-package+xml"/>\n'
        '</rootfiles>\n'
        '</container>\n'
    )
    with zipfile.ZipFile(path, 'w') as zf:
        zi = zipfile.ZipInfo('mimetype')
        zi.compress_type = zipfile.ZIP_STORED
        zi.external_attr = 0o644 << 16
        zf.writestr(zi, b'application/epub+zip')
        def add(name, data):
            info = zipfile.ZipInfo(name)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            if isinstance(data, str):
                data = data.encode('utf-8')
            zf.writestr(info, data)
        add('META-INF/container.xml', container)
        add('EPUB/package.opf', opf)
        add('EPUB/nav.xhtml', nav)
        add('EPUB/style.css', css)
        for ch in chapters:
            add('EPUB/' + ch['href'], chapter_xhtml(ch['title'], ch['body']))


def check_epub(path):
    """Structural check for a valid EPUB 3 zip. Returns a list of error strings."""
    from xml.etree import ElementTree as ET
    errs = []
    with zipfile.ZipFile(path) as zf:
        infos = zf.infolist()
        names = zf.namelist()
        if not infos or infos[0].filename != 'mimetype':
            errs.append('mimetype is not the first zip entry')
        elif infos[0].compress_type != zipfile.ZIP_STORED:
            errs.append('mimetype must be stored uncompressed')
        elif zf.read('mimetype') != b'application/epub+zip':
            errs.append('mimetype payload is not application/epub+zip')
        if 'META-INF/container.xml' not in names:
            errs.append('missing META-INF/container.xml')
            return errs
        try:
            root = ET.fromstring(zf.read('META-INF/container.xml'))
        except ET.ParseError as e:
            errs.append('container.xml is not well-formed: %s' % e)
            return errs
        ns = {'c': 'urn:oasis:names:tc:opendocument:xmlns:container'}
        rf = root.find('.//c:rootfile', ns)
        if rf is None or not rf.get('full-path'):
            errs.append('container.xml has no rootfile')
            return errs
        opf_path = rf.get('full-path')
        if opf_path not in names:
            errs.append('package document %s is missing' % opf_path)
            return errs
        try:
            pkg = ET.fromstring(zf.read(opf_path))
        except ET.ParseError as e:
            errs.append('package.opf is not well-formed: %s' % e)
            return errs
        opf_ns = {'o': 'http://www.idpf.org/2007/opf'}
        if pkg.get('version') != '3.0':
            errs.append('package version is %s, expected 3.0' % pkg.get('version'))
        hrefs = []
        for item in pkg.findall('.//o:manifest/o:item', opf_ns):
            href = item.get('href')
            if href:
                hrefs.append(href)
                # resolve relative to the OPF directory
                base = opf_path.rsplit('/', 1)[0] + '/' if '/' in opf_path else ''
                full = base + href
                if full not in names:
                    errs.append('manifest item missing from zip: %s' % full)
                else:
                    if href.endswith(('.xhtml', '.opf', '.xml', '.ncx')) or item.get('media-type', '').endswith('xml'):
                        try:
                            ET.fromstring(zf.read(full))
                        except ET.ParseError as e:
                            errs.append('%s is not well-formed XML: %s' % (full, e))
        if not any(item.get('properties') and 'nav' in item.get('properties', '').split()
                   for item in pkg.findall('.//o:manifest/o:item', opf_ns)):
            errs.append('no EPUB 3 nav document in the manifest')
        spine = pkg.findall('.//o:spine/o:itemref', opf_ns)
        if not spine:
            errs.append('spine is empty')
    return errs


epub_chapters = []
for q in chron:
    heading = '%d/30 %s' % (q['n'], q['short'])
    epub_chapters.append({
        'id': 'day-%d' % q['n'],
        'href': 'day-%d.xhtml' % q['n'],
        'title': heading,
        'body': plain_text(q['html']),
    })
epub_path = os.path.join(ROOT, 'meditations.epub')
write_meditations_epub(
    epub_path, epub_chapters, SITE_TITLE, AUTHOR, last_mod,
    SITE_URL + '/meditations.epub')
epub_errs = check_epub(epub_path)
if epub_errs:
    print('WARNING: meditations.epub structural checks failed:')
    for e in epub_errs:
        print('  ', e)
else:
    print('meditations.epub: %d chapters, structural check ok' % len(epub_chapters))


full = ['# %s' % SITE_TITLE, '', 'By %s. %s' % (AUTHOR, SITE_URL + '/'), '', '## Glossary', '']
for x in TERMS:
    full += ['### %s' % x['name'], '', x['text'], '', 'Source: %s#%s' % (GLOSSARY_URL, x['slug']), '']
for q in chron:
    full += ['---', '', '## %s' % q['title'], '',
             'URL: %s' % q['url'], 'Author: %s' % AUTHOR, 'Published: %s' % q['iso'],
             'Topics: %s' % ', '.join(topic_name(x) for x in q['topics']), '']
    soup_t = BeautifulSoup(q['html'], 'html.parser')
    for el in soup_t.select('.tweet-embed, figcaption'):
        el.decompose()
    for blk in soup_t.find_all(['p', 'li', 'h2', 'h3', 'blockquote']):
        tx = re.sub(r'\s+', ' ', blk.get_text(' ', strip=True)).strip()
        if tx and not blk.find_parent(['p', 'li', 'blockquote']):
            full += [tx, '']
open(os.path.join(ROOT, 'llms-full.txt'), 'w', encoding='utf-8').write('\n'.join(full))

# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Markdown for agents. Each HTML page has a build-time .md twin (index.md next
# to its index.html, 404.md for errors). middleware.js serves it on the same
# URL when the request says "Accept: text/markdown"; it is also directly
# fetchable as /<page>/index.md. Built from the same article HTML as the RSS
# feed, so the text is identical. No em dashes are added.
def md_write(rel, text):
    p = os.path.join(ROOT, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, 'w', encoding='utf-8').write(text.rstrip('\n') + '\n')

MD_LINKS = [
    '[Home](%s/)' % SITE_URL, '[Glossary](%s)' % GLOSSARY_URL,
    '[llms.txt](%s/llms.txt)' % SITE_URL, '[Full text](%s/llms-full.txt)' % SITE_URL,
    '[RSS](%s/feed.xml)' % SITE_URL, '[Sitemap](%s/sitemap.xml)' % SITE_URL,
]
def md_title(q):
    h = BeautifulSoup(open(q['path'], encoding='utf-8').read(), 'html.parser').select_one('article h1')
    return '%s/30 %s' % (q['n'], re.sub(r'\s+', ' ', h.get_text(' ')).strip().replace(' ?', '?').replace(' ,', ','))
MD_TITLE = {q['slug']: md_title(q) for q in posts}
n_pub = len(posts)
total_words = sum(q['words'] for q in posts)
home_soup = BeautifulSoup(open(ip, encoding='utf-8').read(), 'html.parser')
intro_md = []
_intro = home_soup.select_one('p.intro')
if _intro is not None:
    intro_md.append(agentmd.html_to_md(str(_intro), SITE_URL))
for _p in home_soup.select('.about-extra > p'):
    if 'about-items' not in (_p.get('class') or []):
        intro_md.append(agentmd.html_to_md(str(_p), SITE_URL))
home_md = ['# %s' % SITE_TITLE, '', '> %s' % home_desc, '',
           'Published so far: %d meditations (days %d to %d), %s words in total.' % (n_pub, min(q['n'] for q in posts), max(q['n'] for q in posts), format(total_words, ',')), '']
for b in intro_md:
    home_md += [b, '']
home_md += ['## Meditations', '']
for q in chron:
    home_md.append('- [%s](%s) (%s, %s words): %s' % (MD_TITLE[q['slug']], q['url'], q['date'], format(q['words'], ','), q['desc']))
home_md += ['', '## Glossary', '', 'Working definitions of the terms the meditations use: [%s](%s).' % ('Glossary', GLOSSARY_URL), '',
            '## For agents and readers', '',
            '- [llms.txt](%s/llms.txt): summary, when to use this site and how to fetch it' % SITE_URL,
            '- [llms-full.txt](%s/llms-full.txt): the full text of every meditation' % SITE_URL,
            '- [meditations.txt](%s/meditations.txt) and [meditations.epub](%s/meditations.epub): everything in one file' % (SITE_URL, SITE_URL),
            '- [RSS feed](%s/feed.xml) and [sitemap](%s/sitemap.xml)' % (SITE_URL, SITE_URL),
            '- Any page here returns Markdown when requested with `Accept: text/markdown`.', '',
            '## About this site', '',
            '- [Contact](%s)' % CONTACT_URL, '- [Privacy](%s)' % PRIVACY_URL]
md_write('index.md', '\n'.join(home_md))

for q in posts:
    soup = BeautifulSoup(open(q['path'], encoding='utf-8').read(), 'html.parser')
    ess = soup.select_one('.essence-text')
    xc = soup.select_one('a.x-callout')
    meta = META.get(q['slug'], {})
    lines = ['# %s' % MD_TITLE[q['slug']], '',
             'By %s, %s, %s words. Part of [%s](%s/).' % (AUTHOR, q['date'], format(q['words'], ','), SITE_TITLE, SITE_URL)]
    if meta.get('part'):
        lines += ['', '*%s: an early version of this meditation. %s*' % (meta['part'], meta.get('continued', ''))]
    lines += ['', 'Canonical page: %s' % q['url']]
    if ess is not None:
        lines += ['', '> **TL;DR:** ' + agentmd.html_to_md(str(ess), SITE_URL).replace('\n', ' ')]
    if xc is not None and xc.get('href'):
        lines += ['', 'Originally posted on X: <%s>' % xc['href']]
    lines += ['', agentmd.html_to_md(q['html'], SITE_URL)]
    if q['topics']:
        lines += ['', '## Topics', '', ', '.join('[%s](%s#%s)' % (topic_name(t), GLOSSARY_URL, t['slug']) for t in q['topics'])]
    lines += ['', '---', '', ' | '.join(MD_LINKS)]
    md_write(q['slug'] + '/index.md', '\n'.join(lines))

gl_md = ['# Glossary', '',
         'Terms as they are used in [%s](%s/) by %s. These are working definitions and will change as the series does.' % (SITE_TITLE, SITE_URL, AUTHOR), '']
for x in TERMS:
    gl_md += ['## %s' % x['name'], '', agentmd.html_to_md('<p>%s</p>' % html.escape(x['text']), SITE_URL), '']
    if x.get('also'):
        gl_md += ['Also: %s' % ', '.join(x['also']), '']
    used = [by_slug[sl] for sl in x['sources'] if sl in by_slug]
    used += [q for q in sorted(posts, key=lambda q: q['n']) if x in q['topics'] and q not in used]
    used = sorted(used, key=lambda q: q['n'])
    if used:
        gl_md += ['Discussed in: ' + ', '.join('[%s/30 %s](%s)' % (q['n'], q['short'], q['url']) for q in used), '']
gl_md += ['---', '', ' | '.join(MD_LINKS)]
md_write('glossary/index.md', '\n'.join(gl_md))

for slug, h1, desc, body_html, url in INFO_PAGES:
    md_write(slug + '/index.md', '\n'.join(['# %s' % h1, '', '> %s' % desc, '', agentmd.html_to_md(body_html, SITE_URL), '', '---', '', ' | '.join(MD_LINKS)]))

md_write('404.md', '\n'.join([
    '# 404: Page not found', '',
    'There is no page at the address you requested on %s. The HTTP status of this response is 404.' % SITE, '',
    'Where to go instead:', '',
    '- [Home page](%s/): all %d meditations on synthetic consciousness and hybrid mind uploading' % (SITE_URL, n_pub),
    '- [llms.txt](%s/llms.txt): a summary of the site, what it is for and how to fetch it' % SITE_URL,
    '- [sitemap.xml](%s/sitemap.xml): every page, for crawlers' % SITE_URL,
    '- [Glossary](%s)' % GLOSSARY_URL,
    '- [llms-full.txt](%s/llms-full.txt): the full text of every meditation' % SITE_URL, '',
    'Every page here can be requested as Markdown with the header `Accept: text/markdown`.']))

# ---------------------------------------------------------------------------
# PWA: offline page, web app manifest, service worker, versioned script URLs
off_dir = os.path.join(ROOT, 'offline')
os.makedirs(off_dir, exist_ok=True)
off_head = [
    '  <meta charset="utf-8">',
    '  <meta name="viewport" content="width=device-width, initial-scale=1">',
    '  <title>Offline · Meditations on Synthetic Consciousness</title>',
    '  <meta name="description" content="This page has not been saved for reading without a connection yet. Meditations already opened, plus the home page and the glossary, stay available offline.">',
    '  <meta name="robots" content="noindex">',
    ICONS,
    THEME_HEAD,
]
open(os.path.join(off_dir, 'index.html'), 'w', encoding='utf-8').write(
    '<!DOCTYPE html>\n<html lang="en-GB">\n<head>\n' + '\n'.join(off_head) + '\n</head>\n' + f"""<body>
  <div class="wrap">
{slim_nav_html()}
    <main>
      <h1>You are offline</h1>
      <p>This page has not been saved for reading without a connection yet. Meditations you have opened before are still available, as are the <a href="/">home page</a> and the <a href="/glossary/">glossary</a> if you have visited them.</p>
    </main>
  </div>
  <script src="/theme.js"></script>
</body>
</html>
""")

manifest = {
    'id': '/',
    'name': SITE_TITLE,
    'short_name': SITE,
    'description': HOME_DESC,
    'lang': 'en',
    'dir': 'ltr',
    'start_url': '/',
    'scope': '/',
    'display': 'standalone',
    'background_color': '#f6f1e8',
    'theme_color': '#f6f1e8',
    'categories': ['books', 'education'],
    'icons': [
        {'src': icon_src('icon-192.png'), 'sizes': '192x192', 'type': 'image/png', 'purpose': 'any'},
        {'src': icon_src('icon-512.png'), 'sizes': '512x512', 'type': 'image/png', 'purpose': 'any'},
        {'src': icon_src('icon-maskable-512.png'), 'sizes': '512x512', 'type': 'image/png', 'purpose': 'maskable'},
        {'src': icon_src('favicon.svg'), 'sizes': 'any', 'type': 'image/svg+xml', 'purpose': 'any'},
    ],
}
open(os.path.join(ROOT, 'manifest.webmanifest'), 'w', encoding='utf-8').write(
    json.dumps(manifest, indent=1, ensure_ascii=False) + '\n')

data = [{k: q[k] for k in ('n', 'slug', 'short', 'date', 'words')} for q in posts]
open(os.path.join(ROOT, 'posts.json'), 'w').write(json.dumps(data, indent=1, ensure_ascii=False))

# preview.js and nav.js fetch /previews.json and /posts.json with ?v=<content
# hash>, so a changed file always gets a new URL and no browser or service
# worker cache can serve a copy without the newest entries.
for js, jf in (('preview.js', 'previews.json'), ('nav.js', 'posts.json')):
    jv = hashlib.sha1(open(os.path.join(ROOT, jf), 'rb').read()).hexdigest()[:10]
    jp = os.path.join(ROOT, js)
    t = open(jp, encoding='utf-8').read()
    t2 = re.sub(r"'/%s(?:\?v=[0-9a-f]+)?'" % re.escape(jf), "'/%s?v=%s'" % (jf, jv), t)
    if t2 != t:
        open(jp, 'w', encoding='utf-8').write(t2)

# Scripts are referenced as /name.js?v=<content hash>, so vercel.json can cache
# them for a year and a changed file always gets a new URL.
ASSETS = ['theme.js', 'nav.js', 'preview.js', 'lightbox.js', 'embed-fit.js', 'highlight.js', 'outline.js', 'titlecopy.js', 'copyall.js']
ASSET_V = {a: hashlib.sha1(open(os.path.join(ROOT, a), 'rb').read()).hexdigest()[:10] for a in ASSETS}
ASSET_RE = re.compile(r'(src|href)="/(%s)(?:\?v=[0-9a-f]+)?"' % '|'.join(re.escape(a) for a in ASSETS))
html_files = [ip, os.path.join(gdir, 'index.html'), os.path.join(ROOT, '404.html'),
              os.path.join(off_dir, 'index.html')] + info_paths + [q['path'] for q in posts]
HIGHLIGHT_TAG = '  <script defer src="/highlight.js"></script>\n'
OUTLINE_TAG = '  <script defer src="/outline.js"></script>\n'
TITLECOPY_TAG = '  <script defer src="/titlecopy.js"></script>\n'
# Shared post chrome, in this order, in front of highlight.js. A new post
# skeleton may omit them (lightbox, previews, the theme toggle, nav, embeds).
POST_CHROME_SCRIPTS = [
    ('nav.js', True),
    ('theme.js', False),
    ('preview.js', True),
    ('lightbox.js', True),
    ('embed-fit.js', True),
]
for f in html_files:
    t = open(f, encoding='utf-8').read()
    if is_post_path(f):
        changed = False
        for name, defer in POST_CHROME_SCRIPTS:
            if ('/' + name) in t:
                continue
            tag = '  <script %ssrc="/%s"></script>\n' % ('defer ' if defer else '', name)
            if '/highlight.js' in t:
                t, n = re.subn(r'(\s*<script[^>]+src="/highlight\.js)', tag + r'\1', t, count=1)
                if not n:
                    t = t.replace('</body>', tag + '</body>', 1)
            else:
                t = t.replace('</body>', tag + '</body>', 1)
            changed = True
        if changed:
            open(f, 'w', encoding='utf-8').write(t)
    # every post gets highlight.js (copy link to highlight, #hl= landing)
    if is_post_path(f) and '/highlight.js' not in t:
        t = t.replace('</body>', HIGHLIGHT_TAG + '</body>', 1)
        open(f, 'w', encoding='utf-8').write(t)
    # posts with an outline get outline.js (sidebar / bottom sheet)
    if is_post_path(f) and 'class="toc"' in t and '/outline.js' not in t:
        t = t.replace('</body>', OUTLINE_TAG + '</body>', 1)
        open(f, 'w', encoding='utf-8').write(t)
    # every post gets titlecopy.js (copy link / title / plain text from the h1)
    if is_post_path(f) and '/titlecopy.js' not in t:
        t = t.replace('</body>', TITLECOPY_TAG + '</body>', 1)
        open(f, 'w', encoding='utf-8').write(t)
    t0 = t
    t = t.replace('<html lang="en">', '<html lang="en-GB">', 1)
    if t != t0:
        open(f, 'w', encoding='utf-8').write(t)
    t2 = ASSET_RE.sub(lambda m: '%s="/%s?v=%s"' % (m.group(1), m.group(2), ASSET_V[m.group(2)]), t)
    if t2 != t:
        open(f, 'w', encoding='utf-8').write(t2)
    ensure_social_newtab(f)
    # Homepage HTML defaults to gallery so a first visit (and no-JS) shows it
    # before the VIEW_HEAD script runs. That script still honours a saved
    # list or TL;DR preference, or ?view=list / ?view=tldr.
    if os.path.abspath(f) == os.path.abspath(ip):
        t = open(f, encoding='utf-8').read()
        t2, n = re.subn(r'<html lang="en-GB"(?: data-home-view="grid")?>',
                        '<html lang="en-GB" data-home-view="grid">', t, count=1)
        if n and t2 != t:
            open(f, 'w', encoding='utf-8').write(t2)

# Service worker: precache the offline page and the shared scripts; the cache
# version changes whenever any of them (or sw.js itself) changes.
sw_path = os.path.join(ROOT, 'sw.js')
sw = open(sw_path, encoding='utf-8').read()
precache = ['/offline/', '/manifest.webmanifest', icon_src('favicon.svg')] + ['/%s?v=%s' % (a, ASSET_V[a]) for a in ASSETS]
sw = re.sub(r"const PRECACHE = \[.*?\];", lambda _: 'const PRECACHE = %s;' % json.dumps(precache), sw, count=1, flags=re.S)
sw_body = re.sub(r"const VERSION = '[^']*';", "const VERSION = '';", sw, count=1)
ver = hashlib.sha1((sw_body + open(os.path.join(off_dir, 'index.html'), encoding='utf-8').read()
                    + json.dumps(manifest)).encode('utf-8')).hexdigest()[:10]
sw = re.sub(r"const VERSION = '[^']*';", "const VERSION = '%s';" % ver, sw, count=1)
open(sw_path, 'w', encoding='utf-8').write(sw)

print(json.dumps([{**{k: q[k] for k in ('n', 'slug', 'page_title', 'desc', 'modified')},
                   'topics': [x['slug'] for x in q['topics']]} for q in posts]
                 + [{'home_desc': home_desc, 'len': len(home_desc)}], ensure_ascii=False, indent=2))
