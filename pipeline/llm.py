"""Which AI writes the script. Pick one with LLM_PROVIDER, or leave it on `auto` to use the first provider whose
key is set (in the order below).

The model is the user's choice: <PROVIDER>_MODEL (for example GEMINI_MODEL) or LLM_MODEL. When none is chosen, the
newest full-size chat model in the provider's own live model list is used, so no retired model name is baked in.

Anthropic goes through its SDK. The others all speak the OpenAI chat-completions format, so one small HTTP client
covers them; none of them needs an extra package.
"""
import json
import os
import re
import time
import urllib.error
import urllib.request

# name -> (label, key variable, base URL, fixed default model or '' to pick from the live list, JSON mode)
# JSON mode: 'schema' sends the plan's JSON schema; 'object' asks for any JSON object (the schema is in the prompt).
PROVIDERS = {
    'anthropic': ('Anthropic Claude', 'ANTHROPIC_API_KEY', 'https://api.anthropic.com/v1', 'claude-opus-5-5', 'schema'),
    'openai': ('OpenAI', 'OPENAI_API_KEY', 'https://api.openai.com/v1', '', 'schema'),
    'gemini': ('Google Gemini', 'GEMINI_API_KEY', 'https://generativelanguage.googleapis.com/v1beta/openai', '', 'schema'),
    'mistral': ('Mistral', 'MISTRAL_API_KEY', 'https://api.mistral.ai/v1', '', 'object'),
    'groq': ('Groq', 'GROQ_API_KEY', 'https://api.groq.com/openai/v1', '', 'object'),
    'deepseek': ('DeepSeek', 'DEEPSEEK_API_KEY', 'https://api.deepseek.com/v1', '', 'object'),
    'openrouter': ('OpenRouter', 'OPENROUTER_API_KEY', 'https://openrouter.ai/api/v1', 'openrouter/auto', 'object'),
    # Local models: no key. Used only when chosen with LLM_PROVIDER=ollama.
    'ollama': ('Ollama (local)', '', 'http://localhost:11434/v1', '', 'object'),
}
AUTO_ORDER = ['anthropic', 'openai', 'gemini', 'mistral', 'groq', 'deepseek', 'openrouter']


def _key(name):
    if name == 'anthropic':
        return os.environ.get('ANTHROPIC_API_KEY') or os.environ.get('ANTHROPIC_AUTH_TOKEN') or ''
    var = PROVIDERS[name][1]
    return os.environ.get(var, '').strip() if var else ''


def has_key(name):
    return name == 'ollama' or bool(_key(name))


def provider():
    """The provider to use, or None when no key is set (the rule-based draft is used then)."""
    want = os.environ.get('LLM_PROVIDER', 'auto').strip().lower() or 'auto'
    if want == 'none':
        return None
    if want != 'auto':
        if want not in PROVIDERS:
            raise ValueError('LLM_PROVIDER must be auto, none or one of: ' + ', '.join(PROVIDERS))
        return want if has_key(want) else None
    return next((p for p in AUTO_ORDER if _key(p)), None)


def model_var(name):
    return name.upper() + '_MODEL'


def chosen_model(name):
    """The model the user picked, or ''."""
    env = os.environ.get
    return (env(model_var(name), '').strip() or env('LLM_MODEL', '').strip()
            or (env('PLANNER_MODEL', '').strip() if name == 'anthropic' else ''))


def _base(name):
    return (os.environ.get('LLM_BASE_URL', '').strip().rstrip('/') if name != 'anthropic' else '') or PROVIDERS[name][2]


_lists = {}


def list_models(name):
    """(model ids, error) from the provider's live list. Cached for 10 minutes (errors for 1)."""
    key = _key(name)
    ck = (name, _base(name), hash(key))
    hit = _lists.get(ck)
    if hit and time.time() - hit[0] < (600 if hit[1] else 60):
        return hit[1], hit[2]
    headers = {'User-Agent': 'promoshorts-studio'}
    if name == 'anthropic':
        headers.update({'x-api-key': key, 'anthropic-version': '2023-06-01'})
    elif key:
        headers['Authorization'] = 'Bearer ' + key
    ids, err = [], ''
    try:
        url = _base(name) + '/models' + ('?limit=1000' if name == 'anthropic' else '')
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=10) as r:
            out = json.loads(r.read())
        rows = out.get('data') if isinstance(out, dict) else out
        ids = sorted({re.sub(r'^models/', '', str(m.get('id') or m.get('name') or '')) for m in rows or [] if isinstance(m, dict)} - {''})
        if not ids:
            err = 'the provider returned no models'
    except urllib.error.HTTPError as e:
        err = 'HTTP %d%s' % (e.code, ' (check the key)' if e.code in (401, 403) else '')
    except Exception as e:  # offline, DNS, bad JSON
        err = type(e).__name__
    _lists[ck] = (time.time(), ids, err)
    return ids, err


NOT_CHAT = re.compile(r'embed|tts|audio|realtime|transcri|whisper|dall-?e|image|imagen|veo|moderation|guard|search|'
                      r'ocr|speech|rerank|codestral|coder|code|instruct|vision|pixtral|omni|lyria|live|computer|robotics|'
                      r'safeguard|aqa|learnlm|gemma|deep-research|babbage|davinci|-tool', re.I)
SMALL = re.compile(r'mini|nano|lite|small|tiny|haiku|ministral|\b[1-9]b\b|-[1-9]b|8b|flash-8b', re.I)


def _version(mid):
    mid = re.sub(r'-?20\d{2}-?\d{2}-?\d{2}|-\d{4}$', '', mid)          # drop dates
    mid = re.sub(r'\d+(?:\.\d+)?[bBeE]|\d+x\d+[bB]', '', mid)         # drop sizes like 120b, 16e, 8x7b
    nums = re.findall(r'(?<!\d)(\d+(?:[.-]\d)?)(?!\d)', mid)
    return max((float(n.replace('-', '.')) for n in nums if float(n.replace('-', '.')) < 100), default=0.0)


def rank(ids):
    """Chat models first, best guess at 'newest full-size' first: higher version, not small, not preview, not dated."""
    chat = [m for m in ids if not NOT_CHAT.search(m)] or list(ids)
    return sorted(chat, key=lambda m: (not SMALL.search(m), 'preview' not in m and 'exp' not in m and 'beta' not in m,
                                       _version(m), not re.search(r'20\d{2}|\d{4}$', m), -len(m)), reverse=True)


def model(name):
    """The model to use: the user's choice, else the fixed default, else the best of the live list."""
    m = chosen_model(name) or PROVIDERS[name][3]
    if m:
        return m
    ids, err = list_models(name)
    if not ids:
        raise RuntimeError('Could not list %s models (%s): choose a model in Settings.' % (PROVIDERS[name][0], err))
    return rank(ids)[0]


def describe():
    """('OpenAI', 'model id') for the active provider, or None. Never raises for a missing model."""
    p = provider()
    if not p:
        return None
    try:
        return PROVIDERS[p][0], model(p)
    except RuntimeError:
        return PROVIDERS[p][0], 'no model yet: choose one in Settings'


def complete_json(system, user, schema, max_tokens=16000):
    """Ask the active provider for a JSON object. Returns (data, usage, provider name)."""
    name = provider()
    if not name:
        raise RuntimeError('No script-writer key is set.')
    if name == 'anthropic':
        data, usage = _anthropic(system, user, schema, max_tokens)
    else:
        data, usage = _openai_style(name, system, user, schema, max_tokens)
    return data, usage, name


def _anthropic(system, user, schema, max_tokens):
    import anthropic
    resp = anthropic.Anthropic().beta.messages.create(
        model=model('anthropic'),
        max_tokens=max_tokens,
        betas=['server-side-fallback-2026-07-01'],
        fallbacks='default',
        output_config={'effort': 'medium', 'format': {'type': 'json_schema', 'schema': schema}},
        system=system,
        messages=[{'role': 'user', 'content': user}],
    )
    if resp.stop_reason == 'refusal':
        raise RuntimeError('The planner declined this site.')
    if resp.stop_reason == 'max_tokens':
        raise RuntimeError('The planner ran out of room; try a shorter video.')
    text = ''.join(b.text for b in resp.content if b.type == 'text')
    return json.loads(text), {'input_tokens': resp.usage.input_tokens, 'output_tokens': resp.usage.output_tokens}


def _openai_style(name, system, user, schema, max_tokens):
    label, _var, base, _m, mode = PROVIDERS[name]
    base = _base(name)
    if mode == 'schema':
        fmt = {'type': 'json_schema', 'json_schema': {'name': 'video_plan', 'schema': schema}}
    else:
        fmt = {'type': 'json_object'}
        system += ('\n\nReply with only one JSON object, no prose and no code fences, matching this JSON schema:\n'
                   + json.dumps(schema))
    body = {'model': model(name), 'max_tokens': max_tokens, 'response_format': fmt,
            'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]}
    headers = {'Content-Type': 'application/json', 'User-Agent': 'promoshorts-studio'}
    if _key(name):
        headers['Authorization'] = 'Bearer ' + _key(name)
    if name == 'openrouter':
        headers['X-Title'] = 'PromoShorts studio'
    req = urllib.request.Request(base + '/chat/completions', data=json.dumps(body).encode(), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            out = json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = e.read(400).decode('utf-8', 'replace')
        raise RuntimeError('%s returned HTTP %d: %s' % (label, e.code, detail)) from None
    choice = (out.get('choices') or [{}])[0]
    if choice.get('finish_reason') == 'length':
        raise RuntimeError('The planner ran out of room; try a shorter video.')
    text = (choice.get('message') or {}).get('content') or ''
    usage = out.get('usage') or {}
    return parse_json(text), {'input_tokens': usage.get('prompt_tokens', 0), 'output_tokens': usage.get('completion_tokens', 0)}


def parse_json(text):
    """The JSON object in a model reply, tolerating code fences or a sentence around it."""
    text = re.sub(r'^\s*```(?:json)?\s*|\s*```\s*$', '', text.strip())
    try:
        return json.loads(text)
    except ValueError:
        a, b = text.find('{'), text.rfind('}')
        if a < 0 or b <= a:
            raise
        return json.loads(text[a:b + 1])
