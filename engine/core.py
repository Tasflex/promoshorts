"""Drawing primitives on top of Skia: colours, easing, text with a 'write' effect, shapes.

Adapted from the Rust Explained renderer. Everything draws onto the module-level canvas C,
set with set_canvas(), in a 1080x1920 vertical coordinate space.
"""
import functools
import math
import os
import threading

import skia

SW, SH, FPS = 1080, 1920, 30
_tl = threading.local()


class _CanvasProxy:
    """Per-thread current canvas, so previews and renders on different threads never share one."""
    def __getattr__(self, name):
        return getattr(_tl.canvas, name)


C = _CanvasProxy()


def set_canvas(c):
    _tl.canvas = c


# ---------------------------------------------------------------- colour + easing

def hexc(h, a=1.0):
    h = h.lstrip('#')
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return skia.ColorSetARGB(int(max(0, min(1, a)) * 255), r, g, b)


def rgb(h):
    h = h.lstrip('#')
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def mix(c1, c2, t):
    a, b = rgb(c1), rgb(c2)
    t = clamp(t)
    return '#' + ''.join('%02X' % int(x + (y - x) * t) for x, y in zip(a, b))


def luminance(h):
    r, g, b = [v / 255 for v in rgb(h)]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def smooth(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


# ---------------------------------------------------------------- paint + shapes

def paint(color='#FFFFFF', alpha=1.0, stroke=None, blur=None):
    p = skia.Paint(AntiAlias=True, Color=hexc(color, alpha))
    if stroke is not None:
        p.setStyle(skia.Paint.kStroke_Style)
        p.setStrokeWidth(stroke)
        p.setStrokeCap(skia.Paint.kRound_Cap)
        p.setStrokeJoin(skia.Paint.kRound_Join)
    if blur:
        p.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, blur))
    return p


def rrect(x, y, w, h, r, color, alpha=1.0, stroke=None, blur=None):
    if alpha <= 0:
        return
    C.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, h), r, r),
                paint(color, alpha, stroke=stroke, blur=blur))


def card(x, y, w, h, r=36, color='#FFFFFF', alpha=1.0, shadow='#000000'):
    rrect(x, y + 18, w, h, r, shadow, 0.14 * alpha, blur=28)
    rrect(x, y, w, h, r, color, alpha)


def circle(x, y, r, color, alpha=1.0, stroke=None, blur=None):
    if alpha > 0:
        C.drawCircle(x, y, r, paint(color, alpha, stroke=stroke, blur=blur))


def line(x1, y1, x2, y2, color, width=4, alpha=1.0):
    if alpha > 0:
        C.drawLine(x1, y1, x2, y2, paint(color, alpha, stroke=width))


def check(cx, cy, s, color, alpha):
    p = skia.Path()
    p.moveTo(cx - 0.45 * s, cy); p.lineTo(cx - 0.1 * s, cy + 0.38 * s); p.lineTo(cx + 0.5 * s, cy - 0.38 * s)
    C.drawPath(p, paint(color, alpha, stroke=max(3, s * 0.2)))


def gradient_fill(x0, y0, x1, y1, c0, c1, alpha=1.0):
    p = skia.Paint(AntiAlias=True)
    p.setShader(skia.GradientShader.MakeLinear([skia.Point(x0, y0), skia.Point(x1, y1)],
                                               [hexc(c0, alpha), hexc(c1, alpha)]))
    return p


# ---------------------------------------------------------------- text

# First installed family wins: macOS fonts first, then free fonts available on Linux
# (Ubuntu: apt install fonts-inter fonts-noto-core fonts-dejavu-core). Override with FONT_DISPLAY / FONT_SANS / FONT_MONO.
FONT_CANDIDATES = {
    'display': ['Georgia', 'Noto Serif', 'DejaVu Serif'],
    'sans': ['Avenir Next', 'Inter', 'Noto Sans', 'DejaVu Sans'],
    'mono': ['Menlo', 'DejaVu Sans Mono', 'Noto Sans Mono'],
}


# Fonts shipped with the engine (SIL Open Font License, see engine/fonts/OFL-*.txt), so the looks render the
# same everywhere. Each has one weight; italic uses the italic file when there is one, otherwise a slant.
FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fonts')
FONT_FILES = {
    'anton': {'regular': 'Anton-Regular.ttf'},
    'dmserif': {'regular': 'DMSerifDisplay-Regular.ttf', 'italic': 'DMSerifDisplay-Italic.ttf'},
    'lilita': {'regular': 'LilitaOne-Regular.ttf'},
}


def set_look_fonts(fontmap=None, upper=()):
    """Per thread: map template font kinds ('display', 'sans') to other kinds, and kinds drawn in capitals."""
    _tl.fontmap = dict(fontmap or {})
    _tl.upper = frozenset(upper or ())


def _resolve(kind):
    return (getattr(_tl, 'fontmap', None) or {}).get(kind, kind)


def shape(s, kind):
    """The text as it is drawn: some looks set headings in capitals."""
    return s.upper() if kind in (getattr(_tl, 'upper', None) or ()) else s


@functools.lru_cache(maxsize=None)
def family(kind):
    names = FONT_CANDIDATES.get(kind, [kind])
    env = os.environ.get('FONT_' + kind.upper())
    if env:
        names = [env] + names
    for name in names:
        tf = skia.Typeface(name)
        if tf is not None and tf.getFamilyName().lower() == name.lower():
            return name
    return names[-1]


@functools.lru_cache(maxsize=None)
def _file_typeface(kind, italic):
    files = FONT_FILES[kind]
    path = os.path.join(FONT_DIR, files['italic' if italic and 'italic' in files else 'regular'])
    return skia.Typeface.MakeFromFile(path)


def font(kind='sans', size=48, bold=False, italic=False):
    return _font(_resolve(kind), size, bold, italic)


@functools.lru_cache(maxsize=512)
def _font(kind, size, bold, italic):
    if kind in FONT_FILES:
        tf = _file_typeface(kind, italic)
        f = skia.Font(tf, size)
        if italic and 'italic' not in FONT_FILES[kind]:
            f.setSkewX(-0.18)
    else:
        st = (skia.FontStyle.BoldItalic() if bold and italic else skia.FontStyle.Bold() if bold
              else skia.FontStyle.Italic() if italic else skia.FontStyle.Normal())
        f = skia.Font(skia.Typeface(family(kind), st), size)
    f.setSubpixel(True)
    f.setEdging(skia.Font.Edging.kAntiAlias)
    return f


def text_width(s, size=48, kind='sans', bold=False, italic=False):
    return font(kind, size, bold, italic).measureText(shape(s, kind))


@functools.lru_cache(maxsize=2048)
def _glyph_paths(s, kind, size, bold, italic):
    f = _font(kind, size, bold, italic)
    glyphs = f.textToGlyphs(s)
    out = []
    for g, p in zip(glyphs, f.getPos(glyphs)):
        gp = f.getPath(g)
        if gp is None or gp.countPoints() == 0:
            continue
        gp = skia.Path(gp)
        gp.offset(p.x(), p.y())
        out.append(gp)
    return out


def txt(s, x, y, size=48, color='#FFFFFF', alpha=1.0, kind='sans', bold=False, italic=False,
        align='c', write=None, typing=None):
    """Text vertically centred on y. write: 0..1 outline-then-fill effect. typing: 0..1 characters."""
    if alpha <= 0 or not s:
        return
    s = shape(s, kind)
    f = font(kind, size, bold, italic)
    full_w = f.measureText(s)
    if typing is not None:
        s = s[:int(round(clamp(typing) * len(s)))]
        if not s:
            return
    x0 = x - full_w / 2 if align == 'c' else (x - full_w if align == 'r' else x)
    base = y + f.getMetrics().fCapHeight / 2
    if write is None or write >= 1:
        C.drawString(s, x0, base, f, paint(color, alpha))
        return
    if write <= 0:
        return
    paths = _glyph_paths(s, _resolve(kind), size, bold, italic)
    lag = 0.25
    total = 1 + (len(paths) - 1) * lag
    C.save(); C.translate(x0, base)
    sw = max(1.2, size / 36)
    for i, gp in enumerate(paths):
        lp = clamp(write * total - i * lag)
        if lp <= 0:
            break
        fill_a = clamp((lp - 0.45) / 0.55)
        if fill_a > 0:
            C.drawPath(gp, paint(color, alpha * fill_a))
        if fill_a < 1:
            p = paint(color, alpha * (1 - fill_a), stroke=sw)
            trace = clamp(lp * 1.6)
            if trace < 1:
                pe = skia.TrimPathEffect.Make(0, trace)
                if pe is None:
                    continue
                p.setPathEffect(pe)
            C.drawPath(gp, p)
    C.restore()


def wrap(s, size, maxw, kind='sans', bold=True, italic=False):
    lines, cur = [], ''
    for w in s.split():
        test = (cur + ' ' + w).strip()
        if text_width(test, size, kind, bold, italic) > maxw and cur:
            lines.append(cur); cur = w
        else:
            cur = test
    return lines + [cur] if cur else lines


def fit_size(s, size, maxw, kind='sans', bold=True, italic=False, minimum=24):
    while size > minimum and text_width(s, size, kind, bold, italic) > maxw:
        size -= 2
    return size


def _fit_lines(s, size, maxw, kind, bold, italic, max_lines):
    lines = wrap(s, size, maxw, kind, bold, italic)
    while len(lines) > max_lines and size > 28:
        size -= 4
        lines = wrap(s, size, maxw, kind, bold, italic)
    return lines, size


def para_height(s, size, maxw, kind='sans', bold=True, italic=False, lh=1.25, max_lines=4):
    """Height para() would use for this text, without drawing it."""
    lines, size = _fit_lines(s, size, maxw, kind, bold, italic, max_lines)
    return len(lines) * size * lh


def para(s, x, y, size, color, alpha, maxw, kind='sans', bold=True, italic=False, lh=1.25,
         align='c', write=None, max_lines=4):
    """Wrapped text block centred vertically on y. Shrinks to fit max_lines."""
    lines, size = _fit_lines(s, size, maxw, kind, bold, italic, max_lines)
    y0 = y - (len(lines) - 1) * size * lh / 2
    for i, ln in enumerate(lines):
        w = None if write is None else clamp(write * len(lines) - i)
        txt(ln, x, y0 + i * size * lh, size, color, alpha, kind, bold, italic, align=align, write=w)
    return len(lines) * size * lh


def chip(label, x, y, color, alpha, size=40, fill_a=0.14, text_color=None):
    w = text_width(label, size, 'sans', True) + 56
    rrect(x - w / 2, y - size * 0.95, w, size * 1.9, size * 0.95, color, fill_a * alpha)
    txt(label, x, y, size, text_color or color, alpha, kind='sans', bold=True)
    return w


def wave_line(y, x0, x1, t, jitter, amp_px, color, alpha, width=7):
    """A voice-like line: jitter 1 = nervous/jagged, 0 = calm sine."""
    if alpha <= 0:
        return
    p = skia.Path()
    n = 90
    for i in range(n + 1):
        u = i / n
        env = math.sin(math.pi * u)
        calm = math.sin(u * 14 + t * 5)
        nerv = math.sin(u * 61 + t * 23) * 0.6 + math.sin(u * 137 - t * 31) * 0.4
        v = env * amp_px * ((1 - jitter) * calm + jitter * nerv * 1.4)
        (p.moveTo if i == 0 else p.lineTo)(x0 + (x1 - x0) * u, y + v)
    C.drawPath(p, paint(color, alpha, stroke=width))
