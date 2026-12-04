"""Brand kit: colours, name, logo. Drives every template so each video looks like the customer's site."""
import os

import skia

from . import core as k
from . import looks


class Brand:
    def __init__(self, d, look=None):
        d = d or {}
        self.name = d.get('name') or 'Your Brand'
        self.url = d.get('url') or ''
        self.tagline = d.get('tagline') or ''
        self.raw = dict(bg=d.get('bg') or '#FBF5EC', ink=d.get('ink') or '#2B1D14',
                        accent=d.get('accent') or '#C4531C', accent2=d.get('accent2') or '#E3A336')
        self.logo = d.get('logo')  # local path to .svg or .png, optional
        self.shot = d.get('shot')  # local path to a full-page screenshot of the site, optional
        self.look_name = look if look in looks.LOOKS else looks.DEFAULT
        self.look = looks.get(self.look_name)
        c = looks.colours(self.look_name, **self.raw)
        self.bg, self.ink, self.ink2 = c['bg'], c['ink'], c['ink2']
        self.accent, self.accent2, self.card = c['accent'], c['accent2'], c['card']
        self.dark = k.luminance(self.bg) < 0.4
        self.bg2 = k.mix(self.bg, self.ink, 0.07)
        self.on_accent = looks.on(self.accent)
        # cover + captions use a dark version of the brand
        self.deep = self.ink if k.luminance(self.ink) < 0.25 else k.mix(self.ink, '#000000', 0.6)
        if self.dark:
            self.deep = k.mix(self.bg, '#000000', 0.5)
        self.light = self.bg if not self.dark else k.mix(self.ink, '#FFFFFF', 0.6)
        self.palette = [self.accent, self.accent2, k.mix(self.accent, self.ink, 0.45), k.mix(self.accent2, self.ink, 0.4)]
        self._logo_img = None
        self._logo_svg = None
        self._loaded = False
        self._shot_img = None

    def use_fonts(self):
        """Switch this thread's fonts to the look's typefaces."""
        k.set_look_fonts(self.look['fonts'], self.look['upper'])

    def box(self, x, y, w, h, r, alpha=1.0, color=None):
        looks.box(self, x, y, w, h, r, alpha, color)

    def r(self, r):
        return r * self.look['radius']

    def on(self, color):
        return looks.on(color)

    def shot_image(self):
        if self._shot_img is None and self.shot and os.path.exists(self.shot):
            try:
                self._shot_img = skia.Image.open(self.shot)
            except Exception:
                self._shot_img = False
        return self._shot_img or None

    def to_dict(self):
        return dict(name=self.name, url=self.url, tagline=self.tagline, logo=self.logo, shot=self.shot, **self.raw)

    def _load(self):
        self._loaded = True
        if not self.logo or not os.path.exists(self.logo):
            return
        try:
            if self.logo.lower().endswith('.svg'):
                self._logo_svg = skia.SVGDOM.MakeFromStream(skia.FILEStream(self.logo))
            else:
                self._logo_img = skia.Image.open(self.logo)
        except Exception:
            self._logo_svg = self._logo_img = None

    def draw_logo(self, x, y, size, alpha=1.0, tile=True):
        """Logo in a rounded tile. Falls back to the brand's initial."""
        if not self._loaded:
            self._load()
        c = k.C
        if tile:
            k.rrect(x - size / 2, y - size / 2 + size * 0.06, size, size, size * 0.25, '#000000', 0.15 * alpha, blur=size * 0.1)
            k.rrect(x - size / 2, y - size / 2, size, size, size * 0.25, k.mix(self.bg, '#FFFFFF', 0.7), alpha)
        inner = size * 0.78
        if self._logo_svg is not None or self._logo_img is not None:
            c.saveLayerAlpha(None, int(255 * alpha))
            if self._logo_svg is not None:
                # size the SVG viewport to the target box; the viewBox scales into it
                self._logo_svg.setContainerSize(skia.Size.Make(inner, inner))
                c.save(); c.translate(x - inner / 2, y - inner / 2)
                self._logo_svg.render(c)
                c.restore()
            else:
                im = self._logo_img
                s = inner / max(im.width(), im.height())
                w, h = im.width() * s, im.height() * s
                c.drawImageRect(im, skia.Rect.MakeXYWH(x - w / 2, y - h / 2, w, h),
                                skia.SamplingOptions(skia.FilterMode.kLinear))
            c.restore()
            return
        k.txt(self.name[:1].upper(), x, y, size * 0.55, self.accent, alpha, kind='display', bold=True)
