"""The script editor's data side: load a saved plan, read the editor form back into it, and apply its buttons.

Shared by the hosted app and the open-source studio, so both editors behave the same.
"""
import hashlib
import json
import re

from engine.looks import LOOKS
from engine.templates import TEMPLATES

BEAT_DEFAULTS = dict(say='', caption='', title='', subtitle='', items=[], picks=[], score=0, bars=[], icon='check')
MAX_BEATS = 12


def load_plan(text):
    """Parse a stored plan and fill any missing fields so templates and the editor can rely on them."""
    if not text:
        return None
    plan = json.loads(text)
    for b in plan.get('beats', []):
        for kk, v in BEAT_DEFAULTS.items():
            if b.get(kk) is None:
                b[kk] = list(v) if isinstance(v, list) else v
    plan.setdefault('cover', {})
    for kk in ('pre', 'headline', 'punch', 'reframe'):
        plan['cover'].setdefault(kk, '')
    plan['cover'].setdefault('noise', [])
    plan.setdefault('highlight', [])
    plan.setdefault('voice', 'Brian')
    plan.setdefault('notes', '')
    plan['brand'].setdefault('tagline', '')
    return plan


def plan_version(text):
    """Changes whenever the saved plan changes: used to cache preview images."""
    return hashlib.md5((text or '').encode()).hexdigest()[:10]


def look_version(plan):
    """Changes when what the look thumbnails show changes (brand, first scene, highlight words)."""
    first = (plan.get('beats') or [None])[0]
    return hashlib.md5(json.dumps([plan.get('brand'), first, plan.get('highlight')], sort_keys=True).encode()).hexdigest()[:10]


def _lines(s):
    return [x.strip() for x in (s or '').splitlines() if x.strip()]


def plan_from_form(form, plan):
    """Copy the editor form's fields onto the plan, cleaning every value."""
    br = plan['brand']
    for f in ('name', 'url', 'tagline'):
        br[f] = (form.get('brand_' + f) or '').strip()[:120]
    for f in ('bg', 'ink', 'accent', 'accent2'):
        v = (form.get('brand_' + f) or '').strip()
        if re.match(r'^#[0-9a-fA-F]{6}$', v):
            br[f] = v.upper()
    cv = plan.setdefault('cover', {})
    for f in ('pre', 'headline', 'punch', 'reframe'):
        cv[f] = (form.get('cover_' + f) or '').strip()[:80]
    cv['noise'] = [w.strip()[:24] for w in (form.get('cover_noise') or '').split(',') if w.strip()][:12]
    plan['highlight'] = [w.strip() for w in (form.get('highlight') or '').split(',') if w.strip()][:20]
    plan['voice'] = (form.get('voice') or form.get('voice_custom') or plan.get('voice') or 'Brian').strip()[:40]
    if form.get('look') in LOOKS:
        plan['look'] = form.get('look')
    beats = []
    n = int(form.get('beat_count') or 0)
    for i in range(min(n, MAX_BEATS)):
        g = lambda f: form.get('beat-%d-%s' % (i, f)) or ''
        t = g('template')
        if t not in TEMPLATES:
            continue
        bars = []
        for ln in _lines(g('bars')):
            label, _, val = ln.rpartition(':')
            try:
                v = float(val)
                bars.append({'label': label.strip()[:28], 'value': max(0.0, min(1.0, v if v <= 1 else v / 100))})
            except ValueError:
                pass
        items = [x[:80] for x in _lines(g('items'))][:10]
        picks = []
        for x in g('picks').split(','):
            x = x.strip()
            if x.isdigit() and 1 <= int(x) <= len(items):
                picks.append(int(x) - 1)
        try:
            score = max(0, min(100, int(g('score') or 0)))
        except ValueError:
            score = 0
        beats.append(dict(template=t, say=g('say').strip()[:300], caption=g('caption').strip()[:300],
                          title=g('title').strip()[:160], subtitle=g('subtitle').strip()[:160], items=items,
                          picks=picks[:4], score=score, bars=bars[:6],
                          icon=g('icon') if g('icon') in ('check', 'lock', 'shield') else 'check'))
    plan['beats'] = beats
    return plan


def apply_action(plan, action, new_template=None):
    """The editor's scene buttons: delete:<i>, up:<i>, down:<i>, add. Returns the anchor to scroll back to."""
    b = plan['beats']
    if action.startswith(('delete:', 'up:', 'down:')):
        verb, _, idx = action.partition(':')
        i = int(idx) if idx.isdigit() else -1
        if 0 <= i < len(b):
            if verb == 'delete' and len(b) > 1:
                b.pop(i)
            elif verb == 'up' and i > 0:
                b[i - 1], b[i] = b[i], b[i - 1]
            elif verb == 'down' and i < len(b) - 1:
                b[i + 1], b[i] = b[i], b[i + 1]
    elif action == 'add' and len(b) < MAX_BEATS:
        t = new_template if new_template in TEMPLATES else 'checklist'
        b.insert(max(0, len(b) - 1), dict(template=t, say='New line for the narrator.', caption='', title='New scene',
                                          subtitle='', items=[], picks=[], score=0, bars=[], icon='check'))
    return '#beat-%s' % action.partition(':')[2] if ':' in action else ''
