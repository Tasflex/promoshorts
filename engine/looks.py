"""Looks: whole visual styles a video can wear. The brand's colours stay; the look decides type, background,
cards, captions, scene transitions and the cover layout.

Templates stay the same for every look. They draw with brand colours (br.bg, br.ink, br.accent ...) and
br.box() for cards; the look changes what those mean.
"""
import math

import numpy as np
import skia

from . import core as k
from .core import SW, SH, smooth, txt

LOOKS = {
    'clean': dict(label='Clean', fonts={}, upper=(), radius=1.0, box='soft', caption='pill', motion='rise',
                  header='plain', cover='noise'),
    'bold': dict(label='Bold', fonts={'display': 'anton'}, upper=('display',), radius=0.45, box='solid',
                 caption='block', motion='punch', header='plain', cover='poster'),
    'dark': dict(label='Dark', fonts={'display': 'sans'}, upper=(), radius=0.8, box='glass', caption='neon',
                 motion='slide', header='dot', cover='noise'),
    'editorial': dict(label='Editorial', fonts={'display': 'dmserif'}, upper=(), radius=0.2, box='line',
                      caption='serif', motion='fade', header='masthead', cover='magazine'),
    'playful': dict(label='Playful', fonts={'display': 'lilita'}, upper=(), radius=1.1, box='sticker',
                    caption='sticker', motion='bounce', header='sticker', cover='stickers'),
}
DEFAULT = 'clean'

LOOK_DOCS = {
    'clean': 'calm and trustworthy: soft gradients, serif headings. Good for finance, health, B2B software, services.',
    'bold': 'loud and punchy: full-colour background, tall capital headings. Good for fitness, food, retail, events, offers.',
    'dark': 'sleek and techy: near-black background with glowing accents. Good for developer tools, AI, gaming, security, nightlife.',
    'editorial': 'premium and considered: paper texture, magazine-style serif. Good for fashion, beauty, hospitality, design, coaching, law.',
    'playful': 'friendly and fun: rounded type, stickers, bouncy motion. Good for kids, pets, education, creators, casual apps.',
}


def get(name):
    return LOOKS.get(name) or LOOKS[DEFAULT]


# ---------------------------------------------------------------- colour helpers

def _lin(c):
    c = c / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def rel_lum(h):
    r, g, b = k.rgb(h)
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def contrast(a, b):
    la, lb = sorted((rel_lum(a), rel_lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def readable(color, bg, target=3.0):
    """Push color towards black or white until it stands out on bg."""
    if contrast(color, bg) >= target:
        return color
    toward = '#FFFFFF' if rel_lum(bg) < 0.25 else '#000000'
    for i in range(1, 11):
        c = k.mix(color, toward, i / 10)
        if contrast(c, bg) >= target:
            return c
    return toward


def on(color):
    """Text colour that reads on a filled shape of this colour."""
    return '#FFFFFF' if contrast('#FFFFFF', color) >= contrast('#111111', color) else '#111111'


def colours(name, bg, ink, accent, accent2):
    """The look's palette, built from the brand's four colours."""
    if name == 'bold':
        base = accent
        text = on(base)
        for i in range(1, 8):   # nudge the background until the text is comfortably readable
            if contrast(text, base) >= 4.5:
                break
            base = k.mix(accent, '#000000' if text == '#FFFFFF' else '#FFFFFF', i * 0.06)
        hi = accent2 if contrast(accent2, base) >= 2.5 else ('#FFE14D' if text == '#FFFFFF' else '#111111')
        return dict(bg=base, ink=text, ink2=k.mix(text, base, 0.25), accent=hi,
                    accent2=readable(k.mix(hi, text, 0.35), base, 2.0),
                    card=k.mix(base, '#000000', 0.2) if text == '#FFFFFF' else k.mix(base, '#FFFFFF', 0.45))
    if name == 'dark':
        base = k.mix('#0B0D12', accent, 0.07)
        return dict(bg=base, ink='#F3F4F7', ink2='#9BA1AE', accent=readable(accent, base, 4.0),
                    accent2=readable(accent2, base, 4.0), card=k.mix(base, '#FFFFFF', 0.06))
    if name == 'editorial':
        base = '#F3EEE4' if rel_lum(bg) < 0.7 else k.mix(bg, '#F3EEE4', 0.7)
        text = ink if contrast(ink, base) >= 7 else '#1B1A17'
        return dict(bg=base, ink=text, ink2=k.mix(text, base, 0.38), accent=readable(accent, base, 3.0),
                    accent2=readable(accent2, base, 2.5), card=k.mix(base, '#FFFFFF', 0.55))
    if name == 'playful':
        base = k.mix(accent2, '#FFFFFF', 0.8)
        text = '#1A1A1A'
        return dict(bg=base, ink=text, ink2=k.mix(text, base, 0.35), accent=readable(accent, base, 3.0),
                    accent2=readable(accent2, base, 2.0), card='#FFFFFF')
    dark = k.luminance(bg) < 0.4
    return dict(bg=bg, ink=ink, ink2=k.mix(ink, bg, 0.35), accent=accent, accent2=accent2,
                card=k.mix(bg, '#FFFFFF', 0.85) if not dark else k.mix(bg, '#FFFFFF', 0.07))


# ---------------------------------------------------------------- cards

def box(br, x, y, w, h, r, alpha=1.0, color=None):
    """A card in the look's style."""
    if alpha <= 0:
        return
    style = br.look['box']
    r = r * br.look['radius']
    col = color or br.card
    if style == 'solid':
        k.rrect(x, y, w, h, r, col, alpha)
    elif style == 'glass':
        k.rrect(x, y, w, h, r, br.accent, 0.10 * alpha, blur=24)
        k.rrect(x, y, w, h, r, col, alpha)
        k.rrect(x, y, w, h, r, k.mix(br.accent, br.bg, 0.45), 0.7 * alpha, stroke=2)
    elif style == 'line':
        k.rrect(x, y, w, h, r, col, alpha)
        k.rrect(x, y, w, h, r, br.ink, 0.85 * alpha, stroke=2.5)
    elif style == 'sticker':
        k.rrect(x + 10, y + 12, w, h, r, br.ink, alpha)
        k.rrect(x, y, w, h, r, col, alpha)
        k.rrect(x, y, w, h, r, br.ink, alpha, stroke=5)
    else:
        k.card(x, y, w, h, r, col, alpha)


# ---------------------------------------------------------------- backgrounds

_grain = {}


def _grain_image():
    if 'img' not in _grain:
        rnd = np.random.RandomState(3)
        n = rnd.randint(0, 255, (270, 480), np.uint8)
        a = np.zeros((480, 270, 4), np.uint8)
        a[..., 0] = a[..., 1] = a[..., 2] = n.T
        a[..., 3] = 255
        _grain['img'] = skia.Image.fromarray(a)
    return _grain['img']


def background(canvas, br, gt):
    style = br.look_name
    canvas.clear(k.hexc(br.bg))
    if style == 'bold':
        for i, (cx, cy, s, sp) in enumerate([(SW * 0.85, 360, 520, 0.12), (SW * 0.1, 1560, 640, -0.09)]):
            canvas.save(); canvas.rotate(gt * sp * 60 + i * 25, cx, cy)
            k.rrect(cx - s / 2, cy - s / 2, s, s, s * 0.18, k.mix(br.bg, br.ink, 0.5), 0.08)
            canvas.restore()
    elif style == 'dark':
        for x in range(0, SW + 1, 90):
            k.line(x, 0, x, SH, br.accent, 1, 0.05)
        for y in range(-90 + int(gt * 20) % 90, SH + 1, 90):
            k.line(0, y, SW, y, br.accent, 1, 0.05)
        k.circle(SW * 0.8, 320 + 40 * math.sin(gt * 0.5), 360, br.accent, 0.20, blur=170)
        k.circle(SW * 0.15, 1550 + 40 * math.cos(gt * 0.4), 400, br.accent2, 0.14, blur=190)
    elif style == 'editorial':
        p = skia.Paint(Alphaf=0.05)
        p.setBlendMode(skia.BlendMode.kMultiply)
        canvas.drawImageRect(_grain_image(), skia.Rect.MakeWH(SW, SH), skia.SamplingOptions(skia.FilterMode.kNearest), p)
    elif style == 'playful':
        shapes = [(130, 260, 46, 0), (950, 220, 34, 1), (920, 1450, 52, 2), (110, 1380, 30, 3), (980, 820, 24, 0),
                  (70, 760, 22, 1)]
        for i, (x, y, r, c) in enumerate(shapes):
            yy = y + 14 * math.sin(gt * 1.6 + i)
            col = br.palette[c % 4]
            if i % 2:
                k.circle(x, yy, r, col, 0.55)
            else:
                canvas.save(); canvas.rotate(gt * 30 + i * 40, x, yy)
                k.rrect(x - r, yy - r, 2 * r, 2 * r, r * 0.35, col, 0.5)
                canvas.restore()
    else:
        p = skia.Paint()
        p.setShader(skia.GradientShader.MakeLinear([skia.Point(0, 0), skia.Point(0, SH)],
                                                   [k.hexc(k.mix(br.bg, '#FFFFFF', 0.4)), k.hexc(br.bg), k.hexc(br.bg2)],
                                                   [0, 0.55, 1]))
        canvas.drawRect(skia.Rect.MakeWH(SW, SH), p)
        k.circle(SW * 0.85, 300 + 40 * math.sin(gt * 0.5), 380, br.accent2, 0.10, blur=170)
        k.circle(SW * 0.1, 1500 + 40 * math.cos(gt * 0.4), 420, br.accent, 0.07, blur=190)


def header(br):
    """The small brand name at the top of most scenes."""
    style = br.look['header']
    name = br.name.upper()
    if style == 'dot':
        w = k.text_width(name, 28, 'sans', True)
        k.circle(SW / 2 - w / 2 - 26, 170, 9, br.accent, 1)
        txt(name, SW / 2 + 8, 170, 28, br.ink2, 1, kind='sans', bold=True)
    elif style == 'masthead':
        k.line(90, 132, SW - 90, 132, br.ink, 2, 0.8)
        k.line(90, 210, SW - 90, 210, br.ink, 2, 0.8)
        txt(br.name, SW / 2, 171, k.fit_size(br.name, 46, SW - 260, 'display'), br.ink, 1, kind='display')
    elif style == 'sticker':
        w = k.text_width(name, 30, 'sans', True) + 60
        k.C.save(); k.C.rotate(-3, SW / 2, 170)
        k.rrect(SW / 2 - w / 2 + 5, 170 - 30 + 6, w, 60, 30, br.ink, 1)
        k.rrect(SW / 2 - w / 2, 170 - 30, w, 60, 30, br.accent, 1)
        txt(name, SW / 2, 170, 30, on(br.accent), 1, kind='sans', bold=True)
        k.C.restore()
    else:
        txt(name, SW / 2, 170, 30, br.accent, 0.9, kind='sans', bold=True)


# ---------------------------------------------------------------- scene transitions

def _back_out(x):
    x = k.clamp(x)
    c = 1.7
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def enter(canvas, br, since_start, first, until_end, last):
    """Apply the look's scene transition. Returns the layer alpha; the caller restores the canvas."""
    m = br.look['motion']
    dur = {'punch': 0.18, 'fade': 0.45, 'bounce': 0.45, 'slide': 0.3}.get(m, 0.3)
    fin = 1.0 if first else smooth(since_start / dur)
    fout = 1.0 if last else 1 - smooth((0.25 - until_end) / 0.25)
    alpha = fin * fout
    canvas.saveLayerAlpha(None, int(255 * alpha))
    if m == 'punch':
        s = 1 + 0.12 * (1 - fin)
        canvas.translate(SW / 2, SH / 2); canvas.scale(s, s); canvas.translate(-SW / 2, -SH / 2)
    elif m == 'slide':
        canvas.translate(90 * (1 - fin) - 90 * (1 - fout), 0)
    elif m == 'bounce':
        s = 0.86 + 0.14 * (1.0 if first else _back_out(since_start / dur))
        canvas.translate(SW / 2, SH * 0.45); canvas.scale(s, s); canvas.translate(-SW / 2, -SH * 0.45)
    elif m == 'rise':
        canvas.translate(0, 60 * (1 - fin))
    return alpha


# ---------------------------------------------------------------- captions

def caption(br, words, pop, highlight, norm):
    style = br.look['caption']
    kind, bold, italic = 'sans', True, False
    if style == 'serif':
        kind, bold, italic = 'display', False, True
    upper = style == 'block'
    shown = [w.upper() if upper else w for w in words]
    size = 70 if style in ('block', 'serif') else 64
    gap = 18
    while size > 40 and sum(k.text_width(w, size, kind, bold, italic) for w in shown) + gap * len(shown) > SW - 180:
        size -= 4
    ws = [k.text_width(w, size, kind, bold, italic) for w in shown]
    tw = sum(ws) + gap * (len(shown) - 1)
    y = 1660 - 10 * (1 - pop)
    c = k.C
    if style == 'block':
        k.rrect(SW / 2 - tw / 2 - 34, y - size * 0.85, tw + 68, size * 1.7, 10, '#111111', 0.95 * pop)
        base, hi = '#FFFFFF', br.accent if contrast(br.accent, '#111111') >= 3 else '#FFE14D'
    elif style == 'neon':
        base, hi = '#FFFFFF', br.accent
    elif style == 'serif':
        k.line(SW / 2 - 60, y + size * 0.85, SW / 2 + 60, y + size * 0.85, br.accent, 4, pop)
        base, hi = br.ink, br.accent
    elif style == 'sticker':
        c.save(); c.rotate(-2, SW / 2, y)
        k.rrect(SW / 2 - tw / 2 - 36 + 8, y - size * 0.95 + 10, tw + 72, size * 1.9, 24, br.ink, pop)
        k.rrect(SW / 2 - tw / 2 - 36, y - size * 0.95, tw + 72, size * 1.9, 24, '#FFFFFF', pop)
        k.rrect(SW / 2 - tw / 2 - 36, y - size * 0.95, tw + 72, size * 1.9, 24, br.ink, pop, stroke=5)
        base, hi = br.ink, br.accent
    else:
        k.rrect(SW / 2 - tw / 2 - 40, y - size * 0.97, tw + 80, size * 1.94, size * 0.97, br.deep, 0.92 * pop)
        base, hi = br.light, br.accent2
    x = SW / 2 - tw / 2
    for w, wd in zip(shown, ws):
        col = hi if norm(w) in highlight else base
        if style == 'neon':
            _glow_text(w, x, y, size, col if col != base else br.accent, pop)
        txt(w, x, y, size, col, pop, kind=kind, bold=bold, italic=italic, align='l')
        x += wd + gap
    if style == 'sticker':
        c.restore()


def _glow_text(w, x, y, size, color, alpha):
    f = k.font('sans', size, True)
    base = y + f.getMetrics().fCapHeight / 2
    k.C.drawString(w, x, base, f, k.paint(color, 0.6 * alpha, blur=14))


def progress(br, gt, total):
    if br.look_name == 'editorial':
        k.line(90, SH - 60, SW - 90, SH - 60, br.ink2, 2, 0.4)
        k.line(90, SH - 60, 90 + (SW - 180) * gt / total, SH - 60, br.ink, 4, 1)
        return
    k.rrect(0, SH - 12, SW, 12, 0, br.bg2)
    k.rrect(0, SH - 12, SW * gt / total, 12, 0, br.accent)
