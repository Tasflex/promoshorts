"""Read a customer's website: copy, headings, calls to action, brand colours and logo.

User-supplied URLs are fetched server-side, so every request (including redirects) is checked
against private, loopback and link-local addresses to stop the scraper being pointed at internal hosts.
"""
import colorsys
import ipaddress
import os
import re
import socket
import urllib.parse
import urllib.request
from collections import Counter
from html.parser import HTMLParser

UA = 'Mozilla/5.0 (compatible; PromoShortsBot/0.1)'
MAX_BYTES = 3_000_000
EXTRA_PAGE_WORDS = ('pricing', 'features', 'product', 'about', 'programs', 'how-it-works', 'solutions', 'plans')


class UnsafeURL(ValueError):
    pass


def check_url(url):
    p = urllib.parse.urlparse(url)
    if p.scheme not in ('http', 'https') or not p.hostname:
        raise UnsafeURL('Only http(s) URLs are allowed')
    if os.environ.get('SCRAPE_ALLOW_PRIVATE') == '1':
        return
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == 'https' else 80))
    except socket.gaierror:
        raise UnsafeURL('Could not resolve %s' % p.hostname)
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            raise UnsafeURL('That address is not allowed')


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_SafeRedirect)


def fetch(url, binary=False):
    check_url(url)
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': '*/*'})
    with _opener.open(req, timeout=15) as r:
        data = r.read(MAX_BYTES + 1)
        final = r.geturl()
        ctype = r.headers.get('Content-Type', '')
    if len(data) > MAX_BYTES:
        data = data[:MAX_BYTES]
    if binary:
        return data, final, ctype
    m = re.search(r'charset=([\w-]+)', ctype)
    return data.decode(m.group(1) if m else 'utf-8', errors='replace'), final, ctype


class _Page(HTMLParser):
    BLOCK = {'p', 'li', 'h1', 'h2', 'h3', 'h4', 'a', 'button', 'span', 'div', 'td', 'figcaption', 'blockquote', 'label', 'strong', 'em', 'small'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ''
        self.meta = {}
        self.icons = []
        self.styles = []
        self.inline_css = []
        self.links = []
        self.headings = []   # (level, text)
        self.texts = []      # (tag, text)
        self.ctas = []
        self._stack = []
        self._buf = {}
        self._skip = 0
        self._in_title = False
        self._in_style = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ('script', 'noscript', 'svg', 'template'):
            self._skip += 1
        if tag == 'title' and not self._skip and not self.title:   # not <svg><title>
            self._in_title = True
        if tag == 'style':
            self._in_style = True
        if tag == 'meta':
            key = (a.get('property') or a.get('name') or '').lower()
            if key and a.get('content'):
                self.meta[key] = a['content']
        if tag == 'link':
            rel = (a.get('rel') or '').lower()
            if 'icon' in rel and a.get('href'):
                self.icons.append((rel, a['href'], a.get('type') or '', a.get('sizes') or ''))
            if 'stylesheet' in rel and a.get('href'):
                self.styles.append(a['href'])
        if tag == 'a' and a.get('href'):
            self.links.append(a['href'])
        if tag in self.BLOCK:
            self._stack.append(tag)
            self._buf[len(self._stack)] = []
        if a.get('style'):
            self.inline_css.append(a['style'])

    def handle_endtag(self, tag):
        if tag in ('script', 'noscript', 'svg', 'template') and self._skip:
            self._skip -= 1
        if tag == 'title':
            self._in_title = False
        if tag == 'style':
            self._in_style = False
        if tag in self.BLOCK and self._stack and tag in self._stack:
            while self._stack:
                depth = len(self._stack)
                t = self._stack.pop()
                text = ' '.join(' '.join(self._buf.pop(depth, [])).split())
                if text:
                    if self._stack:
                        self._buf.setdefault(len(self._stack), []).append(text)
                    if t in ('h1', 'h2', 'h3', 'h4'):
                        self.headings.append((int(t[1]), text))
                    elif t in ('a', 'button') and 2 <= len(text.split()) <= 6:
                        self.ctas.append(text)
                    elif t in ('p', 'li', 'blockquote', 'figcaption', 'td'):
                        self.texts.append((t, text))
                if t == tag:
                    break

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif self._in_style:
            self.inline_css.append(data)
        elif not self._skip and self._stack:
            self._buf.setdefault(len(self._stack), []).append(data)


def _dedupe(seq, key=lambda s: s.lower()):
    seen, out = set(), []
    for s in seq:
        kk = key(s)
        if kk not in seen:
            seen.add(kk); out.append(s)
    return out


def parse(html):
    p = _Page()
    try:
        p.feed(html)
    except Exception:
        pass
    return p


# ---------------------------------------------------------------- colours

HEX = re.compile(r'#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b')
VAR = re.compile(r'--([\w-]+)\s*:\s*(#[0-9a-fA-F]{3,6})\b')


def _norm_hex(h):
    h = h.lstrip('#')
    if len(h) == 3:
        h = ''.join(c * 2 for c in h)
    return '#' + h.upper()


def _hls(h):
    r, g, b = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return colorsys.rgb_to_hls(r, g, b)


def _lum(h):
    r, g, b = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def pick_colors(css, logo_svg=''):
    """Choose bg / ink / accent / accent2 from CSS custom properties, the logo, then raw frequency."""
    first_vars = {}
    for name, val in VAR.findall(css):
        first_vars.setdefault(name.lower(), _norm_hex(val))  # first declaration = default theme
    def var(*names):
        for n in names:
            for k, v in first_vars.items():
                if k == n:
                    return v
        return None
    counts = Counter(_norm_hex('#' + h) for h in HEX.findall(css))
    logo_cols = [_norm_hex('#' + h) for h in HEX.findall(logo_svg)]
    sat = lambda h: _hls(h)[2] > 0.35 and 0.18 < _lum(h) < 0.8
    bg = var('bg', 'background', 'color-bg', 'bg-color', 'surface', 'paper')
    ink = var('ink', 'text', 'fg', 'foreground', 'color-text', 'text-color')
    accent = var('accent', 'primary', 'brand', 'color-primary', 'color-accent')
    if not bg:
        lights = [h for h, _ in counts.most_common() if _lum(h) > 0.85]
        bg = lights[0] if lights else '#FFFFFF'
    if not ink:
        darks = [h for h, _ in counts.most_common() if _lum(h) < 0.25]
        ink = darks[0] if darks else '#111111'
    sats = [h for h in logo_cols if sat(h)] + [h for h, _ in counts.most_common() if sat(h)]
    if not accent:
        accent = sats[0] if sats else '#3B6EF5'
    accent2 = var('accent-2', 'accent2', 'secondary', 'color-secondary')
    if not accent2:
        ah = _hls(accent)[0]
        others = [h for h in sats if abs(_hls(h)[0] - ah) > 0.03 or abs(_lum(h) - _lum(accent)) > 0.15]
        accent2 = others[0] if others else None
    if not accent2:
        hh, ll, ss = _hls(accent)
        r, g, b = colorsys.hls_to_rgb((hh + 0.08) % 1, min(0.7, ll + 0.15), ss)
        accent2 = '#%02X%02X%02X' % (int(r * 255), int(g * 255), int(b * 255))
    if _lum(bg) < 0.4 and _lum(ink) < 0.4:   # dark-first site: swap so text stays readable
        bg, ink = ink, bg
    return dict(bg=bg, ink=ink, accent=accent, accent2=accent2)


# ---------------------------------------------------------------- main entry

def apply_rendered_colors(colors, seen):
    """Prefer the colours the browser saw on the page over guesses from the CSS text."""
    out = dict(colors)
    ok = lambda h: isinstance(h, str) and re.match(r'^#[0-9A-F]{6}$', h)
    bg, ink = seen.get('bg'), seen.get('ink')
    if ok(bg):
        out['bg'] = bg
    if ok(ink) and abs(_lum(ink) - _lum(out['bg'])) > 0.4:
        out['ink'] = ink
    elif abs(_lum(out['ink']) - _lum(out['bg'])) < 0.4:
        out['ink'] = '#111111' if _lum(out['bg']) > 0.5 else '#FFFFFF'
    for b in seen.get('buttons') or []:   # first saturated filled button = the brand accent
        if ok(b) and _hls(b)[2] > 0.35 and abs(_lum(b) - _lum(out['bg'])) > 0.1:
            if b != out['accent']:
                out['accent2'] = out['accent'] if abs(_hls(out['accent'])[0] - _hls(b)[0]) > 0.03 else out['accent2']
                out['accent'] = b
            break
    if _lum(out['bg']) < 0.4 and _lum(out['ink']) < 0.4:
        out['bg'], out['ink'] = out['ink'], out['bg']
    return out


def normalize(url):
    return url if re.match(r'^https?://', url) else 'https://' + url


def word_count(site):
    return sum(len(t.split()) for t in site['headings'] + site['texts'])


def thin(site):
    """True when the plain HTML had almost nothing to read: a JS-built page or a redirect stub."""
    return word_count(site) < 80 or bool(re.search(r'redirect', site['title'], re.I))


def scrape(url, asset_dir, html=None, final=None):
    """Return a dict describing the site, and save its logo under asset_dir.

    Pass html/final to read an already-rendered page (from the browser) instead of downloading it."""
    url = normalize(url)
    if html is None:
        html, final, _ = fetch(url)
    else:
        final = final or url
        check_url(final)
    page = parse(html)
    base = final
    host = urllib.parse.urlparse(final).hostname

    pages = []
    extra = []
    for href in page.links:
        u = urllib.parse.urljoin(base, href.split('#')[0])
        pu = urllib.parse.urlparse(u)
        if pu.hostname == host and any(w in pu.path.lower() for w in EXTRA_PAGE_WORDS) and u not in extra:
            extra.append(u)
    for u in extra[:3]:
        try:
            h2, f2, _ = fetch(u)
            p2 = parse(h2)
            pages.append(dict(url=f2, title=' '.join(p2.title.split()),
                              headings=_dedupe([t for _, t in p2.headings])[:25],
                              texts=_dedupe([t for _, t in p2.texts if len(t) > 3])[:60],
                              ctas=_dedupe(p2.ctas)[:10]))
        except Exception:
            continue

    css = '\n'.join(page.inline_css)
    for href in page.styles[:3]:
        try:
            c, _, _ = fetch(urllib.parse.urljoin(base, href))
            css += '\n' + c
        except Exception:
            continue

    os.makedirs(asset_dir, exist_ok=True)
    logo_path, logo_svg = None, ''
    icons = sorted(page.icons, key=lambda i: (0 if (i[1].lower().split('?')[0].endswith('.svg') or 'svg' in i[2]) else
                                              1 if 'apple' in i[0] else 2))
    for rel, href, typ, _ in icons + [('icon', '/favicon.svg', 'image/svg+xml', ''), ('apple', '/apple-touch-icon.png', '', '')]:
        try:
            data, f, ctype = fetch(urllib.parse.urljoin(base, href), binary=True)
        except Exception:
            continue
        if 'svg' in ctype or f.lower().split('?')[0].endswith('.svg') or data.lstrip()[:5] in (b'<svg ', b'<?xml'):
            if b'<svg' not in data[:2000] or re.search(rb'<script|on\w+\s*=', data, re.I):
                continue   # only plain SVGs
            logo_path = os.path.join(asset_dir, 'logo.svg')
            logo_svg = data.decode('utf-8', 'replace')
        elif data[:8] == b'\x89PNG\r\n\x1a\n':
            logo_path = os.path.join(asset_dir, 'logo.png')
        else:
            continue
        with open(logo_path, 'wb') as fh:
            fh.write(data)
        break

    m = page.meta
    name = m.get('og:site_name') or re.split(r'\s[|:\-–—]\s', ' '.join(page.title.split()))[0] or host
    return dict(
        url=final, host=host, name=name.strip(), title=' '.join(page.title.split()),
        description=m.get('description') or m.get('og:description') or '',
        headings=_dedupe([t for _, t in page.headings])[:30],
        texts=_dedupe([t for _, t in page.texts if len(t) > 3])[:80],
        ctas=_dedupe(page.ctas)[:12],
        pages=pages,
        colors=pick_colors(css, logo_svg),
        logo=logo_path,
    )


def as_prompt_text(site, limit=24000):
    """Flatten a scrape into plain text for the planner."""
    parts = ['URL: ' + site['url'], 'Site name: ' + site['name'], 'Page title: ' + site['title'],
             'Meta description: ' + site['description'], '', '## Homepage headings', *site['headings'],
             '', '## Homepage copy', *site['texts'], '', '## Buttons / links', *site['ctas']]
    for p in site['pages']:
        parts += ['', '## Page: ' + p['url'], *p['headings'], *p['texts'], *p['ctas']]
    out = '\n'.join(parts)
    return out[:limit]
