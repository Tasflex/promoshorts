"""Which AI writes the script. Pick one with LLM_PROVIDER, or leave it on `auto` to use the first provider whose
key is set (in the order below). LLM_MODEL overrides the provider's default model.

Anthropic goes through its SDK. The others all speak the OpenAI chat-completions format, so one small HTTP client
covers them; none of them needs an extra package.
"""
import json
import os
import re
import urllib.error
import urllib.request

# name -> (label, key variable, base URL, default model, JSON mode)
# JSON mode: 'schema' sends the plan's JSON schema; 'object' asks for any JSON object (the schema is in the prompt).
PROVIDERS = {
    'anthropic': ('Anthropic Claude', 'ANTHROPIC_API_KEY', '', 'claude-opus-5-5', 'schema'),
    'openai': ('OpenAI', 'OPENAI_API_KEY', 'https://api.openai.com/v1', 'gpt-4.1', 'schema'),
    'gemini': ('Google Gemini', 'GEMINI_API_KEY', 'https://generativelanguage.googleapis.com/v1beta/openai',
               'gemini-2.5-flash', 'schema'),
    'mistral': ('Mistral', 'MISTRAL_API_KEY', 'https://api.mistral.ai/v1', 'mistral-large-latest', 'object'),
    'groq': ('Groq', 'GROQ_API_KEY', 'https://api.groq.com/openai/v1', 'llama-3.3-70b-versatile', 'object'),
    'deepseek': ('DeepSeek', 'DEEPSEEK_API_KEY', 'https://api.deepseek.com/v1', 'deepseek-chat', 'object'),
    'openrouter': ('OpenRouter', 'OPENROUTER_API_KEY', 'https://openrouter.ai/api/v1', 'openrouter/auto', 'object'),
    # Local models: no key. Used only when chosen with LLM_PROVIDER=ollama.
    'ollama': ('Ollama (local)', '', 'http://localhost:11434/v1', 'llama3.1', 'object'),
}
AUTO_ORDER = ['anthropic', 'openai', 'gemini', 'mistral', 'groq', 'deepseek', 'openrouter']


def _key(name):
    if name == 'anthropic':
        return os.environ.get('ANTHROPIC_API_KEY') or os.environ.get('ANTHROPIC_AUTH_TOKEN') or ''
    var = PROVIDERS[name][1]
    return os.environ.get(var, '').strip() if var else ''


def provider():
    """The provider to use, or None when no key is set (the rule-based draft is used then)."""
    want = os.environ.get('LLM_PROVIDER', 'auto').strip().lower() or 'auto'
    if want == 'none':
        return None
    if want != 'auto':
        if want not in PROVIDERS:
            raise ValueError('LLM_PROVIDER must be auto, none or one of: ' + ', '.join(PROVIDERS))
        return want if (want == 'ollama' or _key(want)) else None
    return next((p for p in AUTO_ORDER if _key(p)), None)


def model(name):
    return os.environ.get('LLM_MODEL', '').strip() or (os.environ.get('PLANNER_MODEL', '').strip() if name == 'anthropic' else '') \
        or PROVIDERS[name][3]


def describe():
    """('OpenAI', 'gpt-4.1') for the active provider, or None."""
    p = provider()
    return (PROVIDERS[p][0], model(p)) if p else None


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
    base = os.environ.get('LLM_BASE_URL', '').strip().rstrip('/') or base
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
