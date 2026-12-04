"""Scene templates. The AI planner never writes code: it picks a template and fills its fields.

Every template is draw(t, T, amp, beat, brand) in 1080x1920 space, where t is seconds since the
narration line started, T is the scene length, amp is the live voice loudness 0..1.
Beat fields (all optional): title, subtitle, items[list of str], picks[list of int],
score (0-100), bars[list of {label, value 0..1}], icon ('check'|'lock'|'shield').
"""
import math
import re

import skia

from . import core as k
from .core import SW, smooth, clamp, txt

MAXW = SW - 200


def _items(b, n):
    return [s for s in (b.get('items') or []) if s][:n]


# ---------------------------------------------------------------- 1. problem hook

def problem_hook(t, T, amp, b, br):
    title = b.get('title') or 'Still doing it the hard way?'
    sub = b.get('subtitle') or ''
    h = k.para(title, SW / 2, 560, 112, br.ink, 1, MAXW, kind='display', bold=True, write=smooth(t / 1.0), max_lines=3)
    if sub:
        sh = k.para_height(sub, 116, MAXW, kind='display', bold=True, italic=True, max_lines=2)
        k.para(sub, SW / 2, 560 + h / 2 + 10 + sh / 2, 116, br.accent, 1, MAXW, kind='display', bold=True, italic=True,
               write=smooth((t - 0.5) / 0.9), max_lines=2)
    calm = smooth((t - 0.55 * T) / 1.0)
    k.wave_line(1080, 120, SW - 120, t, 1 - calm, 90 * (0.5 + amp), k.mix(br.ink2, br.accent, calm), smooth((t - 0.6) / 0.5))
    items = _items(b, 1)
    if items:
        k.chip(items[0], SW / 2, 1270, br.accent, smooth((t - 0.6 * T) / 0.5), 44)


# ---------------------------------------------------------------- 2. brand intro

def brand_intro(t, T, amp, b, br):
    a = smooth(t / 0.5)
    for i in range(3):
        ph = (t * 0.6 + i / 3) % 1
        k.circle(SW / 2, 620, 150 + ph * 200, br.accent, 0.22 * (1 - ph) * a, stroke=4)
    br.draw_logo(SW / 2, 620, 230, a)
    name = b.get('title') or br.name
    txt(name, SW / 2, 880, k.fit_size(name, 104, MAXW, 'display'), br.ink, 1, kind='display', bold=True,
        write=smooth((t - 0.2) / 0.9))
    sub = b.get('subtitle') or br.tagline
    if sub:
        k.para(sub.upper() if len(sub) < 40 else sub, SW / 2, 990, 36 if len(sub) < 40 else 44, br.accent,
               smooth((t - 0.6) / 0.5), MAXW, max_lines=2)
    for i, s in enumerate(_items(b, 3)):
        k.chip(s, SW / 2, 1160 + i * 110, br.palette[i % 4], smooth((t - 1.0 - i * 0.3) / 0.4), 40)


# ---------------------------------------------------------------- 3. pick list (options light up as spoken)

def pick_list(t, T, amp, b, br):
    title = b.get('title') or ''
    if title:
        txt(title, SW / 2, 380, k.fit_size(title, 90, MAXW, 'display'), br.ink, 1, kind='display', bold=True,
            write=smooth(t / 0.8))
    items = _items(b, 10)
    if not items:
        return
    picks = [p for p in (b.get('picks') or []) if 0 <= p < len(items)][:4]
    two = len(items) > 5
    cols = 2 if two else 1
    cw = (SW - 180 - 20 * (cols - 1)) / cols
    rows = math.ceil(len(items) / cols)
    ch = min(150, (1380 - 500) / rows - 22)
    for i, name in enumerate(items):
        x = 90 + (i % cols) * (cw + 20); y = 500 + (i // cols) * (ch + 22)
        a = smooth((t - 0.2 - i * 0.07) / 0.35)
        on = 0.0
        if i in picks:
            at = (0.3 + 0.55 * (picks.index(i) + 1) / (len(picks) + 1)) * T
            on = smooth((t - at) / 0.3)
        lift = -10 * on
        br.box(x, y + lift, cw, ch, 28, a)
        if on > 0:
            k.rrect(x, y + lift, cw, ch, br.r(28), br.accent, on * a, stroke=6)
            k.rrect(x, y + lift, cw, ch, br.r(28), br.accent2, 0.12 * on * a)
        cy = y + lift + ch / 2
        k.circle(x + 50, cy, 18, k.mix(br.bg2, br.accent, on), a)
        if on > 0:
            k.check(x + 50, cy, 20, br.on(br.accent), on * a)
        size = k.fit_size(name, 36 if two else 44, cw - 120)
        txt(name, x + 88, cy, size, br.ink if on < 0.5 else br.accent, a, kind='sans', bold=True, align='l')


# ---------------------------------------------------------------- 4. score / results card

def score_card(t, T, amp, b, br):
    a = smooth(t / 0.4)
    br.box(90, 300, SW - 180, 1150, 44, a)
    txt((b.get('title') or 'YOUR RESULT').upper(), SW / 2, 380, 30, br.ink2, a, kind='sans', bold=True)
    score = max(0, min(100, int(b.get('score') or 0)))
    cx, cy, r = SW / 2, 600, 165
    k.circle(cx, cy, r, br.bg2, a, stroke=30)
    prog = smooth((t - 0.1) / 1.2) * score / 100
    pt = k.paint(br.accent, a, stroke=30)
    pt.setShader(skia.GradientShader.MakeSweep(cx, cy, [k.hexc(br.accent2, a), k.hexc(br.accent, a), k.hexc(br.accent2, a)]))
    k.C.save(); k.C.rotate(-90, cx, cy)
    k.C.drawArc(skia.Rect.MakeXYWH(cx - r, cy - r, 2 * r, 2 * r), 0, 360 * prog, False, pt)
    k.C.restore()
    if score:
        txt(str(int(round(prog * 100))), cx, cy - 34, 120, br.ink, a, kind='display', bold=True)
    if b.get('subtitle'):
        txt(b['subtitle'], cx, cy + 72, 38, br.accent, smooth((t - 1.1) / 0.4) * a, kind='sans', bold=True)
    chips = _items(b, 3)
    for i, lab in enumerate(chips):
        n = len(chips)
        k.chip(lab, SW / 2 + (i - (n - 1) / 2) * 290, 860, br.palette[i % 4], smooth((t - 0.3 - i * 0.15) / 0.35) * a, 36)
    for i, bar in enumerate((b.get('bars') or [])[:6]):
        y = 975 + i * 74
        v = clamp(float(bar.get('value') or 0))
        ba = smooth((t - 0.6 - i * 0.1) / 0.35) * a
        txt(bar.get('label') or '', 150, y, k.fit_size(bar.get('label') or '', 34, 390), br.ink, ba, kind='sans', bold=True, align='l')
        k.rrect(560, y - 12, 370, 24, 12, br.bg2, ba)
        k.rrect(560, y - 12, 370 * v * smooth((t - 0.7 - i * 0.1) / 0.6), 24, 12, br.accent if v > .8 else br.accent2, ba)


# ---------------------------------------------------------------- 5. numbered steps

def steps(t, T, amp, b, br):
    title = b.get('title') or ''
    if title:
        txt(title, SW / 2, 380, k.fit_size(title, 90, MAXW, 'display'), br.ink, 1, kind='display', bold=True,
            write=smooth(t / 0.8))
    items = _items(b, 4)
    for i, s in enumerate(items):
        name, _, sub = s.partition(' - ') if ' - ' in s else s.partition(': ')
        y = 500 + i * 230
        a = smooth((t - 0.3 - i * (0.7 * T / max(1, len(items)))) / 0.4)
        br.box(90, y, SW - 180, 200, 32, a)
        k.circle(185, y + 100, 52, br.palette[i % 4], a)
        txt(str(i + 1), 185, y + 100, 52, br.on(br.palette[i % 4]), a, kind='display', bold=True)
        if sub:
            txt(name, 270, y + 72, k.fit_size(name, 44, SW - 420), br.ink, a, kind='sans', bold=True, align='l')
            k.para(sub, 270, y + 135, 32, br.ink2, a, SW - 420, bold=False, align='l', max_lines=2, lh=1.2)
        else:
            k.para(name, 270, y + 100, 42, br.ink, a, SW - 420, align='l', max_lines=2)


# ---------------------------------------------------------------- 6. checklist with an icon

def _lock(cx, cy, s, closed, alpha, br):
    lift = (1 - closed) * 0.45 * s
    sh = skia.Path()
    sh.moveTo(cx - 0.42 * s, cy - 0.05 * s - lift)
    sh.lineTo(cx - 0.42 * s, cy - 0.45 * s - lift)
    sh.arcTo(skia.Rect.MakeXYWH(cx - 0.42 * s, cy - 0.87 * s - lift, 0.84 * s, 0.84 * s), 180, 180, False)
    sh.lineTo(cx + 0.42 * s, cy - 0.05 * s - lift * (0.3 + 0.7 * closed))
    k.C.drawPath(sh, k.paint(br.ink2, alpha, stroke=0.16 * s))
    k.C.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(cx - 0.62 * s, cy - 0.12 * s, 1.24 * s, 0.98 * s), 0.18 * s, 0.18 * s),
                  k.gradient_fill(cx, cy + 0.8 * s, cx, cy - 0.1 * s, br.accent, br.accent2, alpha))
    k.circle(cx, cy + 0.3 * s, 0.11 * s, br.on(br.accent), alpha)
    k.rrect(cx - 0.045 * s, cy + 0.32 * s, 0.09 * s, 0.24 * s, 0.04 * s, br.on(br.accent), alpha)


def _shield(cx, cy, s, prog, alpha, br):
    p = skia.Path()
    p.moveTo(cx, cy - 0.6 * s)
    p.cubicTo(cx + 0.3 * s, cy - 0.45 * s, cx + 0.5 * s, cy - 0.45 * s, cx + 0.55 * s, cy - 0.45 * s)
    p.cubicTo(cx + 0.55 * s, cy + 0.1 * s, cx + 0.4 * s, cy + 0.45 * s, cx, cy + 0.65 * s)
    p.cubicTo(cx - 0.4 * s, cy + 0.45 * s, cx - 0.55 * s, cy + 0.1 * s, cx - 0.55 * s, cy - 0.45 * s)
    p.cubicTo(cx - 0.5 * s, cy - 0.45 * s, cx - 0.3 * s, cy - 0.45 * s, cx, cy - 0.6 * s)
    k.C.drawPath(p, k.gradient_fill(cx, cy + 0.6 * s, cx, cy - 0.6 * s, br.accent, br.accent2, alpha))
    k.check(cx, cy, 0.4 * s, br.on(br.accent), alpha * prog)


def checklist(t, T, amp, b, br):
    icon = b.get('icon') or 'check'
    prog = smooth((t - 0.5) / 0.5)
    k.circle(SW / 2, 640, 260, br.accent2, 0.18 * smooth((t - 0.9) / 0.4), blur=80)
    a0 = smooth(t / 0.4)
    if icon == 'lock':
        _lock(SW / 2, 640, 300, prog, a0, br)
    elif icon == 'shield':
        _shield(SW / 2, 640, 330, prog, a0, br)
    else:
        k.circle(SW / 2, 640, 170, br.accent, a0)
        k.check(SW / 2, 640, 150 * max(0.01, prog), br.on(br.accent), a0)
    title = b.get('title') or ''
    if title:
        txt(title, SW / 2, 1000, k.fit_size(title, 84, MAXW, 'display'), br.ink, 1, kind='display', bold=True,
            write=smooth((t - 0.6) / 0.8))
    for i, s in enumerate(_items(b, 4)):
        y = 1130 + i * 95
        a = smooth((t - 1.2 - i * 0.35) / 0.4)
        k.circle(170, y, 26, br.palette[1 if i % 2 else 0], a)
        k.check(170, y, 26, br.on(br.palette[1 if i % 2 else 0]), a)
        txt(s, 220, y, k.fit_size(s, 40, SW - 330), br.ink, a, kind='sans', bold=True, align='l')


# ---------------------------------------------------------------- 7. quote / testimonial

def quote(t, T, amp, b, br):
    a = smooth(t / 0.4)
    br.box(90, 520, SW - 180, 760, 44, a)
    txt('“', SW / 2, 620, 220, br.accent, a, kind='display', bold=True)
    k.para(b.get('title') or '', SW / 2, 880, 58, br.ink, 1, SW - 300, kind='display', bold=False,
           italic=True, write=smooth((t - 0.2) / 1.4), max_lines=5)
    if b.get('subtitle'):
        txt('— ' + b['subtitle'], SW / 2, 1180, 36, br.ink2, smooth((t - 1.2) / 0.5) * a, kind='sans', bold=True)
    for i in range(5):
        k.txt('★', SW / 2 + (i - 2) * 60, 1380, 54, br.accent2, smooth((t - 1.4 - i * 0.1) / 0.3), kind='sans')


# ---------------------------------------------------------------- 8. big number

def big_stat(t, T, amp, b, br):
    title = (b.get('title') or '').strip()
    m = re.match(r'^([^\d]*)([\d,.]+)(.*)$', title)
    p = smooth((t - 0.1) / 1.4)
    if m:
        pre, num, post = m.groups()
        val = float(num.replace(',', ''))
        dec = len(num.split('.')[1]) if '.' in num else 0
        cur = val * p
        shown = ('{:,.%df}' % dec).format(cur) if ',' in num or val >= 1000 else ('{:.%df}' % dec).format(cur)
        title = pre + shown + post
    k.circle(SW / 2, 760, 330, br.accent2, 0.16, blur=90)
    txt(title, SW / 2, 760, k.fit_size(b.get('title') or '', 200, MAXW, 'display'), br.accent, smooth(t / 0.3),
        kind='display', bold=True)
    if b.get('subtitle'):
        k.para(b['subtitle'], SW / 2, 1000, 56, br.ink, smooth((t - 0.6) / 0.5), MAXW, max_lines=3)
    for i, s in enumerate(_items(b, 3)):
        k.chip(s, SW / 2, 1220 + i * 105, br.palette[i % 4], smooth((t - 1.0 - i * 0.25) / 0.4), 38)


# ---------------------------------------------------------------- 9. call to action

def cta(t, T, amp, b, br):
    a = smooth(t / 0.5)
    for i in range(3):
        ph = (t * 0.6 + i / 3) % 1
        k.circle(SW / 2, 500, 150 + ph * 220, br.accent, 0.25 * (1 - ph) * a, stroke=4)
    br.draw_logo(SW / 2, 500, 260, a)
    txt(br.name, SW / 2, 760, k.fit_size(br.name, 110, MAXW, 'display'), br.ink, a, kind='display', bold=True,
        write=smooth((t - 0.2) / 0.9))
    if br.tagline:
        k.para(br.tagline, SW / 2, 900, 56, br.ink2, smooth((t - 0.6) / 0.5), MAXW, kind='display', bold=False,
               italic=True, max_lines=2)
    btn = b.get('title') or 'Get started'
    ba = smooth((t - 1.2) / 0.5)
    pulse = 1 + 0.03 * math.sin(t * 5)
    size = k.fit_size(btn, 52, 560)
    w = (k.text_width(btn, size, 'sans', True) + 120) * pulse
    h = 130 * pulse
    k.rrect(SW / 2 - w / 2, 1100 - h / 2 + 14, w, h, h / 2, br.accent, 0.3 * ba, blur=20)
    k.C.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(SW / 2 - w / 2, 1100 - h / 2, w, h), h / 2, h / 2),
                  k.gradient_fill(SW / 2 - w / 2, 0, SW / 2 + w / 2, 0, br.accent, br.accent2, ba))
    txt(btn, SW / 2, 1100, size, br.on_accent, ba, kind='sans', bold=True)
    url = b.get('subtitle') or re.sub(r'^https?://(www\.)?', '', br.url).rstrip('/')
    txt(url, SW / 2, 1260, k.fit_size(url, 58, MAXW), br.ink, smooth((t - 1.5) / 0.5), kind='sans', bold=True)
    for i, s in enumerate(_items(b, 2)):
        txt(s, SW / 2, 1340 + i * 60, k.fit_size(s, 34, MAXW, bold=False), br.ink2, smooth((t - 1.8 - i * 0.3) / 0.5),
            kind='sans')


# ---------------------------------------------------------------- 10. the real website on a phone

def _callout(label, x, y, side, alpha, br):
    size = k.fit_size(label, 38, 360)
    w = k.text_width(label, size, 'sans', True) + 64
    h = size * 2
    x0 = x - w if side < 0 else x
    x0 = max(40, min(SW - 40 - w, x0))
    k.rrect(x0 + 6, y - h / 2 + 10, w, h, br.r(h / 2), '#000000', 0.18 * alpha, blur=12)
    k.rrect(x0, y - h / 2, w, h, br.r(h / 2), br.accent, alpha)
    txt(label, x0 + w / 2, y, size, br.on(br.accent), alpha, kind='sans', bold=True)


def site_tour(t, T, amp, b, br):
    title = b.get('title') or ''
    if title:
        txt(title, SW / 2, 290, k.fit_size(title, 76, MAXW, 'display'), br.ink, 1, kind='display', bold=True,
            write=smooth(t / 0.7))
    a = smooth(t / 0.5)
    pw, ph = 580, 1060
    px, py = SW / 2 - pw / 2, 380 + 8 * math.sin(t * 1.3) + 80 * (1 - a)
    k.rrect(px + 10, py + 30, pw, ph, 78, '#000000', 0.28 * a, blur=40)
    k.rrect(px, py, pw, ph, 78, '#111318', a)
    k.rrect(px, py, pw, ph, 78, '#3A3D45', a, stroke=3)
    sx, sy, sw, sh = px + 20, py + 20, pw - 40, ph - 40
    img = br.shot_image()
    c = k.C
    c.save()
    c.clipRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(sx, sy, sw, sh), 58, 58), True)
    if img is not None:
        scale = sw / img.width()
        full = img.height() * scale
        travel = max(0.0, min(full - sh, sh * 2.4))
        u = smooth(clamp((t - 0.6) / max(1.0, T - 1.6)))
        off = travel * u
        p = skia.Paint(Alphaf=a)
        src = skia.Rect.MakeXYWH(0, off / scale, img.width(), sh / scale)
        c.drawImageRect(img, src, skia.Rect.MakeXYWH(sx, sy, sw, sh), skia.SamplingOptions(skia.FilterMode.kLinear), p)
    else:
        k.rrect(sx, sy, sw, sh, 0, k.mix(br.bg, '#FFFFFF', 0.6), a)
        br.draw_logo(SW / 2, sy + sh * 0.35, 200, a)
        host = re.sub(r'^https?://(www\.)?', '', br.url).rstrip('/')
        txt(host, SW / 2, sy + sh * 0.55, k.fit_size(host, 44, sw - 60), br.ink, a, kind='sans', bold=True)
    c.restore()
    k.rrect(SW / 2 - 70, sy + 18, 140, 34, 17, '#111318', a)
    for i, s in enumerate(_items(b, 3)):
        side = -1 if i % 2 == 0 else 1
        x = px + 60 if side < 0 else px + pw - 60
        _callout(s, x, 640 + i * 300, side,
                 smooth((t - 1.0 - i * (0.55 * T / 3)) / 0.35), br)


# ---------------------------------------------------------------- 11-14. explainers

def _split(s, n):
    parts = [x.strip() for x in re.split(r'\s*\|\s*', s)]
    return (parts + [''] * n)[:n]


def _cross(cx, cy, s, color, alpha, prog=1.0):
    if alpha <= 0 or prog <= 0:
        return
    w = max(3, s * 0.2)
    k.line(cx - s / 2, cy - s / 2, cx - s / 2 + s * clamp(prog * 2), cy - s / 2 + s * clamp(prog * 2), color, w, alpha)
    if prog > 0.5:
        q = clamp(prog * 2 - 1)
        k.line(cx + s / 2, cy - s / 2, cx + s / 2 - s * q, cy - s / 2 + s * q, color, w, alpha)


def _title(b, t, br, y=380, size=84):
    title = b.get('title') or ''
    if title:
        k.para(title, SW / 2, y, size, br.ink, 1, MAXW, kind='display', bold=True, write=smooth(t / 0.8), max_lines=2)


def before_after(t, T, amp, b, br):
    """Rows of 'before | after': the old way is struck out, an arrow, then the new way pops in."""
    _title(b, t, br)
    left, right = _split(b.get('subtitle') or '', 2)
    left, right = (left or 'Before').upper(), (right or 'After').upper()
    rows = [_split(s, 2) for s in _items(b, 4)]
    rows = [(x, y) for x, y in rows if x and y]
    if not rows:
        return
    cw, gap = 410, 80
    lx, rx = SW / 2 - gap / 2 - cw, SW / 2 + gap / 2
    top = 560
    ha = smooth((t - 0.3) / 0.4)
    txt(left, lx + cw / 2, top - 50, 34, br.ink2, ha, kind='sans', bold=True)
    txt(right, rx + cw / 2, top - 50, 34, br.accent, ha, kind='sans', bold=True)
    rh = min(230, (1420 - top) / len(rows) - 24)
    slot = 0.75 * T / len(rows)
    for i, (old, new) in enumerate(rows):
        y = top + i * (rh + 24)
        t0 = 0.4 + i * slot
        a1 = smooth((t - t0) / 0.35)
        strike = smooth((t - t0 - 0.35) / 0.4)
        a2 = smooth((t - t0 - 0.6) / 0.35)
        br.box(lx, y, cw, rh, 28, a1 * (1 - 0.35 * strike))
        k.para(old, lx + cw / 2, y + rh / 2, 40, k.mix(br.ink, br.ink2, strike), a1, cw - 60, max_lines=3)
        if strike > 0:
            k.line(lx + 30, y + rh / 2, lx + 30 + (cw - 60) * strike, y + rh / 2, br.ink2, 6, a1 * 0.8)
        # arrow
        ax = SW / 2
        k.line(ax - 26, y + rh / 2, ax - 26 + 44 * a2, y + rh / 2, br.accent, 7, a2)
        k.line(ax + 18, y + rh / 2, ax + 2, y + rh / 2 - 16, br.accent, 7, a2)
        k.line(ax + 18, y + rh / 2, ax + 2, y + rh / 2 + 16, br.accent, 7, a2)
        pop = 1 + 0.08 * math.sin(math.pi * clamp((t - t0 - 0.6) / 0.35))
        c = k.C
        c.save(); c.translate(rx + cw / 2, y + rh / 2); c.scale(pop, pop); c.translate(-(rx + cw / 2), -(y + rh / 2))
        k.rrect(rx, y, cw, rh, br.r(28), br.accent, a2)
        k.para(new, rx + cw / 2, y + rh / 2, 44, br.on(br.accent), a2, cw - 60, max_lines=3)
        c.restore()


def how_it_works(t, T, amp, b, br):
    """A flow of up to 4 nodes joined by arrows that draw themselves, zig-zagging down the screen."""
    _title(b, t, br, 360)
    items = _items(b, 4)
    if not items:
        return
    n = len(items)
    top, bottom = 560, 1400
    step = (bottom - top) / max(1, n - 1) if n > 1 else 0
    nw, nh = 560, 170
    pts = []
    for i in range(n):
        cx = SW / 2 + (-150 if i % 2 == 0 else 150) * (1 if n > 1 else 0)
        cy = top + i * step if n > 1 else (top + bottom) / 2
        pts.append((cx, cy))
    slot = 0.8 * T / n
    for i in range(n - 1):       # connectors under the nodes
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        prog = smooth((t - 0.5 - i * slot - 0.35) / 0.5)
        if prog <= 0:
            continue
        p = skia.Path()
        p.moveTo(x0, y0 + nh / 2)
        p.cubicTo(x0, y0 + nh / 2 + 80, x1, y1 - nh / 2 - 80, x1, y1 - nh / 2 - 6)
        meas = skia.PathMeasure(p, False)
        L = meas.getLength()
        seg = skia.Path()
        meas.getSegment(0, L * prog, seg, True)
        pt = k.paint(br.accent, 1, stroke=8)
        pt.setPathEffect(skia.DashPathEffect.Make([22, 16], -t * 60))
        k.C.drawPath(seg, pt)
        if prog > 0.95:
            ex, ey = x1, y1 - nh / 2 - 6
            k.line(ex, ey, ex - 18, ey - 22, br.accent, 8, 1)
            k.line(ex, ey, ex + 18, ey - 22, br.accent, 8, 1)
    for i, s in enumerate(items):
        name, _, sub = s.partition(' - ') if ' - ' in s else s.partition(': ')
        cx, cy = pts[i]
        a = smooth((t - 0.3 - i * slot) / 0.35)
        if a <= 0:
            continue
        lift = 30 * (1 - a)
        x, y = cx - nw / 2, cy - nh / 2 + lift
        br.box(x, y, nw, nh, 36, a)
        col = br.palette[i % 4]
        k.circle(x + 80, y + nh / 2, 46, col, a)
        txt(str(i + 1), x + 80, y + nh / 2, 46, br.on(col), a, kind='display', bold=True)
        if sub:
            txt(name, x + 150, y + nh / 2 - 26, k.fit_size(name, 42, nw - 190), br.ink, a, kind='sans', bold=True, align='l')
            k.para(sub, x + 150, y + nh / 2 + 30, 30, br.ink2, a, nw - 190, bold=False, align='l', max_lines=2, lh=1.15)
        else:
            k.para(name, x + 150, y + nh / 2, 42, br.ink, a, nw - 190, align='l', max_lines=2)


def myth_fact(t, T, amp, b, br):
    """A common belief gets crossed out, then the truth replaces it."""
    myth = b.get('title') or ''
    fact = b.get('subtitle') or ''
    a1 = smooth(t / 0.4)
    k.chip('MYTH', SW / 2, 400, br.ink2, a1, 36)
    mh = k.para_height(myth, 64, MAXW - 80, kind='display', max_lines=3)
    br.box(90, 470, SW - 180, mh + 120, 40, a1)
    cross_at = 0.35 * T
    struck = smooth((t - cross_at) / 0.5)
    k.para(myth, SW / 2, 470 + (mh + 120) / 2, 64, k.mix(br.ink, br.ink2, struck), a1, MAXW - 80, kind='display',
           bold=True, write=smooth((t - 0.1) / 0.9), max_lines=3)
    _cross(SW - 170, 470 + 10, 90, br.ink2, a1, struck)
    if struck > 0:
        k.line(150, 470 + (mh + 120) / 2, 150 + (SW - 300) * struck, 470 + (mh + 120) / 2, br.ink2, 8, 0.7)
    fy = 470 + mh + 120 + 120
    a2 = smooth((t - cross_at - 0.45) / 0.4)
    k.chip('FACT', SW / 2, fy, br.accent, a2, 36)
    fh = k.para_height(fact, 66, MAXW - 80, kind='display', max_lines=4)
    k.rrect(90, fy + 70, SW - 180, fh + 120, br.r(40), br.accent, a2)
    k.para(fact, SW / 2, fy + 70 + (fh + 120) / 2, 66, br.on(br.accent), a2, MAXW - 80, kind='display', bold=True,
           write=smooth((t - cross_at - 0.5) / 0.9), max_lines=4)
    k.circle(SW - 150, fy + 70, 44, br.accent2, a2)
    k.check(SW - 150, fy + 70, 44, br.on(br.accent2), a2)


def _mark(v, cx, cy, color, alpha, br):
    s = v.strip().lower()
    if s in ('yes', 'y', 'true', '✓', 'included'):
        k.circle(cx, cy, 30, color, alpha)
        k.check(cx, cy, 30, br.on(color), alpha)
    elif s in ('no', 'n', 'false', '✗', '✕', '-', '—', ''):
        _cross(cx, cy, 34, br.ink2, alpha * 0.8)
    else:
        txt(v, cx, cy, k.fit_size(v, 34, 190), color, alpha, kind='sans', bold=True)


def compare(t, T, amp, b, br):
    """Us vs the usual way: a table whose ticks and crosses fill in row by row."""
    _title(b, t, br, 360)
    us, them = _split(b.get('subtitle') or '', 2)
    us, them = us or br.name, them or 'The usual way'
    rows = []
    for s in _items(b, 6):
        feat, a, c = _split(s, 3)
        if feat:
            rows.append((feat, a or 'yes', c or 'no'))
    if not rows:
        return
    x0, w = 70, SW - 140
    fw, colw = w - 2 * 220, 220
    top = 520
    ha = smooth((t - 0.3) / 0.4)
    k.rrect(x0 + fw, top - 30, colw, 110 + len(rows) * 150 + 40, br.r(36), br.accent, 0.14 * ha)
    txt(us, x0 + fw + colw / 2, top + 30, k.fit_size(us, 38, colw - 30), br.accent, ha, kind='sans', bold=True)
    txt(them, x0 + fw + colw * 1.5, top + 30, k.fit_size(them, 34, colw - 30), br.ink2, ha, kind='sans', bold=True)
    slot = 0.75 * T / len(rows)
    for i, (feat, a, c) in enumerate(rows):
        y = top + 110 + i * 150 + 75
        ra = smooth((t - 0.5 - i * slot) / 0.35)
        if i:
            k.line(x0 + 20, y - 75, x0 + w - 20, y - 75, br.ink2, 2, 0.25 * ra)
        k.para(feat, x0 + 30, y, 44, br.ink, ra, fw - 50, align='l', max_lines=2)
        _mark(a, x0 + fw + colw / 2, y, br.accent, smooth((t - 0.75 - i * slot) / 0.3), br)
        _mark(c, x0 + fw + colw * 1.5, y, br.ink2, smooth((t - 0.9 - i * slot) / 0.3), br)


TEMPLATES = {
    'problem_hook': problem_hook, 'brand_intro': brand_intro, 'pick_list': pick_list, 'score_card': score_card,
    'steps': steps, 'checklist': checklist, 'quote': quote, 'big_stat': big_stat, 'cta': cta,
    'site_tour': site_tour, 'before_after': before_after, 'how_it_works': how_it_works,
    'myth_fact': myth_fact, 'compare': compare,
}

# plain names for people (the editor and public pages); TEMPLATE_DOCS above are instructions for the AI
TEMPLATE_LABELS = {
    'problem_hook': ('Opening question', 'Opens on the question your customer is already asking.'),
    'brand_intro': ('Brand intro', 'Your logo, name and promise.'),
    'site_tour': ('Site tour', 'Your real website scrolling on a phone, with callouts.'),
    'before_after': ('Before vs after', 'The old way crossed out, the new way pops in.'),
    'how_it_works': ('How it works', 'Steps joined by arrows that draw themselves.'),
    'myth_fact': ('Myth vs fact', 'A common belief crossed out, then the truth.'),
    'compare': ('Comparison', 'You vs the usual way, ticks and crosses row by row.'),
    'pick_list': ('Options grid', 'A grid of options; the ones you mention light up.'),
    'score_card': ('Results card', 'A score ring with stats and bars.'),
    'steps': ('Steps', 'Numbered cards for plans or a process.'),
    'checklist': ('Checklist', 'A big icon and what\'s included, ticked off.'),
    'quote': ('Testimonial', 'A real quote from your site.'),
    'big_stat': ('Big number', 'One figure from your site that counts up.'),
    'cta': ('Call to action', 'Your button text and web address.'),
}

# which beat fields each template uses (drives the editor form)
TEMPLATE_FIELDS = {
    'problem_hook': ['title', 'subtitle', 'items'], 'brand_intro': ['title', 'subtitle', 'items'],
    'pick_list': ['title', 'items', 'picks'], 'score_card': ['title', 'score', 'subtitle', 'items', 'bars'],
    'steps': ['title', 'items'], 'checklist': ['title', 'items', 'icon'], 'quote': ['title', 'subtitle'],
    'big_stat': ['title', 'subtitle', 'items'], 'cta': ['title', 'subtitle', 'items'], 'site_tour': ['title', 'items'],
    'before_after': ['title', 'subtitle', 'items'], 'how_it_works': ['title', 'items'],
    'myth_fact': ['title', 'subtitle'], 'compare': ['title', 'subtitle', 'items'],
}

# templates that need something from the scrape before the planner may use them
NEEDS = {'site_tour': 'shot'}

TEMPLATE_DOCS = {
    'problem_hook': 'Opening scene. title = the viewer\'s pain as a question, subtitle = 1-3 punchy accent words, '
                    'items[0] = optional short chip like "from nervous to confident". A jagged line calms down.',
    'brand_intro': 'Logo + product name. title = product name, subtitle = one-line promise, items = up to 3 short chips.',
    'pick_list': 'Grid of up to 10 options (use cases, scenarios, audiences). picks = indexes (max 4) that light up '
                 'in the order the narration says them. title = short heading.',
    'score_card': 'Results/metrics card. title = small caps label, score = 0-100 ring, subtitle = word under score, '
                  'items = up to 3 stat chips, bars = up to 6 {label, value 0..1}.',
    'steps': 'Up to 4 numbered cards, how it works or plans. items like "Name - short detail". title = heading.',
    'checklist': 'Big icon (icon = check | lock | shield) with title and up to 4 short ticked lines. Good for '
                 'privacy, guarantees, what is included.',
    'quote': 'Testimonial. title = the quote (real ones only), subtitle = who said it.',
    'big_stat': 'One huge number that counts up. title = the number with symbols (e.g. "10,000+"), subtitle = what it means.',
    'cta': 'Always last. title = button text from the site, subtitle = display URL, items = up to 2 small lines '
           '(free plan, price).',
    'site_tour': 'The real homepage scrolling on a phone. title = short heading (<= 5 words), items = up to 3 short '
                 'callouts (2-4 words) about what the viewer sees on the site. Use once, early, when available.',
    'before_after': 'Explainer: life without vs with the product. items = 2-4 rows "old way | new way" (each side '
                    '2-6 words), subtitle = optional column labels "Without | With" (default Before | After), title = short heading.',
    'how_it_works': 'Explainer: a flow of 3-4 nodes joined by animated arrows. items like "Paste your link - we read your '
                    'site" (name 1-4 words, optional detail). title = heading. Use for a process; prefer it to steps when there is a clear flow.',
    'myth_fact': 'Explainer: title = a common wrong belief the audience holds (the myth, <= 14 words), subtitle = the true '
                 'statement from the site (the fact, <= 16 words). The myth is crossed out, then the fact appears.',
    'compare': 'Explainer: comparison table, this product vs the usual alternative. items = 3-6 rows "feature | us | them" '
               'where us/them are yes, no or a short value (e.g. "Setup time | 2 min | 2 weeks"). subtitle = column names '
               '"Us | Them" (default product name | The usual way). Only compare on facts from the site; never name a competitor.',
}
