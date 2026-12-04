"""Plan (JSON) -> vertical MP4 + problem-first cover PNG.

A plan looks like:
{
  "brand": {"name", "url", "tagline", "bg", "ink", "accent", "accent2", "logo"},
  "voice": "Brian",
  "highlight": ["words", "to", "colour", "in", "captions"],
  "cover": {"pre", "headline", "punch", "reframe", "noise": [...]},
  "beats": [{"template", "say", "caption", ...template fields}]
}
"""
import math
import os
import re
import subprocess
import wave

import imageio_ffmpeg
import numpy as np
import skia

from . import core as k
from . import looks
from . import tts
from .brand import Brand
from .core import SW, SH, FPS, smooth, txt
from .templates import TEMPLATES

LEAD, GAP, TAIL = 0.35, 0.45, 2.0


def _norm(w):
    return re.sub(r'[^\w&.]', '', w.lower()).strip('.')


class Timeline:
    def __init__(self, plan, free_voice=False, estimate=False):
        self.plan = plan
        self.brand = Brand(plan.get('brand'), plan.get('look'))
        self.beats = [b for b in plan.get('beats', []) if b.get('template') in TEMPLATES]
        self.highlight = {_norm(w) for w in plan.get('highlight') or [] if w}
        voice = plan.get('voice') or 'Brian'
        chunks, self.items, t = [np.zeros(int(LEAD * tts.RATE), np.int16)], [], LEAD
        self.billed_chars = 0
        for i, b in enumerate(self.beats):
            say = (b.get('say') or '').strip()
            if estimate:
                dur = tts.estimate_seconds(say)
                d = np.zeros(int(dur * tts.RATE), np.int16)
            else:
                prev = self.beats[i - 1].get('say', '') if i else ''
                nxt = self.beats[i + 1].get('say', '') if i + 1 < len(self.beats) else ''
                d, billed = tts.line(say, voice, prev, nxt, free=free_voice) if say else (np.zeros(int(1.5 * tts.RATE), np.int16), 0)
                self.billed_chars += billed
                dur = len(d) / tts.RATE
            g = TAIL if i == len(self.beats) - 1 else GAP
            self.items.append(dict(beat=b, start=0.0 if i == 0 else t, end=t + dur + g, sp=(t, t + dur),
                                   cap=(b.get('caption') or say)))
            chunks += [d, np.zeros(int(g * tts.RATE), np.int16)]
            t += dur + g
        self.audio = np.concatenate(chunks)
        self.total = len(self.audio) / tts.RATE
        hop = tts.RATE // FPS
        n = len(self.audio) // hop + 1
        env = np.array([math.sqrt(float(np.mean(self.audio[j * hop:(j + 1) * hop].astype(np.float32) ** 2)) + 1e-6)
                        if len(self.audio[j * hop:(j + 1) * hop]) else 0.0 for j in range(n)])
        top = np.percentile(env, 95) if env.max() > 1 else 1.0
        self.env = np.clip(env / (top + 1e-6), 0, 1)
        self.caps = []
        for it in self.items:
            self.caps += caption_chunks(it['cap'], *it['sp'])


def caption_chunks(text, a, b, maxc=24):
    groups, cur = [], []
    for w in text.split():
        if cur and len(' '.join(cur + [w])) > maxc:
            groups.append(cur); cur = []
        cur.append(w)
        if w.endswith(('.', '?', ',', '!', ':')) and len(' '.join(cur)) > 10:
            groups.append(cur); cur = []
    if cur:
        groups.append(cur)
    total = sum(len(' '.join(g)) for g in groups) or 1
    out, t = [], a
    for g in groups:
        d = (b - a) * len(' '.join(g)) / total
        out.append((t, t + d, g)); t += d
    return out


def draw_caption(gt, tl):
    for a, b, words in tl.caps:
        if a <= gt < b + 0.2:
            looks.caption(tl.brand, words, smooth((gt - a) / 0.12), tl.highlight, _norm)
            return


def draw_frame(canvas, tl, gt):
    k.set_canvas(canvas)
    br = tl.brand
    br.use_fonts()
    looks.background(canvas, br, gt)
    amp = float(tl.env[min(len(tl.env) - 1, int(gt * FPS))])
    if not tl.items:
        return
    it = next((x for x in tl.items if x['start'] <= gt < x['end']), tl.items[-1])
    b = it['beat']
    lt, T = gt - it['sp'][0], it['end'] - it['sp'][0]
    last = it is tl.items[-1]
    if b['template'] not in ('cta', 'brand_intro'):
        looks.header(br)
    canvas.save()
    looks.enter(canvas, br, gt - it['start'], it['start'] <= 0, it['end'] - gt, last)
    try:
        TEMPLATES[b['template']](max(0.0, lt), T, amp, b, br)
    finally:
        canvas.restore()
        canvas.restore()
    draw_caption(gt, tl)
    looks.progress(br, gt, tl.total)


def render_video(plan, out_path, free_voice=False, progress=None):
    """Render the MP4. Returns (seconds, characters billed by ElevenLabs)."""
    tl = Timeline(plan, free_voice=free_voice)
    os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)
    wav = out_path + '.wav'
    with wave.open(wav, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(tts.RATE); w.writeframes(tl.audio.tobytes())
    arr = np.zeros((SH, SW, 4), np.uint8)
    surf = skia.Surface(arr)
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgba',
           '-s', '%dx%d' % (SW, SH), '-r', str(FPS), '-i', '-', '-i', wav, '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
           '-preset', 'medium', '-crf', '20', '-c:a', 'aac', '-b:a', '160k', '-shortest', '-movflags', '+faststart',
           out_path + '.part.mp4']
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    n = int(round(tl.total * FPS))
    try:
        for f in range(n):
            draw_frame(surf.getCanvas(), tl, f / FPS)
            proc.stdin.write(arr.tobytes())
            if progress and f % 30 == 0:
                progress(f / n)
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError('ffmpeg failed')
    except BaseException:
        proc.kill()
        raise
    finally:
        if os.path.exists(wav):
            os.remove(wav)
    os.replace(out_path + '.part.mp4', out_path)
    return tl.total, tl.billed_chars


def render_still(plan, beat_index, out_path, at=0.8, thumb=None):
    """Preview PNG of one beat without spending TTS credits (durations are estimated).
    thumb=(w, h) saves a small JPEG instead."""
    tl = Timeline(plan, estimate=True)
    arr = np.zeros((SH, SW, 4), np.uint8)
    surf = skia.Surface(arr)
    if tl.items:
        it = tl.items[max(0, min(beat_index, len(tl.items) - 1))]
        gt = it['sp'][0] + (it['end'] - it['sp'][0]) * at
    else:
        gt = 0
    draw_frame(surf.getCanvas(), tl, gt)
    img = surf.makeImageSnapshot()
    if thumb:
        img.resize(*thumb).save(out_path, skia.kJPEG, 85)
    else:
        img.save(out_path, skia.kPNG)
    return out_path


def render_cover(plan, out_path, thumb=None):
    """Problem-first cover: the viewer's pain in big type, brand kept quiet. Layout follows the look.
    thumb=(w, h) saves a small JPEG instead (used for the look picker)."""
    br = Brand(plan.get('brand'), plan.get('look'))
    cv = plan.get('cover') or {}
    arr = np.zeros((SH, SW, 4), np.uint8)
    surf = skia.Surface(arr)
    c = surf.getCanvas()
    k.set_canvas(c)
    br.use_fonts()
    {'poster': _cover_poster, 'magazine': _cover_magazine, 'stickers': _cover_stickers}.get(
        br.look['cover'], _cover_noise)(c, br, cv)
    img = surf.makeImageSnapshot()
    if thumb:
        img.resize(*thumb).save(out_path, skia.kJPEG, 85)
    else:
        img.save(out_path, skia.kPNG)
    return out_path


def _cover_noise(c, br, cv):
    deep = br.deep
    p = skia.Paint()
    p.setShader(skia.GradientShader.MakeLinear([skia.Point(0, 0), skia.Point(0, SH)],
                                               [k.hexc(k.mix(deep, br.accent, 0.12)), k.hexc(deep), k.hexc(k.mix(deep, '#000000', 0.5))],
                                               [0, 0.5, 1]))
    c.drawRect(skia.Rect.MakeWH(SW, SH), p)
    k.circle(SW / 2, 1000, 520, br.accent, 0.22, blur=200)
    light = k.mix(br.bg, '#FFFFFF', 0.3) if not br.dark else k.mix(br.ink, '#FFFFFF', 0.7)
    noise = [w for w in (cv.get('noise') or []) if w][:12]
    spots = [(190, 300), (880, 330), (540, 210), (180, 450), (900, 470), (560, 380),
             (230, 1520), (840, 1500), (540, 1590), (330, 1680), (700, 1690), (930, 1790)]
    rnd = np.random.RandomState(7)
    for (x, y), w in zip(spots, noise):
        size = int(rnd.randint(44, 74))
        while size > 34 and k.text_width(w, size, 'sans', True, True) > 300:
            size -= 4
        c.save(); c.rotate(float(rnd.uniform(-12, 12)), x, y)
        bw = k.text_width(w, size, 'sans', True, True) + 50
        k.rrect(x - bw / 2, y - size * 0.85, bw, size * 1.7, size * 0.85, light, 0.10)
        txt(w, x, y, size, br.accent2, 0.55, kind='sans', bold=True, italic=True)
        c.restore()
    maxw = SW - 120
    pre, head, punch = cv.get('pre') or '', cv.get('headline') or '', cv.get('punch') or ''
    if pre:
        txt(pre, SW / 2, 640, k.fit_size(pre, 84, maxw, 'display'), light, 1, kind='display', bold=True)
    if head:
        txt(head, SW / 2, 830, k.fit_size(head, 128, maxw, 'display'), light, 1, kind='display', bold=True)
    if punch:
        txt(punch, SW / 2, 980, k.fit_size(punch, 150, maxw, 'display', italic=True), br.accent, 1, kind='display',
            bold=True, italic=True)
    pth = skia.Path()
    for i in range(201):
        u = i / 200
        blank = k.clamp((abs(u - 0.5) - 0.1) / 0.08)
        v = (math.sin(u * 70) * 0.6 + math.sin(u * 151) * 0.4) * 70 * math.sin(math.pi * u) * blank
        (pth.moveTo if i == 0 else pth.lineTo)(90 + u * (SW - 180), 1200 + v)
    c.drawPath(pth, k.paint(br.accent, 0.35, stroke=16, blur=10))
    c.drawPath(pth, k.paint(br.accent, 1, stroke=7))
    if cv.get('reframe'):
        r = cv['reframe']
        k.chip(r, SW / 2, 1340, br.accent2, 1, k.fit_size(r, 44, SW - 240), fill_a=0.18)
    txt(br.name.upper(), SW / 2, 1800, 30, light, 0.45, kind='sans', bold=True)


def _cover_poster(c, br, cv):
    """Bold: solid brand colour, huge stacked capitals, the punch on a black slab."""
    c.clear(k.hexc(br.bg))
    looks.background(c, br, 0)
    pre, head, punch = cv.get('pre') or '', cv.get('headline') or '', cv.get('punch') or ''
    x0, maxw = 80, SW - 160
    y = 470
    if pre:
        k.chip(pre.upper(), SW / 2, 300, br.ink, 1, k.fit_size(pre.upper(), 40, SW - 260), fill_a=0.16)
    if head:
        lines, size = k._fit_lines(head, 170, maxw, 'display', True, False, 3)
        for ln in lines:
            txt(ln, x0, y, size, br.ink, 1, kind='display', bold=True, align='l')
            y += size * 1.02
    if punch:
        size = k.fit_size(punch, 200, maxw - 60, 'display')
        h = size * 1.25
        y += 20
        k.rrect(x0 - 20, y - h / 2 + 10, k.text_width(punch, size, 'display') + 80, h, 12, '#111111', 1)
        txt(punch, x0 + 20, y + 10, size, br.accent if looks.contrast(br.accent, '#111111') >= 3 else '#FFE14D', 1,
            kind='display', bold=True, align='l')
        y += h
    noise = [w for w in (cv.get('noise') or []) if w][:8]
    row = ' · '.join(n.upper() for n in noise)
    if row:
        k.para(row, SW / 2, 1520, 34, br.ink2, 1, SW - 160, max_lines=3)
    if cv.get('reframe'):
        r = cv['reframe']
        size = k.fit_size(r, 46, SW - 260)
        w = k.text_width(r, size, 'sans', True) + 80
        c.save(); c.rotate(-3, SW / 2, 1360)
        k.rrect(SW / 2 - w / 2, 1360 - size, w, size * 2, size, '#FFFFFF', 1)
        txt(r, SW / 2, 1360, size, '#111111', 1, kind='sans', bold=True)
        c.restore()
    txt(br.name.upper(), SW / 2, 1810, 30, br.ink, 0.7, kind='sans', bold=True)


def _cover_magazine(c, br, cv):
    """Editorial: paper, masthead, serif headline, the noise words as a contents list."""
    looks.background(c, br, 0)
    k.line(70, 120, SW - 70, 120, br.ink, 3, 1)
    txt(br.name, SW / 2, 205, k.fit_size(br.name, 96, SW - 200, 'display'), br.ink, 1, kind='display')
    k.line(70, 290, SW - 70, 290, br.ink, 3, 1)
    if cv.get('pre'):
        txt(cv['pre'].upper(), SW / 2, 380, 30, br.accent, 1, kind='sans', bold=True)
    y = 560
    if cv.get('headline'):
        h = k.para(cv['headline'], SW / 2, y, 132, br.ink, 1, SW - 160, kind='display', bold=False, max_lines=3, lh=1.08)
        y += h / 2 + 90
    if cv.get('punch'):
        h = k.para(cv['punch'], SW / 2, y + 30, 150, br.accent, 1, SW - 160, kind='display', bold=False, italic=True,
                   max_lines=2, lh=1.05)
        y += h + 40
    if cv.get('reframe'):
        k.line(SW / 2 - 80, y, SW / 2 + 80, y, br.ink, 2, 1)
        k.para(cv['reframe'], SW / 2, y + 70, 46, br.ink2, 1, SW - 240, kind='display', bold=False, italic=True, max_lines=2)
    noise = [w for w in (cv.get('noise') or []) if w][:6]
    if noise:
        txt('INSIDE', 90, 1430, 26, br.accent, 1, kind='sans', bold=True, align='l')
        for i, w in enumerate(noise):
            yy = 1490 + i * 52
            txt('%02d' % (i + 1), 90, yy, 30, br.ink2, 1, kind='display', align='l')
            txt(w, 160, yy, k.fit_size(w, 34, SW - 260, 'sans', bold=False), br.ink, 1, kind='sans', align='l')
    k.line(70, SH - 110, SW - 70, SH - 110, br.ink, 3, 1)


def _cover_stickers(c, br, cv):
    """Playful: tinted background, the noise words as rotated stickers, big rounded headline."""
    looks.background(c, br, 0)
    noise = [w for w in (cv.get('noise') or []) if w][:10]
    spots = [(220, 300, -8), (820, 280, 7), (540, 160, -3), (200, 470, 5), (880, 470, -6),
             (230, 1510, 6), (840, 1490, -7), (540, 1640, 3), (260, 1700, -5), (830, 1720, 8)]
    for (x, y, rot), (i, w) in zip(spots, enumerate(noise)):
        size = k.fit_size(w, 44, 300)
        bw = k.text_width(w, size, 'sans', True) + 54
        col = br.palette[i % 4]
        c.save(); c.rotate(rot, x, y)
        k.rrect(x - bw / 2 + 6, y - size * 0.9 + 8, bw, size * 1.8, size * 0.9, br.ink, 1)
        k.rrect(x - bw / 2, y - size * 0.9, bw, size * 1.8, size * 0.9, col, 1)
        k.rrect(x - bw / 2, y - size * 0.9, bw, size * 1.8, size * 0.9, br.ink, 1, stroke=4)
        txt(w, x, y, size, looks.on(col), 1, kind='sans', bold=True)
        c.restore()
    maxw = SW - 140
    if cv.get('pre'):
        txt(cv['pre'], SW / 2, 650, k.fit_size(cv['pre'], 70, maxw, 'display'), br.ink, 1, kind='display')
    if cv.get('headline'):
        txt(cv['headline'], SW / 2, 820, k.fit_size(cv['headline'], 120, maxw, 'display'), br.ink, 1, kind='display')
    if cv.get('punch'):
        p = cv['punch']
        size = k.fit_size(p, 160, maxw, 'display')
        f = k.font('display', size)
        tw = f.measureText(p)
        base = 1000 + f.getMetrics().fCapHeight / 2
        c.drawString(p, SW / 2 - tw / 2 + 8, base + 10, f, k.paint(br.ink, 1))
        c.drawString(p, SW / 2 - tw / 2, base, f, k.paint(br.accent, 1))
    if cv.get('reframe'):
        r = cv['reframe']
        size = k.fit_size(r, 44, SW - 260)
        w = k.text_width(r, size, 'sans', True) + 80
        c.save(); c.rotate(-2, SW / 2, 1240)
        k.rrect(SW / 2 - w / 2 + 8, 1240 - size + 10, w, size * 2, 26, br.ink, 1)
        k.rrect(SW / 2 - w / 2, 1240 - size, w, size * 2, 26, '#FFFFFF', 1)
        k.rrect(SW / 2 - w / 2, 1240 - size, w, size * 2, 26, br.ink, 1, stroke=5)
        txt(r, SW / 2, 1240, size, br.ink, 1, kind='sans', bold=True)
        c.restore()
