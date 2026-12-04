"""Keys and choices saved from the Settings page.

They are kept in data/settings.json (readable only by you) and override the same names in .env. Clearing a value on
the page goes back to the .env value, if there is one. Keys are never sent back to the browser, only their last 4
characters.
"""
import json
import os

from . import config
from engine import tts
from pipeline import llm

PATH = os.path.join(config.DATA, 'settings.json')

WRITER_VARS = ['LLM_PROVIDER'] + [v for p, row in llm.PROVIDERS.items() for v in ([row[1]] if row[1] else []) + [llm.model_var(p)]]
VOICE_VARS = ['TTS_PROVIDER', 'TTS_LANGUAGE', 'ELEVENLABS_API_KEY', 'ELEVEN_MODEL', 'OPENAI_VOICE', 'OPENAI_TTS_MODEL',
              'OPENAI_TTS_INSTRUCTIONS', 'GOOGLE_TTS_API_KEY', 'GOOGLE_VOICE', 'AZURE_SPEECH_KEY', 'AZURE_SPEECH_REGION',
              'AZURE_VOICE', 'DEEPGRAM_API_KEY', 'DEEPGRAM_VOICE']
MANAGED = list(dict.fromkeys(WRITER_VARS + VOICE_VARS))
SECRETS = {v for v in MANAGED if v.endswith('_KEY')}
CHOICES = {'LLM_PROVIDER': ['auto', 'none'] + list(llm.PROVIDERS), 'TTS_PROVIDER': ['auto', 'local'] + list(tts.PROVIDERS)}

# What .env (or the shell) set, so clearing a saved value can fall back to it.
ORIGINAL = {k: os.environ[k] for k in MANAGED if os.environ.get(k)}


def load():
    try:
        with open(PATH, encoding='utf-8') as f:
            data = json.load(f)
        return {k: str(v) for k, v in data.items() if k in MANAGED and v}
    except (OSError, ValueError):
        return {}


def _write(data):
    tmp = PATH + '.tmp'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=1, sort_keys=True)
    os.replace(tmp, PATH)
    try:
        os.chmod(PATH, 0o600)
    except OSError:
        pass


def apply(saved=None):
    """Put the saved values into the environment the planner and voice code read."""
    saved = load() if saved is None else saved
    for k in MANAGED:
        if saved.get(k):
            os.environ[k] = saved[k]
        elif k in ORIGINAL:
            os.environ[k] = ORIGINAL[k]
        else:
            os.environ.pop(k, None)


def clean(value):
    return ' '.join(str(value or '').split())[:300]


def update(form):
    """Save the Settings form. Empty key fields keep the saved key; clear_<NAME> removes it.
    Other fields are saved as typed (empty = back to .env or the default). Returns a list of problems."""
    saved, problems = load(), []
    for k in MANAGED:
        if k in SECRETS:
            if form.get('clear_' + k):
                saved.pop(k, None)
            elif clean(form.get(k)):
                saved[k] = clean(form.get(k))
            continue
        if k not in form:
            continue
        v = clean(form.get(k))
        if k in CHOICES:
            v = v.lower()
            if v and v not in CHOICES[k]:
                problems.append('%s must be one of %s' % (k, ', '.join(CHOICES[k])))
                continue
        if v:
            saved[k] = v
        else:
            saved.pop(k, None)
    _write(saved)
    apply(saved)
    return problems


def source(k, saved):
    return 'settings' if saved.get(k) else ('.env' if k in ORIGINAL else '')


def masked(k):
    v = os.environ.get(k, '')
    return ('•••• ' + v[-4:]) if len(v) >= 8 else ('set' if v else '')
