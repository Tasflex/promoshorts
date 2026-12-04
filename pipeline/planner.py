"""Turn a scraped site into a video plan.

With Anthropic credentials (ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN) Claude writes the script and fills
the scene templates through a strict JSON schema. Without them a rule-based draft is built from the site's
own headings so the product still works end to end (the user edits it before rendering).
"""
import json
import os
import re

from engine.looks import LOOKS, LOOK_DOCS, DEFAULT as DEFAULT_LOOK
from engine.templates import NEEDS, TEMPLATES, TEMPLATE_DOCS
from engine.tts import estimate_seconds
from .scrape import as_prompt_text

MODEL = os.environ.get('PLANNER_MODEL', 'claude-opus-5-5')

_str = {'type': 'string'}
_strs = {'type': 'array', 'items': {'type': 'string'}}
BEAT_SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'required': ['template', 'say', 'caption', 'title', 'subtitle', 'items', 'picks', 'score', 'bars', 'icon'],
    'properties': {
        'template': {'type': 'string', 'enum': list(TEMPLATES)},
        'say': _str, 'caption': _str, 'title': _str, 'subtitle': _str, 'items': _strs,
        'picks': {'type': 'array', 'items': {'type': 'integer'}},
        'score': {'type': 'integer'},
        'bars': {'type': 'array', 'items': {'type': 'object', 'additionalProperties': False, 'required': ['label', 'value'],
                                            'properties': {'label': _str, 'value': {'type': 'number'}}}},
        'icon': {'type': 'string', 'enum': ['check', 'lock', 'shield']},
    },
}
PLAN_SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'required': ['look', 'tagline', 'highlight', 'cover', 'beats', 'notes'],
    'properties': {
        'look': {'type': 'string', 'enum': list(LOOKS)},
        'tagline': _str,
        'highlight': _strs,
        'cover': {'type': 'object', 'additionalProperties': False,
                  'required': ['pre', 'headline', 'punch', 'reframe', 'noise'],
                  'properties': {'pre': _str, 'headline': _str, 'punch': _str, 'reframe': _str, 'noise': _strs}},
        'beats': {'type': 'array', 'items': BEAT_SCHEMA},
        'notes': _str,
    },
}

SYSTEM = """You write short vertical promo videos (TikTok / Reels / YouTube Shorts) for a business, using only facts from its website.

How these videos work:
- Lead with the viewer's problem, not the product. The first scene names a pain the target customer feels, in their words. The product appears only as the way out of that pain.
- The cover image is problem-first too: no product name in the big text. pre = a short relatable setup (<= 4 words... up to 5), headline + punch = the pain as a question split across two lines (punch is the last 1-3 words, shown big in the accent colour), reframe = a short hopeful line (<= 6 words), noise = 8-12 tiny words or phrases that are the sound or symptoms of the problem (e.g. filler words, error messages, overdue, 3am...).
- Every claim, number, price, feature, plan name and button label must come from the site text. Never invent statistics, customer counts or testimonials. Only use the quote template for a testimonial that appears on the site. score_card numbers must be the site's own example numbers; if the site has none, do not use score_card.
- Pick templates that show the product, one idea per scene. Start with problem_hook, end with cta. Usually 5-8 scenes.
- Explain, don't just list: include one or two explainer scenes (before_after, how_it_works, myth_fact, compare) when the site gives you the facts for them. Vary the scenes; don't repeat a template.
- say = what the narrator speaks: plain spoken English, written for text-to-speech (spell out "A I", "dot com", numbers as words). caption = the same sentence as it should appear on screen (normal spelling, digits, the real URL). Keep each line one breath, 6-18 words.
- Fill every field; use "" or [] for fields a template does not use, 0 for score, "check" for icon if unused.
- highlight = 8-15 key words from the captions to colour.
- notes = one or two sentences for the editor on anything you were unsure of.
- look = the visual style that suits this business's audience and tone (the brand's own colours are kept):
""" + '\n'.join('  - %s: %s' % (k, v) for k, v in LOOK_DOCS.items()) + """

Templates:
""" + '\n'.join('- %s: %s' % (k, v) for k, v in TEMPLATE_DOCS.items())


def _have_credentials():
    return bool(os.environ.get('ANTHROPIC_API_KEY') or os.environ.get('ANTHROPIC_AUTH_TOKEN'))


def plan_with_claude(site, seconds=40, audience=''):
    import anthropic
    client = anthropic.Anthropic()
    words = int(seconds * 2.4)
    shot = ('A screenshot of the homepage is available: use site_tour once, usually right after brand_intro.'
            if site.get('shot') else 'No screenshot is available: do not use site_tour.')
    user = ('Write a %d-second video (about %d spoken words in total across all scenes).\n%s\n%s\n\nWebsite text:\n\n%s'
            % (seconds, words, ('Target viewer: ' + audience) if audience else '', shot, as_prompt_text(site)))
    resp = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        betas=['server-side-fallback-2026-07-01'],
        fallbacks='default',
        output_config={'effort': 'medium', 'format': {'type': 'json_schema', 'schema': PLAN_SCHEMA}},
        system=SYSTEM,
        messages=[{'role': 'user', 'content': user}],
    )
    if resp.stop_reason == 'refusal':
        raise RuntimeError('The planner declined this site.')
    if resp.stop_reason == 'max_tokens':
        raise RuntimeError('The planner ran out of room; try a shorter video.')
    text = ''.join(b.text for b in resp.content if b.type == 'text')
    return json.loads(text), {'input_tokens': resp.usage.input_tokens, 'output_tokens': resp.usage.output_tokens}


def _short(s, n=60):
    s = ' '.join(s.split())
    return s if len(s) <= n else s[:n].rsplit(' ', 1)[0]


def plan_heuristic(site, seconds=40, audience=''):
    """Rule-based first draft from the site's own words. Meant to be edited."""
    heads = [h for h in site['headings'] if 3 <= len(h) <= 60]
    texts = [t for t in site['texts'] if 20 <= len(t) <= 220]
    short_items = [c for c in site['ctas'] + [t for t in site['texts'] if len(t) <= 32] if 3 <= len(c) <= 32]
    cta_btn = next((c for c in site['ctas'] if re.search(r'start|try|get|sign|book|join|free|demo|buy|shop', c, re.I)),
                   'Get started')
    name = site['name']
    beats = [dict(template='problem_hook', title='Still doing it the hard way?', subtitle='',
                  say='Still doing it the hard way? There is a better way.', items=[])]
    beats.append(dict(template='brand_intro', title=name, subtitle=_short(site['description'] or (heads[0] if heads else ''), 48),
                      say='Meet %s. %s' % (name, _short(site['description'] or (heads[0] if heads else ''), 110))))
    if site.get('shot'):
        beats.append(dict(template='site_tour', title='See it for yourself', items=[],
                          say='Here is %s.' % site['host'].replace('.', ' dot ')))
    if len(short_items) >= 4:
        opts = [s for s in short_items if s.lower() != name.lower() and s != cta_btn][:8]
        beats.append(dict(template='pick_list', title=_short(heads[1] if len(heads) > 1 else 'Made for you', 30),
                          items=opts, picks=[0, 1, 2][:len(opts)],
                          say='Use it for %s.' % ', '.join(opts[:3])))
    if len(heads) >= 4:
        beats.append(dict(template='steps', title=_short(heads[1], 30), items=[_short(h, 40) for h in heads[2:5]],
                          say=_short(texts[0], 140) if texts else 'Here is how it works.'))
    if len(texts) > 2:
        beats.append(dict(template='checklist', icon='check', title='Why it works', items=[_short(t, 34) for t in texts[1:4]],
                          say=_short(texts[1], 140)))
    beats.append(dict(template='cta', title=_short(cta_btn, 28), subtitle='',
                      say='%s at %s.' % (cta_btn, site['host'].replace('.', ' dot ')),
                      caption='%s at %s' % (cta_btn, site['host'])))
    return dict(tagline=_short(heads[0], 50) if heads else '', highlight=[name.split()[0], 'free'],
                cover=dict(pre='Sound familiar?', headline='Still doing it', punch='the hard way?',
                           reframe='There is a better way.', noise=[]),
                beats=beats, notes='Draft made without AI from your site headings: edit the script before rendering.'), {}


def clean(raw, site):
    """Validate and repair a plan, then attach the brand from the scrape."""
    beats = []
    for b in raw.get('beats') or []:
        if b.get('template') not in TEMPLATES or not (b.get('say') or '').strip():
            continue
        if NEEDS.get(b['template']) and not site.get(NEEDS[b['template']]):
            continue
        b = dict(b)
        b['items'] = [str(s)[:80] for s in (b.get('items') or []) if str(s).strip()][:10]
        b['picks'] = [int(p) for p in (b.get('picks') or []) if isinstance(p, (int, float)) and 0 <= int(p) < len(b['items'])][:4]
        b['score'] = max(0, min(100, int(b.get('score') or 0)))
        b['bars'] = [dict(label=str(x.get('label', ''))[:28], value=max(0.0, min(1.0, float(x.get('value') or 0))))
                     for x in (b.get('bars') or []) if isinstance(x, dict)][:6]
        if b.get('icon') not in ('check', 'lock', 'shield'):
            b['icon'] = 'check'
        for f in ('title', 'subtitle', 'caption'):
            b[f] = str(b.get(f) or '')[:160]
        b['say'] = b['say'][:300]
        beats.append(b)
    beats = beats[:10]
    if not beats or beats[-1]['template'] != 'cta':
        beats.append(dict(template='cta', say='Learn more at %s.' % site['host'].replace('.', ' dot '),
                          caption='Learn more at %s' % site['host'], title='Learn more', subtitle='', items=[]))
    cover = raw.get('cover') or {}
    colors = site['colors']
    return dict(
        brand=dict(name=site['name'], url=site['url'], tagline=raw.get('tagline') or '', logo=site.get('logo'),
                   shot=site.get('shot'), **colors),
        look=raw.get('look') if raw.get('look') in LOOKS else DEFAULT_LOOK,
        look_suggested=raw.get('look') if raw.get('look') in LOOKS else DEFAULT_LOOK,
        voice=os.environ.get('DEFAULT_VOICE', 'Brian'),
        highlight=[str(w) for w in raw.get('highlight') or []][:20],
        cover=dict(pre=str(cover.get('pre') or ''), headline=str(cover.get('headline') or ''),
                   punch=str(cover.get('punch') or ''), reframe=str(cover.get('reframe') or ''),
                   noise=[str(w) for w in cover.get('noise') or []][:12]),
        beats=beats,
        notes=raw.get('notes') or '',
    )


def estimated_seconds(plan):
    return round(sum(estimate_seconds(b.get('say', '')) + 0.45 for b in plan['beats']) + 2.3, 1)


def build_plan(site, seconds=40, audience=''):
    raw = None
    if _have_credentials():
        try:
            raw, usage = plan_with_claude(site, seconds, audience)
            source = 'claude'
        except Exception as e:  # bad key, outage, rate limit: still give the user a draft to edit
            print('Claude planner failed, using the draft planner instead: %s' % type(e).__name__)
    if raw is None:
        raw, usage = plan_heuristic(site, seconds, audience)
        source = 'draft'
    plan = clean(raw, site)
    plan['planner'] = source
    plan['usage'] = usage
    return plan
